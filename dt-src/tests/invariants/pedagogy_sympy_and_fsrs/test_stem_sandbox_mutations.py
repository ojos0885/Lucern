"""Replay identical malformed subexpressions across three independent AST readers."""

from __future__ import annotations

import os
import random
import time

import pytest
import sympy as sp

from deeptutor.learning.atlas.kit_v2 import geom_sympy_verifier as geom
from deeptutor.reading import sheet_sympy_check as sheet
from deeptutor.services.formula_anatomy import sympy_sandbox as formula

_INVALID = (
    "9**9**9",
    "2**(x**2)",
    "2**900",
    "1e301",
    "1e-301",
    "1e1_0",
    "0x10",
    "0b1010",
    "1_00",
    "true(1)",
    "True",
    "None",
    "x.__class__",
    "__import__('sys')",
    "unknown(x)",
    "sqrt(x=2)",
    "log(1,1)",
    "1/0",
    "sqrt(-1)",
    "log(-1)",
    "0**0",
    "0**-1",
    "x[:]",
    "[x]",
    "(x,y)",
    "x#注释",
    "3中文+1",
    "2\\\n+1",
    r"\frac{1}{",
    "(x]",
    "2..0",
    "(" * 32 + "1" + ")" * 32,
    "9" * 5000,
    "x+" * 2000 + "x",
)


@pytest.mark.parametrize(
    "index", range(max(len(_INVALID), int(os.getenv("LUCERN_STEM_INVALID_SEEDS", "0"))))
)
def test_sandbox_input_is_checked_before_zero_multiplication_and_recovers(index):
    rng = random.Random(750037 * index + 1847)
    a, b, d = rng.randint(1, 20), rng.randint(1, 20), rng.randint(2, 15)
    good = f"({a}*x+{b})**2/{d}"
    poison = _INVALID[index % len(_INVALID)]
    bad = rng.choice((f"{good}+0*({poison})", f"0*({poison})+{good}", f"({good})-({poison})*0"))
    started = time.monotonic()
    for validate in (formula.validate_formula_ast, sheet.validate_math_ast):
        ok, reason = validate(bad)
        assert not ok and reason, (validate.__name__, index, poison)
        assert validate(good)[0]
    with pytest.raises(ValueError):
        geom._sympify_expr(bad)
    value = geom._sympify_expr(good)
    assert value.subs(sp.Symbol("x", real=True), 2) == sp.Rational((2 * a + b) ** 2, d)
    assert time.monotonic() - started < 1.5
