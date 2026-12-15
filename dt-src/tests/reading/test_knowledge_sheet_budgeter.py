"""Tests for Knowledge Sheet Page Budgeter & Cowan 4+-1 DP splitter."""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from deeptutor.reading.sheet_budgeter import (
    ASPECT_SPECS,
    ATLAS_OVERVIEW_PAGE_ID,
    budget_and_split_pages,
    estimate_formula_height,
    estimate_node_self_height,
    estimate_page_metrics,
    estimate_print_zoom,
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
    assert overview_id == "pg_atlas_overview"
    assert split_pages[0]["pageId"] == "pg_atlas_overview"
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
    assert overview_id == "pg_atlas_overview"
    assert len(split_pages) >= 3
    assert ASPECT_SPECS["a4_landscape"].height_budget == 860


def test_210_page_atlas_stress_and_page0_compaction() -> None:
    """210-page textbook stress: multi-chapter extraction/budgeter -> Page 0 + topic pages <= 24, zoom >= 0.65."""
    import time
    from deeptutor.reading.knowledge_sheet_extractor import (
        Stage0Context,
        _fallback_architect_plan,
    )

    units = {i: f"第 {i} 页：核心定律 F_{i} = m a_{i} 与关键推论。" for i in range(1, 211)}
    outline = [
        {"index": ch, "title": f"第 {ch + 1} 章 核心专题", "level": 1, "locator": ch * 10 + 1}
        for ch in range(21)
    ]
    stage0 = Stage0Context(
        material_id="rm_210_stress_01",
        title="大学物理上下册精要（210页）",
        subject_id="h_phys",
        language="zh",
        unit_count=210,
        material_revision=1,
        source_sha256="a1b2c3d4e5f60001",
        outline=outline,
        target_locators=list(range(1, 211)),
        unit_texts=units,
        compressed_pages={k: v for k, v in units.items()},
        anomalies={},
        is_pdf=False,
        raw_path=None,
    )

    t0 = time.perf_counter()
    plan = _fallback_architect_plan(stage0)
    assert plan["atlasSplit"] is True
    assert 4 <= len(plan["pages"]) <= 23

    # Build dense candidate pages from plan (10+ pages -> exercises Case B grouping on Page 0)
    candidate_pages = []
    for p_idx, p_plan in enumerate(plan["pages"]):
        r_id = f"ks_210_r_{p_idx}"
        nodes = [
            {
                "id": r_id,
                "parentId": None,
                "orderIndex": 0,
                "tier": "root",
                "zoomLevel": "L1",
                "title": p_plan["title"],
            }
        ]
        edges = []
        for b_idx, br in enumerate(p_plan["branches"]):
            p_nodes, p_edges = _make_dense_pillar(
                p_idx * 10 + b_idx, r_id, num_concepts=2, with_example=True
            )
            nodes.extend(p_nodes)
            edges.extend(p_edges)
        candidate_pages.append(
            {
                "pageId": p_plan["pageId"],
                "pageOrder": p_idx,
                "title": p_plan["title"],
                "primaryArchetype": "brace_taxonomy",
                "aspectTarget": "a4_landscape",
                "pageSpan": p_plan["pageSpan"],
                "nodes": nodes,
                "edges": edges,
            }
        )

    final_pages, overview_id, _ = budget_and_split_pages(candidate_pages, synthesize_overview=True)
    elapsed = time.perf_counter() - t0

    assert elapsed < 3.0, f"210-page budget split took too long: {elapsed:.2f}s"
    assert overview_id == ATLAS_OVERVIEW_PAGE_ID
    assert final_pages[0]["pageId"] == ATLAS_OVERVIEW_PAGE_ID
    assert final_pages[0]["pageOrder"] == 0
    assert 2 <= len(final_pages) <= 24

    # Page 0 zoom >= 0.65 & Cowan fan-out <= 5 & jump metadata present
    ov_page = final_pages[0]
    assert estimate_print_zoom(ov_page) >= 0.65
    ov_root_id = ov_page["nodes"][0]["id"]
    ov_l1 = [n for n in ov_page["nodes"] if n.get("parentId") == ov_root_id]
    assert 1 <= len(ov_l1) <= 5
    jump_nodes = [n for n in ov_page["nodes"] if str(n.get("id", "")).startswith("ks_ov_jump_")]
    assert len(jump_nodes) == len(final_pages) - 1

    # Every topic page has 1 <= L1 pillars <= 5 and zoom >= 0.65
    for tp in final_pages[1:]:
        tp_root = next(n for n in tp["nodes"] if n.get("tier") == "root")
        tp_pillars = [n for n in tp["nodes"] if n.get("parentId") == tp_root["id"]]
        assert 1 <= len(tp_pillars) <= 5
        assert estimate_print_zoom(tp) >= 0.65

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    deck = {
        "schemaVersion": "1.0.0",
        "deckId": "ksd_210_stress_01",
        "title": "大学物理210页图集",
        "subjectId": "h_phys",
        "language": "zh",
        "sources": [{"materialId": "rm_210_stress_01", "role": "textbook", "unitCount": 210}],
        "atlasOverviewPageId": overview_id,
        "pages": final_pages,
        "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
    }
    errors = list(Draft202012Validator(schema).iter_errors(deck))
    assert not errors, f"210-page deck failed Draft 2020-12 validation: {errors}"


def test_archetype_aware_budgeter_and_non_brace_splitting() -> None:
    # 1. Compact pathway_web with 4 species nodes should NOT trigger false aspect-ratio split
    pw_compact = {
        "pageId": "pg_pw_ok",
        "pageOrder": 0,
        "title": "铁三角转化网",
        "primaryArchetype": "pathway_web",
        "aspectTarget": "a4_landscape",
        "layoutConfig": {"direction": "LR", "elkAlgorithm": "layered"},
        "nodes": [
            {"id": "r_pw", "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "铁三角"},
            {"id": "sp_fe", "parentId": "r_pw", "orderIndex": 0, "tier": "species", "zoomLevel": "L1", "title": "Fe"},
            {"id": "sp_fe2", "parentId": "r_pw", "orderIndex": 1, "tier": "species", "zoomLevel": "L1", "title": "Fe2+"},
            {"id": "sp_fe3", "parentId": "r_pw", "orderIndex": 2, "tier": "species", "zoomLevel": "L1", "title": "Fe3+"},
        ],
        "edges": [
            {"id": "e1", "source": "sp_fe", "target": "sp_fe2", "kind": "transforms", "conditionLabel": "H+"},
            {"id": "e2", "source": "sp_fe2", "target": "sp_fe3", "kind": "transforms", "conditionLabel": "Cl2"},
        ],
    }
    pw_m = estimate_page_metrics(pw_compact)
    assert pw_m["splitTriggered"] is False
    assert estimate_print_zoom(pw_compact, pw_m) >= 0.65

    # 2. Oversized chrono_causal_lane with 16 milestones (8 per lane -> zoom < 0.65) splits and keeps valid layoutConfig.lanes
    lanes = [
        {"laneId": "lane_1", "label": "经典力学", "timeMarker": "17世纪"},
        {"laneId": "lane_2", "label": "相对论", "timeMarker": "20世纪"},
    ]
    c_nodes = [
        {"id": "r_ch", "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "时空观演进"}
    ]
    c_edges = []
    for i in range(16):
        nid = f"ms_{i}"
        lid = "lane_1" if i < 8 else "lane_2"
        c_nodes.append(
            {
                "id": nid,
                "parentId": "r_ch",
                "orderIndex": i,
                "tier": "milestone",
                "zoomLevel": "L1",
                "laneId": lid,
                "title": f"里程碑 {i + 1}",
                "slots": {"features": [f"核心突破 {i + 1}"]},
            }
        )
        if i > 0 and i != 8:
            c_edges.append({"id": f"ec_{i}", "source": f"ms_{i - 1}", "target": nid, "kind": "causal_next"})

    oversized_chrono = {
        "pageId": "pg_chrono_big",
        "pageOrder": 0,
        "title": "物理学时空观演进",
        "primaryArchetype": "chrono_causal_lane",
        "aspectTarget": "a4_landscape",
        "layoutConfig": {"direction": "LR", "lanes": lanes},
        "nodes": c_nodes,
        "edges": c_edges,
    }
    split_pages, ov_id, triggered = budget_and_split_pages([oversized_chrono], synthesize_overview=True)
    assert triggered is True
    assert ov_id == ATLAS_OVERVIEW_PAGE_ID
    assert len(split_pages) >= 3
    for tp in split_pages[1:]:
        assert tp["primaryArchetype"] == "chrono_causal_lane"
        assert len(tp["layoutConfig"]["lanes"]) >= 1
        valid_lids = {ln["laneId"] for ln in tp["layoutConfig"]["lanes"]}
        for n in tp["nodes"]:
            if n.get("tier") != "root":
                assert n.get("laneId") in valid_lids
        assert estimate_print_zoom(tp) >= 0.65


def test_30_dense_brace_pages_and_heterogeneous_chrono_compaction_preserve_zoom_and_schema() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)

    # 1. 30 dense 2-pillar brace_taxonomy pages -> compacted to <= 24 pages with zoom >= 0.65 on every page
    dense_pages = []
    for p_idx in range(30):
        r_id = f"ks_d30_r_{p_idx}"
        nodes = [
            {
                "id": r_id,
                "parentId": None,
                "orderIndex": 0,
                "tier": "root",
                "zoomLevel": "L1",
                "title": f"专题页 {p_idx + 1}",
            }
        ]
        edges = []
        for b_idx in range(2):
            pn, pe = _make_dense_pillar(p_idx * 2 + b_idx, r_id, num_concepts=2, with_example=False)
            nodes.extend(pn)
            edges.extend(pe)
        dense_pages.append(
            {
                "pageId": f"pg_d30_{p_idx + 1}",
                "pageOrder": p_idx,
                "title": f"专题页 {p_idx + 1}",
                "primaryArchetype": "brace_taxonomy",
                "aspectTarget": "a4_landscape",
                "pageSpan": [p_idx * 4 + 1, p_idx * 4 + 4],
                "nodes": nodes,
                "edges": edges,
            }
        )

    final_pages, ov_id, _ = budget_and_split_pages(dense_pages, synthesize_overview=True)
    assert ov_id == ATLAS_OVERVIEW_PAGE_ID
    assert len(final_pages) <= 24
    for p in final_pages:
        assert estimate_print_zoom(p) >= 0.65, f"Page {p['pageId']} fell below 0.65 zoom: {estimate_print_zoom(p)}"
        if p["pageId"] != ATLAS_OVERVIEW_PAGE_ID:
            r_id = next(n["id"] for n in p["nodes"] if n.get("tier") == "root")
            assert 1 <= len([n for n in p["nodes"] if n.get("parentId") == r_id]) <= 5

    deck_brace = {
        "schemaVersion": "1.0.0",
        "deckId": "ksd_compact_30_01",
        "title": "30页密集压缩测试",
        "subjectId": "h_phys",
        "language": "zh",
        "sources": [{"materialId": "rm_a1b2c3d4e5f6", "role": "textbook", "unitCount": 120}],
        "atlasOverviewPageId": ov_id,
        "pages": final_pages,
        "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
    }
    assert not list(validator.iter_errors(deck_brace))

    # 2. 26 chrono_causal_lane pages with distinct laneIds -> compaction merges lanes (<=6) & keeps node.laneId valid
    chrono_pages = [
        {
            "pageId": f"pg_ch_{i + 1}",
            "pageOrder": i,
            "title": f"演化阶段 {i + 1}",
            "primaryArchetype": "chrono_causal_lane",
            "aspectTarget": "a4_landscape",
            "pageSpan": [i + 1, i + 1],
            "layoutConfig": {
                "direction": "LR",
                "lanes": [{"laneId": f"lane_{i + 1}", "label": f"泳道 {i + 1}", "timeMarker": f"T{i + 1}"}],
            },
            "nodes": [
                {"id": f"r_ch_{i}", "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": f"阶段 {i + 1}"},
                {"id": f"m_ch_{i}", "parentId": f"r_ch_{i}", "orderIndex": 0, "tier": "milestone", "zoomLevel": "L1", "laneId": f"lane_{i + 1}", "title": f"里程碑 {i + 1}"},
            ],
            "edges": [],
        }
        for i in range(26)
    ]
    ch_final, ch_ov, _ = budget_and_split_pages(chrono_pages, synthesize_overview=True)
    assert ch_ov == ATLAS_OVERVIEW_PAGE_ID
    assert len(ch_final) <= 24
    for tp in ch_final[1:]:
        lanes = tp["layoutConfig"]["lanes"]
        assert 1 <= len(lanes) <= 6
        valid_lids = {ln["laneId"] for ln in lanes}
        for n in tp["nodes"]:
            if n.get("tier") != "root":
                assert n.get("laneId") in valid_lids

    deck_ch = {
        "schemaVersion": "1.0.0",
        "deckId": "ksd_compact_ch_01",
        "title": "异构泳道压缩测试",
        "subjectId": "history",
        "language": "zh",
        "sources": [{"materialId": "rm_a1b2c3d4e5f6", "role": "textbook", "unitCount": 26}],
        "atlasOverviewPageId": ch_ov,
        "pages": ch_final,
        "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
    }
    assert not list(validator.iter_errors(deck_ch))


def test_300_page_mixed_archetype_budgeter_stress_and_jump_integrity() -> None:
    from deeptutor.reading.knowledge_sheet_extractor import (
        Stage0Context,
        VALID_ARCHETYPES,
        _fallback_architect_plan,
    )

    units = {i: f"第 {i} 页：内容摘要 F_{i} = m a_{i}" for i in range(1, 301)}
    outline = [{"index": ch, "title": f"第 {ch + 1} 章", "level": 1, "locator": ch * 8 + 1} for ch in range(35)]
    s0 = Stage0Context(
        material_id="rm_300_mixed_01",
        title="300页混合原型压测教材",
        subject_id="h_phys",
        language="zh",
        unit_count=300,
        material_revision=1,
        source_sha256="a1b2c3d4e5f60002",
        outline=outline,
        target_locators=list(range(1, 301)),
        unit_texts=units,
        compressed_pages=units,
        anomalies={},
        is_pdf=False,
        raw_path=None,
    )
    plan = _fallback_architect_plan(s0)
    cand_pages = []
    for p_idx, p_plan in enumerate(plan["pages"]):
        arch = VALID_ARCHETYPES[p_idx % len(VALID_ARCHETYPES)]
        r_id = f"ks_300_r_{p_idx}"
        nodes = [{"id": r_id, "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": p_plan["title"]}]
        edges = []
        extra = {}
        if arch == "brace_taxonomy":
            for b_idx, _ in enumerate(p_plan["branches"]):
                pn, pe = _make_dense_pillar(p_idx * 10 + b_idx, r_id, num_concepts=1, with_example=False)
                nodes.extend(pn)
                edges.extend(pe)
        elif arch == "axiom_derivation":
            cid = f"ax_{p_idx}"
            nodes.append({"id": cid, "parentId": r_id, "orderIndex": 0, "tier": "axiom", "axisPosition": "center", "zoomLevel": "L1", "title": f"公理{p_idx}"})
            extra["layoutConfig"] = {"direction": "BIDIRECTIONAL_Y", "centerAxiomNodeId": cid}
        elif arch == "contrast_matrix":
            nodes.append({"id": f"cm1_{p_idx}", "parentId": r_id, "orderIndex": 0, "tier": "concept", "zoomLevel": "L1", "title": "A"})
            nodes.append({"id": f"cm2_{p_idx}", "parentId": r_id, "orderIndex": 1, "tier": "concept", "zoomLevel": "L1", "title": "B"})
            extra["contrastMatrix"] = {
                "groups": [{
                    "groupId": f"g_{p_idx}",
                    "title": f"对照{p_idx}",
                    "columns": [{"key": "a", "label": "条件"}, {"key": "b", "label": "结论"}],
                    "rows": [
                        {"rowId": "r1", "nodeId": f"cm1_{p_idx}", "itemLabel": "A", "cells": {"a": "x", "b": "y"}},
                        {"rowId": "r2", "nodeId": f"cm2_{p_idx}", "itemLabel": "B", "cells": {"a": "u", "b": "v"}},
                    ],
                }]
            }
        elif arch == "decision_router":
            nodes.append({"id": f"d0_{p_idx}", "parentId": r_id, "orderIndex": 0, "tier": "decision", "zoomLevel": "L1", "title": "判别"})
            extra["layoutConfig"] = {"direction": "TB", "maxDepth": 4}
        elif arch == "pathway_web":
            nodes.append({"id": f"pw_{p_idx}", "parentId": r_id, "orderIndex": 0, "tier": "species", "zoomLevel": "L1", "title": "Fe"})
            extra["layoutConfig"] = {"direction": "LR", "elkAlgorithm": "layered"}
        else:
            nodes.append({"id": f"ch_{p_idx}", "parentId": r_id, "orderIndex": 0, "tier": "milestone", "laneId": "lane_1", "zoomLevel": "L1", "title": "节点"})
            extra["layoutConfig"] = {"direction": "LR", "lanes": [{"laneId": "lane_1", "label": "主线"}]}

        cand_pages.append({
            "pageId": p_plan["pageId"],
            "pageOrder": p_idx,
            "title": p_plan["title"],
            "primaryArchetype": arch,
            "aspectTarget": "a4_landscape",
            "pageSpan": p_plan["pageSpan"],
            "nodes": nodes,
            "edges": edges,
            **extra,
        })

    final_pages, ov_id, _ = budget_and_split_pages(cand_pages, synthesize_overview=True)
    assert len(final_pages) <= 24
    assert ov_id == ATLAS_OVERVIEW_PAGE_ID
    assert final_pages[0]["pageId"] == ATLAS_OVERVIEW_PAGE_ID
    assert final_pages[0]["pageOrder"] == 0

    page_ids = {p["pageId"] for p in final_pages}
    for jn in final_pages[0]["nodes"]:
        nid = str(jn.get("id") or "")
        if nid.startswith("ks_ov_jump_"):
            assert nid[len("ks_ov_jump_"):] in page_ids

    for p in final_pages:
        assert estimate_print_zoom(p) >= 0.65
        root = next(n for n in p["nodes"] if n.get("tier") == "root")
        l1 = [n for n in p["nodes"] if n.get("parentId") == root["id"]]
        assert 1 <= len(l1) <= 5

def test_overview_uses_print_numbers_and_separate_navigation_ids():
    from deeptutor.reading.sheet_budgeter import synthesize_overview_page

    pages = [{"pageId": f"pg_unit_{i}", "title": "Topic", "pageSpan": [1 + 2*i, 2 + 2*i]} for i in range(6)]
    for size in (2, 6):
        for title, label in (("总纲", "第 2 页"), ("Atlas", "P2")):
            overview = synthesize_overview_page(pages[:size], title=title)
            jumps = [node for node in overview["nodes"] if node["id"].startswith("ks_ov_jump_")]
            assert jumps[0]["subtitle"] == label + " · p.1-2"
            assert jumps[-1]["id"] == f"ks_ov_jump_pg_unit_{size - 1}"
            assert all("pg_" not in e.get("conditionLabel", "") for e in overview["edges"])


def test_mixed_14_chapter_full_textbook_repacks_without_page_id_collisions_or_drops() -> None:
    """14-chapter mixed-archetype textbook (brace runs + contrast_matrix + pathway_web) fits <= 24 on A3 with unique IDs."""
    pages = []
    for ch in range(14):
        pid = f"pg_ch_{ch + 1}"
        r_id = f"r_{pid}"
        if ch in (5, 8):
            nodes = [{"id": r_id, "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": f"第{ch + 1}章 对照"}]
            rows = []
            for r_i in range(9):
                nid = f"cm_{ch}_{r_i}"
                nodes.append({"id": nid, "parentId": r_id, "orderIndex": r_i, "tier": "concept", "zoomLevel": "L1", "title": f"条目{r_i + 1}"})
                rows.append({"rowId": f"row_{r_i}", "nodeId": nid, "itemLabel": f"条目{r_i + 1}", "cells": {"k": "判据", "v": "结论"}})
            pages.append({
                "pageId": pid,
                "pageOrder": ch,
                "title": f"第{ch + 1}章 统计对照",
                "primaryArchetype": "contrast_matrix",
                "aspectTarget": "a3_poster",
                "pageSpan": [ch * 25 + 1, (ch + 1) * 25],
                "nodes": nodes,
                "edges": [],
                "contrastMatrix": {
                    "groups": [{
                        "groupId": f"grp_{ch}",
                        "title": "分布对比",
                        "columns": [{"key": "k", "label": "条件"}, {"key": "v", "label": "结论"}],
                        "rows": rows,
                    }]
                },
            })
        elif ch == 12:
            nodes = [{"id": r_id, "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "马尔可夫链"}]
            edges = []
            for s_i in range(8):
                nid = f"pw_{s_i}"
                nodes.append({
                    "id": nid,
                    "parentId": r_id,
                    "orderIndex": s_i,
                    "tier": "species",
                    "zoomLevel": "L1",
                    "title": f"状态{s_i + 1}",
                    "slots": {"features": ["性质1", "性质2", "性质3"], "laws": ["转移律"], "applications": ["应用"]},
                })
                if s_i > 0:
                    edges.append({"id": f"e_pw_{s_i}", "source": f"pw_{s_i - 1}", "target": nid, "kind": "transforms"})
            pages.append({
                "pageId": pid,
                "pageOrder": ch,
                "title": "马尔可夫链",
                "primaryArchetype": "pathway_web",
                "aspectTarget": "a3_poster",
                "pageSpan": [301, 325],
                "layoutConfig": {"direction": "LR", "elkAlgorithm": "layered"},
                "nodes": nodes,
                "edges": edges,
            })
        else:
            nodes = [{"id": r_id, "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": f"第{ch + 1}章"}]
            edges = []
            for b_i in range(3):
                pn, pe = _make_dense_pillar(ch * 10 + b_i, r_id, num_concepts=3, with_example=False)
                nodes.extend(pn)
                edges.extend(pe)
            pages.append({
                "pageId": pid,
                "pageOrder": ch,
                "title": f"第{ch + 1}章 核心概念",
                "primaryArchetype": "brace_taxonomy",
                "aspectTarget": "a3_poster",
                "pageSpan": [ch * 25 + 1, (ch + 1) * 25],
                "nodes": nodes,
                "edges": edges,
            })

    final_pages, ov_id, _ = budget_and_split_pages(pages, synthesize_overview=True)
    assert ov_id == ATLAS_OVERVIEW_PAGE_ID
    assert 2 <= len(final_pages) <= 24
    page_ids = [p["pageId"] for p in final_pages]
    assert len(page_ids) == len(set(page_ids)), f"Duplicate pageIds: {page_ids}"
    # Contrast matrix and pathway_web pages that already fit must NOT be needlessly shattered
    assert any(p["pageId"] == "pg_ch_6" and p["primaryArchetype"] == "contrast_matrix" for p in final_pages)
    assert any(p["pageId"] == "pg_ch_9" and p["primaryArchetype"] == "contrast_matrix" for p in final_pages)
    assert any(p["pageId"] == "pg_ch_13" and p["primaryArchetype"] == "pathway_web" for p in final_pages)
    # Chapter 14 must survive
    assert any((p.get("pageSpan") or [0, 0])[1] >= 350 for p in final_pages[1:])
    for p in final_pages:
        assert estimate_print_zoom(p) >= 0.65

