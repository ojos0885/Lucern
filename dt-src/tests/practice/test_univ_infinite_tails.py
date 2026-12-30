"""One-sided growth and periodic functions at infinite endpoints."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("lo", "hi", "body"),
    [
        ("0", "+oo", "sin(x)"),
        ("-oo", "0", "cos(x)"),
        ("-oo", "+oo", "sin(x)"),
        ("0", "+oo", "sin(3*x+2)"),
        ("+oo", "0", "cos(5*x)"),
        ("0", "+oo", "sin(x)^2"),
        ("-oo", "0", "cos(x)^4"),
        ("-oo", "+oo", "abs(sin(x))"),
        ("0", "+oo", "1+sin(x)"),
        ("0", "+oo", "exp(x)"),
        ("-oo", "0", "exp(-x)"),
        ("-oo", "+oo", "exp(-x)"),
        ("-oo", "+oo", "x*exp(x)"),
        ("0", "+oo", "exp(x^2)"),
        ("-oo", "2", "exp((x-1)^2)"),
        ("0", "+oo", "x*exp(x)"),
        ("0", "+oo", "1/sqrt(1+x^2)"),
        ("1", "+oo", "x/sqrt(1+x^2)"),
        ("0", "+oo", "1/sqrt(x+1)"),
        ("-oo", "0", "1/sqrt(1-x)"),
        ("0", "+oo", "sqrt(x^2+1)/x^2"),
        ("1", "+oo", "sqrt(1+x^2)/x^2"),
        ("0", "+oo", "1/(1+sqrt(x))"),
    ],
)
def test_divergence_on_either_tail(lo, hi, body):
    task = rf"\int_{{{lo}}}^{{{hi}}} {body} dx"
    assert verify_univ_calc_answer(task, "发散").passed
    for answer in ["收敛", "0"]:
        assert not verify_univ_calc_answer(task, answer).passed


@pytest.mark.parametrize(
    ("lo", "hi", "body", "expected"),
    [
        ("0", "+oo", "exp(-x)", "1"),
        ("-oo", "0", "exp(x)", "1"),
        ("-oo", "+oo", "exp(-x^2)", "sqrt(pi)"),
        ("0", "+oo", "x*exp(-x)", "1"),
        ("0", "+oo", "exp(-x)*sin(x)", "1/2"),
        ("0", "+oo", "exp(-x)*cos(x)", "1/2"),
        ("0", "+oo", "1/(1+x^2)", "pi/2"),
        ("0", "+oo", "1/(1+x)^(3/2)", "2"),
        ("-oo", "0", "1/(1-x)^(3/2)", "2"),
        ("0", "+oo", "1/(1+x^2)^(3/2)", "1"),
        ("0", "+oo", "x/(1+x^2)^(3/2)", "1"),
        ("0", "+oo", "1/(1+sqrt(x))^3", "1"),
        ("0", "+oo", "1/(sqrt(x)*(1+x))", "pi"),
        ("1", "+oo", "(sqrt(x^2+1)-x)/x^2", "sqrt(2)-1+ln(2/(1+sqrt(2)))"),
        ("0", "+oo", "sin(x)/x", "pi/2"),
    ],
)
def test_convergent_infinite_tails(lo, hi, body, expected):
    task = rf"\int_{{{lo}}}^{{{hi}}} {body} dx"
    assert not verify_univ_calc_answer(task, "发散").passed
    assert verify_univ_calc_answer(task, expected).passed
    assert not verify_univ_calc_answer(task, "0").passed


@pytest.mark.parametrize(
    ("lo", "hi", "body", "result"),
    [
        ("0", "+oo", "sin(3*x)/x", "pi/2"),
        ("+oo", "0", "sin(2*x)/x", "-pi/2"),
        ("-oo", "+oo", "sin(2*x)/x", "pi"),
        ("-oo", "0", "sin(-x)/x", "-pi/2"),
        ("0", "+oo", "exp(-2*x)*sin(3*x)", "3/13"),
        ("0", "+oo", "exp(-2*x)*cos(3*x)", "2/13"),
        ("-oo", "0", "exp(2*x)*sin(3*x)", "-3/13"),
        ("-oo", "0", "exp(2*x)*cos(3*x)", "2/13"),
        ("+oo", "0", "exp(-2*x)*sin(3*x)", "-3/13"),
    ],
)
def test_signed_and_reversed_infinite_endpoints(lo, hi, body, result):
    task = rf"\int_{{{lo}}}^{{{hi}}} {body} dx"
    assert verify_univ_calc_answer(task, result).passed
    assert not verify_univ_calc_answer(task, "-(" + result + ")").passed
