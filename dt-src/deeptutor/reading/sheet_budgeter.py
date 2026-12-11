"""Page height/width/whitespace budgeter and Cowan 4+-1 DP splitter for Knowledge Sheet Engine."""

from __future__ import annotations

import copy
from dataclasses import dataclass
import math
import re
from typing import Any, Mapping, Sequence

# ---------------------------------------------------------------------------
# Aspect target canvas constants (SPEC-02 §4.1)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AspectSpec:
    name: str
    width_canvas: int
    height_canvas: int
    height_budget: int
    max_leaf_slots: int
    whitespace_target: tuple[float, float]
    aspect_ratio_bounds: tuple[float, float]


ASPECT_SPECS: dict[str, AspectSpec] = {
    "a4_landscape": AspectSpec(
        name="a4_landscape",
        width_canvas=1330,
        height_canvas=938,
        height_budget=860,
        max_leaf_slots=26,
        whitespace_target=(0.22, 0.32),
        aspect_ratio_bounds=(1.15, 1.95),
    ),
    "a3_poster": AspectSpec(
        name="a3_poster",
        width_canvas=1920,
        height_canvas=1320,
        height_budget=1220,
        max_leaf_slots=48,
        whitespace_target=(0.22, 0.32),
        aspect_ratio_bounds=(1.15, 1.95),
    ),
    "infinite_canvas": AspectSpec(
        name="infinite_canvas",
        width_canvas=1440,
        height_canvas=1320,
        height_budget=1320,
        max_leaf_slots=40,
        whitespace_target=(0.24, 0.34),
        aspect_ratio_bounds=(1.15, 1.95),
    ),
}

DEFAULT_ASPECT_TARGET = "a4_landscape"

# Inter-branch vertical gaps per depth (SPEC-02 §4.2)
_DEPTH_GAPS: tuple[int, ...] = (14, 10, 6, 4)

# Column widths matching SPEC-04 §1.2 & SPEC-02 §4.2
_W_ROOT = 64
_W_BRACES: tuple[int, ...] = (18, 14, 11)
_W_LABELS: tuple[int, ...] = (58, 104, 38)
_W_FIG_RAIL = 210
_H_HEADER = 44

_TALL_LATEX_RE = re.compile(r"\\(?:d|t)?frac\b|\\sqrt\b|\\sum\b|\\int\b|\\begin\{[pbvBV]?matrix\}")
_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")


def get_aspect_spec(aspect_target: str | None) -> AspectSpec:
    key = str(aspect_target or DEFAULT_ASPECT_TARGET).strip()
    return ASPECT_SPECS.get(key, ASPECT_SPECS[DEFAULT_ASPECT_TARGET])


def _depth_gap(depth: int) -> int:
    idx = max(0, min(depth, len(_DEPTH_GAPS) - 1))
    return _DEPTH_GAPS[idx]


def cjk_len(text: str) -> float:
    """Visual character width in CJK-equivalent units (ASCII ~ 0.55 CJK char)."""
    raw = str(text or "").strip()
    if not raw:
        return 0.0
    cjk_count = len(_CJK_RE.findall(raw))
    other_count = len(raw) - cjk_count
    return cjk_count + 0.55 * other_count


def _is_tall_formula(formula: Mapping[str, Any]) -> bool:
    if bool(formula.get("hasTallFraction")):
        return True
    latex = str(formula.get("latex") or "")
    return bool(_TALL_LATEX_RE.search(latex))


def estimate_formula_height(formula: Mapping[str, Any], *, paired: bool = False) -> float:
    """Estimate height in px for a FormulaItem (SPEC-02 §4.2)."""
    base = 42.0 if _is_tall_formula(formula) else 24.0
    return base * 0.55 if paired else base


