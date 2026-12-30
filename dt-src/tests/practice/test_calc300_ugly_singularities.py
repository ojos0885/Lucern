"""The filter checks the displayed formula as well as the exact operands."""

import pytest
import sympy as sp

from deeptutor.services.practice.calc_drill import DEFAULT_UGLY_FILTER as clean

x = sp.Symbol("x", real=True)


@pytest.mark.parametrize(
    "expr",
    [
        sp.Pow(0, -1, evaluate=False),
        sp.Pow(0, 0, evaluate=False),
        sp.sqrt(-2, evaluate=False),
        sp.log(0, evaluate=False),
        sp.log(-1, evaluate=False),
        sp.log(2, 1, evaluate=False),
        sp.asin(2, evaluate=False),
        sp.acos(-2, evaluate=False),
        sp.tan(sp.pi / 2, evaluate=False),
        sp.cot(0, evaluate=False),
        sp.Mul(0, sp.Pow(0, -1, evaluate=False), evaluate=False),
        sp.Pow(sp.log(0, evaluate=False), -1, evaluate=False),
        sp.Matrix([[sp.log(-1, evaluate=False)]]),
        (1, [sp.sqrt(-1, evaluate=False)]),
        sp.oo,
        sp.zoo,
        sp.nan,
        sp.I,
        True,
        sp.true,
        sp.Tuple(1, 2),
    ],
)
def test_reject_undefined_intermediate_even_when_unevaluated(expr):
    assert not clean.is_clean_expr(expr)


@pytest.mark.parametrize(
    "expr",
    [
        sp.log(x),
        sp.log(sp.Abs(x)),
        sp.log(sp.Rational(1, 2)),
        sp.sqrt(x - 2),
        sp.sqrt(2),
        sp.real_root(-8, 3),
        sp.sin(x) / x,
        sp.tan(x / 2),
        sp.asin(x),
        sp.cot(sp.pi / 4),
        sp.Pow(x, -1),
        sp.Pow(x, 0),
        sp.Pow(0, 2, evaluate=False),
        sp.Matrix([[1, 0], [0, -1]]),
        sp.Add(x, 1, evaluate=False),
        -999,
        sp.Rational(1, 999),
        sp.pi,
        0,
        [1, 2, 3],
    ],
)
def test_symbolic_domains_and_valid_constants_are_retained(expr):
    assert clean.is_clean_expr(expr)


@pytest.mark.parametrize(
    "raw",
    [
        r"\frac{1}{}",
        r"\frac{}{x}",
        r"\frac{x}{  }",
        r"\frac{1}{0}",
        r"\frac{1}{-0.0}",
        r"\dfrac{x^2 + 2}{0}",
        r"\frac{\sqrt{2}}{0}",
        r"\frac{x}{2",
        r"x}}{y",
        r"\ln(0)",
        r"\log{-2}",
        r"\ln\left(-1\right)",
        r"\sqrt{-4}",
        "zoo",
        r"2 + \mathrm{NaN}",
        r"\frac{1}{\text{zoo}}",
    ],
)
def test_literal_latex_defects_cannot_pass_just_because_they_are_short(raw):
    assert not clean.is_clean_latex(raw)
    assert not clean.is_clean_problem(expressions=(sp.S.One,), prompt_latex=raw, expected_latex="1")


@pytest.mark.parametrize(
    "raw",
    [
        r"\lim_{x\to0}\frac{\sin(x)}{x}",
        r"\frac{0}{x}",
        r"\int_{0}^{+\infty} e^{-x}\,dx",
        r"\int_2^3 \frac{1}{\sqrt{x-2}}\,dx",
        r"\sqrt[3]{-8}",
        r"\sqrt{-x}",
        r"\sqrt{x^2-4}",
        r"\log(0.5)",
        r"\ln\left|x\right|",
        r"\ln(x-1)",
        r"\log_2 8",
        r"\frac{x}{0.2}",
        r"\frac{1}{0+x}",
        r"\frac{1}{0!}",
        r"\left\{x\in\mathbb{R}:x>0\right\}",
        r"\frac{1}{\sqrt{2}}",
    ],
)
def test_legitimate_limits_bounds_and_symbolic_expressions(raw):
    assert clean.is_clean_latex(raw)


@pytest.mark.parametrize(
    "expr",
    [
        sp.log(x, 1, evaluate=False),
        sp.log(x, 0, evaluate=False),
        sp.log(x, -3, evaluate=False),
        sp.log(-2, x, evaluate=False),
    ],
)
def test_an_invalid_literal_log_argument_or_base_is_not_fixed_by_a_variable(expr):
    assert not clean.is_clean_expr(expr)


@pytest.mark.parametrize("infinity", [r"+\infty", r"-\infty", "∞", "-∞"])
def test_infinity_is_a_valid_boundary_but_not_a_finite_calc300_answer(infinity):
    prompt = rf"\lim_{{x\to {infinity}}} 1"
    assert clean.is_clean_problem(expressions=(1,), prompt_latex=prompt, expected_latex="1")
    assert not clean.is_clean_problem(
        expressions=(1,), prompt_latex=prompt, expected_latex=infinity
    )
