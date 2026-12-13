"""Background batch/solver job manager with DB persistence (Sprint 3/4).

Jobs run on daemon threads in the server process; the heavy Monte Carlo
work happens in the engine's process pool (`beastmatch.runner`).
Progress lives in memory for SSE/polling and is mirrored to DB statuses;
results (runs + summary) are persisted on completion or cancellation.
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend import services
from backend.db import BatchRow, CalibrationRunRow, RunRow, ScenarioRow, SolverJobRow, SweepRow
from beastmatch import ENGINE_VERSION
from beastmatch.analysis import summarize_batch
from beastmatch.config import ScenarioConfig
from beastmatch.runner import BatchCancelled, auto_workers, run_batch_parallel
from beastmatch.solver import solve_meme
from beastmatch.species import resolve_species

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class JobState:
    kind: str  # "batch" | "solver"
    job_id: int
    status: str = "queued"
    done: int = 0
    total: int = 0
    error: str | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def snapshot(self) -> dict:
        return {"kind": self.kind, "id": self.job_id, "status": self.status, "done": self.done, "total": self.total, "error": self.error}


def resolved_species_map(session: Session, profile_id: int | None) -> dict:
    return {d.slug: resolve_species(d) for d in services.species_for_profile(session, profile_id)}


def create_scenario_row(session: Session, name: str, cfg: ScenarioConfig) -> ScenarioRow:
    row = ScenarioRow(name=name, format=cfg.format, config_json=cfg.canonical_json(), config_hash=cfg.config_hash())
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def _run_stats_json(result) -> str:
    return json.dumps(
        {
            "survivors_by_species": result.survivors_by_species,
            "dead_by_species": result.dead_by_species,
            "final_counts": result.final_counts,
        }
    )


def _save_results_to_batch(session: Session, batch: BatchRow, results: list, status: str, error: str | None = None) -> None:
    session.execute(RunRow.__table__.delete().where(RunRow.batch_id == batch.id))
    for idx, result in enumerate(results):
        session.add(
            RunRow(
                batch_id=batch.id,
                run_idx=idx,
                outcome=result.outcome,
                duration_s=result.duration_s,
                you_survival_s=result.you_survival_s,
                stats_json=_run_stats_json(result),
            )
        )
    batch.summary_json = json.dumps(summarize_batch(results, include_casualty_bands=True).to_dict()) if results else None
    batch.status = status
    batch.error = error
    batch.finished_at = _now()
    session.commit()


class JobManager:
    def __init__(self, session_factory):
        self._factory = session_factory
        self._jobs: dict[tuple[str, int], JobState] = {}
        self._lock = threading.Lock()

    # -- state ---------------------------------------------------------------

    def _register(self, kind: str, job_id: int, total: int) -> JobState:
        state = JobState(kind=kind, job_id=job_id, total=total)
        with self._lock:
            self._jobs[(kind, job_id)] = state
        return state

    def snapshot(self, kind: str, job_id: int) -> dict | None:
        with self._lock:
            state = self._jobs.get((kind, job_id))
        return state.snapshot() if state else None

    def cancel(self, kind: str, job_id: int) -> bool:
        with self._lock:
            state = self._jobs.get((kind, job_id))
        if state is None:
            return False
        state.cancel_event.set()
        return True

    # -- batches ---------------------------------------------------------------

    def start_batch(self, batch_id: int, total_runs: int, workers: int = 0) -> JobState:
        state = self._register("batch", batch_id, total_runs)
        thread = threading.Thread(target=self._run_batch, args=(batch_id, state, workers), daemon=True)
        thread.start()
        return state

    def _run_batch(self, batch_id: int, state: JobState, workers: int) -> None:
        session = self._factory()
        try:
            batch = session.get(BatchRow, batch_id)
            scenario = session.get(ScenarioRow, batch.scenario_id)
            cfg = ScenarioConfig.model_validate(json.loads(scenario.config_json))
            species_map = resolved_species_map(session, batch.profile_id)
            batch.status = "running"
            batch.started_at = _now()
            batch.engine_version = ENGINE_VERSION
            session.commit()
            state.status = "running"

            def progress(done: int, total: int) -> None:
                state.done = done
                state.total = total

            results = run_batch_parallel(
                cfg,
                species_map,
                base_seed=batch.base_seed,
                n_runs=batch.n_runs,
                workers=workers or auto_workers(),
                record_timelines=min(batch.n_runs, 20),
                progress_callback=progress,
                cancel_event=state.cancel_event,
            )
            _save_results_to_batch(session, batch, results, status="done")
            state.status = "done"
            state.done = len(results)
        except BatchCancelled as exc:
            batch = session.get(BatchRow, batch_id)
            if batch is not None:
                _save_results_to_batch(session, batch, exc.partial_results, status="cancelled", error=str(exc))
            state.status = "cancelled"
            state.done = len(exc.partial_results)
            state.error = str(exc)
        except Exception as exc:  # surfaced via status/SSE, and logged server-side
            logger.exception("background job failed")
            try:
                batch = session.get(BatchRow, batch_id)
                if batch is not None:
                    batch.status = "error"
                    batch.error = f"{type(exc).__name__}: {exc}"
                    batch.finished_at = _now()
                    session.commit()
            except Exception:
                session.rollback()
            state.status = "error"
            state.error = f"{type(exc).__name__}: {exc}"
        finally:
            session.close()

    # -- solver ------------------------------------------------------------------

    def start_solver(self, solver_id: int, total_runs: int) -> JobState:
        state = self._register("solver", solver_id, total_runs)
        thread = threading.Thread(target=self._run_solver, args=(solver_id, state), daemon=True)
        thread.start()
        return state

    def _run_solver(self, solver_id: int, state: JobState) -> None:
        session = self._factory()
        try:
            job = session.get(SolverJobRow, solver_id)
            params = json.loads(job.params_json or "{}")
            species_map = resolved_species_map(session, job.profile_id)
            job.status = "running"
            session.commit()
            state.status = "running"

            def progress(done: int, total: int) -> None:
                state.done = done
                state.total = total

            def persist_pair(pair, cfg, pair_results, summary) -> None:
                scenario = create_scenario_row(session, f"meme:{pair[0]}+{pair[1]}", cfg)
                batch = BatchRow(
                    scenario_id=scenario.id,
                    profile_id=job.profile_id or services.default_profile(session).id,
                    solver_id=job.id,
                    tier="A",
                    n_runs=len(pair_results),
                    base_seed=job.base_seed,
                    engine_version=ENGINE_VERSION,
                    status="done",
                    started_at=_now(),
                    finished_at=_now(),
                    summary_json=json.dumps(summary.to_dict()),
                )
                session.add(batch)
                session.flush()
                for idx, result in enumerate(pair_results):
                    session.add(
                        RunRow(
                            batch_id=batch.id,
                            run_idx=idx,
                            outcome=result.outcome,
                            duration_s=result.duration_s,
                            you_survival_s=result.you_survival_s,
                            stats_json=_run_stats_json(result),
                        )
                    )
                session.commit()

            solve_meme(
                species_map,
                n_runs=job.n_runs,
                base_seed=job.base_seed,
                preset=params.get("preset", "meme_canon"),
                targeting=params.get("targeting", "nearest"),
                aggression_overrides=params.get("aggression_overrides") or None,
                attackers_allied=bool(params.get("attackers_allied", True)),
                workers=auto_workers(),
                progress_callback=progress,
                on_pair_complete=persist_pair,
                cancel_event=state.cancel_event,
            )
            session.refresh(job)
            job.status = "done"
            job.finished_at = _now()
            session.commit()
            state.status = "done"
            state.done = state.total
        except BatchCancelled as exc:
            try:
                job = session.get(SolverJobRow, solver_id)
                if job is not None:
                    job.status = "cancelled"
                    job.error = str(exc)
                    job.finished_at = _now()
                    session.commit()
            except Exception:
                session.rollback()
                logger.exception("failed to persist solver cancellation")
            state.status = "cancelled"
            state.error = str(exc)
        except Exception as exc:
            logger.exception("solver job failed")
            try:
                job = session.get(SolverJobRow, solver_id)
                if job is not None:
                    job.status = "error"
                    job.error = f"{type(exc).__name__}: {exc}"
                    job.finished_at = _now()
                    session.commit()
            except Exception:
                session.rollback()
            state.status = "error"
            state.error = f"{type(exc).__name__}: {exc}"
        finally:
            session.close()

    # -- calibration ----------------------------------------------------------------

    def start_calibration(self, run_id: int, total_units: int) -> JobState:
        state = self._register("calibration", run_id, total_units)
        thread = threading.Thread(target=self._run_calibration, args=(run_id, state), daemon=True)
        thread.start()
        return state

    def _run_calibration(self, run_id: int, state: JobState) -> None:
        from beastmatch.calibration import FIT_CANDIDATES, calibration_suite, run_calibration

        session = self._factory()
        try:
            row = session.get(CalibrationRunRow, run_id)
            params = json.loads(row.params_json or "{}")
            species_map = resolved_species_map(session, row.profile_id)
            row.status = "running"
            session.commit()
            state.status = "running"

            cases = calibration_suite()
            if params.get("quick"):
                cases = [c for c in cases if not c.name.startswith("meme_")]

            def progress(done: int, total: int) -> None:
                state.done = done
                state.total = total

            report = run_calibration(
                species_map,
                cases=cases,
                n_a=int(params.get("n_a", 50 if params.get("quick") else 100)),
                n_b=int(params.get("n_b", 10 if params.get("quick") else 20)),
                base_seed=int(params.get("seed", 42)),
                workers=auto_workers(),
                fit_candidates=FIT_CANDIDATES if params.get("fit") else None,
                progress_callback=progress,
            )
            row = session.get(CalibrationRunRow, run_id)
            row.results_json = json.dumps(report)
            row.status = "done"
            row.finished_at = _now()
            session.commit()
            state.status = "done"
            state.done = state.total
        except Exception as exc:
            logger.exception("background job failed")
            try:
                row = session.get(CalibrationRunRow, run_id)
                if row is not None:
                    row.status = "error"
                    row.error = f"{type(exc).__name__}: {exc}"
                    row.finished_at = _now()
                    session.commit()
            except Exception:
                session.rollback()
            state.status = "error"
            state.error = f"{type(exc).__name__}: {exc}"
        finally:
            session.close()

    # -- sweeps ---------------------------------------------------------------------

    def start_sweep(self, sweep_id: int, total_units: int) -> JobState:
        state = self._register("sweep", sweep_id, total_units)
        thread = threading.Thread(target=self._run_sweep, args=(sweep_id, state), daemon=True)
        thread.start()
        return state

    def _run_sweep(self, sweep_id: int, state: JobState) -> None:
        from beastmatch.sweeps import aggression_sweep, count_sweep, tornado_sensitivity

        session = self._factory()
        try:
            row = session.get(SweepRow, sweep_id)
            params = json.loads(row.params_json or "{}")
            cfg = ScenarioConfig.model_validate(params["config"])
            species_map = resolved_species_map(session, row.profile_id)
            row.status = "running"
            session.commit()
            state.status = "running"
            workers = auto_workers()
            kind = row.kind
            if kind == "aggression":
                points = aggression_sweep(
                    cfg, species_map, params["species"], params["values"],
                    n_runs=int(params.get("n_runs", 100)), base_seed=int(params.get("seed", 42)), workers=workers,
                )
                results: dict = {"kind": kind, "points": points}
            elif kind == "count":
                points = count_sweep(
                    cfg, species_map, params["species"], params["counts"],
                    n_runs=int(params.get("n_runs", 100)), base_seed=int(params.get("seed", 42)),
                    side_name=params.get("side_name"), workers=workers,
                )
                results = {"kind": kind, "points": points}
            elif kind == "tornado":
                base_rate, rows = tornado_sensitivity(
                    cfg, species_map, n_runs=int(params.get("n_runs", 50)),
                    base_seed=int(params.get("seed", 42)), workers=workers,
                )
                results = {"kind": kind, "base_win_rate": base_rate, "rows": rows}
            else:
                raise ValueError(f"unknown sweep kind {kind!r}")
            row = session.get(SweepRow, sweep_id)
            row.results_json = json.dumps(results)
            row.status = "done"
            row.finished_at = _now()
            session.commit()
            state.status = "done"
            state.done = state.total
        except Exception as exc:
            logger.exception("background job failed")
            try:
                row = session.get(SweepRow, sweep_id)
                if row is not None:
                    row.status = "error"
                    row.error = f"{type(exc).__name__}: {exc}"
                    row.finished_at = _now()
                    session.commit()
            except Exception:
                session.rollback()
            state.status = "error"
            state.error = f"{type(exc).__name__}: {exc}"
        finally:
            session.close()
