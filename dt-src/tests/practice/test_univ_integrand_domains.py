"""Simplification cannot extend a definite integral onto a non-real interval."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("lo", "hi", "body", "answer"),
    [
        ("-1", "1", "sqrt(x)^2", "0"),
        ("1", "-1", "sqrt(x)^2", "0"),
        ("-2", "-1", "1+ln(x)-ln(x)", "1"),
        ("-1", "1", "1+0*ln(x)", "2"),
        ("-1", "1", "exp(ln(x))", "0"),
        ("-2", "1", "sqrt(x+1)^2", "3/2"),
        ("0", "2", "sqrt(x-1)^2", "0"),
        ("-2", "2", "sqrt(1-x^2)^2", "-4/3"),
        ("0", "2", "sin(asin(x))", "2"),
        ("-1", "1", "cosh(acosh(x))", "0"),
        ("0", "2", "tanh(atanh(x))", "2"),
        ("0", "1", "sqrt((x-1/3)*(x-2/3))^2", "1/18"),
        ("0", "1", "sqrt((x-1/3)*(x-1/3-1/100000))^2", "1/9-1/600000"),
    ],
)
def test_interval_with_a_nonreal_part_is_not_integrated_after_folding(lo, hi, body, answer):
    task = rf"\int_{{{lo}}}^{{{hi}}} {body} dx"
    assert not verify_univ_calc_answer(task, answer).passed


@pytest.mark.parametrize(
    ("lo", "hi", "body", "answer"),
    [
        ("0", "1", "sqrt(x)^2", "1/2"),
        ("0", "1", "exp(ln(x))", "1/2"),
        ("-2", "2", "exp(ln(x^2))", "16/3"),
        ("-1", "1", "sqrt(1-x^2)^2", "4/3"),
        ("-1", "2", "sqrt(x+1)^2", "9/2"),
        ("-1", "1", "sin(asin(x))", "0"),
        ("-1", "1", "tanh(atanh(x))", "0"),
        ("1", "2", "cosh(acosh(x))", "3/2"),
        ("-1", "1", "x/x", "2"),
        ("-1", "1", "ln(x^2)-ln(x^2)+1", "2"),
        ("-2", "2", "(x^2-1)/(x-1)", "4"),
        ("-1", "1", "sqrt(x^2)^2", "2/3"),
    ],
)
def test_real_integrals_can_have_removable_point_exclusions(lo, hi, body, answer):
    task = rf"\int_{{{lo}}}^{{{hi}}} {body} dx"
    assert verify_univ_calc_answer(task, answer).passed
    assert not verify_univ_calc_answer(task, "发散").passed


@pytest.mark.parametrize(
    ("lo", "hi", "body", "answer"),
    [
        ("-1", "1", "1+0/(abs(x)-x)", "2"),
        ("-1", "1", "1+0/(abs(x)+x)", "2"),
        ("-1", "1", "1+0/(sin(x)^2+cos(x)^2-1)", "2"),
        ("0", "1", "1+0*ln(1-x-x^3)", "1"),
        ("0", "1", "1+0*sqrt(ln(x))", "1"),
        ("1", "2", "1+0*sqrt(-ln(x))", "1"),
        ("0", "2*pi", "1+0*sqrt(sin(x))", "2*pi"),
    ],
)
def test_folded_non_polynomial_conditions(lo, hi, body, answer):
    task = rf"\int_{{{lo}}}^{{{hi}}} {body} dx"
    assert not verify_univ_calc_answer(task, answer).passed


@pytest.mark.parametrize(
    ("lo", "hi", "body", "answer"),
    [
        ("-2", "0", "1+0/(abs(x)-x)", "2"),
        ("0", "2", "1+0/(abs(x)+x)", "2"),
        ("0", "1", "sqrt(-ln(x))^2", "1"),
        ("0", "pi", "sqrt(sin(x))^2", "2"),
        ("0", "2*pi", "sqrt(1-cos(x))^2", "2*pi"),
        ("0", "1", "sqrt(1-x^4)^2", "4/5"),
        ("-1", "1", "sqrt((x^2-1)^2)^2", "16/15"),
    ],
)
def test_admissible_non_polynomial_and_high_order_conditions(lo, hi, body, answer):
    task = rf"\int_{{{lo}}}^{{{hi}}} {body} dx"
    assert verify_univ_calc_answer(task, answer).passed
