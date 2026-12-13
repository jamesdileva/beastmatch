"""CLI: species / run / solver / 1v1 (Tier A MVP)."""

from __future__ import annotations

import argparse
import json
import multiprocessing
import sys
import time
from pathlib import Path

import yaml

from beastmatch import ENGINE_VERSION
from beastmatch.analysis import run_batch
from beastmatch.config import ScenarioConfig
from beastmatch.solver import MEME_COUNTS, build_1v1, build_meme_scenario, solve_meme
from beastmatch.species import load_resolved_species, load_species_defs
from beastmatch.runner import auto_workers
from beastmatch.sweeps import aggression_sweep, count_sweep, tornado_sensitivity


def _load_species():
    defs = load_species_defs()
    resolved = load_resolved_species()
    return defs, resolved


def _pct(x: float) -> str:
    return f"{100 * x:5.1f}%"


def _resolve_workers(value: int) -> int:
    if value < 0:
        raise SystemExit("--workers must be >= 0 (0 = auto)")
    return auto_workers() if value == 0 else value


def _stderr_progress(label: str):
    def callback(done: int, total: int) -> None:
        pct = (100 * done / total) if total else 100.0
        print(f"\r{label}: {done}/{total} runs ({pct:.0f}%)", end="", file=sys.stderr, flush=True)
        if done >= total:
            print(file=sys.stderr)

    return callback


def _summary_line(label: str, summary) -> str:
    lo, hi = summary.defender_win_ci
    surv = summary.you_survival_mean_s
    surv_txt = f"{surv:7.1f}s" if surv is not None else "    n/a"
    return (
        f"{label:<28} defenders win {_pct(summary.defender_win_rate)} "
        f"(95% CI {_pct(lo)}-{_pct(hi)})  you survive avg {surv_txt}  "
        f"duration avg {summary.duration_mean_s:7.1f}s  outcomes={summary.outcomes}"
    )


def cmd_species(args: argparse.Namespace) -> int:
    defs, _ = _load_species()
    for slug in sorted(defs):
        d = defs[slug]
        low = sorted(k for k, v in d.stats.items() if v.confidence == "low")
        print(f"{slug:<8} {d.name:<22} abilities={[a.type for a in d.abilities]} low-confidence={low}")
    return 0


def _scenario_from_args(args, species_map) -> ScenarioConfig:
    if getattr(args, "scenario_file", None):
        raw = yaml.safe_load(Path(args.scenario_file).read_text(encoding="utf-8"))
        return ScenarioConfig.model_validate(raw)
    return build_meme_scenario(
        tuple(args.defenders.split(",")),
        preset=args.preset,
        targeting=args.targeting,
        aggression_overrides=_parse_overrides(args.aggression),
    )


def _parse_overrides(spec: str | None) -> dict[str, float]:
    overrides: dict[str, float] = {}
    if not spec:
        return overrides
    for chunk in spec.split(","):
        species, _, value = chunk.partition("=")
        overrides[species.strip()] = float(value)
    return overrides


def cmd_run(args: argparse.Namespace) -> int:
    _defs, species_map = _load_species()
    cfg = _scenario_from_args(args, species_map)
    started = time.perf_counter()
    workers = _resolve_workers(args.workers)
    _results, summary = run_batch(
        cfg,
        species_map,
        base_seed=args.seed,
        n_runs=args.n,
        record_timelines=1,
        include_casualty_bands=True,
        workers=workers,
        progress_callback=_stderr_progress("run") if workers > 1 else None,
    )
    elapsed = time.perf_counter() - started
    print(f"engine={ENGINE_VERSION} format={cfg.format} preset={cfg.rules.preset} targeting={cfg.rules.targeting}")
    print(f"config_hash={cfg.config_hash()}")
    for side in cfg.sides:
        groups = ", ".join(f"{g.species}x{g.count}" for g in side.groups)
        you = " + YOU" if side.include_you else ""
        print(f"  side {side.name} ({side.role}): {groups}{you}")
    print(_summary_line("batch", summary))
    print(f"({args.n} runs in {elapsed:.2f}s = {1000 * elapsed / max(args.n, 1):.1f} ms/run)")
    if args.out:
        payload = {
            "engine_version": ENGINE_VERSION,
            "config": cfg.model_dump(mode="json"),
            "config_hash": cfg.config_hash(),
            "seed": args.seed,
            "summary": summary.to_dict(),
            "first_run_timeline": _results[0].timeline if _results else [],
        }
        Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"wrote {args.out}")
    return 0


