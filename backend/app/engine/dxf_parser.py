"""High-Performance DXF Parser, Pre-Flight Validator and Geometric Normalizer (ezdxf + Shapely).

Supports named-layer CAD conventions (Eberick/Revit/AutoCAD: EST-PILARES, EST-VIGAS, EST-LAJES)
and Brazilian TQS numeric layer conventions with automatic leading-zero normalization
("01"->"1", "02"->"2", "03"->"3", "04"->"4", "07"->"7", "08"->"8", "09"->"9", "18", "64", "66").
"""

from __future__ import annotations

import collections
from dataclasses import dataclass, field
import math
from pathlib import Path
import re
from typing import Any

import ezdxf
from ezdxf.entities import DXFEntity
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize

from app.engine.units import UnitResolution, resolve_drawing_units


_PILLAR_LAYER_HINTS = (
    "PILAR", "PILARES", "EST-PIL", "ESTR-PIL", "S-COL", "COLUNA", "COLUMN", "COLS", "P_CONC", "PIL_",
)
_BEAM_LAYER_HINTS = (
    "VIGA", "VIGAS", "EST-VIG", "ESTR-VIG", "S-BEAM", "BEAM", "V_CONC", "VIG_",
)
_SLAB_LAYER_HINTS = (
    "LAJE", "LAJES", "EST-LAJ", "ESTR-LAJ", "S-SLAB", "SLAB", "RAMPA", "RAMP", "LAJ_",
)
_SLAB_BORDER_LAYER_HINTS = (
    "BORDA", "CONTORNO", "DEGRAU", "REBAIXO", "EST-LAJ",
)
_OPENING_LAYER_HINTS = (
    "FURO", "ABERTURA", "VAZIO", "SHAFT", "OPENING", "VOID",
)

# Canonical TQS structural numeric layers (after leading-zero normalization!)
TQS_PILLAR_LAYER_CONTINUITY: dict[str, str] = {
    "2": "NASCE",
    "3": "SEGUE",
    "4": "MORRE",
}
TQS_BEAM_GEOM_LAYERS = {"1"}
TQS_SLAB_BORDER_LAYERS = {"18"}
TQS_SLAB_POLY_LAYERS = {"64", "66"}
TQS_OPENING_LAYERS = {"40"}
TQS_STRUCTURAL_LAYERS = {"1", "2", "3", "4", "7", "8", "9", "10", "11", "12", "13", "18", "30", "40", "64", "66"}

_STRUCTURAL_VIEWER_HINTS = (
    "PILAR", "VIGA", "LAJE", "RAMPA", "EIXO", "EST", "COL", "BEAM", "SLAB", "GRID", "TEXT", "COTA", "CARIMBO",
)

_MTEXT_CONTROL_RE = re.compile(r"\\[A-Za-z][^;]*;|\\P|\{|\}")
_PILLAR_TAG_HINT_RE = re.compile(r"\bP\d{1,4}[A-Z]?\b", re.IGNORECASE)
_ELEV_NUM_RE = re.compile(r"^[+-]?\d{1,4}[.,]\d{2,3}$")


def norm_tqs_layer(layer_name: str) -> str:
    """Normalize TQS numeric layer names removing leading zeros ('01'->'1', '02'->'2', '09'->'9')."""
    s = (layer_name or "0").strip()
    if s.isdigit():
        return str(int(s))
    return s


def clean_cad_text(raw: str) -> str:
    if not raw:
        return ""
    text = raw.replace("\\P", " ").replace("\\p", " ")
    text = re.sub(r"%%[cC]", "Ø", text)
    text = re.sub(r"%%[dD]", "°", text)
    text = re.sub(r"%%[pP]", "±", text)
    text = _MTEXT_CONTROL_RE.sub(" ", text)
    return " ".join(text.split()).strip()


def is_named_pillar_layer(layer_name: str) -> bool:
    upper = (layer_name or "").upper()
    return any(hint in upper for hint in _PILLAR_LAYER_HINTS)


def is_tqs_pillar_layer(layer_name: str, is_tqs_drawing: bool) -> bool:
    if not is_tqs_drawing:
        return False
    return norm_tqs_layer(layer_name) in TQS_PILLAR_LAYER_CONTINUITY


