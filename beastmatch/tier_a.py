"""Tier A — cohort-level statistical simulator (fast, no spatial layout).

One tick (dt = 0.25 s):
  1. attackers advance from the spawn ring toward the centre;
  2. each cohort splits its committed strength across eligible enemies
     (targeting doctrine), capped by shared engagement-slot capacity;
  3. hits are Poisson/normal-sampled and resolved through the shared rules
     (armor, targets-per-hit overkill cap, morale).

Damage within a tick is resolved simultaneously: all engagements are
computed from tick-start state, then applied together, so cohort listing
order grants no first-strike advantage. Defenders stand at the centre;
attackers must arrive before melee contact (ranged cohorts can fire
from range).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from beastmatch.config import ScenarioConfig
from beastmatch.rules import ResolvedSpecies, contact_slots_per_unit, effective_damage, morale_break_fraction, p_hit_modifier

DT_S = 0.25
SUPPORTED_FORMATS = {"meme_pick2", "1v1", "teams", "ffa", "custom"}


@dataclass
class Cohort:
    species: ResolvedSpecies
    side_idx: int
    side_name: str
    role: str
    label: str
    is_you: bool = False
    initial_count: int = 0
    committed_initial: int = 0
    committed_alive: int = 0
    passive: int = 0  # never committed (aggression roll); not a threat
    routed: int = 0  # morale-broken; alive but out of the fight
    dead: int = 0
    distance_m: float = 0.0  # distance to arena centre (defenders sit at 0)
    front_hp_remaining: float = 0.0  # focus-fire: HP left on the current victim
    ammo_remaining: float = math.inf
    alloc_prev: dict[int, float] = field(default_factory=dict)  # smoothed target shares (target_switch_delay)

    @property
    def alive(self) -> int:
        return self.committed_alive + self.passive + self.routed

    @property
    def active(self) -> bool:
        return self.committed_alive > 0


@dataclass
class RunResult:
    outcome: str
    duration_s: float
    you_alive: bool
    you_survival_s: float | None
    survivors_by_species: dict[str, int] = field(default_factory=dict)
    dead_by_species: dict[str, int] = field(default_factory=dict)
    final_counts: dict[str, int] = field(default_factory=dict)  # committed alive, by cohort label
    timeline: list[dict] = field(default_factory=list)  # sampled every ~1 s
    last_species: str | None = None  # sole species with survivors at end (FFA reporting)
    last_cohort: str | None = None  # sole cohort with committed-alive units at end


def _contact_class(attacker: ResolvedSpecies, target: ResolvedSpecies) -> str:
    """Physical resource a contact consumes: aerial lane, climbable surface, or ring perimeter."""
    if attacker.is_ranged:
        return "ranged"
    if attacker.can_fly and not target.can_fly:
        return "aerial"
    if attacker.can_climb and not attacker.can_fly:
        return "climb"
    return "ring"


def _sample_hits(rng: np.random.Generator, lam: float) -> int:
    if lam <= 0.0:
        return 0
    if lam < 50.0:
        return int(rng.poisson(lam))
    return max(0, int(round(rng.normal(lam, math.sqrt(lam)))))


def _apply_damage(target: Cohort, total_damage: float, max_kills: int) -> int:
    """Apply pooled tick damage focus-fire style; kills capped at `max_kills`.

    `max_kills` is the sum over attackers of hits * targets_per_hit.
    Damage beyond killing that many units is wasted (overkill) — this is
    what stops one lion deleting thousands of rats. Pooling per tick makes
    resolution commutative: attacker listing order cannot change who
    "softens" a victim first. Damage short of a kill accumulates on the
    front victim across ticks.
    """
    if max_kills <= 0 or total_damage <= 0.0 or target.committed_alive <= 0:
        return 0
    remaining = total_damage
    kills = 0
    while remaining > 1e-12 and kills < max_kills and target.committed_alive > 0:
        front = target.front_hp_remaining if target.front_hp_remaining > 0 else target.species.hp
        if remaining >= front:
            remaining -= front
            kills += 1
            target.committed_alive -= 1
            target.dead += 1
            target.front_hp_remaining = target.species.hp
        else:
            target.front_hp_remaining = front - remaining
            remaining = 0.0
    if target.committed_alive == 0:
        target.front_hp_remaining = target.species.hp
    return kills


class TierASimulator:
    def __init__(self, cfg: ScenarioConfig, species_map: dict[str, ResolvedSpecies]):
        if cfg.format not in SUPPORTED_FORMATS:
            raise ValueError(f"unsupported format {cfg.format!r}; supported: {sorted(SUPPORTED_FORMATS)}")
        self.cfg = cfg
        self.species_map = species_map

    # -- setup ------------------------------------------------------------

    def _resolved(self, slug: str) -> ResolvedSpecies:
        try:
            return self.species_map[slug]
        except KeyError:
            raise KeyError(f"unknown species {slug!r}; available: {sorted(self.species_map)}") from None

    def _init_cohorts(self, rng: np.random.Generator) -> list[Cohort]:
        rules = self.cfg.rules
        cohorts: list[Cohort] = []
        label_counts: dict[str, int] = {}

        def make_label(side_name: str, slug: str) -> str:
            base = f"{side_name}:{slug}"
            seen = label_counts.get(base, 0)
            label_counts[base] = seen + 1
            return base if seen == 0 else f"{base}#{seen + 1}"

        for side_idx, side in enumerate(self.cfg.sides):
            is_attack_side = side.role == "attack"
            if side.include_you:
                human = self._resolved("human")
                cohorts.append(
                    Cohort(
                        species=human,
                        side_idx=side_idx,
                        side_name=side.name,
                        role=side.role,
                        label=make_label(side.name, "human"),
                        is_you=True,
                        initial_count=1,
                        committed_initial=1,
                        committed_alive=1,
                        front_hp_remaining=human.hp,
                    )
                )
            for group in side.groups:
                species = self._resolved(group.species)
                aggression = rules.aggression_for(group.species)
                committed = int(rng.binomial(group.count, aggression)) if group.count > 0 else 0
                if is_attack_side:
                    spread = rules.arrival_spread
                    factor = float(rng.normal(1.0, spread)) if spread > 0 else 1.0
                    distance = max(0.0, rules.arena.spawn_radius_m * max(factor, 0.05))
                else:
                    distance = 0.0
                ammo = species.ammo_per_unit * committed if math.isfinite(species.ammo_per_unit) else math.inf
                cohorts.append(
                    Cohort(
                        species=species,
                        side_idx=side_idx,
                        side_name=side.name,
                        role=side.role,
                        label=make_label(side.name, group.species),
                        initial_count=group.count,
                        committed_initial=committed,
                        committed_alive=committed,
                        passive=group.count - committed,
                        distance_m=distance,
                        front_hp_remaining=species.hp,
                        ammo_remaining=ammo,
                    )
                )
        return cohorts

    # -- win checks ---------------------------------------------------------

    def _check_end(self, cohorts: list[Cohort]) -> str | None:
        cfg = self.cfg
        side_names = [s.name for s in cfg.sides]
        you = next((c for c in cohorts if c.is_you), None)

        if cfg.format == "meme_pick2":
            if you is not None and not you.active:
                return "attackers_win"
            attacker_sides = {i for i, s in enumerate(cfg.sides) if s.role == "attack"}
            if attacker_sides and all(not c.active for c in cohorts if c.side_idx in attacker_sides):
                # Only a defenders_win if there is a defending side holding the field.
                if any(s.role == "defend" for s in cfg.sides):
                    return "defenders_win"
            return None

        if cfg.format == "ffa":
            present = {c.species.slug for c in cohorts if c.active}
            if len(present) == 1:
                return f"{next(iter(present))}_win"
            if len(present) == 0:
                return "no_winner"
            return None

        alive_sides = []
        for idx, name in enumerate(side_names):
            if any(c.active for c in cohorts if c.side_idx == idx):
                alive_sides.append(name)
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

    # -- one tick -----------------------------------------------------------

    def _target_weight(
        self, attacker: Cohort, target: Cohort, doctrine: str, presence_by_side: dict[int, float] | None = None
    ) -> float:
        weight = max(target.committed_alive, 0) * target.species.surface_area_m2
        if attacker.role == "attack" and target.is_you and doctrine == "you_first":
            weight *= 20.0  # placeholder doctrine: most attackers mob 'you'
        if target.is_you and presence_by_side is not None and self.cfg.rules.screening_factor > 0:
            # defenders intercept a fraction of the pressure on 'you', scaled by
            # how much of the defending side is still standing
            weight *= 1.0 - self.cfg.rules.screening_factor * presence_by_side.get(target.side_idx, 0.0)
        return max(weight, 1e-9)

    def _run_tick(self, cohorts: list[Cohort], slots_matrix: list[list[int]], rng: np.random.Generator, dt: float) -> None:
        rules = self.cfg.rules
        # 1. arrivals
        for c in cohorts:
            if c.distance_m > 0 and c.active:
                c.distance_m = max(0.0, c.distance_m - c.species.speed_sprint_mps * dt)

        # Slot occupancy per target, tracked per contact *class* as a consumed
        # fraction of that class's capacity: climbers use surface area, ring
        # attackers use perimeter, fliers use time-sliced dive lanes. These
        # are separate physical resources — rats covering a lion must not
        # block hawks diving on it (and vice versa).
        occupancy: dict[tuple[int, str], float] = {}
        pending_damage: dict[int, tuple[Cohort, float, int]] = {}  # id(target) -> (target, damage, max_kills)

        # defender presence per side for the screening lever (recomputed per tick)
        presence_by_side: dict[int, float] = {}
        if rules.screening_factor > 0:
            for s_idx in range(len(self.cfg.sides)):
                side_cohorts = [c for c in cohorts if c.side_idx == s_idx and not c.is_you]
                initial = sum(c.committed_initial for c in side_cohorts)
                alive = sum(c.committed_alive for c in side_cohorts)
                presence_by_side[s_idx] = (alive / initial) if initial > 0 else 0.0

        # 2. each cohort attacks its enemies
        for a_idx, attacker in enumerate(cohorts):
            if not attacker.active:
                continue
            a_species = attacker.species
            if a_species.effective_attack_rate <= 0 or a_species.damage_per_hit <= 0:
                continue
            if a_species.is_ranged and attacker.ammo_remaining <= 0:
                continue

            candidates: list[tuple[Cohort, int, float, float]] = []  # target, idx, separation, weight
            for t_idx, target in enumerate(cohorts):
                if target.side_idx == attacker.side_idx or not target.active:
                    continue
                separation = max(attacker.distance_m, target.distance_m)
                if a_species.is_ranged:
                    if separation > max(a_species.effective_range_m, a_species.reach_m):
                        continue
                else:
                    contact_range = a_species.reach_m + a_species.radius_m + target.species.radius_m + 1.0
                    if separation > contact_range:
                        continue
                weight = self._target_weight(attacker, target, rules.targeting, presence_by_side)
                if rules.allocation_concentration != 1.0:
                    weight = weight**rules.allocation_concentration
                candidates.append((target, t_idx, separation, weight))

            if not candidates:
                continue
            if attacker.role == "attack" and rules.targeting == "weakest_first":
                # focus the single weakest (least front-HP) eligible target
                candidates.sort(key=lambda item: (item[0].front_hp_remaining, item[1]))
                candidates = candidates[:1]

            # target-switch smoothing (fit parameter): allocation shares chase the
            # desired proportional split with time constant `target_switch_delay`
            # instead of jumping instantly when targets arrive/die.
            delay = rules.target_switch_delay
            if delay > 0 and len(candidates) > 1:
                total_w = sum(item[3] for item in candidates)
                if total_w > 0:
                    alpha = 1.0 - math.exp(-dt / delay)
                    blended: dict[int, float] = {}
                    for _t, t_idx0, _s, w0 in candidates:
                        desired = w0 / total_w
                        blended[t_idx0] = (1.0 - alpha) * attacker.alloc_prev.get(t_idx0, desired) + alpha * desired
                    norm = sum(blended.values())
                    if norm > 0:
                        blended = {k: v / norm for k, v in blended.items()}
                        attacker.alloc_prev = dict(blended)
                        candidates = [(t0, i0, s0, blended[i0] * total_w) for t0, i0, s0, _w in candidates]

            # proportional allocation with slot caps + greedy reallocation of leftovers
            candidates.sort(key=lambda item: (-item[3], item[2], item[1]))
            remaining = float(attacker.committed_alive)
            remaining_weight = sum(item[3] for item in candidates)
            for target, t_idx, separation, weight in candidates:
                if remaining <= 1e-9 or target.committed_alive <= 0:
                    break
                contact_class = _contact_class(a_species, target.species)
                if a_species.is_ranged:
                    slot_cap = remaining  # no contact constraint
                else:
                    per_unit = slots_matrix[a_idx][t_idx]
                    capacity_units = per_unit * target.committed_alive * rules.engagement_efficiency
                    free_fraction = max(0.0, 1.0 - occupancy.get((id(target), contact_class), 0.0))
                    slot_cap = free_fraction * capacity_units
                share = weight / remaining_weight if remaining_weight > 0 else 0.0
                desired = remaining * share
                contacts = min(remaining, slot_cap, max(desired, 0.0)) if remaining_weight > weight else min(remaining, slot_cap)
                if contacts <= 1e-12:
                    remaining_weight -= weight
                    continue
                if not a_species.is_ranged:
                    denom = slots_matrix[a_idx][t_idx] * target.committed_alive
                    if denom > 0:
                        key = (id(target), contact_class)
                        occupancy[key] = occupancy.get(key, 0.0) + contacts / denom
                remaining -= contacts
                remaining_weight -= weight

                attempts = contacts * a_species.effective_attack_rate * dt
                if a_species.is_ranged and math.isfinite(attacker.ammo_remaining):
                    attempts = min(attempts, attacker.ammo_remaining)
                    if attempts <= 0:
                        continue
                    attacker.ammo_remaining -= attempts
                p_hit = a_species.p_hit_base * p_hit_modifier(
                    separation, a_species, target.species, aerial_factor=rules.aerial_targetability
                )
                p_hit = min(max(p_hit, 0.0), 1.0)
                hits = _sample_hits(rng, attempts * p_hit)
                if hits <= 0:
                    continue
                dmg_each = effective_damage(a_species.damage_per_hit, target.species.flat_armor, target.species.pct_reduction)
                key = id(target)
                prev_target, prev_damage, prev_kills = pending_damage.get(key, (target, 0.0, 0))
                pending_damage[key] = (prev_target, prev_damage + hits * dmg_each, prev_kills + hits * a_species.targets_per_hit)

        # simultaneous resolution: apply each target's pooled tick damage once
        for target, total_damage, max_kills in pending_damage.values():
            _apply_damage(target, total_damage, max_kills)

        # 3. morale
        if rules.morale_enabled:
            for c in cohorts:
                if c.is_you or not c.active or c.committed_initial <= 0:
                    continue
                casualty_frac = c.dead / c.committed_initial
                if casualty_frac > morale_break_fraction(c.species.morale_resolve, rules.morale_break_threshold):
                    c.routed += c.committed_alive
                    c.committed_alive = 0
                    c.front_hp_remaining = c.species.hp

    # -- run ------------------------------------------------------------------

    def run(self, rng: np.random.Generator, record_timeline: bool = True) -> RunResult:
        rules = self.cfg.rules
        cohorts = self._init_cohorts(rng)
        you = next((c for c in cohorts if c.is_you), None)

        slots_matrix: list[list[int]] = [
            [contact_slots_per_unit(a.species, t.species) for t in cohorts] for a in cohorts
        ]

        def snapshot(t: float) -> dict:
            return {
                "t": t,
                "counts": {c.label: c.committed_alive for c in cohorts},
                "you_hp_frac": (you.front_hp_remaining / you.species.hp if you and you.active else 0.0) if you else None,
            }

        timeline: list[dict] = [snapshot(0.0)] if record_timeline else []
        next_sample = 1.0
        outcome = self._check_end(cohorts)
        t = 0.0
        you_death_t: float | None = None
        max_ticks = int(math.ceil(rules.time_cap_s / DT_S))

        tick = 0
        while outcome is None and tick < max_ticks:
            tick += 1
            t = tick * DT_S
            self._run_tick(cohorts, slots_matrix, rng, DT_S)
            if you is not None and not you.active and you_death_t is None:
                you_death_t = t
            if record_timeline and t >= next_sample:
                timeline.append(snapshot(t))
                next_sample += 1.0
            outcome = self._check_end(cohorts)

        if outcome is None:
            outcome = "timeout"
            t = rules.time_cap_s

        survivors: dict[str, int] = {}
        dead: dict[str, int] = {}
        for c in cohorts:
            survivors[c.species.slug] = survivors.get(c.species.slug, 0) + c.alive
            dead[c.species.slug] = dead.get(c.species.slug, 0) + c.dead

        species_alive = [slug for slug, count in survivors.items() if count > 0]
        cohorts_alive = [c.label for c in cohorts if c.committed_alive > 0]
        return RunResult(
            outcome=outcome,
            duration_s=float(t),
            you_alive=bool(you and you.active),
            you_survival_s=(you_death_t if you_death_t is not None else (float(t) if you else None)),
            survivors_by_species=survivors,
            dead_by_species=dead,
            final_counts={c.label: c.committed_alive for c in cohorts},
            timeline=timeline,
            last_species=species_alive[0] if len(species_alive) == 1 else None,
            last_cohort=cohorts_alive[0] if len(cohorts_alive) == 1 else None,
        )


def tier_a_run(
    cfg: ScenarioConfig,
    species_map: dict[str, ResolvedSpecies],
    rng: np.random.Generator,
    record_timeline: bool = True,
) -> RunResult:
    return TierASimulator(cfg, species_map).run(rng, record_timeline=record_timeline)
