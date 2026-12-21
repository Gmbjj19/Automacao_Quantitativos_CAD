"""Automated QA tests for Sprint E3: Multi-CAD Profiles, Foundations, NBR 7480 Rebar & Advanced Criteria.

Validates:
1. Multi-CAD auto-detection (Eberick, CYPECAD, Revit) + Custom Organization Layer Mapping Template.
2. Foundation recognition: Pile Cap (with nested pile count), Truncated Pyramidal Footing
   (with nested pedestal ring + skirt h0), Standalone Pile (Ø × L), and CRITICAL missing-height lock.
3. Rebar / Steel NBR 7480 extraction: Tabular Quadro de Aço (with mass discrepancy warning)
   and inline bar callouts attached to structural elements (`DETAILED` vs `ESTIMATED` separation).
4. Advanced structural criteria: Ribbed/Treliçada slab concrete factor + Inverted beam formwork.
"""

from __future__ import annotations

import math
from pathlib import Path

import ezdxf
import pytest

from app.engine.auditor import run_technical_audit
from app.engine.cad_profiles import (
    PROFILE_CYPECAD,
    PROFILE_EBERICK,
    PROFILE_REVIT,
    detect_cad_profile,
)
from app.engine.dxf_parser import parse_dxf_file
from app.engine.foundation_recognizer import recognize_foundations
from app.engine.math_engine import (
    calculate_beam_quantities,
    calculate_foundation_quantities,
    calculate_slab_quantities,
    calculate_steel_estimated,
)
from app.engine.pillar_recognizer import recognize_pillars
from app.engine.rebar_schedule_extractor import extract_rebar_from_dxf


def _rect_pts(x0: float, y0: float, w: float, h: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)]


def test_multicad_profile_detection_and_custom_layer_mapping(tmp_path: Path):
    """Detects Eberick, CYPECAD, Revit profiles and honors custom organization layer templates."""
    p_eb = detect_cad_profile({"PILARES", "NOMEPIL", "VIGAS", "NOMEVIG", "LAJES"}, is_tqs_detected=False)
    assert p_eb.profile_name == PROFILE_EBERICK

    p_cy = detect_cad_profile({"PILARES", "VIGAS", "FORJADOS", "ZAPATAS"}, is_tqs_detected=False)
    assert p_cy.profile_name == PROFILE_CYPECAD

    p_rv = detect_cad_profile({"S-COLS", "S-BEAM", "S-SLAB", "S-FNDN"}, is_tqs_detected=False)
    assert p_rv.profile_name == PROFILE_REVIT

    # Custom office layer names that do NOT match any built-in keyword!
    dxf_path = tmp_path / "custom_office.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_lwpolyline(_rect_pts(0.0, 0.0, 0.30, 0.50), close=True, dxfattribs={"layer": "MEU_CONC_01"})
    msp.add_text("P01", dxfattribs={"layer": "MEU_CONC_01", "insert": (0.4, 0.25), "height": 0.15})
    msp.add_lwpolyline(_rect_pts(4.0, 0.0, 1.80, 1.80), close=True, dxfattribs={"layer": "MINHA_BASE_99"})
    msp.add_text("BL01 H=100", dxfattribs={"layer": "MINHA_BASE_99", "insert": (4.9, 0.9), "height": 0.15})
    doc.saveas(dxf_path)

    custom_map = {
        "pillar_layers": ["MEU_CONC_01"],
        "foundation_layers": ["MINHA_BASE_99"],
    }
    pr = parse_dxf_file(dxf_path, custom_layer_mapping=custom_map)
    assert pr.preflight["custom_layer_mapping_active"] is True

    pillars = recognize_pillars(pr, default_height_m=3.0)
    assert len(pillars) == 1
    assert pillars[0].tag == "P01"

    foundations = recognize_foundations(pr, pillars)
    assert len(foundations) == 1
    assert foundations[0].tag == "BL01"
    assert foundations[0].height_m == pytest.approx(1.0, abs=0.01)


