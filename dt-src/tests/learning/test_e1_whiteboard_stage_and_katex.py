"""E1 T4 tests: Whiteboard Stage Refactor, KaTeX Anti-Split & 57 Headings Cleanup."""

from __future__ import annotations

import ast
import gzip
import json
from pathlib import Path
import re

import pytest

from deeptutor.learning import whiteboard_compiler
from deeptutor.learning.atlas import offline_tutor_store as store
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
)
from deeptutor.learning.whiteboard_compiler import (
    DiagramSvgBlock,
    FormulaAnatomyCardSpec,
    KitLabBlock,
    MicroChartBlock,
    WhiteboardLessonDeck,
    _clean_student_heading,
    _compile_source_a,
    _normalize_board_katex,
    compile_whiteboard_deck,
)

_ATLAS_ROOT = Path(store.__file__).resolve().parent
_PACKS_ROOT = _ATLAS_ROOT / "offline_packs"

_FORBIDDEN_INTERNAL_MARKERS_RE = re.compile(
    r"(?:"
    r"【缺口[①-⑩\d]+】"
    r"|\[补缺\]"
    r"|【补缺】"
    r"|\[整章补齐\]"
    r"|\[修正[^\]]*\]"
    r"|（修正[^）]*）"
    r"|\bpep_2012\b"
    r"|\bM0\s*[:：]"
    r")"
)


def test_suggested_questions_keep_complete_labels_and_offline_follow_ups() -> None:
    card = {"boundary_counterexample_zh": "反例", "top3_pitfalls_zh": [{"tip_zh": "先查条件"}]}
    questions = whiteboard_compiler._build_suggested_questions(
        r"洛必达法则【$0/0, \infty/\infty$】前提检验与失效陷阱", card
    )
    assert "洛必达法则" in questions[0]
    assert "反例" in questions[1]
    assert "误区" in questions[2]
    assert all(store.PREBAKED_INTENT_RE.search(q) for q in questions)
    assert all("…" not in q and q.count("【") == q.count("】") for q in questions)

    english = whiteboard_compiler._build_suggested_questions(
        r"Implicit differentiation (with $x^2+y^2=1$)", is_intl=True
    )
    assert "Implicit differentiation" in english[0]
    assert all("…" not in q and q.count("(") == q.count(")") for q in english)
    assert all(store.PREBAKED_INTENT_RE.search(q) for q in english)
    for prompts in (questions, english):
        for q, kind in zip(prompts, ("everyday_analogy", "boundary", "top3_pitfalls"), strict=True):
            reply = store.match_prebaked_reply("u_calc.u03.t05.s1", "s1", q)
            assert reply and reply["kind"] == kind, (q, (reply or {}).get("kind"))
    for query, kind in (("Give an example", "everyday_analogy"), ("Counterexamples?", "boundary")):
        reply = store.match_prebaked_reply("u_calc.u03.t05.s1", "s1", query)
        assert reply and reply["kind"] == kind

    # Free-form material titles can be much longer than the curriculum.
    long_name = "下列几种直线的位置关系与判别条件" * 31
    assert all(len(q) <= 120 for q in whiteboard_compiler._build_suggested_questions(long_name))


def test_suggested_questions_never_cut_curriculum_titles_in_mid_expression() -> None:
    subjects = _ATLAS_ROOT / "subjects"
    plans = sorted(subjects.glob("*/curriculum_plan.json"))
    assert subjects / "u_calc/curriculum_plan.json" in plans
    for path in plans:
        for unit in json.loads(path.read_text(encoding="utf-8"))["units"]:
            for topic in unit["topics"]:
                title = topic["title_zh"]
                questions = whiteboard_compiler._build_suggested_questions(title)
                assert len(questions) == 3
                for q in questions:
                    assert not ("…" in q and "…" not in title), (title, q)
                    assert q.count("$") % 2 == 0, (title, q)
                    assert q.count("【") == q.count("】"), (title, q)
                    assert q.count("（") == q.count("）"), (title, q)


