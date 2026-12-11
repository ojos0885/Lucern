"""Regression tests for all M5 full-stack Backend LaTeX / KaTeX / OMML audit fixes."""
from __future__ import annotations

import io
import zipfile

import pytest


def test_scanner_p0_1_canonical_inline_algebra_and_math_functions():
    from deeptutor.utils.latex.scanner import extract_math_islands

    valid_cases = [
        "Solve $ax + by = c$ for $y$.",
        "Kinematics: $v = u + at$ and $x = at + b$.",
        "Membership: $x in S$ implies $a + by = 0$.",
        "Activations: $tanh(x) = 1$, $sinh(x) = 0$, $softmax(x) = y$.",
        "Stats: $rank(A) = 2$, $var(X) = 1$, $cov(X, Y) = 0$.",
    ]
    for sample in valid_cases:
        spans = extract_math_islands(sample)
        assert len(spans) >= 1, f"Dropped valid math in: {sample}"

    # Currency must STILL be rejected
    for currency in [
        "Costs $50 to $100 today.",
        "Tickets are $5 and $10.",
        "Between $5 per $10 unit.",
    ]:
        assert extract_math_islands(currency) == [], f"False positive on currency: {currency}"

    # Unclosed `$$` before `$b$` must not mis-pair the second `$` of `$$`
    unclosed = extract_math_islands("$$a=1$b$")
    assert not any(sp.body == "a=1" for sp in unclosed)


def test_mathml_and_omml_p1_1_alignat_gather_multline():
    from deeptutor.utils.latex.omml import latex_to_omml_xml_checked

    for tex in (
        r"\begin{alignat}{2}a &= b & c &= d\end{alignat}",
        r"\begin{alignedat}{2}x &= 1 & y &= 2\end{alignedat}",
        r"\begin{gather}a = 1 \\ b = 2\end{gather}",
        r"\begin{multline}x + y \\ = z\end{multline}",
    ):
        xml, fb = latex_to_omml_xml_checked(tex, display=True)
        assert xml and not fb, f"OMML fell back on {tex}"


def test_json_escape_p0_6_voice():
    from deeptutor.api.routers.voice import _parse_structured_question_json

    voice_raw = r'{"known": "Given $\frac{\alpha}{\beta}$", "stuck_point": "Gradient $\nabla f + \theta$", "goal": "Solve $\tau$"}'
    parsed_v = _parse_structured_question_json(voice_raw, "en")
    assert parsed_v is not None
    assert r"\frac" in parsed_v.known and "\x0c" not in parsed_v.known
    assert r"\theta" in parsed_v.stuck_point and "\t" not in parsed_v.stuck_point


def test_notes_blocks_p1_4_currency_aligned_and_table():
    from deeptutor.notes.blocks import markdown_to_blocks

    curr_blocks = markdown_to_blocks("Price is $5 and $10.")
    assert all(
        c.get("type") != "inlineMath"
        for b in curr_blocks
        for c in (b.get("content") or [])
    )

    aligned_blocks = markdown_to_blocks("$$\\begin{aligned}\na &= 1 \\\\\nb &= 2\n\\end{aligned}$$")
    assert aligned_blocks[0]["type"] == "math"

    tbl_blocks = markdown_to_blocks("| Metric | Formula |\n| --- | --- |\n| Abs | $|x|$ |")
    rows = tbl_blocks[0]["content"]["rows"]
    assert len(rows[1]["cells"]) == 2
