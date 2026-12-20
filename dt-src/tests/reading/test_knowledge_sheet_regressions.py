"""Regression tests for Knowledge Sheet Extractor boundary & control-char recovery bugs."""

from __future__ import annotations

from pathlib import Path

import pytest

from deeptutor.reading.knowledge_sheet_extractor import (
    apply_gate1_katex,
    level1_clean_json_text,
    parse_branch_response_level3,
    recover_ascii_control_chars,
)


@pytest.mark.parametrize(
    ("corrupted_latex", "expected_tex"),
    [
        ("\x09heta_1 = 30^\\circ", r"\theta_1"),
        ("\x0crac12 m v^2", r"\frac12"),
        ("\x08eta_0 + 1", r"\beta_0"),
        ("\x0dho_0 g h", r"\rho_0"),
    ],
)
def test_ctrl_recovery_preserves_subscript_and_digit_tex_commands(
    corrupted_latex: str,
    expected_tex: str,
) -> None:
    """Valid KaTeX commands followed by '_' or digits (e.g. \\theta_1, \\frac12) must recover from raw ASCII control bytes."""
    raw = (
        '{"nodes": [{"id": "n1", "tier": "concept", "title": "TeX Control Recovery", '
        f'"formulas": [{{"id": "f1", "latex": "{corrupted_latex}", "isCoreLaw": true}}]}}], '
        '"edges": []}'
    )
    recovered = recover_ascii_control_chars(raw)
    assert expected_tex.replace("\\", "\\\\") in recovered, (
        f"recover_ascii_control_chars failed on {corrupted_latex!r}: got {recovered!r}"
    )

    cleaned = level1_clean_json_text(raw)
    nodes, _ = parse_branch_response_level3(cleaned)
    assert len(nodes) == 1, f"Level 3 dropped node due to unrecovered control char in {cleaned!r}"
    assert expected_tex in nodes[0]["formulas"][0]["latex"]

    deck = {"pages": [{"pageId": "pg_1", "nodes": nodes, "edges": []}]}
    report = apply_gate1_katex(deck, use_node_katex=False)
    assert report["katexFailedIds"] == []


