"""Black-box regression cases for page packing, print bounds and atlas links."""

from collections import Counter

import pytest

from deeptutor.reading.sheet_budgeter import (
    ATLAS_OVERVIEW_PAGE_ID,
    budget_and_split_pages,
    estimate_page_metrics,
    estimate_print_zoom,
)
from tests.reading.test_knowledge_sheet_budgeter import _make_dense_pillar


def _chapter(index, *, page_id=None, pillars=4, concepts=3):
    root = f"ks_d_r_{index}"
    title = f"力学专题{index + 1}"
    nodes = [
        {"id": root, "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": title}
    ]
    edges = []
    for k in range(pillars):
        branch, links = _make_dense_pillar(index * 8 + k, root, num_concepts=concepts, with_example=True)
        nodes.extend(branch)
        edges.extend(links)
    return {
        "pageId": page_id or f"pg_d_{index + 1}",
        "pageOrder": index,
        "title": title,
        "primaryArchetype": "brace_taxonomy",
        "aspectTarget": "a4_landscape",
        "pageSpan": [index * 10 + 1, index * 10 + 10],
        "nodes": nodes,
        "edges": edges,
        # Incoming measurements can be stale after edits. Never trust them.
        "budgetMetrics": {"maxBranchFanOut": 1, "estimatedHeightPx": 10},
    }


def _verify_pages(sources, pages):
    assert 2 <= len(pages) <= 24
    assert pages[0]["pageId"] == ATLAS_OVERVIEW_PAGE_ID
    assert [page["pageOrder"] for page in pages] == list(range(len(pages)))
    page_ids = [page["pageId"] for page in pages]
    assert len(set(page_ids)) == len(page_ids)
    assert all(2 <= len(pid) <= 48 for pid in page_ids)
    jumps = [n for n in pages[0]["nodes"] if n["id"].startswith("ks_ov_jump_")]
    assert [n["id"].removeprefix("ks_ov_jump_") for n in jumps] == page_ids[1:]
    for number, node in enumerate(jumps, 2):
        assert node["subtitle"].startswith((f"第 {number} 页", f"P{number}"))
        assert "->" not in node["subtitle"]
    assert all("->" not in edge.get("conditionLabel", "") for edge in pages[0]["edges"])
    for page in pages:
        measured = estimate_page_metrics(page)
        for field in ("maxBranchFanOut", "estimatedHeightPx", "estimatedWidthPx"):
            assert page["budgetMetrics"][field] == measured[field]
        assert estimate_print_zoom(page) >= 0.65
        assert measured["maxBranchFanOut"] <= 5
        assert max(Counter(n["parentId"] for n in page["nodes"]).values()) <= 5
        local = {n["id"] for n in page["nodes"]}
        assert len(local) == len(page["nodes"])
        assert all(n["parentId"] is None or n["parentId"] in local for n in page["nodes"])
        assert all({e["source"], e["target"]} <= local for e in page["edges"])
        assert len({e["id"] for e in page["edges"]}) == len(page["edges"])
    # Topic leaves must survive splits and repacking, with no duplication or truncation.
    def leaves(group):
        return Counter(
            (n["id"], f["id"], f["latex"])
            for page in group
            for n in page["nodes"]
            for f in n.get("formulas", [])
        )

    assert leaves(pages[1:]) == leaves(sources)


def test_atlas_long_id_collision_rewrites_all_jumps_and_preserves_formula_ids():
    # Different IDs sharing 47 characters also collide if only the suffix is reserved.
    sources = [_chapter(i, page_id="pg_" + "x" * 44 + suffix) for i, suffix in enumerate("ab")]
    pages, overview, split = budget_and_split_pages(sources)
    assert split and overview == ATLAS_OVERVIEW_PAGE_ID
    _verify_pages(sources, pages)


def test_fanout_alone_triggers_split_even_when_the_branch_is_short():
    page = _chapter(0, pillars=1, concepts=6)
    for node in page["nodes"]:
        for key in ("conditionBadge", "slots", "microExample", "redline"):
            node.pop(key, None)
    assert estimate_print_zoom(page) >= 0.65
    pages, overview, split = budget_and_split_pages([page])
    assert split and overview == ATLAS_OVERVIEW_PAGE_ID
    _verify_pages([page], pages)


def test_300_page_dense_edition_rejects_infeasible_budget_without_returning_tiny_pages():
    # 30 x 4 x 3 concepts with large fractions and worked examples cannot fit in
    # 23 topic sheets. Even at the minimum allowed A4 scale one pillar is > 1/2 page.
    sources = [_chapter(i) for i in range(30)]
    with pytest.raises(ValueError, match=r"分册|A3|volumes?"):
        budget_and_split_pages(sources)


def test_repack_200_page_edition_checks_all_metrics_after_compaction():
    sources = [_chapter(i, pillars=4, concepts=1) for i in range(20)]
    pages, overview, _ = budget_and_split_pages(sources)
    assert overview == ATLAS_OVERVIEW_PAGE_ID
    _verify_pages(sources, pages)
