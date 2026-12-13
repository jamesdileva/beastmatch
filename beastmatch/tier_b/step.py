"""Tier B per-tick mechanics: targeting, movement, attacks, morale.

Perf design (spike-informed): uniform grid rebuild each tick; retargeting
staggered (1/RETARGET_INTERVAL of agents per tick) with plain-Python
candidate loops over list copies; movement/separation vectorized with
numpy; attack resolution loops only over slot-accepted attackers.
"""

from __future__ import annotations

import numpy as np

from beastmatch.config import ScenarioConfig
from beastmatch.rules import effective_damage, morale_break_fraction, p_hit_modifier
from beastmatch.tier_a import _contact_class
from beastmatch.tier_b.spatial import GridIndex
from beastmatch.tier_b.world import ACTIVE, DEAD, ESCAPED, FLEEING, PASSIVE, World

RETARGET_INTERVAL = 20  # ticks between an agent's target refreshes (~2 s at dt=0.1; valid targets are kept meanwhile)
AGGRO_RANGE_M = 90.0


def _ensure_species_arrays(world: World) -> None:
    if "sp_dmg" in world.extra:
        return
    arr = world.species_idx
    sp_list = world.species_list
    world.extra["sp_dmg"] = np.array([s.damage_per_hit for s in sp_list], dtype=np.float32)[arr]
    world.extra["sp_rate"] = np.array([s.attack_rate for s in sp_list], dtype=np.float32)[arr]
    world.extra["sp_rate_eff"] = np.array([s.effective_attack_rate for s in sp_list], dtype=np.float32)[arr]
    world.extra["sp_p_hit"] = np.array([s.p_hit_base for s in sp_list], dtype=np.float32)[arr]
    world.extra["sp_range"] = np.array([s.effective_range_m for s in sp_list], dtype=np.float32)[arr]
    world.extra["sp_tph"] = np.array([s.targets_per_hit for s in sp_list], dtype=np.int32)[arr]
    world.extra["sp_flyer"] = np.array([s.can_fly for s in sp_list], dtype=bool)[arr]
    world.extra["sp_ranged"] = np.array([s.is_ranged for s in sp_list], dtype=bool)[arr]
    world.extra["dive_time"] = np.array([s.dive_time_s for s in sp_list], dtype=np.float32)[arr]
    world.extra["recover_time"] = np.array([s.recover_time_s for s in sp_list], dtype=np.float32)[arr]


def _low_mask(world: World) -> np.ndarray:
    """True if agent is 'low' (targetable by ground melee): all ground agents,
    plus fliers currently in the dive portion of their cycle."""
    flyer = world.extra["sp_flyer"]
    low = ~flyer.copy()
    if np.any(flyer):
        cycle = world.extra["dive_time"] + world.extra["recover_time"]
        phase = np.mod(world.ability_t, np.maximum(cycle, 1e-9))
        low |= flyer & (phase < world.extra["dive_time"])
    return low


