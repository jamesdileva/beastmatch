"""Sprint 6 arena tests: replays REST, WebSocket protocol, seek determinism."""

import struct

import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app import create_app
from backend.arena import ArenaSession
from backend.db import ReplayRow
from beastmatch.solver import build_1v1
from beastmatch.species import load_resolved_species


@pytest.fixture()
def app_client(tmp_path):
    app = create_app(tmp_path / "arena.db")
    return app, TestClient(app)


def _make_replay(client) -> int:
    cfg = build_1v1("lion", 4, "wolf", 15, preset="meme_canon").model_dump(mode="json")
    scenario = client.post("/api/scenarios", json={"name": "arena test", "config": cfg}).json()
    replay = client.post("/api/replays", json={"scenario_id": scenario["id"], "seed": 42})
    assert replay.status_code == 201
    return replay.json()["id"]


def test_replay_create_get_and_mismatch(app_client):
    app, client = app_client
    replay_id = _make_replay(client)
    payload = client.get(f"/api/replays/{replay_id}").json()
    assert payload["tier"] == "B"
    assert payload["engine_mismatch"] is False

    with app.state.session_factory() as session:
        row = session.get(ReplayRow, replay_id)
        row.engine_version = "tier-a-0.0.0-old"
        session.commit()
    payload = client.get(f"/api/replays/{replay_id}").json()
    assert payload["engine_mismatch"] is True
    assert payload["engine_version"] == "tier-a-0.0.0-old"


def test_ws_meta_frame_pause_and_seek(app_client):
    _app, client = app_client
    replay_id = _make_replay(client)
    with client.websocket_connect(f"/ws/arena/{replay_id}") as ws:
        meta = ws.receive_json()
        assert meta["type"] == "meta"
        assert meta["engine_mismatch"] is False
        assert {s["slug"] for s in meta["species"]} == {"lion", "wolf"}

        frame = ws.receive_bytes()
        tick, t, n = struct.unpack_from("<IfI", frame)
        assert n == 19
        assert len(frame) == struct.calcsize("<IfI") + n * 15  # v2: + u32 agent ids

        stats = ws.receive_json()
        assert stats["type"] == "stats"
        assert stats["side_counts"]["defenders"] == 4

        ws.send_json({"op": "seek", "t": 1.0})
        frame2 = ws.receive_bytes()
        tick2, t2, _n2 = struct.unpack_from("<IfI", frame2)
        assert tick2 == 10
        assert t2 == pytest.approx(1.0)

        ws.send_json({"op": "pause"})
        stats2 = ws.receive_json()
        assert stats2["type"] == "stats"


def test_ws_unknown_replay(app_client):
    _app, client = app_client
    with client.websocket_connect("/ws/arena/9999") as ws:
        payload = ws.receive_json()
        assert payload["type"] == "error"
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_arena_session_seek_is_deterministic():
    species_map = load_resolved_species()
    cfg = build_1v1("lion", 4, "wolf", 15, preset="meme_canon")
    session = ArenaSession(cfg, species_map, seed=42)
    session.advance(50)
    expected_x = session.world.x.copy()
    expected_hp = session.world.hp.copy()
    session.seek(2.0)
    assert session.tick == 20
    session.advance(30)
    assert session.tick == 50
    assert np.allclose(session.world.x, expected_x)
    assert np.allclose(session.world.hp, expected_hp)
