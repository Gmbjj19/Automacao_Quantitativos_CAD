"""Surgical Multimodal AI Disambiguator, 512x512 Vector Crop Renderer & Raster Calibrator (Sprint E5).

Strict Engineering Governance (Master Prompt §3.3, §13 & §15):
- NEVER replaces the deterministic Math Engine and NEVER auto-commits changes to DB.
- Invoked ONLY surgically on elements with open pending/critical findings
  (`UNTAGGED_ELEMENT`, `MISSING_BEAM_HEIGHT`, `VARIABLE_BEAM_HEIGHT`,
  `MISSING_FOUNDATION_HEIGHT`, `MISSING_HEIGHT`, `MISSING_SLAB_THICKNESS`).
- Every suggestion MUST pass `assert_no_fabricated_dimensions()` and carry
  `requires_human_validation = True` plus literal drawing evidence + 512x512 crop PNG.
- Operates in 2 modes:
  1. Deterministic Expanded-Context Evidence Engine (always active, 100% offline, zero hallucination).
  2. Optional Gemini Vision Multimodal Escalation (automatically enabled when `GEMINI_API_KEY`
     is configured in environment variables and Stage 1 needs visual OCR/disambiguation).
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import re
from typing import Any

import httpx
import pymupdf

from app.engine.ai_interface import assert_no_fabricated_dimensions


_BEAM_SEC_RE = re.compile(r"\b(\d{2,3})\s*[/xX×]\s*(\d{2,3})\b")
_H_VAL_RE = re.compile(r"\b(?:H|h|ALT\.?|ESP\.?|e)\s*=\s*(\d+(?:[.,]\d+)?)\s*(cm|mm|m)?\b")
_PILLAR_TAG_RE = re.compile(r"\b(P(?:IL|[TCEABM])?\d{1,4}[A-Z]?)\b", re.IGNORECASE)
_BEAM_TAG_RE = re.compile(r"\b(V[BIFAT]?\d{1,4}[A-Z]?)\b", re.IGNORECASE)
_SLAB_TAG_RE = re.compile(r"\b((?:L|LAJ|R|RMP)\d{1,4}[A-Z]?)\b", re.IGNORECASE)
_FND_TAG_RE = re.compile(r"\b((?:BL|SAP|EST|TUB)\d{1,4}[A-Z]?)\b", re.IGNORECASE)

ACTIONABLE_FINDING_CODES = {
    "MISSING_BEAM_HEIGHT",
    "VARIABLE_BEAM_HEIGHT",
    "MISSING_FOUNDATION_HEIGHT",
    "MISSING_HEIGHT",
    "MISSING_SLAB_THICKNESS",
    "UNTAGGED_ELEMENT",
    "DIMENSION_TEXT_MISMATCH",
}


@dataclass
class DisambiguationProposal:
    element_id: str
    element_tag: str | None
    element_type: str
    finding_id: str | None
    finding_code: str
    status: str  # PROPOSAL_READY | INSUFFICIENT_DRAWING_EVIDENCE
    provider: str  # CONTEXTUAL_EVIDENCE_ENGINE | GEMINI_VISION_MULTIMODAL
    proposed_fields: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0
    rationale: str = ""
    evidence_texts: list[str] = field(default_factory=list)
    crop_png_base64: str | None = None
    requires_human_validation: bool = True


def render_element_crop_png(
    viewer_geometry: dict[str, Any] | None,
    target_element: dict[str, Any],
    *,
    radius_m: float | None = None,
    size_px: int = 512,
) -> bytes:
    """Render a crisp 512x512 vector PNG crop centered on a pending structural element."""
    geom = target_element.get("geometry") or {}
    bounds = geom.get("bounds")
    cent = geom.get("centroid")

    if isinstance(bounds, (list, tuple)) and len(bounds) == 4:
        bx0, by0, bx1, by1 = [float(v) for v in bounds]
        cx, cy = 0.5 * (bx0 + bx1), 0.5 * (by0 + by1)
        span = max(bx1 - bx0, by1 - by0, 0.8)
    elif isinstance(cent, (list, tuple)) and len(cent) >= 2:
        cx, cy = float(cent[0]), float(cent[1])
        span = 1.0
    else:
        cx, cy, span = 0.0, 0.0, 4.0

    half = radius_m if radius_m is not None else max(3.2, min(8.5, span * 1.45))
    min_x, max_x = cx - half, cx + half
    min_y, max_y = cy - half, cy + half

    doc = pymupdf.open()
    page = doc.new_page(width=size_px, height=size_px)
    # Dark engineering canvas background
    page.draw_rect(pymupdf.Rect(0, 0, size_px, size_px), color=None, fill=(0.043, 0.067, 0.125))

    pad = 22.0
    usable = size_px - 2.0 * pad
    scale = usable / max(2.0 * half, 1e-6)

    def _pt(x: float, y: float) -> pymupdf.Point:
        return pymupdf.Point(pad + (x - min_x) * scale, pad + (max_y - y) * scale)

    # Subtle 1m coordinate grid
    grid = page.new_shape()
    gx0 = math.floor(min_x)
    while gx0 <= math.ceil(max_x):
        grid.draw_line(_pt(gx0, min_y), _pt(gx0, max_y))
        gx0 += 1
    gy0 = math.floor(min_y)
    while gy0 <= math.ceil(max_y):
        grid.draw_line(_pt(min_x, gy0), _pt(max_x, gy0))
        gy0 += 1
    grid.finish(color=(0.10, 0.14, 0.22), width=0.45)
    grid.commit()

    # Background CAD geometry inside crop window
    if viewer_geometry:
        bg_lines = page.new_shape()
        for ln in viewer_geometry.get("lines") or []:
            s, e = ln.get("start"), ln.get("end")
            if not s or not e:
                continue
            if max(s[0], e[0]) < min_x or min(s[0], e[0]) > max_x or max(s[1], e[1]) < min_y or min(s[1], e[1]) > max_y:
                continue
            bg_lines.draw_line(_pt(s[0], s[1]), _pt(e[0], e[1]))
        bg_lines.finish(color=(0.35, 0.44, 0.56), width=0.8)
        bg_lines.commit()

        bg_polys = page.new_shape()
        for pl in viewer_geometry.get("polylines") or []:
            pts = pl.get("points") or []
            if len(pts) < 2:
                continue
            if not any(min_x <= p[0] <= max_x and min_y <= p[1] <= max_y for p in pts):
                continue
            bg_polys.draw_polyline([_pt(p[0], p[1]) for p in pts])
            bg_polys.finish(color=(0.40, 0.52, 0.68), width=0.85, closePath=bool(pl.get("closed")))
        bg_polys.commit()

        bg_circs = page.new_shape()
        for ci in viewer_geometry.get("circles") or []:
            c = ci.get("center")
            r = float(ci.get("radius") or 0.0)
            if not c or r <= 0:
                continue
            if c[0] + r < min_x or c[0] - r > max_x or c[1] + r < min_y or c[1] - r > max_y:
                continue
            bg_circs.draw_circle(_pt(c[0], c[1]), max(1.5, r * scale))
        bg_circs.finish(color=(0.45, 0.58, 0.72), width=0.85)
        bg_circs.commit()

        for tx in viewer_geometry.get("texts") or []:
            p = tx.get("pos")
            txt = str(tx.get("text") or "").strip()
            if not p or not txt:
                continue
            if min_x <= p[0] <= max_x and min_y <= p[1] <= max_y:
                tp = _pt(p[0], p[1])
                page.insert_text((tp.x, tp.y), txt[:42], fontsize=8.5, fontname="hebo", color=(0.86, 0.93, 1.0))

    # Highlight Target Pending Element vividly in Rose-Red + Amber Halo
    target_shape = page.new_shape()
    if geom.get("kind") == "circle" and geom.get("center") and geom.get("radius_m"):
        tc = _pt(float(geom["center"][0]), float(geom["center"][1]))
        tr = max(4.0, float(geom["radius_m"]) * scale)
        target_shape.draw_circle(tc, tr)
        target_shape.finish(color=(0.96, 0.25, 0.37), fill=(0.96, 0.25, 0.37), fill_opacity=0.35, width=2.4)
        target_shape.commit()
    elif geom.get("points") and len(geom["points"]) >= 3:
        tpts = [_pt(float(p[0]), float(p[1])) for p in geom["points"]]
        target_shape.draw_polyline(tpts)
        target_shape.finish(
            color=(0.96, 0.25, 0.37),
            fill=(0.96, 0.25, 0.37),
            fill_opacity=0.32,
            closePath=True,
            width=2.4,
        )
        target_shape.commit()

    # HUD Header inside crop PNG
    page.draw_rect(pymupdf.Rect(0, 0, size_px, 22), color=None, fill=(0.07, 0.11, 0.20))
    lbl = f"ALVO: {target_element.get('tag') or 'SEM_TAG'} ({target_element.get('element_type')})  |  Centro: ({cx:.2f}m, {cy:.2f}m)  |  Raio: {half:.1f}m"
    page.insert_text((10, 14), lbl[:82], fontsize=8.5, fontname="hebo", color=(0.98, 0.78, 0.35))

    pix = page.get_pixmap(dpi=72, alpha=False)
    png_bytes = pix.tobytes("png")
    doc.close()
    return png_bytes


def _normalize_dim_m(val: float, unit: str | None) -> float:
    u = (unit or "").lower()
    if u == "mm" or (not u and val >= 300.0):
        return round(val / 1000.0, 4)
    if u == "cm" or (not u and val >= 8.0):
        return round(val / 100.0, 4)
    return round(val, 4)


def _call_gemini_vision_optional(
    crop_png: bytes,
    target_element: dict[str, Any],
    finding_code: str,
    nearby_texts: list[str],
) -> dict[str, Any] | None:
    """Optional Gemini Vision escalation when GEMINI_API_KEY is configured in environment."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    model_name = os.getenv("SQI_GEMINI_MODEL", "gemini-2.5-flash").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
    prompt = (
        "Você é um assistente técnico de engenharia estrutural auditando um recorte CAD 512x512 px. "
        "O elemento destacado em VERMELHO possui a pendência: "
        f"{finding_code} (Tipo: {target_element.get('element_type')}, Tag atual: {target_element.get('tag')}). "
        f"Textos CAD próximos extraídos: {nearby_texts[:20]}. "
        "REGRAS ESTRITAS: "
        "1) Leia APENAS textos/cotas LITERALMENTE visíveis na imagem ou lista. "
        "2) NUNCA invente ou estime dimensões ausentes nem calcule volumes/fôrmas/aço. "
        "3) Se não houver evidência clara legível, retorne proposed_fields vazio {}. "
        'Responda SOMENTE JSON válido: {"proposed_fields": {"tag"?: str, "height_m"?: float, "width_m"?: float, "thickness_m"?: float}, "confidence": 0.0-1.0, "rationale": str, "evidence": [str]}'
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {
                        "inline_data": {
                            "mime_type": "image/png",
                            "data": base64.b64encode(crop_png).decode("ascii"),
                        }
                    },
                ]
            }
        ],
        "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
    }
    try:
        resp = httpx.post(url, json=payload, timeout=15.0)
        if resp.status_code != 200:
            return None
        data = resp.json()
        raw_txt = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(raw_txt)
        pf = parsed.get("proposed_fields") or {}
        assert_no_fabricated_dimensions(pf)
        # Keep strictly whitelisted editable geometry/tag fields
        allowed = {"tag", "width_m", "length_m", "height_m", "diameter_m", "thickness_m"}
        cleaned = {k: v for k, v in pf.items() if k in allowed and v is not None}
        return {
            "proposed_fields": cleaned,
            "confidence": float(parsed.get("confidence", 0.0)),
            "rationale": str(parsed.get("rationale", "")),
            "evidence": [str(x) for x in (parsed.get("evidence") or [])],
        }
    except Exception:
        return None


