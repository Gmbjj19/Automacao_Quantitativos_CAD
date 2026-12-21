"""Automated QA tests for Sprint E4: 3D Vertical Continuity, Revision Diff, BIM/IFC & Vector PDF.

Validates:
1. VerticalContinuityEngine: floor Z sorting, automatic ΔZ computation + mismatch flag,
   shaft tracking across floors, and cross-floor continuity alerts (MORRE continuation,
   abrupt vanishing, unexpected SEGUE start, horizontal eccentricity shift).
2. RevisionDiffEngine + Enterprise Diff Excel export (`R00 vs R01`).
3. Native BIM/IFC4 Parser (`IfcOpenShell`) + E2E API upload syncing `IfcBuildingStorey`
   floors, exact deterministic volumes, viewer geometry, and 3D vertical continuity.
4. Native Vector PDF Parser (`PyMuPDF`) -> `DxfParseResult` convergence with exact 1:50
   scale extraction + raster-scan guard (zero fabricated quantities).
"""

from __future__ import annotations

import io
from pathlib import Path
import struct
import zlib

from fastapi.testclient import TestClient
import ifcopenshell
import ifcopenshell.api
import openpyxl
import pymupdf
import pytest

from app.engine.ifc_parser import parse_ifc_file
from app.engine.pdf_vector_parser import PT_TO_PAPER_M, parse_pdf_vector_file
from app.engine.pillar_recognizer import recognize_pillars
from app.engine.revision_diff import compare_revisions
from app.engine.vertical_continuity import analyze_vertical_continuity
from app.exporters.excel_exporter import generate_revision_diff_excel


def _build_sample_ifc4(path: Path) -> Path:
    """Create a real valid IFC4 structural model with 2 storeys, columns, beam, slab & footing."""
    ifc = ifcopenshell.api.run("project.create_file", version="IFC4")
    proj = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcProject", name="Edificio Teste BIM")
    ifcopenshell.api.run("unit.assign_unit", ifc, length={"is_metric": True, "raw": "METRE"})
    ctx = ifcopenshell.api.run("context.add_context", ifc, context_type="Model")
    body = ifcopenshell.api.run(
        "context.add_context", ifc, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx
    )

    site = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcSite", name="Terreno")
    bldg = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcBuilding", name="Torre A")
    st1 = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcBuildingStorey", name="Terreo")
    st1.Elevation = 0.0
    st2 = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcBuildingStorey", name="1o Pavimento")
    st2.Elevation = 3.0

    ifcopenshell.api.run("aggregate.assign_object", ifc, relating_object=proj, products=[site])
    ifcopenshell.api.run("aggregate.assign_object", ifc, relating_object=site, products=[bldg])
    ifcopenshell.api.run("aggregate.assign_object", ifc, relating_object=bldg, products=[st1, st2])

    def _add_rect_extrusion(el, x_dim: float, y_dim: float, depth: float, ox: float, oy: float, oz: float, horiz_x: bool = False):
        prof = ifc.create_entity("IfcRectangleProfileDef", ProfileType="AREA", XDim=x_dim, YDim=y_dim)
        if horiz_x:
            # Extrude along +X for horizontal beam: local Z = (1,0,0), local X = (0,1,0)
            axis = ifc.create_entity(
                "IfcAxis2Placement3D",
                Location=ifc.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
                Axis=ifc.create_entity("IfcDirection", DirectionRatios=(1.0, 0.0, 0.0)),
                RefDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 1.0, 0.0)),
            )
        else:
            axis = ifc.create_entity(
                "IfcAxis2Placement3D",
                Location=ifc.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
            )
        solid = ifc.create_entity(
            "IfcExtrudedAreaSolid",
            SweptArea=prof,
            Position=axis,
            ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
            Depth=depth,
        )
        rep = ifc.create_entity(
            "IfcShapeRepresentation",
            ContextOfItems=body,
            RepresentationIdentifier="Body",
            RepresentationType="SweptSolid",
            Items=[solid],
        )
        el.Representation = ifc.create_entity("IfcProductDefinitionShape", Representations=[rep])
        el.ObjectPlacement = ifc.create_entity(
            "IfcLocalPlacement",
            RelativePlacement=ifc.create_entity(
                "IfcAxis2Placement3D",
                Location=ifc.create_entity("IfcCartesianPoint", Coordinates=(ox, oy, oz)),
            ),
        )

    # Pillar P01 on Storey 1 (0.30 x 0.50 x 3.00m -> V=0.45 m³) and Storey 2 (0.30 x 0.40 x 3.00m -> V=0.36 m³)
    p1_st1 = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcColumn", name="P01")
    p1_st1.Tag = "P01"
    _add_rect_extrusion(p1_st1, 0.30, 0.50, 3.0, 1.0, 1.0, 0.0)
    ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=st1, products=[p1_st1])

    p1_st2 = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcColumn", name="P01")
    p1_st2.Tag = "P01"
    _add_rect_extrusion(p1_st2, 0.30, 0.40, 3.0, 1.0, 1.0, 3.0)
    ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=st2, products=[p1_st2])

    # Beam V01 on Storey 1 (width=0.20, height=0.50, length=5.00m -> V=0.50 m³)
    v1 = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcBeam", name="V01")
    v1.Tag = "V01"
    _add_rect_extrusion(v1, 0.20, 0.50, 5.0, 1.0, 1.0, 2.75, horiz_x=True)
    ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=st1, products=[v1])

    # Slab L01 on Storey 1 (5.0 x 4.0 x 0.15m -> V=3.00 m³)
    l1 = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcSlab", name="L01")
    l1.Tag = "L01"
    _add_rect_extrusion(l1, 5.0, 4.0, 0.15, 3.5, 3.0, 2.85)
    ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=st1, products=[l1])

    # Footing S01 on Storey 1 (1.50 x 1.50 x 0.60m -> V=1.35 m³)
    s1 = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcFooting", name="S01")
    s1.Tag = "S01"
    _add_rect_extrusion(s1, 1.50, 1.50, 0.60, 1.0, 1.0, -0.60)
    ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=st1, products=[s1])

    ifc.write(str(path))
    return path