def test_whiteboard_compiler_zero_heavy_or_api_top_level_imports() -> None:
    src = Path(whiteboard_compiler.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden = ("sympy", "pypdfium2", "jsonschema", "fastapi", "electron", "deeptutor.api")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(forbidden), f"Forbidden import: {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(forbidden), f"Forbidden import-from: {node.module}"


def test_clean_student_heading_strips_all_internal_markers() -> None:
    samples = [
        ("【缺口①】分布函数 $F(x)$ 规范三性质与右连续性", "分布函数 $F(x)$ 规范三性质与右连续性"),
        ("【缺口⑩】参数估计易错点", "参数估计易错点"),
        ("[补缺] 弧微分、曲率、曲率半径与曲率圆", "弧微分、曲率、曲率半径与曲率圆"),
        ("【补缺】极坐标面积", "极坐标面积"),
        ("[整章补齐] 向量代数与空间解析几何", "向量代数与空间解析几何"),
        ("[修正 `m7.k5` 先置] 二阶常系数齐次方程", "二阶常系数齐次方程"),
        ("一元微分学（修正版）", "一元微分学"),
        ("可直接加热、垫陶土网（pep_2012 旧称石棉网）加热", "可直接加热、垫陶土网加热"),
        ("实验室制氧反应（兼容 pep_2012 拓展）与分解反应", "实验室制氧反应与分解反应"),
        ("基础概念 pep_2012 说明", "基础概念 说明"),
        ("M0: 符号函数与反三角基础", "符号函数与反三角基础"),
        ("M0：常见三角降幂公式", "常见三角降幂公式"),
        ("分布函数与跳跃点（0 依赖选必三排列组合）", "分布函数与跳跃点"),
        ("直觉引入（必做 M1）", "直觉引入"),
        ("公式结构（必修三 Ch.2）", "公式结构"),
    ]
    for raw, expected in samples:
        cleaned = _clean_student_heading(raw)
        assert cleaned == expected
        assert not _FORBIDDEN_INTERNAL_MARKERS_RE.search(cleaned)


def test_all_1212_whiteboard_frames_and_curriculum_markers_clean_after_compile() -> None:
    # Verify across all 1212 offline whiteboard frames that compiled output contains 0 leaked markers
    wb_shards = sorted((_PACKS_ROOT / "whiteboard_frames").glob("*.jsonl.gz"))
    assert len(wb_shards) == 10
    compiled_count = 0
    for shard in wb_shards:
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                compiled_count += 1
                kid = (row.get("sub_kc_ids") or [row.get("topic_id")])[0]
                deck = compile_whiteboard_deck(kid, path_id="e1_audit")
                assert not _FORBIDDEN_INTERNAL_MARKERS_RE.search(deck.feynman_intuition_zh)
                for q in deck.suggested_questions_zh:
                    assert not _FORBIDDEN_INTERNAL_MARKERS_RE.search(q)
                if deck.persistent_visual is not None:
                    pv_title = getattr(
                        deck.persistent_visual,
                        "title",
                        getattr(
                            deck.persistent_visual,
                            "caption",
                            getattr(deck.persistent_visual, "title_zh", ""),
                        ),
                    )
                    assert not _FORBIDDEN_INTERNAL_MARKERS_RE.search(pv_title)
                for fr in deck.frames:
                    assert not _FORBIDDEN_INTERNAL_MARKERS_RE.search(fr.keypoint_zh)
                    for blk in fr.blocks:
                        if blk.kind == "concept_heading":
                            assert not _FORBIDDEN_INTERNAL_MARKERS_RE.search(blk.title)
                            assert not _FORBIDDEN_INTERNAL_MARKERS_RE.search(blk.subtitle)
                        elif blk.kind == "board_markdown":
                            for md_line in blk.markdown.splitlines():
                                if md_line.lstrip().startswith("#"):
                                    assert not _FORBIDDEN_INTERNAL_MARKERS_RE.search(md_line)
    assert compiled_count == 1212

    # Also verify all u_calc/u_prob curriculum_plan titles & j_chem pep_2012 names sanitize cleanly
    for subj in ("u_calc", "u_prob"):
        plan = json.loads(
            (_ATLAS_ROOT / "subjects" / subj / "curriculum_plan.json").read_text(encoding="utf-8")
        )
        for unit in plan.get("units", []):
            for topic in unit.get("topics", []):
                cleaned = _clean_student_heading(topic.get("title_zh", ""))
                assert not _FORBIDDEN_INTERNAL_MARKERS_RE.search(cleaned), f"{subj}: {cleaned}"
    for unit_name in ("u01.json", "u02.json"):
        unit_obj = json.loads(
            (_ATLAS_ROOT / "subjects" / "j_chem" / "units" / unit_name).read_text(encoding="utf-8")
        )
        for kc in unit_obj.get("sub_kcs", []):
            cleaned = _clean_student_heading(kc.get("name_zh", ""))
            assert not _FORBIDDEN_INTERNAL_MARKERS_RE.search(cleaned), (
                f"j_chem/{unit_name}: {cleaned}"
            )


def test_retires_thin_frame_cross_frame_bleed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "get_diagram_v2", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        store,
        "get_feynman_card",
        lambda _kp: {
            "intuition_30s_zh": "FEYNMAN_SHOULD_NOT_BLEED_INTO_FRAME",
            "why_invent_zh": "WHY_INVENT_SHOULD_NOT_BLEED",
            "boundary_counterexample_zh": "BOUNDARY_SHOULD_NOT_BLEED",
            "top3_pitfalls_zh": [{"tip_zh": "PITFALL_SHOULD_NOT_BLEED"}],
        },
    )

    record = {
        "topic_id": "u_calc.u01.t01",
        "subject_id": "u_calc",
        "topic_name_zh": "[补缺] 极限定义",
        "formula_anatomy_card": {
            "title_zh": "极限公式解剖",
            "hero_formula_latex": r"\lim_{x\to 0} f(x) = L",
            "top_trap": {
                "trap_zh": "TOP_TRAP_SHOULD_NOT_BLEED",
                "counterexample_zh": "COUNTER_SHOULD_NOT_BLEED",
            },
        },
        "frames": [
            {
                "frame_id": "f1",
                "heading_zh": "引入",
                "board_markdown_zh": "## 【缺口①】第一帧板书\n\n核心直觉说明。",
            },
            {"frame_id": "f2", "heading_zh": "展开", "board_markdown_zh": "第二帧展开推导。"},
            {"frame_id": "f3", "heading_zh": "核对", "board_markdown_zh": "注意端点是否取等号。"},
            {"frame_id": "f4", "heading_zh": "收尾", "board_markdown_zh": "再核对一次条件。"},
        ],
    }

    deck = _compile_source_a(
        record,
        kp_id="u_calc.u01.t01.s1",
        path_id="path_calc",
        topic_id="u_calc.u01.t01",
        subject_id="u_calc",
    )

    f1_md = next(b for b in deck.frames[0].blocks if b.kind == "board_markdown").markdown
    assert "【缺口①】" not in f1_md
    assert "## 第一帧板书" in f1_md

    f3_md = next(b for b in deck.frames[2].blocks if b.kind == "board_markdown").markdown
    f4_md = next(b for b in deck.frames[3].blocks if b.kind == "board_markdown").markdown
    assert f3_md == "注意端点是否取等号。"
    assert f4_md == "再核对一次条件。"
    for bleed_token in (
        "TOP_TRAP_SHOULD_NOT_BLEED",
        "PITFALL_SHOULD_NOT_BLEED",
        "BOUNDARY_SHOULD_NOT_BLEED",
        "FEYNMAN_SHOULD_NOT_BLEED",
        "避坑要点",
        "迁移自检",
    ):
        assert bleed_token not in f3_md
        assert bleed_token not in f4_md


