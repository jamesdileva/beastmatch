"""FastAPI application factory (Sprint 1 data-layer API).

Serves species/profiles/formats/presets from the seeded SQLite DB.
Static placeholder page at / until the Sprint 4 frontend lands.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from backend import services
from backend.db import get_schema_version, init_database
from backend.schemas import ProfileClone, ProfileCreate, ProfileImport, ProfileOut, StatEdit
from backend.seed import seed_database
from beastmatch import ENGINE_VERSION

FORMATS = [
    {"id": "meme_pick2", "description": "You + 2 chosen defender groups vs the other 7 attacking groups. Solver enumerates all 36 pairs."},
    {"id": "1v1", "description": "One group vs one group with adjustable counts."},
    {"id": "teams", "description": "Arbitrary NvM teams of groups on opposing sides."},
    {"id": "ffa", "description": "Free-for-all; last creature and last species standing are reported (engine support Sprint 8)."},
]

PRESETS = [
    {"id": "meme_canon", "description": "All aggression = 1.0, morale disabled.", "aggression_default": 1.0, "morale_enabled": False},
    {"id": "realistic", "description": "Aggression < 1 for most species, morale enabled.", "aggression_default": 0.7, "morale_enabled": True},
    {"id": "custom", "description": "User-specified aggression overrides and morale setting.", "aggression_default": None, "morale_enabled": True},
]


def _profile_out(row) -> dict:
    return ProfileOut(id=row.id, name=row.name, parent_id=row.parent_id, is_default=bool(row.is_default), created_at=row.created_at).model_dump()


def create_app(db_path: str | Path | None = None) -> FastAPI:
    engine, session_factory = init_database(db_path)
    with session_factory() as session:
        seed_database(session)

    app = FastAPI(title="Beastmatch", version=ENGINE_VERSION)
    app.state.engine = engine
    app.state.session_factory = session_factory

    def get_session(request: Request) -> Iterator[Session]:
        session = request.app.state.session_factory()
        try:
            yield session
        finally:
            session.close()

    def _map_errors(exc: Exception) -> HTTPException:
        if isinstance(exc, services.NotFoundError):
            return HTTPException(status_code=404, detail=str(exc))
        if isinstance(exc, services.ImmutableError):
            return HTTPException(status_code=403, detail=str(exc))
        if isinstance(exc, services.ConflictError):
            return HTTPException(status_code=409, detail=str(exc))
        if isinstance(exc, services.ValidationFailed):
            return HTTPException(status_code=400, detail=str(exc))
        raise exc

    @app.get("/health")
    def health():
        return {"status": "ok", "engine_version": ENGINE_VERSION, "schema_version": get_schema_version(engine)}

    @app.get("/api/species")
    def list_species(profile_id: int | None = None, session: Session = Depends(get_session)):
        try:
            defs = services.species_for_profile(session, profile_id)
        except services.NotFoundError as exc:
            raise _map_errors(exc) from exc
        return [d.model_dump(mode="json") for d in defs]

    @app.get("/api/profiles")
    def list_profiles(session: Session = Depends(get_session)):
        return [_profile_out(row) for row in services.list_profiles(session)]

    @app.post("/api/profiles", status_code=201)
    def create_profile(body: ProfileCreate, session: Session = Depends(get_session)):
        try:
            row = services.create_profile(session, body.name, parent_id=body.parent_id)
        except (services.NotFoundError, services.ConflictError, services.ValidationFailed) as exc:
            raise _map_errors(exc) from exc
        return _profile_out(row)

    @app.get("/api/profiles/{profile_id}")
    def get_profile(profile_id: int, session: Session = Depends(get_session)):
        try:
            return _profile_out(services.get_profile(session, profile_id))
        except services.NotFoundError as exc:
            raise _map_errors(exc) from exc

    @app.post("/api/profiles/{profile_id}/clone", status_code=201)
    def clone_profile(profile_id: int, body: ProfileClone, session: Session = Depends(get_session)):
        try:
            return _profile_out(services.clone_profile(session, profile_id, body.name))
        except (services.NotFoundError, services.ConflictError, services.ValidationFailed) as exc:
            raise _map_errors(exc) from exc

    @app.put("/api/profiles/{profile_id}/stats/{species_slug}/{stat_key}")
    def edit_stat(profile_id: int, species_slug: str, stat_key: str, body: StatEdit, session: Session = Depends(get_session)):
        provided = body.model_fields_set
        try:
            row = services.update_stat(
                session,
                profile_id,
                species_slug,
                stat_key,
                value=body.value,
                unit=body.unit if "unit" in provided else services._UNSET,
                source=body.source if "source" in provided else services._UNSET,
                confidence=body.confidence if "confidence" in provided else None,
                note=body.note if "note" in provided else None,
            )
        except (services.NotFoundError, services.ImmutableError, services.ValidationFailed) as exc:
            raise _map_errors(exc) from exc
        return {
            "profile_id": row.profile_id,
            "species_id": row.species_id,
            "stat_key": row.stat_key,
            "value": row.value,
            "unit": row.unit,
            "source": row.source_id,
            "confidence": row.confidence,
            "note": row.note,
        }

    @app.post("/api/profiles/{profile_id}/reset")
    def reset_profile(profile_id: int, session: Session = Depends(get_session)):
        try:
            return _profile_out(services.reset_profile(session, profile_id))
        except services.NotFoundError as exc:
            raise _map_errors(exc) from exc

    @app.get("/api/profiles/{profile_id}/export")
    def export_profile(profile_id: int, session: Session = Depends(get_session)):
        try:
            payload = services.export_profile(session, profile_id)
        except services.NotFoundError as exc:
            raise _map_errors(exc) from exc
        return JSONResponse(content=payload, headers={"X-Profile-Name": payload["name"]})

    @app.post("/api/profiles/import", status_code=201)
    def import_profile(body: ProfileImport, session: Session = Depends(get_session)):
        try:
            row = services.import_profile(session, body.model_dump(mode="json"))
        except (services.ConflictError, services.ValidationFailed) as exc:
            raise _map_errors(exc) from exc
        return _profile_out(row)

    @app.get("/api/formats")
    def formats():
        return FORMATS

    @app.get("/api/presets")
    def presets():
        return PRESETS

    static_dir = Path(__file__).resolve().parent / "static"
    if static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")

    return app
