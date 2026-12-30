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


@pytest.mark.parametrize(
    ("source", "formula", "spoken"),
    [
        ("-2", "-2", "-2"),
        (r"-\frac12\times\sqrt2", r"-\frac{1}{2}\times\sqrt{2}", "-1除以2乘以根号下2"),
        (r"-\tfrac12\times\sqrt2", r"-\tfrac{1}{2}\times\sqrt{2}", "-1除以2乘以根号下2"),
        ("-\frac12\times\\sqrt2", r"-\frac{1}{2}\times\sqrt{2}", "-1除以2乘以根号下2"),
        (r"-dfrac13\times\sqrt2", r"-\dfrac{1}{3}\times\sqrt{2}", "-1除以3乘以根号下2"),
    ],
)
def test_single_line_math_is_not_a_bullet_in_board_voice_or_review(source, formula, spoken):
    item = dict(keypoint="保留符号", board_markdown=source, spoken_narration=source)

    def parse(frames):
        return lecture._parse_and_validate_llm_lecture(
            json.dumps({"title": "符号", "frames": frames}),
            lecture.CustomLectureRequest(question_text="负号放在哪？"),
            lecture.VerifiedFactSheet(),
            reasoning_effort_applied="high",
        )

    first = parse([item] * 4).frames[0]
    assert first.blocks[1].markdown.strip("$") == formula
    assert first.narration.spoken_narration_zh.replace(" ", "") == spoken
    assert "".join(c.text for c in first.narration.captions).strip("$") == formula
    check = dict(question="原式是多少？", expected_answer=source, worked_solution=source)
    setup = dict(keypoint="先想", board_markdown="先看符号。")
    last = parse([setup] * 3 + [dict(item, quick_check=check)]).frames[-1]
    assert last.quick_check.solution_markdown.strip("$") == formula


def test_removing_a_heading_bullet_keeps_the_unary_minus_that_follows():
    assert board._clean_student_heading("- 比较首项") == "比较首项"
    assert board._clean_student_heading("- -2 的相反数") == "-2 的相反数"
    assert board._clean_student_heading("-x 的导数") == "-x 的导数"
    assert board._clean_student_heading("- 2") == "- 2"
    assert board._clean_student_heading(r"- \frac12") == r"- \frac12"
    assert board._clean_student_heading("x → 0-") == "x → 0-"


def test_caption_does_not_pair_the_price_with_the_next_expression():
    raw = r"单价是 \$100，比较 $-x^2$ 与 $\frac12$。"
    narration = board._build_narration(raw, frame_id="f1", block_id="b1")
    assert narration.captions[0].text == r"单价是 \$100，比较 $-x^2$ 与 $\frac{1}{2}$。"


@pytest.mark.parametrize("raw", [r"\sqrt[3]8", "根式是 $\tfrac12\\times\\sqrt[3]8$"])
def test_spoken_root_keeps_its_index_and_the_caption_keeps_the_expression(raw):
    narration = board._build_narration(raw, frame_id="f1", block_id="b1")
    assert "8的3次方根" in narration.spoken_narration_zh.replace(" ", "")
    assert r"\sqrt[3]{8}" in narration.captions[0].text


@pytest.mark.parametrize(
    "formula",
    [
        r"$x^{n+1}$",
        r"$2+\frac{1}{3}$",
        r"$1.2x - y^2$",
        r"$x_{i_j}^{n^{k+1}}$",
        r"$-\frac{1}{2}\times\sqrt{2}$",
        r"$\frac{x_{i}}{\sqrt[3]{1+x}}$",
        r"$\text{单价 \$100}\times n$",
        r"$$\frac{x^2}{2}$$",
        r"\[\sqrt{x^2 + 1}\]",
        r"\(x_{i}^{n}\)",
        "$$\n" + r"\frac{x}{y^2}" + "\n$$",
    ],
)
def test_a_stream_prefix_cannot_acquire_a_new_formula_or_lose_its_existing_one(formula):
    prefix = r"成本 \$100。已知 $z=1$，再算 "
    for size in range(1, len(formula) + 1):
        text = prefix + formula[:size]
        result = board._normalize_board_katex(text)
        assert result == text, (text, result)
        assert board._normalize_board_katex(result) == result