def test_persistent_visual_priority_feynman_and_suggested_questions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Backward compatibility: deck validates without new fields
    legacy_payload = {
        "schema_version": 1,
        "deck_id": "deck:legacy:1",
        "path_id": "p1",
        "kp_id": "kp1",
        "source_mode": "offline_compiled",
        "total_frames": 1,
        "frames": [],
        "estimated_minutes": 1.0,
    }
    legacy_deck = WhiteboardLessonDeck.model_validate(legacy_payload)
    assert legacy_deck.persistent_visual is None
    assert legacy_deck.feynman_intuition_zh == ""
    assert legacy_deck.suggested_questions_zh == []

    # Priority 1: KitLabBlock beats DiagramSvgBlock, FormulaAnatomyCard, dmc_spec
    kit_deck = compile_whiteboard_deck("j_math.u08.t09.s1", path_id="sweep_path")
    assert isinstance(kit_deck.persistent_visual, KitLabBlock)
    assert len(kit_deck.suggested_questions_zh) == 3

    # Priority 2: DiagramSvgBlock beats FormulaAnatomyCard & dmc_spec when KitLabBlock is absent
    monkeypatch.setattr(whiteboard_compiler, "_resolve_kit_lab_block", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        store,
        "get_diagram_v2",
        lambda *_a, **_kw: {
            "rendered_svg": "<svg viewBox='0 0 100 100'><circle cx='50' cy='50' r='10'/></svg>",
            "name_zh": "[补缺] 几何图解 SO2",
            "problem_id": "diag_1",
        },
    )
    monkeypatch.setattr(
        store,
        "get_feynman_card",
        lambda _kp: {
            "intuition_30s_zh": "【缺口②】SO2 溶解于 H2O 生成亚硫酸，注意 x <= 1 时成立。",
            "boundary_counterexample_zh": "温度过高时平衡逆移。",
            "top3_pitfalls_zh": [{"tip_zh": "不要漏掉可逆符号"}],
        },
    )
    base_record = {
        "topic_id": "j_chem.u01.t01",
        "subject_id": "j_chem",
        "topic_name_zh": "【缺口①】二氧化硫性质",
        "formula_anatomy_card": {
            "title_zh": "反应解剖",
            "hero_formula_latex": r"\mathrm{SO_2 + H_2O \rightleftharpoons H_2SO_3}",
        },
        "declarative_micro_chart": {
            "chart_type": "contrast_pair_card",
            "title_zh": "对照卡",
            "data": {
                "left": {"heading": "A", "bullets": ["SO2"]},
                "right": {"heading": "B", "bullets": ["CO2"]},
            },
        },
        "frames": [
            {
                "frame_id": "f1",
                "heading_zh": "引入",
                "board_markdown_zh": "SO2 与 H2O 反应",
                "quick_check": {
                    "question_zh": "检验 SO2 用什么试剂？",
                    "expected_answer_canonical": "品红",
                },
            },
            {"frame_id": "f2", "heading_zh": "深化", "board_markdown_zh": "x <= 1"},
        ],
    }
    diag_deck = _compile_source_a(
        base_record,
        kp_id="j_chem.u01.t01.s1",
        path_id="p_chem",
        topic_id="j_chem.u01.t01",
        subject_id="j_chem",
    )
    assert isinstance(diag_deck.persistent_visual, DiagramSvgBlock)
    assert "[补缺]" not in diag_deck.persistent_visual.caption
    assert r"$\mathrm{SO_2}$" in diag_deck.persistent_visual.caption
    assert "【缺口②】" not in diag_deck.feynman_intuition_zh
    assert r"$\mathrm{SO_2}$" in diag_deck.feynman_intuition_zh
    assert r"$\mathrm{H_2O}$" in diag_deck.feynman_intuition_zh
    assert len(diag_deck.suggested_questions_zh) == 3
    assert diag_deck.frames[0].quick_check is not None
    assert r"$\mathrm{SO_2}$" in diag_deck.frames[0].quick_check.question_zh

    # Priority 3: FormulaAnatomyCard beats dmc_spec when KitLabBlock and DiagramSvgBlock are absent
    monkeypatch.setattr(store, "get_diagram_v2", lambda *_a, **_kw: None)
    anat_deck = _compile_source_a(
        base_record,
        kp_id="j_chem.u01.t01.s1",
        path_id="p_chem",
        topic_id="j_chem.u01.t01",
        subject_id="j_chem",
    )
    assert isinstance(anat_deck.persistent_visual, MicroChartBlock)
    assert anat_deck.persistent_visual.chart_type == "formula_anatomy_card"

    # Priority 4: dmc_spec fallback when neither KitLab, DiagramSvg, nor FormulaAnatomyCard exists
    dmc_only_record = {k: v for k, v in base_record.items() if k != "formula_anatomy_card"}
    dmc_deck = _compile_source_a(
        dmc_only_record,
        kp_id="j_chem.u01.t01.s1",
        path_id="p_chem",
        topic_id="j_chem.u01.t01",
        subject_id="j_chem",
    )
    assert isinstance(dmc_deck.persistent_visual, MicroChartBlock)
    assert dmc_deck.persistent_visual.chart_type == "contrast_pair_card"
    assert isinstance(
        dmc_deck.persistent_visual.normalized_spec, whiteboard_compiler.ContrastPairCardSpec
    )
    assert r"$\mathrm{SO_2}$" in dmc_deck.persistent_visual.normalized_spec.left.bullets[0]

    # Source C also populates persistent_visual, feynman_intuition_zh, suggested_questions_zh
    prog = LearningProgress(
        book_id="pdf_custom",
        atlas_subject_id="general",
        modules=[
            LearningModule(
                id="m1",
                name="第一章",
                order=1,
                objective="理解 H2O 与 CO2 的性质",
                knowledge_points=[
                    KnowledgePoint(
                        id="kp_c",
                        name="[补缺] 氧化物反应",
                        type=KnowledgeType.CONCEPT,
                        module_id="m1",
                    )
                ],
            )
        ],
    )
    deck_c = compile_whiteboard_deck("kp_c", path_id="pdf_custom", progress=prog)
    assert deck_c.persistent_visual is not None
    assert r"$\mathrm{H_2O}$" in deck_c.feynman_intuition_zh
    assert len(deck_c.suggested_questions_zh) == 3


