"""Drawing Viewport & Main-Plan Spatial Region Segmenter.

Separates the real 1:1 Main Structural Floor Plan from auxiliary margin detail drawings
("DET.P18A", "BLOCO PARA P29A", "AMPLIAÇÃO", "CORTE", isolated section cuts) BEFORE
structural element recognition so margin details never double-count concrete/formwork
or trigger false DUPLICATE_TAG / IMPLAUSIBLE_DIMENSION critical blocks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from shapely.geometry import LineString, Point, Polygon, box
from shapely.strtree import STRtree

from app.engine.dxf_parser import (
    DxfParseResult,
    is_pillar_layer,
    is_slab_layer,
)


_DETAIL_TITLE_RE = re.compile(
    r"(?:\bDET(?:ALHE)?\.?\s*[A-Z0-9_-]*|\bBLOCO\s+PARA\b|\bAMPLIA[ÇC][ÃA]O\b|\bCORTE\s+[A-Z0-9]+\b|\bESC\.?\s*1\s*[:/]\s*(?:10|15|20|25)\b)",
    re.IGNORECASE,
)


@dataclass
class DetailRegionInfo:
    region_id: str
    bounds_m: tuple[float, float, float, float]
    reason: str
    anchor_texts: list[str]
    primitives_count: int


@dataclass
class DrawingSegmentationResult:
    main_plan_bounds_m: tuple[float, float, float, float] | None = None
    excluded_detail_handles: set[str] = field(default_factory=set)
    detail_regions: list[DetailRegionInfo] = field(default_factory=list)


class _UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def segment_drawing_regions(
    parse_result: DxfParseResult,
    *,
    bridge_distance_m: float = 3.5,
) -> DrawingSegmentationResult:
    """Cluster structural primitives into connected drawing zones and isolate margin detail boxes."""
    is_tqs = parse_result.is_tqs_convention

    # Collect structural primitives (pillars, beam segments, slab borders, slab polygons)
    geoms: list[Any] = []
    handles: list[str | None] = []
    weights: list[float] = []  # weight favors real floor plans with many pillars + beams

    for ep in parse_result.polygons:
        if ep.polygon_m.is_empty:
            continue
        if is_pillar_layer(ep.layer, is_tqs):
            geoms.append(ep.polygon_m)
            handles.append(ep.handle)
            weights.append(3.0)
        elif is_slab_layer(ep.layer, is_tqs) and ep.polygon_m.area >= 0.35:
            geoms.append(ep.polygon_m)
            handles.append(ep.handle)
            weights.append(2.0)

    for ci in parse_result.circles:
        if is_pillar_layer(ci.layer, is_tqs) and ci.radius_m >= 0.05:
            geoms.append(Point(ci.center_m).buffer(ci.radius_m, quad_segs=8))
            handles.append(ci.handle)
            weights.append(3.0)

    for bs in parse_result.beam_segments:
        if bs.length_m >= 0.20:
            geoms.append(LineString([bs.start_m, bs.end_m]))
            handles.append(bs.handle)
            weights.append(1.0)

    for sb in parse_result.slab_border_segments:
        if sb.length_m >= 0.20:
            geoms.append(LineString([sb.start_m, sb.end_m]))
            handles.append(sb.handle)
            weights.append(0.5)

    n = len(geoms)
    if n < 12:
        # Small synthetic drawing or single-element sheet: treat everything as main plan
        return DrawingSegmentationResult()

    # Spatial connected-components clustering via STRtree + Union-Find
    half_bridge = bridge_distance_m / 2.0
    expanded_boxes = []
    for g in geoms:
        minx, miny, maxx, maxy = g.bounds
        expanded_boxes.append(box(minx - half_bridge, miny - half_bridge, maxx + half_bridge, maxy + half_bridge))

    tree = STRtree(expanded_boxes)
    uf = _UnionFind(n)
    for i, eb in enumerate(expanded_boxes):
        for j_raw in tree.query(eb, predicate="intersects"):
            j = int(j_raw)
            if j > i:
                uf.union(i, j)

    clusters: dict[int, list[int]] = {}
    for i in range(n):
        clusters.setdefault(uf.find(i), []).append(i)

    if len(clusters) <= 1:
        # Single unified cluster — still check explicit DET./BLOCO PARA text anchors around isolated elements
        minx = min(g.bounds[0] for g in geoms)
        miny = min(g.bounds[1] for g in geoms)
        maxx = max(g.bounds[2] for g in geoms)
        maxy = max(g.bounds[3] for g in geoms)
        return DrawingSegmentationResult(main_plan_bounds_m=(minx, miny, maxx, maxy))

    # Score clusters to identify the Main Structural Plan(s)
    cluster_stats: list[tuple[float, int, list[int], tuple[float, float, float, float]]] = []
    for root, members in clusters.items():
        w_sum = sum(weights[i] for i in members)
        c_minx = min(geoms[i].bounds[0] for i in members)
        c_miny = min(geoms[i].bounds[1] for i in members)
        c_maxx = max(geoms[i].bounds[2] for i in members)
        c_maxy = max(geoms[i].bounds[3] for i in members)
        cluster_stats.append((w_sum, root, members, (c_minx, c_miny, c_maxx, c_maxy)))

    cluster_stats.sort(key=lambda x: x[0], reverse=True)
    primary_weight = cluster_stats[0][0]
    primary_bounds = cluster_stats[0][3]
    primary_box = box(*primary_bounds)

    # Index detail-indicator texts (e.g. "DET.P18A", "BLOCO PARA P29A", "CORTE AA", "ESC. 1:25")
    detail_texts: list[tuple[str, Point]] = []
    for txt in parse_result.texts:
        if _DETAIL_TITLE_RE.search(txt.text):
            detail_texts.append((txt.text, Point(txt.position_m[0], txt.position_m[1])))
    dt_tree = STRtree([pt for _, pt in detail_texts]) if detail_texts else None

    excluded_handles: set[str] = set()
    detail_regions: list[DetailRegionInfo] = []
    kept_bounds = [primary_bounds]

    for idx_c, (w_sum, _root, members, c_bounds) in enumerate(cluster_stats):
        if idx_c == 0:
            continue
        c_box = box(*c_bounds)
        c_span = max(c_bounds[2] - c_bounds[0], c_bounds[3] - c_bounds[1])
        dist_to_main = float(primary_box.distance(c_box))

        # Check for explicit detail title texts near/inside this secondary cluster
        anchors: list[str] = []
        if dt_tree is not None:
            q = c_box.buffer(3.0)
            for ti in dt_tree.query(q):
                t_str, t_pt = detail_texts[int(ti)]
                if q.contains(t_pt):
                    anchors.append(t_str)

        # Keep large secondary building towers (e.g. Torre B >= 20% of Torre A weight with no detail title)
        is_secondary_tower = (w_sum >= 0.20 * primary_weight and c_span >= 8.0 and not anchors)
        if is_secondary_tower:
            kept_bounds.append(c_bounds)
            continue

        # Classify small isolated secondary cluster as Margin Detail / Auxiliary Viewport
        is_margin_detail = (
            bool(anchors)
            or (w_sum < 0.12 * primary_weight and dist_to_main >= 3.0)
            or (len(members) <= 12 and dist_to_main >= 4.0)
        )
        if is_margin_detail:
            for mi in members:
                h = handles[mi]
                if h:
                    excluded_handles.add(h)
            reason = (
                f"Âncora textual de detalhe ({', '.join(sorted(set(anchors))[:3])})"
                if anchors
                else f"Cluster isolado na margem ({len(members)} primitivas, dist={dist_to_main:.1f}m da planta principal)"
            )
            detail_regions.append(
                DetailRegionInfo(
                    region_id=f"DETAIL_{len(detail_regions) + 1}",
                    bounds_m=tuple(round(v, 3) for v in c_bounds),
                    reason=reason,
                    anchor_texts=sorted(set(anchors))[:6],
                    primitives_count=len(members),
                )
            )
        else:
            kept_bounds.append(c_bounds)

    # Compute unified main plan bounds
    mp_bounds = (
        round(min(b[0] for b in kept_bounds), 4),
        round(min(b[1] for b in kept_bounds), 4),
        round(max(b[2] for b in kept_bounds), 4),
        round(max(b[3] for b in kept_bounds), 4),
    )

    return DrawingSegmentationResult(
        main_plan_bounds_m=mp_bounds,
        excluded_detail_handles=excluded_handles,
        detail_regions=detail_regions,
    )