def _estimate_formulas_block_height(formulas: Sequence[Mapping[str, Any]]) -> float:
    if not formulas:
        return 0.0
    total = 0.0
    i = 0
    n = len(formulas)
    while i < n:
        f1 = formulas[i]
        is_short_1 = not _is_tall_formula(f1) and len(str(f1.get("latex") or "")) <= 28
        if is_short_1 and i + 1 < n:
            f2 = formulas[i + 1]
            is_short_2 = not _is_tall_formula(f2) and len(str(f2.get("latex") or "")) <= 28
            if is_short_2:
                # Two short inline formulas placed side-by-side count as 0.55x each -> 1.10x single row
                total += estimate_formula_height(f1, paired=True) + estimate_formula_height(
                    f2, paired=True
                )
                i += 2
                continue
        total += estimate_formula_height(f1, paired=False)
        i += 1
    return total


def _estimate_slot_item_height(text: str) -> float:
    vis_len = max(1.0, cjk_len(text))
    lines = max(1, math.ceil(vis_len / 42.0))
    return 18.0 * lines


def count_node_leaf_slots(node: Mapping[str, Any]) -> int:
    slots = node.get("slots") if isinstance(node.get("slots"), Mapping) else {}
    slot_count = sum(
        len(slots.get(k) or ())
        for k in ("features", "laws", "corollaries", "specialCases", "applications")
        if isinstance(slots.get(k), list)
    )
    formula_count = len(node.get("formulas") or ())
    extra = (
        (1 if node.get("redline") else 0)
        + (1 if node.get("microExample") else 0)
    )
    return max(0, slot_count + formula_count + extra)


def estimate_node_self_height(node: Mapping[str, Any]) -> float:
    """Compute h_self(u) in px per SPEC-02 §4.2."""
    title = str(node.get("title") or "")
    vis_title = max(1.0, cjk_len(title))
    h_title = 22.0 * max(1, math.ceil(vis_title / 14.0))

    h_cond = 26.0 if node.get("conditionBadge") else 0.0

    formulas = node.get("formulas") or []
    h_forms = _estimate_formulas_block_height(
        [f for f in formulas if isinstance(f, Mapping)]
    )

    slots = node.get("slots") if isinstance(node.get("slots"), Mapping) else {}
    h_slots = 0.0
    for key in ("features", "laws", "corollaries", "specialCases", "applications"):
        items = slots.get(key)
        if isinstance(items, list):
            for item in items:
                h_slots += _estimate_slot_item_height(str(item or ""))

    h_redline = 26.0 if node.get("redline") else 0.0
    h_example = 78.0 if node.get("microExample") else 0.0

    h_text = h_title + h_cond + h_forms + h_slots + h_redline + h_example

    if node.get("figureCrop"):
        # Figure minimum clear height constraint in [88, 160]
        h_fig = 120.0
        return max(h_text, h_fig)
    return h_text


def _build_tree_index(
    nodes: Sequence[Mapping[str, Any]],
) -> tuple[list[Mapping[str, Any]], dict[str, list[Mapping[str, Any]]], dict[str, Mapping[str, Any]]]:
    by_id: dict[str, Mapping[str, Any]] = {}
    children_map: dict[str, list[Mapping[str, Any]]] = {}
    roots: list[Mapping[str, Any]] = []

    for node in nodes:
        nid = str(node.get("id") or "")
        if nid:
            by_id[nid] = node
            children_map.setdefault(nid, [])

    for node in nodes:
        pid = node.get("parentId")
        if pid and str(pid) in by_id:
            children_map.setdefault(str(pid), []).append(node)
        else:
            roots.append(node)

    for lst in children_map.values():
        lst.sort(key=lambda n: int(n.get("orderIndex") or 0))
    roots.sort(key=lambda n: int(n.get("orderIndex") or 0))
    return roots, children_map, by_id


def estimate_subtree_height(
    node: Mapping[str, Any],
    children_map: Mapping[str, Sequence[Mapping[str, Any]]],
    depth: int = 0,
) -> float:
    """Compute H(u) recursively per SPEC-02 §4.2."""
    h_self = estimate_node_self_height(node)
    nid = str(node.get("id") or "")
    children = children_map.get(nid, ())
    if not children:
        return h_self
    gap = _depth_gap(depth)
    children_sum = sum(
        estimate_subtree_height(child, children_map, depth + 1) for child in children
    ) + max(0, len(children) - 1) * gap
    return max(h_self, children_sum)


