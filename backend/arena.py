"""Steppable Tier B session for the Live Arena (Sprint 6).

Wraps one deterministic simulation with periodic keyframe snapshots
(world deep-copy + RNG state) so the WebSocket layer can pause, change
speed, and seek/scrub: backward seeks restore the nearest keyframe and
fast-forward silently to the target tick.
"""

from __future__ import annotations

import copy

import numpy as np

from beastmatch.config import ScenarioConfig
from beastmatch.rules import ResolvedSpecies, contact_slots_per_unit
from beastmatch.tier_b import DT_S, TierBSimulator
from beastmatch.tier_b.frames import encode_frame
from beastmatch.tier_b.step import _ensure_species_arrays, _low_mask, step_world
from beastmatch.tier_b.world import DEAD, ESCAPED, World, build_world

KEYFRAME_EVERY_TICKS = 100  # 10 sim-seconds of memory per keyframe


class ArenaSession:
    def __init__(self, cfg: ScenarioConfig, species_map: dict[str, ResolvedSpecies], seed: int):
        self.cfg = cfg
        self.rng = np.random.default_rng(int(seed))
        self.world: World = build_world(cfg, species_map, self.rng)
        _ensure_species_arrays(self.world)
        self._sim = TierBSimulator(cfg, species_map)
        self._slots = [[contact_slots_per_unit(a, t) for t in self.world.species_list] for a in self.world.species_list]
        self.tick = 0
        self.outcome: str | None = self._sim._check_end(self.world)
        self._you_dead_announced = False
        self._keyframes: list[tuple[int, World, object]] = [self._snapshot()]

    # -- snapshots ---------------------------------------------------------

    def _snapshot(self):
        return (self.tick, copy.deepcopy(self.world), copy.deepcopy(self.rng.bit_generator.state))

    def _restore(self, snapshot) -> None:
        _tick, world, rng_state = snapshot
        self.world = copy.deepcopy(world)
        self.rng.bit_generator.state = copy.deepcopy(rng_state)
        self.tick = _tick
        self.outcome = self._sim._check_end(self.world)
        self._you_dead_announced = self.world.you_idx >= 0 and self.world.state[self.world.you_idx] == DEAD

    # -- stepping ------------------------------------------------------------

    @property
    def t(self) -> float:
        return self.tick * DT_S

    @property
    def ended(self) -> bool:
        return self.outcome is not None

    def step_once(self, events: list[dict] | None = None) -> bool:
        if self.ended:
            return False
        before_dead = [c.dead for c in self.world.cohorts]
        step_world(self.world, self.cfg, self.rng, self.tick + 1, DT_S, self._slots)
        self.tick += 1
        if events is not None:
            for cohort, was in zip(self.world.cohorts, before_dead):
                gained = cohort.dead - was
                if gained > 0:
                    events.append({"event": "deaths", "species": cohort.species_slug, "count": gained, "t": self.t})
            if (
                not self._you_dead_announced
                and self.world.you_idx >= 0
                and self.world.state[self.world.you_idx] == DEAD
            ):
                self._you_dead_announced = True
                events.append({"event": "you_dead", "t": self.t})
        if self.tick % KEYFRAME_EVERY_TICKS == 0:
            self._keyframes.append(self._snapshot())
        self.outcome = self._sim._check_end(self.world)
        return True

    def advance(self, steps: int) -> list[dict]:
        events: list[dict] = []
        for _ in range(max(0, steps)):
            if not self.step_once(events):
                break
        return events

    def seek(self, t: float) -> None:
        target_tick = max(0, int(round(float(t) / DT_S)))
        if target_tick < self.tick:
            candidates = [snap for snap in self._keyframes if snap[0] <= target_tick]
            if candidates:
                self._restore(candidates[-1])
        while self.tick < target_tick and not self.ended:
            self.step_once()

    # -- wire payloads ---------------------------------------------------------

    def frame_bytes(self) -> bytes:
        return encode_frame(self.world, self.tick, self.t, is_low=_low_mask(self.world))

    def stats(self) -> dict:
        world = self.world
        present = (world.state != DEAD) & (world.state != ESCAPED)
        side_counts = {
            name: int(np.sum(present & (world.side_idx == idx))) for idx, name in enumerate(world.side_names)
        }
        you_hp_pct = None
        if world.you_idx >= 0:
            you_hp_pct = float(world.hp[world.you_idx] / max(world.max_hp[world.you_idx], 1e-9) * 100.0)
        return {
            "type": "stats",
            "t": self.t,
            "tick": self.tick,
            "ended": self.ended,
            "outcome": self.outcome,
            "you_hp_pct": you_hp_pct,
            "you_alive": bool(world.you_idx >= 0 and world.state[world.you_idx] != DEAD),
            "side_counts": side_counts,
            "alive_total": int(np.sum(present)),
        }
