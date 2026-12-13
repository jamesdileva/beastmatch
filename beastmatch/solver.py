"""Meme scenario builder + all-36-pairs solver (architecture.md §2)."""

from __future__ import annotations

from itertools import combinations

from beastmatch.analysis import run_batch, summarize_batch
from beastmatch.rng import run_seeds
from beastmatch.config import ArenaConfig, GroupConfig, RulesConfig, ScenarioConfig, SideConfig

# Meme Canon counts, in the canonical order from architecture.md §2.
MEME_COUNTS: dict[str, int] = {
    "hawk": 50,
    "gator": 10,
    "bear": 3,
    "bull": 7,
    "hunter": 1,
    "wolf": 15,
    "rat": 10000,
    "gorilla": 5,
    "lion": 4,
}
MEME_SPECIES = list(MEME_COUNTS)


def build_meme_scenario(
    defender_slugs: tuple[str, str] | list[str],
    *,
    preset: str = "meme_canon",
    targeting: str = "nearest",
    aggression_overrides: dict[str, float] | None = None,
    spawn_radius_m: float = 300.0,
    time_cap_s: float = 1800.0,
    attackers_allied: bool = True,
) -> ScenarioConfig:
    defenders = tuple(defender_slugs)
    if len(defenders) != 2 or len(set(defenders)) != 2:
        raise ValueError(f"meme mode needs exactly 2 distinct defenders, got {defenders}")
    unknown = [s for s in defenders if s not in MEME_COUNTS]
    if unknown:
        raise ValueError(f"unknown meme species {unknown}; known: {MEME_SPECIES}")

    attackers = [s for s in MEME_SPECIES if s not in defenders]
    defender_side = SideConfig(
        name="defenders",
        role="defend",
        include_you=True,
        groups=[GroupConfig(species=s, count=MEME_COUNTS[s]) for s in defenders],
    )
    if attackers_allied:
        attacker_sides = [
            SideConfig(
                name="attackers",
                role="attack",
                groups=[GroupConfig(species=s, count=MEME_COUNTS[s]) for s in attackers],
            )
        ]
    else:
        # Each attacker species is its own faction: they fight you/defenders AND each other.
        attacker_sides = [
            SideConfig(
                name=f"attackers:{s}",
                role="attack",
                groups=[GroupConfig(species=s, count=MEME_COUNTS[s])],
            )
            for s in attackers
        ]
    return ScenarioConfig(
        format="meme_pick2",
        rules=RulesConfig(
            preset=preset,  # type: ignore[arg-type]
            targeting=targeting,  # type: ignore[arg-type]
            attackers_allied=attackers_allied,
            aggression_overrides=aggression_overrides or {},
            time_cap_s=time_cap_s,
            arena=ArenaConfig(spawn_radius_m=spawn_radius_m),
        ),
        sides=[defender_side, *attacker_sides],
    )


def build_ffa(
    groups: list[tuple[str, int]] | dict[str, int],
    *,
    preset: str = "meme_canon",
    spawn_radius_m: float = 300.0,
    time_cap_s: float = 1800.0,
) -> ScenarioConfig:
    """Free-for-all: every species is its own side/faction on the spawn ring."""
    items = list(groups.items()) if isinstance(groups, dict) else list(groups)
    if len(items) < 2:
        raise ValueError("FFA needs at least 2 groups")
    slugs = [s for s, _ in items]
    if len(set(slugs)) != len(slugs):
        raise ValueError(f"duplicate species in FFA groups: {slugs}")
    return ScenarioConfig(
        format="ffa",
        rules=RulesConfig(
            preset=preset,  # type: ignore[arg-type]
            attackers_allied=False,
            time_cap_s=time_cap_s,
            arena=ArenaConfig(spawn_radius_m=spawn_radius_m),
        ),
        sides=[
            SideConfig(name=f"ffa:{slug}", role="attack", groups=[GroupConfig(species=slug, count=int(count))])
            for slug, count in items
        ],
    )


def build_1v1(
    defender_species: str,
    defender_count: int,
    attacker_species: str,
    attacker_count: int,
    *,
    preset: str = "realistic",
    spawn_radius_m: float = 300.0,
) -> ScenarioConfig:
    return ScenarioConfig(
        format="1v1",
        rules=RulesConfig(preset=preset, arena=ArenaConfig(spawn_radius_m=spawn_radius_m)),  # type: ignore[arg-type]
        sides=[
            SideConfig(name="defenders", role="defend", groups=[GroupConfig(species=defender_species, count=defender_count)]),
            SideConfig(name="attackers", role="attack", groups=[GroupConfig(species=attacker_species, count=attacker_count)]),
        ],
    )


