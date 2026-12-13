"""Tier B — spatial agent-based engine (Sprint 5).

Every animal is an agent in numpy struct-of-arrays. Same shared combat
rules as Tier A (`beastmatch.rules`); fully deterministic given a seed.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import numpy as np

from beastmatch.config import ScenarioConfig
from beastmatch.rules import ResolvedSpecies, contact_slots_per_unit
from beastmatch.tier_b.frames import encode_frame
from beastmatch.tier_b.step import _low_mask, step_world
from beastmatch.tier_b.world import DEAD, PASSIVE, CohortInfo, World, build_world

__all__ = ["TierBResult", "TierBSimulator", "tier_b_run", "encode_frame"]

DT_S = 0.1


@dataclass
class TierBResult:
    outcome: str
    duration_s: float
    steps: int
    you_alive: bool
    you_survival_s: float | None
    survivors_by_species: dict[str, int] = field(default_factory=dict)
    dead_by_species: dict[str, int] = field(default_factory=dict)
    final_counts: dict[str, int] = field(default_factory=dict)  # non-dead per cohort label
    mean_step_ms: float = 0.0
    world: World | None = None  # final agent state (invariants/debug)
    last_species: str | None = None
    last_cohort: str | None = None


class TierBSimulator:
    def __init__(self, cfg: ScenarioConfig, species_map: dict[str, ResolvedSpecies]):
        self.cfg = cfg
        self.species_map = species_map

    def _check_end(self, world: World) -> str | None:
        cfg = self.cfg
        you_dead = world.you_idx >= 0 and world.state[world.you_idx] == DEAD
        if cfg.format == "meme_pick2":
            if you_dead:
                return "attackers_win"
            attacker_sides = {i for i, s in enumerate(cfg.sides) if s.role == "attack"}
            if attacker_sides and not np.any(
                (world.state == 1) & np.isin(world.side_idx, list(attacker_sides))  # ACTIVE only (Tier A parity)
            ):
                if any(s.role == "defend" for s in cfg.sides):
                    return "defenders_win"
            return None
        if cfg.format == "ffa":
            present_mask = (world.state == 1) | (world.state == PASSIVE)
            present_idx = np.unique(world.species_idx[present_mask]) if np.any(present_mask) else np.array([], dtype=int)
            present_species = [world.species_list[int(i)].slug for i in present_idx]
            if len(present_species) == 1:
                return f"{present_species[0]}_win"
            if len(present_species) == 0:
                return "no_winner"
            return None
        alive_sides = []
        for idx, side in enumerate(cfg.sides):
            mask = world.side_idx == idx
            if np.any((world.state[mask] == 1) | (world.state[mask] == PASSIVE)):
                alive_sides.append(side.name)
        if len(alive_sides) == 1:
            winner = alive_sides[0]
            if winner == "defenders":
                return "defenders_win"
            if winner == "attackers":
                return "attackers_win"
            return f"{winner}_win"
        if len(alive_sides) == 0:
            return "no_winner"
        return None

    def run(
        self,
        rng: np.random.Generator,
        *,
        max_steps: int | None = None,
        on_frame=None,
        frame_every: int = 1,
    ) -> TierBResult:
        cfg = self.cfg
        world = build_world(cfg, self.species_map, rng)
        slots_matrix = [
            [contact_slots_per_unit(a, t) for t in world.species_list] for a in world.species_list
        ]
        max_ticks = int(math.ceil(cfg.rules.time_cap_s / DT_S)) if max_steps is None else max_steps

        outcome = self._check_end(world)
        you_death_t: float | None = None
        tick = 0
        started = time.perf_counter()
        while outcome is None and tick < max_ticks:
            tick += 1
            step_world(world, cfg, rng, tick, DT_S, slots_matrix)
            t = tick * DT_S
            if world.you_idx >= 0 and world.state[world.you_idx] == DEAD and you_death_t is None:
                you_death_t = t
            if on_frame is not None and tick % frame_every == 0:
                on_frame(encode_frame(world, tick, t, is_low=_low_mask(world)))
            outcome = self._check_end(world)
        elapsed = time.perf_counter() - started
        truncated = outcome is None
        if truncated:
            outcome = "timeout" if max_steps is None or max_ticks >= int(math.ceil(cfg.rules.time_cap_s / DT_S)) else "truncated"
        t = tick * DT_S

        survivors: dict[str, int] = {}
        dead: dict[str, int] = {}
        for cohort in world.cohorts:
            mask = world.cohort_idx == cohort.index
            alive_count = int(np.sum(world.state[mask] != DEAD))
            dead_count = int(np.sum(world.state[mask] == DEAD))
            survivors[cohort.species_slug] = survivors.get(cohort.species_slug, 0) + alive_count
            dead[cohort.species_slug] = dead.get(cohort.species_slug, 0) + dead_count
        final_counts = {
            c.label: int(np.sum((world.cohort_idx == c.index) & (world.state != DEAD))) for c in world.cohorts
        }
        species_alive = [slug for slug, count in survivors.items() if count > 0]
        cohorts_alive = [label for label, count in final_counts.items() if count > 0]
        return TierBResult(
            outcome=outcome,
            duration_s=float(t),
            steps=tick,
            you_alive=bool(world.you_idx >= 0 and world.state[world.you_idx] != DEAD),
            you_survival_s=(you_death_t if you_death_t is not None else (float(t) if world.you_idx >= 0 else None)),
            survivors_by_species=survivors,
            dead_by_species=dead,
            final_counts=final_counts,
            mean_step_ms=(1000.0 * elapsed / tick if tick else 0.0),
            world=world,
            last_species=species_alive[0] if len(species_alive) == 1 else None,
            last_cohort=cohorts_alive[0] if len(cohorts_alive) == 1 else None,
        )


def tier_b_run(
    cfg: ScenarioConfig,
    species_map: dict[str, ResolvedSpecies],
    rng: np.random.Generator,
    *,
    max_steps: int | None = None,
    on_frame=None,
    frame_every: int = 1,
) -> TierBResult:
    return TierBSimulator(cfg, species_map).run(rng, max_steps=max_steps, on_frame=on_frame, frame_every=frame_every)
