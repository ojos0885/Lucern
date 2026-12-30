"""Close corners inside nested absolute values must not disappear between samples."""

from time import perf_counter

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u

X = sp.Symbol("x", real=True)


@pytest.mark.parametrize(
    ("body", "lo", "hi", "expected"),
    [
        (sp.Abs(X), -1, 1, 1),
        (sp.Abs(sp.Abs(2 * X - 1) - sp.Rational(1, 4)), 0, 1, sp.Rational(5, 16)),
        (sp.Abs(sp.Abs(X) - 1), -2, 2, 2),
        (-sp.Abs(sp.Abs(X) - 1), -2, 2, -2),
        (sp.Abs(sp.Abs(X) - 1), 2, -2, -2),
        (X * sp.Abs(X - 1), 0, 2, 1),
        (sp.Abs(X**2 - 1), -2, 2, 4),
        (sp.Abs(X) * sp.Abs(X - 1), 0, 2, 1),
        (sp.Abs(2 * X - 1), 0, 1, sp.Rational(1, 2)),
        (sp.Abs(2 * X - 1), 0, 0, 0),
        (sp.Abs(X * (X - 1)), 0, 1, sp.Rational(1, 6)),
        (sp.Abs(X * (X - 1)), -1, 1, 1),
        (sp.Abs(X) + sp.Abs(X - 2), -1, 1, 5),
        (sp.Abs(X**2 + X + 1), 0, 1, sp.Rational(11, 6)),
        (sp.Abs(X - sp.Rational(2, 3)), 1, 2, sp.Rational(5, 6)),
    ],
)
def test_bounded_absolute_value_integrals_are_exact(body, lo, hi, expected, monkeypatch):
    def no_sampling(*args, **kwargs):
        pytest.fail("These polynomial pieces have exact breakpoints")

    monkeypatch.setattr(u, "_mp_real_function", no_sampling)
    value = u._eval_definite_integral_bounded(body, X, sp.Integer(lo), sp.Integer(hi))
    assert value == expected
    assert value.is_Rational


@pytest.mark.parametrize("k", [3, 4, 7, 10, 15, 22, 30])
@pytest.mark.parametrize("c", [sp.Rational(1, 3), sp.Rational(3, 7), sp.Rational(1, 2)])
def test_thin_triangular_cap_has_nonzero_area(c, k):
    d = sp.Rational(1, 10**k)
    inner = sp.Abs(X - c)
    # Outside (c-d, c+d) the terms cancel identically.
    cap = sp.Abs(inner - d) - inner + d
    value = u._eval_definite_integral_bounded(cap, X, sp.S.Zero, sp.S.One)
    assert value == 2 * d * d


@pytest.mark.parametrize(
    ("task", "valid", "wrong"),
    [
        (r"\int_{-2}^2 ||x|-1| dx", "2", "-2"),
        (r"\int_{2}^{-2} ||x|-1| dx", "-2", "2"),
        (r"\int_{0}^1 |2x-1| dx", "1/2", "0"),
        (r"\int_0^1 |x^2-x| dx", "1/6", "-1/6"),
        (r"\int_0^1 ||x-1/3|-1/10000|-|x-1/3|+1/10000 dx", "2e-8", "0"),
        (r"\int_{-1}^1 |x||x-1| dx", "1", "2"),
    ],
)
def test_area_sign_and_small_nonzero_contributions(task, valid, wrong):
    assert u.verify_univ_calc_answer(task, valid, checker="check_geom_integral_app").passed
    assert not u.verify_univ_calc_answer(task, wrong, checker="check_geom_integral_app").passed


def test_piecewise_path_obeys_deadline_and_does_not_mask_poles():
    body = sp.Abs(sp.Abs(X) - 1)
    assert u._eval_definite_integral_bounded(body, X, -sp.S.One, sp.S.One, budget_s=0) is None
    assert u._eval_definite_integral_bounded(1 / body, X, -sp.Integer(2), sp.Integer(2)) is None
    assert u._eval_definite_integral_bounded(1 / sp.Abs(X), X, -sp.S.One, sp.S.One) is None


@pytest.mark.parametrize(
    "expr",
    [
        ((sp.Abs(X) + 1) ** 5 + 1) ** 5,
        sp.Abs(X - sp.Integer(2) ** 257),
        sum(sp.Abs(X - i) for i in range(7)),
        sp.Abs(sp.sin(X)),
        sp.Abs(X) ** -1,
    ],
)
def test_expansion_bounds_apply_before_polynomial_construction(expr, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Do not expand an unsupported or oversized term")

    monkeypatch.setattr(sp, "Poly", forbidden)
    assert u._integrate_abs_pieces(expr, X, sp.S.Zero, sp.S.One, perf_counter() + 0.25) is None


def test_piecewise_integration_never_returns_an_unfinished_sum():
    expr = sp.Abs(X) + sp.Abs(X - 1)
    assert u._integrate_abs_pieces(expr, X, -sp.S.One, sp.S.One, 0.0) is None
    assert u._integrate_abs_pieces(expr, X, sp.S.Zero, sp.S.Zero, 0.0) is None
