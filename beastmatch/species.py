"""Species seed loading: YAML in data/species/*.yaml -> resolved stats."""

from __future__ import annotations

import math
import os
from pathlib import Path

import yaml

from beastmatch.config import SpeciesDef
from beastmatch.rules import ResolvedSpecies


def default_species_dir() -> Path:
    env = os.environ.get("BEASTMATCH_DATA_DIR")
    if env:
        candidate = Path(env) / "species"
        if candidate.is_dir():
            return candidate
        return Path(env)
    # package lives at <repo>/beastmatch/, seed data at <repo>/data/species/
    return Path(__file__).resolve().parent.parent / "data" / "species"


def load_species_defs(species_dir: Path | None = None) -> dict[str, SpeciesDef]:
    directory = species_dir or default_species_dir()
    if not directory.is_dir():
        raise FileNotFoundError(f"species data directory not found: {directory}")
    defs: dict[str, SpeciesDef] = {}
    for path in sorted(directory.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        species = SpeciesDef.model_validate(raw)
        if species.slug in defs:
            raise ValueError(f"duplicate species slug {species.slug!r} ({path})")
        defs[species.slug] = species
    if not defs:
        raise ValueError(f"no species YAML files in {directory}")
    return defs


def resolve_species(species: SpeciesDef) -> ResolvedSpecies:
    """Flatten one seed definition into hot-loop numerics, applying abilities."""
    footprint = species.stat("footprint_m2")
    radius = species.stat("radius_m", default=math.sqrt(footprint / math.pi))
    surface = species.stat("surface_area_m2", default=footprint * 8.0)

    nominal_rate = species.stat("attack_rate")
    effective_rate = nominal_rate
    is_ranged = False
    ammo = math.inf
    mag_size = 0.0
    reload_s = 0.0
    effective_range_m = 0.0
    dive_duty_cycle = 1.0
    dive_time_s = 2.0
    recover_time_s = 6.0
    targets_per_hit = int(species.stat("targets_per_hit", default=1))

    for ability in species.abilities:
        if ability.type == "ranged":
            is_ranged = True
            ammo = float(ability.ammo) if ability.ammo is not None else math.inf
            mag_size = float(ability.mag_size) if ability.mag_size is not None else 10.0
            reload_s = float(ability.reload_s or 0.0)
            effective_range_m = float(ability.effective_range_m or 400.0)
            if nominal_rate > 0 and mag_size > 0:
                # cyclic rate: burst at nominal rate, then reload pause
                effective_rate = mag_size / (mag_size / nominal_rate + reload_s)
        elif ability.type == "hit_and_run":
            dive = float(ability.dive_time_s or 2.0)
            recover = float(ability.recover_time_s or 8.0)
            dive_time_s = dive
            recover_time_s = recover
            dive_duty_cycle = dive / max(dive + recover, 1e-9)
            effective_rate = nominal_rate * dive_duty_cycle
        elif ability.type == "sweep":
            if ability.targets_per_hit is not None:
                targets_per_hit = int(ability.targets_per_hit)
        # melee / grapple / flee_on_morale: no Tier A numeric effect yet

    return ResolvedSpecies(
        slug=species.slug,
        name=species.name,
        hp=species.stat("hp"),
        mass_kg=species.stat("mass_kg"),
        flat_armor=species.stat("flat_armor", default=0.0),
        pct_reduction=species.stat("pct_reduction", default=0.0),
        damage_per_hit=species.stat("damage_per_hit"),
        attack_rate=nominal_rate,
        effective_attack_rate=effective_rate,
        reach_m=species.stat("reach_m", default=0.5),
        speed_sprint_mps=species.stat("speed_sprint_mps"),
        footprint_m2=footprint,
        radius_m=radius,
        surface_area_m2=surface,
        morale_resolve=species.stat("morale_resolve", default=0.5),
        p_hit_base=species.stat("p_hit_base", default=0.5),
        targets_per_hit=max(1, targets_per_hit),
        climb_factor=species.stat("climb_factor", default=1.0),
        ring_layers=int(species.stat("ring_layers", default=1)),
        can_climb=species.flags.can_climb,
        can_fly=species.flags.can_fly,
        is_ranged=is_ranged,
        ammo_per_unit=ammo,
        mag_size=mag_size,
        reload_s=reload_s,
        effective_range_m=effective_range_m,
        dive_duty_cycle=dive_duty_cycle,
        dive_time_s=dive_time_s,
        recover_time_s=recover_time_s,
        abilities=tuple(a.type for a in species.abilities),
    )


def load_resolved_species(species_dir: Path | None = None) -> dict[str, ResolvedSpecies]:
    return {slug: resolve_species(defn) for slug, defn in load_species_defs(species_dir).items()}
