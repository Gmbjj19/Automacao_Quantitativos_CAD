"""Sprint E5 QA Suite & Golden Dataset Benchmark Gate.

Validates:
1. Enterprise Technical PDF Report with Native Vector CAD Mini-Plan (end-to-end API + PyMuPDF inspection).
2. Surgical AI Disambiguator: 512x512 vector crop PNG, sibling-beam contextual disambiguation,
   strict zero-fabrication on missing evidence, read-only guarantee before human confirmation,
   and deterministic Math Engine recalculation upon human acceptance.
3. Raster PNG/JPG ingestion + deterministic 2-point pixel-to-meter calibration.
4. Golden Dataset CI Benchmark Gate: Recall, Precision, Concrete Volume Relative Error (<0.5%),
   and end-to-end processing latency.
"""

from __future__ import annotations

import base64
from pathlib import Path
import struct
import time
import zlib

import ezdxf
import pymupdf
import pytest

from app.engine.beam_recognizer import recognize_beams
from app.engine.dxf_parser import parse_dxf_file
from app.engine.foundation_recognizer import recognize_foundations
from app.engine.math_engine import (
    calculate_beam_quantities,
    calculate_foundation_quantities,
    calculate_pillar_quantities,
    calculate_slab_quantities,
)
from app.engine.pillar_recognizer import recognize_pillars
from app.engine.slab_recognizer import recognize_slabs_and_ramps
from app.models.project import DEFAULT_MEASUREMENT_CRITERIA


def _rect(x0: float, y0: float, w: float, h: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)]


def _make_png(w: int = 64, h: int = 48) -> bytes:
    raw = b"".join(b"\x00" + b"\x20\x40\x60" * w for _ in range(h))

    def _chunk(ctype: bytes, data: bytes) -> bytes:
        c = ctype + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")


def _register_and_create_revision(client, suffix: str):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"qa_{suffix}@sqi.dev",
            "full_name": "Engenheiro QA E5",
            "password": "StrongPassword123!",
            "company_name": f"QA Enterprise {suffix}",
        },
    )
    assert reg.status_code == 201
    tok = reg.json()["access_token"]
    cid = reg.json()["user"]["active_company_id"]
    hdr = {"Authorization": f"Bearer {tok}", "X-Company-Id": cid}
    work = client.post("/api/v1/works", headers=hdr, json={"code": "OB-E5", "name": "Obra Golden E5"}).json()
    proj = client.post(
        "/api/v1/projects",
        headers=hdr,
        json={"work_id": work["id"], "code": "EST-E5", "name": "Torre E5", "default_floor_height_m": 3.0},
    ).json()
    return hdr, proj, proj["revisions"][0]["id"]


def test_enterprise_pdf_report_with_vector_miniplan_and_e2e_download(tmp_path: Path, isolated_env):
    """Generates and downloads an Enterprise PDF Report with vector CAD mini-plan and verifies content."""
    client, _, _ = isolated_env
    hdr, _proj, rev_id = _register_and_create_revision(client, "pdf")

    dxf_path = tmp_path / "planta_pdf.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_lwpolyline(_rect(0.0, 0.0, 0.30, 0.50), close=True, dxfattribs={"layer": "EST-PILARES"})
    msp.add_text("P01", dxfattribs={"layer": "EST-PILARES", "insert": (0.15, 0.25), "height": 0.15})
    msp.add_lwpolyline(_rect(5.0, 0.0, 0.30, 0.50), close=True, dxfattribs={"layer": "EST-PILARES"})
    msp.add_text("P02", dxfattribs={"layer": "EST-PILARES", "insert": (5.15, 0.25), "height": 0.15})
    msp.add_lwpolyline(_rect(8.0, 0.0, 1.50, 1.50), close=True, dxfattribs={"layer": "SAPATAS"})
    msp.add_text("SAP01 H=60", dxfattribs={"layer": "SAPATAS", "insert": (8.75, 0.75), "height": 0.15})
    doc.saveas(dxf_path)

    with dxf_path.open("rb") as fh:
        up = client.post(
            f"/api/v1/revisions/{rev_id}/files",
            headers=hdr,
            files={"file": ("planta_pdf.dxf", fh, "application/octet-stream")},
            data={"run_sync": "true"},
        )
    assert up.status_code == 202

    exp = client.post(f"/api/v1/revisions/{rev_id}/exports/pdf", headers=hdr)
    assert exp.status_code == 201
    art = exp.json()
    assert art["export_format"] == "PDF"
    assert art["filename"].endswith(".pdf")
    assert len(art["sha256_hash"]) == 64

    dl = client.get(f"/api/v1/exports/{art['id']}/download", headers=hdr)
    assert dl.status_code == 200
    assert "application/pdf" in dl.headers["content-type"]

    pdf_doc = pymupdf.open(stream=dl.content, filetype="pdf")
    assert len(pdf_doc) >= 5
    p1_text = pdf_doc[0].get_text()
    assert "RELATÓRIO TÉCNICO DE QUANTITATIVOS ESTRUTURAIS" in p1_text
    assert "Torre E5" in p1_text
    # Page 2 must contain native vector drawings for the CAD mini-plan
    assert len(pdf_doc[1].get_drawings()) >= 10
    pdf_doc.close()