def _retarget(world: World, grid: GridIndex, tick: int, low: np.ndarray, enemy_centroids: np.ndarray, coarse=None) -> None:
    idx_all = np.arange(world.n)
    mask = (world.state == ACTIVE) & (((idx_all + tick) % RETARGET_INTERVAL) == 0)
    # per-side enemy centroid lists (plain floats; NaN sides dropped) - hoisted out of the agent loop
    cents_list = []
    for s in range(len(world.side_names)):
        cx_s, cy_s = float(enemy_centroids[s, 0]), float(enemy_centroids[s, 1])
        cents_list.append(None if (cx_s != cx_s or cy_s != cy_s) else (cx_s, cy_s))
    enemy_by_side = [
        [c for si, c in enumerate(cents_list) if c is not None and si != own] for own in range(len(cents_list))
    ]
    # plain-python lists index far faster than numpy scalars in candidate loops
    lx = world.x.tolist()
    ly = world.y.tolist()
    lstate = world.state.tolist()
    lside = world.side_idx.tolist()
    lfly = world.extra["sp_flyer"].tolist()
    lranged = world.extra["sp_ranged"].tolist()
    llow = low.tolist()
    lcell_x = grid.cell_cx.tolist()
    lcell_y = grid.cell_cy.tolist()
    order, starts, gw, gh, cell = grid.order, grid.starts, grid.gw, grid.gh, grid.cell

    for i_np in np.flatnonzero(mask):
        i = int(i_np)
        sp = world.species_list[world.species_idx[i]]
        aggro = float(sp.effective_range_m) if sp.is_ranged else AGGRO_RANGE_M
        xi, yi = lx[i], ly[i]
        my_side = lside[i]
        # keep a still-valid target (committed chase); refresh only on invalidation.
        # This also avoids the pathological case of thousands of agents searching
        # expanding rings for enemies hundreds of metres away (centroid-seeking
        # movement converges the sides first; acquisition happens at contact).
        cur = int(world.target[i])
        if (
            cur >= 0
            and lside[cur] != my_side
            and lstate[cur] in (ACTIVE, PASSIVE)
            and (lx[cur] - xi) ** 2 + (ly[cur] - yi) ** 2 <= aggro * aggro
        ):
            continue
        if lranged[i]:
            cents = enemy_by_side[my_side]
            if not cents:
                world.target[i] = -1
                continue
            if min((cx_ - xi) ** 2 + (cy_ - yi) ** 2 for cx_, cy_ in cents) > (aggro + 60.0) ** 2:
                world.target[i] = -1
                continue
            max_ring = int(np.ceil(aggro / cell))
            rings = []
            r = 1
            while r <= max_ring:
                rings.append(r)
                r = r * 2 if r < 8 else r + 8
        else:
            # melee acquisition gate: only search when an enemy occupies a nearby
            # coarse (10 m) cell; otherwise seek the enemy centroid and retry later.
            if coarse is not None:
                counts_flat, gw2, coarse_cell, n_cells = coarse
                ccx = min(max(int((xi + world.arena_half) / coarse_cell) + 1, 0), gw2 - 1)
                ccy = min(max(int((yi + world.arena_half) / coarse_cell) + 1, 0), gw2 - 1)
                enemy_near = False
                for eside in range(len(world.side_names)):
                    if eside == my_side:
                        continue
                    base = eside * n_cells
                    for ddy in (-1, 0, 1):
                        for ddx in (-1, 0, 1):
                            gx, gy = ccx + ddx, ccy + ddy
                            if 0 <= gx < gw2 and 0 <= gy < gw2 and counts_flat[base + gy * gw2 + gx] > 0:
                                enemy_near = True
                                break
                        if enemy_near:
                            break
                    if enemy_near:
                        break
                if not enemy_near:
                    world.target[i] = -1
                    continue
            rings = [1, 2]
        cx, cy = lcell_x[i], lcell_y[i]
        can_hit_flyer = lfly[i] or lranged[i]
        best, best_d2 = -1, float("inf")
        for ring in rings:
            border = [(cx + dx, cy - ring) for dx in range(-ring, ring + 1)]
            border += [(cx + dx, cy + ring) for dx in range(-ring, ring + 1)]
            border += [(cx - ring, cy + dy) for dy in range(-ring + 1, ring)]
            border += [(cx + ring, cy + dy) for dy in range(-ring + 1, ring)]
            # scan only enemy-side slices of each border cell (grid is (cell,side)-ordered)
            for eside in range(len(world.side_names)):
                if eside == my_side:
                    continue
                for ccx, ccy in border:
                    if not (0 <= ccx < gw and 0 <= ccy < gh):
                        continue
                    start, end = grid.cell_side_range(ccy * gw + ccx, eside)
                    for pos in range(start, end):
                        j = int(order[pos])
                        if j == i or lstate[j] not in (ACTIVE, PASSIVE):
                            continue
                        if lfly[j] and not can_hit_flyer and not llow[j]:
                            continue
                        d2 = (lx[j] - xi) ** 2 + (ly[j] - yi) ** 2
                        if d2 < best_d2:
                            best, best_d2 = j, float(d2)
                        # melee: first valid enemy found is good enough (swarm acquisition);
                        # exact-nearest only matters for ranged agents (few, long-range)
                        if best >= 0 and not lranged[i]:
                            break
                    if best >= 0 and not lranged[i]:
                        break
                if best >= 0 and not lranged[i]:
                    break
            if best >= 0 and (not lranged[i] or best_d2 <= (ring * cell) ** 2):
                break
        world.target[i] = best


