"""Deterministic Inter-Revision Diff Engine (R00 vs R01 — Sprint E4).

Compares two revisions of the same structural project and computes:
- Exact element-level status: ADDED, REMOVED, MODIFIED, UNCHANGED
- Concrete (Δm³ / Δ%), Formwork (Δm² / Δ%), Steel (Δkg / Δ%) deltas
- Granular per-field change tracking (dimensions, subtype, continuity, quantities)
- Consolidated deltas by Structural Element Type and by Floor
"""

from __future__ import annotations

import math
import re
from typing import Any


def _norm_key_str(val: str | None) -> str:
    return (val or "").strip().upper()


def _norm_tag(tag: str | None) -> str | None:
    if not tag:
        return None
    s = tag.strip().upper().replace(" ", "").replace("-", "")
    m = re.match(r"^([A-Z]+)(0*)(\d+)([A-Z]?)$", s)
    if m:
        return f"{m.group(1)}{int(m.group(3)):02d}{m.group(4)}"
    return s


def _pct_delta(base_val: float, target_val: float) -> float | None:
    if abs(base_val) < 1e-9:
        return 100.0 if abs(target_val) > 1e-9 else 0.0
    return round(((target_val - base_val) / base_val) * 100.0, 2)


def _format_dims_short(el: dict[str, Any]) -> str:
    et = el.get("element_type")
    sub = el.get("subtype")
    w = el.get("width_m")
    l = el.get("length_m")
    h = el.get("height_m")
    d = el.get("diameter_m")
    th = el.get("thickness_m")
    area = el.get("section_area_m2")
    if et == "PILLAR":
        if d:
            return f"Ø{round(d * 100, 1)}cm H={h:.2f}m" if h else f"Ø{round(d * 100, 1)}cm"
        if w and l:
            return f"{round(w * 100, 1)}×{round(l * 100, 1)}cm H={h:.2f}m" if h else f"{round(w * 100, 1)}×{round(l * 100, 1)}cm"
    if et == "BEAM":
        if w and h and l:
            return f"{round(w * 100, 1)}/{round(h * 100, 1)}cm L={l:.2f}m"
        if w and l:
            return f"b={round(w * 100, 1)}cm L={l:.2f}m"
    if et in ("SLAB", "RAMP"):
        a_s = f"A={area:.2f}m²" if area else ""
        t_s = f"h={round(th * 100, 1)}cm" if th else ""
        return " ".join(x for x in (a_s, t_s) if x) or "-"
    if et == "FOUNDATION":
        if sub == "PILE" and d:
            return f"Ø{round(d * 100, 1)}cm L={h:.2f}m" if h else f"Ø{round(d * 100, 1)}cm"
        if w and l:
            return f"{w:.2f}×{l:.2f}m H={h:.2f}m" if h else f"{w:.2f}×{l:.2f}m"
    return "-"


def _centroid(el: dict[str, Any]) -> tuple[float, float] | None:
    geom = el.get("geometry") or el.get("geometry_json") or {}
    c = geom.get("centroid")
    if isinstance(c, (list, tuple)) and len(c) >= 2:
        return (float(c[0]), float(c[1]))
    return None


def _detect_field_changes(a: dict[str, Any], b: dict[str, Any]) -> list[dict[str, Any]]:
    """Return concrete, auditable list of property changes between revision A and B."""
    changes: list[dict[str, Any]] = []
    num_fields = [
        ("width_m", "Largura (m)", 0.005),
        ("length_m", "Comprimento (m)", 0.01),
        ("height_m", "Altura (m)", 0.005),
        ("diameter_m", "Diâmetro (m)", 0.005),
        ("thickness_m", "Espessura (m)", 0.005),
        ("section_area_m2", "Área (m²)", 0.01),
        ("concrete_volume_m3", "Concreto (m³)", 0.001),
        ("formwork_area_m2", "Fôrma (m²)", 0.01),
        ("steel_weight_kg", "Aço (kg)", 0.05),
    ]
    for key, label, tol in num_fields:
        va = a.get(key)
        vb = b.get(key)
        if va is None and vb is None:
            continue
        if (va is None) != (vb is None) or abs(float(va or 0.0) - float(vb or 0.0)) > tol:
            changes.append({"field": key, "label": label, "before": va, "after": vb})

    for key, label in (("subtype", "Subtipo"), ("continuity", "Continuidade")):
        va = a.get(key)
        vb = b.get(key)
        if (va or "") != (vb or ""):
            changes.append({"field": key, "label": label, "before": va, "after": vb})
    return changes


