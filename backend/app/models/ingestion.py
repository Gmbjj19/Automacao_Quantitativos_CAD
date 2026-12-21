"""File ingestion, versioning and asynchronous processing job models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ProjectFile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Arquivo técnico importado (DXF, PDF, IFC, PNG/JPG, DWG) com versionamento e pré-voo."""

    __tablename__ = "project_files"
    __table_args__ = (
        Index("ix_files_company_revision", "company_id", "revision_id"),
        Index("ix_files_sha256", "company_id", "sha256_hash"),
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
    uploaded_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(32), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)

    detected_unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    effective_unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    detected_scale: Mapped[float | None] = mapped_column(Float, nullable=True)
    default_height_m: Mapped[float | None] = mapped_column(Float, nullable=True)

    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    preflight_report: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    viewer_geometry_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    status: Mapped[str] = mapped_column(String(32), default="UPLOADED", nullable=False)

    revision = relationship("ProjectRevision", back_populates="files")
    floor = relationship("Floor")
    jobs = relationship("ProcessingJob", back_populates="project_file", cascade="all, delete-orphan")


class ProcessingJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Job assíncrono de processamento geométrico/estrutural com progresso rastreável."""

    __tablename__ = "processing_jobs"
    __table_args__ = (
        Index("ix_jobs_company_status", "company_id", "status"),
        Index("ix_jobs_revision", "company_id", "revision_id"),
    )

    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("project_revisions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("project_files.id", ondelete="CASCADE"), nullable=False, index=True
    )
    triggered_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    job_type: Mapped[str] = mapped_column(String(40), default="DXF_PIPELINE", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="QUEUED", nullable=False)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_stage: Mapped[str] = mapped_column(String(120), default="QUEUED", nullable=False)
    stage_logs: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    result_summary: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project_file = relationship("ProjectFile", back_populates="jobs")