def step_world(world: World, cfg: ScenarioConfig, rng: np.random.Generator, tick: int, dt: float, slots_matrix: list[list[int]]) -> None:
    _ensure_species_arrays(world)
    rules = cfg.rules
    world.ability_t += dt
    low = _low_mask(world)

    alive_present = np.flatnonzero((world.state == ACTIVE) | (world.state == PASSIVE))
    grid = GridIndex(world)
    grid.build(world)

    world.cooldown = np.maximum(world.cooldown - dt, 0.0)

    # side centroids (active/passive) for fallback seeking and fleeing
    n_sides = len(world.side_names)
    cents = np.zeros((n_sides, 2), dtype=np.float64)
    if len(alive_present):
        counts = np.bincount(world.side_idx[alive_present], minlength=n_sides).astype(np.float64)
        sx = np.bincount(world.side_idx[alive_present], weights=world.x[alive_present], minlength=n_sides)
        sy = np.bincount(world.side_idx[alive_present], weights=world.y[alive_present], minlength=n_sides)
        safe = np.maximum(counts, 1)
        cents[:, 0] = sx / safe
        cents[:, 1] = sy / safe
        cents[counts == 0] = np.nan

    # coarse (10 m) per-side occupancy for the melee acquisition gate
    coarse_cell = 10.0
    gw2 = int(np.ceil(2 * world.arena_half / coarse_cell)) + 2
    n_cells2 = gw2 * gw2
    coarse = None
    if len(alive_present):
        ccx = np.clip(((world.x[alive_present] + world.arena_half) / coarse_cell).astype(np.int64) + 1, 0, gw2 - 1)
        ccy = np.clip(((world.y[alive_present] + world.arena_half) / coarse_cell).astype(np.int64) + 1, 0, gw2 - 1)
        combined = world.side_idx[alive_present].astype(np.int64) * n_cells2 + ccy * gw2 + ccx
        coarse_counts = np.bincount(combined, minlength=n_sides * n_cells2)
        coarse = (coarse_counts.tolist(), gw2, coarse_cell, n_cells2)

    _retarget(world, grid, tick, low, cents, coarse=coarse)
    _movement(world, grid, cents, dt)
    _attacks(world, cfg, rng, grid, low, slots_matrix)
    _deaths(world)
    if rules.morale_enabled and tick % 10 == 0:
        _morale(world, cfg)


