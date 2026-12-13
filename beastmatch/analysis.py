"""Batch aggregation: win rates with Wilson CIs, survival stats."""

from __future__ import annotations

import math
import statistics
from collections import Counter
from dataclasses import dataclass, field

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
    casualty_bands: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "n_runs": self.n_runs,
            "outcomes": dict(self.outcomes),
            "defender_win_rate": self.defender_win_rate,
            "defender_win_ci": list(self.defender_win_ci),
            "you_survival_mean_s": self.you_survival_mean_s,
            "you_survival_median_s": self.you_survival_median_s,
            "duration_mean_s": self.duration_mean_s,
            "casualty_bands": self.casualty_bands,
        }


def _counts_at(result: RunResult, t: float) -> dict[str, int]:
    if t >= result.duration_s:
        return result.final_counts
    counts = result.final_counts
    for snap in result.timeline:
        if snap["t"] <= t:
            counts = snap["counts"]
        else:
            break
    return counts


def casualty_bands(results: list[RunResult], max_points: int = 100) -> list[dict]:
    """Mean committed-alive per cohort over time, from recorded timelines.

    Only runs with timelines contribute. Points are at most `max_points`
    evenly spaced times up to the longest duration; runs that ended
    earlier contribute their final counts (flat extension).
    """
    timed = [r for r in results if r.timeline]
    if not timed:
        return []
    max_t = max(r.duration_s for r in timed)
    if max_t <= 0:
        return []
    step = max(1.0, math.ceil(max_t / max_points))
    points: list[dict] = []
    k = 0
    while True:
        t = k * step
        if t > max_t + 1e-9:
            break
        sums: dict[str, float] = {}
        for r in timed:
            for label, count in _counts_at(r, t).items():
                sums[label] = sums.get(label, 0.0) + count
        mean_counts = {label: round(total / len(timed), 1) for label, total in sorted(sums.items())}
        points.append(
            {
                "t": round(float(t), 1),
                "mean_counts": mean_counts,
                "total_alive": round(sum(mean_counts.values()), 1),
            }
        )
        k += 1
    return points


def summarize_batch(results: list[RunResult], include_casualty_bands: bool = False) -> BatchSummary:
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
        casualty_bands=casualty_bands(results) if include_casualty_bands else [],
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
    include_casualty_bands: bool = False,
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
    return results, summarize_batch(results, include_casualty_bands=include_casualty_bands)
