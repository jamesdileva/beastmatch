"""RNG discipline: numpy SeedSequence spawning, no global RNG anywhere.

Per-run seeds are integers derived from ``SeedSequence(base).spawn(n)`` so
sequential and future process-pool execution produce identical runs.
"""

from __future__ import annotations

import numpy as np


def run_seeds(base_seed: int, n_runs: int) -> list[int]:
    """Deterministic per-run integer seeds."""
    if n_runs < 0:
        raise ValueError("n_runs must be >= 0")
    children = np.random.SeedSequence(int(base_seed)).spawn(n_runs)
    return [int(child.generate_state(1)[0]) for child in children]


def run_rngs(base_seed: int, n_runs: int) -> list[np.random.Generator]:
    """One independent Generator per run, deterministically spawned."""
    return [np.random.default_rng(seed) for seed in run_seeds(base_seed, n_runs)]