def _movement(world: World, grid: GridIndex, cents: np.ndarray, dt: float) -> None:
    n_sides = len(world.side_names)
    speed = world.extra["speed"]
    # goal points: valid target position, else nearest other-side centroid
    goal_x = cents[world.side_idx, 0].copy()
    goal_y = cents[world.side_idx, 1].copy()
    if n_sides > 1:
        dx = world.x[:, None] - cents[None, :, 0]
        dy = world.y[:, None] - cents[None, :, 1]
        dist2 = dx * dx + dy * dy
        dist2[np.arange(world.n), world.side_idx] = np.inf
        dist2[np.isnan(dist2)] = np.inf
        nearest_side = np.argmin(dist2, axis=1)
        goal_x = cents[nearest_side, 0]
        goal_y = cents[nearest_side, 1]
    goal_x = np.where(np.isnan(goal_x), world.x, goal_x)
    goal_y = np.where(np.isnan(goal_y), world.y, goal_y)

    t = world.target
    has_t = t >= 0
    if np.any(has_t):
        tt = np.where(has_t, t, 0)
        valid_target = has_t & (world.side_idx[tt] != world.side_idx) & np.isin(world.state[tt], [ACTIVE, PASSIVE])
        goal_x = np.where(valid_target, world.x[tt], goal_x)
        goal_y = np.where(valid_target, world.y[tt], goal_y)

    seek_x = goal_x - world.x
    seek_y = goal_y - world.y
    seek_len = np.hypot(seek_x, seek_y)
    seek_len[seek_len < 1e-9] = 1e-9
    dir_x = seek_x / seek_len
    dir_y = seek_y / seek_len

    # separation: push away from own-cell centroid, scaled by cell occupancy
    cx, cy = grid.cell_cx, grid.cell_cy
    cent_x = grid.centroid_x[cy, cx]
    cent_y = grid.centroid_y[cy, cx]
    occ = grid.counts_grid[cy, cx].astype(np.float32)
    sep_x = world.x - cent_x
    sep_y = world.y - cent_y
    sep_len = np.hypot(sep_x, sep_y)
    sep_len_safe = np.where(sep_len < 1e-6, 1.0, sep_len)
    sep_strength = np.where(occ > 1, np.minimum(occ, 8.0) / 8.0, 0.0) * 0.7

    vx = np.zeros(world.n, dtype=np.float32)
    vy = np.zeros(world.n, dtype=np.float32)
    active = world.state == ACTIVE
    fleeing = world.state == FLEEING
    passive = world.state == PASSIVE

    vx[active] = dir_x[active] * speed[active] + (sep_x[active] / sep_len_safe[active]) * sep_strength[active] * speed[active]
    vy[active] = dir_y[active] * speed[active] + (sep_y[active] / sep_len_safe[active]) * sep_strength[active] * speed[active]
    # fleeing: straight outward from own position (away from centre fight)
    out_len = np.maximum(np.hypot(world.x, world.y), 1e-6)
    vx[fleeing] = (world.x[fleeing] / out_len[fleeing]) * speed[fleeing] + (sep_x[fleeing] / sep_len_safe[fleeing]) * sep_strength[fleeing] * speed[fleeing]
    vy[fleeing] = (world.y[fleeing] / out_len[fleeing]) * speed[fleeing] + (sep_y[fleeing] / sep_len_safe[fleeing]) * sep_strength[fleeing] * speed[fleeing]
    vx[passive] = (sep_x[passive] / sep_len_safe[passive]) * sep_strength[passive] * speed[passive] * 0.3
    vy[passive] = (sep_y[passive] / sep_len_safe[passive]) * sep_strength[passive] * speed[passive] * 0.3

    world.vx = vx.astype(np.float32)
    world.vy = vy.astype(np.float32)
    world.x = world.x + world.vx * dt
    world.y = world.y + world.vy * dt

    # fleeing agents that leave the arena are gone (escaped, not dead)
    escaped = fleeing & ((np.abs(world.x) > world.arena_half + 5) | (np.abs(world.y) > world.arena_half + 5))
    world.state[escaped] = ESCAPED
    world.target[escaped] = -1

    world.x = np.clip(world.x, -world.arena_half, world.arena_half)
    world.y = np.clip(world.y, -world.arena_half, world.arena_half)


