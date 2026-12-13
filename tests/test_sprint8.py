"""Sprint 8 tests: allied toggle semantics, FFA reporting, sweep API."""

import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from beastmatch.analysis import run_batch
from beastmatch.config import ScenarioConfig
from beastmatch.solver import build_1v1, build_ffa, build_meme_scenario
from beastmatch.species import load_resolved_species
from beastmatch.tier_b import tier_b_run


@pytest.fixture(scope="module")
def species_map():
    return load_resolved_species()


def test_unallied_attackers_rejected_as_single_side():
    cfg = build_meme_scenario(("lion", "gorilla")).model_dump(mode="json")
    cfg["rules"]["attackers_allied"] = False
    with pytest.raises(Exception):
        ScenarioConfig.model_validate(cfg)


def test_unallied_builder_splits_factions_and_runs(species_map):
    cfg = build_meme_scenario(("lion", "gorilla"), attackers_allied=False)
    assert [s.name for s in cfg.sides][0] == "defenders"
    assert len(cfg.sides) == 8  # defenders + 7 single-species attacker factions
    _results, summary = run_batch(cfg, species_map, base_seed=1, n_runs=5, workers=1)
    assert set(summary.outcomes) <= {"defenders_win", "attackers_win", "timeout"}


def test_ffa_tier_a_reports_last_species(species_map):
    cfg = build_ffa([("lion", 4), ("wolf", 15), ("rat", 200)])
    results, summary = run_batch(cfg, species_map, base_seed=42, n_runs=10, workers=1)
    assert set(summary.outcomes) <= {"lion_win", "wolf_win", "rat_win", "timeout", "no_winner"}
    for r in results:
        if r.outcome.endswith("_win") and not r.outcome.startswith(("defenders", "attackers")):
            assert r.last_species == r.outcome[: -len("_win")]


def test_ffa_tier_b_runs(species_map):
    cfg = build_ffa([("lion", 4), ("wolf", 15), ("rat", 200)])
    result = tier_b_run(cfg, species_map, np.random.default_rng(42), max_steps=200)
    assert result.steps <= 200
    assert result.world.n == 219
    assert result.last_species is None  # truncated before a sole survivor emerged


def _wait_sweep(client, sweep_id, timeout=300):
    deadline = time.time() + timeout
    while time.time() < deadline:
        payload = client.get(f"/api/sweeps/{sweep_id}").json()
        if payload["status"] in ("done", "error", "cancelled"):
            return payload
        time.sleep(0.5)
    raise AssertionError(f"sweep {sweep_id} timed out: {payload!r}")


def test_sweep_api_aggression_and_tornado(tmp_path):
    client = TestClient(create_app(tmp_path / "sweeps.db"))
    meme_cfg = build_meme_scenario(("hawk", "rat")).model_dump(mode="json")
    started = client.post(
        "/api/sweeps",
        json={"kind": "aggression", "config": meme_cfg, "species": "rat", "values": [0.0, 1.0], "n_runs": 3, "seed": 5},
    )
    assert started.status_code == 202
    done = _wait_sweep(client, started.json()["id"])
    assert done["status"] == "done", done
    assert [p["aggression"] for p in done["results"]["points"]] == [0.0, 1.0]

    started2 = client.post(
        "/api/sweeps",
        json={"kind": "tornado", "config": meme_cfg, "n_runs": 3, "seed": 5},
    )
    assert started2.status_code == 202
    done2 = _wait_sweep(client, started2.json()["id"])
    assert done2["status"] == "done", done2
    assert len(done2["results"]["rows"]) >= 10
    assert 0.0 <= done2["results"]["base_win_rate"] <= 1.0

    one_cfg = build_1v1("lion", 4, "rat", 10, preset="meme_canon").model_dump(mode="json")
    started3 = client.post(
        "/api/sweeps",
        json={"kind": "count", "config": one_cfg, "species": "rat", "counts": [10, 1000], "side_name": "attackers", "n_runs": 3, "seed": 5},
    )
    assert started3.status_code == 202
    done3 = _wait_sweep(client, started3.json()["id"])
    assert done3["status"] == "done", done3
    assert [p["count"] for p in done3["results"]["points"]] == [10, 1000]


def test_expansion_species_run(species_map):
    # tiger / elephant / hippo / python are full-roster species in both engines' data path
    tiger_cfg = build_1v1("tiger", 1, "lion", 4, preset="meme_canon")
    _r, summary = run_batch(tiger_cfg, species_map, base_seed=1, n_runs=5, workers=1)
    assert summary.n_runs == 5
    elephant_cfg = build_1v1("elephant", 1, "wolf", 15, preset="meme_canon")
    _r2, summary2 = run_batch(elephant_cfg, species_map, base_seed=1, n_runs=3, workers=1)
    assert summary2.n_runs == 3


def test_solver_cancel_event(species_map):
    import threading

    from beastmatch.runner import BatchCancelled
    from beastmatch.solver import solve_meme

    event = threading.Event()
    event.set()
    with pytest.raises(BatchCancelled):
        solve_meme(species_map, n_runs=3, base_seed=1, workers=1, cancel_event=event)


def test_casualty_bands_shape(species_map):
    from beastmatch.solver import build_meme_scenario

    cfg = build_meme_scenario(("lion", "gorilla"))
    _r, summary = run_batch(cfg, species_map, base_seed=42, n_runs=5, record_timelines=5, include_casualty_bands=True)
    bands = summary.casualty_bands
    assert bands
    assert bands[0]["total_alive"] == 10096.0  # all agents alive at t=0
    assert bands[0]["mean_counts"]["defenders:lion"] == 4.0
    assert bands[-1]["t"] >= bands[0]["t"]


def test_ant_swarm_tier_a_only(species_map):
    # Army ants: Tier A cohort handles 100k attackers; spawn radius small so they arrive.
    from beastmatch.solver import build_1v1 as _b1

    cfg = _b1("gorilla", 5, "ant", 100000, preset="meme_canon", spawn_radius_m=20.0)
    results, summary = run_batch(cfg, species_map, base_seed=1, n_runs=3, workers=1)
    assert summary.n_runs == 3
    assert all(r.survivors_by_species.get("ant", 0) + r.dead_by_species.get("ant", 0) == 100000 for r in results)
