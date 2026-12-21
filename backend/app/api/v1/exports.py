"""Professional Excel Export and artifact download endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, require_permission
from app.core.config import get_settings
from app.core.database import get_db
from app.engine.revision_diff import compare_revisions
from app.exporters.excel_exporter import generate_revision_diff_excel, generate_revision_excel
from app.exporters.pdf_exporter import generate_revision_pdf
from app.models.governance import AuditFinding, ExportArtifact
from app.models.ingestion import ProjectFile
from app.models.project import ProjectRevision, StructuralProject, Work
from app.models.structural import CalculationMemory, StructuralElement
from app.services.audit_log_service import record_operation_audit
from app.services.storage_service import StorageService


router = APIRouter(tags=["Exportação"])


@router.post("/revisions/{revision_id}/exports/excel", status_code=status.HTTP_201_CREATED)
def export_revision_excel(
    revision_id: str,
    ctx: TenantContext = Depends(require_permission("exports:generate")),
    db: Session = Depends(get_db),
):
    revision = (
        db.query(ProjectRevision)
        .filter(ProjectRevision.id == revision_id, ProjectRevision.company_id == ctx.company_id)
        .first()
    )
    if not revision:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revisão não encontrada.")

    project = db.get(StructuralProject, revision.project_id)
    work = db.get(Work, project.work_id) if project else None
    if not project or not work:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projeto ou obra associados não encontrados.")

    files = (
        db.query(ProjectFile)
        .filter(ProjectFile.revision_id == revision.id, ProjectFile.company_id == ctx.company_id)
        .order_by(ProjectFile.created_at.asc())
        .all()
    )
    elements = (
        db.query(StructuralElement)
        .filter(StructuralElement.revision_id == revision.id, StructuralElement.company_id == ctx.company_id)
        .order_by(StructuralElement.tag.asc())
        .all()
    )
    findings = (
        db.query(AuditFinding)
        .filter(AuditFinding.revision_id == revision.id, AuditFinding.company_id == ctx.company_id)
        .order_by(AuditFinding.created_at.asc())
        .all()
    )

    el_map = {e.id: e for e in elements}
    memories_db = (
        db.query(CalculationMemory)
        .join(StructuralElement, CalculationMemory.element_id == StructuralElement.id)
        .filter(
            CalculationMemory.company_id == ctx.company_id,
            StructuralElement.revision_id == revision.id,
        )
        .order_by(CalculationMemory.calculated_at.asc())
        .all()
    )

    all_revs = (
        db.query(ProjectRevision)
        .filter(ProjectRevision.project_id == project.id, ProjectRevision.company_id == ctx.company_id)
        .order_by(ProjectRevision.created_at.asc())
        .all()
    )

    payload = {
        "algorithm_version": get_settings().algorithm_version,
        "company": {"id": ctx.company.id, "name": ctx.company.name, "cnpj": ctx.company.cnpj},
        "work": {
            "id": work.id,
            "code": work.code,
            "name": work.name,
            "client_name": work.client_name,
            "location": work.location,
        },
        "project": {
            "id": project.id,
            "code": project.code,
            "name": project.name,
            "discipline": project.discipline,
            "design_standard": project.design_standard,
        },
        "revision": {
            "id": revision.id,
            "revision_code": revision.revision_code,
            "description": revision.description,
            "status": revision.status,
        },
        "floors": [
            {
                "id": fl.id,
                "name": fl.name,
                "elevation_start_m": fl.elevation_start_m,
                "elevation_end_m": fl.elevation_end_m,
                "ceiling_height_m": fl.ceiling_height_m,
            }
            for fl in project.floors
        ],
        "files": [
            {
                "id": pf.id,
                "original_filename": pf.original_filename,
                "version_number": pf.version_number,
                "file_format": pf.file_format,
                "effective_unit": pf.effective_unit,
                "sha256_hash": pf.sha256_hash,
            }
            for pf in files
        ],
        "elements": [
            {
                "id": e.id,
                "tag": e.tag,
                "element_type": e.element_type,
                "subtype": e.subtype,
                "floor_name": e.floor.name if e.floor else "Sem pavimento",
                "continuity": e.continuity,
                "width_m": e.width_m,
                "length_m": e.length_m,
                "height_m": e.height_m,
                "diameter_m": e.diameter_m,
                "thickness_m": e.thickness_m,
                "section_area_m2": e.section_area_m2,
                "perimeter_m": e.perimeter_m,
                "raw_metadata": e.raw_metadata_json,
                "quantity": e.quantity,
                "concrete_volume_m3": e.concrete_volume_m3,
                "formwork_area_m2": e.formwork_area_m2,
                "steel_weight_kg": e.steel_weight_kg,
                "steel_source": e.steel_source,
                "validation_status": e.validation_status,
                "confidence_score": e.confidence_score,
                "source_filename": e.source_file.original_filename if e.source_file else "-",
                "source_layer": e.source_layer,
                "source_handle": e.source_handle,
                "is_excluded_from_totals": e.is_excluded_from_totals,
                "recognition_source": e.recognition_source,
                "geometry": e.geometry_json,
            }
            for e in elements
        ],
        "memories": [
            {
                "element_id": m.element_id,
                "element_tag": el_map[m.element_id].tag if m.element_id in el_map else None,
                "floor_name": (el_map[m.element_id].floor.name if el_map[m.element_id].floor else "-")
                if m.element_id in el_map
                else "-",
                "metric_type": m.metric_type,
                "inputs_json": m.inputs_json,
                "formula_expression": m.formula_expression,
                "raw_result": m.raw_result,
                "final_result": m.final_result,
                "unit": m.unit,
                "source_origin": m.source_origin,
                "algorithm_version": m.algorithm_version,
                "validation_status": m.validation_status,
            }
            for m in memories_db
        ],
        "findings": [
            {
                "severity": f.severity,
                "code": f.code,
                "element_tag": el_map[f.element_id].tag if f.element_id and f.element_id in el_map else None,
                "title": f.title,
                "description": f.description,
                "status": f.status,
                "resolution_note": f.resolution_note,
            }
            for f in findings
        ],
        "revisions_history": [
            {
                "revision_code": rv.revision_code,
                "status": rv.status,
                "files": [
                    {
                        "original_filename": pf.original_filename,
                        "version_number": pf.version_number,
                        "file_format": pf.file_format,
                        "effective_unit": pf.effective_unit,
                        "sha256_hash": pf.sha256_hash,
                    }
                    for pf in rv.files
                ],
            }
            for rv in all_revs
        ],
    }

    xlsx_bytes = generate_revision_excel(payload)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"SQI_{project.code}_{revision.revision_code}_{ts}.xlsx"

    storage = StorageService()
    storage_key, sha256_hash, size_bytes = storage.save_bytes(
        company_id=ctx.company_id,
        category="exports",
        scope_id=revision.id,
        original_filename=filename,
        content=xlsx_bytes,
    )

    artifact = ExportArtifact(
        company_id=ctx.company_id,
        revision_id=revision.id,
        generated_by=ctx.user.id,
        export_format="EXCEL",
        filename=filename,
        sha256_hash=sha256_hash,
        storage_key=storage_key,
        summary_json={
            "size_bytes": size_bytes,
            "elements_count": len(elements),
            "findings_count": len(findings),
        },
    )
    db.add(artifact)
    db.flush()

    record_operation_audit(
        db,
        action="EXCEL_EXPORT_GENERATED",
        resource_type="export_artifact",
        resource_id=artifact.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"filename": filename, "sha256": sha256_hash, "revision_id": revision.id},
    )
    db.commit()

    return {
        "id": artifact.id,
        "revision_id": artifact.revision_id,
        "export_format": artifact.export_format,
        "filename": artifact.filename,
        "sha256_hash": artifact.sha256_hash,
        "size_bytes": size_bytes,
        "download_url": f"{get_settings().api_prefix}/exports/{artifact.id}/download",
        "created_at": artifact.created_at,
    }


@router.get("/revisions/{revision_id}/exports")
def list_revision_exports(
    revision_id: str,
    ctx: TenantContext = Depends(require_permission("exports:download")),
    db: Session = Depends(get_db),
):
    artifacts = (
        db.query(ExportArtifact)
        .filter(ExportArtifact.revision_id == revision_id, ExportArtifact.company_id == ctx.company_id)
        .order_by(ExportArtifact.created_at.desc())
        .all()
    )
    return [
        {
            "id": a.id,
            "export_format": a.export_format,
            "filename": a.filename,
            "sha256_hash": a.sha256_hash,
            "summary": a.summary_json,
            "download_url": f"{get_settings().api_prefix}/exports/{a.id}/download",
            "created_at": a.created_at,
        }
        for a in artifacts
    ]


@router.get("/exports/{export_id}/download")
def download_export(
    export_id: str,
    ctx: TenantContext = Depends(require_permission("exports:download")),
    db: Session = Depends(get_db),
):
    artifact = (
        db.query(ExportArtifact)
        .filter(ExportArtifact.id == export_id, ExportArtifact.company_id == ctx.company_id)
        .first()
    )
    if not artifact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exportação não encontrada.")

    storage = StorageService()
    file_path = storage.get_file_path(ctx.company_id, artifact.storage_key)
    media_type = (
        "application/pdf"
        if artifact.export_format == "PDF" or artifact.filename.lower().endswith(".pdf")
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return FileResponse(
        path=str(file_path),
        filename=artifact.filename,
        media_type=media_type,
    )


@router.post("/revisions/{revision_id}/exports/pdf", status_code=status.HTTP_201_CREATED)
def export_revision_pdf(
    revision_id: str,
    ctx: TenantContext = Depends(require_permission("exports:generate")),
    db: Session = Depends(get_db),
):
    """Generate an Enterprise Technical PDF Report with Native Vector CAD Mini-Plan & SHA-256 vault."""
    revision = (
        db.query(ProjectRevision)
        .filter(ProjectRevision.id == revision_id, ProjectRevision.company_id == ctx.company_id)
        .first()
    )
    if not revision:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revisão não encontrada.")

    project = db.get(StructuralProject, revision.project_id)
    work = db.get(Work, project.work_id) if project else None
    if not project or not work:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projeto ou obra associados não encontrados.")

    files = (
        db.query(ProjectFile)
        .filter(ProjectFile.revision_id == revision.id, ProjectFile.company_id == ctx.company_id)
        .order_by(ProjectFile.created_at.desc())
        .all()
    )
    elements = (
        db.query(StructuralElement)
        .filter(StructuralElement.revision_id == revision.id, StructuralElement.company_id == ctx.company_id)
        .order_by(StructuralElement.tag.asc())
        .all()
    )
    findings = (
        db.query(AuditFinding)
        .filter(AuditFinding.revision_id == revision.id, AuditFinding.company_id == ctx.company_id)
        .order_by(AuditFinding.created_at.asc())
        .all()
    )
    el_map = {e.id: e for e in elements}
    memories_db = (
        db.query(CalculationMemory)
        .join(StructuralElement, CalculationMemory.element_id == StructuralElement.id)
        .filter(
            CalculationMemory.company_id == ctx.company_id,
            StructuralElement.revision_id == revision.id,
        )
        .order_by(CalculationMemory.calculated_at.asc())
        .all()
    )

    primary_vg = next((pf.viewer_geometry_json for pf in files if pf.viewer_geometry_json), None)
    payload = {
        "algorithm_version": get_settings().algorithm_version,
        "company": {"id": ctx.company.id, "name": ctx.company.name, "cnpj": ctx.company.cnpj},
        "work": {
            "id": work.id,
            "code": work.code,
            "name": work.name,
            "client_name": work.client_name,
            "location": work.location,
        },
        "project": {
            "id": project.id,
            "code": project.code,
            "name": project.name,
            "discipline": project.discipline,
            "design_standard": project.design_standard,
        },
        "revision": {
            "id": revision.id,
            "revision_code": revision.revision_code,
            "description": revision.description,
            "status": revision.status,
        },
        "floors": [
            {
                "id": fl.id,
                "name": fl.name,
                "elevation_start_m": fl.elevation_start_m,
                "elevation_end_m": fl.elevation_end_m,
                "ceiling_height_m": fl.ceiling_height_m,
            }
            for fl in project.floors
        ],
        "files": [
            {
                "id": pf.id,
                "original_filename": pf.original_filename,
                "version_number": pf.version_number,
                "file_format": pf.file_format,
                "effective_unit": pf.effective_unit,
                "sha256_hash": pf.sha256_hash,
            }
            for pf in files
        ],
        "elements": [
            {
                "id": e.id,
                "tag": e.tag,
                "element_type": e.element_type,
                "subtype": e.subtype,
                "floor_name": e.floor.name if e.floor else "Sem pavimento",
                "continuity": e.continuity,
                "width_m": e.width_m,
                "length_m": e.length_m,
                "height_m": e.height_m,
                "diameter_m": e.diameter_m,
                "thickness_m": e.thickness_m,
                "section_area_m2": e.section_area_m2,
                "perimeter_m": e.perimeter_m,
                "quantity": e.quantity,
                "concrete_volume_m3": e.concrete_volume_m3,
                "formwork_area_m2": e.formwork_area_m2,
                "steel_weight_kg": e.steel_weight_kg,
                "steel_source": e.steel_source,
                "validation_status": e.validation_status,
                "confidence_score": e.confidence_score,
                "source_handle": e.source_handle,
                "is_excluded_from_totals": e.is_excluded_from_totals,
                "geometry": e.geometry_json,
            }
            for e in elements
        ],
        "memories": [
            {
                "element_id": m.element_id,
                "element_tag": el_map[m.element_id].tag if m.element_id in el_map else None,
                "metric_type": m.metric_type,
                "formula_expression": m.formula_expression,
                "final_result": m.final_result,
                "unit": m.unit,
                "source_origin": m.source_origin,
            }
            for m in memories_db
        ],
        "findings": [
            {
                "severity": f.severity,
                "code": f.code,
                "element_tag": el_map[f.element_id].tag if f.element_id and f.element_id in el_map else None,
                "title": f.title,
                "description": f.description,
                "status": f.status,
            }
            for f in findings
        ],
        "viewer_geometry": primary_vg,
    }

    pdf_bytes = generate_revision_pdf(payload)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"SQI_Relatorio_{project.code}_{revision.revision_code}_{ts}.pdf"

    storage = StorageService()
    storage_key, sha256_hash, size_bytes = storage.save_bytes(
        company_id=ctx.company_id,
        category="exports",
        scope_id=revision.id,
        original_filename=filename,
        content=pdf_bytes,
    )

    artifact = ExportArtifact(
        company_id=ctx.company_id,
        revision_id=revision.id,
        generated_by=ctx.user.id,
        export_format="PDF",
        filename=filename,
        sha256_hash=sha256_hash,
        storage_key=storage_key,
        summary_json={
            "size_bytes": size_bytes,
            "elements_count": len(elements),
            "findings_count": len(findings),
        },
    )
    db.add(artifact)
    db.flush()

    record_operation_audit(
        db,
        action="PDF_EXPORT_GENERATED",
        resource_type="export_artifact",
        resource_id=artifact.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"filename": filename, "sha256": sha256_hash, "revision_id": revision.id},
    )
    db.commit()

    return {
        "id": artifact.id,
        "revision_id": artifact.revision_id,
        "export_format": artifact.export_format,
        "filename": artifact.filename,
        "sha256_hash": artifact.sha256_hash,
        "size_bytes": size_bytes,
        "download_url": f"{get_settings().api_prefix}/exports/{artifact.id}/download",
        "created_at": artifact.created_at,
    }


@router.post("/projects/{project_id}/revisions/compare/excel", status_code=status.HTTP_201_CREATED)
def export_revision_diff_excel(
    project_id: str,
    base_revision_id: str,
    target_revision_id: str,
    ctx: TenantContext = Depends(require_permission("exports:generate")),
    db: Session = Depends(get_db),
):
    """Export an Enterprise 3-tab Excel Revision Diff workbook (R00 vs R01) with SHA-256 vault."""
    base_rev = (
        db.query(ProjectRevision)
        .filter(
            ProjectRevision.id == base_revision_id,
            ProjectRevision.project_id == project_id,
            ProjectRevision.company_id == ctx.company_id,
        )
        .first()
    )
    target_rev = (
        db.query(ProjectRevision)
        .filter(
            ProjectRevision.id == target_revision_id,
            ProjectRevision.project_id == project_id,
            ProjectRevision.company_id == ctx.company_id,
        )
        .first()
    )
    if not base_rev or not target_rev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revisões para comparação não encontradas.")

    project = db.get(StructuralProject, project_id)
    work = db.get(Work, project.work_id) if project else None
    if not project or not work:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projeto ou obra não encontrados.")

    def _flat(el: StructuralElement) -> dict:
        return {
            "id": el.id,
            "floor_id": el.floor_id,
            "floor_name": el.floor.name if el.floor else None,
            "source_handle": el.source_handle,
            "element_type": el.element_type,
            "subtype": el.subtype,
            "tag": el.tag,
            "continuity": el.continuity,
            "width_m": el.width_m,
            "length_m": el.length_m,
            "height_m": el.height_m,
            "diameter_m": el.diameter_m,
            "thickness_m": el.thickness_m,
            "section_area_m2": el.section_area_m2,
            "concrete_volume_m3": el.concrete_volume_m3,
            "formwork_area_m2": el.formwork_area_m2,
            "steel_weight_kg": el.steel_weight_kg,
            "is_excluded_from_totals": el.is_excluded_from_totals,
            "geometry": el.geometry_json,
        }

    base_els = (
        db.query(StructuralElement)
        .filter(StructuralElement.revision_id == base_rev.id, StructuralElement.company_id == ctx.company_id)
        .all()
    )
    target_els = (
        db.query(StructuralElement)
        .filter(StructuralElement.revision_id == target_rev.id, StructuralElement.company_id == ctx.company_id)
        .all()
    )

    diff_data = compare_revisions(
        {"id": base_rev.id, "revision_code": base_rev.revision_code, "status": base_rev.status},
        {"id": target_rev.id, "revision_code": target_rev.revision_code, "status": target_rev.status},
        [_flat(e) for e in base_els],
        [_flat(e) for e in target_els],
    )
    xlsx_bytes = generate_revision_diff_excel(
        company_name=ctx.company.name,
        work_name=work.name,
        project_name=project.name,
        diff_data=diff_data,
    )

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"SQI_Diff_{project.code}_{base_rev.revision_code}_vs_{target_rev.revision_code}_{ts}.xlsx"
    storage = StorageService()
    storage_key, sha256_hash, size_bytes = storage.save_bytes(
        company_id=ctx.company_id,
        category="exports",
        scope_id=target_rev.id,
        original_filename=filename,
        content=xlsx_bytes,
    )

    artifact = ExportArtifact(
        company_id=ctx.company_id,
        revision_id=target_rev.id,
        generated_by=ctx.user.id,
        export_format="EXCEL_DIFF",
        filename=filename,
        sha256_hash=sha256_hash,
        storage_key=storage_key,
        summary_json={
            "size_bytes": size_bytes,
            "base_revision": base_rev.revision_code,
            "target_revision": target_rev.revision_code,
            "delta_concrete_m3": diff_data["summary"]["delta_concrete_m3"],
        },
    )
    db.add(artifact)
    db.flush()
    record_operation_audit(
        db,
        action="EXCEL_DIFF_EXPORT_GENERATED",
        resource_type="export_artifact",
        resource_id=artifact.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"filename": filename, "base": base_rev.revision_code, "target": target_rev.revision_code},
    )
    db.commit()

    return {
        "id": artifact.id,
        "revision_id": artifact.revision_id,
        "export_format": artifact.export_format,
        "filename": artifact.filename,
        "sha256_hash": artifact.sha256_hash,
        "size_bytes": size_bytes,
        "download_url": f"{get_settings().api_prefix}/exports/{artifact.id}/download",
        "created_at": artifact.created_at,
    }
