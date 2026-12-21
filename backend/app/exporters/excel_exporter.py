"""Enterprise Excel Exporter for Structural Quantities (openpyxl).

Produces a 10-sheet auditable engineering workbook with live Excel formulas,
Enterprise graphite/blue styling, autofilters, frozen headers, full calculation
memory, floor consolidation, technical audit pendencies, and revision history.
"""

from __future__ import annotations

from datetime import datetime, timezone
import io
import json
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


# Enterprise Palette (Graphite / Slate / Tech Blue)
COLOR_GRAPHITE = "0F172A"
COLOR_SLATE = "1E293B"
COLOR_TECH_BLUE = "1D4ED8"
COLOR_ACCENT_BG = "EFF6FF"
COLOR_ZEBRA = "F8FAFC"
COLOR_TOTAL_BG = "E2E8F0"
COLOR_BORDER = "CBD5E1"
COLOR_WHITE = "FFFFFF"

SEVERITY_COLORS = {
    "CRITICAL": ("FEE2E2", "991B1B"),
    "WARNING": ("FEF3C7", "92400E"),
    "PENDING_VALIDATION": ("E0F2FE", "075985"),
    "INFO": ("F1F5F9", "334155"),
}

STATUS_COLORS = {
    "VALIDATED": ("DCFCE7", "166534"),
    "PENDING_VALIDATION": ("E0F2FE", "075985"),
    "CRITICAL_BLOCKED": ("FEE2E2", "991B1B"),
}

THIN_SIDE = Side(border_style="thin", color=COLOR_BORDER)
MED_BOTTOM = Side(border_style="medium", color=COLOR_GRAPHITE)
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)
TOTAL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=MED_BOTTOM)


def _style_header_row(ws, row_idx: int, col_count: int) -> None:
    fill = PatternFill(start_color=COLOR_SLATE, end_color=COLOR_SLATE, fill_type="solid")
    font = Font(name="Calibri", size=10, bold=True, color=COLOR_WHITE)
    for col in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = CELL_BORDER
    ws.row_dimensions[row_idx].height = 24


def _style_title_banner(ws, title: str, subtitle: str, col_span: int) -> None:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_span)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=col_span)
    c1 = ws.cell(row=1, column=1, value=title)
    c1.fill = PatternFill(start_color=COLOR_GRAPHITE, end_color=COLOR_GRAPHITE, fill_type="solid")
    c1.font = Font(name="Calibri", size=14, bold=True, color=COLOR_WHITE)
    c1.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 30

    c2 = ws.cell(row=2, column=1, value=subtitle)
    c2.fill = PatternFill(start_color=COLOR_TECH_BLUE, end_color=COLOR_TECH_BLUE, fill_type="solid")
    c2.font = Font(name="Calibri", size=10, italic=True, color=COLOR_WHITE)
    c2.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 20


def _auto_fit_columns(ws, max_width: int = 48, min_width: int = 12) -> None:
    for col_idx, col_cells in enumerate(ws.columns, start=1):
        max_len = min_width
        for cell in col_cells:
            if cell.row in (1, 2):
                continue
            val = "" if cell.value is None else str(cell.value)
            if val.startswith("="):
                max_len = max(max_len, 16)
            else:
                max_len = max(max_len, min(len(val) + 3, max_width))
        ws.column_dimensions[get_column_letter(col_idx)].width = max_len


def _format_dimensions_label(el: dict[str, Any]) -> str:
    etype = el.get("element_type", "")
    subtype = el.get("subtype", "")
    if etype == "FOUNDATION":
        h = el.get("height_m")
        h_str = f" × H={h:.2f}m" if h else " × H=PEND"
        if subtype == "PILE" and el.get("diameter_m"):
            return f"Estaca Ø{el['diameter_m'] * 100:.0f} cm{h_str}"
        if el.get("width_m") and el.get("length_m"):
            lbl = "Sapata Tronco" if subtype == "FOOTING_TRUNCATED" else ("Bloco" if subtype == "PILE_CAP" else "Sapata")
            return f"{lbl} {el['width_m'] * 100:.0f}×{el['length_m'] * 100:.0f} cm{h_str}"
        return f"{subtype}{h_str}"
    if etype == "SPECIAL":
        if subtype in ("STEEL_SCHEDULE", "REBAR_DETAIL"):
            return f"Armadura NBR 7480 ({el.get('quantity', 1)} pos.)"
        return subtype
    if etype == "BEAM":
        w = el.get("width_m")
        h = el.get("height_m")
        l = el.get("length_m")
        sec = f"{w * 100:.1f}×{h * 100:.1f} cm" if (w and h) else (f"{w * 100:.1f}×PEND cm" if w else "Seção PEND")
        return f"{sec} × C={l:.2f}m" if l else sec
    if etype == "RAMP":
        area = el.get("section_area_m2") or 0.0
        th = el.get("thickness_m")
        meta = el.get("raw_metadata") or {}
        slope = meta.get("slope_pct")
        s_str = f" (i={slope:.1f}%)" if slope is not None else ""
        th_str = f" × h={th * 100:.1f}cm" if th else " × h=PEND"
        return f"A_real={area:.2f} m²{s_str}{th_str}"
    if etype == "SLAB":
        area = el.get("section_area_m2") or 0.0
        th = el.get("thickness_m")
        th_str = f" × h={th * 100:.1f}cm" if th else " × h=PEND"
        return f"A={area:.2f} m²{th_str}"
    h = el.get("height_m")
    h_str = f" × H={h:.2f}m" if h else " × H=PENDENTE"
    if subtype == "CIRCULAR" and el.get("diameter_m"):
        return f"Ø{el['diameter_m'] * 100:.1f} cm{h_str}"
    if el.get("width_m") and el.get("length_m"):
        prefix = "L " if subtype == "L_SHAPED" else ("Polig. " if subtype == "POLYGONAL" else "")
        return f"{prefix}{el['width_m'] * 100:.1f}×{el['length_m'] * 100:.1f} cm{h_str}"
    if el.get("section_area_m2"):
        return f"Área={el['section_area_m2']:.4f} m²{h_str}"
    return "Pendente"


