"""Smart File Import Center, Async Processing Jobs and Technical Viewer Geometry endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, require_permission
from app.core.config import get_settings
from app.core.database import get_db
from app.engine.ai_disambiguator import compute_raster_calibration, inspect_raster_file
from app.models.ingestion import ProcessingJob, ProjectFile
from app.models.project import Floor, ProjectRevision
from app.services.audit_log_service import record_operation_audit
from app.services.job_runner import execute_dxf_pipeline_job, execute_ifc_pipeline_job
from app.services.storage_service import StorageService


router = APIRouter(tags=["Importação & Jobs"])


FORMAT_MAP = {
    ".dxf": "DXF",
    ".pdf": "PDF",
    ".ifc": "IFC",
    ".png": "PNG",
    ".jpg": "JPG",
    ".jpeg": "JPG",
    ".dwg": "DWG",
}


def _serialize_file(pf: ProjectFile, floor_name: str | None = None) -> dict:
    return {
        "id": pf.id,
        "revision_id": pf.revision_id,
        "floor_id": pf.floor_id,
        "floor_name": floor_name or (pf.floor.name if pf.floor else None),
        "original_filename": pf.original_filename,
        "file_format": pf.file_format,
        "version_number": pf.version_number,
        "sha256_hash": pf.sha256_hash,
        "size_bytes": pf.size_bytes,
        "detected_unit": pf.detected_unit,
        "effective_unit": pf.effective_unit,
        "detected_scale": pf.detected_scale,
        "default_height_m": pf.default_height_m,
        "preflight_report": pf.preflight_report,
        "metadata": pf.metadata_json,
        "status": pf.status,
        "created_at": pf.created_at,
    }


def _serialize_job(job: ProcessingJob) -> dict:
    return {
        "id": job.id,
        "revision_id": job.revision_id,
        "file_id": job.file_id,
        "job_type": job.job_type,
        "status": job.status,
        "progress_pct": job.progress_pct,
        "current_stage": job.current_stage,
        "stage_logs": job.stage_logs,
        "result_summary": job.result_summary,
        "error_message": job.error_message,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "created_at": job.created_at,
    }


@router.post("/revisions/{revision_id}/files", status_code=status.HTTP_202_ACCEPTED)
async def upload_project_file(
    revision_id: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    floor_id: str | None = Form(default=None),
    unit_override: str | None = Form(default=None),
    scale_override: float | None = Form(default=None),
    default_height_m: float | None = Form(default=None),
    run_sync: bool = Form(default=False),
    ctx: TenantContext = Depends(require_permission("files:upload")),
    db: Session = Depends(get_db),
):
    revision = (
        db.query(ProjectRevision)
        .filter(ProjectRevision.id == revision_id, ProjectRevision.company_id == ctx.company_id)
        .first()
    )
    if not revision:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revisão não encontrada.")

    floor = None
    if floor_id:
        floor = (
            db.query(Floor)
            .filter(Floor.id == floor_id, Floor.company_id == ctx.company_id, Floor.project_id == revision.project_id)
            .first()
        )
        if not floor:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pavimento não encontrado neste projeto.")

    settings = get_settings()
    original_name = file.filename or "prancha.dxf"
    ext = Path(original_name).suffix.lower()
    if ext not in settings.allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Formato '{ext}' não suportado. Formatos aceitos: {', '.join(settings.allowed_extensions)}.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Arquivo enviado está vazio.")
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Arquivo excede o limite de {settings.max_upload_mb} MB.",
        )

    # Determine next version number for same filename in this revision
    max_ver = (
        db.query(func.max(ProjectFile.version_number))
        .filter(
            ProjectFile.company_id == ctx.company_id,
            ProjectFile.revision_id == revision.id,
            ProjectFile.original_filename == original_name,
        )
        .scalar()
        or 0
    )

    storage = StorageService()
    storage_key, sha256_hash, size_bytes = storage.save_bytes(
        company_id=ctx.company_id,
        category="project_files",
        scope_id=revision.id,
        original_filename=original_name,
        content=content,
    )

    file_format = FORMAT_MAP[ext]
    pf = ProjectFile(
        company_id=ctx.company_id,
        revision_id=revision.id,
        floor_id=floor.id if floor else None,
        uploaded_by=ctx.user.id,
        original_filename=original_name,
        file_format=file_format,
        version_number=max_ver + 1,
        sha256_hash=sha256_hash,
        size_bytes=size_bytes,
        storage_key=storage_key,
        default_height_m=default_height_m,
        status="UPLOADED",
    )
    db.add(pf)
    db.flush()

    if file_format in ("DXF", "DWG", "IFC", "PDF"):
        jtype_map = {
            "DXF": "DXF_PIPELINE",
            "DWG": "DWG_TO_DXF_PIPELINE",
            "IFC": "IFC_BIM_PIPELINE",
            "PDF": "PDF_VECTOR_PIPELINE",
        }
        job = ProcessingJob(
            company_id=ctx.company_id,
            revision_id=revision.id,
            file_id=pf.id,
            triggered_by=ctx.user.id,
            job_type=jtype_map[file_format],
            status="QUEUED",
            progress_pct=5,
            current_stage="QUEUED",
        )
        db.add(job)
        db.flush()
    else:
        raster_meta: dict = {}
        try:
            raster_path = storage.get_file_path(ctx.company_id, storage_key)
            raster_meta = inspect_raster_file(raster_path)
        except Exception:
            raster_meta = {"calibrated": False}
        roadmap_note = (
            f"Imagem raster {file_format} ({raster_meta.get('width_px', '?')}×{raster_meta.get('height_px', '?')} px) "
            f"armazenada com SHA-256. Aguarda calibração de escala (2 pontos) pelo engenheiro antes de qualquer medição."
        )
        pf.preflight_report = {
            "format_detected": file_format,
            "reader_mode": "RASTER_IMAGE_UNSCALED",
            "pipeline_status": "AWAITING_SCALE_CALIBRATION",
            "raster_info": raster_meta,
            "message": roadmap_note,
        }
        job = ProcessingJob(
            company_id=ctx.company_id,
            revision_id=revision.id,
            file_id=pf.id,
            triggered_by=ctx.user.id,
            job_type=f"{file_format}_INGESTION",
            status="COMPLETED_WITH_WARNINGS",
            progress_pct=100,
            current_stage="AWAITING_SCALE_CALIBRATION",
            result_summary={"message": roadmap_note, "width_px": raster_meta.get("width_px"), "height_px": raster_meta.get("height_px")},
        )
        db.add(job)
        db.flush()

    record_operation_audit(
        db,
        action="PROJECT_FILE_UPLOADED",
        resource_type="project_file",
        resource_id=pf.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={
            "filename": original_name,
            "format": file_format,
            "version": pf.version_number,
            "sha256": sha256_hash,
            "job_id": job.id,
        },
    )
    db.commit()

    if file_format == "IFC":
        if run_sync:
            execute_ifc_pipeline_job(job.id, db_session=db)
            db.refresh(pf)
            db.refresh(job)
        else:
            background_tasks.add_task(execute_ifc_pipeline_job, job.id)
    elif file_format in ("DXF", "DWG", "PDF"):
        if run_sync:
            execute_dxf_pipeline_job(
                job.id,
                unit_override=unit_override,
                scale_override=scale_override,
                db_session=db,
            )
            db.refresh(pf)
            db.refresh(job)
        else:
            background_tasks.add_task(
                execute_dxf_pipeline_job,
                job.id,
                unit_override=unit_override,
                scale_override=scale_override,
            )

    return {"file": _serialize_file(pf, floor.name if floor else None), "job": _serialize_job(job)}


@router.get("/revisions/{revision_id}/files")
def list_revision_files(
    revision_id: str,
    ctx: TenantContext = Depends(require_permission("files:read")),
    db: Session = Depends(get_db),
):
    revision = (
        db.query(ProjectRevision)
        .filter(ProjectRevision.id == revision_id, ProjectRevision.company_id == ctx.company_id)
        .first()
    )
    if not revision:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revisão não encontrada.")

    files = (
        db.query(ProjectFile)
        .filter(ProjectFile.revision_id == revision.id, ProjectFile.company_id == ctx.company_id)
        .order_by(ProjectFile.created_at.desc())
        .all()
    )
    return [_serialize_file(pf) for pf in files]


@router.get("/jobs/{job_id}")
def get_processing_job(
    job_id: str,
    ctx: TenantContext = Depends(require_permission("files:read")),
    db: Session = Depends(get_db),
):
    job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.id == job_id, ProcessingJob.company_id == ctx.company_id)
        .first()
    )
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job não encontrado.")
    return _serialize_job(job)


@router.post("/files/{file_id}/reprocess", status_code=status.HTTP_202_ACCEPTED)
def reprocess_file(
    file_id: str,
    background_tasks: BackgroundTasks,
    unit_override: str | None = Form(default=None),
    scale_override: float | None = Form(default=None),
    default_height_m: float | None = Form(default=None),
    run_sync: bool = Form(default=False),
    ctx: TenantContext = Depends(require_permission("jobs:run")),
    db: Session = Depends(get_db),
):
    pf = (
        db.query(ProjectFile)
        .filter(ProjectFile.id == file_id, ProjectFile.company_id == ctx.company_id)
        .first()
    )
    if not pf:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arquivo não encontrado.")
    if pf.file_format not in ("DXF", "DWG", "IFC", "PDF"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reprocessamento geométrico ativo para arquivos DXF, DWG, IFC e PDF vetorial.",
        )

    if default_height_m is not None:
        pf.default_height_m = default_height_m

    jtype_map = {
        "DXF": "DXF_PIPELINE",
        "DWG": "DWG_TO_DXF_PIPELINE",
        "IFC": "IFC_BIM_PIPELINE",
        "PDF": "PDF_VECTOR_PIPELINE",
    }
    job = ProcessingJob(
        company_id=ctx.company_id,
        revision_id=pf.revision_id,
        file_id=pf.id,
        triggered_by=ctx.user.id,
        job_type=jtype_map[pf.file_format],
        status="QUEUED",
        progress_pct=5,
        current_stage="QUEUED",
    )
    db.add(job)
    db.flush()

    record_operation_audit(
        db,
        action="FILE_REPROCESS_TRIGGERED",
        resource_type="project_file",
        resource_id=pf.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"unit_override": unit_override, "scale_override": scale_override, "default_height_m": default_height_m},
    )
    db.commit()

    if pf.file_format == "IFC":
        if run_sync:
            execute_ifc_pipeline_job(job.id, db_session=db)
            db.refresh(job)
        else:
            background_tasks.add_task(execute_ifc_pipeline_job, job.id)
    else:
        if run_sync:
            execute_dxf_pipeline_job(job.id, unit_override=unit_override, scale_override=scale_override, db_session=db)
            db.refresh(job)
        else:
            background_tasks.add_task(
                execute_dxf_pipeline_job,
                job.id,
                unit_override=unit_override,
                scale_override=scale_override,
            )
    return _serialize_job(job)


@router.get("/files/{file_id}/viewer-geometry")
def get_viewer_geometry(
    file_id: str,
    ctx: TenantContext = Depends(require_permission("files:read")),
    db: Session = Depends(get_db),
):
    pf = (
        db.query(ProjectFile)
        .filter(ProjectFile.id == file_id, ProjectFile.company_id == ctx.company_id)
        .first()
    )
    if not pf:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arquivo não encontrado.")
    return {
        "file_id": pf.id,
        "original_filename": pf.original_filename,
        "effective_unit": pf.effective_unit,
        "preflight_report": pf.preflight_report,
        "viewer_geometry": pf.viewer_geometry_json or {"bounds_m": {"min_x": 0, "min_y": 0, "max_x": 10, "max_y": 10}, "layers": [], "lines": [], "polylines": [], "circles": [], "texts": []},
    }


class RasterCalibrationRequest(BaseModel):
    p1_x: float
    p1_y: float
    p2_x: float
    p2_y: float
    real_distance_m: float = Field(gt=0.0)


@router.post("/files/{file_id}/calibrate-raster")
def calibrate_raster_file(
    file_id: str,
    payload: RasterCalibrationRequest,
    ctx: TenantContext = Depends(require_permission("files:upload")),
    db: Session = Depends(get_db),
):
    """Calibrate pixel-to-meter scale on a raster PNG/JPG/Scan PDF via 2 reference points."""
    pf = (
        db.query(ProjectFile)
        .filter(ProjectFile.id == file_id, ProjectFile.company_id == ctx.company_id)
        .first()
    )
    if not pf:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arquivo não encontrado.")
    try:
        cal = compute_raster_calibration(
            (payload.p1_x, payload.p1_y),
            (payload.p2_x, payload.p2_y),
            payload.real_distance_m,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    report = dict(pf.preflight_report or {})
    report["raster_calibration"] = cal
    report["pipeline_status"] = "SCALE_CALIBRATED"
    pf.preflight_report = report
    pf.effective_unit = "m"
    pf.detected_scale = cal["meters_per_pixel"]
    record_operation_audit(
        db,
        action="RASTER_SCALE_CALIBRATED",
        resource_type="project_file",
        resource_id=pf.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details=cal,
    )
    db.commit()
    return {"file_id": pf.id, "calibration": cal, "message": f"Escala calibrada: {cal['pixels_per_meter']:.2f} px/m."}
