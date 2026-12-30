"""Exact non-rational endpoints and affine coefficients in real-domain checks."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("reference", "answer", "bounds", "ok"),
    [
        ("ln|x-pi|+C", "ln(x-pi)+C", "x>pi", True),
        ("ln|x-pi|+C", "ln(pi-x)+C", "0<x<pi", True),
        ("ln|x-pi|+C", "ln(x-pi)+C", "x>3", False),
        ("ln|sqrt(2)*x-1|", "ln(sqrt(2)*x-1)", "x>1", True),
        ("ln|sqrt(2)*x-1|", "ln(sqrt(2)*x-1)", "x>1/2", False),
        ("1", "(x-pi)/(x-pi)", "(pi,4]", True),
        ("1", "(x-pi)/(x-pi)", "[pi,4]", False),
        ("1", "(x-pi)/(x-pi)", "[3,4]", False),
        ("1", "(x^2-pi)/(x^2-pi)", "[0,1]", True),
        ("1", "(x^2-pi)/(x^2-pi)", "[0,2]", False),
        ("sqrt((x-pi)^2)", "pi-x", "[0,pi]", True),
        ("sqrt((x-pi)^2)", "x-pi", "[pi,4]", True),
        ("sqrt((x-pi)^2)", "pi-x", "[0,4]", False),
    ],
)
def test_interval_contains_the_exact_root(reference, answer, bounds, ok):
    assert (
        verify_univ_calc_answer(reference, answer, problem_context={"domain": bounds}).passed is ok
    )


@pytest.mark.parametrize(
    ("lo", "hi", "body", "expected", "ok"),
    [
        ("0", "pi", "sqrt(pi-x)^2", "pi^2/2", True),
        ("0", "4", "sqrt(pi-x)^2", "4*pi-8", False),
        ("sqrt(2)", "2", "sqrt(x-sqrt(2))^2", "3-2*sqrt(2)", True),
        ("0", "sqrt(2)", "sqrt(x-sqrt(2))^2", "-1", False),
        ("0", "1", "sqrt(pi-x^2)^2", "pi-1/3", True),
        ("0", "2", "sqrt(pi-x^2)^2", "2*pi-8/3", False),
    ],
)
def test_real_integral_with_exact_constants(lo, hi, body, expected, ok):
    task = rf"\int_{{{lo}}}^{{{hi}}} {body} dx"
    assert verify_univ_calc_answer(task, expected).passed is ok