def _make_minimal_png_bytes() -> bytes:
    """Create a valid 4x4 single-color PNG without external dependencies."""
    raw = b"".join(b"\x00" + b"\x80\x80\x80" * 4 for _ in range(4))
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        c = ctype + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")


def test_vertical_continuity_3d_delta_z_and_cross_floor_audit():
    """Validates automatic ΔZ, floor ordering, shaft tracking and all cross-floor continuity alerts."""
    floors = [
        {"id": "f1", "name": "1SSO", "sequence_order": 1, "elevation_start_m": 0.0, "ceiling_height_m": 3.0},
        {"id": "f2", "name": "TERR", "sequence_order": 2, "elevation_start_m": 3.2, "ceiling_height_m": 3.0},
        {"id": "f3", "name": "1AND", "sequence_order": 3, "elevation_start_m": 6.2, "ceiling_height_m": 3.0},
    ]

    def _pil(eid: str, fid: str, fname: str, tag: str, cont: str, w: float, l: float, h: float, cx: float, cy: float):
        return {
            "id": eid,
            "floor_id": fid,
            "floor_name": fname,
            "element_type": "PILLAR",
            "subtype": "RECTANGULAR",
            "tag": tag,
            "continuity": cont,
            "width_m": w,
            "length_m": l,
            "height_m": h,
            "section_area_m2": round(w * l, 4),
            "concrete_volume_m3": round(w * l * h, 4),
            "formwork_area_m2": round(2 * (w + l) * h, 4),
            "is_excluded_from_totals": False,
            "geometry": {"centroid": [cx, cy]},
        }

    elements = [
        # P01: clean continuous shaft with expected section reduction (30x60 -> 30x60 -> 25x50)
        _pil("p1_1", "f1", "1SSO", "P01", "NASCE", 0.30, 0.60, 3.0, 0.0, 0.0),
        _pil("p1_2", "f2", "TERR", "P01", "SEGUE", 0.30, 0.60, 3.0, 0.0, 0.0),
        _pil("p1_3", "f3", "1AND", "P01", "SEGUE", 0.25, 0.50, 3.0, 0.0, 0.0),
        # P02: marked MORRE in 1SSO yet continues in TERR -> CRITICAL
        _pil("p2_1", "f1", "1SSO", "P02", "MORRE", 0.30, 0.50, 3.0, 5.0, 0.0),
        _pil("p2_2", "f2", "TERR", "P02", "SEGUE", 0.30, 0.50, 3.0, 5.0, 0.0),
        # P03: vanishes after 1SSO while marked SEGUE (no MORRE) -> WARNING
        _pil("p3_1", "f1", "1SSO", "P03", "SEGUE", 0.25, 0.50, 3.0, 10.0, 0.0),
        # P04: starts at TERR marked SEGUE with no support in 1SSO -> WARNING
        _pil("p4_2", "f2", "TERR", "P04", "SEGUE", 0.25, 0.50, 3.0, 15.0, 0.0),
        _pil("p4_3", "f3", "1AND", "P04", "SEGUE", 0.25, 0.50, 3.0, 15.0, 0.0),
        # P05: horizontal shift of 0.80m between 1SSO and TERR -> WARNING
        _pil("p5_1", "f1", "1SSO", "P05", "NASCE", 0.30, 0.50, 3.0, 20.0, 0.0),
        _pil("p5_2", "f2", "TERR", "P05", "MORRE", 0.30, 0.50, 3.0, 20.8, 0.0),
    ]

    res = analyze_vertical_continuity(floors, elements)
    assert res["summary"]["floors_analyzed"] == 3
    assert res["summary"]["multi_floor_ready"] is True
    assert res["floors_ordered"][0]["computed_delta_z_m"] == pytest.approx(3.2, abs=0.01)
    assert res["floors_ordered"][1]["computed_delta_z_m"] == pytest.approx(3.0, abs=0.01)

    codes = {f["code"] for f in res["findings"]}
    assert "DELTA_Z_MISMATCH" in codes
    assert "VERTICAL_CONTINUES_AFTER_MORRE" in codes
    assert "VERTICAL_DISCONTINUITY_MISSING_MORRE" in codes
    assert "VERTICAL_UNEXPECTED_START" in codes
    assert "PILLAR_ECCENTRICITY_SHIFT" in codes

    # P01 shaft must have ZERO issues
    p01_shaft = next(s for s in res["vertical_columns"] if s["canonical_tag"] == "P01")
    assert len(p01_shaft["levels"]) == 3
    assert p01_shaft["issues"] == []


