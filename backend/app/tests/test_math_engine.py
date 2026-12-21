"""Unit tests for CAD unit conversions and deterministic Math Engine (Section 13)."""

from __future__ import annotations

from decimal import Decimal
import math

import pytest

from app.engine.ai_interface import assert_no_fabricated_dimensions
from app.engine.math_engine import (
    ALGORITHM_VERSION,
    calculate_beam_quantities,
    calculate_foundation_quantities,
    calculate_pillar_quantities,
    calculate_slab_quantities,
    calculate_steel_detailed,
)
from app.engine.steel_tables import RebarItemSpec, get_linear_mass_kg_m
from app.engine.units import convert_to_meters, resolve_drawing_units


def test_unit_conversions_exact():
    assert convert_to_meters(250, "mm") == Decimal("0.250")
    assert convert_to_meters(25, "cm") == Decimal("0.25")
    assert convert_to_meters(12, "in") == Decimal("0.3048")
    assert convert_to_meters(1, "ft") == Decimal("0.3048")
    assert convert_to_meters(50, "cm", scale=2.0) == Decimal("1.00")


def test_unitless_drawing_never_hidden():
    res = resolve_drawing_units(insunits_code=0, candidate_raw_extents=[25.0, 60.0, 30.0])
    assert res.detected_unit == "unitless"
    assert res.effective_unit == "cm"
    assert res.is_inferred is True

    res_override = resolve_drawing_units(insunits_code=0, candidate_raw_extents=[25.0], unit_override="mm")
    assert res_override.effective_unit == "mm"
    assert res_override.is_inferred is False
    assert res_override.is_overridden is True


def test_rectangular_pillar_exact_and_memory():
    vol, form, mems = calculate_pillar_quantities(
        subtype="RECTANGULAR",
        width_m=0.25,
        length_m=0.60,
        diameter_m=None,
        section_area_m2=0.15,
        perimeter_m=1.70,
        height_m=3.00,
        quantity=1,
        source_origin="DXF:test.dxf#1A",
    )
    assert vol == 0.45
    assert form == 5.10
    assert len(mems) == 2
    assert mems[0].metric_type == "CONCRETE_VOLUME"
    assert mems[0].algorithm_version == ALGORITHM_VERSION
    assert mems[0].source_origin == "DXF:test.dxf#1A"
    assert "0.2500 × 0.6000 × 3.0000" in mems[0].formula_expression
    assert mems[1].metric_type == "FORMWORK_AREA"
    assert mems[1].final_result == 5.10


def test_circular_pillar_exact():
    vol, form, mems = calculate_pillar_quantities(
        subtype="CIRCULAR",
        width_m=None,
        length_m=None,
        diameter_m=0.50,
        section_area_m2=None,
        perimeter_m=None,
        height_m=3.00,
    )
    expected_vol = round((math.pi * 0.50**2 / 4.0) * 3.00, 4)
    expected_form = round((math.pi * 0.50) * 3.00, 4)
    assert vol == expected_vol
    assert form == expected_form
    assert len(mems) == 2


def test_irregular_l_shaped_pillar_exact_decomposition():
    # L-section: 0.60x0.60 minus 0.35x0.35 cutout -> area = 0.2375 m², perimeter = 2.40 m, H = 3.00 m
    vol, form, mems = calculate_pillar_quantities(
        subtype="L_SHAPED",
        width_m=0.60,
        length_m=0.60,
        diameter_m=None,
        section_area_m2=0.2375,
        perimeter_m=2.40,
        height_m=3.00,
    )
    assert vol == 0.7125
    assert form == 7.20
    assert len(mems) == 2


def test_pillar_missing_height_never_invented():
    vol, form, mems = calculate_pillar_quantities(
        subtype="RECTANGULAR",
        width_m=0.25,
        length_m=0.60,
        diameter_m=None,
        section_area_m2=0.15,
        perimeter_m=1.70,
        height_m=None,
    )
    assert vol is None
    assert form is None
    assert mems == []


def test_beam_slab_foundation_and_steel_nbr7480():
    # Beam: 0.20 x 0.50 x 5.00 with 0.12m slab deduction -> h_eff = 0.38m
    b_vol, b_form, _ = calculate_beam_quantities(
        width_m=0.20,
        height_m=0.50,
        length_m=5.00,
        slab_thickness_deduction_m=0.12,
    )
    assert b_vol == 0.38
    assert b_form == 4.80  # 2*0.38*5 + 0.20*5 = 3.8 + 1.0 = 4.80

    # Slab: 40 m², thickness 0.12 m, openings [0.30, 1.20], perimeter 26 m
    # Concrete deducts ALL openings (1.50 m² -> net 38.5 m² * 0.12 = 4.62 m³)
    # Formwork deducts only openings >= 0.50 m² (1.20 m² -> net 38.8 m² + edge 26*0.12=3.12 -> 41.92 m²)
    s_vol, s_form, _ = calculate_slab_quantities(
        gross_area_m2=40.0,
        thickness_m=0.12,
        perimeter_m=26.0,
        openings_areas_m2=[0.30, 1.20],
    )
    assert s_vol == 4.62
    assert s_form == 41.92

    # Foundation block: 1.50 x 1.20 x 0.80 = 1.44 m³, formwork = 2*(1.5+1.2)*0.8 = 4.32 m²
    f_vol, f_form, _ = calculate_foundation_quantities(
        subtype="BLOCK",
        length_m=1.50,
        width_m=1.20,
        height_m=0.80,
    )
    assert f_vol == 1.44
    assert f_form == 4.32

    # Truncated footing: base 2.0x2.0, skirt h=0.20, total h=0.60 (frustum h=0.40), top 0.50x0.50
    # V = 4.0*0.20 + (0.40/3)*(4.0 + 0.25 + sqrt(1.0)) = 0.80 + (0.40/3)*5.25 = 0.80 + 0.70 = 1.50 m³
    t_vol, _, _ = calculate_foundation_quantities(
        subtype="FOOTING_TRUNCATED",
        length_m=2.0,
        width_m=2.0,
        height_m=0.60,
        top_length_m=0.50,
        top_width_m=0.50,
        base_skirt_height_m=0.20,
    )
    assert t_vol == 1.50

    # Steel NBR 7480: 8 bars Ø12.5mm (0.963 kg/m) * 3.50m + 20 stirrups Ø6.3mm (0.245 kg/m) * 1.40m
    assert get_linear_mass_kg_m(12.5) == Decimal("0.963")
    steel_kg, steel_mem = calculate_steel_detailed(
        items=[
            RebarItemSpec("N1", 12.5, 8, 3.00, anchorage_length_m=0.50),
            RebarItemSpec("N2", 6.3, 20, 1.40, is_stirrup=True, spacing_m=0.15),
        ]
    )
    expected_kg = round(8 * 3.50 * 0.963 + 20 * 1.40 * 0.245, 3)
    assert steel_kg == expected_kg
    assert steel_mem.inputs["steel_source"] == "DETAILED"


def test_ai_governance_guardrail_blocks_fabricated_quantities():
    with pytest.raises(ValueError, match="AI governance violation"):
        assert_no_fabricated_dimensions({"suggested_tag": "P01", "concrete_volume_m3": 1.25})
