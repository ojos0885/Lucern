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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "expr,point",
    [
        ("1/x", "0"),
        ("x/x", "0"),
        (r"\frac{x^2-1}{x-1}", "1"),
        (r"\frac{1}{1/x}", "0"),
        (r"\ln x", "-1"),
        (r"\sqrt{x}", "-1"),
        (r"\sqrt{x}", "0"),
        (r"\sqrt{x}^2", "0"),
        (r"\sqrt{x}\cdot\sqrt{x}", "0"),
        (r"\sqrt{x}^2", "-1"),
        (r"\sqrt{x^2}", "0"),
        ("x^2", "1/0"),
        ("x^2", r"\sqrt{-1}"),
        (r"\tan x", r"\pi/2"),
        ("x^2+log(x)-log(x)", "0"),
        ("x^2+sqrt(x)-sqrt(x)", "-1"),
    ],
)
async def test_tangent_requires_a_finite_two_sided_derivative_of_the_original_function(expr, point):
    req = lecture.CustomLectureRequest(
        question_text=f"求函数 $f(x)={expr}$ 在 $x={point}$ 处的切线斜率。"
    )
    facts, spec = await lecture.compute_verified_fact_sheet(req)
    assert not facts.sympy_verified, facts.verification_summary
    assert spec is None and not facts.computed_values
    assert not any(term in facts.verification_summary for term in ("zoo", "nan", "I*pi"))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "expr,point,value,slope",
    [
        (r"\sqrt{x}", "4", "2", "1/4"),
        (r"\frac{x^2-1}{x-1}", "2", "3", "1"),
        ("x/x", "-1", "1", "0"),
        (r"\sqrt{x}^2", "9", "9", "1"),
        (r"\ln x", "1", "0", "1"),
        (r"\tan x", "0", "0", "1"),
        ("1/(1/x)", "2", "2", "1"),
        ("x^2+sqrt(x)-sqrt(x)", "2", "4", "4"),
    ],
)
async def test_regular_tangent_survives_domain_checks(expr, point, value, slope):
    req = lecture.CustomLectureRequest(
        question_text=f"Find the tangent slope of $f(t)={expr.replace('x', 't')}$ at $t={point}$."
    )
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    assert facts.computed_values["eval_point"] == {"x": point, "y": value, "slope": slope}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "expr,bounds",
    [
        ("1/x", "-1,1"),
        ("(x-1)^2/x", "0,2"),
        (r"\frac{x^2-1}{x-1}", "0,2"),
        ("1/(1/x)", "-1,1"),
        (r"\sqrt{x}", "-1,1"),
        (r"\sqrt{x}^2", "-1,1"),
        (r"\ln x", "0,1"),
        (r"\tan x", r"0,\pi"),
        ("x^2", "2,-1"),
        ("x^2", "-1,1/0"),
        ("x^2", "0,a"),
        ("x^2", "0,1+"),
    ],
)
async def test_extrema_require_the_whole_closed_interval_in_the_original_domain(expr, bounds):
    req = lecture.CustomLectureRequest(
        question_text=f"求函数 $f(x)={expr}$ 在闭区间 $[{bounds}]$ 上的最大值与最小值。"
    )
    facts, spec = await lecture.compute_verified_fact_sheet(req)
    assert not facts.sympy_verified, facts.verification_summary
    assert not facts.computed_values and spec is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "expr,bounds,minimum,maximum",
    [
        ("1/x", "1,2", "1/2", "1"),
        (r"\frac{x^2-1}{x-1}", "-1,0", "0", "1"),
        (r"\sqrt{x}", "0,1", "0", "1"),
        (r"\sqrt{x}^2", "0,4", "0", "4"),
        ("x^2", "1,1", "1", "1"),
        ("x^2", "-1,1+2", "0", "9"),
        ("x^2", "−2，1", "0", "4"),
        (r"\tan x", r"-\pi/4,\pi/4", "-1", "1"),
    ],
)
async def test_valid_closed_intervals_keep_real_extrema_including_endpoints(
    expr, bounds, minimum, maximum
):
    req = lecture.CustomLectureRequest(
        question_text=f"Find the extrema of $f(x)={expr}$ on $[{bounds}]$."
    )
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    assert facts.computed_values["global_min"]["y"] == minimum
    assert facts.computed_values["global_max"]["y"] == maximum


