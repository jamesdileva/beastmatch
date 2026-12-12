"""Batch aggregation: win rates with Wilson CIs, survival stats."""

from __future__ import annotations

import math
import statistics
from collections import Counter
from dataclasses import dataclass

from beastmatch.tier_a import RunResult


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


@dataclass
class BatchSummary:
    n_runs: int
    outcomes: dict[str, int]
    defender_win_rate: float
    defender_win_ci: tuple[float, float]
    you_survival_mean_s: float | None
    you_survival_median_s: float | None
    duration_mean_s: float

    def to_dict(self) -> dict:
        return {
            "n_runs": self.n_runs,
            "outcomes": dict(self.outcomes),
            "defender_win_rate": self.defender_win_rate,
            "defender_win_ci": list(self.defender_win_ci),
            "you_survival_mean_s": self.you_survival_mean_s,
            "you_survival_median_s": self.you_survival_median_s,
            "duration_mean_s": self.duration_mean_s,
        }


def summarize_batch(results: list[RunResult]) -> BatchSummary:
    if not results:
        raise ValueError("cannot summarize an empty batch")
    outcomes = Counter(r.outcome for r in results)
    n = len(results)
    wins = outcomes.get("defenders_win", 0)
    survivals = [r.you_survival_s for r in results if r.you_survival_s is not None]
    return BatchSummary(
        n_runs=n,
        outcomes=dict(sorted(outcomes.items())),
        defender_win_rate=wins / n,
        defender_win_ci=wilson(wins, n),
        you_survival_mean_s=statistics.fmean(survivals) if survivals else None,
        you_survival_median_s=statistics.median(survivals) if survivals else None,
        duration_mean_s=statistics.fmean(r.duration_s for r in results),
    )


def run_batch(
    cfg,
    species_map,
    base_seed: int,
    n_runs: int,
    record_timelines: int = 0,
    *,
    workers: int = 1,
    chunk_size: int | None = None,
    progress_callback=None,
    cancel_event=None,
):
    """Monte Carlo batch (Sprint 3 runner). Returns (results, summary).

    workers=1 runs sequentially in-process; workers>1 uses a process pool.
    Results are identical either way (per-run integer seeds).
    """
    from beastmatch.runner import run_batch_parallel

    results = run_batch_parallel(
        cfg,
        species_map,
        base_seed=base_seed,
        n_runs=n_runs,
        workers=workers,
        chunk_size=chunk_size,
        record_timelines=record_timelines,
        progress_callback=progress_callback,
        cancel_event=cancel_event,
    )
    return results, summarize_batch(results)
