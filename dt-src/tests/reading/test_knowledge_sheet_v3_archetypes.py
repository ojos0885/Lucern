"""Tests for all 6 cognitive archetypes, semantic edge precedence, and OCC expand."""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator
import pytest

from deeptutor.api.routers.reading_knowledge_sheet import StreamKnowledgeSheetRequest
from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
from deeptutor.reading.knowledge_sheet import expand_branch_with_occ, save_deck
from deeptutor.reading.knowledge_sheet_extractor import (
    VALID_ARCHETYPES,
    build_skeleton_payload,
    extract_knowledge_sheet_deck,
    run_stage0_precheck,
)
from deeptutor.reading.models import OutlineEntry
from deeptutor.services.path_service import PathService
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "deeptutor" / "reading" / "schemas" / "knowledge_sheet.schema.json"


def _seed_v3_material(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)

    mid = "rm_a1b2c3d4e509"
    catalog = ReadingCatalogStore()
    catalog.upsert_material(
        content_id="a1b2c3d4e5090001",
        material_id=mid,
        filename="v3_archetypes.txt",
        title="全学科知识图集测试教材",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store = ReadingStore(catalog.root)
    store.ingest_units(
        mid,
        filename="v3_archetypes.txt",
        units=[
            "判断受力状态决定采用牛顿定律或动量守恒：若系统合外力为零，则动量守恒；否则分析能量变化。",
            "铁三角转化网：Fe 与 H+ 反应生成 Fe2+，Fe2+ 被 Cl2 氧化为 Fe3+，Fe3+ 可被 Fe 还原为 Fe2+，Fe3+ 与 SCN- 发生可逆络合平衡生成 [Fe(SCN)]2+。",
            "科学演进史：1687 年牛顿建立经典力学体系，1905 年爱因斯坦提出狭义相对论突破绝对时空。",
        ],
        unit="page",
        title="全学科知识图集测试教材",
        outline=[
            OutlineEntry(locator=1, title="解题决策路由", level=1),
            OutlineEntry(locator=2, title="铁三角转化网", level=1),
            OutlineEntry(locator=3, title="时空观演进", level=1),
        ],
    )
    return store, tmp_path / "sessions.sqlite3", mid


def test_all_6_archetypes_supported_and_skeletons_schema_valid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert VALID_ARCHETYPES == (
        "brace_taxonomy",
        "axiom_derivation",
        "contrast_matrix",
        "decision_router",
        "pathway_web",
        "chrono_causal_lane",
    )
    for arch in ("auto", *VALID_ARCHETYPES):
        req = StreamKnowledgeSheetRequest(preferred_archetype=arch)
        assert req.preferred_archetype == arch

    store, db_path, mid = _seed_v3_material(tmp_path, monkeypatch)
    try:
        stage0 = run_stage0_precheck(store, mid)
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)

        for arch in VALID_ARCHETYPES:
            skel = build_skeleton_payload(
                stage0, deck_id=f"ksd_sk_{arch[:8]}", db_path=db_path, preferred_archetype=arch
            )
            deck = {
                "schemaVersion": "1.0.0",
                "deckId": f"ksd_sk_{arch[:8]}",
                "title": stage0.title,
                "subjectId": stage0.subject_id,
                "language": "zh",
                "sources": [{"materialId": mid, "role": "textbook", "unitCount": 3}],
                "pages": skel["pages"],
                "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
            }
            errors = list(validator.iter_errors(deck))
            assert not errors, f"Skeleton for {arch} failed schema: {errors}"
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


