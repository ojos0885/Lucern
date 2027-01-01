"""Read the source value of geometric parameters before evaluating a constraint."""

import pytest
import sympy as sp

from deeptutor.learning.atlas.kit_v2 import geom_sympy_verifier as geom


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0.1+0.2", sp.Rational(3, 10)),
        ("1.00000000000000001-1", sp.Rational(1, 10**17)),
        ("1-0.999999999999999999", sp.Rational(1, 10**18)),
        ("1/3 - 0.333333333333333333", sp.Rational(1, 3 * 10**18)),
        ("1.00000000000000001E-3", sp.Rational(10**17 + 1, 10**20)),
        ("(1.00000000000000001-1)^-1", sp.Integer(10**17)),
        (".5^2+0.10000000000000001", sp.Rational(35 * 10**15 + 1, 10**17)),
        (
            "$x^2+0.1234567890123456789$",
            sp.Symbol("x", real=True) ** 2 + sp.Rational(1234567890123456789, 10**19),
        ),
        ("1e-100", sp.Rational(1, 10**100)),
        ("12.", sp.Integer(12)),
    ],
)
def test_exact_geometry_decimal_sources(raw, expected):
    assert geom._sympify_expr(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "sqrt(1-1.00000000000000001)",
        "0*sqrt(0.999999999999999999-1)",
        "0*(1.00000000000000001-1-1e-17)^-1",
        "1/(0.1+0.2-0.3)",
        "0xFF",
        "0o77",
        "0b101",
        "1_000",
        "1e1_0",
        "1e-101",
        "1000000000000.000001",
        "2**32.00000000000000001",
        "pow(2,32.00000000000000001)",
        "exp(100.00000000000000001)",
        "2**(32+1e-30)",
        "exp(100+1e-30)",
        "0." + "0" * 160 + "1",
    ],
)
def test_invalid_or_out_of_range_literals_never_round_into_range(raw):
    with pytest.raises(ValueError):
        geom._sympify_expr(raw)
    assert geom._sympify_expr("x_1+2", {"x_1": 1}) == 3


@pytest.mark.parametrize("base", ["0", "1", "-2", "x-x", "1+0*x", "1.00000000000000001-1e-17"])
@pytest.mark.parametrize("function", ["log", "ln"])
def test_zero_numerator_cannot_hide_an_invalid_logarithm_base(function, base):
    assert geom._sympify_expr(f"{function}(1,1.00000000000000001)") == 0
    with pytest.raises(ValueError):
        geom._sympify_expr(f"{function}(1,{base})")
