"""API request/response schemas (Sprint 1)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from beastmatch.config import Confidence, ScenarioConfig, StatValue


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


class ScenarioCreate(BaseModel):
    name: str = ""
    config: ScenarioConfig


class BatchCreate(BaseModel):
    scenario_id: int | None = None
    config: ScenarioConfig | None = None
    profile_id: int | None = None
    tier: str = "A"
    n_runs: int = Field(default=200, ge=1, le=200000)
    seed: int = 42
    workers: int = Field(default=0, ge=0, description="0 = auto (CPUs-1)")


class CalibrationCreate(BaseModel):
    quick: bool = False
    fit: bool = False


class SweepCreate(BaseModel):
    kind: str = Field(description="aggression | count | tornado")
    config: ScenarioConfig
    profile_id: int | None = None
    species: str | None = None
    values: list[float] | None = None
    counts: list[int] | None = None
    side_name: str | None = None
    n_runs: int = Field(default=100, ge=1, le=50000)
    seed: int = 42


class ReplayCreate(BaseModel):
    scenario_id: int | None = None
    config: ScenarioConfig | None = None
    profile_id: int | None = None
    seed: int = 42


class SolverCreate(BaseModel):
    profile_id: int | None = None
    n_runs: int = Field(default=200, ge=1, le=50000)
    seed: int = 42
    preset: str = "meme_canon"
    targeting: str = "nearest"
    aggression_overrides: dict[str, float] = Field(default_factory=dict)
    attackers_allied: bool = True