def cmd_solver(args: argparse.Namespace) -> int:
    _defs, species_map = _load_species()
    started = time.perf_counter()
    workers = _resolve_workers(args.workers)
    rows = solve_meme(
        species_map,
        n_runs=args.n,
        base_seed=args.seed,
        preset=args.preset,
        targeting=args.targeting,
        aggression_overrides=_parse_overrides(args.aggression),
        workers=workers,
        progress_callback=_stderr_progress("solver") if workers > 1 else None,
    )
    elapsed = time.perf_counter() - started
    print(
        f"Meme Solver — {len(rows)} pairs x {args.n} runs "
        f"(seed={args.seed}, preset={args.preset}, targeting={args.targeting}) in {elapsed:.1f}s"
    )
    print(f"{'rank':>4}  {'defenders':<22} {'win%':>6}  {'95% CI':<14} {'you avg':>8}  outcomes")
    for row in rows:
        defenders = "+".join(row["defenders"])
        surv = row["you_survival_mean_s"]
        surv_txt = f"{surv:6.0f}s" if surv is not None else "     n/a"
        print(
            f"{row['rank']:>4}  {defenders:<22} {_pct(row['win_rate']):>6}  "
            f"{_pct(row['ci_low'])}-{_pct(row['ci_high']):<6} {surv_txt:>8}  {row['outcomes']}"
        )
    if args.out:
        payload = {
            "engine_version": ENGINE_VERSION,
            "seed": args.seed,
            "n_runs_per_pair": args.n,
            "preset": args.preset,
            "targeting": args.targeting,
            "meme_counts": MEME_COUNTS,
            "rankings": rows,
            "elapsed_s": elapsed,
        }
        Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"wrote {args.out}")
    return 0


def _float_list(spec: str) -> list[float]:
    return [float(x) for x in spec.split(",") if x.strip()]


def _int_list(spec: str) -> list[int]:
    return [int(x) for x in spec.split(",") if x.strip()]


def cmd_sweep_aggression(args: argparse.Namespace) -> int:
    _defs, species_map = _load_species()
    cfg = build_meme_scenario(
        tuple(args.defenders.split(",")),
        preset=args.preset,
        targeting=args.targeting,
        aggression_overrides=_parse_overrides(args.aggression),
    )
    values = _float_list(args.values)
    started = time.perf_counter()
    points = aggression_sweep(cfg, species_map, args.species, values, n_runs=args.n, base_seed=args.seed, workers=_resolve_workers(args.workers))
    elapsed = time.perf_counter() - started
    print(f"aggression sweep: {args.species} in defenders={args.defenders} (preset={args.preset}, n={args.n}/point, seed={args.seed})")
    for p in points:
        print(
            f"  aggression {p['aggression']:.2f}  defenders win {_pct(p['defender_win_rate'])} "
            f"(CI {_pct(p['ci_low'])}-{_pct(p['ci_high'])})  you avg {p['you_survival_mean_s'] or 0:.0f}s  {p['outcomes']}"
        )
    print(f"({len(points) * args.n} runs in {elapsed:.1f}s)")
    if args.out:
        payload = {"kind": "aggression_sweep", "engine_version": ENGINE_VERSION, "species": args.species, "defenders": args.defenders.split(","), "n_runs_per_point": args.n, "seed": args.seed, "points": points}
        Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"wrote {args.out}")
    return 0


