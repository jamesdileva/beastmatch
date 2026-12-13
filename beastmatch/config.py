"""Pydantic schemas: species seeds (with provenance) and scenario configs.

Every stat key is defined exactly once, here (`KNOWN_STAT_KEYS`), per
implementation.md §12 conventions.
"""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Confidence = Literal["low", "med", "high"]

KNOWN_STAT_KEYS = frozenset(
    {
        "mass_kg",
        "hp",
        "flat_armor",
        "pct_reduction",
        "damage_per_hit",
        "attack_rate",
        "reach_m",
        "speed_sprint_mps",
        "footprint_m2",
        "radius_m",
        "surface_area_m2",
        "morale_resolve",
        "p_hit_base",
        "targets_per_hit",
        "climb_factor",
        "ring_layers",
    }
)

# Stats every species YAML must provide (others fall back to defaults).
REQUIRED_STAT_KEYS = frozenset(
    {
        "mass_kg",
        "hp",
        "damage_per_hit",
        "attack_rate",
        "speed_sprint_mps",
        "footprint_m2",
    }
)

AbilityType = Literal["melee", "ranged", "hit_and_run", "sweep", "grapple", "flee_on_morale"]


class StatValue(BaseModel):
    value: float
    unit: str = ""
    source: str | None = None
    confidence: Confidence = "low"
    note: str = ""


class SpeciesAbility(BaseModel):
    type: AbilityType
    # ranged params
    ammo: float | None = None
    mag_size: float | None = None
    reload_s: float | None = None
    effective_range_m: float | None = None
    # hit_and_run params
    dive_time_s: float | None = None
    recover_time_s: float | None = None
    # sweep param
    targets_per_hit: int | None = None


class SpeciesFlags(BaseModel):
    can_climb: bool = False
    can_fly: bool = False


class SpeciesDef(BaseModel):
    """YAML seed shape (implementation.md §3.1), provenance included."""

    model_config = ConfigDict(extra="forbid")

    slug: str
    name: str
    category: str = ""
    icon: str = ""
    stats: dict[str, StatValue]
    flags: SpeciesFlags = Field(default_factory=SpeciesFlags)
    abilities: list[SpeciesAbility] = Field(default_factory=lambda: [SpeciesAbility(type="melee")])

    @model_validator(mode="after")
    def _check_stats(self) -> SpeciesDef:
        unknown = set(self.stats) - KNOWN_STAT_KEYS
        if unknown:
            raise ValueError(f"{self.slug}: unknown stat keys {sorted(unknown)}; known: {sorted(KNOWN_STAT_KEYS)}")
        missing = REQUIRED_STAT_KEYS - set(self.stats)
        if missing:
            raise ValueError(f"{self.slug}: missing required stats {sorted(missing)}")
        return self

    def stat(self, key: str, default: float | None = None) -> float:
        item = self.stats.get(key)
        if item is None:
            if default is None:
                raise KeyError(f"{self.slug} has no stat {key!r}")
            return default
        return float(item.value)


class GroupConfig(BaseModel):
    species: str
    count: int = Field(gt=0)


class SideConfig(BaseModel):
    name: str
    role: Literal["defend", "attack", "neutral"] = "attack"
    include_you: bool = False
    groups: list[GroupConfig] = Field(default_factory=list)


class ArenaConfig(BaseModel):
    size_m: float = 800.0
    spawn_radius_m: float = 300.0
    terrain: str = "open"


class RulesConfig(BaseModel):
    win_condition: Literal["elimination"] = "elimination"
    time_cap_s: float = 1800.0
    attackers_allied: bool = True
    targeting: Literal["nearest", "you_first", "weakest_first"] = "nearest"
    arena: ArenaConfig = Field(default_factory=ArenaConfig)
    preset: Literal["meme_canon", "realistic", "custom"] = "meme_canon"
    aggression_global: float | None = Field(default=None, ge=0.0, le=1.0)
    aggression_overrides: dict[str, float] = Field(default_factory=dict)
    morale_break_threshold: float = Field(default=0.5, gt=0.0, le=1.0)
    arrival_spread: float = Field(default=0.10, ge=0.0, le=1.0, description="Tier A fit parameter (calibrated vs Tier B later).")
    engagement_efficiency: float = Field(default=1.0, gt=0.0, description="Tier A fit parameter multiplying contact slots.")
    target_switch_delay: float = Field(default=0.0, ge=0.0, le=120.0, description="Tier A fit parameter (seconds): how slowly an attacker's target allocation can shift. 0 = instant reallocation.")
    screening_factor: float = Field(default=0.0, ge=0.0, le=1.0, description="Tier A calibration lever: fraction of allocation to 'you' intercepted by defenders at full strength (scaled by defender presence). 0 = v1 behaviour.")
    aerial_targetability: float = Field(default=0.1, ge=0.0, le=1.0, description="Tier A calibration lever: ground-melee hit factor vs flying targets. Fitted 0.1 in Sprint 7/post-v1 calibration (was hard-coded 0.25).")
    allocation_concentration: float = Field(default=0.5, gt=0.0, le=4.0, description="Tier A calibration lever: exponent on target weights. <1 disperses allocation, >1 concentrates it. Fitted 0.5 post-v1 (was 1.0 proportional).")

    @model_validator(mode="after")
    def _check_overrides(self) -> RulesConfig:
        for species, value in self.aggression_overrides.items():
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"aggression override for {species!r} must be in [0, 1], got {value}")
        return self

    @property
    def morale_enabled(self) -> bool:
        return self.preset != "meme_canon"

    def aggression_for(self, species: str) -> float:
        if species in self.aggression_overrides:
            return float(self.aggression_overrides[species])
        if self.aggression_global is not None:
            return float(self.aggression_global)
        return 1.0 if self.preset == "meme_canon" else 0.7


class ScenarioConfig(BaseModel):
    format: str = "meme_pick2"
    rules: RulesConfig = Field(default_factory=RulesConfig)
    sides: list[SideConfig]

    @model_validator(mode="after")
    def _check_sides(self) -> ScenarioConfig:
        if not self.sides:
            raise ValueError("scenario needs at least one side")
        names = [s.name for s in self.sides]
        if len(names) != len(set(names)):
            raise ValueError(f"duplicate side names: {names}")
        if self.format == "meme_pick2" and not self.rules.attackers_allied:
            # Sides are factions in both engines. "Attackers fight each other"
            # must be expressed by splitting attackers into per-species sides;
            # a single multi-species attacker side would silently stay allied.
            attack_species = {g.species for s in self.sides if s.role == "attack" for g in s.groups}
            attack_side_count = sum(1 for s in self.sides if s.role == "attack")
            if attack_side_count == 1 and len(attack_species) > 1:
                raise ValueError(
                    "attackers_allied=false requires splitting attackers into per-species sides "
                    "(each attacker species its own side/faction)"
                )
        return self

    def canonical_json(self) -> str:
        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))

    def config_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()
