"""Deterministic Technical Auditor for Pillars, Beams, Slabs and Ramps (STRtree accelerated).

Classifications: INFO | WARNING | CRITICAL | PENDING_VALIDATION.
Rule: Elements with open CRITICAL findings are forced to CRITICAL_BLOCKED and
cannot be promoted to VALIDATED until explicitly resolved.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from shapely.geometry import Polygon
from shapely.strtree import STRtree

from app.engine.beam_recognizer import RecognizedBeam
from app.engine.dxf_parser import DxfParseResult
from app.engine.foundation_recognizer import RecognizedFoundation
from app.engine.pillar_recognizer import RecognizedPillar
from app.engine.rebar_schedule_extractor import RebarExtractionResult
from app.engine.slab_recognizer import RecognizedSlabOrRamp
from app.models.project import DEFAULT_MEASUREMENT_CRITERIA


@dataclass
class AuditFindingSpec:
    code: str
    severity: str  # INFO | WARNING | CRITICAL | PENDING_VALIDATION
    title: str
    description: str
    element_temp_id: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class AuditRunResult:
    findings: list[AuditFindingSpec]
    excluded_temp_ids: set[str]
    element_statuses: dict[str, str]


def run_technical_audit(
    *,
    parse_result: DxfParseResult,
    pillars: list[RecognizedPillar],
    beams: list[RecognizedBeam] | None = None,
    slabs_ramps: list[RecognizedSlabOrRamp] | None = None,
    foundations: list[RecognizedFoundation] | None = None,
    rebar_result: RebarExtractionResult | None = None,
    criteria: dict[str, Any] | None = None,
) -> AuditRunResult:
    """Execute full deterministic engineering audit over pillars, beams, slabs, ramps, foundations and steel."""
    cfg = dict(DEFAULT_MEASUREMENT_CRITERIA)
    if criteria:
        cfg.update(criteria)

    beams = beams or []
    slabs_ramps = slabs_ramps or []
    foundations = foundations or []

    min_side = float(cfg["min_pillar_side_m"])
    max_side = float(cfg["max_pillar_side_m"])
    dim_tol = float(cfg["text_dimension_mismatch_tolerance_m"])
    overlap_thresh = float(cfg["overlap_iou_threshold"])

    findings: list[AuditFindingSpec] = []
    excluded_temp_ids: set[str] = set()
    critical_temp_ids: set[str] = set()

    # 1. File-level pre-flight checks
    if parse_result.unit_resolution.is_inferred:
        findings.append(
            AuditFindingSpec(
                code="UNITLESS_DRAWING",
                severity="PENDING_VALIDATION",
                title="Arquivo DXF sem unidade definida ($INSUNITS=0)",
                description=(
                    f"O cabeçalho DXF não especifica unidade ($INSUNITS=0). O motor aplicou "
                    f"hipótese provisória '{parse_result.unit_resolution.effective_unit}'. "
                    f"Confirme a unidade real ou reprocesse com unidade explícita."
                ),
                evidence={
                    "insunits_code": parse_result.preflight["insunits_code"],
                    "provisional_unit": parse_result.unit_resolution.effective_unit,
                },
            )
        )

    if parse_result.preflight.get("coordinate_system") == "LARGE_OFFSET_OR_UTM":
        findings.append(
            AuditFindingSpec(
                code="LARGE_COORDINATE_OFFSET",
                severity="INFO",
                title="Sistema de coordenadas com deslocamento elevado (UTM / Georreferenciado)",
                description="Coordenadas normalizadas automaticamente para renderização sem perda de precisão.",
                evidence={"bounds_m": parse_result.preflight["bounds_m"]},
            )
        )

    if parse_result.detail_regions:
        findings.append(
            AuditFindingSpec(
                code="DETAIL_VIEWPORT_EXCLUDED",
                severity="INFO",
                title=f"{len(parse_result.detail_regions)} região(ões) de corte/detalhe isolada(s) fora da planta principal",
                description=(
                    f"O segmentador espacial isolou {len(parse_result.excluded_detail_handles)} primitivas "
                    f"em {len(parse_result.detail_regions)} regiões auxiliares (cortes, detalhes ampliados ou blocos na margem) "
                    f"para evitar dupla contagem nos quantitativos da planta principal."
                ),
                evidence={
                    "detail_regions_count": len(parse_result.detail_regions),
                    "excluded_primitives_count": len(parse_result.excluded_detail_handles),
                    "regions": parse_result.detail_regions[:8],
                },
            )
        )

    if not pillars and not beams and not slabs_ramps and not foundations and not (rebar_result and rebar_result.has_detailed_steel):
        findings.append(
            AuditFindingSpec(
                code="NO_STRUCTURAL_ELEMENTS_DETECTED",
                severity="CRITICAL",
                title="Nenhum elemento estrutural reconhecido na prancha",
                description=(
                    "Não foram identificados pilares, vigas, lajes ou rampas nas camadas estruturais. "
                    "Verifique as camadas do DXF, unidade e escala."
                ),
                evidence={"layers": parse_result.layers},
            )
        )

    # 2. Pillar spatial overlap & exact duplicate detection (O(N log N))
    if len(pillars) > 1:
        polys = [p.polygon_m for p in pillars]
        tree = STRtree(polys)
        checked_pairs: set[tuple[int, int]] = set()

        for i, p1 in enumerate(pillars):
            poly1: Polygon = polys[i]
            hits = tree.query(poly1, predicate="intersects")
            for j_raw in hits:
                j = int(j_raw)
                if j <= i or (i, j) in checked_pairs:
                    continue
                checked_pairs.add((i, j))
                p2 = pillars[j]
                poly2: Polygon = polys[j]
                inter_area = float(poly1.intersection(poly2).area)
                if inter_area <= 1e-6:
                    continue
                min_area = min(float(poly1.area), float(poly2.area))
                union_area = float(poly1.union(poly2).area)
                overlap_ratio = inter_area / min_area if min_area > 0 else 0.0
                iou = inter_area / union_area if union_area > 0 else 0.0

                if iou >= 0.85 or overlap_ratio >= 0.90:
                    # Transition pair (MORRE below slab vs NASCE above slab) is NOT a geometric overlap error!
                    if {p1.continuity, p2.continuity} == {"MORRE", "NASCE"}:
                        nasce_p = p1 if p1.continuity == "NASCE" else p2
                        excluded_temp_ids.add(nasce_p.temp_id)
                        findings.append(
                            AuditFindingSpec(
                                code="TRANSITION_PILLAR_CHANGE",
                                severity="INFO",
                                title=f"Transição de pilar ({nasce_p.tag or nasce_p.source_handle}): MORRE abaixo / NASCE acima",
                                description=(
                                    "Pilar de transição identificado: o trecho MORRE sobe do pavimento inferior e o trecho NASCE "
                                    "inicia acima desta laje (contabilizado no pavimento superior para evitar dupla contagem)."
                                ),
                                element_temp_id=nasce_p.temp_id,
                                evidence={"handles": [p1.source_handle, p2.source_handle], "excluded_from_totals": True},
                            )
                        )
                        continue
                    excluded_temp_ids.add(p2.temp_id)
                    critical_temp_ids.add(p1.temp_id)
                    critical_temp_ids.add(p2.temp_id)
                    findings.append(
                        AuditFindingSpec(
                            code="DUPLICATE_GEOMETRY",
                            severity="CRITICAL",
                            title=f"Geometria duplicada sobreposta ({p2.tag or p2.source_handle})",
                            description=(
                                f"Entidade {p2.source_handle} sobrepõe {p1.source_handle} (IoU={iou:.2%}). "
                                f"A cópia duplicada foi excluída automaticamente dos totais para evitar dupla contagem."
                            ),
                            element_temp_id=p2.temp_id,
                            evidence={
                                "primary_handle": p1.source_handle,
                                "duplicate_handle": p2.source_handle,
                                "iou": round(iou, 4),
                                "excluded_from_totals": True,
                            },
                        )
                    )
                elif overlap_ratio >= overlap_thresh:
                    if {p1.continuity, p2.continuity} == {"MORRE", "NASCE"}:
                        nasce_p = p1 if p1.continuity == "NASCE" else p2
                        excluded_temp_ids.add(nasce_p.temp_id)
                        findings.append(
                            AuditFindingSpec(
                                code="TRANSITION_PILLAR_CHANGE",
                                severity="INFO",
                                title=f"Transição de seção ({nasce_p.tag or nasce_p.source_handle}): MORRE abaixo / NASCE acima",
                                description=(
                                    "Pilar muda de seção/posição na transição entre pavimentos. "
                                    "Trecho NASCE marcado como informativo neste nível para evitar dupla contagem."
                                ),
                                element_temp_id=nasce_p.temp_id,
                                evidence={"handles": [p1.source_handle, p2.source_handle], "excluded_from_totals": True},
                            )
                        )
                        continue
                    critical_temp_ids.add(p1.temp_id)
                    critical_temp_ids.add(p2.temp_id)
                    findings.append(
                        AuditFindingSpec(
                            code="OVERLAP_GEOMETRY",
                            severity="CRITICAL",
                            title=f"Sobreposição geométrica entre {p1.tag or p1.source_handle} e {p2.tag or p2.source_handle}",
                            description=(
                                f"Sobreposição de {inter_area:.4f} m² ({overlap_ratio:.1%} da menor seção). "
                                f"Verifique risco de dupla contagem de concreto e fôrmas."
                            ),
                            element_temp_id=p2.temp_id,
                            evidence={
                                "element_a_handle": p1.source_handle,
                                "element_b_handle": p2.source_handle,
                                "intersection_area_m2": round(inter_area, 6),
                                "overlap_ratio": round(overlap_ratio, 4),
                            },
                        )
                    )

    # 3. Pillar duplicate tags & individual checks
    tag_map: dict[str, list[RecognizedPillar]] = {}
    for p in pillars:
        if p.tag and p.temp_id not in excluded_temp_ids:
            tag_map.setdefault(p.tag, []).append(p)

    for tag, items in tag_map.items():
        if len(items) > 1:
            # Handle legitimate transition pair (MORRE below slab + NASCE above slab within 1.5m)
            if len(items) == 2 and {items[0].continuity, items[1].continuity} == {"MORRE", "NASCE"}:
                if items[0].polygon_m.distance(items[1].polygon_m) <= 1.5:
                    nasce_p = items[0] if items[0].continuity == "NASCE" else items[1]
                    excluded_temp_ids.add(nasce_p.temp_id)
                    findings.append(
                        AuditFindingSpec(
                            code="TRANSITION_PILLAR_CHANGE",
                            severity="INFO",
                            title=f"Pilar de transição ({tag}): MORRE / NASCE",
                            description=(
                                f"{tag} encerra seção inferior (MORRE) e inicia nova seção superior (NASCE) neste nível. "
                                f"Trecho NASCE excluído do total deste pavimento para não duplicar com o pavimento superior."
                            ),
                            element_temp_id=nasce_p.temp_id,
                            evidence={"tag": tag, "excluded_from_totals": True},
                        )
                    )
                    continue

            # Detect scaled margin detail copy (e.g. 1.5x enlarged detail box far from main plan > 12m)
            if len(items) == 2 and items[0].polygon_m.distance(items[1].polygon_m) >= 12.0:
                a0, a1 = items[0].section_area_m2, items[1].section_area_m2
                ratio = max(a0, a1) / min(a0, a1) if min(a0, a1) > 0 else 1.0
                if 1.9 <= ratio <= 2.6 or 3.6 <= ratio <= 4.4:  # ~1.5x or ~2.0x detail scale!
                    # Keep the copy closer to the main floor centroid; exclude the scaled margin copy
                    b = parse_result.preflight.get("bounds_m", {})
                    cx = 0.5 * (b.get("min_x", 0) + b.get("max_x", 0))
                    cy = 0.5 * (b.get("min_y", 0) + b.get("max_y", 0))
                    d0 = items[0].polygon_m.centroid.distance(Polygon([(cx, cy), (cx + 0.01, cy), (cx, cy + 0.01)]))
                    d1 = items[1].polygon_m.centroid.distance(Polygon([(cx, cy), (cx + 0.01, cy), (cx, cy + 0.01)]))
                    detail_copy = items[1] if d1 > d0 else items[0]
                    excluded_temp_ids.add(detail_copy.temp_id)
                    findings.append(
                        AuditFindingSpec(
                            code="SCALED_DETAIL_COPY_EXCLUDED",
                            severity="INFO",
                            title=f"Cópia de detalhe em escala diferente excluída ({tag})",
                            description=(
                                f"Detectada segunda representação de {tag} em escala ampliada/reduzida "
                                f"(razão de área {ratio:.2f}×) na margem da prancha — excluída automaticamente dos totais."
                            ),
                            element_temp_id=detail_copy.temp_id,
                            evidence={"tag": tag, "area_ratio": round(ratio, 2), "excluded_from_totals": True},
                        )
                    )
                    continue

            handles = [it.source_handle for it in items]
            for it in items:
                critical_temp_ids.add(it.temp_id)
                findings.append(
                    AuditFindingSpec(
                        code="DUPLICATE_TAG",
                        severity="CRITICAL",
                        title=f"Identificação duplicada de pilar no pavimento: {tag}",
                        description=(
                            f"A tag {tag} aparece em {len(items)} pilares distintos ({', '.join(handles)}). "
                            f"Corrija a identificação ou verifique duplicidade na prancha."
                        ),
                        element_temp_id=it.temp_id,
                        evidence={"tag": tag, "handles": handles, "count": len(items)},
                    )
                )

    for p in pillars:
        label = p.tag or f"Handle {p.source_handle}"
        if not p.tag:
            findings.append(
                AuditFindingSpec(
                    code="UNTAGGED_ELEMENT",
                    severity="PENDING_VALIDATION",
                    title=f"Pilar sem identificação textual ({p.source_handle})",
                    description=f"Pilar geométrico na camada '{p.source_layer}' sem rótulo P## associado.",
                    element_temp_id=p.temp_id,
                    evidence={"layer": p.source_layer, "handle": p.source_handle},
                )
            )
        if p.had_geometry_repair:
            findings.append(
                AuditFindingSpec(
                    code="REPAIRED_GEOMETRY",
                    severity="WARNING",
                    title=f"Geometria topologicamente reparada ({label})",
                    description="Polígono original apresentou auto-interseção e foi normalizado via buffer(0).",
                    element_temp_id=p.temp_id,
                    evidence={"handle": p.source_handle},
                )
            )
        if p.height_m is None or p.height_m <= 0:
            critical_temp_ids.add(p.temp_id)
            findings.append(
                AuditFindingSpec(
                    code="MISSING_HEIGHT",
                    severity="CRITICAL",
                    title=f"Altura/pé-direito ausente ({label})",
                    description="Informe o pé-direito para liberar o cálculo determinístico.",
                    element_temp_id=p.temp_id,
                    evidence={"handle": p.source_handle},
                )
            )

        dims_to_check = [d for d in (p.width_m, p.length_m, p.diameter_m) if d is not None]
        if any(d < min_side for d in dims_to_check) or any(d > max_side for d in dims_to_check):
            # Real high-rise elevator shear cores (POLYGONAL / L_SHAPED) have thin walls (0.12..0.80m)
            # and long overall spans (4..12m): classify as INFO instead of blocking validation!
            eff_wall_t = (2.0 * p.section_area_m2 / p.perimeter_m) if p.perimeter_m > 0 else 0.0
            is_valid_shear_core = (
                p.subtype in ("POLYGONAL", "L_SHAPED")
                and 0.12 <= eff_wall_t <= 0.85
                and max(dims_to_check) <= 12.0
                and min(dims_to_check) >= min_side
            )
            if is_valid_shear_core:
                findings.append(
                    AuditFindingSpec(
                        code="SHEAR_CORE_ELEMENT",
                        severity="INFO",
                        title=f"Núcleo rígido / pilar-parede detectado ({label})",
                        description=(
                            f"Geometria composta ({p.subtype}) com espessura média de parede {eff_wall_t*100:.1f} cm "
                            f"e área exata {p.section_area_m2:.4f} m² calculada por decomposição poligonal."
                        ),
                        element_temp_id=p.temp_id,
                        evidence={"dimensions_m": dims_to_check, "effective_wall_thickness_m": round(eff_wall_t, 3)},
                    )
                )
            else:
                critical_temp_ids.add(p.temp_id)
                findings.append(
                    AuditFindingSpec(
                        code="IMPLAUSIBLE_DIMENSION",
                        severity="CRITICAL",
                        title=f"Dimensão fora da faixa estrutural configurada ({label})",
                        description=(
                            f"Dimensões extraídas ({dims_to_check} m) estão fora dos limites [{min_side:.2f} m, {max_side:.2f} m]. "
                            f"Se for pilar-parede, ajuste 'max_pillar_side_m' em Critérios ou confirme na prancha."
                        ),
                        element_temp_id=p.temp_id,
                        evidence={"dimensions_m": dims_to_check, "min_allowed_m": min_side, "max_allowed_m": max_side},
                    )
                )

        decl = p.declared_dims_m or {}
        if p.subtype == "RECTANGULAR" and "width_m" in decl and "length_m" in decl and p.width_m and p.length_m:
            dw = abs(p.width_m - decl["width_m"])
            dl = abs(p.length_m - decl["length_m"])
            if dw > dim_tol or dl > dim_tol:
                critical_temp_ids.add(p.temp_id)
                findings.append(
                    AuditFindingSpec(
                        code="DIMENSION_TEXT_MISMATCH",
                        severity="CRITICAL",
                        title=f"Incompatibilidade entre cota textual e geometria ({label})",
                        description=(
                            f"Texto declara {decl['width_m']*100:.1f}×{decl['length_m']*100:.1f} cm, "
                            f"mas a geometria mede {p.width_m*100:.1f}×{p.length_m*100:.1f} cm."
                        ),
                        element_temp_id=p.temp_id,
                        evidence={"declared_m": decl, "measured_m": {"width_m": p.width_m, "length_m": p.length_m}},
                    )
                )
        elif p.subtype == "CIRCULAR" and "diameter_m" in decl and p.diameter_m:
            if abs(p.diameter_m - decl["diameter_m"]) > dim_tol:
                critical_temp_ids.add(p.temp_id)
                findings.append(
                    AuditFindingSpec(
                        code="DIMENSION_TEXT_MISMATCH",
                        severity="CRITICAL",
                        title=f"Incompatibilidade de diâmetro textual vs desenho ({label})",
                        description=f"Texto declara Ø{decl['diameter_m']*100:.1f} cm, círculo mede Ø{p.diameter_m*100:.1f} cm.",
                        element_temp_id=p.temp_id,
                        evidence={"declared_diameter_m": decl["diameter_m"], "measured_diameter_m": p.diameter_m},
                    )
                )

    # 4. Beam checks
    for b in beams:
        label = b.tag or f"Viga {b.source_handle}"
        if not b.tag:
            findings.append(
                AuditFindingSpec(
                    code="UNTAGGED_ELEMENT",
                    severity="PENDING_VALIDATION",
                    title=f"Viga sem identificação V## ({b.source_handle})",
                    description=f"Trecho de viga ({b.width_m*100:.0f} cm × C={b.length_m:.2f} m) sem rótulo V## associado.",
                    element_temp_id=b.temp_id,
                    evidence={"width_m": b.width_m, "length_m": b.length_m},
                )
            )
        if b.height_m is None or b.height_m <= 0:
            critical_temp_ids.add(b.temp_id)
            if b.is_variable_height:
                findings.append(
                    AuditFindingSpec(
                        code="VARIABLE_BEAM_HEIGHT",
                        severity="CRITICAL",
                        title=f"Viga de altura variável ({label}) — informar altura média",
                        description=(
                            f"A seção textual indica altura variável (ex.: {int(round(b.width_m*100))}/VAR) "
                            f"ao longo de C={b.length_m:.2f} m. O motor não estima alturas variáveis: informe a altura média "
                            f"via edição controlada para liberar o cálculo determinístico."
                        ),
                        element_temp_id=b.temp_id,
                        evidence={"width_m": b.width_m, "length_m": b.length_m, "is_variable_height": True},
                    )
                )
            else:
                findings.append(
                    AuditFindingSpec(
                        code="MISSING_BEAM_HEIGHT",
                        severity="CRITICAL",
                        title=f"Altura de seção ausente na viga ({label})",
                        description=(
                            f"Largura medida {b.width_m*100:.1f} cm e comprimento {b.length_m:.2f} m, "
                            f"porém sem texto de seção (ex.: 19/50) associado. Informe a altura via edição controlada."
                        ),
                        element_temp_id=b.temp_id,
                        evidence={"width_m": b.width_m, "length_m": b.length_m},
                    )
                )
        if b.declared_bw_m and abs(b.width_m - b.declared_bw_m) > 0.04:
            findings.append(
                AuditFindingSpec(
                    code="BEAM_WIDTH_TEXT_MISMATCH",
                    severity="WARNING",
                    title=f"Divergência de largura na viga {label}",
                    description=(
                        f"Seção textual declara largura {b.declared_bw_m*100:.1f} cm, "
                        f"enquanto faces paralelas no DXF medem {b.width_m*100:.1f} cm."
                    ),
                    element_temp_id=b.temp_id,
                    evidence={"declared_bw_m": b.declared_bw_m, "measured_bw_m": b.width_m},
                )
            )

    # 5. Slab & Ramp checks
    for s in slabs_ramps:
        kind_pt = "Laje Rampa" if s.element_type == "RAMP" else "Laje"
        label = s.tag or f"{kind_pt} {s.source_handle}"
        if not s.tag:
            findings.append(
                AuditFindingSpec(
                    code="UNTAGGED_ELEMENT",
                    severity="PENDING_VALIDATION",
                    title=f"{kind_pt} sem identificação ({s.source_handle})",
                    description=f"{kind_pt} com área {s.projected_area_m2:.2f} m² sem rótulo L##/LR associado.",
                    element_temp_id=s.temp_id,
                    evidence={"area_m2": s.projected_area_m2},
                )
            )
        if s.thickness_m is None or s.thickness_m <= 0:
            critical_temp_ids.add(s.temp_id)
            findings.append(
                AuditFindingSpec(
                    code="MISSING_SLAB_THICKNESS",
                    severity="CRITICAL",
                    title=f"Espessura (h) ausente em {label}",
                    description=(
                        f"{kind_pt} com área {s.projected_area_m2:.2f} m² sem espessura h= identificada. "
                        f"O motor matemático não inventa espessuras: informe h via edição controlada."
                    ),
                    element_temp_id=s.temp_id,
                    evidence={"area_m2": s.projected_area_m2},
                )
            )
        if s.element_type == "RAMP" and s.slope_pct is None:
            findings.append(
                AuditFindingSpec(
                    code="MISSING_RAMP_SLOPE",
                    severity="PENDING_VALIDATION",
                    title=f"Declividade (i%) não localizada na rampa {label}",
                    description=(
                        "Não foi encontrada anotação de declividade (ex.: i=20%) próxima à rampa. "
                        "Cálculo provisório utilizou área em projeção horizontal (0%). Informe a inclinação real."
                    ),
                    element_temp_id=s.temp_id,
                    evidence={"projected_area_m2": s.projected_area_m2},
                )
            )
        if s.element_type == "SLAB" and s.subtype in ("NERVURADA", "TRELICADA", "PRE_MOLDADA"):
            factor_key = "slab_ribbed_concrete_factor" if s.subtype == "NERVURADA" else "slab_trelicada_concrete_factor"
            findings.append(
                AuditFindingSpec(
                    code="RIBBED_SLAB_FACTOR_APPLIED",
                    severity="PENDING_VALIDATION",
                    title=f"Fator de enchimento aplicado em laje {s.subtype} ({label})",
                    description=(
                        f"Aplicado fator de concreto {cfg.get(factor_key, 0.65):.2f} conforme critérios da revisão "
                        f"para laje não maciça ({s.subtype}). Confirme o molde/enchimento na prancha."
                    ),
                    element_temp_id=s.temp_id,
                    evidence={"subtype": s.subtype, "factor": cfg.get(factor_key, 0.65)},
                )
            )

    # 6. Foundation checks
    for fn in foundations:
        label = fn.tag or f"Fundação {fn.source_handle}"
        if not fn.tag:
            findings.append(
                AuditFindingSpec(
                    code="UNTAGGED_ELEMENT",
                    severity="PENDING_VALIDATION",
                    title=f"Fundação ({fn.subtype}) sem identificação ({fn.source_handle})",
                    description=f"Elemento de fundação na camada '{fn.source_layer}' sem rótulo BL##/SAP##/EST## associado.",
                    element_temp_id=fn.temp_id,
                    evidence={"subtype": fn.subtype, "layer": fn.source_layer},
                )
            )
        if fn.height_m is None or fn.height_m <= 0:
            critical_temp_ids.add(fn.temp_id)
            findings.append(
                AuditFindingSpec(
                    code="MISSING_FOUNDATION_HEIGHT",
                    severity="CRITICAL",
                    title=f"Altura/profundidade ausente na fundação ({label})",
                    description=(
                        f"Fundação {fn.subtype} reconhecida em planta, porém sem cota H=/L= associada. "
                        f"O motor matemático não inventa alturas: informe via edição controlada."
                    ),
                    element_temp_id=fn.temp_id,
                    evidence={"subtype": fn.subtype, "width_m": fn.width_m, "length_m": fn.length_m, "diameter_m": fn.diameter_m},
                )
            )

    # 7. Detailed Rebar Schedule cross-checks (NBR 7480)
    if rebar_result and rebar_result.schedule_rows:
        for row in rebar_result.schedule_rows:
            if row.mass_discrepancy_pct is not None and row.mass_discrepancy_pct > 5.0:
                findings.append(
                    AuditFindingSpec(
                        code="STEEL_TABLE_MASS_MISMATCH",
                        severity="WARNING",
                        title=f"Divergência de massa no Quadro de Aço ({row.steel_grade} Ø{row.diameter_mm}mm)",
                        description=(
                            f"Peso impresso na tabela ({row.printed_weight_kg} kg) difere {row.mass_discrepancy_pct:.1f}% "
                            f"do cálculo NBR 7480 ({row.total_length_m} m → {row.computed_weight_kg} kg)."
                        ),
                        evidence={
                            "steel_grade": row.steel_grade,
                            "diameter_mm": row.diameter_mm,
                            "total_length_m": row.total_length_m,
                            "computed_weight_kg": row.computed_weight_kg,
                            "printed_weight_kg": row.printed_weight_kg,
                            "discrepancy_pct": row.mass_discrepancy_pct,
                        },
                    )
                )

    element_statuses: dict[str, str] = {}
    for p in pillars:
        element_statuses[p.temp_id] = "CRITICAL_BLOCKED" if p.temp_id in critical_temp_ids else "PENDING_VALIDATION"
    for b in beams:
        element_statuses[b.temp_id] = "CRITICAL_BLOCKED" if b.temp_id in critical_temp_ids else "PENDING_VALIDATION"
    for s in slabs_ramps:
        element_statuses[s.temp_id] = "CRITICAL_BLOCKED" if s.temp_id in critical_temp_ids else "PENDING_VALIDATION"
    for fn in foundations:
        element_statuses[fn.temp_id] = "CRITICAL_BLOCKED" if fn.temp_id in critical_temp_ids else "PENDING_VALIDATION"

    return AuditRunResult(
        findings=findings,
        excluded_temp_ids=excluded_temp_ids,
        element_statuses=element_statuses,
    )
