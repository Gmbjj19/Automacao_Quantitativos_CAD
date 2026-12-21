"""Automated QA tests for Sprint E1 (Fast Streaming + O(N log N)) & Sprint E2 (Topological Precision).

Validates:
1. Fast ASCII streaming DXF reader parity + automatic fallback on structural INSERT blocks.
2. Zero-dependency Hungarian 1-to-1 global bipartite assignment.
3. Order-independent TQS SEGUE + MORRE section reduction merging (zero duplicate geometry).
4. Main-plan vs margin detail viewport segmentation (DET., BLOCO PARA, distant boxes).
5. LEADER callout tracing for remote pillar tags and beam sections.
6. Exact 2D Beam x Beam node intersection deduction (zero double counting at T/X nodes).
7. Variable-height beam (19/VAR) classification & ramp slope inference from spot elevations.
"""

from __future__ import annotations

import math
from pathlib import Path

import ezdxf
import pytest

from app.engine.auditor import run_technical_audit
from app.engine.beam_recognizer import recognize_beams
from app.engine.bipartite import solve_bipartite_matching
from app.engine.dxf_parser import parse_dxf_file
from app.engine.math_engine import calculate_beam_quantities
from app.engine.pillar_recognizer import recognize_pillars
from app.engine.slab_recognizer import recognize_slabs_and_ramps


def _rect_pts(x0: float, y0: float, w: float, h: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)]


def test_bipartite_solver_prevents_greedy_conflict():
    """Global 1-to-1 matching avoids both left nodes stealing the same closest right node."""
    # L0 is close to R0 (cost 0.5) and R1 (cost 0.6); L1 can ONLY match R0 well (0.55) vs R1 (5.0).
    # Greedy would let L0 take R0 leaving L1 stuck with 5.0 (total 5.5); Hungarian gives L0->R1, L1->R0 (total 1.15)!
    edges = [
        (0, 0, 0.50),
        (0, 1, 0.60),
        (1, 0, 0.55),
        (1, 1, 5.00),
    ]
    match = solve_bipartite_matching(edges, max_cost=6.0)
    assert match == {0: 1, 1: 0}


def test_fast_streaming_reader_and_insert_fallback(tmp_path: Path):
    """Flat ASCII DXF uses FAST_STREAMING_ASCII; structural INSERT block falls back to EZDXF_FULL."""
    flat_path = tmp_path / "flat_plan.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6  # meters
    msp = doc.modelspace()
    msp.add_lwpolyline(_rect_pts(0.0, 0.0, 0.30, 0.60), close=True, dxfattribs={"layer": "EST-PILARES"})
    msp.add_text("P01", dxfattribs={"layer": "EST-PILARES", "insert": (0.15, 0.30), "height": 0.15})
    msp.add_text("30x60", dxfattribs={"layer": "EST-PILARES", "insert": (0.15, -0.20), "height": 0.15})
    doc.saveas(flat_path)

    pr_flat = parse_dxf_file(flat_path)
    assert pr_flat.preflight["reader_mode"] == "FAST_STREAMING_ASCII"
    assert pr_flat.unit_resolution.effective_unit == "m"
    pillars = recognize_pillars(pr_flat, default_height_m=3.0)
    assert len(pillars) == 1
    assert pillars[0].tag == "P01"
    assert pillars[0].width_m == pytest.approx(0.30, abs=0.005)
    assert pillars[0].length_m == pytest.approx(0.60, abs=0.005)

    # Now add a structural INSERT block -> must transparently fall back to EZDXF_FULL
    blk_path = tmp_path / "block_plan.dxf"
    doc2 = ezdxf.new("R2010")
    doc2.header["$INSUNITS"] = 6
    blk = doc2.blocks.new(name="PILAR_STD")
    blk.add_lwpolyline(_rect_pts(0.0, 0.0, 0.25, 0.50), close=True, dxfattribs={"layer": "0"})
    doc2.modelspace().add_blockref("PILAR_STD", (2.0, 2.0), dxfattribs={"layer": "EST-PILARES"})
    doc2.modelspace().add_text("P02", dxfattribs={"layer": "EST-PILARES", "insert": (2.1, 2.2), "height": 0.15})
    doc2.saveas(blk_path)

    pr_blk = parse_dxf_file(blk_path)
    assert pr_blk.preflight["reader_mode"] == "EZDXF_FULL"
    pils_blk = recognize_pillars(pr_blk, default_height_m=3.0)
    assert len(pils_blk) == 1
    assert pils_blk[0].tag == "P02"
    assert pils_blk[0].width_m == pytest.approx(0.25, abs=0.005)


