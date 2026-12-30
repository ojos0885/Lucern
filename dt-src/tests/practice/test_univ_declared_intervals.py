"""Natural logarithms use precisely the domain stated for their variable."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("question", "domain"),
    [
        (r"已知 x \in (0,\pi/2]，求原函数", None),
        ("在 x∈(0,π) 上求原函数", None),
        (r"在 x \in [\frac{1}{3},2) 时", None),
        ("0<x≤2", None),
        ("π/2>x>0", None),
        ("当 x≥0.1 时", None),
        ("求原函数，x > 2", None),
        ("", r"(0,\pi)"),
        ("", {"x": "(0, 0.25]"}),
        ("", "x∈[1/4,1]"),
        ("", r"x \geq \frac{1}{2}"),
        ("", r"[0.0001, \infty)"),
        ("", r"0.25 < x \leq 2"),
    ],
)
def test_positive_fractional_or_trigonometric_bounds(question, domain):
    for expected, correct, wrong in [
        ("ln|x|+C", "ln(x) + C", "ln(-x)+C"),
        ("ln|x|", "ln(x)", "ln(-x)"),
        ("sqrt(x^2)", "x", "-x"),
    ]:
        ctx = {"domain": domain} if domain else {}
        assert verify_univ_calc_answer(
            expected, correct, question=question, problem_context=ctx
        ).passed
        assert not verify_univ_calc_answer(
            expected, wrong, question=question, problem_context=ctx
        ).passed


@pytest.mark.parametrize(
    ("question", "domain"),
    [
        ("x∈(-1,π)", None),
        ("若 y∈(0,π)", None),
        ("x>0 或 x<0", None),
        ("x∈(0,π)或者 x=-1", None),
        ("-x>0", None),
        ("- x >0", None),
        ("y + x>1", None),
        ("x>0,x<0", None),
        ("0>x>-1", None),
        ("x>0.1-1", None),
        ("x≥-0.1", None),
        ("y+x>1", None),
        ("x∈(π,0)", None),
        ("", {"y": r"(0,\pi)"}),
        ("", "x∈(-1, π/2]"),
        ("", r"(0,\pi) \cup (-\infty,-1)"),
        ("", r"(0,0)"),
        ("", r"(0,-1)"),
        ("", r"[2,1]"),
        ("", r"(0,1/0]"),
        ("", r"0<x<\sqrt{-1}"),
        ("", r"(0,2) + (-3,-1)"),
    ],
)
def test_negative_ambiguous_or_empty_domains_are_not_positive(question, domain):
    assert not verify_univ_calc_answer(
        "ln|x|+C", "ln(x)+C", question=question, problem_context={"domain": domain}
    ).passed


@pytest.mark.parametrize("domain", [r"(-\infty,-1]", "-2<x<0", "x<-0.25", r"x\leq-1/2", "[-2,-1]"])
def test_explicit_negative_ranges_preserve_the_other_log_branch(domain):
    ctx = {"domain": domain}
    assert verify_univ_calc_answer("ln|x|+C", "ln(-x)+C", problem_context=ctx).passed
    assert not verify_univ_calc_answer("ln|x|+C", "ln(x)+C", problem_context=ctx).passed