def _max_tree_depth(
    node: Mapping[str, Any],
    children_map: Mapping[str, Sequence[Mapping[str, Any]]],
    depth: int = 0,
) -> int:
    nid = str(node.get("id") or "")
    children = children_map.get(nid, ())
    if not children:
        return depth
    return max(_max_tree_depth(c, children_map, depth + 1) for c in children)


def _estimate_footer_height(page: Mapping[str, Any]) -> float:
    footer = page.get("footerModule")
    if not isinstance(footer, Mapping):
        return 0.0
    items = footer.get("items")
    count = len(items) if isinstance(items, list) else 0
    if count <= 0:
        return 0.0
    return 28.0 + 20.0 * count


def _estimate_contrast_matrix_height(page: Mapping[str, Any]) -> float:
    cm = page.get("contrastMatrix")
    if not isinstance(cm, Mapping):
        return 0.0
    groups = cm.get("groups")
    if not isinstance(groups, list):
        return 0.0
    total = 0.0
    for grp in groups:
        if not isinstance(grp, Mapping):
            continue
        rows = grp.get("rows")
        row_count = len(rows) if isinstance(rows, list) else 0
        total += 64.0 + row_count * 52.0
    return total


def _estimate_leaf_body_width(nodes: Sequence[Mapping[str, Any]]) -> float:
    max_len = 16.0
    for node in nodes:
        slots = node.get("slots") if isinstance(node.get("slots"), Mapping) else {}
        for key in ("features", "laws", "corollaries", "specialCases", "applications"):
            for item in slots.get(key) or ():
                max_len = max(max_len, cjk_len(str(item or "")))
        for f in node.get("formulas") or ():
            if isinstance(f, Mapping):
                max_len = max(max_len, len(str(f.get("latex") or "")) * 0.6)
        rl = node.get("redline")
        if isinstance(rl, Mapping):
            max_len = max(max_len, cjk_len(str(rl.get("text") or "")))
    est = 460.0 + min(300.0, max_len * 6.0)
    return max(560.0, min(760.0, est))


def _estimate_ink_area(
    page: Mapping[str, Any],
    nodes: Sequence[Mapping[str, Any]],
    children_map: Mapping[str, Sequence[Mapping[str, Any]]],
    leaf_body_width: float,
) -> float:
    """Estimate total ink + brace area for whitespace ratio rho_ws (SPEC-02 §4.2)."""
    ink_area = 0.0
    brace_area = 0.0

    for node in nodes:
        nid = str(node.get("id") or "")
        tier = str(node.get("tier") or "")
        children = children_map.get(nid, ())
        # Text/content ink width depends on tier/leaf role
        if tier == "root":
            w = 46.0
            h = max(120.0, cjk_len(str(node.get("title") or "")) * 18.0)
        elif children:
            w = 84.0
            h = 26.0 * max(1, math.ceil(max(1.0, cjk_len(str(node.get("title") or ""))) / 10.0))
        else:
            w = leaf_body_width * 0.78
            h = estimate_node_self_height(node) * 0.68
        ink_area += w * h

        if len(children) >= 2:
            # Estimate brace height around children
            depth = 0 if tier == "root" else (1 if tier == "pillar" else 2)
            bw = _W_BRACES[min(depth, len(_W_BRACES) - 1)]
            bh = sum(estimate_subtree_height(c, children_map, depth + 1) for c in children)
            brace_area += bw * bh * 0.18

    if page.get("contrastMatrix"):
        ink_area += _estimate_contrast_matrix_height(page) * 860.0 * 0.55

    footer_h = _estimate_footer_height(page)
    if footer_h > 0:
        ink_area += footer_h * 980.0 * 0.45

    return ink_area + brace_area


def _get_l1_pillars(
    page: Mapping[str, Any],
) -> tuple[Mapping[str, Any] | None, list[Mapping[str, Any]], dict[str, list[Mapping[str, Any]]]]:
    nodes = [n for n in (page.get("nodes") or []) if isinstance(n, Mapping)]
    roots, children_map, _ = _build_tree_index(nodes)
    if not roots:
        return None, [], children_map
    root = roots[0]
    root_id = str(root.get("id") or "")
    pillars = list(children_map.get(root_id, []))
    return root, pillars, children_map