def test_tqs_section_reduction_merge_order_independent(tmp_path: Path):
    """Touching MORRE (Layer 4) placed BEFORE SEGUE (Layer 3) merges into 1 pillar with 0 duplicate findings."""
    dxf_path = tmp_path / "tqs_reduction.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 5  # cm
    msp = doc.modelspace()

    # Create >= 5 TQS numeric layers so TQS convention triggers cleanly
    for ly in ("1", "3", "4", "8", "9", "12"):
        doc.layers.add(ly)

    # Intentionally write Layer 4 (MORRE shoulder: 25x60 cm) BEFORE Layer 3 (SEGUE core: 25x60 cm)
    msp.add_lwpolyline(_rect_pts(0, 0, 25, 60), close=True, dxfattribs={"layer": "4"})
    msp.add_lwpolyline(_rect_pts(0, 60, 25, 60), close=True, dxfattribs={"layer": "3"})
    msp.add_text("P5B", dxfattribs={"layer": "9", "insert": (40, 60), "height": 12})
    msp.add_text("25/120", dxfattribs={"layer": "12", "insert": (40, 40), "height": 12})

    # Add a second pillar PT5 (transition prefix) to also verify PT## regex!
    msp.add_lwpolyline(_rect_pts(400, 0, 19, 40), close=True, dxfattribs={"layer": "2"})
    msp.add_text("PT5", dxfattribs={"layer": "9", "insert": (425, 20), "height": 12})
    msp.add_text("19/40", dxfattribs={"layer": "12", "insert": (425, 0), "height": 12})
    # Add dummy beam line on Layer 1 + Layer 8 text so TQS detector sees 5+ numeric layers
    msp.add_line((25, 20), (400, 20), dxfattribs={"layer": "1"})
    msp.add_text("V1", dxfattribs={"layer": "8", "insert": (200, 30), "height": 12})

    doc.saveas(dxf_path)

    pr = parse_dxf_file(dxf_path)
    assert pr.is_tqs_convention is True
    pillars = recognize_pillars(pr, default_height_m=3.20)
    assert len(pillars) == 2

    p5b = next(p for p in pillars if p.tag == "P05B")
    pt5 = next(p for p in pillars if p.tag == "PT05")
    assert p5b.width_m == pytest.approx(0.25, abs=0.005)
    assert p5b.length_m == pytest.approx(1.20, abs=0.005)
    assert p5b.raw_metadata.get("section_reduction_merged") is True
    assert pt5.width_m == pytest.approx(0.19, abs=0.005)
    assert pt5.length_m == pytest.approx(0.40, abs=0.005)

    aud = run_technical_audit(parse_result=pr, pillars=pillars)
    crit = [f for f in aud.findings if f.severity == "CRITICAL"]
    assert len(crit) == 0


def test_region_segmenter_isolates_margin_detail_box(tmp_path: Path):
    """Isolated DET.P01 box placed 20m off the main floor plan is excluded from structural totals."""
    dxf_path = tmp_path / "margin_detail.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6  # meters
    msp = doc.modelspace()

    # Main floor grid: 4x3 = 12 pillars + connecting beams in [0..12] x [0..8]
    p_num = 1
    for ix in range(4):
        for iy in range(3):
            x, y = ix * 3.0, iy * 3.0
            msp.add_lwpolyline(_rect_pts(x, y, 0.30, 0.30), close=True, dxfattribs={"layer": "EST-PILARES"})
            msp.add_text(f"P{p_num:02d}", dxfattribs={"layer": "EST-PILARES", "insert": (x + 0.35, y + 0.15), "height": 0.15})
            p_num += 1
        # Vertical beam face pairs
        msp.add_line((ix * 3.0 + 0.05, 0.30), (ix * 3.0 + 0.05, 6.0), dxfattribs={"layer": "EST-VIGAS"})
        msp.add_line((ix * 3.0 + 0.25, 0.30), (ix * 3.0 + 0.25, 6.0), dxfattribs={"layer": "EST-VIGAS"})

    # Isolated margin detail copy of P01 (1.5x enlarged) at x=35m with DET.P01 label
    msp.add_lwpolyline(_rect_pts(35.0, 0.0, 0.45, 0.45), close=True, dxfattribs={"layer": "EST-PILARES"})
    msp.add_text("DET.P01", dxfattribs={"layer": "EST-PILARES", "insert": (35.5, 0.5), "height": 0.20})
    doc.saveas(dxf_path)

    pr = parse_dxf_file(dxf_path)
    assert len(pr.detail_regions) == 1
    pillars = recognize_pillars(pr, default_height_m=3.0)
    assert len(pillars) == 12
    assert sum(1 for p in pillars if p.tag == "P01") == 1


def test_leader_callout_resolves_remote_pillar_tag(tmp_path: Path):
    """A LEADER polyline linking a remote tag 4.5m away assigns the tag deterministically."""
    dxf_path = tmp_path / "leader_callout.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()

    msp.add_lwpolyline(_rect_pts(0.0, 0.0, 0.25, 0.50), close=True, dxfattribs={"layer": "EST-PILARES"})
    # Remote tag 4.5m away (outside normal 3.2m radius!) connected via LEADER
    msp.add_leader([(0.125, 0.25), (2.0, 2.0), (4.5, 2.0)], dxfattribs={"layer": "ANOTACAO"})
    msp.add_text("P77", dxfattribs={"layer": "EST-PILARES", "insert": (4.6, 2.0), "height": 0.18})
    doc.saveas(dxf_path)

    pr = parse_dxf_file(dxf_path)
    assert len(pr.leaders) >= 1
    pillars = recognize_pillars(pr, default_height_m=3.0)
    assert len(pillars) == 1
    assert pillars[0].tag == "P77"
    assert pillars[0].raw_metadata.get("matched_via_leader") is True


