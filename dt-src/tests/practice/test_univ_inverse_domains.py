"""Inverse-function domains survive cancellations in real-valued answers."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as u


@pytest.mark.parametrize(
    ("canonical", "restricted"),
    [
        ("x", "sin(asin(x))"),
        ("x", "cos(acos(x))"),
        ("x", "sin(arcsin(x))"),
        ("x", "cos(arccos(x))"),
        ("1", "asin(x)-asin(x)+1"),
        ("0", "acos(2*x)-acos(2*x)"),
        ("x", "cosh(acosh(x))"),
        ("x", "tanh(atanh(x))"),
        ("1", "atanh(x)-atanh(x)+1"),
        ("1", "acosh(x)-acosh(x)+1"),
        ("1", "x^0"),
        ("1", "(x-1)^0"),
        ("1", "(cos(x))^0"),
        ("1", "sqrt(x)^0"),
    ],
)
def test_smaller_real_domain_does_not_define_an_identity(canonical, restricted):
    assert not u.verify_univ_calc_answer(canonical, restricted).passed


@pytest.mark.parametrize(
    ("canonical", "answer"),
    [
        ("sin(asin(x))", "x"),
        ("cos(acos(x))", "x"),
        ("sin(asin(x))", "cos(acos(x))"),
        ("acos(x)", "pi/2-asin(x)"),
        ("tanh(atanh(x))", "x"),
        ("cosh(acosh(x))", "x"),
        ("x", "tan(atan(x))"),
        ("x", "sinh(asinh(x))"),
        ("1", "(x^2+1)^0"),
        ("1", "exp(x)^0"),
        ("pi/2", "asin(1)"),
        ("0", "acos(1)"),
        ("pi", "acos(-1)"),
        ("1", "asin(1/2)-pi/6+1"),
        ("0", "acosh(1)"),
    ],
)
def test_unchanged_or_larger_domain_and_inclusive_endpoints(canonical, answer):
    assert u.verify_univ_calc_answer(canonical, answer).passed


@pytest.mark.parametrize(
    ("canonical", "answer", "question", "accepted"),
    [
        ("1", "x^0", "x>0", True),
        ("1", "x^0", "x<0", True),
        ("1", "x^0", "x≠0", True),
        ("1", "x^0", "x≥0", False),
        ("1", "(x-1)^0", "x>0", False),
    ],
)
def test_zero_power_is_defined_on_a_declared_nonzero_domain(canonical, answer, question, accepted):
    assert u.verify_univ_calc_answer(canonical, answer, question=question).passed is accepted