def test_normalize_board_katex_anti_split_and_exclusions() -> None:
    # Standalone bare math lines -> $$...$$ with <=, >=, != normalized
    assert _normalize_board_katex("x <= 1") == r"$$x \le 1$$"
    assert _normalize_board_katex("f(x) >= 0") == r"$$f(x) \ge 0$$"
    assert _normalize_board_katex("a != 0") == r"$$a \neq 0$$"
    assert _normalize_board_katex("|x| <= 1") == r"$$|x| \le 1$$"
    assert (
        _normalize_board_katex(r"\lim_{x \to 0} \frac{\sin x}{x} = 1")
        == r"$$\lim_{x \to 0} \frac{\sin x}{x} = 1$$"
    )

    # Prose-prefixed lines with ": " and markdown table rows must NOT be wrapped as whole-line $$...$$
    assert _normalize_board_katex("Step 1: x <= 1") == "Step 1: x <= 1"
    assert _normalize_board_katex("Case 1: a != 0") == "Case 1: a != 0"
    assert _normalize_board_katex("| a | b |") == "| a | b |"
    assert _normalize_board_katex("|---|---|") == "|---|---|"

    # Chemical formulas & Unicode sub/sup tokens -> $\mathrm{...}$
    chem_in = "SO2 NO2 CO2 H2O O2 O3 O₃ H₂O CO₃²⁻ Ca(OH)2 H2SO4 NaOH NH3 CH4 Fe2O3"
    chem_out = _normalize_board_katex(chem_in)
    for expected_tex in (
        r"$\mathrm{SO_2}$",
        r"$\mathrm{NO_2}$",
        r"$\mathrm{CO_2}$",
        r"$\mathrm{H_2O}$",
        r"$\mathrm{O_2}$",
        r"$\mathrm{O_3}$",
        r"$\mathrm{CO_3^{2-}}$",
        r"$\mathrm{Ca(OH)_2}$",
        r"$\mathrm{H_2SO_4}$",
        r"$\mathrm{NaOH}$",
        r"$\mathrm{NH_3}$",
        r"$\mathrm{CH_4}$",
        r"$\mathrm{Fe_2O_3}$",
    ):
        assert expected_tex in chem_out

    # Excludes PM2.5 and ordinary English prose words
    mixed = "Air pollutants: SO2, NO2, PM2.5, O3. No, So, In, At, As, Is, Of, To, By, Python, KaTeX, JSON."
    mixed_out = _normalize_board_katex(mixed)
    assert "PM2.5" in mixed_out
    assert r"\mathrm{PM" not in mixed_out
    for prose_word in (
        "No,",
        "So,",
        "In,",
        "At,",
        "As,",
        "Is,",
        "Of,",
        "To,",
        "By,",
        "Python,",
        "KaTeX,",
        "JSON.",
    ):
        assert prose_word in mixed_out
    assert r"$\mathrm{SO_2}$" in mixed_out
    assert r"$\mathrm{NO_2}$" in mixed_out
    assert r"$\mathrm{O_3}$" in mixed_out

    # Skips existing $...$, $$...$$, `...`, and fenced ```...``` blocks
    protected = (
        "Already $H2O$ and $$x <= 1$$ and `SO2 <= 2`.\n"
        "```python\n"
        "SO2 = 1\n"
        "x <= 2\n"
        "```\n"
        "Outside: CO2"
    )
    protected_out = _normalize_board_katex(protected)
    assert "Already $H2O$ and $$x <= 1$$ and `SO2 <= 2`." in protected_out
    assert "```python\nSO2 = 1\nx <= 2\n```" in protected_out
    assert r"Outside: $\mathrm{CO_2}$" in protected_out

    # Idempotence
    once = _normalize_board_katex("空气污染物：SO2, PM2.5, H₂O, CO₃²⁻。\n\nx <= 1")
    twice = _normalize_board_katex(once)
    assert twice == once

    # T2 Pass 1B: piecewise abs, inline abs, brace-depth protection, scripts, URLs & strict idempotence
    piecewise = r"|a| = a \text{ if } a \geq 0, |a| = -a \text{ if } a < 0"
    assert _normalize_board_katex(piecewise) == f"$${piecewise}$$"

    inline_cases = [
        ("绝对值 |-3| 是多少？", "绝对值 $|-3|$ 是多少？"),
        ("|-3| = 3，而不是-3。", "$|-3| = 3$，而不是-3。"),
        ("向量长度 |\\vec{a}| 等于 2。", "向量长度 $|\\vec{a}|$ 等于 2。"),
        ("2 * 10^3 的值是多少？", "$2 * 10^3$ 的值是多少？"),
        ("已知 q^2 = 0.01，求 q", "已知 $q^2 = 0.01$，求 q"),
        ("计算 (-2)^4 与 x_0 的值。", "计算 $(-2)^4$ 与 $x_0$ 的值。"),
        (
            r"相反数 a + (-a) = 0, 绝对值 |a| = a \text{ if } a \geq 0, |a| = -a \text{ if } a < 0",
            r"相反数 $a + (-a) = 0$, 绝对值 $|a| = a \text{ if } a \geq 0, |a| = -a \text{ if } a < 0$",
        ),
        (
            r"DNA \xrightarrow{转录} mRNA \xrightarrow{翻译} 蛋白质",
            r"$DNA \xrightarrow{转录} mRNA \xrightarrow{翻译}$ 蛋白质",
        ),
        (
            r"乘方 \underbrace{a \times a \times \cdots \times a}_{n \text{ 个 } a} 表示 n 个 a 相乘。",
            r"乘方 $\underbrace{a \times a \times \cdots \times a}_{n \text{ 个 } a}$ 表示 n 个 a 相乘。",
        ),
        (
            "参考链接 https://example.com/math/a_b?x=1&y=2 说明。",
            "参考链接 https://example.com/math/a_b?x=1&y=2 说明。",
        ),
    ]
    for raw, expected in inline_cases:
        out = _normalize_board_katex(raw)
        assert out == expected, f"Mismatch for {raw!r}: got {out!r}"
        assert _normalize_board_katex(out) == out, f"Non-idempotent for {raw!r}"

    # E1.5b T3: Atlas snake_case IDs must not be split into $j_math$.u01.t05, while standard math subscripts stay wrapped
    snake_cases = [
        ("前置概念 j_math.u01.t05 与 u_calc.u03.t02", "前置概念 j_math.u01.t05 与 u_calc.u03.t02"),
        ("参见 h_phys.u02.t01 力学模块", "参见 h_phys.u02.t01 力学模块"),
        (
            "合力 F_net 与最大速度 v_max 和初值 x_0。",
            "合力 $F_net$ 与最大速度 $v_max$ 和初值 $x_0$。",
        ),
        ("速率 v_max+1 与极小值 y_min", "速率 $v_max+1$ 与极小值 $y_min$"),
    ]
    for raw, expected in snake_cases:
        out = _normalize_board_katex(raw)
        assert out == expected, f"Snake-case guard mismatch for {raw!r}: got {out!r}"
        assert _normalize_board_katex(out) == out, f"Non-idempotent for {raw!r}"


