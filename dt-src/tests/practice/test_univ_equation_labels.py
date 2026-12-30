"""An equation's left side carries meaning even when the right sides match."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import (
    verify_linalg_answer,
    verify_univ_calc_answer,
)


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("x=1", "2x=2"),
        ("x=1", "1=x"),
        ("y=x+1", "x-y=-1"),
        ("y=-x", "x+y=0"),
        ("x^2+y^2=1", "2*x^2+2*y^2-2=0"),
        ("2x", "y=2*x"),
        ("2x", "dy/dx=2*x"),
        ("dy/dx=2*x", "2x"),
        ("y'=2x", "dy/dx=2*x"),
        ("2x", "f'(x)=x+x"),
        (r"\frac{dy}{dx}=2x", "2*x"),
        ("y=2", "2"),
        ("2", "x=2"),
        ("y=sin(x)^2+cos(x)^2", "y=1"),
    ],
)
def test_equations_and_simple_answer_labels(expected, answer):
    assert verify_univ_calc_answer(expected, answer).passed


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("x=1", "y=1"),
        ("x=1", "-x=1"),
        ("x=1", "2x=1"),
        ("y=x^2", "x=x^2"),
        ("y=0", "x+y=0"),
        ("x+y=0", "x-y=0"),
        ("x=1", "(x-1)*(x-2)=0"),
        ("x^2=1", "x=1"),
        ("y=1", "dy/dx=1"),
        ("dy/dx=1", "dx/dy=1"),
        ("f'(x)=1", "f(x)=1"),
        ("y'=1", "y''=1"),
        ("1", "x+1=1"),
        ("1", "1+1=1"),
        ("1", "1=1"),
        ("1", "-y=1"),
        ("1", "2*y=1"),
        ("1", "foo(x)=1"),
        ("1", "f(y+1)=1"),
        ("1", "x=y=1"),
        ("1", "1/0=1"),
        ("1", "=1"),
        ("1", "x^2=1"),
        ("1", r"\frac{dx}{dy}+2=1"),
        ("1", "1=2=1"),
    ],
)
def test_different_equations_cannot_fall_back_to_equal_right_sides(expected, answer):
    assert not verify_univ_calc_answer(expected, answer).passed


@pytest.mark.parametrize("verify", [verify_univ_calc_answer, verify_linalg_answer])
def test_contradictions_are_not_implicit_equations(verify):
    assert not verify("1=2", "2=4").passed
    assert not verify("1=0", "2=0").passed


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("dy/dx=1", "y/x=1"),
        ("f(x)=1", "f*x=1"),
        ("f(x)=x", "g(x)=x"),
        ("dy/dx=1", "y=1"),
        ("x=0", "0=0"),
        ("1", "sin(x)=1"),
        ("1", "x=1=1"),
    ],
)
def test_equation_labels_must_still_describe_the_asked_quantity(expected, answer):
    assert not verify_univ_calc_answer(expected, answer).passed
