"""A regular summand must not hide a pole. Preserve cancellation and finite integrals."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("expression", "wrong"),
    [
        ("1/x+sin(x)", "0"),
        ("sin(x)+1/x^2", "-2"),
        ("cos(x)/x+1", "2"),
        ("sin(x)/(x^2)+x", "0"),
        ("1/(1-cos(x))", "-2*cot(1/2)"),
        ("1/(exp(x)-1)", "-1"),
        ("1/(exp(2*x)-1)^2", "0"),
        ("1/(sqrt(x+2)-sqrt(2))", "0"),
        ("x^2/(sin(x)-x)", "0"),
        ("(1-cos(x))/x^4", "-1"),
        ("sin(x)*tan(x)/x^3", "0"),
        ("(1+x)/|x|", "0"),
        ("sin(3*x)/(1-cos(x))", "0"),
        ("1/(sin(x)-x)", "0"),
        ("1/x+1/|x|", "0"),
        ("1/(exp(x)-1)-1/x^2", "0"),
    ],
)
def test_additive_or_composite_poles_require_a_one_sided_convergence_check(expression, wrong):
    exercise = rf"\int_{{-1}}^1 {expression} dx"
    assert verify_univ_calc_answer(exercise, "发散").passed
    assert not verify_univ_calc_answer(exercise, wrong).passed


@pytest.mark.parametrize(
    ("expression", "value"),
    [
        ("sin(x)/x", "1.892166140734366"),
        ("sin(2*x)/sin(x)", "4*sin(1)"),
        ("(exp(x)-1)/x", "2.114501750751457"),
        ("1/(exp(x)-1)-1/x", "-1"),
        ("(1-cos(x))/x^2", "0.972770752470645"),
        ("(sin(x)-x)/x^3", "-0.327856361043220"),
        ("sin(x)-1/x+1/x", "0"),
        ("1/x-sin(x)/x^2", "0"),
        ("x^2/(1-cos(x))", "4.114541568858292"),
        ("(exp(x)-1)/sin(x)", "2.24659172072861"),
        ("1/(x^2+1)+1/sqrt(|x|)", "pi/2+4"),
    ],
)
def test_the_leading_powers_can_cancel(expression, value):
    exercise = rf"\int_{{-1}}^1 {expression} dx"
    assert not verify_univ_calc_answer(exercise, "发散").passed
    assert verify_univ_calc_answer(exercise, value).passed


@pytest.mark.parametrize(
    ("lo", "hi", "expression"),
    [
        ("0", "2", "1/(exp(x-1)-1)"),
        ("0", "2", "1/(1-cos(3*x-3))"),
        ("2", "0", "1/(x-1-sin(x-1))"),
        ("0", "2", "1/(sqrt(x)-1)"),
        ("0", "2", "1/(ln(x)-ln(2))"),
        ("0", "1", "1/(1-cos(x))"),
        ("-1", "0", "1/x-1/|x|"),
        ("0", "1", "1/x+1/|x|"),
        ("-1", "1", "1/(exp(x)-1)"),
        ("-1", "1", "1/(exp(x)-1)-2/x"),
        ("-1", "1", "1/x-sin(x)/x^3"),
        ("-1", "1", "1/(1-cos(x))-1/x^2"),
        ("-1", "1", "1/(x-sin(x))-1/x"),
        ("-1", "1", "1/(x-sin(x))-6/x^3"),
        ("0", "pi", "1/(1+cos(x))"),
        ("3", "4", "1/(1+cos(x))"),
        ("1", "3", "1/(exp(x)-exp(2))"),
        ("-1", "1", "tan(2*x)"),
    ],
)
def test_poles_inside_a_shifted_or_one_sided_interval(lo, hi, expression):
    task = rf"\int_{{{lo}}}^{{{hi}}} {expression} dx"
    assert verify_univ_calc_answer(task, "发散").passed
    for value in ["0", "收敛"]:
        assert not verify_univ_calc_answer(task, value).passed


@pytest.mark.parametrize(
    ("lo", "hi", "expr", "answer"),
    [
        ("0", "1", "1/x-1/|x|", "0"),
        ("-1", "0", "1/x+1/|x|", "0"),
        ("-1", "1", "1/x-sin(x)/x^2", "0"),
        ("0", "2", "1/(exp(x-1)-1)-1/(x-1)", "-1"),
        ("-1", "1", "1/(exp(x)-1)-1/x", "-1"),
        ("0", "1", "(1-cos(x))/x^2", "0.48638537623532"),
        ("-1", "1", "1/(exp(x)+1)", "1"),
        ("-1", "1", "1/(1+cos(x))", "2*tan(1/2)"),
    ],
)
def test_removable_side_has_no_principal_value_shortcut(lo, hi, expr, answer):
    task = rf"\int_{{{lo}}}^{{{hi}}} {expr} dx"
    assert not verify_univ_calc_answer(task, "发散").passed
    assert verify_univ_calc_answer(task, answer).passed
