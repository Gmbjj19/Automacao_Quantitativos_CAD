"""Immutable operation audit log service."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.governance import OperationAuditLog


def record_operation_audit(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    company_id: str | None = None,
    actor_user_id: str | None = None,
    ip_address: str | None = None,
    details: dict | None = None,
) -> OperationAuditLog:
    entry = OperationAuditLog(
        company_id=company_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        details_json=details or {},
    )
    db.add(entry)
    return entry