def test_revision_diff_r00_vs_r01_and_excel_export():
    """Verifies exact ADDED/REMOVED/MODIFIED/UNCHANGED deltas and 3-sheet Diff Excel workbook."""
    base_els = [
        {"id": "b1", "floor_name": "Tipo", "element_type": "PILLAR", "subtype": "RECTANGULAR", "tag": "P01", "continuity": "SEGUE", "width_m": 0.30, "length_m": 0.50, "height_m": 3.0, "concrete_volume_m3": 0.45, "formwork_area_m2": 4.80, "steel_weight_kg": 0.0, "is_excluded_from_totals": False, "geometry": {"centroid": [0, 0]}},
        {"id": "b2", "floor_name": "Tipo", "element_type": "PILLAR", "subtype": "RECTANGULAR", "tag": "P02", "continuity": "SEGUE", "width_m": 0.30, "length_m": 0.50, "height_m": 3.0, "concrete_volume_m3": 0.45, "formwork_area_m2": 4.80, "steel_weight_kg": 0.0, "is_excluded_from_totals": False, "geometry": {"centroid": [5, 0]}},
        {"id": "b3", "floor_name": "Tipo", "element_type": "BEAM", "subtype": "CONVENTIONAL", "tag": "V01", "continuity": "INDEFINIDO", "width_m": 0.20, "length_m": 5.0, "height_m": 0.50, "concrete_volume_m3": 0.50, "formwork_area_m2": 6.00, "steel_weight_kg": 0.0, "is_excluded_from_totals": False, "geometry": {"centroid": [2.5, 0]}},
    ]
    target_els = [
        # P01 unchanged
        {"id": "t1", "floor_name": "Tipo", "element_type": "PILLAR", "subtype": "RECTANGULAR", "tag": "P01", "continuity": "SEGUE", "width_m": 0.30, "length_m": 0.50, "height_m": 3.0, "concrete_volume_m3": 0.45, "formwork_area_m2": 4.80, "steel_weight_kg": 0.0, "is_excluded_from_totals": False, "geometry": {"centroid": [0, 0]}},
        # P02 modified (30x50 -> 30x60, +0.09 m³, +0.60 m²)
        {"id": "t2", "floor_name": "Tipo", "element_type": "PILLAR", "subtype": "RECTANGULAR", "tag": "P02", "continuity": "SEGUE", "width_m": 0.30, "length_m": 0.60, "height_m": 3.0, "concrete_volume_m3": 0.54, "formwork_area_m2": 5.40, "steel_weight_kg": 0.0, "is_excluded_from_totals": False, "geometry": {"centroid": [5, 0]}},
        # V01 removed; L02 added (+2.40 m³, +20.0 m²)
        {"id": "t4", "floor_name": "Tipo", "element_type": "SLAB", "subtype": "MACICA", "tag": "L02", "continuity": "INDEFINIDO", "section_area_m2": 20.0, "thickness_m": 0.12, "concrete_volume_m3": 2.40, "formwork_area_m2": 20.0, "steel_weight_kg": 0.0, "is_excluded_from_totals": False, "geometry": {"centroid": [2.5, 2.5]}},
    ]

    diff = compare_revisions(
        {"id": "r0", "revision_code": "R00", "status": "VALIDATED"},
        {"id": "r1", "revision_code": "R01", "status": "PENDING_VALIDATION"},
        base_els,
        target_els,
    )
    s = diff["summary"]
    assert s["unchanged_count"] == 1
    assert s["modified_count"] == 1
    assert s["removed_count"] == 1
    assert s["added_count"] == 1
    assert s["delta_concrete_m3"] == pytest.approx(0.09 - 0.50 + 2.40, abs=0.001)
    assert s["delta_formwork_m2"] == pytest.approx(0.60 - 6.00 + 20.0, abs=0.01)

    xlsx_bytes = generate_revision_diff_excel(
        company_name="Engenharia QA",
        work_name="Obra Teste",
        project_name="Torre A",
        diff_data=diff,
    )
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert wb.sheetnames == ["Resumo Comparativo", "Deltas por Tipo e Pavimento", "Detalhamento Diff"]