@pytest.mark.parametrize(
    "code",
    [
        "\x60\x60\x60\x60python\n\x60\x60\x60tex\ndfrac13\n\x60\x60\x60\n\x60\x60\x60\x60",
        "~~~~demo\n~~~\n" + r"-\frac12 H2O" + "\n~~~~~",
        "~~~tex\n~~~info\n$H2O$ dfrac13\n~~~",
        "\x60\x60a\x60 dfrac13 $H2O$ \x60\x60",
        r"\verb|dfrac13|",
    ],
)
@pytest.mark.parametrize(
    "normalizer", [board._normalize_board_katex, board.normalize_chem_board_text]
)
def test_code_does_not_consume_or_rewrite_the_next_formula(code, normalizer):
    source = code + "\n" + r"再算 $-\frac12$。"
    expected = code + "\n" + r"再算 $-\frac{1}{2}$。"
    assert normalizer(source) == expected
    assert normalizer(expected) == expected


@pytest.mark.parametrize("fence", ["\x60\x60\x60tex\n", "~~~~text\n"])
def test_unclosed_fence_still_protects_its_body(fence):
    code = r"算 $x$。" + "\n" + fence + r"-\frac12 \sqrt2 $H2O$"
    assert board._normalize_board_katex(code) == code
    assert board.normalize_chem_board_text(code) == code


@pytest.mark.parametrize(
    "prefix",
    [
        "花了 $100，再看 ",
        "单价$100，比较",
        "Cost $100. x=",
        "Cost $5 USD, x=",
        "Price $5 + $10. x=",
        "$5/件，式子",
        "$100-$200 and ",
    ],
)
def test_a_price_never_borrows_the_opener_of_the_next_formula(prefix):
    raw = prefix + r"$-\frac12$"
    assert board._normalize_board_katex(raw) == prefix + r"$-\frac{1}{2}$"
    narration = board._build_narration(raw, frame_id="f", block_id="b")
    assert narration.subtitle_zh == prefix.replace("$", r"\$") + r"$-\frac{1}{2}$"


def test_two_inline_spans_touching_are_not_an_open_display():
    assert board._normalize_board_katex(r"$\frac12$$\sqrt2$") == r"$\frac{1}{2}$$\sqrt{2}$"


@pytest.mark.parametrize(
    "formula", [r"$1, 2$", r"$0.1, x=2$", r"$1/2$", r"$5 \times 4 = \$20$", r"$5+\$10$"]
)
def test_numeric_math_is_not_a_price_gap_in_the_captions(formula):
    text = "取 " + formula + "，再看 $x$。"
    assert board._normalize_board_katex(text) == text
    assert board._build_narration(text, frame_id="f", block_id="b").subtitle_zh == text


@pytest.mark.parametrize(
    "low,high", [("5", "10"), ("100", "200"), ("9.99", "200"), ("1,100.50", "200")]
)
def test_price_gaps_with_either_dollar_escaped_keep_the_following_bare_expression(low, high):
    body = r"$-\dfrac{1}{3}×\sqrt{2}$。"
    for left, right, op, suffix in product(
        ["$", r"\$"],
        ["$", r"\$"],
        ["-", "–", "/", "+", "至", " or ", " + "],
        ["，另算 ", "；计算", "; then "],
    ):
        prefix = f"预算 {left}{low}{op}{right}{high}{suffix}"
        raw = prefix + "-dfrac13×sqrt2。"
        result = board._normalize_board_katex(raw)
        assert result == prefix + body, raw
        assert board._normalize_board_katex(result) == result, raw
        voice = board._build_narration(raw, frame_id="f", block_id="b")
        assert voice.subtitle_zh == prefix.replace(r"\$", "$").replace("$", r"\$") + body, raw


@pytest.mark.parametrize(
    "prefix",
    [
        "$5-$10=",
        "$5/$10=",
        "Price $5>",
        "Price $5 <",
        "Price $5+",
        "Price $5−",
        "折后 $10.5×",
        "单价 $100，减 $50.00=",
        "Paid $100 off, x=",
    ],
)
def test_comparing_a_price_with_a_formula_keeps_the_operator_in_prose(prefix):
    raw = prefix + r"$-\frac12$"
    expected = prefix + r"$-\frac{1}{2}$"
    result = board._normalize_board_katex(raw)
    assert result == expected
    assert board._normalize_board_katex(result) == expected
    assert not board.has_incomplete_board_math(result)
    assert (
        board._build_narration(raw, frame_id="f", block_id="b").subtitle_zh
        == prefix.replace("$", r"\$") + r"$-\frac{1}{2}$"
    )