@pytest.mark.parametrize("bounds", ["[0,2", "[0,]", "[0,1,2]", "[0,1)"])
def test_incomplete_closed_interval_does_not_become_an_unrestricted_problem(bounds):
    for label in ("在闭区间", "on the closed interval"):
        question = f"求 $f(x)=x^2$ {label} {bounds} 的最值。"
        assert lecture._extract_calculus_extrema_spec(question) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "expr, slope, low, high",
    [
        ("x^3-3x", "24", "2", "52"),
        (r"\frac{x^2-1}{x-1}", "1", "3", "5"),
        (r"\sqrt{x}^2", "1", "2", "4"),
    ],
)
async def test_combined_interval_and_tangent_still_fit_the_math_sandbox(expr, slope, low, high):
    question = f"求函数 $f(x)={expr}$ 在闭区间 $[2,4]$ 上的最值及在 $x=3$ 处的切线斜率。"
    spec = lecture._extract_calculus_extrema_spec(question)
    script = lecture._build_sympy_script(spec)
    assert lecture.inspect_pure_math_python(script).is_pure_math
    facts, _ = await lecture.compute_verified_fact_sheet(
        lecture.CustomLectureRequest(question_text=question)
    )
    assert facts.sympy_verified, facts.verification_summary
    values = facts.computed_values
    assert values["eval_point"]["slope"] == slope
    assert (values["global_min"]["y"], values["global_max"]["y"]) == (low, high)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "expr,bounds,xmin,ymin,xmax,ymax",
    [
        (r"\sin x", r"2\pi,4\pi", "7*pi/2", "-1", "5*pi/2", "1"),
        (r"\cos x", r"2\pi,7\pi/2", "3*pi", "-1", "2*pi", "1"),
        ("x^2", "0,1/1000000000", "0", "0", "1/1000000000", "1/1000000000000000000"),
        ("x^2", "-0.000001,0.000002", "0", "0", "1/500000", "1/250000000000"),
        (
            "x^2",
            "0.0000000001,0.0000000002",
            "1/10000000000",
            "1/100000000000000000000",
            "1/5000000000",
            "1/25000000000000000000",
        ),
        ("(x-0.0000002)^2", "0,0.0000003", "1/5000000", "0", "0", "1/25000000000000"),
        (r"\sqrt{x^2-2x+1}", "0,2", "1", "0", "0", "1"),
    ],
)
async def test_verified_extrema_use_exact_bounds_and_all_stationary_points(
    expr, bounds, xmin, ymin, xmax, ymax
):
    req = lecture.CustomLectureRequest(
        question_text=f"求函数 $f(x)={expr}$ 在 $[{bounds}]$ 上的最大值和最小值。"
    )
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    values = facts.computed_values
    assert (values["global_min"]["x"], values["global_min"]["y"]) == (xmin, ymin)
    assert (values["global_max"]["x"], values["global_max"]["y"]) == (xmax, ymax)


@pytest.mark.asyncio
@pytest.mark.parametrize("lo, hi", [(0, 1), (1, 1), (0.000002, 0.000003), (-1.123456, -1.123451)])
async def test_closed_interval_chart_and_stationary_points_respect_exact_bounds(lo, hi):
    req = lecture.CustomLectureRequest(
        question_text=f"Find the extrema of $f(x)=x^2$ on $[{lo:.6f},{hi:.6f}]$."
    )
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    data = facts.computed_values
    assert data["x_range"] == [lo, hi]
    points = data["curve_points"]
    if lo == hi:
        assert len(points) < 4
    else:
        assert len(points) >= 4
        assert points[0][0] == lo and points[-1][0] == hi
        assert all(lo <= x <= hi for x, _ in points)
    if lo > 0 or hi < 0:
        assert not data["critical_points"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("expr", "roots"),
    [
        ("x^3/x", []),
        (r"\frac{(x-1)^3}{x-1}", []),
        ("(x^2-1)^3/(x^2-1)", ["0"]),
        ("1/(1/x)^2", []),
        ("x^2+log(x)-log(x)", []),
        ("x^2+sqrt(x)-sqrt(x)", []),
        ("(x+1)^2+sqrt(x)-sqrt(x)", []),
        ("(x-2)^2+1/(x-1)-1/(x-1)", ["2"]),
        ("(x-2)^2+log(x)-log(x)", ["2"]),
        ("(x-1)^2+sqrt(x)-sqrt(x)", ["1"]),
        ("(x-1)^3/(x-1)+x/2", ["3/4"]),
    ],
)
async def test_stationary_points_require_an_interior_point_of_the_original_domain(expr, roots):
    req = lecture.CustomLectureRequest(
        question_text=f"求函数 $f(x)={expr}$ 的驻点与极值。", pace_mode="socratic"
    )
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    values = facts.computed_values
    assert [p["x"] for p in values["critical_points"]] == roots
    assert len(facts.key_coordinates) == len(roots)
    deck = lecture._compile_deterministic_custom_deck(
        req,
        facts,
        degraded=True,
        degraded_reason="no_llm_configured",
        reasoning_effort_applied="medium",
    )
    quizzes = [
        f.quick_check
        for f in deck.frames
        if f.quick_check and f.quick_check.check_id.endswith("_qc_extrema")
    ]
    assert len(quizzes) == (1 if roots else 0)
    if not roots:
        assert "极小值点" not in facts.verification_summary


