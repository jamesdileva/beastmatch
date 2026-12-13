import threading
from pathlib import Path

import numpy as np
import pytest
import yaml

from beastmatch.analysis import run_batch, wilson
from beastmatch.config import ScenarioConfig
from beastmatch.rng import run_rngs, run_seeds
from beastmatch.rules import contact_slots_per_unit, effective_damage, morale_break_fraction
from beastmatch.runner import BatchCancelled, chunk_indices, run_batch_parallel
from beastmatch.solver import all_defender_pairs, build_1v1, build_meme_scenario, solve_meme
from beastmatch.species import load_resolved_species, load_species_defs
from beastmatch.sweeps import aggression_sweep, count_sweep, perturb_map, perturb_species, tornado_sensitivity
from beastmatch.tier_a import tier_a_run


@pytest.fixture(scope="module")
def species_map():
    return load_resolved_species()


# -- data -------------------------------------------------------------------


def test_species_data_loads_core_roster():
    defs = load_species_defs()
    assert set(defs) == {
        "hawk", "gator", "bear", "bull", "hunter", "wolf", "rat", "gorilla", "lion", "human",
        "tiger", "elephant", "hippo", "python", "ant",
    }


def test_all_stats_carry_provenance_fields():
    for slug, defn in load_species_defs().items():
        for key, stat in defn.stats.items():
            assert stat.confidence in {"low", "med", "high"}, (slug, key)
            assert isinstance(stat.note, str), (slug, key)


def test_unknown_stat_key_rejected():
    raw = {
        "slug": "test",
        "name": "Test",
        "stats": {
            "mass_kg": {"value": 1},
            "hp": {"value": 10},
            "damage_per_hit": {"value": 1},
            "attack_rate": {"value": 1},
            "speed_sprint_mps": {"value": 1},
            "footprint_m2": {"value": 0.1},
            "bogus_stat": {"value": 1},
        },
    }
    from beastmatch.config import SpeciesDef

    with pytest.raises(Exception):
        SpeciesDef.model_validate(raw)


# -- rules --------------------------------------------------------------------


def test_effective_damage_armor_and_min_frac():
    assert effective_damage(10, flat_armor=0, pct_reduction=0) == pytest.approx(10)
    assert effective_damage(10, flat_armor=4, pct_reduction=0) == pytest.approx(6)
    assert effective_damage(10, flat_armor=4, pct_reduction=0.5) == pytest.approx(3)
    # rat bite vs gator hide: still ticks, via min_frac
    assert effective_damage(1.0, flat_armor=6, pct_reduction=0.25) == pytest.approx(0.05 * 0.75)
    assert effective_damage(0, flat_armor=0, pct_reduction=0) == 0.0


def test_contact_slots_climber_vs_ring(species_map):
    rat, gorilla, wolf, lion = species_map["rat"], species_map["gorilla"], species_map["wolf"], species_map["lion"]
    # climbers: surface-area packing, hundreds of rats on one gorilla
    assert contact_slots_per_unit(rat, gorilla) == int(gorilla.surface_area_m2 * rat.climb_factor / rat.footprint_m2)
    assert contact_slots_per_unit(rat, gorilla) > 100
    # ring packing: only a handful of wolves around one lion
    slots = contact_slots_per_unit(wolf, lion)
    assert 1 <= slots <= 20


def test_morale_break_monotonic_in_resolve():
    assert morale_break_fraction(0.9, 0.5) > morale_break_fraction(0.1, 0.5)


def test_wilson_interval_bounds():
    lo, hi = wilson(50, 100)
    assert 0.39 < lo < 0.5 < hi < 0.61
    lo0, hi0 = wilson(0, 100)
    assert lo0 == 0.0 and 0.0 < hi0 < 0.1
    lo1, hi1 = wilson(100, 100)
    assert hi1 == pytest.approx(1.0) and 0.9 < lo1 < 1.0


# -- rng / determinism ----------------------------------------------------------


def test_run_seeds_deterministic_and_distinct():
    assert run_seeds(42, 5) == run_seeds(42, 5)
    assert len(set(run_seeds(42, 5))) == 5


def test_same_seed_same_outcome(species_map):
    cfg = build_meme_scenario(("lion", "gorilla"))
    r1 = tier_a_run(cfg, species_map, run_rngs(7, 1)[0], record_timeline=False)
    r2 = tier_a_run(cfg, species_map, run_rngs(7, 1)[0], record_timeline=False)
    assert (r1.outcome, r1.duration_s, r1.you_survival_s) == (r2.outcome, r2.duration_s, r2.you_survival_s)
    assert r1.survivors_by_species == r2.survivors_by_species


# -- scenario invariants ----------------------------------------------------------