@pytest.mark.parametrize("text", [r"$5+", r"$5=", r"$5<", r"$2+\frac1"])
def test_a_dangling_operator_is_not_a_price_followed_by_an_expression(text):
    assert board.has_incomplete_board_math(text)


@pytest.mark.parametrize(
    "normalize", [board._normalize_board_katex, board.normalize_chem_board_text]
)
@pytest.mark.parametrize(
    "literal",
    [
        "user_x_i_test",
        "user.x_{i_j}",
        "foo-bar_x_1",
        "foo.x_i",
        "abc_x_i",
        "x_i_user",
        "x_1_2",
        "x_i_j",
        "user_x_{i_j}_team",
        "user_name^2",
        "data_x_1.json#anchor",
        "release_v1.2^3.md",
        "x_i.py",
        "x_{i_j}.md",
        "dfrac13.txt",
        "sqrt2.py",
        "foo.frac12",
        "r_2@example.org",
        "./x^2",
        "../x^2",
        "tmp/a/b/x^2",
        "assets/O_2.txt",
        "prod/a_{i}.md",
        r"C:\Users\x_i\file",
        r"C:\tmp\x_i^2",
        r"D:\lecture\sqrt2\tfrac13.py",
        r"\\server\latex\x_i",
        "www.example.org/x_i",
        "https://example.org/x_i",
        "[x_i^2](https://example.org/x_i)",
        "[`x_i`](https://example.org/x_i)",
        "`x_i` 与 [`o_i`](y.py)",
        "![`O_2`](img.png)",
        "![x_{i_j}](img.png)",
        "[氧气 O_2](https://example.org/O_2)",
        r"[x_i](ref/\frac12)",
        "[x_i](https://example.org/f(x_i))",
    ],
)
def test_scripts_in_links_paths_and_identifiers_do_not_start_formulas(normalize, literal):
    assert normalize(literal) == literal
    source = "示例 " + literal + r"，计算 -\frac12。"
    expected = "示例 " + literal + r"，计算 $-\frac{1}{2}$。"
    assert normalize(source) == expected
    assert normalize(expected) == expected
    assert not board.has_incomplete_board_math(expected)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (r"\sqrt[3](x_i)", r"$$\sqrt[3](x_i)$$"),
        ("x_1.x_2=3", "$$x_1.x_2=3$$"),
        ("M=M_1M_2", "$$M=M_1M_2$$"),
        ("AB/DE=AC/DF", "$$AB/DE=AC/DF$$"),
        ("x_1x_2=4", "$$x_1x_2=4$$"),
        ("x_ip_i", "$x_ip_i$"),
        ("已知 x_i y_j-x_j y_i。", "已知 $x_i y_j-x_j y_i$。"),
        ("计算 x_{i_j}^{n^{k+1}}。", "计算 $x_{i_j}^{n^{k+1}}$。"),
        ("比较 1.2x_{i_j}。", "比较 $1.2x_{i_j}$。"),
        (r"\mathrm{C_6H_{12}O_6}", r"$$\mathrm{C_6H_{12}O_6}$$"),
        (r"\mathrm{C_2H_5OH}", r"$$\mathrm{C_2H_5OH}$$"),
    ],
)
def test_literal_masks_preserve_products_of_indexed_quantities_and_ratios(text, expected):
    assert board._normalize_board_katex(text) == expected
    assert board._normalize_board_katex(expected) == expected
    assert not board.has_incomplete_board_math(expected)


