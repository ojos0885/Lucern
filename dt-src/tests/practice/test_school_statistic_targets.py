"""A probability, mean and variance with the same number describe different things."""

import pytest

from deeptutor.services.practice.stem_verifiers import math_school as m


def _grade(expected, answer, question=""):
    result = m.verify_math_school_answer(
        expected,
        answer,
        subject_id="h_math",
        checker="check_prob_dist_stats_reg",
        question=question,
    )
    return bool(result and result.passed)


@pytest.mark.parametrize(
    "expected,valid,wrong",
    [
        ("P(A)=1/2", "0.5", "P(B)=1/2"),
        ("P(A)=1/2", "Pr(A)=50%", "P(A|B)=1/2"),
        ("P(A|B)=1/2", r"P(A\mid B)=\frac{1}{2}", "P(B|A)=0.5"),
        ("P(A∩B)=1/3", r"Pr(A\cap B)=1/3", r"P(A\cup B)=1/3"),
        ("P(X<=2)=1/4", r"P(X\leq 2)=25\%", "P(X<2)=1/4"),
        ("P(X>0)=1/4", "P(X>0)=0.25", "P(X>=0)=0.25"),
        ("P(A)=1/2", "P(A)=0.5", "E(A)=0.5"),
        ("P(A)=1/2", "1/2", "D(A)=0.5"),
        ("E(X)=-2", "-2", "E(Y)=-2"),
        ("E(X)=2", "E(X)=2", "D(X)=2"),
        ("D(X)=2", "Var(X)=2", "D(Y)=2"),
        ("Var(X)=4", "D(X)=4", "E(X)=4"),
        ("E(X)=1/2", "E(X)=1/2", "P(X)=1/2"),
        ("r=-0.2", "r=-1/5", "P(A)=-0.2"),
        ("chi2=3.84146", "chi2=3.84146", "r=3.84146"),
    ],
)
def test_keep_the_named_target(expected, valid, wrong):
    assert _grade(expected, valid)
    assert not _grade(expected, wrong)


@pytest.mark.parametrize(
    "invalid",
    [
        "P(A)=1.01",
        "P(A)=-1e-40",
        "P(A)=101%",
        "P(A)=1.00000000000000001",
        "D(X)=-1",
        "Var(X)=-0.001",
        "r=-1.00001",
        "r=1.00000000000000001",
        "chi2=-0.01",
        "P(A)=1/0",
        "P(A)=1+0*sqrt(-1)",
    ],
)
def test_out_of_range_statistic_is_invalid_even_on_a_text_match(invalid):
    assert not _grade(invalid, invalid)


@pytest.mark.parametrize(
    "expected,valid,bad",
    [
        ("P(A)=1/2", "50%", "51%"),
        ("P(A)=0", "0%", "-0.0000001%"),
        ("P(A)=1", "100%", "100.000001%"),
        ("P(A)=1/2", "P(A)=50％", "P(A)=0.5+0/(x-2)"),
        ("E(X)=x", "E(X)=x+0", "E(X)=x+0*log(x)"),
        ("D(X)=x^2", "Var(X)=x*x", "Var(X)=x^2+0/x"),
    ],
)
def test_numeric_domain_is_retained_after_stripping_labels(expected, valid, bad):
    assert _grade(expected, valid)
    assert not _grade(expected, bad)


@pytest.mark.parametrize(
    "expected,valid,wrong",
    [
        ("P(X<=2)=1/4", "P(2>=X)=1/4", "P(2>X)=1/4"),
        ("E(2*X+1)=4", "E(1+2*X)=4", "E(2*X-1)=4"),
        ("D(X)=0.5", "Var(X)=1/2", "Var(Y)=1/2"),
        ("P(A)=0.158655254", "P(A)=0.1587", "P(B)=0.1587"),
        ("P(X=1)=1/2", "Pr(X=1)=50%", "P(X=0)=1/2"),
        ("P(A)=1/2", "P(A)=1/2", "foo=0.5"),
    ],
)
def test_target_aliases_preserve_events_and_arguments(expected, valid, wrong):
    assert _grade(expected, valid)
    assert not _grade(expected, wrong)