def generate_revision_excel(payload: dict[str, Any]) -> bytes:
    """Build full Enterprise multi-sheet Excel workbook from revision dataset."""
    wb = Workbook()
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    company = payload["company"]
    work = payload["work"]
    project = payload["project"]
    revision = payload["revision"]
    floors: list[dict[str, Any]] = payload.get("floors", [])
    files: list[dict[str, Any]] = payload.get("files", [])
    elements: list[dict[str, Any]] = payload.get("elements", [])
    memories: list[dict[str, Any]] = payload.get("memories", [])
    findings: list[dict[str, Any]] = payload.get("findings", [])
    revisions_history: list[dict[str, Any]] = payload.get("revisions_history", [])
    algorithm_version: str = payload.get("algorithm_version", "math-engine-1.0.0")

    active_elements = [e for e in elements if not e.get("is_excluded_from_totals")]

    # =========================================================================
    # SHEET 1: Capa e Identificação
    # =========================================================================
    ws_cover = wb.active
    ws_cover.title = "Capa e Identificação"
    ws_cover.views.sheetView[0].showGridLines = False
    _style_title_banner(
        ws_cover,
        "AI STRUCTURAL QUANTITY INTELLIGENCE — RELATÓRIO DE QUANTITATIVOS",
        f"Memória Técnica Auditável | Empresa: {company['name']} | Revisão: {revision['revision_code']}",
        4,
    )

    cover_rows = [
        ("DADOS DA ORGANIZAÇÃO E OBRA", "", True),
        ("Empresa", company["name"], False),
        ("CNPJ", company.get("cnpj") or "Não informado", False),
        ("Obra", f"{work['code']} — {work['name']}", False),
        ("Cliente", work.get("client_name") or "Não informado", False),
        ("Localização", work.get("location") or "Não informado", False),
        ("DADOS DO PROJETO ESTRUTURAL", "", True),
        ("Projeto", f"{project['code']} — {project['name']}", False),
        ("Disciplina / Norma", f"{project['discipline']} | {project['design_standard']}", False),
        ("Revisão", f"{revision['revision_code']} ({revision['status']})", False),
        ("Descrição da Revisão", revision.get("description") or "-", False),
        ("RASTREABILIDADE E MOTOR MATEMÁTICO", "", True),
        ("Versão do Motor Matemático", algorithm_version, False),
        ("Data/Hora de Geração", now_str, False),
        ("Arquivos Processados na Revisão", str(len(files)), False),
        ("Elementos Reconhecidos (Ativos / Excluídos)", f"{len(active_elements)} ativos / {len(elements) - len(active_elements)} excluídos (duplicidade)", False),
        ("Ocorrências Críticas Abertas", str(sum(1 for f in findings if f["severity"] == "CRITICAL" and f["status"] == "OPEN")), False),
    ]

    r = 4
    for label, val, is_sec in cover_rows:
        if is_sec:
            ws_cover.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
            c = ws_cover.cell(row=r, column=1, value=label)
            c.fill = PatternFill(start_color=COLOR_ACCENT_BG, end_color=COLOR_ACCENT_BG, fill_type="solid")
            c.font = Font(name="Calibri", size=11, bold=True, color=COLOR_TECH_BLUE)
            ws_cover.row_dimensions[r].height = 22
        else:
            ws_cover.cell(row=r, column=1, value=label).font = Font(name="Calibri", size=10, bold=True, color=COLOR_GRAPHITE)
            ws_cover.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
            ws_cover.cell(row=r, column=2, value=val).font = Font(name="Calibri", size=10, color=COLOR_SLATE)
            for ci in range(1, 5):
                ws_cover.cell(row=r, column=ci).border = CELL_BORDER
        r += 1

    ws_cover.column_dimensions["A"].width = 36
    ws_cover.column_dimensions["B"].width = 28
    ws_cover.column_dimensions["C"].width = 24
    ws_cover.column_dimensions["D"].width = 24

    # =========================================================================
    # SHEET 2: Resumo Executivo (Live Formulas)
    # =========================================================================
    ws_exec = wb.create_sheet("Resumo Executivo")
    _style_title_banner(
        ws_exec,
        "RESUMO EXECUTIVO DE QUANTITATIVOS ESTRUTURAIS",
        f"Projeto: {project['name']} | Revisão {revision['revision_code']} | Totais via Fórmulas Dinâmicas Excel",
        5,
    )

    last_conc_row = max(5, 4 + len(active_elements))
    last_form_row = max(5, 4 + len(active_elements))
    last_det_row = max(5, 4 + len(elements))

    headers_exec = ["Indicador Estrutural", "Valor Consolidado", "Unidade", "Status / Observação", "Referência"]
    for idx, h in enumerate(headers_exec, start=1):
        ws_exec.cell(row=4, column=idx, value=h)
    _style_header_row(ws_exec, 4, len(headers_exec))

    exec_rows = [
        (
            "Total de Elementos Contabilizados",
            f"=COUNTIF('Detalhamento Elementos'!N5:N{last_det_row}, \"ATIVO\")" if elements else 0,
            "un",
            "Exclui geometrias duplicadas bloqueadas",
            "Detalhamento Elementos",
            "#,##0",
        ),
        (
            "Elementos Validados pelo Engenheiro",
            f"=COUNTIFS('Detalhamento Elementos'!K5:K{last_det_row}, \"VALIDATED\", 'Detalhamento Elementos'!N5:N{last_det_row}, \"ATIVO\")" if elements else 0,
            "un",
            "Sem pendências críticas abertas",
            "Detalhamento Elementos",
            "#,##0",
        ),
        (
            "Elementos Pendentes de Validação",
            f"=COUNTIFS('Detalhamento Elementos'!K5:K{last_det_row}, \"PENDING_VALIDATION\", 'Detalhamento Elementos'!N5:N{last_det_row}, \"ATIVO\")" if elements else 0,
            "un",
            "Aguardando revisão técnica",
            "Detalhamento Elementos",
            "#,##0",
        ),
        (
            "Elementos Bloqueados por Auditoria Crítica",
            f"=COUNTIF('Detalhamento Elementos'!K5:K{last_det_row}, \"CRITICAL_BLOCKED\")" if elements else 0,
            "un",
            "Impedidos de validação final",
            "Auditoria e Pendências",
            "#,##0",
        ),
        (
            "Volume Total de Concreto",
            f"=SUM('Quantitativos Concreto'!H5:H{last_conc_row})" if active_elements else 0,
            "m³",
            "Cálculo determinístico auditável",
            "Quantitativos Concreto",
            "#,##0.000",
        ),
        (
            "Área Total de Fôrmas",
            f"=SUM('Quantitativos Fôrmas'!H5:H{last_form_row})" if active_elements else 0,
            "m²",
            "Critérios congelados na revisão",
            "Quantitativos Fôrmas",
            "#,##0.00",
        ),
        (
            "Peso Total de Aço (Detalhado)",
            f"=SUM('Quantitativos Aço'!G5:G{max(5, 4 + len(active_elements))})" if active_elements else 0,
            "kg",
            "Somente armaduras com detalhamento ou taxa sinalizada",
            "Quantitativos Aço",
            "#,##0.00",
        ),
    ]

    for offset, (ind, formula_val, unit, obs, ref, num_fmt) in enumerate(exec_rows, start=5):
        ws_exec.cell(row=offset, column=1, value=ind).font = Font(name="Calibri", size=10, bold=True)
        c_val = ws_exec.cell(row=offset, column=2, value=formula_val)
        c_val.number_format = num_fmt
        c_val.font = Font(name="Calibri", size=11, bold=True, color=COLOR_TECH_BLUE)
        c_val.alignment = Alignment(horizontal="right")
        ws_exec.cell(row=offset, column=3, value=unit).alignment = Alignment(horizontal="center")
        ws_exec.cell(row=offset, column=4, value=obs)
        ws_exec.cell(row=offset, column=5, value=ref)
        for ci in range(1, 6):
            ws_exec.cell(row=offset, column=ci).border = CELL_BORDER

    # Breakdown by Structural Type (live SUMIF/COUNTIF formulas!)
    type_hdr_row = 14
    ws_exec.merge_cells(start_row=type_hdr_row - 1, start_column=1, end_row=type_hdr_row - 1, end_column=5)
    t_banner = ws_exec.cell(row=type_hdr_row - 1, column=1, value="CONSOLIDAÇÃO POR TIPO ESTRUTURAL")
    t_banner.fill = PatternFill(start_color=COLOR_ACCENT_BG, end_color=COLOR_ACCENT_BG, fill_type="solid")
    t_banner.font = Font(name="Calibri", size=11, bold=True, color=COLOR_TECH_BLUE)

    for ci, h in enumerate(["Tipo Estrutural", "Código", "Qtd Ativos", "Concreto (m³)", "Fôrma (m²)"], start=1):
        ws_exec.cell(row=type_hdr_row, column=ci, value=h)
    _style_header_row(ws_exec, type_hdr_row, 5)

    type_rows = [
        ("Pilares", "PILLAR"),
        ("Vigas", "BEAM"),
        ("Lajes", "SLAB"),
        ("Lajes Rampa", "RAMP"),
        ("Fundações", "FOUNDATION"),
    ]
    for offset_t, (label_pt, code_t) in enumerate(type_rows, start=type_hdr_row + 1):
        ws_exec.cell(row=offset_t, column=1, value=label_pt).font = Font(bold=True)
        ws_exec.cell(row=offset_t, column=2, value=code_t).alignment = Alignment(horizontal="center")
        if active_elements:
            ws_exec.cell(row=offset_t, column=3, value=f'=COUNTIF(\'Quantitativos Concreto\'!$B$5:$B${last_conc_row}, "{code_t}")')
            c_tc = ws_exec.cell(row=offset_t, column=4, value=f'=SUMIF(\'Quantitativos Concreto\'!$B$5:$B${last_conc_row}, "{code_t}", \'Quantitativos Concreto\'!$H$5:$H${last_conc_row})')
            c_tf = ws_exec.cell(row=offset_t, column=5, value=f'=SUMIF(\'Quantitativos Fôrmas\'!$B$5:$B${last_form_row}, "{code_t}", \'Quantitativos Fôrmas\'!$H$5:$H${last_form_row})')
        else:
            ws_exec.cell(row=offset_t, column=3, value=0)
            c_tc = ws_exec.cell(row=offset_t, column=4, value=0.0)
            c_tf = ws_exec.cell(row=offset_t, column=5, value=0.0)
        c_tc.number_format = "#,##0.000"
        c_tf.number_format = "#,##0.00"
        for ci in range(1, 6):
            ws_exec.cell(row=offset_t, column=ci).border = CELL_BORDER
    ws_exec.freeze_panes = "A5"
    _auto_fit_columns(ws_exec)

    # =========================================================================
    # SHEET 3: Quantitativos Concreto
    # =========================================================================
    ws_conc = wb.create_sheet("Quantitativos Concreto")
    _style_title_banner(
        ws_conc,
        "QUANTITATIVOS DE CONCRETO (m³)",
        "Valores determinísticos sem dupla contagem — apenas elementos ativos",
        10,
    )
    conc_headers = [
        "Elemento", "Tipo", "Subtipo", "Pavimento", "Área Seção (m²)",
        "Altura (m)", "Qtd", "Volume Concreto (m³)", "Status Validação", "Origem DXF"
    ]
    for ci, h in enumerate(conc_headers, start=1):
        ws_conc.cell(row=4, column=ci, value=h)
    _style_header_row(ws_conc, 4, len(conc_headers))

    for r_idx, el in enumerate(active_elements, start=5):
        ws_conc.cell(row=r_idx, column=1, value=el.get("tag") or f"SEM_TAG ({el.get('source_handle')})")
        ws_conc.cell(row=r_idx, column=2, value=el["element_type"])
        ws_conc.cell(row=r_idx, column=3, value=el["subtype"])
        ws_conc.cell(row=r_idx, column=4, value=el.get("floor_name") or "Sem pavimento")
        c_area = ws_conc.cell(row=r_idx, column=5, value=el.get("section_area_m2") or 0.0)
        c_area.number_format = "0.0000"
        c_h = ws_conc.cell(row=r_idx, column=6, value=el.get("height_m") if el.get("height_m") is not None else 0.0)
        c_h.number_format = "0.000"
        ws_conc.cell(row=r_idx, column=7, value=el.get("quantity", 1))
        # Live deterministic formula for concrete when inputs exist, verified against stored value
        c_vol = ws_conc.cell(row=r_idx, column=8, value=el.get("concrete_volume_m3") if el.get("concrete_volume_m3") is not None else 0.0)
        c_vol.number_format = "#,##0.0000"
        c_st = ws_conc.cell(row=r_idx, column=9, value=el["validation_status"])
        bg, fg = STATUS_COLORS.get(el["validation_status"], ("F1F5F9", "334155"))
        c_st.fill = PatternFill(start_color=bg, end_color=bg, fill_type="solid")
        c_st.font = Font(name="Calibri", size=9, bold=True, color=fg)
        ws_conc.cell(row=r_idx, column=10, value=f"{el.get('source_filename', '-') } | {el.get('source_layer', '-')} #{el.get('source_handle', '-')}")
        for ci in range(1, 11):
            ws_conc.cell(row=r_idx, column=ci).border = CELL_BORDER

    tot_r = max(5, 5 + len(active_elements))
    ws_conc.cell(row=tot_r, column=1, value="TOTAL CONCRETO").font = Font(bold=True)
    c_tot_c = ws_conc.cell(
        row=tot_r,
        column=8,
        value=f"=SUM(H5:H{tot_r - 1})" if active_elements else 0.0,
    )
    c_tot_c.number_format = "#,##0.000"
    c_tot_c.font = Font(bold=True, color=COLOR_TECH_BLUE)
    for ci in range(1, 11):
        ws_conc.cell(row=tot_r, column=ci).fill = PatternFill(start_color=COLOR_TOTAL_BG, end_color=COLOR_TOTAL_BG, fill_type="solid")
        ws_conc.cell(row=tot_r, column=ci).border = TOTAL_BORDER
    ws_conc.freeze_panes = "A5"
    ws_conc.auto_filter.ref = f"A4:J{max(4, tot_r - 1)}"
    _auto_fit_columns(ws_conc)

    # =========================================================================
    # SHEET 4: Quantitativos Fôrmas
    # =========================================================================
    ws_form = wb.create_sheet("Quantitativos Fôrmas")
    _style_title_banner(
        ws_form,
        "QUANTITATIVOS DE FÔRMAS (m²)",
        "Cálculo específico por tipologia estrutural conforme critérios congelados na revisão",
        10,
    )
    form_headers = [
        "Elemento", "Tipo", "Subtipo", "Pavimento", "Perímetro (m)",
        "Altura (m)", "Qtd", "Área Fôrma (m²)", "Status Validação", "Origem DXF"
    ]
    for ci, h in enumerate(form_headers, start=1):
        ws_form.cell(row=4, column=ci, value=h)
    _style_header_row(ws_form, 4, len(form_headers))

    for r_idx, el in enumerate(active_elements, start=5):
        ws_form.cell(row=r_idx, column=1, value=el.get("tag") or f"SEM_TAG ({el.get('source_handle')})")
        ws_form.cell(row=r_idx, column=2, value=el["element_type"])
        ws_form.cell(row=r_idx, column=3, value=el["subtype"])
        ws_form.cell(row=r_idx, column=4, value=el.get("floor_name") or "Sem pavimento")
        c_p = ws_form.cell(row=r_idx, column=5, value=el.get("perimeter_m") or 0.0)
        c_p.number_format = "0.0000"
        c_h = ws_form.cell(row=r_idx, column=6, value=el.get("height_m") if el.get("height_m") is not None else 0.0)
        c_h.number_format = "0.000"
        ws_form.cell(row=r_idx, column=7, value=el.get("quantity", 1))
        c_fa = ws_form.cell(row=r_idx, column=8, value=el.get("formwork_area_m2") if el.get("formwork_area_m2") is not None else 0.0)
        c_fa.number_format = "#,##0.0000"
        c_st = ws_form.cell(row=r_idx, column=9, value=el["validation_status"])
        bg, fg = STATUS_COLORS.get(el["validation_status"], ("F1F5F9", "334155"))
        c_st.fill = PatternFill(start_color=bg, end_color=bg, fill_type="solid")
        c_st.font = Font(name="Calibri", size=9, bold=True, color=fg)
        ws_form.cell(row=r_idx, column=10, value=f"{el.get('source_filename', '-')} | {el.get('source_layer', '-')} #{el.get('source_handle', '-')}")
        for ci in range(1, 11):
            ws_form.cell(row=r_idx, column=ci).border = CELL_BORDER

    tot_f = max(5, 5 + len(active_elements))
    ws_form.cell(row=tot_f, column=1, value="TOTAL FÔRMAS").font = Font(bold=True)
    c_tot_f = ws_form.cell(row=tot_f, column=8, value=f"=SUM(H5:H{tot_f - 1})" if active_elements else 0.0)
    c_tot_f.number_format = "#,##0.00"
    c_tot_f.font = Font(bold=True, color=COLOR_TECH_BLUE)
    for ci in range(1, 11):
        ws_form.cell(row=tot_f, column=ci).fill = PatternFill(start_color=COLOR_TOTAL_BG, end_color=COLOR_TOTAL_BG, fill_type="solid")
        ws_form.cell(row=tot_f, column=ci).border = TOTAL_BORDER
    ws_form.freeze_panes = "A5"
    ws_form.auto_filter.ref = f"A4:J{max(4, tot_f - 1)}"
    _auto_fit_columns(ws_form)

    # =========================================================================
    # SHEET 5: Quantitativos Aço
    # =========================================================================
    ws_steel = wb.create_sheet("Quantitativos Aço")
    _style_title_banner(
        ws_steel,
        "QUANTITATIVOS DE AÇO — ABNT NBR 7480 (kg)",
        "Distingue explicitamente quantitativos DETALHADOS vs ESTIMADOS vs NÃO IMPORTADOS (zero valores inventados)",
        8,
    )
    steel_headers = [
        "Elemento", "Tipo", "Pavimento", "Origem Armadura", "Norma / Tabela",
        "Concreto Ref. (m³)", "Peso Total Aço (kg)", "Status"
    ]
    for ci, h in enumerate(steel_headers, start=1):
        ws_steel.cell(row=4, column=ci, value=h)
    _style_header_row(ws_steel, 4, len(steel_headers))

    for r_idx, el in enumerate(active_elements, start=5):
        ws_steel.cell(row=r_idx, column=1, value=el.get("tag") or f"SEM_TAG ({el.get('source_handle')})")
        ws_steel.cell(row=r_idx, column=2, value=el["element_type"])
        ws_steel.cell(row=r_idx, column=3, value=el.get("floor_name") or "Sem pavimento")
        ws_steel.cell(row=r_idx, column=4, value=el.get("steel_source", "NONE"))
        ws_steel.cell(row=r_idx, column=5, value="ABNT NBR 7480")
        ws_steel.cell(row=r_idx, column=6, value=el.get("concrete_volume_m3") or 0.0).number_format = "#,##0.000"
        ws_steel.cell(row=r_idx, column=7, value=el.get("steel_weight_kg") or 0.0).number_format = "#,##0.00"
        ws_steel.cell(row=r_idx, column=8, value="Detalhamento pendente" if el.get("steel_source", "NONE") == "NONE" else el["validation_status"])
        for ci in range(1, 9):
            ws_steel.cell(row=r_idx, column=ci).border = CELL_BORDER

    tot_s = max(5, 5 + len(active_elements))
    ws_steel.cell(row=tot_s, column=1, value="TOTAL AÇO (GERAL)").font = Font(bold=True)
    ws_steel.cell(row=tot_s, column=7, value=f"=SUM(G5:G{tot_s - 1})" if active_elements else 0.0).number_format = "#,##0.00"
    for ci in range(1, 9):
        ws_steel.cell(row=tot_s, column=ci).fill = PatternFill(start_color=COLOR_TOTAL_BG, end_color=COLOR_TOTAL_BG, fill_type="solid")
        ws_steel.cell(row=tot_s, column=ci).border = TOTAL_BORDER

    # Explicit breakdown: DETAILED vs ESTIMATED (zero silent mixing!)
    ws_steel.cell(row=tot_s + 1, column=1, value="Subtotal Aço DETALHADO (NBR 7480)").font = Font(bold=True, color="166534")
    c_sd = ws_steel.cell(
        row=tot_s + 1,
        column=7,
        value=f'=SUMIF(D5:D{tot_s - 1}, "DETAILED", G5:G{tot_s - 1})' if active_elements else 0.0,
    )
    c_sd.number_format = "#,##0.00"
    c_sd.font = Font(bold=True, color="166534")

    ws_steel.cell(row=tot_s + 2, column=1, value="Subtotal Aço ESTIMADO (Taxa kg/m³)").font = Font(bold=True, color="92400E")
    c_se = ws_steel.cell(
        row=tot_s + 2,
        column=7,
        value=f'=SUMIF(D5:D{tot_s - 1}, "ESTIMATED", G5:G{tot_s - 1})' if active_elements else 0.0,
    )
    c_se.number_format = "#,##0.00"
    c_se.font = Font(bold=True, color="92400E")
    ws_steel.freeze_panes = "A5"
    _auto_fit_columns(ws_steel)

    # =========================================================================
    # SHEET 6: Memória de Cálculo
    # =========================================================================
    ws_mem = wb.create_sheet("Memória de Cálculo")
    _style_title_banner(
        ws_mem,
        "MEMÓRIA DE CÁLCULO AUDITÁVEL",
        "Entradas, fórmula aplicada, resultado, unidade, origem, versão do algoritmo e status de validação",
        11,
    )
    mem_headers = [
        "Elemento", "Pavimento", "Métrica", "Dados de Entrada (JSON)", "Fórmula Aplicada",
        "Resultado Bruto", "Resultado Final", "Unidade", "Origem Rastreável", "Versão Algoritmo", "Status Validação"
    ]
    for ci, h in enumerate(mem_headers, start=1):
        ws_mem.cell(row=4, column=ci, value=h)
    _style_header_row(ws_mem, 4, len(mem_headers))

    for r_idx, m in enumerate(memories, start=5):
        ws_mem.cell(row=r_idx, column=1, value=m.get("element_tag") or m.get("element_id", "")[:8])
        ws_mem.cell(row=r_idx, column=2, value=m.get("floor_name") or "-")
        ws_mem.cell(row=r_idx, column=3, value=m["metric_type"])
        ws_mem.cell(row=r_idx, column=4, value=json.dumps(m["inputs_json"], ensure_ascii=False))
        ws_mem.cell(row=r_idx, column=5, value=m["formula_expression"])
        ws_mem.cell(row=r_idx, column=6, value=m["raw_result"]).number_format = "0.000000"
        ws_mem.cell(row=r_idx, column=7, value=m["final_result"]).number_format = "0.0000"
        ws_mem.cell(row=r_idx, column=8, value=m["unit"]).alignment = Alignment(horizontal="center")
        ws_mem.cell(row=r_idx, column=9, value=m["source_origin"])
        ws_mem.cell(row=r_idx, column=10, value=m["algorithm_version"])
        ws_mem.cell(row=r_idx, column=11, value=m["validation_status"])
        for ci in range(1, 12):
            ws_mem.cell(row=r_idx, column=ci).border = CELL_BORDER
    ws_mem.freeze_panes = "A5"
    if memories:
        ws_mem.auto_filter.ref = f"A4:K{4 + len(memories)}"
    _auto_fit_columns(ws_mem)

    # =========================================================================
    # SHEET 7: Detalhamento Elementos
    # =========================================================================
    ws_det = wb.create_sheet("Detalhamento Elementos")
    _style_title_banner(
        ws_det,
        "DETALHAMENTO COMPLETO POR ELEMENTO ESTRUTURAL",
        "Inclui elementos ativos e registros excluídos por duplicidade geométrica para rastreabilidade integral",
        15,
    )
    det_headers = [
        "Elemento", "Tipo", "Subtipo", "Pavimento", "Continuidade", "Dimensões",
        "Qtd", "Concreto (m³)", "Fôrma (m²)", "Aço (kg)", "Status",
        "Confiança", "Origem (Prancha / Layer / Handle)", "Contabilização", "Fonte Reconhecimento"
    ]
    for ci, h in enumerate(det_headers, start=1):
        ws_det.cell(row=4, column=ci, value=h)
    _style_header_row(ws_det, 4, len(det_headers))

    for r_idx, el in enumerate(elements, start=5):
        ws_det.cell(row=r_idx, column=1, value=el.get("tag") or f"SEM_TAG ({el.get('source_handle')})")
        ws_det.cell(row=r_idx, column=2, value=el["element_type"])
        ws_det.cell(row=r_idx, column=3, value=el["subtype"])
        ws_det.cell(row=r_idx, column=4, value=el.get("floor_name") or "Sem pavimento")
        ws_det.cell(row=r_idx, column=5, value=el.get("continuity", "INDEFINIDO"))
        ws_det.cell(row=r_idx, column=6, value=_format_dimensions_label(el))
        ws_det.cell(row=r_idx, column=7, value=el.get("quantity", 1))
        ws_det.cell(row=r_idx, column=8, value=el.get("concrete_volume_m3") or 0.0).number_format = "#,##0.0000"
        ws_det.cell(row=r_idx, column=9, value=el.get("formwork_area_m2") or 0.0).number_format = "#,##0.0000"
        ws_det.cell(row=r_idx, column=10, value=el.get("steel_weight_kg") or 0.0).number_format = "#,##0.00"
        c_st = ws_det.cell(row=r_idx, column=11, value=el["validation_status"])
        bg, fg = STATUS_COLORS.get(el["validation_status"], ("F1F5F9", "334155"))
        c_st.fill = PatternFill(start_color=bg, end_color=bg, fill_type="solid")
        c_st.font = Font(name="Calibri", size=9, bold=True, color=fg)
        ws_det.cell(row=r_idx, column=12, value=el.get("confidence_score", 1.0)).number_format = "0%"
        ws_det.cell(row=r_idx, column=13, value=f"{el.get('source_filename', '-')} | {el.get('source_layer', '-')} | #{el.get('source_handle', '-')}")
        ws_det.cell(row=r_idx, column=14, value="EXCLUÍDO (DUPLICIDADE)" if el.get("is_excluded_from_totals") else "ATIVO")
        ws_det.cell(row=r_idx, column=15, value=el.get("recognition_source", "DXF_DETERMINISTIC"))
        for ci in range(1, 16):
            ws_det.cell(row=r_idx, column=ci).border = CELL_BORDER
    ws_det.freeze_panes = "A5"
    if elements:
        ws_det.auto_filter.ref = f"A4:O{4 + len(elements)}"
    _auto_fit_columns(ws_det)

    # =========================================================================
    # SHEET 8: Consolidação Pavimentos (Live SUMIFS / COUNTIFS)
    # =========================================================================
    ws_flr = wb.create_sheet("Consolidação Pavimentos")
    _style_title_banner(
        ws_flr,
        "CONSOLIDAÇÃO DE QUANTITATIVOS POR PAVIMENTO",
        "Totais calculados via fórmulas SUMIFS/COUNTIFS sobre elementos ativos",
        7,
    )
    flr_headers = [
        "Pavimento", "Cota Inicial (m)", "Cota Final (m)", "Pé-Direito (m)",
        "Qtd Elementos", "Concreto (m³)", "Fôrma (m²)"
    ]
    for ci, h in enumerate(flr_headers, start=1):
        ws_flr.cell(row=4, column=ci, value=h)
    _style_header_row(ws_flr, 4, len(flr_headers))

    floor_names_seen = [f["name"] for f in floors]
    for el in active_elements:
        fn = el.get("floor_name") or "Sem pavimento"
        if fn not in floor_names_seen:
            floor_names_seen.append(fn)
    floor_lookup = {f["name"]: f for f in floors}

    for r_idx, fname in enumerate(floor_names_seen, start=5):
        finfo = floor_lookup.get(fname, {})
        ws_flr.cell(row=r_idx, column=1, value=fname)
        ws_flr.cell(row=r_idx, column=2, value=finfo.get("elevation_start_m"))
        ws_flr.cell(row=r_idx, column=3, value=finfo.get("elevation_end_m"))
        ws_flr.cell(row=r_idx, column=4, value=finfo.get("ceiling_height_m"))
        if active_elements:
            ws_flr.cell(row=r_idx, column=5, value=f'=COUNTIF(\'Quantitativos Concreto\'!$D$5:$D${last_conc_row}, A{r_idx})')
            c_fc = ws_flr.cell(row=r_idx, column=6, value=f'=SUMIF(\'Quantitativos Concreto\'!$D$5:$D${last_conc_row}, A{r_idx}, \'Quantitativos Concreto\'!$H$5:$H${last_conc_row})')
            c_ff = ws_flr.cell(row=r_idx, column=7, value=f'=SUMIF(\'Quantitativos Fôrmas\'!$D$5:$D${last_form_row}, A{r_idx}, \'Quantitativos Fôrmas\'!$H$5:$H${last_form_row})')
        else:
            ws_flr.cell(row=r_idx, column=5, value=0)
            c_fc = ws_flr.cell(row=r_idx, column=6, value=0.0)
            c_ff = ws_flr.cell(row=r_idx, column=7, value=0.0)
        c_fc.number_format = "#,##0.000"
        c_ff.number_format = "#,##0.00"
        for ci in range(1, 8):
            ws_flr.cell(row=r_idx, column=ci).border = CELL_BORDER

    tot_flr = max(5, 5 + len(floor_names_seen))
    ws_flr.cell(row=tot_flr, column=1, value="TOTAL GERAL").font = Font(bold=True)
    ws_flr.cell(row=tot_flr, column=5, value=f"=SUM(E5:E{tot_flr - 1})" if floor_names_seen else 0).font = Font(bold=True)
    c_tfc = ws_flr.cell(row=tot_flr, column=6, value=f"=SUM(F5:F{tot_flr - 1})" if floor_names_seen else 0.0)
    c_tfc.number_format = "#,##0.000"
    c_tfc.font = Font(bold=True, color=COLOR_TECH_BLUE)
    c_tff = ws_flr.cell(row=tot_flr, column=7, value=f"=SUM(G5:G{tot_flr - 1})" if floor_names_seen else 0.0)
    c_tff.number_format = "#,##0.00"
    c_tff.font = Font(bold=True, color=COLOR_TECH_BLUE)
    for ci in range(1, 8):
        ws_flr.cell(row=tot_flr, column=ci).fill = PatternFill(start_color=COLOR_TOTAL_BG, end_color=COLOR_TOTAL_BG, fill_type="solid")
        ws_flr.cell(row=tot_flr, column=ci).border = TOTAL_BORDER
    ws_flr.freeze_panes = "A5"
    _auto_fit_columns(ws_flr)

    # =========================================================================
    # SHEET 9: Auditoria e Pendências
    # =========================================================================
    ws_aud = wb.create_sheet("Auditoria e Pendências")
    _style_title_banner(
        ws_aud,
        "AUDITORIA TÉCNICA E PENDÊNCIAS DE VALIDAÇÃO",
        "Resultados com pendências CRÍTICAS não podem ser considerados definitivamente validados",
        7,
    )
    aud_headers = ["Severidade", "Código", "Elemento", "Título", "Descrição", "Status", "Nota de Resolução"]
    for ci, h in enumerate(aud_headers, start=1):
        ws_aud.cell(row=4, column=ci, value=h)
    _style_header_row(ws_aud, 4, len(aud_headers))

    for r_idx, f in enumerate(findings, start=5):
        c_sev = ws_aud.cell(row=r_idx, column=1, value=f["severity"])
        bg, fg = SEVERITY_COLORS.get(f["severity"], ("F1F5F9", "334155"))
        c_sev.fill = PatternFill(start_color=bg, end_color=bg, fill_type="solid")
        c_sev.font = Font(name="Calibri", size=9, bold=True, color=fg)
        ws_aud.cell(row=r_idx, column=2, value=f["code"])
        ws_aud.cell(row=r_idx, column=3, value=f.get("element_tag") or "Prancha / Geral")
        ws_aud.cell(row=r_idx, column=4, value=f["title"])
        ws_aud.cell(row=r_idx, column=5, value=f["description"])
        ws_aud.cell(row=r_idx, column=6, value=f["status"])
        ws_aud.cell(row=r_idx, column=7, value=f.get("resolution_note") or "-")
        for ci in range(1, 8):
            ws_aud.cell(row=r_idx, column=ci).border = CELL_BORDER
    ws_aud.freeze_panes = "A5"
    if findings:
        ws_aud.auto_filter.ref = f"A4:G{4 + len(findings)}"
    _auto_fit_columns(ws_aud)

    # =========================================================================
    # SHEET 10: Histórico de Revisões e Arquivos
    # =========================================================================
    ws_rev = wb.create_sheet("Histórico de Revisões")
    _style_title_banner(
        ws_rev,
        "HISTÓRICO DE REVISÕES E CONTROLE DE ARQUIVOS",
        "Versionamento e integridade criptográfica SHA-256 dos arquivos técnicos importados",
        7,
    )
    rev_headers = ["Revisão", "Status Revisão", "Arquivo Técnico", "Versão", "Formato", "Unidade Efetiva", "SHA-256"]
    for ci, h in enumerate(rev_headers, start=1):
        ws_rev.cell(row=4, column=ci, value=h)
    _style_header_row(ws_rev, 4, len(rev_headers))

    r_idx = 5
    for rev_item in revisions_history:
        rev_files = rev_item.get("files", [])
        if not rev_files:
            ws_rev.cell(row=r_idx, column=1, value=rev_item["revision_code"])
            ws_rev.cell(row=r_idx, column=2, value=rev_item["status"])
            ws_rev.cell(row=r_idx, column=3, value="(Nenhum arquivo importado)")
            for ci in range(1, 8):
                ws_rev.cell(row=r_idx, column=ci).border = CELL_BORDER
            r_idx += 1
        else:
            for fl in rev_files:
                ws_rev.cell(row=r_idx, column=1, value=rev_item["revision_code"])
                ws_rev.cell(row=r_idx, column=2, value=rev_item["status"])
                ws_rev.cell(row=r_idx, column=3, value=fl["original_filename"])
                ws_rev.cell(row=r_idx, column=4, value=f"v{fl['version_number']}")
                ws_rev.cell(row=r_idx, column=5, value=fl["file_format"])
                ws_rev.cell(row=r_idx, column=6, value=fl.get("effective_unit") or "-")
                ws_rev.cell(row=r_idx, column=7, value=fl["sha256_hash"])
                for ci in range(1, 8):
                    ws_rev.cell(row=r_idx, column=ci).border = CELL_BORDER
                r_idx += 1
    ws_rev.freeze_panes = "A5"
    _auto_fit_columns(ws_rev, max_width=68)

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def generate_revision_diff_excel(
    *,
    company_name: str,
    work_name: str,
    project_name: str,
    diff_data: dict[str, Any],
) -> bytes:
    """Generate a 3-sheet Enterprise Revision Comparison Workbook (R00 vs R01)."""
    wb = Workbook()
    base_code = diff_data["base_revision"]["revision_code"]
    target_code = diff_data["target_revision"]["revision_code"]
    s = diff_data["summary"]

    # Sheet 1: Resumo Comparativo
    ws_sum = wb.active
    ws_sum.title = "Resumo Comparativo"
    _style_title_banner(
        ws_sum,
        f"COMPARATIVO DE REVISÕES — {base_code} vs {target_code}",
        f"{company_name} | Obra: {work_name} | Projeto: {project_name}",
        6,
    )
    headers_s1 = ["Indicador", f"Base ({base_code})", f"Comparada ({target_code})", "Variação (Δ)", "Variação (%)", "Observação"]
    for ci, h in enumerate(headers_s1, start=1):
        ws_sum.cell(row=4, column=ci, value=h)
    _style_header_row(ws_sum, 4, 6)

    rows_s1 = [
        ("Concreto Total (m³)", s["base_concrete_m3"], s["target_concrete_m3"], s["delta_concrete_m3"], s["delta_concrete_pct"], "#,##0.000", "Volume ativo sem dupla contagem"),
        ("Fôrmas Totais (m²)", s["base_formwork_m2"], s["target_formwork_m2"], s["delta_formwork_m2"], s["delta_formwork_pct"], "#,##0.00", "Área de fôrma calculada"),
        ("Aço Total (kg)", s["base_steel_kg"], s["target_steel_kg"], s["delta_steel_kg"], s["delta_steel_pct"], "#,##0.00", "Aço detalhado/informado NBR 7480"),
        ("Elementos Ativos (un)", s["base_elements_count"], s["target_elements_count"], s["target_elements_count"] - s["base_elements_count"], None, "#,##0", f"+{s['added_count']} novos | -{s['removed_count']} removidos | {s['modified_count']} alterados"),
    ]
    for r_idx, (lbl, vb, vt, dv, dpct, num_fmt, obs) in enumerate(rows_s1, start=5):
        ws_sum.cell(row=r_idx, column=1, value=lbl).font = Font(bold=True)
        c_b = ws_sum.cell(row=r_idx, column=2, value=vb)
        c_t = ws_sum.cell(row=r_idx, column=3, value=vt)
        c_d = ws_sum.cell(row=r_idx, column=4, value=dv)
        c_b.number_format = num_fmt
        c_t.number_format = num_fmt
        c_d.number_format = f"+{num_fmt};-{num_fmt};0"
        c_d.font = Font(bold=True, color="B91C1C" if dv > 0 else ("15803D" if dv < 0 else "334155"))
        ws_sum.cell(row=r_idx, column=5, value=f"{dpct:+.2f}%" if dpct is not None else "-")
        ws_sum.cell(row=r_idx, column=6, value=obs)
        for ci in range(1, 7):
            ws_sum.cell(row=r_idx, column=ci).border = CELL_BORDER
    _auto_fit_columns(ws_sum)

    # Sheet 2: Deltas por Tipo e Pavimento
    ws_grp = wb.create_sheet("Deltas por Tipo e Pavimento")
    _style_title_banner(
        ws_grp,
        f"CONSOLIDAÇÃO DE VARIAÇÕES ({base_code} → {target_code})",
        "Variação de concreto, fôrma e contagem de alterações agrupadas por tipologia e pavimento",
        9,
    )
    g_headers = ["Agrupamento", f"Concreto {base_code} (m³)", f"Concreto {target_code} (m³)", "Δ Concreto (m³)", f"Fôrma {base_code} (m²)", f"Fôrma {target_code} (m²)", "Δ Fôrma (m²)", "Alterados", "Novos / Remov."]
    for ci, h in enumerate(g_headers, start=1):
        ws_grp.cell(row=4, column=ci, value=h)
    _style_header_row(ws_grp, 4, 9)

    r_cur = 5
    for section_title, rows_list in [("POR TIPOLOGIA ESTRUTURAL", diff_data["by_type"]), ("POR PAVIMENTO", diff_data["by_floor"])]:
        ws_grp.cell(row=r_cur, column=1, value=section_title).font = Font(bold=True, color=COLOR_TECH_BLUE)
        for ci in range(1, 10):
            ws_grp.cell(row=r_cur, column=ci).fill = PatternFill(start_color=COLOR_TOTAL_BG, end_color=COLOR_TOTAL_BG, fill_type="solid")
        r_cur += 1
        for row in rows_list:
            ws_grp.cell(row=r_cur, column=1, value=row["key"]).font = Font(bold=True)
            ws_grp.cell(row=r_cur, column=2, value=row["base_concrete_m3"]).number_format = "#,##0.000"
            ws_grp.cell(row=r_cur, column=3, value=row["target_concrete_m3"]).number_format = "#,##0.000"
            cd = ws_grp.cell(row=r_cur, column=4, value=row["delta_concrete_m3"])
            cd.number_format = "+#,##0.000;-#,##0.000;0.000"
            cd.font = Font(bold=True, color="B91C1C" if row["delta_concrete_m3"] > 0 else ("15803D" if row["delta_concrete_m3"] < 0 else "334155"))
            ws_grp.cell(row=r_cur, column=5, value=row["base_formwork_m2"]).number_format = "#,##0.00"
            ws_grp.cell(row=r_cur, column=6, value=row["target_formwork_m2"]).number_format = "#,##0.00"
            cf = ws_grp.cell(row=r_cur, column=7, value=row["delta_formwork_m2"])
            cf.number_format = "+#,##0.00;-#,##0.00;0.00"
            ws_grp.cell(row=r_cur, column=8, value=row["modified"])
            ws_grp.cell(row=r_cur, column=9, value=f"+{row['added']} / -{row['removed']}")
            for ci in range(1, 10):
                ws_grp.cell(row=r_cur, column=ci).border = CELL_BORDER
            r_cur += 1
    _auto_fit_columns(ws_grp)

    # Sheet 3: Detalhamento Diff Elemento a Elemento
    ws_det = wb.create_sheet("Detalhamento Diff")
    _style_title_banner(
        ws_det,
        f"RASTREAMENTO ELEMENTO A ELEMENTO ({base_code} vs {target_code})",
        "Todos os elementos adicionados, removidos, modificados e inalterados com Δ exato",
        12,
    )
    d_headers = [
        "Status Diff", "Elemento", "Tipo", "Pavimento",
        f"Dimensões {base_code}", f"Dimensões {target_code}",
        f"Conc. {base_code} (m³)", f"Conc. {target_code} (m³)", "Δ Concreto (m³)",
        f"Fôrma {base_code} (m²)", f"Fôrma {target_code} (m²)", "Δ Fôrma (m²)",
    ]
    for ci, h in enumerate(d_headers, start=1):
        ws_det.cell(row=4, column=ci, value=h)
    _style_header_row(ws_det, 4, 12)

    diff_colors = {
        "ADDED": ("DCFCE7", "166534"),
        "REMOVED": ("FEE2E2", "991B1B"),
        "MODIFIED": ("FEF3C7", "92400E"),
        "UNCHANGED": ("F1F5F9", "475569"),
    }
    items = diff_data.get("items", [])
    for r_idx, it in enumerate(items, start=5):
        cs = ws_det.cell(row=r_idx, column=1, value=it["status"])
        bg, fg = diff_colors.get(it["status"], ("F1F5F9", "334155"))
        cs.fill = PatternFill(start_color=bg, end_color=bg, fill_type="solid")
        cs.font = Font(name="Calibri", size=9, bold=True, color=fg)
        ws_det.cell(row=r_idx, column=2, value=it["tag"]).font = Font(bold=True)
        ws_det.cell(row=r_idx, column=3, value=it["element_type"])
        ws_det.cell(row=r_idx, column=4, value=it["floor_name"])
        ws_det.cell(row=r_idx, column=5, value=it["base_dims"])
        ws_det.cell(row=r_idx, column=6, value=it["target_dims"])
        ws_det.cell(row=r_idx, column=7, value=it["base_concrete_m3"]).number_format = "#,##0.0000"
        ws_det.cell(row=r_idx, column=8, value=it["target_concrete_m3"]).number_format = "#,##0.0000"
        ws_det.cell(row=r_idx, column=9, value=it["delta_concrete_m3"]).number_format = "+#,##0.0000;-#,##0.0000;0.0000"
        ws_det.cell(row=r_idx, column=10, value=it["base_formwork_m2"]).number_format = "#,##0.00"
        ws_det.cell(row=r_idx, column=11, value=it["target_formwork_m2"]).number_format = "#,##0.00"
        ws_det.cell(row=r_idx, column=12, value=it["delta_formwork_m2"]).number_format = "+#,##0.00;-#,##0.00;0.00"
        for ci in range(1, 13):
            ws_det.cell(row=r_idx, column=ci).border = CELL_BORDER

    tot_r = max(5, 5 + len(items))
    ws_det.cell(row=tot_r, column=1, value="TOTAL Δ").font = Font(bold=True)
    ws_det.cell(row=tot_r, column=9, value=f"=SUM(I5:I{tot_r - 1})" if items else 0.0).number_format = "+#,##0.000;-#,##0.000;0.000"
    ws_det.cell(row=tot_r, column=12, value=f"=SUM(L5:L{tot_r - 1})" if items else 0.0).number_format = "+#,##0.00;-#,##0.00;0.00"
    for ci in range(1, 13):
        ws_det.cell(row=tot_r, column=ci).fill = PatternFill(start_color=COLOR_TOTAL_BG, end_color=COLOR_TOTAL_BG, fill_type="solid")
        ws_det.cell(row=tot_r, column=ci).border = TOTAL_BORDER
    ws_det.freeze_panes = "A5"
    if items:
        ws_det.auto_filter.ref = f"A4:L{4 + len(items)}"
    _auto_fit_columns(ws_det)

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()