@pytest.mark.parametrize(
    ("source", "tex"),
    [
        (r"\mathrm{C_6H_{12}O_6}", r"\mathrm{C_6H_{12}O_6}"),
        (r"\mathrm{FeCl_3}", r"\mathrm{FeCl_3}"),
        (r"\mathrm{O_2}", r"\mathrm{O_2}"),
        (r"\mathrm{C_2H_5OH}", r"\mathrm{C_2H_5OH}"),
        (r"\text{FeCl_3}", r"\mathrm{FeCl_3}"),
        (r"\mathrm{Fe^{3+}}", r"\mathrm{Fe^{3+}}"),
        (r"\frac{H_2}{O_2}", r"\frac{\mathrm{H_2}}{\mathrm{O_2}}"),
        (r"\frac{\mathrm{H_2}}{\mathrm{O_2}}", r"\frac{\mathrm{H_2}}{\mathrm{O_2}}"),
        (r"\mathrm{g/mol}", r"\mathrm{g/mol}"),
        (
            r"\mathrm{2H_2}+\mathrm{O_2}\to\mathrm{2H_2O}",
            r"\mathrm{2H_2}+\mathrm{O_2}\to\mathrm{2H_2O}",
        ),
        (r"H_2O", r"\mathrm{H_2O}"),
        (r"C_6H_{12}O_6", r"\mathrm{C_6H_{12}O_6}"),
        (r"SO_4^{2-}", r"\mathrm{SO_4^{2-}}"),
        (r"F_net", r"F_net"),
        (r"C_max", r"C_max"),
    ],
)
def test_chemistry_preserves_outer_commands_and_complete_subscripts(source, tex):
    expected = "示例 $" + tex + "$。"
    assert board.normalize_chem_board_text("示例 " + source + "。") == expected
    assert board.normalize_chem_board_text(expected) == expected
    assert not board.has_incomplete_board_math(expected)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("\frac{H_2}{O_2}", r"\frac{\mathrm{H_2}}{\mathrm{O_2}}"),
        ("\tfrac{H_2}{O_2}", r"\tfrac{\mathrm{H_2}}{\mathrm{O_2}}"),
        ("\text{FeCl_3}", r"\mathrm{FeCl_3}"),
        (r"\sqrt{H_2}", r"\sqrt{\mathrm{H_2}}"),
        (r"\frac{\sqrt{O_2}}{H_2}", r"\frac{\sqrt{\mathrm{O_2}}}{\mathrm{H_2}}"),
        (r"\frac{H_2}{O_2}\times100", r"\frac{\mathrm{H_2}}{\mathrm{O_2}}\times100"),
    ],
)
def test_chemistry_does_not_pair_a_price_with_the_formula_opener(body, expected):
    for prefix, delimiters in product(
        (
            "示例 ",
            r"价格 \$100，示例 ",
            "价格 $100，示例 ",
            "价格 $100 或 $200，示例 ",
            "已知 $x$，示例 ",
        ),
        (("", ""), ("$", "$"), ("$$", "$$"), (r"\(", r"\)"), (r"\[", r"\]")),
    ):
        left, right = delimiters
        src = prefix + left + body + right + "。"
        result = board.normalize_chem_board_text(src)
        assert result == prefix + (left or "$") + expected + (right or "$") + "。", src
        assert board.normalize_chem_board_text(result) == result
        assert not board.has_incomplete_board_math(result)


@pytest.mark.parametrize("norm", [board._normalize_board_katex, board.normalize_chem_board_text])
def test_unfinished_species_do_not_gain_an_inner_dollar_pair(norm):
    for opener, formula in product(
        ("$", "$$", r"\(", r"\["),
        (
            r"\frac{H_2}{O_2}",
            r"\mathrm{C_6H_{12}O_6}",
            r"FeCl_3",
            r"Na_2CO_3",
            r"Ca(OH)_2",
            r"NH_4^+",
            r"SO_4^{2-}",
            r"Fe^{3+}",
            r"NaCl",
            r"Al2(SO4)3",
            r"2H_2+O_2\to2H_2O",
            r"CO_2",
            r"CuSO_4\cdot5H_2O",
            r"({CO_3})^2",
        ),
    ):
        for stop in range(1, len(formula) + 1):
            prefix = "示例 " + opener + formula[:stop]
            assert norm(prefix) == prefix


@pytest.mark.parametrize(
    "expression",
    [
        "F_{0.025}(8,3)",
        "F_{0.05}(3, 8)",
        "P_{.25}(1,2)",
        "f_i(x,y)",
        "f_n(x, y, z)",
        "g_{i_j}(a, b)",
        "x_i=f(a,b)",
        "z_i=h(f(x,y),g(u,v))",
        "f_i(a, (b,c))",
        "g_i(x_i,y_j)",
        "\\sqrt{f(x,y)}",
        "\\iint_R f(x,y)\\,dx\\,dy",
        "\\lim_{x\\to0} f(x,y)",
        "x_i\\in[0,1]",
        "x_i \\in (-2,3]",
        "x_i\\in[-2, 3)",
        "f_i[0, 1]",
        "g_n((x,y),z) = x+y",
        "(x,y) = (x_i, y_i)",
        "P_i(1, -2.5)",
        "(A, B) \\cdot (C, D)",
    ],
)
def test_commas_inside_arguments_and_intervals_stay_with_their_operands(expression):
    source = "示例 " + expression + "。"
    result = board._normalize_board_katex(source)
    assert result == "示例 $" + expression + "$。"
    assert board._normalize_board_katex(result) == result
    assert not board.has_incomplete_board_math(result)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("F_{0.025}(8, 3), then check.", "$F_{0.025}(8, 3)$, then check."),
        ("x_i, then solve", "$x_i$, then solve"),
        ("x_i, using x^2", "$x_i$, using $x^2$"),
        ("x_i, 2", "$x_i$, 2"),
        ("(x_i, never change)", "($x_i$, never change)"),
        ("x_i, (etc.)", "$x_i$, (etc.)"),
        ("x_i, y_j", "$x_i, y_j$"),
    ],
)
def test_prose_commas_stay_outside_the_formula(source, expected):
    assert board._normalize_board_katex(source) == expected
    assert board._normalize_board_katex(expected) == expected


