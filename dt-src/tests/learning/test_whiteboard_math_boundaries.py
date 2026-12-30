"""Adversarial LLM fragments through the board normalizer and the lecture compiler."""

from itertools import product
import json

import pytest

from deeptutor.learning import custom_lecture_compiler as lecture
from deeptutor.learning import whiteboard_compiler as board
from deeptutor.utils.latex.scanner import extract_math_islands


@pytest.mark.parametrize("command", ["frac", "tfrac", "dfrac"])
@pytest.mark.parametrize("prefix", ["", "\\"])
@pytest.mark.parametrize("product", [r"\times", "×", r"\cdot"])
def test_single_token_products_stay_one_signed_formula(command, prefix, product):
    source = f"计算 -{prefix}{command}13{product}" + r"\sqrt2。"
    result = board._normalize_board_katex(source)
    assert result == rf"计算 $-\{command}{{1}}{{3}}{product}\sqrt{{2}}$。"
    assert len(extract_math_islands(result)) == 1
    assert board._normalize_board_katex(result) == result


def test_joined_products_survive_mixed_json_and_markdown_boundaries():
    # The same expression may come through a JSON decoder, or directly from OCR.
    for sign, first, op, last, wrapper in product(
        ("", "-", "−"),
        (r"\frac12", "tfrac12", "dfrac13", "\frac12", "\tfrac13"),
        ("×", r"\times", "\times", r"\cdot"),
        (r"\sqrt2", "sqrt2", r"\tfrac34", "x_{i_j}^{k+1}"),
        ("{}", "计算 {}。", "$" + "{}$", r"\({}\)", "$$" + "{}$$"),
    ):
        source = wrapper.format(sign + first + op + last)
        output = board._normalize_board_katex(source)
        assert board._normalize_board_katex(output) == output, source
        islands = extract_math_islands(output)
        assert len(islands) == 1, source
        body = islands[0].body
        expected_op = r"\times" if op == "\times" else op
        assert body.startswith(sign) and expected_op in body, source
        if last == "x_{i_j}^{k+1}":
            assert body.endswith(last) and (expected_op == "×" or " x_" in body), source
        elif "sqrt" in last:
            assert body.endswith(r"\sqrt{2}"), source
        else:
            assert body.endswith(r"\tfrac{3}{4}"), source


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (r"$-tfrac12 + dfrac13 - sqrt2$", r"$-\tfrac{1}{2} + \dfrac{1}{3} - \sqrt{2}$"),
        (r"$-\frac1{2}\times\sqrt[3]8$", r"$-\frac{1}{2}\times\sqrt[3]{8}$"),
        (r"$\dfrac{x}2 x_{i_j}^{n^{k+1}}$", r"$\dfrac{x}{2} x_{i_j}^{n^{k+1}}$"),
        ("$-\frac12\times\\sqrt2$", r"$-\frac{1}{2}\times\sqrt{2}$"),
        ("$\beta + \theta \rightarrow \frac12$", r"$\beta + \theta \rightarrow \frac{1}{2}$"),
        ("$\tfrac12\times\beta$", r"$\tfrac{1}{2}\times\beta$"),
        ("$\\left(x\right) = \boxed{\frac12}$", r"$\left(x\right) = \boxed{\frac{1}{2}}$"),
    ],
)
def test_repair_previously_decoded_json_before_math_tokenization(source, expected):
    result = board._normalize_board_katex(source)
    assert result == expected
    assert board._normalize_board_katex(result) == result


def test_director_json_preserves_products_after_a_second_decode():
    # An upstream decoder already converted single backslashes into JSON controls.
    item = dict(keypoint="先比较", board_markdown="观察 $-\frac12\times\beta$。")
    deck = lecture._parse_and_validate_llm_lecture(
        json.dumps({"title": "比较", "frames": [item] * 4}),
        lecture.CustomLectureRequest(question_text="怎样比较这两项？"),
        lecture.VerifiedFactSheet(),
        reasoning_effort_applied="high",
    )
    assert deck
    for frame in deck.frames:
        assert any(
            getattr(block, "markdown", "") == r"观察 $-\frac{1}{2}\times\beta$。"
            for block in frame.blocks
        )


@pytest.mark.parametrize(
    "text",
    [
        "fractional subtraction sqrtless tfrac12px dfrac13file misfrac12",
        "costs $100 and $200 or " + r"\$300",
        "column\timesheet\tfracUnits\r\nnext row",
        r"https://example.org/dfrac13",
        r"`dfrac13 \sqrt2`",
        "~~~tex\n" + r"dfrac13 \frac12 \sqrt2" + "\n~~~",
        r"$x_{i_{j}}^{m^{n+1}}\times\frac{a_{i}}{b^{j}}$",
        r"$\text{literal dfrac13} + \cdots$",
        r"$\text{sqrt2} + \times \alpha$",
    ],
)
def test_compact_repairs_leave_prose_prices_code_and_nested_scripts_intact(text):
    assert board._normalize_board_katex(text) == text
