"""Deterministic Generator of Realistic Brazilian Structural DXF Fixtures (ABNT/TQS/Eberick).

Produces two reproducible DXF floor plans:
1. `ed_horizonte_tipo_pilares.dxf` (cm, $INSUNITS=5):
   Clean engineering structural layout with structural grid axes, beams, slab contour,
   and 8 verified pillars (rectangular, rotated rectangular, circular, and L-shaped)
   with exact known dimensions, tags, and continuity metadata.
2. `ed_horizonte_auditoria_casos.dxf` (m, $INSUNITS=6):
   Controlled stress-test floor plan intentionally containing real-world CAD defects:
   - Duplicate tag (two distinct pillars labeled P01)
   - Exact duplicate overlapping geometry on P02 (must be excluded from totals!)
   - Untagged pillar on EST-PILARES layer
   - Text vs geometry dimension mismatch (P04 text declares 30x60 while geometry is 20x60)
"""

from __future__ import annotations

import math
from pathlib import Path
import ezdxf


def _add_rect_poly(msp, cx: float, cy: float, w: float, h: float, layer: str, angle_deg: float = 0.0):
    hw, hh = w / 2.0, h / 2.0
    corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    pts = [(cx + x * ca - y * sa, cy + x * sa + y * ca) for x, y in corners]
    msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})


def _add_l_poly(msp, x0: float, y0: float, outer: float, leg: float, layer: str):
    """Add an L-shaped pillar polygon with exact known area = outer^2 - (outer-leg)^2 and perimeter = 4*outer."""
    pts = [
        (x0, y0),
        (x0 + outer, y0),
        (x0 + outer, y0 + leg),
        (x0 + leg, y0 + leg),
        (x0 + leg, y0 + outer),
        (x0, y0 + outer),
    ]
    msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})


