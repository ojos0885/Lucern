"""Detect undefined terms even when substitution or symmetry would erase them."""

import pytest
import sympy as sp

from tests.practice.test_calc300_fuzz import _verify_derivative, _verify_integral


@pytest.mark.parametrize(
    ("good", "bad"),
    [
        (r"\frac{(x+1)^2}{x+1}", r"\frac{x^2-1}{x-1}"),
        ("x+0/(x+1)", "x+0/(x-1)"),
        (r"x+0\ln(x+1)", r"x+0\ln(x-1)"),
        (r"x+0\sqrt{x+1}", r"x+0\sqrt{x-2}"),
    ],
)
def test_derivative_requires_a_defined_function_at_the_point(good, bad):
    def verify(body):
        _verify_derivative(rf"f(x) = {body},\; f'(1)", "deriv_log_power", sp.S.One)

    verify(good)
    with pytest.raises((AssertionError, ValueError)):
        verify(bad)


@pytest.mark.parametrize(
    ("good", "bad"),
    [
        (r"\frac{x}{1+x^2}", r"\frac{1}{x}"),
        (r"\frac{x}{x^2+4}", r"\frac{x}{x^2-1}"),
        ("x+0/(x-3)", "x+0/(x-1)"),
        ("x+0/(x-3)", "x+0/(x-2)"),
        (r"x+0\ln(x+3)", r"x+0\ln(x+1)"),
        (r"x+0\sqrt{4-x^2}", r"x+0\sqrt{3-x^2}"),
    ],
)
def test_cancelling_the_odd_part_cannot_conceal_a_pole_or_domain_hole(good, bad):
    def verify(body):
        _verify_integral(rf"\int_{{-2}}^{{2}} {body} \, dx", "def_symmetry_periodic", sp.S.Zero)

    verify(good)
    with pytest.raises((AssertionError, ValueError)):
        verify(bad)


def test_declared_improper_lower_endpoint_still_requires_finite_integral():
    _verify_integral(
        r"\int_{1}^{5} \frac{1}{\sqrt{x-1}} \, dx", "improper_converge_eval", sp.Integer(4)
    )
    with pytest.raises((AssertionError, ValueError)):
        _verify_integral(
            r"\int_{1}^{5} \frac{1}{x-1} \, dx", "improper_converge_eval", sp.Integer(4)
        )
