"""FastAPI application factory (Sprint 1 data-layer API).

Serves species/profiles/formats/presets from the seeded SQLite DB.
Static placeholder page at / until the Sprint 4 frontend lands.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import time
from collections.abc import Iterator
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi import WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from backend import services
from backend.arena import ArenaSession
from backend.db import BatchRow, CalibrationRunRow, ReplayRow, RunRow, ScenarioRow, SolverJobRow, SweepRow, default_db_path, get_schema_version, init_database
from backend.logging_config import configure_logging
from backend.jobs import JobManager, create_scenario_row, resolved_species_map
from backend.schemas import (
    BatchCreate,
    CalibrationCreate,
    ProfileClone,
    ProfileCreate,
    ProfileImport,
    ProfileOut,
    ReplayCreate,
    ScenarioCreate,
    SolverCreate,
    SweepCreate,
    StatEdit,
)
from backend.seed import seed_database
from beastmatch import ENGINE_VERSION, __version__ as APP_VERSION
from beastmatch.solver import MEME_COUNTS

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
    resolved_db_path = Path(db_path) if db_path else default_db_path()
    log_path = configure_logging(resolved_db_path)
    engine, session_factory = init_database(resolved_db_path)
    with session_factory() as session:
        seed_database(session)
        # Jobs interrupted by a server restart can never finish: mark them cancelled.
        for row_model in (BatchRow, SolverJobRow, CalibrationRunRow, SweepRow):
            session.execute(
                update(row_model)
                .where(row_model.status.in_(["queued", "running"]))
                .values(status="cancelled", error="server restarted")
            )
        session.commit()

    app = FastAPI(title="Beastmatch", version=APP_VERSION)
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.db_path = resolved_db_path
    app.state.log_path = log_path

    import logging as _logging

    _logger = _logging.getLogger(__name__)

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception):
        _logger.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"error": "internal server error", "detail": str(exc)})
    app.state.job_manager = JobManager(session_factory)
    job_manager: JobManager = app.state.job_manager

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

    @app.get("/api/settings")
    def settings():
        return {
            "app_version": APP_VERSION,
            "engine_version": ENGINE_VERSION,
            "schema_version": get_schema_version(engine),
            "db_path": str(resolved_db_path),
            "data_dir": str(resolved_db_path.parent),
            "log_path": str(log_path),
        }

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

    # -- scenarios / batches / solver (Sprint 3 API completion) -------------------

    def _batch_payload(session: Session, row: BatchRow) -> dict:
        summary = json.loads(row.summary_json) if row.summary_json else None
        runs_count = len(session.scalars(select(RunRow.run_idx).where(RunRow.batch_id == row.id)).all())
        scenario = session.get(ScenarioRow, row.scenario_id)
        return {
            "id": row.id,
            "scenario_id": row.scenario_id,
            "profile_id": row.profile_id,
            "solver_id": row.solver_id,
            "tier": row.tier,
            "n_runs": row.n_runs,
            "base_seed": row.base_seed,
            "engine_version": row.engine_version,
            "status": row.status,
            "error": row.error,
            "started_at": row.started_at,
            "finished_at": row.finished_at,
            "created_at": row.created_at,
            "runs_count": runs_count,
            "summary": summary,
            "scenario_name": scenario.name if scenario else None,
            "scenario_format": scenario.format if scenario else None,
        }

    def _get_batch(session: Session, batch_id: int) -> BatchRow:
        row = session.get(BatchRow, batch_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"batch {batch_id} not found")
        return row

    def _get_scenario(session: Session, scenario_id: int) -> ScenarioRow:
        row = session.get(ScenarioRow, scenario_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"scenario {scenario_id} not found")
        return row

    def _scenario_payload(row: ScenarioRow) -> dict:
        return {
            "id": row.id,
            "name": row.name,
            "format": row.format,
            "config_hash": row.config_hash,
            "created_at": row.created_at,
            "config": json.loads(row.config_json),
        }

    @app.post("/api/scenarios", status_code=201)
    def create_scenario(body: ScenarioCreate, session: Session = Depends(get_session)):
        row = create_scenario_row(session, body.name or body.config.format, body.config)
        return _scenario_payload(row)

    @app.get("/api/scenarios")
    def list_scenarios(session: Session = Depends(get_session)):
        rows = session.scalars(select(ScenarioRow).order_by(ScenarioRow.id.desc())).all()
        return [
            {"id": r.id, "name": r.name, "format": r.format, "config_hash": r.config_hash, "created_at": r.created_at}
            for r in rows
        ]

    @app.get("/api/scenarios/{scenario_id}")
    def get_scenario(scenario_id: int, session: Session = Depends(get_session)):
        return _scenario_payload(_get_scenario(session, scenario_id))

    @app.post("/api/batches", status_code=202)
    def create_batch(body: BatchCreate, session: Session = Depends(get_session)):
        if body.tier != "A":
            raise HTTPException(status_code=400, detail="only Tier A batches are available (Tier B is Sprint 5)")
        if body.config is not None:
            scenario = create_scenario_row(session, body.config.format, body.config)
        elif body.scenario_id is not None:
            scenario = _get_scenario(session, body.scenario_id)
        else:
            raise HTTPException(status_code=400, detail="provide either scenario_id or config")
        try:
            profile = services.get_profile(session, body.profile_id) if body.profile_id is not None else services.default_profile(session)
        except services.NotFoundError as exc:
            raise _map_errors(exc) from exc
        batch = BatchRow(
            scenario_id=scenario.id,
            profile_id=profile.id,
            tier="A",
            n_runs=body.n_runs,
            base_seed=body.seed,
            engine_version=ENGINE_VERSION,
            status="queued",
        )
        session.add(batch)
        session.commit()
        session.refresh(batch)
        job_manager.start_batch(batch.id, body.n_runs, workers=body.workers)
        payload = _batch_payload(session, batch)
        payload["job"] = job_manager.snapshot("batch", batch.id)
        return payload

    @app.get("/api/batches")
    def list_batches(session: Session = Depends(get_session)):
        rows = session.scalars(select(BatchRow).order_by(BatchRow.id.desc()).limit(200)).all()
        return [_batch_payload(session, r) for r in rows]

    @app.get("/api/batches/{batch_id}")
    def get_batch(batch_id: int, session: Session = Depends(get_session)):
        return _batch_payload(session, _get_batch(session, batch_id))

    @app.get("/api/batches/{batch_id}/runs")
    def list_runs(batch_id: int, limit: int = 1000, offset: int = 0, session: Session = Depends(get_session)):
        _get_batch(session, batch_id)
        limit = max(1, min(limit, 10000))
        offset = max(0, offset)
        rows = session.scalars(
            select(RunRow).where(RunRow.batch_id == batch_id).order_by(RunRow.run_idx).limit(limit).offset(offset)
        ).all()
        return [
            {
                "run_idx": r.run_idx,
                "outcome": r.outcome,
                "duration_s": r.duration_s,
                "you_survival_s": r.you_survival_s,
                "stats": json.loads(r.stats_json or "{}"),
            }
            for r in rows
        ]

    @app.post("/api/batches/{batch_id}/cancel")
    def cancel_batch(batch_id: int, session: Session = Depends(get_session)):
        batch = _get_batch(session, batch_id)
        if job_manager.cancel("batch", batch_id):
            return {"id": batch_id, "status": "cancelling"}
        raise HTTPException(status_code=409, detail=f"batch {batch_id} is not running (status={batch.status})")

    @app.delete("/api/batches/{batch_id}")
    def delete_batch(batch_id: int, session: Session = Depends(get_session)):
        batch = _get_batch(session, batch_id)
        snap = job_manager.snapshot("batch", batch_id)
        if snap and snap["status"] in ("queued", "running"):
            job_manager.cancel("batch", batch_id)
            return {"id": batch_id, "deleted": False, "status": "cancelling"}
        session.execute(delete(RunRow).where(RunRow.batch_id == batch_id))
        session.delete(batch)
        session.commit()
        return {"id": batch_id, "deleted": True}

    @app.get("/api/batches/{batch_id}/export")
    def export_batch(batch_id: int, format: str = "json", session: Session = Depends(get_session)):
        batch = _get_batch(session, batch_id)
        payload = _batch_payload(session, batch)
        scenario = _get_scenario(session, batch.scenario_id)
        payload["scenario"] = _scenario_payload(scenario)
        if format == "csv":
            rows = session.scalars(select(RunRow).where(RunRow.batch_id == batch_id).order_by(RunRow.run_idx)).all()
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["run_idx", "outcome", "duration_s", "you_survival_s"])
            for r in rows:
                writer.writerow([r.run_idx, r.outcome, r.duration_s, r.you_survival_s])
            return PlainTextResponse(
                buf.getvalue(),
                media_type="text/csv",
                headers={"Content-Disposition": f'attachment; filename="batch-{batch_id}.csv"'},
            )
        if format != "json":
            raise HTTPException(status_code=400, detail="format must be json or csv")
        runs = session.scalars(select(RunRow).where(RunRow.batch_id == batch_id).order_by(RunRow.run_idx)).all()
        payload["runs"] = [
            {"run_idx": r.run_idx, "outcome": r.outcome, "duration_s": r.duration_s, "you_survival_s": r.you_survival_s}
            for r in runs
        ]
        return payload

    async def _event_stream(kind: str, job_id: int, request: Request):
        while True:
            if await request.is_disconnected():
                return
            snap = job_manager.snapshot(kind, job_id)
            if snap is None:
                # Job predates this process (finished before restart): report DB status once.
                with job_manager._factory() as session:
                    row = session.get(BatchRow if kind == "batch" else SolverJobRow, job_id)
                    status = row.status if row else "error"
                yield f"event: {status}\ndata: {json.dumps({'kind': kind, 'id': job_id, 'status': status})}\n\n"
                return
            yield f"event: progress\ndata: {json.dumps(snap)}\n\n"
            if snap["status"] in ("done", "cancelled", "error"):
                yield f"event: {snap['status']}\ndata: {json.dumps(snap)}\n\n"
                return
            await asyncio.sleep(0.25)

    @app.get("/api/batches/{batch_id}/events")
    async def batch_events(batch_id: int, request: Request, session: Session = Depends(get_session)):
        _get_batch(session, batch_id)
        return StreamingResponse(_event_stream("batch", batch_id, request), media_type="text/event-stream")

    @app.get("/api/meme/counts")
    def meme_counts():
        return {"counts": MEME_COUNTS, "species": list(MEME_COUNTS)}

    @app.post("/api/solver/meme", status_code=202)
    def create_solver(body: SolverCreate, session: Session = Depends(get_session)):
        if body.preset not in ("meme_canon", "realistic", "custom"):
            raise HTTPException(status_code=400, detail=f"unknown preset {body.preset!r}")
        if body.targeting not in ("nearest", "you_first", "weakest_first"):
            raise HTTPException(status_code=400, detail=f"unknown targeting {body.targeting!r}")
        try:
            profile = services.get_profile(session, body.profile_id) if body.profile_id is not None else services.default_profile(session)
        except services.NotFoundError as exc:
            raise _map_errors(exc) from exc
        job = SolverJobRow(
            status="queued",
            profile_id=profile.id,
            n_runs=body.n_runs,
            base_seed=body.seed,
            params_json=json.dumps(
                {
                    "preset": body.preset,
                    "targeting": body.targeting,
                    "aggression_overrides": body.aggression_overrides,
                    "attackers_allied": body.attackers_allied,
                }
            ),
        )
        session.add(job)
        session.commit()
        session.refresh(job)
        job_manager.start_solver(job.id, 36 * body.n_runs)
        return {"id": job.id, "status": "queued", "n_runs_per_pair": body.n_runs, "pairs": 36}

    @app.get("/api/solver/{solver_id}")
    def get_solver(solver_id: int, session: Session = Depends(get_session)):
        job = session.get(SolverJobRow, solver_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"solver job {solver_id} not found")
        snap = job_manager.snapshot("solver", solver_id)
        result = {
            "id": job.id,
            "status": (snap["status"] if snap else job.status),
            "done": snap["done"] if snap else None,
            "total": snap["total"] if snap else 36 * job.n_runs,
            "error": job.error,
            "n_runs_per_pair": job.n_runs,
            "base_seed": job.base_seed,
            "params": json.loads(job.params_json or "{}"),
            "rankings": None,
        }
        if job.status == "done":
            rankings = []
            batch_rows = session.scalars(select(BatchRow).where(BatchRow.solver_id == job.id)).all()
            for batch in batch_rows:
                scenario = _get_scenario(session, batch.scenario_id)
                cfg = json.loads(scenario.config_json)
                defenders = [g["species"] for g in cfg["sides"][0]["groups"]]
                summary = json.loads(batch.summary_json or "{}")
                rankings.append(
                    {
                        "defenders": defenders,
                        "batch_id": batch.id,
                        "win_rate": summary.get("defender_win_rate"),
                        "ci_low": (summary.get("defender_win_ci") or [None])[0],
                        "ci_high": (summary.get("defender_win_ci") or [None, None])[1],
                        "outcomes": summary.get("outcomes"),
                        "you_survival_mean_s": summary.get("you_survival_mean_s"),
                    }
                )
            rankings.sort(key=lambda r: (-(r["win_rate"] or 0), r["defenders"]))
            for rank, row in enumerate(rankings, start=1):
                row["rank"] = rank
            result["rankings"] = rankings
        return result

    @app.post("/api/solver/{solver_id}/cancel")
    def cancel_solver(solver_id: int, session: Session = Depends(get_session)):
        job = session.get(SolverJobRow, solver_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"solver job {solver_id} not found")
        if job_manager.cancel("solver", solver_id):
            return {"id": solver_id, "status": "cancelling"}
        raise HTTPException(status_code=409, detail=f"solver job {solver_id} is not running (status={job.status})")

    @app.get("/api/solver/{solver_id}/events")
    async def solver_events(solver_id: int, request: Request, session: Session = Depends(get_session)):
        if session.get(SolverJobRow, solver_id) is None:
            raise HTTPException(status_code=404, detail=f"solver job {solver_id} not found")
        return StreamingResponse(_event_stream("solver", solver_id, request), media_type="text/event-stream")

    # -- calibration (Sprint 7) -----------------------------------------------------

    def _calibration_payload(row: CalibrationRunRow) -> dict:
        snap = job_manager.snapshot("calibration", row.id)
        return {
            "id": row.id,
            "status": snap["status"] if snap else row.status,
            "done": snap["done"] if snap else None,
            "total": snap["total"] if snap else None,
            "error": row.error,
            "engine_version": row.engine_version,
            "params": json.loads(row.params_json or "{}"),
            "results": json.loads(row.results_json) if row.results_json else None,
            "created_at": row.created_at,
            "finished_at": row.finished_at,
        }

    @app.post("/api/calibration/run", status_code=202)
    def start_calibration(body: CalibrationCreate, session: Session = Depends(get_session)):
        from beastmatch.calibration import FIT_CANDIDATES, calibration_suite

        cases = calibration_suite()
        if body.quick:
            cases = [c for c in cases if not c.name.startswith("meme_")]
        params = {
            "quick": body.quick,
            "fit": body.fit,
            "n_a": 50 if body.quick else 100,
            "n_b": 10 if body.quick else 20,
            "seed": 42,
        }
        row = CalibrationRunRow(
            status="queued",
            profile_id=services.default_profile(session).id,
            engine_version=ENGINE_VERSION,
            params_json=json.dumps(params),
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        total_units = len(cases) * (1 + (len(FIT_CANDIDATES) if body.fit else 0))
        job_manager.start_calibration(row.id, total_units)
        return _calibration_payload(row)

    @app.get("/api/calibration/latest")
    def latest_calibration(session: Session = Depends(get_session)):
        row = session.scalars(select(CalibrationRunRow).order_by(CalibrationRunRow.id.desc())).first()
        if row is None:
            raise HTTPException(status_code=404, detail="no calibration runs yet")
        return _calibration_payload(row)

    @app.get("/api/calibration/{run_id}")
    def get_calibration(run_id: int, session: Session = Depends(get_session)):
        row = session.get(CalibrationRunRow, run_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"calibration run {run_id} not found")
        return _calibration_payload(row)

    # -- sweeps (Sprint 8) -----------------------------------------------------------

    def _sweep_payload(row: SweepRow) -> dict:
        snap = job_manager.snapshot("sweep", row.id)
        return {
            "id": row.id,
            "kind": row.kind,
            "status": snap["status"] if snap else row.status,
            "done": snap["done"] if snap else None,
            "total": snap["total"] if snap else None,
            "error": row.error,
            "engine_version": row.engine_version,
            "params": json.loads(row.params_json or "{}"),
            "results": json.loads(row.results_json) if row.results_json else None,
            "created_at": row.created_at,
            "finished_at": row.finished_at,
        }

    @app.post("/api/sweeps", status_code=202)
    def create_sweep(body: SweepCreate, session: Session = Depends(get_session)):
        if body.kind not in ("aggression", "count", "tornado"):
            raise HTTPException(status_code=400, detail=f"unknown sweep kind {body.kind!r}")
        if body.kind == "aggression" and (not body.species or not body.values):
            raise HTTPException(status_code=400, detail="aggression sweep needs species and values")
        if body.kind == "count" and (not body.species or not body.counts):
            raise HTTPException(status_code=400, detail="count sweep needs species and counts")
        try:
            profile = services.get_profile(session, body.profile_id) if body.profile_id is not None else services.default_profile(session)
        except services.NotFoundError as exc:
            raise _map_errors(exc) from exc
        params = body.model_dump(mode="json")
        params["config"] = body.config.canonical_json() and json.loads(body.config.canonical_json())
        row = SweepRow(
            kind=body.kind,
            status="queued",
            profile_id=profile.id,
            engine_version=ENGINE_VERSION,
            params_json=json.dumps(params),
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        if body.kind == "tornado":
            total_units = 29
        elif body.kind == "aggression":
            total_units = len(body.values or [])
        else:
            total_units = len(body.counts or [])
        job_manager.start_sweep(row.id, total_units)
        return _sweep_payload(row)

    @app.get("/api/sweeps")
    def list_sweeps(session: Session = Depends(get_session)):
        rows = session.scalars(select(SweepRow).order_by(SweepRow.id.desc()).limit(100)).all()
        return [_sweep_payload(r) for r in rows]

    @app.get("/api/sweeps/{sweep_id}")
    def get_sweep(sweep_id: int, session: Session = Depends(get_session)):
        row = session.get(SweepRow, sweep_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"sweep {sweep_id} not found")
        return _sweep_payload(row)

    # -- replays + Live Arena WebSocket (Sprint 6) --------------------------------

    def _replay_payload(row: ReplayRow) -> dict:
        return {
            "id": row.id,
            "scenario_id": row.scenario_id,
            "profile_id": row.profile_id,
            "tier": row.tier,
            "seed": row.seed,
            "engine_version": row.engine_version,
            "engine_mismatch": row.engine_version != ENGINE_VERSION,
            "created_at": row.created_at,
        }

    @app.post("/api/replays", status_code=201)
    def create_replay(body: ReplayCreate, session: Session = Depends(get_session)):
        if body.config is not None:
            scenario = create_scenario_row(session, body.config.format, body.config)
            cfg = body.config
        elif body.scenario_id is not None:
            scenario = _get_scenario(session, body.scenario_id)
            from beastmatch.config import ScenarioConfig as _SC

            cfg = _SC.model_validate(json.loads(scenario.config_json))
        else:
            raise HTTPException(status_code=400, detail="provide either scenario_id or config")
        try:
            profile = services.get_profile(session, body.profile_id) if body.profile_id is not None else services.default_profile(session)
        except services.NotFoundError as exc:
            raise _map_errors(exc) from exc
        row = ReplayRow(
            scenario_id=scenario.id,
            profile_id=profile.id,
            tier="B",
            seed=body.seed,
            engine_version=ENGINE_VERSION,
            config_json=cfg.canonical_json(),
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return _replay_payload(row)

    @app.get("/api/replays/{replay_id}")
    def get_replay(replay_id: int, session: Session = Depends(get_session)):
        row = session.get(ReplayRow, replay_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"replay {replay_id} not found")
        return _replay_payload(row)

    @app.websocket("/ws/arena/{replay_id}")
    async def arena_ws(websocket: WebSocket, replay_id: int):
        await websocket.accept()
        with job_manager._factory() as session:
            row = session.get(ReplayRow, replay_id)
            if row is None:
                await websocket.send_json({"type": "error", "error": f"replay {replay_id} not found"})
                await websocket.close(code=4404)
                return
            from beastmatch.config import ScenarioConfig as _SC

            cfg = _SC.model_validate(json.loads(row.config_json))
            species_map = resolved_species_map(session, row.profile_id)
            replay_engine = row.engine_version
            seed = row.seed
        arena = await asyncio.to_thread(ArenaSession, cfg, species_map, seed)
        world = arena.world
        await websocket.send_json(
            {
                "type": "meta",
                "replay_id": replay_id,
                "engine_version": ENGINE_VERSION,
                "replay_engine_version": replay_engine,
                "engine_mismatch": replay_engine != ENGINE_VERSION,
                "seed": seed,
                "arena_size_m": float(world.arena_half * 2),
                "species": [{"slug": s.slug, "name": s.name} for s in world.species_list],
                "sides": list(world.side_names),
            }
        )
        await websocket.send_bytes(arena.frame_bytes())
        await websocket.send_json(arena.stats())

        playing = True
        speed = 1.0
        credit = 0.0
        last = time.monotonic()
        last_stats = 0.0
        end_sent = arena.ended
        if end_sent:
            await websocket.send_json({"type": "event", "event": "end", "outcome": arena.outcome, "t": arena.t})
        try:
            while True:
                now = time.monotonic()
                elapsed = now - last
                last = now
                try:
                    raw = await asyncio.wait_for(websocket.receive_text(), timeout=0.05)
                except TimeoutError:
                    raw = None
                # WebSocketDisconnect propagates to the outer handler (do not swallow:
                # receive_text on a closed socket raises it repeatedly -> busy loop)
                if raw is not None:
                    try:
                        op = json.loads(raw)
                    except Exception:
                        op = {}
                    action = op.get("op")
                    if action == "pause":
                        playing = False
                        await websocket.send_json(arena.stats())
                    elif action == "play":
                        playing = True
                    elif action == "speed":
                        try:
                            speed = min(max(float(op.get("value", 1.0)), 0.25), 16.0)
                        except Exception:
                            pass
                        await websocket.send_json(arena.stats())
                    elif action == "seek":
                        try:
                            target_t = float(op.get("t", 0.0))
                        except Exception:
                            target_t = 0.0
                        await asyncio.to_thread(arena.seek, target_t)
                        credit = 0.0
                        end_sent = arena.ended
                        await websocket.send_bytes(arena.frame_bytes())
                        await websocket.send_json(arena.stats())
                        if end_sent:
                            await websocket.send_json({"type": "event", "event": "end", "outcome": arena.outcome, "t": arena.t})
                    elif action == "ping":
                        await websocket.send_json({"type": "pong"})
                if playing and not arena.ended:
                    credit += elapsed * speed
                    steps = int(credit / 0.1)
                    credit -= steps * 0.1
                    if credit > 0.1 * 64:
                        credit = 0.1 * 64  # drop backlog rather than spiral after a stall
                    if steps > 0:
                        events = await asyncio.to_thread(arena.advance, min(steps, 64))
                        await websocket.send_bytes(arena.frame_bytes())
                        for event in events:
                            await websocket.send_json({"type": "event", **event})
                        if time.monotonic() - last_stats >= 0.25 or arena.ended:
                            last_stats = time.monotonic()
                            await websocket.send_json(arena.stats())
                        if arena.ended and not end_sent:
                            end_sent = True
                            await websocket.send_json({"type": "event", "event": "end", "outcome": arena.outcome, "t": arena.t})
                            await websocket.send_json(arena.stats())
        except WebSocketDisconnect:
            return

    static_dir = Path(__file__).resolve().parent / "static"
    if static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")

    return app
