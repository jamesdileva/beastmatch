"""Meme scenario builder + all-36-pairs solver (architecture.md §2)."""

from __future__ import annotations

from itertools import combinations

from beastmatch.analysis import run_batch
from beastmatch.config import ArenaConfig, GroupConfig, RulesConfig, ScenarioConfig, SideConfig

# Meme Canon counts, in the canonical order from architecture.md §2.
MEME_COUNTS: dict[str, int] = {
    "hawk": 50,
    "gator": 10,
    "bear": 3,
    "bull": 7,
    "hunter": 1,
    "wolf": 15,
    "rat": 10000,
    "gorilla": 5,
    "lion": 4,
}
MEME_SPECIES = list(MEME_COUNTS)


def build_meme_scenario(
    defender_slugs: tuple[str, str] | list[str],
    *,
    preset: str = "meme_canon",
    targeting: str = "nearest",
    aggression_overrides: dict[str, float] | None = None,
    spawn_radius_m: float = 300.0,
    time_cap_s: float = 1800.0,
) -> ScenarioConfig:
    defenders = tuple(defender_slugs)
    if len(defenders) != 2 or len(set(defenders)) != 2:
        raise ValueError(f"meme mode needs exactly 2 distinct defenders, got {defenders}")
    unknown = [s for s in defenders if s not in MEME_COUNTS]
    if unknown:
        raise ValueError(f"unknown meme species {unknown}; known: {MEME_SPECIES}")

    attackers = [s for s in MEME_SPECIES if s not in defenders]
    return ScenarioConfig(
        format="meme_pick2",
        rules=RulesConfig(
            preset=preset,  # type: ignore[arg-type]
            targeting=targeting,  # type: ignore[arg-type]
            aggression_overrides=aggression_overrides or {},
            time_cap_s=time_cap_s,
            arena=ArenaConfig(spawn_radius_m=spawn_radius_m),
        ),
        sides=[
            SideConfig(
                name="defenders",
                role="defend",
                include_you=True,
                groups=[GroupConfig(species=s, count=MEME_COUNTS[s]) for s in defenders],
            ),
            SideConfig(
                name="attackers",
                role="attack",
                groups=[GroupConfig(species=s, count=MEME_COUNTS[s]) for s in attackers],
            ),
        ],
    )


def build_1v1(
    defender_species: str,
    defender_count: int,
    attacker_species: str,
    attacker_count: int,
    *,
    preset: str = "realistic",
    spawn_radius_m: float = 300.0,
) -> ScenarioConfig:
    return ScenarioConfig(
        format="1v1",
        rules=RulesConfig(preset=preset, arena=ArenaConfig(spawn_radius_m=spawn_radius_m)),  # type: ignore[arg-type]
        sides=[
            SideConfig(name="defenders", role="defend", groups=[GroupConfig(species=defender_species, count=defender_count)]),
            SideConfig(name="attackers", role="attack", groups=[GroupConfig(species=attacker_species, count=attacker_count)]),
        ],
    )


def all_defender_pairs() -> list[tuple[str, str]]:
    return list(combinations(MEME_SPECIES, 2))


def solve_meme(
    species_map,
    *,
    n_runs: int = 200,
    base_seed: int = 42,
    preset: str = "meme_canon",
    targeting: str = "nearest",
    aggression_overrides: dict[str, float] | None = None,
) -> list[dict]:
    """Run every defender pair with a shared seed base; return ranked rows."""
    rows: list[dict] = []
    for pair in all_defender_pairs():
        cfg = build_meme_scenario(pair, preset=preset, targeting=targeting, aggression_overrides=aggression_overrides)
        _results, summary = run_batch(cfg, species_map, base_seed=base_seed, n_runs=n_runs)
        rows.append(
            {
                "defenders": list(pair),
                "win_rate": summary.defender_win_rate,
                "ci_low": summary.defender_win_ci[0],
                "ci_high": summary.defender_win_ci[1],
                "outcomes": summary.outcomes,
                "you_survival_mean_s": summary.you_survival_mean_s,
                "you_survival_median_s": summary.you_survival_median_s,
                "duration_mean_s": summary.duration_mean_s,
                "config_hash": cfg.config_hash(),
            }
        )
    rows.sort(key=lambda r: (-r["win_rate"], r["defenders"]))
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
    return rows
