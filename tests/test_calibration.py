"""Sprint 7 calibration tests: suite, harness, delay mechanism, API lifecycle."""

import time

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from beastmatch.analysis import run_batch
from beastmatch.calibration import calibration_suite, run_calibration
from beastmatch.solver import build_meme_scenario
from beastmatch.species import load_resolved_species


@pytest.fixture(scope="module")
def species_map():
    return load_resolved_species()


def test_suite_integrity():
    suite = calibration_suite()
    assert len(suite) == 19  # 15 original + 4 expansion cases (ants are Tier-A-only, not in suite)
    names = [c.name for c in suite]
    assert len(set(names)) == 19
    assert {"meme_hawk+rat", "meme_bull+rat", "meme_lion+gorilla"} <= set(names)
    for case in suite:
        assert case.cfg.config_hash()  # validates + hashes without error


def test_harness_tiny_run(species_map):
    cases = [c for c in calibration_suite() if c.name in ("lionx4_vs_wolfx15", "hunterx1_vs_lionx4")]
    report = run_calibration(species_map, cases=cases, n_a=5, n_b=3, base_seed=42, workers=1)
    assert report["summary"]["cases"] == 2
    assert report["fit"] is None
    for row in report["rows"]:
        assert row["verdict"] in ("PASS", "DRIFT")
        assert abs(row["delta_pp"] - (row["win_rate_a"] - row["win_rate_b"]) * 100) < 1e-9
        assert 0.0 <= row["win_rate_b"] <= 1.0


def test_target_switch_delay_runs_and_is_deterministic(species_map):
    cfg = build_meme_scenario(("hawk", "rat"))
    cfg.rules.target_switch_delay = 5.0
    r1, _ = run_batch(cfg, species_map, base_seed=3, n_runs=6, workers=1)
    r2, _ = run_batch(cfg, species_map, base_seed=3, n_runs=6, workers=1)
    assert [r.outcome for r in r1] == [r.outcome for r in r2]
    assert [r.duration_s for r in r1] == [r.duration_s for r in r2]


def test_calibration_api_quick_lifecycle(tmp_path):
    client = TestClient(create_app(tmp_path / "calib.db"))
    started = client.post("/api/calibration/run", json={"quick": True, "fit": False})
    assert started.status_code == 202
    run_id = started.json()["id"]

    deadline = time.time() + 600
    payload = None
    while time.time() < deadline:
        payload = client.get(f"/api/calibration/{run_id}").json()
        if payload["status"] in ("done", "error", "cancelled"):
            break
        time.sleep(1.0)
    assert payload["status"] == "done", payload
    assert payload["results"]["summary"]["cases"] == 16  # quick excludes 3 meme cases from 19
    assert len(payload["results"]["rows"]) == 16

    latest = client.get("/api/calibration/latest").json()
    assert latest["id"] == run_id
    assert latest["results"] is not None


def test_calibrated_defaults():
    from beastmatch.config import RulesConfig

    rules = RulesConfig()
    assert rules.allocation_concentration == 0.5
    assert rules.aerial_targetability == 0.1
    assert rules.screening_factor == 0.0
    assert rules.target_switch_delay == 0.0


def test_aerial_targetability_direction(species_map):
    from beastmatch.solver import build_1v1

    base = build_1v1("lion", 4, "hawk", 50, preset="meme_canon")
    wins = {}
    for label, aerial in (("low", 0.1), ("high", 0.5)):
        cfg = base.model_copy(deep=True)
        cfg.rules.aerial_targetability = aerial
        _r, summary = run_batch(cfg, species_map, base_seed=42, n_runs=20, workers=2)
        wins[label] = summary.defender_win_rate
    assert wins["low"] < wins["high"]


def test_screening_protects_you(species_map):
    base = build_meme_scenario(("hawk", "rat"))
    base.rules.allocation_concentration = 1.0  # isolate screening from the gamma default
    wins = {}
    for label, screening in (("off", 0.0), ("on", 0.8)):
        cfg = base.model_copy(deep=True)
        cfg.rules.screening_factor = screening
        _r, summary = run_batch(cfg, species_map, base_seed=42, n_runs=30, workers=2)
        wins[label] = summary.defender_win_rate
    assert wins["on"] >= wins["off"]