def test_beam_beam_intersection_deduction_and_variable_height(tmp_path: Path):
    """Crossing beams deduct exact 2D node volume on secondary beam; 19/VAR flags VARIABLE_BEAM_HEIGHT."""
    dxf_path = tmp_path / "crossing_beams.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()

    # Primary horizontal beam V01 (0.30 x 0.60, length 6.0m) along y in [-0.15, +0.15]
    msp.add_line((0.0, -0.15), (6.0, -0.15), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_line((0.0, 0.15), (6.0, 0.15), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_text("V01 30/60", dxfattribs={"layer": "EST-VIGAS", "insert": (1.0, 0.30), "height": 0.18})

    # Secondary vertical beam V02 (0.20 x 0.40, length 4.0m) crossing V01 at x in [2.90, 3.10]
    msp.add_line((2.90, -2.0), (2.90, 2.0), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_line((3.10, -2.0), (3.10, 2.0), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_text("V02 20/40", dxfattribs={"layer": "EST-VIGAS", "insert": (3.25, 1.2), "height": 0.18})

    # Variable-height beam V03 (0.19 x VAR, length 3.0m) at y=5.0
    msp.add_line((0.0, 5.0), (3.0, 5.0), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_line((0.0, 5.19), (3.0, 5.19), dxfattribs={"layer": "EST-VIGAS"})
    msp.add_text("V03 19/VAR", dxfattribs={"layer": "EST-VIGAS", "insert": (1.5, 5.35), "height": 0.18})

    doc.saveas(dxf_path)

    pr = parse_dxf_file(dxf_path)
    beams = recognize_beams(pr, pillars=[], slabs=[])
    by_tag = {b.tag: b for b in beams}

    assert "V01" in by_tag and "V02" in by_tag and "V03" in by_tag
    v1, v2, v3 = by_tag["V01"], by_tag["V02"], by_tag["V03"]

    # V01 (0.30*0.60=0.18 m²) is primary -> 0 deduction; V02 (0.20*0.40=0.08 m²) deducts 0.30*0.20*0.40 = 0.024 m³!
    assert v1.intersection_deduction_m3 == 0.0
    assert v2.intersection_deduction_m3 == pytest.approx(0.024, abs=0.001)

    vol_v2, _form_v2, _mems = calculate_beam_quantities(
        width_m=v2.width_m,
        height_m=v2.height_m,
        length_m=v2.length_m,
        deduct_slab_in_concrete=False,
        intersection_deduction_m3=v2.intersection_deduction_m3,
    )
    # Gross = 0.20 * 0.40 * 4.00 = 0.320 m³; Net = 0.320 - 0.024 = 0.296 m³
    assert vol_v2 == pytest.approx(0.296, abs=0.002)

    # Variable-height beam classified cleanly
    assert v3.is_variable_height is True
    assert v3.subtype == "VARIABLE_HEIGHT"
    assert v3.height_m is None

    aud = run_technical_audit(parse_result=pr, pillars=[], beams=beams, slabs_ramps=[])
    assert any(f.code == "VARIABLE_BEAM_HEIGHT" and f.element_temp_id == v3.temp_id for f in aud.findings)


def test_ramp_slope_inferred_from_spot_elevations(tmp_path: Path):
    """A ramp slab without explicit i=% text infers slope from two spot elevations (ΔZ / L)."""
    dxf_path = tmp_path / "ramp_elevs.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()

    # 10m x 4m ramp polygon on EST-LAJES
    msp.add_lwpolyline(_rect_pts(0.0, 0.0, 10.0, 4.0), close=True, dxfattribs={"layer": "EST-LAJES"})
    msp.add_text("LR01", dxfattribs={"layer": "EST-LAJES", "insert": (5.0, 2.0), "height": 0.2})
    msp.add_text("h=15", dxfattribs={"layer": "EST-LAJES", "insert": (5.0, 1.5), "height": 0.2})
    # Two spot elevations separated by 10.0m horizontally, ΔZ = 2.0m -> i = 20.0%
    msp.add_text("NIV. 0.00", dxfattribs={"layer": "EST-LAJES", "insert": (0.1, 2.0), "height": 0.18})
    msp.add_text("NIV. 2.00", dxfattribs={"layer": "EST-LAJES", "insert": (10.1, 2.0), "height": 0.18})
    doc.saveas(dxf_path)

    pr = parse_dxf_file(dxf_path)
    slabs = recognize_slabs_and_ramps(pr, pillars=[])
    assert len(slabs) == 1
    ramp = slabs[0]
    assert ramp.element_type == "RAMP"
    assert ramp.slope_pct == pytest.approx(20.0, abs=0.2)
    assert ramp.raw_metadata["slope_source"] == "ELEVATION_DELTA_INFERRED"
    assert ramp.inclined_area_m2 == pytest.approx(40.0 * math.sqrt(1.0 + 0.20**2), abs=0.1)
