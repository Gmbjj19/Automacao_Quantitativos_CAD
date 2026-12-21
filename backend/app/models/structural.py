"""Structural elements and immutable deterministic calculation memory models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class StructuralElement(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Elemento estrutural reconhecido (Pilar, Viga, Laje, Fundação, Especial)."""

    __tablename__ = "structural_elements"
    __table_args__ = (
        Index("ix_elements_company_revision", "company_id", "revision_id"),
        Index("ix_elements_company_type", "company_id", "element_type"),
        Index("ix_elements_revision_tag", "revision_id", "tag"),
    )

    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("project_revisions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    floor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("floors.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_file_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("project_files.id", ondelete="SET NULL"), nullable=True, index=True
    )

    element_type: Mapped[str] = mapped_column(String(32), nullable=False)  # PILLAR|BEAM|SLAB|FOUNDATION|SPECIAL
    subtype: Mapped[str] = mapped_column(String(48), nullable=False)  # RECTANGULAR|CIRCULAR|L_SHAPED|POLYGONAL|...
    tag: Mapped[str | None] = mapped_column(String(64), nullable=True)
    continuity: Mapped[str] = mapped_column(String(32), default="INDEFINIDO", nullable=False)  # NASCE|SEGUE|MORRE|INDEFINIDO

    # Canonical dimensions in meters
    width_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    length_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    height_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    diameter_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    thickness_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    section_area_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    perimeter_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    level_start_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    level_end_m: Mapped[float | None] = mapped_column(Float, nullable=True)

    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_excluded_from_totals: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Deterministic calculated totals
    concrete_volume_m3: Mapped[float | None] = mapped_column(Float, nullable=True)
    formwork_area_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    steel_weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    steel_source: Mapped[str] = mapped_column(String(24), default="NONE", nullable=False)  # DETAILED|ESTIMATED|NONE

    # Lineage & confidence
    recognition_source: Mapped[str] = mapped_column(String(32), default="DXF_DETERMINISTIC", nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    validation_status: Mapped[str] = mapped_column(String(32), default="PENDING_VALIDATION", nullable=False)

    source_layer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_handle: Mapped[str | None] = mapped_column(String(64), nullable=True)
    geometry_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    raw_metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    revision = relationship("ProjectRevision", back_populates="elements")
    floor = relationship("Floor")
    source_file = relationship("ProjectFile")
    calculation_memories = relationship(
        "CalculationMemory", back_populates="element", cascade="all, delete-orphan"
    )
    audit_findings = relationship("AuditFinding", back_populates="element")


class CalculationMemory(UUIDPrimaryKeyMixin, Base):
    """Memória de cálculo determinística e rastreável por métrica."""

    __tablename__ = "calculation_memories"
    __table_args__ = (
        Index("ix_calc_mem_company_element", "company_id", "element_id"),
    )

    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    element_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("structural_elements.id", ondelete="CASCADE"), nullable=False, index=True
    )

    metric_type: Mapped[str] = mapped_column(String(32), nullable=False)  # CONCRETE_VOLUME|FORMWORK_AREA|STEEL_WEIGHT
    inputs_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    formula_expression: Mapped[str] = mapped_column(Text, nullable=False)
    raw_result: Mapped[float] = mapped_column(Float, nullable=False)
    final_result: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    source_origin: Mapped[str] = mapped_column(String(300), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(64), nullable=False)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False)

    is_manual_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    element = relationship("StructuralElement", back_populates="calculation_memories")
