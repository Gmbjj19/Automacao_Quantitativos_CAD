"""Multi-Floor 3D Vertical Continuity Engine & Automatic Delta-Z Audit (Sprint E4).

Analyzes all structural floors/drawings inside a revision from bottom to top:
1. Orders floors by elevation (`elevation_start_m`) or inferred Brazilian floor hierarchy
   (`2SSO < 1SSO < TERR < 1AND < 2AND < ... < TIPO < COB < BARR`), deriving real Z
   elevations from either configured Floor metadata or extracted CAD slab spot levels.
2. Computes exact inter-floor ceiling height ΔZ = Z_{k+1} - Z_k and flags divergences
   against configured floor/pillar heights (`DELTA_Z_MISMATCH`), supporting 1-click sync.
3. Tracks vertical pillar shafts ("Prumadas") across consecutive floors by normalized tag
   and/or (X, Y) centroid alignment (with horizontal eccentricity shift check).
4. Cross-audits structural continuity (`NASCE / SEGUE / MORRE`) and section transitions:
   - `VERTICAL_CONTINUES_AFTER_MORRE` (CRITICAL): pillar marked MORRE continues above.
   - `VERTICAL_DISCONTINUITY_MISSING_MORRE` (WARNING): pillar vanishes without MORRE.
   - `VERTICAL_UNEXPECTED_START` (WARNING): pillar marked SEGUE without lower support.
   - `PILLAR_ECCENTRICITY_SHIFT` (WARNING): same tag shifted horizontally > 0.35 m.
   - `VERTICAL_SECTION_EXPANSION` (WARNING): pillar cross-section grew > 15% going up.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
import statistics
from typing import Any


_FLOOR_RANK_PATTERNS: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"FUND|BALDR|INFRA|ESTAC|SAPAT|BLOC", re.IGNORECASE), -100),
    (re.compile(r"(\d+)\s*(?:SSO|SS|SUBSOLO|SUB)", re.IGNORECASE), -50),  # 3SSO < 2SSO < 1SSO handled specially
    (re.compile(r"TERR|TÉRREO|GARAG|PILOT", re.IGNORECASE), 0),
    (re.compile(r"SOBRELOJ|MEZAN", re.IGNORECASE), 5),
    (re.compile(r"(\d+)\s*(?:AND|PAV|TIPO|º|°)", re.IGNORECASE), 10),
    (re.compile(r"TIPO", re.IGNORECASE), 25),
    (re.compile(r"DUPLEX|ATICO|ÁTICO", re.IGNORECASE), 80),
    (re.compile(r"COB|COBERT", re.IGNORECASE), 90),
    (re.compile(r"BARR|RESER|CAIXA|CASA\s*DE\s*MAQ|TELH", re.IGNORECASE), 100),
]


def _infer_floor_rank_from_name(name: str, fallback_seq: int = 0) -> float:
    """Infer deterministic bottom-to-top vertical order from Brazilian structural naming."""
    s = (name or "").upper()
    m_sub = re.search(r"(\d+)\s*(?:SSO|SS|SUBSOLO|SUB)", s)
    if m_sub:
        # 3SSO (-30) < 2SSO (-20) < 1SSO (-10)
        return -10.0 * int(m_sub.group(1))
    m_and = re.search(r"(\d+)\s*(?:AND|PAV|º|°)", s)
    if m_and:
        return 10.0 + float(int(m_and.group(1)))
    for pat, base_rank in _FLOOR_RANK_PATTERNS:
        if pat.search(s):
            return float(base_rank)
    return 50.0 + float(fallback_seq)


def _normalize_tag(tag: str | None) -> str | None:
    if not tag:
        return None
    s = tag.strip().upper().replace(" ", "").replace("-", "")
    m = re.match(r"^([A-Z]+)(0*)(\d+)([A-Z]?)$", s)
    if m:
        return f"{m.group(1)}{int(m.group(3)):02d}{m.group(4)}"
    return s


def _extract_centroid(el: dict[str, Any]) -> tuple[float, float] | None:
    geom = el.get("geometry") or el.get("geometry_json") or {}
    c = geom.get("centroid")
    if isinstance(c, (list, tuple)) and len(c) >= 2:
        try:
            return (float(c[0]), float(c[1]))
        except (TypeError, ValueError):
            return None
    return None


def _extract_section_area(el: dict[str, Any]) -> float | None:
    sa = el.get("section_area_m2")
    if sa is not None and sa > 0:
        return float(sa)
    w = el.get("width_m")
    l = el.get("length_m")
    d = el.get("diameter_m")
    if d is not None and d > 0:
        return math.pi * (float(d) ** 2) / 4.0
    if w is not None and l is not None and w > 0 and l > 0:
        return float(w) * float(l)
    return None


def _format_pillar_dim(el: dict[str, Any]) -> str:
    if el.get("diameter_m"):
        return f"Ø{round(float(el['diameter_m']) * 100, 1)}cm"
    w = el.get("width_m")
    l = el.get("length_m")
    if w and l:
        return f"{round(float(w) * 100, 1)}×{round(float(l) * 100, 1)}cm"
    return "-"


@dataclass
class VerticalAuditFinding:
    code: str
    severity: str  # CRITICAL | WARNING | INFO
    title: str
    description: str
    shaft_tag: str | None = None
    floor_from: str | None = None
    floor_to: str | None = None
    element_ids: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)


def analyze_vertical_continuity(
    floors: list[dict[str, Any]],
    elements: list[dict[str, Any]],
    *,
    eccentricity_tol_m: float = 0.35,
    spatial_match_tol_m: float = 0.45,
    delta_z_tol_m: float = 0.05,
) -> dict[str, Any]:
    """Run full multi-floor 3D vertical continuity and ΔZ analysis on revision data.

    Parameters
    ----------
    floors : list of floor dicts
        Keys: id, name, sequence_order, elevation_start_m, elevation_end_m, ceiling_height_m
    elements : list of structural element dicts (active elements preferred)
        Keys: id, floor_id, floor_name, source_file_id, source_filename, element_type,
        subtype, tag, continuity, width_m, length_m, height_m, diameter_m,
        section_area_m2, level_start_m, level_end_m, concrete_volume_m3,
        formwork_area_m2, is_excluded_from_totals, geometry / geometry_json
    """
    active_elements = [e for e in elements if not e.get("is_excluded_from_totals")]
    floor_by_id = {f["id"]: f for f in floors if f.get("id")}

    # 1. Bucket elements into logical levels (by floor_id when present, else by source_filename)
    buckets: dict[str, dict[str, Any]] = {}
    for fl in floors:
        key = f"floor:{fl['id']}"
        buckets[key] = {
            "level_key": key,
            "floor_id": fl["id"],
            "name": fl["name"],
            "sequence_order": fl.get("sequence_order", 0),
            "configured_elevation_m": fl.get("elevation_start_m"),
            "configured_height_m": fl.get("ceiling_height_m"),
            "elements": [],
            "pillars": [],
            "extracted_levels": [],
        }

    for el in active_elements:
        fid = el.get("floor_id")
        if fid and f"floor:{fid}" in buckets:
            key = f"floor:{fid}"
        else:
            fname = el.get("floor_name") or el.get("source_filename") or "Sem pavimento"
            key = f"virtual:{fname}"
            if key not in buckets:
                fl_meta = floor_by_id.get(fid) if fid else None
                buckets[key] = {
                    "level_key": key,
                    "floor_id": fid,
                    "name": fname,
                    "sequence_order": fl_meta.get("sequence_order", 0) if fl_meta else 0,
                    "configured_elevation_m": fl_meta.get("elevation_start_m") if fl_meta else None,
                    "configured_height_m": fl_meta.get("ceiling_height_m") if fl_meta else None,
                    "elements": [],
                    "pillars": [],
                    "extracted_levels": [],
                }
        b = buckets[key]
        b["elements"].append(el)
        if el.get("element_type") == "PILLAR":
            b["pillars"].append(el)
        if el.get("level_start_m") is not None:
            try:
                b["extracted_levels"].append(float(el["level_start_m"]))
            except (TypeError, ValueError):
                pass

    # Keep only levels that actually have elements or configured elevations
    populated = [b for b in buckets.values() if b["elements"] or b["configured_elevation_m"] is not None]

    # Resolve effective elevation Z for each level
    for b in populated:
        if b["configured_elevation_m"] is not None:
            b["effective_elevation_m"] = round(float(b["configured_elevation_m"]), 4)
            b["elevation_source"] = "FLOOR_CONFIG"
        elif b["extracted_levels"]:
            b["effective_elevation_m"] = round(float(statistics.median(b["extracted_levels"])), 4)
            b["elevation_source"] = "CAD_EXTRACTED"
        else:
            b["effective_elevation_m"] = None
            b["elevation_source"] = "NONE"

        pillar_heights = [float(p["height_m"]) for p in b["pillars"] if p.get("height_m") is not None]
        b["median_pillar_height_m"] = round(float(statistics.median(pillar_heights)), 4) if pillar_heights else None
        b["concrete_m3"] = round(sum(float(e.get("concrete_volume_m3") or 0.0) for e in b["elements"]), 4)
        b["formwork_m2"] = round(sum(float(e.get("formwork_area_m2") or 0.0) for e in b["elements"]), 4)

    # Sort bottom-to-top: if all levels have effective_elevation_m, sort strictly by Z;
    # otherwise blend configured sequence_order and Brazilian name hierarchy.
    has_all_z = len(populated) > 0 and all(b["effective_elevation_m"] is not None for b in populated)
    if has_all_z:
        populated.sort(key=lambda b: (b["effective_elevation_m"], b["name"]))
    else:
        populated.sort(
            key=lambda b: (
                0 if b["effective_elevation_m"] is not None else 1,
                b["effective_elevation_m"] if b["effective_elevation_m"] is not None else _infer_floor_rank_from_name(b["name"], b["sequence_order"]),
                b["sequence_order"],
                b["name"],
            )
        )

    findings: list[VerticalAuditFinding] = []
    floors_ordered: list[dict[str, Any]] = []

    # 2. Compute automatic ΔZ between consecutive floors & flag height mismatches
    for idx, lvl in enumerate(populated):
        z_cur = lvl["effective_elevation_m"]
        z_next = populated[idx + 1]["effective_elevation_m"] if idx + 1 < len(populated) else None
        delta_z: float | None = None
        if z_cur is not None and z_next is not None:
            raw_dz = round(z_next - z_cur, 4)
            if 1.50 <= raw_dz <= 15.0:
                delta_z = raw_dz

        lvl["computed_delta_z_m"] = delta_z
        ref_h = lvl["configured_height_m"] if lvl["configured_height_m"] is not None else lvl["median_pillar_height_m"]
        height_mismatch = False
        if delta_z is not None and ref_h is not None and abs(delta_z - ref_h) > delta_z_tol_m:
            height_mismatch = True
            next_name = populated[idx + 1]["name"]
            findings.append(
                VerticalAuditFinding(
                    code="DELTA_Z_MISMATCH",
                    severity="WARNING",
                    title=f"Divergência de pé-direito ΔZ em {lvl['name']}",
                    description=(
                        f"A diferença de cotas entre '{lvl['name']}' (Z={z_cur:.2f}m) e '{next_name}' "
                        f"(Z={z_next:.2f}m) resulta em ΔZ={delta_z:.2f}m, porém os pilares/pavimento "
                        f"utilizam H={ref_h:.2f}m (diferença de {abs(delta_z - ref_h):.2f}m)."
                    ),
                    floor_from=lvl["name"],
                    floor_to=next_name,
                    element_ids=[p["id"] for p in lvl["pillars"] if p.get("id")],
                    evidence={
                        "floor_id": lvl["floor_id"],
                        "z_start_m": z_cur,
                        "z_end_m": z_next,
                        "computed_delta_z_m": delta_z,
                        "current_height_m": ref_h,
                    },
                )
            )

        floors_ordered.append(
            {
                "level_index": idx,
                "level_key": lvl["level_key"],
                "floor_id": lvl["floor_id"],
                "name": lvl["name"],
                "effective_elevation_m": z_cur,
                "elevation_source": lvl["elevation_source"],
                "configured_height_m": lvl["configured_height_m"],
                "median_pillar_height_m": lvl["median_pillar_height_m"],
                "computed_delta_z_m": delta_z,
                "height_mismatch": height_mismatch,
                "elements_count": len(lvl["elements"]),
                "pillars_count": len(lvl["pillars"]),
                "concrete_m3": lvl["concrete_m3"],
                "formwork_m2": lvl["formwork_m2"],
            }
        )

    # 3. Track Vertical Pillar Shafts ("Prumadas") bottom-to-top across consecutive levels
    shafts: list[dict[str, Any]] = []
    # Map (level_index, pillar_id) -> shaft_idx
    active_shaft_by_tag: dict[str, int] = {}

    for lvl_idx, lvl in enumerate(populated):
        matched_shaft_ids_this_level: set[int] = set()
        for pil in lvl["pillars"]:
            ntag = _normalize_tag(pil.get("tag"))
            cent = _extract_centroid(pil)
            s_area = _extract_section_area(pil)
            cont = (pil.get("continuity") or "INDEFINIDO").upper()

            chosen_shaft: int | None = None
            match_mode = "NEW"
            xy_shift_m: float | None = None

            # (a) Primary match: exact normalized tag
            if ntag and ntag in active_shaft_by_tag:
                cand_sid = active_shaft_by_tag[ntag]
                if cand_sid not in matched_shaft_ids_this_level:
                    chosen_shaft = cand_sid
                    match_mode = "TAG"
                    prev_entry = shafts[cand_sid]["levels"][-1]
                    if cent and prev_entry.get("centroid"):
                        xy_shift_m = round(
                            math.hypot(cent[0] - prev_entry["centroid"][0], cent[1] - prev_entry["centroid"][1]),
                            4,
                        )

            # (b) Secondary match: (X, Y) spatial proximity against unmatched shafts from previous level
            if chosen_shaft is None and cent is not None:
                best_dist = spatial_match_tol_m + 1e-6
                best_sid: int | None = None
                for sid, sh in enumerate(shafts):
                    if sid in matched_shaft_ids_this_level:
                        continue
                    prev_entry = sh["levels"][-1]
                    # Only match vertically close shafts (immediate previous level or 1 skipped)
                    if lvl_idx - prev_entry["level_index"] > 1:
                        continue
                    pc = prev_entry.get("centroid")
                    if not pc:
                        continue
                    d = math.hypot(cent[0] - pc[0], cent[1] - pc[1])
                    if d < best_dist:
                        best_dist = d
                        best_sid = sid
                if best_sid is not None:
                    chosen_shaft = best_sid
                    match_mode = "SPATIAL_XY"
                    xy_shift_m = round(best_dist, 4)

            entry = {
                "level_index": lvl_idx,
                "floor_id": lvl["floor_id"],
                "floor_name": lvl["name"],
                "elevation_m": lvl["effective_elevation_m"],
                "element_id": pil.get("id"),
                "tag": pil.get("tag"),
                "normalized_tag": ntag,
                "subtype": pil.get("subtype"),
                "continuity": cont,
                "dims_label": _format_pillar_dim(pil),
                "width_m": pil.get("width_m"),
                "length_m": pil.get("length_m"),
                "diameter_m": pil.get("diameter_m"),
                "height_m": pil.get("height_m"),
                "section_area_m2": round(s_area, 4) if s_area is not None else None,
                "centroid": list(cent) if cent else None,
                "xy_shift_m": xy_shift_m,
                "match_mode": match_mode,
                "concrete_m3": pil.get("concrete_volume_m3"),
            }

            if chosen_shaft is None:
                sid = len(shafts)
                shafts.append(
                    {
                        "shaft_id": f"PRUM_{sid + 1:03d}",
                        "canonical_tag": pil.get("tag") or ntag or f"PRUM_{sid + 1:03d}",
                        "normalized_tag": ntag,
                        "anchor_centroid": list(cent) if cent else None,
                        "levels": [entry],
                        "issues": [],
                    }
                )
                chosen_shaft = sid
            else:
                shafts[chosen_shaft]["levels"].append(entry)
                if not shafts[chosen_shaft]["normalized_tag"] and ntag:
                    shafts[chosen_shaft]["normalized_tag"] = ntag
                    shafts[chosen_shaft]["canonical_tag"] = pil.get("tag") or ntag

            matched_shaft_ids_this_level.add(chosen_shaft)
            if ntag:
                active_shaft_by_tag[ntag] = chosen_shaft

    # 4. Cross-audit every tracked pillar shaft across floors (only meaningful if >= 2 floors)
    total_levels = len(populated)
    if total_levels >= 2:
        for sh in shafts:
            lvls = sh["levels"]
            tag_label = sh["canonical_tag"]

            # Check unexpected start: starts on level > 0 with continuity == SEGUE
            first = lvls[0]
            if first["level_index"] > 0 and first["continuity"] == "SEGUE":
                below_name = populated[first["level_index"] - 1]["name"]
                f_obj = VerticalAuditFinding(
                    code="VERTICAL_UNEXPECTED_START",
                    severity="WARNING",
                    title=f"{tag_label} marcado como SEGUE em {first['floor_name']} sem apoio inferior",
                    description=(
                        f"O pilar {tag_label} aparece em '{first['floor_name']}' com continuidade SEGUE, "
                        f"mas não foi encontrado no pavimento inferior '{below_name}'. "
                        f"Verifique se o pilar nasce em viga de transição (NASCE) ou se foi omitido abaixo."
                    ),
                    shaft_tag=tag_label,
                    floor_from=below_name,
                    floor_to=first["floor_name"],
                    element_ids=[first["element_id"]] if first.get("element_id") else [],
                    evidence={"first_level": first["floor_name"], "below_level": below_name},
                )
                findings.append(f_obj)
                sh["issues"].append(f_obj.code)

            # Check consecutive transitions along the shaft
            for k in range(len(lvls) - 1):
                cur = lvls[k]
                nxt = lvls[k + 1]

                # Gap of skipped floors (exists at level i and i+2, missing in i+1!)
                if nxt["level_index"] - cur["level_index"] > 1:
                    skipped = [populated[m]["name"] for m in range(cur["level_index"] + 1, nxt["level_index"])]
                    f_obj = VerticalAuditFinding(
                        code="VERTICAL_GAP_INTERMEDIATE_FLOOR",
                        severity="CRITICAL",
                        title=f"{tag_label} ausente em pavimento intermediário ({', '.join(skipped)})",
                        description=(
                            f"O pilar {tag_label} existe em '{cur['floor_name']}' e reaparece em '{nxt['floor_name']}', "
                            f"mas está ausente no(s) pavimento(s) intermediário(s): {', '.join(skipped)}."
                        ),
                        shaft_tag=tag_label,
                        floor_from=cur["floor_name"],
                        floor_to=nxt["floor_name"],
                        element_ids=[x for x in (cur.get("element_id"), nxt.get("element_id")) if x],
                        evidence={"skipped_floors": skipped},
                    )
                    findings.append(f_obj)
                    sh["issues"].append(f_obj.code)

                # Continues after MORRE -> CRITICAL!
                if cur["continuity"] == "MORRE":
                    f_obj = VerticalAuditFinding(
                        code="VERTICAL_CONTINUES_AFTER_MORRE",
                        severity="CRITICAL",
                        title=f"{tag_label} continua após indicação MORRE em {cur['floor_name']}",
                        description=(
                            f"O pilar {tag_label} está classificado como MORRE em '{cur['floor_name']}', "
                            f"porém continua presente em '{nxt['floor_name']}' ({nxt['dims_label']}). "
                            f"Inconsistência crítica de prumada."
                        ),
                        shaft_tag=tag_label,
                        floor_from=cur["floor_name"],
                        floor_to=nxt["floor_name"],
                        element_ids=[x for x in (cur.get("element_id"), nxt.get("element_id")) if x],
                        evidence={"lower_continuity": cur["continuity"], "upper_continuity": nxt["continuity"]},
                    )
                    findings.append(f_obj)
                    sh["issues"].append(f_obj.code)

                # Horizontal eccentricity shift > tolerance
                if nxt.get("xy_shift_m") is not None and nxt["xy_shift_m"] > eccentricity_tol_m:
                    f_obj = VerticalAuditFinding(
                        code="PILLAR_ECCENTRICITY_SHIFT",
                        severity="WARNING",
                        title=f"Deslocamento horizontal de {nxt['xy_shift_m']:.2f}m em {tag_label}",
                        description=(
                            f"O centróide de {tag_label} deslocou {nxt['xy_shift_m']:.2f}m entre "
                            f"'{cur['floor_name']}' e '{nxt['floor_name']}' (acima do limite de {eccentricity_tol_m:.2f}m). "
                            f"Conferir se há transição ou desalinhamento de origem CAD entre pranchas."
                        ),
                        shaft_tag=tag_label,
                        floor_from=cur["floor_name"],
                        floor_to=nxt["floor_name"],
                        element_ids=[x for x in (cur.get("element_id"), nxt.get("element_id")) if x],
                        evidence={"xy_shift_m": nxt["xy_shift_m"]},
                    )
                    findings.append(f_obj)
                    sh["issues"].append(f_obj.code)

                # Section area expansion going up (> +15%)
                a_cur = cur.get("section_area_m2")
                a_nxt = nxt.get("section_area_m2")
                if a_cur and a_nxt and a_cur > 0:
                    ratio = a_nxt / a_cur
                    if ratio > 1.15:
                        f_obj = VerticalAuditFinding(
                            code="VERTICAL_SECTION_EXPANSION",
                            severity="WARNING",
                            title=f"Aumento de seção subindo em {tag_label} ({cur['dims_label']} → {nxt['dims_label']})",
                            description=(
                                f"A área transversal de {tag_label} aumentou {(ratio - 1.0) * 100:.1f}% "
                                f"ao subir de '{cur['floor_name']}' ({cur['dims_label']}) para '{nxt['floor_name']}' "
                                f"({nxt['dims_label']}). Conferir compatibilização estrutural."
                            ),
                            shaft_tag=tag_label,
                            floor_from=cur["floor_name"],
                            floor_to=nxt["floor_name"],
                            element_ids=[x for x in (cur.get("element_id"), nxt.get("element_id")) if x],
                            evidence={"lower_area_m2": a_cur, "upper_area_m2": a_nxt, "ratio": round(ratio, 3)},
                        )
                        findings.append(f_obj)
                        sh["issues"].append(f_obj.code)

            # Check abrupt termination before top floor without MORRE
            last = lvls[-1]
            if last["level_index"] < total_levels - 1 and last["continuity"] in ("SEGUE", "NASCE"):
                above_name = populated[last["level_index"] + 1]["name"]
                f_obj = VerticalAuditFinding(
                    code="VERTICAL_DISCONTINUITY_MISSING_MORRE",
                    severity="WARNING",
                    title=f"{tag_label} desaparece após {last['floor_name']} sem indicação MORRE",
                    description=(
                        f"O pilar {tag_label} está marcado como {last['continuity']} em '{last['floor_name']}', "
                        f"mas não aparece no pavimento superior '{above_name}'. "
                        f"Verifique se o pilar morre neste nível ou se não foi reconhecido acima."
                    ),
                    shaft_tag=tag_label,
                    floor_from=last["floor_name"],
                    floor_to=above_name,
                    element_ids=[last["element_id"]] if last.get("element_id") else [],
                    evidence={"last_level": last["floor_name"], "missing_in_level": above_name},
                )
                findings.append(f_obj)
                sh["issues"].append(f_obj.code)

    # Sort shafts: problematic first, then alphabetical by canonical tag
    shafts.sort(key=lambda s: (0 if s["issues"] else 1, s["canonical_tag"]))

    crit_count = sum(1 for f in findings if f.severity == "CRITICAL")
    warn_count = sum(1 for f in findings if f.severity == "WARNING")
    suggested_dz_count = sum(1 for fl in floors_ordered if fl["computed_delta_z_m"] is not None)

    return {
        "floors_ordered": floors_ordered,
        "vertical_columns": shafts,
        "findings": [
            {
                "code": f.code,
                "severity": f.severity,
                "title": f.title,
                "description": f.description,
                "shaft_tag": f.shaft_tag,
                "floor_from": f.floor_from,
                "floor_to": f.floor_to,
                "element_ids": f.element_ids,
                "evidence": f.evidence,
            }
            for f in findings
        ],
        "summary": {
            "floors_analyzed": len(floors_ordered),
            "multi_floor_ready": len(floors_ordered) >= 2,
            "shafts_tracked": len(shafts),
            "shafts_with_issues": sum(1 for s in shafts if s["issues"]),
            "delta_z_computed_floors": suggested_dz_count,
            "findings_total": len(findings),
            "findings_critical": crit_count,
            "findings_warning": warn_count,
        },
    }