@pytest.mark.asyncio
async def test_extract_and_expand_decision_pathway_chrono_with_semantic_edge_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, db_path, mid = _seed_v3_material(tmp_path, monkeypatch)
    try:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)

        async def fake_complete(prompt: str, **kwargs) -> str:
            if "Page Archetype:" not in prompt and "Material Title:" in prompt:
                return json.dumps(
                    {
                        "atlasSplit": True,
                        "pages": [
                            {
                                "pageId": "pg_dec",
                                "title": "力学解题决策路由",
                                "primaryArchetype": "decision_router",
                                "pageSpan": [1, 1],
                                "branches": [
                                    {"branchId": "b_dec", "title": "合外力判别", "pageSpan": [1, 1], "subConcepts": ["零合外力", "非零合外力"]}
                                ],
                            },
                            {
                                "pageId": "pg_pw",
                                "title": "铁三角反应转化网",
                                "primaryArchetype": "pathway_web",
                                "pageSpan": [2, 2],
                                "branches": [
                                    {"branchId": "b_pw", "title": "铁价态转化", "pageSpan": [2, 2], "subConcepts": ["Fe", "Fe2+", "Fe3+"]}
                                ],
                            },
                            {
                                "pageId": "pg_ch",
                                "title": "时空观演进泳道",
                                "primaryArchetype": "chrono_causal_lane",
                                "pageSpan": [3, 3],
                                "branches": [
                                    {"branchId": "b_ch", "title": "相对论突破", "pageSpan": [3, 3], "subConcepts": ["经典力学", "狭义相对论"]}
                                ],
                            },
                        ],
                    },
                    ensure_ascii=False,
                )
            return '{"nodes": [], "edges": []}'

        async def fake_stream(prompt: str, **kwargs):
            if "Page Archetype: decision_router" in prompt:
                yield json.dumps(
                    {
                        "nodes": [
                            {
                                "id": "n_cond",
                                "tier": "decision",
                                "title": "系统合外力是否为零",
                                "conditionBadge": {"lines": ["ΣF = 0 ?"], "clozeable": True},
                                "sourceAnchors": [{"materialId": mid, "locator": 1, "quote": "系统合外力为零", "groundingType": "verbatim_source"}],
                            },
                            {
                                "id": "n_yes",
                                "parentId": "n_cond",
                                "tier": "law",
                                "title": "零合外力",
                                "formulas": [{"id": "fm_p", "latex": "p_1 + p_2 = p_1' + p_2'", "isCoreLaw": True}],
                                "sourceAnchors": [{"materialId": mid, "locator": 1, "quote": "动量守恒", "groundingType": "verbatim_source"}],
                            },
                            {
                                "id": "n_no",
                                "parentId": "n_cond",
                                "tier": "corollary",
                                "title": "非零合外力",
                                "sourceAnchors": [{"materialId": mid, "locator": 1, "quote": "分析能量变化", "groundingType": "verbatim_source"}],
                            },
                        ],
                        "edges": [
                            {"source": "n_cond", "target": "n_yes", "kind": "decision_yes", "conditionLabel": "是 (ΣF=0)", "clozeable": True},
                            {"source": "n_cond", "target": "n_no", "kind": "decision_no", "conditionLabel": "否 (ΣF≠0)", "clozeable": True},
                        ],
                    },
                    ensure_ascii=False,
                )
            elif "Page Archetype: pathway_web" in prompt:
                yield json.dumps(
                    {
                        "nodes": [
                            {"id": "sp0", "tier": "species", "title": "Fe", "sourceAnchors": [{"materialId": mid, "locator": 2, "quote": "Fe 与 H+ 反应", "groundingType": "verbatim_source"}]},
                            {"id": "sp2", "parentId": "sp0", "tier": "species", "title": "Fe2+", "sourceAnchors": [{"materialId": mid, "locator": 2, "quote": "生成 Fe2+", "groundingType": "verbatim_source"}]},
                            {"id": "sp3", "parentId": "sp2", "tier": "species", "title": "Fe3+", "sourceAnchors": [{"materialId": mid, "locator": 2, "quote": "氧化为 Fe3+", "groundingType": "verbatim_source"}]},
                            {"id": "sp4", "parentId": "sp3", "tier": "species", "title": "[Fe(SCN)]2+", "sourceAnchors": [{"materialId": mid, "locator": 2, "quote": "可逆络合平衡生成 [Fe(SCN)]2+", "groundingType": "verbatim_source"}]},
                        ],
                        "edges": [
                            {"source": "sp0", "target": "sp2", "kind": "transforms", "conditionLabel": "H+", "clozeable": True},
                            {"source": "sp2", "target": "sp3", "kind": "transforms", "conditionLabel": "Cl2", "bidirectional": False},
                            {"source": "sp3", "target": "sp2", "kind": "cross_link", "conditionLabel": "Fe 还原"},
                            {"source": "sp3", "target": "sp4", "kind": "transforms", "conditionLabel": "SCN- 可逆络合", "bidirectional": True},
                        ],
                    },
                    ensure_ascii=False,
                )
            else:
                yield json.dumps(
                    {
                        "nodes": [
                            {"id": "m1", "tier": "milestone", "laneId": "lane_classic", "title": "经典力学", "sourceAnchors": [{"materialId": mid, "locator": 3, "quote": "牛顿建立经典力学体系", "groundingType": "verbatim_source"}]},
                            {"id": "m2", "parentId": "m1", "tier": "milestone", "laneId": "lane_rel", "title": "狭义相对论", "sourceAnchors": [{"materialId": mid, "locator": 3, "quote": "爱因斯坦提出狭义相对论", "groundingType": "verbatim_source"}]},
                        ],
                        "edges": [
                            {"source": "m1", "target": "m2", "kind": "causal_next", "conditionLabel": "突破绝对时空"},
                        ],
                    },
                    ensure_ascii=False,
                )

        deck, report, _, status = await extract_knowledge_sheet_deck(
            store,
            mid,
            deck_id="ksd_v3_all6_01",
            db_path=db_path,
            llm_complete=fake_complete,
            llm_stream=fake_stream,
            use_node_katex=False,
        )
        assert status == "ready"
        assert deck is not None
        assert deck["atlasOverviewPageId"] == "pg_atlas_overview"
        assert report["sympy_verified_count"] == 0

        errors = list(validator.iter_errors(deck))
        assert not errors, f"V3 3-archetype deck failed schema check: {errors}"

        pages_by_id = {p["pageId"]: p for p in deck["pages"]}
        dec_edges = pages_by_id["pg_dec"]["edges"]
        # Semantic edge precedence: decision_yes & decision_no MUST NOT be shadowed by synthetic brace_child!
        assert any(e["kind"] == "decision_yes" and e.get("clozeable") is True for e in dec_edges)
        assert any(e["kind"] == "decision_no" for e in dec_edges)

        pw_page = pages_by_id["pg_pw"]
        assert pw_page["layoutConfig"]["elkAlgorithm"] == "layered"
        # One-way Cl2 oxidation must NOT be bidirectional, while reversible SCN- complexation IS bidirectional
        cl2_edges = [e for e in pw_page["edges"] if "Cl2" in str(e.get("conditionLabel") or "")]
        assert cl2_edges and all(not e.get("bidirectional") for e in cl2_edges)
        assert any(
            e["kind"] == "transforms"
            and e.get("bidirectional") is True
            and "SCN" in str(e.get("conditionLabel") or "")
            for e in pw_page["edges"]
        )

        ch_page = pages_by_id["pg_ch"]
        assert len(ch_page["layoutConfig"]["lanes"]) >= 1
        assert any(e["kind"] == "causal_next" for e in ch_page["edges"])

        # Save and test deterministic expand_branch_with_occ across all 3 new archetypes + sympy check
        save_deck(store, mid, deck, workspace_id="default", status="ready")
        cur_rev = 1
        for pid, expected_kind in (("pg_dec", "decision_branch"), ("pg_pw", "transforms"), ("pg_ch", "causal_next")):
            target_n = next(n for n in pages_by_id[pid]["nodes"] if n["tier"] != "root")
            exp = await expand_branch_with_occ(
                store,
                db_path,
                mid,
                "ksd_v3_all6_01",
                page_id=pid,
                target_node_id=target_n["id"],
                instruction="补充拓展节点 2 * 3 = 6",
                depth_delta=1,
                include_examples=True,
                client_ai_rev=cur_rev,
                use_node_katex=False,
            )
            cur_rev = exp["new_ai_rev"]
            assert any(op["op"] == "upsert_edge" and op["edge"]["kind"] == expected_kind for op in exp["ops"])
            assert not list(validator.iter_errors(exp["deck"]))
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


