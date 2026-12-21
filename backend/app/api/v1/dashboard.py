"""Executive Dashboard endpoint — 100% real aggregated tenant data, zero fictitious indicators."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, require_permission
from app.core.database import get_db
from app.models.governance import AuditFinding, OperationAuditLog
from app.models.ingestion import ProcessingJob, ProjectFile
from app.models.project import StructuralProject, Work
from app.models.structural import StructuralElement


router = APIRouter(tags=["Dashboard"])


@router.get("/dashboard/summary")
def get_dashboard_summary(
    ctx: TenantContext = Depends(require_permission("dashboard:read")),
    db: Session = Depends(get_db),
):
    cid = ctx.company_id

    works_count = db.query(func.count(Work.id)).filter(Work.company_id == cid, Work.status == "ACTIVE").scalar() or 0
    projects_count = db.query(func.count(StructuralProject.id)).filter(StructuralProject.company_id == cid).scalar() or 0
    files_processed = (
        db.query(func.count(ProjectFile.id))
        .filter(ProjectFile.company_id == cid, ProjectFile.status == "PROCESSED")
        .scalar()
        or 0
    )
    files_total = db.query(func.count(ProjectFile.id)).filter(ProjectFile.company_id == cid).scalar() or 0

    active_elements_q = db.query(StructuralElement).filter(
        StructuralElement.company_id == cid,
        StructuralElement.is_excluded_from_totals.is_(False),
    )
    elements_count = active_elements_q.count()
    validated_elements_count = active_elements_q.filter(StructuralElement.validation_status == "VALIDATED").count()

    totals = (
        db.query(
            func.coalesce(func.sum(StructuralElement.concrete_volume_m3), 0.0),
            func.coalesce(func.sum(StructuralElement.formwork_area_m2), 0.0),
            func.coalesce(func.sum(StructuralElement.steel_weight_kg), 0.0),
        )
        .filter(
            StructuralElement.company_id == cid,
            StructuralElement.is_excluded_from_totals.is_(False),
        )
        .first()
    )

    open_findings = (
        db.query(AuditFinding.severity, func.count(AuditFinding.id))
        .filter(AuditFinding.company_id == cid, AuditFinding.status == "OPEN")
        .group_by(AuditFinding.severity)
        .all()
    )
    findings_by_severity = {sev: cnt for sev, cnt in open_findings}
    total_open_pendencies = sum(findings_by_severity.values())

    recent_jobs = (
        db.query(ProcessingJob, ProjectFile)
        .join(ProjectFile, ProcessingJob.file_id == ProjectFile.id)
        .filter(ProcessingJob.company_id == cid)
        .order_by(ProcessingJob.created_at.desc())
        .limit(10)
        .all()
    )

    recent_activities = (
        db.query(OperationAuditLog)
        .filter(OperationAuditLog.company_id == cid)
        .order_by(OperationAuditLog.created_at.desc())
        .limit(12)
        .all()
    )

    return {
        "company_id": cid,
        "company_name": ctx.company.name,
        "is_empty_workspace": projects_count == 0 and files_total == 0,
        "kpis": {
            "active_works": works_count,
            "active_projects": projects_count,
            "files_total": files_total,
            "files_processed": files_processed,
            "elements_identified": elements_count,
            "elements_validated": validated_elements_count,
            "total_concrete_m3": round(float(totals[0] or 0.0), 4),
            "total_formwork_m2": round(float(totals[1] or 0.0), 4),
            "total_steel_kg": round(float(totals[2] or 0.0), 3),
            "open_pendencies_total": total_open_pendencies,
            "open_pendencies_critical": findings_by_severity.get("CRITICAL", 0),
            "open_pendencies_warning": findings_by_severity.get("WARNING", 0),
            "open_pendencies_validation": findings_by_severity.get("PENDING_VALIDATION", 0),
        },
        "recent_jobs": [
            {
                "id": job.id,
                "file_id": pf.id,
                "revision_id": job.revision_id,
                "filename": pf.original_filename,
                "file_format": pf.file_format,
                "status": job.status,
                "progress_pct": job.progress_pct,
                "current_stage": job.current_stage,
                "result_summary": job.result_summary,
                "created_at": job.created_at,
                "finished_at": job.finished_at,
            }
            for job, pf in recent_jobs
        ],
        "recent_activities": [
            {
                "id": act.id,
                "action": act.action,
                "resource_type": act.resource_type,
                "resource_id": act.resource_id,
                "details": act.details_json,
                "created_at": act.created_at,
            }
            for act in recent_activities
        ],
    }