def test_surgical_ai_disambiguator_never_fabricates_and_requires_human_accept(tmp_path: Path, isolated_env):
    """Validates 512x512 crops, contextual suggestion, zero fabrication, read-only analyze & 1-click accept."""
    client, _, _ = isolated_env
    hdr, _proj, rev_id = _register_and_create_revision(client, "ai")

    dxf_path = tmp_path / "pending_ai.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()

    # Pillar P01 (valid)
    msp.add_lwpolyline(_rect(0.0, 0.0, 0.30, 0.50), close=True, dxfattribs={"layer": "EST-PILARES"})
    msp.add_text("P01", dxfattribs={"layer": "EST-PILARES", "insert": (0.15, 0.25), "height": 0.15})

    # Beam V01 span 1 WITH section 20/50
    msp.add_line((0.30, 0.15), (4.30, 0.15), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_line((0.30, 0.35), (4.30, 0.35), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_text("V01 20/50", dxfattribs={"layer": "EST-VIGAS", "insert": (2.0, 0.55), "height": 0.14})

    # Beam V01 span 2 MISSING height (far enough not to chain) -> triggers MISSING_BEAM_HEIGHT
    msp.add_line((10.0, 0.15), (14.0, 0.15), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_line((10.0, 0.35), (14.0, 0.35), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_text("V01", dxfattribs={"layer": "EST-VIGAS", "insert": (12.0, 0.55), "height": 0.14})

    # Foundation SAP99 with NO height text anywhere -> AI MUST NOT invent a height!
    msp.add_lwpolyline(_rect(0.0, 12.0, 1.80, 1.80), close=True, dxfattribs={"layer": "SAPATAS"})
    msp.add_text("SAP99", dxfattribs={"layer": "SAPATAS", "insert": (0.9, 12.9), "height": 0.15})

    doc.saveas(dxf_path)

    with dxf_path.open("rb") as fh:
        up = client.post(
            f"/api/v1/revisions/{rev_id}/files",
            headers=hdr,
            files={"file": ("pending_ai.dxf", fh, "application/octet-stream")},
            data={"run_sync": "true"},
        )
    assert up.status_code == 202

    ws_before = client.get(f"/api/v1/revisions/{rev_id}/workspace", headers=hdr).json()
    conc_before = ws_before["summary"]["concrete_volume_m3"]

    # 1. Surgical AI analysis (strictly read-only!)
    ai_res = client.post(f"/api/v1/revisions/{rev_id}/ai-assist/analyze", headers=hdr)
    assert ai_res.status_code == 200
    ai_json = ai_res.json()
    assert ai_json["analyzed_count"] >= 2

    # Confirm DB was NOT modified by analyze
    ws_mid = client.get(f"/api/v1/revisions/{rev_id}/workspace", headers=hdr).json()
    assert ws_mid["summary"]["concrete_volume_m3"] == conc_before

    # Check V01 proposal has height_m=0.50 + valid 512x512 PNG crop
    v01_prop = next(p for p in ai_json["proposals"] if p["finding_code"] == "MISSING_BEAM_HEIGHT")
    assert v01_prop["status"] == "PROPOSAL_READY"
    assert v01_prop["proposed_fields"]["height_m"] == pytest.approx(0.50, abs=0.01)
    assert v01_prop["requires_human_validation"] is True
    crop_bytes = base64.b64decode(v01_prop["crop_png_base64"])
    assert crop_bytes.startswith(b"\x89PNG")
    crop_doc = pymupdf.open(stream=crop_bytes, filetype="png")
    assert int(round(crop_doc[0].rect.width)) == 512
    assert int(round(crop_doc[0].rect.height)) == 512
    crop_doc.close()

    # Check SAP99 has ZERO fabricated height!
    sap_prop = next(p for p in ai_json["proposals"] if p["finding_code"] == "MISSING_FOUNDATION_HEIGHT")
    assert sap_prop["status"] == "INSUFFICIENT_DRAWING_EVIDENCE"
    assert sap_prop["proposed_fields"] == {}

    # 2. Engineer confirms V01 proposal in 1 click -> deterministic Math Engine recalculates!
    acc = client.post(
        f"/api/v1/elements/{v01_prop['element_id']}/ai-assist/accept",
        headers=hdr,
        json={
            "finding_id": v01_prop["finding_id"],
            "height_m": v01_prop["proposed_fields"]["height_m"],
            "provider": v01_prop["provider"],
            "rationale": v01_prop["rationale"],
        },
    )
    assert acc.status_code == 200
    acc_el = acc.json()
    assert acc_el["quantities"]["concrete_volume_m3"] == pytest.approx(0.20 * 0.50 * 4.00, abs=0.01)
    assert acc_el["validation_status"] != "CRITICAL_BLOCKED"


def test_raster_image_upload_and_two_point_scale_calibration(tmp_path: Path, isolated_env):
    """Validates PNG ingestion pixel inspection and deterministic 2-point scale calibration."""
    client, _, _ = isolated_env
    hdr, _proj, rev_id = _register_and_create_revision(client, "raster")

    png_bytes = _make_png(640, 480)
    up = client.post(
        f"/api/v1/revisions/{rev_id}/files",
        headers=hdr,
        files={"file": ("croqui_obra.png", png_bytes, "image/png")},
        data={"run_sync": "true"},
    )
    assert up.status_code == 202
    f_meta = up.json()["file"]
    assert f_meta["preflight_report"]["pipeline_status"] == "AWAITING_SCALE_CALIBRATION"
    assert f_meta["preflight_report"]["raster_info"]["width_px"] == 640
    assert f_meta["preflight_report"]["raster_info"]["height_px"] == 480

    cal = client.post(
        f"/api/v1/files/{f_meta['id']}/calibrate-raster",
        headers=hdr,
        json={"p1_x": 0.0, "p1_y": 100.0, "p2_x": 500.0, "p2_y": 100.0, "real_distance_m": 5.0},
    )
    assert cal.status_code == 200
    c_json = cal.json()["calibration"]
    assert c_json["meters_per_pixel"] == pytest.approx(0.01, abs=1e-5)
    assert c_json["pixels_per_meter"] == pytest.approx(100.0, abs=0.1)


def test_golden_dataset_precision_recall_and_volume_accuracy_gate(tmp_path: Path):
    """Golden Dataset CI Gate: Recall=100%, Precision=100%, Concrete Volume Error < 0.5%, Latency < 1.5s."""
    dxf_path = tmp_path / "golden_structural_frame.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()

    # 4 corner pillars (0.30 x 0.40 m, H=3.00m) -> exact V_pillars = 4 * (0.30 * 0.40 * 3.00) = 1.4400 m³
    pillar_coords = [
        ("P01", 0.0, 0.0),
        ("P02", 5.0, 0.0),
        ("P03", 0.0, 4.0),
        ("P04", 5.0, 4.0),
    ]
    for tag, px, py in pillar_coords:
        msp.add_lwpolyline(_rect(px, py, 0.30, 0.40), close=True, dxfattribs={"layer": "EST-PILARES"})
        msp.add_text(tag, dxfattribs={"layer": "EST-PILARES", "insert": (px + 0.15, py + 0.20), "height": 0.14})

    # 2 parallel horizontal beams (b=0.20m, h=0.50m, clear span between pillars = 4.70m each)
    # V01 between P01(x=0.30) and P02(x=5.00), y in [0.10, 0.30]
    msp.add_line((0.30, 0.10), (5.00, 0.10), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_line((0.30, 0.30), (5.00, 0.30), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_text("V01 20/50", dxfattribs={"layer": "EST-VIGAS", "insert": (2.5, 0.45), "height": 0.14})

    # V02 between P03(x=0.30) and P04(x=5.00), y in [4.10, 4.30]
    msp.add_line((0.30, 4.10), (5.00, 4.10), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_line((0.30, 4.30), (5.00, 4.30), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_text("V02 20/50", dxfattribs={"layer": "EST-VIGAS", "insert": (2.5, 3.85), "height": 0.14})

    # 1 Slab L01 (4.70 x 3.80 m = 17.86 m², h=0.12m) -> exact V_slab = 17.86 * 0.12 = 2.1432 m³
    msp.add_lwpolyline(_rect(0.30, 0.30, 4.70, 3.80), close=True, dxfattribs={"layer": "EST-LAJES"})
    msp.add_text("L01 h=12", dxfattribs={"layer": "EST-LAJES", "insert": (2.5, 2.2), "height": 0.18})

    # 1 Pile Cap BL01 (2.00 x 1.20 m, H=0.80m) with 2 piles Ø0.40m -> exact V_fnd = 1.9200 m³
    msp.add_lwpolyline(_rect(8.0, 0.0, 2.00, 1.20), close=True, dxfattribs={"layer": "BLOCOS"})
    msp.add_circle((8.5, 0.6), 0.20, dxfattribs={"layer": "ESTACAS"})
    msp.add_circle((9.5, 0.6), 0.20, dxfattribs={"layer": "ESTACAS"})
    msp.add_text("BL01 H=80", dxfattribs={"layer": "BLOCOS", "insert": (9.0, 0.6), "height": 0.15})

    doc.saveas(dxf_path)

    criteria = dict(DEFAULT_MEASUREMENT_CRITERIA)
    t0 = time.perf_counter()
    pr = parse_dxf_file(dxf_path)
    pillars = recognize_pillars(pr, default_height_m=3.0, criteria=criteria)
    slabs_ramps = recognize_slabs_and_ramps(pr, pillars)
    beams = recognize_beams(pr, pillars, slabs_ramps)
    foundations = recognize_foundations(pr, pillars)
    elapsed = time.perf_counter() - t0

    # Recall & Precision = 100% across all 4 structural families
    assert {p.tag for p in pillars} == {"P01", "P02", "P03", "P04"}
    assert {b.tag for b in beams} == {"V01", "V02"}
    assert {s.tag for s in slabs_ramps} == {"L01"}
    assert {f.tag for f in foundations} == {"BL01"}
    assert foundations[0].nested_piles_count == 2

    # Compute exact totals via deterministic Math Engine
    v_p = sum(
        calculate_pillar_quantities(
            subtype=p.subtype, width_m=p.width_m, length_m=p.length_m, diameter_m=p.diameter_m,
            height_m=p.height_m, section_area_m2=p.section_area_m2, perimeter_m=p.perimeter_m, criteria=criteria,
        )[0] or 0.0
        for p in pillars
    )
    v_b = sum(
        calculate_beam_quantities(
            width_m=b.width_m, height_m=b.height_m, length_m=b.length_m, subtype=b.subtype,
            deduct_slab_in_concrete=False, criteria=criteria,
        )[0] or 0.0
        for b in beams
    )
    v_s = sum(
        calculate_slab_quantities(
            gross_area_m2=s.projected_area_m2, thickness_m=s.thickness_m, subtype=s.subtype,
            perimeter_m=s.perimeter_m, criteria=criteria,
        )[0] or 0.0
        for s in slabs_ramps
    )
    v_f = sum(
        calculate_foundation_quantities(
            subtype=f.subtype, length_m=f.length_m, width_m=f.width_m, height_m=f.height_m, criteria=criteria,
        )[0] or 0.0
        for f in foundations
    )

    v_truth = 1.4400 + (2 * 0.20 * 0.50 * 4.70) + (17.86 * 0.12) + (2.00 * 1.20 * 0.80)
    v_calc = v_p + v_b + v_s + v_f
    rel_error_pct = abs(v_calc - v_truth) / v_truth * 100.0

    assert rel_error_pct < 0.5, f"Golden dataset concrete error {rel_error_pct:.3f}% exceeded 0.5% gate!"
    assert elapsed < 1.5, f"Golden dataset latency {elapsed:.3f}s exceeded 1.5s gate!"
