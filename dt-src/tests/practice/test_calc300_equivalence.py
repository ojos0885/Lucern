"""Accept common student notation without turning a different function into a match."""

from __future__ import annotations

import pytest

from deeptutor.services.practice.calc_drill import generate_problem
from deeptutor.services.practice.calc_drill.registry import _verify_problem_answer
from deeptutor.services.practice.stem_verifiers.univ_stem import (
    _parse_calc_sympy,
    verify_univ_calc_answer,
)


@pytest.mark.parametrize(
    ("expected", "typed", "wrong"),
    [
        ("2*x+2", "2(x+1)", "2(x-1)"),
        ("x/2-1", "0.5 (x-2)", "0.5(x-1)"),
        ("(x+1)/500", "2e-3(x+1)", "2e-2(x+1)"),
        ("x**3+x**2", "x^2(x+1)", "x^2(x-1)"),
        ("1-cos(2*x)", r"2\sin^2{x}", r"2\cos^2{x}"),
        ("-a/b", r"\frac{-a}{b}", r"\frac{a}{b}"),
        ("-a/b", r"-\frac{a}{b}", r"-\frac{b}{a}"),
        (r"1/\sqrt{2}", r"\sqrt{2}/2", r"\sqrt{2}"),
        ("1/8", "0.125", "-0.125"),
        ("2", "log10(100)", "log10(10)"),
        ("pi*exp(x)", r"\pi e^x", "pi*x"),
    ],
)
def test_scalar_notation_preserves_sign_and_scale(expected, typed, wrong):
    check = "check_limit_exact"
    assert _parse_calc_sympy(typed) is not None
    assert verify_univ_calc_answer(expected, typed, checker=check).passed
    assert not verify_univ_calc_answer(expected, wrong, checker=check).passed


@pytest.mark.parametrize("level", [91, 93, 94, 105, 139, 143])
def test_calc300_factored_answers_parse_and_grade_without_text_fallback(level):
    problem = generate_problem(level)
    raw = problem.expected_answer
    value = _parse_calc_sympy(raw)
    assert value is not None, raw
    assert _verify_problem_answer(problem, f"1*({raw})")[0]
    assert not _verify_problem_answer(problem, f"-({raw})")[0]
