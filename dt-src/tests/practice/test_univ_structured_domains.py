"""Numeric positions inside structured answers cannot conceal a division by zero."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as univ


@pytest.mark.parametrize("bad", ["x/x", "1+0/x", "1+ln(x)-ln(x)", "sqrt(x)^2-x+1", "sin(x)/sin(x)"])
def test_cancelled_singularities_are_not_finite_endpoints_or_root_values(bad):
    assert univ.parse_interval_set(f"[0,{bad}]") is None
    assert univ.parse_interval_set(f"t<={bad}") is None
    assert univ.parse_number_set(f"{{0,{bad}}}") is None


@pytest.mark.parametrize("one", ["1", "2/2", "(x^2+1)/(x^2+1)", "sin(x)^2+cos(x)^2"])
def test_defined_reductions_are_still_allowed(one):
    assert univ.parse_interval_set(f"[0,{one}]") == sp.Interval(0, 1)
    values = univ.parse_number_set(f"{{0,{one}}}")
    assert values is not None and univ._sets_equal_unordered(values, [sp.S.Zero, sp.S.One])


@pytest.mark.parametrize("bad", ["x/x", "1+0/x", "1+ln(x)-ln(x)", "sqrt(x)^2-x+1"])
def test_cancelled_singularities_do_not_make_a_vector_coefficient(bad):
    assert univ.parse_vector_tuple(rf"({bad})*\vec{{i}}+\vec{{j}}") is None


@pytest.mark.parametrize("bad", ["x/x", "1+0/x", "1+ln(x)-ln(x)", "sqrt(x)^2-x+1", "1+0/a"])
def test_numeric_integral_answer_needs_its_own_domain(bad):
    assert not univ.verify_univ_calc_answer(r"\int_0^1 dx", bad).passed
    assert not univ.verify_univ_calc_answer(r"\int_0^1 dx", "0").passed


def test_declared_parameter_domain_is_respected_in_integral_answers():
    assert univ.verify_univ_calc_answer(r"\int_0^1 dx", "a/a", question="a>0").passed
    assert univ.verify_univ_calc_answer(r"\int_0^1 dx", "sin(t)^2+cos(t)^2").passed
    assert univ.parse_vector_tuple(r"\vec{i}+\vec{j}") == sp.Matrix([1, 1, 0])
    assert univ.parse_interval_set(r"[0,\pi/2)") == sp.Interval.Ropen(0, sp.pi / 2)
