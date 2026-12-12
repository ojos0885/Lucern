"""Regression tests for MinerU OCR Symbol Glossary & Reading 3-Min Active Brief math safety."""

from __future__ import annotations

import asyncio
from contextlib import ExitStack
from pathlib import Path
import tempfile
from unittest.mock import AsyncMock, patch

from deeptutor.reading.symbol_glossary import (
    GLOSSARY_SCHEMA_VERSION,
    extract_symbol_glossary_from_units,
    normalize_math_symbol,
)
from deeptutor.services.storage.sqlite_conn import close_thread_local_connections
from deeptutor.services.practice.card_quality import has_unbalanced_math_or_markdown
from deeptutor.services.practice.closed_loop_engine.llm_helpers import (
    _clean_snippet,
    _normalize_inline_math_text,
)
from deeptutor.services.practice.closed_loop_engine.rubric_and_staging import (
    generate_reading_active_brief,
)
from deeptutor.services.practice.math_verifier import (
    check_symbolic_equivalence,
    latex_to_python_expr,
)


def test_symbol_glossary_handles_mineru_ocr_and_rejects_broken_fragments() -> None:
    assert GLOSSARY_SCHEMA_VERSION >= 3

    # 1. Spaced MinerU OCR scripts compact cleanly
    latex_b, _ = normalize_math_symbol(r"B _ { 1 } , B _ { 2 } , \cdots")
    assert latex_b == r"B_{1}, B_{2}, \cdots"

    # 2. `=` inside `_{i=1}` must NEVER split `\sum _ { i = 1 } ^ { n } X_i` into `\sum _ { i`
    latex_sum, _ = normalize_math_symbol(r"\sum _ { i = 1 } ^ { n } X_i")
    assert latex_sum.count("{") == latex_sum.count("}")
    assert r"\sum_{i = 1}^{n}" in latex_sum

    # 3. Full extraction on real probability-textbook OCR snippets
    units = [
        (25, r"设 $B _ { 1 } , B _ { 2 } , \cdots$ 为两两互不相容的事件。"),
        (26, "定义 (5.2) 立即即可得上述定理。"),
        (184, r"其中 $\sum _ { i = 1 } ^ { n } X_i$ 是 $\mu$ 的无偏估计量。"),
    ]
    entries = extract_symbol_glossary_from_units(units, unit_kind="page")
    symbols = [e["symbol"] for e in entries]

    assert r"B_{1}, B_{2}, \cdots" in symbols
    assert "5.2" not in symbols
    assert all(s.count("{") == s.count("}") for s in symbols)
    assert not any(s.startswith(r"\sum _ { i") for s in symbols)


def test_clean_snippet_and_reading_brief_preserve_balanced_math_on_page_25_ocr() -> None:
    raw_page_25 = (
        "这里，样本空间为 $S = \\left\\{ H H , H T , T H , T T \\right\\}$ , $A = \\left\\{ H H , H T , T H \\right\\}$。\n"
        "$$\nP ( B \\mid A ) = { \\frac { 1 } { 3 } } .\n$$\n"
        "在这里，我们看到 $P(B \\mid A) = \\frac{1}{3}$。这是很容易理解的，因为在求 $P(B \\mid A)$ 时我们限制在事件 A 已经发生的条件下。"
    )

    normalized = _normalize_inline_math_text(raw_page_25)
    assert r"$\frac" in normalized or r"\frac{1}{3}" in normalized
    assert not has_unbalanced_math_or_markdown(normalized)

    # Atomic math-safe truncation must never leave an unclosed `$` or broken `\left\{`
    snip = _clean_snippet(
        r"这里，样本空间为 $S = \left\{ H H , H T , T H , T T \right\}$ , $A = \{HH\}$",
        limit=44,
    )
    assert snip.count("$") % 2 == 0
    assert not has_unbalanced_math_or_markdown(snip)

    # Offline extractive fallback produces clean balanced formulas in skeleton, core_formula, counterexample
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
        # Windows cannot delete the temporary directory until its idle SQLite
        # pool handles have been released. Leave every other pool alone.
        cleanup.callback(close_thread_local_connections, tmp)
        db_path = Path(tmp) / "practice.db"
        with (
            patch(
                "deeptutor.services.practice.closed_loop_engine.rubric_and_staging._load_reading_excerpt_with_vision",
                return_value=(raw_page_25, "", False),
            ),
            patch(
                "deeptutor.services.practice.closed_loop_engine.rubric_and_staging.load_page_symbol_definitions",
                return_value=[],
            ),
            patch(
                "deeptutor.services.practice.closed_loop_engine.rubric_and_staging._call_llm_json",
                new=AsyncMock(return_value=None),
            ),
        ):
            brief = asyncio.run(
                generate_reading_active_brief(
                    db_path,
                    material_id="prob_book",
                    locator=25,
                    language="zh",
                )
            )

    assert brief["is_offline_fallback"] is True
    for line in brief["skeleton"]:
        assert not has_unbalanced_math_or_markdown(line), f"Unbalanced skeleton line: {line}"
        assert r"\frac" not in line or "$" in line, f"Bare \\frac without math delimiters: {line}"
    assert not has_unbalanced_math_or_markdown(brief["core_formula_and_boundary"])
    assert not has_unbalanced_math_or_markdown(brief["killer_counterexample"])


