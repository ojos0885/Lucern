"""Page height/width/whitespace budgeter and Cowan 4+-1 DP splitter for Knowledge Sheet Engine."""

from __future__ import annotations

import copy
from dataclasses import dataclass
import math
import re
from typing import Any, Mapping, Sequence

# ---------------------------------------------------------------------------
# Aspect target canvas constants (SPEC-02 §4.1 & SPEC-04 §5.2)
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
    paper_safe_width: float
    paper_safe_height: float
    max_print_zoom: float


ASPECT_SPECS: dict[str, AspectSpec] = {
    "a4_landscape": AspectSpec(
        name="a4_landscape",
        width_canvas=1330,
        height_canvas=938,
        height_budget=860,
        max_leaf_slots=26,
        whitespace_target=(0.22, 0.32),
        aspect_ratio_bounds=(1.15, 1.95),
        paper_safe_width=1054.0,
        paper_safe_height=696.0,
        max_print_zoom=0.79,
    ),
    "a3_poster": AspectSpec(
        name="a3_poster",
        width_canvas=1920,
        height_canvas=1320,
        height_budget=1220,
        max_leaf_slots=48,
        whitespace_target=(0.22, 0.32),
        aspect_ratio_bounds=(1.15, 1.95),
        paper_safe_width=1488.0,
        paper_safe_height=996.0,
        max_print_zoom=0.78,
    ),
    "infinite_canvas": AspectSpec(
        name="infinite_canvas",
        width_canvas=1440,
        height_canvas=1320,
        height_budget=1320,
        max_leaf_slots=40,
        whitespace_target=(0.24, 0.34),
        aspect_ratio_bounds=(1.15, 1.95),
        paper_safe_width=1054.0,
        paper_safe_height=696.0,
        max_print_zoom=0.79,
    ),
}

DEFAULT_ASPECT_TARGET = "a4_landscape"
ATLAS_OVERVIEW_PAGE_ID = "pg_atlas_overview"
MAX_TOTAL_PAGES = 24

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

    # Brace/card layouts place title+conditionBadge on the left column and
    # formulas+slots+redline+microExample on the right column side-by-side.
    h_left = h_title + h_cond
    h_right = h_forms + h_slots + h_redline + h_example
    h_text = (max(h_left, h_right) + 8.0) if h_right > 0.0 else h_left

    if node.get("figureCrop"):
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


def _estimate_decision_router_dims(
    nodes: Sequence[Mapping[str, Any]],
    edges: Sequence[Mapping[str, Any]],
    children_map: Mapping[str, Sequence[Mapping[str, Any]]],
    roots: Sequence[Mapping[str, Any]],
) -> tuple[float, float, int]:
    """Estimate (w_est, body_h, max_fan_out) for decision_router hierarchical branching."""
    non_root = [n for n in nodes if n.get("tier") != "root"]
    if not non_root:
        return 720.0, 180.0, 1

    by_id = {str(n.get("id") or ""): n for n in nodes if n.get("id")}
    non_root_ids = {str(n.get("id") or "") for n in non_root if n.get("id")}
    adj: dict[str, list[str]] = {nid: [] for nid in non_root_ids}
    in_deg: dict[str, int] = {nid: 0 for nid in non_root_ids}

    for e in edges:
        src = str(e.get("source") or "")
        tgt = str(e.get("target") or "")
        if src in non_root_ids and tgt in non_root_ids and src != tgt:
            if tgt not in adj[src]:
                adj[src].append(tgt)
                in_deg[tgt] += 1

    # Include tree parentId connections among non-root nodes if no edge connects them
    for n in non_root:
        nid = str(n.get("id") or "")
        pid = str(n.get("parentId") or "")
        if pid in non_root_ids and nid and nid not in adj[pid]:
            adj[pid].append(nid)
            in_deg[nid] += 1

    # BFS layers starting from zero-indegree non-root nodes
    level_of: dict[str, int] = {}
    queue = [nid for nid in non_root_ids if in_deg[nid] == 0]
    if not queue:
        queue = [str(non_root[0].get("id") or "")]
    for nid in queue:
        level_of[nid] = 0
    idx = 0
    while idx < len(queue):
        cur = queue[idx]
        idx += 1
        cur_lvl = level_of[cur]
        for nxt in adj.get(cur, ()):
            if nxt not in level_of:
                level_of[nxt] = cur_lvl + 1
                queue.append(nxt)
    for nid in non_root_ids:
        level_of.setdefault(nid, 0)

    by_level: dict[int, list[Mapping[str, Any]]] = {}
    for n in non_root:
        nid = str(n.get("id") or "")
        lvl = level_of.get(nid, 0)
        by_level.setdefault(lvl, []).append(n)

    max_per_level = max((len(v) for v in by_level.values()), default=1)
    body_h = 0.0
    for lvl in sorted(by_level):
        lvl_nodes = by_level[lvl]
        tier_h = max(
            120.0,
            min(190.0, max(estimate_node_self_height(n) + 28.0 for n in lvl_nodes)),
        )
        body_h += tier_h + 26.0

    max_fan_out = max((len(v) for v in adj.values()), default=1)
    if roots:
        root_id = str(roots[0].get("id") or "")
        max_fan_out = max(max_fan_out, len(children_map.get(root_id, ())))

    w_est = max(720.0, max_per_level * 240.0 + max(0, max_per_level - 1) * 28.0)
    return w_est, body_h, max_fan_out


def _estimate_pathway_web_dims(
    page: Mapping[str, Any],
    nodes: Sequence[Mapping[str, Any]],
    edges: Sequence[Mapping[str, Any]],
) -> tuple[float, float, int]:
    """Estimate (w_est, body_h, max_fan_out) matching Sugiyama layered geometry."""
    non_root = [n for n in nodes if n.get("tier") != "root"]
    if not non_root:
        return 720.0, 200.0, 1

    id_order = {str(n.get("id") or ""): i for i, n in enumerate(non_root) if n.get("id")}
    adj: dict[str, list[str]] = {nid: [] for nid in id_order}
    for e in edges:
        src = str(e.get("source") or "")
        tgt = str(e.get("target") or "")
        if src in id_order and tgt in id_order and src != tgt:
            if tgt not in adj[src]:
                adj[src].append(tgt)
    for n in non_root:
        nid = str(n.get("id") or "")
        pid = str(n.get("parentId") or "")
        if pid in id_order and nid and nid not in adj[pid]:
            adj[pid].append(nid)

    # Break cycles deterministically via DFS then compute longest-path layer
    state: dict[str, int] = {}
    dag_adj: dict[str, list[str]] = {nid: [] for nid in id_order}

    def _dfs(u: str) -> None:
        state[u] = 1
        for v in adj.get(u, ()):
            st = state.get(v, 0)
            if st == 0:
                dag_adj[u].append(v)
                _dfs(v)
            elif st == 2:
                dag_adj[u].append(v)
        state[u] = 2

    for nid in id_order:
        if state.get(nid, 0) == 0:
            _dfs(nid)

    in_deg = {nid: 0 for nid in id_order}
    for u, outs in dag_adj.items():
        for v in outs:
            in_deg[v] += 1

    layer: dict[str, int] = {nid: 0 for nid in id_order}
    topo_q = [nid for nid in id_order if in_deg[nid] == 0]
    idx = 0
    while idx < len(topo_q):
        u = topo_q[idx]
        idx += 1
        for v in dag_adj[u]:
            layer[v] = max(layer[v], layer[u] + 1)
            in_deg[v] -= 1
            if in_deg[v] == 0:
                topo_q.append(v)

    layer_counts: dict[int, int] = {}
    for lyr in layer.values():
        layer_counts[lyr] = layer_counts.get(lyr, 0) + 1

    num_layers = max(1, len(layer_counts))
    max_per_layer = max(layer_counts.values(), default=1)
    direction = str((page.get("layoutConfig") or {}).get("direction") or "LR")

    if direction == "TB":
        w_est = max(680.0, max_per_layer * 260.0)
        body_h = max(180.0, num_layers * 145.0)
    else:
        w_est = max(680.0, num_layers * 260.0)
        body_h = max(180.0, max_per_layer * 135.0)

    max_fan_out = max((len(v) for v in adj.values()), default=1)
    return w_est, body_h, max_fan_out


