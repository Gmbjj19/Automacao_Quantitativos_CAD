"""Automated tests for Beams, Slabs and Inclined Ramps (Math + DXF Recognition + E2E)."""

from __future__ import annotations

import math
from pathlib import Path

import ezdxf

from app.engine.auditor import run_technical_audit
from app.engine.beam_recognizer import recognize_beams
from app.engine.dxf_parser import parse_dxf_file
from app.engine.math_engine import calculate_beam_quantities, calculate_ramp_quantities
from app.engine.pillar_recognizer import recognize_pillars
from app.engine.slab_recognizer import recognize_slabs_and_ramps


def test_ramp_inclined_math_exact_trigonometry():
    # Ramp: projected area = 20.00 m², slope i = 20% -> sec(theta) = sqrt(1 + 0.04) = 1.01980390
    # Inclined area = 20.396078 m², h = 0.12 m -> V = 2.4475 m³
    # Perimeter = 18.0 m -> inclined perimeter = 18.35647 m, edge = 2.20278 m² -> Formwork = 22.5989 m²
    vol, form, mems = calculate_ramp_quantities(
        projected_area_m2=20.0,
        thickness_m=0.12,
        slope_pct=20.0,
        perimeter_m=18.0,
    )
    sec_t = math.sqrt(1.0 + 0.20**2)
    expected_vol = round(20.0 * sec_t * 0.12, 4)
    expected_form = round(20.0 * sec_t + 18.0 * sec_t * 0.12, 4)
    assert vol == expected_vol
    assert form == expected_form
    assert len(mems) == 2
    assert mems[0].inputs["slope_pct"] == 20.0
    assert "√(1 + i²)" in mems[0].formula_expression

    # Missing thickness must never invent concrete volume
    v_none, f_none, m_none = calculate_ramp_quantities(
        projected_area_m2=20.0,
        thickness_m=None,
        slope_pct=20.0,
    )
    assert v_none is None and f_none is None and m_none == []


def test_asymmetric_border_beam_formwork_and_concrete():
    # Border beam 0.20 x 0.50 x 6.00 m, touching 0.12 m slab on right side only, no concrete double-deduction
    # Concrete = 0.20 * 0.50 * 6.00 = 0.6000 m³
    # Formwork = ((0.50 + 0.38) * 6.00) + (0.20 * 6.00) = 5.28 + 1.20 = 6.4800 m²
    vol, form, mems = calculate_beam_quantities(
        width_m=0.20,
        height_m=0.50,
        length_m=6.00,
        left_slab_thickness_m=0.0,
        right_slab_thickness_m=0.12,
        deduct_slab_in_concrete=False,
    )
    assert vol == 0.60
    assert form == 6.48
    assert mems[1].inputs["left_side_height_m"] == 0.50
    assert mems[1].inputs["right_side_height_m"] == 0.38