def test_latex_to_python_expr_handles_braced_trig_powers_for_sympy_verifier() -> None:
    py_expr = latex_to_python_expr(r"\sin^{2}(x) + \cos^{2}(x)")
    assert "sin(x)" in py_expr and "cos(x)" in py_expr
    equiv, reason = check_symbolic_equivalence(r"\sin^{2}(x) + \cos^{2}(x)", "1")
    assert equiv is True, f"Expected symbolic equivalence, got: {reason}"


def test_canonical_text_safe_math_primitives_and_regressions() -> None:
    import json

    from deeptutor.services.practice.importing import _anki_html_to_markdown
    from deeptutor.services.practice.step_verifier import split_derivation_steps
    from deeptutor.services.rag.source_pages import page_block_text
    from deeptutor.utils.latex.json_escape import sanitize_latex_json_escapes
    from deeptutor.utils.latex.text_safe import (
        collapse_display_math,
        compact_ocr_latex_in_markdown,
        extract_math_safe_window,
        split_sentences_math_safe,
        truncate_math_safe,
    )
    from deeptutor.video_learning.lecture_workbench import _strip_subtitle_markup

    # 1. MinerU OCR ingestion compaction (`\begin { aligned }`, `\mbox {`, `B _ { 1 }`)
    compacted = page_block_text({"text": r"设 $ B _ { 1 } $ 满足 $\begin { aligned } a &= \frac { 1 } { 3 } \end { aligned }$"})
    assert r"$B_{1}$" in compacted
    assert r"\begin{aligned}" in compacted
    assert r"\frac{1}{3}" in compacted

    # 2. `_clean_snippet` preserves `>`, `*`, `[`, `]` inside math AND never demotes `\begin{align}` to single `$`
    s_ops = _clean_snippet(r"区间 $x \in [0, 1]$ 且 $P(X > 0) = f^*(x)$", limit=80)
    assert r"$x \in [0, 1]$" in s_ops
    assert r"$P(X > 0) = f^*(x)$" in s_ops

    collapsed_align = collapse_display_math("$$\n\\begin{align}\na &= b\n\\end{align}\n$$")
    assert collapsed_align.startswith("$$") and collapsed_align.endswith("$$")

    # 3. `split_sentences_math_safe` does NOT shatter `$0.5$` or `$n!$`
    sents = split_sentences_math_safe(r"The value is $0.5$ and factorial $n!$ holds. Next sentence here.")
    assert any("$0.5$" in s and "$n!$" in s for s in sents)

    # 4. `extract_math_safe_window` and `truncate_math_safe` never leave unbalanced `$` or `$$`
    text = r"Prefix text " + r"$P(A \mid B) = \frac{P(AB)}{P(B)}$" + " suffix text"
    win = extract_math_safe_window(text, 16, 36)
    assert win.count("$") % 2 == 0
    trunc = truncate_math_safe(r"$$x + y = z$$ tail", 6)
    assert trunc.count("$$") % 2 == 0

    # 5. Subtitle markup & Anki HTML stripping preserve `<u, v>` and `{\frac{1}{2}}` inside math
    assert r"$e^{\frac{1}{2}}$" in _strip_subtitle_markup(r"{\an8} 公式 $e^{\frac{1}{2}}$ 与 $<u, v>$")
    assert r"$<u, v>$" in _strip_subtitle_markup(r"<b>bold</b> $<u, v>$")
    anki_md = _anki_html_to_markdown(r"<div>Check \(a < b \text{ and } c > d\)</div>")
    assert r"$a < b \text{ and } c > d$" in anki_md

    # 6. `json_escape` protects `\to`, `\ne`, `\nu` inside `$...$` across ALL fields (not just `latex`)
    raw_json = r'{"question": "When $x \to \infty$ and $a \ne b$ with $\nu > 0$"}'
    parsed = json.loads(sanitize_latex_json_escapes(raw_json))
    assert r"\to" in parsed["question"] and r"\ne" in parsed["question"] and r"\nu" in parsed["question"]

    # 7. `split_derivation_steps` unwraps `$$\begin{aligned}...\end{aligned}$$` cleanly without orphan `$$`
    steps = split_derivation_steps("$$\n\\begin{aligned}\nx^2 &= 4 \\\\\nx &= 2\n\\end{aligned}\n$$")
    assert all("$$" not in st for st in steps)
    assert len(steps) == 2

    # 8. `compact_ocr_latex_in_markdown` keeps currency untouched
    assert "$50 and $100" in compact_ocr_latex_in_markdown("Costs $50 and $100 today.")