@pytest.mark.parametrize("number", [".5", "1.25", ".25x", ".25x_i", ".25x^2", "0.25x^2", "1.25e-3"])
def test_decimal_operands_attached_to_scripts_keep_their_fractional_part(number):
    for operator, atom, pre in product(
        ("+", "-", "−", "×", r"\times ", "*", "/", "=", " - "),
        ("x^2", "x_i", "x_1^2", r"\frac{1}{2}", r"\sqrt{2}", r"\theta", "(x+1)^2", "x_{i_j}^2"),
        ("示例 ", "价格 $100，比较 "),
    ):
        for expr in (atom + operator + number, number + operator + atom):
            result = board._normalize_board_katex(pre + expr + "。")
            assert result == pre + "$" + expr + "$。"
            assert board._normalize_board_katex(result) == result
            assert not board.has_incomplete_board_math(result)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("-.5x^2", "-.5x^2"),
        ("F_{0.025}(8, 3)-1.5", "F_{0.025}(8, 3)-1.5"),
        ("-(.3x)^2", "-(.3x)^2"),
        ("0.25x^2-1.5", "0.25x^2-1.5"),
        ("-x_i^2+.4", "-x_i^2+.4"),
        (r"-\frac12×.4", r"-\frac{1}{2}×.4"),
        (r".5\sqrt2", r".5\sqrt{2}"),
    ],
)
def test_decimal_multipliers_do_not_leave_the_sign_outside_math(source, expected):
    assert board._normalize_board_katex(f"计算 {source}。") == "计算 $" + expected + "$。"


@pytest.mark.parametrize(
    "literal",
    [
        "1.2.3",
        "version 3.11",
        "release_1.2.3",
        "v1.2.3.md",
        "data_v1.2.csv",
        "x_1.2.3.txt",
        "r_2@example.org",
        "前面 $0.50",
        "价格 $100.50 与 $2.50。",
        "$10.50-$12.75",
        r"\$5.25–\$10.00",
        "[x_2](test.2.md)",
        r"C:\x.y\z_1.py",
        "https://example.org/x_i/.5",
    ],
)
def test_decimal_recognition_respects_versions_prices_and_file_names(literal):
    assert board._normalize_board_katex(literal) == literal
    assert board._normalize_board_katex(literal + "，计算 x^2。") == literal + "，计算 $x^2$。"