def estimate_page_metrics(page: Mapping[str, Any]) -> dict[str, Any]:
    """Compute PageBudgetMetrics dict matching knowledge_sheet.schema.json."""
    spec = get_aspect_spec(page.get("aspectTarget"))
    nodes = [n for n in (page.get("nodes") or []) if isinstance(n, Mapping)]
    roots, children_map, _ = _build_tree_index(nodes)

    archetype = str(page.get("primaryArchetype") or "brace_taxonomy")
    footer_h = _estimate_footer_height(page)

    if archetype == "contrast_matrix" and page.get("contrastMatrix"):
        body_h = _estimate_contrast_matrix_height(page)
        max_fan_out = 1
        max_depth = 1
        leaf_slots = sum(
            len(grp.get("rows") or ())
            for grp in (page.get("contrastMatrix", {}).get("groups") or ())
            if isinstance(grp, Mapping)
        )
        w_leaf = 820.0
        w_est = min(float(spec.width_canvas), 1180.0)
    else:
        max_fan_out = 0
        body_h = 0.0
        max_depth = 1
        if roots:
            root = roots[0]
            root_children = children_map.get(str(root.get("id") or ""), [])
            max_fan_out = len(root_children)
            for child in root_children:
                max_fan_out = max(
                    max_fan_out,
                    len(children_map.get(str(child.get("id") or ""), [])),
                )
            body_h = estimate_subtree_height(root, children_map, depth=0)
            max_depth = max(1, min(4, _max_tree_depth(root, children_map, 0)))
        leaf_slots = sum(count_node_leaf_slots(n) for n in nodes)
        has_figures = any(bool(n.get("figureCrop")) for n in nodes)
        w_leaf = _estimate_leaf_body_width(nodes)
        w_est = float(_W_ROOT)
        for d in range(min(max_depth, 3)):
            w_est += float(_W_BRACES[d] + _W_LABELS[d])
        if max_depth >= 4:
            w_est += float(_W_BRACES[2] + _W_LABELS[2])
        w_est += w_leaf + (float(_W_FIG_RAIL) if has_figures else 0.0)
        w_est = max(w_est, 1.0)

    h_est = _H_HEADER + body_h + footer_h
    aspect_ratio = round(w_est / max(1.0, h_est), 3)
    overflow_ratio = round(h_est / max(1.0, float(spec.height_budget)), 3)

    canvas_area = max(1.0, float(spec.width_canvas * spec.height_canvas))
    ink_total = _estimate_ink_area(page, nodes, children_map, w_leaf)
    rho_ws = round(max(0.0, min(1.0, 1.0 - (ink_total / canvas_area))), 3)

    split_triggered = (
        overflow_ratio > 1.12
        or rho_ws < 0.22
        or aspect_ratio < spec.aspect_ratio_bounds[0]
        or aspect_ratio > spec.aspect_ratio_bounds[1]
        or max_fan_out > 5
        or leaf_slots > spec.max_leaf_slots
    )

    return {
        "estimatedWidthPx": round(w_est, 1),
        "estimatedHeightPx": round(h_est, 1),
        "aspectRatio": aspect_ratio,
        "whitespaceRatio": rho_ws,
        "maxBranchFanOut": int(max_fan_out),
        "leafSlotCount": int(leaf_slots),
        "overflowRatio": overflow_ratio,
        "splitTriggered": bool(split_triggered),
    }


def needs_split(page: Mapping[str, Any], metrics: Mapping[str, Any] | None = None) -> bool:
    m = metrics if metrics is not None else estimate_page_metrics(page)
    return bool(m.get("splitTriggered"))


# ---------------------------------------------------------------------------
# Order-preserving Cowan 4+-1 Constrained Painter's Partition DP
# ---------------------------------------------------------------------------

