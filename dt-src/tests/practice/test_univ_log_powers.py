"""Classify log powers at zero and infinity independently of their apparent antiderivative."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("lo", "hi", "body"),
    [
        ("0", "1", "ln(x)/x"),
        ("0", "1", "ln(x)^2/x"),
        ("1", "0", "ln(x)/x^2"),
        ("0", "1/e", "1/(x*ln(x))"),
        ("0", "1/e", "1/(x*sqrt(-ln(x)))"),
        ("0", "1/e", "1/(x^2*ln(x)^3)"),
        ("e", "+oo", "1/(x*ln(x))"),
        ("e", "+oo", "1/(x*sqrt(ln(x)))"),
        ("+oo", "e", "ln(x)^2/x"),
        ("e", "+oo", "1/(sqrt(x)*ln(x)^4)"),
        ("1", "+oo", "ln(x)/x"),
        ("0", "2", "1/(x*ln(x)^2)"),
        ("1/2", "2", "1/ln(x)"),
        ("0", "+oo", "ln(x)^2"),
        ("0", "+oo", "1/(x*ln(x)^2)"),
    ],
)
def test_log_power_improper_integrals_diverge(lo, hi, body):
    problem = rf"\int_{{{lo}}}^{{{hi}}} {body} dx"
    assert verify_univ_calc_answer(problem, "发散").passed
    for answer in ("0", "1", "收敛"):
        assert not verify_univ_calc_answer(problem, answer).passed


@pytest.mark.parametrize(
    ("lo", "hi", "body", "expected"),
    [
        ("0", "1", "ln(x)", "-1"),
        ("0", "1", "ln(x)^2", "2"),
        ("0", "1", "ln(x)^3", "-6"),
        ("0", "1", "ln(x)/sqrt(x)", "-4"),
        ("0", "1", "ln(x)^2/sqrt(x)", "16"),
        ("0", "1", "x*ln(x)", "-1/4"),
        ("0", "1/e", "1/(x*ln(x)^2)", "1"),
        ("1/e", "0", "1/(x*ln(x)^3)", "1/2"),
        ("0", "1/e", "2/(x*sqrt(-ln(x))^3)", "4"),
        ("e", "+oo", "1/(x*ln(x)^2)", "1"),
        ("+oo", "e", "1/(x*ln(x)^3)", "-1/2"),
        ("e", "+oo", "1/(x*ln(x)^(3/2))", "2"),
        ("1", "+oo", "ln(x)/x^2", "1"),
        ("1", "+oo", "ln(x)^2/x^2", "2"),
        ("1", "+oo", "ln(x)/x^(3/2)", "4"),
        ("e", "e^2", "1/(x*ln(x))", "ln(2)"),
        ("1", "e", "1/(x*sqrt(ln(x)))", "2"),
    ],
)
def test_log_power_convergent_integrals(lo, hi, body, expected):
    problem = rf"\int_{{{lo}}}^{{{hi}}} {body} dx"
    assert not verify_univ_calc_answer(problem, "发散").passed
    assert verify_univ_calc_answer(problem, expected).passed
    assert not verify_univ_calc_answer(problem, "-(" + expected + ")").passed
