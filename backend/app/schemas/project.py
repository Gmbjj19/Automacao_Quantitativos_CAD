"""Works, projects, floors, revisions, files, elements, audit and dashboard schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class WorkCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=2, max_length=200)
    client_name: str | None = Field(default=None, max_length=180)
    location: str | None = Field(default=None, max_length=240)


class WorkOut(BaseModel):
    id: str
    company_id: str
    code: str
    name: str
    client_name: str | None
    location: str | None
    status: str
    projects_count: int = 0
    created_at: datetime


class ProjectCreate(BaseModel):
    work_id: str
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=2, max_length=200)
    discipline: str = Field(default="ESTRUTURAS_CONCRETO", max_length=64)
    design_standard: str = Field(default="ABNT NBR 6118", max_length=64)
    default_floor_height_m: float | None = Field(default=3.0, gt=0, le=30.0)
    default_fck_mpa: float | None = Field(default=30.0, gt=0, le=120.0)
    description: str | None = None


class FloorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    sequence_order: int = 0
    elevation_start_m: float | None = None
    elevation_end_m: float | None = None
    ceiling_height_m: float | None = Field(default=None, gt=0, le=30.0)


class FloorOut(BaseModel):
    id: str
    project_id: str
    name: str
    sequence_order: int
    elevation_start_m: float | None
    elevation_end_m: float | None
    ceiling_height_m: float | None


class RevisionCreate(BaseModel):
    revision_code: str = Field(min_length=1, max_length=32)
    description: str | None = None


class RevisionOut(BaseModel):
    id: str
    project_id: str
    revision_code: str
    description: str | None
    status: str
    measurement_criteria_snapshot: dict[str, Any]
    created_at: datetime


class ProjectOut(BaseModel):
    id: str
    company_id: str
    work_id: str
    work_name: str | None = None
    code: str
    name: str
    discipline: str
    design_standard: str
    default_floor_height_m: float | None
    default_fck_mpa: float | None
    description: str | None
    floors: list[FloorOut] = Field(default_factory=list)
    revisions: list[RevisionOut] = Field(default_factory=list)
    created_at: datetime


class ElementUpdateRequest(BaseModel):
    tag: str | None = Field(default=None, max_length=64)
    floor_id: str | None = None
    continuity: str | None = Field(default=None, pattern="^(NASCE|SEGUE|MORRE|INDEFINIDO)$")
    width_m: float | None = Field(default=None, gt=0, le=20.0)
    length_m: float | None = Field(default=None, gt=0, le=200.0)
    diameter_m: float | None = Field(default=None, gt=0, le=20.0)
    height_m: float | None = Field(default=None, gt=0, le=50.0)
    thickness_m: float | None = Field(default=None, gt=0, le=5.0)
    section_area_m2: float | None = Field(default=None, gt=0, le=10000.0)
    slope_pct: float | None = Field(default=None, ge=0, le=60.0)
    quantity: int | None = Field(default=None, ge=1, le=1000)
    is_excluded_from_totals: bool | None = None
    override_reason: str = Field(min_length=4, max_length=500)


class ResolveFindingRequest(BaseModel):
    status: str = Field(default="RESOLVED", pattern="^(RESOLVED|ACKNOWLEDGED)$")
    resolution_note: str = Field(min_length=4, max_length=500)


class CriteriaUpdateRequest(BaseModel):
    rules: dict[str, Any]
