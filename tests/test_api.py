"""Sprint 1 data-layer tests: migrations, seeding, profiles, API."""

import pytest
from fastapi.testclient import TestClient

from backend import services
from backend.app import create_app
from backend.db import SCHEMA_VERSION, get_schema_version, init_database
from backend.seed import seed_database


@pytest.fixture()
def client(tmp_path):
    return TestClient(create_app(tmp_path / "test.db"))


@pytest.fixture()
def session_factory(tmp_path):
    _engine, factory = init_database(tmp_path / "svc.db")
    return factory


def _rat_damage(species_payload) -> float:
    return next(s["stats"]["damage_per_hit"]["value"] for s in species_payload if s["slug"] == "rat")


# -- migration / seed ----------------------------------------------------------


def test_migration_up_and_version(session_factory):
    with session_factory() as session:
        engine = session.get_bind()
    assert get_schema_version(engine) == SCHEMA_VERSION
    # running migrations again is a no-op
    from backend.db import run_migrations

    assert run_migrations(engine) == SCHEMA_VERSION


def test_seed_idempotent_and_preserves_edits(session_factory):
    with session_factory() as session:
        seed_database(session)
        defaults_1 = services.species_for_profile(session)
        clone = services.create_profile(session, "Spawner")
        services.update_stat(session, clone.id, "rat", "damage_per_hit", value=9.0)
        seed_database(session)  # reseed must not clobber the edit
        clone_rat = next(s for s in services.species_for_profile(session, clone.id) if s.slug == "rat")
        assert clone_rat.stats["damage_per_hit"].value == 9.0
        defaults_2 = services.species_for_profile(session)
    assert len(defaults_1) == len(defaults_2) == 15  # core 10 + post-v1 expansion 5
    rat_default = next(s for s in defaults_2 if s.slug == "rat")
    assert rat_default.stats["damage_per_hit"].value == 1.0


# -- API ------------------------------------------------------------------------


def test_health_and_species_provenance(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["schema_version"] == SCHEMA_VERSION

    species = client.get("/api/species").json()
    assert len(species) == 15  # core 10 + post-v1 expansion 5
    for sp in species:
        for stat in sp["stats"].values():
            assert stat["confidence"] in {"low", "med", "high"}
    rat = next(s for s in species if s["slug"] == "rat")
    assert "src_rat_bite_broyde2021" in rat["stats"]["damage_per_hit"]["source"]


def test_default_profile_immutable_and_clone_isolation(client):
    default_id = next(p["id"] for p in client.get("/api/profiles").json() if p["is_default"])
    blocked = client.put(f"/api/profiles/{default_id}/stats/rat/damage_per_hit", json={"value": 5.0})
    assert blocked.status_code == 403

    created = client.post("/api/profiles", json={"name": "Tweaked"})
    assert created.status_code == 201
    clone_id = created.json()["id"]
    edited = client.put(f"/api/profiles/{clone_id}/stats/rat/damage_per_hit", json={"value": 2.5, "note": "test edit"})
    assert edited.status_code == 200
    assert edited.json()["value"] == 2.5
    assert edited.json()["note"] == "test edit"

    clone_species = client.get("/api/species", params={"profile_id": clone_id}).json()
    default_species = client.get("/api/species").json()
    assert _rat_damage(clone_species) == 2.5
    assert _rat_damage(default_species) == 1.0


def test_export_import_reset_roundtrip(client):
    created = client.post("/api/profiles", json={"name": "ToExport"})
    pid = created.json()["id"]
    client.put(f"/api/profiles/{pid}/stats/gator/damage_per_hit", json={"value": 99.0})

    exported = client.get(f"/api/profiles/{pid}/export").json()
    imported = client.post("/api/profiles/import", json={**exported, "name": "ImportedCopy"})
    assert imported.status_code == 201
    imported_species = client.get("/api/species", params={"profile_id": imported.json()["id"]}).json()
    gator = next(s for s in imported_species if s["slug"] == "gator")
    assert gator["stats"]["damage_per_hit"]["value"] == 99.0

    duplicate = client.post("/api/profiles/import", json={**exported, "name": "ImportedCopy"})
    assert duplicate.status_code == 409

    client.post(f"/api/profiles/{pid}/reset")
    reset_species = client.get("/api/species", params={"profile_id": pid}).json()
    gator = next(s for s in reset_species if s["slug"] == "gator")
    assert gator["stats"]["damage_per_hit"]["value"] == 70.0  # R1-lite seeded value


def test_api_error_cases(client):
    assert client.get("/api/profiles/9999").status_code == 404
    assert client.get("/api/species", params={"profile_id": 9999}).status_code == 404
    created = client.post("/api/profiles", json={"name": "ErrCases"})
    pid = created.json()["id"]
    bad_stat = client.put(f"/api/profiles/{pid}/stats/rat/bogus_stat", json={"value": 1.0})
    assert bad_stat.status_code == 400
    bad_species = client.put(f"/api/profiles/{pid}/stats/dragon/hp", json={"value": 1.0})
    assert bad_species.status_code == 404


def test_formats_and_presets(client):
    assert [f["id"] for f in client.get("/api/formats").json()] == ["meme_pick2", "1v1", "teams", "ffa"]
    presets = client.get("/api/presets").json()
    assert [p["id"] for p in presets] == ["meme_canon", "realistic", "custom"]
    assert presets[0]["morale_enabled"] is False
