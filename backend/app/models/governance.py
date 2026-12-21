"""Technical audit findings, operation audit trail and export artifact models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class AuditFinding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Ocorrência de auditoria técnica (INFO | WARNING | CRITICAL | PENDING_VALIDATION)."""

    __tablename__ = "audit_findings"
    __table_args__ = (
        Index("ix_findings_company_revision", "company_id", "revision_id"),
        Index("ix_findings_severity_status", "company_id", "severity", "status"),
    )

    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("project_revisions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    element_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("structural_elements.id", ondelete="CASCADE"), nullable=True, index=True
    )
    file_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("project_files.id", ondelete="CASCADE"), nullable=True, index=True
    )

    code: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)  # INFO|WARNING|CRITICAL|PENDING_VALIDATION
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    status: Mapped[str] = mapped_column(String(24), default="OPEN", nullable=False)  # OPEN|RESOLVED|ACKNOWLEDGED
    resolved_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    revision = relationship("ProjectRevision", back_populates="findings")
    element = relationship("StructuralElement", back_populates="audit_findings")


class OperationAuditLog(UUIDPrimaryKeyMixin, Base):
    """Trilha imutável de auditoria operacional e segurança multi-tenant."""

    __tablename__ = "operation_audit_logs"
    __table_args__ = (
        Index("ix_op_audit_company_created", "company_id", "created_at"),
    )

    company_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ExportArtifact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Registro auditável de arquivos Excel/PDF exportados."""

    __tablename__ = "export_artifacts"
    __table_args__ = (
        Index("ix_exports_company_revision", "company_id", "revision_id"),
    )

    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("project_revisions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    generated_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    export_format: Mapped[str] = mapped_column(String(16), nullable=False)  # EXCEL|PDF
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    summary_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    revision = relationship("ProjectRevision", back_populates="exports")