def _attacks(world: World, cfg: ScenarioConfig, rng: np.random.Generator, grid: GridIndex, low: np.ndarray, slots_matrix) -> None:
    rules = cfg.rules
    t = world.target
    has_t = t >= 0
    if not np.any(has_t):
        return
    tt = np.where(has_t, t, 0)
    ready_mask = (
        (world.state == ACTIVE)
        & has_t
        & (world.cooldown <= 0)
        & (world.side_idx[tt] != world.side_idx)
        & np.isin(world.state[tt], [ACTIVE, PASSIVE])
    )
    idxs = np.flatnonzero(ready_mask)
    if len(idxs) == 0:
        return

    targets = tt[idxs]
    dist = np.hypot(world.x[targets] - world.x[idxs], world.y[targets] - world.y[idxs])
    ranged = world.extra["sp_ranged"][idxs]
    flyer_a = world.extra["sp_flyer"][idxs]
    flyer_t = world.extra["sp_flyer"][targets]
    reach = world.extra["reach"][idxs] + world.extra["radius"][idxs] + world.extra["radius"][targets] + 0.25
    eligible = np.where(
        ranged,
        (dist <= np.maximum(world.extra["sp_range"][idxs], world.extra["reach"][idxs])) & (world.ammo[idxs] > 0),
        (dist <= reach) & (~flyer_a | low[idxs]) & (~flyer_t | low[targets] | flyer_a | ranged),
    )
    elig_idxs = idxs[eligible]
    if len(elig_idxs) == 0:
        return

    rolls = rng.random(len(elig_idxs))
    slot_counts: dict[tuple[int, str], int] = {}

    for pos, i in enumerate(elig_idxs):
        i = int(i)
        j = int(world.target[i])
        sp_a = world.species_list[world.species_idx[i]]
        sp_t = world.species_list[world.species_idx[j]]
        d = float(np.hypot(world.x[j] - world.x[i], world.y[j] - world.y[i]))

        if not sp_a.is_ranged:
            klass = _contact_class(sp_a, sp_t)
            key = (j, klass)
            if slot_counts.get(key, 0) >= slots_matrix[world.species_idx[i]][world.species_idx[j]] * rules.engagement_efficiency:
                world.cooldown[i] = 0.1  # queued: retry shortly, still jostling at the ring
                continue
            slot_counts[key] = slot_counts.get(key, 0) + 1
        else:
            if world.ammo[i] < 1:
                continue
            world.ammo[i] -= 1

        rate = sp_a.effective_attack_rate if sp_a.is_ranged else sp_a.attack_rate
        world.cooldown[i] = 1.0 / rate if rate > 0 else 0.1

        p_hit = min(max(sp_a.p_hit_base * p_hit_modifier(d, sp_a, sp_t), 0.0), 1.0)
        if rolls[pos] >= p_hit:
            continue
        dmg = effective_damage(sp_a.damage_per_hit, sp_t.flat_armor, sp_t.pct_reduction)
        world.hp[j] -= dmg

        # sweep: splash remaining targets-per-hit onto nearby enemies in reach
        extra = sp_a.targets_per_hit - 1
        if extra > 0:
            cx, cy = int(grid.cell_cx[i]), int(grid.cell_cy[i])
            reach_i = float(world.extra["reach"][i] + world.extra["radius"][i])
            for other in grid.neighbours(cx, cy, ring=1):
                if extra <= 0:
                    break
                if other == j or world.side_idx[other] == world.side_idx[i]:
                    continue
                if world.state[other] not in (ACTIVE, PASSIVE):
                    continue
                od = float(np.hypot(world.x[other] - world.x[i], world.y[other] - world.y[i]))
                if od <= reach_i + float(world.extra["radius"][other]) + 0.25:
                    sp_o = world.species_list[world.species_idx[other]]
                    world.hp[other] -= effective_damage(sp_a.damage_per_hit, sp_o.flat_armor, sp_o.pct_reduction)
                    extra -= 1


def _deaths(world: World) -> None:
    newly = np.flatnonzero((world.hp <= 0) & np.isin(world.state, [ACTIVE, PASSIVE, FLEEING]))
    for i in newly:
        i = int(i)
        world.state[i] = DEAD
        world.target[i] = -1
        world.cohorts[int(world.cohort_idx[i])].dead += 1


def _morale(world: World, cfg: ScenarioConfig) -> None:
    rules = cfg.rules
    you_cohort = int(world.cohort_idx[world.you_idx]) if world.you_idx >= 0 else -1
    by_slug = {s.slug: s for s in world.species_list}
    for cohort in world.cohorts:
        if cohort.index == you_cohort or cohort.committed_initial <= 0:
            continue
        casualty = cohort.dead / cohort.committed_initial
        species = by_slug.get(cohort.species_slug)
        if species is None:
            continue
        if casualty > morale_break_fraction(species.morale_resolve, rules.morale_break_threshold):
            mask = (world.cohort_idx == cohort.index) & (world.state == ACTIVE)
            world.state[mask] = FLEEING
            world.target[mask] = -1
            world.cooldown[mask] = 0.0
