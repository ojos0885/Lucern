"""Acceptance cases are independent of paper names, courses and question labels."""

from fractions import Fraction

import pytest

from deeptutor.services.course_study.attempt_models import StudyWork
from deeptutor.services.course_study.checks import check_line, mark_work
from deeptutor.services.course_study.comparisons import comparison
from deeptutor.services.course_study.discrete import discrete_lesson
from deeptutor.services.course_study.exercise import Lesson
from deeptutor.services.course_study.expression import axis_relation, number, points
from deeptutor.services.course_study.time_mapping import graph_lesson

p1 = "求 x[n] = sin(πn/4 + π/6) 的最小正周期。说明为什么它最小。"
p2 = "给定 a[−1] = 2，a[0] = −1，a[2] = 3，其余为零。\n画出 b[n] = a[1−n]，标出所有非零位置和相应的幅值。"
p3 = "已知 g(t) = f(1−2t) 如下图。折点依次为 (0,0)、(1,2)、(3,0)，相邻点用直线相连，区间外恒为零。画出 f 的图像，标明峰点与两端。"
p4 = "沿用第Ⅱ问给定的序列 a[n]，令 z[n] = a[n] + δ[n]。求 z[n] 的能量。这里 δ[n] 为单位冲激序列。"
p5 = "已知 A≠0, 求 x[n]=A sin(3πn/8+φ) 的最小正周期"
p6 = "设 x[0]=2，x[1]=3，其余为零，求 y[n]=x[1-n]x[n]"
p7 = "x[-1]=1，x[0]=2，x[1]=3，其余为零，求 x[n] 的能量。"


def compile_exercise(prompt, given="", variant="original", lang="zh", conditions=""):
    lesson = Lesson("test", prompt, lang, variant, "comparison")
    return (
        graph_lesson(lesson) or discrete_lesson(lesson, given, conditions) or comparison(lesson, "")
    )


def mark(exercise, answer, notes="", **steps):
    return mark_work(
        exercise,
        StudyWork(final=answer, reasoning=notes, responses=steps),
        "zh",
        independent=not bool(steps),
        first=True,
        help_count=0,
    )


@pytest.mark.parametrize(
    "prompt,answer,wrong",
    [
        (p1, "8", "16"),
        (p2, "b[-1]=3，b[1]=-1，b[2]=2", "(2,2),(-1,-1),(1,3)"),
        (p3, "(-5,0),(-1,2),(1,0)", "(0,2),(1,0),(-5,0)"),
        (p4, "13", "15"),
        (p5, "16", "8"),
        (p6, "y[0]=6，y[1]=6", "y[0]=3,y[1]=2"),
        (p7, "14", "21"),
        ("x[0]=2,x[1]=-1,x[2]=4,其余为零,求能量。", "21", "14"),
    ],
)
def test_different_methods_stay_separate(prompt, answer, wrong):
    guide = compile_exercise(prompt, p2 if prompt == p4 else "")
    assert mark(guide, answer).status == "result_only"
    rejected = mark(guide, wrong)
    assert rejected.status == "revise"
    assert rejected.first_difference is None


@pytest.mark.parametrize(
    "equation",
    [
        "u=1−2t",
        "f(u)=g((1-u)/2)",
        "g((1-u)/2)=f(u)",
        "2t+u=1",
        "1-2t=u",
        "g(t)=f(1-2t)",
        "t=(1-u)/2",
        "t=0.5-0.5u",
        r"t=\frac{1-u}{2}",
        "f(1-2t)=g(t)",
        "u=-(2t-1)",
        "(1-u)/2=t",
    ],
)
def test_forward_and_inverse_equalities_are_equivalent(equation):
    exercise = compile_exercise(p3)
    r = mark(exercise, "(1,0) (-1,2) (-5,0)", equation)
    assert len(r.checks) == 2 and all(c.outcome == "match" for c in r.checks)
    assert r.first_difference is None
    assert r.status == "result_only"  # the hand sketch is never marked


def test_wrong_direction_vs_insufficient_work():
    ex = compile_exercise(p3)
    wrong = mark(ex, "0", "u=(1-t)/2\ng(1)=f(0)")
    assert wrong.first_difference.step_id == "relation"
    assert wrong.first_difference.observed == "u=(1-t)/2"
    ambiguous = mark(ex, "0")
    assert ambiguous.status == "review" and ambiguous.first_difference is None
    assert "用反" not in ambiguous.summary
    only_peak = mark(ex, "", peak="0")
    assert only_peak.first_difference.step_id == "peak" and "式子" in only_peak.summary
    report = mark(ex, "", read="(0,0)(1,2)(3,0)", relation="f(u)=g((1-u)/2)", peak="(1-1)/2=0")
    assert report.first_difference.step_id == "peak"
    assert [s.outcome for s in report.checks] == ["match", "match", "mismatch"]