def test_foundation_pile_cap_truncated_footing_and_pile(tmp_path: Path):
    """Recognizes pile cap with nested piles, truncated footing with neck ring, and drilled pile."""
    dxf_path = tmp_path / "foundations.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()

    # 1. Pile Cap BL01 (2.0 x 1.2 m, H=0.90m) containing 2 nested piles Ø0.40m
    msp.add_lwpolyline(_rect_pts(0.0, 0.0, 2.0, 1.2), close=True, dxfattribs={"layer": "BLOCOS"})
    msp.add_circle((0.5, 0.6), 0.20, dxfattribs={"layer": "ESTACAS"})
    msp.add_circle((1.5, 0.6), 0.20, dxfattribs={"layer": "ESTACAS"})
    msp.add_text("BL01 H=90", dxfattribs={"layer": "BLOCOS", "insert": (1.0, 0.6), "height": 0.15})

    # 2. Truncated Pyramidal Footing SAP01 (2.0 x 2.0 base, 0.5 x 0.5 nested neck, h0=20, H=60)
    msp.add_lwpolyline(_rect_pts(5.0, 0.0, 2.0, 2.0), close=True, dxfattribs={"layer": "SAPATAS"})
    msp.add_lwpolyline(_rect_pts(5.75, 0.75, 0.5, 0.5), close=True, dxfattribs={"layer": "SAPATAS"})
    msp.add_text("SAP01 H=60 h0=20", dxfattribs={"layer": "SAPATAS", "insert": (6.0, 0.3), "height": 0.15})

    # 3. Standalone drilled Pile EST01 (Ø0.50m, L=12.0m)
    msp.add_circle((10.0, 1.0), 0.25, dxfattribs={"layer": "ESTACAS"})
    msp.add_text("EST01 L=12m", dxfattribs={"layer": "ESTACAS", "insert": (10.35, 1.0), "height": 0.15})

    # 4. Footing SAP02 with missing height -> must trigger CRITICAL MISSING_FOUNDATION_HEIGHT
    msp.add_lwpolyline(_rect_pts(13.0, 0.0, 1.5, 1.5), close=True, dxfattribs={"layer": "SAPATAS"})
    msp.add_text("SAP02", dxfattribs={"layer": "SAPATAS", "insert": (13.75, 0.75), "height": 0.15})

    doc.saveas(dxf_path)

    pr = parse_dxf_file(dxf_path)
    fnds = recognize_foundations(pr, pillars=[])
    by_tag = {f.tag: f for f in fnds}

    assert set(by_tag.keys()) == {"BL01", "SAP01", "EST01", "SAP02"}

    bl = by_tag["BL01"]
    assert bl.subtype == "PILE_CAP"
    assert bl.nested_piles_count == 2
    assert bl.nested_pile_diameter_m == pytest.approx(0.40, abs=0.01)
    v_bl, f_bl, _ = calculate_foundation_quantities(subtype=bl.subtype, length_m=bl.length_m, width_m=bl.width_m, height_m=bl.height_m)
    assert v_bl == pytest.approx(2.0 * 1.2 * 0.9, abs=0.01)
    assert f_bl == pytest.approx(2 * (2.0 + 1.2) * 0.9, abs=0.01)

    sap = by_tag["SAP01"]
    assert sap.subtype == "FOOTING_TRUNCATED"
    assert sap.top_width_m == pytest.approx(0.50, abs=0.01)
    assert sap.top_length_m == pytest.approx(0.50, abs=0.01)
    assert sap.base_skirt_height_m == pytest.approx(0.20, abs=0.01)
    v_sap, _, _ = calculate_foundation_quantities(
        subtype="FOOTING_TRUNCATED",
        length_m=sap.length_m,
        width_m=sap.width_m,
        height_m=sap.height_m,
        top_length_m=sap.top_length_m,
        top_width_m=sap.top_width_m,
        base_skirt_height_m=sap.base_skirt_height_m,
    )
    assert v_sap == pytest.approx(1.50, abs=0.01)

    est = by_tag["EST01"]
    assert est.subtype == "PILE"
    assert est.diameter_m == pytest.approx(0.50, abs=0.01)
    assert est.height_m == pytest.approx(12.0, abs=0.01)
    v_est, f_est, _ = calculate_foundation_quantities(subtype="PILE", diameter_m=est.diameter_m, height_m=est.height_m)
    assert v_est == pytest.approx((math.pi * 0.50**2 / 4.0) * 12.0, abs=0.01)
    assert f_est == 0.0  # Cast-in-place pile has zero formwork by default

    aud = run_technical_audit(parse_result=pr, pillars=[], foundations=fnds)
    assert any(f.code == "MISSING_FOUNDATION_HEIGHT" and f.element_temp_id == by_tag["SAP02"].temp_id for f in aud.findings)


