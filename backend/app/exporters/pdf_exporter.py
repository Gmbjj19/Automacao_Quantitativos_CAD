"""Enterprise Technical PDF Report Generator with Native CAD Vector Mini-Plan (Sprint E5).

Generates publication-grade engineering reports using PyMuPDF (100% deterministic,
pure vector PDF graphics, zero external browser/GTK dependencies):
1. Cover & Executive Summary (Enterprise graphite/silver/tech-blue identity, critical-lock
   governance banner, KPIs, rollups by structural typology & floor).
2. Native Vector CAD Mini-Plan rendering recognized structural polygons & labels at infinite
   vector resolution with color legend and metric scale bar.
3. Detailed Structural Quantities Table (Element, Type, Floor, Dimensions, Concrete, Formwork,
   Steel NBR 7480, Confidence, Validation Status).
4. Auditable Calculation Memories & Open Technical Audit Pendencies.
"""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any

import pymupdf


# Enterprise Color Palette (0..1 RGB tuples for PyMuPDF)
C_GRAPHITE = (0.043, 0.067, 0.125)      # #0B1120
C_SURFACE = (0.094, 0.129, 0.212)       # #182136
C_SLATE_DARK = (0.118, 0.161, 0.231)    # #1E293B
C_SLATE_TEXT = (0.20, 0.255, 0.333)     # #334155
C_MUTED = (0.42, 0.48, 0.56)            # #6B7A8F
C_BORDER = (0.82, 0.86, 0.90)           # #D1DBE6
C_ROW_ALT = (0.965, 0.976, 0.988)       # #F6F9FC
C_WHITE = (1.0, 1.0, 1.0)
C_TECH_BLUE = (0.055, 0.647, 0.914)     # #0EA5E9
C_TECH_DARK = (0.012, 0.412, 0.631)     # #0369A1
C_EMERALD = (0.063, 0.725, 0.506)       # #10B981
C_INDIGO = (0.388, 0.400, 0.945)        # #6366F1
C_AMBER = (0.961, 0.620, 0.043)         # #F59E0B
C_TEAL = (0.078, 0.722, 0.651)          # #14B8A6
C_ROSE = (0.882, 0.114, 0.282)          # #E11D48
C_ROSE_BG = (0.996, 0.949, 0.957)       # #FEF2F4
C_AMBER_BG = (1.0, 0.984, 0.922)        # #FFFBEB
C_GREEN_BG = (0.925, 0.992, 0.961)      # #ECFDF5

TYPE_RGB = {
    "PILLAR": C_TECH_BLUE,
    "BEAM": C_EMERALD,
    "SLAB": C_INDIGO,
    "RAMP": C_AMBER,
    "FOUNDATION": C_TEAL,
    "SPECIAL": (0.659, 0.333, 0.969),
}

TYPE_LABEL_PT = {
    "PILLAR": "Pilares",
    "BEAM": "Vigas",
    "SLAB": "Lajes",
    "RAMP": "Rampas",
    "FOUNDATION": "Fundações",
    "SPECIAL": "Aço / Especiais",
}

PAGE_W = 595.28  # A4 portrait width (pt)
PAGE_H = 841.89  # A4 portrait height (pt)
MARGIN = 34.0
CONTENT_W = PAGE_W - 2.0 * MARGIN


def _fmt_dims(el: dict[str, Any]) -> str:
    et = el.get("element_type")
    sub = el.get("subtype") or ""
    w = el.get("width_m")
    l = el.get("length_m")
    h = el.get("height_m")
    d = el.get("diameter_m")
    th = el.get("thickness_m")
    area = el.get("section_area_m2")
    if et == "PILLAR":
        hs = f" H={h:.2f}m" if h else " H=PEND"
        if sub == "CIRCULAR" and d:
            return f"Ø{d * 100:.0f}cm{hs}"
        if w and l:
            return f"{w * 100:.0f}x{l * 100:.0f}cm{hs}"
    if et == "BEAM":
        bs = f"{w * 100:.0f}" if w else "?"
        hs = f"{h * 100:.0f}" if h else "PEND"
        ls = f" L={l:.2f}m" if l else ""
        return f"{bs}/{hs}cm{ls}"
    if et in ("SLAB", "RAMP"):
        as_ = f"A={area:.1f}m2" if area else ""
        ts = f" h={th * 100:.0f}cm" if th else " h=PEND"
        return f"{as_}{ts}".strip()
    if et == "FOUNDATION":
        hs = f" H={h:.2f}m" if h else " H=PEND"
        if sub == "PILE" and d:
            return f"Est.Ø{d * 100:.0f}cm{hs}"
        if w and l:
            return f"{w:.2f}x{l:.2f}m{hs}"
    if et == "SPECIAL":
        return f"{sub} ({el.get('quantity', 1)} pos.)"
    return "-"


