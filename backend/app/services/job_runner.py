"""Asynchronous CAD (DXF / DWG) Processing Job Runner — Lock-Free Full Structural Pipeline.

Pipeline Stages:
0. Optional DWG -> DXF headless conversion (AutoCAD Core Console / ODA File Converter)
1. DXF Parse & Pre-Flight Checks (units, scale, bounds, layers)
2. Structural Recognition: Pillars + Slabs & Ramps + Beams (STRtree accelerated)
3. Unified Technical Audit (duplicates, overlaps, missing dimensions, text mismatches)
4. Deterministic Math Engine (Concrete m³, Formwork m², Calculation Memory)
5. Single Fast Atomic DB Persistence (zero long-held write locks)
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import uuid

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.logging import configure_logging
from app.engine.auditor import run_technical_audit
from app.engine.beam_recognizer import recognize_beams
from app.engine.dwg_converter import convert_dwg_to_dxf
from app.engine.dxf_parser import parse_dxf_file
from app.engine.foundation_recognizer import recognize_foundations
from app.engine.ifc_parser import parse_ifc_file
from app.engine.math_engine import (
    ALGORITHM_VERSION,
    CalculationMemoryRecord,
    calculate_beam_quantities,
    calculate_foundation_quantities,
    calculate_pillar_quantities,
    calculate_ramp_quantities,
    calculate_slab_quantities,
    calculate_steel_detailed,
    calculate_steel_estimated,
)
from app.engine.pdf_vector_parser import parse_pdf_vector_file
from app.engine.pillar_recognizer import recognize_pillars
from app.engine.rebar_schedule_extractor import extract_rebar_from_dxf
from app.engine.slab_recognizer import recognize_slabs_and_ramps
from app.models.governance import AuditFinding
from app.models.ingestion import ProcessingJob, ProjectFile
from app.models.project import Floor, ProjectRevision, StructuralProject
from app.models.structural import CalculationMemory, StructuralElement
from app.services.audit_log_service import record_operation_audit
from app.services.storage_service import StorageService


logger = configure_logging()


def _append_stage_log(job: ProcessingJob, stage: str, progress: int, message: str) -> None:
    logs = list(job.stage_logs or [])
    logs.append(
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "stage": stage,
            "progress_pct": progress,
            "message": message,
        }
    )
    job.stage_logs = logs
    job.current_stage = stage
    job.progress_pct = progress


def _update_job_progress(
    job_id: str,
    stage: str,
    progress: int,
    message: str,
    *,
    db_session: Session | None = None,
    set_running: bool = False,
) -> None:
    owns = db_session is None
    db = db_session or SessionLocal()
    try:
        job = db.get(ProcessingJob, job_id)
        if not job:
            return
        if set_running:
            job.status = "RUNNING"
            job.started_at = datetime.now(timezone.utc)
        _append_stage_log(job, stage, progress, message)
        db.commit()
    finally:
        if owns:
            db.close()


def execute_dxf_pipeline_job(
    job_id: str,
    *,
    unit_override: str | None = None,
    scale_override: float | None = None,
    db_session: Session | None = None,
) -> None:
    """Run full CAD -> Pillars + Slabs + Ramps + Beams -> Audit -> Math -> Atomic Persist."""
    owns = db_session is None
    db_read = db_session or SessionLocal()
    try:
        job = db_read.get(ProcessingJob, job_id)
        if not job:
            return
        project_file = db_read.get(ProjectFile, job.file_id)
        revision = db_read.get(ProjectRevision, job.revision_id)
        if not project_file or not revision:
            job.status = "FAILED"
            job.error_message = "Arquivo ou revisão não encontrados."
            db_read.commit()
            return

        project = db_read.get(StructuralProject, revision.project_id)
        floor = db_read.get(Floor, project_file.floor_id) if project_file.floor_id else None

        ctx = {
            "company_id": project_file.company_id,
            "revision_id": revision.id,
            "file_id": project_file.id,
            "floor_id": project_file.floor_id,
            "triggered_by": job.triggered_by,
            "original_filename": project_file.original_filename,
            "file_format": project_file.file_format,
            "storage_key": project_file.storage_key,
            "criteria": dict(revision.measurement_criteria_snapshot or {}),
            "effective_height": (
                project_file.default_height_m
                or (floor.ceiling_height_m if floor else None)
                or (project.default_floor_height_m if project else None)
            ),
            "level_start_m": floor.elevation_start_m if floor else None,
            "level_end_m": floor.elevation_end_m if floor else None,
        }
    finally:
        if owns:
            db_read.close()

    try:
        storage = StorageService()
        disk_path = storage.get_file_path(ctx["company_id"], ctx["storage_key"])
        parse_target_path: Path = disk_path
        dwg_meta: dict[str, Any] = {}

        # Optional Stage 0: Headless DWG -> DXF Conversion
        if ctx["file_format"] == "DWG":
            _update_job_progress(
                job_id,
                "DWG_CONVERSION",
                10,
                f"Convertendo '{ctx['original_filename']}' (.DWG → .DXF) via motor CAD compatível...",
                db_session=db_session,
                set_running=True,
            )
            conv = convert_dwg_to_dxf(disk_path)
            if not conv.success or not conv.dxf_bytes:
                owns_w = db_session is None
                db_w = db_session or SessionLocal()
                try:
                    j = db_w.get(ProcessingJob, job_id)
                    pf = db_w.get(ProjectFile, ctx["file_id"])
                    if pf:
                        pf.status = "UPLOADED"
                        pf.preflight_report = {
                            "format_detected": "DWG",
                            "dwg_converter_status": "UNAVAILABLE_OR_FAILED",
                            "message": conv.message,
                        }
                    if j:
                        j.status = "COMPLETED_WITH_WARNINGS"
                        j.finished_at = datetime.now(timezone.utc)
                        j.result_summary = {"message": conv.message}
                        _append_stage_log(j, "DWG_CONVERTER_REQUIRED", 100, conv.message)
                    db_w.commit()
                finally:
                    if owns_w:
                        db_w.close()
                return

            dxf_key, dxf_sha, _ = storage.save_bytes(
                company_id=ctx["company_id"],
                category="converted_dxf",
                scope_id=ctx["revision_id"],
                original_filename=f"{Path(ctx['original_filename']).stem}.dxf",
                content=conv.dxf_bytes,
            )
            parse_target_path = storage.get_file_path(ctx["company_id"], dxf_key)
            dwg_meta = {
                "converted_from_dwg": True,
                "dwg_converter": conv.converter_name,
                "converted_dxf_storage_key": dxf_key,
                "converted_dxf_sha256": dxf_sha,
                "conversion_message": conv.message,
            }
            _update_job_progress(
                job_id,
                "PREFLIGHT_AND_PARSE",
                25,
                f"{conv.message} Iniciando leitura geométrica DXF...",
                db_session=db_session,
            )
        elif ctx["file_format"] == "PDF":
            _update_job_progress(
                job_id,
                "PREFLIGHT_AND_PARSE",
                15,
                f"Extraindo vetores e textos do PDF técnico '{ctx['original_filename']}' via PyMuPDF...",
                db_session=db_session,
                set_running=True,
            )
        else:
            _update_job_progress(
                job_id,
                "PREFLIGHT_AND_PARSE",
                15,
                f"Iniciando leitura DXF de '{ctx['original_filename']}'.",
                db_session=db_session,
                set_running=True,
            )

        # Stage 1: Heavy CPU — DXF or Vector PDF Parse & Pre-Flight
        if ctx["file_format"] == "PDF":
            parse_result = parse_pdf_vector_file(
                parse_target_path,
                scale_override=scale_override,
                custom_layer_mapping=ctx["criteria"].get("cad_layer_mapping"),
            )
            if parse_result.preflight.get("is_raster_scan"):
                owns_r = db_session is None
                db_r = db_session or SessionLocal()
                try:
                    j_r = db_r.get(ProcessingJob, job_id)
                    pf_r = db_r.get(ProjectFile, ctx["file_id"])
                    msg = (
                        "PDF digitalizado (imagem raster) detectado com menos de 20 entidades vetoriais. "
                        "Nenhuma dimensão foi estimada automaticamente — aguarda calibração de escala/OCR."
                    )
                    if pf_r:
                        pf_r.status = "UPLOADED"
                        pf_r.preflight_report = {**parse_result.preflight, "message": msg}
                    if j_r:
                        j_r.status = "COMPLETED_WITH_WARNINGS"
                        j_r.finished_at = datetime.now(timezone.utc)
                        j_r.result_summary = {"is_raster_scan": True, "message": msg}
                        _append_stage_log(j_r, "PDF_RASTER_REQUIRES_OCR", 100, msg)
                    db_r.commit()
                finally:
                    if owns_r:
                        db_r.close()
                return
        else:
            parse_result = parse_dxf_file(
                parse_target_path,
                unit_override=unit_override,
                scale_override=scale_override,
                custom_layer_mapping=ctx["criteria"].get("cad_layer_mapping"),
            )
        if dwg_meta:
            parse_result.preflight["dwg_conversion"] = dwg_meta

        _update_job_progress(
            job_id,
            "RECOGNIZING_STRUCTURAL_ELEMENTS",
            45,
            (
                f"Pré-voo concluído ({parse_result.preflight.get('cad_profile')} / {parse_result.preflight.get('reader_mode')}): "
                f"unidade='{parse_result.unit_resolution.effective_unit}', "
                f"{len(parse_result.polygons)} polígonos, {len(parse_result.beam_segments)} segs viga."
            ),
            db_session=db_session,
        )

        # Stage 2: Heavy CPU — Recognize Pillars, Slabs & Ramps, Beams, Foundations & Rebar (NBR 7480)
        pillars = recognize_pillars(
            parse_result,
            default_height_m=ctx["effective_height"],
            level_start_m=ctx["level_start_m"],
            level_end_m=ctx["level_end_m"],
            criteria=ctx["criteria"],
        )
        slabs_ramps = recognize_slabs_and_ramps(
            parse_result,
            pillars,
            level_start_m=ctx["level_start_m"],
        )
        beams = recognize_beams(
            parse_result,
            pillars,
            slabs_ramps,
            level_start_m=ctx["level_start_m"],
        )
        foundations = recognize_foundations(
            parse_result,
            pillars,
            level_start_m=ctx["level_start_m"],
        )

        # Build element centroid anchors so inline rebar callouts attach to their owning element
        element_anchors: list[tuple[str, tuple[float, float]]] = []
        for p in pillars:
            if p.tag and p.geometry_json.get("centroid"):
                c = p.geometry_json["centroid"]
                element_anchors.append((p.tag, (c[0], c[1])))
        for b in beams:
            if b.tag and b.geometry_json.get("centroid"):
                c = b.geometry_json["centroid"]
                element_anchors.append((b.tag, (c[0], c[1])))
        for sr in slabs_ramps:
            if sr.tag and sr.geometry_json.get("centroid"):
                c = sr.geometry_json["centroid"]
                element_anchors.append((sr.tag, (c[0], c[1])))
        for fn in foundations:
            if fn.tag and fn.geometry_json.get("centroid"):
                c = fn.geometry_json["centroid"]
                element_anchors.append((fn.tag, (c[0], c[1])))

        rebar_result = extract_rebar_from_dxf(parse_result, element_anchors=element_anchors)
        rebar_by_tag = {
            rc.element_tag: rc
            for rc in rebar_result.element_callouts
            if rc.element_tag is not None
        }

        slabs_count = sum(1 for x in slabs_ramps if x.element_type == "SLAB")
        ramps_count = sum(1 for x in slabs_ramps if x.element_type == "RAMP")

        _update_job_progress(
            job_id,
            "TECHNICAL_AUDIT",
            75,
            (
                f"Reconhecimento concluído: {len(pillars)} pilares, {len(beams)} vigas, "
                f"{slabs_count} lajes, {ramps_count} rampas, {len(foundations)} fundações"
                f"{f', {rebar_result.total_schedule_weight_kg + rebar_result.total_callouts_weight_kg:.1f} kg aço detalhado' if rebar_result.has_detailed_steel else ''}. "
                f"Executando auditoria e motor matemático..."
            ),
            db_session=db_session,
        )

        # Stage 3: Unified Technical Audit & Deterministic Math Engine
        audit_result = run_technical_audit(
            parse_result=parse_result,
            pillars=pillars,
            beams=beams,
            slabs_ramps=slabs_ramps,
            foundations=foundations,
            rebar_result=rebar_result,
            criteria=ctx["criteria"],
        )

        # Prepare ORM records in memory before opening write transaction
        computed_elements: list[tuple[str, dict[str, Any], list[Any]]] = []
        total_concrete = 0.0
        total_formwork = 0.0
        total_steel = 0.0
        counts_by_type = {"PILLAR": 0, "BEAM": 0, "SLAB": 0, "RAMP": 0, "FOUNDATION": 0, "SPECIAL": 0}
        est_enabled = bool(ctx["criteria"].get("steel_estimation_enabled", False))
        rate_map = {
            "PILLAR": float(ctx["criteria"].get("steel_rate_pillar_kg_m3", 115.0)),
            "BEAM": float(ctx["criteria"].get("steel_rate_beam_kg_m3", 95.0)),
            "SLAB": float(ctx["criteria"].get("steel_rate_slab_kg_m3", 75.0)),
            "RAMP": float(ctx["criteria"].get("steel_rate_slab_kg_m3", 75.0)),
            "FOUNDATION": float(ctx["criteria"].get("steel_rate_foundation_kg_m3", 70.0)),
        }

        def _attach_steel(
            tag_val: str | None,
            etype: str,
            vol_m3: float | None,
            origin_str: str,
            el_status: str,
            memories_list: list[Any],
        ) -> tuple[float, str]:
            # Priority 1: Detailed rebar callout extracted from DXF (NBR 7480)
            if tag_val and tag_val in rebar_by_tag:
                rc = rebar_by_tag.pop(tag_val)
                kg, s_mem = calculate_steel_detailed(
                    items=rc.items,
                    source_origin=f"{origin_str} (REBAR_CALLOUT)",
                    criteria=ctx["criteria"],
                    validation_status=el_status,
                )
                memories_list.append(s_mem)
                return kg, "DETAILED"
            # Priority 2: Explicit user-enabled estimation rate (NEVER enabled by default)
            if est_enabled and vol_m3 and vol_m3 > 0 and etype in rate_map:
                kg, s_mem = calculate_steel_estimated(
                    concrete_volume_m3=vol_m3,
                    rate_kg_per_m3=rate_map[etype],
                    element_type=etype,
                    source_origin=f"{origin_str} (ESTIMATED_RATE)",
                    criteria=ctx["criteria"],
                    validation_status=el_status,
                )
                memories_list.append(s_mem)
                return kg, "ESTIMATED"
            return 0.0, "NONE"

        # 3a. Pillars
        for pillar in pillars:
            is_excluded = pillar.temp_id in audit_result.excluded_temp_ids
            el_status = audit_result.element_statuses.get(pillar.temp_id, "PENDING_VALIDATION")
            origin_str = f"{ctx['file_format']}:{ctx['original_filename']}#handle:{pillar.source_handle}@layer:{pillar.source_layer}"
            vol_m3, form_m2, memories = calculate_pillar_quantities(
                subtype=pillar.subtype,
                width_m=pillar.width_m,
                length_m=pillar.length_m,
                diameter_m=pillar.diameter_m,
                section_area_m2=pillar.section_area_m2,
                perimeter_m=pillar.perimeter_m,
                height_m=pillar.height_m,
                quantity=1,
                source_origin=origin_str,
                criteria=ctx["criteria"],
                validation_status=el_status,
            )
            s_kg, s_src = _attach_steel(pillar.tag, "PILLAR", vol_m3, origin_str, el_status, memories)
            computed_elements.append(
                (
                    pillar.temp_id,
                    dict(
                        element_type="PILLAR",
                        subtype=pillar.subtype,
                        tag=pillar.tag,
                        continuity=pillar.continuity,
                        width_m=pillar.width_m,
                        length_m=pillar.length_m,
                        height_m=pillar.height_m,
                        diameter_m=pillar.diameter_m,
                        thickness_m=None,
                        section_area_m2=pillar.section_area_m2,
                        perimeter_m=pillar.perimeter_m,
                        level_start_m=pillar.level_start_m,
                        level_end_m=pillar.level_end_m,
                        quantity=1,
                        is_excluded_from_totals=is_excluded,
                        concrete_volume_m3=vol_m3,
                        formwork_area_m2=form_m2,
                        steel_weight_kg=s_kg,
                        steel_source=s_src,
                        confidence_score=pillar.confidence_score,
                        validation_status=el_status,
                        source_layer=pillar.source_layer,
                        source_handle=pillar.source_handle,
                        geometry_json=pillar.geometry_json,
                        raw_metadata_json=pillar.raw_metadata,
                    ),
                    memories,
                )
            )
            if not is_excluded:
                counts_by_type["PILLAR"] += 1
                total_concrete += vol_m3 or 0.0
                total_formwork += form_m2 or 0.0
                total_steel += s_kg

        # 3b. Beams
        for beam in beams:
            el_status = audit_result.element_statuses.get(beam.temp_id, "PENDING_VALIDATION")
            origin_str = f"{ctx['file_format']}:{ctx['original_filename']}#handle:{beam.source_handle}@layer:{beam.source_layer}"
            vol_m3, form_m2, memories = calculate_beam_quantities(
                width_m=beam.width_m,
                height_m=beam.height_m,
                length_m=beam.length_m,
                subtype=beam.subtype,
                left_slab_thickness_m=beam.left_slab_thickness_m,
                right_slab_thickness_m=beam.right_slab_thickness_m,
                deduct_slab_in_concrete=False,  # Slabs are measured between inner beam faces -> zero double counting
                intersection_deduction_m3=beam.intersection_deduction_m3,
                quantity=1,
                source_origin=origin_str,
                criteria=ctx["criteria"],
                validation_status=el_status,
            )
            s_kg, s_src = _attach_steel(beam.tag, "BEAM", vol_m3, origin_str, el_status, memories)
            computed_elements.append(
                (
                    beam.temp_id,
                    dict(
                        element_type="BEAM",
                        subtype=beam.subtype,
                        tag=beam.tag,
                        continuity="INDEFINIDO",
                        width_m=beam.width_m,
                        length_m=beam.length_m,
                        height_m=beam.height_m,
                        diameter_m=None,
                        thickness_m=None,
                        section_area_m2=round(beam.width_m * beam.height_m, 4) if beam.height_m else None,
                        perimeter_m=round(2.0 * beam.length_m, 4),
                        level_start_m=beam.level_start_m,
                        level_end_m=None,
                        quantity=1,
                        is_excluded_from_totals=False,
                        concrete_volume_m3=vol_m3,
                        formwork_area_m2=form_m2,
                        steel_weight_kg=s_kg,
                        steel_source=s_src,
                        confidence_score=beam.confidence_score,
                        validation_status=el_status,
                        source_layer=beam.source_layer,
                        source_handle=beam.source_handle,
                        geometry_json=beam.geometry_json,
                        raw_metadata_json=beam.raw_metadata,
                    ),
                    memories,
                )
            )
            counts_by_type["BEAM"] += 1
            total_concrete += vol_m3 or 0.0
            total_formwork += form_m2 or 0.0
            total_steel += s_kg

        # 3c. Slabs & Ramps
        for sr in slabs_ramps:
            el_status = audit_result.element_statuses.get(sr.temp_id, "PENDING_VALIDATION")
            origin_str = f"{ctx['file_format']}:{ctx['original_filename']}#handle:{sr.source_handle}@layer:{sr.source_layer}"
            if sr.element_type == "RAMP":
                vol_m3, form_m2, memories = calculate_ramp_quantities(
                    projected_area_m2=sr.projected_area_m2,
                    thickness_m=sr.thickness_m,
                    slope_pct=sr.slope_pct,
                    perimeter_m=sr.perimeter_m,
                    openings_areas_m2=sr.openings_areas_m2,
                    quantity=1,
                    source_origin=origin_str,
                    criteria=ctx["criteria"],
                    validation_status=el_status,
                )
            else:
                vol_m3, form_m2, memories = calculate_slab_quantities(
                    gross_area_m2=sr.projected_area_m2,
                    thickness_m=sr.thickness_m,
                    subtype=sr.subtype,
                    perimeter_m=sr.perimeter_m,
                    openings_areas_m2=sr.openings_areas_m2,
                    quantity=1,
                    source_origin=origin_str,
                    criteria=ctx["criteria"],
                    validation_status=el_status,
                )
            s_kg, s_src = _attach_steel(sr.tag, sr.element_type, vol_m3, origin_str, el_status, memories)
            computed_elements.append(
                (
                    sr.temp_id,
                    dict(
                        element_type=sr.element_type,
                        subtype=sr.subtype,
                        tag=sr.tag,
                        continuity="INDEFINIDO",
                        width_m=None,
                        length_m=None,
                        height_m=None,
                        diameter_m=None,
                        thickness_m=sr.thickness_m,
                        section_area_m2=sr.inclined_area_m2 if sr.element_type == "RAMP" else sr.projected_area_m2,
                        perimeter_m=sr.perimeter_m,
                        level_start_m=sr.level_start_m,
                        level_end_m=None,
                        quantity=1,
                        is_excluded_from_totals=False,
                        concrete_volume_m3=vol_m3,
                        formwork_area_m2=form_m2,
                        steel_weight_kg=s_kg,
                        steel_source=s_src,
                        confidence_score=sr.confidence_score,
                        validation_status=el_status,
                        source_layer=sr.source_layer,
                        source_handle=sr.source_handle,
                        geometry_json=sr.geometry_json,
                        raw_metadata_json=sr.raw_metadata,
                    ),
                    memories,
                )
            )
            counts_by_type[sr.element_type] += 1
            total_concrete += vol_m3 or 0.0
            total_formwork += form_m2 or 0.0
            total_steel += s_kg

        # 3d. Foundations (Blocks, Footings, Truncated Footings, Piles)
        for fn in foundations:
            el_status = audit_result.element_statuses.get(fn.temp_id, "PENDING_VALIDATION")
            origin_str = f"{ctx['file_format']}:{ctx['original_filename']}#handle:{fn.source_handle}@layer:{fn.source_layer}"
            vol_m3: float | None = None
            form_m2: float | None = None
            memories: list[Any] = []
            if fn.height_m and fn.height_m > 0:
                if fn.subtype == "PILE" and fn.diameter_m and fn.diameter_m > 0:
                    vol_m3, form_m2, memories = calculate_foundation_quantities(
                        subtype="PILE",
                        diameter_m=fn.diameter_m,
                        height_m=fn.height_m,
                        quantity=1,
                        source_origin=origin_str,
                        criteria=ctx["criteria"],
                        validation_status=el_status,
                    )
                elif fn.width_m and fn.length_m:
                    vol_m3, form_m2, memories = calculate_foundation_quantities(
                        subtype=fn.subtype,
                        length_m=fn.length_m,
                        width_m=fn.width_m,
                        height_m=fn.height_m,
                        top_length_m=fn.top_length_m,
                        top_width_m=fn.top_width_m,
                        base_skirt_height_m=fn.base_skirt_height_m,
                        quantity=1,
                        source_origin=origin_str,
                        criteria=ctx["criteria"],
                        validation_status=el_status,
                    )
            s_kg, s_src = _attach_steel(fn.tag, "FOUNDATION", vol_m3, origin_str, el_status, memories)
            computed_elements.append(
                (
                    fn.temp_id,
                    dict(
                        element_type="FOUNDATION",
                        subtype=fn.subtype,
                        tag=fn.tag,
                        continuity="INDEFINIDO",
                        width_m=fn.width_m,
                        length_m=fn.length_m,
                        height_m=fn.height_m,
                        diameter_m=fn.diameter_m,
                        thickness_m=None,
                        section_area_m2=fn.section_area_m2,
                        perimeter_m=fn.perimeter_m,
                        level_start_m=fn.level_start_m,
                        level_end_m=None,
                        quantity=1,
                        is_excluded_from_totals=False,
                        concrete_volume_m3=vol_m3,
                        formwork_area_m2=form_m2,
                        steel_weight_kg=s_kg,
                        steel_source=s_src,
                        confidence_score=fn.confidence_score,
                        validation_status=el_status,
                        source_layer=fn.source_layer,
                        source_handle=fn.source_handle,
                        geometry_json=fn.geometry_json,
                        raw_metadata_json=fn.raw_metadata,
                    ),
                    memories,
                )
            )
            counts_by_type["FOUNDATION"] += 1
            total_concrete += vol_m3 or 0.0
            total_formwork += form_m2 or 0.0
            total_steel += s_kg

        # 3e. Standalone Detailed Rebar Schedule (Quadro / Resumo de Aço NBR 7480)
        if rebar_result.schedule_rows:
            sched_kg = rebar_result.total_schedule_weight_kg
            sched_origin = f"{ctx['file_format']}:{ctx['original_filename']}#QUADRO_ACO"
            row_summaries = [
                {
                    "steel_grade": r.steel_grade,
                    "diameter_mm": r.diameter_mm,
                    "total_length_m": r.total_length_m,
                    "computed_weight_kg": r.computed_weight_kg,
                    "printed_weight_kg": r.printed_weight_kg,
                }
                for r in rebar_result.schedule_rows
            ]
            sched_mem = CalculationMemoryRecord(
                metric_type="STEEL_WEIGHT",
                inputs={"steel_source": "DETAILED", "standard": "ABNT NBR 7480", "schedule_rows": row_summaries},
                formula_expression=(
                    f"P_aco_quadro = Σ (L_total_bitola × massa_linear_NBR7480) = "
                    f"{sched_kg:.3f} kg ({len(rebar_result.schedule_rows)} bitolas/linhas)"
                ),
                raw_result=sched_kg,
                final_result=sched_kg,
                unit="kg",
                source_origin=sched_origin,
                algorithm_version=ALGORITHM_VERSION,
                validation_status="PENDING_VALIDATION",
            )
            ax, ay = rebar_result.table_anchor_position_m or (0.0, 0.0)
            computed_elements.append(
                (
                    "steel_schedule_1",
                    dict(
                        element_type="SPECIAL",
                        subtype="STEEL_SCHEDULE",
                        tag="QUADRO-ACO",
                        continuity="INDEFINIDO",
                        width_m=None,
                        length_m=None,
                        height_m=None,
                        diameter_m=None,
                        thickness_m=None,
                        section_area_m2=None,
                        perimeter_m=None,
                        level_start_m=ctx["level_start_m"],
                        level_end_m=None,
                        quantity=len(rebar_result.schedule_rows),
                        is_excluded_from_totals=False,
                        concrete_volume_m3=0.0,
                        formwork_area_m2=0.0,
                        steel_weight_kg=sched_kg,
                        steel_source="DETAILED",
                        confidence_score=0.94,
                        validation_status="PENDING_VALIDATION",
                        source_layer=rebar_result.schedule_rows[0].source_layer,
                        source_handle="QUADRO_ACO",
                        geometry_json={
                            "kind": "polygon",
                            "points": [[ax - 0.5, ay - 0.5], [ax + 0.5, ay - 0.5], [ax + 0.5, ay + 0.5], [ax - 0.5, ay + 0.5]],
                            "centroid": [round(ax, 4), round(ay, 4)],
                            "bounds": [ax - 0.5, ay - 0.5, ax + 0.5, ay + 0.5],
                        },
                        raw_metadata_json={"schedule_rows": row_summaries},
                    ),
                    [sched_mem],
                )
            )
            counts_by_type["SPECIAL"] += 1
            total_steel += sched_kg

        # Also persist any unattached inline rebar callout groups (e.g. standalone detailing sheet)
        for un_idx, rc in enumerate([c for c in rebar_result.element_callouts if c.element_tag is None], start=1):
            rc_origin = f"{ctx['file_format']}:{ctx['original_filename']}#REBAR_DETAIL_{un_idx}"
            kg, s_mem = calculate_steel_detailed(
                items=rc.items,
                source_origin=rc_origin,
                criteria=ctx["criteria"],
                validation_status="PENDING_VALIDATION",
            )
            ax, ay = rc.position_m
            computed_elements.append(
                (
                    f"rebar_detail_{un_idx}",
                    dict(
                        element_type="SPECIAL",
                        subtype="REBAR_DETAIL",
                        tag=f"ARM-{un_idx:02d}",
                        continuity="INDEFINIDO",
                        width_m=None,
                        length_m=None,
                        height_m=None,
                        diameter_m=None,
                        thickness_m=None,
                        section_area_m2=None,
                        perimeter_m=None,
                        level_start_m=ctx["level_start_m"],
                        level_end_m=None,
                        quantity=len(rc.items),
                        is_excluded_from_totals=False,
                        concrete_volume_m3=0.0,
                        formwork_area_m2=0.0,
                        steel_weight_kg=kg,
                        steel_source="DETAILED",
                        confidence_score=0.90,
                        validation_status="PENDING_VALIDATION",
                        source_layer=rc.source_layer,
                        source_handle=f"REBAR_{un_idx}",
                        geometry_json={
                            "kind": "polygon",
                            "points": [[ax - 0.3, ay - 0.3], [ax + 0.3, ay - 0.3], [ax + 0.3, ay + 0.3], [ax - 0.3, ay + 0.3]],
                            "centroid": [round(ax, 4), round(ay, 4)],
                            "bounds": [ax - 0.3, ay - 0.3, ax + 0.3, ay + 0.3],
                        },
                        raw_metadata_json={"raw_texts": rc.raw_texts[:12]},
                    ),
                    [s_mem],
                )
            )
            counts_by_type["SPECIAL"] += 1
            total_steel += kg

        # Stage 4: Single fast atomic DB write transaction
        owns_write = db_session is None
        db_w = db_session or SessionLocal()
        try:
            job_w = db_w.get(ProcessingJob, job_id)
            pf_w = db_w.get(ProjectFile, ctx["file_id"])
            rev_w = db_w.get(ProjectRevision, ctx["revision_id"])
            if not job_w or not pf_w or not rev_w:
                return

            pf_w.detected_unit = parse_result.unit_resolution.detected_unit
            pf_w.effective_unit = parse_result.unit_resolution.effective_unit
            pf_w.detected_scale = parse_result.unit_resolution.scale_factor
            pf_w.preflight_report = parse_result.preflight
            pf_w.viewer_geometry_json = parse_result.viewer_geometry
            pf_w.metadata_json = {
                "dxf_version": parse_result.preflight["dxf_version"],
                "cad_convention": parse_result.preflight["cad_convention"],
                "layers": parse_result.layers,
                "entity_counts": parse_result.preflight["entity_counts"],
                "bounds_m": parse_result.preflight["bounds_m"],
                **dwg_meta,
            }

            db_w.query(AuditFinding).filter(
                AuditFinding.company_id == ctx["company_id"],
                AuditFinding.file_id == ctx["file_id"],
            ).delete(synchronize_session=False)
            old_els = (
                db_w.query(StructuralElement)
                .filter(
                    StructuralElement.company_id == ctx["company_id"],
                    StructuralElement.source_file_id == ctx["file_id"],
                )
                .all()
            )
            for old_el in old_els:
                db_w.delete(old_el)
            db_w.flush()

            # Bulk ORM persistence (pre-assigned UUIDs + single add_all -> eliminates 300+ flush roundtrips!)
            rec_source = "PDF_VECTOR_DETERMINISTIC" if ctx["file_format"] == "PDF" else "DXF_DETERMINISTIC"
            temp_to_db_id: dict[str, str] = {}
            new_elements: list[StructuralElement] = []
            new_memories: list[CalculationMemory] = []

            for temp_id, el_kwargs, memories in computed_elements:
                el_uuid = str(uuid.uuid4())
                temp_to_db_id[temp_id] = el_uuid
                new_elements.append(
                    StructuralElement(
                        id=el_uuid,
                        company_id=ctx["company_id"],
                        revision_id=ctx["revision_id"],
                        floor_id=ctx["floor_id"],
                        source_file_id=ctx["file_id"],
                        recognition_source=rec_source,
                        **el_kwargs,
                    )
                )
                for mem in memories:
                    new_memories.append(
                        CalculationMemory(
                            company_id=ctx["company_id"],
                            element_id=el_uuid,
                            metric_type=mem.metric_type,
                            inputs_json=mem.inputs,
                            formula_expression=mem.formula_expression,
                            raw_result=mem.raw_result,
                            final_result=mem.final_result,
                            unit=mem.unit,
                            source_origin=mem.source_origin,
                            algorithm_version=mem.algorithm_version,
                            validation_status=mem.validation_status,
                            is_manual_override=False,
                        )
                    )

            db_w.add_all(new_elements)
            db_w.flush()
            db_w.add_all(new_memories)

            critical_count = 0
            new_findings: list[AuditFinding] = []
            for finding in audit_result.findings:
                if finding.severity == "CRITICAL":
                    critical_count += 1
                new_findings.append(
                    AuditFinding(
                        company_id=ctx["company_id"],
                        revision_id=ctx["revision_id"],
                        element_id=temp_to_db_id.get(finding.element_temp_id) if finding.element_temp_id else None,
                        file_id=ctx["file_id"],
                        code=finding.code,
                        severity=finding.severity,
                        title=finding.title,
                        description=finding.description,
                        evidence_json=finding.evidence,
                        status="OPEN",
                    )
                )
            db_w.add_all(new_findings)
            if ctx["file_format"] == "PDF" and parse_result.preflight.get("pdf_scale_source") in (
                "DEFAULT_1_50_UNVERIFIED",
                "ABNT_DIMENSION_CALIBRATED",
            ):
                db_w.add(
                    AuditFinding(
                        company_id=ctx["company_id"],
                        revision_id=ctx["revision_id"],
                        element_id=None,
                        file_id=ctx["file_id"],
                        code="PDF_SCALE_VERIFY",
                        severity="WARNING",
                        title="Conferir escala inferida do PDF Vetorial",
                        description=(
                            f"PDF vetorial convertido usando escala 1:{int(parse_result.preflight.get('pdf_scale_denominator', 50))} "
                            f"(origem: {parse_result.preflight.get('pdf_scale_source')}). "
                            f"Caso a prancha tenha outra escala, informe o denominador em 'Fator de Escala' e reprocesse."
                        ),
                        evidence_json={
                            "scale_denominator": parse_result.preflight.get("pdf_scale_denominator"),
                            "scale_source": parse_result.preflight.get("pdf_scale_source"),
                        },
                        status="OPEN",
                    )
                )

            pf_w.status = "PROCESSED"
            rev_w.status = "PENDING_VALIDATION"

            active_total = sum(counts_by_type.values())
            summary: dict[str, Any] = {
                "cad_convention": parse_result.preflight["cad_convention"],
                "cad_profile": parse_result.preflight.get("cad_profile"),
                "reader_mode": parse_result.preflight.get("reader_mode"),
                "elements_active": active_total,
                "pillars_detected": len(pillars),
                "pillars_active": counts_by_type["PILLAR"],
                "beams_active": counts_by_type["BEAM"],
                "slabs_active": counts_by_type["SLAB"],
                "ramps_active": counts_by_type["RAMP"],
                "foundations_active": counts_by_type["FOUNDATION"],
                "special_active": counts_by_type["SPECIAL"],
                "pillars_excluded_duplicates": len(audit_result.excluded_temp_ids),
                "concrete_volume_m3": round(total_concrete, 4),
                "formwork_area_m2": round(total_formwork, 4),
                "steel_weight_kg": round(total_steel, 3),
                "audit_findings_total": len(audit_result.findings),
                "audit_findings_critical": critical_count,
                "effective_unit": parse_result.unit_resolution.effective_unit,
                "converted_from_dwg": bool(dwg_meta.get("converted_from_dwg")),
            }
            job_w.result_summary = summary
            job_w.status = "COMPLETED_WITH_WARNINGS" if audit_result.findings else "COMPLETED"
            job_w.finished_at = datetime.now(timezone.utc)
            _append_stage_log(
                job_w,
                "COMPLETED",
                100,
                (
                    f"Pipeline finalizado: {counts_by_type['PILLAR']} pilares, {counts_by_type['BEAM']} vigas, "
                    f"{counts_by_type['SLAB']} lajes, {counts_by_type['RAMP']} rampas, "
                    f"{counts_by_type['FOUNDATION']} fundações | "
                    f"{total_concrete:.3f} m³ concreto | {total_formwork:.2f} m² fôrma | {total_steel:.1f} kg aço."
                ),
            )

            record_operation_audit(
                db_w,
                action="CAD_PIPELINE_COMPLETED",
                resource_type="processing_job",
                resource_id=job_w.id,
                company_id=ctx["company_id"],
                actor_user_id=ctx["triggered_by"],
                details={"file_id": ctx["file_id"], "summary": summary},
            )
            db_w.commit()
        finally:
            if owns_write:
                db_w.close()

    except Exception as exc:
        logger.exception("CAD pipeline failed", extra={"job_id": job_id})
        owns_err = db_session is None
        db_e = db_session or SessionLocal()
        try:
            job_e = db_e.get(ProcessingJob, job_id)
            if job_e:
                job_e.status = "FAILED"
                job_e.error_message = str(exc)
                job_e.finished_at = datetime.now(timezone.utc)
                _append_stage_log(job_e, "FAILED", 100, f"Erro no processamento: {exc}")
                pf_e = db_e.get(ProjectFile, job_e.file_id)
                if pf_e:
                    pf_e.status = "REJECTED"
                db_e.commit()
        finally:
            if owns_err:
                db_e.close()


def execute_ifc_pipeline_job(
    job_id: str,
    *,
    db_session: Session | None = None,
) -> None:
    """Native BIM/IFC 3D Pipeline via IfcOpenShell -> Deterministic Math Engine -> Bulk DB Persist."""
    owns = db_session is None
    db_read = db_session or SessionLocal()
    try:
        job = db_read.get(ProcessingJob, job_id)
        if not job:
            return
        project_file = db_read.get(ProjectFile, job.file_id)
        revision = db_read.get(ProjectRevision, job.revision_id)
        if not project_file or not revision:
            job.status = "FAILED"
            job.error_message = "Arquivo ou revisão não encontrados."
            db_read.commit()
            return
        project = db_read.get(StructuralProject, revision.project_id)
        ctx = {
            "company_id": project_file.company_id,
            "project_id": revision.project_id,
            "revision_id": revision.id,
            "file_id": project_file.id,
            "floor_id": project_file.floor_id,
            "triggered_by": job.triggered_by,
            "original_filename": project_file.original_filename,
            "storage_key": project_file.storage_key,
            "criteria": dict(revision.measurement_criteria_snapshot or {}),
            "default_height": project_file.default_height_m or (project.default_floor_height_m if project else None),
        }
    finally:
        if owns:
            db_read.close()

    try:
        _update_job_progress(
            job_id,
            "IFC_BIM_PARSE",
            20,
            f"Lendo modelo BIM/IFC '{ctx['original_filename']}' via IfcOpenShell...",
            db_session=db_session,
            set_running=True,
        )
        storage = StorageService()
        disk_path = storage.get_file_path(ctx["company_id"], ctx["storage_key"])
        ifc_res = parse_ifc_file(disk_path)

        _update_job_progress(
            job_id,
            "IFC_MATH_AND_AUDIT",
            60,
            (
                f"Modelo {ifc_res.schema} lido: {len(ifc_res.storeys)} pavimentos e "
                f"{len(ifc_res.elements)} elementos estruturais BIM. Executando motor matemático..."
            ),
            db_session=db_session,
        )

        # Compute deterministic quantities & cross-check Qto NetVolume
        criteria = ctx["criteria"]
        steel_est_enabled = bool(criteria.get("steel_estimation_enabled", False))
        counts_by_type = {"PILLAR": 0, "BEAM": 0, "SLAB": 0, "RAMP": 0, "FOUNDATION": 0, "SPECIAL": 0}
        total_concrete = 0.0
        total_formwork = 0.0
        total_steel = 0.0

        computed_rows: list[tuple[str, str | None, dict[str, Any], list[CalculationMemoryRecord]]] = []
        audit_rows: list[dict[str, Any]] = []

        for el in ifc_res.elements:
            origin_str = f"{ctx['original_filename']} | {el.ifc_class} | GlobalId:{el.global_id}"
            vol: float | None = None
            form: float | None = None
            mems: list[CalculationMemoryRecord] = []

            if el.element_type == "PILLAR":
                h_eff = el.height_m or ctx["default_height"]
                vol, form, mems = calculate_pillar_quantities(
                    subtype=el.subtype,
                    width_m=el.width_m,
                    length_m=el.length_m,
                    diameter_m=el.diameter_m,
                    section_area_m2=el.section_area_m2,
                    perimeter_m=el.perimeter_m,
                    height_m=h_eff,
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
                vol, form, mems = calculate_ramp_quantities(
                    projected_area_m2=el.section_area_m2,
                    thickness_m=el.thickness_m,
                    slope_pct=el.slope_pct or 0.0,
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
            elif el.element_type == "SPECIAL":
                if el.subtype == "STRUCTURAL_WALL" and el.width_m and el.length_m and el.height_m:
                    vol = round(el.width_m * el.length_m * el.height_m, 4)
                    form = round(2.0 * el.length_m * el.height_m, 4)
                    mems = [
                        CalculationMemoryRecord(
                            metric_type="CONCRETE_VOLUME",
                            inputs={"width_m": el.width_m, "length_m": el.length_m, "height_m": el.height_m},
                            formula_expression="V = espessura × comprimento × altura",
                            raw_result=el.width_m * el.length_m * el.height_m,
                            final_result=vol,
                            unit="m3",
                            source_origin=origin_str,
                            algorithm_version=ALGORITHM_VERSION,
                            validation_status="PENDING_VALIDATION",
                        ),
                        CalculationMemoryRecord(
                            metric_type="FORMWORK_AREA",
                            inputs={"length_m": el.length_m, "height_m": el.height_m},
                            formula_expression="F = 2 × comprimento × altura",
                            raw_result=2.0 * el.length_m * el.height_m,
                            final_result=form,
                            unit="m2",
                            source_origin=origin_str,
                            algorithm_version=ALGORITHM_VERSION,
                            validation_status="PENDING_VALIDATION",
                        ),
                    ]
                elif el.qto_net_volume_m3 is not None and el.qto_net_volume_m3 > 0:
                    vol = round(el.qto_net_volume_m3, 4)
                    form = 0.0
                    mems = [
                        CalculationMemoryRecord(
                            metric_type="CONCRETE_VOLUME",
                            inputs={"ifc_qto_net_volume_m3": el.qto_net_volume_m3},
                            formula_expression="V = Qto_NetVolume (BIM IFC 3D BRep)",
                            raw_result=el.qto_net_volume_m3,
                            final_result=vol,
                            unit="m3",
                            source_origin=origin_str,
                            algorithm_version=ALGORITHM_VERSION,
                            validation_status="PENDING_VALIDATION",
                        )
                    ]

            # Cross-check computed concrete volume vs IFC Qto_NetVolume when both exist
            if vol is not None and el.qto_net_volume_m3 is not None and el.qto_net_volume_m3 > 0.01:
                diff_pct = abs(vol - el.qto_net_volume_m3) / el.qto_net_volume_m3 * 100.0
                if diff_pct > 5.0:
                    audit_rows.append(
                        {
                            "temp_id": el.temp_id,
                            "code": "IFC_QUANTITY_DISCREPANCY",
                            "severity": "WARNING",
                            "title": f"Divergência de volume BIM vs Motor em {el.tag}",
                            "description": (
                                f"Motor matemático calculou {vol:.4f} m³, mas a propriedade Qto NetVolume do IFC "
                                f"declara {el.qto_net_volume_m3:.4f} m³ (diferença de {diff_pct:.1f}%)."
                            ),
                            "evidence": {
                                "computed_m3": vol,
                                "ifc_qto_net_volume_m3": el.qto_net_volume_m3,
                                "diff_pct": round(diff_pct, 2),
                                "global_id": el.global_id,
                            },
                        }
                    )

            steel_kg: float | None = None
            steel_src = "NONE"
            if steel_est_enabled and vol is not None and vol > 0 and el.element_type in ("PILLAR", "BEAM", "SLAB", "FOUNDATION"):
                rate_map = {
                    "PILLAR": float(criteria.get("steel_rate_pillar_kg_m3", 115.0)),
                    "BEAM": float(criteria.get("steel_rate_beam_kg_m3", 95.0)),
                    "SLAB": float(criteria.get("steel_rate_slab_kg_m3", 75.0)),
                    "FOUNDATION": float(criteria.get("steel_rate_foundation_kg_m3", 70.0)),
                }
                steel_kg, s_mem = calculate_steel_estimated(
                    concrete_volume_m3=vol,
                    rate_kg_per_m3=rate_map[el.element_type],
                    element_type=el.element_type,
                    criteria=criteria,
                    source_origin=origin_str,
                )
                steel_src = "ESTIMATED"
                mems.append(s_mem)

            val_status = "PENDING_VALIDATION" if vol is not None else "CRITICAL_BLOCKED"
            if vol is None:
                audit_rows.append(
                    {
                        "temp_id": el.temp_id,
                        "code": "MISSING_BIM_DIMENSIONS",
                        "severity": "CRITICAL",
                        "title": f"Dimensões incompletas no IFC para {el.tag}",
                        "description": f"Elemento {el.ifc_class} (GlobalId {el.global_id}) não forneceu dimensões suficientes para cálculo determinístico.",
                        "evidence": {"ifc_class": el.ifc_class, "global_id": el.global_id},
                    }
                )
            else:
                total_concrete += vol
            if form is not None:
                total_formwork += form
            if steel_kg is not None:
                total_steel += steel_kg
            counts_by_type[el.element_type] = counts_by_type.get(el.element_type, 0) + 1

            computed_rows.append(
                (
                    el.temp_id,
                    el.storey_name,
                    {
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
                        "level_start_m": el.storey_elevation_m,
                        "quantity": 1,
                        "is_excluded_from_totals": False,
                        "concrete_volume_m3": vol,
                        "formwork_area_m2": form,
                        "steel_weight_kg": steel_kg,
                        "steel_source": steel_src,
                        "confidence_score": el.confidence_score,
                        "validation_status": val_status,
                        "source_layer": el.source_layer,
                        "source_handle": el.global_id,
                        "geometry_json": el.geometry_json,
                        "raw_metadata_json": el.raw_metadata,
                    },
                    mems,
                )
            )

        # Atomic DB write transaction (including auto-syncing IfcBuildingStorey -> Floor records!)
        owns_w = db_session is None
        db_w = db_session or SessionLocal()
        try:
            job_w = db_w.get(ProcessingJob, job_id)
            pf_w = db_w.get(ProjectFile, ctx["file_id"])
            rev_w = db_w.get(ProjectRevision, ctx["revision_id"])
            if not job_w or not pf_w or not rev_w:
                return

            # Auto-sync IFC storeys to project Floors
            existing_floors = (
                db_w.query(Floor)
                .filter(Floor.project_id == ctx["project_id"], Floor.company_id == ctx["company_id"])
                .all()
            )
            floor_id_by_name = {fl.name.strip().upper(): fl.id for fl in existing_floors}
            for s_idx, st in enumerate(ifc_res.storeys):
                key_u = st.name.strip().upper()
                if key_u not in floor_id_by_name:
                    next_elev = ifc_res.storeys[s_idx + 1].elevation_m if s_idx + 1 < len(ifc_res.storeys) else None
                    calc_h = round(next_elev - st.elevation_m, 4) if (next_elev is not None and 1.5 <= (next_elev - st.elevation_m) <= 15.0) else ctx["default_height"]
                    new_fl = Floor(
                        company_id=ctx["company_id"],
                        project_id=ctx["project_id"],
                        name=st.name,
                        sequence_order=st.sequence_order,
                        elevation_start_m=st.elevation_m,
                        elevation_end_m=next_elev,
                        ceiling_height_m=calc_h,
                    )
                    db_w.add(new_fl)
                    db_w.flush()
                    floor_id_by_name[key_u] = new_fl.id

            pf_w.detected_unit = ifc_res.preflight["detected_unit"]
            pf_w.effective_unit = "m"
            pf_w.detected_scale = 1.0
            pf_w.preflight_report = ifc_res.preflight
            pf_w.viewer_geometry_json = ifc_res.viewer_geometry
            pf_w.metadata_json = {
                "bim_schema": ifc_res.schema,
                "storeys_count": len(ifc_res.storeys),
                "entity_counts": ifc_res.preflight["entity_counts"],
                "bounds_m": ifc_res.preflight["bounds_m"],
            }

            # Clean previous runs for same file
            db_w.query(AuditFinding).filter(
                AuditFinding.company_id == ctx["company_id"],
                AuditFinding.file_id == ctx["file_id"],
            ).delete(synchronize_session=False)
            for old_el in (
                db_w.query(StructuralElement)
                .filter(StructuralElement.company_id == ctx["company_id"], StructuralElement.source_file_id == ctx["file_id"])
                .all()
            ):
                db_w.delete(old_el)
            db_w.flush()

            temp_to_db_id: dict[str, str] = {}
            new_els: list[StructuralElement] = []
            new_mems: list[CalculationMemory] = []
            for temp_id, storey_name, el_kwargs, mems in computed_rows:
                el_uuid = str(uuid.uuid4())
                temp_to_db_id[temp_id] = el_uuid
                resolved_fid = (
                    floor_id_by_name.get(storey_name.strip().upper())
                    if storey_name
                    else ctx["floor_id"]
                )
                new_els.append(
                    StructuralElement(
                        id=el_uuid,
                        company_id=ctx["company_id"],
                        revision_id=ctx["revision_id"],
                        floor_id=resolved_fid,
                        source_file_id=ctx["file_id"],
                        recognition_source="IFC_BIM_DETERMINISTIC",
                        **el_kwargs,
                    )
                )
                for m in mems:
                    new_mems.append(
                        CalculationMemory(
                            company_id=ctx["company_id"],
                            element_id=el_uuid,
                            metric_type=m.metric_type,
                            inputs_json=m.inputs,
                            formula_expression=m.formula_expression,
                            raw_result=m.raw_result,
                            final_result=m.final_result,
                            unit=m.unit,
                            source_origin=m.source_origin,
                            algorithm_version=m.algorithm_version,
                            validation_status=m.validation_status,
                            is_manual_override=False,
                        )
                    )

            db_w.add_all(new_els)
            db_w.flush()
            db_w.add_all(new_mems)

            crit_n = 0
            new_auds: list[AuditFinding] = []
            for ar in audit_rows:
                if ar["severity"] == "CRITICAL":
                    crit_n += 1
                new_auds.append(
                    AuditFinding(
                        company_id=ctx["company_id"],
                        revision_id=ctx["revision_id"],
                        element_id=temp_to_db_id.get(ar["temp_id"]),
                        file_id=ctx["file_id"],
                        code=ar["code"],
                        severity=ar["severity"],
                        title=ar["title"],
                        description=ar["description"],
                        evidence_json=ar["evidence"],
                        status="OPEN",
                    )
                )
            db_w.add_all(new_auds)

            pf_w.status = "PROCESSED"
            rev_w.status = "PENDING_VALIDATION"
            summary = {
                "bim_schema": ifc_res.schema,
                "cad_profile": ifc_res.preflight["cad_profile"],
                "reader_mode": "IFCOPENSHELL_BIM_3D",
                "storeys_synced": len(ifc_res.storeys),
                "elements_active": len(new_els),
                "pillars_active": counts_by_type["PILLAR"],
                "beams_active": counts_by_type["BEAM"],
                "slabs_active": counts_by_type["SLAB"],
                "ramps_active": counts_by_type["RAMP"],
                "foundations_active": counts_by_type["FOUNDATION"],
                "special_active": counts_by_type["SPECIAL"],
                "concrete_volume_m3": round(total_concrete, 4),
                "formwork_area_m2": round(total_formwork, 4),
                "steel_weight_kg": round(total_steel, 3),
                "audit_findings_total": len(new_auds),
                "audit_findings_critical": crit_n,
                "effective_unit": "m",
            }
            job_w.result_summary = summary
            job_w.status = "COMPLETED_WITH_WARNINGS" if new_auds else "COMPLETED"
            job_w.finished_at = datetime.now(timezone.utc)
            _append_stage_log(
                job_w,
                "COMPLETED",
                100,
                (
                    f"BIM/IFC ({ifc_res.schema}) finalizado: {len(ifc_res.storeys)} pavimentos, "
                    f"{counts_by_type['PILLAR']} pilares, {counts_by_type['BEAM']} vigas, "
                    f"{counts_by_type['SLAB']} lajes, {counts_by_type['FOUNDATION']} fundações | "
                    f"{total_concrete:.3f} m³ concreto | {total_formwork:.2f} m² fôrma."
                ),
            )
            record_operation_audit(
                db_w,
                action="IFC_BIM_PIPELINE_COMPLETED",
                resource_type="processing_job",
                resource_id=job_w.id,
                company_id=ctx["company_id"],
                actor_user_id=ctx["triggered_by"],
                details={"file_id": ctx["file_id"], "summary": summary},
            )
            db_w.commit()
        finally:
            if owns_w:
                db_w.close()

    except Exception as exc:
        logger.exception("IFC BIM pipeline failed", extra={"job_id": job_id})
        owns_e = db_session is None
        db_e = db_session or SessionLocal()
        try:
            job_e = db_e.get(ProcessingJob, job_id)
            if job_e:
                job_e.status = "FAILED"
                job_e.error_message = str(exc)
                job_e.finished_at = datetime.now(timezone.utc)
                _append_stage_log(job_e, "FAILED", 100, f"Erro no processamento IFC: {exc}")
                pf_e = db_e.get(ProjectFile, job_e.file_id)
                if pf_e:
                    pf_e.status = "REJECTED"
                db_e.commit()
        finally:
            if owns_e:
                db_e.close()
