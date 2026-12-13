"""Tier B world: SoA agent arrays + spawn geometry."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from beastmatch.config import ScenarioConfig
from beastmatch.rules import ResolvedSpecies

PASSIVE = 0
ACTIVE = 1
FLEEING = 2
DEAD = 3
ESCAPED = 4


@dataclass
class CohortInfo:
    index: int
    label: str
    side_idx: int
    side_name: str
    role: str
    species_slug: str
    initial: int = 0
    committed_initial: int = 0
    dead: int = 0


@dataclass
class World:
    n: int
    species_list: list[ResolvedSpecies]
    side_names: list[str]
    cohorts: list[CohortInfo]
    x: np.ndarray
    y: np.ndarray
    vx: np.ndarray
    vy: np.ndarray
    hp: np.ndarray
    max_hp: np.ndarray
    species_idx: np.ndarray
    side_idx: np.ndarray
    cohort_idx: np.ndarray
    state: np.ndarray
    target: np.ndarray
    cooldown: np.ndarray
    ammo: np.ndarray
    ability_t: np.ndarray
    you_idx: int = -1
    arena_half: float = 400.0
    extra: dict = field(default_factory=dict)


def build_world(cfg: ScenarioConfig, species_map: dict[str, ResolvedSpecies], rng: np.random.Generator) -> World:
    rules = cfg.rules
    spawn_radius = rules.arena.spawn_radius_m
    half = rules.arena.size_m / 2.0

    species_list: list[ResolvedSpecies] = []
    species_index: dict[str, int] = {}

    def species_id(slug: str) -> int:
        if slug not in species_map:
            raise KeyError(f"unknown species {slug!r}; available: {sorted(species_map)}")
        if slug not in species_index:
            species_index[slug] = len(species_list)
            species_list.append(species_map[slug])
        return species_index[slug]

    # total attackers (for sector allocation on the spawn ring)
    total_attackers = sum(g.count for s in cfg.sides if s.role == "attack" for g in s.groups)

    xs: list[float] = []
    ys: list[float] = []
    species_idx: list[int] = []
    side_idx: list[int] = []
    cohort_idx: list[int] = []
    states: list[int] = []
    cohorts: list[CohortInfo] = []
    ammo_init: list[float] = []
    you_idx = -1

    attack_angle = 0.0

    for s_idx, side in enumerate(cfg.sides):
        is_attack = side.role == "attack"

        def spawn_cohort(slug: str, count: int, *, is_you: bool = False) -> None:
            nonlocal you_idx, attack_angle
            sp = species_map[slug]
            sid = species_id(slug)
            if is_you:
                committed = 1
            else:
                committed = int(rng.binomial(count, rules.aggression_for(slug)))
            # committed agents are chosen by a per-cohort permutation (deterministic given rng)
            committed_flags = np.zeros(count, dtype=bool)
            if committed > 0:
                committed_flags[rng.permutation(count)[:committed]] = True
            cohort = CohortInfo(
                index=len(cohorts),
                label=f"{side.name}:{slug}" if not is_you else f"{side.name}:human(you)",
                side_idx=s_idx,
                side_name=side.name,
                role=side.role,
                species_slug=slug,
                initial=count,
                committed_initial=committed,
            )
            cohorts.append(cohort)

            if is_attack and not is_you:
                sector = (count / total_attackers) * 2.0 * np.pi if total_attackers else 0.0
                start_angle = attack_angle
                attack_angle += sector
            disc_radius = min(35.0, max(1.5, 0.9 * np.sqrt(count) * max(sp.radius_m * 2.0, 0.15))) if not is_attack else 0.0

            for i in range(count):
                if is_attack and not is_you:
                    angle = start_angle + (rng.random() * sector if sector > 0 else 0.0)
                    spread = rules.arrival_spread
                    radius_factor = float(rng.normal(1.0, spread)) if spread > 0 else 1.0
                    radius = max(0.05, radius_factor) * spawn_radius
                    px = radius * np.cos(angle)
                    py = radius * np.sin(angle)
                elif is_you:
                    px, py = 0.0, 0.0
                else:
                    theta = rng.random() * 2.0 * np.pi
                    rr = disc_radius * np.sqrt(rng.random())
                    px = rr * np.cos(theta)
                    py = rr * np.sin(theta)
                if is_you:
                    you_idx = len(xs)
                xs.append(float(px))
                ys.append(float(py))
                species_idx.append(sid)
                side_idx.append(s_idx)
                cohort_idx.append(cohort.index)
                states.append(ACTIVE if committed_flags[i] else PASSIVE)
                ammo_init.append(sp.ammo_per_unit * 1.0 if np.isfinite(sp.ammo_per_unit) else np.inf)

        if side.include_you:
            spawn_cohort("human", 1, is_you=True)
        for group in side.groups:
            spawn_cohort(group.species, group.count)

    n = len(xs)
    species_arr = np.array(species_idx, dtype=np.int32)
    max_hp = np.array([species_list[i].hp for i in species_idx], dtype=np.float32)
    world = World(
        n=n,
        species_list=species_list,
        side_names=[s.name for s in cfg.sides],
        cohorts=cohorts,
        x=np.array(xs, dtype=np.float32),
        y=np.array(ys, dtype=np.float32),
        vx=np.zeros(n, dtype=np.float32),
        vy=np.zeros(n, dtype=np.float32),
        hp=max_hp.copy(),
        max_hp=max_hp,
        species_idx=species_arr,
        side_idx=np.array(side_idx, dtype=np.int32),
        cohort_idx=np.array(cohort_idx, dtype=np.int32),
        state=np.array(states, dtype=np.uint8),
        target=np.full(n, -1, dtype=np.int32),
        cooldown=np.zeros(n, dtype=np.float32),
        ammo=np.array(ammo_init, dtype=np.float32),
        ability_t=np.zeros(n, dtype=np.float32),
        you_idx=you_idx,
        arena_half=half,
    )
    # per-species lookup arrays for vectorized step
    world.extra["speed"] = np.array([s.speed_sprint_mps for s in species_list], dtype=np.float32)[species_arr]
    world.extra["radius"] = np.array([s.radius_m for s in species_list], dtype=np.float32)[species_arr]
    world.extra["reach"] = np.array([s.reach_m for s in species_list], dtype=np.float32)[species_arr]
    return world
