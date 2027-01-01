"""Verify each named value once, preserving its real domain and subscript."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as u


def _grade(ref, answer, **context):
    return u.verify_univ_calc_answer(
        ref, answer, checker="check_grad_lagrange", problem_context=context
    ).passed


@pytest.mark.parametrize(
    ("ref", "answer"),
    [
        ("x=1,y=2", "y=2,x=1"),
        ("x_1=1,x_2=2", "x_{2}=2,x_{1}=1"),
        (r"\frac{dx}{dt}=2,\frac{dy}{dt}=3", "dy/dt=3 和 dx/dt=2"),
        ("u'=2*x,v'=3", "v'=3 且 u'=x+x"),
        ("u'=sin(t)^2+cos(t)^2,v'=0", "v'=0,u'=1"),
        ("x=1/t,y=2", "x=2/(2*t),y=2"),
    ],
)
def test_equivalent_named_values(ref, answer):
    assert _grade(ref, answer)


@pytest.mark.parametrize(
    ("ref", "answer"),
    [
        ("x=1,y=2", "x=9,x=1,y=2"),
        ("x=1,y=2", "x=1,y=-2,y=2"),
        ("x=1,y=2", "x=1,y=2,y=2"),
        ("x=1,y=2", "x=1,,y=2"),
        ("x=1,y=2", "x=1,y=2,"),
        ("x=1,y=2", "x=1,y=2+0/z"),
        ("x=1,y=2", "x=sin(t)/sin(t),y=2"),
        ("x=1,y=2", "x=t/t,y=2"),
        ("x=1,y=2", "x=1,y=2+ln(t)-ln(t)"),
        ("u'=1,v'=0", "u'=1,v'=0/x"),
        ("u'=1,v'=0", "u'=1,v'=0+0*9**9**9"),
        ("x_1=1,x_2=2", "x_2=1,x_1=2"),
        ("x_1=1,x_2=2", "x_1=3,x_{1}=1,x_2=2"),
    ],
)
def test_hidden_restrictions_and_overwritten_or_missing_values_are_rejected(ref, answer):
    assert not _grade(ref, answer)


@pytest.mark.parametrize(
    "answer", ["a=1,a=2,b=3", "a=1,b=3,", "a=1,,b=3", "a=1,b==3", "a=,b=3", "a=2=2,b=3"]
)
def test_no_last_write_wins_in_named_fields(answer):
    assert u.parse_multi_assign(answer) is None
