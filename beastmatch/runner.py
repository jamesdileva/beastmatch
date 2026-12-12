"""Process-pool Monte Carlo runner (Sprint 3).

Design invariants:
- Per-run seeds are precomputed integers (``run_seeds``), so results are
  bit-identical for any worker count / chunk size — parallel ≡ sequential.
- Workers import only the pure engine (`beastmatch.tier_a`, config, rules);
  payloads are plain picklable objects (ScenarioConfig, species map, seeds).
- Chunks are reassembled in submission order regardless of finish order.
- Cancellation is cooperative: a threading.Event checked between chunks
  (in-process) — pending futures are cancelled, running chunks finish out.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable

import numpy as np

from beastmatch.config import ScenarioConfig
from beastmatch.rng import run_seeds
from beastmatch.rules import ResolvedSpecies
from beastmatch.tier_a import RunResult, tier_a_run

ProgressCallback = Callable[[int, int], None]


class BatchCancelled(Exception):
    """Raised when a batch is cancelled via the cancel event / KeyboardInterrupt.

    Carries any already-completed results (`partial_results`, run-index
    ordered for the completed prefix chunks) so callers can persist a
    partial summary instead of losing finished work.
    """

    def __init__(self, message: str = "batch cancelled", partial_results: list[RunResult] | None = None):
        super().__init__(message)
        self.partial_results: list[RunResult] = partial_results or []


def auto_workers() -> int:
    return max(1, (os.cpu_count() or 2) - 1)


def chunk_indices(n: int, chunk_size: int) -> list[tuple[int, int]]:
    """Half-open [start, stop) ranges covering [0, n) exactly once."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be > 0")
    return [(start, min(start + chunk_size, n)) for start in range(0, n, chunk_size)]


def default_chunk_size(n_runs: int, workers: int) -> int:
    if n_runs <= 0:
        return 1
    return max(5, -(-n_runs // max(1, workers * 4)))  # ceil division, ~4 chunks/worker


def run_chunk_worker(payload: tuple) -> list[RunResult]:
    """Top-level worker: picklable, spawn-safe (Windows)."""
    cfg, species_map, seeds, record_flags = payload
    results = []
    for seed, record in zip(seeds, record_flags, strict=True):
        results.append(tier_a_run(cfg, species_map, np.random.default_rng(seed), record_timeline=record))
    return results


def _check_cancel(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise BatchCancelled("batch cancelled")


def run_batch_parallel(
    cfg: ScenarioConfig,
    species_map: dict[str, ResolvedSpecies],
    *,
    base_seed: int,
    n_runs: int,
    workers: int = 1,
    chunk_size: int | None = None,
    record_timelines: int = 0,
    progress_callback: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> list[RunResult]:
    """Run n_runs Monte Carlo trials; results ordered by run index."""
    if n_runs < 0:
        raise ValueError("n_runs must be >= 0")
    if workers < 1:
        raise ValueError("workers must be >= 1 (use auto_workers() for CPU-based default)")
    _check_cancel(cancel_event)
    if n_runs == 0:
        return []

    seeds = run_seeds(base_seed, n_runs)
    size = chunk_size or default_chunk_size(n_runs, workers)
    payloads = []
    for start, stop in chunk_indices(n_runs, size):
        flags = [idx < record_timelines for idx in range(start, stop)]
        payloads.append((cfg, species_map, seeds[start:stop], flags))

    # Sequential path (also used for tiny batches where spawning dominates)
    if workers <= 1 or len(payloads) <= 1:
        results: list[RunResult] = []
        done = 0
        try:
            for payload in payloads:
                _check_cancel(cancel_event)
                chunk_results = run_chunk_worker(payload)
                results.extend(chunk_results)
                done += len(chunk_results)
                if progress_callback:
                    progress_callback(done, n_runs)
        except BatchCancelled as exc:
            exc.partial_results = list(results)
            raise
        return results

    from concurrent.futures import ProcessPoolExecutor, as_completed

    by_chunk: list[list[RunResult] | None] = [None] * len(payloads)
    completed = 0
    executor = ProcessPoolExecutor(max_workers=workers)
    cancelled = False
    try:
        futures = {executor.submit(run_chunk_worker, payload): idx for idx, payload in enumerate(payloads)}
        for future in as_completed(futures):
            _check_cancel(cancel_event)
            idx = futures[future]
            chunk_results = future.result()
            by_chunk[idx] = chunk_results
            completed += len(chunk_results)
            if progress_callback:
                progress_callback(completed, n_runs)
    except (BatchCancelled, KeyboardInterrupt) as exc:
        cancelled = True
        for future in futures:
            future.cancel()
        partial: list[RunResult] = []
        for chunk_results in by_chunk:
            if chunk_results:
                partial.extend(chunk_results)
        if isinstance(exc, BatchCancelled):
            exc.partial_results = partial
            raise
        raise BatchCancelled("batch cancelled (interrupted)", partial_results=partial) from exc
    finally:
        executor.shutdown(wait=not cancelled, cancel_futures=cancelled)

    results = []
    for chunk_results in by_chunk:
        assert chunk_results is not None  # all chunks completed on success path
        results.extend(chunk_results)
    return results
