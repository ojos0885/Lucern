"""Tests for Knowledge Sheet Page Budgeter & Cowan 4+-1 DP splitter."""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from deeptutor.reading.sheet_budgeter import (
    ASPECT_SPECS,
    budget_and_split_pages,
    estimate_formula_height,
    estimate_node_self_height,
    estimate_page_metrics,
    needs_split,
    partition_pillars_dp,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "deeptutor" / "reading" / "schemas" / "knowledge_sheet.schema.json"
GOLDEN_DECK_PATH = ROOT / "tests" / "fixtures" / "knowledge_sheet" / "golden_deck_v1.json"


def _make_dense_pillar(p_idx: int, root_id: str, *, num_concepts: int = 3, with_example: bool = True):
    pid = f"ks_test_p_{p_idx}"
    nodes = [
        {
            "id": pid,
            "parentId": root_id,
            "orderIndex": p_idx,
            "tier": "pillar",
            "zoomLevel": "L1",
            "title": f"支柱章节 {p_idx + 1}",
        }
    ]
    edges = [{"id": f"e_rp_{p_idx}", "source": root_id, "target": pid, "kind": "brace_child"}]
    for c_idx in range(num_concepts):
        cid = f"ks_test_c_{p_idx}_{c_idx}"
        node = {
            "id": cid,
            "parentId": pid,
            "orderIndex": c_idx,
            "tier": "concept",
            "zoomLevel": "L1",
            "title": f"核心概念 {p_idx + 1}.{c_idx + 1}",
            "conditionBadge": {"lines": ["ΣF ≠ 0", "恒力"], "latex": r"\Sigma F \neq 0", "clozeable": True},
            "slots": {
                "features": [f"特征描述 {p_idx}-{c_idx}：相等时间内变化率恒定"],
                "applications": [f"典型应用 {p_idx}-{c_idx}"],
            },
            "formulas": [
                {
                    "id": f"f_{p_idx}_{c_idx}_1",
                    "latex": r"s = v_0 t + \frac{1}{2}at^2",
                    "isCoreLaw": True,
                    "hasTallFraction": True,
                    "clozeable": True,
                    "katexVerified": True,
                }
            ],
            "redline": {"label": "红线", "text": "适用条件为加速度恒定", "clozeable": True},
        }
        if with_example and c_idx == 0:
            node["microExample"] = {
                "title": "微例题",
                "stem": "初速 2 m/s 匀加速 3 s",
                "solutionSteps": ["代入位移公式计算"],
            }
        nodes.append(node)
        edges.append({"id": f"e_pc_{p_idx}_{c_idx}", "source": pid, "target": cid, "kind": "brace_child"})
    return nodes, edges


def test_formula_and_node_height_estimation() -> None:
    tall = estimate_formula_height({"latex": r"\frac{1}{2}at^2"})
    short = estimate_formula_height({"latex": "s = v_0 t"})
    paired = estimate_formula_height({"latex": "s = v_0 t"}, paired=True)
    assert tall == 42.0
    assert short == 24.0
    assert paired == 24.0 * 0.55

    node_with_fig = {
        "id": "n1",
        "tier": "concept",
        "zoomLevel": "L1",
        "title": "短标题",
        "figureCrop": {"track": "inline_svg_schematic", "caption": "电路简图"},
    }
    assert estimate_node_self_height(node_with_fig) >= 88.0


def test_golden_deck_page_metrics_within_budget() -> None:
    golden = json.loads(GOLDEN_DECK_PATH.read_text(encoding="utf-8"))
    page0 = golden["pages"][0]
    metrics = estimate_page_metrics(page0)
    assert metrics["maxBranchFanOut"] == 3
    assert metrics["estimatedHeightPx"] > 0
    assert 0.0 < metrics["whitespaceRatio"] < 1.0

    # Compact 3-pillar page fits comfortably within A4 landscape budget without triggering split
    compact_page = {
        "pageId": "pg_compact",
        "pageOrder": 0,
        "title": "紧凑三支柱",
        "primaryArchetype": "brace_taxonomy",
        "aspectTarget": "a4_landscape",
        "nodes": [
            {"id": "r0", "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "力学"},
            *_make_dense_pillar(0, "r0", num_concepts=1, with_example=False)[0],
            *_make_dense_pillar(1, "r0", num_concepts=2, with_example=False)[0],
            *_make_dense_pillar(2, "r0", num_concepts=1, with_example=False)[0],
        ],
        "edges": [],
    }
    compact_metrics = estimate_page_metrics(compact_page)
    assert compact_metrics["maxBranchFanOut"] == 3
    assert compact_metrics["overflowRatio"] <= 1.12
    assert compact_metrics["splitTriggered"] is False


def test_cowan_constrained_painters_partition_dp_preserves_order() -> None:
    # SPEC-02 §4.4 benchmark: 8 pillars totaling ~2,540px on A4 landscape (H_budget = 860px)
    heights = [310.0, 320.0, 290.0, 340.0, 310.0, 330.0, 320.0, 320.0]
    slices = partition_pillars_dp(heights, h_budget=860.0, h_chrome=44.0, g0=14.0, max_fan_out=5)
    assert len(slices) >= 3
    # Verify contiguous order preservation and Cowan 1 <= j - i <= 5 constraint
    prev_end = 0
    for s, e in slices:
        assert s == prev_end
        assert 1 <= (e - s) <= 5
        prev_end = e
    assert prev_end == len(heights)


def test_budget_and_split_pages_handles_overflow_and_synthesizes_overview() -> None:
    root_id = "ks_over_r_root"
    nodes = [{"id": root_id, "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "力学全景"}]
    edges = []
    for p_idx in range(7):
        p_nodes, p_edges = _make_dense_pillar(p_idx, root_id, num_concepts=2, with_example=True)
        nodes.extend(p_nodes)
        edges.extend(p_edges)

    over_page = {
        "pageId": "pg_mech_full",
        "pageOrder": 0,
        "title": "高中力学全景",
        "primaryArchetype": "brace_taxonomy",
        "aspectTarget": "a4_landscape",
        "pageSpan": [1, 35],
        "nodes": nodes,
        "edges": edges,
    }
    pre_metrics = estimate_page_metrics(over_page)
    assert pre_metrics["maxBranchFanOut"] == 7
    assert pre_metrics["overflowRatio"] > 1.12
    assert needs_split(over_page, pre_metrics) is True

    split_pages, overview_id, split_triggered = budget_and_split_pages([over_page], synthesize_overview=True)
    assert split_triggered is True
    assert overview_id == "pg_overview"
    assert split_pages[0]["pageId"] == "pg_overview"
    assert len(split_pages) >= 3  # Page 0 overview + >=2 topic pages

    # Every split topic page obeys Cowan <= 5 root children
    for sp in split_pages[1:]:
        root_children = [n for n in sp["nodes"] if n.get("parentId") == root_id]
        assert 1 <= len(root_children) <= 5
        assert sp["budgetMetrics"]["splitTriggered"] is True

    # Validate full deck against Draft 2020-12 JSON Schema
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    deck = {
        "schemaVersion": "1.0.0",
        "deckId": "ksd_budget_test_01",
        "title": "高中力学全景",
        "subjectId": "h_phys",
        "language": "zh",
        "sources": [{"materialId": "rm_a1b2c3d4e5f6", "role": "textbook", "unitCount": 35}],
        "atlasOverviewPageId": overview_id,
        "pages": split_pages,
        "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
    }
    errors = list(validator.iter_errors(deck))
    assert not errors, f"Split deck failed schema check: {errors}"


def test_single_oversized_pillar_sub_splits_on_l2_children() -> None:
    root_id = "ks_big_r_root"
    nodes = [{"id": root_id, "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "电磁学"}]
    edges = []
    p_nodes, p_edges = _make_dense_pillar(0, root_id, num_concepts=6, with_example=True)
    nodes.extend(p_nodes)
    edges.extend(p_edges)

    big_page = {
        "pageId": "pg_em",
        "pageOrder": 0,
        "title": "电磁学专题",
        "primaryArchetype": "brace_taxonomy",
        "aspectTarget": "a4_landscape",
        "pageSpan": [1, 40],
        "nodes": nodes,
        "edges": edges,
    }
    split_pages, overview_id, split_triggered = budget_and_split_pages([big_page], synthesize_overview=True)
    assert split_triggered is True
    assert overview_id == "pg_overview"
    assert len(split_pages) >= 3
    assert ASPECT_SPECS["a4_landscape"].height_budget == 860
