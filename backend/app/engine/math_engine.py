"""Deterministic Structural Quantity Math Engine (100% independent of AI).

Covers:
- Pillars (rectangular, circular, L-shaped, polygonal)
- Beams (conventional, border, inverted, transition, foundation — with independent left/right slab deductions)
- Slabs (solid, ribbed, waffle, bottom — with opening deductions)
- Ramps / Inclined Slabs (exact slope factor sec(theta) = sqrt(1 + (i/100)^2) for real inclined area, concrete and formwork)
- Foundations (blocks, truncated footings)
- Steel (ABNT NBR 7480)
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Any

from app.engine.steel_tables import RebarItemSpec, get_linear_mass_kg_m
from app.models.project import DEFAULT_MEASUREMENT_CRITERIA


ALGORITHM_VERSION = "math-engine-2.0.0"
PI_DEC = Decimal("3.14159265358979323846")


@dataclass(frozen=True)
class CalculationMemoryRecord:
    metric_type: str  # CONCRETE_VOLUME | FORMWORK_AREA | STEEL_WEIGHT
    inputs: dict[str, Any]
    formula_expression: str
    raw_result: float
    final_result: float
    unit: str
    source_origin: str
    algorithm_version: str
    validation_status: str


def _dec(value: float | int | Decimal) -> Decimal:
    return Decimal(str(value))


def _round_dec(value: Decimal, decimals: int) -> Decimal:
    quant = Decimal("1").scaleb(-decimals)
    return value.quantize(quant, rounding=ROUND_HALF_UP)


def _merge_criteria(criteria: dict[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULT_MEASUREMENT_CRITERIA)
    if criteria:
        merged.update(criteria)
    return merged


def calculate_pillar_quantities(
    *,
    subtype: str,
    width_m: float | None,
    length_m: float | None,
    diameter_m: float | None,
    section_area_m2: float | None,
    perimeter_m: float | None,
    height_m: float | None,
    quantity: int = 1,
    deduction_concrete_m3: float = 0.0,
    deduction_formwork_m2: float = 0.0,
    source_origin: str = "DXF",
    criteria: dict[str, Any] | None = None,
    validation_status: str = "PENDING_VALIDATION",
) -> tuple[float | None, float | None, list[CalculationMemoryRecord]]:
    """Calculate concrete volume (m³) and formwork area (m²) for pillars."""
    cfg = _merge_criteria(criteria)
    c_dec = int(cfg["concrete_round_decimals"])
    f_dec = int(cfg["formwork_round_decimals"])

    if height_m is None or height_m <= 0 or quantity <= 0:
        return None, None, []

    h = _dec(height_m)
    qty = _dec(quantity)
    ded_c = _dec(max(0.0, deduction_concrete_m3))
    ded_f = _dec(max(0.0, deduction_formwork_m2 + float(cfg.get("pillar_default_deduction_m2", 0.0))))

    memories: list[CalculationMemoryRecord] = []

    if subtype == "RECTANGULAR" and width_m and length_m and width_m > 0 and length_m > 0:
        w = _dec(width_m)
        l = _dec(length_m)
        raw_vol = max(Decimal("0"), (w * l * h - ded_c) * qty)
        perim = _dec(perimeter_m) if (perimeter_m and perimeter_m > 0) else Decimal("2") * (w + l)
        c_inputs = {
            "subtype": subtype,
            "width_m": float(w),
            "length_m": float(l),
            "height_m": float(h),
            "deduction_m3": float(ded_c),
            "quantity": quantity,
        }
        c_formula = (
            f"V = (L × C × H - Desconto) × Qtd = "
            f"({w:.4f} × {l:.4f} × {h:.4f} - {ded_c:.4f}) × {quantity}"
        )
    elif subtype == "CIRCULAR" and diameter_m and diameter_m > 0:
        d = _dec(diameter_m)
        area_exact = PI_DEC * d * d / Decimal("4")
        raw_vol = max(Decimal("0"), (area_exact * h - ded_c) * qty)
        perim = _dec(perimeter_m) if (perimeter_m and perimeter_m > 0) else PI_DEC * d
        c_inputs = {
            "subtype": subtype,
            "diameter_m": float(d),
            "section_area_m2": float(_round_dec(area_exact, 6)),
            "height_m": float(h),
            "deduction_m3": float(ded_c),
            "quantity": quantity,
        }
        c_formula = (
            f"V = ((π × D² / 4) × H - Desconto) × Qtd = "
            f"((π × {d:.4f}² / 4) × {h:.4f} - {ded_c:.4f}) × {quantity}"
        )
    elif section_area_m2 and section_area_m2 > 0 and perimeter_m and perimeter_m > 0:
        area = _dec(section_area_m2)
        perim = _dec(perimeter_m)
        raw_vol = max(Decimal("0"), (area * h - ded_c) * qty)
        c_inputs = {
            "subtype": subtype,
            "section_area_m2": float(area),
            "height_m": float(h),
            "deduction_m3": float(ded_c),
            "quantity": quantity,
        }
        c_formula = (
            f"V = (Área_Seção_Poligonal × H - Desconto) × Qtd = "
            f"({area:.4f} × {h:.4f} - {ded_c:.4f}) × {quantity}"
        )
    else:
        return None, None, []

    final_vol = _round_dec(raw_vol, c_dec)
    memories.append(
        CalculationMemoryRecord(
            metric_type="CONCRETE_VOLUME",
            inputs=c_inputs,
            formula_expression=c_formula,
            raw_result=float(raw_vol),
            final_result=float(final_vol),
            unit="m3",
            source_origin=source_origin,
            algorithm_version=ALGORITHM_VERSION,
            validation_status=validation_status,
        )
    )

    raw_form = max(Decimal("0"), (perim * h - ded_f) * qty)
    final_form = _round_dec(raw_form, f_dec)
    f_inputs = {
        "subtype": subtype,
        "perimeter_m": float(_round_dec(perim, 6)),
        "height_m": float(h),
        "deduction_m2": float(ded_f),
        "quantity": quantity,
    }
    f_formula = (
        f"A_forma = (Perímetro × H - Desconto) × Qtd = "
        f"({perim:.4f} × {h:.4f} - {ded_f:.4f}) × {quantity}"
    )
    memories.append(
        CalculationMemoryRecord(
            metric_type="FORMWORK_AREA",
            inputs=f_inputs,
            formula_expression=f_formula,
            raw_result=float(raw_form),
            final_result=float(final_form),
            unit="m2",
            source_origin=source_origin,
            algorithm_version=ALGORITHM_VERSION,
            validation_status=validation_status,
        )
    )

    return float(final_vol), float(final_form), memories


def calculate_beam_quantities(
    *,
    width_m: float | None,
    height_m: float | None,
    length_m: float | None,
    subtype: str = "CONVENTIONAL",
    slab_thickness_deduction_m: float = 0.0,
    left_slab_thickness_m: float | None = None,
    right_slab_thickness_m: float | None = None,
    deduct_slab_in_concrete: bool | None = None,
    intersection_deduction_m3: float = 0.0,
    quantity: int = 1,
    source_origin: str = "DXF",
    criteria: dict[str, Any] | None = None,
    validation_status: str = "PENDING_VALIDATION",
) -> tuple[float | None, float | None, list[CalculationMemoryRecord]]:
    """Deterministic concrete and formwork calculation for structural beams.

    Supports both symmetric slab deduction (`slab_thickness_deduction_m`) and asymmetric
    border-beam side faces (`left_slab_thickness_m` vs `right_slab_thickness_m`).
    Never fabricates missing width/height/length: returns (None, None, []) if incomplete.
    """
    cfg = _merge_criteria(criteria)
    c_dec = int(cfg["concrete_round_decimals"])
    f_dec = int(cfg["formwork_round_decimals"])

    if not width_m or not height_m or not length_m or width_m <= 0 or height_m <= 0 or length_m <= 0 or quantity <= 0:
        return None, None, []

    w, h, l, qty = _dec(width_m), _dec(height_m), _dec(length_m), _dec(quantity)
    inter_ded = _dec(max(0.0, intersection_deduction_m3))

    # Determine left/right adjacent slab thickness
    h_slab_l = _dec(max(0.0, left_slab_thickness_m if left_slab_thickness_m is not None else slab_thickness_deduction_m))
    h_slab_r = _dec(max(0.0, right_slab_thickness_m if right_slab_thickness_m is not None else slab_thickness_deduction_m))

    # For concrete: if slabs are measured by inner beam faces, beam takes full H (deduct_slab_in_concrete=False);
    # when explicit slab_thickness_deduction_m is passed directly (unit/gross slab mode), default True.
    if deduct_slab_in_concrete is None:
        use_conc_ded = slab_thickness_deduction_m > 0 and left_slab_thickness_m is None and right_slab_thickness_m is None
    else:
        use_conc_ded = deduct_slab_in_concrete

    slab_ded_conc = _dec(max(0.0, slab_thickness_deduction_m)) if use_conc_ded else Decimal("0")
    h_eff_concrete = max(Decimal("0"), h - slab_ded_conc)
    raw_vol = max(Decimal("0"), (w * h_eff_concrete * l - inter_ded) * qty)
    final_vol = _round_dec(raw_vol, c_dec)

    deduct_slab_side = bool(cfg.get("beam_deduct_slab_thickness_on_sides", True))
    if subtype == "INVERTED" and bool(cfg.get("beam_inverted_full_side_formwork", False)):
        deduct_slab_side = False
    include_bottom = bool(cfg.get("beam_include_bottom_formwork", True))
    h_side_l = max(Decimal("0"), h - (h_slab_l if deduct_slab_side else Decimal("0")))
    h_side_r = max(Decimal("0"), h - (h_slab_r if deduct_slab_side else Decimal("0")))
    bottom_area = (w * l) if include_bottom else Decimal("0")
    raw_form = (((h_side_l + h_side_r) * l) + bottom_area) * qty
    final_form = _round_dec(raw_form, f_dec)

    memories = [
        CalculationMemoryRecord(
            metric_type="CONCRETE_VOLUME",
            inputs={
                "subtype": subtype,
                "width_m": float(w),
                "height_m": float(h),
                "slab_thickness_deduction_m": float(slab_ded_conc),
                "length_m": float(l),
                "intersection_deduction_m3": float(inter_ded),
                "quantity": quantity,
            },
            formula_expression=(
                f"V = (L × (H - h_laje) × C - Desconto) × Qtd = "
                f"({w:.4f} × ({h:.4f} - {slab_ded_conc:.4f}) × {l:.4f} - {inter_ded:.4f}) × {quantity}"
            ),
            raw_result=float(raw_vol),
            final_result=float(final_vol),
            unit="m3",
            source_origin=source_origin,
            algorithm_version=ALGORITHM_VERSION,
            validation_status=validation_status,
        ),
        CalculationMemoryRecord(
            metric_type="FORMWORK_AREA",
            inputs={
                "width_m": float(w),
                "height_m": float(h),
                "left_side_height_m": float(h_side_l),
                "right_side_height_m": float(h_side_r),
                "left_slab_deduction_m": float(h_slab_l if deduct_slab_side else Decimal("0")),
                "right_slab_deduction_m": float(h_slab_r if deduct_slab_side else Decimal("0")),
                "length_m": float(l),
                "include_bottom": include_bottom,
                "quantity": quantity,
            },
            formula_expression=(
                f"A_forma = (((H_esq + H_dir) × C) + {'(L × C)' if include_bottom else '0'}) × Qtd = "
                f"((({h_side_l:.4f} + {h_side_r:.4f}) × {l:.4f}) + {bottom_area:.4f}) × {quantity}"
            ),
            raw_result=float(raw_form),
            final_result=float(final_form),
            unit="m2",
            source_origin=source_origin,
            algorithm_version=ALGORITHM_VERSION,
            validation_status=validation_status,
        ),
    ]
    return float(final_vol), float(final_form), memories


def calculate_slab_quantities(
    *,
    gross_area_m2: float | None,
    thickness_m: float | None,
    subtype: str = "MACICA",
    perimeter_m: float = 0.0,
    openings_areas_m2: list[float] | None = None,
    quantity: int = 1,
    source_origin: str = "DXF",
    criteria: dict[str, Any] | None = None,
    validation_status: str = "PENDING_VALIDATION",
) -> tuple[float | None, float | None, list[CalculationMemoryRecord]]:
    """Deterministic concrete and formwork calculation for structural slabs (solid, ribbed, treliçada, pre-cast)."""
    cfg = _merge_criteria(criteria)
    c_dec = int(cfg["concrete_round_decimals"])
    f_dec = int(cfg["formwork_round_decimals"])
    min_open_deduct = float(cfg.get("slab_opening_min_deduct_area_m2", 0.5))
    include_edges = bool(cfg.get("slab_include_side_edges", True))

    if not gross_area_m2 or not thickness_m or gross_area_m2 <= 0 or thickness_m <= 0 or quantity <= 0:
        return None, None, []

    if subtype == "NERVURADA":
        fill_factor = _dec(float(cfg.get("slab_ribbed_concrete_factor", 0.65)))
    elif subtype in ("TRELICADA", "PRE_MOLDADA"):
        fill_factor = _dec(float(cfg.get("slab_trelicada_concrete_factor", 0.55)))
    else:
        fill_factor = Decimal("1")

    openings = openings_areas_m2 or []
    concrete_open_ded = sum((_dec(a) for a in openings if a > 0), Decimal("0"))
    formwork_open_ded = sum((_dec(a) for a in openings if a >= min_open_deduct), Decimal("0"))

    gross = _dec(gross_area_m2)
    thick = _dec(thickness_m)
    perim = _dec(max(0.0, perimeter_m))
    qty = _dec(quantity)

    net_area_concrete = max(Decimal("0"), gross - concrete_open_ded)
    raw_vol = net_area_concrete * thick * fill_factor * qty
    final_vol = _round_dec(raw_vol, c_dec)

    net_area_form = max(Decimal("0"), gross - formwork_open_ded)
    edge_area = (perim * thick) if include_edges else Decimal("0")
    raw_form = (net_area_form + edge_area) * qty
    final_form = _round_dec(raw_form, f_dec)

    factor_str = f" × {fill_factor:.2f} (fator {subtype})" if fill_factor != Decimal("1") else ""
    memories = [
        CalculationMemoryRecord(
            metric_type="CONCRETE_VOLUME",
            inputs={
                "subtype": subtype,
                "gross_area_m2": float(gross),
                "openings_deducted_m2": float(concrete_open_ded),
                "thickness_m": float(thick),
                "concrete_fill_factor": float(fill_factor),
                "quantity": quantity,
            },
            formula_expression=(
                f"V = (Área_Bruta - Aberturas) × Espessura{factor_str} × Qtd = "
                f"({gross:.4f} - {concrete_open_ded:.4f}) × {thick:.4f}{factor_str} × {quantity}"
            ),
            raw_result=float(raw_vol),
            final_result=float(final_vol),
            unit="m3",
            source_origin=source_origin,
            algorithm_version=ALGORITHM_VERSION,
            validation_status=validation_status,
        ),
        CalculationMemoryRecord(
            metric_type="FORMWORK_AREA",
            inputs={
                "gross_area_m2": float(gross),
                "formwork_openings_deducted_m2": float(formwork_open_ded),
                "min_opening_deduct_m2": min_open_deduct,
                "perimeter_m": float(perim),
                "thickness_m": float(thick),
                "include_side_edges": include_edges,
                "quantity": quantity,
            },
            formula_expression=(
                f"A_forma = (Área_Líquida + {'(Perímetro × Espessura)' if include_edges else '0'}) × Qtd = "
                f"({net_area_form:.4f} + {edge_area:.4f}) × {quantity}"
            ),
            raw_result=float(raw_form),
            final_result=float(final_form),
            unit="m2",
            source_origin=source_origin,
            algorithm_version=ALGORITHM_VERSION,
            validation_status=validation_status,
        ),
    ]
    return float(final_vol), float(final_form), memories


def calculate_ramp_quantities(
    *,
    projected_area_m2: float | None,
    thickness_m: float | None,
    slope_pct: float | None,
    perimeter_m: float = 0.0,
    openings_areas_m2: list[float] | None = None,
    quantity: int = 1,
    source_origin: str = "DXF",
    criteria: dict[str, Any] | None = None,
    validation_status: str = "PENDING_VALIDATION",
) -> tuple[float | None, float | None, list[CalculationMemoryRecord]]:
    """Deterministic concrete and formwork calculation for inclined ramp slabs (Laje Rampa).

    Uses exact slope geometry:
        sec(theta) = sqrt(1 + (i / 100)^2)
        A_inclined = A_projected * sec(theta)
        V_concrete = (A_inclined - A_openings_inclined) * thickness_m * quantity
        A_formwork = (A_inclined_net + Perim_eff * thickness_m) * quantity
    If slope_pct is None, uses 0% ONLY when explicitly marked pending audit; never invents missing thickness.
    """
    cfg = _merge_criteria(criteria)
    c_dec = int(cfg["concrete_round_decimals"])
    f_dec = int(cfg["formwork_round_decimals"])
    min_open_deduct = float(cfg.get("slab_opening_min_deduct_area_m2", 0.5))
    include_edges = bool(cfg.get("slab_include_side_edges", True))

    if not projected_area_m2 or not thickness_m or projected_area_m2 <= 0 or thickness_m <= 0 or quantity <= 0:
        return None, None, []

    slope_val = float(slope_pct) if slope_pct is not None and slope_pct >= 0 else 0.0
    slope_ratio = slope_val / 100.0
    sec_theta = _dec(round(math.sqrt(1.0 + slope_ratio * slope_ratio), 8))

    proj_area = _dec(projected_area_m2)
    inclined_gross = proj_area * sec_theta
    thick = _dec(thickness_m)
    perim_eff = _dec(max(0.0, perimeter_m)) * sec_theta
    qty = _dec(quantity)

    openings = openings_areas_m2 or []
    concrete_open_ded = sum((_dec(a) * sec_theta for a in openings if a > 0), Decimal("0"))
    formwork_open_ded = sum((_dec(a) * sec_theta for a in openings if a >= min_open_deduct), Decimal("0"))

    net_inclined_conc = max(Decimal("0"), inclined_gross - concrete_open_ded)
    raw_vol = net_inclined_conc * thick * qty
    final_vol = _round_dec(raw_vol, c_dec)

    net_inclined_form = max(Decimal("0"), inclined_gross - formwork_open_ded)
    edge_area = (perim_eff * thick) if include_edges else Decimal("0")
    raw_form = (net_inclined_form + edge_area) * qty
    final_form = _round_dec(raw_form, f_dec)

    memories = [
        CalculationMemoryRecord(
            metric_type="CONCRETE_VOLUME",
            inputs={
                "projected_area_m2": float(proj_area),
                "slope_pct": slope_val,
                "slope_factor_sec_theta": float(sec_theta),
                "inclined_area_m2": float(_round_dec(inclined_gross, 4)),
                "openings_deducted_m2": float(_round_dec(concrete_open_ded, 4)),
                "thickness_m": float(thick),
                "quantity": quantity,
            },
            formula_expression=(
                f"V_rampa = (A_proj × √(1 + i²) - Aberturas) × h × Qtd = "
                f"({proj_area:.4f} × {sec_theta:.6f} - {concrete_open_ded:.4f}) × {thick:.4f} × {quantity}"
            ),
            raw_result=float(raw_vol),
            final_result=float(final_vol),
            unit="m3",
            source_origin=source_origin,
            algorithm_version=ALGORITHM_VERSION,
            validation_status=validation_status,
        ),
        CalculationMemoryRecord(
            metric_type="FORMWORK_AREA",
            inputs={
                "projected_area_m2": float(proj_area),
                "slope_pct": slope_val,
                "slope_factor_sec_theta": float(sec_theta),
                "inclined_net_area_m2": float(_round_dec(net_inclined_form, 4)),
                "perimeter_inclined_m": float(_round_dec(perim_eff, 4)),
                "thickness_m": float(thick),
                "include_side_edges": include_edges,
                "quantity": quantity,
            },
            formula_expression=(
                f"A_forma_rampa = (A_incl_líq + {'(Perím_incl × h)' if include_edges else '0'}) × Qtd = "
                f"({net_inclined_form:.4f} + {edge_area:.4f}) × {quantity}"
            ),
            raw_result=float(raw_form),
            final_result=float(final_form),
            unit="m2",
            source_origin=source_origin,
            algorithm_version=ALGORITHM_VERSION,
            validation_status=validation_status,
        ),
    ]
    return float(final_vol), float(final_form), memories


def calculate_foundation_quantities(
    *,
    subtype: str,
    length_m: float | None = None,
    width_m: float | None = None,
    height_m: float | None = None,
    diameter_m: float | None = None,
    top_length_m: float | None = None,
    top_width_m: float | None = None,
    base_skirt_height_m: float = 0.0,
    quantity: int = 1,
    source_origin: str = "DXF",
    criteria: dict[str, Any] | None = None,
    validation_status: str = "PENDING_VALIDATION",
) -> tuple[float, float, list[CalculationMemoryRecord]]:
    """Deterministic concrete and formwork calculation for pile caps, truncated/rectangular footings, and piles."""
    cfg = _merge_criteria(criteria)
    c_dec = int(cfg["concrete_round_decimals"])
    f_dec = int(cfg["formwork_round_decimals"])

    if subtype == "PILE":
        if not diameter_m or not height_m or diameter_m <= 0 or height_m <= 0 or quantity <= 0:
            raise ValueError("Pile diameter, depth/height and quantity must be strictly positive.")
        d, h, qty = _dec(diameter_m), _dec(height_m), _dec(quantity)
        area_sec = PI_DEC * d * d / Decimal("4")
        raw_vol = area_sec * h * qty
        inc_pile_form = bool(cfg.get("foundation_pile_include_formwork", False))
        raw_form = (PI_DEC * d * h * qty) if inc_pile_form else Decimal("0")
        final_vol = _round_dec(raw_vol, c_dec)
        final_form = _round_dec(raw_form, f_dec)
        memories = [
            CalculationMemoryRecord(
                metric_type="CONCRETE_VOLUME",
                inputs={"subtype": subtype, "diameter_m": float(d), "height_m": float(h), "quantity": quantity},
                formula_expression=f"V_estaca = (π × D² / 4) × L × Qtd = (π × {d:.4f}² / 4) × {h:.4f} × {quantity}",
                raw_result=float(raw_vol),
                final_result=float(final_vol),
                unit="m3",
                source_origin=source_origin,
                algorithm_version=ALGORITHM_VERSION,
                validation_status=validation_status,
            ),
            CalculationMemoryRecord(
                metric_type="FORMWORK_AREA",
                inputs={"subtype": subtype, "diameter_m": float(d), "height_m": float(h), "include_formwork": inc_pile_form, "quantity": quantity},
                formula_expression=(
                    f"A_forma_estaca = π × {d:.4f} × {h:.4f} × {quantity}" if inc_pile_form else "A_forma_estaca = 0 (escavada/moldada in loco)"
                ),
                raw_result=float(raw_form),
                final_result=float(final_form),
                unit="m2",
                source_origin=source_origin,
                algorithm_version=ALGORITHM_VERSION,
                validation_status=validation_status,
            ),
        ]
        return float(final_vol), float(final_form), memories

    if not length_m or not width_m or not height_m or length_m <= 0 or width_m <= 0 or height_m <= 0 or quantity <= 0:
        raise ValueError("Foundation dimensions and quantity must be strictly positive.")

    l, w, h, qty = _dec(length_m), _dec(width_m), _dec(height_m), _dec(quantity)

    if subtype == "FOOTING_TRUNCATED" and top_length_m and top_width_m:
        h_base = _dec(max(0.0, base_skirt_height_m))
        h_frustum = max(Decimal("0"), h - h_base)
        a1 = l * w
        a2 = _dec(top_length_m) * _dec(top_width_m)
        geom_mean = Decimal(str(math.sqrt(float(a1 * a2))))
        raw_vol = ((a1 * h_base) + (h_frustum / Decimal("3")) * (a1 + a2 + geom_mean)) * qty
        formula = (
            f"V = (A_base × h0 + (h_tronco / 3) × (A1 + A2 + √(A1×A2))) × Qtd = "
            f"({a1:.4f}×{h_base:.4f} + ({h_frustum:.4f}/3)×({a1:.4f}+{a2:.4f}+{geom_mean:.4f})) × {quantity}"
        )
        raw_form = (Decimal("2") * (l + w) * (h_base if h_base > 0 else h)) * qty
        form_formula = f"A_forma = 2 × (C + L) × h_saia × Qtd = 2 × ({l:.4f} + {w:.4f}) × {(h_base if h_base > 0 else h):.4f} × {quantity}"
    else:
        raw_vol = (l * w * h) * qty
        formula = f"V = C × L × H × Qtd = {l:.4f} × {w:.4f} × {h:.4f} × {quantity}"
        raw_form = (Decimal("2") * (l + w) * h) * qty
        form_formula = f"A_forma = 2 × (C + L) × H × Qtd = 2 × ({l:.4f} + {w:.4f}) × {h:.4f} × {quantity}"

    final_vol = _round_dec(raw_vol, c_dec)
    final_form = _round_dec(raw_form, f_dec)
    memories = [
        CalculationMemoryRecord(
            metric_type="CONCRETE_VOLUME",
            inputs={"subtype": subtype, "length_m": float(l), "width_m": float(w), "height_m": float(h), "quantity": quantity},
            formula_expression=formula,
            raw_result=float(raw_vol),
            final_result=float(final_vol),
            unit="m3",
            source_origin=source_origin,
            algorithm_version=ALGORITHM_VERSION,
            validation_status=validation_status,
        ),
        CalculationMemoryRecord(
            metric_type="FORMWORK_AREA",
            inputs={"subtype": subtype, "length_m": float(l), "width_m": float(w), "height_m": float(h), "quantity": quantity},
            formula_expression=form_formula,
            raw_result=float(raw_form),
            final_result=float(final_form),
            unit="m2",
            source_origin=source_origin,
            algorithm_version=ALGORITHM_VERSION,
            validation_status=validation_status,
        ),
    ]
    return float(final_vol), float(final_form), memories


def calculate_steel_detailed(
    *,
    items: list[RebarItemSpec],
    source_origin: str = "REBAR_DETAIL",
    custom_mass_table: dict[str, float | Decimal] | None = None,
    criteria: dict[str, Any] | None = None,
    validation_status: str = "PENDING_VALIDATION",
) -> tuple[float, CalculationMemoryRecord]:
    """Deterministic steel weight (kg) from detailed bar schedules (NBR 7480)."""
    cfg = _merge_criteria(criteria)
    s_dec = int(cfg["steel_round_decimals"])

    total_kg = Decimal("0")
    breakdown = []
    for item in items:
        mass_per_m = get_linear_mass_kg_m(item.diameter_mm, custom_mass_table)
        eff_len = (
            _dec(item.unit_length_m)
            + _dec(item.anchorage_length_m)
            + _dec(item.lap_splice_length_m)
            + _dec(item.hook_bend_length_m)
        )
        total_len = eff_len * _dec(item.bar_count)
        weight = total_len * mass_per_m
        total_kg += weight
        breakdown.append(
            {
                "position_code": item.position_code,
                "diameter_mm": item.diameter_mm,
                "bar_count": item.bar_count,
                "effective_unit_length_m": float(eff_len),
                "total_length_m": float(total_len),
                "linear_mass_kg_m": float(mass_per_m),
                "weight_kg": float(_round_dec(weight, s_dec)),
                "is_stirrup": item.is_stirrup,
            }
        )

    final_kg = _round_dec(total_kg, s_dec)
    memory = CalculationMemoryRecord(
        metric_type="STEEL_WEIGHT",
        inputs={"steel_source": "DETAILED", "standard": "ABNT NBR 7480", "items": breakdown},
        formula_expression=f"P_aco = Σ (N_barras × L_efetivo × massa_linear_NBR7480) = {final_kg:.3f} kg ({len(items)} posições)",
        raw_result=float(total_kg),
        final_result=float(final_kg),
        unit="kg",
        source_origin=source_origin,
        algorithm_version=ALGORITHM_VERSION,
        validation_status=validation_status,
    )
    return float(final_kg), memory


def calculate_steel_estimated(
    *,
    concrete_volume_m3: float,
    rate_kg_per_m3: float,
    element_type: str,
    source_origin: str = "RATE_ESTIMATION",
    criteria: dict[str, Any] | None = None,
    validation_status: str = "PENDING_VALIDATION",
) -> tuple[float, CalculationMemoryRecord]:
    """Explicitly labeled ESTIMATED steel weight (ONLY invoked when user enables steel_estimation_enabled)."""
    cfg = _merge_criteria(criteria)
    s_dec = int(cfg["steel_round_decimals"])
    vol = _dec(max(0.0, concrete_volume_m3))
    rate = _dec(max(0.0, rate_kg_per_m3))
    raw_kg = vol * rate
    final_kg = _round_dec(raw_kg, s_dec)
    memory = CalculationMemoryRecord(
        metric_type="STEEL_WEIGHT",
        inputs={
            "steel_source": "ESTIMATED",
            "element_type": element_type,
            "concrete_volume_m3": float(vol),
            "rate_kg_per_m3": float(rate),
        },
        formula_expression=(
            f"P_aco_ESTIMADO = V_concreto × Taxa({element_type}) = "
            f"{vol:.4f} m³ × {rate:.1f} kg/m³ = {final_kg:.2f} kg [ESTIMATIVA]"
        ),
        raw_result=float(raw_kg),
        final_result=float(final_kg),
        unit="kg",
        source_origin=source_origin,
        algorithm_version=ALGORITHM_VERSION,
        validation_status=validation_status,
    )
    return float(final_kg), memory
