"""Sweeps + sensitivity analysis (Step 1; roadmap Sprint 8 pulled forward).

All sweep points share the same base seed, so comparisons are paired
(common random numbers): the n spawned run-seeds are identical per point.
"""

from __future__ import annotations

from dataclasses import replace

from beastmatch.analysis import run_batch
from beastmatch.config import ScenarioConfig
from beastmatch.rules import ResolvedSpecies

# stat_key (config.py enum) -> ResolvedSpecies field(s)
_STAT_FIELD = {
    "mass_kg": "mass_kg",
    "hp": "hp",
    "flat_armor": "flat_armor",
    "pct_reduction": "pct_reduction",
    "damage_per_hit": "damage_per_hit",
    "reach_m": "reach_m",
    "speed_sprint_mps": "speed_sprint_mps",
    "footprint_m2": "footprint_m2",
    "radius_m": "radius_m",
    "surface_area_m2": "surface_area_m2",
    "morale_resolve": "morale_resolve",
    "p_hit_base": "p_hit_base",
    "targets_per_hit": "targets_per_hit",
    "climb_factor": "climb_factor",
    "ring_layers": "ring_layers",
}
_INT_STATS = {"targets_per_hit", "ring_layers"}
_CLAMPS = {"pct_reduction": (0.0, 0.95), "morale_resolve": (0.0, 1.0), "p_hit_base": (0.0, 1.0)}


def _clamp(stat_key: str, value: float) -> float:
    lo, hi = _CLAMPS.get(stat_key, (0.0, float("inf")))
    return min(max(value, lo), hi)


def perturb_species(
    species: ResolvedSpecies,
    stat_key: str,
    *,
    factor: float | None = None,
    delta: float | None = None,
) -> ResolvedSpecies:
    """Return a copy of `species` with one stat scaled (factor) or shifted (delta)."""
    if (factor is None) == (delta is None):
        raise ValueError("exactly one of factor/delta must be given")
    changes: dict = {}
    if stat_key == "attack_rate":
        nominal = species.attack_rate
        new_nominal = nominal * factor if factor is not None else nominal + delta
        new_nominal = max(new_nominal, 0.0)
        # duty cycles (hit_and_run / reload) are multiplicative, so scale both
        ratio = (new_nominal / nominal) if nominal > 0 else 0.0
        changes["attack_rate"] = new_nominal
        changes["effective_attack_rate"] = species.effective_attack_rate * ratio if factor is not None else new_nominal
        return replace(species, **changes)
    field_name = _STAT_FIELD.get(stat_key)
    if field_name is None:
        raise ValueError(f"unknown stat key {stat_key!r}; known: {sorted([*_STAT_FIELD, 'attack_rate'])}")
    old = float(getattr(species, field_name))
    new = old * factor if factor is not None else old + delta
    new = _clamp(stat_key, new)
    if stat_key in _INT_STATS:
        changes[field_name] = max(1, int(round(new)))
    else:
        changes[field_name] = new
    return replace(species, **changes)


def perturb_map(
    species_map: dict[str, ResolvedSpecies],
    slug: str,
    stat_key: str,
    *,
    factor: float | None = None,
    delta: float | None = None,
) -> dict[str, ResolvedSpecies]:
    if slug not in species_map:
        raise KeyError(f"unknown species {slug!r}; available: {sorted(species_map)}")
    new_map = dict(species_map)
    new_map[slug] = perturb_species(species_map[slug], stat_key, factor=factor, delta=delta)
    return new_map


def with_aggression(cfg: ScenarioConfig, species: str, value: float) -> ScenarioConfig:
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"aggression must be in [0, 1], got {value}")
    copied = cfg.model_copy(deep=True)
    copied.rules.aggression_overrides[species] = float(value)
    return copied


def with_count(cfg: ScenarioConfig, species: str, count: int, side_name: str | None = None) -> ScenarioConfig:
    if count <= 0:
        raise ValueError("count must be > 0")
    copied = cfg.model_copy(deep=True)
    for side in copied.sides:
        if side_name is not None and side.name != side_name:
            continue
        for group in side.groups:
            if group.species == species:
                group.count = int(count)
                return copied
    raise ValueError(f"species {species!r} not found in scenario" + (f" side {side_name!r}" if side_name else ""))


def _point(summary, **extra) -> dict:
    n = summary.n_runs
    return {
        **extra,
        "defender_win_rate": summary.defender_win_rate,
        "attacker_win_rate": summary.outcomes.get("attackers_win", 0) / n,
        "ci_low": summary.defender_win_ci[0],
        "ci_high": summary.defender_win_ci[1],
        "outcomes": summary.outcomes,
        "you_survival_mean_s": summary.you_survival_mean_s,
        "duration_mean_s": summary.duration_mean_s,
    }


def aggression_sweep(
    cfg: ScenarioConfig,
    species_map: dict[str, ResolvedSpecies],
    species: str,
    values: list[float],
    *,
    n_runs: int,
    base_seed: int,
    workers: int = 1,
) -> list[dict]:
    points = []
    for value in values:
        variant = with_aggression(cfg, species, value)
        _results, summary = run_batch(variant, species_map, base_seed=base_seed, n_runs=n_runs, workers=workers)
        points.append(_point(summary, aggression=value))
    return points


