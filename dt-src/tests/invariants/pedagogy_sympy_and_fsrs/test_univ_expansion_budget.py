"""Nested symbolic powers must not bypass the term budget before simplification."""

from __future__ import annotations

import time

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u


@pytest.mark.parametrize(
    "formula",
    [
        "((x+y)^4+(z+t)^4)^6",
        "((x+y)^6+1)^20",
        "((x+y)^8+(z+t)^8)^4",
        "((x+y)^9*(a+b)^9)^3",
        "(x+y)^16*(a+b)^16",
        "1/((x+y)^30*(x+z)^30)",
        "((x+y)^5+(u+v)^5+1)^4",
        "(x+y)^7*(a+b)^7*(s+t)^7",
        "((x+1)^63+1)^63",
        "sin(((x+a)^12+(x+b)^12)^5)",
        "sqrt(((x+a)^12+(x+b)^12)^5)",
        "(1/((x+1)^8+(y+1)^8))^7",
    ],
)
def test_composite_growth_is_rejected_before_expansion(formula, monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("The size estimate must not expand the expression")

    monkeypatch.setattr(sp, "expand", reject)
    started = time.monotonic()
    assert u._parse_calc_sympy(formula) is None
    assert time.monotonic() - started < 1


@pytest.mark.parametrize(
    "formula",
    [
        "(x+y)^63",
        "(x+y)^7*(a+b)^7",
        "(x+y)^2*(a+b)^3",
        "((x+y)^2+(a+b)^2)^2",
        "((x+1)^3 + 1)^2",
        "(x+1)^(-2)",
        "sin(x+y)^30",
        "exp((x+y)^2)",
        "sqrt(1+(x+y)^2)",
        "(x^2+y^2)^3",
        "(x+1)^3/(x-1)^3",
        "1/(1+(x+2)^2)",
        "(x^2+y^2)^(-1/2)",
        "(x+1)^m",
    ],
)
def test_small_or_unexpanded_forms_remain_available(formula):
    assert u._parse_calc_sympy(formula) is not None