def _trunc(text: str, max_len: int) -> str:
    s = str(text or "")
    return s if len(s) <= max_len else s[: max_len - 1] + "…"


def _draw_page_chrome(
    page: pymupdf.Page,
    *,
    section_title: str,
    project_code: str,
    revision_code: str,
    page_num: int,
    total_pages: int,
    generated_at: str,
) -> None:
    """Draw consistent Enterprise running header and footer on interior pages."""
    if page_num > 1:
        page.draw_rect(pymupdf.Rect(0, 0, PAGE_W, 34), color=None, fill=C_GRAPHITE)
        page.draw_rect(pymupdf.Rect(0, 34, PAGE_W, 36.5), color=None, fill=C_TECH_BLUE)
        page.insert_text((MARGIN, 21), "SQI ENTERPRISE  |  RELATÓRIO TÉCNICO ESTRUTURAL", fontsize=8.5, fontname="hebo", color=C_WHITE)
        page.insert_text((PAGE_W - MARGIN - 175, 21), _trunc(f"{project_code} • Rev. {revision_code} • {section_title}", 40), fontsize=7.5, fontname="helv", color=(0.75, 0.83, 0.92))

    # Footer bar
    fy = PAGE_H - 28
    page.draw_line((MARGIN, fy), (PAGE_W - MARGIN, fy), color=C_BORDER, width=0.6)
    page.insert_text(
        (MARGIN, fy + 13),
        f"AI Structural Quantity Intelligence • Gerado em {generated_at} UTC • Cálculo Determinístico Auditável",
        fontsize=7,
        fontname="helv",
        color=C_MUTED,
    )
    page.insert_text(
        (PAGE_W - MARGIN - 62, fy + 13),
        f"Página {page_num} de {total_pages}",
        fontsize=7.5,
        fontname="hebo",
        color=C_SLATE_TEXT,
    )


def _draw_table_header(page: pymupdf.Page, y: float, cols: list[tuple[str, float, str]]) -> float:
    """Draw dark Enterprise table header row; cols = [(title, width, align)]."""
    h = 18.0
    page.draw_rect(pymupdf.Rect(MARGIN, y, MARGIN + CONTENT_W, y + h), color=None, fill=C_SLATE_DARK)
    cx = MARGIN
    for title, width, align in cols:
        tx = cx + 4 if align == "left" else (cx + width - 4 - pymupdf.get_text_length(title, fontname="hebo", fontsize=7.2))
        page.insert_text((max(cx + 2, tx), y + 12.2), title, fontsize=7.2, fontname="hebo", color=C_WHITE)
        cx += width
    return y + h


def _draw_table_row(
    page: pymupdf.Page,
    y: float,
    cols: list[tuple[str, float, str]],
    values: list[str],
    *,
    alt: bool = False,
    bold: bool = False,
    fill_override: tuple[float, float, float] | None = None,
    text_colors: dict[int, tuple[float, float, float]] | None = None,
    row_h: float = 15.5,
) -> float:
    bg = fill_override or (C_ROW_ALT if alt else C_WHITE)
    page.draw_rect(pymupdf.Rect(MARGIN, y, MARGIN + CONTENT_W, y + row_h), color=C_BORDER, fill=bg, width=0.35)
    font = "hebo" if bold else "helv"
    cx = MARGIN
    for idx, ((_, width, align), val) in enumerate(zip(cols, values)):
        max_chars = max(4, int(width / 4.2))
        txt = _trunc(val, max_chars)
        color = (text_colors or {}).get(idx, C_SLATE_TEXT)
        if align == "right":
            tw = pymupdf.get_text_length(txt, fontname=font, fontsize=7.1)
            tx = max(cx + 2, cx + width - 4 - tw)
        else:
            tx = cx + 4
        page.insert_text((tx, y + row_h - 4.8), txt, fontsize=7.1, fontname=font, color=color)
        cx += width
    return y + row_h


