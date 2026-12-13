"""SQLAlchemy models, schema migrations, and DB path resolution (Sprint 1).

Schema subset of implementation.md §5 needed for the data layer:
sources, species, profiles, species_stats, app_meta. Scenarios/batches
arrive with the Sprint 3 API.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import CheckConstraint, Float, ForeignKey, Integer, String, Text, create_engine, inspect, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

SCHEMA_VERSION = 5


class Base(DeclarativeBase):
    pass


class SourceRow(Base):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str] = mapped_column(String, nullable=True)
    url: Mapped[str] = mapped_column(String, nullable=True)
    citation: Mapped[str] = mapped_column(Text, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=True)


class SpeciesRow(Base):
    __tablename__ = "species"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String, unique=True, index=True)
    name: Mapped[str] = mapped_column(String)
    category: Mapped[str] = mapped_column(String, default="")
    icon: Mapped[str] = mapped_column(String, default="")
    flags_json: Mapped[str] = mapped_column(Text, default="{}")
    abilities_json: Mapped[str] = mapped_column(Text, default="[]")
    is_builtin: Mapped[int] = mapped_column(Integer, default=1)


class ProfileRow(Base):
    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("profiles.id"), nullable=True)
    is_default: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String, default=lambda: datetime.now(timezone.utc).isoformat())


class SpeciesStatRow(Base):
    __tablename__ = "species_stats"
    __table_args__ = (
        CheckConstraint("confidence IN ('low','med','high')", name="ck_confidence"),
    )

    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), primary_key=True)
    species_id: Mapped[int] = mapped_column(ForeignKey("species.id"), primary_key=True)
    stat_key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String, default="")
    source_id: Mapped[str | None] = mapped_column(String, nullable=True)
    confidence: Mapped[str] = mapped_column(String, default="low")
    note: Mapped[str] = mapped_column(Text, default="")


class ScenarioRow(Base):
    __tablename__ = "scenarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, default="")
    format: Mapped[str] = mapped_column(String, default="meme_pick2")
    config_json: Mapped[str] = mapped_column(Text)
    config_hash: Mapped[str] = mapped_column(String, index=True)
    created_at: Mapped[str] = mapped_column(String, default=lambda: datetime.now(timezone.utc).isoformat())


class SolverJobRow(Base):
    __tablename__ = "solver_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    status: Mapped[str] = mapped_column(String, default="queued")  # queued|running|done|cancelled|error
    profile_id: Mapped[int | None] = mapped_column(ForeignKey("profiles.id"), nullable=True)
    n_runs: Mapped[int] = mapped_column(Integer, default=0)
    base_seed: Mapped[int] = mapped_column(Integer, default=42)
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=lambda: datetime.now(timezone.utc).isoformat())
    finished_at: Mapped[str | None] = mapped_column(String, nullable=True)


class BatchRow(Base):
    __tablename__ = "batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scenario_id: Mapped[int] = mapped_column(ForeignKey("scenarios.id"))
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"))
    solver_id: Mapped[int | None] = mapped_column(ForeignKey("solver_jobs.id"), nullable=True)
    tier: Mapped[str] = mapped_column(String, default="A")
    n_runs: Mapped[int] = mapped_column(Integer, default=0)
    base_seed: Mapped[int] = mapped_column(Integer, default=42)
    engine_version: Mapped[str] = mapped_column(String, default="")
    status: Mapped[str] = mapped_column(String, default="queued")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[str | None] = mapped_column(String, nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String, nullable=True)
    summary_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=lambda: datetime.now(timezone.utc).isoformat())


class RunRow(Base):
    __tablename__ = "runs"

    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), primary_key=True)
    run_idx: Mapped[int] = mapped_column(Integer, primary_key=True)
    outcome: Mapped[str] = mapped_column(String)
    duration_s: Mapped[float] = mapped_column(Float)
    you_survival_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    stats_json: Mapped[str] = mapped_column(Text, default="{}")


class ReplayRow(Base):
    __tablename__ = "replays"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scenario_id: Mapped[int | None] = mapped_column(ForeignKey("scenarios.id"), nullable=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"))
    tier: Mapped[str] = mapped_column(String, default="B")
    seed: Mapped[int] = mapped_column(Integer, default=42)
    engine_version: Mapped[str] = mapped_column(String, default="")
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[str] = mapped_column(String, default=lambda: datetime.now(timezone.utc).isoformat())


class CalibrationRunRow(Base):
    __tablename__ = "calibration_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    status: Mapped[str] = mapped_column(String, default="queued")
    profile_id: Mapped[int | None] = mapped_column(ForeignKey("profiles.id"), nullable=True)
    engine_version: Mapped[str] = mapped_column(String, default="")
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    results_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=lambda: datetime.now(timezone.utc).isoformat())
    finished_at: Mapped[str | None] = mapped_column(String, nullable=True)


class SweepRow(Base):
    __tablename__ = "sweeps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String, default="aggression")  # aggression|count|tornado
    status: Mapped[str] = mapped_column(String, default="queued")
    profile_id: Mapped[int | None] = mapped_column(ForeignKey("profiles.id"), nullable=True)
    engine_version: Mapped[str] = mapped_column(String, default="")
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    results_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=lambda: datetime.now(timezone.utc).isoformat())
    finished_at: Mapped[str | None] = mapped_column(String, nullable=True)


class AppMetaRow(Base):
    __tablename__ = "app_meta"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(String)


# -- migrations -----------------------------------------------------------------


def _migrate_v1(engine) -> None:
    Base.metadata.create_all(engine)


def _migrate_v2(engine) -> None:
    # Sprint 3/4: scenarios/batches/runs/solver_jobs (create_all only adds missing tables)
    Base.metadata.create_all(engine)


def _migrate_v3(engine) -> None:
    # Sprint 6: replays table (seed + config + engine_version pin)
    Base.metadata.create_all(engine)


def _migrate_v4(engine) -> None:
    # Sprint 7: calibration_runs table
    Base.metadata.create_all(engine)


def _migrate_v5(engine) -> None:
    # Sprint 8: sweeps table
    Base.metadata.create_all(engine)


MIGRATIONS = {1: _migrate_v1, 2: _migrate_v2, 3: _migrate_v3, 4: _migrate_v4, 5: _migrate_v5}


def get_schema_version(engine) -> int:
    if not inspect(engine).has_table("app_meta"):
        return 0
    with Session(engine) as session:
        row = session.get(AppMetaRow, "schema_version")
        return int(row.value) if row else 0


def _set_schema_version(engine, version: int) -> None:
    with Session(engine) as session:
        row = session.get(AppMetaRow, "schema_version")
        if row is None:
            session.add(AppMetaRow(key="schema_version", value=str(version)))
        else:
            row.value = str(version)
        session.commit()


def run_migrations(engine) -> int:
    """Apply migrations in order; idempotent. Returns current version."""
    current = get_schema_version(engine)
    for version in sorted(MIGRATIONS):
        if version > current:
            MIGRATIONS[version](engine)
            _set_schema_version(engine, version)
            current = version
    return current


# -- engine / paths ---------------------------------------------------------------


def default_db_path() -> Path:
    env = os.environ.get("BEASTMATCH_DB_PATH")
    if env:
        return Path(env)
    import platformdirs

    return Path(platformdirs.user_data_dir("Beastmatch")) / "beastmatch.sqlite3"


def make_engine(db_path: str | Path):
    path = Path(db_path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})


def make_session_factory(engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_database(db_path: str | Path | None = None):
    """Create engine, run migrations. Returns (engine, session_factory)."""
    engine = make_engine(db_path or default_db_path())
    run_migrations(engine)
    return engine, make_session_factory(engine)
