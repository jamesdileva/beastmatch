"""Shared combat rules used by both tiers (implementation.md §4.2).

Tier A consumes these directly; Tier B (later) must call the same functions
so the two fidelities stay calibrated against each other.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class ResolvedSpecies:
    """Flat numeric view of a SpeciesDef, for the hot sim loop."""

    slug: str
    name: str
    hp: float
    mass_kg: float
    flat_armor: float
    pct_reduction: float
    damage_per_hit: float
    attack_rate: float  # nominal strikes/shots per second (before ability duty cycle)
    effective_attack_rate: float  # after hit_and_run / ranged-reload duty cycle
    reach_m: float
    speed_sprint_mps: float
    footprint_m2: float
    radius_m: float
    surface_area_m2: float
    morale_resolve: float
    p_hit_base: float
    targets_per_hit: int
    climb_factor: float
    ring_layers: int
    can_climb: bool
    can_fly: bool
    is_ranged: bool
    ammo_per_unit: float  # inf if not ranged / unlimited
    mag_size: float
    reload_s: float
    effective_range_m: float
    dive_duty_cycle: float
    dive_time_s: float = 2.0
    recover_time_s: float = 6.0
    abilities: tuple[str, ...] = ()


def effective_damage(dmg: float, flat_armor: float, pct_reduction: float, min_frac: float = 0.05) -> float:
    """Per-hit damage after armor. `min_frac` prevents total immunity."""
    if dmg <= 0:
        return 0.0
    after_flat = max(dmg * min_frac, dmg - flat_armor)
    return after_flat * (1.0 - pct_reduction)


def contact_slots_per_unit(attacker: ResolvedSpecies, target: ResolvedSpecies) -> int:
    """How many `attacker` units can contact one `target` unit at once.

    - Climbers: surface-area packing (rats covering a gorilla).
    - Fliers vs ground: aerial lane capacity over the target's surface.
    - Otherwise: ring packing around the target.
    """
    if attacker.is_ranged:
        return 10**9  # ranged attackers need no contact slot
    if attacker.can_fly and not target.can_fly:
        return max(1, int(target.surface_area_m2 * 0.5 / max(attacker.footprint_m2, 1e-9)))
    if attacker.can_climb and not attacker.can_fly:
        return max(1, int(target.surface_area_m2 * attacker.climb_factor / max(attacker.footprint_m2, 1e-9)))
    ring = 2.0 * math.pi * (target.radius_m + attacker.radius_m)
    per_ring = int(ring / max(2.0 * attacker.radius_m, 1e-9))
    return max(1, per_ring * attacker.ring_layers)


def morale_break_fraction(resolve: float, break_threshold: float) -> float:
    """Casualty fraction at which a cohort routs.

    Monotonic in resolve: steadier animals break later. (The sketch formula
    in implementation.md §4.2, ``threshold * (1 - resolve)``, breaks *earlier*
    for high-resolve animals, so this MVP uses the sanity-preserving form
    and documents the deviation in README.)
    """
    return break_threshold * (0.25 + 0.75 * min(max(resolve, 0.0), 1.0))


def p_hit_modifier(distance_m: float, attacker: ResolvedSpecies, target: ResolvedSpecies, aerial_factor: float = 0.25) -> float:
    """Multiplicative hit-probability modifiers beyond the species base.

    Placeholder models, to be refined by research/calibration sprints:
    - ground melee vs a flyer: prey is only low during part of its cycle;
    - ranged: accuracy falls with range and vs small/fast/flying targets.
    Tier A passes its `aerial_targetability` fit lever as `aerial_factor`;
    Tier B uses the default (its low/high dive gating is geometric).
    """
    modifier = 1.0
    if target.can_fly and not attacker.can_fly and not attacker.is_ranged:
        modifier *= aerial_factor
    if attacker.is_ranged:
        eff = max(attacker.effective_range_m, 1.0)
        modifier *= eff / (eff + 0.5 * max(distance_m, 0.0))
        # small targets are hard to hit with a rifle
        modifier *= min(1.0, max(0.2, math.sqrt(target.footprint_m2) / 0.5))
        if target.can_fly:
            modifier *= 0.6
        if target.speed_sprint_mps > 15.0:
            modifier *= 0.8
    return modifier
