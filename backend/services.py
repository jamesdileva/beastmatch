"""Profile/species services over the seeded SQLite DB (Sprint 1)."""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import ProfileRow, SpeciesRow, SpeciesStatRow
from backend.seed import get_or_create_default_profile, reset_profile_stats
from beastmatch.config import KNOWN_STAT_KEYS, SpeciesDef, StatValue

_UNSET = object()
_CONFIDENCES = {"low", "med", "high"}


class NotFoundError(LookupError):
    pass


class ConflictError(ValueError):
    pass


class ImmutableError(PermissionError):
    """Raised when editing the pristine Default profile directly."""


class ValidationFailed(ValueError):
    pass


def get_profile(session: Session, profile_id: int) -> ProfileRow:
    row = session.get(ProfileRow, profile_id)
    if row is None:
        raise NotFoundError(f"profile {profile_id} not found")
    return row


def default_profile(session: Session) -> ProfileRow:
    return get_or_create_default_profile(session)


def list_profiles(session: Session) -> list[ProfileRow]:
    return list(session.scalars(select(ProfileRow).order_by(ProfileRow.id)))


def create_profile(session: Session, name: str, parent_id: int | None = None) -> ProfileRow:
    """Create a profile copying all stats from its parent (Default if unspecified)."""
    name = (name or "").strip()
    if not name:
        raise ValidationFailed("profile name must not be empty")
    if session.scalars(select(ProfileRow).where(ProfileRow.name == name)).first() is not None:
        raise ConflictError(f"profile name {name!r} already exists")
    parent = get_profile(session, parent_id) if parent_id is not None else get_or_create_default_profile(session)
    profile = ProfileRow(name=name, parent_id=parent.id, is_default=0)
    session.add(profile)
    session.flush()
    for row in session.scalars(select(SpeciesStatRow).where(SpeciesStatRow.profile_id == parent.id)):
        session.add(
            SpeciesStatRow(
                profile_id=profile.id,
                species_id=row.species_id,
                stat_key=row.stat_key,
                value=row.value,
                unit=row.unit,
                source_id=row.source_id,
                confidence=row.confidence,
                note=row.note,
            )
        )
    session.commit()
    session.refresh(profile)
    return profile


def clone_profile(session: Session, profile_id: int, new_name: str) -> ProfileRow:
    return create_profile(session, new_name, parent_id=profile_id)


def update_stat(
    session: Session,
    profile_id: int,
    species_slug: str,
    stat_key: str,
    *,
    value: float,
    unit=_UNSET,
    source=_UNSET,
    confidence: str | None = None,
    note: str | None = None,
) -> SpeciesStatRow:
    """Edit one stat in a non-Default profile. Optional fields keep existing values."""
    profile = get_profile(session, profile_id)
    if profile.is_default:
        raise ImmutableError("the Default profile is pristine; clone it before editing")
    if stat_key not in KNOWN_STAT_KEYS:
        raise ValidationFailed(f"unknown stat key {stat_key!r}; known: {sorted(KNOWN_STAT_KEYS)}")
    if confidence is not None and confidence not in _CONFIDENCES:
        raise ValidationFailed(f"confidence must be one of {sorted(_CONFIDENCES)}")
    species = session.scalars(select(SpeciesRow).where(SpeciesRow.slug == species_slug)).first()
    if species is None:
        raise NotFoundError(f"species {species_slug!r} not found")
    row = session.get(SpeciesStatRow, (profile.id, species.id, stat_key))
    if row is None:
        row = SpeciesStatRow(
            profile_id=profile.id,
            species_id=species.id,
            stat_key=stat_key,
            value=float(value),
            unit="",
            source_id=None,
            confidence="low",
            note="",
        )
        session.add(row)
    else:
        row.value = float(value)
    if unit is not _UNSET:
        row.unit = unit or ""
    if source is not _UNSET:
        row.source_id = source
    if confidence is not None:
        row.confidence = confidence
    if note is not None:
        row.note = note
    session.commit()
    session.refresh(row)
    return row


def reset_profile(session: Session, profile_id: int) -> ProfileRow:
    profile = get_profile(session, profile_id)
    reset_profile_stats(session, profile)
    session.refresh(profile)
    return profile


def species_for_profile(session: Session, profile_id: int | None = None) -> list[SpeciesDef]:
    """Assemble SpeciesDef objects (YAML shape, with provenance) from DB rows."""
    profile = get_profile(session, profile_id) if profile_id is not None else get_or_create_default_profile(session)
    species_rows = list(session.scalars(select(SpeciesRow).order_by(SpeciesRow.slug)))
    defs: list[SpeciesDef] = []
    for sp in species_rows:
        stats: dict[str, StatValue] = {}
        for row in session.scalars(
            select(SpeciesStatRow).where(SpeciesStatRow.profile_id == profile.id, SpeciesStatRow.species_id == sp.id)
        ):
            stats[row.stat_key] = StatValue(value=row.value, unit=row.unit, source=row.source_id, confidence=row.confidence, note=row.note)  # type: ignore[arg-type]
        defs.append(
            SpeciesDef.model_validate(
                {
                    "slug": sp.slug,
                    "name": sp.name,
                    "category": sp.category,
                    "icon": sp.icon,
                    "flags": json.loads(sp.flags_json or "{}"),
                    "abilities": json.loads(sp.abilities_json or "[]"),
                    "stats": {k: v.model_dump(mode="json") for k, v in stats.items()},
                }
            )
        )
    return defs


def export_profile(session: Session, profile_id: int) -> dict:
    profile = get_profile(session, profile_id)
    return {
        "name": profile.name,
        "parent_id": profile.parent_id,
        "species": [d.model_dump(mode="json") for d in species_for_profile(session, profile.id)],
    }


def import_profile(session: Session, payload: dict) -> ProfileRow:
    """Create a new profile from an export payload. Fully validated before creating."""
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValidationFailed("import payload needs a non-empty 'name'")
    species_entries = payload.get("species")
    if not isinstance(species_entries, list) or not species_entries:
        raise ValidationFailed("import payload needs a non-empty 'species' list")
    # Pre-validate everything so a bad payload creates nothing.
    parsed: list[tuple[str, dict[str, StatValue]]] = []
    for entry in species_entries:
        slug = entry.get("slug")
        stats_raw = entry.get("stats")
        if not isinstance(slug, str) or not isinstance(stats_raw, dict):
            raise ValidationFailed("each species entry needs 'slug' and 'stats'")
        if session.scalars(select(SpeciesRow).where(SpeciesRow.slug == slug)).first() is None:
            raise ValidationFailed(f"unknown species {slug!r} in import payload")
        parsed_stats: dict[str, StatValue] = {}
        for key, raw_stat in stats_raw.items():
            if key not in KNOWN_STAT_KEYS:
                raise ValidationFailed(f"unknown stat key {key!r} for species {slug!r}")
            parsed_stats[key] = StatValue.model_validate(raw_stat)
        parsed.append((slug, parsed_stats))

    profile = create_profile(session, name.strip())  # copies Default stats; may raise Conflict
    for slug, stats in parsed:
        for key, stat in stats.items():
            update_stat(
                session,
                profile.id,
                slug,
                key,
                value=stat.value,
                unit=stat.unit,
                source=stat.source,
                confidence=stat.confidence,
                note=stat.note,
            )
    session.refresh(profile)
    return profile