@pytest.mark.asyncio
async def test_one_sided_boundary_remains_a_valid_endpoint_but_not_a_stationary_point():
    req = lecture.CustomLectureRequest(
        question_text="求函数 $f(x)=x^2+sqrt(x)-sqrt(x)$ 在闭区间 $[0,2]$ 上的最值。"
    )
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    values = facts.computed_values
    assert not values["critical_points"]
    assert values["global_min"]["x"] == "0"
    assert values["global_min"]["source"] == "endpoint"
    assert values["global_max"]["x"] == "2"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("expr", "constant"),
    [
        ("1/x", False),
        ("x^3/x", False),
        (r"\sqrt{x^2-2x+1}", False),
        ("x/x", True),
        ("x-x+1", True),
    ],
)
async def test_empty_stationary_point_list_does_not_certify_global_monotonicity(expr, constant):
    req = lecture.CustomLectureRequest(question_text=f"求函数 $f(x)={expr}$ 的导数与单调性。")
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    assert not facts.computed_values["critical_points"]
    for language in ("zh", "en"):
        board, _ = lecture._format_verified_derivation_markdown(facts, language)
        assert "全局单调" not in board
        assert "无实数驻点" not in board
        assert "No real stationary points" not in board
        if constant:
            assert ("内点" if language == "zh" else "interior point") in board
        else:
            assert ("分段" if language == "zh" else "each interval") in board


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("x^3", [("0", "stationary")]),
        ("x^4", [("0", "local_min")]),
        ("-x^6", [("0", "local_max")]),
        ("(x-3)^5", [("3", "stationary")]),
        ("(x-2)^2/10000000000", [("2", "local_min")]),
        ("-(x+1)^2/10000000000", [("-1", "local_max")]),
        ("(x^2-2)^4", [("-sqrt(2)", "local_min"), ("0", "local_max"), ("sqrt(2)", "local_min")]),
        ("(x-0.0000002)^4", [("1/5000000", "local_min")]),
        ("(x^2-1)^3", [("-1", "stationary"), ("0", "local_min"), ("1", "stationary")]),
    ],
)
async def test_stationary_point_classification_uses_exact_signs_and_multiplicity(expr, expected):
    req = lecture.CustomLectureRequest(question_text=f"求函数 $f(x)={expr}$ 的驻点与极值。")
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    points = facts.computed_values["critical_points"]
    assert [(p["x"], p["nature"]) for p in points] == expected
    if expected[0][0] == "1/5000000":
        assert facts.key_coordinates[0].x == 0.0000002
    check = lecture._build_quick_check_from_facts(
        facts, kc_id="k", frame_id="f", board_id="b", language="zh", step_role="final"
    )
    assert check.expected_answer_canonical == points[0]["y"]
    assert ("极值点" in check.praise_zh) == (expected[0][1] != "stationary")
    if expected[0][1] == "stationary":
        assert "驻点" in check.praise_zh
    for language in ("zh", "en"):
        board, _ = lecture._format_verified_derivation_markdown(facts, language)
        for point in points:
            if point["d2_at_x"] != "0" or point["nature"] == "stationary":
                continue
            left, right = ("<", ">") if point["nature"] == "local_min" else (">", "<")
            assert rf"f'(x) {left} 0 \to f'(x) {right} 0" in board


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("expr", "holes"),
    [
        ("x^3/x", [0.0]),
        ("1/x", [0.0]),
        ("1/(x-0.37)", [0.37]),
        ("1/(x-2.95)", [2.95]),
        ("1/(x+2.95)", [-2.95]),
        ("1/((x-0.32)*(x-0.35))", [0.32, 0.35]),
        ("(x^2-1)^3/(x^2-1)", [-1.0, 1.0]),
        ("1/(1/x)", [0.0]),
        (r"\tan x", [-1.5707963267948966, 1.5707963267948966]),
        ("1/(x^2-2)", [-(2**0.5), 2**0.5]),
    ],
)
async def test_verified_plot_separates_holes_even_between_sampled_abscissas(expr, holes):
    req = lecture.CustomLectureRequest(question_text=f"求函数 $f(x)={expr}$ 的导数。")
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    chart = lecture._build_sympy_micro_chart(facts, "zh", frame_id="a")
    assert chart
    curves = chart.normalized_spec.curves
    assert len(curves) == len(holes) + 1
    assert len({c.id for c in curves}) == len(curves)
    assert sum(bool(c.label) for c in curves) == 1
    assert [p for c in curves for p in c.points] == facts.computed_values["curve_points"]
    assert sum(len(c.points) for c in curves) <= 25
    for curve in curves:
        xs = [p[0] for p in curve.points]
        assert xs == sorted(set(xs))
        assert len(xs) >= 2
        assert all(h < xs[0] or h > xs[-1] for h in holes)
    for left, hole, right in zip(curves[:-1], holes, curves[1:], strict=True):
        assert left.points[-1][0] < hole < right.points[0][0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("expr", "zero_included"),
    [
        ("x^2+log(x)-log(x)", False),
        ("x^2+sqrt(x)-sqrt(x)", True),
        ("log(x)", False),
        (r"\sqrt{x}", True),
    ],
)
async def test_plot_respects_uncancelled_log_and_root_domains(expr, zero_included):
    req = lecture.CustomLectureRequest(question_text=f"求函数 $f(x)={expr}$ 的导数。")
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    chart = lecture._build_sympy_micro_chart(facts, "zh", frame_id="a")
    assert len(chart.normalized_spec.curves) == 1
    points = chart.normalized_spec.curves[0].points
    assert all(x >= 0 for x, _ in points)
    assert (points[0][0] == 0) is zero_included