def partition_pillars_dp(
    pillar_heights: Sequence[float],
    *,
    h_budget: float,
    h_chrome: float,
    g0: float = 14.0,
    max_fan_out: int = 5,
    min_pages: int | None = None,
) -> list[tuple[int, int]]:
    """Partition ordered items [0..m) into P contiguous slices [i, j) with 1 <= j - i <= 5.

    Minimizes the maximum page height C(i, j) = h_chrome + sum(H[i:j]) + max(0, j-i-1)*g0.
    """
    m = len(pillar_heights)
    if m == 0:
        return []
    if m <= max_fan_out:
        total_single = h_chrome + sum(pillar_heights) + max(0, m - 1) * g0
        if total_single <= 1.12 * h_budget and (min_pages is None or min_pages <= 1):
            return [(0, m)]

    # Prefix sums for O(1) range height queries
    prefix = [0.0] * (m + 1)
    for idx, h in enumerate(pillar_heights):
        prefix[idx + 1] = prefix[idx] + float(h)

    def cost(i: int, j: int) -> float:
        return h_chrome + (prefix[j] - prefix[i]) + max(0, j - i - 1) * g0

    denom = max(120.0, 0.88 * h_budget - h_chrome)
    total_body = prefix[m] + max(0, m - 1) * g0
    p_min = max(
        math.ceil(total_body / denom),
        math.ceil(m / float(max_fan_out)),
    )
    if min_pages is not None:
        p_min = max(p_min, min_pages)
    p = max(1, min(m, p_min))

    # If even with p pages the max chunk violates Cowan constraint (impossible since p >= ceil(m/5)),
    # run DP for exact P pages; if max page height still exceeds 1.12 * h_budget and p < m,
    # try incrementing p by 1 to avoid excessive overflow when possible.
    def solve_for_k(k_pages: int) -> tuple[float, list[tuple[int, int]]] | None:
        inf = float("inf")
        dp = [[inf] * (m + 1) for _ in range(k_pages + 1)]
        parent = [[-1] * (m + 1) for _ in range(k_pages + 1)]
        dp[0][0] = 0.0

        for k in range(1, k_pages + 1):
            for j in range(k, m + 1):
                i_lo = max(k - 1, j - max_fan_out)
                best_val = inf
                best_i = -1
                for i in range(i_lo, j):
                    if dp[k - 1][i] == inf:
                        continue
                    cand = max(dp[k - 1][i], cost(i, j))
                    if cand < best_val:
                        best_val = cand
                        best_i = i
                dp[k][j] = best_val
                parent[k][j] = best_i

        if dp[k_pages][m] == inf:
            return None

        slices: list[tuple[int, int]] = []
        cur = m
        for k in range(k_pages, 0, -1):
            prev = parent[k][cur]
            slices.append((prev, cur))
            cur = prev
        slices.reverse()
        return dp[k_pages][m], slices

    best = solve_for_k(p)
    while best is not None and best[0] > 1.05 * h_budget and p < m:
        nxt = solve_for_k(p + 1)
        if nxt is None:
            break
        p += 1
        best = nxt
        if best[0] <= 1.02 * h_budget:
            break

    if best is not None:
        return best[1]

    # Fallback uniform chunking respecting max_fan_out
    return [(i, min(m, i + max_fan_out)) for i in range(0, m, max_fan_out)]


def _collect_subtree_ids(
    start_ids: Sequence[str],
    children_map: Mapping[str, Sequence[Mapping[str, Any]]],
) -> set[str]:
    visited: set[str] = set()
    stack = list(start_ids)
    while stack:
        cur = stack.pop()
        if cur in visited:
            continue
        visited.add(cur)
        for ch in children_map.get(cur, ()):
            cid = str(ch.get("id") or "")
            if cid and cid not in visited:
                stack.append(cid)
    return visited


def _split_oversized_pillar(
    pillar: Mapping[str, Any],
    children_map: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    h_budget: float,
    h_header: float = _H_HEADER,
) -> list[dict[str, Any]]:
    """Split a single oversized L1 pillar along its L2 children (SPEC-02 §4.3 step 3)."""
    pid = str(pillar.get("id") or "")
    l2_children = list(children_map.get(pid, []))
    if len(l2_children) <= 1:
        return [{"pillar": pillar, "child_ids": [str(c.get("id") or "") for c in l2_children], "suffix": ""}]

    l2_heights = [estimate_subtree_height(c, children_map, depth=1) for c in l2_children]
    slices = partition_pillars_dp(
        l2_heights,
        h_budget=h_budget,
        h_chrome=h_header + 40.0,
        g0=10.0,
        max_fan_out=5,
        min_pages=2,
    )
    parts: list[dict[str, Any]] = []
    for idx, (s, e) in enumerate(slices):
        c_ids = [str(c.get("id") or "") for c in l2_children[s:e] if c.get("id")]
        parts.append(
            {
                "pillar": pillar,
                "child_ids": c_ids,
                "suffix": f" ({idx + 1}/{len(slices)})" if len(slices) > 1 else "",
            }
        )
    return parts