def cmd_sweep_count(args: argparse.Namespace) -> int:
    _defs, species_map = _load_species()
    counts = _int_list(args.counts)
    cfg = build_1v1(args.defender, args.defender_count, args.attacker, counts[0], preset=args.preset)
    started = time.perf_counter()
    points = count_sweep(cfg, species_map, args.attacker, counts, n_runs=args.n, base_seed=args.seed, side_name="attackers", workers=_resolve_workers(args.workers))
    elapsed = time.perf_counter() - started
    print(f"count sweep (break-even): {args.attacker} attackers vs {args.defender}x{args.defender_count} (preset={args.preset}, n={args.n}/point, seed={args.seed})")
    for p in points:
        print(
            f"  {args.attacker:>8} x{p['count']:<7} attackers win {_pct(p['attacker_win_rate'])} "
            f"defenders win {_pct(p['defender_win_rate'])}  duration avg {p['duration_mean_s']:.0f}s  {p['outcomes']}"
        )
    print(f"({len(points) * args.n} runs in {elapsed:.1f}s)")
    if args.out:
        payload = {"kind": "count_sweep", "engine_version": ENGINE_VERSION, "attacker": args.attacker, "defender": args.defender, "defender_count": args.defender_count, "n_runs_per_point": args.n, "seed": args.seed, "points": points}
        Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"wrote {args.out}")
    return 0


def cmd_sensitivity(args: argparse.Namespace) -> int:
    _defs, species_map = _load_species()
    cfg = build_meme_scenario(
        tuple(args.defenders.split(",")),
        preset=args.preset,
        targeting=args.targeting,
        aggression_overrides=_parse_overrides(args.aggression),
    )
    started = time.perf_counter()
    base_rate, rows = tornado_sensitivity(cfg, species_map, n_runs=args.n, base_seed=args.seed, workers=_resolve_workers(args.workers))
    elapsed = time.perf_counter() - started
    print(
        f"tornado sensitivity: defenders={args.defenders} preset={args.preset} n={args.n} seed={args.seed} "
        f"base defender win {_pct(base_rate)}  ({elapsed:.1f}s)"
    )
    print("  swing = |win(x1.5) - win(x0.5)| (armor: +3hp vs -3hp), sorted desc")
    for row in rows:
        bar = "#" * int(round(row["swing"] * 50))
        print(
            f"  {row['species']}.{row['stat']:<18} swing {_pct(row['swing']):>6} "
            f"low({row['low_label']}={row['low_value']:g}) {_pct(row['low_win_rate'])}  "
            f"high({row['high_label']}={row['high_value']:g}) {_pct(row['high_win_rate'])}  {bar}"
        )
    if args.out:
        payload = {
            "kind": "tornado_sensitivity",
            "engine_version": ENGINE_VERSION,
            "defenders": args.defenders.split(","),
            "preset": args.preset,
            "targeting": args.targeting,
            "n_runs_per_point": args.n,
            "seed": args.seed,
            "base_win_rate": base_rate,
            "config_hash": cfg.config_hash(),
            "rows": rows,
            "elapsed_s": elapsed,
        }
        Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"wrote {args.out}")
    return 0


def cmd_vs(args: argparse.Namespace) -> int:
    _defs, species_map = _load_species()
    cfg = build_1v1(args.defender, args.defender_count, args.attacker, args.attacker_count, preset=args.preset)
    _results, summary = run_batch(cfg, species_map, base_seed=args.seed, n_runs=args.n, workers=_resolve_workers(args.workers))
    print(_summary_line(f"{args.defender}x{args.defender_count} vs {args.attacker}x{args.attacker_count}", summary))
    return 0


def cmd_run_b(args: argparse.Namespace) -> int:
    import numpy as np

    from beastmatch.tier_b import tier_b_run

    _defs, species_map = _load_species()
    cfg = build_meme_scenario(
        tuple(args.defenders.split(",")),
        preset=args.preset,
        targeting=args.targeting,
        aggression_overrides=_parse_overrides(args.aggression),
    )
    frames: list[bytes] = []

    def on_frame(frame: bytes) -> None:
        if args.frames_out:
            frames.append(frame)

    started = time.perf_counter()
    result = tier_b_run(
        cfg,
        species_map,
        np.random.default_rng(args.seed),
        max_steps=args.steps or None,
        on_frame=on_frame if args.frames_out else None,
        frame_every=max(1, args.frame_every),
    )
    elapsed = time.perf_counter() - started
    print(
        f"tier-b meme defenders={args.defenders} preset={args.preset} seed={args.seed}: "
        f"{result.outcome} at {result.duration_s:.1f}s ({result.steps} steps, "
        f"{result.mean_step_ms:.1f} ms/step, {1000 * elapsed / max(result.steps, 1):.1f} ms/step wall incl overhead)"
    )
    print(f"  survivors={result.survivors_by_species}")
    print(f"  dead={result.dead_by_species}")
    if args.frames_out:
        Path(args.frames_out).write_bytes(b"".join(frames))
        print(f"  wrote {len(frames)} frames ({sum(len(f) for f in frames)} bytes) to {args.frames_out}")
    return 0


