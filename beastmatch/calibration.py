"""Calibration harness: Tier A vs Tier B parity suite + fit search (Sprint 7).

For each case the harness runs both tiers with the same seed base and
compares defender win rate (primary, acceptance ±5 pp), mean duration,
and mean surviving fraction. Fit candidates adjust Tier A only
(`arrival_spread`, `engagement_efficiency`, `target_switch_delay`);
Tier B results are computed once and reused across candidates.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from beastmatch import ENGINE_VERSION
from beastmatch.analysis import run_batch
from beastmatch.config import ScenarioConfig
from beastmatch.rng import run_seeds
from beastmatch.solver import build_1v1, build_meme_scenario
from beastmatch.tier_b import tier_b_run

FIT_CANDIDATES: list[dict] = [
    {},
    {"screening_factor": 0.5},
    {"screening_factor": 0.8},
    {"aerial_targetability": 0.1},
    {"aerial_targetability": 0.5},
    {"allocation_concentration": 0.5},
    {"allocation_concentration": 2.0},
    {"allocation_concentration": 0.5, "aerial_targetability": 0.1},
    {"allocation_concentration": 0.5, "aerial_targetability": 0.1, "screening_factor": 0.5},
]


@dataclass
class CalibrationCase:
    name: str
    cfg: ScenarioConfig
    notes: str = ""


def _v1(defender: str, dcount: int, attacker: str, acount: int, notes: str = "") -> CalibrationCase:
    return CalibrationCase(
        name=f"{defender}x{dcount}_vs_{attacker}x{acount}",
        cfg=build_1v1(defender, dcount, attacker, acount, preset="meme_canon"),
        notes=notes,
    )


def _meme(a: str, b: str, notes: str = "") -> CalibrationCase:
    return CalibrationCase(name=f"meme_{a}+{b}", cfg=build_meme_scenario((a, b)), notes=notes)


def calibration_suite() -> list[CalibrationCase]:
    return [
        _v1("lion", 4, "wolf", 15, "known divergence candidate: Tier A pack focus-fire vs Tier B spatial slots"),
        _v1("lion", 1, "rat", 500, "single big animal vs swarm at Tier A break-even scale"),
        _v1("gorilla", 5, "wolf", 15, "pack vs primates"),
        _v1("bear", 3, "lion", 4, "apex 1v1-ish"),
        _v1("bull", 7, "wolf", 15),
        _v1("gator", 10, "bull", 7, "armored vs armored"),
        _v1("lion", 4, "hawk", 50, "aerial harassment vs ground apex (no rat/defender screen)"),
        _v1("rat", 500, "hawk", 50, "swarm defenders vs aerial attackers"),
        _v1("hunter", 1, "lion", 4, "ranged vs apex"),
        _v1("hunter", 1, "wolf", 15, "ranged vs pack"),
        _v1("gorilla", 5, "rat", 1000, "swarm attackers vs big defenders"),
        _v1("bear", 3, "rat", 1000),
        _v1("tiger", 1, "lion", 4, "expansion: apex cat vs lion pack"),
        _v1("elephant", 1, "lion", 4, "expansion: giant herbivore vs apex pack"),
        _v1("hippo", 1, "bull", 7, "expansion: armored giant vs charging herd"),
        _v1("python", 1, "wolf", 15, "expansion: constrictor vs pack"),
        _meme("hawk", "rat", "full meme, rat-defender pair (Tier B costly: 10k agents)"),
        _meme("bull", "rat", "full meme, top Tier A pair"),
        _meme("lion", "gorilla", "full meme, non-rat pair (both tiers expected ~0%)"),
    ]


def _total_agents(cfg: ScenarioConfig) -> int:
    total = sum(g.count for s in cfg.sides for g in s.groups)
    if any(s.include_you for s in cfg.sides):
        total += 1
    return total


def _normalize_a(results) -> list[dict]:
    return [
        {
            "defender_win": 1.0 if r.outcome == "defenders_win" else 0.0,
            "duration": float(r.duration_s),
            "alive_frac": sum(r.survivors_by_species.values()),
        }
        for r in results
    ]


def _tier_b_worker(payload) -> dict:
    cfg, species_map, seed = payload
    result = tier_b_run(cfg, species_map, np.random.default_rng(seed))
    return {
        "defender_win": 1.0 if result.outcome == "defenders_win" else 0.0,
        "duration": float(result.duration_s),
        "alive_frac": sum(result.survivors_by_species.values()),
    }


def _run_b(cfg, species_map, base_seed: int, n_b: int, workers: int) -> list[dict]:
    seeds = run_seeds(base_seed, n_b)
    if workers > 1 and n_b > 1:
        from concurrent.futures import ProcessPoolExecutor

        payloads = [(cfg, species_map, seed) for seed in seeds]
        with ProcessPoolExecutor(max_workers=workers) as executor:
            return list(executor.map(_tier_b_worker, payloads))
    return [_tier_b_worker((cfg, species_map, seed)) for seed in seeds]


def _metrics(rows: list[dict], total_agents: int) -> dict:
    n = len(rows)
    return {
        "win_rate": sum(r["defender_win"] for r in rows) / n if n else 0.0,
        "duration_mean_s": sum(r["duration"] for r in rows) / n if n else 0.0,
        "survivor_frac": (sum(r["alive_frac"] for r in rows) / n / total_agents) if n and total_agents else 0.0,
        "n": n,
    }


def _apply_fit(cfg: ScenarioConfig, params: dict) -> ScenarioConfig:
    copied = cfg.model_copy(deep=True)
    for key, value in params.items():
        setattr(copied.rules, key, value)
    return copied


def run_calibration(
    species_map,
    *,
    cases: list[CalibrationCase] | None = None,
    n_a: int = 100,
    n_b: int = 20,
    base_seed: int = 42,
    workers: int = 1,
    fit_candidates: list[dict] | None = None,
    fit_n_a: int = 50,
    progress_callback=None,
) -> dict:
    """Run the suite. Returns {engine_version, rows, fit, summary}."""
    suite = cases if cases is not None else calibration_suite()
    total_units = len(suite) * (1 + (len(fit_candidates) if fit_candidates else 0))
    done_units = 0

    def tick_progress():
        nonlocal done_units
        done_units += 1
        if progress_callback:
            progress_callback(done_units, total_units)

    rows: list[dict] = []
    b_cache: dict[str, dict] = {}
    for case in suite:
        cfg = case.cfg
        total_agents = _total_agents(cfg)
        b_rows = _run_b(cfg, species_map, base_seed, n_b, workers)
        b_metrics = _metrics(b_rows, total_agents)
        b_cache[case.name] = b_metrics
        a_results, _summary = run_batch(cfg, species_map, base_seed=base_seed, n_runs=n_a, workers=workers)
        a_metrics = _metrics(_normalize_a(a_results), total_agents)
        delta_pp = (a_metrics["win_rate"] - b_metrics["win_rate"]) * 100.0
        rows.append(
            {
                "case": case.name,
                "notes": case.notes,
                "config_hash": cfg.config_hash(),
                "n_a": n_a,
                "n_b": n_b,
                "win_rate_a": a_metrics["win_rate"],
                "win_rate_b": b_metrics["win_rate"],
                "delta_pp": delta_pp,
                "abs_delta_pp": abs(delta_pp),
                "verdict": "PASS" if abs(delta_pp) <= 5.0 else "DRIFT",
                "duration_a_s": a_metrics["duration_mean_s"],
                "duration_b_s": b_metrics["duration_mean_s"],
                "survivor_frac_a": a_metrics["survivor_frac"],
                "survivor_frac_b": b_metrics["survivor_frac"],
            }
        )
        tick_progress()

    fit_result = None
    if fit_candidates:
        candidate_rows = []
        for params in fit_candidates:
            deltas = []
            for case in suite:
                cfg_fit = _apply_fit(case.cfg, params)
                total_agents = _total_agents(case.cfg)
                a_results, _s = run_batch(cfg_fit, species_map, base_seed=base_seed, n_runs=fit_n_a, workers=workers)
                a_metrics = _metrics(_normalize_a(a_results), total_agents)
                deltas.append(abs(a_metrics["win_rate"] - b_cache[case.name]["win_rate"]) * 100.0)
                tick_progress()
            candidate_rows.append(
                {
                    "params": params,
                    "mean_abs_delta_pp": sum(deltas) / len(deltas) if deltas else 0.0,
                    "max_abs_delta_pp": max(deltas) if deltas else 0.0,
                    "per_case_abs_delta_pp": dict(zip([c.name for c in suite], deltas)),
                }
            )
        best = min(candidate_rows, key=lambda r: (r["mean_abs_delta_pp"], r["max_abs_delta_pp"]))
        fit_result = {"candidates": candidate_rows, "best_params": best["params"], "fit_n_a": fit_n_a}

    summary = {
        "cases": len(rows),
        "pass_count": sum(1 for r in rows if r["verdict"] == "PASS"),
        "mean_abs_delta_pp": sum(r["abs_delta_pp"] for r in rows) / len(rows) if rows else 0.0,
        "max_abs_delta_pp": max((r["abs_delta_pp"] for r in rows), default=0.0),
    }
    return {"engine_version": ENGINE_VERSION, "rows": rows, "fit": fit_result, "summary": summary}