def _build_subpage(
    source_page: Mapping[str, Any],
    *,
    new_page_id: str,
    new_title: str,
    page_order: int,
    root_node: Mapping[str, Any],
    selected_node_ids: set[str],
    include_footer: bool,
    extra_nodes: Sequence[Mapping[str, Any]] = (),
    extra_edges: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    page_dict = copy.deepcopy(dict(source_page))
    page_dict["pageId"] = new_page_id[:48]
    page_dict["title"] = new_title[:120]
    page_dict["pageOrder"] = page_order

    root_id = str(root_node.get("id") or "")
    new_nodes: list[dict[str, Any]] = []
    root_copy = copy.deepcopy(dict(root_node))
    root_copy["title"] = new_title[:140]
    new_nodes.append(root_copy)

    kept_ids = {root_id} | set(selected_node_ids)
    for n in source_page.get("nodes") or []:
        if not isinstance(n, Mapping):
            continue
        nid = str(n.get("id") or "")
        if nid != root_id and nid in selected_node_ids:
            new_nodes.append(copy.deepcopy(dict(n)))

    for en in extra_nodes:
        nid = str(en.get("id") or "")
        if nid and nid not in kept_ids:
            new_nodes.append(copy.deepcopy(dict(en)))
            kept_ids.add(nid)

    new_edges: list[dict[str, Any]] = []
    for edge in source_page.get("edges") or []:
        if not isinstance(edge, Mapping):
            continue
        src = str(edge.get("source") or "")
        tgt = str(edge.get("target") or "")
        if src in kept_ids and tgt in kept_ids:
            new_edges.append(copy.deepcopy(dict(edge)))

    for ee in extra_edges:
        new_edges.append(copy.deepcopy(dict(ee)))

    page_dict["nodes"] = new_nodes
    page_dict["edges"] = new_edges
    if not include_footer:
        page_dict.pop("footerModule", None)
    return page_dict


def synthesize_overview_page(
    split_pages: Sequence[Mapping[str, Any]],
    *,
    title: str = "知识图集总纲鸟瞰",
    aspect_target: str = DEFAULT_ASPECT_TARGET,
    page_id: str = "pg_overview",
) -> dict[str, Any]:
    """Synthesize lightweight Page 0 bird's-eye overview page when P >= 2 (SPEC-02 §4.3 step 4)."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    root_id = f"ks_{page_id}_r_0000"[:64]
    nodes.append(
        {
            "id": root_id,
            "parentId": None,
            "orderIndex": 0,
            "tier": "root",
            "zoomLevel": "L1",
            "title": title[:140],
        }
    )

    page_pillar_ids: list[str] = []
    for p_idx, sp in enumerate(split_pages[:5]):
        sp_id = str(sp.get("pageId") or f"p{p_idx + 1}")
        p_node_id = f"ks_ov_p_{p_idx}_{sp_id}"[:64]
        p_node_id = re.sub(r"[^A-Za-z0-9_-]", "_", p_node_id)
        page_pillar_ids.append(p_node_id)

        # Collect up to 2 core formulas from this topic page
        core_formulas: list[dict[str, Any]] = []
        sub_labels: list[str] = []
        for n in sp.get("nodes") or []:
            if not isinstance(n, Mapping):
                continue
            if n.get("tier") == "pillar" and len(sub_labels) < 4:
                sub_labels.append(str(n.get("title") or ""))
            for f in n.get("formulas") or []:
                if isinstance(f, Mapping) and f.get("isCoreLaw") and len(core_formulas) < 2:
                    core_formulas.append(
                        {
                            "id": f"ov_{p_idx}_{len(core_formulas)}",
                            "latex": str(f.get("latex") or ""),
                            "isCoreLaw": True,
                            "hasTallFraction": bool(f.get("hasTallFraction")),
                            "clozeable": False,
                            "katexVerified": bool(f.get("katexVerified", False)),
                        }
                    )

        p_node: dict[str, Any] = {
            "id": p_node_id,
            "parentId": root_id,
            "orderIndex": p_idx,
            "tier": "pillar",
            "zoomLevel": "L1",
            "title": str(sp.get("title") or f"专题 {p_idx + 1}")[:140],
            "subtitle": f"Page {p_idx + 1} -> {sp_id}"[:140],
        }
        if sub_labels:
            p_node["slots"] = {"features": [lbl[:260] for lbl in sub_labels if lbl]}
        if core_formulas:
            p_node["formulas"] = core_formulas
        span = sp.get("pageSpan")
        if isinstance(span, list) and len(span) == 2 and sp.get("nodes"):
            first_anchor = None
            for n in sp.get("nodes") or []:
                for a in n.get("sourceAnchors") or []:
                    if isinstance(a, Mapping) and a.get("groundingType") == "verbatim_source":
                        first_anchor = copy.deepcopy(dict(a))
                        break
                if first_anchor:
                    break
            if first_anchor:
                p_node["sourceAnchors"] = [first_anchor]

        nodes.append(p_node)
        edges.append(
            {
                "id": f"e_ov_{p_idx}",
                "source": root_id,
                "target": p_node_id,
                "kind": "brace_child",
            }
        )

    for idx in range(len(page_pillar_ids) - 1):
        edges.append(
            {
                "id": f"e_ov_link_{idx}",
                "source": page_pillar_ids[idx],
                "target": page_pillar_ids[idx + 1],
                "kind": "cross_link",
                "conditionLabel": "专题衔接",
            }
        )

    overview_page: dict[str, Any] = {
        "pageId": page_id,
        "pageOrder": 0,
        "title": title[:120],
        "coreThesis": "全篇专题导览总纲：点击任意专题分支跳转到对应高清挂图页",
        "primaryArchetype": "brace_taxonomy",
        "aspectTarget": aspect_target,
        "layoutConfig": {
            "direction": "LR",
            "rootOrientation": "vertical_rl",
            "maxDepth": 2,
        },
        "nodes": nodes,
        "edges": edges,
    }
    overview_page["budgetMetrics"] = estimate_page_metrics(overview_page)
    return overview_page


def budget_and_split_pages(
    pages: Sequence[Mapping[str, Any]],
    *,
    synthesize_overview: bool = True,
) -> tuple[list[dict[str, Any]], str | None, bool]:
    """Run Stage 3 Gate 4 across all candidate pages.

    Returns ``(final_pages, atlas_overview_page_id, split_triggered)``.
    """
    result_pages: list[dict[str, Any]] = []
    any_split = False

    for raw_page in pages:
        page = copy.deepcopy(dict(raw_page))
        metrics = estimate_page_metrics(page)
        page["budgetMetrics"] = metrics

        archetype = str(page.get("primaryArchetype") or "brace_taxonomy")
        has_vertical_overflow = (
            metrics["overflowRatio"] > 1.12
            or metrics["whitespaceRatio"] < 0.22
            or metrics["aspectRatio"] < get_aspect_spec(page.get("aspectTarget")).aspect_ratio_bounds[0]
            or metrics["maxBranchFanOut"] > 5
            or metrics["leafSlotCount"] > get_aspect_spec(page.get("aspectTarget")).max_leaf_slots
        )
        if archetype != "brace_taxonomy" or not has_vertical_overflow:
            result_pages.append(page)
            continue

        root, pillars, children_map = _get_l1_pillars(page)
        if root is None or not pillars:
            result_pages.append(page)
            continue

        spec = get_aspect_spec(page.get("aspectTarget"))
        footer_h = _estimate_footer_height(page)
        h_chrome = _H_HEADER + footer_h

        # Step 1: check for single oversized pillars (H(B_i) > 1.12 * H_budget)
        expanded_units: list[dict[str, Any]] = []
        has_oversized = False
        for pillar in pillars:
            h_p = estimate_subtree_height(pillar, children_map, depth=1)
            if h_p > 1.12 * spec.height_budget and len(children_map.get(str(pillar.get("id") or ""), [])) > 1:
                has_oversized = True
                expanded_units.extend(
                    _split_oversized_pillar(pillar, children_map, h_budget=spec.height_budget)
                )
            else:
                expanded_units.append(
                    {
                        "pillar": pillar,
                        "child_ids": None,  # whole pillar subtree
                        "suffix": "",
                    }
                )

        if not has_oversized and len(pillars) <= 1:
            # Cannot split a single indivisible pillar any further
            result_pages.append(page)
            continue

        unit_heights: list[float] = []
        for unit in expanded_units:
            pillar = unit["pillar"]
            if unit["child_ids"] is None:
                unit_heights.append(estimate_subtree_height(pillar, children_map, depth=1))
            else:
                c_map_filtered = {
                    k: v
                    for k, v in children_map.items()
                }
                c_nodes = [
                    c for c in children_map.get(str(pillar.get("id") or ""), [])
                    if str(c.get("id") or "") in set(unit["child_ids"])
                ]
                sub_h = sum(estimate_subtree_height(c, c_map_filtered, depth=2) for c in c_nodes)
                sub_h += max(0, len(c_nodes) - 1) * _depth_gap(1)
                unit_heights.append(max(estimate_node_self_height(pillar), sub_h))

        min_pages = 2 if metrics["splitTriggered"] and len(expanded_units) >= 2 else 1
        slices = partition_pillars_dp(
            unit_heights,
            h_budget=spec.height_budget,
            h_chrome=_H_HEADER,
            g0=float(_depth_gap(0)),
            max_fan_out=5,
            min_pages=min_pages,
        )

        if len(slices) <= 1 and not has_oversized:
            result_pages.append(page)
            continue

        any_split = True
        base_pid = str(page.get("pageId") or "pg")
        base_title = str(page.get("title") or "专题")

        for s_idx, (start, end) in enumerate(slices):
            selected_ids: set[str] = set()
            slice_titles: list[str] = []
            for unit in expanded_units[start:end]:
                pillar = unit["pillar"]
                pid = str(pillar.get("id") or "")
                if pid:
                    selected_ids.add(pid)
                slice_titles.append(str(pillar.get("title") or "") + unit["suffix"])
                if unit["child_ids"] is None:
                    selected_ids |= _collect_subtree_ids([pid], children_map)
                else:
                    selected_ids |= _collect_subtree_ids(unit["child_ids"], children_map)

            sub_pid = re.sub(r"[^A-Za-z0-9_-]", "_", f"{base_pid}_p{s_idx + 1}")[:48]
            sub_title = (
                f"{base_title} · {' / '.join(t for t in slice_titles if t)}"[:120]
                if slice_titles
                else f"{base_title} ({s_idx + 1})"
            )
            sub_page = _build_subpage(
                page,
                new_page_id=sub_pid,
                new_title=sub_title,
                page_order=len(result_pages),
                root_node=root,
                selected_node_ids=selected_ids,
                include_footer=(s_idx == len(slices) - 1),
            )
            sub_metrics = estimate_page_metrics(sub_page)
            sub_metrics["splitTriggered"] = True
            sub_page["budgetMetrics"] = sub_metrics
            result_pages.append(sub_page)

    overview_id: str | None = None
    if synthesize_overview and any_split and len(result_pages) >= 2:
        aspect = str(result_pages[0].get("aspectTarget") or DEFAULT_ASPECT_TARGET)
        deck_title = str(pages[0].get("title") or "全景知识图集") if pages else "全景知识图集"
        ov = synthesize_overview_page(
            result_pages,
            title=f"{deck_title} · 总纲鸟瞰",
            aspect_target=aspect,
            page_id="pg_overview",
        )
        overview_id = ov["pageId"]
        result_pages = [ov, *result_pages]

    for idx, p in enumerate(result_pages):
        p["pageOrder"] = idx

    return result_pages, overview_id, any_split
