"""Deterministic Rebar / Steel Schedule & Callout Extractor — ABNT NBR 7480 (Sprint E3).

Extracts real detailed steel quantitativos from CAD drawings without fabricating numbers:
1. Tabular Bar Summaries / Quadros de Aço (TQS / Eberick / CYPECAD):
   Reads Y-aligned rows containing steel grade (CA-50 / CA-60), nominal diameter (mm),
   total length (m), and optional printed weight (kg), then deterministically computes
   weight using `NBR_7480_LINEAR_MASS_KG_M` and cross-checks printed vs computed mass.
2. Inline Structural Rebar Callouts:
   Parses standard Brazilian notation like `12 N1 Ø12.5 C=420`, `20 N3 ø6.3 c/15 C=148`,
   `4Ø16 C=600` (detecting stirrups via `c/` or `EST`) and attaches detailed steel items
   to their matching structural element by spatial proximity or element header tag!
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from shapely.geometry import Point

from app.engine.dxf_parser import DxfParseResult, ExtractedText
from app.engine.steel_tables import NBR_7480_LINEAR_MASS_KG_M, RebarItemSpec, get_linear_mass_kg_m


# Standard NBR 7480 diameters (mm)
_VALID_DIAMETERS_MM = {float(k) for k in NBR_7480_LINEAR_MASS_KG_M.keys()}

# Inline callout patterns: e.g. "12 N1 Ø12.5 C=420", "20 N3 Ø6.3 c/15 C=148", "4 Ø16 C=6.20m"
_REBAR_CALLOUT_RE = re.compile(
    r"(?<!\d)(\d{1,4})\s*"
    r"(?:(N\d{1,3}|P\d{1,3}|POS\.?\d{1,3})\s+)?"
    r"(?:Ø|ø|FI|BIT\.?)\s*(\d+(?:[.,]\d+)?)"
    r"(?:\s*(?:c/|@|A\s+CADA)\s*(\d+(?:[.,]\d+)?))?"
    r"\s*(?:C|L)\s*=\s*(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?",
    re.IGNORECASE,
)

# Schedule table header/row patterns
_STEEL_GRADE_RE = re.compile(r"\b(CA[- ]?(?:50|60|25))\b", re.IGNORECASE)
_TABLE_TITLE_RE = re.compile(r"(?:RESUMO\s+DE\s+A[ÇC]O|QUADRO\s+DE\s+A[ÇC]O|TABELA\s+DE\s+A[ÇC]O|RELA[ÇC][ÃA]O\s+DE\s+A[ÇC]O|FERRAGEM)", re.IGNORECASE)
_NUM_TOKEN_RE = re.compile(r"^\d+(?:[.,]\d+)?$")


@dataclass
class ExtractedRebarScheduleRow:
    steel_grade: str  # CA-50 | CA-60
    diameter_mm: float
    total_length_m: float
    computed_weight_kg: float
    printed_weight_kg: float | None
    mass_discrepancy_pct: float | None
    source_layer: str
    raw_row_text: str


@dataclass
class ExtractedElementRebar:
    element_tag: str | None
    position_m: tuple[float, float]
    items: list[RebarItemSpec] = field(default_factory=list)
    raw_texts: list[str] = field(default_factory=list)
    source_layer: str = "0"


@dataclass
class RebarExtractionResult:
    schedule_rows: list[ExtractedRebarScheduleRow] = field(default_factory=list)
    element_callouts: list[ExtractedElementRebar] = field(default_factory=list)
    total_schedule_weight_kg: float = 0.0
    total_callouts_weight_kg: float = 0.0
    table_anchor_position_m: tuple[float, float] | None = None
    has_detailed_steel: bool = False


def _parse_num(s: str) -> float:
    return float(s.replace(",", "."))


def _normalize_length_m(val: float, unit: str | None) -> float:
    u = (unit or "").lower()
    if u == "mm" or (not u and val >= 1500.0):
        return round(val / 1000.0, 4)
    if u == "cm" or (not u and val >= 20.0):
        return round(val / 100.0, 4)
    return round(val, 4)


def _match_standard_diameter(val: float) -> float | None:
    """Match a parsed diameter value (mm) against NBR 7480 standard nominal diameters."""
    for std in _VALID_DIAMETERS_MM:
        if abs(val - std) <= 0.15:
            return std
    return None


def _extract_schedule_tables(texts: list[ExtractedText]) -> tuple[list[ExtractedRebarScheduleRow], tuple[float, float] | None]:
    """Detect and parse Y-aligned tabular steel summary tables (Resumo / Quadro de Aço)."""
    # Find texts containing steel grades (CA-50, CA-60)
    grade_texts = [t for t in texts if _STEEL_GRADE_RE.search(t.text)]
    if not grade_texts:
        return [], None

    # Check if there is a table title nearby or at least 2 aligned CA-50/CA-60 rows
    title_pts = [Point(t.position_m) for t in texts if _TABLE_TITLE_RE.search(t.text)]
    if len(grade_texts) < 2 and not title_pts:
        return [], None

    rows: list[ExtractedRebarScheduleRow] = []
    anchor: tuple[float, float] | None = None

    for gt in grade_texts:
        gy = gt.position_m[1]
        gx = gt.position_m[0]
        row_tol_y = max(0.08, (gt.height_m or 0.15) * 0.9)

        # Collect tokens on the same horizontal row within X in [gx - 1.0, gx + 14.0]
        row_tokens = [
            t
            for t in texts
            if abs(t.position_m[1] - gy) <= row_tol_y and (gx - 1.0) <= t.position_m[0] <= (gx + 14.0)
        ]
        row_tokens.sort(key=lambda t: t.position_m[0])
        joined = " ".join(t.text for t in row_tokens)

        m_grade = _STEEL_GRADE_RE.search(joined)
        if not m_grade:
            continue
        grade = m_grade.group(1).upper().replace(" ", "")
        if not "-" in grade:
            grade = f"{grade[:2]}-{grade[2:]}"

        # Extract numeric tokens to the right of the grade token (typical TQS/Eberick order: Ø mm | Comp m | Peso kg)
        after_grade_nums: list[float] = []
        seen_grade = False
        for tok in row_tokens:
            if tok is gt or _STEEL_GRADE_RE.search(tok.text):
                seen_grade = True
                # Also extract numbers inside the same text cell after CA-50 (e.g. "CA-50 10.0 420.5 259.4")
                rest = _STEEL_GRADE_RE.sub(" ", tok.text)
                for part in re.findall(r"\d+(?:[.,]\d+)?", rest):
                    after_grade_nums.append(_parse_num(part))
                continue
            if not seen_grade:
                continue
            cleaned_tok = tok.text.replace("Ø", "").replace("ø", "").replace("mm", "").replace("kg", "").replace("m", "").strip()
            if _NUM_TOKEN_RE.match(cleaned_tok):
                after_grade_nums.append(_parse_num(cleaned_tok))

        if len(after_grade_nums) < 2:
            continue

        diam = _match_standard_diameter(after_grade_nums[0])
        if diam is None:
            continue

        total_len_m = after_grade_nums[1]
        if total_len_m <= 0 or total_len_m > 500000:
            continue

        printed_kg = after_grade_nums[2] if len(after_grade_nums) >= 3 else None
        mass_per_m = float(get_linear_mass_kg_m(diam))
        computed_kg = round(total_len_m * mass_per_m, 3)

        disc_pct: float | None = None
        if printed_kg is not None and printed_kg > 0 and computed_kg > 0:
            disc_pct = round(abs(printed_kg - computed_kg) / computed_kg * 100.0, 2)

        if anchor is None:
            anchor = gt.position_m

        rows.append(
            ExtractedRebarScheduleRow(
                steel_grade=grade,
                diameter_mm=diam,
                total_length_m=round(total_len_m, 3),
                computed_weight_kg=computed_kg,
                printed_weight_kg=round(printed_kg, 3) if printed_kg is not None else None,
                mass_discrepancy_pct=disc_pct,
                source_layer=gt.layer,
                raw_row_text=joined,
            )
        )

    return rows, anchor


def extract_rebar_from_dxf(
    parse_result: DxfParseResult,
    *,
    element_anchors: list[tuple[str, tuple[float, float]]] | None = None,
) -> RebarExtractionResult:
    """Extract detailed NBR 7480 steel schedules and inline rebar callouts from parsed DXF texts."""
    texts = parse_result.texts
    if not texts:
        return RebarExtractionResult()

    # 1. Tabular Bar Schedules (Resumo / Quadro de Aço)
    schedule_rows, table_anchor = _extract_schedule_tables(texts)
    total_sched_kg = round(sum(r.computed_weight_kg for r in schedule_rows), 3)

    # 2. Inline Rebar Callouts (e.g. "12 N1 Ø12.5 C=420", "20 N3 Ø6.3 c/15 C=148")
    anchors = element_anchors or []
    callouts_by_owner: dict[str, ExtractedElementRebar] = {}
    total_callouts_kg = 0.0
    pos_seq = 0

    for txt in texts:
        for m in _REBAR_CALLOUT_RE.finditer(txt.text):
            bar_count = int(m.group(1))
            if bar_count <= 0 or bar_count > 10000:
                continue
            pos_code = (m.group(2) or "").upper()
            raw_diam = _parse_num(m.group(3))
            diam = _match_standard_diameter(raw_diam)
            if diam is None:
                continue
            spacing_str = m.group(4)
            spacing_m = _normalize_length_m(_parse_num(spacing_str), None) if spacing_str else None
            unit_len_m = _normalize_length_m(_parse_num(m.group(5)), m.group(6))
            if unit_len_m <= 0.05 or unit_len_m > 30.0:
                continue

            pos_seq += 1
            if not pos_code:
                pos_code = f"N{pos_seq}"

            is_stirrup = bool(spacing_m is not None and diam <= 8.0) or ("EST" in txt.text.upper())
            spec = RebarItemSpec(
                position_code=pos_code,
                diameter_mm=diam,
                bar_count=bar_count,
                unit_length_m=unit_len_m,
                is_stirrup=is_stirrup,
                spacing_m=spacing_m,
            )
            w_kg = float(get_linear_mass_kg_m(diam)) * unit_len_m * bar_count
            total_callouts_kg += w_kg

            # Attach to nearest recognized structural element within 3.0m if available
            owner_tag: str | None = None
            if anchors:
                tpt = Point(txt.position_m)
                best = min(
                    ((tpt.distance(Point(apos)), atag) for atag, apos in anchors),
                    key=lambda x: x[0],
                    default=(999.0, None),
                )
                if best[0] <= 3.0:
                    owner_tag = best[1]

            key = owner_tag or f"__DETALHE_{txt.layer}"
            bucket = callouts_by_owner.get(key)
            if bucket is None:
                bucket = ExtractedElementRebar(
                    element_tag=owner_tag,
                    position_m=txt.position_m,
                    source_layer=txt.layer,
                )
                callouts_by_owner[key] = bucket
            bucket.items.append(spec)
            bucket.raw_texts.append(txt.text)

    callouts_list = list(callouts_by_owner.values())
    has_steel = bool(schedule_rows or callouts_list)

    return RebarExtractionResult(
        schedule_rows=schedule_rows,
        element_callouts=callouts_list,
        total_schedule_weight_kg=total_sched_kg,
        total_callouts_weight_kg=round(total_callouts_kg, 3),
        table_anchor_position_m=table_anchor,
        has_detailed_steel=has_steel,
    )
