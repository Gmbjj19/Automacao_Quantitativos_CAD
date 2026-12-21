"""Deterministic Structural Foundation Recognizer (Sprint E3).

Recognizes:
- PILE_CAP (Blocos de coroamento / blocos sobre estacas: BL01, BL29A, BLOCO 1)
  with automatic nested pile counting inside the cap polygon.
- FOOTING_TRUNCATED (Sapatas piramidais / tronco de pirâmide: S01, SAP01, Z01)
  with automatic nested pedestal/neck ring detection (`top_length_m`, `top_width_m`, `h0`).
- FOOTING_RECTANGULAR (Sapatas retas / blocos prismáticos).
- PILE (Estacas / Tubulões isolados: EST01, E01, TUB01, circles on ESTACA/TUBULAO layers).

Safety invariants:
- Zero false positives on regular superstructure floors: only accepts geometries on
  explicit foundation layers (or custom mapped foundation layers) OR explicitly carrying
  foundation tags (`BL##`, `SAP##`, `S##` on foundation context, `EST##`, `TUB##`).
- Never fabricates missing foundation height/depth: leaves `height_m = None` so the
  auditor flags `MISSING_FOUNDATION_HEIGHT` (CRITICAL) until confirmed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any

from shapely.geometry import Point, Polygon, box
from shapely.strtree import STRtree

from app.engine.dxf_parser import DxfParseResult, ExtractedText
from app.engine.pillar_recognizer import RecognizedPillar


_PILE_CAP_TAG_RE = re.compile(r"\b(BL(?:OCO)?[-_ ]?\d{1,4}[A-Z]?)\b", re.IGNORECASE)
_FOOTING_TAG_RE = re.compile(r"\b(SAP(?:ATA)?[-_ ]?\d{1,4}[A-Z]?|S[-_ ]?\d{1,3}[A-Z]?|Z[-_ ]?\d{1,3}[A-Z]?)\b", re.IGNORECASE)
_PILE_TAG_RE = re.compile(r"\b((?:EST(?:ACA)?|TUB(?:UL[ÃA]O)?)[-_ ]?\d{1,4}[A-Z]?)\b", re.IGNORECASE)

_HEIGHT_H_RE = re.compile(r"\b(?:H|ALT(?:URA)?)\s*=\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?\b", re.IGNORECASE)
_SKIRT_H0_RE = re.compile(r"\b(?:H0|H_?BASE|SAIA)\s*=\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?\b", re.IGNORECASE)
_DEPTH_L_RE = re.compile(r"\b(?:L|COMP\.?|PROF\.?)\s*=\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?\b", re.IGNORECASE)
_DIM_3D_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[xX×/]\s*(\d+(?:[.,]\d+)?)\s*[xX×/]\s*(\d+(?:[.,]\d+)?)")
_PILE_DIAM_RE = re.compile(r"(?:Ø|ø|DIAM\.?\s*)(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?", re.IGNORECASE)


@dataclass
class RecognizedFoundation:
    temp_id: str
    tag: str | None
    subtype: str  # PILE_CAP | FOOTING_TRUNCATED | FOOTING_RECTANGULAR | PILE
    width_m: float | None
    length_m: float | None
    height_m: float | None
    diameter_m: float | None
    top_width_m: float | None
    top_length_m: float | None
    base_skirt_height_m: float
    section_area_m2: float
    perimeter_m: float
    nested_piles_count: int
    nested_pile_diameter_m: float | None
    level_start_m: float | None
    source_layer: str
    source_handle: str
    confidence_score: float
    polygon_m: Polygon
    geometry_json: dict[str, Any]
    raw_metadata: dict[str, Any] = field(default_factory=dict)


def _parse_num(s: str) -> float:
    return float(s.replace(",", "."))


def _norm_height_m(val: float, unit: str | None, is_pile_depth: bool = False) -> float:
    u = (unit or "").lower()
    if u == "mm" or (not u and val >= 500.0):
        return round(val / 1000.0, 4)
    if u == "cm" or (not u and not is_pile_depth and val >= 15.0):
        return round(val / 100.0, 4)
    return round(val, 4)


def _norm_tag(raw: str) -> str:
    s = raw.upper().replace(" ", "").replace("-", "").replace("_", "")
    s = re.sub(r"^BLOCO", "BL", s)
    s = re.sub(r"^SAPATA", "SAP", s)
    s = re.sub(r"^ESTACA", "EST", s)
    s = re.sub(r"^TUBUL[ÃA]O", "TUB", s)
    m = re.match(r"^([A-Z]+)(\d+)([A-Z]?)$", s)
    if m:
        return f"{m.group(1)}{int(m.group(2)):02d}{m.group(3)}"
    return s


def recognize_foundations(
    parse_result: DxfParseResult,
    pillars: list[RecognizedPillar],
    *,
    level_start_m: float | None = None,
) -> list[RecognizedFoundation]:
    """Recognize structural foundation blocks, footings (rectangular/truncated) and piles."""
    profile = parse_result.cad_profile
    excluded = parse_result.excluded_detail_handles or set()
    eff_level = level_start_m if level_start_m is not None else parse_result.detected_floor_elevation_m

    pillar_handles = {p.source_handle for p in pillars}
    pillar_polys = [p.polygon_m for p in pillars if p.polygon_m and not p.polygon_m.is_empty]
    pillar_centers = [
        (float(p.geometry_json["centroid"][0]), float(p.geometry_json["centroid"][1]))
        for p in pillars
        if p.geometry_json and p.geometry_json.get("centroid")
    ]
    pillar_tree = STRtree(pillar_polys) if pillar_polys else None

    # Index all texts
    txt_pts = [Point(t.position_m[0], t.position_m[1]) for t in parse_result.texts]
    txt_tree = STRtree(txt_pts) if txt_pts else None

    # Pre-index candidate circles that could represent piles inside a pile cap (0.20m <= D <= 1.60m),
    # explicitly excluding recognized circular pillars and architectural reference layers (e.g. TQS layer 99).
    def _is_valid_pile_circle(ci: Any) -> bool:
        if ci.handle in excluded or ci.handle in pillar_handles:
            return False
        if not (0.10 <= ci.radius_m <= 0.85):
            return False
        if profile.is_pillar_layer(ci.layer):
            return False
        ly_norm = ci.layer.strip().lstrip("0") or "0"
        if profile.profile_name == "TQS_NUMERIC" and ly_norm in {"99", "2", "3", "4"}:
            return False
        if "ARQ" in ci.layer.upper():
            return False
        cx, cy = ci.center_m
        for px, py in pillar_centers:
            if math.hypot(cx - px, cy - py) <= 0.12:
                return False
        return True

    pile_circles = [ci for ci in parse_result.circles if _is_valid_pile_circle(ci)]
    pile_circ_pts = [Point(ci.center_m[0], ci.center_m[1]) for ci in pile_circles]
    pile_circ_tree = STRtree(pile_circ_pts) if pile_circ_pts else None

    # 1. Gather candidate foundation polygons (excluding margin details and recognized pillars)
    cand_polys: list[tuple[str, str, Polygon, bool]] = []  # (handle, layer, poly, on_fnd_layer)
    for ep in parse_result.polygons:
        if ep.handle in excluded or ep.handle in pillar_handles:
            continue
        poly = ep.polygon_m
        if poly.is_empty or not (0.20 <= poly.area <= 120.0):
            continue
        on_fnd_ly = profile.is_foundation_layer(ep.layer)
        # On TQS/named sheets, skip beam/slab/pillar polygons unless on foundation layer
        if not on_fnd_ly:
            if profile.is_pillar_layer(ep.layer) or profile.is_slab_layer(ep.layer):
                continue
        cand_polys.append((ep.handle, ep.layer, poly, on_fnd_ly))

    # Detect nested inner rings (e.g. truncated footing top neck drawn as inner polygon on foundation layer)
    nested_child_indices: set[int] = set()
    inner_neck_by_parent: dict[int, Polygon] = {}
    if len(cand_polys) > 1:
        cp_tree = STRtree([c[2] for c in cand_polys])
        for i, (_hi, _li, poly_i, on_fnd_i) in enumerate(cand_polys):
            for j_raw in cp_tree.query(poly_i, predicate="contains"):
                j = int(j_raw)
                if j == i:
                    continue
                poly_j = cand_polys[j][2]
                ratio = poly_j.area / poly_i.area if poly_i.area > 0 else 1.0
                if 0.04 <= ratio <= 0.60 and (on_fnd_i or cand_polys[j][3]):
                    nested_child_indices.add(j)
                    prev = inner_neck_by_parent.get(i)
                    if prev is None or poly_j.area > prev.area:
                        inner_neck_by_parent[i] = poly_j

    recognized: list[RecognizedFoundation] = []
    used_pile_circle_handles: set[str] = set()
    idx = 0

    for i, (handle, layer, poly, on_fnd_ly) in enumerate(cand_polys):
        if i in nested_child_indices:
            continue

        # Gather nearby texts within 2.0 m
        local_texts: list[tuple[float, ExtractedText]] = []
        if txt_tree is not None:
            qbox = poly.buffer(2.0)
            for ti in txt_tree.query(qbox):
                t_obj = parse_result.texts[int(ti)]
                t_pt = txt_pts[int(ti)]
                d = 0.0 if poly.contains(t_pt) else float(poly.distance(t_pt))
                if d <= 2.0:
                    local_texts.append((d, t_obj))
        local_texts.sort(key=lambda x: x[0])

        # Identify explicit foundation tag
        tag: str | None = None
        inferred_kind: str | None = None  # PILE_CAP | FOOTING
        for _d, t in local_texts:
            if "BLOCO PARA" in t.text.upper():
                continue
            m_bl = _PILE_CAP_TAG_RE.search(t.text)
            if m_bl:
                tag = _norm_tag(m_bl.group(1))
                inferred_kind = "PILE_CAP"
                break
            m_sap = _FOOTING_TAG_RE.search(t.text)
            if m_sap:
                # Guard: generic "S1" only accepted on foundation layer or with explicit "SAP" / "Z" prefix!
                tok = m_sap.group(1).upper()
                if on_fnd_ly or tok.startswith(("SAP", "Z")):
                    tag = _norm_tag(tok)
                    inferred_kind = "FOOTING"
                    break

        # Strict zero-false-positive gate: must be on explicit foundation layer OR carry unambiguous BL##/SAP## tag
        if not on_fnd_ly and not tag:
            continue

        # Exclude polygons that are identical to an existing pillar (IoU > 0.85)
        if pillar_tree is not None:
            is_dup_pillar = False
            for pi in pillar_tree.query(poly, predicate="intersects"):
                pp = pillar_polys[int(pi)]
                inter = float(poly.intersection(pp).area)
                uni = float(poly.union(pp).area)
                if uni > 0 and (inter / uni) > 0.85:
                    is_dup_pillar = True
                    break
            if is_dup_pillar:
                continue

        # Compute oriented bounding box dimensions (width <= length)
        mrr = poly.minimum_rotated_rectangle
        mrr_coords = list(mrr.exterior.coords)
        s1 = math.hypot(mrr_coords[1][0] - mrr_coords[0][0], mrr_coords[1][1] - mrr_coords[0][1])
        s2 = math.hypot(mrr_coords[2][0] - mrr_coords[1][0], mrr_coords[2][1] - mrr_coords[1][1])
        w_m = round(min(s1, s2), 4)
        l_m = round(max(s1, s2), 4)

        # Extract height H, skirt height h0, and optional 3D dimensions (L x C x H)
        height_m: float | None = None
        skirt_h0_m = 0.0
        matched_txts: list[str] = []
        for _d, t in local_texts:
            if height_m is None:
                mh = _HEIGHT_H_RE.search(t.text)
                if mh:
                    hv = _norm_height_m(_parse_num(mh.group(1)), mh.group(2))
                    if 0.15 <= hv <= 6.0:
                        height_m = hv
                        matched_txts.append(t.text)
                else:
                    m3 = _DIM_3D_RE.search(t.text)
                    if m3:
                        hv = _norm_height_m(_parse_num(m3.group(3)), None)
                        if 0.15 <= hv <= 6.0:
                            height_m = hv
                            matched_txts.append(t.text)
            if skirt_h0_m == 0.0:
                ms = _SKIRT_H0_RE.search(t.text)
                if ms:
                    sv = _norm_height_m(_parse_num(ms.group(1)), ms.group(2))
                    if 0.05 <= sv <= 3.0:
                        skirt_h0_m = sv
                        matched_txts.append(t.text)

        # Count nested piles inside polygon (deduplicating concentric double-line casings within 0.12m)
        nested_piles = 0
        pile_diams: list[float] = []
        seen_pile_centers: list[tuple[float, float]] = []
        if pile_circ_tree is not None:
            for ci_raw in pile_circ_tree.query(poly):
                ci_idx = int(ci_raw)
                if poly.contains(pile_circ_pts[ci_idx]):
                    c_obj = pile_circles[ci_idx]
                    cx, cy = c_obj.center_m
                    if any(math.hypot(cx - sx, cy - sy) <= 0.12 for sx, sy in seen_pile_centers):
                        used_pile_circle_handles.add(c_obj.handle)
                        continue
                    seen_pile_centers.append((cx, cy))
                    nested_piles += 1
                    pile_diams.append(round(2.0 * c_obj.radius_m, 4))
                    used_pile_circle_handles.add(c_obj.handle)

        # Determine subtype (PILE_CAP vs FOOTING_TRUNCATED vs FOOTING_RECTANGULAR)
        top_w: float | None = None
        top_l: float | None = None
        inner_neck = inner_neck_by_parent.get(i)

        if inferred_kind == "PILE_CAP" or nested_piles >= 1 or "BLOC" in layer.upper() or "ENCEP" in layer.upper():
            subtype = "PILE_CAP"
        elif inner_neck is not None:
            subtype = "FOOTING_TRUNCATED"
            nmrr = list(inner_neck.minimum_rotated_rectangle.exterior.coords)
            ns1 = math.hypot(nmrr[1][0] - nmrr[0][0], nmrr[1][1] - nmrr[0][1])
            ns2 = math.hypot(nmrr[2][0] - nmrr[1][0], nmrr[2][1] - nmrr[1][1])
            top_w = round(min(ns1, ns2), 4)
            top_l = round(max(ns1, ns2), 4)
        else:
            # Also check if a recognized pillar sits inside a footing polygon -> truncated pedestal top!
            if pillar_tree is not None and (inferred_kind == "FOOTING" or "SAP" in layer.upper() or "ZAP" in layer.upper()):
                inside_pil = [
                    pillar_polys[int(pi)]
                    for pi in pillar_tree.query(poly)
                    if poly.contains(pillar_polys[int(pi)].centroid) and pillar_polys[int(pi)].area < poly.area * 0.55
                ]
                if inside_pil and skirt_h0_m > 0:
                    subtype = "FOOTING_TRUNCATED"
                    pmrr = list(inside_pil[0].minimum_rotated_rectangle.exterior.coords)
                    ps1 = math.hypot(pmrr[1][0] - pmrr[0][0], pmrr[1][1] - pmrr[0][1])
                    ps2 = math.hypot(pmrr[2][0] - pmrr[1][0], pmrr[2][1] - pmrr[1][1])
                    top_w = round(min(ps1, ps2), 4)
                    top_l = round(max(ps1, ps2), 4)
                else:
                    subtype = "FOOTING_RECTANGULAR"
            else:
                subtype = "FOOTING_RECTANGULAR"

        avg_pile_d = round(sum(pile_diams) / len(pile_diams), 4) if pile_diams else None
        idx += 1
        minx, miny, maxx, maxy = poly.bounds
        centroid = poly.centroid
        conf = round(0.95 if (tag and height_m) else (0.82 if (on_fnd_ly and height_m) else 0.72), 2)

        recognized.append(
            RecognizedFoundation(
                temp_id=f"fnd_{idx}",
                tag=tag,
                subtype=subtype,
                width_m=w_m,
                length_m=l_m,
                height_m=height_m,
                diameter_m=None,
                top_width_m=top_w,
                top_length_m=top_l,
                base_skirt_height_m=skirt_h0_m,
                section_area_m2=round(float(poly.area), 6),
                perimeter_m=round(float(poly.length), 6),
                nested_piles_count=nested_piles,
                nested_pile_diameter_m=avg_pile_d,
                level_start_m=eff_level,
                source_layer=layer,
                source_handle=handle,
                confidence_score=conf,
                polygon_m=poly,
                geometry_json={
                    "kind": "polygon",
                    "points": [[round(x, 4), round(y, 4)] for x, y in poly.exterior.coords],
                    "centroid": [round(centroid.x, 4), round(centroid.y, 4)],
                    "bounds": [round(minx, 4), round(miny, 4), round(maxx, 4), round(maxy, 4)],
                },
                raw_metadata={
                    "nested_piles_count": nested_piles,
                    "nested_pile_diameter_m": avg_pile_d,
                    "top_width_m": top_w,
                    "top_length_m": top_l,
                    "base_skirt_height_m": skirt_h0_m,
                    "matched_texts": matched_txts[:6],
                    "cad_profile": profile.profile_name,
                },
            )
        )

    # 2. Standalone Piles / Caissons on explicit ESTACA / TUBULAO / PILE layers
    for ci in pile_circles:
        if ci.handle in used_pile_circle_handles:
            continue
        ly_u = ci.layer.upper()
        on_pile_ly = any(k in ly_u for k in ("ESTACA", "TUBUL", "PILE", "BROCA", "HELICE", "RAIZ")) or (
            profile.is_foundation_layer(ci.layer) and not profile.is_pillar_layer(ci.layer)
        )
        if not on_pile_ly:
            continue

        cpt = Point(ci.center_m[0], ci.center_m[1])
        tag = None
        depth_m: float | None = None
        matched_txts = []
        if txt_tree is not None:
            for ti in txt_tree.query(cpt.buffer(1.6)):
                t_obj = parse_result.texts[int(ti)]
                if cpt.distance(txt_pts[int(ti)]) > 1.6:
                    continue
                if tag is None:
                    mp = _PILE_TAG_RE.search(t_obj.text)
                    if mp:
                        tag = _norm_tag(mp.group(1))
                        matched_txts.append(t_obj.text)
                if depth_m is None:
                    ml = _DEPTH_L_RE.search(t_obj.text) or _HEIGHT_H_RE.search(t_obj.text)
                    if ml:
                        dv = _norm_height_m(_parse_num(ml.group(1)), ml.group(2), is_pile_depth=True)
                        if 0.5 <= dv <= 60.0:
                            depth_m = dv
                            matched_txts.append(t_obj.text)

        diam = round(2.0 * ci.radius_m, 4)
        area = round(math.pi * ci.radius_m * ci.radius_m, 6)
        perim = round(2.0 * math.pi * ci.radius_m, 6)
        cpoly = cpt.buffer(ci.radius_m, quad_segs=24)
        cx, cy = ci.center_m
        r = ci.radius_m
        idx += 1

        recognized.append(
            RecognizedFoundation(
                temp_id=f"fnd_{idx}",
                tag=tag,
                subtype="PILE",
                width_m=None,
                length_m=None,
                height_m=depth_m,
                diameter_m=diam,
                top_width_m=None,
                top_length_m=None,
                base_skirt_height_m=0.0,
                section_area_m2=area,
                perimeter_m=perim,
                nested_piles_count=1,
                nested_pile_diameter_m=diam,
                level_start_m=eff_level,
                source_layer=ci.layer,
                source_handle=ci.handle,
                confidence_score=0.92 if (tag and depth_m) else 0.78,
                polygon_m=cpoly,
                geometry_json={
                    "kind": "circle",
                    "center": [round(cx, 4), round(cy, 4)],
                    "radius": round(r, 4),
                    "centroid": [round(cx, 4), round(cy, 4)],
                    "bounds": [round(cx - r, 4), round(cy - r, 4), round(cx + r, 4), round(cy + r, 4)],
                },
                raw_metadata={
                    "pile_diameter_m": diam,
                    "pile_depth_m": depth_m,
                    "matched_texts": matched_txts[:4],
                },
            )
        )

    recognized.sort(key=lambda f: (f.subtype, f.tag or "ZZZ", f.source_handle))
    return recognized