def test_discrete_condition_and_marking_boundaries():
    assert mark(compile_exercise(p1), "N=8", "ω/(2π)=1/8").status == "verified"
    assert mark(compile_exercise(p5), "16", "ratio=1/8").status == "revise"
    assert mark(compile_exercise(p4, p2), "E=13", "z[0]=-1+1=0").status == "verified"
    assert mark(compile_exercise(p4, p2), "13", "z[0]=1").first_difference.step_id == "origin"
    assert mark(compile_exercise(p4, p2), "13", "I used another derivation").status == "result_only"
    ex = compile_exercise(p2.replace("1−n", "3−n"))
    assert mark(ex, "(1,3),(3,-1),(4,2)", index="m+n=3").status == "result_only"
    assert mark(ex, "(1,3),(3,-1),(4,2)", index="n=3+m").first_difference.step_id == "index"


@pytest.mark.parametrize(
    "text",
    [
        p3.replace("直线", "抛物线"),
        p3.replace("1−2t", "t*t"),
        p3.replace("(1,2)", "(1,0)"),
        p5.replace("A≠0", ""),
        p5.replace("A≠0", "A=0"),
        p1.replace("πn/4", "πn"),
        p1.replace("sin", "0sin"),
        p1.replace("sin", "cos").replace("πn/4", "n*n"),
        p2.replace("其余为零", ""),
        p2.replace("1−n", "1+n"),
        p7.replace("2，", "2+3，"),
        p4,
        p6.replace("x[0]=2", "x[0]=i"),
        "解释这幅图的意义。",
        "Prove that the sequence is periodic.",
        "用公式求能量，结果为 24。",
    ],
)
def test_unsupported_or_ambiguous_prompts_do_not_autograde(text):
    guide = compile_exercise(text)
    assert not guide.final_step and mark(guide, "8").status == "review"


@pytest.mark.parametrize(
    "word",
    [
        "0/0",
        "2/0",
        "a[1]",
        "2^33",
        "6+foo",
        "",
        "2" + "(" * 400,
        "1 2",
        "1/2t",
        "2**3",
        "test(1)",
        "12/(-2+2)",
    ],
)
def test_uncertain_notation_is_not_evaluated(word):
    assert number(word) is None
    assert axis_relation(word, "u", "t") is None
    assert points(word) is None


def test_can_report_transfer_without_reclassifying_substitution():
    ex = compile_exercise(p3, variant="sibling")
    assert ex.spec.variant_family == "sibling"
    assert ex.diagram.offset == 3 and ex.diagram.factor == -2
    assert mark(ex, "(-3,0),(1,2),(3,0)").status == "result_only"
    reverse = compile_exercise(p3, variant="reverse")
    assert reverse.spec.angle == "solve_input" and "5/3" not in reverse.spec.stem_zh
    assert mark(reverse, "5/3, 1/3", "9−3t=4").status == "verified"
    assert mark(reverse, "5/3, 1/3").status == "result_only"
    assert mark(reverse, "5/3, 1/3", "9−3t=5").status == "revise"
    assert mark(reverse, "1.666,1/3").status == "revise"
    assert mark(reverse, "1/3,5/3").status == "revise"
    later = compile_exercise(p3, variant="delayed")
    assert mark(later, "B", "4,2").status == "verified"
    assert mark(later, "B").status == "result_only"
    assert mark(later, "A", "4,2").status == "revise"


def test_perturbed_axes_and_separate_language():
    text = "Given g(t) = f(-3+4t), join (-2,0),(0,7),(5,0) with straight segments and set to zero elsewhere. Sketch f."
    g = compile_exercise(text, lang="en")
    assert g.diagram.factor == 4 and g.diagram.offset == -3
    assert check_line(g.spec.steps[2], "-3", "en").outcome == "match"
    assert mark(g, "(-11,0), (-3,7), (17,0)").status == "result_only"
    assert all(step.prompt_en and all(h.prompt_en for h in step.hints) for step in g.spec.steps)
    assert "height" in g.principle
    assert number("-5 / 3") == Fraction(-5, 3)


def test_the_two_distinct_geometric_series_are_comparisons():
    sparse = compile_exercise(r"Find the Z transform of $x[n]=\sum_{k=0}^{\infty}a^k\delta[n-5k]$.")
    blocks = compile_exercise(r"Z transform of $x[n]=\alpha^{\lfloor n/3\rfloor}u[n]$.")
    assert r"\frac{1}{1-a z^{-5}}" in sparse.spec.final_answer
    assert r"1+z^{-1}+z^{-2}" in blocks.spec.final_answer
    assert "整个复平面" in sparse.spec.final_answer
    assert r"$|z|>|a|^{1/5}$" in sparse.spec.final_answer
    assert "whole complex plane" in sparse.spec.steps[-1].hints[-1].prompt_en
    assert "整个复平面" not in blocks.spec.final_answer
    assert mark(sparse, sparse.spec.final_answer).status == "review"
    assert mark(blocks, blocks.spec.final_answer).status == "review"
    assert (
        "零初始条件"
        in compile_exercise("求传递函数，会影响零输入响应吗？").spec.steps[1].hints[-1].prompt_zh
    )


