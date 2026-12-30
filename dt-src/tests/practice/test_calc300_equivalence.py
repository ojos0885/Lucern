"""Accept common student notation without turning a different function into a match."""

from __future__ import annotations

import pytest

from deeptutor.services.practice.calc_drill import generate_problem
from deeptutor.services.practice.calc_drill.registry import _verify_problem_answer
from deeptutor.services.practice.stem_verifiers.univ_stem import (
    _parse_calc_sympy,
    verify_linalg_answer,
    verify_prob_answer,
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


@pytest.mark.parametrize(
    ("expected", "correct", "wrong"),
    [
        ("1/10000000", "1e-7", "-1e-7"),
        ("1/10000000", "0.0000001", "0"),
        ("0", "sin(pi)", "1e-7"),
        ("10000000", "10^7", "10000001"),
        ("10000000", "10000000.0", "10000000.1"),
        ("1", "1.0", "1.0000000000000001"),
        ("1/10", "0.1", "0.1+1e-30"),
        ("1/3", "2/6", "1/3+1/10000000"),
        ("1", "sin(x)^2+cos(x)^2", "1+1/100000000"),
        ("exp(-45)", "1/exp(45)", "exp(-46)"),
        ("pi", "2*asin(1)", "pi+1/10^8"),
    ],
)
def test_exact_results_do_not_inherit_an_absolute_error_floor(expected, correct, wrong):
    for verify, checker in (
        (verify_univ_calc_answer, "check_limit_exact"),
        (verify_linalg_answer, "check_det_exact_symbolic"),
    ):
        assert verify(expected, correct, checker=checker).passed
        assert not verify(expected, wrong, checker=checker).passed


@pytest.mark.parametrize("level,seed", [(37, 630), (34, 1228062942), (38, 477323393)])
def test_positive_exponential_limits_are_not_zero(level, seed):
    problem = generate_problem(level, seed)
    assert _verify_problem_answer(problem, problem.expected_answer)[0]
    for wrong in ("0", "-1e-8", "1e-10", "发散"):
        assert not _verify_problem_answer(problem, wrong)[0]


@pytest.mark.parametrize(
    ("expected", "wrong"),
    [("1e-7", "0"), ("0", "1e-7"), ("1e-7", "-1e-7"), ("1", "1.0001"), ("1e-7", "2e-7")],
)
def test_probability_roundoff_never_crosses_zero_or_probability_bounds(expected, wrong):
    assert verify_prob_answer(expected, expected, checker="check_prob_bounds").passed
    assert not verify_prob_answer(expected, wrong, checker="check_prob_bounds").passed


def test_statistical_rounding_and_decimal_fractions_stay_available():
    assert verify_prob_answer("12.5", "12.5001", checker="check_chi2_gof_conting").passed
    assert verify_prob_answer("1/4", "25%", checker="check_prob_bounds").passed


def test_explicit_decimal_approximations_preserve_nonzero_scale():
    assert verify_univ_calc_answer("pi", "3.141593", checker="check_limit_exact").passed
    assert verify_univ_calc_answer("sqrt(2)", "1.414214", checker="check_limit_exact").passed
    assert not verify_univ_calc_answer("exp(-45)", "0.00000001", checker="check_limit_exact").passed
