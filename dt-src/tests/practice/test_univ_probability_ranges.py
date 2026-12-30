"""Order, separators and values in probability conditions are mathematically significant."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_prob_answer


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ("0<=x<=1", r"1\geq x\geq 0"),
        ("0<x<=1", r"0<x\leq 1"),
        (r"0\leq x<1", r"1>x\ge 0"),
        ("0<=x<1", "1>x≥0"),
        ("0<=x<1", r"0\leqslant x<1"),
        (r"\theta\geq 2", "2<=theta"),
        ("0.25<x<=0.5", r"50\% \geq x>25\%"),
        ("0.5", r"50\%"),
        ("0.25", "25％"),
        ("1/200", "0.5%"),
        ("P(X)=0.5 和 E(Y)=2", r"P(X)=50\% 和 E(Y)=2"),
        ("0<=x<=1 且 0<=y<=x", r"1\geq x\geq 0 且 x\geq y\geq 0"),
        ("1/2, 2", "50%, 4/2"),
    ],
)
def test_equivalent_probability_ranges_and_percentages(expected, actual):
    assert verify_prob_answer(expected, actual).passed


@pytest.mark.parametrize(
    ("expected", "wrong"),
    [
        ("0<x<=1", "0<=x<=1"),
        ("0<=x<=1", "1>x>=0"),
        ("0<=x<=1", "1>=y>=0"),
        ("0<=x<=1", "0>=x>=1"),
        ("x<=1", "x<=t/t"),
        ("x<=1", "x<=1+ln(t)-ln(t)"),
        ("0<=x<=1", "0<=x<=sin(t)/sin(t)"),
        ("x<=1", r"x\leq 1/0"),
        ("0.5", "50"),
        ("1/2", r"50\%\%"),
        ("1/2", "50%%"),
        ("0.5,1", "1/2,1,"),
        ("0.5,1", "0.5,,1"),
        ("0.5,1", ",0.5,1"),
        ("0.5,1", "1,0.5"),
        ("1/0,2", "1/0,2"),
        ("0^0,0", "0^0,0"),
        ("1,2", "x/x,2"),
        ("1,2", "1,2+ln(t)-ln(t)"),
    ],
)
def test_wrong_probability_range_or_component_never_passes(expected, wrong):
    assert not verify_prob_answer(expected, wrong).passed