def test_all_6_archetypes_one_unit_zero_outline_and_degenerate_finalize(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.reading.knowledge_sheet_extractor import _finalize_archetype_page_fields

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        mid = "rm_f00000000011"
        catalog = ReadingCatalogStore()
        catalog.upsert_material(
            content_id="f1" * 8,
            material_id=mid,
            filename="single.txt",
            title="单页无目录材料",
            source_kind=SourceKind.FILE,
            status="ready",
        )
        store = ReadingStore(catalog.root)
        store.ingest_units(
            mid,
            filename="single.txt",
            units=["牛顿第二定律 F = ma 是经典力学核心定律。"],
            unit="page",
            title="单页无目录材料",
            outline=[],
        )
        stage0 = run_stage0_precheck(store, mid, enable_pdfium_layout=False)
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)

        for arch in VALID_ARCHETYPES:
            skel = build_skeleton_payload(
                stage0, deck_id=f"ksd_1u_{arch[:6]}", db_path=tmp_path / "s.sqlite3", preferred_archetype=arch
            )
            deck = {
                "schemaVersion": "1.0.0",
                "deckId": f"ksd_1u_{arch[:6]}",
                "title": stage0.title,
                "subjectId": stage0.subject_id,
                "language": "zh",
                "sources": [{"materialId": mid, "role": "textbook", "unitCount": 1}],
                "pages": skel["pages"],
                "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
            }
            errors = list(validator.iter_errors(deck))
            assert not errors, f"1-unit 0-outline skeleton for {arch} failed schema: {errors}"

        # Degenerate _finalize_archetype_page_fields boundary cases
        degenerate_pages = [
            {
                "pageId": "pg_ch_empty",
                "pageOrder": 0,
                "title": "无泳道",
                "primaryArchetype": "chrono_causal_lane",
                "aspectTarget": "a4_landscape",
                "layoutConfig": {"direction": "LR", "lanes": []},
                "nodes": [
                    {"id": "r0", "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "Root"},
                    {"id": "m1", "parentId": "r0", "orderIndex": 0, "tier": "concept", "zoomLevel": "L1", "title": "M1"},
                ],
                "edges": [],
            },
            {
                "pageId": "pg_ax_missing",
                "pageOrder": 0,
                "title": "缺失中心公理",
                "primaryArchetype": "axiom_derivation",
                "aspectTarget": "a4_landscape",
                "layoutConfig": {"direction": "BIDIRECTIONAL_Y"},
                "nodes": [
                    {"id": "r0", "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "Root"},
                    {"id": "n1", "parentId": "r0", "orderIndex": 0, "tier": "concept", "zoomLevel": "L1", "title": "C1"},
                ],
                "edges": [],
            },
            {
                "pageId": "pg_pw_cycle",
                "pageOrder": 0,
                "title": "环形网",
                "primaryArchetype": "pathway_web",
                "aspectTarget": "a4_landscape",
                "nodes": [
                    {"id": "r0", "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "Root"},
                    {"id": "s1", "parentId": "r0", "orderIndex": 0, "tier": "species", "zoomLevel": "L1", "title": "A"},
                    {"id": "s2", "parentId": "r0", "orderIndex": 1, "tier": "species", "zoomLevel": "L1", "title": "B"},
                ],
                "edges": [
                    {"id": "e1", "source": "s1", "target": "s2", "kind": "transforms"},
                    {"id": "e2", "source": "s2", "target": "s1", "kind": "transforms"},
                ],
            },
        ]
        for dp in degenerate_pages:
            _finalize_archetype_page_fields(dp, stage0=stage0)
            deck = {
                "schemaVersion": "1.0.0",
                "deckId": f"ksd_deg_{dp['pageId']}",
                "title": dp["title"],
                "subjectId": "general",
                "language": "zh",
                "sources": [{"materialId": mid, "role": "textbook", "unitCount": 1}],
                "pages": [dp],
                "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
            }
            errors = list(validator.iter_errors(deck))
            assert not errors, f"Degenerate finalize {dp['pageId']} failed schema: {errors}"
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()
