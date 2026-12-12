"""API request/response schemas (Sprint 1)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from beastmatch.config import Confidence, StatValue


class ProfileCreate(BaseModel):
    name: str = Field(min_length=1)
    parent_id: int | None = None


class ProfileClone(BaseModel):
    name: str = Field(min_length=1)


class StatEdit(BaseModel):
    """PUT body for one stat. Fields present in the payload overwrite;
    absent fields keep their stored values (source may be set null explicitly)."""

    value: float
    unit: str | None = None
    source: str | None = None
    confidence: Confidence | None = None
    note: str | None = None


class ProfileOut(BaseModel):
    id: int
    name: str
    parent_id: int | None
    is_default: bool
    created_at: str


class SpeciesImport(BaseModel):
    slug: str
    stats: dict[str, StatValue]


class ProfileImport(BaseModel):
    name: str = Field(min_length=1)
    parent_id: int | None = None
    species: list[SpeciesImport]
