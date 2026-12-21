"""Deterministic Structural Beam (Viga) Recognizer via Parallel-Face Pairing & Collinear Grouping.

Works on both named CAD layers (EST-VIGAS, VIGA, S-BEAM) and Brazilian TQS numeric layers
(Layer 1=Beam edges, Layer 8=V## tags, Layer 11=b/h sections like 19/50, 30/50, 19/340).
Key engineering invariants:
- Extracts clear spans directly between parallel opposing beam face segments (zero pillar overlap).
- Associates beam tags (V## / VP## / VB## / VT## / VI##) and cross-sections (bw / h) along collinear axes.
- Determines left & right adjacent slab thicknesses from recognized slabs for exact formwork deductions
  and automatic BORDER vs CONVENTIONAL beam classification.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any

from shapely.geometry import LineString, Point, Polygon, box
from shapely.strtree import STRtree

from app.engine.dxf_parser import DxfParseResult, ExtractedSegment, ExtractedText
from app.engine.pillar_recognizer import RecognizedPillar
from app.engine.slab_recognizer import RecognizedSlabOrRamp


_BEAM_TAG_RE = re.compile(r"\b(V(?:P|B|T|I|F|E|A)?[-_ ]?\d{1,4}[A-Z]?)\b", re.IGNORECASE)
_BEAM_SEC_RE = re.compile(r"\b(\d+(?:[.,]\d+)?)\s*[/xX×]\s*(\d+(?:[.,]\d+)?)\b")


@dataclass
class _BeamSpan:
    span_id: int
    polygon: Polygon
    width_m: float
    length_m: float
    angle_rad: float  # normalized in [0, pi)
    axis_offset: float  # signed perpendicular coordinate along normal
    axis_min: float  # projection start along direction u
    axis_max: float  # projection end along direction u
    ux: float
    uy: float
    nx: float
    ny: float
    cx: float
    cy: float
    layer: str
    handles: tuple[str, str]
    tag: str | None = None
    declared_bw_m: float | None = None
    declared_h_m: float | None = None
    left_slab_h_m: float = 0.0
    right_slab_h_m: float = 0.0
    raw_texts: list[str] = field(default_factory=list)


@dataclass
class RecognizedBeam:
    temp_id: str
    tag: str | None
    subtype: str  # CONVENTIONAL | BORDER | INVERTED | TRANSITION | FOUNDATION
    width_m: float
    height_m: float | None
    length_m: float
    span_count: int
    left_slab_thickness_m: float
    right_slab_thickness_m: float
    level_start_m: float | None
    source_layer: str
    source_handle: str
    confidence_score: float
    polygons_m: list[Polygon]
    geometry_json: dict[str, Any]
    declared_bw_m: float | None = None
    raw_metadata: dict[str, Any] = field(default_factory=dict)


def _normalize_beam_tag(raw: str) -> str:
    cleaned = raw.upper().replace(" ", "").replace("-", "").replace("_", "")
    m = re.match(r"^(V[A-Z]?)(\d+)([A-Z]?)$", cleaned)
    if m:
        return f"{m.group(1)}{int(m.group(2)):02d}{m.group(3)}"
    return cleaned


def _parse_sec_cm_to_m(val_str: str) -> float:
    v = float(val_str.replace(",", "."))
    if v >= 500.0:
        return round(v / 1000.0, 4)
    if v >= 5.0:
        return round(v / 100.0, 4)
    return round(v, 4)


def _pair_parallel_beam_spans(
    segments: list[ExtractedSegment],
    pillars: list[RecognizedPillar],
    slabs: list[RecognizedSlabOrRamp],
    min_bw_m: float = 0.10,
    max_bw_m: float = 0.65,
    min_span_len_m: float = 0.25,
) -> list[_BeamSpan]:
    """Pair parallel opposing beam face segments into exact span rectangles via STRtree."""
    usable: list[tuple[ExtractedSegment, LineString, float, float, float, float]] = []
    for seg in segments:
        if seg.length_m < min_span_len_m:
            continue
        dx = seg.end_m[0] - seg.start_m[0]
        dy = seg.end_m[1] - seg.start_m[1]
        ux, uy = dx / seg.length_m, dy / seg.length_m
        if uy < -1e-6 or (abs(uy) <= 1e-6 and ux < 0):
            ux, uy = -ux, -uy
        nx, ny = -uy, ux
        usable.append((seg, LineString([seg.start_m, seg.end_m]), ux, uy, nx, ny))

    if len(usable) < 2:
        return []

    seg_tree = STRtree([u[1] for u in usable])
    pillar_polys = [p.polygon_m for p in pillars if p.polygon_m and not p.polygon_m.is_empty]
    pillar_tree = STRtree(pillar_polys) if pillar_polys else None
    slab_polys = [s.polygon_m.buffer(-0.04) for s in slabs if s.polygon_m and s.polygon_m.area > 0.5]
    slab_polys = [sp for sp in slab_polys if not sp.is_empty]
    slab_interior_tree = STRtree(slab_polys) if slab_polys else None

    raw_spans: list[_BeamSpan] = []
    seen_pairs: set[tuple[int, int]] = set()

    for i, (seg1, line1, ux1, uy1, nx1, ny1) in enumerate(usable):
        # Search for opposing parallel face within max_bw_m + small tolerance
        hits = seg_tree.query(line1.buffer(max_bw_m + 0.05))
        best_candidates: list[tuple[float, int, float, float, float, float]] = []

        p1a = seg1.start_m[0] * ux1 + seg1.start_m[1] * uy1
        p1b = seg1.end_m[0] * ux1 + seg1.end_m[1] * uy1
        t1_min, t1_max = min(p1a, p1b), max(p1a, p1b)
        n1 = seg1.start_m[0] * nx1 + seg1.start_m[1] * ny1

        for j_raw in hits:
            j = int(j_raw)
            if j <= i or (i, j) in seen_pairs:
                continue
            seg2, _line2, ux2, uy2, _nx2, _ny2 = usable[j]
            dot = abs(ux1 * ux2 + uy1 * uy2)
            if dot < 0.995:  # must be parallel within ~5.7 deg
                continue

            # Perpendicular distance between parallel lines
            n2a = seg2.start_m[0] * nx1 + seg2.start_m[1] * ny1
            n2b = seg2.end_m[0] * nx1 + seg2.end_m[1] * ny1
            n2 = 0.5 * (n2a + n2b)
            bw = abs(n2 - n1)
            if not (min_bw_m <= bw <= max_bw_m):
                continue

            # Longitudinal overlap
            p2a = seg2.start_m[0] * ux1 + seg2.start_m[1] * uy1
            p2b = seg2.end_m[0] * ux1 + seg2.end_m[1] * uy1
            t2_min, t2_max = min(p2a, p2b), max(p2a, p2b)
            ov_min = max(t1_min, t2_min)
            ov_max = min(t1_max, t2_max)
            ov_len = ov_max - ov_min
            if ov_len < min_span_len_m:
                continue

            # Check midpoint is not strictly inside a pillar OR inside an open slab interior
            t_mid = 0.5 * (ov_min + ov_max)
            n_mid = 0.5 * (n1 + n2)
            mx = t_mid * ux1 + n_mid * nx1
            my = t_mid * uy1 + n_mid * ny1
            mpt = Point(mx, my)
            if pillar_tree is not None:
                if any(pillar_polys[int(pi)].contains(mpt) for pi in pillar_tree.query(mpt)):
                    continue
            if slab_interior_tree is not None:
                if any(slab_polys[int(si)].contains(mpt) for si in slab_interior_tree.query(mpt)):
                    continue

            best_candidates.append((bw, j, ov_min, ov_max, n1, n2))

        # Keep closest valid opposing face(s) — a long continuous line can pair with multiple spans along its length
        best_candidates.sort(key=lambda x: (x[0], -(x[3] - x[2])))
        covered_intervals: list[tuple[float, float]] = []

        for bw, j, ov_min, ov_max, n_a, n_b in best_candidates:
            # Skip if this longitudinal interval of seg1 is already paired with a closer face!
            already = False
            for c_min, c_max in covered_intervals:
                inter = min(ov_max, c_max) - max(ov_min, c_min)
                if inter > 0.5 * (ov_max - ov_min):
                    already = True
                    break
            if already:
                continue

            seen_pairs.add((i, j))
            covered_intervals.append((ov_min, ov_max))
            n_lo, n_hi = min(n_a, n_b), max(n_a, n_b)

            c1 = (ov_min * ux1 + n_lo * nx1, ov_min * uy1 + n_lo * ny1)
            c2 = (ov_max * ux1 + n_lo * nx1, ov_max * uy1 + n_lo * ny1)
            c3 = (ov_max * ux1 + n_hi * nx1, ov_max * uy1 + n_hi * ny1)
            c4 = (ov_min * ux1 + n_hi * nx1, ov_min * uy1 + n_hi * ny1)
            poly = Polygon([c1, c2, c3, c4])
            if not poly.is_valid or poly.area < 0.02:
                continue

            seg2 = usable[j][0]
            angle_rad = math.atan2(uy1, ux1)
            if angle_rad < 0:
                angle_rad += math.pi
            t_mid = 0.5 * (ov_min + ov_max)
            n_mid = 0.5 * (n_lo + n_hi)
            raw_spans.append(
                _BeamSpan(
                    span_id=len(raw_spans) + 1,
                    polygon=poly,
                    width_m=round(bw, 4),
                    length_m=round(ov_max - ov_min, 4),
                    angle_rad=angle_rad,
                    axis_offset=round(n_mid, 4),
                    axis_min=round(ov_min, 4),
                    axis_max=round(ov_max, 4),
                    ux=ux1,
                    uy=uy1,
                    nx=nx1,
                    ny=ny1,
                    cx=round(t_mid * ux1 + n_mid * nx1, 4),
                    cy=round(t_mid * uy1 + n_mid * ny1, 4),
                    layer=seg1.layer,
                    handles=(seg1.handle, seg2.handle),
                )
            )

    # Deduplicate overlapping span rectangles (keep narrower/cleaner beam face pair if nested)
    if len(raw_spans) <= 1:
        return raw_spans
    raw_spans.sort(key=lambda s: (s.width_m, -s.length_m))
    kept: list[_BeamSpan] = []
    kept_polys: list[Polygon] = []
    for sp in raw_spans:
        dup = False
        for kp in kept_polys:
            if not sp.polygon.intersects(kp):
                continue
            inter = float(sp.polygon.intersection(kp).area)
            if inter > 0.55 * min(sp.polygon.area, kp.area):
                dup = True
                break
        if not dup:
            kept.append(sp)
            kept_polys.append(sp.polygon)
    return kept


def recognize_beams(
    parse_result: DxfParseResult,
    pillars: list[RecognizedPillar],
    slabs: list[RecognizedSlabOrRamp],
    *,
    level_start_m: float | None = None,
) -> list[RecognizedBeam]:
    """Recognize structural beams, match V## tags + b/h sections, and compute adjacent slab formwork deductions."""
    is_tqs = parse_result.is_tqs_convention
    spans = _pair_parallel_beam_spans(parse_result.beam_segments, pillars, slabs)
    if not spans:
        return []

    # 1. Index beam tags (TQS layer 8 or any V## text) and beam sections (TQS layer 11 or b/h text)
    tag_items: list[tuple[str, ExtractedText, Point]] = []
    sec_items: list[tuple[float, float, ExtractedText, Point]] = []

    for txt in parse_result.texts:
        pt = Point(txt.position_m[0], txt.position_m[1])
        # Tags
        if is_tqs:
            if txt.layer == "8":
                m = _BEAM_TAG_RE.search(txt.text)
                if m:
                    tag_items.append((_normalize_beam_tag(m.group(1)), txt, pt))
            if txt.layer == "11":
                sm = _BEAM_SEC_RE.search(txt.text)
                if sm:
                    bw = _parse_sec_cm_to_m(sm.group(1))
                    bh = _parse_sec_cm_to_m(sm.group(2))
                    if 0.08 <= bw <= 1.50 and 0.12 <= bh <= 6.00:
                        sec_items.append((bw, bh, txt, pt))
        else:
            m = _BEAM_TAG_RE.search(txt.text)
            if m and not txt.text.upper().startswith("P"):
                tag_items.append((_normalize_beam_tag(m.group(1)), txt, pt))
                sm = _BEAM_SEC_RE.search(txt.text)
                if sm:
                    bw = _parse_sec_cm_to_m(sm.group(1))
                    bh = _parse_sec_cm_to_m(sm.group(2))
                    if 0.08 <= bw <= 1.50 and 0.12 <= bh <= 6.00:
                        sec_items.append((bw, bh, txt, pt))
            elif "VIG" in txt.layer.upper() or "BEAM" in txt.layer.upper():
                sm = _BEAM_SEC_RE.search(txt.text)
                if sm:
                    bw = _parse_sec_cm_to_m(sm.group(1))
                    bh = _parse_sec_cm_to_m(sm.group(2))
                    if 0.08 <= bw <= 1.50 and 0.12 <= bh <= 6.00:
                        sec_items.append((bw, bh, txt, pt))

    tag_tree = STRtree([x[2] for x in tag_items]) if tag_items else None
    sec_tree = STRtree([x[3] for x in sec_items]) if sec_items else None

    # 2. Index slabs to measure left/right adjacent slab thickness per beam span
    slab_polys = [s.polygon_m for s in slabs]
    slab_tree = STRtree(slab_polys) if slab_polys else None

    for sp in spans:
        # Check left (+n) and right (-n) probe points just outside each beam face
        probe_offset = (sp.width_m / 2.0) + 0.18
        left_pt = Point(sp.cx + sp.nx * probe_offset, sp.cy + sp.ny * probe_offset)
        right_pt = Point(sp.cx - sp.nx * probe_offset, sp.cy - sp.ny * probe_offset)
        if slab_tree is not None:
            for si in slab_tree.query(left_pt):
                s_obj = slabs[int(si)]
                if s_obj.polygon_m.buffer(0.10).contains(left_pt) and s_obj.thickness_m:
                    sp.left_slab_h_m = max(sp.left_slab_h_m, s_obj.thickness_m)
            for si in slab_tree.query(right_pt):
                s_obj = slabs[int(si)]
                if s_obj.polygon_m.buffer(0.10).contains(right_pt) and s_obj.thickness_m:
                    sp.right_slab_h_m = max(sp.right_slab_h_m, s_obj.thickness_m)

        # Match nearest section text along span
        if sec_tree is not None:
            qbox = sp.polygon.buffer(1.1)
            best_sec = None
            for si in sec_tree.query(qbox):
                bw, bh, t_obj, t_pt = sec_items[int(si)]
                # Lateral distance from beam centerline & longitudinal margin
                lat_d = abs((t_pt.x * sp.nx + t_pt.y * sp.ny) - sp.axis_offset)
                lon_pos = t_pt.x * sp.ux + t_pt.y * sp.uy
                if lat_d > 0.85 or lon_pos < sp.axis_min - 1.2 or lon_pos > sp.axis_max + 1.2:
                    continue
                bw_diff = abs(bw - sp.width_m)
                score = lat_d + bw_diff * 4.0 + 0.1 * float(sp.polygon.distance(t_pt))
                if best_sec is None or score < best_sec[0]:
                    best_sec = (score, bw, bh, t_obj.text)
            if best_sec is not None:
                sp.declared_bw_m = best_sec[1]
                sp.declared_h_m = best_sec[2]
                sp.raw_texts.append(best_sec[3])

        # Match nearest beam tag along span
        if tag_tree is not None:
            qbox = sp.polygon.buffer(1.4)
            best_tag = None
            for ti in tag_tree.query(qbox):
                tag_str, t_obj, t_pt = tag_items[int(ti)]
                lat_d = abs((t_pt.x * sp.nx + t_pt.y * sp.ny) - sp.axis_offset)
                lon_pos = t_pt.x * sp.ux + t_pt.y * sp.uy
                if lat_d > 0.90 or lon_pos < sp.axis_min - 1.6 or lon_pos > sp.axis_max + 1.6:
                    continue
                d = float(sp.polygon.distance(t_pt))
                score = lat_d * 2.0 + d
                if best_tag is None or score < best_tag[0]:
                    best_tag = (score, tag_str, t_obj.text)
            if best_tag is not None:
                sp.tag = best_tag[1]
                sp.raw_texts.append(best_tag[2])

    # 3. Collinear Beam Line Propagation (connect aligned multi-span continuous beams like V42 across pillars!)
    visited: set[int] = set()
    collinear_groups: list[list[_BeamSpan]] = []

    for i, sp in enumerate(spans):
        if i in visited:
            continue
        group = [sp]
        visited.add(i)
        changed = True
        while changed:
            changed = False
            g_min = min(x.axis_min for x in group)
            g_max = max(x.axis_max for x in group)
            g_off = sum(x.axis_offset for x in group) / len(group)
            for j, cand in enumerate(spans):
                if j in visited:
                    continue
                # Must be nearly parallel & collinear
                if abs(sp.ux * cand.ux + sp.uy * cand.uy) < 0.996:
                    continue
                # Align normal sign before comparing axis_offset
                sign = 1.0 if (sp.nx * cand.nx + sp.ny * cand.ny) >= 0 else -1.0
                if abs(cand.axis_offset * sign - g_off) > 0.28:
                    continue
                # Longitudinal gap across pillar / cross-beam <= 4.0 m
                gap = max(cand.axis_min - g_max, g_min - cand.axis_max)
                if gap <= 4.0:
                    # Don't merge two spans that already carry two DIFFERENT explicit beam tags!
                    group_tags = {x.tag for x in group if x.tag}
                    if cand.tag and group_tags and cand.tag not in group_tags:
                        continue
                    group.append(cand)
                    visited.add(j)
                    changed = True
        collinear_groups.append(group)

    # Propagate tag and section across spans of the same continuous beam line
    for grp in collinear_groups:
        tags = [s.tag for s in grp if s.tag]
        dominant_tag = max(set(tags), key=tags.count) if tags else None
        secs = [(s.declared_bw_m, s.declared_h_m) for s in grp if s.declared_h_m]
        dominant_sec = max(set(secs), key=secs.count) if secs else None
        for s in grp:
            if not s.tag and dominant_tag:
                s.tag = dominant_tag
            if not s.declared_h_m and dominant_sec:
                s.declared_bw_m, s.declared_h_m = dominant_sec

    # 4. Aggregate spans into clean RecognizedBeam entities grouped by (tag, rounded_width, height)
    #    (untagged collinear lines stay grouped per collinear line!)
    grouped_beams: dict[tuple, list[_BeamSpan]] = {}
    for g_idx, grp in enumerate(collinear_groups):
        for sp in grp:
            w_key = round(sp.width_m, 2)
            h_key = round(sp.declared_h_m, 2) if sp.declared_h_m else None
            key = (sp.tag or f"__UNTAGGED_LINE_{g_idx}", w_key, h_key)
            grouped_beams.setdefault(key, []).append(sp)

    recognized: list[RecognizedBeam] = []
    idx = 0
    for (tag_key, _wk, h_val), sp_list in grouped_beams.items():
        tag = None if tag_key.startswith("__UNTAGGED_LINE_") else tag_key
        total_len = round(sum(s.length_m for s in sp_list), 4)
        # Filter out non-structural micro-artifacts (e.g. detail/cut lines on Layer 1 without tag OR section)
        if tag is None and h_val is None and total_len < 1.2:
            continue
        if is_tqs and tag is None and h_val is None:
            # In TQS, genuine beams always carry Layer 8 tag or Layer 11 section along their collinear line
            continue
        # Weighted average width by span length
        avg_w = round(sum(s.width_m * s.length_m for s in sp_list) / total_len, 4) if total_len > 0 else sp_list[0].width_m
        decl_bws = [s.declared_bw_m for s in sp_list if s.declared_bw_m]
        decl_bw = round(sum(decl_bws) / len(decl_bws), 4) if decl_bws else None

        # Weighted average left/right adjacent slab thickness
        avg_left = round(sum(s.left_slab_h_m * s.length_m for s in sp_list) / total_len, 4) if total_len > 0 else 0.0
        avg_right = round(sum(s.right_slab_h_m * s.length_m for s in sp_list) / total_len, 4) if total_len > 0 else 0.0

        # Subtype classification
        all_txt = " ".join(t for s in sp_list for t in s.raw_texts).upper()
        if (tag and tag.startswith("VI")) or "INV" in all_txt:
            subtype = "INVERTED"
        elif (tag and tag.startswith("VT")) or "TRANS" in all_txt:
            subtype = "TRANSITION"
        elif (tag and (tag.startswith("VB") or tag.startswith("VF"))) or "BALDR" in all_txt:
            subtype = "FOUNDATION"
        elif (avg_left > 0) != (avg_right > 0):
            subtype = "BORDER"
        else:
            subtype = "CONVENTIONAL"

        idx += 1
        polys = [s.polygon for s in sp_list]
        all_pts = [pt for poly in polys for pt in poly.exterior.coords]
        xs = [p[0] for p in all_pts]
        ys = [p[1] for p in all_pts]
        longest = max(sp_list, key=lambda s: s.length_m)

        recognized.append(
            RecognizedBeam(
                temp_id=f"beam_{idx}",
                tag=tag,
                subtype=subtype,
                width_m=avg_w,
                height_m=h_val,
                length_m=total_len,
                span_count=len(sp_list),
                left_slab_thickness_m=avg_left,
                right_slab_thickness_m=avg_right,
                level_start_m=level_start_m,
                source_layer=sp_list[0].layer,
                source_handle=f"{sp_list[0].handles[0]}..({len(sp_list)}v)",
                confidence_score=0.95 if (tag and h_val) else (0.82 if h_val else 0.68),
                polygons_m=polys,
                geometry_json={
                    "kind": "multipolygon",
                    "polygons": [[[round(x, 4), round(y, 4)] for x, y in poly.exterior.coords] for poly in polys],
                    "centroid": [longest.cx, longest.cy],
                    "bounds": [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)],
                },
                declared_bw_m=decl_bw,
                raw_metadata={
                    "span_count": len(sp_list),
                    "spans_lengths_m": [s.length_m for s in sp_list],
                    "declared_bw_m": decl_bw,
                    "left_slab_thickness_m": avg_left,
                    "right_slab_thickness_m": avg_right,
                    "matched_texts": sorted(set(t for s in sp_list for t in s.raw_texts))[:10],
                },
            )
        )

    def _sort_key(b: RecognizedBeam):
        if b.tag:
            m = re.match(r"^([A-Z]+)(\d+)([A-Z]?)$", b.tag)
            if m:
                return (0, m.group(1), int(m.group(2)), m.group(3), b.height_m or 0)
            return (1, b.tag, 0, "", b.height_m or 0)
        return (2, "", 0, "", -b.length_m)

    recognized.sort(key=_sort_key)
    return recognized
