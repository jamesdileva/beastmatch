"""Sprint 3/4 API tests: scenarios, batches, solver, SSE, exports."""

import time

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from beastmatch.solver import build_meme_scenario


@pytest.fixture()
def client(tmp_path):
    return TestClient(create_app(tmp_path / "batches.db"))


def _wait_for(getter, *, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        payload = getter()
        if payload["status"] in ("done", "cancelled", "error"):
            return payload
        time.sleep(0.2)
    raise AssertionError(f"timed out waiting for job; last={payload!r}")


def test_meme_counts_endpoint(client):
    payload = client.get("/api/meme/counts").json()
    assert payload["counts"]["rat"] == 10000
    assert payload["counts"]["hawk"] == 50
    assert len(payload["species"]) == 9


def test_scenario_and_batch_lifecycle(client):
    cfg = build_meme_scenario(("lion", "gorilla")).model_dump(mode="json")
    created = client.post("/api/scenarios", json={"name": "test meme", "config": cfg})
    assert created.status_code == 201
    scenario_id = created.json()["id"]
    assert created.json()["config"]["format"] == "meme_pick2"

    batch = client.post("/api/batches", json={"scenario_id": scenario_id, "n_runs": 20, "seed": 3, "workers": 1})
    assert batch.status_code == 202
    batch_id = batch.json()["id"]

    done = _wait_for(lambda: client.get(f"/api/batches/{batch_id}").json())
    assert done["status"] == "done", done
    assert done["summary"]["n_runs"] == 20
    assert done["runs_count"] == 20

    runs = client.get(f"/api/batches/{batch_id}/runs").json()
    assert len(runs) == 20
    assert runs[0]["outcome"] in ("attackers_win", "defenders_win", "timeout")

    csv_text = client.get(f"/api/batches/{batch_id}/export", params={"format": "csv"}).text
    assert csv_text.splitlines()[0] == "run_idx,outcome,duration_s,you_survival_s"
    assert len(csv_text.splitlines()) == 21

    deleted = client.delete(f"/api/batches/{batch_id}")
    assert deleted.json()["deleted"] is True
    assert client.get(f"/api/batches/{batch_id}").status_code == 404


def test_batch_inline_config_and_sse_events(client):
    cfg = build_meme_scenario(("hawk", "rat")).model_dump(mode="json")
    batch = client.post("/api/batches", json={"config": cfg, "n_runs": 10, "seed": 5, "workers": 1})
    assert batch.status_code == 202
    batch_id = batch.json()["id"]
    done = _wait_for(lambda: client.get(f"/api/batches/{batch_id}").json())
    assert done["status"] == "done"

    with client.stream("GET", f"/api/batches/{batch_id}/events") as response:
        text = "".join(chunk for chunk in response.iter_text())
    assert "event: progress" in text
    assert "event: done" in text


def test_batch_unknown_scenario_404(client):
    response = client.post("/api/batches", json={"scenario_id": 9999, "n_runs": 5})
    assert response.status_code == 404


def test_solver_lifecycle_small(client):
    started = client.post("/api/solver/meme", json={"n_runs": 3, "seed": 5, "preset": "meme_canon"})
    assert started.status_code == 202
    solver_id = started.json()["id"]

    done = _wait_for(lambda: client.get(f"/api/solver/{solver_id}").json(), timeout=120)
    assert done["status"] == "done", done
    rankings = done["rankings"]
    assert len(rankings) == 36
    assert rankings[0]["rank"] == 1
    # tier-a-0.3.0 calibrated defaults: meme win rates are ~0% across pairs
    # (ranked by survival time), so no species is guaranteed on top any more.
    assert all(0.0 <= r["win_rate"] <= 1.0 for r in rankings)
    assert rankings[0]["batch_id"] is not None
    batch = client.get(f"/api/batches/{rankings[0]['batch_id']}").json()
    assert batch["summary"]["n_runs"] == 3


def test_solver_cancel_endpoint(client):
    started = client.post("/api/solver/meme", json={"n_runs": 2000, "seed": 1, "preset": "meme_canon"})
    assert started.status_code == 202
    solver_id = started.json()["id"]
    cancelled = client.post(f"/api/solver/{solver_id}/cancel")
    assert cancelled.status_code == 200
    done = _wait_for(lambda: client.get(f"/api/solver/{solver_id}").json(), timeout=120)
    assert done["status"] == "cancelled", done
