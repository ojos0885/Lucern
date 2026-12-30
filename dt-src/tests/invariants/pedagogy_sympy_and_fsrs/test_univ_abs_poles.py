"""A shifted absolute value can put two distinct poles inside an integral."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u

X = sp.Symbol("x", real=True)


@pytest.mark.parametrize(
    ("expr", "lo", "hi"),
    [
        (1 / (sp.Abs(X) - 1), -2, 2),
        (1 / sp.Abs(sp.Abs(X) - 1), -2, 2),
        (1 / (sp.Abs(X) - 1) ** 2, 0, 3),
        (1 / (sp.Abs(X) - 1) ** 2, 3, 0),
        (1 / (sp.Abs(X) - 1), -2, 0),
        (1 / (sp.Abs(2 * X + 3) - 1), -4, 0),
        (1 / (sp.Abs(X - sp.Rational(1, 3)) - sp.Rational(1, 20000)), 0, 1),
        (1 / (2 - 3 * sp.Abs(X)), 0, 1),
        (1 / (sp.Abs(X**2 - 1) - 1), -1, 1),
        (1 / (sp.Abs(sp.Abs(X) - 1) - sp.Rational(1, 2)), 0, 1),
        ((X - 1) / (sp.Abs(X) - 1), -2, 2),
    ],
)
def test_poles_detected_before_quadrature(expr, lo, hi):
    assert u._integral_divergence(expr, X, sp.Integer(lo), sp.Integer(hi)) is True
    assert u._eval_definite_integral_bounded(expr, X, sp.Integer(lo), sp.Integer(hi)) is None


@pytest.mark.parametrize(
    ("expr", "lo", "hi"),
    [
        (1 / (sp.Abs(X) + 1), -2, 2),
        (1 / (sp.Abs(X) - 1), 2, 3),
        ((X - 1) / (sp.Abs(X) - 1), 0, 2),
        ((X - 1) * (X + 1) / (sp.Abs(X) - 1), -2, 2),
        (1 / sp.sqrt(sp.Abs(sp.Abs(X) - 1)), -2, 2),
        ((sp.Abs(X) - 1) ** 2, -2, 2),
        (1 / (sp.Abs(X - 4) - 2), 0, 1),
        (1 / (sp.Abs(X) - 5), 0, 1),
    ],
)
def test_outside_cancelled_or_integrable_singularities_are_not_poles(expr, lo, hi):
    assert u._integral_divergence(expr, X, sp.Integer(lo), sp.Integer(hi)) is False


@pytest.mark.parametrize(
    "task",
    [
        r"\int_{-2}^2 1/(|x|-1) dx",
        r"\int_{-2}^2 1/(|x|-1)^2 dx",
        r"\int_0^1 1/(2-3|x|) dx",
        r"\int_0^1 1/(|2x-1|-1/2) dx",
        r"\int_{-2}^2 (x-1)/(|x|-1) dx",
    ],
)
def test_principal_value_is_not_an_ordinary_convergent_answer(task):
    def ok(answer):
        return u.verify_univ_calc_answer(task, answer, checker="check_defint_bounds").passed

    assert ok("发散")
    for wrong in ("0", "收敛", "2", "1", "-1"):
        assert not ok(wrong)
