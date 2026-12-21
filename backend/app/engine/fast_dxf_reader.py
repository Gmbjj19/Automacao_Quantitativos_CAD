"""Ultra-Fast Single-Pass Streaming ASCII DXF Reader (C-Speed File Iteration).

Replaces monolithic `ezdxf.readfile()` on flat ASCII DXF files (such as TQS, Eberick,
CYPECAD and exploded AutoCAD exports) by scanning group-code pairs directly in a single
pass over HEADER and ENTITIES while skipping TABLES, BLOCKS, OBJECTS, HATCH, SOLID,
SPLINE and other non-structural bloat.

Safety invariants:
- Automatically detects Binary DXF or structural INSERT blocks and returns `None` so
  `dxf_parser.py` seamlessly falls back to full `ezdxf.readfile()` with block expansion.
- Decodes DXF text using `$DWGCODEPAGE` (ANSI_1252 / UTF-8) with zero mojibake.
- Extracts LINE, LWPOLYLINE (with bulge flattening), POLYLINE+VERTEX, CIRCLE, TEXT,
  MTEXT, DIMENSION and LEADER/MLEADER callout lines.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from pathlib import Path
from typing import Any


_CODEPAGE_MAP = {
    "ANSI_1252": "cp1252",
    "ANSI_1251": "cp1251",
    "ANSI_1250": "cp1250",
    "DOS850": "cp850",
    "UTF-8": "utf-8",
    "UTF8": "utf-8",
}

_WANTED_ENTITIES = {
    "LINE",
    "LWPOLYLINE",
    "POLYLINE",
    "CIRCLE",
    "TEXT",
    "MTEXT",
    "ATTRIB",
    "DIMENSION",
    "LEADER",
    "MLEADER",
    "INSERT",
}

_STRUCT_INSERT_LAYER_NUMS = {"1", "2", "3", "4", "64", "66"}
_STRUCT_INSERT_HINTS = ("PIL", "COL", "VIG", "BEAM", "LAJ", "SLAB", "EST", "RAMPA", "FUND", "SAP", "BLOC")


def _is_structural_insert(layer_name: str, block_name: str) -> bool:
    ly = (layer_name or "").strip()
    if ly.isdigit() and str(int(ly)) in _STRUCT_INSERT_LAYER_NUMS:
        return True
    lu = ly.upper()
    bu = (block_name or "").upper()
    if any(h in lu for h in _STRUCT_INSERT_HINTS):
        return True
    if any(h in bu for h in _STRUCT_INSERT_HINTS):
        return True
    return False


@dataclass
class FastDxfRawData:
    acadver: str = "UNKNOWN"
    insunits_code: int = 0
    codepage: str = "cp1252"
    raw_polygons: list[tuple[str, str, list[tuple[float, float]], str]] = field(default_factory=list)
    raw_open_polylines: list[tuple[str, str, list[tuple[float, float]]]] = field(default_factory=list)
    raw_circles: list[tuple[str, str, tuple[float, float], float]] = field(default_factory=list)
    raw_lines: list[tuple[str, str, tuple[float, float], tuple[float, float]]] = field(default_factory=list)
    raw_texts: list[tuple[str, str, str, tuple[float, float], float | None]] = field(default_factory=list)
    raw_dimensions: list[tuple[str, str, float | None, str, tuple[float, float] | None]] = field(default_factory=list)
    raw_leaders: list[tuple[str, str, list[tuple[float, float]]]] = field(default_factory=list)
    entity_type_counts: dict[str, int] = field(default_factory=dict)
    layers_set: set[str] = field(default_factory=set)
    total_entities: int = 0
    reader_mode: str = "FAST_STREAMING_ASCII"


def _flatten_bulge_segment(
    p1: tuple[float, float],
    p2: tuple[float, float],
    bulge: float,
    segments: int = 8,
) -> list[tuple[float, float]]:
    """Approximate an LWPOLYLINE arc segment with bulge into intermediate vertices."""
    if abs(bulge) < 1e-6:
        return [p1]
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    chord = math.hypot(dx, dy)
    if chord < 1e-9:
        return [p1]
    theta = 4.0 * math.atan(bulge)
    sin_half = math.sin(theta / 2.0)
    if abs(sin_half) < 1e-9:
        return [p1]
    radius = abs(chord / (2.0 * sin_half))
    # Distance from chord midpoint to arc center along left normal
    sagitta_sign = 1.0 if bulge > 0 else -1.0
    mx = 0.5 * (p1[0] + p2[0])
    my = 0.5 * (p1[1] + p2[1])
    nx = -dy / chord
    ny = dx / chord
    dist_c = math.sqrt(max(0.0, radius * radius - (0.5 * chord) ** 2))
    if abs(theta) > math.pi:
        dist_c = -dist_c
    cx = mx + sagitta_sign * nx * dist_c
    cy = my + sagitta_sign * ny * dist_c
    a1 = math.atan2(p1[1] - cy, p1[0] - cx)
    steps = max(4, min(24, int(abs(theta) / (math.pi / 12.0)) + 1))
    pts: list[tuple[float, float]] = [p1]
    for k in range(1, steps):
        ang = a1 + theta * (k / steps)
        pts.append((cx + radius * math.cos(ang), cy + radius * math.sin(ang)))
    return pts


def _decode_str(raw_latin1: str, encoding: str) -> str:
    if raw_latin1.isascii():
        return raw_latin1
    try:
        raw_bytes = raw_latin1.encode("latin-1")
        if encoding == "utf-8":
            try:
                return raw_bytes.decode("utf-8")
            except UnicodeDecodeError:
                return raw_bytes.decode("cp1252", errors="replace")
        return raw_bytes.decode(encoding, errors="replace")
    except Exception:
        return raw_latin1


def read_dxf_fast_stream(file_path: str | Path) -> FastDxfRawData | None:
    """Stream-parse an ASCII DXF file in a single pass.

    Returns `None` if the file is binary DXF or contains INSERT blocks (triggering
    automatic fallback to full `ezdxf.readfile()`).
    """
    path = Path(file_path)
    with path.open("rb") as fb:
        head = fb.read(64)
        if b"AutoCAD Binary DXF" in head or b"\x00" in head:
            return None

    data = FastDxfRawData()
    encoding = "cp1252"

    # Fast line iteration in latin-1 (1 byte = 1 char, zero UTF-8 scan overhead)
    with path.open("r", encoding="latin-1", errors="ignore", buffering=1024 * 1024) as f:
        it = iter(f)

        def next_pair() -> tuple[int, str] | None:
            while True:
                c_line = next(it, None)
                if c_line is None:
                    return None
                v_line = next(it, None)
                if v_line is None:
                    return None
                c_str = c_line.strip()
                if not c_str:
                    continue
                try:
                    return int(c_str), v_line.rstrip("\r\n")
                except ValueError:
                    continue

        section: str | None = None
        in_section = False
        header_var: str | None = None

        # Current entity accumulator
        cur_type: str | None = None
        in_polyline_seq = False
        poly_handle = ""
        poly_layer = "0"
        poly_closed = False
        poly_is_3d_or_mesh = False
        poly_verts: list[tuple[float, float]] = []
        poly_bulges: list[float] = []
        cur_vx: float | None = None
        cur_vy: float | None = None
        cur_vb: float = 0.0
        in_vertex = False

        # Generic entity fields
        handle = ""
        layer = "0"
        block_name = ""
        paper_space = False
        x1 = y1 = x2 = y2 = 0.0
        has_x2 = has_y2 = False
        ax = ay = 0.0
        has_align = False
        radius = 0.0
        height: float | None = None
        flags = 0
        txt_chunks: list[str] = []
        meas_val: float | None = None
        lw_pts: list[tuple[float, float]] = []
        lw_bulges: list[float] = []
        lw_cur_x: float | None = None
        lw_cur_y: float | None = None
        lw_cur_b: float = 0.0
        ldr_pts: list[tuple[float, float]] = []
        ldr_cur_x: float | None = None

        def reset_entity(new_type: str) -> None:
            nonlocal cur_type, handle, layer, block_name, paper_space
            nonlocal x1, y1, x2, y2, has_x2, has_y2, ax, ay, has_align
            nonlocal radius, height, flags, txt_chunks, meas_val
            nonlocal lw_pts, lw_bulges, lw_cur_x, lw_cur_y, lw_cur_b
            nonlocal ldr_pts, ldr_cur_x
            cur_type = new_type
            handle = ""
            layer = "0"
            block_name = ""
            paper_space = False
            x1 = y1 = x2 = y2 = 0.0
            has_x2 = has_y2 = False
            ax = ay = 0.0
            has_align = False
            radius = 0.0
            height = None
            flags = 0
            txt_chunks = []
            meas_val = None
            lw_pts = []
            lw_bulges = []
            lw_cur_x = None
            lw_cur_y = None
            lw_cur_b = 0.0
            ldr_pts = []
            ldr_cur_x = None

        def flush_entity() -> bool:
            """Flush current entity; returns False to signal fallback to full ezdxf reader."""
            nonlocal cur_type, lw_cur_x, lw_cur_y, lw_cur_b
            if not cur_type or paper_space:
                cur_type = None
                return True

            etype = cur_type
            cur_type = None
            if etype == "INSERT":
                if _is_structural_insert(layer, block_name):
                    return False
                data.total_entities += 1
                data.entity_type_counts["INSERT"] = data.entity_type_counts.get("INSERT", 0) + 1
                return True

            data.total_entities += 1
            data.entity_type_counts[etype] = data.entity_type_counts.get(etype, 0) + 1
            ly = layer.strip() or "0"
            data.layers_set.add(ly)
            h_id = handle or f"F_{data.total_entities}"

            if etype == "LINE":
                if abs(x2 - x1) > 1e-9 or abs(y2 - y1) > 1e-9:
                    data.raw_lines.append((h_id, ly, (x1, y1), (x2, y2)))

            elif etype == "CIRCLE":
                if radius > 0:
                    data.raw_circles.append((h_id, ly, (x1, y1), radius))

            elif etype == "LWPOLYLINE":
                if lw_cur_x is not None and lw_cur_y is not None:
                    lw_pts.append((lw_cur_x, lw_cur_y))
                    lw_bulges.append(lw_cur_b)
                if len(lw_pts) >= 2:
                    closed = bool(flags & 1)
                    has_bulge = any(abs(b) > 1e-6 for b in lw_bulges)
                    if has_bulge:
                        flat: list[tuple[float, float]] = []
                        n = len(lw_pts)
                        seg_count = n if closed else n - 1
                        for idx_p in range(seg_count):
                            p_a = lw_pts[idx_p]
                            p_b = lw_pts[(idx_p + 1) % n]
                            b_val = lw_bulges[idx_p]
                            flat.extend(_flatten_bulge_segment(p_a, p_b, b_val))
                        if not closed:
                            flat.append(lw_pts[-1])
                        pts = flat
                    else:
                        pts = lw_pts

                    if len(pts) >= 3 and not closed:
                        if math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 0.05:
                            closed = True
                    if len(pts) >= 3 and closed:
                        data.raw_polygons.append((h_id, ly, pts, "LWPOLYLINE"))
                    elif len(pts) >= 2:
                        data.raw_open_polylines.append((h_id, ly, pts))

            elif etype in ("TEXT", "MTEXT", "ATTRIB"):
                raw_txt = _decode_str("".join(txt_chunks), encoding)
                if raw_txt:
                    pos = (ax, ay) if (etype in ("TEXT", "ATTRIB") and has_align and (ax != 0.0 or ay != 0.0)) else (x1, y1)
                    data.raw_texts.append((h_id, ly, raw_txt, pos, height))

            elif etype == "DIMENSION":
                raw_txt = _decode_str("".join(txt_chunks), encoding)
                pos = (ax, ay) if has_align else None
                data.raw_dimensions.append((h_id, ly, meas_val, raw_txt, pos))

            elif etype in ("LEADER", "MLEADER"):
                if len(ldr_pts) >= 2:
                    data.raw_leaders.append((h_id, ly, ldr_pts))
            return True

        def flush_polyline_seq() -> None:
            nonlocal in_polyline_seq, in_vertex, poly_verts, poly_bulges, cur_vx, cur_vy, cur_vb
            if in_vertex and cur_vx is not None and cur_vy is not None:
                poly_verts.append((cur_vx, cur_vy))
                poly_bulges.append(cur_vb)
            in_vertex = False
            in_polyline_seq = False
            if poly_is_3d_or_mesh or len(poly_verts) < 2:
                poly_verts = []
                poly_bulges = []
                return

            closed = poly_closed
            has_bulge = any(abs(b) > 1e-6 for b in poly_bulges)
            if has_bulge:
                flat: list[tuple[float, float]] = []
                n = len(poly_verts)
                seg_count = n if closed else n - 1
                for idx_p in range(seg_count):
                    flat.extend(_flatten_bulge_segment(poly_verts[idx_p], poly_verts[(idx_p + 1) % n], poly_bulges[idx_p]))
                if not closed:
                    flat.append(poly_verts[-1])
                pts = flat
            else:
                pts = poly_verts

            if len(pts) >= 3 and not closed:
                if math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 0.05:
                    closed = True

            data.total_entities += 1
            data.entity_type_counts["POLYLINE"] = data.entity_type_counts.get("POLYLINE", 0) + 1
            ly = poly_layer.strip() or "0"
            data.layers_set.add(ly)
            h_id = poly_handle or f"FP_{data.total_entities}"
            if len(pts) >= 3 and closed:
                data.raw_polygons.append((h_id, ly, pts, "POLYLINE"))
            elif len(pts) >= 2:
                data.raw_open_polylines.append((h_id, ly, pts))
            poly_verts = []
            poly_bulges = []

        # Main single-pass state machine
        while True:
            pair = next_pair()
            if pair is None:
                break
            code, val = pair

            if code == 0:
                val_s = val.strip()
                if val_s == "EOF":
                    if in_polyline_seq:
                        flush_polyline_seq()
                    elif cur_type:
                        if not flush_entity():
                            return None
                    break

                if val_s == "SECTION":
                    p2 = next_pair()
                    if p2 is None:
                        break
                    section = p2[1].strip().upper()
                    in_section = True
                    header_var = None
                    continue

                if val_s == "ENDSEC":
                    if section == "ENTITIES":
                        if in_polyline_seq:
                            flush_polyline_seq()
                        elif cur_type:
                            if not flush_entity():
                                return None
                        # Done! Skip OBJECTS / CLASSES / ACDSDATA completely!
                        break
                    in_section = False
                    section = None
                    header_var = None
                    continue

                if not in_section:
                    continue

                if section == "ENTITIES":
                    if in_polyline_seq:
                        if val_s == "VERTEX":
                            if in_vertex and cur_vx is not None and cur_vy is not None:
                                poly_verts.append((cur_vx, cur_vy))
                                poly_bulges.append(cur_vb)
                            in_vertex = True
                            cur_vx = None
                            cur_vy = None
                            cur_vb = 0.0
                            continue
                        elif val_s == "SEQEND":
                            flush_polyline_seq()
                            continue
                        else:
                            # Unexpected entity terminates unclosed polyline cleanly
                            flush_polyline_seq()

                    if cur_type:
                        if not flush_entity():
                            return None

                    if val_s == "POLYLINE":
                        in_polyline_seq = True
                        in_vertex = False
                        poly_handle = ""
                        poly_layer = "0"
                        poly_closed = False
                        poly_is_3d_or_mesh = False
                        poly_verts = []
                        poly_bulges = []
                        paper_space = False
                        continue

                    if val_s in _WANTED_ENTITIES:
                        reset_entity(val_s)
                    else:
                        # Track entity count even for skipped types like ARC/SOLID/HATCH
                        if val_s not in ("SEQEND", "VERTEX"):
                            data.total_entities += 1
                            data.entity_type_counts[val_s] = data.entity_type_counts.get(val_s, 0) + 1
                        cur_type = None
                continue

            if not in_section:
                continue

            # HEADER section extraction
            if section == "HEADER":
                if code == 9:
                    header_var = val.strip().upper()
                elif header_var == "$ACADVER" and code == 1:
                    data.acadver = val.strip().upper()
                    # Per Autodesk DXF specification, R2007 (AC1021) and newer ALWAYS use UTF-8
                    if data.acadver >= "AC1021":
                        encoding = "utf-8"
                        data.codepage = "utf-8"
                elif header_var == "$INSUNITS" and code == 70:
                    try:
                        data.insunits_code = int(val.strip())
                    except ValueError:
                        data.insunits_code = 0
                elif header_var == "$DWGCODEPAGE" and code == 3:
                    if data.acadver < "AC1021":
                        cp_key = val.strip().upper()
                        encoding = _CODEPAGE_MAP.get(cp_key, "cp1252")
                        data.codepage = encoding
                continue

            if section != "ENTITIES":
                continue

            # POLYLINE / VERTEX sequence fields
            if in_polyline_seq:
                if not in_vertex:
                    if code == 5:
                        poly_handle = val.strip()
                    elif code == 8:
                        poly_layer = val.strip()
                    elif code == 67 and val.strip() == "1":
                        paper_space = True
                        poly_is_3d_or_mesh = True
                    elif code == 70:
                        try:
                            pf = int(val.strip())
                            poly_closed = bool(pf & 1)
                            if pf & (16 | 64):  # 3D mesh / polyface mesh
                                poly_is_3d_or_mesh = True
                        except ValueError:
                            pass
                else:
                    if code == 10:
                        try:
                            cur_vx = float(val)
                        except ValueError:
                            pass
                    elif code == 20:
                        try:
                            cur_vy = float(val)
                        except ValueError:
                            pass
                    elif code == 42:
                        try:
                            cur_vb = float(val)
                        except ValueError:
                            pass
                continue

            if not cur_type:
                continue

            # Common entity group codes
            if code == 5:
                handle = val.strip()
            elif code == 8:
                layer = val.strip()
            elif code == 67 and val.strip() == "1":
                paper_space = True

            elif cur_type == "LINE":
                if code == 10:
                    x1 = float(val)
                elif code == 20:
                    y1 = float(val)
                elif code == 11:
                    x2 = float(val)
                elif code == 21:
                    y2 = float(val)

            elif cur_type == "CIRCLE":
                if code == 10:
                    x1 = float(val)
                elif code == 20:
                    y1 = float(val)
                elif code == 40:
                    radius = float(val)

            elif cur_type == "LWPOLYLINE":
                if code == 70:
                    try:
                        flags = int(val.strip())
                    except ValueError:
                        pass
                elif code == 10:
                    if lw_cur_x is not None and lw_cur_y is not None:
                        lw_pts.append((lw_cur_x, lw_cur_y))
                        lw_bulges.append(lw_cur_b)
                    lw_cur_x = float(val)
                    lw_cur_y = None
                    lw_cur_b = 0.0
                elif code == 20:
                    lw_cur_y = float(val)
                elif code == 42:
                    lw_cur_b = float(val)

            elif cur_type == "INSERT":
                if code == 2:
                    block_name = val.strip()

            elif cur_type in ("TEXT", "ATTRIB"):
                if code == 10:
                    x1 = float(val)
                elif code == 20:
                    y1 = float(val)
                elif code == 11:
                    ax = float(val)
                    has_align = True
                elif code == 21:
                    ay = float(val)
                    has_align = True
                elif code == 40:
                    hv = float(val)
                    height = hv if hv > 0 else None
                elif code == 1:
                    txt_chunks.append(val)

            elif cur_type == "MTEXT":
                if code == 10:
                    x1 = float(val)
                elif code == 20:
                    y1 = float(val)
                elif code == 40:
                    hv = float(val)
                    height = hv if hv > 0 else None
                elif code in (3, 1):
                    txt_chunks.append(val)

            elif cur_type == "DIMENSION":
                if code == 11:
                    ax = float(val)
                    has_align = True
                elif code == 21:
                    ay = float(val)
                    has_align = True
                elif code == 42:
                    try:
                        meas_val = float(val)
                    except ValueError:
                        pass
                elif code == 1:
                    txt_chunks.append(val)

            elif cur_type in ("LEADER", "MLEADER"):
                if code == 10:
                    ldr_cur_x = float(val)
                elif code == 20 and ldr_cur_x is not None:
                    ldr_pts.append((ldr_cur_x, float(val)))
                    ldr_cur_x = None

    return data
