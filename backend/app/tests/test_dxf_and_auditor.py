"""Tests for DXF parsing, structural pillar recognition and deterministic technical audit."""

from __future__ import annotations

from pathlib import Path

from app.engine.auditor import run_technical_audit
from app.engine.dxf_parser import parse_dxf_file
from app.engine.math_engine import calculate_pillar_quantities
from app.engine.pillar_recognizer import recognize_pillars


FIXTURES_DIR = Path(__file__).resolve().parents[3] / "fixtures"


def test_clean_dxf_recognizes_all_8_pillars_with_exact_dimensions():
    dxf_path = FIXTURES_DIR / "ed_horizonte_tipo_pilares.dxf"
    assert dxf_path.exists(), "Run fixtures/generate_fixtures.py before tests."

    parsed = parse_dxf_file(dxf_path)
    assert parsed.unit_resolution.detected_unit == "cm"
    assert parsed.unit_resolution.effective_unit == "cm"
    assert parsed.unit_resolution.is_inferred is False
    assert parsed.preflight["reconstructed_line_loops_count"] >= 1

    pillars = recognize_pillars(parsed, default_height_m=3.00)
    assert len(pillars) == 8

    by_tag = {p.tag: p for p in pillars}
    assert set(by_tag.keys()) == {"P01", "P02", "P03", "P04", "P05", "P06", "P07", "P08"}

    # Verify exact dimensions & classifications across all geometry types
    assert by_tag["P01"].subtype == "RECTANGULAR"
    assert (by_tag["P01"].width_m, by_tag["P01"].length_m) == (0.25, 0.60)
    assert by_tag["P01"].continuity == "SEGUE"

    # P03 is rotated 30 degrees -> still exact 0.25 x 0.60!
    assert by_tag["P03"].subtype == "RECTANGULAR"
    assert abs(by_tag["P03"].width_m - 0.25) < 0.002
    assert abs(by_tag["P03"].length_m - 0.60) < 0.002
    assert by_tag["P03"].continuity == "NASCE"

    # P04 circular Ø50 cm
    assert by_tag["P04"].subtype == "CIRCULAR"
    assert by_tag["P04"].diameter_m == 0.50

    # P05 L-shaped exact area 0.2375 m² & perimeter 2.40 m
    assert by_tag["P05"].subtype == "L_SHAPED"
    assert abs(by_tag["P05"].section_area_m2 - 0.2375) < 0.0005
    assert abs(by_tag["P05"].perimeter_m - 2.40) < 0.002

    # P07 circular Ø40 cm MORRE
    assert by_tag["P07"].subtype == "CIRCULAR"
    assert by_tag["P07"].diameter_m == 0.40
    assert by_tag["P07"].continuity == "MORRE"

    # P08 reconstructed from 4 LINE entities -> 0.20 x 0.50 m
    assert by_tag["P08"].subtype == "RECTANGULAR"
    assert (by_tag["P08"].width_m, by_tag["P08"].length_m) == (0.20, 0.50)

    # Zero critical audit findings on clean floor plan
    audit = run_technical_audit(parse_result=parsed, pillars=pillars)
    critical = [f for f in audit.findings if f.severity == "CRITICAL"]
    assert critical == []
    assert len(audit.excluded_temp_ids) == 0

    # Verify deterministic concrete volume sum
    total_vol = 0.0
    for p in pillars:
        vol, form, mems = calculate_pillar_quantities(
            subtype=p.subtype,
            width_m=p.width_m,
            length_m=p.length_m,
            diameter_m=p.diameter_m,
            section_area_m2=p.section_area_m2,
            perimeter_m=p.perimeter_m,
            height_m=p.height_m,
        )
        assert vol is not None and form is not None and len(mems) == 2
        total_vol += vol
    # Expected sum of areas * 3.00m:
    # P01(0.15) + P02(0.21) + P03(0.15) + P04(pi*0.25^2=0.19635) + P05(0.2375)
    # + P06(0.24) + P07(pi*0.20^2=0.12566) + P08(0.10) = 1.40951 m² * 3.0m = 4.2285 m³
    assert abs(total_vol - 4.2285) < 0.005


def test_audit_stress_plan_detects_all_defects_and_prevents_double_counting():
    dxf_path = FIXTURES_DIR / "ed_horizonte_auditoria_casos.dxf"
    parsed = parse_dxf_file(dxf_path)
    pillars = recognize_pillars(parsed, default_height_m=None)  # Intentionally omit height too!

    audit = run_technical_audit(parse_result=parsed, pillars=pillars)
    codes = {f.code for f in audit.findings}

    assert "DUPLICATE_TAG" in codes
    assert "DUPLICATE_GEOMETRY" in codes
    assert "UNTAGGED_ELEMENT" in codes
    assert "DIMENSION_TEXT_MISMATCH" in codes
    assert "MISSING_HEIGHT" in codes

    # Duplicate geometry copy of P02 must be excluded from totals automatically
    assert len(audit.excluded_temp_ids) == 1
    # All elements with missing height must be CRITICAL_BLOCKED
    assert all(st == "CRITICAL_BLOCKED" for st in audit.element_statuses.values())
