"""Deterministic CAD unit conversion and $INSUNITS resolution."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import statistics


# AutoCAD DXF $INSUNITS header codes -> canonical unit key
INSUNITS_MAP: dict[int, str] = {
    0: "unitless",
    1: "in",
    2: "ft",
    4: "mm",
    5: "cm",
    6: "m",
    14: "dm",
}

UNIT_TO_METERS: dict[str, Decimal] = {
    "mm": Decimal("0.001"),
    "cm": Decimal("0.01"),
    "dm": Decimal("0.1"),
    "m": Decimal("1.0"),
    "in": Decimal("0.0254"),
    "ft": Decimal("0.3048"),
}

UNIT_LABELS_PT: dict[str, str] = {
    "mm": "Milímetros (mm)",
    "cm": "Centímetros (cm)",
    "dm": "Decímetros (dm)",
    "m": "Metros (m)",
    "in": "Polegadas (in)",
    "ft": "Pés (ft)",
    "unitless": "Sem unidade definida ($INSUNITS=0)",
}


@dataclass(frozen=True)
class UnitResolution:
    detected_unit: str
    effective_unit: str
    to_meters_factor: float
    scale_factor: float
    is_inferred: bool
    is_overridden: bool
    notes: str


def normalize_unit_name(unit: str | None) -> str | None:
    if not unit:
        return None
    cleaned = unit.strip().lower()
    aliases = {
        "millimeters": "mm",
        "milimetros": "mm",
        "mm": "mm",
        "centimeters": "cm",
        "centimetros": "cm",
        "cm": "cm",
        "decimeters": "dm",
        "dm": "dm",
        "meters": "m",
        "metros": "m",
        "m": "m",
        "inches": "in",
        "in": "in",
        "feet": "ft",
        "ft": "ft",
    }
    return aliases.get(cleaned)


def convert_to_meters(value: float, unit: str, scale: float = 1.0) -> Decimal:
    unit_key = normalize_unit_name(unit)
    if not unit_key or unit_key not in UNIT_TO_METERS:
        raise ValueError(f"Unsupported CAD unit: {unit}")
    return Decimal(str(value)) * UNIT_TO_METERS[unit_key] * Decimal(str(scale))


def resolve_drawing_units(
    insunits_code: int | None,
    candidate_raw_extents: list[float],
    unit_override: str | None = None,
    scale_override: float | None = None,
) -> UnitResolution:
    """Resolve drawing units deterministically with full audit transparency.

    Never silently hides an undefined ($INSUNITS=0) drawing: flags `is_inferred=True`
    so the Technical Auditor records a formal finding requiring validation.
    """
    scale = float(scale_override) if scale_override and scale_override > 0 else 1.0
    detected = INSUNITS_MAP.get(insunits_code if insunits_code is not None else 0, "unitless")

    override_key = normalize_unit_name(unit_override)
    if override_key and override_key in UNIT_TO_METERS:
        factor = float(UNIT_TO_METERS[override_key]) * scale
        return UnitResolution(
            detected_unit=detected,
            effective_unit=override_key,
            to_meters_factor=factor,
            scale_factor=scale,
            is_inferred=False,
            is_overridden=True,
            notes=f"Unidade definida explicitamente pelo engenheiro ({override_key}, escala {scale}).",
        )

    if detected in UNIT_TO_METERS:
        factor = float(UNIT_TO_METERS[detected]) * scale
        return UnitResolution(
            detected_unit=detected,
            effective_unit=detected,
            to_meters_factor=factor,
            scale_factor=scale,
            is_inferred=False,
            is_overridden=False,
            notes=f"Unidade lida diretamente do cabeçalho DXF ($INSUNITS={insunits_code} → {detected}).",
        )

    # Drawing is unitless ($INSUNITS=0): infer best engineering hypothesis ONLY for preview & audit flag
    inferred_unit = "m"
    if candidate_raw_extents:
        median_side = statistics.median(candidate_raw_extents)
        if median_side >= 100.0:
            inferred_unit = "mm"
        elif median_side >= 10.0:
            inferred_unit = "cm"
        else:
            inferred_unit = "m"

    factor = float(UNIT_TO_METERS[inferred_unit]) * scale
    return UnitResolution(
        detected_unit="unitless",
        effective_unit=inferred_unit,
        to_meters_factor=factor,
        scale_factor=scale,
        is_inferred=True,
        is_overridden=False,
        notes=(
            f"Arquivo DXF sem unidade definida ($INSUNITS=0). Hipótese provisória '{inferred_unit}' "
            f"baseada em estatística geométrica — validação obrigatória pelo engenheiro."
        ),
    )