@pytest.mark.parametrize(
    "prompt",
    [
        p1.replace("π/6", "π/0"),
        p1.replace("π/6)", "π/6)u[n]"),
        p2.replace("其余为零", "其余不为零"),
        p2.replace("其余为零", "其余为0.5"),
        p2.replace("b[n]", "a[n]"),
        p3.replace("外恒为零", "外不为零"),
        p3.replace("用直线", "用非直线"),
        p3.replace("画出 f 的图像", "求 f 的能量"),
        p3.replace("画出 f 的图像", "求 f(t)+g(t)"),
        p3.replace("区间外恒为零", "区间外取 3，零点另计"),
        p3.replace("区间外恒为零", "nonzero elsewhere"),
        p7.replace("x[n] 的能量", "x[n]+x[n-1] 的能量"),
        p7.replace("x[n] 的能量", "x[n]x[n] 的能量"),
        p7.replace("x[n] 的能量", "x[n-1]+1 的能量"),
        p6 + ", z[n]=x[n]y[n]",
    ],
)
def test_unsupported_additional_conditions_fall_back_instead_of_grading(prompt):
    ex = compile_exercise(prompt)
    assert not ex.final_step
    assert mark(ex, "8").status == "review"


def test_do_not_drop_an_inconsistent_intermediate_equality():
    ex = compile_exercise(p1)
    assert mark(ex, "8", "ratio=7/8=1/8").status != "verified"
    assert mark(ex, "8", "ratio=2/16=1/8").status == "verified"


@pytest.mark.parametrize("a,b,peak", [(-3, -5, -1), (4, -1, 4), (0, 3, 1), (8, 5, 0)])
def test_perturbed_graph_consistency_over_different_axes(a, b, peak):
    prompt = f"已知 g(t)=f({a}{b:+}t)，折点为 ({peak-2},0),({peak},3),({peak+4},0)，折线连接，范围外为零。求 f 的图像。"
    ex = compile_exercise(prompt)
    assert ex.diagram
    expected = sorted((a + b * t, h) for t, h in ex.diagram.points)
    text = ", ".join(f"({x:g},{y:g})" for x, y in expected)
    assert mark(ex, text, relation=f"u={a}{b:+}t", peak=str(a + b * peak)).status == "result_only"
    assert (
        mark(ex, text, relation=f"t=(u-({a}))/({b})", width=str(6 * abs(b))).status == "result_only"
    )


def test_cancel_only_under_initial_rest_and_keep_the_full_homogeneous_solution():
    eq = r"求零输入和零状态响应。$(D^2+2D+1)y(t)=(D+1)x(t)$，$x(t)=e^{-2t}u(t)$。"
    ex = compile_exercise(eq)
    assert [step.step_id for step in ex.spec.steps] == ["state", "transfer", "forced", "free"]
    assert "零初始条件" in ex.spec.steps[1].hints[-1].prompt_zh
    assert r"\frac{1}{s+1}" in ex.spec.final_answer
    assert r"(e^{-t}-e^{-2t})u(t)" in ex.spec.final_answer
    assert r"(C_1+C_2 t)e^{-t}" in ex.spec.final_answer
    assert "loses solutions" in ex.spec.steps[-1].hints[-1].prompt_en
    plain = compile_exercise(eq.replace("e^{-2t}", "exp(−2t)").replace("D^2", "D²"))
    assert plain.spec.final_answer == ex.spec.final_answer
    assert ex.requires_review and mark(ex, ex.spec.final_answer).status == "review"


def test_cancel_a_different_factor_and_distinguish_a_repeated_input_pole():
    shared = r"$(D²+5D+6)y(t)=(D+3)x(t)$."
    en = comparison(
        Lesson(
            "new",
            "Find the zero-state response. $x(t)=e^{-2t}u(t)$.",
            "en",
            "original",
            "comparison",
        ),
        shared,
    )
    assert r"$H(s)=\frac{s+3}{(s+3)(s+2)}=\frac{1}{s+2}$" in en.spec.final_answer
    assert r"t e^{-2t}u(t)" in en.spec.final_answer
    assert r"C_1 e^{-3t}+C_2 e^{-2t}" in en.spec.final_answer
    assert "repeated pole" in en.spec.steps[2].hints[-1].prompt_en
    no_input = compile_exercise("求传递函数。" + shared)
    assert "forced" not in [step.step_id for step in no_input.spec.steps]
    assert "X(s)" in no_input.spec.final_answer


@pytest.mark.parametrize(
    "equation",
    [
        "-(D^2+2D+1)y(t)=(D+1)x(t)",
        "(D^2+2D+1)y(t)=(D+1)x(t)+f(t)",
        "(D^2+2D+1)y(t)=(D+1)x(t)\n+f(t)",
        "(D^2+2D+2)y(t)=(D+1)x(t)",
        "(D^2+2D+1)y(t)=(D-1)x(t)",
        "(D^2+2D+1)y(t)=(D+1)x(t), y(t)=0",
        "(D^2+2D+1)y(t)=(D+1)x(t)，D 为差分算子",
    ],
)
def test_do_not_drop_sign_terms_conditions_or_force_a_common_factor(equation):
    ex = compile_exercise("求传递函数。" + equation)
    assert ex.spec.angle == "comparison"
    assert ex.requires_review
