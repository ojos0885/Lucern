"""Bounded real definite integrals use an explicit numeric function table."""

from __future__ import annotations

import time

import mpmath as mp
import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as univ

_X = sp.Symbol("x", real=True)


@pytest.mark.parametrize(
    ("task", "result"),
    [
        (r"\int_{-1}^{1} |x| dx", "1"),
        (r"\int_0^2 |x-1| dx", "1"),
        (r"\int_{-2}^2 ||x|-1| dx", "2"),
        (r"\int_1^{-1} |x| dx", "-1"),
        (r"\int_0^{2\pi} |\cos x| dx", "4"),
        (r"\int_0^{4\pi} \sqrt{(1-\cos t)^2+\sin^2 t} dt", "16"),
        (r"\int_0^4 |\sin x-0.3x| dx", "2.495074260106101"),
        (r"\int_0^1 e^{-x^2} dx", "0.746824132812427"),
        (r"\int_0^2 x |x-1| dx", "1"),
        (r"\int_0^1 \ln(x) dx", "-1"),
        (r"\int_0^1 1/\sqrt{x} dx", "2"),
        (r"\int_{-2}^2 |x^2-1| dx", "4"),
    ],
)
def test_no_runtime_code_generation_for_quadrature(task, result, monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("The quadrature path must not generate code for a formula")

    monkeypatch.setattr(sp, "lambdify", reject)
    old = mp.mp.dps
    assert univ.verify_univ_calc_answer(task, result, checker="check_geom_integral_app").passed
    assert not univ.verify_univ_calc_answer(task, "0", checker="check_geom_integral_app").passed
    assert mp.mp.dps == old


def test_interrupted_or_exhausted_budget_cannot_approve_a_partial_result():
    for expression in (_X, sp.Abs(_X), sp.exp(-(_X**2))):
        for budget in (0, -0.1, 1e-12):
            assert (
                univ._eval_definite_integral_bounded(
                    expression, _X, sp.S.Zero, sp.S.One, budget_s=budget
                )
                is None
            )


def test_wide_oscillations_cannot_trigger_enumeration(monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("Do not enumerate an unbounded number of trigonometric roots")

    monkeypatch.setattr(sp, "solveset", reject)
    t0 = time.monotonic()
    for kernel in (sp.Abs(sp.sin(10**8 * _X)), sp.Abs(sp.cos(_X))):
        value = univ._eval_definite_integral_bounded(kernel, _X, sp.S.Zero, sp.pi * 10**8)
        assert value is None or univ._sym_equal(value, sp.Integer(2 * 10**8))
    assert time.monotonic() - t0 < 1


def test_reject_unevaluable_integrands_before_numeric_work(monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("Unapproved symbolic function reached code generation")

    monkeypatch.setattr(sp, "lambdify", reject)
    for expr in (sp.Abs(sp.Function("f")(_X)), sp.Abs(sp.Function("unknown")(_X))):
        assert univ._eval_definite_integral_bounded(expr, _X, sp.S.Zero, sp.S.One) is None


@pytest.mark.parametrize(
    ("kernel", "expected"),
    [
        ("|sin(100000000*x)|", "4"),
        ("2*|cos(200000*x)|", "8"),
        ("|sin(10000000*x+1)|", "4"),
        ("|cos(x-1)|", "4"),
    ],
)
def test_full_periods_are_exact_without_a_grid_or_root_enumeration(kernel, expected, monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("Full periods must not be expanded into an array of roots")

    monkeypatch.setattr(sp, "solveset", reject)
    for lo, hi, value in [("0", "2*pi", expected), ("2*pi", "0", "-" + expected)]:
        task = rf"\int_{{{lo}}}^{{{hi}}} {kernel} dx"
        assert univ.verify_univ_calc_answer(task, value, checker="check_geom_integral_app").passed
        assert not univ.verify_univ_calc_answer(task, "0", checker="check_geom_integral_app").passed


@pytest.mark.parametrize(
    ("task", "expected"),
    [
        (r"\int_0^{+\infty} e^{-x} dx", "1"),
        (r"\int_0^{+\infty} e^{-x^2} dx", "sqrt(pi)/2"),
        (r"\int_{-\infty}^{+\infty} e^{-2*x^2} dx", "sqrt(pi/2)"),
        (r"\int_0^{+\infty} x*e^{-x} dx", "1"),
        (r"\int_0^{+\infty} 1/(1+x^2) dx", "pi/2"),
        (r"\int_0^{+\infty} 1/(1+x)^2 dx", "1"),
        (r"\int_{-1}^1 x*e^{-x^2} dx", "0"),
        (r"\int_0^{2*pi} sin(x)^2 dx", "pi"),
        (r"\int_0^{2*pi} cos(x)*sin(x) dx", "0"),
        (r"\int_{-1}^1 sin(x^3) dx", "0"),
        (r"\int_0^1 (x-0.5)^3 dx", "0"),
        (r"\int_0^{pi} x*cos(x) dx", "-2"),
        (r"\int_0^1 sqrt(1-x^2) dx", "pi/4"),
        (r"\int_0^1 ln(x)^2 dx", "2"),
        (r"\int_{1}^2 ln(x) dx", "2*ln(2)-1"),
        (r"\int_{0}^1 1/(1+x) dx", "ln(2)"),
        (r"\int_{1}^2 (x+1)/(x-3) dx", "1-4*ln(2)"),
        (r"\int_{0}^1 abs(2*x-1) dx", "1/2"),
        (r"\int_{0}^1 2*x*exp(x^2) dx", "e-1"),
        (r"\int_{0}^1 1/sqrt(x*(1-x)) dx", "pi"),
    ],
)
def test_reference_antiderivatives(task, expected):
    assert univ.verify_univ_calc_answer(task, expected).passed
    assert not univ.verify_univ_calc_answer(task, "(" + expected + ")+1/10").passed
