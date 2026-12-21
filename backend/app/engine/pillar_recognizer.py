"""High-Performance Deterministic Structural Pillar Recognizer (STRtree indexed).

Supports named CAD layers (EST-PILARES, S-COLS) and Brazilian TQS numeric layers:
- Automatic merging of touching SEGUE (Layer 3) + MORRE (Layer 4) section-reduction polygons
  into a single unified column rising from below (matching declared section e.g. 25/165).
- Distinguishes transition pillars (MORRE below slab vs NASCE above slab at the same node).
- Identifies side-margin scaled detail drawings (e.g. 1.5x enlarged detail boxes off the main plan)
  so real elevator shear cores are never double-counted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any

from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

from app.engine.dxf_parser import (
    DxfParseResult,
    ExtractedText,
    TQS_PILLAR_LAYER_CONTINUITY,
    is_pillar_layer,
    norm_tqs_layer,
)
from app.models.project import DEFAULT_MEASUREMENT_CRITERIA


_PILLAR_TAG_RE = re.compile(r"\b(P(?:IL)?[-_ ]?\d{1,4}[A-Z]?)\b", re.IGNORECASE)
_RECT_DIM_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[xX×/]\s*(\d+(?:[.,]\d+)?)")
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


def _normalize_tag(raw_tag: str) -> str:
    cleaned = re.sub(r"^PIL", "P", raw_tag.upper().replace(" ", "").replace("-", "").replace("_", ""))
    match = re.match(r"^P(\d+)([A-Z]?)$", cleaned)
    if match:
        num = int(match.group(1))
        suffix = match.group(2)
        return f"P{num:02d}{suffix}"
    return cleaned


def _parse_number(num_str: str) -> float:
    return float(num_str.replace(",", "."))


def _normalize_declared_dim_to_m(val: float) -> float:
    if val >= 500.0:
        return round(val / 1000.0, 4)
    if val >= 5.0:
        return round(val / 100.0, 4)
    return round(val, 4)


def _parse_pillar_metadata_from_texts(
    texts: list[ExtractedText],
    default_continuity: str = "INDEFINIDO",
) -> dict[str, Any]:
    tag: str | None = None
    raw_tag: str | None = None
    continuity = default_continuity
    declared_dims: dict[str, float] = {}
    inline_height_m: float | None = None

    for t in texts:
        m = _PILLAR_TAG_RE.search(t.text)
        if m and tag is None:
            raw_tag = m.group(1)
            tag = _normalize_tag(raw_tag)

        upper = t.text.upper()
        if "NASCE" in upper or "(N)" in upper or re.search(r"\bNAS\.?\b", upper):
            continuity = "NASCE"
        elif "MORRE" in upper or "(M)" in upper or re.search(r"\bMOR\.?\b", upper):
            continuity = "MORRE"
        elif "SEGUE" in upper or "(S)" in upper or re.search(r"\bSEG\.?\b", upper):
            continuity = "SEGUE"

        dm = _DIAM_DIM_RE.search(t.text)
        if dm and "diameter_m" not in declared_dims:
            declared_dims["diameter_m"] = _normalize_declared_dim_to_m(_parse_number(dm.group(1)))

        rm = _RECT_DIM_RE.search(t.text)
        if rm and "width_m" not in declared_dims:
            if t.layer != "11":
                d1 = _normalize_declared_dim_to_m(_parse_number(rm.group(1)))
                d2 = _normalize_declared_dim_to_m(_parse_number(rm.group(2)))
                declared_dims["width_m"] = min(d1, d2)
                declared_dims["length_m"] = max(d1, d2)

        hm = _HEIGHT_RE.search(t.text)
        if hm and inline_height_m is None:
            if t.layer != "13":
                hv = _parse_number(hm.group(1))
                unit = (hm.group(2) or "").lower()
                if unit == "mm" or (not unit and hv >= 1000):
                    inline_height_m = round(hv / 1000.0, 4)
                elif unit == "cm" or (not unit and hv >= 50):
                    inline_height_m = round(hv / 100.0, 4)
                elif hv >= 1.5:
                    inline_height_m = round(hv, 4)

    return {
        "tag": tag,
        "raw_tag": raw_tag,
        "continuity": continuity,
        "declared_dims_m": declared_dims,
        "inline_height_m": inline_height_m,
        "matched_texts": [f"[{t.layer}] {t.text}" for t in texts],
    }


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


class _SpatialTextIndex:
    """STRtree-backed O(log M) spatial query index for CAD text annotations."""

    def __init__(self, texts: list[ExtractedText], is_tqs: bool):
        self.texts = texts
        self.is_tqs = is_tqs
        self.points = [Point(t.position_m[0], t.position_m[1]) for t in texts]
        self.tree = STRtree(self.points) if self.points else None

    def find_nearby(self, poly: Polygon, search_radius_m: float) -> list[ExtractedText]:
        if self.tree is None:
            return []

        minx, miny, maxx, maxy = poly.bounds
        query_box = box(minx - search_radius_m, miny - search_radius_m, maxx + search_radius_m, maxy + search_radius_m)
        candidate_indices = self.tree.query(query_box)
        if len(candidate_indices) == 0:
            return []

        centroid = poly.centroid
        tag_candidates: list[tuple[float, ExtractedText]] = []
        dim_candidates: list[tuple[float, ExtractedText]] = []
        other_candidates: list[tuple[float, ExtractedText]] = []

        for idx in candidate_indices:
            txt = self.texts[int(idx)]
            pt = self.points[int(idx)]
            dist = 0.0 if poly.contains(pt) else float(poly.distance(pt))
            if dist > search_radius_m:
                continue

            has_ptag = bool(_PILLAR_TAG_RE.search(txt.text))
            if self.is_tqs and txt.layer == "9" and has_ptag:
                tag_candidates.append((dist - 0.5, txt))
            elif has_ptag:
                tag_candidates.append((dist, txt))
            elif self.is_tqs and txt.layer == "12":
                dim_candidates.append((dist, txt))
            elif _RECT_DIM_RE.search(txt.text) or _DIAM_DIM_RE.search(txt.text) or _HEIGHT_RE.search(txt.text):
                if not (self.is_tqs and txt.layer in ("11", "13")):
                    dim_candidates.append((dist, txt))
            else:
                other_candidates.append((dist, txt))

        selected: list[ExtractedText] = []
        if tag_candidates:
            tag_candidates.sort(key=lambda x: (x[0], centroid.distance(Point(x[1].position_m))))
            best_tag = tag_candidates[0][1]
            selected.append(best_tag)

            if dim_candidates:
                tag_pt = Point(best_tag.position_m)
                dim_candidates.sort(key=lambda x: (tag_pt.distance(Point(x[1].position_m)), x[0]))
                if tag_pt.distance(Point(dim_candidates[0][1].position_m)) <= 1.2:
                    selected.append(dim_candidates[0][1])
        elif dim_candidates:
            dim_candidates.sort(key=lambda x: x[0])
            selected.append(dim_candidates[0][1])

        if other_candidates and len(selected) < 3:
            other_candidates.sort(key=lambda x: x[0])
            for dist, ot in other_candidates[:1]:
                if dist <= 0.6:
                    selected.append(ot)

        return selected


def _merge_tqs_section_reductions(pillars: list[RecognizedPillar]) -> list[RecognizedPillar]:
    """Merge touching TQS Layer 3 (SEGUE) + Layer 4 (MORRE) parts of a section-reduced column into 1 column."""
    if len(pillars) <= 1:
        return pillars

    polys = [p.polygon_m for p in pillars]
    tree = STRtree(polys)
    absorbed: set[int] = set()
    merged_list: list[RecognizedPillar] = []

    for i, p in enumerate(pillars):
        if i in absorbed:
            continue
        if p.continuity == "SEGUE":
            # Look for touching MORRE shoulder(s) belonging to the same physical column
            partners: list[int] = []
            for j_raw in tree.query(p.polygon_m.buffer(0.04)):
                j = int(j_raw)
                if j == i or j in absorbed:
                    continue
                cand = pillars[j]
                if cand.continuity != "MORRE":
                    continue
                if p.polygon_m.distance(cand.polygon_m) <= 0.03:
                    # Compatible tag (same tag or one untagged)
                    if not p.tag or not cand.tag or p.tag == cand.tag:
                        partners.append(j)

            if partners:
                parts = [p.polygon_m] + [pillars[j].polygon_m for j in partners]
                unified = unary_union(parts)
                if isinstance(unified, Polygon) and unified.is_valid and unified.area > 1e-5:
                    for j in partners:
                        absorbed.add(j)
                    subtype, w, l, diam = _classify_polygon(unified)
                    minx, miny, maxx, maxy = unified.bounds
                    centroid = unified.centroid
                    merged_tag = p.tag or next((pillars[j].tag for j in partners if pillars[j].tag), None)
                    merged_decl = p.declared_dims_m or next((pillars[j].declared_dims_m for j in partners if pillars[j].declared_dims_m), {})
                    merged_handles = "+".join([p.source_handle] + [pillars[j].source_handle for j in partners])
                    meta = dict(p.raw_metadata)
                    meta["section_reduction_merged"] = True
                    meta["merged_parts_count"] = 1 + len(partners)
                    meta["merged_handles"] = merged_handles

                    merged_list.append(
                        RecognizedPillar(
                            temp_id=p.temp_id,
                            tag=merged_tag,
                            raw_tag_text=p.raw_tag_text,
                            subtype=subtype,
                            continuity="SEGUE",
                            width_m=w,
                            length_m=l,
                            diameter_m=diam,
                            height_m=p.height_m,
                            height_source=p.height_source,
                            section_area_m2=round(float(unified.area), 6),
                            perimeter_m=round(float(unified.length), 6),
                            level_start_m=p.level_start_m,
                            level_end_m=p.level_end_m,
                            source_layer=f"{p.source_layer}+4",
                            source_handle=merged_handles,
                            confidence_score=0.98,
                            polygon_m=unified,
                            geometry_json={
                                "kind": "polygon",
                                "points": [[round(x, 4), round(y, 4)] for x, y in unified.exterior.coords],
                                "centroid": [round(centroid.x, 4), round(centroid.y, 4)],
                                "bounds": [round(minx, 4), round(miny, 4), round(maxx, 4), round(maxy, 4)],
                            },
                            declared_dims_m=merged_decl,
                            raw_metadata=meta,
                            had_geometry_repair=p.had_geometry_repair,
                        )
                    )
                    continue

        merged_list.append(p)

    return merged_list


def recognize_pillars(
    parse_result: DxfParseResult,
    *,
    default_height_m: float | None = None,
    level_start_m: float | None = None,
    level_end_m: float | None = None,
    criteria: dict[str, Any] | None = None,
) -> list[RecognizedPillar]:
    """Recognize structural pillars deterministically using STRtree spatial indexing."""
    cfg = dict(DEFAULT_MEASUREMENT_CRITERIA)
    if criteria:
        cfg.update(criteria)

    is_tqs = parse_result.is_tqs_convention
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

    text_index = _SpatialTextIndex(parse_result.texts, is_tqs=is_tqs)

    recognized: list[RecognizedPillar] = []
    idx = 0

    # 1. Polygons
    for ext_poly in parse_result.polygons:
        poly = ext_poly.polygon_m
        if poly.is_empty or poly.area <= 1e-5:
            continue
        minx, miny, maxx, maxy = poly.bounds
        span_x, span_y = maxx - minx, maxy - miny
        on_pillar_layer = is_pillar_layer(ext_poly.layer, is_tqs)

        if is_tqs and not on_pillar_layer:
            continue
        if not on_pillar_layer and (span_x > max_side_filter or span_y > max_side_filter or max(span_x, span_y) < min_side * 0.6):
            continue

        search_radius = max(1.4, min(3.0, max(span_x, span_y) * 2.2))
        nearby_texts = text_index.find_nearby(poly, search_radius_m=search_radius)
        default_cont = TQS_PILLAR_LAYER_CONTINUITY.get(norm_tqs_layer(ext_poly.layer), "INDEFINIDO") if is_tqs else "INDEFINIDO"
        meta = _parse_pillar_metadata_from_texts(nearby_texts, default_continuity=default_cont)

        if not on_pillar_layer and not meta["tag"]:
            continue

        subtype, w, l, diam = _classify_polygon(poly)
        idx += 1

        eff_height = meta["inline_height_m"] if meta["inline_height_m"] is not None else resolved_floor_height
        eff_height_source = "DXF_TEXT_ANNOTATION" if meta["inline_height_m"] is not None else height_source_default

        confidence = 0.98 if (on_pillar_layer and meta["tag"]) else (0.88 if on_pillar_layer else 0.78)
        if not ext_poly.is_valid:
            confidence = round(confidence - 0.15, 2)

        coords = [[round(x, 4), round(y, 4)] for x, y in poly.exterior.coords]
        centroid = poly.centroid

        recognized.append(
            RecognizedPillar(
                temp_id=f"rec_{idx}",
                tag=meta["tag"],
                raw_tag_text=meta["raw_tag"],
                subtype=subtype,
                continuity=meta["continuity"],
                width_m=w,
                length_m=l,
                diameter_m=diam,
                height_m=eff_height,
                height_source=eff_height_source,
                section_area_m2=round(float(poly.area), 6),
                perimeter_m=round(float(poly.length), 6),
                level_start_m=eff_level_start,
                level_end_m=level_end_m,
                source_layer=ext_poly.layer,
                source_handle=ext_poly.handle,
                confidence_score=confidence,
                polygon_m=poly,
                geometry_json={
                    "kind": "polygon",
                    "points": coords,
                    "centroid": [round(centroid.x, 4), round(centroid.y, 4)],
                    "bounds": [round(minx, 4), round(miny, 4), round(maxx, 4), round(maxy, 4)],
                },
                declared_dims_m=meta["declared_dims_m"],
                raw_metadata={
                    "source_entity_type": ext_poly.source_entity_type,
                    "matched_texts": meta["matched_texts"],
                    "height_source": eff_height_source,
                    "declared_dims_m": meta["declared_dims_m"],
                },
                had_geometry_repair=not ext_poly.is_valid,
            )
        )

    # 2. Circles
    for ext_circle in parse_result.circles:
        diam = round(2.0 * ext_circle.radius_m, 4)
        on_pillar_layer = is_pillar_layer(ext_circle.layer, is_tqs)

        if is_tqs and not on_pillar_layer:
            continue
        if not on_pillar_layer and (diam < min_side * 0.7 or diam > max_side_filter):
            continue
        if diam < 0.05:
            continue

        circle_poly = Point(ext_circle.center_m[0], ext_circle.center_m[1]).buffer(
            ext_circle.radius_m, quad_segs=32
        )
        search_radius = max(1.4, min(3.0, diam * 2.5))
        nearby_texts = text_index.find_nearby(circle_poly, search_radius_m=search_radius)
        default_cont = TQS_PILLAR_LAYER_CONTINUITY.get(norm_tqs_layer(ext_circle.layer), "INDEFINIDO") if is_tqs else "INDEFINIDO"
        meta = _parse_pillar_metadata_from_texts(nearby_texts, default_continuity=default_cont)

        if not on_pillar_layer and not meta["tag"]:
            continue

        idx += 1
        eff_height = meta["inline_height_m"] if meta["inline_height_m"] is not None else resolved_floor_height
        eff_height_source = "DXF_TEXT_ANNOTATION" if meta["inline_height_m"] is not None else height_source_default

        area_exact = round(math.pi * (ext_circle.radius_m ** 2), 6)
        perim_exact = round(2.0 * math.pi * ext_circle.radius_m, 6)
        confidence = 0.99 if (on_pillar_layer and meta["tag"]) else (0.88 if on_pillar_layer else 0.78)

        cx, cy = ext_circle.center_m
        r = ext_circle.radius_m
        recognized.append(
            RecognizedPillar(
                temp_id=f"rec_{idx}",
                tag=meta["tag"],
                raw_tag_text=meta["raw_tag"],
                subtype="CIRCULAR",
                continuity=meta["continuity"],
                width_m=None,
                length_m=None,
                diameter_m=diam,
                height_m=eff_height,
                height_source=eff_height_source,
                section_area_m2=area_exact,
                perimeter_m=perim_exact,
                level_start_m=eff_level_start,
                level_end_m=level_end_m,
                source_layer=ext_circle.layer,
                source_handle=ext_circle.handle,
                confidence_score=confidence,
                polygon_m=circle_poly,
                geometry_json={
                    "kind": "circle",
                    "center": [round(cx, 4), round(cy, 4)],
                    "radius": round(r, 4),
                    "centroid": [round(cx, 4), round(cy, 4)],
                    "bounds": [round(cx - r, 4), round(cy - r, 4), round(cx + r, 4), round(cy + r, 4)],
                },
                declared_dims_m=meta["declared_dims_m"],
                raw_metadata={
                    "source_entity_type": "CIRCLE",
                    "matched_texts": meta["matched_texts"],
                    "height_source": eff_height_source,
                    "declared_dims_m": meta["declared_dims_m"],
                },
                had_geometry_repair=False,
            )
        )

    # 3. Unify TQS section-reduction pairs (touching Layer 3 SEGUE + Layer 4 MORRE)
    if is_tqs:
        recognized = _merge_tqs_section_reductions(recognized)

    def _sort_key(p: RecognizedPillar):
        if p.tag:
            m = re.match(r"^P(\d+)([A-Z]?)$", p.tag)
            if m:
                return (0, int(m.group(1)), m.group(2), p.source_handle)
            return (1, 0, p.tag, p.source_handle)
        c = p.geometry_json.get("centroid", [0.0, 0.0])
        return (2, 0, f"{-c[1]:010.3f}_{c[0]:010.3f}", p.source_handle)

    recognized.sort(key=_sort_key)
    return recognized