def test_reading_brief_no_array_leak_no_cloze_mask_and_stitches_clt_formula() -> None:
    from deeptutor.services.practice.closed_loop_engine.pedagogy import build_pedagogy_prompt_block

    raw_page_178 = (
        "设 $X_1, X_2, \\cdots, X_n$ 是一个样本。因样本容量 $n$ 较大，由中心极限定理，知\n"
        "$$\n\\frac{\\bar{X} - \\mu}{\\sigma / \\sqrt{n}} \\sim N(0, 1)\n$$\n"
        "$$\n\\begin{array}{c c}{{{\\left( {\\frac{1}{n}} \\right)}} & x \\\\ y & z\\end{array}\n$$\n"
        "当总体方差未知且样本容量较大时，可用样本方差替代总体方差构造近似置信区间。"
    )
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
        # Windows cannot delete the temporary directory until its idle SQLite
        # pool handles have been released. Leave every other pool alone.
        cleanup.callback(close_thread_local_connections, tmp)
        db_path = Path(tmp) / "brief178.db"
        with (
            patch(
                "deeptutor.services.practice.closed_loop_engine.rubric_and_staging._load_reading_excerpt_with_vision",
                return_value=(raw_page_178, "概率论与数理统计(浙大四版)", False),
            ),
            patch(
                "deeptutor.services.practice.closed_loop_engine.rubric_and_staging.load_page_symbol_definitions",
                return_value=[],
            ),
            patch(
                "deeptutor.services.practice.closed_loop_engine.rubric_and_staging._call_llm_json",
                new=AsyncMock(return_value=None),
            ),
        ):
            brief = asyncio.run(
                generate_reading_active_brief(
                    db_path,
                    material_id="prob_book",
                    locator=178,
                    language="zh",
                )
            )

    # 1. Never censor comprehension guide with [待下方默写]
    assert "[待下方默写]" not in brief["core_formula_and_boundary"]
    assert all("[待下方默写]" not in line for line in brief["skeleton"])
    # 2. Never leak raw \begin{array} inside counterexample prompt
    assert r"\begin{array}" not in brief["killer_counterexample"]
    assert not has_unbalanced_math_or_markdown(brief["killer_counterexample"])
    # 3. Stitched CLT intro + formula is never truncated right after "由中心极限定理，知"
    combined = brief["core_formula_and_boundary"] + "\n" + "\n".join(brief["skeleton"])
    assert not combined.rstrip().endswith("由中心极限定理，知")
    # 4. Pedagogy system prompts never inject confusing "脚手架" jargon
    for style in ("worked_example", "try_first", "coach"):
        assert "脚手架" not in build_pedagogy_prompt_block("zh", style=style)


