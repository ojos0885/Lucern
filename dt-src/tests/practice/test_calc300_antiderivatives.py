"""Check families of real antiderivatives against the declared domain."""

from __future__ import annotations

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("question", "context"),
    [
        (r"\int \frac{1}{x}\,dx \quad (x>0)", {}),
        (r"在 \(x\in(0,+\infty)\) 上求原函数", {}),
        ("求原函数，x＞0", {}),
        (r"已知 x ∈ (0,2)", {}),
        ("0<x<1", {}),
        ("", {"domain": "[1, 2]"}),
        ("", {"domain": {"x": "(0, +∞)"}}),
        ("", {"domain": "x > 0"}),
        ("", {"domain": "(0, +∞)"}),
    ],
)
def test_log_absolute_value_on_an_explicit_positive_domain(question, context):
    def check(answer):
        result = verify_univ_calc_answer(
            r"\ln|x|+C",
            answer,
            question=question,
            checker="check_antideriv_const",
            problem_context=context,
        )
        assert result is not None
        return result.passed

    assert check(r"\ln(x) + C")
    assert check("ln|x|+C")
    assert check("C+log(x)")
    assert not check("ln(x)")
    assert not check("-ln(x)+C")
    assert not check("ln(-x)+C")


@pytest.mark.parametrize(
    ("expected", "typed", "question"),
    [
        ("ln|x|+C", "ln(x)+C", ""),
        ("ln|x|+C", "ln(x)+C", "x<0"),
        ("ln|x|+C", "ln(x)+C", "-x>0"),
        ("ln|x|+C", "ln(x)+C", "x>0.0-1"),
        ("ln|x|+C", "ln(x)+C", "t>0"),
        ("ln|x|+C", "ln(x)+C", "x>0 或 x<0"),
        ("ln|x|+C", "ln(x)+C", "x∈(-1,1)"),
        ("ln|x-2|+C", "ln(x-2)+C", "x>0"),
        ("x^2+C", "x^2+C*x", ""),
        ("x^2+C", "x^2+C^2", ""),
        ("x^2+C", "x^2+0*C", ""),
        ("x^2+C", "x^2+C+z", ""),
        ("x^2+C", "x^2+C+x/10000000", ""),
        ("x^2+C", "x^2+C+(10x-7)^2*(10x-13)^2*(10x-21)^2", ""),
        ("x^2+C", "x^2+C+ln(-1)", ""),
        ("x^2+C", "x^2+C+sqrt(-1)", ""),
        ("x^2+C", "x^2+C*sqrt(-1)", ""),
    ],
)
def test_constants_and_domains_cannot_be_recovered_from_a_few_probes(expected, typed, question):
    result = verify_univ_calc_answer(
        expected, typed, question=question, checker="check_antideriv_const"
    )
    assert result is not None and not result.passed


@pytest.mark.parametrize(
    ("expected", "typed"),
    [
        ("sin(x)^2+C", "-cos(x)^2 + C"),
        ("x^2+C", "2C + x*x + 3"),
        (r"\ln|x|+C", r"\frac{1}{2} \ln(x^2) + C"),
        ("ln|x-1|+C", "ln|1-x| + c"),
    ],
)
def test_additive_constants_do_not_change_an_antiderivative(expected, typed):
    assert verify_univ_calc_answer(expected, typed, checker="check_antideriv_const").passed