def _estimate_chrono_lane_dims(
    page: Mapping[str, Any],
    nodes: Sequence[Mapping[str, Any]],
) -> tuple[float, float, int]:
    """Estimate (w_est, body_h, max_fan_out) for chrono_causal_lane swimlanes."""
    layout = page.get("layoutConfig") if isinstance(page.get("layoutConfig"), Mapping) else {}
    lanes = layout.get("lanes") if isinstance(layout.get("lanes"), list) else []
    non_root = [n for n in nodes if n.get("tier") != "root"]

    lane_counts: dict[str, int] = {}
    for ln in lanes:
        if isinstance(ln, Mapping) and ln.get("laneId"):
            lane_counts[str(ln["laneId"])] = 0
    if not lane_counts:
        lane_counts["lane_1"] = 0

    default_lane = next(iter(lane_counts))
    for n in non_root:
        lid = str(n.get("laneId") or default_lane)
        if lid not in lane_counts:
            lid = default_lane
        lane_counts[lid] += 1

    num_lanes = max(1, len(lane_counts))
    max_milestones = max(1, max(lane_counts.values(), default=1))
    direction = str(layout.get("direction") or "LR")

    if direction == "TB":
        w_est = max(680.0, num_lanes * 300.0)
        body_h = max(180.0, max_milestones * 150.0)
    else:
        w_est = max(680.0, max_milestones * 260.0)
        body_h = max(180.0, num_lanes * 170.0)

    return w_est, body_h, max_milestones