def all_defender_pairs() -> list[tuple[str, str]]:
    return list(combinations(MEME_SPECIES, 2))


def _solver_row(pair, cfg, summary) -> dict:
    return {
        "defenders": list(pair),
        "win_rate": summary.defender_win_rate,
        "ci_low": summary.defender_win_ci[0],
        "ci_high": summary.defender_win_ci[1],
        "outcomes": summary.outcomes,
        "you_survival_mean_s": summary.you_survival_mean_s,
        "you_survival_median_s": summary.you_survival_median_s,
        "duration_mean_s": summary.duration_mean_s,
        "config_hash": cfg.config_hash(),
    }


def solve_meme(
    species_map,
    *,
    n_runs: int = 200,
    base_seed: int = 42,
    preset: str = "meme_canon",
    targeting: str = "nearest",
    aggression_overrides: dict[str, float] | None = None,
    workers: int = 1,
    chunk_size: int | None = None,
    progress_callback=None,
    on_pair_complete=None,
    attackers_allied: bool = True,
    cancel_event=None,
) -> list[dict]:
    """Run every defender pair with a shared seed base; return ranked rows.

    workers>1 uses ONE process pool flattened across all (pair, chunk)
    jobs — spawning a pool per pair would dominate on Windows. Results
    are identical to sequential (shared per-pair seed sets).
    """
    pairs = all_defender_pairs()
    cfgs = [
        build_meme_scenario(
            pair, preset=preset, targeting=targeting, aggression_overrides=aggression_overrides, attackers_allied=attackers_allied
        )
        for pair in pairs
    ]
    rows: list[dict] = []
    if workers <= 1:
        for pair, cfg in zip(pairs, cfgs, strict=True):
            if cancel_event is not None and cancel_event.is_set():
                from beastmatch.runner import BatchCancelled

                partial: list = []
                raise BatchCancelled("solver cancelled", partial_results=partial)
            pair_results, summary = run_batch(cfg, species_map, base_seed=base_seed, n_runs=n_runs)
            rows.append(_solver_row(pair, cfg, summary))
            if on_pair_complete:
                on_pair_complete(pair, cfg, pair_results, summary)
            if progress_callback:
                progress_callback(len(rows) * n_runs, len(pairs) * n_runs)
    else:
        from concurrent.futures import ProcessPoolExecutor, as_completed

        from beastmatch.runner import chunk_indices, run_chunk_worker

        seeds = run_seeds(base_seed, n_runs)  # identical seed set per pair (paired comparison)
        size = chunk_size or max(5, -(-n_runs // (workers * 2)))
        tasks: list[tuple[int, int, tuple]] = []
        for pair_idx, cfg in enumerate(cfgs):
            for chunk_idx, (start, stop) in enumerate(chunk_indices(n_runs, size)):
                flags = [False] * (stop - start)
                tasks.append((pair_idx, chunk_idx, (cfg, species_map, seeds[start:stop], flags)))
        by_pair_chunk: dict[tuple[int, int], list] = {}
        completed = 0
        total = len(pairs) * n_runs
        executor = ProcessPoolExecutor(max_workers=workers)
        cancelled = False
        try:
            futures = {executor.submit(run_chunk_worker, payload): (pi, ci) for pi, ci, payload in tasks}
            for future in as_completed(futures):
                if cancel_event is not None and cancel_event.is_set():
                    from beastmatch.runner import BatchCancelled

                    cancelled = True
                    for pending in futures:
                        pending.cancel()
                    raise BatchCancelled("solver cancelled")
                key = futures[future]
                chunk_results = future.result()
                by_pair_chunk[key] = chunk_results
                completed += len(chunk_results)
                if progress_callback:
                    progress_callback(completed, total)
        finally:
            executor.shutdown(wait=not cancelled, cancel_futures=cancelled)
        for pair_idx, (pair, cfg) in enumerate(zip(pairs, cfgs, strict=True)):
            pair_results: list = []
            for chunk_idx in range(len(chunk_indices(n_runs, size))):
                pair_results.extend(by_pair_chunk[(pair_idx, chunk_idx)])
            summary = summarize_batch(pair_results)
            rows.append(_solver_row(pair, cfg, summary))
            if on_pair_complete:
                on_pair_complete(pair, cfg, pair_results, summary)

    rows.sort(key=lambda r: (-r["win_rate"], -(r["you_survival_mean_s"] or 0.0), r["defenders"]))
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
    return rows