def is_pillar_layer(layer_name: str, is_tqs_drawing: bool = False) -> bool:
    return is_named_pillar_layer(layer_name) or is_tqs_pillar_layer(layer_name, is_tqs_drawing)


def is_beam_layer(layer_name: str, is_tqs_drawing: bool = False) -> bool:
    if is_tqs_drawing and norm_tqs_layer(layer_name) in TQS_BEAM_GEOM_LAYERS:
        return True
    upper = (layer_name or "").upper()
    return any(hint in upper for hint in _BEAM_LAYER_HINTS)


def is_slab_border_layer(layer_name: str, is_tqs_drawing: bool = False) -> bool:
    if is_tqs_drawing and norm_tqs_layer(layer_name) in TQS_SLAB_BORDER_LAYERS:
        return True
    upper = (layer_name or "").upper()
    return any(hint in upper for hint in _SLAB_BORDER_LAYER_HINTS)


def is_slab_layer(layer_name: str, is_tqs_drawing: bool = False) -> bool:
    if is_tqs_drawing and norm_tqs_layer(layer_name) in TQS_SLAB_POLY_LAYERS:
        return True
    upper = (layer_name or "").upper()
    return any(hint in upper for hint in _SLAB_LAYER_HINTS)


def is_opening_layer(layer_name: str, is_tqs_drawing: bool = False) -> bool:
    if is_tqs_drawing and norm_tqs_layer(layer_name) in TQS_OPENING_LAYERS:
        return True
    upper = (layer_name or "").upper()
    return any(hint in upper for hint in _OPENING_LAYER_HINTS)


def _is_structural_viewer_layer(layer_name: str, is_tqs_drawing: bool) -> bool:
    if is_tqs_drawing and norm_tqs_layer(layer_name) in TQS_STRUCTURAL_LAYERS:
        return True
    upper = (layer_name or "").upper()
    return any(h in upper for h in _STRUCTURAL_VIEWER_HINTS)


@dataclass
class ExtractedSegment:
    handle: str
    layer: str
    start_m: tuple[float, float]
    end_m: tuple[float, float]
    length_m: float


@dataclass
class ExtractedPolygon:
    handle: str
    layer: str
    polygon_m: Polygon
    raw_coords_m: list[tuple[float, float]]
    source_entity_type: str
    is_valid: bool
    validity_issue: str | None = None


@dataclass
class ExtractedCircle:
    handle: str
    layer: str
    center_m: tuple[float, float]
    radius_m: float
    source_entity_type: str = "CIRCLE"


@dataclass
class ExtractedText:
    handle: str
    layer: str
    text: str
    raw_text: str
    position_m: tuple[float, float]
    height_m: float | None = None


@dataclass
class ExtractedDimension:
    handle: str
    layer: str
    measurement_m: float | None
    text_override: str
    position_m: tuple[float, float] | None


@dataclass
class DxfParseResult:
    preflight: dict[str, Any]
    unit_resolution: UnitResolution
    is_tqs_convention: bool = False
    detected_floor_elevation_m: float | None = None
    polygons: list[ExtractedPolygon] = field(default_factory=list)
    circles: list[ExtractedCircle] = field(default_factory=list)
    beam_segments: list[ExtractedSegment] = field(default_factory=list)
    slab_border_segments: list[ExtractedSegment] = field(default_factory=list)
    texts: list[ExtractedText] = field(default_factory=list)
    dimensions: list[ExtractedDimension] = field(default_factory=list)
    viewer_geometry: dict[str, Any] = field(default_factory=dict)
    layers: list[str] = field(default_factory=list)


def _detect_tqs_convention(msp) -> bool:
    has_pillar_num_layer = False
    p_tag_on_layer_9 = 0
    numeric_layers = set()
    for ent in msp:
        ly = norm_tqs_layer(str(ent.dxf.get("layer", "0")))
        if ly.isdigit():
            numeric_layers.add(ly)
        if ly in TQS_PILLAR_LAYER_CONTINUITY and ent.dxftype() in ("POLYLINE", "LWPOLYLINE", "CIRCLE"):
            has_pillar_num_layer = True
        elif ly == "9" and ent.dxftype() in ("TEXT", "MTEXT"):
            txt = str(ent.dxf.get("text", "") or "")
            if _PILLAR_TAG_HINT_RE.search(txt):
                p_tag_on_layer_9 += 1
        if has_pillar_num_layer and p_tag_on_layer_9 >= 2:
            return True
    return has_pillar_num_layer and len(numeric_layers) >= 5 and ("1" in numeric_layers or "9" in numeric_layers)


