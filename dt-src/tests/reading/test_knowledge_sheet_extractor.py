"""Tests for 2-stage Map-Reduce Knowledge Sheet Extractor + Stage 3 Four Hard Gates."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import time

from jsonschema import Draft202012Validator
import pytest

from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
from deeptutor.reading.knowledge_sheet_extractor import (
    IncrementalNodeHarvester,
    apply_gate1_katex,
    apply_gate2_provenance,
    apply_gate3_visual_weight,
    build_skeleton_payload,
    extract_knowledge_sheet_deck,
    level1_clean_json_text,
    make_node_id,
    parse_branch_response_level3,
    recover_ascii_control_chars,
    run_stage0_precheck,
    run_stage1_architect,
)
from deeptutor.reading.models import OutlineEntry
from deeptutor.services.path_service import PathService

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "deeptutor" / "reading" / "schemas" / "knowledge_sheet.schema.json"


def _seed_material(tmp_path: Path, material_id: str = "rm_a1b2c3d4e5f6") -> tuple[ReadingStore, Path]:
    PathService.reset_instance()
    root = tmp_path / "reading"
    catalog = ReadingCatalogStore(root)
    catalog.upsert_material(
        content_id="a1b2c3d4e5f60001",
        material_id=material_id,
        filename="physics_mechanics.txt",
        title="高中物理力学精讲",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store = ReadingStore(root)
    units = [
        "第一章 运动的描述\n匀速直线运动：任意相等时间内经过的位移相等。公式 s = v0 t。\n",
        "匀变速直线运动：任意相等时间内速度改变量相等，加速度 a 恒定。位移公式 s = v0 t + 1/2 a t^2。\n"
        "Type1 shift test: f .t/ D 3 - 2t, t ¤ 2.\n",
        "第二章 曲线运动与抛体\n水平抛出的物体仅受恒定重力，轨迹为抛物线。速度偏角正切等于位移偏角正切的 2 倍。\n",
        "第三章 牛顿运动定律与动量\n牛顿第二定律 ΣF = ma。合外力的冲量等于动量的变化量。\n",
    ]
    outline = [
        OutlineEntry(locator=1, title="直线运动", level=1),
        OutlineEntry(locator=1, title="匀速直线运动", level=2),
        OutlineEntry(locator=2, title="匀变速直线运动", level=2),
        OutlineEntry(locator=3, title="曲线运动", level=1),
        OutlineEntry(locator=3, title="平抛运动", level=2),
        OutlineEntry(locator=4, title="牛顿定律与动量", level=1),
    ]
    store.ingest_units(
        material_id,
        filename="physics_mechanics.txt",
        units=units,
        unit="page",
        title="高中物理力学精讲",
        outline=outline,
    )
    db_path = tmp_path / "sessions.sqlite3"
    return store, db_path


def test_stage0_precheck_and_skeleton_first_speed_and_validity(tmp_path: Path) -> None:
    store, db_path = _seed_material(tmp_path)
    mid = "rm_a1b2c3d4e5f6"

    t0 = time.perf_counter()
    stage0 = run_stage0_precheck(store, mid)
    skel = build_skeleton_payload(stage0, deck_id="ksd_skel_001", db_path=db_path)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 300.0
    assert "f(t) = 3 - 2t" in stage0.unit_texts[2]
    assert "t ≠ 2" in stage0.unit_texts[2]
    assert len(stage0.compressed_pages[2]) <= 700

    assert skel["deck_id"] == "ksd_skel_001"
    assert len(skel["pages"]) == 1
    page = skel["pages"][0]
    assert 2 <= len([n for n in page["nodes"] if n["tier"] == "pillar"]) <= 5
    assert "fsrs_heatmap" in skel

    # Skeleton page must satisfy Draft 2020-12 schema when wrapped in minimal deck
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    deck = {
        "schemaVersion": "1.0.0",
        "deckId": "ksd_skel_001",
        "title": "高中物理力学精讲",
        "subjectId": "h_phys",
        "language": "zh",
        "sources": [{"materialId": mid, "role": "textbook", "unitCount": 4}],
        "pages": skel["pages"],
        "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
    }
    errors = list(validator.iter_errors(deck))
    assert not errors, f"Skeleton failed schema: {errors}"


def test_deterministic_node_id_format() -> None:
    nid1 = make_node_id("pg_motion", "concept", "ks_pg_motion_p_1234", "匀变速直线运动", 2)
    nid2 = make_node_id("pg_motion", "concept", "ks_pg_motion_p_1234", "匀变速直线运动", 2)
    assert nid1 == nid2
    assert nid1.startswith("ks_pg_motion_c_")
    assert len(nid1) <= 64


def test_four_level_resilient_streaming_parser() -> None:
    # Level 1: <think> stripping + ASCII control char recovery + sanitize_latex_json_escapes
    corrupted_raw = (
        "<think>Let me analyze the textbook first...</think>\n"
        '{"nodes": ['
        '{"id": "n1", "tier": "concept", "title": "匀变速直线运动", '
        '"formulas": [{"id": "f1", "latex": "\x0crac{1}{2}at^2 + \x09an\x09heta + \x08eta + \x0dho"}], '
        '"conditionBadge": {"conditionLatex": "\\frac{1}{2}\\neq 0", "lines": ["a恒定"]}}'
        '], "edges": []}'
    )
    recovered = recover_ascii_control_chars(corrupted_raw)
    assert "\\\\frac" in recovered
    assert "\\\\tan" in recovered
    assert "\\\\theta" in recovered
    assert "\\\\beta" in recovered
    assert "\\\\rho" in recovered

    cleaned = level1_clean_json_text(corrupted_raw)
    parsed = json.loads(cleaned)
    assert parsed["nodes"][0]["title"] == "匀变速直线运动"
    assert r"\frac{1}{2}at^2" in parsed["nodes"][0]["formulas"][0]["latex"]

    # Level 2: IncrementalNodeHarvester streaming chunk-by-chunk
    stream_payload = (
        '<think>thinking...</think>{"nodes": ['
        '{"id": "n1", "title": "匀速直线运动", "tier": "concept"},'
        '{"id": "n2", "title": "匀变速直线运动", "tier": "concept"},'
        '{"id": "n3", "title": "被截断的尾节点'
    )
    harvester = IncrementalNodeHarvester()
    harvested = []
    for idx in range(0, len(stream_payload), 17):
        harvested.extend(harvester.feed(stream_payload[idx : idx + 17]))
    assert [n["id"] for n in harvested] == ["n1", "n2"]

    # Level 3: parse_branch_response_level3 drops malformed trailing tail lacking id/title
    truncated_tail = (
        '{"nodes": ['
        '{"id": "n1", "title": "匀速直线运动"}, '
        '{"partial": "incomplete without title or id"'
    )
    l3_nodes, _ = parse_branch_response_level3(truncated_tail)
    assert len(l3_nodes) == 1
    assert l3_nodes[0]["id"] == "n1"


@pytest.mark.asyncio
async def test_stage1_architect_clamps_page_span_and_falls_back(tmp_path: Path) -> None:
    store, _ = _seed_material(tmp_path)
    stage0 = run_stage0_precheck(store, "rm_a1b2c3d4e5f6")

    async def bad_llm(*args, **kwargs) -> str:
        return "not json at all"

    plan_fb, _ = await run_stage1_architect(stage0, llm_complete=bad_llm)
    assert len(plan_fb["pages"]) == 1
    assert 1 <= len(plan_fb["pages"][0]["branches"]) <= 5
    for b in plan_fb["pages"][0]["branches"]:
        assert 1 <= b["pageSpan"][0] <= b["pageSpan"][1] <= stage0.unit_count

    async def out_of_bounds_llm(*args, **kwargs) -> str:
        return json.dumps(
            {
                "atlasSplit": False,
                "pages": [
                    {
                        "pageId": "pg_clamp",
                        "title": "力学",
                        "primaryArchetype": "axiom_derivation",
                        "pageSpan": [0, 999],
                        "branches": [
                            {"branchId": "b1", "title": "直线", "pageSpan": [-5, 99], "subConcepts": ["匀速"]}
                        ],
                    }
                ],
            }
        )

    plan_clamped, _ = await run_stage1_architect(stage0, llm_complete=out_of_bounds_llm)
    assert plan_clamped["pages"][0]["pageSpan"] == [1, stage0.unit_count]
    assert plan_clamped["pages"][0]["branches"][0]["pageSpan"] == [1, stage0.unit_count]


def test_stage3_gates_katex_provenance_and_visual_weight(tmp_path: Path) -> None:
    store, _ = _seed_material(tmp_path)
    stage0 = run_stage0_precheck(store, "rm_a1b2c3d4e5f6")
    mid = stage0.material_id

    # Build a deck with:
    # - Gate 1 violations: $\tg\theta ≠ 0$, broken \frac{a}
    # - Gate 2 violations: exact match (p.1), adjacent off-by-one (claims p.2 but quote on p.3), hallucinated quote (p.2), OOB locator (p.99)
    # - Gate 3 violations: 12 isCoreLaw=True formulas on one page + 2 redlines on same L2 concept
    nodes = [
        {"id": "ks_t_r_1", "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "测试"},
        {"id": "ks_t_p_1", "parentId": "ks_t_r_1", "orderIndex": 0, "tier": "pillar", "zoomLevel": "L1", "title": "支柱"},
    ]
    for idx in range(6):
        nodes.append(
            {
                "id": f"ks_t_c_{idx}",
                "parentId": "ks_t_p_1",
                "orderIndex": idx,
                "tier": "concept",
                "zoomLevel": "L1",
                "title": f"概念 {idx}",
                "examTags": ["high_freq"] if idx < 3 else [],
                "formulas": [
                    {"id": f"f_{idx}_a", "latex": r"$\tg\theta ≠ 0$" if idx == 0 else f"x_{idx} = y_{idx}", "isCoreLaw": True},
                    {"id": f"f_{idx}_b", "latex": r"\frac{a}" if idx == 1 else f"z_{idx} = 2", "isCoreLaw": True},
                ],
                "redline": {"label": "红线", "text": f"注意 {idx}"},
                "sourceAnchors": [
                    {
                        "materialId": mid,
                        "locator": 1 if idx == 0 else (2 if idx == 1 else (99 if idx == 2 else 2)),
                        "quote": (
                            "任意相等时间内经过的位移相等"
                            if idx == 0
                            else ("水平抛出的物体仅受恒定重力" if idx == 1 else "完全不存在的幻觉原文内容")
                        ),
                        "groundingType": "verbatim_source",
                    }
                ],
            }
        )
    # Extra child under concept 0 with duplicate redline
    nodes.append(
        {
            "id": "ks_t_l_dup_rl",
            "parentId": "ks_t_c_0",
            "orderIndex": 0,
            "tier": "law",
            "zoomLevel": "L2",
            "title": "子规律",
            "redline": {"label": "红线", "text": "同概念第二条红线应被裁剪"},
        }
    )

    deck = {
        "schemaVersion": "1.0.0",
        "deckId": "ksd_gates_001",
        "title": "测试图集",
        "subjectId": "h_phys",
        "language": "zh",
        "sources": [{"materialId": mid, "role": "textbook", "unitCount": 4}],
        "pages": [
            {
                "pageId": "pg_gates",
                "pageOrder": 0,
                "title": "测试页",
                "primaryArchetype": "brace_taxonomy",
                "aspectTarget": "a4_landscape",
                "nodes": nodes,
                "edges": [],
            }
        ],
        "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
    }

    # Gate 1 (test deterministic fallback mode + real Node KaTeX if available)
    ksum = apply_gate1_katex(deck, use_node_katex=True)
    assert ksum["katexAutoFixed"] >= 1
    f0 = nodes[2]["formulas"][0]
    assert f0["latex"] == r"\tan\theta \neq 0"
    assert f0["katexVerified"] is True
    f_bad = nodes[3]["formulas"][1]
    assert f_bad["katexVerified"] is False
    assert "f_1_b" in ksum["katexFailedIds"]

    # Gate 2
    psum = apply_gate2_provenance(deck, stage0, store)
    # idx 0: exact p.1 -> verbatim_source, locator=1
    a0 = nodes[2]["sourceAnchors"][0]
    assert a0["groundingType"] == "verbatim_source"
    assert a0["locator"] == 1
    assert a0["matchScore"] >= 0.99
    # idx 1: claimed p.2, actually p.3 -> adjacent +-1 corrected to locator=3
    a1 = nodes[3]["sourceAnchors"][0]
    assert a1["groundingType"] == "verbatim_source"
    assert a1["locator"] == 3
    # idx 2 (OOB 99) & idx 3..5 (hallucinated) -> downgraded to ai_synthesis, locator=None
    a2 = nodes[4]["sourceAnchors"][0]
    assert a2["groundingType"] == "ai_synthesis"
    assert a2["locator"] is None
    assert psum["verbatimAnchorCount"] == 2
    assert psum["downgradedToSynthesisCount"] == 4

    # Gate 3
    apply_gate3_visual_weight(deck)
    core_count = sum(
        1
        for n in deck["pages"][0]["nodes"]
        for f in n.get("formulas") or []
        if f.get("isCoreLaw")
    )
    assert core_count <= 8
    # Duplicate redline on child of ks_t_c_0 removed
    assert "redline" not in nodes[-1]


@pytest.mark.asyncio
async def test_end_to_end_extraction_with_level4_micro_retry(tmp_path: Path) -> None:
    store, db_path = _seed_material(tmp_path)
    mid = "rm_a1b2c3d4e5f6"
    events: list[tuple[str, dict]] = []

    async def fake_complete(prompt: str, **kwargs) -> str:
        if "Architect" in kwargs.get("system_prompt", "") or "知识架构师" in kwargs.get("system_prompt", ""):
            return json.dumps(
                {
                    "atlasSplit": False,
                    "pages": [
                        {
                            "pageId": "pg_motion",
                            "title": "运动的性质",
                            "coreThesis": "受力决定运动性质",
                            "primaryArchetype": "brace_taxonomy",
                            "pageSpan": [1, 3],
                            "branches": [
                                {
                                    "branchId": "b_lin",
                                    "title": "直线运动",
                                    "pageSpan": [1, 2],
                                    "subConcepts": ["匀速直线运动", "匀变速直线运动"],
                                },
                                {
                                    "branchId": "b_curv",
                                    "title": "曲线运动",
                                    "pageSpan": [3, 3],
                                    "subConcepts": ["平抛运动"],
                                },
                            ],
                        }
                    ],
                },
                ensure_ascii=False,
            )
        # Level 4 micro-retry for missing "匀变速直线运动"
        return json.dumps(
            {
                "id": "n_miss_accel",
                "tier": "concept",
                "title": "匀变速直线运动",
                "formulas": [{"id": "fa", "latex": r"s = v_0 t + \frac{1}{2}at^2", "isCoreLaw": True}],
                "sourceAnchors": [
                    {
                        "materialId": mid,
                        "locator": 2,
                        "quote": "任意相等时间内速度改变量相等",
                        "groundingType": "verbatim_source",
                    }
                ],
            },
            ensure_ascii=False,
        )

    async def fake_stream(prompt: str, **kwargs):
        if "直线运动" in prompt:
            # Omit "匀变速直线运动" to trigger Level 4 micro-retry
            text = (
                '<think>reasoning...</think>'
                '{"nodes": [{"id": "n_unif", "tier": "concept", "title": "匀速直线运动", '
                '"formulas": [{"id": "f1", "latex": "s = v_0 t", "isCoreLaw": true}], '
                f'"sourceAnchors": [{{"materialId": "{mid}", "locator": 1, "quote": "任意相等时间内经过的位移相等", "groundingType": "verbatim_source"}}]}}'
                '], "edges": []}'
            )
        else:
            text = (
                '{"nodes": [{"id": "n_proj", "tier": "concept", "title": "平抛运动", '
                '"formulas": [{"id": "f2", "latex": "\\\\tan\\\\theta = 2\\\\tan\\\\alpha", "isCoreLaw": true}], '
                f'"sourceAnchors": [{{"materialId": "{mid}", "locator": 3, "quote": "水平抛出的物体仅受恒定重力", "groundingType": "verbatim_source"}}]}}'
                '], "edges": []}'
            )
        for i in range(0, len(text), 40):
            yield text[i : i + 40]
            await asyncio.sleep(0)

    async def collect(ev: str, payload: dict) -> None:
        events.append((ev, payload))

    deck, report, usage, status = await extract_knowledge_sheet_deck(
        store,
        mid,
        deck_id="ksd_e2e_001",
        db_path=db_path,
        llm_complete=fake_complete,
        llm_stream=fake_stream,
        on_event=collect,
        use_node_katex=False,
    )

    assert status == "ready"
    assert deck is not None
    titles = [n["title"] for p in deck["pages"] for n in p["nodes"]]
    assert "匀速直线运动" in titles
    assert "匀变速直线运动" in titles  # Recovered by Level 4 micro-retry!
    assert "平抛运动" in titles

    ev_names = [e[0] for e in events]
    assert ev_names[0] == "skeleton"
    assert "budget_plan" in ev_names
    assert "branch_delta" in ev_names
    assert "verification_report" in ev_names
    assert usage["estimated_completion_tokens"] > 0

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = list(Draft202012Validator(schema).iter_errors(deck))
    assert not errors, f"Extracted deck failed schema check: {errors}"

@pytest.mark.parametrize("title,expected", [
    ("Ethics", "general"), ("Psychology", "general"),
    ("One Dimensional Kinematics", "h_phys"), ("Introduction to Python", "cs"),
    ("运动学", "h_phys"), ("Unrelated", "general"),
])
def test_subject_respects_title_boundaries_and_selection(title, expected):
    from deeptutor.reading.knowledge_sheet_extractor import _infer_subject_id
    assert _infer_subject_id(title, "physics-based attention") == expected
    assert _infer_subject_id(title, "", selected="law") == "law"


def test_truncated_node_with_id_and_invalid_formula_never_harvested():
    raw = '{"nodes":[{"id":"n1","title":"kept"},{"id":"n2","title":"bad","formulas":["x"]},{"id":"n3","title":"trunc'
    assert [n["id"] for n in parse_branch_response_level3(raw)[0]] == ["n1"]
    assert [n["id"] for n in IncrementalNodeHarvester().feed(raw)] == ["n1"]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["empty", "400", "quota", "deadline", "cap", "humanities"])
async def test_provider_budget_and_honest_terminal(tmp_path: Path, mode: str):
    from deeptutor.reading.knowledge_sheet_extractor import GenerationBudget
    store, db_path = _seed_material(tmp_path)
    calls = []

    async def fake(prompt, **kwargs):
        calls.append(prompt)
        if mode in {"400", "quota"}:
            raise ValueError(mode)
        if mode == "deadline":
            await asyncio.sleep(0.15)
        if len(calls) == 1:
            return json.dumps({"pages": [{"title": "Ethics", "branches": [
                {"title": "Ethics", "subConcepts": ["Virtue", "Care", "Justice"], "pageSpan": [1, 2]},
            ]}]})
        if mode == "humanities":
            return json.dumps({"nodes": [{"id": "v", "title": "Virtue", "slots": {"features": ["Habit"]}}]})
        return '{"nodes":[]}'

    deck, report, _, status = await extract_knowledge_sheet_deck(
        store, "rm_a1b2c3d4e5f6", deck_id="ksd_honest", db_path=db_path, llm_complete=fake,
        enable_figures=False, use_node_katex=False, scope={"subject_id": "general"},
        generation_budget=GenerationBudget(max_calls=1 if mode == "cap" else 8,
                                           seconds=0.05 if mode == "deadline" else 10),
    )
    assert len(calls) <= (3 if mode == "humanities" else 2 if mode == "empty" else 1)
    if mode == "humanities":
        assert deck and status == "ready" and deck["subjectId"] == "general"
        assert report["model_nodes"] == 1
    else:
        assert deck is None and status == "error"
        assert report["empty_branches"] == report["fallback_branches"] > 0
        if mode in {"400", "quota"}:
            assert report["provider_failures"] == 1
        if mode in {"quota", "cap", "deadline"}:
            assert report["budget_exhausted"] > 0