def test_tqs_style_dxf_recognizes_pillars_beams_slabs_and_ramp(tmp_path: Path):
    """End-to-end synthetic TQS-convention DXF containing 4 pillars, 4 beams, 1 flat slab and 1 inclined ramp."""
    dxf_path = tmp_path / "synthetic_tqs_full.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 5  # cm
    msp = doc.modelspace()

    # 4 corner pillars (20x20 cm) on TQS Layer 3
    for (x, y, tag) in [(0, 0, "P01"), (500, 0, "P02"), (500, 400, "P03"), (0, 400, "P04")]:
        msp.add_lwpolyline([(x - 10, y - 10), (x + 10, y - 10), (x + 10, y + 10), (x - 10, y + 10)], close=True, dxfattribs={"layer": "3"})
        msp.add_text(tag, dxfattribs={"layer": "9", "height": 15, "insert": (x + 15, y + 15)})

    # 4 perimeter beams (bw=20cm, clear spans: horizontal 480cm, vertical 380cm) on TQS Layer 1
    # Bottom beam V01 (20/50)
    msp.add_line((10, -10), (490, -10), dxfattribs={"layer": "1"})
    msp.add_line((10, 10), (490, 10), dxfattribs={"layer": "1"})
    msp.add_text("V01", dxfattribs={"layer": "8", "height": 14, "insert": (150, 22)})
    msp.add_text("20/50", dxfattribs={"layer": "11", "height": 14, "insert": (260, 22)})

    # Top beam V02 (20/50)
    msp.add_line((10, 390), (490, 390), dxfattribs={"layer": "1"})
    msp.add_line((10, 410), (490, 410), dxfattribs={"layer": "1"})
    msp.add_text("V02", dxfattribs={"layer": "8", "height": 14, "insert": (150, 422)})
    msp.add_text("20/50", dxfattribs={"layer": "11", "height": 14, "insert": (260, 422)})

    # Left beam V03 (20/50)
    msp.add_line((-10, 10), (-10, 390), dxfattribs={"layer": "1"})
    msp.add_line((10, 10), (10, 390), dxfattribs={"layer": "1"})
    msp.add_text("V03", dxfattribs={"layer": "8", "height": 14, "insert": (-45, 160)})
    msp.add_text("20/50", dxfattribs={"layer": "11", "height": 14, "insert": (-45, 240)})

    # Right beam V04 (20/50)
    msp.add_line((490, 10), (490, 390), dxfattribs={"layer": "1"})
    msp.add_line((510, 10), (510, 390), dxfattribs={"layer": "1"})
    msp.add_text("V04", dxfattribs={"layer": "8", "height": 14, "insert": (525, 160)})
    msp.add_text("20/50", dxfattribs={"layer": "11", "height": 14, "insert": (525, 240)})

    # Flat slab L01 (enclosed inner area = 4.80 x 3.80 = 18.24 m², h=12cm)
    msp.add_text("L01", dxfattribs={"layer": "10", "height": 16, "insert": (240, 210)})
    msp.add_text("h=12", dxfattribs={"layer": "13", "height": 16, "insert": (240, 185)})

    # Inclined ramp LR (Layer 64 closed polygon 6.00 x 3.00 = 18.00 m² projected, i=15%, h=14cm)
    msp.add_lwpolyline([(600, 0), (1200, 0), (1200, 300), (600, 300)], close=True, dxfattribs={"layer": "64"})
    msp.add_text("LR", dxfattribs={"layer": "10", "height": 16, "insert": (880, 170)})
    msp.add_text("h=14", dxfattribs={"layer": "13", "height": 16, "insert": (880, 145)})
    msp.add_text("RAMPA SOBE - i=15%", dxfattribs={"layer": "99", "height": 14, "insert": (820, 90)})

    doc.saveas(str(dxf_path))

    parsed = parse_dxf_file(dxf_path)
    assert parsed.is_tqs_convention is True

    pillars = recognize_pillars(parsed, default_height_m=3.00)
    slabs_ramps = recognize_slabs_and_ramps(parsed, pillars)
    beams = recognize_beams(parsed, pillars, slabs_ramps)
    audit = run_technical_audit(parse_result=parsed, pillars=pillars, beams=beams, slabs_ramps=slabs_ramps)

    assert len(pillars) == 4
    assert len(beams) == 4
    slabs = [x for x in slabs_ramps if x.element_type == "SLAB"]
    ramps = [x for x in slabs_ramps if x.element_type == "RAMP"]
    assert len(slabs) == 1
    assert len(ramps) == 1

    # Verify exact inner-face slab area 4.80 * 3.80 = 18.24 m²
    assert abs(slabs[0].projected_area_m2 - 18.24) < 0.02
    assert slabs[0].thickness_m == 0.12

    # Verify ramp projected area 18.00 m², slope 15%, inclined area 18 * sqrt(1.0225) = 18.2014 m²
    assert abs(ramps[0].projected_area_m2 - 18.0) < 0.02
    assert ramps[0].slope_pct == 15.0
    assert abs(ramps[0].inclined_area_m2 - 18.0 * math.sqrt(1.0 + 0.15**2)) < 0.02
    assert ramps[0].thickness_m == 0.14

    # Verify border beams recognized with exact 0.20 x 0.50 section and adjacent slab 0.12 m on 1 side
    v01 = next(b for b in beams if b.tag == "V01")
    assert abs(v01.width_m - 0.20) < 0.005
    assert v01.height_m == 0.50
    assert abs(v01.length_m - 4.80) < 0.02
    assert v01.subtype == "BORDER"
    assert sorted([v01.left_slab_thickness_m, v01.right_slab_thickness_m]) == [0.0, 0.12]

    # Zero critical audit findings!
    assert [f for f in audit.findings if f.severity == "CRITICAL"] == []


