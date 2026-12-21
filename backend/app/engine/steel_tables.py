"""Configurable ABNT NBR 7480 rebar linear mass tables and deterministic steel calculations."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


# Official ABNT NBR 7480 nominal linear mass (kg/m) by diameter (mm)
NBR_7480_LINEAR_MASS_KG_M: dict[str, Decimal] = {
    "4.2": Decimal("0.109"),
    "5.0": Decimal("0.154"),
    "6.3": Decimal("0.245"),
    "8.0": Decimal("0.395"),
    "10.0": Decimal("0.617"),
    "12.5": Decimal("0.963"),
    "16.0": Decimal("1.578"),
    "20.0": Decimal("2.466"),
    "22.0": Decimal("2.984"),
    "25.0": Decimal("3.853"),
    "32.0": Decimal("6.313"),
    "40.0": Decimal("9.865"),
}


@dataclass(frozen=True)
class RebarItemSpec:
    position_code: str
    diameter_mm: float
    bar_count: int
    unit_length_m: float
    anchorage_length_m: float = 0.0
    lap_splice_length_m: float = 0.0
    hook_bend_length_m: float = 0.0
    is_stirrup: bool = False
    spacing_m: float | None = None


def get_linear_mass_kg_m(
    diameter_mm: float,
    custom_table: dict[str, float | Decimal] | None = None,
) -> Decimal:
    """Return exact linear mass (kg/m) from NBR 7480 table or custom table."""
    key = f"{diameter_mm:.1f}"
    if custom_table and key in custom_table:
        return Decimal(str(custom_table[key]))
    if key in NBR_7480_LINEAR_MASS_KG_M:
        return NBR_7480_LINEAR_MASS_KG_M[key]
    # Fallback physics formula only for non-standard nominal diameters: rho_steel=7850 kg/m³
    d_m = Decimal(str(diameter_mm)) / Decimal("1000")
    pi = Decimal("3.141592653589793")
    area_m2 = pi * d_m * d_m / Decimal("4")
    return (area_m2 * Decimal("7850")).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