def test_native_ifc_bim_parser_and_e2e_pipeline(tmp_path: Path, isolated_env):
    """Parses real IFC4 model and tests full E2E API upload -> Storey sync -> Continuity 3D."""
    client, _, _ = isolated_env
    ifc_path = _build_sample_ifc4(tmp_path / "torre_a.ifc")
    parsed = parse_ifc_file(ifc_path)
    assert parsed.schema == "IFC4"
    assert len(parsed.storeys) == 2
    assert len(parsed.elements) == 5

    # Full E2E through isolated FastAPI TestClient
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "bim_e4@sqi.dev",
            "full_name": "Engenheiro BIM",
            "password": "StrongPassword123!",
            "company_name": "BIM Corp QA",
        },
    )
    assert reg.status_code == 201
    tok = reg.json()["access_token"]
    cid = reg.json()["user"]["active_company_id"]
    hdr = {"Authorization": f"Bearer {tok}", "X-Company-Id": cid}

    work = client.post("/api/v1/works", headers=hdr, json={"code": "OB-BIM", "name": "Obra BIM"}).json()
    proj = client.post(
        "/api/v1/projects",
        headers=hdr,
        json={"work_id": work["id"], "code": "EST-BIM", "name": "Torre BIM", "default_floor_height_m": 3.0},
    ).json()
    rev_id = proj["revisions"][0]["id"]

    with ifc_path.open("rb") as fh:
        up = client.post(
            f"/api/v1/revisions/{rev_id}/files",
            headers=hdr,
            files={"file": ("torre_a.ifc", fh, "application/octet-stream")},
            data={"run_sync": "true"},
        )
    assert up.status_code == 202
    job = up.json()["job"]
    assert job["status"] in ("COMPLETED", "COMPLETED_WITH_WARNINGS")
    assert job["result_summary"]["storeys_synced"] == 2
    assert job["result_summary"]["elements_active"] == 5
    # Expected total concrete: P01(0.45) + P01_st2(0.36) + V01(0.50) + L01(3.00) + S01(1.35) = 5.66 m³
    assert job["result_summary"]["concrete_volume_m3"] == pytest.approx(5.66, abs=0.05)

    # Verify 3D Vertical Continuity endpoint automatically aligns the 2 storeys & ΔZ = 3.00m
    vc = client.get(f"/api/v1/revisions/{rev_id}/vertical-continuity", headers=hdr)
    assert vc.status_code == 200
    vc_json = vc.json()
    assert vc_json["summary"]["floors_analyzed"] == 2
    assert vc_json["floors_ordered"][0]["computed_delta_z_m"] == pytest.approx(3.0, abs=0.01)
    assert len(vc_json["vertical_columns"]) == 1
    assert vc_json["vertical_columns"][0]["canonical_tag"] == "P01"
    assert len(vc_json["vertical_columns"][0]["levels"]) == 2

    # Verify Technical Viewer geometry works on IFC files too
    file_id = up.json()["file"]["id"]
    vg = client.get(f"/api/v1/files/{file_id}/viewer-geometry", headers=hdr)
    assert vg.status_code == 200
    assert len(vg.json()["viewer_geometry"]["polylines"]) >= 5