def test_aggression_zero_attackers_never_win(species_map):
    cfg = build_meme_scenario(("lion", "gorilla"))
    cfg.rules.aggression_global = 0.0
    results, summary = run_batch(cfg, species_map, base_seed=1, n_runs=10)
    assert summary.outcomes.get("attackers_win", 0) == 0
    assert all(r.you_alive for r in results)


def test_more_rats_never_hurts_rat_side(species_map):
    """Monotonicity sanity: 2,000 rats should not beat 10,000 rats' win rate
    when rats attack a fixed defence (fixed seeds, tolerance for noise)."""
    from beastmatch.config import GroupConfig, RulesConfig, ScenarioConfig, SideConfig

    def rats_vs_lions(n_rats: int):
        cfg = ScenarioConfig(
            format="meme_pick2",
            rules=RulesConfig(preset="meme_canon"),
            sides=[
                SideConfig(name="defenders", role="defend", include_you=True, groups=[GroupConfig(species="lion", count=4)]),
                SideConfig(name="attackers", role="attack", groups=[GroupConfig(species="rat", count=n_rats)]),
            ],
        )
        return run_batch(cfg, species_map, base_seed=3, n_runs=30)[1]

    few, many = rats_vs_lions(200), rats_vs_lions(10000)
    assert many.defender_win_rate <= few.defender_win_rate + 0.15  # more rats >= better for rats, modulo noise


def test_solver_enumerates_36_pairs():
    pairs = all_defender_pairs()
    assert len(pairs) == 36
    assert len(set(pairs)) == 36


def test_meme_scenario_structure():
    cfg = build_meme_scenario(("rat", "hawk"))
    defenders, attackers = cfg.sides
    assert defenders.include_you
    assert [g.species for g in defenders.groups] == ["rat", "hawk"]
    assert {g.species for g in attackers.groups} == {"gator", "bear", "bull", "hunter", "wolf", "gorilla", "lion"}
    assert cfg.config_hash() == cfg.config_hash()


def test_1v1_runs_and_typical_ordering(species_map):
    cfg = build_1v1("lion", 4, "wolf", 15, preset="meme_canon")
    _results, summary = run_batch(cfg, species_map, base_seed=5, n_runs=20)
    assert summary.n_runs == 20
    assert 0.0 <= summary.defender_win_rate <= 1.0


def test_counts_never_negative_and_dead_plus_alive(species_map):
    cfg = build_meme_scenario(("bear", "bull"))
    results, _summary = run_batch(cfg, species_map, base_seed=11, n_runs=5)
    totals = {"hawk": 50, "gator": 10, "bear": 3, "bull": 7, "hunter": 1, "wolf": 15, "rat": 10000, "gorilla": 5, "lion": 4, "human": 1}
    for r in results:
        for slug, total in totals.items():
            alive = r.survivors_by_species.get(slug, 0)
            dead = r.dead_by_species.get(slug, 0)
            assert alive + dead == total, (slug, alive, dead, total)


# -- sweeps / sensitivity (Step 1) ----------------------------------------------


def test_perturb_scales_stats(species_map):
    rat = species_map["rat"]
    stronger = perturb_species(rat, "damage_per_hit", factor=1.5)
    assert stronger.damage_per_hit == pytest.approx(rat.damage_per_hit * 1.5)
    assert rat.damage_per_hit == pytest.approx(1.0)  # original untouched
    hawk = perturb_species(species_map["hawk"], "attack_rate", factor=2.0)
    assert hawk.attack_rate == pytest.approx(species_map["hawk"].attack_rate * 2)
    assert hawk.effective_attack_rate == pytest.approx(species_map["hawk"].effective_attack_rate * 2)
    tougher = perturb_map(species_map, "gator", "flat_armor", delta=-3.0)["gator"]
    assert tougher.flat_armor == pytest.approx(species_map["gator"].flat_armor - 3.0)


def test_perturb_rejects_unknown(species_map):
    with pytest.raises(ValueError):
        perturb_species(species_map["rat"], "bogus_stat", factor=2.0)
    with pytest.raises(KeyError):
        perturb_map(species_map, "dragon", "hp", factor=2.0)
    with pytest.raises(ValueError):
        perturb_species(species_map["rat"], "hp", factor=2.0, delta=1.0)


def test_aggression_sweep_structure(species_map):
    cfg = build_meme_scenario(("hawk", "rat"))
    points = aggression_sweep(cfg, species_map, "rat", [0.0, 1.0], n_runs=3, base_seed=9)
    assert [p["aggression"] for p in points] == [0.0, 1.0]
    assert all(0.0 <= p["defender_win_rate"] <= 1.0 for p in points)


