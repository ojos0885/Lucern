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


def _seed_140p_linalg_with_frontmatter(tmp_path: Path) -> tuple[ReadingStore, Path, str]:
    store = ReadingStore(tmp_path / "reading_140p")
    mid = "11a1914000010001"
    units: list[str] = []
    for p in range(1, 141):
        if p <= 10:
            units.append(
                f"第 {p} 页 前言与使用说明：本书面向考研数学一二三卷种阅读路线与常用符号表说明。"
            )
        else:
            ch = min(8, ((p - 11) // 16) + 1)
            units.append(
                f"第 {p} 页 第{ch}章 线性代数核心定理：设矩阵 A 为 n 阶实对称矩阵，存在正交矩阵 Q 使得 "
                f"$Q^T A Q = \\Lambda$。数学一还要求 n 维向量空间的基变换与坐标变换公式，以及过渡矩阵的可逆性证明。"
            )

    outline = [
        OutlineEntry(locator=1, title="前言", level=1),
        OutlineEntry(locator=2, title="致谢", level=1),
        OutlineEntry(locator=3, title="目录", level=1),
        OutlineEntry(locator=4, title="使用说明", level=1),
        OutlineEntry(locator=5, title="考研三卷种阅读路线", level=2),
        OutlineEntry(locator=6, title="数学一二三卷种差异", level=2),
        OutlineEntry(locator=8, title="常用符号表与缩略语", level=1),
        OutlineEntry(locator=10, title="版权页", level=1),
        OutlineEntry(locator=11, title="第一章 行列式", level=1),
        OutlineEntry(locator=14, title="1.1 行列式定义与性质", level=2),
        OutlineEntry(locator=19, title="1.2 展开定理与克莱姆法则", level=2),
        OutlineEntry(locator=27, title="第二章 矩阵及其运算", level=1),
        OutlineEntry(locator=31, title="2.1 矩阵乘法与逆矩阵", level=2),
        OutlineEntry(locator=38, title="2.2 初等变换与分块矩阵", level=2),
        OutlineEntry(locator=43, title="第三章 矩阵的秩与线性方程组", level=1),
        OutlineEntry(locator=48, title="3.1 矩阵的秩", level=2),
        OutlineEntry(locator=54, title="3.2 齐次与非齐次方程组解的结构", level=2),
        OutlineEntry(locator=59, title="第四章 向量组的线性相关性", level=1),
        OutlineEntry(locator=64, title="4.1 线性表出与极大无关组", level=2),
        OutlineEntry(locator=70, title="4.2 向量空间与基变换", level=2),
        OutlineEntry(locator=75, title="第五章 相似矩阵与二次型", level=1),
        OutlineEntry(locator=80, title="5.1 特征值与特征向量", level=2),
        OutlineEntry(locator=86, title="5.2 实对称矩阵正交对角化", level=2),
        OutlineEntry(locator=91, title="第六章 二次型与正定性", level=1),
        OutlineEntry(locator=107, title="第七章 线性空间与线性变换", level=1),
        OutlineEntry(locator=123, title="第八章 考前综合专题", level=1),
    ]
    store.ingest_units(
        mid,
        filename="线性代数复习讲义.pdf",
        units=units,
        unit="page",
        title="线性代数复习讲义",
        outline=outline,
    )
    db_path = tmp_path / "sessions_140p.db"
    db_path.write_bytes(b"")
    return store, db_path, mid


def test_front_matter_classifier_skips_preface_and_preserves_body_headings() -> None:
    from deeptutor.reading.knowledge_sheet_extractor import is_front_matter_title

    should_skip = [
        "前言",
        "再版前言",
        "出版前言",
        "本书前言",
        "序",
        "自序",
        "译者序",
        "推荐序",
        "致谢",
        "致读者",
        "写给读者",
        "目录",
        "使用说明",
        "考研三卷种阅读路线",
        "符号表",
        "常用符号说明",
        "符号约定",
        "符号与记号",
        "缩略语",
        "版权页",
        "第0章 前言",
        "Preface",
        "Author's Preface",
        "Second Edition Preface",
        "Foreword",
        "Acknowledgments",
        "Table of Contents",
        "Brief Table of Contents",
        "List of Notation",
        "Summary of Notation",
        "How to Use This Book",
    ]
    for title in should_skip:
        assert is_front_matter_title(title) is True, f"expected front-matter: {title}"

    should_keep = [
        "第一章 行列式",
        "第二章 矩阵及其运算",
        "第0章 预备知识",
        "Chapter 0: Preliminaries",
        "时间序列分析",
        "目录树与B+树索引",
        "符号积分与有理函数积分",
        "有序集合与偏序关系",
        "Chapter 1 Linear Equations",
        "1.2 Notation and Definitions",
    ]
    for title in should_keep:
        assert is_front_matter_title(title) is False, f"false-positive front-matter: {title}"


def test_140p_linalg_skips_frontmatter_and_auto_focuses_current_body_chapter(tmp_path: Path) -> None:
    from deeptutor.reading.knowledge_sheet_extractor import (
        _fallback_architect_plan,
        _normalize_architect_plan,
        run_stage0_precheck,
    )

    store, _, mid = _seed_140p_linalg_with_frontmatter(tmp_path)

    # 1) Default full mode (no locator) skips all 8 front-matter entries (including nested L2 under 使用说明)
    ctx_full = run_stage0_precheck(store, mid, scope={"mode": "full"}, eager_all_pages=False)
    assert ctx_full.skipped_front_matter_count == 8
    assert ctx_full.target_locators[0] == 11
    assert ctx_full.target_locators[-1] == 140
    assert all("前言" not in row["title"] and "符号表" not in row["title"] and "阅读路线" not in row["title"] for row in ctx_full.outline)

    fb_full = _fallback_architect_plan(ctx_full, preferred_archetype="brace_taxonomy")
    # Fallback must pack 3..5 branches/page (not explode into 12 front-matter pages)
    assert len(fb_full["pages"]) <= 3
    for pg in fb_full["pages"]:
        assert pg["pageSpan"][0] >= 11
        for br in pg["branches"]:
            assert br["pageSpan"][0] >= 11
            assert "前言" not in br["title"] and "符号" not in br["title"]

    # 2) LLM architect hallucinating front-matter pages/branches gets stripped when include_front_matter=False
    hallucinated = {
        "pages": [
            {
                "pageId": "pg_fm",
                "title": "前言与考研卷种阅读路线",
                "pageSpan": [1, 10],
                "branches": [
                    {"branchId": "b_fm1", "title": "前言", "pageSpan": [1, 4], "subConcepts": ["背景"]},
                    {"branchId": "b_fm2", "title": "符号表", "pageSpan": [8, 9], "subConcepts": ["记号"]},
                ],
            },
            {
                "pageId": "pg_ch1",
                "title": "第一章 行列式",
                "pageSpan": [11, 26],
                "branches": [
                    {"branchId": "b_c1", "title": "行列式定义", "pageSpan": [11, 18], "subConcepts": ["逆序数"]},
                ],
            },
        ]
    }
    norm = _normalize_architect_plan(hallucinated, ctx_full, preferred_archetype="auto")
    assert len(norm["pages"]) == 1
    assert norm["pages"][0]["title"] == "第一章 行列式"
    assert norm["pages"][0]["pageSpan"][0] >= 11

    # 3) Large book (>30p) with current_locator=64 and implicit scope auto-focuses Chapter 4 (p.59..74)
    ctx_loc64 = run_stage0_precheck(
        store,
        mid,
        scope={"mode": "full"},
        current_locator=64,
        explicit_scope=False,
        eager_all_pages=False,
    )
    assert ctx_loc64.resolved_scope.get("resolved_from") == "current_chapter"
    assert (ctx_loc64.target_locators[0], ctx_loc64.target_locators[-1]) == (59, 74)
    fb_ch4 = _fallback_architect_plan(ctx_loc64, preferred_archetype="auto")
    assert len(fb_ch4["pages"]) == 1
    assert fb_ch4["pages"][0]["pageSpan"] == [59, 74]
    # Single-chapter fallback promotes L2 sections into branches
    br_titles = [b["title"] for b in fb_ch4["pages"][0]["branches"]]
    assert any("线性表出" in t for t in br_titles)
    assert any("向量空间" in t for t in br_titles)

    # 4) Large book (>30p) with current_locator=3 (on Preface!) auto-focuses Chapter 1 (p.11..26), never Preface
    ctx_loc3 = run_stage0_precheck(
        store,
        mid,
        scope={"mode": "full"},
        current_locator=3,
        explicit_scope=False,
        eager_all_pages=False,
    )
    assert ctx_loc3.resolved_scope.get("resolved_from") == "current_chapter"
    assert (ctx_loc3.target_locators[0], ctx_loc3.target_locators[-1]) == (11, 26)
    assert any("第一章 行列式" in row["title"] for row in ctx_loc3.outline)

    # 5) Explicit include_front_matter=True and explicit pages=[1, 10] allow front-matter override
    ctx_with_fm = run_stage0_precheck(
        store,
        mid,
        scope={"mode": "full", "include_front_matter": True},
        explicit_scope=True,
        eager_all_pages=False,
    )
    assert ctx_with_fm.skipped_front_matter_count == 0
    assert (ctx_with_fm.target_locators[0], ctx_with_fm.target_locators[-1]) == (1, 140)
    assert any(row["title"] == "前言" for row in ctx_with_fm.outline)

    ctx_pages_fm = run_stage0_precheck(
        store,
        mid,
        scope={"mode": "pages", "page_range": [1, 8]},
        explicit_scope=True,
        eager_all_pages=False,
    )
    assert ctx_pages_fm.include_front_matter is True
    assert (ctx_pages_fm.target_locators[0], ctx_pages_fm.target_locators[-1]) == (1, 8)


def test_safe_truncate_text_never_cuts_mid_sentence_or_splits_latex() -> None:
    from deeptutor.reading.knowledge_sheet_extractor import safe_truncate_text

    # Reproduces the exact v1.2.6 screenshot bug ("数学一还要求 n")
    sample = (
        "本章涵盖二次型化标准形与正定性判别，数二要求配方法与正交变换法。"
        "数学一还要求 n 维向量空间的基变换与坐标变换公式 $y = P^{-1}x$。"
    )
    truncated = safe_truncate_text(sample, 45)
    assert truncated.endswith("。")
    assert "数学一还要求 n" not in truncated
    assert truncated.count("$") % 2 == 0

    # LaTeX formula boundary must never leave an unclosed single '$' or '$$' or slice inside $...$
    math_sample = "关键性质：实对称矩阵必可正交对角化且满足 $Q^T A Q = \\Lambda$，不同特征值的特征向量正交。"
    math_cut = safe_truncate_text(math_sample, 34)
    assert math_cut.count("$") % 2 == 0
    assert not math_cut.endswith("$")

    # Tight CJK text around inline math containing spaces/commas must not be sliced mid-formula
    tight_math = "设$f(x, y) = x^2 + y^2$在闭区间连续且可导并满足条件"
    tight_cut = safe_truncate_text(tight_math, 28)
    assert tight_cut == "设$f(x, y) = x^2 + y^2$在闭区间连续"
    assert tight_cut.count("$") == 2

    # Early inline math (<8 chars offset) and display $$...$$ must never leak unclosed delimiters
    early_math = safe_truncate_text("满足条件 $A^T A = I$，其中 $A$ 为正交矩阵", 10)
    assert early_math == "满足条件"
    assert "$" not in early_math

    display_math = safe_truncate_text("若 $A = B$ 且 $$x + y = z$$ 成立则证明如下内容", 21)
    assert display_math == "若 $A = B$ 且"
    assert display_math.count("$$") == 0 and display_math.count("$") == 2


def test_resolve_effective_scope_unwraps_single_document_root_title_wrapper() -> None:
    from deeptutor.reading.knowledge_sheet_extractor import resolve_effective_scope

    wrapped_outline = [
        {"locator": 1, "title": "线性代数考研与竞赛复习册", "level": 1},
        {"locator": 3, "title": "前言", "level": 2},
        {"locator": 4, "title": "致谢", "level": 2},
        {"locator": 5, "title": "使用说明", "level": 2},
        {"locator": 8, "title": "符号表", "level": 2},
        {"locator": 11, "title": "第一章 行列式", "level": 2},
        {"locator": 27, "title": "第二章 矩阵", "level": 2},
        {"locator": 59, "title": "第四章 向量组", "level": 2},
        {"locator": 75, "title": "第五章 特征值与相似", "level": 2},
    ]

    locs_full, _, _, skipped_full = resolve_effective_scope(140, wrapped_outline, {"mode": "full"})
    assert (locs_full[0], locs_full[-1]) == (11, 140)
    assert skipped_full == 4

    locs_cur, res_cur, _, _ = resolve_effective_scope(
        140,
        wrapped_outline,
        {"mode": "full"},
        current_locator=64,
        explicit_scope=False,
    )
    assert (locs_cur[0], locs_cur[-1]) == (59, 74)
    assert res_cur.get("resolved_title") == "第四章 向量组"


def test_front_matter_classifier_handles_prefixed_and_compound_titles(tmp_path: Path) -> None:
    from deeptutor.reading.knowledge_sheet_extractor import (
        _normalize_architect_plan,
        is_front_matter_title,
        run_stage0_precheck,
    )

    prefixed_and_compound = [
        "线性代数考研与竞赛复习册 · 前言",
        "线性代数考研与竞赛复习册 · 致谢",
        "线性代数考研与竞赛复习册 · 目录",
        "线性代数考研与竞赛复习册 · 前言 · 前言 (1/2)",
        "线性代数考研与竞赛复习册 · 符号表",
        "篇1·前言",
        "前言与致谢",
        "前言、致谢与凡例",
        "线性代数复习册 — 前言与致谢",
        "Linear Algebra Review: Preface",
        "Linear Algebra - Acknowledgments",
        "Linear Algebra / Table of Contents",
        "Linear Algebra | Notation",
        "Preface and Acknowledgments",
        "Table of Contents and List of Figures",
        "Preface, Acknowledgments, and Notation",
    ]
    for title in prefixed_and_compound:
        assert is_front_matter_title(title) is True, f"expected front-matter: {title}"

    body_headings = [
        "第一章 行列式 · 排列与逆序",
        "排列与逆序",
        "序列极限",
        "高等数学 · 序列极限",
        "高等数学 · 符号积分",
        "线性代数复习册 · 第一章 行列式",
        "Chapter 1: Preface to Matrix Algebra",
        "File-Contents",
        "数据结构 · 目录树与B+树索引",
        "操作系统：文件系统与目录",
    ]
    for title in body_headings:
        assert is_front_matter_title(title) is False, f"false-positive front-matter: {title}"

    # Verify _normalize_architect_plan blocks book-prefixed & compound front-matter pages/branches
    store, _, mid = _seed_140p_linalg_with_frontmatter(tmp_path)
    ctx_full = run_stage0_precheck(store, mid, scope={"mode": "full"}, eager_all_pages=False)
    hallucinated = {
        "pages": [
            {
                "pageId": "pg_prefixed_fm1",
                "title": "线性代数考研与竞赛复习册 · 前言",
                "pageSpan": [1, 3],
                "branches": [
                    {"branchId": "b1", "title": "篇1·前言", "pageSpan": [1, 3], "subConcepts": ["背景"]},
                ],
            },
            {
                "pageId": "pg_prefixed_fm2",
                "title": "Linear Algebra Review: Preface",
                "pageSpan": [3, 5],
                "branches": [
                    {"branchId": "b2", "title": "Linear Algebra - Acknowledgments", "pageSpan": [3, 5], "subConcepts": ["致谢"]},
                ],
            },
            {
                "pageId": "pg_body_mixed",
                "title": "第一章 行列式 · 排列与逆序",
                "pageSpan": [11, 26],
                "branches": [
                    {"branchId": "b_bad", "title": "线性代数考研与竞赛复习册 · 目录", "pageSpan": [11, 12], "subConcepts": ["目录"]},
                    {"branchId": "b_bad2", "title": "前言与致谢", "pageSpan": [11, 12], "subConcepts": ["致谢"]},
                    {"branchId": "b_ok", "title": "排列与逆序", "pageSpan": [11, 18], "subConcepts": ["逆序数"]},
                ],
            },
        ]
    }
    norm = _normalize_architect_plan(hallucinated, ctx_full, preferred_archetype="auto")
    assert len(norm["pages"]) == 1
    assert norm["pages"][0]["title"] == "第一章 行列式 · 排列与逆序"
    assert [b["title"] for b in norm["pages"][0]["branches"]] == ["排列与逆序"]


def test_document_root_wrapped_outline_preserves_hierarchy_in_skeleton_and_fallback(tmp_path: Path) -> None:
    from deeptutor.reading.knowledge_sheet_extractor import (
        _fallback_architect_plan,
        _select_fast_preload_locators,
        build_skeleton_payload,
        run_stage0_precheck,
    )

    store = ReadingStore(tmp_path / "reading_wrapped")
    mid = "11a1914099990001"
    units = [
        f"第 {p} 页 线性代数核心定理与计算：矩阵秩与线性方程组解空间结构。"
        for p in range(1, 141)
    ]
    outline = [
        OutlineEntry(locator=1, title="线性代数考研与竞赛复习册", level=1),
        OutlineEntry(locator=3, title="前言", level=2),
        OutlineEntry(locator=4, title="致谢", level=2),
        OutlineEntry(locator=5, title="目录", level=2),
        OutlineEntry(locator=11, title="第一章 行列式", level=2),
        OutlineEntry(locator=12, title="1.1 行列式定义", level=3),
        OutlineEntry(locator=18, title="1.2 展开定理", level=3),
        OutlineEntry(locator=24, title="1.3 克莱姆法则", level=3),
        OutlineEntry(locator=31, title="第二章 矩阵", level=2),
        OutlineEntry(locator=32, title="2.1 矩阵运算", level=3),
        OutlineEntry(locator=42, title="2.2 初等变换", level=3),
        OutlineEntry(locator=55, title="第三章 向量组", level=2),
        OutlineEntry(locator=56, title="3.1 线性相关性", level=3),
        OutlineEntry(locator=68, title="3.2 基变换", level=3),
        OutlineEntry(locator=81, title="第四章 特征值与二次型", level=2),
        OutlineEntry(locator=82, title="4.1 特征值与特征向量", level=3),
        OutlineEntry(locator=100, title="4.2 实对称矩阵与二次型", level=3),
    ]
    store.ingest_units(
        mid,
        filename="线性代数考研与竞赛复习册.pdf",
        units=units,
        unit="page",
        title="线性代数考研与竞赛复习册",
        outline=outline,
    )
    db_path = tmp_path / "wrapped_sessions.db"
    db_path.write_bytes(b"")

    # 1) Full-book mode: stage0.outline has min_level == 2 (no L1). Skeleton & fallback must stay at L2 chapters,
    #    never flattening L2 + L3 into sibling branches.
    ctx_full = run_stage0_precheck(store, mid, scope={"mode": "full"}, eager_all_pages=False)
    assert all(e["level"] >= 2 for e in ctx_full.outline)
    skel_full = build_skeleton_payload(ctx_full, deck_id="ksd_wrap_full", db_path=db_path)
    skel_pillars = [n["title"] for n in skel_full["pages"][0]["nodes"] if n["tier"] == "pillar"]
    assert skel_pillars == [
        "第一章 行列式",
        "第二章 矩阵",
        "第三章 向量组",
        "第四章 特征值与二次型",
    ]
    fb_full = _fallback_architect_plan(ctx_full, preferred_archetype="brace_taxonomy")
    assert len(fb_full["pages"]) == 1
    assert [b["title"] for b in fb_full["pages"][0]["branches"]] == [
        "第一章 行列式",
        "第二章 矩阵",
        "第三章 向量组",
        "第四章 特征值与二次型",
    ]
    assert "1.1 行列式定义" in fb_full["pages"][0]["branches"][0]["subConcepts"]
    assert "2.1 矩阵运算" in fb_full["pages"][0]["branches"][1]["subConcepts"]

    preload = _select_fast_preload_locators(ctx_full.target_locators, ctx_full.outline)
    assert {11, 31, 55, 81}.issubset(set(preload))

    # 2) Single-chapter mode (current_locator=15 -> Chapter 1 p.11..30):
    #    Must promote cleanly to L3 sections without keeping a degenerate 1-page L2 Chapter 1 header branch.
    ctx_ch1 = run_stage0_precheck(
        store,
        mid,
        scope={"mode": "full"},
        current_locator=15,
        explicit_scope=False,
        eager_all_pages=False,
    )
    assert (ctx_ch1.target_locators[0], ctx_ch1.target_locators[-1]) == (11, 30)
    skel_ch1 = build_skeleton_payload(ctx_ch1, deck_id="ksd_wrap_ch1", db_path=db_path)
    ch1_pillars = [n["title"] for n in skel_ch1["pages"][0]["nodes"] if n["tier"] == "pillar"]
    assert ch1_pillars == ["1.1 行列式定义", "1.2 展开定理", "1.3 克莱姆法则"]

    fb_ch1 = _fallback_architect_plan(ctx_ch1, preferred_archetype="brace_taxonomy")
    assert len(fb_ch1["pages"]) == 1
    assert [b["title"] for b in fb_ch1["pages"][0]["branches"]] == [
        "1.1 行列式定义",
        "1.2 展开定理",
        "1.3 克莱姆法则",
    ]
    assert all(b["pageSpan"][1] > b["pageSpan"][0] for b in fb_ch1["pages"][0]["branches"])


def test_safe_truncate_prefers_clause_punctuation_over_spaces_and_protects_display_fields(tmp_path: Path) -> None:
    from deeptutor.reading.knowledge_sheet_extractor import (
        Stage0Context,
        _finalize_archetype_page_fields,
        build_skeleton_payload,
        curate_single_branch,
        safe_truncate_text,
    )

    # Chinese PDF paragraph containing stray spaces around numbers/variables and no period in window:
    # Must cut at the Chinese comma BEFORE "数学一还要求 n", never at the space after "n".
    pdf_clause = (
        "各卷线性代数 在卷面中均约占 20%，不能据此保证某一具体题型每年出现，"
        "数学一还要求 n 维向量空间的基变换与坐标变换公式"
    )
    cut = safe_truncate_text(pdf_clause, 46)
    assert cut == "各卷线性代数 在卷面中均约占 20%，不能据此保证某一具体题型每年出现"
    assert "数学一还要求" not in cut

    # When no clause punctuation exists in the window, fall back cleanly to whitespace boundary (English prose).
    en_prose = "Every real symmetric matrix admits an orthogonal diagonalization over real numbers"
    assert safe_truncate_text(en_prose, 48) == "Every real symmetric matrix admits an orthogonal"
    assert safe_truncate_text(en_prose, 52) == "Every real symmetric matrix admits an orthogonal"

    # Numeric comma (1,000) must not be treated as a clause break.
    num_text = "实验共采集样本 1,000 组并完成线性回归分析模型评估与交叉验证"
    num_cut = safe_truncate_text(num_text, 20)
    assert "1,000" in num_cut

    # Skeleton without outline uses safe_truncate_text instead of hard txt[0][:36]
    stage0 = Stage0Context(
        material_id="rm_trunc_display",
        title="线性代数核心精讲",
        subject_id="u_linalg",
        language="zh",
        unit_count=1,
        material_revision=1,
        source_sha256="a" * 16,
        outline=[],
        target_locators=[1],
        unit_texts={1: pdf_clause},
        compressed_pages={1: "各卷线性代数 在卷面中均约占 20%，数学一还要求 n 维向量空间基变换与坐标变换公式"},
        anomalies={},
        is_pdf=False,
        raw_path=None,
    )
    db_path = tmp_path / "trunc_display.db"
    db_path.write_bytes(b"")
    skel = build_skeleton_payload(stage0, deck_id="ksd_trunc_01", db_path=db_path)
    pillar_title = skel["pages"][0]["nodes"][1]["title"]
    assert pillar_title == "各卷线性代数 在卷面中均约占 20%"
    assert "数学一还要求 n" not in pillar_title

    # _finalize_archetype_page_fields uses safe_truncate_text for contrast_matrix itemLabel
    long_node_title = (
        "正交对角化判据：任意实对称矩阵必存在正交矩阵使之对角化，不同特征值对应特征向量正交，"
        "并且满足 $Q^T A Q = \\Lambda$ 成立条件"
    )
    cm_page = {
        "pageId": "pg_cm",
        "title": "矩阵对角化对比",
        "primaryArchetype": "contrast_matrix",
        "nodes": [
            {"id": "n_r", "tier": "root", "title": "矩阵对角化"},
            {
                "id": "n_1",
                "tier": "concept",
                "title": long_node_title,
                "slots": {"features": ["实对称矩阵"], "laws": ["特征值全为实数"]},
            },
            {
                "id": "n_2",
                "tier": "concept",
                "title": "一般方阵可对角化条件",
                "slots": {"features": ["n个线性无关特征向量"], "laws": ["几何重数等于代数重数"]},
            },
        ],
        "edges": [],
    }
    _finalize_archetype_page_fields(cm_page, stage0=stage0)
    item_label = cm_page["contrastMatrix"]["groups"][0]["rows"][0]["itemLabel"]
    assert len(item_label) <= 96
    assert item_label.count("$") % 2 == 0
    assert not item_label.endswith("并且满足 $Q^T")

    # Edge conditionLabel in curate_single_branch uses safe_truncate_text (never unclosed math or mid-clause cut)
    long_cond = (
        "当系数矩阵满秩且行列式非零时，线性方程组存在唯一解，"
        "同时满足克拉默法则公式 $x_j = \\frac{D_j}{D}$ 且对于任意常数项向量均成立且在数值计算中需要注意条件数稳定性"
    )

    async def _run_branch_check() -> list[dict]:
        async def fake_stream(prompt: str, **kwargs):
            yield json.dumps(
                {
                    "nodes": [
                        {"id": "a", "tier": "decision", "title": "行列式非零", "slots": {"features": ["满秩"]}},
                        {"id": "b", "tier": "concept", "title": "唯一解", "slots": {"features": ["克拉默法则"]}},
                    ],
                    "edges": [{"source": "a", "target": "b", "kind": "decision_yes", "conditionLabel": long_cond}],
                },
                ensure_ascii=False,
            )

        _, _, edges_out, _ = await curate_single_branch(
            stage0,
            page_id="pg_edge",
            root_id="ks_pg_edge_r_1",
            branch_plan={"branchId": "b1", "title": "方程组", "pageSpan": [1, 1], "subConcepts": ["唯一解"]},
            branch_index=0,
            archetype="decision_router",
            semaphore=asyncio.Semaphore(1),
            llm_stream=fake_stream,
        )
        return edges_out

    edges_out = asyncio.run(_run_branch_check())
    cond_edge = next(e for e in edges_out if e.get("kind") == "decision_yes")
    assert len(cond_edge["conditionLabel"]) <= 120
    assert cond_edge["conditionLabel"].count("$") % 2 == 0


def test_front_matter_multi_segment_split_numbers_and_embedded_body_guards() -> None:
    from deeptutor.reading.knowledge_sheet_extractor import is_front_matter_title

    # Multi-segment real screenshot formats, split-number pagination without parens, and 0.1 English prefix
    for fm_title in (
        "线性代数考研与竞赛复习册 · 前言 · 总纲鸟瞰",
        "线性代数考研与竞赛复习册 · 前言：本书结构",
        "线性代数考研与竞赛复习册 · 目录 1/2",
        "线性代数考研与竞赛复习册 · 前言 1/2",
        "线性代数考研与竞赛复习册 · 致谢 2/2",
        "目录 1/2",
        "0.1 Preface",
        "Linear Algebra Review - Preface: Notes to Instructors",
        "Linear Algebra Review · Preface 1/2",
        "Linear Algebra / Preface",
        "篇1·前言·第1部分",
        "前言/致谢",
    ):
        assert is_front_matter_title(fm_title) is True, f"Expected front-matter: {fm_title}"

    # Must NEVER false-positive on embedded numbered body chapters or compound CS terms like 文件/目录
    for body_title in (
        "文件/目录",
        "线性代数复习册 · 第一章 行列式 · 序",
        "Linear Algebra · Chapter 1: Preface",
        "线性代数复习册 · 排列与逆序",
    ):
        assert is_front_matter_title(body_title) is False, f"Expected body title: {body_title}"


def test_body_container_unwrapping_and_large_root_wrapped_outline_preserves_all_chapters(
    tmp_path: Path,
) -> None:
    from deeptutor.reading.knowledge_sheet_extractor import (
        _fallback_architect_plan,
        resolve_effective_scope,
        run_stage0_precheck,
        run_stage1_architect,
    )

    # 1) L1 Front-Matter + L1 Body Container ("正文") wrapping L2 chapters must unwrap to L2 chapters
    container_outline = [
        OutlineEntry(locator=1, title="前言", level=1),
        OutlineEntry(locator=4, title="目录", level=1),
        OutlineEntry(locator=11, title="正文", level=1),
        OutlineEntry(locator=11, title="第一章 行列式", level=2),
        OutlineEntry(locator=12, title="1.1 定义", level=3),
        OutlineEntry(locator=20, title="1.2 性质", level=3),
        OutlineEntry(locator=31, title="第二章 矩阵", level=2),
        OutlineEntry(locator=61, title="第三章 向量组", level=2),
    ]
    locs, resolved, _, skipped = resolve_effective_scope(
        140,
        container_outline,
        {"mode": "full"},
        current_locator=64,
        explicit_scope=False,
    )
    assert skipped == 2
    assert resolved["resolved_title"] == "第三章 向量组"
    assert (locs[0], locs[-1]) == (61, 140)

    # 2) Root-wrapped book with NO front-matter and >120 entries (1 L1 + 4 L2 + 160 L3):
    #    Both Stage 0 (120-entry cap) and Stage 1 Architect (60-entry prompt cap) must preserve ALL 4 L2 chapters.
    store = ReadingStore(tmp_path / "reading_big_root")
    mid = "b190000114000001"
    units = [f"第 {p} 页 矩阵与线性变换定理及证明推导过程。" for p in range(1, 161)]
    big_outline = [OutlineEntry(locator=1, title="线性代数复习讲义", level=1)]
    for ch_i, sp in enumerate([1, 41, 81, 121], start=1):
        big_outline.append(OutlineEntry(locator=sp, title=f"第{ch_i}章 章节{ch_i}", level=2))
        for s_i in range(40):
            big_outline.append(
                OutlineEntry(locator=min(160, sp + s_i), title=f"{ch_i}.{s_i + 1} 小节", level=3)
            )
    store.ingest_units(
        mid,
        filename="线性代数复习讲义.pdf",
        units=units,
        unit="page",
        title="线性代数复习讲义",
        outline=big_outline,
    )

    stage0 = run_stage0_precheck(
        store,
        mid,
        scope={"mode": "full"},
        explicit_scope=True,
        eager_all_pages=False,
    )
    l2_titles_stage0 = [e["title"] for e in stage0.outline if e["level"] == 2]
    assert l2_titles_stage0 == ["第1章 章节1", "第2章 章节2", "第3章 章节3", "第4章 章节4"]
    assert all(e["level"] >= 2 for e in stage0.outline)

    fb = _fallback_architect_plan(stage0, preferred_archetype="brace_taxonomy")
    assert [b["title"] for b in fb["pages"][0]["branches"]] == [
        "第1章 章节1",
        "第2章 章节2",
        "第3章 章节3",
        "第4章 章节4",
    ]

    captured_prompt: list[str] = []

    async def capture_architect(prompt: str, **kwargs) -> str:
        captured_prompt.append(prompt)
        return "{}"

    asyncio.run(run_stage1_architect(stage0, llm_complete=capture_architect))
    assert captured_prompt
    for ch_i in range(1, 5):
        assert f"第{ch_i}章 章节{ch_i}" in captured_prompt[0]


def test_safe_truncate_handles_post_math_clauses_quotes_abbrevs_ellipsis_and_branch_expand(
    tmp_path: Path,
) -> None:
    from deeptutor.reading.knowledge_sheet import _synthesize_deterministic_branch_ops
    from deeptutor.reading.knowledge_sheet_extractor import safe_truncate_text

    # Trimming an unclosed math span must still allow cutting at the earlier clause boundary
    assert (
        safe_truncate_text(r"设矩阵 $A$ 可逆，且满足 $A^{-1} B A = \Lambda$ 相似对角化条件", 30)
        == "设矩阵 $A$ 可逆"
    )
    assert (
        safe_truncate_text(r"特征值满足特征方程，其中 $A x = \lambda x$ 且非零向量 $x \neq 0$ 为特征向量", 20)
        == "特征值满足特征方程"
    )
    # Never cut inside Chinese quotes / book titles / corner brackets
    assert (
        safe_truncate_text("在矩阵对角化理论的核心证明中，作者重点讲解了“特征值分解、正交对角化与二次型标准形”", 36)
        == "在矩阵对角化理论的核心证明中"
    )
    assert (
        safe_truncate_text("在矩阵分析的参考书中，重点推荐《线性代数、矩阵分析与数值计算》第五章", 28)
        == "在矩阵分析的参考书中"
    )
    assert (
        safe_truncate_text("当满足实对称条件时，可参考「实对称矩阵、特征值全正」以完成分解", 24)
        == "当满足实对称条件时"
    )
    # Never cut inside parens, abbreviations (e.g.), ellipsis (...), or numbered notes (注 2.)
    assert (
        safe_truncate_text("Every symmetric matrix (e.g. orthogonal projection) has real eigenvalues", 42)
        == "Every symmetric matrix"
    )
    assert (
        safe_truncate_text("对于向量组 a_1, a_2, ..., a_k 线性无关且满足正交条件，因此可以正交化", 25)
        == "对于向量组 a_1, a_2"
    )
    assert (
        safe_truncate_text("先验证矩阵 $A$ 是否对称，参考注 2. 随后再计算特征多项式并求根", 28)
        == "先验证矩阵 $A$ 是否对称"
    )

    # Deterministic branch expansion must use safe_truncate_text rather than raw slicing mid-math
    store = ReadingStore(tmp_path / "reading_expand_safe")
    mid = "e1a2b3c4d5e6f701"
    long_page = (
        "正交对角化判据：任意实对称矩阵必存在正交矩阵使之对角化，不同特征值对应的特征向量两两正交，"
        "并且满足 $Q^T A Q = \\Lambda$ 恒等式，特征值均为实数且代数重数等于几何重数，可进一步推出二次型标准形。"
    )
    store.ingest_units(mid, filename="linalg.pdf", units=[long_page], unit="page", title="线性代数")
    ops = _synthesize_deterministic_branch_ops(
        store,
        mid,
        {"pageId": "pg_1", "primaryArchetype": "brace_taxonomy", "pageSpan": [1, 1]},
        {"id": "n_target", "title": "实对称矩阵", "sourceAnchors": [{"locator": 1}]},
        instruction="请补充正交对角化临界条件与 $Q^T A Q = \\Lambda$ 的推导细节，并结合特征向量正交性说明几何重数与代数重数的等价判据",
        extra_source_ids=(),
        include_examples=True,
        depth_delta=1,
    )
    child_node = next(op["node"] for op in ops if op["op"] == "upsert_node")
    assert child_node["title"].count("$") % 2 == 0
    assert child_node["slots"]["corollaries"][0].count("$") % 2 == 0


def test_full_textbook_overflow_auto_upgrades_to_a3_and_figure_cancel_never_poisons_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gate 4 auto-upgrades dense 14-chapter A4 decks to A3 without dropping chapters or trapping status='partial'."""
    from deeptutor.reading.knowledge_sheet_extractor import extract_knowledge_sheet_deck

    store = ReadingStore(tmp_path / "reading_14ch_a3")
    mid = "c14a300000000001"
    units = [f"第 {p} 页 概率论核心定理与分布性质推导内容。" for p in range(1, 141)]
    outline = [
        OutlineEntry(locator=ch * 10 + 1, title=f"第{ch + 1}章 概率论专题{ch + 1}", level=1)
        for ch in range(14)
    ]
    store.ingest_units(
        mid,
        filename="probability_14ch.pdf",
        units=units,
        unit="page",
        title="概率论与数理统计",
        outline=outline,
    )

    plan_pages = [
        {
            "pageId": f"pg_{ch + 1}",
            "title": f"第{ch + 1}章 概率论专题{ch + 1}",
            "primaryArchetype": "brace_taxonomy",
            "pageSpan": [ch * 10 + 1, (ch + 1) * 10],
            "branches": [
                {
                    "branchId": f"b_{b + 1}",
                    "title": f"专题{ch + 1}分支{b + 1}",
                    "pageSpan": [ch * 10 + 1, (ch + 1) * 10],
                    "subConcepts": [f"概念{ch + 1}.{b + 1}.{c + 1}" for c in range(3)],
                }
                for b in range(3)
            ],
        }
        for ch in range(14)
    ]

    async def fake_stage1(_stage0, **_kw):
        return (
            {"atlasSplit": True, "pages": plan_pages},
            {"prompt_chars": 100, "completion_chars": 100},
        )

    async def fake_branch(
        stage0,
        *,
        page_id: str,
        root_id: str,
        branch_plan,
        branch_index: int,
        **_kw,
    ):
        bid = branch_plan["branchId"]
        pil_id = f"p_{page_id}_{bid}"
        loc = int(branch_plan["pageSpan"][0])
        children = []
        edges = []
        for c_i, c_title in enumerate(branch_plan["subConcepts"]):
            cid = f"c_{page_id}_{bid}_{c_i}"
            children.append({
                "id": cid,
                "parentId": pil_id,
                "orderIndex": c_i,
                "tier": "concept",
                "zoomLevel": "L1",
                "title": c_title,
                "conditionBadge": {"lines": ["条件成立", "参数可识别"]},
                "formulas": [{
                    "id": f"f_{page_id}_{bid}_{c_i}",
                    "latex": r"E(X^k) = \frac{1}{n}\sum_{i=1}^n X_i^k",
                    "isCoreLaw": True,
                    "hasTallFraction": True,
                    "clozeable": True,
                    "katexVerified": True,
                }],
                "slots": {
                    "features": ["样本矩收敛于总体矩", "独立同分布条件", "可逐项计算"],
                    "laws": ["核心定理关系"],
                    "applications": ["参数点估计应用"],
                },
                "redline": {"label": "前提红线", "text": "总体矩必须存在"},
                "sourceAnchors": [{
                    "materialId": stage0.material_id,
                    "locator": loc,
                    "quote": f"第 {loc} 页 概率论核心定理",
                    "groundingType": "verbatim_source",
                }],
            })
            edges.append({"id": f"e_{page_id}_{bid}_{c_i}", "source": pil_id, "target": cid, "kind": "brace_child"})
        pillar = {
            "id": pil_id,
            "parentId": root_id,
            "orderIndex": branch_index,
            "tier": "pillar",
            "zoomLevel": "L1",
            "title": branch_plan["title"],
            "sourceAnchors": [{
                "materialId": stage0.material_id,
                "locator": loc,
                "quote": f"第 {loc} 页 概率论核心定理",
                "groundingType": "verbatim_source",
            }],
        }
        return pillar, children, edges, {
            "prompt_chars": 100,
            "completion_chars": 100,
            "empty": 0,
            "model_nodes": len(children),
        }

    async def fake_cancelled_figures(*_a, **_kw):
        raise asyncio.CancelledError("optional figure locator timed out")

    monkeypatch.setattr("deeptutor.reading.knowledge_sheet_extractor.run_stage1_architect", fake_stage1)
    monkeypatch.setattr("deeptutor.reading.knowledge_sheet_extractor.curate_single_branch", fake_branch)
    monkeypatch.setattr("deeptutor.reading.figure_locator.attach_figures_to_deck", fake_cancelled_figures)

    events: list[tuple[str, dict]] = []

    async def on_evt(ev: str, payload: dict) -> None:
        events.append((ev, payload))

    deck, ver_report, _token_usage, status = asyncio.run(
        extract_knowledge_sheet_deck(
            store,
            mid,
            deck_id="ksd_14ch_a3_test",
            scope={"mode": "full"},
            explicit_scope=True,
            aspect_target="a4_landscape",
            enable_figures=True,
            use_node_katex=False,
            on_event=on_evt,
        )
    )
    assert status == "ready"
    assert deck is not None
    assert 2 <= len(deck["pages"]) <= 24
    # Must auto-upgrade to a3_poster rather than dropping Chapters 8..14
    assert any(p.get("aspectTarget") == "a3_poster" for p in deck["pages"][1:])
    assert any((p.get("pageSpan") or [0, 0])[1] >= 131 for p in deck["pages"][1:])
    assert ver_report["budget_trimmed"] is False
    assert ver_report["pending_branches"] == 0
    assert ver_report["empty_branches"] == 0




