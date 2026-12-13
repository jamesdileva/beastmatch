"""Sprint 9 tests: settings endpoint, logging file, version stamps."""

import json
from pathlib import Path

import beastmatch
from backend.app import create_app
from backend.db import SCHEMA_VERSION
from fastapi.testclient import TestClient


def test_settings_endpoint_and_log_file(tmp_path):
    db_path = tmp_path / "settings.db"
    client = TestClient(create_app(db_path))
    payload = client.get("/api/settings").json()
    assert payload["app_version"] == "1.0.0"
    assert payload["engine_version"] == beastmatch.ENGINE_VERSION
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["db_path"].endswith("settings.db")
    assert Path(payload["log_path"]).name == "beastmatch.log"
    assert Path(payload["log_path"]).exists()


def test_version_stamps():
    assert beastmatch.__version__ == "1.0.0"
    root = Path(__file__).resolve().parent.parent
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "1.0.0"' in pyproject
    frontend_pkg = json.loads((root / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert frontend_pkg["version"] == "1.0.0"