@pytest.mark.asyncio
@pytest.mark.parametrize("variable", ["x", "t"])
async def test_too_many_poles_use_the_formula_instead_of_a_false_polyline(variable):
    req = lecture.CustomLectureRequest(
        question_text=f"求函数 $f({variable})=tan(20*{variable})$ 的导数。"
    )
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    chart = lecture._build_sympy_micro_chart(facts, "zh", frame_id="a")
    assert chart and chart.chart_type == "formula_anatomy_card"
    assert not facts.computed_values["curve_points"]


@pytest.mark.asyncio
@pytest.mark.parametrize("interval", ["", "在闭区间 $[3,4]$ 上的最值及"])
async def test_plot_and_point_checks_share_the_original_domain_in_the_bounded_worker(interval):
    expr = "x^2+sqrt(x-1)-sqrt(x-1)+log(x)-log(x)+1/(x-2)-1/(x-2)"
    req = lecture.CustomLectureRequest(
        question_text=f"求函数 $f(x)={expr}$ {interval}在 $x=3$ 处的切线斜率。"
    )
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    assert facts.computed_values["eval_point"] == {"x": "3", "y": "9", "slope": "6"}
    chart = lecture._build_sympy_micro_chart(facts, "zh", frame_id="a")
    assert len(chart.normalized_spec.curves) == (1 if interval else 2)
    for curve in chart.normalized_spec.curves:
        xs = [p[0] for p in curve.points]
        assert min(xs) >= 1
        assert max(xs) < 2 or min(xs) > 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "expr",
    [
        "1/(x-x)",
        "x/(x-x)",
        "x+0/0",
        "log(-1)+x",
        "x+log(-1)-log(-1)",
        "log(-x^2)",
        "sqrt(-x^2-1)",
        "sqrt(-x^2-1)-sqrt(-x^2-1)+x^2",
        "sqrt(-x^2)-sqrt(-x^2)+x^2",
        "sqrt(x-1)+sqrt(-x)",
        "x^2+log(x)+log(-x)",
        "x^2+sqrt(x)+sqrt(-x)",
    ],
)
async def test_a_real_derivative_badge_requires_a_nonempty_domain_interior(expr):
    req = lecture.CustomLectureRequest(question_text=f"求函数 $f(x)={expr}$ 的导数与驻点。")
    facts, spec = await lecture.compute_verified_fact_sheet(req)
    assert not facts.sympy_verified, facts.verification_summary
    assert facts.verification_mode == "unverified_error"
    assert spec is None and not facts.computed_values
    assert not facts.expressions and not facts.key_coordinates
    quiz = lecture._build_quick_check_from_facts(
        facts, kc_id="k", frame_id="f", board_id="b", language="zh", step_role="final"
    )
    assert quiz.check_id.endswith("_qc_concept") and not quiz.sympy_expr


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "expr",
    [
        "sqrt(x-10)",
        "sqrt(x-10)-sqrt(x-10)+x^2",
        "log(-x-100)",
        "sqrt(x-8)-sqrt(9-x)",
    ],
)
async def test_empty_plotting_window_keeps_a_valid_derivative_outside_the_window(expr):
    req = lecture.CustomLectureRequest(question_text=f"求函数 $f(x)={expr}$ 的导数。")
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    assert facts.computed_values["derivative"]
    assert not facts.computed_values["curve_points"]
    chart = lecture._build_sympy_micro_chart(facts, "zh", frame_id="f")
    assert chart and chart.chart_type == "formula_anatomy_card"