def test_tqs_leading_zero_layers_and_section_reduction_and_transition(tmp_path: Path):
    """Verify leading-zero layer '01', touching SEGUE+MORRE section reduction merge, and MORRE/NASCE transition."""
    dxf_path = tmp_path / "tqs_leading_zero_and_transitions.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 5  # cm
    msp = doc.modelspace()

    # Pillar P06B section reduction: touching Layer 3 (25x100) + Layer 4 (25x65) => exact 25x165 cm!
    msp.add_lwpolyline([(0, 0), (100, 0), (100, 25), (0, 25)], close=True, dxfattribs={"layer": "03"})
    msp.add_lwpolyline([(100, 0), (165, 0), (165, 25), (100, 25)], close=True, dxfattribs={"layer": "04"})
    msp.add_text("P06B", dxfattribs={"layer": "09", "height": 15, "insert": (40, 40)})
    msp.add_text("25/165", dxfattribs={"layer": "12", "height": 15, "insert": (40, 28)})

    # Pillar P106 transition: Layer 4 MORRE (30x80) below slab + Layer 2 NASCE (40x80) overlapping above slab
    msp.add_lwpolyline([(400, 0), (430, 0), (430, 80), (400, 80)], close=True, dxfattribs={"layer": "04"})
    msp.add_lwpolyline([(400, 0), (440, 0), (440, 80), (400, 80)], close=True, dxfattribs={"layer": "02"})
    msp.add_text("P106", dxfattribs={"layer": "09", "height": 15, "insert": (445, 50)})

    # Beam V01 drawn on leading-zero layer '01' (bw=20cm, L=235cm)
    msp.add_line((165, 0), (400, 0), dxfattribs={"layer": "01"})
    msp.add_line((165, 20), (400, 20), dxfattribs={"layer": "01"})
    msp.add_text("V01", dxfattribs={"layer": "08", "height": 14, "insert": (220, 30)})
    msp.add_text("20/50", dxfattribs={"layer": "11", "height": 14, "insert": (300, 30)})

    # Floor elevation on Layer 07
    msp.add_text("758.80", dxfattribs={"layer": "07", "height": 14, "insert": (250, -50)})

    doc.saveas(str(dxf_path))

    parsed = parse_dxf_file(dxf_path)
    assert parsed.is_tqs_convention is True
    assert parsed.detected_floor_elevation_m == 758.80

    pillars = recognize_pillars(parsed, default_height_m=3.00)
    slabs_ramps = recognize_slabs_and_ramps(parsed, pillars)
    beams = recognize_beams(parsed, pillars, slabs_ramps)
    audit = run_technical_audit(parse_result=parsed, pillars=pillars, beams=beams, slabs_ramps=slabs_ramps)

    # P06B merged into 1 single 0.25 x 1.65 m column!
    p06b_list = [p for p in pillars if p.tag == "P06B"]
    assert len(p06b_list) == 1
    assert p06b_list[0].raw_metadata.get("section_reduction_merged") is True
    assert abs(p06b_list[0].width_m - 0.25) < 0.005
    assert abs(p06b_list[0].length_m - 1.65) < 0.005

    # P106 MORRE+NASCE transition classified as INFO (NOT CRITICAL OVERLAP/DUPLICATE) with NASCE excluded from below-slab total!
    assert any(f.code == "TRANSITION_PILLAR_CHANGE" for f in audit.findings)
    assert [f for f in audit.findings if f.code in ("OVERLAP_GEOMETRY", "DUPLICATE_GEOMETRY", "DUPLICATE_TAG")] == []
    assert len(audit.excluded_temp_ids) == 1

    # Beam on leading-zero layer '01' recognized cleanly!
    assert len(beams) == 1
    assert beams[0].tag == "V01"
    assert beams[0].height_m == 0.50