def test_metadata_elimination_and_source_b_boilerplate_removal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # _stringify_value & MicroChartDataNormalizer strip debug keys and translate English metadata keys
    s_pos = whiteboard_compiler._stringify_value(
        {"value": 3, "position": "right", "color": "#007bff", "id": "n1"}
    )
    assert (
        "color" not in s_pos
        and "id" not in s_pos
        and "value:" not in s_pos
        and "position:" not in s_pos
    )
    assert "数值：3" in s_pos and "位置：数轴右侧" in s_pos

    s_cause = whiteboard_compiler._stringify_value({"cause": "温度升高", "effect": "水解平衡右移"})
    assert s_cause == "温度升高 → 水解平衡右移"

    s_pair = whiteboard_compiler._stringify_value({"left": "正例", "right": "反例"})
    assert s_pair == "正例 ↔ 反例"

    s_pts = whiteboard_compiler._stringify_value({"points": [[0, 3], [1, 2]]})
    assert "(0, 3)、(1, 2)" in s_pts

    # Source B f4 replaces boilerplate card with feynman_card boundary + pitfalls[0]
    monkeypatch.setattr(store, "get_whiteboard_frames", lambda _kp: None)
    monkeypatch.setattr(store, "get_diagram_v2", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        store,
        "get_feynman_card",
        lambda _kp: {
            "name_zh": "绝对值定义",
            "intuition_30s_zh": "数轴上到原点的距离。",
            "why_invent_zh": "统一刻画非负距离。",
            "boundary_counterexample_zh": "注意 a < 0 时 |a| = -a。",
            "top3_pitfalls_zh": [{"tip_zh": "负数去绝对值 |-3| = 3 不可丢负号。"}],
        },
    )
    deck_b = compile_whiteboard_deck("j_math.u01.t02.s1", path_id="p_b")
    f4 = deck_b.frames[-1]
    f4_head = next(b for b in f4.blocks if b.kind == "concept_heading")
    f4_md = next(b for b in f4.blocks if b.kind == "board_markdown")
    assert "L0 示范与自检" not in f4_head.title
    assert f4_head.subtitle == ""
    assert "示范口诀" not in f4_md.markdown
    assert "成立边界" in f4_md.markdown and "高频避坑" in f4_md.markdown
    assert "$|a| = -a$" in f4_md.markdown
    assert "$|-3| = 3$" in f4_md.markdown


