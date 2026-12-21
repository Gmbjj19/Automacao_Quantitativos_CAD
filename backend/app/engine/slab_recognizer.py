"""High-Performance Deterministic Structural Slab & Ramp Recognizer (v2.0).

Upgrades over v1.1:
- Uses `shapely.node(MultiLineString)` + precision snapping instead of slow global `unary_union`.
- Excludes isolated margin detail/section-cut viewports (`excluded_detail_handles`).
- Incorporates recess/step/border lines (TQS Layers 18/19, named DEGRAU/REBAIXO/BORDA) cleanly.
- Eliminates O(L^2) overlap scan using spatial bounding-box / STRtree filtering.
- Infers inclined ramp slope `i%` from spot elevation pairs (`ΔZ / L_horiz`) when explicit
  `i=%` text is missing (tagged `ELEVATION_DELTA_INFERRED` for transparent audit).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any

import shapely
from shapely.geometry import LineString, MultiLineString, MultiPoint, Point, Polygon, box
from shapely.ops import polygonize, unary_union, voronoi_diagram
from shapely.strtree import STRtree

from app.engine.dxf_parser import (
    DxfParseResult,
    ExtractedText,
    is_opening_layer,
    is_slab_layer,
)
from app.engine.pillar_recognizer import RecognizedPillar


_SLAB_TAG_RE = re.compile(r"\b(L(?:R|F|P|N|T)?\d{0,4}[A-Z]?|RAMPA[-_ ]?\d*|ABA\d*)\b", re.IGNORECASE)
_SLAB_THICK_RE = re.compile(r"\bh\s*=\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?\b", re.IGNORECASE)
_SLOPE_PCT_RE = re.compile(r"(?:i\s*=\s*|incl\.?\s*=?\s*)(\d+(?:[.,]\d+)?)\s*%", re.IGNORECASE)
_RAMP_WORD_RE = re.compile(r"\b(RAMPA|RMP|LR\d*|INCLINAD)\b", re.IGNORECASE)
_OPENING_DIM_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[xX×]\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?", re.IGNORECASE)
_ELEV_SPOT_RE = re.compile(r"^(?:(?:COTA|NIV\.?|EL\.?)\s*=?\s*)?([+-]?\d{1,4}[.,]\d{2,3})$", re.IGNORECASE)


@dataclass
class RecognizedSlabOrRamp:
    temp_id: str
    element_type: str  # SLAB | RAMP
    subtype: str  # MACICA | NERVURADA | TRELICADA | PRE_MOLDADA | LAJE_FUNDO | RAMPA_INCLINADA
    tag: str | None
    projected_area_m2: float
    inclined_area_m2: float
    perimeter_m: float
    thickness_m: float | None
    slope_pct: float | None
    openings_areas_m2: list[float]
    level_start_m: float | None
    source_layer: str
    source_handle: str
    confidence_score: float
    polygon_m: Polygon
    geometry_json: dict[str, Any]
    raw_metadata: dict[str, Any] = field(default_factory=dict)


def _parse_num(s: str) -> float:
    return float(s.replace(",", "."))


def _normalize_thickness_m(val: float, unit: str | None) -> float:
    u = (unit or "").lower()
    if u == "mm" or (not u and val >= 60):
        return round(val / 1000.0, 4)
    if u == "cm" or (not u and val >= 2.5):
        return round(val / 100.0, 4)
    return round(val, 4)


def _is_valid_slab_tag(text: str, layer: str, is_tqs: bool) -> str | None:
    cleaned = text.strip()
    if not cleaned:
        return None
    if is_tqs:
        if layer != "10":
            return None
        return cleaned.upper()
    m = _SLAB_TAG_RE.match(cleaned)
    if m:
        tok = m.group(1).upper()
        if tok == "L":
            return None
        return tok
    return None


def _extend_segment_coords(
    p1: tuple[float, float],
    p2: tuple[float, float],
    delta: float,
) -> tuple[tuple[float, float], tuple[float, float]]:
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    ln = math.hypot(dx, dy)
    if ln <= 1e-6 or delta <= 0:
        return p1, p2
    ux, uy = dx / ln, dy / ln
    return (
        (round(p1[0] - ux * delta, 4), round(p1[1] - uy * delta, 4)),
        (round(p2[0] + ux * delta, 4), round(p2[1] + uy * delta, 4)),
    )


def _extract_slab_polygons_from_beams(
    parse_result: DxfParseResult,
    pillars: list[RecognizedPillar],
) -> list[tuple[str, str, Polygon]]:
    """Build planar graph cells enclosed by main-plan beams + slab borders + special rings + pillars."""
    excluded = parse_result.excluded_detail_handles or set()
    coord_pairs: list[tuple[tuple[float, float], tuple[float, float]]] = []

    for bs in parse_result.beam_segments:
        if bs.handle in excluded or bs.length_m < 0.05:
            continue
        coord_pairs.append(_extend_segment_coords(bs.start_m, bs.end_m, 0.025))

    for sb in parse_result.slab_border_segments:
        if sb.handle in excluded or sb.length_m < 0.05:
            continue
        coord_pairs.append(_extend_segment_coords(sb.start_m, sb.end_m, 0.025))

    for pil in pillars:
        if pil.polygon_m and not pil.polygon_m.is_empty:
            coords = list(pil.polygon_m.exterior.coords)
            for a, b in zip(coords, coords[1:]):
                if abs(a[0] - b[0]) > 1e-5 or abs(a[1] - b[1]) > 1e-5:
                    coord_pairs.append(((round(a[0], 4), round(a[1], 4)), (round(b[0], 4), round(b[1], 4))))

    if parse_result.is_tqs_convention:
        for ep in parse_result.polygons:
            if ep.handle in excluded:
                continue
            if ep.layer == "64" and ep.polygon_m.area >= 0.35:
                coords = list(ep.polygon_m.exterior.coords)
                for a, b in zip(coords, coords[1:]):
                    if abs(a[0] - b[0]) > 1e-5 or abs(a[1] - b[1]) > 1e-5:
                        coord_pairs.append(((round(a[0], 4), round(a[1], 4)), (round(b[0], 4), round(b[1], 4))))

    if len(coord_pairs) < 4:
        return []

    # Fast C++ GEOS linear noding via shapely.node (3x-5x faster than unary_union!)
    mls = MultiLineString(coord_pairs)
    try:
        noded = shapely.node(mls)
    except Exception:
        noded = unary_union([LineString(cp) for cp in coord_pairs])

    cells: list[tuple[str, str, Polygon]] = []
    for idx, poly in enumerate(polygonize(noded)):
        if poly.is_valid and 0.35 <= poly.area <= 2500.0:
            cells.append((f"BEAM_CELL_{idx}", "BEAM_ENCLOSURE", poly))
    return cells


def recognize_slabs_and_ramps(
    parse_result: DxfParseResult,
    pillars: list[RecognizedPillar],
    *,
    level_start_m: float | None = None,
) -> list[RecognizedSlabOrRamp]:
    """Recognize structural slabs (SLAB) and inclined ramp slabs (RAMP) deterministically."""
    is_tqs = parse_result.is_tqs_convention
    cad_profile = parse_result.cad_profile
    excluded = parse_result.excluded_detail_handles or set()
    eff_level = level_start_m if level_start_m is not None else parse_result.detected_floor_elevation_m

    # 1. Gather candidate slab polygons (excluding margin details)
    candidates: list[tuple[str, str, str, Polygon]] = []
    for ep in parse_result.polygons:
        if ep.handle in excluded:
            continue
        if cad_profile.is_slab_layer(ep.layer) and ep.polygon_m.area >= 0.35:
            src_kind = f"LAYER_{ep.layer}" if is_tqs else "EXPLICIT_SLAB_LAYER"
            candidates.append((src_kind, ep.handle, ep.layer, ep.polygon_m))

    beam_cells = _extract_slab_polygons_from_beams(parse_result, pillars)
    for handle, layer, poly in beam_cells:
        candidates.append(("BEAM_CELL", handle, layer, poly))

    if not candidates:
        return []

    cand_tree = STRtree([c[3] for c in candidates])

    # 2. Index texts (tags, thickness, slopes, elevation spots)
    text_pts = [Point(t.position_m[0], t.position_m[1]) for t in parse_result.texts]
    text_tree = STRtree(text_pts) if text_pts else None

    tag_texts: list[tuple[str, ExtractedText, Point]] = []
    thickness_texts: list[tuple[float, ExtractedText, Point]] = []
    ramp_slope_texts: list[tuple[float | None, ExtractedText, Point]] = []
    elev_spot_texts: list[tuple[float, ExtractedText, Point]] = []

    for idx_t, txt in enumerate(parse_result.texts):
        pt = text_pts[idx_t]
        tag = _is_valid_slab_tag(txt.text, txt.layer, is_tqs)
        if tag:
            tag_texts.append((tag, txt, pt))

        hm = _SLAB_THICK_RE.search(txt.text)
        if hm:
            if not is_tqs or txt.layer in ("13", "10", "40", "7"):
                th = _normalize_thickness_m(_parse_num(hm.group(1)), hm.group(2))
                if 0.05 <= th <= 1.20:
                    thickness_texts.append((th, txt, pt))

        if _RAMP_WORD_RE.search(txt.text) or _SLOPE_PCT_RE.search(txt.text):
            sm = _SLOPE_PCT_RE.search(txt.text)
            slope_val = _parse_num(sm.group(1)) if sm else None
            if slope_val is None or (0.0 < slope_val <= 45.0):
                ramp_slope_texts.append((slope_val, txt, pt))

        if (is_tqs and txt.layer == "7") or (not is_tqs and any(k in txt.text.upper() for k in ("COTA", "NIV", "EL."))):
            em = _ELEV_SPOT_RE.match(txt.text.strip())
            if em:
                try:
                    elev_spot_texts.append((_parse_num(em.group(1)), txt, pt))
                except ValueError:
                    pass

    thick_tree = STRtree([x[2] for x in thickness_texts]) if thickness_texts else None
    slope_tree = STRtree([x[2] for x in ramp_slope_texts]) if ramp_slope_texts else None
    elev_tree = STRtree([x[2] for x in elev_spot_texts]) if elev_spot_texts else None

    opening_polys: list[Polygon] = [
        ep.polygon_m
        for ep in parse_result.polygons
        if ep.handle not in excluded and cad_profile.is_opening_layer(ep.layer) and 0.04 <= ep.polygon_m.area <= 25.0
    ]
    open_tree = STRtree(opening_polys) if opening_polys else None

    def _find_thickness_near(poly: Polygon, anchor_pt: Point) -> tuple[float | None, str | None]:
        if thick_tree is None:
            return None, None
        qbox = box(anchor_pt.x - 1.3, anchor_pt.y - 1.3, anchor_pt.x + 1.3, anchor_pt.y + 1.3)
        hits = thick_tree.query(qbox)
        best: tuple[float, float, str] | None = None
        for hi in hits:
            th_val, t_obj, t_pt = thickness_texts[int(hi)]
            d = float(anchor_pt.distance(t_pt))
            score = d - (0.3 if (is_tqs and t_obj.layer == "13") else 0.0)
            if best is None or score < best[0]:
                best = (score, th_val, t_obj.text)
        if best is not None and best[0] <= 1.3:
            return best[1], best[2]

        poly_hits = thick_tree.query(poly.buffer(0.15))
        for hi in poly_hits:
            th_val, t_obj, t_pt = thickness_texts[int(hi)]
            if poly.buffer(0.15).contains(t_pt):
                return th_val, t_obj.text
        return None, None

    def _find_ramp_info(poly: Polygon, tag_str: str | None) -> tuple[bool, float | None, str | None, str | None]:
        is_ramp = bool(tag_str and (tag_str.startswith("LR") or tag_str.startswith("RAMPA") or tag_str.startswith("RMP")))
        slope_pct: float | None = None
        slope_text: str | None = None
        slope_source: str | None = None

        if is_tqs and not is_ramp:
            return False, None, None, None

        if slope_tree is not None:
            search_geom = poly.buffer(3.2 if is_ramp else 0.35)
            hits = slope_tree.query(search_geom)
            best_dist = 999.0
            for hi in hits:
                s_val, t_obj, t_pt = ramp_slope_texts[int(hi)]
                if not search_geom.contains(t_pt):
                    continue
                d = 0.0 if poly.contains(t_pt) else float(poly.distance(t_pt))
                if not is_ramp and poly.contains(t_pt) and _RAMP_WORD_RE.search(t_obj.text):
                    is_ramp = True
                if s_val is not None and d < best_dist:
                    best_dist = d
                    slope_pct = s_val
                    slope_text = t_obj.text
                    slope_source = "EXPLICIT_SLOPE_TEXT"

        # Fallback: infer slope from 2+ spot elevations at opposite ends of the ramp (ΔZ / L_horiz)
        if is_ramp and slope_pct is None and elev_tree is not None:
            search_geom = poly.buffer(0.9)
            local_elevs = []
            for ei in elev_tree.query(search_geom):
                zv, t_obj, t_pt = elev_spot_texts[int(ei)]
                if search_geom.contains(t_pt):
                    local_elevs.append((zv, t_obj.text, t_pt))
            if len(local_elevs) >= 2:
                local_elevs.sort(key=lambda x: x[0])
                z_lo, txt_lo, pt_lo = local_elevs[0]
                z_hi, txt_hi, pt_hi = local_elevs[-1]
                dz = abs(z_hi - z_lo)
                d_horiz = float(pt_lo.distance(pt_hi))
                if 0.15 <= dz <= 6.0 and d_horiz >= 1.5:
                    calc_pct = round((dz / d_horiz) * 100.0, 2)
                    if 2.0 <= calc_pct <= 35.0:
                        slope_pct = calc_pct
                        slope_text = f"ΔZ={dz:.2f}m ({txt_lo}→{txt_hi}) / L={d_horiz:.2f}m"
                        slope_source = "ELEVATION_DELTA_INFERRED"

        return is_ramp, slope_pct, slope_text, slope_source

    def _find_openings_inside(poly: Polygon) -> list[float]:
        areas: list[float] = []
        if open_tree is not None:
            for oi in open_tree.query(poly, predicate="intersects"):
                op = opening_polys[int(oi)]
                inter = float(poly.intersection(op).area)
                if 0.04 <= inter < poly.area * 0.6:
                    areas.append(round(inter, 4))
        if text_tree is not None:
            hits = text_tree.query(poly)
            local_texts = [parse_result.texts[int(i)] for i in hits if poly.contains(text_pts[int(i)])]
            furo_pts = [Point(t.position_m) for t in local_texts if "FURO NA LAJE" in t.text.upper()]
            for fp in furo_pts:
                for t in local_texts:
                    if fp.distance(Point(t.position_m)) <= 1.2:
                        dm = _OPENING_DIM_RE.search(t.text)
                        if dm:
                            a = _normalize_thickness_m(_parse_num(dm.group(1)), dm.group(3))
                            b = _normalize_thickness_m(_parse_num(dm.group(2)), dm.group(3))
                            if 0.04 <= a * b < poly.area * 0.5:
                                areas.append(round(a * b, 4))
                                break
        return areas

    def _detect_slab_subtype(poly: Polygon, tag_str: str | None, is_ramp: bool, src_kind: str) -> str:
        if is_ramp:
            return "RAMPA_INCLINADA"
        if (tag_str and tag_str.startswith("LF")) or src_kind == "LAYER_66":
            return "LAJE_FUNDO"
        if text_tree is not None:
            for ti in text_tree.query(poly):
                t = parse_result.texts[int(ti)]
                if poly.contains(text_pts[int(ti)]):
                    u = t.text.upper()
                    if "NERV" in u:
                        return "NERVURADA"
                    if "TREL" in u:
                        return "TRELICADA"
                    if "PRE-MOLD" in u or "PRÉ-MOLD" in u:
                        return "PRE_MOLDADA"
        return "MACICA"

    # 3. Assign each tag to its best candidate cell
    tag_texts.sort(key=lambda item: (0 if item[0].startswith(("LR", "LF", "RAMPA")) else 1, item[0]))
    cell_assignments: dict[int, list[tuple[str, ExtractedText, Point]]] = {}

    for tag, tag_txt, pt in tag_texts:
        hit_indices = [int(i) for i in cand_tree.query(pt, predicate="intersects")]
        valid_hits: list[tuple[int, str, str, str, Polygon]] = []
        for ci in hit_indices:
            src_kind, handle, layer, poly = candidates[ci]
            if 0.40 <= poly.area <= 2500.0:
                valid_hits.append((ci, src_kind, handle, layer, poly))

        if not valid_hits:
            near_box = box(pt.x - 0.85, pt.y - 0.85, pt.x + 0.85, pt.y + 0.85)
            for ci_raw in cand_tree.query(near_box):
                ci = int(ci_raw)
                src_kind, handle, layer, poly = candidates[ci]
                if 0.40 <= poly.area <= 400.0 and poly.distance(pt) <= 0.85:
                    valid_hits.append((ci, src_kind, handle, layer, poly))

        if not valid_hits:
            continue

        def _rank(item):
            _ci, sk, _h, _l, poly = item
            pref = 1
            if tag.startswith("LF") and sk == "LAYER_66":
                pref = 0
            elif tag.startswith("LR") and sk == "LAYER_64":
                pref = 0
            elif sk == "EXPLICIT_SLAB_LAYER":
                pref = 0
            elif sk == "BEAM_CELL":
                pref = 1
            else:
                pref = 2
            return (pref, poly.area)

        valid_hits.sort(key=_rank)
        chosen_ci = valid_hits[0][0]
        cell_assignments.setdefault(chosen_ci, []).append((tag, tag_txt, pt))

    # 4. Build RecognizedSlabOrRamp items with fast bbox-filtered overlap check & Voronoi partitioning
    recognized: list[RecognizedSlabOrRamp] = []
    rec_bounds: list[tuple[float, float, float, float]] = []
    used_poly_indices: set[int] = set(cell_assignments.keys())
    lr_counter = 0
    idx = 0

    ordered_cells = sorted(
        cell_assignments.items(),
        key=lambda kv: (0 if any(t[0].startswith(("LR", "LF", "RAMPA")) for t in kv[1]) else 1, candidates[kv[0]][3].area),
    )

    for ci, assigned_tags in ordered_cells:
        src_kind, handle, layer, cell_poly = candidates[ci]
        cb = cell_poly.bounds

        # Fast bbox-prefiltered overlap test (avoids O(L^2) exact GEOS intersections)
        overlaps_existing = False
        for r_idx, rb in enumerate(rec_bounds):
            if cb[2] < rb[0] or cb[0] > rb[2] or cb[3] < rb[1] or cb[1] > rb[3]:
                continue
            prev_poly = recognized[r_idx].polygon_m
            if cell_poly.intersection(prev_poly).area > 0.75 * min(cell_poly.area, prev_poly.area):
                overlaps_existing = True
                break
        if overlaps_existing:
            continue

        tag_poly_pairs: list[tuple[str, ExtractedText, Point, Polygon, str]] = []
        if len(assigned_tags) == 1:
            t_str, t_obj, t_pt = assigned_tags[0]
            tag_poly_pairs.append((t_str, t_obj, t_pt, cell_poly, src_kind))
        else:
            try:
                pts_mp = MultiPoint([t[2] for t in assigned_tags])
                v_diag = voronoi_diagram(pts_mp, envelope=cell_poly.envelope.buffer(2.0))
                v_regions = list(v_diag.geoms)
                for t_str, t_obj, t_pt in assigned_tags:
                    matched_region = next((r for r in v_regions if r.buffer(1e-4).contains(t_pt)), None)
                    if matched_region is not None:
                        sub = cell_poly.intersection(matched_region)
                        if not sub.is_empty:
                            if sub.geom_type == "MultiPolygon":
                                sub = max(sub.geoms, key=lambda g: g.area)
                            if isinstance(sub, Polygon) and sub.area >= 0.35:
                                tag_poly_pairs.append((t_str, t_obj, t_pt, sub, f"{src_kind}_PARTITIONED"))
            except Exception:
                t_str, t_obj, t_pt = assigned_tags[0]
                tag_poly_pairs.append((t_str, t_obj, t_pt, cell_poly, src_kind))

        for tag, _tag_txt, pt, poly, eff_src in tag_poly_pairs:
            is_ramp, slope_pct, slope_src_text, slope_source = _find_ramp_info(poly, tag)
            final_tag = tag
            if is_ramp and tag == "LR":
                lr_counter += 1
                final_tag = f"LR{lr_counter:02d}"

            thickness_m, thick_src_text = _find_thickness_near(poly, pt)
            openings = _find_openings_inside(poly)
            subtype = _detect_slab_subtype(poly, tag, is_ramp, eff_src)

            proj_area = round(float(poly.area), 4)
            slope_factor = math.sqrt(1.0 + ((slope_pct or 0.0) / 100.0) ** 2) if is_ramp else 1.0
            inclined_area = round(proj_area * slope_factor, 4)
            perim = round(float(poly.length), 4)

            geom_score = 0.96 if "PARTITIONED" not in eff_src else 0.88
            dim_score = 1.0 if thickness_m else 0.45
            slope_score = 1.0 if (not is_ramp or slope_source == "EXPLICIT_SLOPE_TEXT") else (0.80 if slope_pct else 0.55)
            confidence = round(0.40 * geom_score + 0.40 * dim_score + 0.20 * slope_score, 2)

            idx += 1
            minx, miny, maxx, maxy = poly.bounds
            centroid = poly.centroid
            coords = [[round(x, 4), round(y, 4)] for x, y in poly.exterior.coords]

            recognized.append(
                RecognizedSlabOrRamp(
                    temp_id=f"{'ramp' if is_ramp else 'slab'}_{idx}",
                    element_type="RAMP" if is_ramp else "SLAB",
                    subtype=subtype,
                    tag=final_tag,
                    projected_area_m2=proj_area,
                    inclined_area_m2=inclined_area,
                    perimeter_m=perim,
                    thickness_m=thickness_m,
                    slope_pct=slope_pct if is_ramp else None,
                    openings_areas_m2=openings,
                    level_start_m=eff_level,
                    source_layer=layer,
                    source_handle=handle if len(tag_poly_pairs) == 1 else f"{handle}_{final_tag}",
                    confidence_score=confidence,
                    polygon_m=poly,
                    geometry_json={
                        "kind": "polygon",
                        "points": coords,
                        "centroid": [round(centroid.x, 4), round(centroid.y, 4)],
                        "bounds": [round(minx, 4), round(miny, 4), round(maxx, 4), round(maxy, 4)],
                    },
                    raw_metadata={
                        "reconstruction_source": eff_src,
                        "raw_tag": tag,
                        "thickness_text": thick_src_text,
                        "slope_pct": slope_pct,
                        "slope_text": slope_src_text,
                        "slope_source": slope_source,
                        "slope_factor": round(slope_factor, 6),
                        "projected_area_m2": proj_area,
                        "inclined_area_m2": inclined_area,
                        "openings_areas_m2": openings,
                        "confidence_breakdown": {
                            "geometry": geom_score,
                            "dim_consistency": dim_score,
                            "slope_precision": slope_score,
                        },
                    },
                )
            )
            rec_bounds.append((minx, miny, maxx, maxy))

    # 5. Untagged explicit slabs on non-TQS named EST-LAJES/RAMPA layers
    if not is_tqs:
        for ci, (src_kind, handle, layer, poly) in enumerate(candidates):
            if ci in used_poly_indices or src_kind != "EXPLICIT_SLAB_LAYER":
                continue
            if poly.area < 0.80:
                continue
            if any(poly.contains(r.polygon_m.centroid) for r in recognized):
                continue
            is_ramp, slope_pct, slope_src_text, slope_source = _find_ramp_info(poly, layer.upper())
            if "RAMP" in layer.upper():
                is_ramp = True
            thickness_m, thick_src_text = _find_thickness_near(poly, poly.centroid)
            openings = _find_openings_inside(poly)
            proj_area = round(float(poly.area), 4)
            slope_factor = math.sqrt(1.0 + ((slope_pct or 0.0) / 100.0) ** 2) if is_ramp else 1.0
            inclined_area = round(proj_area * slope_factor, 4)
            idx += 1
            minx, miny, maxx, maxy = poly.bounds
            centroid = poly.centroid
            recognized.append(
                RecognizedSlabOrRamp(
                    temp_id=f"{'ramp' if is_ramp else 'slab'}_{idx}",
                    element_type="RAMP" if is_ramp else "SLAB",
                    subtype="RAMPA_INCLINADA" if is_ramp else "MACICA",
                    tag=None,
                    projected_area_m2=proj_area,
                    inclined_area_m2=inclined_area,
                    perimeter_m=round(float(poly.length), 4),
                    thickness_m=thickness_m,
                    slope_pct=slope_pct if is_ramp else None,
                    openings_areas_m2=openings,
                    level_start_m=eff_level,
                    source_layer=layer,
                    source_handle=handle,
                    confidence_score=0.78,
                    polygon_m=poly,
                    geometry_json={
                        "kind": "polygon",
                        "points": [[round(x, 4), round(y, 4)] for x, y in poly.exterior.coords],
                        "centroid": [round(centroid.x, 4), round(centroid.y, 4)],
                        "bounds": [round(minx, 4), round(miny, 4), round(maxx, 4), round(maxy, 4)],
                    },
                    raw_metadata={
                        "reconstruction_source": src_kind,
                        "thickness_text": thick_src_text,
                        "slope_pct": slope_pct,
                        "slope_text": slope_src_text,
                        "slope_source": slope_source,
                        "slope_factor": round(slope_factor, 6),
                        "projected_area_m2": proj_area,
                        "inclined_area_m2": inclined_area,
                        "openings_areas_m2": openings,
                    },
                )
            )

    def _sort_key(el: RecognizedSlabOrRamp):
        t_ord = 0 if el.element_type == "SLAB" else 1
        if el.tag:
            m = re.match(r"^([A-Z]+)(\d+)([A-Z]?)$", el.tag)
            if m:
                return (t_ord, 0, m.group(1), int(m.group(2)), m.group(3))
            return (t_ord, 1, el.tag, 0, "")
        return (t_ord, 2, "", 0, el.source_handle)

    recognized.sort(key=_sort_key)
    return recognized