def count_sweep(
    cfg: ScenarioConfig,
    species_map: dict[str, ResolvedSpecies],
    species: str,
    counts: list[int],
    *,
    n_runs: int,
    base_seed: int,
    side_name: str | None = None,
    workers: int = 1,
) -> list[dict]:
    points = []
    for count in counts:
        variant = with_count(cfg, species, count, side_name=side_name)
        _results, summary = run_batch(variant, species_map, base_seed=base_seed, n_runs=n_runs, workers=workers)
        points.append(_point(summary, count=int(count)))
    return points


def stat_sweep(
    cfg: ScenarioConfig,
    species_map: dict[str, ResolvedSpecies],
    slug: str,
    stat_key: str,
    factors: list[float],
    *,
    n_runs: int,
    base_seed: int,
    workers: int = 1,
) -> list[dict]:
    points = []
    for factor in factors:
        variant_map = perturb_map(species_map, slug, stat_key, factor=factor)
        _results, summary = run_batch(cfg, variant_map, base_seed=base_seed, n_runs=n_runs, workers=workers)
        points.append(_point(summary, factor=factor, species=slug, stat=stat_key))
    return points


# Curated decisive-stat candidates for the tornado (Step 1). Deliberately
# focused on stats that are (a) low-confidence placeholders and (b) plausibly
# outcome-driving. Expand once R1 research lands.
TORNADO_PERTURBATIONS: list[tuple[str, str, str]] = [
    # (species, stat_key, kind)  kind: "factor" (±50%) or "armor_delta" (±3 hp)
    ("rat", "damage_per_hit", "factor"),
    ("rat", "hp", "factor"),
    ("rat", "attack_rate", "factor"),
    ("rat", "p_hit_base", "factor"),
    ("hawk", "damage_per_hit", "factor"),
    ("hawk", "hp", "factor"),
    ("hawk", "attack_rate", "factor"),
    ("human", "hp", "factor"),
    ("lion", "damage_per_hit", "factor"),
    ("lion", "hp", "factor"),
    ("gator", "flat_armor", "armor_delta"),
    ("gator", "damage_per_hit", "factor"),
    ("wolf", "damage_per_hit", "factor"),
    ("gorilla", "damage_per_hit", "factor"),
]


def _perturbed_value(species: ResolvedSpecies, stat_key: str, *, factor=None, delta=None) -> float:
    perturbed = perturb_species(species, stat_key, factor=factor, delta=delta)
    if stat_key == "attack_rate":
        return perturbed.attack_rate
    return float(getattr(perturbed, _STAT_FIELD[stat_key]))


def tornado_sensitivity(
    cfg: ScenarioConfig,
    species_map: dict[str, ResolvedSpecies],
    *,
    n_runs: int,
    base_seed: int,
    low_factor: float = 0.5,
    high_factor: float = 1.5,
    perturbations: list[tuple[str, str, str]] = TORNADO_PERTURBATIONS,
    workers: int = 1,
) -> tuple[float, list[dict]]:
    """One-at-a-time perturbation; returns (base_defender_win_rate, rows sorted by swing)."""
    _results, base_summary = run_batch(cfg, species_map, base_seed=base_seed, n_runs=n_runs, workers=workers)
    base_rate = base_summary.defender_win_rate
    rows: list[dict] = []
    for slug, stat_key, kind in perturbations:
        if slug not in species_map:
            continue
        original = species_map[slug]
        if kind == "armor_delta":
            low_kwargs, high_kwargs = {"delta": -3.0}, {"delta": 3.0}
            low_label, high_label = "-3 hp", "+3 hp"
        else:
            low_kwargs, high_kwargs = {"factor": low_factor}, {"factor": high_factor}
            low_label, high_label = f"x{low_factor:g}", f"x{high_factor:g}"
        try:
            low_value = _perturbed_value(original, stat_key, **low_kwargs)
            high_value = _perturbed_value(original, stat_key, **high_kwargs)
        except Exception:
            continue
        rates = {}
        for tag, kwargs in (("low", low_kwargs), ("high", high_kwargs)):
            variant_map = perturb_map(species_map, slug, stat_key, **kwargs)
            _r, summary = run_batch(cfg, variant_map, base_seed=base_seed, n_runs=n_runs, workers=workers)
            rates[tag] = summary.defender_win_rate
        rows.append(
            {
                "species": slug,
                "stat": stat_key,
                "kind": kind,
                "low_label": low_label,
                "low_value": low_value,
                "low_win_rate": rates["low"],
                "high_label": high_label,
                "high_value": high_value,
                "high_win_rate": rates["high"],
                "swing": abs(rates["high"] - rates["low"]),
                "delta_low": rates["low"] - base_rate,
                "delta_high": rates["high"] - base_rate,
            }
        )
    rows.sort(key=lambda r: -r["swing"])
    return base_rate, rows