def test_count_sweep_structure(species_map):
    cfg = build_1v1("lion", 4, "rat", 10, preset="meme_canon")
    points = count_sweep(cfg, species_map, "rat", [10, 1000], n_runs=3, base_seed=9, side_name="attackers")
    assert [p["count"] for p in points] == [10, 1000]
    assert all(0.0 <= p["attacker_win_rate"] <= 1.0 for p in points)


def test_tornado_small(species_map):
    cfg = build_meme_scenario(("hawk", "rat"))
    base, rows = tornado_sensitivity(
        cfg,
        species_map,
        n_runs=3,
        base_seed=9,
        perturbations=[("rat", "damage_per_hit", "factor"), ("human", "hp", "factor")],
    )
    assert 0.0 <= base <= 1.0
    assert len(rows) == 2
    assert rows[0]["swing"] >= rows[1]["swing"]


# -- golden seeds / example scenario ---------------------------------------------


def test_golden_seed_regression(species_map):
    """Pinned outcome for tier-a-0.3.0 + R1-lite stat blocks. If this fails,
    rules OR researched stats changed: bump ENGINE_VERSION (rules) or re-pin
    with a note (stats) — never silently (see implementation.md:443).
    Re-pinned post-v1 for calibrated defaults (allocation_concentration=0.5,
    aerial_targetability=0.1; fit in docs/calibration.md), then R2 stats
    (lion damage 38->42, wolf 14->18, hunter attack_rate 0.4->0.2)."""
    cfg = build_meme_scenario(("lion", "gorilla"))
    result = tier_a_run(cfg, species_map, run_rngs(7, 1)[0], record_timeline=False)
    assert result.outcome == "attackers_win"
    assert result.duration_s == pytest.approx(21.75, abs=0.26)
    assert result.survivors_by_species == {
        "human": 0,
        "lion": 4,
        "gorilla": 5,
        "hawk": 48,
        "gator": 10,
        "bear": 3,
        "bull": 7,
        "hunter": 1,
        "wolf": 14,
        "rat": 10000,
    }


def test_source_references_resolve():
    root = Path(__file__).resolve().parent.parent
    defined = {entry["id"] for entry in yaml.safe_load((root / "data" / "sources.yaml").read_text(encoding="utf-8"))["sources"]}
    referenced = set()
    for defn in load_species_defs().values():
        for stat in defn.stats.values():
            if stat.source:
                referenced.update(part.strip() for part in stat.source.split(";"))
    assert referenced, "expected at least one sourced stat after R1-lite"
    assert referenced <= defined, f"dangling source references: {sorted(referenced - defined)}"


def test_example_scenario_yaml_loads():
    path = Path(__file__).resolve().parent.parent / "examples" / "meme.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    cfg = ScenarioConfig.model_validate(raw)
    assert cfg.format == "meme_pick2"
    assert cfg.sides[0].include_you


# -- Sprint 3 process-pool runner -------------------------------------------------


def _result_keys(results):
    return [(r.outcome, r.duration_s, r.you_survival_s, r.survivors_by_species) for r in results]


def test_chunk_indices_cover_exactly():
    assert chunk_indices(12, 5) == [(0, 5), (5, 10), (10, 12)]
    assert chunk_indices(0, 5) == []
    assert chunk_indices(3, 100) == [(0, 3)]


def test_parallel_matches_sequential(species_map):
    cfg = build_meme_scenario(("hawk", "rat"))
    seq, _ = run_batch(cfg, species_map, base_seed=42, n_runs=12, workers=1)
    par, _ = run_batch(cfg, species_map, base_seed=42, n_runs=12, workers=2, chunk_size=5)
    assert _result_keys(par) == _result_keys(seq)


def test_parallel_progress_callback(species_map):
    cfg = build_meme_scenario(("hawk", "rat"))
    calls: list[tuple[int, int]] = []
    run_batch_parallel(
        cfg,
        species_map,
        base_seed=1,
        n_runs=12,
        workers=2,
        chunk_size=4,
        progress_callback=lambda done, total: calls.append((done, total)),
    )
    assert calls[-1] == (12, 12)
    assert [done for done, _ in calls] == sorted(done for done, _ in calls)
    assert all(total == 12 for _, total in calls)


def test_cancellation_event(species_map):
    cfg = build_meme_scenario(("hawk", "rat"))
    event = threading.Event()
    event.set()
    with pytest.raises(BatchCancelled):
        run_batch_parallel(cfg, species_map, base_seed=1, n_runs=10, workers=2, cancel_event=event)


def test_solve_meme_parallel_matches_sequential(species_map):
    seq = solve_meme(species_map, n_runs=3, base_seed=5, workers=1)
    par = solve_meme(species_map, n_runs=3, base_seed=5, workers=2)
    assert len(par) == 36
    assert [(r["defenders"], r["win_rate"], r["outcomes"]) for r in par] == [
        (r["defenders"], r["win_rate"], r["outcomes"]) for r in seq
    ]