@pytest.mark.parametrize("sign", ["+", "-"])
@pytest.mark.parametrize(
    "operand",
    [
        "16",
        ".5",
        "R^2",
        "R^2+1",
        "2PC",
        "x",
        "xy",
        "π",
        "Δt",
        "∞",
        "α+β",
        "sin x",
        r"\,16",
        "2PC+1",
        "(x-1)^2",
        r"\sqrt{2}",
        r"\sin x",
        r"\frac{3}{2}",
    ],
)
@pytest.mark.parametrize("gap", ["", " "])
def test_numeric_power_does_not_consume_a_binary_sign_as_an_ionic_charge(sign, operand, gap):
    body = "PT^2=PC^2" + sign + gap + operand
    expected = "$" + body + "$"
    assert board.normalize_chem_latex_inside_math(body) == body
    assert board.normalize_chem_board_text(expected) == expected
    assert board.normalize_chem_board_text("示例 " + body + "。") == "示例 " + expected + "。"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (r"Cu^2+SO_4^2-", r"\mathrm{Cu^{2+}}\mathrm{SO_4^{2-}}"),
        (r"Ca^2++CO_3^2-\to CaCO_3", r"\mathrm{Ca^{2+}}+\mathrm{CO_3^{2-}}\to \mathrm{CaCO_3}"),
        (r"Fe^3+ + 3OH^- \to Fe(OH)_3", r"\mathrm{Fe^{3+}} + 3\mathrm{OH^-} \to \mathrm{Fe(OH)_3}"),
        (r"Fe^{3+}+3OH^-\to Fe(OH)_3", r"\mathrm{Fe^{3+}}+3\mathrm{OH^-}\to \mathrm{Fe(OH)_3}"),
        (r"SO_4^2- + Ba^2+\to BaSO_4", r"\mathrm{SO_4^{2-}} + \mathrm{Ba^{2+}}\to \mathrm{BaSO_4}"),
        (r"Fe^3+(aq)", r"\mathrm{Fe^{3+}}(aq)"),
        (r"Fe^3+\,(aq)", r"\mathrm{Fe^{3+}}\,(aq)"),
        (r"Fe^3+ ions", r"\mathrm{Fe^{3+}} ions"),
        (r"Fe^3+\ \mathrm{(aq)}", r"\mathrm{Fe^{3+}}\ \mathrm{(aq)}"),
        (r"PC^2-\ 3", r"PC^2-\ 3"),
        (r"Fe^3+\xrightarrow{+e^-}Fe^2+", r"\mathrm{Fe^{3+}}\xrightarrow{+e^-}\mathrm{Fe^{2+}}"),
        (r"F_2^2-x", r"\mathrm{F_2}^2-x"),
        (r"F_2^2-3", r"\mathrm{F_2}^2-3"),
        (r"CO_2^2+ O_2", r"\mathrm{CO_2}^2+ \mathrm{O_2}"),
    ],
)
def test_binary_operators_and_real_charges_can_coexist(source, expected):
    actual = board.normalize_chem_board_text("$" + source + "$")
    assert actual == "$" + expected + "$"
    assert board.normalize_chem_board_text(actual) == actual
    assert not board.has_incomplete_board_math(actual)


@pytest.mark.parametrize(
    "word",
    [
        "Compare",
        "compare",
        "Compute",
        "Solve",
        "Find",
        "Show",
        "Use",
        "Given",
        "Now",
        "Let",
        "Do",
        "How",
        "one",
        "add",
        "get",
        "set",
        "ask",
        "two",
        "tax",
        "Then",
        "No",
        "So",
        "Price",
        "USD",
        "Value",
        "Evaluate",
        "Answer",
        "Proof",
        "Python",
        "JSON",
        "KaTeX",
    ],
)
def test_english_words_do_not_become_factors_next_to_math(word):
    for expr, tex in [
        ("x^2", "x^2"),
        ("x_i", "x_i"),
        ("x_{i_j}^2", "x_{i_j}^2"),
        ("x^2=4", "x^2=4"),
        (r"-\frac12", r"-\frac{1}{2}"),
        ("dfrac13", r"\dfrac{1}{3}"),
        (r"\sqrt2", r"\sqrt{2}"),
        (r"\lim_{x\to0}x", r"\lim_{x\to0}x"),
    ]:
        for template in (
            "{word} {expr}",
            "{word} {expr}.",
            "{expr} {word}!",
            "先看 {word} {expr}。",
        ):
            src = template.format(word=word, expr=expr)
            result = board._normalize_board_katex(src)
            assert result == template.format(word=word, expr="$" + tex + "$"), src
            assert board._normalize_board_katex(result) == result


@pytest.mark.parametrize(
    "formula",
    [
        r"\int_L Pdx + Qdy + Rdz",
        r"\oint_L Pdx + Qdy = \iint_D dxdy",
        r"\iint_R f(x,y) \, dxdy = \iint_S f(g(u,v), h(u,v)) \left| \frac{\partial(x,y)}{\partial(u,v)} \right| \, dudv",
        r"dxdy = r\,dr\,d\theta",
        r"\frac{a}{b}\div\frac{c}{d}=\frac{ad}{bc},\quad bcd\ne0",
        r"sin x + cos x = 1",
        r"ABC + DEF = GHI",
        r"NaCl + H_2O = NaOH + HCl",
        r"mgh = \frac{1}{2} mv^2",
        r"2 mol \times 3",
    ],
)
def test_differentials_products_functions_and_units_stay_in_one_display(formula):
    actual = board._normalize_board_katex(formula)
    assert actual == "$$" + formula + "$$"
    assert board._normalize_board_katex(actual) == actual
    assert not board.has_incomplete_board_math(actual)