def test_rebar_schedule_table_and_inline_callouts_nbr7480(tmp_path: Path):
    """Extracts Y-aligned Quadro de Aço + inline rebar callouts and flags table mass mismatch."""
    dxf_path = tmp_path / "rebar_detail.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()

    # Pillar P01 with inline rebar callout right next to it
    msp.add_lwpolyline(_rect_pts(0.0, 0.0, 0.30, 0.50), close=True, dxfattribs={"layer": "EST-PILARES"})
    msp.add_text("P01", dxfattribs={"layer": "EST-PILARES", "insert": (0.15, 0.25), "height": 0.15})
    msp.add_text("8 N1 Ø12.5 C=350", dxfattribs={"layer": "ARMADURA", "insert": (0.8, 0.4), "height": 0.14})
    msp.add_text("20 N2 Ø6.3 c/15 C=140", dxfattribs={"layer": "ARMADURA", "insert": (0.8, 0.1), "height": 0.14})

    # Tabular Quadro de Aço (2 aligned rows; row 2 has intentional printed weight mismatch!)
    msp.add_text("RESUMO DE AÇO", dxfattribs={"layer": "QUADRO_ACO", "insert": (10.0, 5.0), "height": 0.20})
    # Row 1: CA-50 | 10.0 | 100.0 m | 61.7 kg (exact: 100 * 0.617 = 61.7 kg)
    msp.add_text("CA-50", dxfattribs={"layer": "QUADRO_ACO", "insert": (10.0, 4.0), "height": 0.15})
    msp.add_text("10.0", dxfattribs={"layer": "QUADRO_ACO", "insert": (11.5, 4.0), "height": 0.15})
    msp.add_text("100.0", dxfattribs={"layer": "QUADRO_ACO", "insert": (13.0, 4.0), "height": 0.15})
    msp.add_text("61.7", dxfattribs={"layer": "QUADRO_ACO", "insert": (15.0, 4.0), "height": 0.15})
    # Row 2: CA-60 | 5.0 | 200.0 m | 50.0 kg (computed = 200 * 0.154 = 30.8 kg -> >5% discrepancy!)
    msp.add_text("CA-60", dxfattribs={"layer": "QUADRO_ACO", "insert": (10.0, 3.5), "height": 0.15})
    msp.add_text("5.0", dxfattribs={"layer": "QUADRO_ACO", "insert": (11.5, 3.5), "height": 0.15})
    msp.add_text("200.0", dxfattribs={"layer": "QUADRO_ACO", "insert": (13.0, 3.5), "height": 0.15})
    msp.add_text("50.0", dxfattribs={"layer": "QUADRO_ACO", "insert": (15.0, 3.5), "height": 0.15})
    doc.saveas(dxf_path)

    pr = parse_dxf_file(dxf_path)
    pils = recognize_pillars(pr, default_height_m=3.0)
    anchors = [(p.tag, tuple(p.geometry_json["centroid"])) for p in pils if p.tag]

    rebar = extract_rebar_from_dxf(pr, element_anchors=anchors)
    assert rebar.has_detailed_steel is True
    assert len(rebar.schedule_rows) == 2
    assert rebar.total_schedule_weight_kg == pytest.approx(61.7 + 30.8, abs=0.05)

    p01_rc = next(c for c in rebar.element_callouts if c.element_tag == "P01")
    assert len(p01_rc.items) == 2
    assert any(it.is_stirrup and it.diameter_mm == 6.3 for it in p01_rc.items)
    expected_p01_kg = 8 * 3.50 * 0.963 + 20 * 1.40 * 0.245
    assert rebar.total_callouts_weight_kg == pytest.approx(expected_p01_kg, abs=0.05)

    aud = run_technical_audit(parse_result=pr, pillars=pils, rebar_result=rebar)
    assert any(f.code == "STEEL_TABLE_MASS_MISMATCH" and f.severity == "WARNING" for f in aud.findings)


def test_ribbed_slab_inverted_beam_and_estimated_steel_governance():
    """Verifies ribbed slab fill factor, inverted beam formwork criterion, and labeled ESTIMATED steel."""
    # Ribbed slab: 20 m², h=0.25m, default ribbed factor 0.65 -> V = 20 * 0.25 * 0.65 = 3.25 m³
    v_rib, _, mems = calculate_slab_quantities(
        gross_area_m2=20.0,
        thickness_m=0.25,
        subtype="NERVURADA",
        perimeter_m=18.0,
    )
    assert v_rib == pytest.approx(3.25, abs=0.001)
    assert mems[0].inputs["concrete_fill_factor"] == pytest.approx(0.65, abs=0.001)

    # Inverted beam with beam_inverted_full_side_formwork=True: 0.20 x 0.60 x 5.0m with 0.12m slabs -> full sides 2*0.60*5 + 0.20*5 = 7.0 m²
    _, f_inv, _ = calculate_beam_quantities(
        width_m=0.20,
        height_m=0.60,
        length_m=5.00,
        subtype="INVERTED",
        left_slab_thickness_m=0.12,
        right_slab_thickness_m=0.12,
        deduct_slab_in_concrete=False,
        criteria={"beam_inverted_full_side_formwork": True},
    )
    assert f_inv == pytest.approx(7.00, abs=0.001)

    # Estimated steel is strictly labeled ESTIMATED
    kg_est, mem_est = calculate_steel_estimated(concrete_volume_m3=2.0, rate_kg_per_m3=110.0, element_type="PILLAR")
    assert kg_est == pytest.approx(220.0, abs=0.01)
    assert mem_est.inputs["steel_source"] == "ESTIMATED"
    assert "[ESTIMATIVA]" in mem_est.formula_expression
