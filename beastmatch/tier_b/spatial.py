"""Uniform-grid spatial index (Tier B perf spike decision: grid first).

Cell size ~2 m. Rebuilt each tick via argsort of cell ids (O(N log N),
numpy). Neighbour queries iterate the 3x3 block around an agent's cell.
"""

from __future__ import annotations

import numpy as np

from beastmatch.tier_b.world import World

CELL_SIZE = 2.0


class GridIndex:
    def __init__(self, world: World, cell_size: float = CELL_SIZE):
        self.cell = cell_size
        self.half = world.arena_half
        self.gw = int(np.ceil(2 * self.half / cell_size)) + 2
        self.gh = self.gw

    def cell_of(self, x: float, y: float) -> tuple[int, int]:
        cx = int((x + self.half) / self.cell) + 1
        cy = int((y + self.half) / self.cell) + 1
        return min(max(cx, 0), self.gw - 1), min(max(cy, 0), self.gh - 1)

    def build(self, world: World) -> None:
        cx_all = np.clip(((world.x + self.half) / self.cell).astype(np.int32) + 1, 0, self.gw - 1)
        cy_all = np.clip(((world.y + self.half) / self.cell).astype(np.int32) + 1, 0, self.gh - 1)
        self.cell_cx = cx_all
        self.cell_cy = cy_all
        # only living agents occupy the grid (corpses/escaped don't block or repel)
        alive_idx = np.flatnonzero((world.state != 3) & (world.state != 4))
        cell_id = cy_all[alive_idx] * self.gw + cx_all[alive_idx]
        self.cell_id = cell_id
        # order by (cell, side) so targeting scans only enemy-side slices of a cell
        self.n_sides = len(world.side_names)
        combined = cell_id.astype(np.int64) * self.n_sides + world.side_idx[alive_idx].astype(np.int64)
        self.order = alive_idx[np.argsort(combined, kind="stable")]
        comb_counts = np.bincount(combined, minlength=self.gw * self.gh * self.n_sides)
        self.starts_by_side = np.zeros(len(comb_counts) + 1, dtype=np.int64)
        np.cumsum(comb_counts, out=self.starts_by_side[1:])
        counts = np.bincount(cell_id, minlength=self.gw * self.gh)
        self.starts = np.zeros(len(counts) + 1, dtype=np.int64)
        np.cumsum(counts, out=self.starts[1:])
        self.counts_grid = counts.reshape(self.gh, self.gw)
        # per-cell centroids for O(N) separation (vectorized)
        sum_x = np.bincount(cell_id, weights=world.x[alive_idx], minlength=self.gw * self.gh)
        sum_y = np.bincount(cell_id, weights=world.y[alive_idx], minlength=self.gw * self.gh)
        safe = np.maximum(counts, 1)
        self.centroid_x = (sum_x / safe).reshape(self.gh, self.gw)
        self.centroid_y = (sum_y / safe).reshape(self.gh, self.gw)

    def cell_side_range(self, cell_id: int, side_idx: int) -> tuple[int, int]:
        base = cell_id * self.n_sides + side_idx
        return int(self.starts_by_side[base]), int(self.starts_by_side[base + 1])

    def neighbours(self, cx: int, cy: int, ring: int = 1):
        """Yield agent indices in the (2*ring+1)^2 block around cell (cx, cy)."""
        order, gw, gh = self.order, self.gw, self.gh
        for yy in range(max(0, cy - ring), min(gh, cy + ring + 1)):
            base = yy * gw
            for xx in range(max(0, cx - ring), min(gw, cx + ring + 1)):
                start, end = self.cell_side_range(base + xx, 0) if self.n_sides == 1 else (None, None)
                if start is None:
                    # all sides: contiguous combined range for this cell
                    s0, _ = self.cell_side_range(base + xx, 0)
                    _, s1 = self.cell_side_range(base + xx, self.n_sides - 1)
                    start, end = s0, s1
                for idx in order[start:end]:
                    yield int(idx)