def cmd_bench_b(args: argparse.Namespace) -> int:
    import numpy as np

    from beastmatch.tier_b import tier_b_run

    _defs, species_map = _load_species()
    cfg = build_meme_scenario(
        tuple(args.defenders.split(",")),
        preset=args.preset,
        targeting=args.targeting,
    )
    result = tier_b_run(cfg, species_map, np.random.default_rng(args.seed), max_steps=args.steps)
    print(
        f"bench-b defenders={args.defenders} agents={result.world.n if result.world else '?'} "
        f"steps={result.steps} outcome={result.outcome} mean_step={result.mean_step_ms:.2f} ms "
        f"(budget 30 ms/step)"
    )
    return 0


def cmd_ffa(args: argparse.Namespace) -> int:
    from collections import Counter

    from beastmatch.solver import build_ffa

    _defs, species_map = _load_species()
    groups: list[tuple[str, int]] = []
    for chunk in args.groups.split(","):
        slug, _, count = chunk.partition("=")
        groups.append((slug.strip(), int(count)))
    cfg = build_ffa(groups, preset=args.preset)
    results, summary = run_batch(cfg, species_map, base_seed=args.seed, n_runs=args.n, workers=_resolve_workers(args.workers))
    last_species = Counter(r.last_species for r in results)
    print(f"FFA groups={groups} preset={args.preset} n={args.n} seed={args.seed}")
    print(f"  outcomes={summary.outcomes}")
    print(f"  last_species={dict(last_species)}")
    return 0