def test_full_1212_corpus_zero_bare_latex_zero_metadata_zero_inline_abs_and_idempotency() -> None:
    wb_shards = sorted((_PACKS_ROOT / "whiteboard_frames").glob("*.jsonl.gz"))
    assert len(wb_shards) == 10

    _EN_META_LEAK_RE = re.compile(
        r"\b(?:value|position|base|exponent|result|description|formula|expression|equation|"
        r"color|tone|style|label_zh|label_z_|label_z-|description_zh|name_zh|value_zh|"
        r"formula_latex|expression_latex|function_latex|value_latex|backgroundColor|borderColor)\s*[:：]\s*",
        re.IGNORECASE,
    )
    _INLINE_ABS_OUTSIDE_MATH_RE = re.compile(
        r"[\u4e00-\u9fff]\s*\|(?!\s)[^|\n\u4e00-\u9fff]+?(?<!\s)\|"
        r"|\|(?!\s)[^|\n\u4e00-\u9fff]+?(?<!\s)\|\s*[\u4e00-\u9fff]"
    )

    def _strip_protected(s: str) -> str:
        s = re.sub(r"```[\s\S]*?```", " ", s)
        s = re.sub(r"`[^`\n]*?`", " ", s)
        s = re.sub(r"\$\$[\s\S]*?\$\$", " ", s)
        s = re.sub(r"\$[^$\n]*?\$", " ", s)
        return s

    def _collect_student_texts(deck: WhiteboardLessonDeck) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        if deck.feynman_intuition_zh:
            out.append(("feynman", deck.feynman_intuition_zh))
        for q in deck.suggested_questions_zh:
            out.append(("suggested_q", q))

        def _walk_chart(spec_obj: object, prefix: str) -> None:
            if isinstance(spec_obj, str):
                out.append((prefix, spec_obj))
            elif isinstance(spec_obj, list):
                for item in spec_obj:
                    _walk_chart(item, prefix)
            elif isinstance(spec_obj, dict):
                skip_keys = {
                    "kind",
                    "id",
                    "chart_type",
                    "semantic_tone",
                    "tone",
                    "misconception_code",
                    "role",
                    "orientation",
                    "path_group",
                    "from_id",
                    "to",
                    "hero_formula_latex",
                    "symbol_latex",
                    "edge_latex",
                    "chain_rule_summary_latex",
                    "formula_latex",
                    "basis_labels",
                }
                for k, v in spec_obj.items():
                    if k not in skip_keys:
                        _walk_chart(v, f"{prefix}.{k}")

        if deck.persistent_visual is not None and deck.persistent_visual.kind == "micro_chart":
            _walk_chart(deck.persistent_visual.normalized_spec.model_dump(), "pv")

        for fr in deck.frames:
            out.append((f"{fr.frame_id}.keypoint", fr.keypoint_zh))
            for blk in fr.blocks:
                if blk.kind == "concept_heading":
                    out.append((f"{fr.frame_id}.title", blk.title))
                    out.append((f"{fr.frame_id}.subtitle", blk.subtitle))
                elif blk.kind == "board_markdown":
                    out.append((f"{fr.frame_id}.md", blk.markdown))
                elif blk.kind == "micro_chart":
                    _walk_chart(blk.normalized_spec.model_dump(), f"{fr.frame_id}.{blk.chart_type}")
            if fr.quick_check is not None:
                out.append((f"{fr.frame_id}.qc_q", fr.quick_check.question_zh))
                out.append((f"{fr.frame_id}.qc_nudge", fr.quick_check.gentle_nudge_zh))
                out.append((f"{fr.frame_id}.qc_praise", fr.quick_check.praise_zh))
        return out

    compiled_count = 0
    for shard in wb_shards:
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                compiled_count += 1
                kid = (row.get("sub_kc_ids") or [row.get("topic_id")])[0]
                deck = compile_whiteboard_deck(kid, path_id="e1_5_audit")
                for field_tag, txt in _collect_student_texts(deck):
                    if not txt:
                        continue
                    assert _normalize_board_katex(txt) == txt, (
                        f"Non-idempotent output at {kid} [{field_tag}]: {txt!r}"
                    )
                    unwrapped = _strip_protected(txt)
                    bare_tex = re.findall(r"\\[A-Za-z]+", unwrapped)
                    assert not bare_tex, (
                        f"Bare LaTeX {bare_tex} in {kid} [{field_tag}]: {unwrapped!r}"
                    )
                    meta_leak = _EN_META_LEAK_RE.search(unwrapped)
                    assert not meta_leak, (
                        f"English metadata leak {meta_leak.group(0)!r} in {kid} [{field_tag}]: {unwrapped!r}"
                    )
                    inline_abs = _INLINE_ABS_OUTSIDE_MATH_RE.search(unwrapped)
                    assert not inline_abs, (
                        f"Unwrapped inline abs {inline_abs.group(0)!r} in {kid} [{field_tag}]: {unwrapped!r}"
                    )

    assert compiled_count == 1212


def test_whiteboard_suppresses_generic_semantic_blueprint_clipart_when_micro_charts_exist() -> None:
    """Generic Layer-B clipart (e.g. LHS/RHS balance scale on ax=b) must not pollute Whiteboard decks."""
    deck = compile_whiteboard_deck("j_math.u01.t12.s1", path_id="wb_bp_audit")
    assert deck.source_mode == "offline_s2d_a3"
    all_blocks = [b for fr in deck.frames for b in fr.blocks]
    assert not any(b.kind == "diagram_svg" for b in all_blocks)
    assert any(b.kind == "micro_chart" for b in all_blocks)
    assert deck.persistent_visual is not None
    assert deck.persistent_visual.kind == "micro_chart"