def estimate_print_zoom(page: Mapping[str, Any], metrics: Mapping[str, Any] | None = None) -> float:
    """Estimate print zoom factor per SPEC-04 §5.2 paper safe area."""
    spec = get_aspect_spec(page.get("aspectTarget"))
    m = metrics if metrics is not None else estimate_page_metrics(page)
    est_w = float(m.get("estimatedWidthPx") or spec.width_canvas)
    est_h = float(m.get("estimatedHeightPx") or spec.height_budget)
    w_dom = float(spec.width_canvas)
    zoom = min(
        spec.max_print_zoom,
        spec.paper_safe_width / max(w_dom, est_w),
        spec.paper_safe_height / max(1.0, est_h + 28.0),
    )
    return math.floor(max(0.1, zoom) * 10000) / 10000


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
    edges = [e for e in (page.get("edges") or []) if isinstance(e, Mapping)]
    roots, children_map, _ = _build_tree_index(nodes)

    archetype = str(page.get("primaryArchetype") or "brace_taxonomy")
    footer_h = _estimate_footer_height(page)

    if archetype == "contrast_matrix" and page.get("contrastMatrix"):
        body_h = _estimate_contrast_matrix_height(page)
        max_fan_out = 1
        leaf_slots = sum(
            len(grp.get("rows") or ())
            for grp in (page.get("contrastMatrix", {}).get("groups") or ())
            if isinstance(grp, Mapping)
        )
        w_leaf = 820.0
        w_est = min(float(spec.width_canvas), 1180.0)
    elif archetype == "decision_router":
        w_est, body_h, max_fan_out = _estimate_decision_router_dims(nodes, edges, children_map, roots)
        leaf_slots = sum(count_node_leaf_slots(n) for n in nodes)
        w_leaf = 640.0
    elif archetype == "pathway_web":
        w_est, body_h, max_fan_out = _estimate_pathway_web_dims(page, nodes, edges)
        leaf_slots = sum(count_node_leaf_slots(n) for n in nodes)
        w_leaf = 640.0
    elif archetype == "chrono_causal_lane":
        w_est, body_h, max_fan_out = _estimate_chrono_lane_dims(page, nodes)
        leaf_slots = sum(count_node_leaf_slots(n) for n in nodes)
        w_leaf = 640.0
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

    zoom = min(
        spec.max_print_zoom,
        spec.paper_safe_width / max(float(spec.width_canvas), w_est),
        spec.paper_safe_height / max(1.0, h_est + 28.0),
    )

    if archetype in {"brace_taxonomy", "axiom_derivation"}:
        split_triggered = (
            overflow_ratio > 1.12
            or zoom < 0.65
            or rho_ws < 0.22
            or aspect_ratio < spec.aspect_ratio_bounds[0]
            or aspect_ratio > spec.aspect_ratio_bounds[1]
            or max_fan_out > 5
            or leaf_slots > spec.max_leaf_slots
        )
    elif archetype == "contrast_matrix":
        split_triggered = (
            overflow_ratio > 1.12
            or zoom < 0.65
            or leaf_slots > spec.max_leaf_slots
        )
    else:
        split_triggered = (
            overflow_ratio > 1.12
            or zoom < 0.65
            or (archetype == "decision_router" and max_fan_out > 5)
            or leaf_slots > spec.max_leaf_slots
            or len(nodes) > 25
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
    while best is not None and best[0] > 1.02 * h_budget and p < m:
        nxt = solve_for_k(p + 1)
        if nxt is None:
            break
        p += 1
        best = nxt
        if best[0] <= 1.02 * h_budget:
            break

    if best is not None:
        return best[1]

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


def _suffix_id(base: str, suffix: str, limit: int = 48) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", base)[:limit - len(suffix)] + suffix


def _unique_id(value: str, used: set[str], limit: int = 48) -> str:
    stem = value[:limit]
    result, i = stem, 2
    while result in used:
        result = _suffix_id(stem, f"_{i}", limit)
        i += 1
    used.add(result)
    return result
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

    for node in new_nodes[1:]:
        if node.get("parentId") not in kept_ids:
            node["parentId"] = root_id
    page_dict["nodes"] = new_nodes
    page_dict["edges"] = new_edges
    if not include_footer:
        page_dict.pop("footerModule", None)

    # Maintain Draft 2020-12 archetype invariants after subpage split
    arch = str(page_dict.get("primaryArchetype") or "brace_taxonomy")
    if arch == "axiom_derivation":
        lc = page_dict.get("layoutConfig") if isinstance(page_dict.get("layoutConfig"), dict) else {}
        center_id = str(lc.get("centerAxiomNodeId") or "")
        if center_id not in kept_ids:
            # Preserve center axiom node if present in source_page; else downgrade safely to brace_taxonomy
            center_src = next(
                (
                    n
                    for n in (source_page.get("nodes") or [])
                    if isinstance(n, Mapping) and str(n.get("id") or "") == center_id
                ),
                None,
            )
            if center_src is not None:
                c_copy = copy.deepcopy(dict(center_src))
                c_copy["parentId"] = root_id
                new_nodes.insert(1, c_copy)
                kept_ids.add(center_id)
                page_dict["nodes"] = new_nodes
            else:
                page_dict["primaryArchetype"] = "brace_taxonomy"
                page_dict["layoutConfig"] = {
                    "direction": "LR",
                    "rootOrientation": "vertical_rl",
                    "maxDepth": 3,
                }
    elif arch == "chrono_causal_lane":
        lc = page_dict.get("layoutConfig") if isinstance(page_dict.get("layoutConfig"), dict) else {}
        orig_lanes = [
            copy.deepcopy(dict(ln))
            for ln in (lc.get("lanes") or [])
            if isinstance(ln, Mapping) and ln.get("laneId")
        ]
        used_lids = {
            str(n.get("laneId") or "")
            for n in new_nodes
            if n.get("tier") != "root" and n.get("laneId")
        }
        filtered_lanes = [ln for ln in orig_lanes if ln["laneId"] in used_lids]
        if not filtered_lanes:
            filtered_lanes = orig_lanes[:1] or [{"laneId": "lane_1", "label": "阶段演进", "timeMarker": "主线"}]
        fallback_lid = str(filtered_lanes[0]["laneId"])
        valid_lids = {str(ln["laneId"]) for ln in filtered_lanes}
        for n in new_nodes:
            if n.get("tier") != "root" and str(n.get("laneId") or "") not in valid_lids:
                n["laneId"] = fallback_lid
        page_dict["layoutConfig"] = {
            "direction": str(lc.get("direction") or "LR"),
            "lanes": filtered_lanes[:6],
        }

    return page_dict


def _split_non_brace_page(
    page: Mapping[str, Any],
    *,
    spec: AspectSpec,
) -> list[dict[str, Any]]:
    """Split oversized non-brace pages cleanly while preserving Draft 2020-12 invariants."""
    arch = str(page.get("primaryArchetype") or "brace_taxonomy")
    base_pid = str(page.get("pageId") or "pg")
    base_title = str(page.get("title") or "专题")

    if arch == "contrast_matrix" and isinstance(page.get("contrastMatrix"), Mapping):
        groups = [g for g in (page["contrastMatrix"].get("groups") or []) if isinstance(g, Mapping)]
        # Partition complete groups before copying nodes. Balance the last two
        # chunks so a single trailing row is never detached from its node.
        parts = []
        for group in groups:
            rows = group.get("rows") or []
            count = max(1, (len(rows) + 4) // 5)
            for i in range(count):
                parts.append((group, rows[i * len(rows) // count:(i + 1) * len(rows) // count]))
        if len(parts) <= 1:
            return [copy.deepcopy(dict(page))]
        nodes = page["nodes"]
        root = next((n for n in nodes if n.get("tier") == "root"), nodes[0])
        linked = {row.get("nodeId") for _, rows in parts for row in rows}
        remaining = {n["id"] for n in nodes if n["id"] not in linked and n != root}
        out_pages = []
        for i, (group, rows) in enumerate(parts):
            ids = {row["nodeId"] for row in rows if row.get("nodeId")}
            if i == 0:
                ids.update(remaining)
            suffix = f"_p{i + 1}"
            sub = _build_subpage(
                page, new_page_id=base_pid[:48 - len(suffix)] + suffix,
                new_title=f"{base_title[:100]} ({i + 1}/{len(parts)})", page_order=i,
                root_node=root, selected_node_ids=ids, include_footer=i == len(parts) - 1,
            )
            sub["contrastMatrix"] = {"groups": [copy.deepcopy({**group, "rows": rows})]}
            sub["budgetMetrics"] = {**estimate_page_metrics(sub), "splitTriggered": True}
            out_pages.append(sub)
        return out_pages

    nodes = [n for n in (page.get("nodes") or []) if isinstance(n, Mapping)]
    roots, children_map, _ = _build_tree_index(nodes)
    root_node = next((n for n in nodes if n.get("tier") == "root"), roots[0] if roots else None)
    if root_node is None:
        return [copy.deepcopy(dict(page))]
    root_id = str(root_node.get("id") or "")
    non_root = [n for n in nodes if str(n.get("id") or "") != root_id]
    if len(non_root) <= 2:
        return [copy.deepcopy(dict(page))]

    # Prefer splitting along root's direct L1 branches when multiple L1 branches exist
    root_children = list(children_map.get(root_id, ()))
    if len(root_children) >= 2 and arch in {"axiom_derivation", "decision_router"}:
        l1_heights = [estimate_subtree_height(c, children_map, depth=1) for c in root_children]
        slices = partition_pillars_dp(
            l1_heights,
            h_budget=spec.height_budget,
            h_chrome=_H_HEADER + _estimate_footer_height(page),
            g0=float(_depth_gap(0)),
            max_fan_out=5,
            min_pages=2,
        )
        if len(slices) > 1:
            out_pages = []
            for s_idx, (s, e) in enumerate(slices):
                sel_ids: set[str] = set()
                for c in root_children[s:e]:
                    cid = str(c.get("id") or "")
                    if cid:
                        sel_ids |= _collect_subtree_ids([cid], children_map)
                sub_pid = _suffix_id(base_pid, f"_p{s_idx + 1}")
                sub_title = f"{base_title} ({s_idx + 1}/{len(slices)})"[:120]
                sub_p = _build_subpage(
                    page,
                    new_page_id=sub_pid,
                    new_title=sub_title,
                    page_order=s_idx,
                    root_node=root_node,
                    selected_node_ids=sel_ids,
                    include_footer=(s_idx == len(slices) - 1),
                )
                sub_m = estimate_page_metrics(sub_p)
                sub_m["splitTriggered"] = True
                sub_p["budgetMetrics"] = sub_m
                out_pages.append(sub_p)
            return out_pages

    # Chunk ordered non-root nodes for pathway_web / chrono_causal_lane / flat decision_router
    # Keep <= 5 nodes per subpage so worst-case linear chain width <= 1300px and zoom >= 0.65
    chunk_size = max(2, min(5, len(non_root) // max(2, math.ceil(len(non_root) / 5))))
    out_pages = []
    for idx in range(0, len(non_root), chunk_size):
        chunk = non_root[idx : idx + chunk_size]
        sel_ids = {str(n.get("id") or "") for n in chunk if n.get("id")}
        sub_pid = _suffix_id(base_pid, f"_p{len(out_pages) + 1}")
        sub_title = f"{base_title} ({len(out_pages) + 1})"[:120]
        sub_p = _build_subpage(
            page,
            new_page_id=sub_pid,
            new_title=sub_title,
            page_order=len(out_pages),
            root_node=root_node,
            selected_node_ids=sel_ids,
            include_footer=(idx + chunk_size >= len(non_root)),
        )
        # Ensure selected non-root orphans without parent in subpage attach cleanly to root_id
        kept = {str(n.get("id") or "") for n in sub_p["nodes"]}
        for n in sub_p["nodes"]:
            if n.get("tier") != "root" and str(n.get("parentId") or "") not in kept:
                n["parentId"] = root_id
        sub_m = estimate_page_metrics(sub_p)
        sub_m["splitTriggered"] = True
        sub_p["budgetMetrics"] = sub_m
        out_pages.append(sub_p)
    return out_pages if len(out_pages) > 1 else [copy.deepcopy(dict(page))]


def _compact_capsule_title(raw_title: str, *, deck_title: str = "", max_cjk: float = 13.5) -> str:
    """Strip redundant book-title prefix and clamp visual width cleanly without mid-phrase cuts."""
    t = str(raw_title or "").strip()
    if " · " in t:
        prefix, rest = t.split(" · ", 1)
        if rest.strip() and (not deck_title or prefix.strip() in deck_title or len(prefix) >= 6):
            t = rest.strip()
    total_w = sum(1.0 if _CJK_RE.match(ch) else 0.55 for ch in t)
    if total_w <= max_cjk:
        return t[:48]
    # Prefer cutting cleanly at a clause delimiter if the leading clause is substantial
    for sep in ("：", ":", "——", "—", "·", "、", "与", "和", "及"):
        if sep in t:
            head = t.split(sep, 1)[0].strip()
            head_w = sum(1.0 if _CJK_RE.match(ch) else 0.55 for ch in head)
            if 4.0 <= head_w <= max_cjk:
                return head[:48]
    out: list[str] = []
    acc = 0.0
    for ch in t:
        w = 1.0 if _CJK_RE.match(ch) else 0.55
        if acc + w > max_cjk:
            break
        out.append(ch)
        acc += w
    clipped = "".join(out).strip().rstrip("的与和及中之一、·：:,- ")
    if clipped and len(clipped) < len(t):
        return f"{clipped}…"[:48]
    return (clipped or t[:12])[:48]


def _make_jump_node_id(target_page_id: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_-]", "_", f"ks_ov_jump_{target_page_id}")[:64]
    if len(clean) < 2:
        clean = "ks_ov_jump_pg"
    return clean


def _first_verbatim_anchor(page: Mapping[str, Any]) -> dict[str, Any] | None:
    for n in page.get("nodes") or ():
        if not isinstance(n, Mapping):
            continue
        for a in n.get("sourceAnchors") or ():
            if isinstance(a, Mapping) and a.get("groundingType") == "verbatim_source":
                return copy.deepcopy(dict(a))
    return None


def synthesize_overview_page(
    split_pages: Sequence[Mapping[str, Any]],
    *,
    title: str = "知识图集总纲鸟瞰",
    aspect_target: str = DEFAULT_ASPECT_TARGET,
    page_id: str = ATLAS_OVERVIEW_PAGE_ID,
) -> dict[str, Any]:
    """Synthesize lightweight Page 0 bird's-eye overview page when P >= 2 (SPEC-02 §4.3 & SPEC-03 §3.3)."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    root_id = re.sub(r"[^A-Za-z0-9_-]", "_", f"ks_{page_id}_r_0000")[:64]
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

    if len(split_pages) >= MAX_TOTAL_PAGES:
        raise ValueError(BUDGET_ERROR)
    topic_pages = list(split_pages)
    jump_node_ids: list[tuple[str, str]] = []

    chinese = bool(re.search(r"[\u3400-\u9fff]", title))

    def paper_label(index: int) -> str:
        number = index + 2  # Paper 1 is the index itself.
        return f"第 {number} 页" if chinese else f"P{number}"

    def overview_subtitle(index: int) -> str:
        span = topic_pages[index].get("pageSpan")
        suffix = f" · p.{span[0]}-{span[1]}" if isinstance(span, (list, tuple)) and len(span) == 2 else ""
        return (paper_label(index) + suffix)[:140]

    if len(topic_pages) <= 5:
        # Case A: 2 <= P <= 5 -> 1 L1 pillar per topic page
        for p_idx, sp in enumerate(topic_pages):
            sp_id = str(sp.get("pageId") or f"p{p_idx + 1}")
            p_node_id = _make_jump_node_id(sp_id)
            jump_node_ids.append((p_node_id, sp_id))

            core_formulas: list[dict[str, Any]] = []
            sub_labels: list[str] = []
            for n in sp.get("nodes") or ():
                if not isinstance(n, Mapping):
                    continue
                if n.get("tier") == "pillar" and len(sub_labels) < 3:
                    lbl = str(n.get("title") or "").strip()
                    if lbl:
                        sub_labels.append(lbl)
                for f in n.get("formulas") or ():
                    if (
                        isinstance(f, Mapping)
                        and f.get("isCoreLaw")
                        and not _is_tall_formula(f)
                        and len(core_formulas) < 1
                    ):
                        core_formulas.append(
                            {
                                "id": f"ov_{p_idx}_{len(core_formulas)}",
                                "latex": str(f.get("latex") or "")[:480],
                                "isCoreLaw": True,
                                "hasTallFraction": False,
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
                "subtitle": overview_subtitle(p_idx),
            }
            if sub_labels:
                p_node["slots"] = {"features": [lbl[:260] for lbl in sub_labels]}
            if core_formulas:
                p_node["formulas"] = core_formulas
            first_anchor = _first_verbatim_anchor(sp)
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
    else:
        # Case B: P > 5 (e.g. 200+ page Atlas producing 6..23 topic pages)
        # Group into G <= 5 L1 part pillars, attaching each topic page as a compact L2 capsule
        n_pages = len(topic_pages)
        num_groups = min(5, max(2, math.ceil(n_pages / 5)))
        base_size, extra = divmod(n_pages, num_groups)
        offset = 0
        # Compact L1/L2 title visual width when many pages so Page 0 zoom remains >= 0.65
        max_l2_cjk = 13.5 if n_pages > 8 else 26.0

        for g_idx in range(num_groups):
            grp_len = base_size + (1 if g_idx < extra else 0)
            grp_pages = topic_pages[offset : offset + grp_len]
            offset += grp_len
            if not grp_pages:
                continue

            spans = [
                sp.get("pageSpan")
                for sp in grp_pages
                if isinstance(sp.get("pageSpan"), (list, tuple)) and len(sp.get("pageSpan")) == 2
            ]
            if spans:
                g_span_lo = min(int(s[0]) for s in spans)
                g_span_hi = max(int(s[1]) for s in spans)
                grp_sub = f"p.{g_span_lo}-{g_span_hi}"
            else:
                grp_sub = f"{len(grp_pages)} 页专题"

            grp_id = f"ks_ov_grp_{g_idx + 1}"[:64]
            grp_title = f"第{g_idx + 1}篇"
            first_sp_title = _compact_capsule_title(
                str(grp_pages[0].get("title") or ""), deck_title=title, max_cjk=16.0
            )
            if first_sp_title:
                grp_title = f"篇{g_idx + 1}·{first_sp_title}"[:32]

            grp_node: dict[str, Any] = {
                "id": grp_id,
                "parentId": root_id,
                "orderIndex": g_idx,
                "tier": "pillar",
                "zoomLevel": "L1",
                "title": grp_title[:140],
                "subtitle": grp_sub[:140],
            }
            # At most 1 short non-tall core formula on the L1 group pillar
            for sp in grp_pages:
                found_f = None
                for n in sp.get("nodes") or ():
                    for f in (n.get("formulas") or ()) if isinstance(n, Mapping) else ():
                        if (
                            isinstance(f, Mapping)
                            and f.get("isCoreLaw")
                            and not _is_tall_formula(f)
                            and len(str(f.get("latex") or "")) <= 48
                        ):
                            found_f = {
                                "id": f"ov_g{g_idx}_f0",
                                "latex": str(f["latex"])[:480],
                                "isCoreLaw": True,
                                "hasTallFraction": False,
                                "clozeable": False,
                                "katexVerified": bool(f.get("katexVerified", False)),
                            }
                            break
                    if found_f:
                        break
                if found_f:
                    grp_node["formulas"] = [found_f]
                    break

            nodes.append(grp_node)
            edges.append(
                {
                    "id": f"e_ov_g_{g_idx}",
                    "source": root_id,
                    "target": grp_id,
                    "kind": "brace_child",
                }
            )

            for local_idx, sp in enumerate(grp_pages):
                global_p_idx = sum(1 for _ in jump_node_ids)
                sp_id = str(sp.get("pageId") or f"p{global_p_idx + 1}")
                c_node_id = _make_jump_node_id(sp_id)
                jump_node_ids.append((c_node_id, sp_id))

                sub_txt = overview_subtitle(global_p_idx)

                raw_t = str(sp.get("title") or f"专题 {global_p_idx + 1}").strip()
                c_node: dict[str, Any] = {
                    "id": c_node_id,
                    "parentId": grp_id,
                    "orderIndex": local_idx,
                    "tier": "concept",
                    "zoomLevel": "L1",
                    "title": _compact_capsule_title(raw_t, deck_title=title, max_cjk=max_l2_cjk),
                    "subtitle": sub_txt[:140],
                }
                first_anchor = _first_verbatim_anchor(sp)
                if first_anchor:
                    c_node["sourceAnchors"] = [first_anchor]
                nodes.append(c_node)
                edges.append(
                    {
                        "id": f"e_ov_gc_{g_idx}_{local_idx}",
                        "source": grp_id,
                        "target": c_node_id,
                        "kind": "brace_child",
                    }
                )

    for idx in range(len(jump_node_ids) - 1):
        src_nid, _ = jump_node_ids[idx]
        tgt_nid, _ = jump_node_ids[idx + 1]
        edges.append(
            {
                "id": f"e_ov_link_{idx}",
                "source": src_nid,
                "target": tgt_nid,
                "kind": "cross_link",
                "conditionLabel": paper_label(idx + 1),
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
            "maxDepth": 3 if len(topic_pages) > 5 else 2,
        },
        "nodes": nodes,
        "edges": edges,
    }
    overview_page["budgetMetrics"] = estimate_page_metrics(overview_page)
    return overview_page


def _merge_two_pages(
    p_a: Mapping[str, Any],
    p_b: Mapping[str, Any],
    merge_idx: int,
) -> dict[str, Any]:
    """Merge *p_b* into a deep copy of *p_a* while preserving Draft 2020-12 invariants."""
    merged = copy.deepcopy(dict(p_a))
    arch = str(merged.get("primaryArchetype") or "brace_taxonomy")

    a_nodes = [n for n in (merged.get("nodes") or []) if isinstance(n, dict)]
    a_root = next((n for n in a_nodes if n.get("tier") == "root"), a_nodes[0] if a_nodes else None)
    a_root_id = str(a_root.get("id") or "") if a_root else ""
    existing_ids = {str(n.get("id") or "") for n in a_nodes}

    b_nodes = [n for n in (p_b.get("nodes") or []) if isinstance(n, dict)]
    b_root = next((n for n in b_nodes if n.get("tier") == "root"), None)
    b_root_id = str(b_root.get("id") or "") if b_root else ""

    # Merge chrono_causal_lane layoutConfig.lanes first so all kept nodes reference valid lanes
    valid_lids: set[str] = set()
    default_lid = "lane_1"
    if arch == "chrono_causal_lane":
        lc_a = merged.get("layoutConfig") if isinstance(merged.get("layoutConfig"), Mapping) else {}
        lc_b = p_b.get("layoutConfig") if isinstance(p_b.get("layoutConfig"), Mapping) else {}
        merged_lanes: list[dict[str, Any]] = []
        seen_lids: set[str] = set()
        for raw_ln in [*(lc_a.get("lanes") or ()), *(lc_b.get("lanes") or ())]:
            if not isinstance(raw_ln, Mapping):
                continue
            lid = str(raw_ln.get("laneId") or "").strip()[:32]
            lbl = str(raw_ln.get("label") or lid).strip()[:64]
            if not lid or not lbl or lid in seen_lids:
                continue
            seen_lids.add(lid)
            ln_obj: dict[str, Any] = {"laneId": lid, "label": lbl}
            if raw_ln.get("timeMarker"):
                ln_obj["timeMarker"] = str(raw_ln["timeMarker"]).strip()[:48]
            merged_lanes.append(ln_obj)
        if not merged_lanes:
            merged_lanes = [{"laneId": "lane_1", "label": "阶段演进", "timeMarker": "主线"}]
        valid_lids = {str(ln["laneId"]) for ln in merged_lanes}
        default_lid = str(merged_lanes[0]["laneId"])
        merged["layoutConfig"] = {
            "direction": str(lc_a.get("direction") or "LR"),
            "lanes": merged_lanes,
        }
        for an in a_nodes:
            if an.get("tier") != "root" and str(an.get("laneId") or "") not in valid_lids:
                an["laneId"] = default_lid

    id_remap: dict[str, str] = {}
    if b_root_id and a_root_id:
        id_remap[b_root_id] = a_root_id

    for node in b_nodes:
        if node.get("tier") == "root":
            continue
        oid = node["id"]
        nid = oid if oid not in existing_ids else _suffix_id(oid, f"_m{merge_idx}", 64)
        id_remap[oid] = _unique_id(nid, existing_ids, 64)
    for bn in b_nodes:
        if bn.get("tier") == "root":
            continue
        bn_copy = copy.deepcopy(bn)
        old_id = str(bn_copy.get("id") or "")
        bn_copy["id"] = id_remap[old_id]
        bn_copy["parentId"] = id_remap.get(bn.get("parentId"), a_root_id)

        if arch == "chrono_causal_lane":
            if str(bn_copy.get("laneId") or "") not in valid_lids:
                bn_copy["laneId"] = default_lid
        a_nodes.append(bn_copy)

    a_edges = [e for e in (merged.get("edges") or []) if isinstance(e, dict)]
    for be in p_b.get("edges") or []:
        if not isinstance(be, Mapping):
            continue
        src = id_remap.get(str(be.get("source") or ""), str(be.get("source") or ""))
        tgt = id_remap.get(str(be.get("target") or ""), str(be.get("target") or ""))
        if src in existing_ids and tgt in existing_ids and src != tgt:
            be_copy = copy.deepcopy(dict(be))
            be_copy["id"] = _suffix_id(str(be_copy.get("id", "e")), f"_m{merge_idx}", 64)
            be_copy["source"] = src
            be_copy["target"] = tgt
            a_edges.append(be_copy)

    if arch == "contrast_matrix":
        for group in copy.deepcopy(p_b["contrastMatrix"]["groups"]):
            group["groupId"] = _suffix_id(group["groupId"], f"_m{merge_idx}")
            for row in group["rows"]:
                if row.get("nodeId") in id_remap:
                    row["nodeId"] = id_remap[row["nodeId"]]
            merged["contrastMatrix"]["groups"].append(group)
    if p_b.get("footerModule"):
        merged["footerModule"] = copy.deepcopy(p_b["footerModule"])

    span_a = p_a.get("pageSpan")
    span_b = p_b.get("pageSpan")
    if (
        isinstance(span_a, (list, tuple))
        and len(span_a) == 2
        and isinstance(span_b, (list, tuple))
        and len(span_b) == 2
    ):
        merged["pageSpan"] = [min(int(span_a[0]), int(span_b[0])), max(int(span_a[1]), int(span_b[1]))]

    merged["title"] = f"{p_a.get('title', '')} · {p_b.get('title', '')}"[:120]
    if a_root is not None:
        a_root["title"] = merged["title"][:140]
    merged["nodes"] = a_nodes
    kept_set = {str(n.get("id") or "") for n in merged["nodes"]}
    merged["edges"] = a_edges
    merged["budgetMetrics"] = estimate_page_metrics(merged)
    return merged


def _repack_brace_pages(
    brace_pages: Sequence[Mapping[str, Any]],
    *,
    target_max_pages: int,
    id_prefix: str = "pg_atlas_c",
) -> list[dict[str, Any]]:
    """Repack contiguous brace_taxonomy pages at pillar granularity to fit <= target_max_pages with zoom >= 0.65."""
    if len(brace_pages) <= target_max_pages or not brace_pages:
        return [copy.deepcopy(dict(p)) for p in brace_pages]

    aspect = str(brace_pages[0].get("aspectTarget") or DEFAULT_ASPECT_TARGET)
    spec = get_aspect_spec(aspect)
    # Effective height cap so estimate_print_zoom >= 0.65 (696 / (1042.7 + 28) = 0.65)
    h_zoom_cap = max(float(spec.height_budget), (spec.paper_safe_height / 0.65) - 28.0 - 4.0)

    pillar_units: list[dict[str, Any]] = []
    for p_idx, page in enumerate(brace_pages):
        root, pillars, children_map = _get_l1_pillars(page)
        if root is None or not pillars:
            continue
        root_id = str(root.get("id") or "")
        nodes_by_id = {str(n.get("id") or ""): n for n in (page.get("nodes") or []) if isinstance(n, Mapping) and n.get("id")}
        edges_list = [e for e in (page.get("edges") or []) if isinstance(e, Mapping)]
        for pil in pillars:
            pid = str(pil.get("id") or "")
            sub_ids = _collect_subtree_ids([pid], children_map)
            sub_nodes = [copy.deepcopy(dict(nodes_by_id[nid])) for nid in sub_ids if nid in nodes_by_id]
            sub_edges = [
                copy.deepcopy(dict(e))
                for e in edges_list
                if str(e.get("source") or "") in sub_ids and str(e.get("target") or "") in sub_ids
            ]
            # Preserve root->pillar edge if present
            rp_edge = next(
                (
                    copy.deepcopy(dict(e))
                    for e in edges_list
                    if str(e.get("source") or "") == root_id and str(e.get("target") or "") == pid
                ),
                None,
            )
            locs = [
                int(a["locator"])
                for n in sub_nodes
                for a in (n.get("sourceAnchors") or ())
                if isinstance(a, Mapping) and isinstance(a.get("locator"), int)
            ]
            if not locs and isinstance(page.get("pageSpan"), (list, tuple)) and len(page["pageSpan"]) == 2:
                locs = [int(page["pageSpan"][0]), int(page["pageSpan"][1])]
            h_pil = estimate_subtree_height(pil, children_map, depth=1)
            pillar_units.append(
                {
                    "pillar_id": pid,
                    "title": str(pil.get("title") or ""),
                    "nodes": sub_nodes,
                    "edges": sub_edges,
                    "rp_edge": rp_edge,
                    "locs": locs,
                    "height": h_pil,
                    "source_page": page,
                    "p_idx": p_idx,
                }
            )

    if len(pillar_units) <= 1:
        return [copy.deepcopy(dict(p)) for p in brace_pages]

    # Greedy bin-pack contiguous pillars into chunks keeping est_h <= h_zoom_cap and count <= 5
    # Prefer balanced chunks so len(chunks) <= target_max_pages
    heights = [float(u["height"]) for u in pillar_units]
    slices = partition_pillars_dp(
        heights,
        h_budget=h_zoom_cap,
        h_chrome=_H_HEADER,
        g0=float(_depth_gap(0)),
        max_fan_out=5,
        min_pages=1,
    )
    if len(slices) > target_max_pages:
        # Force-pack into <= target_max_pages by allowing up to h_zoom_cap per slice cleanly
        slices = []
        cur_start = 0
        while cur_start < len(pillar_units):
            cur_end = cur_start + 1
            cur_h = _H_HEADER + heights[cur_start]
            while cur_end < len(pillar_units) and (cur_end - cur_start) < 5:
                next_h = cur_h + _depth_gap(0) + heights[cur_end]
                if next_h <= h_zoom_cap:
                    cur_h = next_h
                    cur_end += 1
                else:
                    break
            slices.append((cur_start, cur_end))
            cur_start = cur_end

    if len(slices) >= len(brace_pages):
        return [copy.deepcopy(dict(p)) for p in brace_pages]

    repacked: list[dict[str, Any]] = []
    safe_prefix = re.sub(r"[^A-Za-z0-9_-]", "_", id_prefix)[:32] or "pg_atlas_c"
    for s_idx, (s, e) in enumerate(slices):
        group = pillar_units[s:e]
        src_p = group[0]["source_page"]
        new_pid = re.sub(r"[^A-Za-z0-9_-]", "_", f"{safe_prefix}{s_idx + 1}")[:48]
        p_titles = [u["title"] for u in group if u["title"]]
        new_title = (" · ".join(p_titles) or str(src_p.get("title") or f"专题 {s_idx + 1}"))[:120]
        root_id = f"ks_rk_{safe_prefix}_{s_idx + 1}_r"[:64]

        new_nodes: list[dict[str, Any]] = [
            {
                "id": root_id,
                "parentId": None,
                "orderIndex": 0,
                "tier": "root",
                "zoomLevel": "L1",
                "title": new_title[:140],
            }
        ]
        new_edges: list[dict[str, Any]] = []
        seen_nids = {root_id}
        all_locs: list[int] = []

        for u_idx, unit in enumerate(group):
            old_pid = unit["pillar_id"]
            id_map: dict[str, str] = {}
            for un in unit["nodes"]:
                un_copy = copy.deepcopy(un)
                oid = str(un_copy.get("id") or "")
                nid = oid
                if nid in seen_nids:
                    nid = _suffix_id(oid, f"_c{s_idx}_{u_idx}", 64)
                id_map[oid] = nid
                seen_nids.add(nid)
                un_copy["id"] = nid
            for un_idx, un in enumerate(unit["nodes"]):
                un_copy = copy.deepcopy(un)
                oid = str(un.get("id") or "")
                un_copy["id"] = id_map[oid]
                if oid == old_pid:
                    un_copy["parentId"] = root_id
                    un_copy["orderIndex"] = u_idx
                else:
                    un_copy["parentId"] = id_map.get(str(un.get("parentId") or ""), id_map.get(old_pid, root_id))
                new_nodes.append(un_copy)

            new_pid_mapped = id_map.get(old_pid, old_pid)
            rp_edge = copy.deepcopy(unit["rp_edge"]) if unit["rp_edge"] else {
                "id": f"e_rk_{s_idx}_{u_idx}"[:64],
                "source": root_id,
                "target": new_pid_mapped,
                "kind": "brace_child",
            }
            rp_edge["source"] = root_id
            rp_edge["target"] = new_pid_mapped
            rp_edge["id"] = f"e_rk_{s_idx}_{u_idx}_{new_pid_mapped[:8]}"[:64]
            new_edges.append(rp_edge)

            for ue in unit["edges"]:
                ue_c = copy.deepcopy(ue)
                ue_c["id"] = _suffix_id(str(ue_c.get("id", "e")), f"_c{s_idx}_{u_idx}", 64)
                ue_c["source"] = id_map.get(str(ue.get("source") or ""), str(ue.get("source") or ""))
                ue_c["target"] = id_map.get(str(ue.get("target") or ""), str(ue.get("target") or ""))
                if ue_c["source"] in seen_nids and ue_c["target"] in seen_nids:
                    new_edges.append(ue_c)
            all_locs.extend(unit["locs"])

        page_obj: dict[str, Any] = {
            "pageId": new_pid,
            "pageOrder": s_idx,
            "title": new_title,
            "primaryArchetype": "brace_taxonomy",
            "aspectTarget": aspect,
            "layoutConfig": copy.deepcopy(src_p.get("layoutConfig") or {"direction": "LR", "rootOrientation": "vertical_rl", "maxDepth": 3}),
            "nodes": new_nodes,
            "edges": new_edges,
        }
        if all_locs:
            page_obj["pageSpan"] = [min(all_locs), max(all_locs)]
        page_obj["budgetMetrics"] = estimate_page_metrics(page_obj)
        repacked.append(page_obj)

    return repacked


BUDGET_ERROR = "内容超出 24 页或 65% 可读缩放限制，请分册或改用 A3。"


def _fits(page: Mapping[str, Any], metrics: Mapping[str, Any]) -> bool:
    groups = (page.get("contrastMatrix") or {}).get("groups") or []
    return (
        metrics["maxBranchFanOut"] <= 5 and estimate_print_zoom(page, metrics) >= 0.65
        and len(page["nodes"]) <= 120 and len(page.get("edges", [])) <= 200
        and len((page.get("layoutConfig") or {}).get("lanes") or []) <= 6
        and len(groups) <= 4 and all(2 <= len(g["rows"]) <= 12 for g in groups)
    )


def verify_budget(pages: Sequence[dict[str, Any]]) -> None:
    if len(pages) > MAX_TOTAL_PAGES or len({p["pageId"] for p in pages}) != len(pages):
        raise ValueError(BUDGET_ERROR)
    for p in pages:
        metrics = estimate_page_metrics(p)
        if not _fits(p, metrics):
            raise ValueError(f"{p['pageId']}: {BUDGET_ERROR}")
        metrics["splitTriggered"] |= bool((p.get("budgetMetrics") or {}).get("splitTriggered"))
        p["budgetMetrics"] = metrics
def _is_repackable_brace_page(page: Mapping[str, Any]) -> bool:
    return (
        page.get("primaryArchetype") == "brace_taxonomy"
        and not page.get("footerModule")
        and not any(
            n.get("tier") == "root" and n.get("formulas")
            for n in (page.get("nodes") or ())
            if isinstance(n, Mapping)
        )
    )


def _repack_contiguous_brace_runs(
    work: list[dict[str, Any]],
    *,
    max_pages: int,
) -> list[dict[str, Any]]:
    """Repack each contiguous run of >=2 brace_taxonomy pages even in mixed-archetype decks."""
    if len(work) <= max_pages:
        return work

    # Identify contiguous runs of repackable brace_taxonomy pages
    runs: list[tuple[int, int]] = []
    idx = 0
    n = len(work)
    while idx < n:
        if _is_repackable_brace_page(work[idx]):
            end = idx + 1
            while end < n and _is_repackable_brace_page(work[end]):
                end += 1
            if end - idx >= 2:
                runs.append((idx, end))
            idx = end
        else:
            idx += 1

    if not runs:
        return work

    excess = len(work) - max_pages
    total_reducible = sum((e - s - 1) for s, e in runs)
    if total_reducible <= 0:
        return work

    rebuilt: list[dict[str, Any]] = []
    cursor = 0
    remaining_excess = excess
    for r_idx, (s, e) in enumerate(runs):
        if cursor < s:
            rebuilt.extend(work[cursor:s])
        run_pages = work[s:e]
        run_len = len(run_pages)
        if remaining_excess > 0:
            rem_reducible = sum((re_e - re_s - 1) for re_s, re_e in runs[r_idx:])
            share = math.ceil(remaining_excess * (run_len - 1) / max(1, rem_reducible))
            target_len = max(1, run_len - min(run_len - 1, share))
            repacked = _repack_brace_pages(
                run_pages,
                target_max_pages=target_len,
                id_prefix=f"pg_atlas_r{r_idx + 1}_c",
            )
            if len(repacked) < run_len and all(_fits(p, p["budgetMetrics"]) for p in repacked):
                rebuilt.extend(repacked)
                remaining_excess = max(0, remaining_excess - (run_len - len(repacked)))
            else:
                rebuilt.extend(run_pages)
        else:
            rebuilt.extend(run_pages)
        cursor = e

    if cursor < n:
        rebuilt.extend(work[cursor:])
    return rebuilt


def _compact_pages_to_limit(
    pages: list[dict[str, Any]],
    *,
    max_pages: int,
) -> list[dict[str, Any]]:
    """Compact topic pages down to ``<= max_pages`` while preserving zoom >= 0.65 and archetype schemas."""
    work = [copy.deepcopy(dict(p)) for p in pages]
    if len(work) <= max_pages:
        return work

    # First pass: repack contiguous brace_taxonomy runs at pillar granularity
    # (works both for pure brace decks and mixed-archetype full textbooks).
    if all(_is_repackable_brace_page(p) for p in work):
        if sum(len(_get_l1_pillars(p)[1]) for p in work) > 5 * max_pages:
            raise ValueError(BUDGET_ERROR)
        repacked = _repack_brace_pages(work, target_max_pages=max_pages)
        if len(repacked) <= len(work) and all(_fits(p, p["budgetMetrics"]) for p in repacked):
            work = repacked
    else:
        for _ in range(2):
            if len(work) <= max_pages:
                break
            next_work = _repack_contiguous_brace_runs(work, max_pages=max_pages)
            if len(next_work) >= len(work):
                break
            work = next_work

    step = 0
    while len(work) > max_pages and len(work) >= 2:
        step += 1
        best_idx = 0
        best_rank: tuple[float, float] | None = None
        best_merged: dict[str, Any] | None = None

        for i in range(len(work) - 1):
            a, b = work[i], work[i + 1]
            if (a.get("primaryArchetype") != b.get("primaryArchetype")
                    or a.get("aspectTarget") != b.get("aspectTarget")
                    or a.get("footerModule") and b.get("footerModule")
                    or any(n.get("tier") == "root" and n.get("formulas") for n in b["nodes"])):
                continue
            cand = _merge_two_pages(a, b, step * 100 + i)
            cand_m = cand["budgetMetrics"]
            if not _fits(cand, cand_m):
                continue
            rank = (-estimate_print_zoom(cand, cand_m), float(cand_m["estimatedHeightPx"]))
            if best_rank is None or rank < best_rank:
                best_rank = rank
                best_idx = i
                best_merged = cand

        if best_merged is None:
            raise ValueError(BUDGET_ERROR)
        work[best_idx : best_idx + 2] = [best_merged]

    return work


def budget_and_split_pages(
    pages: Sequence[Mapping[str, Any]],
    *,
    synthesize_overview: bool = True,
    overview_page_id: str = ATLAS_OVERVIEW_PAGE_ID,
) -> tuple[list[dict[str, Any]], str | None, bool]:
    """Run Stage 3 Gate 4 across all candidate pages.

    Returns ``(final_pages, atlas_overview_page_id, split_triggered)``.
    """
    topic_input_pages = [
        p
        for p in pages
        if not (isinstance(p, Mapping) and str(p.get("pageId") or "") == overview_page_id)
    ]
    if not topic_input_pages:
        topic_input_pages = list(pages)

    result_pages: list[dict[str, Any]] = []
    any_split = False

    for raw_page in topic_input_pages:
        page = copy.deepcopy(dict(raw_page))
        metrics = estimate_page_metrics(page)
        page["budgetMetrics"] = metrics
        zoom = estimate_print_zoom(page, metrics)

        archetype = str(page.get("primaryArchetype") or "brace_taxonomy")
        spec = get_aspect_spec(page.get("aspectTarget"))
        if len(topic_input_pages) > 1:
            # In multi-page decks, do not split pages that already fit cleanly within zoom/overflow/Cowan bounds
            # solely because of aspectRatio, whitespaceRatio, or leafSlotCount heuristics.
            needs_overflow_split = (
                metrics["overflowRatio"] > 1.12
                or zoom < 0.65
                or metrics["maxBranchFanOut"] > 5
                or (
                    archetype not in {"brace_taxonomy", "axiom_derivation", "contrast_matrix"}
                    and len(page.get("nodes") or ()) > 25
                )
            )
        else:
            needs_overflow_split = bool(metrics["splitTriggered"]) or zoom < 0.65

        needs_overflow_split |= not _fits(page, metrics)
        if archetype == "contrast_matrix":
            groups = page.get("contrastMatrix", {}).get("groups", [])
            if len(topic_input_pages) == 1:
                needs_overflow_split |= len(groups) > 1 or any(len(g["rows"]) > 5 for g in groups)
            else:
                needs_overflow_split |= len(groups) > 4 or any(len(g["rows"]) > 12 for g in groups)
        if not needs_overflow_split:
            result_pages.append(page)
            continue

        if archetype != "brace_taxonomy":
            sub_pages = _split_non_brace_page(page, spec=spec)
            if len(sub_pages) > 1:
                any_split = True
            result_pages.extend(sub_pages)
            continue

        root, pillars, children_map = _get_l1_pillars(page)
        if root is None or not pillars:
            result_pages.append(page)
            continue

        footer_h = _estimate_footer_height(page)
        h_chrome = _H_HEADER + footer_h

        # Step 1: check for single oversized pillars (H(B_i) > 1.12 * H_budget)
        expanded_units: list[dict[str, Any]] = []
        has_oversized = False
        for pillar in pillars:
            h_p = estimate_subtree_height(pillar, children_map, depth=1)
            if (
                (len(children_map.get(pillar["id"], [])) > 5 or h_p > 1.12 * spec.height_budget
                 or h_p > (spec.paper_safe_height / 0.65 - _H_HEADER - 28.0))
                and len(children_map.get(str(pillar.get("id") or ""), [])) > 1
            ):
                has_oversized = True
                expanded_units.extend(
                    _split_oversized_pillar(pillar, children_map, h_budget=spec.height_budget)
                )
            else:
                expanded_units.append(
                    {
                        "pillar": pillar,
                        "child_ids": None,
                        "suffix": "",
                    }
                )

        if not has_oversized and len(pillars) <= 1:
            result_pages.append(page)
            continue

        unit_heights: list[float] = []
        for unit in expanded_units:
            pillar = unit["pillar"]
            if unit["child_ids"] is None:
                unit_heights.append(estimate_subtree_height(pillar, children_map, depth=1))
            else:
                c_nodes = [
                    c for c in children_map.get(str(pillar.get("id") or ""), [])
                    if str(c.get("id") or "") in set(unit["child_ids"])
                ]
                sub_h = sum(estimate_subtree_height(c, children_map, depth=2) for c in c_nodes)
                sub_h += max(0, len(c_nodes) - 1) * _depth_gap(1)
                unit_heights.append(max(estimate_node_self_height(pillar), sub_h))

        min_pages = 2 if (metrics["splitTriggered"] or zoom < 0.65) and len(expanded_units) >= 2 else 1
        slices = partition_pillars_dp(
            unit_heights,
            h_budget=spec.height_budget,
            h_chrome=_H_HEADER,
            g0=float(_depth_gap(0)),
            max_fan_out=5,
            min_pages=min_pages,
        )

        # Two portions of the SAME oversized pillar cannot be recombined onto
        # the same page, while unrelated non-oversized sibling pillars may stay grouped.
        if has_oversized:
            refined: list[tuple[int, int]] = []
            for s, e in slices:
                cur_s = s
                seen_pids: set[str] = set()
                for idx in range(s, e):
                    pid = str(expanded_units[idx]["pillar"].get("id") or "")
                    if pid and pid in seen_pids:
                        refined.append((cur_s, idx))
                        cur_s = idx
                        seen_pids = {pid}
                    elif pid:
                        seen_pids.add(pid)
                if cur_s < e:
                    refined.append((cur_s, e))
            slices = refined
        if len(slices) <= 1 and not has_oversized:
            result_pages.append(page)
            continue

        any_split = True
        base_pid = str(page.get("pageId") or "pg")
        base_title = str(page.get("title") or "专题")

        for s_idx, (start, end) in enumerate(slices):
            selected_ids: set[str] = set()
            slice_titles: list[str] = []
            slice_locs: list[int] = []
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

            for n in page.get("nodes") or ():
                if isinstance(n, Mapping) and str(n.get("id") or "") in selected_ids:
                    for a in n.get("sourceAnchors") or ():
                        if isinstance(a, Mapping) and isinstance(a.get("locator"), int):
                            slice_locs.append(int(a["locator"]))

            sub_pid = _suffix_id(base_pid, f"_p{s_idx + 1}")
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
            if slice_locs:
                sub_page["pageSpan"] = [min(slice_locs), max(slice_locs)]
            sub_metrics = estimate_page_metrics(sub_page)
            sub_metrics["splitTriggered"] = True
            sub_page["budgetMetrics"] = sub_metrics
            result_pages.append(sub_page)

    will_synthesize = synthesize_overview and (any_split or len(topic_input_pages) >= 2) and len(result_pages) >= 2
    max_topic_pages = (MAX_TOTAL_PAGES - 1) if will_synthesize else MAX_TOTAL_PAGES
    if len(result_pages) > max_topic_pages:
        result_pages = _compact_pages_to_limit(result_pages, max_pages=max_topic_pages)

    overview_id: str | None = None
    # Build overview jump IDs and corresponding edges only after all compaction
    # and collision resolution, including duplicate 48-character prefixes.
    used_pages = {overview_page_id}
    for p in result_pages:
        p["pageId"] = _unique_id(p["pageId"], used_pages)
        edge_ids: set[str] = set()
        for edge in p.get("edges", []):
            edge["id"] = _unique_id(edge["id"], edge_ids, 64)
    if synthesize_overview and (any_split or len(topic_input_pages) >= 2) and len(result_pages) >= 2:
        aspect = str(result_pages[0].get("aspectTarget") or DEFAULT_ASPECT_TARGET)
        deck_title = str(topic_input_pages[0].get("title") or "全景知识图集") if topic_input_pages else "全景知识图集"
        ov = synthesize_overview_page(
            result_pages,
            title=f"{deck_title} · 总纲鸟瞰",
            aspect_target=aspect,
            page_id=overview_page_id,
        )
        overview_id = ov["pageId"]
        result_pages = [ov, *result_pages]

    for idx, p in enumerate(result_pages):
        p["pageOrder"] = idx

    verify_budget(result_pages)
    return result_pages, overview_id, any_split