def cmd_calibrate(args: argparse.Namespace) -> int:
    from beastmatch.calibration import FIT_CANDIDATES, calibration_suite, run_calibration

    _defs, species_map = _load_species()
    cases = calibration_suite()
    if args.quick:
        cases = [c for c in cases if not c.name.startswith("meme_")]
    if args.cases:
        wanted = set(args.cases.split(","))
        cases = [c for c in cases if c.name in wanted]
    n_a = args.n_a or (50 if args.quick else 100)
    n_b = args.n_b or (10 if args.quick else 20)
    workers = _resolve_workers(args.workers)
    started = time.perf_counter()
    report = run_calibration(
        species_map,
        cases=cases,
        n_a=n_a,
        n_b=n_b,
        base_seed=args.seed,
        workers=workers,
        fit_candidates=FIT_CANDIDATES if args.fit else None,
        progress_callback=_stderr_progress("calibrate") if workers > 0 else None,
    )
    elapsed = time.perf_counter() - started
    print(
        f"Calibration A<->B: {report['summary']['cases']} cases (n_a={n_a}, n_b={n_b}, seed={args.seed}) "
        f"in {elapsed:.1f}s - mean |delta| {report['summary']['mean_abs_delta_pp']:.1f}pp, "
        f"max |delta| {report['summary']['max_abs_delta_pp']:.1f}pp, PASS {report['summary']['pass_count']}/{report['summary']['cases']}"
    )
    print(f"{'case':<28} {'A win%':>7} {'B win%':>7} {'dpp':>7}  verdict  durA->B")
    for row in report["rows"]:
        print(
            f"{row['case']:<28} {_pct(row['win_rate_a']):>7} {_pct(row['win_rate_b']):>7} "
            f"{row['delta_pp']:>+7.1f}  {row['verdict']:<7} {row['duration_a_s']:.0f}s->{row['duration_b_s']:.0f}s"
        )
    if report.get("fit"):
        print("\nFit candidates (Tier A only, scored vs Tier B):")
        for cand in report["fit"]["candidates"]:
            print(
                f"  params={cand['params']}  mean|delta| {cand['mean_abs_delta_pp']:.1f}pp  max|delta| {cand['max_abs_delta_pp']:.1f}pp"
            )
        print(f"  BEST: {report['fit']['best_params']}")
    if args.out:
        payload = {**report, "n_a": n_a, "n_b": n_b, "seed": args.seed, "quick": args.quick, "elapsed_s": elapsed}
        Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"wrote {args.out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="beastmatch", description="Who wins? Tier A matchup simulator.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_species = sub.add_parser("species", help="list loaded species")
    p_species.set_defaults(func=cmd_species)

    p_run = sub.add_parser("run", help="run one meme defender pair (or --scenario file)")
    p_run.add_argument("--defenders", default="rat,hawk", help="two species, comma-separated, e.g. rat,hawk")
    p_run.add_argument("--scenario", dest="scenario_file", default=None, help="scenario YAML file (overrides --defenders)")
    p_run.add_argument("--n", type=int, default=200)
    p_run.add_argument("--seed", type=int, default=42)
    p_run.add_argument("--workers", type=int, default=0, help="process-pool workers (0=auto: CPUs-1, 1=sequential)")
    p_run.add_argument("--preset", default="meme_canon", choices=["meme_canon", "realistic", "custom"])
    p_run.add_argument("--targeting", default="nearest", choices=["nearest", "you_first", "weakest_first"])
    p_run.add_argument("--aggression", default=None, help="per-species overrides, e.g. rat=0.5,wolf=0.8")
    p_run.add_argument("--out", default=None, help="write JSON results here")
    p_run.set_defaults(func=cmd_run)

    p_solver = sub.add_parser("solver", help="rank all 36 meme defender pairs")
    p_solver.add_argument("--n", type=int, default=200, help="runs per pair")
    p_solver.add_argument("--seed", type=int, default=42)
    p_solver.add_argument("--workers", type=int, default=0, help="process-pool workers (0=auto: CPUs-1, 1=sequential)")
    p_solver.add_argument("--preset", default="meme_canon", choices=["meme_canon", "realistic", "custom"])
    p_solver.add_argument("--targeting", default="nearest", choices=["nearest", "you_first", "weakest_first"])
    p_solver.add_argument("--aggression", default=None, help="per-species overrides, e.g. rat=0.5")
    p_solver.add_argument("--out", default=None, help="write JSON rankings here")
    p_solver.set_defaults(func=cmd_solver)

    p_vs = sub.add_parser("vs", help="1v1: defender cohort vs attacking cohort")
    p_vs.add_argument("--defender", required=True)
    p_vs.add_argument("--defender-count", type=int, default=1)
    p_vs.add_argument("--attacker", required=True)
    p_vs.add_argument("--attacker-count", type=int, default=1)
    p_vs.add_argument("--n", type=int, default=200)
    p_vs.add_argument("--seed", type=int, default=42)
    p_vs.add_argument("--workers", type=int, default=1, help="process-pool workers (0=auto, 1=sequential)")
    p_vs.add_argument("--preset", default="realistic", choices=["meme_canon", "realistic", "custom"])
    p_vs.set_defaults(func=cmd_vs)

    p_sens = sub.add_parser("sensitivity", help="tornado: one-at-a-time +/-50% stat perturbations")
    p_sens.add_argument("--defenders", default="hawk,rat")
    p_sens.add_argument("--n", type=int, default=50, help="runs per perturbation point")
    p_sens.add_argument("--seed", type=int, default=42)
    p_sens.add_argument("--workers", type=int, default=1, help="process-pool workers per point (0=auto, 1=sequential)")
    p_sens.add_argument("--preset", default="meme_canon", choices=["meme_canon", "realistic", "custom"])
    p_sens.add_argument("--targeting", default="nearest", choices=["nearest", "you_first", "weakest_first"])
    p_sens.add_argument("--aggression", default=None)
    p_sens.add_argument("--out", default=None)
    p_sens.set_defaults(func=cmd_sensitivity)

    p_sa = sub.add_parser("sweep-aggression", help="win rate vs one species' aggression (meme scenario)")
    p_sa.add_argument("--defenders", default="hawk,rat")
    p_sa.add_argument("--species", required=True, help="species whose aggression varies")
    p_sa.add_argument("--values", default="0,0.25,0.5,0.75,1.0")
    p_sa.add_argument("--n", type=int, default=50)
    p_sa.add_argument("--seed", type=int, default=42)
    p_sa.add_argument("--workers", type=int, default=1, help="process-pool workers per point (0=auto, 1=sequential)")
    p_sa.add_argument("--preset", default="meme_canon", choices=["meme_canon", "realistic", "custom"])
    p_sa.add_argument("--targeting", default="nearest", choices=["nearest", "you_first", "weakest_first"])
    p_sa.add_argument("--aggression", default=None, help="base overrides, e.g. wolf=0.8")
    p_sa.add_argument("--out", default=None)
    p_sa.set_defaults(func=cmd_sweep_aggression)

    p_sc = sub.add_parser("sweep-count", help="break-even: attacker count vs fixed 1v1 defence")
    p_sc.add_argument("--defender", required=True)
    p_sc.add_argument("--defender-count", type=int, default=4)
    p_sc.add_argument("--attacker", required=True)
    p_sc.add_argument("--counts", default="10,100,1000,10000")
    p_sc.add_argument("--n", type=int, default=50)
    p_sc.add_argument("--seed", type=int, default=42)
    p_sc.add_argument("--workers", type=int, default=1, help="process-pool workers per point (0=auto, 1=sequential)")
    p_sc.add_argument("--preset", default="meme_canon", choices=["meme_canon", "realistic", "custom"])
    p_sc.add_argument("--out", default=None)
    p_sc.set_defaults(func=cmd_sweep_count)

    p_rb = sub.add_parser("run-b", help="run ONE Tier B spatial meme battle headless")
    p_rb.add_argument("--defenders", default="hawk,rat")
    p_rb.add_argument("--seed", type=int, default=42)
    p_rb.add_argument("--steps", type=int, default=0, help="max sim steps (0 = to completion/time cap)")
    p_rb.add_argument("--preset", default="meme_canon", choices=["meme_canon", "realistic", "custom"])
    p_rb.add_argument("--targeting", default="nearest", choices=["nearest", "you_first", "weakest_first"])
    p_rb.add_argument("--aggression", default=None)
    p_rb.add_argument("--frames-out", default=None, help="write binary frames (format: beastmatch/tier_b/frames.py)")
    p_rb.add_argument("--frame-every", type=int, default=5)
    p_rb.set_defaults(func=cmd_run_b)

    p_bb = sub.add_parser("bench-b", help="Tier B perf: mean ms/step on a meme scenario")
    p_bb.add_argument("--defenders", default="lion,gorilla")
    p_bb.add_argument("--seed", type=int, default=42)
    p_bb.add_argument("--steps", type=int, default=300)
    p_bb.add_argument("--preset", default="meme_canon", choices=["meme_canon", "realistic", "custom"])
    p_bb.add_argument("--targeting", default="nearest", choices=["nearest", "you_first", "weakest_first"])
    p_bb.set_defaults(func=cmd_bench_b)

    p_cal = sub.add_parser("calibrate", help="Tier A vs Tier B calibration suite (+ optional fit search)")
    p_cal.add_argument("--quick", action="store_true", help="skip full-meme cases, n_a=50 n_b=10")
    p_cal.add_argument("--fit", action="store_true", help="search Tier A fit parameters against Tier B")
    p_cal.add_argument("--n-a", type=int, default=0, help="Tier A runs/case (0 = default by mode)")
    p_cal.add_argument("--n-b", type=int, default=0, help="Tier B runs/case (0 = default by mode)")
    p_cal.add_argument("--seed", type=int, default=42)
    p_cal.add_argument("--workers", type=int, default=0, help="workers (0=auto, 1=sequential)")
    p_cal.add_argument("--cases", default=None, help="comma-separated case names to subset")
    p_cal.add_argument("--out", default=None)
    p_cal.set_defaults(func=cmd_calibrate)

    p_ffa = sub.add_parser("ffa", help="free-for-all Tier A batch (each species its own faction)")
    p_ffa.add_argument("--groups", required=True, help="species=count pairs, e.g. rat=1000,lion=4,wolf=15")
    p_ffa.add_argument("--n", type=int, default=100)
    p_ffa.add_argument("--seed", type=int, default=42)
    p_ffa.add_argument("--preset", default="meme_canon", choices=["meme_canon", "realistic", "custom"])
    p_ffa.add_argument("--workers", type=int, default=0, help="0=auto, 1=sequential")
    p_ffa.set_defaults(func=cmd_ffa)
    return parser


def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()  # harmless unfrozen; required for spawn/frozen workers
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