def _iter_modelspace_entities(doc: ezdxf.document.Drawing, is_tqs: bool) -> list[tuple[DXFEntity, str]]:
    msp = doc.modelspace()
    items: list[tuple[DXFEntity, str]] = []
    insert_count = sum(1 for ent in msp if ent.dxftype() == "INSERT")
    selective_inserts = insert_count > 300

    for entity in msp:
        etype = entity.dxftype()
        layer = str(entity.dxf.get("layer", "0")).strip()
        if etype == "INSERT":
            for attrib in getattr(entity, "attribs", []):
                items.append((attrib, str(attrib.dxf.get("layer", layer)).strip()))
            if selective_inserts:
                bname = str(entity.dxf.get("name", "")).upper()
                if not (
                    is_pillar_layer(layer, is_tqs)
                    or is_beam_layer(layer, is_tqs)
                    or any(h in bname for h in ("PIL", "COL", "EST", "VIG", "LAJ"))
                ):
                    continue
            try:
                for virtual_ent in entity.virtual_entities():
                    v_layer = str(virtual_ent.dxf.get("layer", "0")).strip()
                    effective_layer = layer if v_layer == "0" else v_layer
                    items.append((virtual_ent, effective_layer))
            except Exception:
                continue
        else:
            items.append((entity, layer))
    return items


def _extract_lwpolyline_points(entity: DXFEntity) -> tuple[list[tuple[float, float]], bool]:
    closed = bool(getattr(entity, "closed", False))
    try:
        has_bulge = any(abs(p[4]) > 1e-6 for p in entity.get_points("xyseb"))
    except Exception:
        has_bulge = False

    if has_bulge:
        try:
            pts = [(float(p.x), float(p.y)) for p in entity.flattening(distance=0.005)]
        except Exception:
            pts = [(float(p[0]), float(p[1])) for p in entity.get_points("xy")]
    else:
        pts = [(float(p[0]), float(p[1])) for p in entity.get_points("xy")]

    if len(pts) >= 3 and not closed:
        if math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 0.05:
            closed = True
    return pts, closed


def _extract_polyline_points(entity: DXFEntity) -> tuple[list[tuple[float, float]], bool]:
    closed = bool(getattr(entity, "is_closed", False))
    pts = [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in entity.vertices]
    if len(pts) >= 3 and not closed:
        if math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 0.05:
            closed = True
    return pts, closed