def _draw_vector_miniplan(
    page: pymupdf.Page,
    rect: pymupdf.Rect,
    *,
    elements: list[dict[str, Any]],
    viewer_geometry: dict[str, Any] | None,
) -> None:
    """Render native high-resolution CAD vector mini-plan directly into the PDF page."""
    # Dark blueprint background container
    page.draw_rect(rect, color=C_SLATE_DARK, fill=C_GRAPHITE, width=1.0)

    # Collect geometry bounds from active elements (prefer main_plan_bounds_m if available)
    mp = (viewer_geometry or {}).get("main_plan_bounds_m") or (viewer_geometry or {}).get("bounds_m")
    xs: list[float] = []
    ys: list[float] = []
    for el in elements:
        g = el.get("geometry") or {}
        b = g.get("bounds")
        if isinstance(b, (list, tuple)) and len(b) == 4:
            xs.extend([float(b[0]), float(b[2])])
            ys.extend([float(b[1]), float(b[3])])

    if xs and ys:
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
    elif mp:
        min_x, max_x = float(mp["min_x"]), float(mp["max_x"])
        min_y, max_y = float(mp["min_y"]), float(mp["max_y"])
    else:
        page.insert_text(
            (rect.x0 + 24, rect.y0 + rect.height / 2.0),
            "Sem geometria vetorial disponível para renderização da mini-planta nesta revisão.",
            fontsize=9,
            fontname="helv",
            color=(0.65, 0.72, 0.80),
        )
        return

    span_x = max(1.0, max_x - min_x)
    span_y = max(1.0, max_y - min_y)
    pad = 22.0
    usable_w = max(40.0, rect.width - 2.0 * pad)
    usable_h = max(40.0, rect.height - 2.0 * pad - 24.0)
    scale = min(usable_w / span_x, usable_h / span_y)
    off_x = rect.x0 + pad + (usable_w - span_x * scale) / 2.0
    off_y = rect.y0 + pad + (usable_h - span_y * scale) / 2.0

    def _to_pdf(x: float, y: float) -> pymupdf.Point:
        px = off_x + (x - min_x) * scale
        py = off_y + (max_y - y) * scale  # flip CAD Y -> PDF Y
        return pymupdf.Point(px, py)

    # 1. Subtle CAD background wireframe (clipped & decimated for crisp speed)
    if viewer_geometry:
        bg_shape = page.new_shape()
        bg_lines = viewer_geometry.get("lines") or []
        stride = max(1, len(bg_lines) // 1800)
        for ln in bg_lines[::stride]:
            s_pt, e_pt = ln.get("start"), ln.get("end")
            if not s_pt or not e_pt:
                continue
            if not (min_x - 2 <= s_pt[0] <= max_x + 2 and min_y - 2 <= s_pt[1] <= max_y + 2):
                continue
            bg_shape.draw_line(_to_pdf(s_pt[0], s_pt[1]), _to_pdf(e_pt[0], e_pt[1]))
        bg_shape.finish(color=(0.18, 0.24, 0.34), width=0.25)
        bg_shape.commit()

    # 2. Structural elements drawn bottom-to-top (Slabs -> Ramps -> Foundations -> Beams -> Pillars)
    draw_order = {"SLAB": 0, "RAMP": 1, "FOUNDATION": 2, "BEAM": 3, "SPECIAL": 4, "PILLAR": 5}
    sorted_els = sorted(elements, key=lambda e: draw_order.get(e.get("element_type", ""), 3))

    for el in sorted_els:
        g = el.get("geometry") or {}
        etype = el.get("element_type", "PILLAR")
        is_crit = el.get("validation_status") == "CRITICAL_BLOCKED"
        stroke = C_ROSE if is_crit else TYPE_RGB.get(etype, C_TECH_BLUE)
        fill_op = 0.16 if etype in ("SLAB", "RAMP") else (0.28 if etype in ("BEAM", "FOUNDATION") else 0.45)

        shape = page.new_shape()
        if g.get("kind") == "circle" and g.get("center") and g.get("radius_m"):
            c_pdf = _to_pdf(float(g["center"][0]), float(g["center"][1]))
            r_pdf = max(1.2, float(g["radius_m"]) * scale)
            shape.draw_circle(c_pdf, r_pdf)
            shape.finish(color=stroke, fill=stroke, fill_opacity=fill_op, width=0.65)
            shape.commit()
        elif g.get("points") and len(g["points"]) >= 3:
            pts_pdf = [_to_pdf(float(p[0]), float(p[1])) for p in g["points"]]
            shape.draw_polyline(pts_pdf)
            shape.finish(color=stroke, fill=stroke, fill_opacity=fill_op, closePath=True, width=0.65)
            shape.commit()

        # Render crisp tag label for Pillars, Foundations and Ramps (avoid cluttering tiny beams)
        tag = el.get("tag")
        cent = g.get("centroid")
        if tag and cent and (etype in ("PILLAR", "FOUNDATION", "RAMP") or len(sorted_els) <= 60):
            cp = _to_pdf(float(cent[0]), float(cent[1]))
            if rect.x0 + 6 <= cp.x <= rect.x1 - 24 and rect.y0 + 10 <= cp.y <= rect.y1 - 24:
                page.insert_text((cp.x - 6, cp.y + 2), _trunc(tag, 8), fontsize=4.6, fontname="hebo", color=C_WHITE)

    # 3. Bottom Legend & Graphic Metric Scale Bar inside viewport
    ly = rect.y1 - 14.0
    page.draw_rect(pymupdf.Rect(rect.x0 + 1, rect.y1 - 22, rect.x1 - 1, rect.y1 - 1), color=None, fill=C_SURFACE)
    lx = rect.x0 + 12.0
    for key, label in [("PILLAR", "Pilares"), ("BEAM", "Vigas"), ("SLAB", "Lajes"), ("RAMP", "Rampas"), ("FOUNDATION", "Fundações")]:
        page.draw_rect(pymupdf.Rect(lx, ly - 5, lx + 6, ly + 1), color=None, fill=TYPE_RGB[key])
        page.insert_text((lx + 9, ly + 1), label, fontsize=6.5, fontname="helv", color=(0.85, 0.90, 0.96))
        lx += 62.0
    page.draw_rect(pymupdf.Rect(lx, ly - 5, lx + 6, ly + 1), color=None, fill=C_ROSE)
    page.insert_text((lx + 9, ly + 1), "Bloqueado Crítico", fontsize=6.5, fontname="helv", color=(0.98, 0.72, 0.78))

    # Metric scale bar (pick nice round meter length: 1, 2, 5, 10, 20m)
    target_px = 55.0
    raw_m = target_px / max(scale, 1e-6)
    nice_m = min((1.0, 2.0, 5.0, 10.0, 20.0, 50.0), key=lambda m: abs(m - raw_m))
    bar_w = nice_m * scale
    bx1 = rect.x1 - 14.0
    bx0 = max(rect.x0 + 380.0, bx1 - bar_w)
    page.draw_line((bx0, ly - 1), (bx1, ly - 1), color=C_WHITE, width=1.2)
    page.draw_line((bx0, ly - 4), (bx0, ly + 2), color=C_WHITE, width=1.0)
    page.draw_line((bx1, ly - 4), (bx1, ly + 2), color=C_WHITE, width=1.0)
    page.insert_text((bx0, ly - 5), f"Escala: {nice_m:.0f} m", fontsize=6.2, fontname="hebo", color=C_WHITE)


def generate_revision_pdf(payload: dict[str, Any]) -> bytes:
    """Generate a complete multi-page Enterprise Technical PDF Report for a revision."""
    company = payload["company"]
    work = payload["work"]
    project = payload["project"]
    revision = payload["revision"]
    floors = payload.get("floors", [])
    files = payload.get("files", [])
    elements = payload.get("elements", [])
    memories = payload.get("memories", [])
    findings = payload.get("findings", [])
    viewer_geometry = payload.get("viewer_geometry")
    algo_ver = payload.get("algorithm_version", "math-engine-2.0.0")
    generated_at = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M")

    active_els = [e for e in elements if not e.get("is_excluded_from_totals")]
    tot_conc = sum(float(e.get("concrete_volume_m3") or 0.0) for e in active_els)
    tot_form = sum(float(e.get("formwork_area_m2") or 0.0) for e in active_els)
    tot_steel_det = sum(float(e.get("steel_weight_kg") or 0.0) for e in active_els if e.get("steel_source") == "DETAILED")
    tot_steel_est = sum(float(e.get("steel_weight_kg") or 0.0) for e in active_els if e.get("steel_source") == "ESTIMATED")
    tot_steel = tot_steel_det + tot_steel_est
    validated_n = sum(1 for e in active_els if e.get("validation_status") == "VALIDATED")
    open_crit = sum(1 for f in findings if f.get("status") == "OPEN" and f.get("severity") == "CRITICAL")
    open_warn = sum(1 for f in findings if f.get("status") == "OPEN" and f.get("severity") == "WARNING")

    doc = pymupdf.open()
    page_sections: list[str] = []

    def _new_page(section_name: str) -> pymupdf.Page:
        p = doc.new_page(width=PAGE_W, height=PAGE_H)
        page_sections.append(section_name)
        return p

    # =========================================================================
    # PAGE 1: Cover Banner, Project Info, Critical Lock Notice & Executive Rollup
    # =========================================================================
    p1 = _new_page("Resumo Executivo")
    # Hero Enterprise Banner
    p1.draw_rect(pymupdf.Rect(0, 0, PAGE_W, 108), color=None, fill=C_GRAPHITE)
    p1.draw_rect(pymupdf.Rect(0, 108, PAGE_W, 111.5), color=None, fill=C_TECH_BLUE)
    p1.insert_text((MARGIN, 32), "SQI ENTERPRISE  •  ENGINEERING INTELLIGENCE", fontsize=8.5, fontname="hebo", color=C_TECH_BLUE)
    p1.insert_text((MARGIN, 56), "RELATÓRIO TÉCNICO DE QUANTITATIVOS ESTRUTURAIS", fontsize=15.5, fontname="hebo", color=C_WHITE)
    p1.insert_text(
        (MARGIN, 76),
        _trunc(f"{project['code']} — {project['name']}  |  Revisão {revision['revision_code']} ({revision['status']})", 86),
        fontsize=9.5,
        fontname="helv",
        color=(0.82, 0.88, 0.95),
    )
    p1.insert_text(
        (MARGIN, 94),
        f"Motor Determinístico: {algo_ver}  •  Processamento: {generated_at} UTC  •  Norma: {project.get('design_standard', 'ABNT NBR 6118')}",
        fontsize=7.5,
        fontname="helv",
        color=(0.60, 0.70, 0.82),
    )

    y = 126.0
    # Governance Critical Lock Banner (Master Prompt §8)
    if open_crit > 0:
        p1.draw_rect(pymupdf.Rect(MARGIN, y, MARGIN + CONTENT_W, y + 34), color=C_ROSE, fill=C_ROSE_BG, width=0.9)
        p1.insert_text((MARGIN + 10, y + 13), f"BLOQUEIO DE AUDITORIA TÉCNICA — {open_crit} PENDÊNCIA(S) CRÍTICA(S) ABERTA(S)", fontsize=8.2, fontname="hebo", color=C_ROSE)
        p1.insert_text(
            (MARGIN + 10, y + 25),
            "Elementos com ocorrências críticas não podem ser considerados definitivamente validados para compra/medição até resolução.",
            fontsize=7.3,
            fontname="helv",
            color=C_SLATE_TEXT,
        )
        y += 44.0

    # Metadata Grid Card
    p1.draw_rect(pymupdf.Rect(MARGIN, y, MARGIN + CONTENT_W, y + 66), color=C_BORDER, fill=C_ROW_ALT, width=0.6)
    cnpj_part = f" (CNPJ: {company['cnpj']})" if company.get("cnpj") else ""
    meta_left = [
        ("Organização:", f"{company['name']}{cnpj_part}"),
        ("Obra:", f"{work['code']} — {work['name']}"),
        ("Cliente / Local:", f"{work.get('client_name') or '-'}  |  {work.get('location') or '-'}"),
    ]
    meta_right = [
        ("Disciplina / Norma:", f"{project.get('discipline', 'ESTRUTURAS')} / {project.get('design_standard', 'NBR 6118')}"),
        ("Pranchas Importadas:", f"{len(files)} arquivo(s) versionado(s) com SHA-256"),
        ("Status Auditoria:", f"{open_crit} crítica(s) • {open_warn} atenção • {validated_n}/{len(active_els)} validado(s)"),
    ]
    for i, (k, v) in enumerate(meta_left):
        ry = y + 16 + i * 18
        p1.insert_text((MARGIN + 10, ry), k, fontsize=7.5, fontname="hebo", color=C_MUTED)
        p1.insert_text((MARGIN + 78, ry), _trunc(v, 36), fontsize=7.8, fontname="helv", color=C_SLATE_DARK)
    for i, (k, v) in enumerate(meta_right):
        ry = y + 16 + i * 18
        p1.insert_text((MARGIN + 275, ry), k, fontsize=7.5, fontname="hebo", color=C_MUTED)
        p1.insert_text((MARGIN + 365, ry), _trunc(v, 32), fontsize=7.8, fontname="helv", color=C_SLATE_DARK)
    y += 78.0

    # 4 Executive KPI Cards
    kpi_w = (CONTENT_W - 24.0) / 4.0
    kpis = [
        ("CONCRETO TOTAL", f"{tot_conc:.3f} m³", "Sem dupla contagem", C_TECH_BLUE),
        ("FÔRMAS TOTAIS", f"{tot_form:.2f} m²", "Critérios congelados", C_EMERALD),
        ("AÇO (NBR 7480)", f"{tot_steel:.1f} kg", f"Det: {tot_steel_det:.0f} | Est: {tot_steel_est:.0f}", C_INDIGO),
        ("ELEMENTOS ATIVOS", f"{len(active_els)} un", f"{validated_n} validado(s)", C_ROSE if open_crit > 0 else C_EMERALD),
    ]
    for idx, (lbl, val, sub, accent) in enumerate(kpis):
        kx = MARGIN + idx * (kpi_w + 8.0)
        p1.draw_rect(pymupdf.Rect(kx, y, kx + kpi_w, y + 54), color=C_BORDER, fill=C_WHITE, width=0.6)
        p1.draw_rect(pymupdf.Rect(kx, y, kx + kpi_w, y + 3), color=None, fill=accent)
        p1.insert_text((kx + 8, y + 16), lbl, fontsize=6.6, fontname="hebo", color=C_MUTED)
        p1.insert_text((kx + 8, y + 34), val, fontsize=12.0, fontname="hebo", color=C_GRAPHITE)
        p1.insert_text((kx + 8, y + 46), sub, fontsize=6.6, fontname="helv", color=C_MUTED)
    y += 68.0

    # Section: Consolidação por Tipologia Estrutural
    p1.insert_text((MARGIN, y), "1. CONSOLIDAÇÃO POR TIPOLOGIA ESTRUTURAL", fontsize=9.5, fontname="hebo", color=C_GRAPHITE)
    y += 8.0
    t_cols = [
        ("Tipologia Estrutural", 148.0, "left"),
        ("Qtd (un)", 60.0, "right"),
        ("Concreto (m³)", 92.0, "right"),
        ("% Vol.", 60.0, "right"),
        ("Fôrma (m²)", 88.0, "right"),
        ("Aço (kg)", 79.28, "right"),
    ]
    y = _draw_table_header(p1, y, t_cols)
    for idx, etype in enumerate(("PILLAR", "BEAM", "SLAB", "RAMP", "FOUNDATION", "SPECIAL")):
        grp = [e for e in active_els if e.get("element_type") == etype]
        if not grp and etype == "SPECIAL":
            continue
        vc = sum(float(e.get("concrete_volume_m3") or 0.0) for e in grp)
        vf = sum(float(e.get("formwork_area_m2") or 0.0) for e in grp)
        vs = sum(float(e.get("steel_weight_kg") or 0.0) for e in grp)
        pct = (vc / tot_conc * 100.0) if tot_conc > 0 else 0.0
        y = _draw_table_row(
            p1, y, t_cols,
            [TYPE_LABEL_PT.get(etype, etype), str(len(grp)), f"{vc:.3f}", f"{pct:.1f}%", f"{vf:.2f}", f"{vs:.1f}"],
            alt=(idx % 2 == 1),
        )
    y = _draw_table_row(
        p1, y, t_cols,
        ["TOTAL CONSOLIDADO", str(len(active_els)), f"{tot_conc:.3f}", "100.0%", f"{tot_form:.2f}", f"{tot_steel:.1f}"],
        bold=True,
        fill_override=(0.90, 0.94, 0.98),
        text_colors={2: C_TECH_DARK, 4: C_TECH_DARK},
    )
    y += 18.0

    # Section: Consolidação por Pavimento
    p1.insert_text((MARGIN, y), "2. CONSOLIDAÇÃO POR PAVIMENTO", fontsize=9.5, fontname="hebo", color=C_GRAPHITE)
    y += 8.0
    fl_cols = [
        ("Pavimento", 170.0, "left"),
        ("Cota Z (m)", 65.0, "right"),
        ("Pé-Dir. (m)", 65.0, "right"),
        ("Elementos", 65.0, "right"),
        ("Concreto (m³)", 82.0, "right"),
        ("Fôrma (m²)", 80.28, "right"),
    ]
    y = _draw_table_header(p1, y, fl_cols)
    floor_lookup = {fl["name"]: fl for fl in floors}
    floor_names: list[str] = [fl["name"] for fl in floors]
    for e in active_els:
        fn = e.get("floor_name") or "Sem pavimento"
        if fn not in floor_names:
            floor_names.append(fn)
    for idx, fname in enumerate(floor_names[:14]):
        grp = [e for e in active_els if (e.get("floor_name") or "Sem pavimento") == fname]
        fl_meta = floor_lookup.get(fname, {})
        z_str = f"{fl_meta['elevation_start_m']:.2f}" if fl_meta.get("elevation_start_m") is not None else "-"
        h_str = f"{fl_meta['ceiling_height_m']:.2f}" if fl_meta.get("ceiling_height_m") is not None else "-"
        vc = sum(float(e.get("concrete_volume_m3") or 0.0) for e in grp)
        vf = sum(float(e.get("formwork_area_m2") or 0.0) for e in grp)
        y = _draw_table_row(p1, y, fl_cols, [fname, z_str, h_str, str(len(grp)), f"{vc:.3f}", f"{vf:.2f}"], alt=(idx % 2 == 1))

    # =========================================================================
    # PAGE 2: Native Vector CAD Mini-Plan
    # =========================================================================
    p2 = _new_page("Mini-Planta Vetorial")
    p2.insert_text((MARGIN, 56), "3. MINI-PLANTA VETORIAL DOS ELEMENTOS RECONHECIDOS", fontsize=10.0, fontname="hebo", color=C_GRAPHITE)
    primary_file = files[0]["original_filename"] if files else "Modelo Estrutural"
    p2.insert_text(
        (MARGIN, 70),
        f"Prancha / Modelo de referência: {primary_file}  •  Renderização vetorial nativa com destaque por tipologia e bloqueios críticos.",
        fontsize=7.8,
        fontname="helv",
        color=C_MUTED,
    )
    _draw_vector_miniplan(
        p2,
        pymupdf.Rect(MARGIN, 80, MARGIN + CONTENT_W, 560),
        elements=active_els,
        viewer_geometry=viewer_geometry,
    )

    # Files & SHA-256 Traceability Summary below Mini-Plan
    y2 = 582.0
    p2.insert_text((MARGIN, y2), "4. RASTREABILIDADE DE ARQUIVOS E CONTROLE CRIPTOGRÁFICO (SHA-256)", fontsize=9.2, fontname="hebo", color=C_GRAPHITE)
    y2 += 8.0
    f_cols = [
        ("Arquivo Técnico", 195.0, "left"),
        ("Formato", 55.0, "left"),
        ("Ver.", 36.0, "right"),
        ("Unidade", 50.0, "left"),
        ("Hash SHA-256 (Rastreabilidade)", 191.28, "left"),
    ]
    y2 = _draw_table_header(p2, y2, f_cols)
    for idx, fl in enumerate(files[:10]):
        y2 = _draw_table_row(
            p2, y2, f_cols,
            [
                fl.get("original_filename", "-"),
                fl.get("file_format", "-"),
                f"v{fl.get('version_number', 1)}",
                fl.get("effective_unit") or "-",
                fl.get("sha256_hash", "-")[:36],
            ],
            alt=(idx % 2 == 1),
        )

    # =========================================================================
    # PAGES 3+: Detailed Structural Elements Table
    # =========================================================================
    el_cols = [
        ("Elem.", 50.0, "left"),
        ("Tipo", 58.0, "left"),
        ("Pavimento", 72.0, "left"),
        ("Dimensões", 104.0, "left"),
        ("Conc.(m³)", 54.0, "right"),
        ("Fôrma(m²)", 54.0, "right"),
        ("Aço(kg)", 45.0, "right"),
        ("Conf.", 34.0, "right"),
        ("Status", 56.28, "left"),
    ]
    cur_p = _new_page("Detalhamento")
    cur_p.insert_text((MARGIN, 56), f"5. DETALHAMENTO DE QUANTITATIVOS POR ELEMENTO ({len(active_els)} ATIVOS)", fontsize=9.5, fontname="hebo", color=C_GRAPHITE)
    cy = _draw_table_header(cur_p, 64.0, el_cols)

    max_pdf_rows = 350
    for idx, el in enumerate(active_els[:max_pdf_rows]):
        if cy > PAGE_H - 52:
            cur_p = _new_page("Detalhamento (cont.)")
            cy = _draw_table_header(cur_p, 48.0, el_cols)
        st = el.get("validation_status", "PENDING")
        st_short = "VALIDADO" if st == "VALIDATED" else ("CRÍTICO" if st == "CRITICAL_BLOCKED" else "PENDENTE")
        st_col = C_EMERALD if st == "VALIDATED" else (C_ROSE if st == "CRITICAL_BLOCKED" else C_AMBER)
        cy = _draw_table_row(
            cur_p, cy, el_cols,
            [
                el.get("tag") or f"#{str(el.get('source_handle') or '')[:6]}",
                el.get("element_type", "-"),
                el.get("floor_name") or "-",
                _fmt_dims(el),
                f"{float(el.get('concrete_volume_m3') or 0.0):.3f}",
                f"{float(el.get('formwork_area_m2') or 0.0):.2f}",
                f"{float(el.get('steel_weight_kg') or 0.0):.1f}",
                f"{int(round(float(el.get('confidence_score', 1.0)) * 100))}%",
                st_short,
            ],
            alt=(idx % 2 == 1),
            text_colors={8: st_col},
        )
    if len(active_els) > max_pdf_rows:
        cur_p.insert_text(
            (MARGIN, min(PAGE_H - 40, cy + 12)),
            f"* Exibindo primeiros {max_pdf_rows} de {len(active_els)} elementos ativos. Consulte o Excel Enterprise para listagem integral.",
            fontsize=7.2,
            fontname="helv",
            color=C_MUTED,
        )

    # =========================================================================
    # SECTION 6: Calculation Memories (Sample / Full up to 120)
    # =========================================================================
    mem_cols = [
        ("Elem.", 48.0, "left"),
        ("Métrica", 74.0, "left"),
        ("Fórmula Aplicada", 215.0, "left"),
        ("Final", 54.0, "right"),
        ("Unid.", 32.0, "left"),
        ("Origem Rastreável", 104.28, "left"),
    ]
    cur_p = _new_page("Memória de Cálculo")
    cur_p.insert_text((MARGIN, 56), f"6. MEMÓRIAS DE CÁLCULO AUDITÁVEIS ({len(memories)} REGISTROS)", fontsize=9.5, fontname="hebo", color=C_GRAPHITE)
    cy = _draw_table_header(cur_p, 64.0, mem_cols)
    for idx, m in enumerate(memories[:120]):
        if cy > PAGE_H - 52:
            cur_p = _new_page("Memória de Cálculo (cont.)")
            cy = _draw_table_header(cur_p, 48.0, mem_cols)
        cy = _draw_table_row(
            cur_p, cy, mem_cols,
            [
                m.get("element_tag") or "-",
                m.get("metric_type", "-"),
                m.get("formula_expression", "-"),
                f"{float(m.get('final_result') or 0.0):.4f}",
                m.get("unit", "-"),
                m.get("source_origin", "-"),
            ],
            alt=(idx % 2 == 1),
        )

    # =========================================================================
    # SECTION 7: Technical Audit Findings & Pendencies
    # =========================================================================
    aud_cols = [
        ("Sev.", 52.0, "left"),
        ("Código", 112.0, "left"),
        ("Elem.", 48.0, "left"),
        ("Ocorrência / Descrição Técnica", 265.0, "left"),
        ("Status", 50.28, "left"),
    ]
    cur_p = _new_page("Auditoria & Pendências")
    cur_p.insert_text((MARGIN, 56), f"7. AUDITORIA TÉCNICA E PENDÊNCIAS ({len(findings)} OCORRÊNCIAS)", fontsize=9.5, fontname="hebo", color=C_GRAPHITE)
    cy = _draw_table_header(cur_p, 64.0, aud_cols)
    if not findings:
        cur_p.draw_rect(pymupdf.Rect(MARGIN, cy + 6, MARGIN + CONTENT_W, cy + 32), color=C_EMERALD, fill=C_GREEN_BG, width=0.7)
        cur_p.insert_text((MARGIN + 10, cy + 22), "Nenhuma pendência técnica registrada nesta revisão.", fontsize=8.5, fontname="hebo", color=(0.05, 0.45, 0.25))
    else:
        for idx, f in enumerate(findings[:150]):
            if cy > PAGE_H - 52:
                cur_p = _new_page("Auditoria & Pendências (cont.)")
                cy = _draw_table_header(cur_p, 48.0, aud_cols)
            sev = f.get("severity", "INFO")
            sc = C_ROSE if sev == "CRITICAL" else (C_AMBER if sev == "WARNING" else C_TECH_DARK)
            cy = _draw_table_row(
                cur_p, cy, aud_cols,
                [
                    sev,
                    f.get("code", "-"),
                    f.get("element_tag") or "Geral",
                    f"{f.get('title', '')} — {f.get('description', '')}",
                    f.get("status", "OPEN"),
                ],
                alt=(idx % 2 == 1),
                text_colors={0: sc},
            )

    # Stamp running header & page numbers across all pages
    total_pages = len(doc)
    for i in range(total_pages):
        _draw_page_chrome(
            doc[i],
            section_title=page_sections[i],
            project_code=project["code"],
            revision_code=revision["revision_code"],
            page_num=i + 1,
            total_pages=total_pages,
            generated_at=generated_at,
        )

    pdf_bytes = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return pdf_bytes