def test_small_scope_architect_prompt_and_normalizer_prevent_overfragmentation(tmp_path) -> None:
    """2-page slices must stay 1 page with <=2-3 cohesive branches instead of exploding into 2 pages x 4 = 8 branches."""
    from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
    from deeptutor.reading.knowledge_sheet_extractor import (
        _architect_system_prompt,
        _normalize_architect_plan,
        run_stage0_precheck,
    )
    from deeptutor.reading.models import OutlineEntry

    root = tmp_path / "reading_2p"
    mid = "rm_2a0000000001"
    ReadingCatalogStore(root).upsert_material(
        content_id="2a00000000000001",
        material_id=mid,
        filename="linalg.txt",
        title="线性代数复习讲义",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store = ReadingStore(root)
    units = [f"第 {p} 页 特征值与相似矩阵核心定理与公式。" for p in range(1, 80)]
    store.ingest_units(
        mid,
        filename="linalg.txt",
        units=units,
        unit="page",
        title="线性代数复习讲义",
        outline=[OutlineEntry(locator=61, title="第5章 特征值与相似", level=1)],
    )

    s0_2p = run_stage0_precheck(store, mid, scope={"mode": "pages", "page_range": [61, 62]}, explicit_scope=True)
    prompt_2p = _architect_system_prompt(80, scope_min=61, scope_max=62, target_page_count=2)
    assert "atlasSplit=false" in prompt_2p
    assert "1~2" in prompt_2p

    # Reproduce exact v1.2.7 LLM Architect over-split: 2 pages x 4 = 8 branches on p.61-62
    oversplit_2p = {
        "atlasSplit": True,
        "pages": [
            {
                "pageId": "pg_61",
                "title": "特征值与谱",
                "primaryArchetype": "brace_taxonomy",
                "pageSpan": [61, 61],
                "branches": [
                    {"branchId": f"b1_{i}", "title": f"p61分支{i}", "pageSpan": [61, 61], "subConcepts": [f"子概念A{i}"]}
                    for i in range(1, 5)
                ],
            },
            {
                "pageId": "pg_62",
                "title": "特征向量演算",
                "primaryArchetype": "brace_taxonomy",
                "pageSpan": [62, 62],
                "branches": [
                    {"branchId": f"b2_{i}", "title": f"p62分支{i}", "pageSpan": [62, 62], "subConcepts": [f"子概念B{i}"]}
                    for i in range(1, 5)
                ],
            },
        ],
    }
    norm_2p = _normalize_architect_plan(oversplit_2p, s0_2p)
    assert norm_2p["atlasSplit"] is False
    assert len(norm_2p["pages"]) == 1
    assert norm_2p["pages"][0]["pageSpan"] == [61, 62]
    assert 1 <= len(norm_2p["pages"][0]["branches"]) <= 2

    # 14-page chapter over-split (3 pages x 4 = 12 branches) consolidates cleanly to <=2 pages & <=6 branches
    s0_ch = run_stage0_precheck(store, mid, scope={"mode": "pages", "page_range": [61, 74]}, explicit_scope=True)
    oversplit_ch = {
        "atlasSplit": True,
        "pages": [
            {
                "pageId": f"pg_ch_{p}",
                "title": f"第五章专题{p}",
                "primaryArchetype": "brace_taxonomy",
                "pageSpan": [61 + p * 4, min(74, 64 + p * 4)],
                "branches": [
                    {"branchId": f"bc_{p}_{i}", "title": f"小节{p}.{i}", "pageSpan": [61 + p * 4, min(74, 64 + p * 4)], "subConcepts": [f"要点{p}.{i}"]}
                    for i in range(1, 5)
                ],
            }
            for p in range(3)
        ],
    }
    norm_ch = _normalize_architect_plan(oversplit_ch, s0_ch)
    assert len(norm_ch["pages"]) <= 2
    assert sum(len(p["branches"]) for p in norm_ch["pages"]) <= 6


def test_deepseek_real_output_shape_flattening_and_edge_aliases_survive_parsing() -> None:
    """Real reasoning models may emit string conditionBadge/redline, top-level slot arrays, and from/to/type edges."""
    from deeptutor.reading.knowledge_sheet_extractor import (
        IncrementalNodeHarvester,
        _normalize_sheet_node,
    )

    real_deepseek_stream = (
        "<think>Let me derive the characteristic polynomial carefully...\n"
        'Even if think mentions "nodes": [{"id":"fake"}] it must be ignored.\n'
        "</think>\n"
        "以下是提取结果：\n```json\n"
        '{"nodes":['
        '{"id":"n1","title":"常数项连接行列式与谱","description":"令t=0比较常数项",'
        '"conditionBadge":"常数项t=0比较","redline":"常数项是(-1)^n det A，勿漏(-1)^n。",'
        '"features":["常数项含(-1)^n","对应χ_A(0)"],"laws":["det A=∏λ_i"],"applications":["由谱求行列式"],'
        '"formulas":[{"id":"f1","latex":"\\\\chi_A(0)=(-1)^n\\\\det A","isCoreLaw":true}],'
        '"sourceAnchors":[{"locator":61,"quote":"常数比较","groundingType":"source"}]},'
        '{"id":"n2","title":"无公式归纳节点","formulas":null,"slots":null,"sourceAnchors":null}'
        '],"edges":[{"from":"n1","to":"n2","type":"derives"}]}\n```'
    )

    harvester = IncrementalNodeHarvester()
    harvested = []
    for i in range(0, len(real_deepseek_stream), 23):
        harvested.extend(harvester.feed(real_deepseek_stream[i : i + 23]))
    assert [n["id"] for n in harvested] == ["n1", "n2"]

    l3_nodes, l3_edges = parse_branch_response_level3(real_deepseek_stream, already_harvested=harvested)
    assert [n["id"] for n in l3_nodes] == ["n1", "n2"]
    assert len(l3_edges) == 1
    assert l3_edges[0]["source"] == "n1"
    assert l3_edges[0]["target"] == "n2"
    assert l3_edges[0]["kind"] == "derives_down"

    norm = _normalize_sheet_node(
        l3_nodes[0],
        page_slug="pg_1",
        default_parent_id="ks_pg_1_p_00000001",
        material_id="rm_linalg",
        default_locator=61,
        order_index=0,
        unit_count=140,
        archetype="brace_taxonomy",
    )
    assert norm["subtitle"] == "令t=0比较常数项"
    assert norm["conditionBadge"]["lines"] == ["常数项t=0比较"]
    assert norm["redline"]["text"] == "常数项是(-1)^n det A，勿漏(-1)^n。"
    assert norm["slots"]["features"] == ["常数项含(-1)^n", "对应χ_A(0)"]
    assert norm["slots"]["laws"] == ["det A=∏λ_i"]
    assert norm["slots"]["applications"] == ["由谱求行列式"]
    assert norm["sourceAnchors"][0]["groundingType"] == "verbatim_source"


@pytest.mark.asyncio
async def test_fallback_synthesis_cleans_garbled_math_and_never_duplicates_excerpt(tmp_path) -> None:
    """Failed branches must clean PUA/CM math glitches, cut cleanly at sentences, and never repeat one raw excerpt 6x."""
    import asyncio
    from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
    from deeptutor.reading.knowledge_sheet_extractor import (
        GenerationBudget,
        _is_fallback_stub_node,
        curate_single_branch,
        run_stage0_precheck,
    )

    root = tmp_path / "reading_fb"
    mid = "rm_fb0000000001"
    ReadingCatalogStore(root).upsert_material(
        content_id="fb00000000000001",
        material_id=mid,
        filename="linalg_fb.txt",
        title="线性代数讲义",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store = ReadingStore(root)
    garbled_p1 = (
        "第五章 特征值与相似：寻找合适的基。\n"
        "在 det(tI - A) 中，t^(n-1) 项系数为 - Pi aii = - tr A。\n"
        "若 A 可逆，则 λ 6\n= 0，左乘 A− 1 得逆矩阵特征值。\n"
        "特征值意味着 ker(A - λI) 含非零向量，故 gλ ≥ 1。\n"
        "题目 求 A = \uf8eb\uf8ec\uf8ed 2 1 0 3 \uf8f6\uf8f7\uf8f8 的特征值。□"
    )
    store.ingest_units(mid, filename="linalg_fb.txt", units=[garbled_p1], unit="page", title="线性代数讲义")
    stage0 = run_stage0_precheck(store, mid)

    async def empty_stream(*args, **kwargs):
        yield "{}"

    _, children, _, stats = await curate_single_branch(
        stage0,
        page_id="pg_1",
        root_id="ks_pg_1_r_00000001",
        branch_plan={
            "branchId": "b_1",
            "title": "特征多项式与谱",
            "pageSpan": [1, 1],
            "subConcepts": [
                "特征方程与迹",
                "可逆矩阵非零特征值",
                "几何重数下界",
                "代数重数与几何重数",
                "块三角化证明",
                "常数项与行列式",
            ],
        },
        branch_index=0,
        archetype="brace_taxonomy",
        semaphore=asyncio.Semaphore(2),
        budget=GenerationBudget(max_calls=4, seconds=10),
        llm_stream=empty_stream,
    )
    assert stats["empty"] == 1
    assert len(children) == 6

    feature_texts = [c["slots"]["features"][0] for c in children]
    # Strict uniqueness: never paste the same raw excerpt 6 times!
    assert len(set(feature_texts)) == len(feature_texts), f"Duplicate fallback texts: {feature_texts}"
    joined = "\n".join(feature_texts)
    assert "\uf8eb" not in joined and "\uf8f8" not in joined and "□" not in joined
    assert "6=" not in joined and "6\n=" not in joined
    assert "Pi aii" not in joined
    # Every fallback node must still be detected as a stub for legacy partial resume
    assert all(_is_fallback_stub_node(c, stage0) for c in children)


def test_gate4_rebalancer_handles_dense_non_brace_and_nested_pillar_without_crash() -> None:
    """Gate 4 rebalancer must recover overflowing axiom_derivation / nested brace pages cleanly without dropping formulas."""
    from deeptutor.reading.knowledge_sheet_extractor import (
        _rebalance_page_for_budget,
        validate_deck_schema,
    )
    from deeptutor.reading.sheet_budgeter import budget_and_split_pages, verify_budget

    def _dense_card(nid: str, parent: str, idx: int, title: str, latex: str) -> dict:
        return {
            "id": nid,
            "parentId": parent,
            "orderIndex": idx,
            "tier": "concept",
            "zoomLevel": "L2",
            "title": title,
            "conditionBadge": {"lines": ["仅限方阵与特征多项式"]},
            "formulas": [
                {"id": f"f_{nid}_1", "latex": latex, "isCoreLaw": True, "hasTallFraction": True, "clozeable": True, "katexVerified": True},
                {"id": f"f_{nid}_2", "latex": r"\det(\lambda I - A) = \prod_{i=1}^{n}(\lambda - \lambda_i)", "isCoreLaw": False, "hasTallFraction": True, "clozeable": False, "katexVerified": True},
            ],
            "slots": {
                "features": [f"{title}的关键特征要点一，包含详细推导与几何意义说明", f"{title}的关键特征要点二，阐述基变换下的不变性"],
                "laws": [f"{title}核心法则：结合迹、行列式与重数不等式进行判定"],
                "corollaries": [f"{title}重要推论：实对称矩阵必可正交对角化"],
                "applications": [f"{title}应用：快速求解高次幂矩阵与二次型标准形"],
            },
            "redline": {"label": "易错", "text": f"{title}切忌遗漏非零向量前提。"},
            "microExample": {
                "stem": f"验证 {title}",
                "solutionSteps": ["写出特征方程", "解特征值", "求基础解系", "检验线性无关性"],
                "keyResultLatex": r"P^{-1}AP = \Lambda",
            },
            "sourceAnchors": [
                {"materialId": "rm_0000000000000001", "locator": 61 + idx, "quote": title, "groundingType": "verbatim_source"}
            ],
        }

    # Case A: axiom_derivation where pillar 2 alone overflows A4 print zoom even after splitting along root children
    ax_nodes = [
        {"id": "ks_ax_root", "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "特征值与特征向量"},
        {"id": "ks_ax_p1", "parentId": "ks_ax_root", "orderIndex": 0, "tier": "axiom", "zoomLevel": "L1", "axisPosition": "center", "title": "特征方程核心公理"},
        {"id": "ks_ax_p2", "parentId": "ks_ax_root", "orderIndex": 1, "tier": "pillar", "zoomLevel": "L1", "title": "相似对角化与谱性质"},
        *[_dense_card(f"ks_ax_c{i}", "ks_ax_p2", i, f"对角化定理{i + 1}", rf"P^{{-1}} A P = \operatorname{{diag}}(\lambda_1, \dots, \lambda_{i + 2})") for i in range(5)],
    ]
    ax_edges = [
        {"id": "e_r_p1", "source": "ks_ax_root", "target": "ks_ax_p1", "kind": "brace_child"},
        {"id": "e_r_p2", "source": "ks_ax_root", "target": "ks_ax_p2", "kind": "brace_child"},
        *[{"id": f"e_p2_c{i}", "source": "ks_ax_p2", "target": f"ks_ax_c{i}", "kind": "derives_down"} for i in range(5)],
    ]
    ax_page = {
        "pageId": "pg_1",
        "pageOrder": 0,
        "title": "特征值与相似对角化",
        "primaryArchetype": "axiom_derivation",
        "aspectTarget": "a4_landscape",
        "pageSpan": [61, 68],
        "layoutConfig": {"direction": "BIDIRECTIONAL_Y", "centerAxiomNodeId": "ks_ax_p1"},
        "nodes": ax_nodes,
        "edges": ax_edges,
    }
    with pytest.raises(ValueError):
        budget_and_split_pages([ax_page], synthesize_overview=False)

    rebalanced_ax = _rebalance_page_for_budget(ax_page)
    final_ax, ov_ax, _ = budget_and_split_pages(rebalanced_ax, synthesize_overview=True)
    verify_budget(final_ax)
    # Every single dense card must survive rebalancing with its core formulas intact
    kept_ids = {n["id"] for p in final_ax for n in p["nodes"]}
    for i in range(5):
        assert f"ks_ax_c{i}" in kept_ids

    # Case B: brace_taxonomy where pillar has only 1 L2 child whose 5 dense L3 children push height >> 1042px
    chain_nodes = [
        {"id": "ks_ch_root", "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": "实对称矩阵谱定理"},
        {"id": "ks_ch_p1", "parentId": "ks_ch_root", "orderIndex": 0, "tier": "pillar", "zoomLevel": "L1", "title": "正交对角化链"},
        _dense_card("ks_ch_c0", "ks_ch_p1", 0, "主枢纽：实对称谱分解", r"\lambda = \bar{\lambda}"),
        _dense_card("ks_ch_c1", "ks_ch_c0", 0, "步骤一：不同特征值正交", r"x_1^T x_2 = 0"),
        _dense_card("ks_ch_c2", "ks_ch_c0", 1, "步骤二：施密特正交化", r"\beta_k = \alpha_k - \sum \frac{\langle \alpha_k, \beta_j \rangle}{\langle \beta_j, \beta_j \rangle}\beta_j"),
        _dense_card("ks_ch_c3", "ks_ch_c0", 2, "步骤三：构造正交矩阵Q", r"Q^T A Q = \Lambda"),
        _dense_card("ks_ch_c4", "ks_ch_c0", 3, "步骤四：谱分解展开", r"A = \sum_{i=1}^n \lambda_i q_i q_i^T"),
        _dense_card("ks_ch_c5", "ks_ch_c0", 4, "步骤五：二次型正交化简", r"x^T A x = \sum_{i=1}^n \lambda_i y_i^2"),
    ]
    chain_edges = [
        {"id": "e_ch_r", "source": "ks_ch_root", "target": "ks_ch_p1", "kind": "brace_child"},
        {"id": "e_ch_0", "source": "ks_ch_p1", "target": "ks_ch_c0", "kind": "brace_child"},
        *[{"id": f"e_ch_{i}", "source": "ks_ch_c0", "target": f"ks_ch_c{i}", "kind": "brace_child"} for i in range(1, 6)],
    ]
    chain_page = {
        "pageId": "pg_chain",
        "pageOrder": 0,
        "title": "实对称矩阵谱定理",
        "primaryArchetype": "brace_taxonomy",
        "aspectTarget": "a4_landscape",
        "pageSpan": [69, 74],
        "layoutConfig": {"direction": "LR", "rootOrientation": "vertical_rl", "maxDepth": 4},
        "nodes": chain_nodes,
        "edges": chain_edges,
        "footerModule": {
            "kind": "method_summary",
            "title": "速记口诀",
            "items": [
                {"index": 1, "text": "实对称必可正交对角化"},
                {"index": 2, "text": "重根需正交化"},
                {"index": 3, "text": "最后单位化"},
            ],
        },
    }
    with pytest.raises(ValueError):
        budget_and_split_pages([chain_page], synthesize_overview=False)

    rebalanced_chain = _rebalance_page_for_budget(chain_page)
    final_chain, ov_chain, _ = budget_and_split_pages(rebalanced_chain, synthesize_overview=True)
    verify_budget(final_chain)
    deck = {
        "schemaVersion": "1.0.0",
        "deckId": "ksd_rebalance_test",
        "title": "线性代数第五章",
        "subjectId": "u_linalg",
        "language": "zh",
        "sources": [{"materialId": "rm_0000000000000001", "role": "textbook"}],
        "atlasOverviewPageId": ov_chain,
        "pages": final_chain,
        "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
    }
    validate_deck_schema(deck)
    kept_chain_ids = {n["id"] for p in final_chain for n in p["nodes"]}
    for i in range(6):
        assert f"ks_ch_c{i}" in kept_chain_ids


def test_fallback_sanitizer_preserves_equations_and_splits_unspaced_chinese_sentences(tmp_path) -> None:
    """Sanitizer must never corrupt 16 = 21 -> 1 ≠ 21 or n−1 / t^{n-1} -> n⁻¹, and must split unspaced '。' cleanly."""
    from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
    from deeptutor.reading.knowledge_sheet_extractor import (
        _build_deduplicated_fallback_nodes,
        _sanitize_pdf_excerpt_for_display,
        run_stage0_precheck,
    )

    sample = (
        "因此 tr(A2) = 12 + 22 + 42 = 1 + 4 + 16 = 21。"
        "要得到 tn−1 项，必须有 n − 1 个对角位置选择 t。"
        "令 p(t) = (t − 1)(t − 2)。"
        "若 A 可逆，λ⁄= 0，左乘 A−1 与 P −1AP 得 λ−1x。"
        "在复数域有 X i λi = tr A, Y i λi = det A。"
    )
    cleaned = _sanitize_pdf_excerpt_for_display(sample)
    # Must NEVER corrupt genuine arithmetic or subtraction into ≠ or ⁻¹
    assert "1 + 4 + 16 = 21" in cleaned
    assert "1 ≠ 21" not in cleaned
    assert "tn−1" in cleaned
    assert "n − 1 个" in cleaned
    assert "(t − 1)(t − 2)" in cleaned
    assert "n⁻¹" not in cleaned and "t⁻¹" not in cleaned
    # Must repair genuine CM/LM math glyphs
    assert "λ ≠ 0" in cleaned
    assert "A⁻¹" in cleaned
    assert "P⁻¹AP" in cleaned
    assert "λ⁻¹x" in cleaned
    assert "∑_i λi = tr A" in cleaned
    assert "∏_i λi = det A" in cleaned

    # Sub-concept titles like t^{n-1} must not be mangled, and unspaced Chinese sentences split cleanly
    root = tmp_path / "reading_san"
    mid = "rm_fa0000000001"
    ReadingCatalogStore(root).upsert_material(
        content_id="fa00000000000001",
        material_id=mid,
        filename="san.txt",
        title="线性代数",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store = ReadingStore(root)
    store.ingest_units(mid, filename="san.txt", units=[sample], unit="page", title="线性代数")
    s0 = run_stage0_precheck(store, mid)
    fb = _build_deduplicated_fallback_nodes(
        s0,
        b_title="谱与特征多项式",
        b_span=[1, 1],
        sub_concepts=["t^{n-1}项系数由对角元给出", "迹与平方迹计算", "多项式因式分解", "可逆矩阵非零特征值", "谱恒等式"],
        default_loc=1,
    )
    assert fb[0]["title"] == "t^{n-1}项系数由对角元给出"
    feats = [n["slots"]["features"][0] for n in fb]
    assert len(set(feats)) == len(feats)
    assert all("1 ≠ 21" not in f and "n⁻¹" not in f and "t⁻¹" not in f for f in feats)


@pytest.mark.asyncio
async def test_architect_uses_streaming_transport_when_factory_unpatched(tmp_path, monkeypatch) -> None:
    """Real reasoning runs must stream Stage 1 Architect over SSE to avoid ~53s non-streaming proxy HTTP 502s."""
    import deeptutor.services.llm as llm_pkg
    from deeptutor.services.llm import factory as llm_factory
    from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
    from deeptutor.reading.knowledge_sheet_extractor import run_stage0_precheck, run_stage1_architect

    root = tmp_path / "reading_arch_stream"
    mid = "rm_ab0000000001"
    ReadingCatalogStore(root).upsert_material(
        content_id="ab00000000000001",
        material_id=mid,
        filename="arch.txt",
        title="线代",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store = ReadingStore(root)
    store.ingest_units(mid, filename="arch.txt", units=["特征值与特征向量定义。", "实对称矩阵正交对角化。"], unit="page", title="线代")
    s0 = run_stage0_precheck(store, mid)

    called = {"stream": 0, "complete": 0}

    async def fake_stream(prompt: str, **kwargs):
        called["stream"] += 1
        yield "<think>reasoning over 2 pages...</think>"
        yield '{"atlasSplit": false, "pages": [{"pageId": "pg_1", "title": "特征值", "primaryArchetype": "brace_taxonomy", "pageSpan": [1, 2], "branches": [{"branchId": "b_1", "title": "核心定义", "pageSpan": [1, 2], "subConcepts": ["特征值"]}]}]}'

    async def fail_complete(prompt: str, **kwargs):
        called["complete"] += 1
        raise AssertionError("Architect should use streaming when factory functions are unpatched")

    # Simulate real unpatched identity (llm_pkg.complete is llm_factory.complete and llm_pkg.stream is llm_factory.stream)
    monkeypatch.setattr(llm_factory, "complete", fail_complete)
    monkeypatch.setattr(llm_pkg, "complete", fail_complete)
    monkeypatch.setattr(llm_factory, "stream", fake_stream)
    monkeypatch.setattr(llm_pkg, "stream", fake_stream)

    plan, _tokens = await run_stage1_architect(s0)
    assert called["stream"] == 1
    assert called["complete"] == 0
    assert len(plan["pages"]) == 1
    assert plan["pages"][0]["title"] == "特征值"


@pytest.mark.asyncio
async def test_branch_recovers_from_reasoning_token_ceiling_exhaustion(tmp_path) -> None:
    """When DeepSeek spends all output tokens inside <think> (finish_reason='length', 0 JSON), branch retries once cleanly."""
    import asyncio
    from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
    from deeptutor.reading.knowledge_sheet_extractor import (
        GenerationBudget,
        curate_single_branch,
        run_stage0_precheck,
    )

    root = tmp_path / "reading_len"
    mid = "rm_cd0000000001"
    ReadingCatalogStore(root).upsert_material(
        content_id="cd00000000000001",
        material_id=mid,
        filename="len.txt",
        title="线代",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store = ReadingStore(root)
    store.ingest_units(mid, filename="len.txt", units=["实对称矩阵可正交对角化且特征值全实。"], unit="page", title="线代")
    s0 = run_stage0_precheck(store, mid)

    calls: list[dict] = []

    async def length_then_ok(prompt: str, **kwargs):
        calls.append({"prompt_len": len(prompt), "max_tokens": kwargs.get("max_tokens"), "reasoning_effort": kwargs.get("reasoning_effort")})
        outcome = kwargs.get("outcome")
        if len(calls) == 1:
            if outcome is not None:
                outcome.finish_reason = "length"
            yield "<think>long derivation that hit max_tokens before emitting json...</think>"
            return
        yield '{"nodes":[{"id":"n1","tier":"concept","title":"实对称谱定理","formulas":[{"id":"f1","latex":"A=Q\\\\Lambda Q^T","isCoreLaw":true}],"sourceAnchors":[{"locator":1,"quote":"实对称矩阵可正交对角化","groundingType":"verbatim_source"}]}],"edges":[]}'

    _, children, _, stats = await curate_single_branch(
        s0,
        page_id="pg_1",
        root_id="ks_pg_1_r_00000001",
        branch_plan={"branchId": "b_1", "title": "实对称谱定理", "pageSpan": [1, 1], "subConcepts": ["实对称谱定理"]},
        branch_index=0,
        archetype="brace_taxonomy",
        semaphore=asyncio.Semaphore(2),
        budget=GenerationBudget(max_calls=5, seconds=60.0),
        llm_stream=length_then_ok,
    )
    assert len(calls) == 2
    # Must NEVER downgrade reasoning_effort on retry
    assert all(c["reasoning_effort"] is None for c in calls)
    assert all(c["max_tokens"] == 12288 for c in calls)
    assert stats["empty"] == 0
    assert stats["model_nodes"] == 1
    assert children[0]["title"] == "实对称谱定理"


def test_archetype_fallback_preserves_clean_user_facing_title():
    from deeptutor.reading.knowledge_sheet_extractor import _finalize_archetype_page_fields

    axiom_page = {
        "pageId": "pg_1",
        "title": "特征值与相似对角化",
        "primaryArchetype": "axiom_derivation",
        "nodes": [
            {"id": "r1", "tier": "root", "title": "特征值与相似对角化"},
            {"id": "c1", "tier": "concept", "title": "特征多项式", "axisPosition": "center"},
        ],
        "edges": [],
    }
    _finalize_archetype_page_fields(axiom_page, stage0=None)
    assert axiom_page["primaryArchetype"] == "brace_taxonomy"
    assert axiom_page["title"] == "特征值与相似对角化"
    assert "按分类树展示" not in axiom_page["title"]
    assert "缺少双向推导依据" not in axiom_page["title"]

    matrix_page = {
        "pageId": "pg_2",
        "title": "实对称矩阵与正交变换 · 缺少可比较字段，按分类树展示",
        "primaryArchetype": "contrast_matrix",
        "nodes": [
            {"id": "r2", "tier": "root", "title": "实对称矩阵与正交变换"},
            {"id": "c2", "tier": "concept", "title": "唯一项"},
        ],
        "edges": [],
    }
    _finalize_archetype_page_fields(matrix_page, stage0=None)
    assert matrix_page["primaryArchetype"] == "brace_taxonomy"
    assert matrix_page["title"] == "实对称矩阵与正交变换"
    assert "按分类树展示" not in matrix_page["title"]


@pytest.mark.asyncio
async def test_architect_sanitizes_single_backslash_latex_in_json(tmp_path: Path):
    from deeptutor.reading.catalog_store import ReadingCatalogStore
    from deeptutor.reading.knowledge_sheet_extractor import (
        GenerationBudget,
        run_stage0_precheck,
        run_stage1_architect,
    )
    from deeptutor.reading.catalog_models import SourceKind
    from deeptutor.reading.store import ReadingStore

    root = tmp_path / "reading"
    mid = "rm_a1b2c3d4e5f6"
    ReadingCatalogStore(root).upsert_material(
        content_id="a1b2c3d4e5f60001",
        material_id=mid,
        filename="linalg.txt",
        title="线性代数",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store = ReadingStore(root)
    store.ingest_units(
        mid,
        filename="linalg.txt",
        units=["实对称矩阵 A 的特征值 \\lambda 均为实数，且可正交对角化。"],
        unit="page",
        title="线性代数",
    )
    s0 = run_stage0_precheck(store, mid)

    async def fake_architect(*_args, **_kwargs) -> str:
        # Deliberately single-backslash LaTeX commands (\lambda, \mathbf, \sigma) inside JSON strings
        return (
            '{"title":"实对称矩阵与谱定理","subtitle":"正交相似对角化",'
            '"pages":[{"pageId":"pg_1","title":"实对称矩阵谱定理",'
            '"coreThesis":"实对称矩阵 $\\mathbf{A}$ 的特征值 $\\lambda$ 全实且正交对角化",'
            '"primaryArchetype":"axiom_derivation","pageSpan":[1,1],"footerKind":"method_summary",'
            '"branches":[{"branchId":"b_1","title":"特征值 $\\lambda$ 与 $\\sigma$ 性质",'
            '"pageSpan":[1,1],"subConcepts":["特征值全实","正交对角化"]}]}]}'
        ).replace("\\\\", "\\")

    plan, stats = await run_stage1_architect(
        s0,
        budget=GenerationBudget(max_calls=3, seconds=30.0),
        llm_complete=fake_architect,
    )
    assert stats.get("plan_fallback", 0) == 0
    assert plan["pages"][0]["primaryArchetype"] == "axiom_derivation"
    assert len(plan["pages"][0]["branches"]) == 1


@pytest.mark.asyncio
async def test_expand_branch_preserves_reasoning_token_headroom_and_sanitizes_latex(tmp_path: Path):
    from deeptutor.reading.catalog_models import SourceKind
    from deeptutor.reading.catalog_store import ReadingCatalogStore
    from deeptutor.reading.knowledge_sheet import (
        expand_branch_with_occ,
        save_deck,
    )
    from deeptutor.reading.knowledge_sheet_extractor import (
        GenerationBudget,
        extract_knowledge_sheet_deck,
    )
    from deeptutor.reading.store import ReadingStore

    root = tmp_path / "reading"
    mid = "rm_b1b2c3d4e5f6"
    ReadingCatalogStore(root).upsert_material(
        content_id="b1b2c3d4e5f60001",
        material_id=mid,
        filename="prob.txt",
        title="概率论",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store = ReadingStore(root)
    store.ingest_units(
        mid,
        filename="prob.txt",
        units=[
            "随机变量 X 的数学期望 E(X) = \\sum x_i p_i，方差 D(X) = E(X^2) - [E(X)]^2。"
            "若 X 与 Y 独立，则 D(X+Y) = D(X) + D(Y)。"
        ],
        unit="page",
        title="概率论",
    )

    async def fake_arch(*_a, **_kw) -> str:
        return (
            '{"atlasSplit":false,"pages":[{"pageId":"pg_1","title":"期望与方差","coreThesis":"独立可加性",'
            '"primaryArchetype":"brace_taxonomy","pageSpan":[1,1],"footerKind":"method_summary",'
            '"branches":[{"branchId":"b_1","title":"期望与方差","pageSpan":[1,1],"subConcepts":["方差"]}]}]}'
        )

    async def fake_stream(*_a, **_kw):
        yield (
            '{"nodes":[{"id":"n_var","tier":"concept","title":"方差性质",'
            '"formulas":[{"id":"f1","latex":"D(X)=E(X^2)-[E(X)]^2","isCoreLaw":true}],'
            '"sourceAnchors":[{"locator":1,"quote":"方差 D(X)","groundingType":"verbatim_source"}]}],"edges":[]}'
        )

    deck, _ver, _tok, status = await extract_knowledge_sheet_deck(
        store,
        mid,
        deck_id="ks_expandhead01",
        generation_budget=GenerationBudget(max_calls=5, seconds=30.0),
        llm_complete=fake_arch,
        llm_stream=fake_stream,
        use_node_katex=False,
    )
    assert deck is not None and status == "ready"
    save_deck(store, mid, deck)
    page = deck["pages"][0]
    target = next(n for n in page["nodes"] if n.get("tier") != "root")
    seen_max_tokens: list[int] = []

    async def fake_expand(_prompt: str, **kwargs) -> str:
        seen_max_tokens.append(int(kwargs.get("max_tokens") or 0))
        payload = (
            "<think>Reasoning about variance decomposition and independence conditions...</think>\n"
            '{"ops":[{"op":"update_node_slots","node_id":"'
            + target["id"]
            + '","slot_patch":{"slots":{"specialCases":["独立情形下 \\sigma^2(X+Y)=\\sigma^2(X)+\\sigma^2(Y)"],'
            '"examples":["掷两枚独立骰子时总点数方差等于各自方差之和"]}}}]}'
        )
        return payload.replace("\\\\sigma", "\\sigma")

    res = await expand_branch_with_occ(
        store,
        None,
        mid,
        deck["deckId"],
        page_id=page["pageId"],
        target_node_id=target["id"],
        instruction="补充独立性与方差可加性边界",
        client_ai_rev=1,
        llm_complete=fake_expand,
        use_node_katex=False,
    )
    assert seen_max_tokens and seen_max_tokens[0] >= 4096
    assert res["new_ai_rev"] == 2
    assert len(res["ops"]) == 1
    assert res["verification"]["katex_errors"] == 0
    updated_node = next(n for n in res["deck"]["pages"][0]["nodes"] if n["id"] == target["id"])
    assert "examples" not in (updated_node.get("slots") or {})
    assert any("骰子" in item for item in (updated_node.get("slots") or {}).get("applications", []))




