"""Revision Workspace, Structural Elements, Controlled Editing, Validation and Audit Findings endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
import math
import os

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session, defer, joinedload, selectinload

from app.api.deps import TenantContext, require_permission
from app.core.database import get_db
from app.engine.ai_disambiguator import ACTIONABLE_FINDING_CODES, analyze_pending_element
from app.engine.ai_interface import assert_no_fabricated_dimensions
from app.engine.math_engine import (
    calculate_beam_quantities,
    calculate_foundation_quantities,
    calculate_pillar_quantities,
    calculate_ramp_quantities,
    calculate_slab_quantities,
)
from app.engine.revision_diff import compare_revisions
from app.engine.vertical_continuity import analyze_vertical_continuity
from app.models.governance import AuditFinding, OperationAuditLog
from app.models.ingestion import ProcessingJob, ProjectFile
from app.models.project import Floor, ProjectRevision, StructuralProject, Work
from app.models.structural import CalculationMemory, StructuralElement
from app.schemas.project import ElementUpdateRequest, ResolveFindingRequest
from app.services.audit_log_service import record_operation_audit


router = APIRouter(tags=["Quantitativos & Auditoria"])


def _serialize_memory(m: CalculationMemory) -> dict:
    return {
        "id": m.id,
        "metric_type": m.metric_type,
        "inputs": m.inputs_json,
        "formula_expression": m.formula_expression,
        "raw_result": m.raw_result,
        "final_result": m.final_result,
        "unit": m.unit,
        "source_origin": m.source_origin,
        "algorithm_version": m.algorithm_version,
        "validation_status": m.validation_status,
        "is_manual_override": m.is_manual_override,
        "override_reason": m.override_reason,
        "calculated_at": m.calculated_at,
    }


def _serialize_element(
    el: StructuralElement,
    findings_for_el: list[AuditFinding] | None = None,
    *,
    floor_name_map: dict[str, str] | None = None,
    file_name_map: dict[str, str] | None = None,
) -> dict:
    f_list = findings_for_el if findings_for_el is not None else list(el.audit_findings or [])
    open_critical = sum(1 for f in f_list if f.status == "OPEN" and f.severity == "CRITICAL")
    floor_name = (
        floor_name_map.get(el.floor_id) if (floor_name_map is not None and el.floor_id) else (el.floor.name if el.floor else None)
    )
    source_filename = (
        file_name_map.get(el.source_file_id)
        if (file_name_map is not None and el.source_file_id)
        else (el.source_file.original_filename if el.source_file else None)
    )
    return {
        "id": el.id,
        "revision_id": el.revision_id,
        "floor_id": el.floor_id,
        "floor_name": floor_name,
        "source_file_id": el.source_file_id,
        "source_filename": source_filename,
        "element_type": el.element_type,
        "subtype": el.subtype,
        "tag": el.tag,
        "continuity": el.continuity,
        "dimensions": {
            "width_m": el.width_m,
            "length_m": el.length_m,
            "height_m": el.height_m,
            "diameter_m": el.diameter_m,
            "thickness_m": el.thickness_m,
            "section_area_m2": el.section_area_m2,
            "perimeter_m": el.perimeter_m,
            "level_start_m": el.level_start_m,
            "level_end_m": el.level_end_m,
        },
        "quantity": el.quantity,
        "is_excluded_from_totals": el.is_excluded_from_totals,
        "quantities": {
            "concrete_volume_m3": el.concrete_volume_m3,
            "formwork_area_m2": el.formwork_area_m2,
            "steel_weight_kg": el.steel_weight_kg,
            "steel_source": el.steel_source,
        },
        "recognition_source": el.recognition_source,
        "confidence_score": el.confidence_score,
        "validation_status": el.validation_status,
        "open_critical_findings": open_critical,
        "origin": {
            "source_file_id": el.source_file_id,
            "source_filename": source_filename,
            "source_layer": el.source_layer,
            "source_handle": el.source_handle,
        },
        "geometry": el.geometry_json,
        "raw_metadata": el.raw_metadata_json,
        "calculation_memories": [_serialize_memory(m) for m in el.calculation_memories],
    }


def _serialize_finding(f: AuditFinding, el_tag_map: dict[str, str | None] | None = None) -> dict:
    el_tag = (
        el_tag_map.get(f.element_id)
        if (el_tag_map is not None and f.element_id)
        else (f.element.tag if f.element else None)
    )
    return {
        "id": f.id,
        "revision_id": f.revision_id,
        "element_id": f.element_id,
        "element_tag": el_tag,
        "file_id": f.file_id,
        "code": f.code,
        "severity": f.severity,
        "title": f.title,
        "description": f.description,
        "evidence": f.evidence_json,
        "status": f.status,
        "resolution_note": f.resolution_note,
        "resolved_at": f.resolved_at,
        "created_at": f.created_at,
    }


def _refresh_element_validation_lock(db: Session, el: StructuralElement) -> None:
    """Recompute CRITICAL_BLOCKED lock based on open CRITICAL findings."""
    open_crit = (
        db.query(AuditFinding)
        .filter(
            AuditFinding.company_id == el.company_id,
            AuditFinding.element_id == el.id,
            AuditFinding.severity == "CRITICAL",
            AuditFinding.status == "OPEN",
        )
        .count()
    )
    if open_crit > 0 or el.concrete_volume_m3 is None:
        el.validation_status = "CRITICAL_BLOCKED"
    elif el.validation_status == "CRITICAL_BLOCKED":
        el.validation_status = "PENDING_VALIDATION"
    for mem in el.calculation_memories:
        mem.validation_status = el.validation_status


@router.get("/revisions/{revision_id}/workspace")
def get_revision_workspace(
    revision_id: str,
    ctx: TenantContext = Depends(require_permission("elements:read")),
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

    files = (
        db.query(ProjectFile)
        .options(defer(ProjectFile.viewer_geometry_json), joinedload(ProjectFile.floor))
        .filter(ProjectFile.revision_id == revision.id, ProjectFile.company_id == ctx.company_id)
        .order_by(ProjectFile.created_at.desc())
        .all()
    )
    jobs = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.revision_id == revision.id, ProcessingJob.company_id == ctx.company_id)
        .order_by(ProcessingJob.created_at.desc())
        .limit(20)
        .all()
    )
    elements = (
        db.query(StructuralElement)
        .options(selectinload(StructuralElement.calculation_memories))
        .filter(StructuralElement.revision_id == revision.id, StructuralElement.company_id == ctx.company_id)
        .order_by(StructuralElement.tag.asc())
        .all()
    )
    findings = (
        db.query(AuditFinding)
        .filter(AuditFinding.revision_id == revision.id, AuditFinding.company_id == ctx.company_id)
        .order_by(AuditFinding.created_at.desc())
        .all()
    )

    floor_name_map = {fl.id: fl.name for fl in (project.floors if project else [])}
    file_name_map = {pf.id: pf.original_filename for pf in files}
    el_tag_map = {e.id: e.tag for e in elements}

    findings_by_el: dict[str, list[AuditFinding]] = {}
    for f in findings:
        if f.element_id:
            findings_by_el.setdefault(f.element_id, []).append(f)

    active_els = [e for e in elements if not e.is_excluded_from_totals]
    total_concrete = round(sum(e.concrete_volume_m3 or 0.0 for e in active_els), 4)
    total_formwork = round(sum(e.formwork_area_m2 or 0.0 for e in active_els), 4)
    total_steel = round(sum(e.steel_weight_kg or 0.0 for e in active_els), 3)

    # Consolidation by floor & by structural element type
    by_floor: dict[str, dict] = {}
    by_type: dict[str, dict] = {}
    for e in active_els:
        fname = floor_name_map.get(e.floor_id, "Sem pavimento") if e.floor_id else "Sem pavimento"
        bucket = by_floor.setdefault(
            fname,
            {"floor_name": fname, "elements_count": 0, "concrete_m3": 0.0, "formwork_m2": 0.0, "steel_kg": 0.0},
        )
        bucket["elements_count"] += 1
        bucket["concrete_m3"] = round(bucket["concrete_m3"] + (e.concrete_volume_m3 or 0.0), 4)
        bucket["formwork_m2"] = round(bucket["formwork_m2"] + (e.formwork_area_m2 or 0.0), 4)
        bucket["steel_kg"] = round(bucket["steel_kg"] + (e.steel_weight_kg or 0.0), 3)

        t_bucket = by_type.setdefault(
            e.element_type,
            {"element_type": e.element_type, "elements_count": 0, "concrete_m3": 0.0, "formwork_m2": 0.0, "steel_kg": 0.0},
        )
        t_bucket["elements_count"] += 1
        t_bucket["concrete_m3"] = round(t_bucket["concrete_m3"] + (e.concrete_volume_m3 or 0.0), 4)
        t_bucket["formwork_m2"] = round(t_bucket["formwork_m2"] + (e.formwork_area_m2 or 0.0), 4)
        t_bucket["steel_kg"] = round(t_bucket["steel_kg"] + (e.steel_weight_kg or 0.0), 3)

    return {
        "work": {"id": work.id, "code": work.code, "name": work.name} if work else None,
        "project": {
            "id": project.id,
            "code": project.code,
            "name": project.name,
            "design_standard": project.design_standard,
            "default_floor_height_m": project.default_floor_height_m,
            "floors": [
                {
                    "id": fl.id,
                    "name": fl.name,
                    "sequence_order": fl.sequence_order,
                    "elevation_start_m": fl.elevation_start_m,
                    "elevation_end_m": fl.elevation_end_m,
                    "ceiling_height_m": fl.ceiling_height_m,
                }
                for fl in (project.floors if project else [])
            ],
        }
        if project
        else None,
        "revision": {
            "id": revision.id,
            "revision_code": revision.revision_code,
            "description": revision.description,
            "status": revision.status,
            "measurement_criteria_snapshot": revision.measurement_criteria_snapshot,
            "created_at": revision.created_at,
        },
        "summary": {
            "elements_total": len(elements),
            "elements_active": len(active_els),
            "elements_excluded_duplicates": len(elements) - len(active_els),
            "elements_validated": sum(1 for e in active_els if e.validation_status == "VALIDATED"),
            "elements_pending": sum(1 for e in active_els if e.validation_status == "PENDING_VALIDATION"),
            "elements_critical_blocked": sum(1 for e in elements if e.validation_status == "CRITICAL_BLOCKED"),
            "concrete_volume_m3": total_concrete,
            "formwork_area_m2": total_formwork,
            "steel_weight_kg": total_steel,
            "open_findings_total": sum(1 for f in findings if f.status == "OPEN"),
            "open_findings_critical": sum(1 for f in findings if f.status == "OPEN" and f.severity == "CRITICAL"),
            "by_floor": list(by_floor.values()),
            "by_type": list(by_type.values()),
        },
        "files": [
            {
                "id": pf.id,
                "original_filename": pf.original_filename,
                "file_format": pf.file_format,
                "version_number": pf.version_number,
                "sha256_hash": pf.sha256_hash,
                "detected_unit": pf.detected_unit,
                "effective_unit": pf.effective_unit,
                "detected_scale": pf.detected_scale,
                "default_height_m": pf.default_height_m,
                "floor_id": pf.floor_id,
                "floor_name": pf.floor.name if pf.floor else None,
                "preflight_report": pf.preflight_report,
                "status": pf.status,
                "created_at": pf.created_at,
            }
            for pf in files
        ],
        "jobs": [
            {
                "id": j.id,
                "file_id": j.file_id,
                "status": j.status,
                "progress_pct": j.progress_pct,
                "current_stage": j.current_stage,
                "stage_logs": j.stage_logs,
                "result_summary": j.result_summary,
                "error_message": j.error_message,
                "created_at": j.created_at,
                "finished_at": j.finished_at,
            }
            for j in jobs
        ],
        "elements": [
            _serialize_element(
                e,
                findings_by_el.get(e.id, []),
                floor_name_map=floor_name_map,
                file_name_map=file_name_map,
            )
            for e in elements
        ],
        "audit_findings": [_serialize_finding(f, el_tag_map) for f in findings],
    }


@router.get("/elements/{element_id}")
def get_element_detail(
    element_id: str,
    ctx: TenantContext = Depends(require_permission("elements:read")),
    db: Session = Depends(get_db),
):
    el = (
        db.query(StructuralElement)
        .filter(StructuralElement.id == element_id, StructuralElement.company_id == ctx.company_id)
        .first()
    )
    if not el:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Elemento estrutural não encontrado.")
    return {
        "element": _serialize_element(el),
        "audit_findings": [_serialize_finding(f) for f in el.audit_findings],
    }


@router.patch("/elements/{element_id}")
def update_element_controlled(
    element_id: str,
    payload: ElementUpdateRequest,
    ctx: TenantContext = Depends(require_permission("elements:write")),
    db: Session = Depends(get_db),
):
    """Controlled engineering override: updates dimensions/tag, recalculates deterministically, logs audit."""
    el = (
        db.query(StructuralElement)
        .filter(StructuralElement.id == element_id, StructuralElement.company_id == ctx.company_id)
        .first()
    )
    if not el:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Elemento não encontrado.")

    before_snapshot = {
        "tag": el.tag,
        "continuity": el.continuity,
        "width_m": el.width_m,
        "length_m": el.length_m,
        "diameter_m": el.diameter_m,
        "height_m": el.height_m,
        "quantity": el.quantity,
        "is_excluded_from_totals": el.is_excluded_from_totals,
    }

    if payload.tag is not None:
        el.tag = payload.tag.strip().upper() or None
    if payload.floor_id is not None:
        floor = db.query(Floor).filter(Floor.id == payload.floor_id, Floor.company_id == ctx.company_id).first()
        if not floor:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pavimento não encontrado.")
        el.floor_id = floor.id
    if payload.continuity is not None:
        el.continuity = payload.continuity
    if payload.width_m is not None:
        el.width_m = payload.width_m
    if payload.length_m is not None:
        el.length_m = payload.length_m
    if payload.diameter_m is not None:
        el.diameter_m = payload.diameter_m
    if payload.height_m is not None:
        el.height_m = payload.height_m
    if payload.thickness_m is not None:
        el.thickness_m = payload.thickness_m
    if payload.section_area_m2 is not None:
        el.section_area_m2 = payload.section_area_m2
    if payload.slope_pct is not None:
        meta = dict(el.raw_metadata_json or {})
        meta["slope_pct"] = payload.slope_pct
        el.raw_metadata_json = meta
    if payload.quantity is not None:
        el.quantity = payload.quantity
    if payload.is_excluded_from_totals is not None:
        el.is_excluded_from_totals = payload.is_excluded_from_totals

    # Update geometric derived properties deterministically for rectangular/circular overrides
    if el.element_type == "PILLAR":
        if el.subtype == "RECTANGULAR" and el.width_m and el.length_m:
            el.section_area_m2 = round(el.width_m * el.length_m, 6)
            el.perimeter_m = round(2.0 * (el.width_m + el.length_m), 6)
        elif el.subtype == "CIRCULAR" and el.diameter_m:
            r = el.diameter_m / 2.0
            el.section_area_m2 = round(math.pi * r * r, 6)
            el.perimeter_m = round(math.pi * el.diameter_m, 6)
    elif el.element_type == "BEAM" and el.width_m and el.height_m:
        el.section_area_m2 = round(el.width_m * el.height_m, 6)

    # Auto-resolve missing dimension findings when user supplies the missing input
    resolved_codes = []
    if el.height_m and el.height_m > 0:
        resolved_codes.extend(["MISSING_HEIGHT", "MISSING_BEAM_HEIGHT", "VARIABLE_BEAM_HEIGHT", "MISSING_FOUNDATION_HEIGHT"])
    if el.thickness_m and el.thickness_m > 0:
        resolved_codes.append("MISSING_SLAB_THICKNESS")
    if payload.slope_pct is not None:
        resolved_codes.append("MISSING_RAMP_SLOPE")
    if el.tag:
        resolved_codes.append("UNTAGGED_ELEMENT")

    if resolved_codes:
        open_to_close = (
            db.query(AuditFinding)
            .filter(
                AuditFinding.company_id == ctx.company_id,
                AuditFinding.element_id == el.id,
                AuditFinding.code.in_(resolved_codes),
                AuditFinding.status == "OPEN",
            )
            .all()
        )
        for mf in open_to_close:
            mf.status = "RESOLVED"
            mf.resolved_by = ctx.user.id
            mf.resolved_at = datetime.now(timezone.utc)
            mf.resolution_note = f"Resolvido via edição controlada: {payload.override_reason}"

    revision = db.get(ProjectRevision, el.revision_id)
    criteria = dict(revision.measurement_criteria_snapshot or {}) if revision else {}
    origin_str = (
        f"DXF:{el.source_file.original_filename if el.source_file else 'MANUAL'}"
        f"#handle:{el.source_handle or 'N/A'}@layer:{el.source_layer or 'N/A'} (MANUAL_OVERRIDE)"
    )

    meta_now = el.raw_metadata_json or {}
    if el.element_type == "BEAM":
        vol_m3, form_m2, memories = calculate_beam_quantities(
            width_m=el.width_m,
            height_m=el.height_m,
            length_m=el.length_m,
            subtype=el.subtype,
            left_slab_thickness_m=float(meta_now.get("left_slab_thickness_m", 0.0)),
            right_slab_thickness_m=float(meta_now.get("right_slab_thickness_m", 0.0)),
            deduct_slab_in_concrete=False,
            intersection_deduction_m3=float(meta_now.get("beam_intersection_deduction_m3", 0.0)),
            quantity=el.quantity,
            source_origin=origin_str,
            criteria=criteria,
            validation_status="PENDING_VALIDATION",
        )
    elif el.element_type == "SLAB":
        vol_m3, form_m2, memories = calculate_slab_quantities(
            gross_area_m2=el.section_area_m2,
            thickness_m=el.thickness_m,
            subtype=el.subtype,
            perimeter_m=el.perimeter_m or 0.0,
            openings_areas_m2=meta_now.get("openings_areas_m2") or [],
            quantity=el.quantity,
            source_origin=origin_str,
            criteria=criteria,
            validation_status="PENDING_VALIDATION",
        )
    elif el.element_type == "FOUNDATION":
        if el.height_m and el.height_m > 0:
            if el.subtype == "PILE" and el.diameter_m and el.diameter_m > 0:
                vol_m3, form_m2, memories = calculate_foundation_quantities(
                    subtype="PILE",
                    diameter_m=el.diameter_m,
                    height_m=el.height_m,
                    quantity=el.quantity,
                    source_origin=origin_str,
                    criteria=criteria,
                    validation_status="PENDING_VALIDATION",
                )
            elif el.width_m and el.length_m:
                vol_m3, form_m2, memories = calculate_foundation_quantities(
                    subtype=el.subtype,
                    length_m=el.length_m,
                    width_m=el.width_m,
                    height_m=el.height_m,
                    top_length_m=meta_now.get("top_length_m"),
                    top_width_m=meta_now.get("top_width_m"),
                    base_skirt_height_m=float(meta_now.get("base_skirt_height_m") or 0.0),
                    quantity=el.quantity,
                    source_origin=origin_str,
                    criteria=criteria,
                    validation_status="PENDING_VALIDATION",
                )
            else:
                vol_m3, form_m2, memories = None, None, []
        else:
            vol_m3, form_m2, memories = None, None, []
    elif el.element_type == "RAMP":
        proj_area = float(meta_now.get("projected_area_m2") or el.section_area_m2 or 0.0)
        if payload.section_area_m2 is not None:
            proj_area = payload.section_area_m2
            meta_up = dict(meta_now)
            meta_up["projected_area_m2"] = proj_area
            el.raw_metadata_json = meta_up
        slope_val = meta_now.get("slope_pct")
        slope_factor = math.sqrt(1.0 + ((float(slope_val) if slope_val else 0.0) / 100.0) ** 2)
        el.section_area_m2 = round(proj_area * slope_factor, 4)
        vol_m3, form_m2, memories = calculate_ramp_quantities(
            projected_area_m2=proj_area,
            thickness_m=el.thickness_m,
            slope_pct=slope_val,
            perimeter_m=el.perimeter_m or 0.0,
            openings_areas_m2=meta_now.get("openings_areas_m2") or [],
            quantity=el.quantity,
            source_origin=origin_str,
            criteria=criteria,
            validation_status="PENDING_VALIDATION",
        )
    else:
        vol_m3, form_m2, memories = calculate_pillar_quantities(
            subtype=el.subtype,
            width_m=el.width_m,
            length_m=el.length_m,
            diameter_m=el.diameter_m,
            section_area_m2=el.section_area_m2,
            perimeter_m=el.perimeter_m,
            height_m=el.height_m,
            quantity=el.quantity,
            source_origin=origin_str,
            criteria=criteria,
            validation_status="PENDING_VALIDATION",
        )
    el.concrete_volume_m3 = vol_m3
    el.formwork_area_m2 = form_m2
    el.recognition_source = "MANUAL_OVERRIDE"

    # Replace calculation memories with fresh deterministic recalculation
    for old_m in list(el.calculation_memories):
        db.delete(old_m)
    db.flush()
    for mem in memories:
        db.add(
            CalculationMemory(
                company_id=ctx.company_id,
                element_id=el.id,
                metric_type=mem.metric_type,
                inputs_json=mem.inputs,
                formula_expression=mem.formula_expression,
                raw_result=mem.raw_result,
                final_result=mem.final_result,
                unit=mem.unit,
                source_origin=mem.source_origin,
                algorithm_version=mem.algorithm_version,
                validation_status="PENDING_VALIDATION",
                is_manual_override=True,
                override_reason=payload.override_reason,
            )
        )
    db.flush()
    db.refresh(el)
    _refresh_element_validation_lock(db, el)

    record_operation_audit(
        db,
        action="STRUCTURAL_ELEMENT_CONTROLLED_EDIT",
        resource_type="structural_element",
        resource_id=el.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={
            "before": before_snapshot,
            "after": {
                "tag": el.tag,
                "continuity": el.continuity,
                "width_m": el.width_m,
                "length_m": el.length_m,
                "diameter_m": el.diameter_m,
                "height_m": el.height_m,
                "quantity": el.quantity,
                "concrete_volume_m3": el.concrete_volume_m3,
                "formwork_area_m2": el.formwork_area_m2,
            },
            "override_reason": payload.override_reason,
        },
    )
    db.commit()
    db.refresh(el)
    return _serialize_element(el)


@router.post("/elements/{element_id}/validate")
def validate_element(
    element_id: str,
    ctx: TenantContext = Depends(require_permission("elements:validate")),
    db: Session = Depends(get_db),
):
    """Promote element to VALIDATED — strictly blocked if any open CRITICAL finding or missing memory exists."""
    el = (
        db.query(StructuralElement)
        .filter(StructuralElement.id == element_id, StructuralElement.company_id == ctx.company_id)
        .first()
    )
    if not el:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Elemento não encontrado.")

    open_critical = (
        db.query(AuditFinding)
        .filter(
            AuditFinding.company_id == ctx.company_id,
            AuditFinding.element_id == el.id,
            AuditFinding.severity == "CRITICAL",
            AuditFinding.status == "OPEN",
        )
        .all()
    )
    if open_critical:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Elemento bloqueado por {len(open_critical)} ocorrência(s) CRÍTICA(S) aberta(s): "
                f"{', '.join(f.code for f in open_critical)}. Resolva antes de validar."
            ),
        )
    if el.concrete_volume_m3 is None or not el.calculation_memories:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Elemento sem memória de cálculo válida não pode ser marcado como VALIDATED.",
        )

    el.validation_status = "VALIDATED"
    for mem in el.calculation_memories:
        mem.validation_status = "VALIDATED"

    record_operation_audit(
        db,
        action="STRUCTURAL_ELEMENT_VALIDATED",
        resource_type="structural_element",
        resource_id=el.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"tag": el.tag, "concrete_volume_m3": el.concrete_volume_m3, "formwork_area_m2": el.formwork_area_m2},
    )
    db.commit()
    db.refresh(el)
    return _serialize_element(el)


@router.get("/revisions/{revision_id}/audit-findings")
def list_audit_findings(
    revision_id: str,
    severity: str | None = None,
    finding_status: str | None = None,
    ctx: TenantContext = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
):
    q = db.query(AuditFinding).filter(
        AuditFinding.revision_id == revision_id,
        AuditFinding.company_id == ctx.company_id,
    )
    if severity:
        q = q.filter(AuditFinding.severity == severity.upper())
    if finding_status:
        q = q.filter(AuditFinding.status == finding_status.upper())
    findings = q.order_by(AuditFinding.created_at.desc()).all()
    return [_serialize_finding(f) for f in findings]


@router.post("/audit-findings/{finding_id}/resolve")
def resolve_audit_finding(
    finding_id: str,
    payload: ResolveFindingRequest,
    ctx: TenantContext = Depends(require_permission("audit:resolve")),
    db: Session = Depends(get_db),
):
    finding = (
        db.query(AuditFinding)
        .filter(AuditFinding.id == finding_id, AuditFinding.company_id == ctx.company_id)
        .first()
    )
    if not finding:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ocorrência de auditoria não encontrada.")

    finding.status = payload.status
    finding.resolution_note = payload.resolution_note.strip()
    finding.resolved_by = ctx.user.id
    finding.resolved_at = datetime.now(timezone.utc)
    db.flush()

    if finding.element_id:
        el = db.get(StructuralElement, finding.element_id)
        if el:
            _refresh_element_validation_lock(db, el)

    record_operation_audit(
        db,
        action="AUDIT_FINDING_RESOLVED",
        resource_type="audit_finding",
        resource_id=finding.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"code": finding.code, "status": finding.status, "resolution_note": finding.resolution_note},
    )
    db.commit()
    db.refresh(finding)
    return _serialize_finding(finding)


@router.get("/audit-logs")
def list_operation_audit_logs(
    limit: int = 50,
    ctx: TenantContext = Depends(require_permission("company:audit_logs:read")),
    db: Session = Depends(get_db),
):
    logs = (
        db.query(OperationAuditLog)
        .filter(OperationAuditLog.company_id == ctx.company_id)
        .order_by(OperationAuditLog.created_at.desc())
        .limit(min(limit, 200))
        .all()
    )
    return [
        {
            "id": l.id,
            "action": l.action,
            "resource_type": l.resource_type,
            "resource_id": l.resource_id,
            "actor_user_id": l.actor_user_id,
            "ip_address": l.ip_address,
            "details": l.details_json,
            "created_at": l.created_at,
        }
        for l in logs
    ]


def _flatten_element_for_engine(el: StructuralElement) -> dict:
    return {
        "id": el.id,
        "floor_id": el.floor_id,
        "floor_name": el.floor.name if el.floor else None,
        "source_file_id": el.source_file_id,
        "source_filename": el.source_file.original_filename if el.source_file else None,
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
        "perimeter_m": el.perimeter_m,
        "level_start_m": el.level_start_m,
        "level_end_m": el.level_end_m,
        "concrete_volume_m3": el.concrete_volume_m3,
        "formwork_area_m2": el.formwork_area_m2,
        "steel_weight_kg": el.steel_weight_kg,
        "is_excluded_from_totals": el.is_excluded_from_totals,
        "geometry": el.geometry_json,
    }


@router.get("/revisions/{revision_id}/vertical-continuity")
def get_revision_vertical_continuity(
    revision_id: str,
    ctx: TenantContext = Depends(require_permission("elements:read")),
    db: Session = Depends(get_db),
):
    """Run 3D Multi-Floor Vertical Continuity & automatic ΔZ ceiling-height audit."""
    revision = (
        db.query(ProjectRevision)
        .filter(ProjectRevision.id == revision_id, ProjectRevision.company_id == ctx.company_id)
        .first()
    )
    if not revision:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revisão não encontrada.")

    project = db.get(StructuralProject, revision.project_id)
    floors_data = [
        {
            "id": fl.id,
            "name": fl.name,
            "sequence_order": fl.sequence_order,
            "elevation_start_m": fl.elevation_start_m,
            "elevation_end_m": fl.elevation_end_m,
            "ceiling_height_m": fl.ceiling_height_m,
        }
        for fl in (project.floors if project else [])
    ]
    elements = (
        db.query(StructuralElement)
        .filter(StructuralElement.revision_id == revision.id, StructuralElement.company_id == ctx.company_id)
        .all()
    )
    return analyze_vertical_continuity(
        floors_data,
        [_flatten_element_for_engine(e) for e in elements],
    )


@router.post("/revisions/{revision_id}/vertical-continuity/apply-heights")
def apply_vertical_delta_z_heights(
    revision_id: str,
    ctx: TenantContext = Depends(require_permission("elements:write")),
    db: Session = Depends(get_db),
):
    """Apply inter-floor ΔZ heights computed from real Z elevations and recalculate affected pillars."""
    revision = (
        db.query(ProjectRevision)
        .filter(ProjectRevision.id == revision_id, ProjectRevision.company_id == ctx.company_id)
        .first()
    )
    if not revision:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revisão não encontrada.")

    project = db.get(StructuralProject, revision.project_id)
    floors_db = list(project.floors) if project else []
    floors_map = {fl.id: fl for fl in floors_db}
    elements = (
        db.query(StructuralElement)
        .filter(StructuralElement.revision_id == revision.id, StructuralElement.company_id == ctx.company_id)
        .all()
    )

    analysis = analyze_vertical_continuity(
        [
            {
                "id": fl.id,
                "name": fl.name,
                "sequence_order": fl.sequence_order,
                "elevation_start_m": fl.elevation_start_m,
                "elevation_end_m": fl.elevation_end_m,
                "ceiling_height_m": fl.ceiling_height_m,
            }
            for fl in floors_db
        ],
        [_flatten_element_for_engine(e) for e in elements],
    )

    criteria = dict(revision.measurement_criteria_snapshot or {})
    updated_floors = 0
    updated_pillars = 0

    for fl_info in analysis["floors_ordered"]:
        dz = fl_info.get("computed_delta_z_m")
        if dz is None:
            continue
        fid = fl_info.get("floor_id")
        if fid and fid in floors_map:
            fl_obj = floors_map[fid]
            fl_obj.ceiling_height_m = dz
            if fl_info.get("effective_elevation_m") is not None:
                fl_obj.elevation_start_m = fl_info["effective_elevation_m"]
                fl_obj.elevation_end_m = round(fl_info["effective_elevation_m"] + dz, 4)
            updated_floors += 1

        # Recalculate pillars belonging to this level
        lvl_name = fl_info["name"]
        for el in elements:
            if el.element_type != "PILLAR" or el.is_excluded_from_totals:
                continue
            matches_level = (fid and el.floor_id == fid) or (
                not fid and (el.source_file and el.source_file.original_filename == lvl_name)
            )
            if not matches_level:
                continue
            el.height_m = dz
            if fl_info.get("effective_elevation_m") is not None:
                el.level_start_m = fl_info["effective_elevation_m"]
                el.level_end_m = round(fl_info["effective_elevation_m"] + dz, 4)
            origin_str = f"{el.source_file.original_filename if el.source_file else 'CAD'} | ΔZ Auto ({lvl_name})"
            vol, form, mems = calculate_pillar_quantities(
                subtype=el.subtype,
                width_m=el.width_m,
                length_m=el.length_m,
                diameter_m=el.diameter_m,
                section_area_m2=el.section_area_m2,
                perimeter_m=el.perimeter_m,
                height_m=dz,
                criteria=criteria,
                source_origin=origin_str,
            )
            el.concrete_volume_m3 = vol
            el.formwork_area_m2 = form
            db.query(CalculationMemory).filter(
                CalculationMemory.element_id == el.id,
                CalculationMemory.metric_type.in_(["CONCRETE_VOLUME", "FORMWORK_AREA"]),
            ).delete(synchronize_session=False)
            for m in mems:
                db.add(
                    CalculationMemory(
                        company_id=ctx.company_id,
                        element_id=el.id,
                        metric_type=m.metric_type,
                        inputs_json=m.inputs,
                        formula_expression=m.formula_expression,
                        raw_result=m.raw_result,
                        final_result=m.final_result,
                        unit=m.unit,
                        source_origin=m.source_origin,
                        algorithm_version=m.algorithm_version,
                        validation_status=el.validation_status,
                        is_manual_override=False,
                        override_reason=f"Pé-direito ΔZ={dz:.2f}m aplicado via Continuidade Vertical 3D.",
                    )
                )
            _refresh_element_validation_lock(db, el)
            updated_pillars += 1

    record_operation_audit(
        db,
        action="VERTICAL_DELTA_Z_APPLIED",
        resource_type="project_revision",
        resource_id=revision.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"updated_floors": updated_floors, "updated_pillars": updated_pillars},
    )
    db.commit()
    return {
        "updated_floors": updated_floors,
        "updated_pillars": updated_pillars,
        "message": f"Pé-direito ΔZ aplicado em {updated_floors} pavimento(s) e {updated_pillars} pilar(es) recalculado(s).",
    }


@router.get("/projects/{project_id}/revisions/compare")
def compare_project_revisions(
    project_id: str,
    base_revision_id: str,
    target_revision_id: str,
    ctx: TenantContext = Depends(require_permission("elements:read")),
    db: Session = Depends(get_db),
):
    """Compare two revisions (e.g. R00 vs R01) of the same project deterministically."""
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
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Revisão base ou revisão comparada não encontrada neste projeto.",
        )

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

    return compare_revisions(
        {"id": base_rev.id, "revision_code": base_rev.revision_code, "status": base_rev.status},
        {"id": target_rev.id, "revision_code": target_rev.revision_code, "status": target_rev.status},
        [_flatten_element_for_engine(e) for e in base_els],
        [_flatten_element_for_engine(e) for e in target_els],
    )


class AcceptAIProposalRequest(BaseModel):
    finding_id: str | None = None
    tag: str | None = None
    width_m: float | None = None
    length_m: float | None = None
    height_m: float | None = None
    diameter_m: float | None = None
    thickness_m: float | None = None
    provider: str | None = "CONTEXTUAL_EVIDENCE_ENGINE"
    rationale: str | None = None


@router.post("/revisions/{revision_id}/ai-assist/analyze")
def analyze_revision_pending_with_ai(
    revision_id: str,
    limit: int = 12,
    include_crops: bool = True,
    ctx: TenantContext = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
):
    """Surgically analyze ONLY open pending/critical elements (read-only; never auto-modifies DB)."""
    revision = (
        db.query(ProjectRevision)
        .filter(ProjectRevision.id == revision_id, ProjectRevision.company_id == ctx.company_id)
        .first()
    )
    if not revision:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revisão não encontrada.")

    open_findings = (
        db.query(AuditFinding)
        .filter(
            AuditFinding.revision_id == revision.id,
            AuditFinding.company_id == ctx.company_id,
            AuditFinding.status == "OPEN",
            AuditFinding.element_id.isnot(None),
        )
        .order_by(AuditFinding.created_at.asc())
        .all()
    )
    actionable = [f for f in open_findings if f.code in ACTIONABLE_FINDING_CODES][: min(limit, 30)]

    all_elements = (
        db.query(StructuralElement)
        .filter(StructuralElement.revision_id == revision.id, StructuralElement.company_id == ctx.company_id)
        .all()
    )
    el_by_id = {e.id: e for e in all_elements}
    flat_peers = [_flatten_element_for_engine(e) for e in all_elements if not e.is_excluded_from_totals]

    files_map = {
        pf.id: pf
        for pf in db.query(ProjectFile)
        .filter(ProjectFile.revision_id == revision.id, ProjectFile.company_id == ctx.company_id)
        .all()
    }

    proposals: list[dict] = []
    seen_pairs: set[tuple[str, str]] = set()
    for f in actionable:
        el = el_by_id.get(f.element_id) if f.element_id else None
        if not el:
            continue
        pair_key = (el.id, f.code)
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        pf = files_map.get(el.source_file_id) if el.source_file_id else None
        vg = pf.viewer_geometry_json if pf else None
        prop = analyze_pending_element(
            target_element=_flatten_element_for_engine(el),
            finding_id=f.id,
            finding_code=f.code,
            viewer_geometry=vg,
            peer_elements=flat_peers,
            include_crop_png=include_crops,
        )
        proposals.append(
            {
                "element_id": prop.element_id,
                "element_tag": prop.element_tag,
                "element_type": prop.element_type,
                "finding_id": prop.finding_id,
                "finding_code": prop.finding_code,
                "finding_severity": f.severity,
                "finding_title": f.title,
                "status": prop.status,
                "provider": prop.provider,
                "proposed_fields": prop.proposed_fields,
                "confidence": prop.confidence,
                "rationale": prop.rationale,
                "evidence_texts": prop.evidence_texts,
                "crop_png_base64": prop.crop_png_base64,
                "requires_human_validation": prop.requires_human_validation,
            }
        )

    ready_count = sum(1 for p in proposals if p["status"] == "PROPOSAL_READY")
    return {
        "revision_id": revision.id,
        "gemini_vision_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "analyzed_count": len(proposals),
        "proposals_ready_count": ready_count,
        "insufficient_evidence_count": len(proposals) - ready_count,
        "proposals": proposals,
    }


@router.post("/elements/{element_id}/ai-assist/accept")
def accept_ai_assist_proposal(
    element_id: str,
    payload: AcceptAIProposalRequest,
    ctx: TenantContext = Depends(require_permission("elements:write")),
    db: Session = Depends(get_db),
):
    """Apply engineer-confirmed AI proposal through the deterministic Math Engine with full audit trail."""
    el = (
        db.query(StructuralElement)
        .filter(StructuralElement.id == element_id, StructuralElement.company_id == ctx.company_id)
        .first()
    )
    if not el:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Elemento estrutural não encontrado.")

    proposed_dict = payload.model_dump(exclude_none=True)
    assert_no_fabricated_dimensions(proposed_dict)

    applied_fields: dict = {}
    if payload.tag is not None:
        el.tag = payload.tag.strip().upper()
        applied_fields["tag"] = el.tag
    if payload.width_m is not None:
        el.width_m = payload.width_m
        applied_fields["width_m"] = payload.width_m
    if payload.length_m is not None:
        el.length_m = payload.length_m
        applied_fields["length_m"] = payload.length_m
    if payload.height_m is not None:
        el.height_m = payload.height_m
        applied_fields["height_m"] = payload.height_m
    if payload.diameter_m is not None:
        el.diameter_m = payload.diameter_m
        applied_fields["diameter_m"] = payload.diameter_m
    if payload.thickness_m is not None:
        el.thickness_m = payload.thickness_m
        applied_fields["thickness_m"] = payload.thickness_m

    if not applied_fields:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nenhum campo proposto para aplicação.")

    revision = db.get(ProjectRevision, el.revision_id)
    criteria = dict(revision.measurement_criteria_snapshot or {}) if revision else {}
    origin_str = f"{el.source_file.original_filename if el.source_file else 'CAD'} | Aceite Assistente IA"
    override_note = f"Proposta assistida ({payload.provider}) confirmada pelo engenheiro: {payload.rationale or applied_fields}"

    vol, form, mems = None, None, []
    if el.element_type == "PILLAR":
        if el.subtype == "CIRCULAR" and el.diameter_m:
            el.section_area_m2 = round(math.pi * (el.diameter_m ** 2) / 4.0, 6)
            el.perimeter_m = round(math.pi * el.diameter_m, 4)
        elif el.width_m and el.length_m:
            el.section_area_m2 = round(el.width_m * el.length_m, 6)
            el.perimeter_m = round(2.0 * (el.width_m + el.length_m), 4)
        vol, form, mems = calculate_pillar_quantities(
            subtype=el.subtype,
            width_m=el.width_m,
            length_m=el.length_m,
            diameter_m=el.diameter_m,
            section_area_m2=el.section_area_m2,
            perimeter_m=el.perimeter_m,
            height_m=el.height_m,
            criteria=criteria,
            source_origin=origin_str,
        )
    elif el.element_type == "BEAM":
        vol, form, mems = calculate_beam_quantities(
            width_m=el.width_m,
            height_m=el.height_m,
            length_m=el.length_m,
            subtype=el.subtype,
            criteria=criteria,
            source_origin=origin_str,
        )
    elif el.element_type == "SLAB":
        vol, form, mems = calculate_slab_quantities(
            gross_area_m2=el.section_area_m2,
            thickness_m=el.thickness_m,
            subtype=el.subtype,
            perimeter_m=el.perimeter_m,
            criteria=criteria,
            source_origin=origin_str,
        )
    elif el.element_type == "RAMP":
        slope = (el.raw_metadata_json or {}).get("slope_pct")
        vol, form, mems = calculate_ramp_quantities(
            projected_area_m2=el.section_area_m2,
            thickness_m=el.thickness_m,
            slope_pct=slope,
            perimeter_m=el.perimeter_m,
            criteria=criteria,
            source_origin=origin_str,
        )
    elif el.element_type == "FOUNDATION":
        vol, form, mems = calculate_foundation_quantities(
            subtype=el.subtype,
            length_m=el.length_m,
            width_m=el.width_m,
            height_m=el.height_m,
            diameter_m=el.diameter_m,
            criteria=criteria,
            source_origin=origin_str,
        )

    if mems:
        el.concrete_volume_m3 = vol
        el.formwork_area_m2 = form
        db.query(CalculationMemory).filter(
            CalculationMemory.element_id == el.id,
            CalculationMemory.metric_type.in_(["CONCRETE_VOLUME", "FORMWORK_AREA"]),
        ).delete(synchronize_session=False)
        for m in mems:
            db.add(
                CalculationMemory(
                    company_id=ctx.company_id,
                    element_id=el.id,
                    metric_type=m.metric_type,
                    inputs_json=m.inputs,
                    formula_expression=m.formula_expression,
                    raw_result=m.raw_result,
                    final_result=m.final_result,
                    unit=m.unit,
                    source_origin=m.source_origin,
                    algorithm_version=m.algorithm_version,
                    validation_status="PENDING_VALIDATION",
                    is_manual_override=True,
                    override_reason=override_note,
                )
            )

    # Resolve linked finding (or matching finding code on this element)
    if payload.finding_id:
        f_obj = (
            db.query(AuditFinding)
            .filter(AuditFinding.id == payload.finding_id, AuditFinding.company_id == ctx.company_id)
            .first()
        )
        if f_obj and f_obj.status == "OPEN":
            f_obj.status = "RESOLVED"
            f_obj.resolution_note = override_note
            f_obj.resolved_by = ctx.user.id
            f_obj.resolved_at = datetime.now(timezone.utc)

    db.flush()
    _refresh_element_validation_lock(db, el)
    record_operation_audit(
        db,
        action="AI_ASSIST_PROPOSAL_ACCEPTED",
        resource_type="structural_element",
        resource_id=el.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"applied_fields": applied_fields, "finding_id": payload.finding_id, "provider": payload.provider},
    )
    db.commit()
    db.refresh(el)
    return _serialize_element(el)