def generate_clean_floor_plan(output_path: Path) -> dict:
    """Generate `ed_horizonte_tipo_pilares.dxf` in centimeters ($INSUNITS=5)."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 5  # Centimeters (standard TQS / Eberick convention)

    doc.layers.add("EIXOS", color=8)
    doc.layers.add("EST-VIGAS", color=3)
    doc.layers.add("EST-LAJES", color=9)
    doc.layers.add("EST-PILARES", color=1)
    doc.layers.add("EST-TEXTOS", color=7)
    doc.layers.add("CARIMBO", color=4)

    msp = doc.modelspace()

    # Structural grid axes (cm: 0..1600 x 0..1000 => 16m x 10m)
    for x in (0, 500, 1000, 1600):
        msp.add_line((x, -120), (x, 1120), dxfattribs={"layer": "EIXOS"})
    for y in (0, 500, 1000):
        msp.add_line((-120, y), (1720, y), dxfattribs={"layer": "EIXOS"})

    # Slab outer perimeter (not on pillar layer) with explicit tag & thickness
    msp.add_lwpolyline(
        [(0, 0), (1600, 0), (1600, 1000), (0, 1000)],
        close=True,
        dxfattribs={"layer": "EST-LAJES"},
    )
    msp.add_text("L01 h=12", dxfattribs={"layer": "EST-TEXTOS", "height": 22, "insert": (240, 740)})

    # Beam outlines (reference context for viewer + beam recognizer with sections 20/50)
    for idx_b, y in enumerate((0, 500, 1000), start=1):
        msp.add_line((0, y - 10), (1600, y - 10), dxfattribs={"layer": "EST-VIGAS"})
        msp.add_line((0, y + 10), (1600, y + 10), dxfattribs={"layer": "EST-VIGAS"})
        msp.add_text(f"V0{idx_b} 20/50", dxfattribs={"layer": "EST-TEXTOS", "height": 16, "insert": (220, y + 20)})
    for idx_b, x in enumerate((0, 500, 1000, 1600), start=4):
        msp.add_line((x - 10, 0), (x - 10, 1000), dxfattribs={"layer": "EST-VIGAS"})
        msp.add_line((x + 10, 0), (x + 10, 1000), dxfattribs={"layer": "EST-VIGAS"})
        msp.add_text(f"V0{idx_b} 20/50", dxfattribs={"layer": "EST-TEXTOS", "height": 16, "insert": (x + 20, 240)})

    # 8 Pillars with exact verifiable ground truth (dimensions in cm -> meters)
    # P01: Rect 25x60 cm (SEGUE)
    _add_rect_poly(msp, 0, 1000, 25, 60, "EST-PILARES")
    msp.add_text("P01 (25x60) SEGUE", dxfattribs={"layer": "EST-TEXTOS", "height": 18, "insert": (22, 1040)})

    # P02: Rect 30x70 cm (SEGUE)
    _add_rect_poly(msp, 500, 1000, 30, 70, "EST-PILARES")
    msp.add_text("P02 (30x70) SEGUE", dxfattribs={"layer": "EST-TEXTOS", "height": 18, "insert": (525, 1045)})

    # P03: Rect 25x60 cm rotated 30 degrees (NASCE)
    _add_rect_poly(msp, 1000, 1000, 25, 60, "EST-PILARES", angle_deg=30.0)
    msp.add_text("P03 (25x60) NASCE", dxfattribs={"layer": "EST-TEXTOS", "height": 18, "insert": (1035, 1045)})

    # P04: Circular Ø50 cm (SEGUE)
    msp.add_circle((1600, 1000), radius=25.0, dxfattribs={"layer": "EST-PILARES"})
    msp.add_text("P04 Ø50 SEGUE", dxfattribs={"layer": "EST-TEXTOS", "height": 18, "insert": (1635, 1030)})

    # P05: L-shaped outer=60cm, leg=25cm -> Area = 0.36 - 0.1225 = 0.2375 m², Perimeter = 2.40 m (SEGUE)
    _add_l_poly(msp, -30, -30, outer=60.0, leg=25.0, layer="EST-PILARES")
    msp.add_text("P05 (L) SEGUE", dxfattribs={"layer": "EST-TEXTOS", "height": 18, "insert": (42, -55)})

    # P06: Rect 30x80 cm (SEGUE)
    _add_rect_poly(msp, 500, 500, 30, 80, "EST-PILARES")
    msp.add_text("P06 (30x80) SEGUE", dxfattribs={"layer": "EST-TEXTOS", "height": 18, "insert": (528, 545)})

    # P07: Circular Ø40 cm (MORRE)
    msp.add_circle((1000, 500), radius=20.0, dxfattribs={"layer": "EST-PILARES"})
    msp.add_text("P07 Ø40 MORRE", dxfattribs={"layer": "EST-TEXTOS", "height": 18, "insert": (1028, 530)})

    # P08: Rect 20x50 cm drawn as 4 individual LINE segments (tests LINE_LOOP reconstruction!)
    x0, y0, x1, y1 = 1590, -25, 1610, 25
    msp.add_line((x0, y0), (x1, y0), dxfattribs={"layer": "EST-PILARES"})
    msp.add_line((x1, y0), (x1, y1), dxfattribs={"layer": "EST-PILARES"})
    msp.add_line((x1, y1), (x0, y1), dxfattribs={"layer": "EST-PILARES"})
    msp.add_line((x0, y1), (x0, y0), dxfattribs={"layer": "EST-PILARES"})
    msp.add_text("P08 (20x50) SEGUE", dxfattribs={"layer": "EST-TEXTOS", "height": 18, "insert": (1622, -45)})

    # Title note
    msp.add_text(
        "ED. HORIZONTE — FORMA PAVIMENTO TIPO 01 — ESC 1:50 — CONCRETO C30",
        dxfattribs={"layer": "CARIMBO", "height": 26, "insert": (0, -200)},
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(output_path))
    return {"file": str(output_path), "unit": "cm", "pillars_expected": 8}


def generate_audit_stress_plan(output_path: Path) -> dict:
    """Generate `ed_horizonte_auditoria_casos.dxf` in meters ($INSUNITS=6) with known audit defects."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6  # Meters

    doc.layers.add("EST-PILARES", color=1)
    doc.layers.add("EST-TEXTOS", color=7)
    msp = doc.modelspace()

    # 1. Duplicate tag P01 (two distinct pillars at x=0 and x=4)
    _add_rect_poly(msp, 0.0, 0.0, 0.25, 0.50, "EST-PILARES")
    msp.add_text("P01 (25x50)", dxfattribs={"layer": "EST-TEXTOS", "height": 0.18, "insert": (0.20, 0.35)})

    _add_rect_poly(msp, 4.0, 0.0, 0.25, 0.50, "EST-PILARES")
    msp.add_text("P01 (25x50)", dxfattribs={"layer": "EST-TEXTOS", "height": 0.18, "insert": (4.20, 0.35)})

    # 2. Exact duplicate overlapping geometry on P02 (drawn twice on identical coordinates!)
    _add_rect_poly(msp, 8.0, 0.0, 0.30, 0.60, "EST-PILARES")
    _add_rect_poly(msp, 8.0, 0.0, 0.30, 0.60, "EST-PILARES")
    msp.add_text("P02 (30x60)", dxfattribs={"layer": "EST-TEXTOS", "height": 0.18, "insert": (8.25, 0.40)})

    # 3. Untagged pillar (no P## text nearby)
    _add_rect_poly(msp, 0.0, 5.0, 0.20, 0.40, "EST-PILARES")

    # 4. Dimension text mismatch: drawn 20x60 cm, text declares 30x60 cm
    _add_rect_poly(msp, 4.0, 5.0, 0.20, 0.60, "EST-PILARES")
    msp.add_text("P04 (30x60)", dxfattribs={"layer": "EST-TEXTOS", "height": 0.18, "insert": (4.20, 5.40)})

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(output_path))
    return {"file": str(output_path), "unit": "m", "audit_cases": ["DUPLICATE_TAG", "DUPLICATE_GEOMETRY", "UNTAGGED_ELEMENT", "DIMENSION_TEXT_MISMATCH"]}


if __name__ == "__main__":
    base_dir = Path(__file__).resolve().parent
    r1 = generate_clean_floor_plan(base_dir / "ed_horizonte_tipo_pilares.dxf")
    r2 = generate_audit_stress_plan(base_dir / "ed_horizonte_auditoria_casos.dxf")
    print("Fixtures generated:", r1, r2)