def compare_revisions(
    base_revision: dict[str, Any],
    target_revision: dict[str, Any],
    base_elements: list[dict[str, Any]],
    target_elements: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare active structural elements between base (R00) and target (R01) revisions."""
    a_active = [e for e in base_elements if not e.get("is_excluded_from_totals")]
    b_active = [e for e in target_elements if not e.get("is_excluded_from_totals")]

    # Primary matching buckets by (floor_name_norm, element_type, norm_tag)
    b_by_key: dict[tuple[str, str, str], list[int]] = {}
    for j, eb in enumerate(b_active):
        t = _norm_tag(eb.get("tag"))
        if t:
            key = (_norm_key_str(eb.get("floor_name")), eb.get("element_type", ""), t)
            b_by_key.setdefault(key, []).append(j)

    matched_b: set[int] = set()
    pairs: list[tuple[dict[str, Any] | None, dict[str, Any] | None]] = []
    unmatched_a: list[int] = []

    # Pass 1: exact (floor, type, tag) matching (nearest centroid when duplicate tags exist)
    for i, ea in enumerate(a_active):
        t = _norm_tag(ea.get("tag"))
        if t:
            key = (_norm_key_str(ea.get("floor_name")), ea.get("element_type", ""), t)
            cands = [j for j in b_by_key.get(key, []) if j not in matched_b]
            if cands:
                ca = _centroid(ea)
                if ca and len(cands) > 1:
                    best_j = min(
                        cands,
                        key=lambda j: math.hypot(
                            ca[0] - (_centroid(b_active[j]) or (1e9, 1e9))[0],
                            ca[1] - (_centroid(b_active[j]) or (1e9, 1e9))[1],
                        ),
                    )
                else:
                    best_j = cands[0]
                matched_b.add(best_j)
                pairs.append((ea, b_active[best_j]))
                continue
        unmatched_a.append(i)

    # Pass 2: spatial fallback for untagged or renamed elements within 0.35m on same floor & type
    for i in unmatched_a:
        ea = a_active[i]
        ca = _centroid(ea)
        best_j: int | None = None
        best_d = 0.3501
        if ca is not None:
            for j, eb in enumerate(b_active):
                if j in matched_b:
                    continue
                if _norm_key_str(ea.get("floor_name")) != _norm_key_str(eb.get("floor_name")):
                    continue
                if ea.get("element_type") != eb.get("element_type"):
                    continue
                cb = _centroid(eb)
                if cb is None:
                    continue
                d = math.hypot(ca[0] - cb[0], ca[1] - cb[1])
                if d < best_d:
                    best_d = d
                    best_j = j
        if best_j is not None:
            matched_b.add(best_j)
            pairs.append((ea, b_active[best_j]))
        else:
            pairs.append((ea, None))

    # Remaining unmatched B elements are ADDED
    for j, eb in enumerate(b_active):
        if j not in matched_b:
            pairs.append((None, eb))

    # Build element diff rows and consolidated rollups
    diff_items: list[dict[str, Any]] = []
    counts = {"ADDED": 0, "REMOVED": 0, "MODIFIED": 0, "UNCHANGED": 0}
    by_type: dict[str, dict[str, Any]] = {}
    by_floor: dict[str, dict[str, Any]] = {}

    def _acc_rollup(store: dict[str, dict[str, Any]], key: str, ca: float, cb: float, fa: float, fb: float, sa: float, sb: float, status: str):
        row = store.setdefault(
            key,
            {
                "key": key,
                "base_concrete_m3": 0.0,
                "target_concrete_m3": 0.0,
                "delta_concrete_m3": 0.0,
                "base_formwork_m2": 0.0,
                "target_formwork_m2": 0.0,
                "delta_formwork_m2": 0.0,
                "base_steel_kg": 0.0,
                "target_steel_kg": 0.0,
                "delta_steel_kg": 0.0,
                "added": 0,
                "removed": 0,
                "modified": 0,
                "unchanged": 0,
            },
        )
        row["base_concrete_m3"] = round(row["base_concrete_m3"] + ca, 4)
        row["target_concrete_m3"] = round(row["target_concrete_m3"] + cb, 4)
        row["delta_concrete_m3"] = round(row["target_concrete_m3"] - row["base_concrete_m3"], 4)
        row["base_formwork_m2"] = round(row["base_formwork_m2"] + fa, 4)
        row["target_formwork_m2"] = round(row["target_formwork_m2"] + fb, 4)
        row["delta_formwork_m2"] = round(row["target_formwork_m2"] - row["base_formwork_m2"], 4)
        row["base_steel_kg"] = round(row["base_steel_kg"] + sa, 3)
        row["target_steel_kg"] = round(row["target_steel_kg"] + sb, 3)
        row["delta_steel_kg"] = round(row["target_steel_kg"] - row["base_steel_kg"], 3)
        row[status.lower()] += 1

    for ea, eb in pairs:
        if ea is None and eb is not None:
            status = "ADDED"
            changes = []
        elif eb is None and ea is not None:
            status = "REMOVED"
            changes = []
        else:
            changes = _detect_field_changes(ea, eb)  # type: ignore[arg-type]
            status = "MODIFIED" if changes else "UNCHANGED"

        counts[status] += 1
        ref = eb or ea
        assert ref is not None

        ca = float((ea or {}).get("concrete_volume_m3") or 0.0)
        cb = float((eb or {}).get("concrete_volume_m3") or 0.0)
        fa = float((ea or {}).get("formwork_area_m2") or 0.0)
        fb = float((eb or {}).get("formwork_area_m2") or 0.0)
        sa = float((ea or {}).get("steel_weight_kg") or 0.0)
        sb = float((eb or {}).get("steel_weight_kg") or 0.0)

        etype = ref.get("element_type", "UNKNOWN")
        fname = ref.get("floor_name") or "Sem pavimento"
        _acc_rollup(by_type, etype, ca, cb, fa, fb, sa, sb, status)
        _acc_rollup(by_floor, fname, ca, cb, fa, fb, sa, sb, status)

        diff_items.append(
            {
                "status": status,
                "element_type": etype,
                "subtype": ref.get("subtype"),
                "tag": ref.get("tag") or f"SEM_TAG ({ref.get('source_handle') or '-'})",
                "floor_name": fname,
                "base_element_id": ea.get("id") if ea else None,
                "target_element_id": eb.get("id") if eb else None,
                "base_dims": _format_dims_short(ea) if ea else "-",
                "target_dims": _format_dims_short(eb) if eb else "-",
                "base_concrete_m3": round(ca, 4),
                "target_concrete_m3": round(cb, 4),
                "delta_concrete_m3": round(cb - ca, 4),
                "base_formwork_m2": round(fa, 4),
                "target_formwork_m2": round(fb, 4),
                "delta_formwork_m2": round(fb - fa, 4),
                "base_steel_kg": round(sa, 3),
                "target_steel_kg": round(sb, 3),
                "delta_steel_kg": round(sb - sa, 3),
                "changes": changes,
            }
        )

    # Sort diff items: ADDED/REMOVED/MODIFIED before UNCHANGED, largest concrete delta first
    order_rank = {"MODIFIED": 0, "ADDED": 1, "REMOVED": 2, "UNCHANGED": 3}
    diff_items.sort(key=lambda x: (order_rank[x["status"]], -abs(x["delta_concrete_m3"]), x["tag"]))

    tot_ca = round(sum(float(e.get("concrete_volume_m3") or 0.0) for e in a_active), 4)
    tot_cb = round(sum(float(e.get("concrete_volume_m3") or 0.0) for e in b_active), 4)
    tot_fa = round(sum(float(e.get("formwork_area_m2") or 0.0) for e in a_active), 4)
    tot_fb = round(sum(float(e.get("formwork_area_m2") or 0.0) for e in b_active), 4)
    tot_sa = round(sum(float(e.get("steel_weight_kg") or 0.0) for e in a_active), 3)
    tot_sb = round(sum(float(e.get("steel_weight_kg") or 0.0) for e in b_active), 3)

    return {
        "base_revision": base_revision,
        "target_revision": target_revision,
        "summary": {
            "base_elements_count": len(a_active),
            "target_elements_count": len(b_active),
            "added_count": counts["ADDED"],
            "removed_count": counts["REMOVED"],
            "modified_count": counts["MODIFIED"],
            "unchanged_count": counts["UNCHANGED"],
            "base_concrete_m3": tot_ca,
            "target_concrete_m3": tot_cb,
            "delta_concrete_m3": round(tot_cb - tot_ca, 4),
            "delta_concrete_pct": _pct_delta(tot_ca, tot_cb),
            "base_formwork_m2": tot_fa,
            "target_formwork_m2": tot_fb,
            "delta_formwork_m2": round(tot_fb - tot_fa, 4),
            "delta_formwork_pct": _pct_delta(tot_fa, tot_fb),
            "base_steel_kg": tot_sa,
            "target_steel_kg": tot_sb,
            "delta_steel_kg": round(tot_sb - tot_sa, 3),
            "delta_steel_pct": _pct_delta(tot_sa, tot_sb),
        },
        "by_type": list(by_type.values()),
        "by_floor": list(by_floor.values()),
        "items": diff_items,
    }
