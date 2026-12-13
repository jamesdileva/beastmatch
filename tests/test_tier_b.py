"""Tier B tests: determinism, invariants, frames, abilities, 10k smoke."""

import struct

import numpy as np
import pytest

from beastmatch.solver import build_1v1, build_meme_scenario
from beastmatch.species import load_resolved_species
from beastmatch.tier_b import tier_b_run
from beastmatch.tier_b.frames import HEADER
from beastmatch.tier_b.step import _ensure_species_arrays, _low_mask
from beastmatch.tier_b.world import ACTIVE, DEAD, PASSIVE, build_world


@pytest.fixture(scope="module")
def species_map():
    return load_resolved_species()


def test_determinism_same_seed(species_map):
    cfg = build_1v1("lion", 4, "wolf", 15, preset="meme_canon")
    r1 = tier_b_run(cfg, species_map, np.random.default_rng(42))
    r2 = tier_b_run(cfg, species_map, np.random.default_rng(42))
    assert (r1.outcome, r1.duration_s, r1.dead_by_species) == (r2.outcome, r2.duration_s, r2.dead_by_species)
    assert r1.outcome == "defenders_win"


def test_invariants_alive_dead_bounds_hp(species_map):
    cfg = build_1v1("lion", 4, "wolf", 15, preset="meme_canon")
    result = tier_b_run(cfg, species_map, np.random.default_rng(7))
    world = result.world
    assert result.survivors_by_species["lion"] + result.dead_by_species["lion"] == 4
    assert result.survivors_by_species["wolf"] + result.dead_by_species["wolf"] == 15
    assert np.all(np.isfinite(world.x)) and np.all(np.isfinite(world.y))
    assert np.all(np.abs(world.x) <= world.arena_half) and np.all(np.abs(world.y) <= world.arena_half)
    assert np.all(world.hp <= world.max_hp + 1e-4)
    assert np.all(world.hp[world.state == DEAD] <= 0)


def test_frame_encoder_format(species_map):
    cfg = build_1v1("lion", 4, "wolf", 15, preset="meme_canon")
    frames: list[bytes] = []
    tier_b_run(cfg, species_map, np.random.default_rng(3), max_steps=5, on_frame=frames.append, frame_every=1)
    assert len(frames) == 5
    tick, t, n = HEADER.unpack_from(frames[0])
    assert tick == 1 and n == 19
    expected = HEADER.size + n * (4 + 4 + 1 + 1 + 1 + 4)  # v2: + u32 agent ids
    assert len(frames[0]) == expected
    ids = np.frombuffer(frames[0], dtype="<u4", offset=HEADER.size + n * 11)
    assert len(ids) == n and len(set(ids.tolist())) == n  # stable unique agent ids


def test_hawk_dive_low_phase(species_map):
    cfg = build_1v1("lion", 1, "hawk", 5, preset="meme_canon")
    world = build_world(cfg, species_map, np.random.default_rng(1))
    _ensure_species_arrays(world)
    hawks = [i for i in range(world.n) if world.species_list[world.species_idx[i]].slug == "hawk"]
    world.ability_t[:] = 0.0
    assert all(_low_mask(world)[hawks])
    world.ability_t[:] = 5.0  # dive_time=2, recover=6 -> recovering/high
    assert not any(_low_mask(world)[hawks])


def test_hunter_ranged_spends_ammo(species_map):
    cfg = build_1v1("hunter", 1, "rat", 10, preset="meme_canon", spawn_radius_m=15.0)
    result = tier_b_run(cfg, species_map, np.random.default_rng(42), max_steps=100)
    world = result.world
    hunter_idx = next(i for i in range(world.n) if world.species_list[world.species_idx[i]].slug == "hunter")
    assert world.ammo[hunter_idx] < 60.0  # fired at least once at rats in range


def test_aggression_zero_all_passive_at_spawn(species_map):
    cfg = build_1v1("lion", 2, "wolf", 5, preset="custom", spawn_radius_m=50.0)
    cfg.rules.aggression_global = 1.0
    cfg.rules.aggression_overrides = {"wolf": 0.0}
    world = build_world(cfg, species_map, np.random.default_rng(1))
    wolves = [i for i in range(world.n) if world.species_list[world.species_idx[i]].slug == "wolf"]
    assert all(world.state[i] == PASSIVE for i in wolves)
    assert any(world.state[i] == ACTIVE for i in range(world.n) if world.species_list[world.species_idx[i]].slug == "lion")


def test_meme_10k_smoke_headless(species_map):
    cfg = build_meme_scenario(("lion", "gorilla"))
    result = tier_b_run(cfg, species_map, np.random.default_rng(42), max_steps=30)
    assert result.world.n == 10096
    assert result.steps <= 30
    assert np.all(np.isfinite(result.world.x))
    alive = int(np.sum(result.world.state != DEAD))
    assert alive <= 10096
