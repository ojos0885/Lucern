"""Pointwise derivative verification must concern the entire requested expression."""

import pytest

from deeptutor.learning import custom_lecture_compiler as lecture


@pytest.mark.parametrize(
    "location, expected",
    [
        ("在 $x=\\pi/3$ 处", r"\pi/3"),
        ("在 $x=1+2$ 处", "1+2"),
        ("在 $x=\\frac{1}{3}+2$ 处", r"\frac{1}{3}+2"),
        (r"在 \(x=\sqrt{2}\) 处", r"\sqrt{2}"),
        (r"在 \[x=1-\sqrt2\] 处", r"1-\sqrt2"),
        ("在 $$x=-\\frac{\\pi}{3}$$ 处", r"-\frac{\pi}{3}"),
        ("在 $x=\\dfrac12$ 处", r"\dfrac12"),
        ("在 $x=\\tfrac13$ 处", r"\tfrac13"),
        ("在 x＝3π/4 处", "3π/4"),
        ("在点 x=1/2 处", "1/2"),
        ("在 x = -2.5 处", "-2.5"),
        ("at x=2.", "2"),
        ("at x=1.25/3.", "1.25/3"),
        ("at x=(1 + 2)/3.", "(1+2)/3"),
        ("at x=pi/3 and report its slope.", "pi/3"),
        ("at the point $x=0.2$.", "0.2"),
        ("在 x=1+ 处", None),
        ("在 x=1/ 处", None),
        ("在 $x=1+$ 处", None),
        ("在 $x=2+y$ 处", None),
        ("在 $x=1/2", None),
        ("在 $x=2+\\sqrt{$ 处", None),
        ("在 $x=1, 2$ 处", None),
        ("在 $x=\\pi/0.5$ 处", r"\pi/0.5"),
    ],
)
def test_tangent_point_is_never_a_numeric_prefix(location, expected):
    for variable in ("x", "t"):
        fn = f"f({variable})={variable}^2"
        text = "求函数 $" + fn + "$ " + location.replace("x", variable)
        spec = lecture._extract_calculus_extrema_spec(text)
        if expected is None:
            assert spec is None
        else:
            assert spec and spec["eval_at"]
            assert spec["eval_at"] == lecture._compile_safe_sympy_expr(expected, set())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "point,expected,slope",
    [
        (r"\pi/3", "pi/3", "2*pi/3"),
        ("1+2", "3", "6"),
        (r"\sqrt{2}", "sqrt(2)", "2*sqrt(2)"),
        (r"\frac{1}{2}", "1/2", "1"),
    ],
)
async def test_verified_slope_uses_the_point_in_the_question(point, expected, slope):
    req = lecture.CustomLectureRequest(
        question_text="求函数 $f(x)=x^2$ 在 $x=" + point + "$ 处的切线斜率。"
    )
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    evaluated = facts.computed_values["eval_point"]
    assert evaluated and evaluated["x"] == expected and evaluated["slope"] == slope
    assert "f'(" + expected + ")=" + slope in facts.verification_summary


@pytest.mark.asyncio
@pytest.mark.parametrize("point", ["1+", "1/", "2+y", r"\pi/", "2,3"])
async def test_unfinished_or_unsupported_point_cannot_earn_a_function_badge(point):
    req = lecture.CustomLectureRequest(
        question_text="求函数 $f(x)=x^2$ 在 $x=" + point + "$ 处的切线斜率。"
    )
    facts, spec = await lecture.compute_verified_fact_sheet(req)
    assert not facts.sympy_verified and spec is None
    assert not facts.computed_values