def test_vector_pdf_parser_scale_detection_and_raster_guard(tmp_path: Path):
    """Converts a 1:50 Vector CAD PDF into DxfParseResult and guards against raster-only scans."""
    pdf_path = tmp_path / "forma_1_50.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=842, height=595)  # A4 landscape
    scale = 50.0
    m_to_pt = 1.0 / (PT_TO_PAPER_M * scale)

    # Titleblock scale text
    page.insert_text((40, 40), "PLANTA DE FORMA - ESC 1:50", fontsize=12)

    # Pillar P01: 0.30 x 0.50 m drawn at exact 1:50 scale
    x0, y0 = 150.0, 200.0
    r1 = pymupdf.Rect(x0, y0, x0 + 0.30 * m_to_pt, y0 + 0.50 * m_to_pt)
    page.draw_rect(r1, color=(0, 0, 1), width=1.0)
    page.insert_text((x0 + 0.35 * m_to_pt, y0 + 12), "P01", fontsize=9)
    page.insert_text((x0 + 0.35 * m_to_pt, y0 + 24), "30/50", fontsize=8)

    # Pillar P02: 0.25 x 0.60 m drawn at exact 1:50 scale
    x1, y1 = 350.0, 200.0
    r2 = pymupdf.Rect(x1, y1, x1 + 0.25 * m_to_pt, y1 + 0.60 * m_to_pt)
    page.draw_rect(r2, color=(0, 0, 1), width=1.0)
    page.insert_text((x1 + 0.30 * m_to_pt, y1 + 12), "P02", fontsize=9)
    page.insert_text((x1 + 0.30 * m_to_pt, y1 + 24), "25/60", fontsize=8)

    doc.save(str(pdf_path))
    doc.close()

    pr = parse_pdf_vector_file(pdf_path)
    assert pr.preflight["is_raster_scan"] is False
    assert pr.preflight["pdf_scale_denominator"] == pytest.approx(50.0, abs=0.1)
    assert pr.preflight["pdf_scale_source"] == "PDF_TITLEBLOCK_SCALE"

    pillars = recognize_pillars(pr, default_height_m=3.0)
    by_tag = {p.tag: p for p in pillars}
    assert set(by_tag.keys()) == {"P01", "P02"}
    assert by_tag["P01"].width_m == pytest.approx(0.30, abs=0.015)
    assert by_tag["P01"].length_m == pytest.approx(0.50, abs=0.015)
    assert by_tag["P02"].width_m == pytest.approx(0.25, abs=0.015)
    assert by_tag["P02"].length_m == pytest.approx(0.60, abs=0.015)

    # Raster-only PDF scan must be flagged as raster and never fabricate pillars
    scan_path = tmp_path / "scanned_plan.pdf"
    sdoc = pymupdf.open()
    spage = sdoc.new_page(width=595, height=842)
    spage.insert_image(pymupdf.Rect(50, 50, 500, 750), stream=_make_minimal_png_bytes())
    sdoc.save(str(scan_path))
    sdoc.close()

    pr_scan = parse_pdf_vector_file(scan_path)
    assert pr_scan.preflight["is_raster_scan"] is True
    assert pr_scan.preflight["has_sufficient_geometry"] is False
