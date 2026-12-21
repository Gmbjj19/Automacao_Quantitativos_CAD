"""High-Performance Deterministic Structural Pillar Recognizer (v2.0).

Upgrades over v1.1:
- Order-independent merging of touching TQS Layer 3 (SEGUE) + Layer 4 (MORRE)
  section-reduction polygons BEFORE text matching (eliminates duplicate geometry
  and section mismatch artifacts regardless of DXF entity order).
- Margin detail viewport exclusion via `parse_result.excluded_detail_handles`.
- Expanded Brazilian structural pillar tag taxonomy (P, PIL, PT, PC, PA, PB, PE, PM).
- Global 1-to-1 Minimum-Cost Bipartite Assignment (Hungarian) for Tag <-> Pillar
  and Section Dimension <-> Pillar with LEADER callout tracing.
- Strict layer hygiene in TQS (never borrows architectural Layer 99 dimensions).
- Explainable calibrated multi-factor confidence breakdown.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any

from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

from app.engine.bipartite import solve_bipartite_matching
from app.engine.dxf_parser import (
    DxfParseResult,
    ExtractedLeader,
    ExtractedText,
    TQS_PILLAR_LAYER_CONTINUITY,
    is_pillar_layer,
    norm_tqs_layer,
)
from app.models.project import DEFAULT_MEASUREMENT_CRITERIA


_PILLAR_TAG_RE = re.compile(r"\b(P(?:IL|[TCEABM])?[-_ ]?\d{1,4}[A-Z]?)\b", re.IGNORECASE)
_DETAIL_TEXT_RE = re.compile(r"(?:\bDET\.?|\bBLOCO\s+PARA\b|\bCORTE\b|\bAMPLIA[ÇC][ÃA]O\b)", re.IGNORECASE)
_RECT_DIM_RE = re.compile(r"(?<!\d)(\d+(?:[.,]\d+)?)\s*[xX×/]\s*(\d+(?:[.,]\d+)?)(?!\d)")
_DIAM_DIM_RE = re.compile(r"(?:Ø|ø|D=|DIAM\.?\s*)(\d+(?:[.,]\d+)?)", re.IGNORECASE)
_HEIGHT_RE = re.compile(r"\bH\s*=\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?\b", re.IGNORECASE)


@dataclass
class RecognizedPillar:
    temp_id: str
    tag: str | None
    raw_tag_text: str | None
    subtype: str  # RECTANGULAR | CIRCULAR | L_SHAPED | POLYGONAL
    continuity: str  # NASCE | SEGUE | MORRE | INDEFINIDO
    width_m: float | None
    length_m: float | None
    diameter_m: float | None
    height_m: float | None
    height_source: str | None
    section_area_m2: float
    perimeter_m: float
    level_start_m: float | None
    level_end_m: float | None
    source_layer: str
    source_handle: str
    confidence_score: float
    polygon_m: Polygon
    geometry_json: dict[str, Any]
    declared_dims_m: dict[str, float] = field(default_factory=dict)
    raw_metadata: dict[str, Any] = field(default_factory=dict)
    had_geometry_repair: bool = False


@dataclass
class _PillarCandidate:
    idx: int
    polygon_m: Polygon
    is_circle: bool
    circle_center: tuple[float, float] | None
    circle_radius: float | None
    subtype: str
    continuity: str
    width_m: float | None
    length_m: float | None
    diameter_m: float | None
    section_area_m2: float
    perimeter_m: float
    source_layer: str
    source_handle: str
    on_pillar_layer: bool
    source_entity_type: str
    had_geometry_repair: bool
    section_reduction_merged: bool = False
    merged_parts_count: int = 1


def _normalize_tag(raw_tag: str) -> str:
    cleaned = raw_tag.upper().replace(" ", "").replace("-", "").replace("_", "")
    cleaned = re.sub(r"^PIL", "P", cleaned)
    match = re.match(r"^(P[TCEABM]?)(\d+)([A-Z]?)$", cleaned)
    if match:
        prefix = match.group(1)
        num = int(match.group(2))
        suffix = match.group(3)
        return f"{prefix}{num:02d}{suffix}"
    return cleaned


def _parse_number(num_str: str) -> float:
    return float(num_str.replace(",", "."))


def _normalize_declared_dim_to_m(val: float) -> float:
    if val >= 500.0:
        return round(val / 1000.0, 4)
    if val >= 5.0:
        return round(val / 100.0, 4)
    return round(val, 4)


def _classify_polygon(poly: Polygon) -> tuple[str, float | None, float | None, float | None]:
    area = float(poly.area)
    perim = float(poly.length)
    if area <= 0 or perim <= 0:
        return "POLYGONAL", None, None, None

    circularity = (4.0 * math.pi * area) / (perim * perim)
    if circularity >= 0.96:
        diameter = round(2.0 * math.sqrt(area / math.pi), 4)
        return "CIRCULAR", None, None, diameter

    mrr = poly.minimum_rotated_rectangle
    mrr_area = float(mrr.area) if mrr and not mrr.is_empty else 0.0
    fill_ratio = (area / mrr_area) if mrr_area > 0 else 0.0

    mrr_coords = list(mrr.exterior.coords)
    side1 = math.hypot(mrr_coords[1][0] - mrr_coords[0][0], mrr_coords[1][1] - mrr_coords[0][1])
    side2 = math.hypot(mrr_coords[2][0] - mrr_coords[1][0], mrr_coords[2][1] - mrr_coords[1][1])
    w = round(min(side1, side2), 4)
    l = round(max(side1, side2), 4)

    simplified = poly.simplify(0.005, preserve_topology=True)
    vertex_count = max(0, len(list(simplified.exterior.coords)) - 1)

    if fill_ratio >= 0.96 and vertex_count == 4:
        return "RECTANGULAR", w, l, None

    if vertex_count == 6 and 0.35 <= fill_ratio < 0.96:
        return "L_SHAPED", w, l, None

    return "POLYGONAL", w, l, None


def _merge_tqs_section_reductions_candidates(candidates: list[_PillarCandidate]) -> list[_PillarCandidate]:
    """Order-independent merge of touching TQS Layer 3 (SEGUE) + Layer 4 (MORRE) parts into 1 column."""
    if len(candidates) <= 1:
        return candidates

    polys = [c.polygon_m for c in candidates]
    tree = STRtree(polys)

    # Pass 1: find all SEGUE -> touching MORRE partners regardless of iteration order
    merge_map: dict[int, list[int]] = {}
    absorbed: set[int] = set()

    for i, c in enumerate(candidates):
        if c.continuity != "SEGUE" or c.is_circle:
            continue
        partners: list[int] = []
        for j_raw in tree.query(c.polygon_m.buffer(0.04)):
            j = int(j_raw)
            if j == i or j in absorbed:
                continue
            other = candidates[j]
            if other.continuity != "MORRE" or other.is_circle:
                continue
            # Touching (sharing an edge/shoulder) without overlapping interior (overlap would be MORRE+NASCE)
            dist = float(c.polygon_m.distance(other.polygon_m))
            if dist <= 0.03:
                inter_area = float(c.polygon_m.intersection(other.polygon_m).area)
                min_area = min(c.section_area_m2, other.section_area_m2)
                if min_area > 0 and (inter_area / min_area) < 0.25:
                    partners.append(j)
        if partners:
            parts = [c.polygon_m] + [candidates[j].polygon_m for j in partners]
            unified = unary_union(parts)
            if isinstance(unified, Polygon) and unified.is_valid and unified.area > 1e-5:
                merge_map[i] = partners
                for j in partners:
                    absorbed.add(j)

    # Pass 2: build unified list cleanly skipping every absorbed MORRE index
    result: list[_PillarCandidate] = []
    for i, c in enumerate(candidates):
        if i in absorbed:
            continue
        if i in merge_map:
            partners = merge_map[i]
            parts = [c.polygon_m] + [candidates[j].polygon_m for j in partners]
            unified = unary_union(parts)
            subtype, w, l, diam = _classify_polygon(unified)
            merged_handles = "+".join([c.source_handle] + [candidates[j].source_handle for j in partners])
            result.append(
                _PillarCandidate(
                    idx=len(result),
                    polygon_m=unified,
                    is_circle=False,
                    circle_center=None,
                    circle_radius=None,
                    subtype=subtype,
                    continuity="SEGUE",
                    width_m=w,
                    length_m=l,
                    diameter_m=diam,
                    section_area_m2=round(float(unified.area), 6),
                    perimeter_m=round(float(unified.length), 6),
                    source_layer=f"{c.source_layer}+4",
                    source_handle=merged_handles,
                    on_pillar_layer=True,
                    source_entity_type=c.source_entity_type,
                    had_geometry_repair=c.had_geometry_repair,
                    section_reduction_merged=True,
                    merged_parts_count=1 + len(partners),
                )
            )
        else:
            c.idx = len(result)
            result.append(c)

    return result


def _build_leader_links(
    candidates: list[_PillarCandidate],
    texts: list[ExtractedText],
    leaders: list[ExtractedLeader],
) -> set[tuple[int, int]]:
    """Map `(candidate_idx, text_idx)` pairs explicitly connected by CAD LEADER/callout lines."""
    if not candidates or not texts or not leaders:
        return set()

    cand_polys = [c.polygon_m for c in candidates]
    cand_tree = STRtree(cand_polys)
    txt_pts = [Point(t.position_m[0], t.position_m[1]) for t in texts]
    txt_tree = STRtree(txt_pts)

    links: set[tuple[int, int]] = set()
    for ldr in leaders:
        p_start = Point(ldr.start_m[0], ldr.start_m[1])
        p_end = Point(ldr.end_m[0], ldr.end_m[1])

        # Try both orientations (start->pillar, end->text) and (end->pillar, start->text)
        for p_geom, p_txt in ((p_start, p_end), (p_end, p_start)):
            c_hits = [
                int(ci)
                for ci in cand_tree.query(p_geom.buffer(0.35))
                if cand_polys[int(ci)].distance(p_geom) <= 0.35
            ]
            if not c_hits:
                continue
            t_hits = [
                int(ti)
                for ti in txt_tree.query(p_txt.buffer(0.75))
                if txt_pts[int(ti)].distance(p_txt) <= 0.75
            ]
            if not t_hits:
                continue
            best_c = min(c_hits, key=lambda ci: cand_polys[ci].distance(p_geom))
            for ti in t_hits:
                links.add((best_c, ti))
    return links


def _extract_declared_dims(text_str: str) -> dict[str, float]:
    dims: dict[str, float] = {}
    dm = _DIAM_DIM_RE.search(text_str)
    if dm:
        val = _normalize_declared_dim_to_m(_parse_number(dm.group(1)))
        if 0.08 <= val <= 4.0:
            dims["diameter_m"] = val
            return dims
    rm = _RECT_DIM_RE.search(text_str)
    if rm:
        d1 = _normalize_declared_dim_to_m(_parse_number(rm.group(1)))
        d2 = _normalize_declared_dim_to_m(_parse_number(rm.group(2)))
        if 0.08 <= min(d1, d2) <= 5.0 and 0.08 <= max(d1, d2) <= 12.0:
            dims["width_m"] = min(d1, d2)
            dims["length_m"] = max(d1, d2)
    return dims


def _extract_inline_height(text_str: str) -> float | None:
    hm = _HEIGHT_RE.search(text_str)
    if not hm:
        return None
    hv = _parse_number(hm.group(1))
    unit = (hm.group(2) or "").lower()
    if unit == "mm" or (not unit and hv >= 1000):
        return round(hv / 1000.0, 4)
    if unit == "cm" or (not unit and hv >= 50):
        return round(hv / 100.0, 4)
    if hv >= 1.5:
        return round(hv, 4)
    return None


def _extract_continuity_word(text_str: str) -> str | None:
    upper = text_str.upper()
    if "NASCE" in upper or "(N)" in upper or re.search(r"\bNAS\.?\b", upper):
        return "NASCE"
    if "MORRE" in upper or "(M)" in upper or re.search(r"\bMOR\.?\b", upper):
        return "MORRE"
    if "SEGUE" in upper or "(S)" in upper or re.search(r"\bSEG\.?\b", upper):
        return "SEGUE"
    return None


def recognize_pillars(
    parse_result: DxfParseResult,
    *,
    default_height_m: float | None = None,
    level_start_m: float | None = None,
    level_end_m: float | None = None,
    criteria: dict[str, Any] | None = None,
) -> list[RecognizedPillar]:
    """Recognize structural pillars deterministically with global bipartite matching & leader tracing."""
    cfg = dict(DEFAULT_MEASUREMENT_CRITERIA)
    if criteria:
        cfg.update(criteria)

    is_tqs = parse_result.is_tqs_convention
    cad_profile = parse_result.cad_profile
    excluded_handles = parse_result.excluded_detail_handles or set()
    min_side = float(cfg.get("min_pillar_side_m", 0.10))
    max_side_filter = float(cfg.get("max_pillar_side_m", 4.0)) * 3.5

    eff_level_start = level_start_m if level_start_m is not None else parse_result.detected_floor_elevation_m
    resolved_floor_height = default_height_m
    height_source_default = "FLOOR_OR_UPLOAD_CONFIG" if default_height_m else None
    if resolved_floor_height is None and level_start_m is not None and level_end_m is not None:
        diff = round(level_end_m - level_start_m, 4)
        if diff > 0:
            resolved_floor_height = diff
            height_source_default = "FLOOR_ELEVATION_DELTA"

    # 1. Gather geometric pillar candidates (excluding isolated margin detail viewports!)
    candidates: list[_PillarCandidate] = []

    for ext_poly in parse_result.polygons:
        if ext_poly.handle in excluded_handles:
            continue
        poly = ext_poly.polygon_m
        if poly.is_empty or poly.area <= 1e-5:
            continue
        minx, miny, maxx, maxy = poly.bounds
        span_x, span_y = maxx - minx, maxy - miny
        on_pillar_layer = cad_profile.is_pillar_layer(ext_poly.layer)

        if is_tqs and not on_pillar_layer:
            continue
        if not on_pillar_layer and (span_x > max_side_filter or span_y > max_side_filter or max(span_x, span_y) < min_side * 0.6):
            continue

        subtype, w, l, diam = _classify_polygon(poly)
        default_cont = (
            TQS_PILLAR_LAYER_CONTINUITY.get(norm_tqs_layer(ext_poly.layer), "INDEFINIDO")
            if is_tqs
            else "INDEFINIDO"
        )
        candidates.append(
            _PillarCandidate(
                idx=len(candidates),
                polygon_m=poly,
                is_circle=False,
                circle_center=None,
                circle_radius=None,
                subtype=subtype,
                continuity=default_cont,
                width_m=w,
                length_m=l,
                diameter_m=diam,
                section_area_m2=round(float(poly.area), 6),
                perimeter_m=round(float(poly.length), 6),
                source_layer=ext_poly.layer,
                source_handle=ext_poly.handle,
                on_pillar_layer=on_pillar_layer,
                source_entity_type=ext_poly.source_entity_type,
                had_geometry_repair=not ext_poly.is_valid,
            )
        )

    for ext_circle in parse_result.circles:
        if ext_circle.handle in excluded_handles:
            continue
        diam = round(2.0 * ext_circle.radius_m, 4)
        on_pillar_layer = cad_profile.is_pillar_layer(ext_circle.layer)
        if is_tqs and not on_pillar_layer:
            continue
        if not on_pillar_layer and (diam < min_side * 0.7 or diam > max_side_filter):
            continue
        if diam < 0.05:
            continue
        circle_poly = Point(ext_circle.center_m[0], ext_circle.center_m[1]).buffer(
            ext_circle.radius_m, quad_segs=32
        )
        default_cont = (
            TQS_PILLAR_LAYER_CONTINUITY.get(norm_tqs_layer(ext_circle.layer), "INDEFINIDO")
            if is_tqs
            else "INDEFINIDO"
        )
        candidates.append(
            _PillarCandidate(
                idx=len(candidates),
                polygon_m=circle_poly,
                is_circle=True,
                circle_center=ext_circle.center_m,
                circle_radius=ext_circle.radius_m,
                subtype="CIRCULAR",
                continuity=default_cont,
                width_m=None,
                length_m=None,
                diameter_m=diam,
                section_area_m2=round(math.pi * (ext_circle.radius_m ** 2), 6),
                perimeter_m=round(2.0 * math.pi * ext_circle.radius_m, 6),
                source_layer=ext_circle.layer,
                source_handle=ext_circle.handle,
                on_pillar_layer=on_pillar_layer,
                source_entity_type="CIRCLE",
                had_geometry_repair=False,
            )
        )

    if not candidates:
        return []

    # 2. Merge TQS section reductions (SEGUE + touching MORRE) BEFORE text assignment
    if is_tqs:
        candidates = _merge_tqs_section_reductions_candidates(candidates)

    # 3. Partition texts into clean Tag candidates and Section Dimension candidates
    all_texts = parse_result.texts
    tag_texts: list[tuple[int, str, str, ExtractedText, Point]] = []
    dim_texts: list[tuple[int, dict[str, float], ExtractedText, Point]] = []
    height_texts: list[tuple[int, float, ExtractedText, Point]] = []
    cont_texts: list[tuple[int, str, ExtractedText, Point]] = []

    for tidx, txt in enumerate(all_texts):
        if _DETAIL_TEXT_RE.search(txt.text):
            continue
        pt = Point(txt.position_m[0], txt.position_m[1])

        # Pillar tag texts
        pm = _PILLAR_TAG_RE.search(txt.text)
        if pm:
            # In TQS, prioritize Layer 9 (or pillar layers) and avoid Layer 8/10/11/13/99 non-pillar text noise
            if not is_tqs or txt.layer in ("9", "2", "3", "4", "12", "0") or is_pillar_layer(txt.layer, is_tqs):
                raw_t = pm.group(1)
                tag_texts.append((tidx, _normalize_tag(raw_t), raw_t, txt, pt))

        # Section dimension texts (strict TQS Layer 12 hygiene — never borrow Layer 99 architectural parking dims!)
        is_valid_dim_layer = (
            (txt.layer in ("12", "9", "2", "3", "4")) if is_tqs else (txt.layer not in ("11", "13"))
        )
        if is_valid_dim_layer:
            dims = _extract_declared_dims(txt.text)
            if dims:
                dim_texts.append((tidx, dims, txt, pt))

        # Inline pillar height texts (exclude slab Layer 13 and architectural Layer 99)
        if not (is_tqs and txt.layer in ("13", "99", "10", "11")):
            hv = _extract_inline_height(txt.text)
            if hv is not None:
                height_texts.append((tidx, hv, txt, pt))

        # Continuity words (for non-TQS named layers)
        if not is_tqs:
            cw = _extract_continuity_word(txt.text)
            if cw:
                cont_texts.append((tidx, cw, txt, pt))

    leader_links = _build_leader_links(candidates, all_texts, parse_result.leaders)

    # 4. Global 1-to-1 Optimal Bipartite Assignment: Pillar <-> Tag
    tag_pts = [x[4] for x in tag_texts]
    tag_tree = STRtree(tag_pts) if tag_pts else None
    tag_edges: list[tuple[int, int, float]] = []

    if tag_tree is not None:
        for ci, cand in enumerate(candidates):
            minx, miny, maxx, maxy = cand.polygon_m.bounds
            span = max(maxx - minx, maxy - miny)
            search_r = max(1.6, min(3.2, span * 2.2))
            qbox = box(minx - search_r, miny - search_r, maxx + search_r, maxy + search_r)
            for ti_local in tag_tree.query(qbox):
                ti_l = int(ti_local)
                tidx, _ntag, _rtag, txt, tpt = tag_texts[ti_l]
                dist = 0.0 if cand.polygon_m.contains(tpt) else float(cand.polygon_m.distance(tpt))
                has_ldr = (ci, tidx) in leader_links
                if dist > search_r and not has_ldr:
                    continue
                layer_bonus = -0.35 if (is_tqs and txt.layer == "9") else 0.0
                ldr_bonus = -1.20 if has_ldr else 0.0
                cost = dist + layer_bonus + ldr_bonus + 0.05 * float(cand.polygon_m.centroid.distance(tpt))
                tag_edges.append((ci, ti_l, cost))

            # Also add long-range leader edges up to 6.5m!
            for ti_l, (tidx, _ntag, _rtag, _txt, tpt) in enumerate(tag_texts):
                if (ci, tidx) in leader_links:
                    tag_edges.append((ci, ti_l, 0.05))

    assigned_tag_idx = solve_bipartite_matching(tag_edges, max_cost=3.6)

    # Map pillar -> tag info + allow co-located MORRE/NASCE transition pair (<= 0.90m) to inherit single shared tag
    cand_tag: dict[int, tuple[str, str, ExtractedText, Point, bool]] = {}
    for ci, ti_l in assigned_tag_idx.items():
        tidx, ntag, rtag, txt, tpt = tag_texts[ti_l]
        cand_tag[ci] = (ntag, rtag, txt, tpt, (ci, tidx) in leader_links)

    if len(candidates) > 1:
        cand_tree = STRtree([c.polygon_m for c in candidates])
        for ci, cand in enumerate(candidates):
            if ci in cand_tag or cand.continuity not in ("MORRE", "NASCE"):
                continue
            opp = "NASCE" if cand.continuity == "MORRE" else "MORRE"
            best_partner = None
            for pj_raw in cand_tree.query(cand.polygon_m.buffer(0.90)):
                pj = int(pj_raw)
                if pj == ci or pj not in cand_tag:
                    continue
                other = candidates[pj]
                if other.continuity != opp:
                    continue
                d = float(cand.polygon_m.distance(other.polygon_m))
                if d <= 0.90 and (best_partner is None or d < best_partner[0]):
                    best_partner = (d, pj)
            if best_partner is not None:
                ntag, rtag, txt, tpt, via_ldr = cand_tag[best_partner[1]]
                cand_tag[ci] = (ntag, rtag, txt, tpt, via_ldr)

    # 5. Global 1-to-1 Optimal Bipartite Assignment: Pillar <-> Section Dimension (with geometric compatibility!)
    dim_pts = [x[3] for x in dim_texts]
    dim_tree = STRtree(dim_pts) if dim_pts else None
    dim_edges: list[tuple[int, int, float]] = []

    if dim_tree is not None:
        for ci, cand in enumerate(candidates):
            minx, miny, maxx, maxy = cand.polygon_m.bounds
            span = max(maxx - minx, maxy - miny)
            search_r = max(1.9, min(3.4, span * 2.2))
            qbox = box(minx - search_r, miny - search_r, maxx + search_r, maxy + search_r)
            tag_pt = cand_tag[ci][3] if ci in cand_tag else None

            for di_local in dim_tree.query(qbox):
                di_l = int(di_local)
                tidx, dims, txt, dpt = dim_texts[di_l]
                dist = 0.0 if cand.polygon_m.contains(dpt) else float(cand.polygon_m.distance(dpt))
                has_ldr = (ci, tidx) in leader_links
                if dist > search_r and not has_ldr:
                    continue

                # Compute dimensional consistency bonus / penalty so transition pairs NEVER swap dims!
                dim_adj = 0.0
                if cand.subtype == "CIRCULAR" and "diameter_m" in dims and cand.diameter_m:
                    err = abs(cand.diameter_m - dims["diameter_m"])
                    dim_adj = -0.90 if err <= 0.03 else min(2.2, err * 4.0)
                elif cand.subtype == "RECTANGULAR" and "width_m" in dims and "length_m" in dims and cand.width_m and cand.length_m:
                    err = abs(cand.width_m - dims["width_m"]) + abs(cand.length_m - dims["length_m"])
                    dim_adj = -0.90 if err <= 0.04 else min(2.5, err * 3.5)
                elif "width_m" in dims and cand.subtype in ("L_SHAPED", "POLYGONAL"):
                    dim_adj = 0.30

                tag_prox = 0.25 * float(tag_pt.distance(dpt)) if tag_pt is not None else 0.0
                layer_bonus = -0.25 if (is_tqs and txt.layer == "12") else 0.0
                ldr_bonus = -1.10 if has_ldr else 0.0
                cost = dist + tag_prox + dim_adj + layer_bonus + ldr_bonus
                dim_edges.append((ci, di_l, cost))

    assigned_dim_idx = solve_bipartite_matching(dim_edges, max_cost=3.2)

    # 6. Auxiliary height & continuity lookup indices
    h_tree = STRtree([x[3] for x in height_texts]) if height_texts else None
    c_tree = STRtree([x[3] for x in cont_texts]) if cont_texts else None

    recognized: list[RecognizedPillar] = []
    out_idx = 0

    for ci, cand in enumerate(candidates):
        tag_entry = cand_tag.get(ci)
        tag = tag_entry[0] if tag_entry else None
        raw_tag = tag_entry[1] if tag_entry else None
        matched_texts: list[str] = []
        if tag_entry:
            matched_texts.append(f"[{tag_entry[2].layer}] {tag_entry[2].text}")

        # Non-pillar-layer polygons must have a valid P## tag to qualify as a pillar
        if not cand.on_pillar_layer and not tag:
            continue

        declared_dims: dict[str, float] = {}
        dim_entry_idx = assigned_dim_idx.get(ci)
        if dim_entry_idx is not None:
            _tidx, dims_dict, d_txt, _dpt = dim_texts[dim_entry_idx]
            declared_dims = dict(dims_dict)
            matched_texts.append(f"[{d_txt.layer}] {d_txt.text}")

        # Inline height near pillar
        inline_h: float | None = None
        if h_tree is not None:
            best_h = None
            for hi in h_tree.query(cand.polygon_m.buffer(1.4)):
                _tidx, hv, h_txt, h_pt = height_texts[int(hi)]
                d = float(cand.polygon_m.distance(h_pt))
                if d <= 1.4 and (best_h is None or d < best_h[0]):
                    best_h = (d, hv, h_txt)
            if best_h is not None:
                inline_h = best_h[1]
                matched_texts.append(f"[{best_h[2].layer}] {best_h[2].text}")

        # Continuity word override for non-TQS drawings
        eff_cont = cand.continuity
        if not is_tqs and c_tree is not None:
            best_cw = None
            for cwi in c_tree.query(cand.polygon_m.buffer(1.6)):
                _tidx, cw, c_txt, c_pt = cont_texts[int(cwi)]
                d = float(cand.polygon_m.distance(c_pt))
                if d <= 1.6 and (best_cw is None or d < best_cw[0]):
                    best_cw = (d, cw, c_txt)
            if best_cw is not None:
                eff_cont = best_cw[1]
                matched_texts.append(f"[{best_cw[2].layer}] {best_cw[2].text}")

        eff_height = inline_h if inline_h is not None else resolved_floor_height
        eff_height_source = "DXF_TEXT_ANNOTATION" if inline_h is not None else height_source_default

        # Explainable multi-factor confidence breakdown
        geom_score = 0.85 if cand.had_geometry_repair else (1.0 if cand.on_pillar_layer else 0.82)
        tag_score = 1.0 if tag else 0.65
        dim_score = 0.90
        if declared_dims:
            if cand.subtype == "RECTANGULAR" and "width_m" in declared_dims and cand.width_m and cand.length_m:
                err = max(abs(cand.width_m - declared_dims["width_m"]), abs(cand.length_m - declared_dims["length_m"]))
                dim_score = 1.0 if err <= 0.02 else (0.85 if err <= 0.05 else 0.55)
            elif cand.subtype == "CIRCULAR" and "diameter_m" in declared_dims and cand.diameter_m:
                err = abs(cand.diameter_m - declared_dims["diameter_m"])
                dim_score = 1.0 if err <= 0.02 else (0.85 if err <= 0.05 else 0.55)
        topo_score = 1.0 if not cand.had_geometry_repair else 0.80
        confidence = round(0.35 * geom_score + 0.30 * tag_score + 0.25 * dim_score + 0.10 * topo_score, 2)

        out_idx += 1
        if cand.is_circle and cand.circle_center and cand.circle_radius:
            cx, cy = cand.circle_center
            r = cand.circle_radius
            geom_json = {
                "kind": "circle",
                "center": [round(cx, 4), round(cy, 4)],
                "radius": round(r, 4),
                "centroid": [round(cx, 4), round(cy, 4)],
                "bounds": [round(cx - r, 4), round(cy - r, 4), round(cx + r, 4), round(cy + r, 4)],
            }
        else:
            minx, miny, maxx, maxy = cand.polygon_m.bounds
            centroid = cand.polygon_m.centroid
            geom_json = {
                "kind": "polygon",
                "points": [[round(x, 4), round(y, 4)] for x, y in cand.polygon_m.exterior.coords],
                "centroid": [round(centroid.x, 4), round(centroid.y, 4)],
                "bounds": [round(minx, 4), round(miny, 4), round(maxx, 4), round(maxy, 4)],
            }

        raw_meta: dict[str, Any] = {
            "source_entity_type": cand.source_entity_type,
            "matched_texts": matched_texts,
            "height_source": eff_height_source,
            "declared_dims_m": declared_dims,
            "matched_via_leader": bool(tag_entry and tag_entry[4]),
            "confidence_breakdown": {
                "geometry": geom_score,
                "tag_match": tag_score,
                "dim_consistency": dim_score,
                "topology": topo_score,
            },
        }
        if cand.section_reduction_merged:
            raw_meta["section_reduction_merged"] = True
            raw_meta["merged_parts_count"] = cand.merged_parts_count
            raw_meta["merged_handles"] = cand.source_handle

        recognized.append(
            RecognizedPillar(
                temp_id=f"rec_{out_idx}",
                tag=tag,
                raw_tag_text=raw_tag,
                subtype=cand.subtype,
                continuity=eff_cont,
                width_m=cand.width_m,
                length_m=cand.length_m,
                diameter_m=cand.diameter_m,
                height_m=eff_height,
                height_source=eff_height_source,
                section_area_m2=cand.section_area_m2,
                perimeter_m=cand.perimeter_m,
                level_start_m=eff_level_start,
                level_end_m=level_end_m,
                source_layer=cand.source_layer,
                source_handle=cand.source_handle,
                confidence_score=confidence,
                polygon_m=cand.polygon_m,
                geometry_json=geom_json,
                declared_dims_m=declared_dims,
                raw_metadata=raw_meta,
                had_geometry_repair=cand.had_geometry_repair,
            )
        )

    def _sort_key(p: RecognizedPillar):
        if p.tag:
            m = re.match(r"^([A-Z]+)(\d+)([A-Z]?)$", p.tag)
            if m:
                return (0, m.group(1), int(m.group(2)), m.group(3), p.source_handle)
            return (1, p.tag, 0, "", p.source_handle)
        c = p.geometry_json.get("centroid", [0.0, 0.0])
        return (2, "", 0, f"{-c[1]:010.3f}_{c[0]:010.3f}", p.source_handle)

    recognized.sort(key=_sort_key)
    return recognized