def parse_dxf_file(
    file_path: str | Path,
    *,
    unit_override: str | None = None,
    scale_override: float | None = None,
) -> DxfParseResult:
    """Parse a DXF file, run pre-flight engineering checks, and normalize geometry to meters."""
    path = Path(file_path)
    try:
        doc = ezdxf.readfile(str(path))
    except Exception as exc:
        raise ValueError(f"Arquivo DXF inválido ou corrompido: {exc}") from exc

    acadver = str(doc.header.get("$ACADVER", "UNKNOWN"))
    insunits_raw = doc.header.get("$INSUNITS", 0)
    try:
        insunits_code = int(insunits_raw) if insunits_raw is not None else 0
    except (TypeError, ValueError):
        insunits_code = 0

    msp = doc.modelspace()
    is_tqs = _detect_tqs_convention(msp)
    raw_entities = _iter_modelspace_entities(doc, is_tqs=is_tqs)

    raw_polygons: list[tuple[str, str, list[tuple[float, float]], str]] = []
    raw_circles: list[tuple[str, str, tuple[float, float], float]] = []
    raw_lines: list[tuple[str, str, tuple[float, float], tuple[float, float]]] = []
    raw_open_polylines: list[tuple[str, str, list[tuple[float, float]]]] = []
    raw_texts: list[tuple[str, str, str, str, tuple[float, float], float | None]] = []
    raw_dimensions: list[tuple[str, str, float | None, str, tuple[float, float] | None]] = []

    layers_set: set[str] = set()
    entity_type_counts: dict[str, int] = {}
    candidate_side_lengths: list[float] = []

    for ent, raw_layer in raw_entities:
        layer = norm_tqs_layer(raw_layer) if is_tqs else raw_layer
        etype = ent.dxftype()
        layers_set.add(layer)
        entity_type_counts[etype] = entity_type_counts.get(etype, 0) + 1
        handle = str(ent.dxf.get("handle", "") or f"V_{len(raw_polygons) + len(raw_lines)}")

        if etype == "LWPOLYLINE":
            pts, closed = _extract_lwpolyline_points(ent)
            if len(pts) >= 3 and closed:
                raw_polygons.append((handle, layer, pts, "LWPOLYLINE"))
                if is_pillar_layer(layer, is_tqs):
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    dx, dy = max(xs) - min(xs), max(ys) - min(ys)
                    if dx > 0 and dy > 0:
                        candidate_side_lengths.extend([dx, dy])
            elif len(pts) >= 2:
                raw_open_polylines.append((handle, layer, pts))

        elif etype == "POLYLINE":
            pts, closed = _extract_polyline_points(ent)
            if len(pts) >= 3 and closed:
                raw_polygons.append((handle, layer, pts, "POLYLINE"))
                if is_pillar_layer(layer, is_tqs):
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    dx, dy = max(xs) - min(xs), max(ys) - min(ys)
                    if dx > 0 and dy > 0:
                        candidate_side_lengths.extend([dx, dy])
            elif len(pts) >= 2:
                raw_open_polylines.append((handle, layer, pts))

        elif etype == "CIRCLE":
            c = ent.dxf.center
            r = float(ent.dxf.radius)
            if r > 0:
                raw_circles.append((handle, layer, (float(c.x), float(c.y)), r))
                if is_pillar_layer(layer, is_tqs):
                    candidate_side_lengths.append(2.0 * r)

        elif etype == "LINE":
            s = ent.dxf.start
            e = ent.dxf.end
            p1 = (float(s.x), float(s.y))
            p2 = (float(e.x), float(e.y))
            if abs(p2[0] - p1[0]) > 1e-9 or abs(p2[1] - p1[1]) > 1e-9:
                raw_lines.append((handle, layer, p1, p2))

        elif etype in ("TEXT", "ATTRIB"):
            raw_str = str(ent.dxf.get("text", "") or "")
            cleaned = clean_cad_text(raw_str)
            if cleaned:
                ins = ent.dxf.get("insert", (0.0, 0.0, 0.0))
                align = ent.dxf.get("align_point", None)
                pos_src = align if (align is not None and (align.x != 0 or align.y != 0)) else ins
                h = float(ent.dxf.get("height", 0.0) or 0.0) or None
                raw_texts.append((handle, layer, cleaned, raw_str, (float(pos_src.x), float(pos_src.y)), h))

        elif etype == "MTEXT":
            try:
                raw_str = ent.plain_text()
            except Exception:
                raw_str = str(getattr(ent, "text", "") or "")
            cleaned = clean_cad_text(raw_str)
            if cleaned:
                ins = ent.dxf.get("insert", (0.0, 0.0, 0.0))
                h = float(ent.dxf.get("char_height", 0.0) or 0.0) or None
                raw_texts.append((handle, layer, cleaned, raw_str, (float(ins.x), float(ins.y)), h))

        elif etype == "DIMENSION":
            text_ov = clean_cad_text(str(ent.dxf.get("text", "") or ""))
            meas = None
            try:
                m_val = ent.dxf.get("actual_measurement", None)
                if m_val is not None:
                    meas = float(m_val)
            except Exception:
                meas = None
            mp = ent.dxf.get("text_midpoint", None)
            pos = (float(mp.x), float(mp.y)) if mp is not None else None
            raw_dimensions.append((handle, layer, meas, text_ov, pos))

    # Reconstruct closed polygons drawn as individual LINE segments on pillar layers
    pillar_lines_by_layer: dict[str, list[LineString]] = {}
    for _handle, layer, p1, p2 in raw_lines:
        if is_pillar_layer(layer, is_tqs):
            pillar_lines_by_layer.setdefault(layer, []).append(LineString([p1, p2]))

    reconstructed_count = 0
    for layer, geoms in pillar_lines_by_layer.items():
        if 3 <= len(geoms) <= 5000:
            for idx, poly in enumerate(polygonize(geoms)):
                coords = list(poly.exterior.coords)
                if len(coords) >= 4:
                    reconstructed_count += 1
                    raw_polygons.append((f"POLYLINE_FROM_LINES_{layer}_{idx}", layer, coords, "LINE_LOOP"))
                    minx, miny, maxx, maxy = poly.bounds
                    candidate_side_lengths.extend([maxx - minx, maxy - miny])

    if not candidate_side_lengths:
        for _, _, pts, _ in raw_polygons[:500]:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            dx, dy = max(xs) - min(xs), max(ys) - min(ys)
            if dx > 0 and dy > 0:
                candidate_side_lengths.extend([dx, dy])

    unit_res = resolve_drawing_units(
        insunits_code=insunits_code,
        candidate_raw_extents=candidate_side_lengths,
        unit_override=unit_override,
        scale_override=scale_override,
    )
    f = unit_res.to_meters_factor

    polygons: list[ExtractedPolygon] = []
    invalid_geom_count = 0
    struct_x: list[float] = []
    struct_y: list[float] = []
    fallback_x: list[float] = []
    fallback_y: list[float] = []

    def _reg_pt(xm: float, ym: float, is_struct: bool) -> None:
        if is_struct:
            struct_x.append(xm)
            struct_y.append(ym)
        else:
            fallback_x.append(xm)
            fallback_y.append(ym)

    for handle, layer, pts, src_type in raw_polygons:
        pts_m = [(round(x * f, 6), round(y * f, 6)) for x, y in pts]
        is_struct = _is_structural_viewer_layer(layer, is_tqs)
        for xm, ym in pts_m:
            _reg_pt(xm, ym, is_struct)
        poly = Polygon(pts_m)
        valid = bool(poly.is_valid and not poly.is_empty and poly.area > 1e-8)
        issue = None
        if not poly.is_valid:
            invalid_geom_count += 1
            issue = "Auto-interseção ou polígono topologicamente inválido"
            repaired = poly.buffer(0)
            if isinstance(repaired, Polygon) and repaired.area > 1e-8:
                poly = repaired
        polygons.append(
            ExtractedPolygon(
                handle=handle,
                layer=layer,
                polygon_m=poly,
                raw_coords_m=pts_m,
                source_entity_type=src_type,
                is_valid=valid,
                validity_issue=issue,
            )
        )

    circles: list[ExtractedCircle] = []
    for handle, layer, (cx, cy), r in raw_circles:
        cx_m, cy_m, r_m = round(cx * f, 6), round(cy * f, 6), round(r * f, 6)
        is_struct = _is_structural_viewer_layer(layer, is_tqs)
        if is_struct or r_m >= 0.05:
            _reg_pt(cx_m - r_m, cy_m - r_m, is_struct)
            _reg_pt(cx_m + r_m, cy_m + r_m, is_struct)
        circles.append(ExtractedCircle(handle=handle, layer=layer, center_m=(cx_m, cy_m), radius_m=r_m))

    # Extract normalized metric beam segments & slab border segments (e.g. TQS Layer 18)
    beam_segments: list[ExtractedSegment] = []
    slab_border_segments: list[ExtractedSegment] = []

    for handle, layer, p1, p2 in raw_lines:
        is_b = is_beam_layer(layer, is_tqs)
        is_sb = is_slab_border_layer(layer, is_tqs)
        if is_b or is_sb:
            s_m = (round(p1[0] * f, 5), round(p1[1] * f, 5))
            e_m = (round(p2[0] * f, 5), round(p2[1] * f, 5))
            ln = math.hypot(e_m[0] - s_m[0], e_m[1] - s_m[1])
            if ln >= 0.05:
                seg = ExtractedSegment(handle=handle, layer=layer, start_m=s_m, end_m=e_m, length_m=ln)
                if is_b:
                    beam_segments.append(seg)
                elif is_sb:
                    slab_border_segments.append(seg)

    for handle, layer, pts in raw_open_polylines:
        is_b = is_beam_layer(layer, is_tqs)
        is_sb = is_slab_border_layer(layer, is_tqs)
        if is_b or is_sb:
            for idx_seg, (a, b) in enumerate(zip(pts, pts[1:])):
                s_m = (round(a[0] * f, 5), round(a[1] * f, 5))
                e_m = (round(b[0] * f, 5), round(b[1] * f, 5))
                ln = math.hypot(e_m[0] - s_m[0], e_m[1] - s_m[1])
                if ln >= 0.05:
                    seg = ExtractedSegment(handle=f"{handle}_{idx_seg}", layer=layer, start_m=s_m, end_m=e_m, length_m=ln)
                    if is_b:
                        beam_segments.append(seg)
                    elif is_sb:
                        slab_border_segments.append(seg)

    texts: list[ExtractedText] = []
    elev_counter: collections.Counter[float] = collections.Counter()
    for handle, layer, cleaned, raw_str, (tx, ty), h in raw_texts:
        tx_m, ty_m = round(tx * f, 6), round(ty * f, 6)
        _reg_pt(tx_m, ty_m, _is_structural_viewer_layer(layer, is_tqs))
        texts.append(
            ExtractedText(
                handle=handle,
                layer=layer,
                text=cleaned,
                raw_text=raw_str,
                position_m=(tx_m, ty_m),
                height_m=round(h * f, 6) if h else None,
            )
        )
        # Detect dominant floor elevation on TQS Layer 7 (e.g. "752.33", "758.80")
        if is_tqs and layer == "7" and _ELEV_NUM_RE.match(cleaned):
            try:
                elev_counter[round(float(cleaned.replace(",", ".")), 3)] += 1
            except ValueError:
                pass

    detected_elev = elev_counter.most_common(1)[0][0] if elev_counter else None

    dimensions: list[ExtractedDimension] = []
    for handle, layer, meas, text_ov, pos in raw_dimensions:
        pos_m = (round(pos[0] * f, 6), round(pos[1] * f, 6)) if pos else None
        dimensions.append(
            ExtractedDimension(
                handle=handle,
                layer=layer,
                measurement_m=round(meas * f, 6) if meas is not None else None,
                text_override=text_ov,
                position_m=pos_m,
            )
        )

    # Smart Viewer Budgeting
    max_bg_lines = 4500
    struct_lines_raw = []
    bg_lines_raw = []
    for item in raw_lines:
        if _is_structural_viewer_layer(item[1], is_tqs):
            struct_lines_raw.append(item)
        else:
            bg_lines_raw.append(item)

    bg_stride = max(1, math.ceil(len(bg_lines_raw) / max_bg_lines)) if len(bg_lines_raw) > max_bg_lines else 1
    selected_lines = struct_lines_raw + bg_lines_raw[::bg_stride]

    viewer_lines: list[dict[str, Any]] = []
    for handle, layer, p1, p2 in selected_lines:
        x1, y1 = round(p1[0] * f, 4), round(p1[1] * f, 4)
        x2, y2 = round(p2[0] * f, 4), round(p2[1] * f, 4)
        is_s = _is_structural_viewer_layer(layer, is_tqs)
        _reg_pt(x1, y1, is_s)
        _reg_pt(x2, y2, is_s)
        viewer_lines.append({"handle": handle, "layer": layer, "x1": x1, "y1": y1, "x2": x2, "y2": y2})

    viewer_polylines: list[dict[str, Any]] = []
    for handle, layer, pts in raw_open_polylines[:4000]:
        pts_m = [[round(x * f, 4), round(y * f, 4)] for x, y in pts]
        viewer_polylines.append({"handle": handle, "layer": layer, "points": pts_m, "closed": False})

    for poly_item in polygons:
        viewer_polylines.append(
            {
                "handle": poly_item.handle,
                "layer": poly_item.layer,
                "points": [[round(x, 4), round(y, 4)] for x, y in poly_item.raw_coords_m],
                "closed": True,
            }
        )

    viewer_circles = [
        {
            "handle": c.handle,
            "layer": c.layer,
            "cx": round(c.center_m[0], 4),
            "cy": round(c.center_m[1], 4),
            "r": round(c.radius_m, 4),
        }
        for c in circles
        if is_pillar_layer(c.layer, is_tqs) or c.radius_m >= 0.05
    ][:2500]

    struct_texts = [t for t in texts if _is_structural_viewer_layer(t.layer, is_tqs) or _PILLAR_TAG_HINT_RE.search(t.text)]
    other_texts = [t for t in texts if t not in struct_texts][:800]
    viewer_texts = [
        {
            "handle": t.handle,
            "layer": t.layer,
            "text": t.text,
            "x": round(t.position_m[0], 4),
            "y": round(t.position_m[1], 4),
            "height_m": round(t.height_m, 3) if t.height_m else 0.18,
        }
        for t in (struct_texts + other_texts)[:2000]
    ]

    bx_src = struct_x if len(struct_x) >= 8 else (struct_x + fallback_x)
    by_src = struct_y if len(struct_y) >= 8 else (struct_y + fallback_y)
    if bx_src and by_src:
        bounds = {
            "min_x": round(min(bx_src), 4),
            "min_y": round(min(by_src), 4),
            "max_x": round(max(bx_src), 4),
            "max_y": round(max(by_src), 4),
            "width_m": round(max(bx_src) - min(bx_src), 4),
            "height_m": round(max(by_src) - min(by_src), 4),
        }
    else:
        bounds = {"min_x": 0.0, "min_y": 0.0, "max_x": 10.0, "max_y": 10.0, "width_m": 10.0, "height_m": 10.0}

    large_coord_system = abs(bounds["min_x"]) > 10000 or abs(bounds["min_y"]) > 10000
    sorted_layers = sorted(layers_set)

    preflight = {
        "dxf_version": acadver,
        "cad_convention": "TQS_NUMERIC_LAYERS" if is_tqs else "NAMED_LAYERS",
        "detected_floor_elevation_m": detected_elev,
        "insunits_code": insunits_code,
        "detected_unit": unit_res.detected_unit,
        "effective_unit": unit_res.effective_unit,
        "unit_is_inferred": unit_res.is_inferred,
        "unit_is_overridden": unit_res.is_overridden,
        "unit_notes": unit_res.notes,
        "scale_factor": unit_res.scale_factor,
        "coordinate_system": "LARGE_OFFSET_OR_UTM" if large_coord_system else "LOCAL_CARTESIAN",
        "bounds_m": bounds,
        "total_entities": len(raw_entities),
        "entity_counts": entity_type_counts,
        "layers_count": len(sorted_layers),
        "layers": sorted_layers,
        "closed_polygons_count": len(polygons),
        "beam_segments_count": len(beam_segments),
        "slab_border_segments_count": len(slab_border_segments),
        "reconstructed_line_loops_count": reconstructed_count,
        "circles_count": len(circles),
        "texts_count": len(texts),
        "dimensions_count": len(dimensions),
        "invalid_geometries_count": invalid_geom_count,
        "viewer_background_decimation_stride": bg_stride,
        "has_sufficient_geometry": (len(polygons) + len(circles) + len(beam_segments)) > 0,
        "checks": {
            "format_integrity": "PASS",
            "unit_resolution": "WARNING" if unit_res.is_inferred else "PASS",
            "scale_check": "PASS",
            "coordinate_system": "INFO" if large_coord_system else "PASS",
            "geometric_integrity": "WARNING" if invalid_geom_count > 0 else "PASS",
            "sufficient_entities": "PASS" if (len(polygons) + len(circles) + len(beam_segments)) > 0 else "FAIL",
        },
    }

    viewer_geometry = {
        "bounds_m": bounds,
        "layers": sorted_layers,
        "lines": viewer_lines,
        "polylines": viewer_polylines,
        "circles": viewer_circles,
        "texts": viewer_texts,
    }

    return DxfParseResult(
        preflight=preflight,
        unit_resolution=unit_res,
        is_tqs_convention=is_tqs,
        detected_floor_elevation_m=detected_elev,
        polygons=polygons,
        circles=circles,
        beam_segments=beam_segments,
        slab_border_segments=slab_border_segments,
        texts=texts,
        dimensions=dimensions,
        viewer_geometry=viewer_geometry,
        layers=sorted_layers,
    )