def analyze_pending_element(
    *,
    target_element: dict[str, Any],
    finding_id: str | None,
    finding_code: str,
    viewer_geometry: dict[str, Any] | None,
    peer_elements: list[dict[str, Any]] | None = None,
    include_crop_png: bool = True,
) -> DisambiguationProposal:
    """Analyze a single pending structural element surgically using expanded CAD evidence (+ optional Gemini Vision)."""
    geom = target_element.get("geometry") or {}
    cent = geom.get("centroid") or [0.0, 0.0]
    cx, cy = float(cent[0]), float(cent[1])
    etype = target_element.get("element_type", "PILLAR")
    cur_tag = target_element.get("tag")
    peers = peer_elements or []

    # 1. Gather nearby CAD texts within expanded 6.0 m radius sorted by distance
    nearby: list[tuple[float, str]] = []
    if viewer_geometry:
        for tx in viewer_geometry.get("texts") or []:
            p = tx.get("pos")
            txt = str(tx.get("text") or "").strip()
            if not p or not txt:
                continue
            d = math.hypot(float(p[0]) - cx, float(p[1]) - cy)
            if d <= 6.0:
                nearby.append((round(d, 2), txt))
    nearby.sort(key=lambda x: x[0])

    proposed: dict[str, Any] = {}
    evidence: list[str] = []
    rationale = ""
    conf = 0.0
    provider = "CONTEXTUAL_EVIDENCE_ENGINE"

    # 2. Deterministic Contextual Evidence Rules by Finding Code
    if finding_code in ("MISSING_BEAM_HEIGHT", "VARIABLE_BEAM_HEIGHT") and etype == "BEAM":
        cur_w = float(target_element.get("width_m") or 0.0)
        # (a) Check sibling beam spans with the EXACT same tag on the same revision
        if cur_tag:
            same_tag_heights = [
                float(p["height_m"])
                for p in peers
                if p.get("id") != target_element.get("id")
                and p.get("element_type") == "BEAM"
                and (p.get("tag") or "").upper() == cur_tag.upper()
                and p.get("height_m") is not None
            ]
            if same_tag_heights:
                h_sug = round(same_tag_heights[0], 4)
                proposed["height_m"] = h_sug
                evidence.append(f"Trecho contínuo da mesma viga {cur_tag} possui h={h_sug * 100:.0f}cm")
                rationale = f"Altura h={h_sug:.2f}m identificada em outro trecho contínuo da própria viga {cur_tag}."
                conf = 0.88

        # (b) Search expanded CAD texts for `bw/h` matching measured beam width within ±3cm
        if not proposed:
            for dist, txt in nearby:
                for m in _BEAM_SEC_RE.finditer(txt):
                    bw_m = float(m.group(1)) / 100.0
                    bh_m = float(m.group(2)) / 100.0
                    if 0.10 <= bw_m <= 1.20 and 0.20 <= bh_m <= 2.50:
                        if cur_w <= 0.01 or abs(bw_m - cur_w) <= 0.035:
                            proposed["height_m"] = round(bh_m, 4)
                            evidence.append(f"Texto '{txt}' a {dist:.2f}m compatível com bw={bw_m * 100:.0f}cm")
                            rationale = (
                                f"Notação de seção '{m.group(0)}' encontrada a {dist:.2f}m do eixo da viga, "
                                f"compatível com a largura geométrica medida ({cur_w * 100:.0f}cm)."
                            )
                            conf = 0.84 if dist <= 3.0 else 0.72
                            break
                if proposed:
                    break

    elif finding_code == "MISSING_FOUNDATION_HEIGHT" and etype == "FOUNDATION":
        for dist, txt in nearby:
            mh = _H_VAL_RE.search(txt)
            if mh:
                hv = _normalize_dim_m(float(mh.group(1).replace(",", ".")), mh.group(2))
                if 0.20 <= hv <= 15.0:
                    proposed["height_m"] = hv
                    evidence.append(f"Texto '{txt}' a {dist:.2f}m")
                    rationale = f"Altura/profundidade H={hv:.2f}m localizada no texto '{txt}' a {dist:.2f}m do elemento."
                    conf = 0.82 if dist <= 3.0 else 0.70
                    break

    elif finding_code == "MISSING_SLAB_THICKNESS" and etype in ("SLAB", "RAMP"):
        for dist, txt in nearby:
            mh = _H_VAL_RE.search(txt)
            if mh:
                th = _normalize_dim_m(float(mh.group(1).replace(",", ".")), mh.group(2))
                if 0.07 <= th <= 0.60:
                    proposed["thickness_m"] = th
                    evidence.append(f"Texto '{txt}' a {dist:.2f}m")
                    rationale = f"Espessura h={th * 100:.0f}cm localizada em '{txt}' a {dist:.2f}m do centro da laje."
                    conf = 0.80
                    break

    elif finding_code == "UNTAGGED_ELEMENT":
        used_tags = {
            (p.get("tag") or "").upper()
            for p in peers
            if p.get("element_type") == etype and p.get("floor_id") == target_element.get("floor_id") and p.get("tag")
        }
        # (a) Check vertical shaft homologue at identical (X, Y) <= 0.25m on another floor
        if etype == "PILLAR":
            for p in peers:
                if p.get("element_type") != "PILLAR" or not p.get("tag") or p.get("floor_id") == target_element.get("floor_id"):
                    continue
                pc = (p.get("geometry") or {}).get("centroid")
                if pc and math.hypot(float(pc[0]) - cx, float(pc[1]) - cy) <= 0.25:
                    proposed["tag"] = p["tag"]
                    evidence.append(f"Prumada alinhada em (X,Y) com {p['tag']} no pavimento '{p.get('floor_name') or '-'}'")
                    rationale = f"Pilar alinhado verticalmente (<25cm) com a prumada {p['tag']} de pavimento adjacente."
                    conf = 0.90
                    break

        # (b) Search expanded neighborhood texts for an unused matching tag pattern
        if not proposed:
            pat_map = {"PILLAR": _PILLAR_TAG_RE, "BEAM": _BEAM_TAG_RE, "SLAB": _SLAB_TAG_RE, "RAMP": _SLAB_TAG_RE, "FOUNDATION": _FND_TAG_RE}
            pat = pat_map.get(etype, _PILLAR_TAG_RE)
            for dist, txt in nearby:
                m = pat.search(txt)
                if m:
                    cand = m.group(1).upper()
                    if cand not in used_tags:
                        proposed["tag"] = cand
                        evidence.append(f"Tag '{cand}' em '{txt}' a {dist:.2f}m")
                        rationale = f"Identificação '{cand}' localizada a {dist:.2f}m sem conflito na planta atual."
                        conf = 0.82 if dist <= 3.0 else 0.68
                        break

    # 3. Render 512x512 visual vector crop PNG (for UI inspection & optional Gemini Vision)
    crop_bytes = render_element_crop_png(viewer_geometry, target_element) if include_crop_png else None

    # 4. Optional Gemini Vision Multimodal Escalation if Stage 1 found no proposal and API key is configured
    if not proposed and crop_bytes is not None:
        vis = _call_gemini_vision_optional(crop_bytes, target_element, finding_code, [t for _, t in nearby[:20]])
        if vis and vis.get("proposed_fields"):
            proposed = vis["proposed_fields"]
            conf = vis["confidence"]
            rationale = vis["rationale"]
            evidence = vis["evidence"]
            provider = "GEMINI_VISION_MULTIMODAL"

    # Strict Governance Guardrail (Master Prompt §13): AI can NEVER inject final quantities!
    assert_no_fabricated_dimensions(proposed)

    if not proposed:
        rationale = (
            "Nenhuma cota ou tag literal inequívoca encontrada num raio de 6,0m. "
            "Por governança técnica, nenhum valor foi estimado ou inventado — informe manualmente no editor."
        )

    return DisambiguationProposal(
        element_id=str(target_element.get("id", "")),
        element_tag=cur_tag,
        element_type=etype,
        finding_id=finding_id,
        finding_code=finding_code,
        status="PROPOSAL_READY" if proposed else "INSUFFICIENT_DRAWING_EVIDENCE",
        provider=provider,
        proposed_fields=proposed,
        confidence=round(conf, 2),
        rationale=rationale,
        evidence_texts=evidence[:6] if evidence else [f"{t} ({d:.1f}m)" for d, t in nearby[:5]],
        crop_png_base64=base64.b64encode(crop_bytes).decode("ascii") if crop_bytes else None,
        requires_human_validation=True,
    )


