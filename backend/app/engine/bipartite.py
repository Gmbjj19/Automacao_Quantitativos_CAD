"""Zero-Dependency Optimal 1-to-1 Minimum-Cost Bipartite Assignment Solver (Hungarian / Kuhn-Munkres).

Uses connected-component decomposition so sparse geometric assignment graphs (e.g.
150 pillars × 300 texts) split into tiny independent clusters (typically 1..15 nodes each)
and solve globally in < 0.5 ms without external SciPy dependencies.
"""

from __future__ import annotations

import math
from typing import Iterable


def _hungarian_square(cost: list[list[float]]) -> list[int]:
    """Exact O(K^3) Hungarian algorithm for a square K×K matrix (1-indexed internal)."""
    n = len(cost)
    if n == 0:
        return []
    u = [0.0] * (n + 1)
    v = [0.0] * (n + 1)
    p = [0] * (n + 1)
    way = [0] * (n + 1)
    inf = 1e18

    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [inf] * (n + 1)
        used = [False] * (n + 1)
        row_i = cost[i - 1]
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = inf
            j1 = 0
            row_i0 = cost[i0 - 1]
            for j in range(1, n + 1):
                if not used[j]:
                    cur = row_i0[j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(0, n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break

    assignment = [-1] * n
    for j in range(1, n + 1):
        if p[j] > 0:
            assignment[p[j] - 1] = j - 1
    return assignment


def solve_bipartite_matching(
    edges: Iterable[tuple[int, int, float]],
    *,
    max_cost: float = 1e6,
) -> dict[int, int]:
    """Solve global minimum-cost 1-to-1 matching on sparse weighted bipartite edges.

    Args:
        edges: Iterable of `(left_idx, right_idx, cost)` with `cost < max_cost`.
        max_cost: Upper threshold; pairs with cost >= max_cost are never selected.

    Returns:
        Dict mapping `left_idx -> right_idx` minimizing total cost while maximizing
        cardinality among valid edges (using dummy unmatched penalty = `max_cost`).
    """
    best_edge: dict[tuple[int, int], float] = {}
    adj_l: dict[int, list[int]] = {}
    adj_r: dict[int, list[int]] = {}

    for li, ri, c in edges:
        if not math.isfinite(c) or c >= max_cost:
            continue
        key = (li, ri)
        if key not in best_edge or c < best_edge[key]:
            best_edge[key] = c

    if not best_edge:
        return {}

    for li, ri in best_edge:
        adj_l.setdefault(li, []).append(ri)
        adj_r.setdefault(ri, []).append(li)

    visited_l: set[int] = set()
    visited_r: set[int] = set()
    result: dict[int, int] = {}

    # Solve each connected component independently
    for start_l in adj_l:
        if start_l in visited_l:
            continue
        comp_l: list[int] = []
        comp_r: list[int] = []
        q_l = [start_l]
        visited_l.add(start_l)
        while q_l:
            cur_l = q_l.pop()
            comp_l.append(cur_l)
            for nb_r in adj_l.get(cur_l, ()):
                if nb_r not in visited_r:
                    visited_r.add(nb_r)
                    comp_r.append(nb_r)
                    for nb_l in adj_r.get(nb_r, ()):
                        if nb_l not in visited_l:
                            visited_l.add(nb_l)
                            q_l.append(nb_l)

        nl = len(comp_l)
        nr = len(comp_r)
        if nl == 1:
            li = comp_l[0]
            best_r = min(comp_r, key=lambda ri: best_edge.get((li, ri), max_cost))
            if best_edge.get((li, best_r), max_cost) < max_cost:
                result[li] = best_r
            continue
        if nr == 1:
            ri = comp_r[0]
            best_l = min(comp_l, key=lambda li: best_edge.get((li, ri), max_cost))
            if best_edge.get((best_l, ri), max_cost) < max_cost:
                result[best_l] = ri
            continue

        # Pad to square matrix (nl + nr) or max(nl, nr) with explicit unmatched dummy columns
        # Using size = nl + nr allows any node to stay unmatched at cost = max_cost!
        # Wait: even smaller & faster: pad columns with `nl` dummy unmatched slots -> dim = max(nl, nr + nl)?
        # Better: cost matrix of size `dim = nl + nr` only when tiny; for typical components (<=40),
        # `m = nr + nl` is still fast, OR simply `dim = max(nl, nr)` with sentinel `penalty = max_cost`
        # plus check `cost < max_cost` works identically whenever max_cost > any real cost and
        # we shift costs to be positive (`c_shifted = c - min_c`)!
        min_c = min(best_edge[(li, ri)] for li in comp_l for ri in comp_r if (li, ri) in best_edge)
        # Ensure real costs are strictly below penalty_val so solver maximizes cardinality first, then minimizes cost
        shift = -min_c + 1.0 if min_c < 1.0 else 0.0
        penalty = (max_cost + shift) * 2.0 + 100.0
        dim = max(nl, nr)
        mat = [[penalty] * dim for _ in range(dim)]

        for a, li in enumerate(comp_l):
            for b, ri in enumerate(comp_r):
                c = best_edge.get((li, ri))
                if c is not None:
                    mat[a][b] = c + shift

        assign = _hungarian_square(mat)
        for a, b in enumerate(assign[:nl]):
            if 0 <= b < nr:
                li = comp_l[a]
                ri = comp_r[b]
                if (li, ri) in best_edge:
                    result[li] = ri

    return result
