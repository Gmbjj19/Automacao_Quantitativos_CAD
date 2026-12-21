"""Engineering Works, Structural Projects, Floors, Revisions and Measurement Criteria."""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


DEFAULT_MEASUREMENT_CRITERIA: dict = {
    "concrete_round_decimals": 4,
    "formwork_round_decimals": 4,
    "steel_round_decimals": 3,
    "dimension_round_decimals": 4,
    "pillar_height_mode": "FLOOR_TO_FLOOR",
    "pillar_deduct_beam_intersections": False,
    "pillar_default_deduction_m2": 0.0,
    "beam_include_bottom_formwork": True,
    "beam_deduct_slab_thickness_on_sides": True,
    "beam_inverted_full_side_formwork": False,
    "slab_include_side_edges": True,
    "slab_opening_min_deduct_area_m2": 0.5,
    "slab_ribbed_concrete_factor": 0.65,
    "slab_trelicada_concrete_factor": 0.55,
    "foundation_pile_include_formwork": False,
    "steel_estimation_enabled": False,
    "steel_rate_pillar_kg_m3": 115.0,
    "steel_rate_beam_kg_m3": 95.0,
    "steel_rate_slab_kg_m3": 75.0,
    "steel_rate_foundation_kg_m3": 70.0,
    "cad_layer_mapping": {
        "pillar_layers": [],
        "beam_layers": [],
        "slab_layers": [],
        "slab_border_layers": [],
        "opening_layers": [],
        "foundation_layers": [],
        "rebar_layers": [],
    },
    "text_dimension_mismatch_tolerance_m": 0.015,
    "overlap_iou_threshold": 0.05,
    "min_pillar_side_m": 0.10,
    "max_pillar_side_m": 4.00,
}


class MeasurementCriteria(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "measurement_criteria"
    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_company_criteria_name"),
    )

    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), default="Padrão ABNT / Empresa", nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    rules_json: Mapped[dict] = mapped_column(JSON, default=lambda: dict(DEFAULT_MEASUREMENT_CRITERIA), nullable=False)


class Work(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Obra de engenharia civil."""

    __tablename__ = "works"
    __table_args__ = (
        Index("ix_works_company_status", "company_id", "status"),
    )

    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    client_name: Mapped[str | None] = mapped_column(String(180), nullable=True)
    location: Mapped[str | None] = mapped_column(String(240), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)

    company = relationship("Company", back_populates="works")
    projects = relationship("StructuralProject", back_populates="work", cascade="all, delete-orphan")


class StructuralProject(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Projeto estrutural vinculado a uma Obra."""

    __tablename__ = "structural_projects"
    __table_args__ = (
        Index("ix_projects_company_work", "company_id", "work_id"),
    )

    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    work_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("works.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    discipline: Mapped[str] = mapped_column(String(64), default="ESTRUTURAS_CONCRETO", nullable=False)
    design_standard: Mapped[str] = mapped_column(String(64), default="ABNT NBR 6118", nullable=False)
    default_floor_height_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    default_fck_mpa: Mapped[float | None] = mapped_column(Float, default=30.0, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    work = relationship("Work", back_populates="projects")
    floors = relationship(
        "Floor", back_populates="project", cascade="all, delete-orphan", order_by="Floor.sequence_order"
    )
    revisions = relationship(
        "ProjectRevision", back_populates="project", cascade="all, delete-orphan", order_by="ProjectRevision.created_at.desc()"
    )


class Floor(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Pavimento do projeto estrutural."""

    __tablename__ = "floors"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_project_floor_name"),
        Index("ix_floors_company_project", "company_id", "project_id"),
    )

    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("structural_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    sequence_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    elevation_start_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    elevation_end_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    ceiling_height_m: Mapped[float | None] = mapped_column(Float, nullable=True)

    project = relationship("StructuralProject", back_populates="floors")


class ProjectRevision(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Revisão técnica versionada (R00, R01, ...)."""

    __tablename__ = "project_revisions"
    __table_args__ = (
        UniqueConstraint("project_id", "revision_code", name="uq_project_revision_code"),
        Index("ix_revisions_company_project", "company_id", "project_id"),
    )

    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("structural_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision_code: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", nullable=False)
    measurement_criteria_snapshot: Mapped[dict] = mapped_column(
        JSON, default=lambda: dict(DEFAULT_MEASUREMENT_CRITERIA), nullable=False
    )

    project = relationship("StructuralProject", back_populates="revisions")
    files = relationship("ProjectFile", back_populates="revision", cascade="all, delete-orphan")
    elements = relationship("StructuralElement", back_populates="revision", cascade="all, delete-orphan")
    findings = relationship("AuditFinding", back_populates="revision", cascade="all, delete-orphan")
    exports = relationship("ExportArtifact", back_populates="revision", cascade="all, delete-orphan")
