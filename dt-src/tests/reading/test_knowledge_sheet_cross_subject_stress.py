"""Cross-subject stress tests and scientific/factual accuracy checks for Knowledge Sheets.

Covers all major Lucern curriculum categories (mathematics/calculus/probability,
physics, chemistry, biology, medicine, computer science, economics/finance,
history/politics, law, language/literature/humanities) across all 6 cognitive
archetypes, heavy multi-page budget envelopes, Gate 1 Node KaTeX + mhchem +
academic macro parity, cross-discipline sanitizer/currency safety, and pathway
arrow-direction semantics.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
from deeptutor.reading.knowledge_sheet import _validate_and_apply_branch_ops
from deeptutor.reading.knowledge_sheet_extractor import (
    IncrementalNodeHarvester,
    _branch_curator_system_prompt,
    _finalize_archetype_page_fields,
    _find_math_spans,
    _infer_subject_id,
    _normalize_sheet_node,
    _rebalance_page_for_budget,
    recover_ascii_control_chars,
    _safe_repair_type1_math_text,
    _sanitize_pdf_excerpt_for_display,
    apply_gate1_katex,
    check_deck_sympy_safe,
    extract_knowledge_sheet_deck,
    run_stage0_precheck,
    safe_truncate_text,
    validate_deck_schema,
    validate_katex_batch,
)
from deeptutor.reading.models import OutlineEntry
from deeptutor.reading.sheet_budgeter import budget_and_split_pages, verify_budget
from deeptutor.services.path_service import PathService
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry


# ---------------------------------------------------------------------------
# 1. Cross-Subject Sanitizer & Type1 Repair Safety (Zero Notation Corruption)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "subject,excerpt,must_preserve",
    [
        # Chemistry: isotope / carbon locants / double bonds / stoichiometry
        (
            "h_chem",
            "有机波谱分析：C-1 端基碳与 H-1 NMR 化学位移，酮基 C6=O 与共轭双键 C6=C5 均须保持原样。",
            ("C-1", "H-1 NMR", "C6=O", "C6=C5"),
        ),
        # Physics: semiconductor junctions, circuit resistance/voltage labels, SI units
        (
            "h_phys",
            "半导体与电路：Pn junction 耗尽层在 273 K 下的势垒，支路电阻 R6=10Ω 且电压 U6=5V，波长 500 nm。",
            ("Pn junction", "273 K", "R6=10Ω", "U6=5V", "500 nm"),
        ),
        # Biology & Medicine: cell cycle, MRI weighting, pharmacokinetics
        (
            "med",
            "细胞周期与影像：G-1 phase 检查点与 T-1 MRI 信号增强；药代动力学 Pk value 与 Pm concentration 监测。",
            ("G-1 phase", "T-1 MRI", "Pk value", "Pm concentration"),
        ),
        # Computer Science: cache hierarchy, complexity, switch/case, protocols
        (
            "cs",
            "系统与算法：L-1 cache 命中率高，插入排序最好仅比较 N-1 次（树形边数 O(N-1)），状态分支 Case 6 = true 返回 HTTP 404。",
            ("L-1 cache", "O(N-1)", "Case 6 = true", "HTTP 404"),
        ),
        # Probability / Statistics: degrees of freedom & stochastic process
        (
            "u_prob",
            "数理统计：样本方差自由度为 N-1（即 N−1 个独立偏差），随机过程 X i (t) 满足 Pi is irrational。",
            ("N-1", "N−1 个", "X i (t)", "Pi is irrational"),
        ),
        # Economics & Finance: currency symbols ($, ¥, £), monetary aggregates
        (
            "econ",
            "宏观金融：M-1 狭义货币供应量扩张；GDP (2020) ¥100万亿，Option 1 £200，Plan A ¥50，最低工资 $15/hr。",
            ("M-1", "¥100万亿", "£200", "¥50", "$15/hr"),
        ),
        # History: spaced AD / BC era tags
        (
            "history",
            "世界古代史：秦始皇于 B C 221 统一六国，西罗马帝国于 A D 476 灭亡，两地制度演化历时数百年。",
            ("B C 221", "A D 476"),
        ),
        # Law: statutory articles & sections
        (
            "law",
            "宪法与民法：Article 6 = Equal Protection，Section 6 = 100；《民法典》第577条规定违约责任。",
            ("Article 6 = Equal Protection", "Section 6 = 100", "《民法典》第577条"),
        ),
        # Literature / Humanities: plain prose & Pi / Pn words
        (
            "general",
            "文学与修辞：杜甫《登高》云“无边落木萧萧下，不尽长江滚滚来”；论点 Pi in rhetoric 与 Pn on stage。",
            ("无边落木萧萧下", "Pi in rhetoric", "Pn on stage"),
        ),
    ],
)
def test_cross_subject_sanitizer_preserves_domain_notations(
    subject: str,
    excerpt: str,
    must_preserve: tuple[str, ...],
) -> None:
    repaired, _ = _safe_repair_type1_math_text(excerpt)
    cleaned = _sanitize_pdf_excerpt_for_display(excerpt)
    for token in must_preserve:
        assert token in repaired, f"[{subject}] _safe_repair_type1_math_text corrupted '{token}': {repaired}"
        assert token in cleaned, f"[{subject}] _sanitize_pdf_excerpt_for_display corrupted '{token}': {cleaned}"
    assert "≠" not in cleaned
    assert "∑_" not in cleaned
    assert "∏_" not in cleaned
    assert "⁻¹" not in cleaned


def test_sanitizer_still_repairs_genuine_type1_and_cm_math_artifacts() -> None:
    """Hardening for non-math subjects must NOT regress genuine Computer Modern / Type1 repairs."""
    type1_mixed = "GDP (2020) ¥100万亿; Option 1 £200; 函数满足 f .t/ D 3 - 2t 且 t ¥ 2。"
    repaired, count = _safe_repair_type1_math_text(type1_mixed)
    assert count >= 3
    assert "¥100万亿" in repaired
    assert "£200" in repaired
    assert "f(t) = 3 - 2t" in repaired
    assert "t ≥ 2" in repaired

    cm_math = "矩阵特征值满足 λ 6\n= 0，迹为 Pi aii = tr A，且 P k a_k = X i (a_i + b_i)，左乘 A−1 得 λ−1x。"
    cleaned = _sanitize_pdf_excerpt_for_display(cm_math)
    assert "λ ≠ 0" in cleaned
    assert "∑_i aii = tr A" in cleaned
    assert "∑_k a_k" in cleaned
    assert "∑_i (a_i + b_i)" in cleaned
    assert "A⁻¹" in cleaned
    assert "λ⁻¹x" in cleaned


# ---------------------------------------------------------------------------
# 2. Gate 1 Real Node KaTeX + mhchem + Academic Macros + Currency Safety
# ---------------------------------------------------------------------------


def test_gate1_node_katex_parity_across_all_stem_and_econ_notations() -> None:
    """Real Node KaTeX Gate 1 must accept mhchem, physics/prob/cs macros, and reject broken TeX."""
    valid_exprs = [
        # Chemistry (mhchem \ce & \pu)
        r"\ce{2Fe^{2+} + Cl2 -> 2Fe^{3+} + 2Cl-}",
        r"\ce{Fe^{3+} + SCN- <=> [Fe(SCN)]^{2+}}",
        r"\ce{N2(g) + 3H2(g) <=> 2NH3(g)},\ \Delta H^\circ = \pu{-92.4 kJ/mol}",
        # Physics (vectors, curl, partial derivatives, curated macros \dv, \bm)
        r"\nabla \times \mathbf{E} = -\frac{\partial \mathbf{B}}{\partial t}",
        r"\eta_{\max} = 1 - \frac{T_C}{T_H}",
        r"\dv{p}{t} = \bm{F}",
        # Probability & Statistics (\E, \Var)
        r"\Var(X) = \E[X^2] - (\E[X])^2",
        r"s^2 = \frac{1}{N-1}\sum_{i=1}^{N}(x_i - \bar{x})^2",
        # Calculus
        r"\int_a^b f(x)\,dx = F(b) - F(a)",
        # Computer Science (\argmax, O-notation)
        r"T(n) = 2T(n/2) + \Theta(n) \implies T(n) = O(n \log n)",
        r"\hat{y} = \argmax_{y \in \mathcal{Y}} P(y \mid x)",
        # Economics / Finance (Black-Scholes)
        r"C(S,t) = S N(d_1) - K e^{-r(T-t)} N(d_2)",
    ]
    invalid_exprs = [
        r"\frac{a}",
        r"\unknownmacro{x}",
        r"\begin{aligned} x = 1",
    ]

    results = validate_katex_batch([*valid_exprs, *invalid_exprs])
    assert results is not None, "Expected real Node KaTeX validator in dt-src/web/node_modules/katex"
    for expr, ok in zip(valid_exprs, results[: len(valid_exprs)]):
        assert ok is True, f"Valid cross-subject KaTeX failed Gate 1: {expr}"
    for expr, ok in zip(invalid_exprs, results[len(valid_exprs) :]):
        assert ok is False, f"Broken KaTeX unexpectedly passed Gate 1: {expr}"


def test_currency_dollar_preservation_in_gate1_and_safe_truncate() -> None:
    """Economics '$' currency must NEVER be deleted by Gate 1 or treated as unclosed math by safe_truncate_text."""
    econ_samples = [
        "Minimum wage floor set at $15/hr reduces low-skill demand if above equilibrium.",
        "CPI basket rose from $10,000 to $15,000 while price elasticity $E_d ≠ 0$ holds.",
        "Cost $100 (USD) vs $200, marginal profit satisfies $MR = MC$ at optimum.",
    ]
    for sample in econ_samples:
        cut = safe_truncate_text(sample, 48)
        assert cut, f"safe_truncate_text returned empty for currency prose: {sample}"
        assert "$" in cut, f"safe_truncate_text stripped currency '$' from: {sample} -> {cut}"

    deck: dict[str, Any] = {
        "pages": [
            {
                "nodes": [
                    {
                        "id": "n_econ",
                        "slots": {
                            "features": [
                                "Minimum wage at $15 per hour creates a binding floor.",
                                "CPI rose from $10,000 to $15,000 across the decade.",
                                "GDP per capita $12,500 with elasticity $E_d ≠ 0$ and broken $x^2 + 1",
                            ],
                        },
                        "redline": {
                            "label": "前提红线",
                            "text": "若价格上限 $50 高于均衡价格 $40，则该上限不具约束力。",
                        },
                        "formulas": [
                            {"id": "f_chem", "latex": r"\ce{Fe^{3+} + SCN- <=> [Fe(SCN)]^{2+}}"},
                            {"id": "f_prob", "latex": r"\Var(X) = \E[X^2] - (\E[X])^2"},
                        ],
                    }
                ],
                "edges": [],
                "contrastMatrix": {
                    "groups": [
                        {
                            "rows": [
                                {"cells": {"price": "From $100 to $250", "elasticity": "$|E_d| ≥ 1$"}}
                            ]
                        }
                    ]
                },
                "footerModule": {
                    "items": [{"index": 1, "text": "预算线 $100 总额下满足 $P_x x + P_y y ≤ 100$"}]
                },
            }
        ]
    }
    summary = apply_gate1_katex(deck, use_node_katex=True)
    assert summary["totalFormulas"] == 2
    assert summary["katexPassed"] == 2
    assert summary["katexFailedIds"] == []

    feats = deck["pages"][0]["nodes"][0]["slots"]["features"]
    assert "$15 per hour" in feats[0]
    assert "$10,000 to $15,000" in feats[1]
    assert "$12,500" in feats[2]
    assert r"$E_d \neq 0$" in feats[2]
    # Genuine stray unclosed math opener before x^2 + 1 IS stripped while $12,500 stays intact!
    assert "and broken x^2 + 1" in feats[2]
    assert "$50" in deck["pages"][0]["nodes"][0]["redline"]["text"]
    assert "$40" in deck["pages"][0]["nodes"][0]["redline"]["text"]
    assert deck["pages"][0]["contrastMatrix"]["groups"][0]["rows"][0]["cells"]["price"] == "From $100 to $250"
    assert r"$|E_d| \ge 1$" in deck["pages"][0]["contrastMatrix"]["groups"][0]["rows"][0]["cells"]["elasticity"]
    assert "$100" in deck["pages"][0]["footerModule"]["items"][0]["text"]
    assert r"$P_x x + P_y y \le 100$" in deck["pages"][0]["footerModule"]["items"][0]["text"]


# ---------------------------------------------------------------------------
# 3. PathwayWeb Scientific Arrow Semantics & Subject-Aware Fallbacks
# ---------------------------------------------------------------------------


def test_pathway_web_clears_contradictory_bidirectional_and_uses_subject_aware_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        catalog = ReadingCatalogStore()
        store = ReadingStore(catalog.root)

        # (A) Chemistry pathway_web: buggy LLM sets bidirectional=True on Fe2+ -> Fe3+ (Cl2)
        # even though explicit reverse edge Fe3+ -> Fe2+ (Fe 粉还原) exists;
        # meanwhile genuine reversible equilibrium Fe3+ <-> [Fe(SCN)]2+ has NO opposite edge and MUST stay True.
        mid_chem = "rm_c0e000000001"
        catalog.upsert_material(
            content_id="c0e0000000000001",
            material_id=mid_chem,
            filename="iron.txt",
            title="高中无机化学：铁及其化合物",
            source_kind=SourceKind.FILE,
            status="ready",
        )
        store.ingest_units(mid_chem, filename="iron.txt", units=["无机化学 氧化还原 铁三角"], unit="page", title="高中无机化学")
        stage0_chem = run_stage0_precheck(store, mid_chem)
        assert stage0_chem.subject_id == "h_chem"

        chem_page: dict[str, Any] = {
            "pageId": "pg_iron",
            "title": "铁三角价态转化网",
            "primaryArchetype": "pathway_web",
            "pageSpan": [1, 1],
            "nodes": [
                {"id": "r_iron", "tier": "root", "title": "铁三角"},
                {"id": "sp_fe2", "tier": "species", "title": r"$\ce{Fe^{2+}}$"},
                {"id": "sp_fe3", "tier": "species", "title": r"$\ce{Fe^{3+}}$"},
                {"id": "sp_scn", "tier": "species", "title": r"$\ce{[Fe(SCN)]^{2+}}$"},
            ],
            "edges": [
                {"id": "e_ox", "source": "sp_fe2", "target": "sp_fe3", "kind": "transforms", "conditionLabel": "Cl2 氧化", "bidirectional": True},
                {"id": "e_red", "source": "sp_fe3", "target": "sp_fe2", "kind": "cross_link", "conditionLabel": "Fe 粉还原"},
                {"id": "e_eq", "source": "sp_fe3", "target": "sp_scn", "kind": "transforms", "conditionLabel": "SCN⁻ 可逆络合", "bidirectional": True},
            ],
        }
        _finalize_archetype_page_fields(chem_page, stage0=stage0_chem)
        edge_map = {e["id"]: e for e in chem_page["edges"]}
        assert edge_map["e_ox"]["bidirectional"] is False, "Contradictory bidirectional on one-way Cl2 oxidation must be cleared"
        assert edge_map["e_eq"]["bidirectional"] is True, "Genuine reversible equilibrium without opposite edge must stay bidirectional"

        # (B) Computer Science pathway_web with missing edges: fallback label must NOT say "反应转化"!
        mid_cs = "rm_c50000000001"
        catalog.upsert_material(
            content_id="c500000000000001",
            material_id=mid_cs,
            filename="os_proc.txt",
            title="操作系统进程状态转换",
            source_kind=SourceKind.FILE,
            status="ready",
        )
        store.ingest_units(mid_cs, filename="os_proc.txt", units=["操作系统 进程调度 算法"], unit="page", title="操作系统")
        stage0_cs = run_stage0_precheck(store, mid_cs)
        assert stage0_cs.subject_id == "cs"

        cs_page: dict[str, Any] = {
            "pageId": "pg_os",
            "title": "进程状态机",
            "primaryArchetype": "pathway_web",
            "pageSpan": [1, 1],
            "nodes": [
                {"id": "r_os", "tier": "root", "title": "进程状态机"},
                {"id": "s_ready", "tier": "concept", "title": "READY"},
                {"id": "s_run", "tier": "concept", "title": "RUNNING"},
            ],
            "edges": [],
        }
        _finalize_archetype_page_fields(cs_page, stage0=stage0_cs)
        assert cs_page["edges"][0]["conditionLabel"] == "状态转化"
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


def test_prompts_and_normalization_enforce_cross_discipline_accuracy() -> None:
    pw_prompt = _branch_curator_system_prompt("铁价态转化", "pathway_web")
    assert "严禁在单向反应或已存在反向边" in pw_prompt
    assert "formulas 必须为空 []" in pw_prompt

    ch_prompt = _branch_curator_system_prompt("古代制度演进", "chrono_causal_lane")
    assert "公元前/公元" in ch_prompt

    # Domain-neutral micro-example fallback step (no math-only wording for law/history)
    law_node = _normalize_sheet_node(
        {
            "id": "n_law_1",
            "title": "《民法典》第590条不可抗力",
            "microExample": {"stem": "甲公司因台风停运未能按期交货，迟延后又遇地震，是否免责？", "solutionSteps": []},
        },
        page_slug="law",
        default_parent_id="ks_root",
        material_id="rm_law00000001",
        default_locator=1,
        order_index=0,
        unit_count=10,
        archetype="decision_router",
    )
    assert "公式" not in law_node["microExample"]["solutionSteps"][0]


# ---------------------------------------------------------------------------
# 4. Subject Inference Across Full Curriculum Spectrum
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "title,sample,expected",
    [
        ("高等数学：微积分与常微分方程", "导数、不定积分与牛顿-莱布尼茨公式", "u_calc"),
        ("线性代数与矩阵分析", "特征值、行列式与正交对角化", "u_linalg"),
        ("概率论与数理统计", "贝叶斯公式、随机变量与马尔可夫链", "u_prob"),
        ("大学物理：电磁学与热力学", "麦克斯韦方程组与卡诺热机效率", "h_phys"),
        ("无机化学与有机化学精讲", "氧化还原反应、化学平衡与元素周期律", "h_chem"),
        ("分子生物学与遗传学", "细胞呼吸代谢与基因转录调控", "h_bio"),
        ("临床医学与药理学导论", "病理学机制、免疫学应答与内科学诊断", "med"),
        ("计算机科学：数据结构、操作系统与数据库", "算法复杂度、进程调度与事务隔离", "cs"),
        ("宏观经济学与金融学原理", "货币政策、财政乘数与计量经济学模型", "econ"),
        ("世界史与中国古代史纲要", "制度演进、文明史与近代史变迁", "history"),
        ("中华人民共和国民法典与刑法专题", "合同违约责任、宪法原则与诉讼法", "law"),
        ("中国古典文学与比较语言学", "格律诗修辞、哲学思辨与社会学视角", "general"),
    ],
)
def test_subject_inference_covers_all_curriculum_categories(title: str, sample: str, expected: str) -> None:
    assert _infer_subject_id(title, sample) == expected


# ---------------------------------------------------------------------------
# 5. Full End-to-End 9-Subject × 6-Archetype Stress Pipeline
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_full_curriculum_9_subjects_all_6_archetypes_pipeline_and_real_katex(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run extract_knowledge_sheet_deck across 9 distinct subjects spanning all 6 archetypes with real Node KaTeX."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        mid = "rm_a1150b000001"
        catalog = ReadingCatalogStore()
        catalog.upsert_material(
            content_id="a1150b0000000001",
            material_id=mid,
            filename="all_subjects_compendium.txt",
            title="全门类学科知识精编",
            source_kind=SourceKind.FILE,
            status="ready",
        )
        store = ReadingStore(catalog.root)
        base_units = [
            "1. 微积分基本定理：若 f 在 [a,b] 连续且 F'(x)=f(x)，则 ∫_a^b f(x)dx = F(b)-F(a)；推论含分部积分与换元积分。",
            "2. 电磁学与热力学：法拉第电磁感应定律 ∇×E = -∂B/∂t，真空光速 c = 1/√(μ0ε0)，卡诺效率 η_max = 1 - T_C/T_H。",
            "3. 铁三角价态转化：Fe 与非氧化性稀酸 H+ 生成 Fe2+，Fe2+ 被 Cl2 氧化为 Fe3+，Fe3+ 被 Fe 粉还原为 Fe2+，Fe3+ 与 SCN- 可逆络合生成 [Fe(SCN)]2+。",
            "4. 细胞呼吸与急性胸痛鉴别：葡萄糖经糖酵解生成丙酮酸净产 2 ATP；有氧经三羧酸循环与氧化磷酸化产约 30-32 ATP；ST段抬高怀疑 STEMI。",
            "5. 算法复杂度对照与操作系统状态机：快速排序平均 O(n log n) 最坏 O(n^2) 不稳定；归并排序 O(n log n) 稳定；堆排序 O(1) 额外空间。",
            "6. 宏观与金融：GDP 恒等式 Y = C + I + G + (X - M)，需求价格弹性 Ed，最低工资 $15/hr，CPI 篮子由 $10,000 升至 $15,000，GDP ¥100万亿。",
            "7. 世界与中国制度史：公元前221年秦统一六国行郡县制，49 BCE 凯撒渡卢比孔河，公元476年西罗马灭亡，1215年《大宪章》，1789年《人权宣言》。",
            "8. 《民法典》合同违约审查：第143条民事法律行为有效三要件，第577条违约责任，第590条不可抗力免责但迟延履行后发生不免责。",
            "9. 古典诗词格律：杜甫《登高》“无边落木萧萧下，不尽长江滚滚来”；苏轼《念奴娇·赤壁怀古》“大江东去，浪淘尽，千古风流人物”。",
        ]
        # 27 pages (3 pages per subject) — realistic multi-subject atlas scope (>20 pages)
        units = [f"{txt}\n（本节详述第 {sub_p} 页）" for txt in base_units for sub_p in (1, 2, 3)]
        outline = [
            OutlineEntry(locator=1, title="微积分与概率论", level=1),
            OutlineEntry(locator=4, title="电磁学与热力学", level=1),
            OutlineEntry(locator=7, title="无机铁三角与平衡", level=1),
            OutlineEntry(locator=10, title="生物代谢与医学鉴别", level=1),
            OutlineEntry(locator=13, title="算法与系统对照", level=1),
            OutlineEntry(locator=16, title="经济学与金融定价", level=1),
            OutlineEntry(locator=19, title="中外制度演进史", level=1),
            OutlineEntry(locator=22, title="民法典合同违约审查", level=1),
            OutlineEntry(locator=25, title="古典诗词格律与修辞", level=1),
        ]
        store.ingest_units(mid, filename="all_subjects_compendium.txt", units=units, unit="page", title="全门类学科知识精编", outline=outline)

        plan_pages = [
            {"pageId": "pg_math", "title": "微积分基本定理推导", "primaryArchetype": "axiom_derivation", "pageSpan": [1, 3], "branches": [{"branchId": "b_math", "title": "微积分双向推导", "pageSpan": [1, 3], "subConcepts": ["积分中值", "牛顿莱布尼茨", "分部积分"]}]},
            {"pageId": "pg_phys", "title": "麦克斯韦方程与热机", "primaryArchetype": "brace_taxonomy", "pageSpan": [4, 6], "branches": [{"branchId": "b_phys", "title": "电磁与热力学", "pageSpan": [4, 6], "subConcepts": ["法拉第定律", "卡诺热机"]}]},
            {"pageId": "pg_chem", "title": "铁三角价态转化路径网", "primaryArchetype": "pathway_web", "pageSpan": [7, 9], "branches": [{"branchId": "b_chem", "title": "铁价态转化", "pageSpan": [7, 9], "subConcepts": ["Fe", "Fe2+", "Fe3+", "[Fe(SCN)]2+"]}]},
            {"pageId": "pg_bio_med", "title": "细胞呼吸与胸痛鉴别", "primaryArchetype": "decision_router", "pageSpan": [10, 12], "branches": [{"branchId": "b_med", "title": "急性胸痛分诊", "pageSpan": [10, 12], "subConcepts": ["STEMI", "NSTEMI"]}]},
            {"pageId": "pg_cs", "title": "经典排序算法对照矩阵", "primaryArchetype": "contrast_matrix", "pageSpan": [13, 15], "branches": [{"branchId": "b_cs", "title": "排序复杂度对比", "pageSpan": [13, 15], "subConcepts": ["快速排序", "归并排序", "堆排序"]}]},
            {"pageId": "pg_econ", "title": "宏观核算与价格弹性", "primaryArchetype": "brace_taxonomy", "pageSpan": [16, 18], "branches": [{"branchId": "b_econ", "title": "国民收入与弹性", "pageSpan": [16, 18], "subConcepts": ["GDP支出法", "最低工资与CPI"]}]},
            {"pageId": "pg_hist", "title": "中外制度演进时序泳道", "primaryArchetype": "chrono_causal_lane", "pageSpan": [19, 21], "branches": [{"branchId": "b_hist", "title": "制度演进", "pageSpan": [19, 21], "subConcepts": ["秦郡县制", "西罗马灭亡", "大宪章"]}]},
            {"pageId": "pg_law", "title": "《民法典》违约责任审查", "primaryArchetype": "decision_router", "pageSpan": [22, 24], "branches": [{"branchId": "b_law", "title": "违约免责路由", "pageSpan": [22, 24], "subConcepts": ["迟延后不可抗力", "法定免责"]}]},
            {"pageId": "pg_lit", "title": "古典诗词格律与名篇", "primaryArchetype": "brace_taxonomy", "pageSpan": [25, 27], "branches": [{"branchId": "b_lit", "title": "唐宋诗词名篇", "pageSpan": [25, 27], "subConcepts": ["杜甫登高", "苏轼赤壁怀古"]}]},
        ]

        async def fake_complete(prompt: str, **kwargs: Any) -> str:
            if "Page Archetype:" not in prompt and "Material Title:" in prompt:
                return json.dumps({"atlasSplit": True, "pages": plan_pages}, ensure_ascii=False)
            return '{"nodes": [], "edges": []}'

        async def fake_stream(prompt: str, **kwargs: Any):
            if "微积分双向推导" in prompt:
                payload = {
                    "nodes": [
                        {"id": "m_up", "tier": "law", "axisPosition": "up_1", "title": "积分中值定理", "formulas": [{"id": "fm_mvt", "latex": r"\int_a^b f(x)\,dx = f(\xi)(b-a)", "isCoreLaw": False}], "sourceAnchors": [{"materialId": mid, "locator": 1, "quote": "若 f 在 [a,b] 连续", "groundingType": "verbatim_source"}]},
                        {"id": "m_ctr", "tier": "axiom", "axisPosition": "center", "title": "牛顿-莱布尼茨公式", "formulas": [{"id": "fm_ftc", "latex": r"\int_a^b f(x)\,dx = F(b) - F(a)", "isCoreLaw": True}], "redline": {"label": "前提红线", "text": "$f$ 在 $[a,b]$ 连续且 $F'=f$"}, "sourceAnchors": [{"materialId": mid, "locator": 1, "quote": "∫_a^b f(x)dx = F(b)-F(a)", "groundingType": "verbatim_source"}]},
                        {"id": "m_dn", "tier": "corollary", "axisPosition": "down_1", "title": "分部积分与换元", "formulas": [{"id": "fm_ibp", "latex": r"\int u\,dv = uv - \int v\,du", "isCoreLaw": False}], "sourceAnchors": [{"materialId": mid, "locator": 1, "quote": "推论含分部积分与换元积分", "groundingType": "verbatim_source"}]},
                    ],
                    "edges": [
                        {"source": "m_ctr", "target": "m_up", "kind": "derives_up", "conditionLabel": "闭区间连续"},
                        {"source": "m_ctr", "target": "m_dn", "kind": "derives_down", "conditionLabel": "乘积求导逆运算"},
                    ],
                }
            elif "电磁与热力学" in prompt:
                payload = {
                    "nodes": [
                        {"id": "ph1", "tier": "concept", "title": "法拉第电磁感应", "formulas": [{"id": "f_far", "latex": r"\nabla \times \mathbf{E} = -\frac{\partial \mathbf{B}}{\partial t}", "isCoreLaw": True}, {"id": "f_c", "latex": r"c = \frac{1}{\sqrt{\mu_0 \varepsilon_0}}", "isCoreLaw": False}], "slots": {"features": ["负号体现楞次定律：感应电动势阻碍磁通变化"]}, "sourceAnchors": [{"materialId": mid, "locator": 4, "quote": "法拉第电磁感应定律", "groundingType": "verbatim_source"}]},
                        {"id": "ph2", "tier": "concept", "title": "卡诺热机效率", "formulas": [{"id": "f_car", "latex": r"\eta_{\max} = 1 - \frac{T_C}{T_H}", "isCoreLaw": True}], "redline": {"label": "量纲红线", "text": "$T_C, T_H$ 必须用开尔文温度（$T/\\text{K} = t/\\text{℃} + 273.15$）"}, "sourceAnchors": [{"materialId": mid, "locator": 4, "quote": "卡诺效率", "groundingType": "verbatim_source"}]},
                    ],
                    "edges": [],
                }
            elif "铁价态转化" in prompt:
                payload = {
                    "nodes": [
                        {"id": "ch0", "tier": "species", "title": r"$\ce{Fe}$", "sourceAnchors": [{"materialId": mid, "locator": 7, "quote": "Fe 与稀酸 H+ 生成 Fe2+", "groundingType": "verbatim_source"}]},
                        {"id": "ch2", "tier": "species", "title": r"$\ce{Fe^{2+}}$", "formulas": [{"id": "f_fe2", "latex": r"\ce{Fe + 2H+ -> Fe^{2+} + H2 ^}", "isCoreLaw": False}], "sourceAnchors": [{"materialId": mid, "locator": 7, "quote": "Fe2+ 被 Cl2 氧化为 Fe3+", "groundingType": "verbatim_source"}]},
                        {"id": "ch3", "tier": "species", "title": r"$\ce{Fe^{3+}}$", "formulas": [{"id": "f_fe3", "latex": r"\ce{2Fe^{2+} + Cl2 -> 2Fe^{3+} + 2Cl-}", "isCoreLaw": True}], "sourceAnchors": [{"materialId": mid, "locator": 7, "quote": "Fe3+ 被 Fe 粉还原为 Fe2+", "groundingType": "verbatim_source"}]},
                        {"id": "ch4", "tier": "species", "title": r"$\ce{[Fe(SCN)]^{2+}}$", "formulas": [{"id": "f_scn", "latex": r"\ce{Fe^{3+} + SCN- <=> [Fe(SCN)]^{2+}}", "isCoreLaw": False}], "sourceAnchors": [{"materialId": mid, "locator": 7, "quote": "可逆络合生成 [Fe(SCN)]2+", "groundingType": "verbatim_source"}]},
                    ],
                    "edges": [
                        {"source": "ch0", "target": "ch2", "kind": "transforms", "conditionLabel": "非氧化性稀酸 $H^+$"},
                        # Intentionally pass buggy bidirectional=True here to verify backend Gate clears it automatically!
                        {"source": "ch2", "target": "ch3", "kind": "transforms", "conditionLabel": r"$\ce{Cl2}$ 氧化", "bidirectional": True},
                        {"source": "ch3", "target": "ch2", "kind": "cross_link", "conditionLabel": r"$\ce{Fe}$ 粉还原"},
                        {"source": "ch3", "target": "ch4", "kind": "transforms", "conditionLabel": r"$\ce{SCN-}$ 可逆络合", "bidirectional": True},
                    ],
                }
            elif "急性胸痛分诊" in prompt:
                payload = {
                    "nodes": [
                        {"id": "md0", "tier": "decision", "title": "12导联心电图 ST 段抬高？", "conditionBadge": {"lines": ["相邻两导联 ST 抬高 ≥ 1 mm"]}, "sourceAnchors": [{"materialId": mid, "locator": 10, "quote": "ST段抬高怀疑 STEMI", "groundingType": "verbatim_source"}]},
                        {"id": "md_y", "parentId": "md0", "tier": "concept", "title": "疑似 STEMI 急诊再灌注", "slots": {"features": ["优先急诊 PCI（门-球时间 ≤ 90 min）", "细胞有氧呼吸产约 30–32 ATP/葡萄糖"]}, "sourceAnchors": [{"materialId": mid, "locator": 10, "quote": "有氧经三羧酸循环与氧化磷酸化", "groundingType": "verbatim_source"}]},
                        {"id": "md_n", "parentId": "md0", "tier": "concept", "title": "动态监测 hs-cTn 鉴别 NSTEMI", "slots": {"features": ["无氧糖酵解净产 2 ATP 供急需"]}, "sourceAnchors": [{"materialId": mid, "locator": 10, "quote": "葡萄糖经糖酵解生成丙酮酸净产 2 ATP", "groundingType": "verbatim_source"}]},
                    ],
                    "edges": [
                        {"source": "md0", "target": "md_y", "kind": "decision_yes", "conditionLabel": "是（ST 抬高）"},
                        {"source": "md0", "target": "md_n", "kind": "decision_no", "conditionLabel": "否（无 ST 抬高）"},
                    ],
                }
            elif "排序复杂度对比" in prompt:
                payload = {
                    "nodes": [
                        {"id": "cs1", "tier": "concept", "title": "快速排序", "slots": {"features": ["平均 $O(n \\log n)$，最坏 $O(n^2)$"], "laws": ["原地分治、不稳定"]}, "redline": {"label": "退化风险", "text": "已排序序列选端枢轴退化为 $O(n^2)$"}, "sourceAnchors": [{"materialId": mid, "locator": 13, "quote": "快速排序平均 O(n log n) 最坏 O(n^2) 不稳定", "groundingType": "verbatim_source"}]},
                        {"id": "cs2", "tier": "concept", "title": "归并排序", "slots": {"features": ["稳定 $O(n \\log n)$"], "laws": ["额外空间 $O(n)$，适合外部排序"]}, "sourceAnchors": [{"materialId": mid, "locator": 13, "quote": "归并排序 O(n log n) 稳定", "groundingType": "verbatim_source"}]},
                        {"id": "cs3", "tier": "concept", "title": "堆排序", "slots": {"features": ["最坏 $O(n \\log n)$"], "laws": ["额外空间 $O(1)$，不稳定"]}, "sourceAnchors": [{"materialId": mid, "locator": 13, "quote": "堆排序 O(1) 额外空间", "groundingType": "verbatim_source"}]},
                    ],
                    "edges": [],
                }
            elif "国民收入与弹性" in prompt:
                payload = {
                    "nodes": [
                        {"id": "ec1", "tier": "concept", "title": "GDP 支出法恒等式", "formulas": [{"id": "f_gdp", "latex": r"Y = C + I + G + (X - M)", "isCoreLaw": True}], "slots": {"features": ["2020 年名义总量示例 ¥100万亿，不含中间品重复计算"]}, "sourceAnchors": [{"materialId": mid, "locator": 16, "quote": "GDP 恒等式 Y = C + I + G + (X - M)", "groundingType": "verbatim_source"}]},
                        {"id": "ec2", "tier": "concept", "title": "最低工资与 CPI 篮子", "formulas": [{"id": "f_ed", "latex": r"E_d = \frac{\Delta Q / Q}{\Delta P / P}", "isCoreLaw": False}], "slots": {"features": ["最低工资 $15/hr；CPI 篮子由 $10,000 升至 $15,000"]}, "sourceAnchors": [{"materialId": mid, "locator": 16, "quote": "最低工资 $15/hr", "groundingType": "verbatim_source"}]},
                    ],
                    "edges": [],
                }
            elif "制度演进" in prompt:
                payload = {
                    "nodes": [
                        {"id": "hi1", "tier": "milestone", "laneId": "lane_1", "title": "公元前221年 秦统一行郡县制", "slots": {"features": ["废分封、立郡县、书同文车同轨"]}, "sourceAnchors": [{"materialId": mid, "locator": 19, "quote": "公元前221年秦统一六国行郡县制", "groundingType": "verbatim_source"}]},
                        {"id": "hi2", "tier": "milestone", "laneId": "lane_1", "title": "公元476年 西罗马帝国灭亡", "slots": {"features": ["西欧步入封建采邑时代"]}, "sourceAnchors": [{"materialId": mid, "locator": 19, "quote": "公元476年西罗马灭亡", "groundingType": "verbatim_source"}]},
                        {"id": "hi3", "tier": "milestone", "laneId": "lane_1", "title": "1215年 英格兰《大宪章》", "slots": {"features": ["确立王在法下与征税同意原则"]}, "sourceAnchors": [{"materialId": mid, "locator": 19, "quote": "1215年《大宪章》", "groundingType": "verbatim_source"}]},
                    ],
                    "edges": [
                        {"source": "hi1", "target": "hi2", "kind": "causal_next", "conditionLabel": "古典帝国兴衰"},
                        {"source": "hi2", "target": "hi3", "kind": "causal_next", "conditionLabel": "中世纪封建限权"},
                    ],
                }
            elif "违约免责路由" in prompt:
                payload = {
                    "nodes": [
                        {"id": "lw0", "tier": "decision", "title": "《民法典》第590条：不可抗力是否发生在迟延履行之后？", "conditionBadge": {"lines": ["不能预见、不能避免且不能克服"]}, "sourceAnchors": [{"materialId": mid, "locator": 22, "quote": "第590条不可抗力免责", "groundingType": "verbatim_source"}]},
                        {"id": "lw_y", "parentId": "lw0", "tier": "concept", "title": "迟延履行后发生：不免责", "slots": {"features": ["按《民法典》第577条继续承担违约责任"]}, "sourceAnchors": [{"materialId": mid, "locator": 22, "quote": "迟延履行后发生不免责", "groundingType": "verbatim_source"}]},
                        {"id": "lw_n", "parentId": "lw0", "tier": "concept", "title": "按期履行中发生：部分或全部免责", "slots": {"features": ["须及时通知对方并在合理期限提供证明"]}, "sourceAnchors": [{"materialId": mid, "locator": 22, "quote": "第590条不可抗力免责", "groundingType": "verbatim_source"}]},
                    ],
                    "edges": [
                        {"source": "lw0", "target": "lw_y", "kind": "decision_yes", "conditionLabel": "是（迟延履行后发生）"},
                        {"source": "lw0", "target": "lw_n", "kind": "decision_no", "conditionLabel": "否（未迟延且已通知）"},
                    ],
                }
            else:
                payload = {
                    "nodes": [
                        {"id": "lt1", "tier": "concept", "title": "杜甫《登高》（七律）", "slots": {"features": ["无边落木萧萧下，不尽长江滚滚来", "颔联颈联工整对仗、借景抒情"]}, "sourceAnchors": [{"materialId": mid, "locator": 25, "quote": "无边落木萧萧下", "groundingType": "verbatim_source"}]},
                        {"id": "lt2", "tier": "concept", "title": "苏轼《念奴娇·赤壁怀古》", "slots": {"features": ["大江东去，浪淘尽，千古风流人物", "豪放词风，古今映照"]}, "sourceAnchors": [{"materialId": mid, "locator": 25, "quote": "大江东去，浪淘尽", "groundingType": "verbatim_source"}]},
                    ],
                    "edges": [],
                }
            yield json.dumps(payload, ensure_ascii=False)

        deck, report, _, status = await extract_knowledge_sheet_deck(
            store,
            mid,
            deck_id="ksd_all_9_subjects",
            db_path=tmp_path / "sessions.sqlite3",
            llm_complete=fake_complete,
            llm_stream=fake_stream,
            use_node_katex=True,
        )
        assert status == "ready"
        assert deck is not None
        validate_deck_schema(deck)

        # All 6 archetypes must be present in the final deck!
        present_archetypes = {p["primaryArchetype"] for p in deck["pages"]}
        assert present_archetypes == {
            "brace_taxonomy",
            "axiom_derivation",
            "contrast_matrix",
            "decision_router",
            "pathway_web",
            "chrono_causal_lane",
        }

        # Real Node KaTeX Gate 1 must pass 100% of formulas across Math + Physics + Chem (mhchem) + Econ!
        vsum = deck["verificationSummary"]
        assert vsum["totalFormulas"] >= 8
        assert vsum["katexPassed"] == vsum["totalFormulas"]
        assert vsum["katexFailedIds"] == []
        assert report["katex_failed_ids"] == []

        pages_by_id = {p["pageId"]: p for p in deck["pages"]}
        # Chemistry Cl2 oxidation edge MUST have contradictory bidirectional=True cleared, while SCN- stays True
        chem_edges = pages_by_id["pg_chem"]["edges"]
        cl2_edges = [e for e in chem_edges if "Cl2" in str(e.get("conditionLabel") or "")]
        scn_edges = [e for e in chem_edges if "SCN" in str(e.get("conditionLabel") or "")]
        assert cl2_edges and all(e.get("bidirectional") is False for e in cl2_edges)
        assert scn_edges and all(e.get("bidirectional") is True for e in scn_edges)

        # Economics currency literals MUST survive Gate 1 & Stage 0 intact
        econ_blob = json.dumps(pages_by_id["pg_econ"], ensure_ascii=False)
        assert "$15/hr" in econ_blob
        assert "$10,000" in econ_blob
        assert "$15,000" in econ_blob
        assert "¥100万亿" in econ_blob

        # Non-STEM humanities / law / history pages must have ZERO fabricated formulas
        for pid in ("pg_hist", "pg_law", "pg_lit"):
            assert all(not n.get("formulas") for n in pages_by_id[pid]["nodes"]), f"Unexpected fabricated formula in {pid}"
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


# ---------------------------------------------------------------------------
# 6. Heavy Multi-Page Budget / Rebalancing & Streaming Harvester Stress
# ---------------------------------------------------------------------------


def test_heavy_cross_subject_budget_rebalancing_a4_and_18_page_a3_stress() -> None:
    """Stress budget_and_split_pages + _rebalance_page_for_budget across all 11 subjects in A4 and 18 dense pages in A3."""
    subjects_and_archs = [
        ("u_calc", "brace_taxonomy", "微积分级数收敛判别", r"\sum_{n=1}^{\infty} \frac{1}{n^p}"),
        ("u_prob", "contrast_matrix", "常见概率分布对照", r"\Var(X) = \E[X^2] - (\E[X])^2"),
        ("h_phys", "axiom_derivation", "麦克斯韦电磁场公理体系", r"\nabla \times \mathbf{E} = -\frac{\partial \mathbf{B}}{\partial t}"),
        ("h_chem", "pathway_web", "铁氮硫元素价态转化网", r"\ce{2Fe^{2+} + Cl2 -> 2Fe^{3+} + 2Cl-}"),
        ("h_bio", "pathway_web", "细胞呼吸与光合作用耦合网", r"\ce{C6H12O6 + 6O2 -> 6CO2 + 6H2O}"),
        ("med", "decision_router", "急性胸痛与呼吸困难分诊", ""),
        ("cs", "contrast_matrix", "排序与图论算法复杂度", r"T(V, E) = O((V+E)\log V)"),
        ("econ", "brace_taxonomy", "宏观IS-LM与金融期权定价", r"C(S,t) = S N(d_1) - K e^{-r(T-t)} N(d_2)"),
        ("history", "chrono_causal_lane", "中外宪政与帝国演进史", ""),
        ("law", "decision_router", "《民法典》合同效力与违约审查", ""),
        ("general", "brace_taxonomy", "中国古典诗词流派与修辞", ""),
    ]

    def _build_dense_pages(page_count: int, aspect_target: str, cards_per_pillar: int) -> tuple[list[dict[str, Any]], set[str]]:
        dense_pages: list[dict[str, Any]] = []
        expected_ids: set[str] = set()
        for idx in range(page_count):
            subj, arch, title, latex = subjects_and_archs[idx % len(subjects_and_archs)]
            pid = f"pg_stress_{idx + 1}"
            rid = f"ks_s{idx + 1}_root"
            nodes: list[dict[str, Any]] = [
                {"id": rid, "parentId": None, "orderIndex": 0, "tier": "root", "zoomLevel": "L1", "title": f"{title}（第{idx + 1}讲）"}
            ]
            edges: list[dict[str, Any]] = []
            for p_i in range(2):
                p_id = f"ks_s{idx + 1}_p{p_i}"
                nodes.append(
                    {
                        "id": p_id,
                        "parentId": rid,
                        "orderIndex": p_i,
                        "tier": "axiom" if (arch == "axiom_derivation" and p_i == 0) else ("decision" if (arch == "decision_router" and p_i == 0) else "pillar"),
                        "zoomLevel": "L1",
                        "title": f"{title}支柱{p_i + 1}",
                        **({"axisPosition": "center"} if (arch == "axiom_derivation" and p_i == 0) else {}),
                        **({"laneId": f"lane_{p_i + 1}"} if arch == "chrono_causal_lane" else {}),
                    }
                )
                edges.append({"id": f"e_{p_id}", "source": rid, "target": p_id, "kind": "brace_child"})
                for c_i in range(cards_per_pillar):
                    cid = f"ks_s{idx + 1}_p{p_i}_c{c_i}"
                    expected_ids.add(cid)
                    card: dict[str, Any] = {
                        "id": cid,
                        "parentId": p_id,
                        "orderIndex": c_i,
                        "tier": "species" if arch == "pathway_web" else ("milestone" if arch == "chrono_causal_lane" else "concept"),
                        "zoomLevel": "L2" if c_i >= 2 else "L1",
                        "title": f"{title}要点{p_i + 1}-{c_i + 1}",
                        "slots": {
                            "features": [f"{subj}核心机理详述要点一（压力测试条目 {idx + 1}.{p_i + 1}.{c_i + 1}）"],
                            "laws": ["核心结论与适用边界条件说明（保持零知识错误）"],
                            "applications": ["典型跨章节迁移与考法辨析示例"],
                        },
                        "redline": {"label": "前提红线", "text": f"切勿混淆 {title} 的关键适用前提。"},
                        "sourceAnchors": [{"materialId": "rm_570000000001", "locator": idx + 1, "quote": title, "groundingType": "verbatim_source"}],
                    }
                    if latex:
                        card["formulas"] = [
                            {"id": f"f_{cid}", "latex": latex, "isCoreLaw": c_i == 0, "katexVerified": True}
                        ]
                    if arch == "chrono_causal_lane":
                        card["laneId"] = f"lane_{p_i + 1}"
                    nodes.append(card)
                    edges.append(
                        {
                            "id": f"e_{cid}",
                            "source": p_id,
                            "target": cid,
                            "kind": "transforms" if arch == "pathway_web" else ("causal_next" if arch == "chrono_causal_lane" else "brace_child"),
                        }
                    )
            page_obj: dict[str, Any] = {
                "pageId": pid,
                "pageOrder": idx,
                "title": f"{title}（第{idx + 1}讲）",
                "primaryArchetype": arch,
                "aspectTarget": aspect_target,
                "pageSpan": [idx + 1, idx + 1],
                "nodes": nodes,
                "edges": edges,
            }
            if arch == "contrast_matrix":
                cm_rows = [
                    {
                        "rowId": f"row_{n['id']}",
                        "nodeId": n["id"],
                        "itemLabel": n["title"],
                        "zoomLevel": n.get("zoomLevel", "L1"),
                        "cells": {
                            "core": f"${latex}$" if latex else f"{subj} 核心规律",
                            "bound": "关键前提与适用边界",
                            "redline": "易错点辨析",
                        },
                    }
                    for n in nodes
                    if n.get("tier") == "concept"
                ]
                page_obj["contrastMatrix"] = {
                    "groups": [
                        {
                            "groupId": f"grp_{pid}",
                            "title": f"{title}多维对照",
                            "columns": [
                                {"key": "core", "label": "核心表达", "isClozeTarget": True},
                                {"key": "bound", "label": "适用条件", "isClozeTarget": False},
                                {"key": "redline", "label": "前提红线", "isClozeTarget": True, "isRedlineColumn": True},
                            ],
                            "rows": cm_rows,
                        }
                    ]
                }
            elif arch == "axiom_derivation":
                page_obj["layoutConfig"] = {"direction": "BIDIRECTIONAL_Y", "centerAxiomNodeId": f"ks_s{idx + 1}_p0"}
            elif arch == "chrono_causal_lane":
                page_obj["layoutConfig"] = {
                    "direction": "LR",
                    "lanes": [
                        {"laneId": "lane_1", "label": "东亚制度", "timeMarker": "公元前221年–1911年"},
                        {"laneId": "lane_2", "label": "欧洲宪政", "timeMarker": "49 BCE–1945年"},
                    ],
                }
            elif arch == "pathway_web":
                page_obj["layoutConfig"] = {"direction": "LR", "elkAlgorithm": "layered"}
            elif arch == "decision_router":
                page_obj["layoutConfig"] = {"direction": "TB", "maxDepth": 4}
            else:
                page_obj["layoutConfig"] = {"direction": "LR", "rootOrientation": "vertical_rl", "maxDepth": 4}
            dense_pages.append(page_obj)
        return dense_pages, expected_ids

    # Stress 1: 11 distinct subjects in A4 landscape (fits within <=24 page A4 budget after rebalancing)
    a4_pages, a4_expected = _build_dense_pages(11, "a4_landscape", cards_per_pillar=3)
    a4_rebalanced: list[dict[str, Any]] = []
    for p in a4_pages:
        a4_rebalanced.extend(_rebalance_page_for_budget(p))
    a4_final, a4_ov, _ = budget_and_split_pages(a4_rebalanced, synthesize_overview=True)
    verify_budget(a4_final)
    validate_deck_schema(
        {
            "schemaVersion": "1.0.0",
            "deckId": "ksd_stress_11subj_a4",
            "title": "全门类11学科A4压力测试图集",
            "subjectId": "general",
            "language": "zh",
            "sources": [{"materialId": "rm_570000000001", "role": "textbook"}],
            "atlasOverviewPageId": a4_ov,
            "pages": a4_final,
            "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
        }
    )
    a4_surviving = {n["id"] for p in a4_final for n in p["nodes"]}
    assert not (a4_expected - a4_surviving), f"A4 rebalancer dropped cards: {a4_expected - a4_surviving}"
    assert "contrast_matrix" in {p["primaryArchetype"] for p in a4_final}, "Expected real contrast_matrix pages in A4 budget stress"

    # Stress 2: 18 ultra-dense multi-subject pages in A3 poster mode (fits cleanly within 24 pages, zero dropped cards)
    a3_pages, a3_expected = _build_dense_pages(18, "a3_poster", cards_per_pillar=4)
    a3_rebalanced: list[dict[str, Any]] = []
    for p in a3_pages:
        a3_rebalanced.extend(_rebalance_page_for_budget(p))
    a3_final, a3_ov, _ = budget_and_split_pages(a3_rebalanced, synthesize_overview=True)
    verify_budget(a3_final)
    validate_deck_schema(
        {
            "schemaVersion": "1.0.0",
            "deckId": "ksd_stress_18ch_a3",
            "title": "全门类18讲A3海报压力测试图集",
            "subjectId": "general",
            "language": "zh",
            "sources": [{"materialId": "rm_570000000001", "role": "textbook"}],
            "atlasOverviewPageId": a3_ov,
            "pages": a3_final,
            "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
        }
    )
    a3_surviving = {n["id"] for p in a3_final for n in p["nodes"]}
    assert not (a3_expected - a3_surviving), f"A3 rebalancer dropped cards: {a3_expected - a3_surviving}"


def test_incremental_harvester_stress_with_40_multidiscipline_nodes_chunked_irregularly() -> None:
    """Stream 40 dense cross-subject nodes containing chemistry braces, quotes, LaTeX, and currency in tiny chunks."""
    nodes = [
        {
            "id": f"n_hv_{i}",
            "tier": "concept",
            "title": f"条目{i}: 反应 \\ce{{Fe^{{3+}} + SCN-}} 与条款《民法典》第{500 + i}条 ($15/hr)",
            "slots": {"features": [f"要点 {i}：含引号“无边落木萧萧下”与大括号 {{a,b}}"]},
            "formulas": [{"id": f"f_{i}", "latex": r"\ce{2Fe^{2+} + Cl2 -> 2Fe^{3+} + 2Cl-}"}] if i % 2 == 0 else [],
        }
        for i in range(40)
    ]
    raw = json.dumps({"nodes": nodes, "edges": []}, ensure_ascii=False)
    harvester = IncrementalNodeHarvester()
    harvested: list[dict[str, Any]] = []
    # Feed in irregular prime-sized byte slices (7, 13, 29 chars) to stress partial token boundaries
    pos = 0
    step_cycle = (7, 13, 29, 3, 19)
    step_i = 0
    while pos < len(raw):
        sz = step_cycle[step_i % len(step_cycle)]
        harvested.extend(harvester.feed(raw[pos : pos + sz]))
        pos += sz
        step_i += 1
    assert len(harvested) == 40
    assert [n["id"] for n in harvested] == [f"n_hv_{i}" for i in range(40)]


# ---------------------------------------------------------------------------
# 7. Adversarial Cross-Subject Regressions (Currency Ranges, SI Units,
#    Type1 Shielding, SymPy State Reassignment & Branch Expansion Invariants)
# ---------------------------------------------------------------------------


def test_currency_ranges_and_scientific_unit_math_spans_zero_corruption() -> None:
    """Compact currency ranges/units stay prose while SI-unit & numeric-variable inline math stay valid spans."""
    span_cases = [
        ("价格区间 $10-$20，需求弹性 $E_d = -1.5$", ["$E_d = -1.5$"], None),
        ("价格从$15/hr涨到$20/hr", [], None),
        ("售价 $15/件，涨至 $20/件", [], None),
        ("油价 $80/桶 创年内新高", [], None),
        ("电价 $0.15/kWh 同比上涨", [], None),
        ("预算($10,$20)分配", [], None),
        ("区间 $10–$20 与 $10~$20", [], None),
        ("波长 $500 nm$ 光子能量 $2.48 eV$", ["$500 nm$", "$2.48 eV$"], None),
        ("系数满足 $2 x$ 与 $3 y$", ["$2 x$", "$3 y$"], None),
        ("温度 $25 ℃$ 压强 $200 atm$ 焓变 $100 kJ$", ["$25 ℃$", "$200 atm$", "$100 kJ$"], None),
        ("单次工资 $15/hr 和坏公式 $x^2 + 1", [], 17),
        ("坏公式 $2 + 3 = 5", [], 4),
        ("坏公式 $2 / 3", [], 4),
    ]
    for text, expected_spans, expected_unclosed in span_cases:
        spans, unclosed = _find_math_spans(text)
        assert [text[s:e] for s, e in spans] == expected_spans, f"Wrong spans for: {text}"
        assert unclosed == expected_unclosed, f"Wrong unclosed offset for: {text}"

    deck: dict[str, Any] = {
        "pages": [
            {
                "nodes": [
                    {
                        "id": "n_mix",
                        "slots": {
                            "features": [
                                "售价 $15/件，涨至 $20/件；油价 $80/桶；电价 $0.15/kWh。",
                                "波长 $500 nm$ 光子能量 $2.48 eV$，温度 $25 ℃$，压强 $200 atm$。",
                            ]
                        },
                    }
                ],
                "edges": [],
            }
        ]
    }
    apply_gate1_katex(deck, use_node_katex=False)
    feats = deck["pages"][0]["nodes"][0]["slots"]["features"]
    assert feats[0] == "售价 $15/件，涨至 $20/件；油价 $80/桶；电价 $0.15/kWh。"
    assert feats[1] == "波长 $500 nm$ 光子能量 $2.48 eV$，温度 $25 ℃$，压强 $200 atm$。"


def test_type1_shielding_protects_tight_currency_cs_paths_citations_and_bm_recovery() -> None:
    """Type1 shielding protects 2024¥100, 人民币¥100, ¥ 100, .git/, a.out/, p. 12/, 2 D 3D while keeping real repairs."""
    mixed = "2024¥100 与人民币¥100万亿，价格 ¥ 100，目录 .git/ 与 a.out/，参见 p. 12/，空间 2 D 3D；函数 f .t/ D 3 - 2t 且 t ¥ 2 且 t £ 5。"
    repaired, cnt = _safe_repair_type1_math_text(mixed)
    assert cnt >= 4
    for keep in ("2024¥100", "人民币¥100万亿", "¥ 100", ".git/", "a.out/", "p. 12/", "2 D 3D"):
        assert keep in repaired, f"Corrupted token {keep}: {repaired}"
    for fixed in ("f(t) = 3 - 2t", "t ≥ 2", "t ≤ 5"):
        assert fixed in repaired, f"Missed Type1 fix {fixed}: {repaired}"

    # Level-1 control recovery must also recover curated macro \bm{F} from corrupted \x08m{F}
    recovered = recover_ascii_control_chars('{"latex": "\x08m{F} = m\x08m{a}"}')
    assert r"\\bm{F}" in recovered and r"\\bm{a}" in recovered


def test_sympy_safe_reassignment_across_all_subjects_and_keeps_real_errors_flagged() -> None:
    """Before/after state updates in Econ/CS/Chem/Phys/Med must not false-flag while real arithmetic errors still flag."""
    examples: dict[str, dict[str, Any]] = {
        "econ_valid": {
            "stem": "商品初始价格 $P = 10$，涨价后 $P = 12$，需求量由 $Q = 100$ 降至 $Q = 80$，求需求价格弹性。",
            "solutionSteps": [
                r"价格变动率 $\Delta P / P = (12 - 10) / 10 = 0.2$",
                r"需求变动率 $\Delta Q / Q = (80 - 100) / 100 = -0.2$",
                r"需求价格弹性 $E_d = -0.2 / 0.2 = -1$",
            ],
            "keyResultLatex": r"E_d = -1",
        },
        "econ_real_error": {
            "stem": "商品初始价格 $P = 10$，涨价后 $P = 12$，求价格变动率。",
            "solutionSteps": [r"价格变动率 $(12 - 10) / 10 = 0.5$"],
            "keyResultLatex": r"0.5",
        },
        "cs_loop": {
            "stem": "跟踪循环变量变化：初始 $i = 0$，每次迭代执行 $i = i + 1$，共 3 次。",
            "solutionSteps": ["初始 $i = 0$", "第 1 轮后 $i = 1$", "第 2 轮后 $i = 2$", "第 3 轮后 $i = 3$"],
            "keyResultLatex": r"i = 3",
        },
        "chem_eq": {
            "stem": r"容器内初始浓度 $c = 1.0\text{ mol/L}$，达到化学平衡时 $c = 0.6\text{ mol/L}$，求转化率。",
            "solutionSteps": [r"消耗浓度 $\Delta c = 1.0 - 0.6 = 0.4\text{ mol/L}$", r"转化率 $\alpha = 0.4 / 1.0 = 0.4$"],
            "keyResultLatex": r"\alpha = 0.4",
        },
        "phys_vel": {
            "stem": r"物体初速度 $v = 0\text{ m/s}$，加速度 $a = 5\text{ m/s}^2$，经 $t = 4\text{ s}$ 后速度为多少？",
            "solutionSteps": [r"由 $v = v_0 + a t = 0 + 5 \times 4 = 20\text{ m/s}$"],
            "keyResultLatex": r"v = 20\text{ m/s}",
        },
        "med_bp": {
            "stem": r"患者入院血压 $SBP = 160\text{ mmHg}$，用药后降至 $SBP = 130\text{ mmHg}$，降幅多少？",
            "solutionSteps": [r"降幅 $\Delta SBP = 160 - 130 = 30\text{ mmHg}$"],
            "keyResultLatex": r"\Delta SBP = 30\text{ mmHg}",
        },
        "math_wrong_arith": {
            "stem": "求 $2 + 2$。",
            "solutionSteps": ["计算 $2 + 2 = 5$"],
            "keyResultLatex": r"2 + 2 = 5",
        },
        "math_wrong_bound": {
            "stem": "已知 $x = 2$，求 $x + 3$。",
            "solutionSteps": ["代入得 $x + 3 = 6$"],
            "keyResultLatex": r"6",
        },
    }
    deck: dict[str, Any] = {
        "pages": [
            {
                "pageId": "pg_sympy",
                "nodes": [{"id": nid, "title": nid, "microExample": ex} for nid, ex in examples.items()],
            }
        ],
        "verificationSummary": {},
    }
    res = check_deck_sympy_safe(deck)
    by_id = {n["id"]: n["microExample"]["sympyVerified"] for n in deck["pages"][0]["nodes"]}
    assert by_id["econ_valid"] == "verified"
    assert by_id["chem_eq"] == "verified"
    assert by_id["phys_vel"] == "verified"
    assert by_id["med_bp"] == "verified"
    assert by_id["cs_loop"] != "flagged"
    assert set(res["sympyFlaggedIds"]) == {"econ_real_error", "math_wrong_arith", "math_wrong_bound"}
    assert by_id["econ_real_error"] == "flagged"
    assert by_id["math_wrong_arith"] == "flagged"
    assert by_id["math_wrong_bound"] == "flagged"


def test_branch_expand_protects_axiom_center_and_clears_pathway_contradictory_bidirectional() -> None:
    """Expanding a center axiom must never duplicate axisPosition='center'; pathway expand clears contradictory bidirectional."""
    ax_page: dict[str, Any] = {
        "pageId": "pg_ax",
        "primaryArchetype": "axiom_derivation",
        "nodes": [
            {"id": "ax_u", "tier": "law", "axisPosition": "up_1", "title": "前置"},
            {"id": "ax_c", "tier": "axiom", "axisPosition": "center", "title": "牛顿-莱布尼茨公式"},
            {"id": "ax_d", "tier": "corollary", "axisPosition": "down_1", "title": "分部积分"},
        ],
        "edges": [],
    }
    _validate_and_apply_branch_ops(
        ax_page,
        "ax_c",
        [
            {
                "op": "upsert_node",
                "node": {"id": "ax_new", "parentId": "ax_c", "tier": "corollary", "title": "换元积分法"},
            }
        ],
    )
    ax_nodes = {n["id"]: n for n in ax_page["nodes"]}
    assert ax_nodes["ax_new"]["axisPosition"] == "down_1"
    assert sum(1 for n in ax_page["nodes"] if n.get("axisPosition") == "center") == 1

    pw_page: dict[str, Any] = {
        "pageId": "pg_pw",
        "primaryArchetype": "pathway_web",
        "nodes": [
            {"id": "fe2", "parentId": "root_pw", "tier": "species", "title": "Fe2+"},
            {"id": "fe3", "parentId": "fe2", "tier": "species", "title": "Fe3+"},
        ],
        "edges": [
            {"id": "e1", "source": "fe2", "target": "fe3", "kind": "transforms", "conditionLabel": "Cl2", "bidirectional": True},
        ],
    }
    _validate_and_apply_branch_ops(
        pw_page,
        "fe2",
        [
            {
                "op": "upsert_edge",
                "edge": {"id": "e2", "source": "fe3", "target": "fe2", "kind": "cross_link", "conditionLabel": "Fe 粉还原"},
            }
        ],
    )
    e_by_id = {e["id"]: e for e in pw_page["edges"]}
    assert e_by_id["e1"]["bidirectional"] is False