def inspect_raster_file(file_path: str | Path) -> dict[str, Any]:
    """Inspect PNG / JPG / Raster image exact pixel dimensions & metadata via PyMuPDF without inventing scale."""
    path = Path(file_path)
    pix_raw = pymupdf.Pixmap(str(path))
    w_px = int(pix_raw.width)
    h_px = int(pix_raw.height)
    doc = pymupdf.open(str(path))
    try:
        page = doc[0]
        zoom = min(1.0, 420.0 / max(page.rect.width, 1.0))
        thumb = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        thumb_b64 = base64.b64encode(thumb.tobytes("png")).decode("ascii")
    finally:
        doc.close()

    return {
        "width_px": w_px,
        "height_px": h_px,
        "aspect_ratio": round(w_px / max(h_px, 1), 4),
        "calibrated": False,
        "meters_per_pixel": None,
        "preview_png_base64": thumb_b64,
    }


def compute_raster_calibration(
    p1_px: tuple[float, float],
    p2_px: tuple[float, float],
    real_distance_m: float,
) -> dict[str, Any]:
    """Deterministically calibrate pixels -> meters from two engineer-picked reference points."""
    if real_distance_m <= 0:
        raise ValueError("A distância real de referência deve ser maior que zero.")
    px_dist = math.hypot(p2_px[0] - p1_px[0], p2_px[1] - p1_px[1])
    if px_dist < 5.0:
        raise ValueError("Os dois pontos de calibração estão muito próximos (< 5 pixels).")
    m_per_px = round(real_distance_m / px_dist, 6)
    return {
        "calibrated": True,
        "p1_px": [round(p1_px[0], 2), round(p1_px[1], 2)],
        "p2_px": [round(p2_px[0], 2), round(p2_px[1], 2)],
        "pixel_distance": round(px_dist, 2),
        "real_distance_m": round(real_distance_m, 4),
        "meters_per_pixel": m_per_px,
        "pixels_per_meter": round(px_dist / real_distance_m, 3),
    }
