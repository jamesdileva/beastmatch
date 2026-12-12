"""Seed loader: data/species/*.yaml + data/sources.yaml -> SQLite (Sprint 1).

Idempotent and append-only: existing rows are never overwritten, so user
edits (in cloned profiles) survive reseeding.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.db import ProfileRow, SourceRow, SpeciesRow, SpeciesStatRow
from beastmatch.config import SpeciesDef
from beastmatch.species import load_species_defs

DEFAULT_PROFILE_NAME = "Default v1"


def sources_yaml_path() -> Path:
    # backend/seed.py -> repo root -> data/sources.yaml
    return Path(__file__).resolve().parent.parent / "data" / "sources.yaml"


def load_sources() -> list[dict]:
    path = sources_yaml_path()
    if not path.exists():
        return []
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return list(raw.get("sources", []))


def _ensure_sources(session: Session) -> None:
    for entry in load_sources():
        if session.get(SourceRow, entry["id"]) is None:
            session.add(
                SourceRow(
                    id=entry["id"],
                    title=entry.get("title"),
                    url=entry.get("url"),
                    citation=entry.get("citation"),
                    notes=entry.get("notes"),
                )
            )
    session.flush()


def _ensure_species(session: Session, defs: dict[str, SpeciesDef]) -> dict[str, SpeciesRow]:
    rows: dict[str, SpeciesRow] = {}
    for slug, defn in sorted(defs.items()):
        row = session.scalars(select(SpeciesRow).where(SpeciesRow.slug == slug)).first()
        if row is None:
            row = SpeciesRow(
                slug=slug,
                name=defn.name,
                category=defn.category,
                icon=defn.icon,
                flags_json=json.dumps(defn.flags.model_dump(mode="json")),
                abilities_json=json.dumps([a.model_dump(mode="json") for a in defn.abilities]),
                is_builtin=1,
            )
            session.add(row)
            session.flush()
        rows[slug] = row
    return rows


def _insert_profile_stats(session: Session, profile: ProfileRow, species_rows: dict[str, SpeciesRow], defs: dict[str, SpeciesDef]) -> None:
    existing = {
        (row.species_id, row.stat_key)
        for row in session.scalars(select(SpeciesStatRow).where(SpeciesStatRow.profile_id == profile.id))
    }
    for slug, defn in defs.items():
        species_id = species_rows[slug].id
        for stat_key, stat in defn.stats.items():
            if (species_id, stat_key) in existing:
                continue
            session.add(
                SpeciesStatRow(
                    profile_id=profile.id,
                    species_id=species_id,
                    stat_key=stat_key,
                    value=float(stat.value),
                    unit=stat.unit,
                    source_id=stat.source,
                    confidence=stat.confidence,
                    note=stat.note,
                )
            )
    session.flush()


def get_or_create_default_profile(session: Session) -> ProfileRow:
    row = session.scalars(select(ProfileRow).where(ProfileRow.is_default == 1)).first()
    if row is None:
        row = ProfileRow(name=DEFAULT_PROFILE_NAME, parent_id=None, is_default=1)
        session.add(row)
        session.flush()
    return row


def seed_database(session: Session, species_dir: Path | None = None) -> ProfileRow:
    """Insert sources/species/Default profile + any missing default stats."""
    defs = load_species_defs(species_dir)
    _ensure_sources(session)
    species_rows = _ensure_species(session, defs)
    default = get_or_create_default_profile(session)
    _insert_profile_stats(session, default, species_rows, defs)
    session.commit()
    return default


def reset_profile_stats(session: Session, profile: ProfileRow, species_dir: Path | None = None) -> None:
    """Restore a profile's stats to the YAML seed values (species must exist)."""
    defs = load_species_defs(species_dir)
    species_rows = _ensure_species(session, defs)
    _ensure_sources(session)
    session.execute(delete(SpeciesStatRow).where(SpeciesStatRow.profile_id == profile.id))
    session.flush()
    _insert_profile_stats(session, profile, species_rows, defs)
    session.commit()
