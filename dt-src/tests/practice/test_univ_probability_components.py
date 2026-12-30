"""Check named probabilities and their range before accepting rounded compound parts."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_prob_answer


def _grade(expected, actual, checker="check_prob_bounds"):
    return verify_prob_answer(expected, actual, checker=checker).passed


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ("P(A)=0.5", "P(A)=1/2"),
        ("P(A)=0.5", r"50\%"),
        ("P(A)=1/3", "P(A)=0.3333"),
        ("P(A|B)=0.25", r"P(A\mid B)=25%"),
        ("P(X=2)=1/4", "P(X=2)=0.25"),
        ("P(X<=1)=1/2", r"P(X\leq 1)=50\%"),
        ("P(X≥0)=1/2", "P(X>=0)=0.5"),
        (r"P(A\cap B)=0.2", "P(A∩B)=1/5"),
        ("P(A)=1 和 P(B)=0", "1;0"),
        ("P(A)=1 和 E(Y)=3", "P(A)=100%,E(Y)=3"),
        ("P(A|B)=1/4 和 P(B|A)=1/2", r"P(A\mid B)=25%；P(B|A)=50%"),
        ("0.5,1/4", "50%,0.25"),
        ("0,1", "0,100%"),
    ],
)
def test_event_labels_are_optional_but_must_match_if_present(expected, actual):
    assert _grade(expected, actual)


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ("P(A)=1", "P(A)=1.0001"),
        ("P(A)=1", "1.000000000000000000000000000001"),
        ("P(A)=1", r"100.001\%"),
        ("P(A)=0.5", "P(B)=0.5"),
        ("P(A)=0.5", "E(A)=0.5"),
        ("P(A|B)=0.5", "P(B|A)=0.5"),
        ("P(X=1)=0.5", "P(X=2)=0.5"),
        ("P(X<1)=1/2", "P(X<=1)=1/2"),
        ("P(A)=1 和 P(B)=0", "P(A)=1.0001 和 P(B)=0"),
        ("P(A)=1 和 E(Y)=3", "P(A)=1.00001,E(Y)=3"),
        ("P(A)=1 和 P(B)=0", "P(B)=1,P(A)=0"),
        ("P(A)=1 和 P(B)=0", "P(A)=1,P(A)=0"),
        ("P(A)=1 和 P(B)=0", "1.0001,0"),
        ("1,0", "1.00001,0"),
        ("1,0", "100.001%,0"),
        ("0,1", "0,1.00000000000000000000001"),
        ("P(A)=1/2", "1/2+0/x"),
        ("P(A)=1/2", "P(A)=1/2+ln(0)"),
        ("P(A)=1/2", "P(A)=1/2="),
        ("P(A)=1/2", "P(A)=1/2+0*9**9**9"),
        ("P(A)=1/2", "P(A)=1/2=0"),
        ("P(A)=1/2", "P(unknown(A))=1/2"),
    ],
)
def test_ranges_and_labels_cannot_be_lost(expected, actual):
    assert not _grade(expected, actual)


def test_unlabeled_moments_are_not_probabilities():
    assert _grade("2,3", "2.000001,3", "check_var_linear_scale")
    assert _grade("P(A)=1/2 和 E(Y)=4", "P(A)=50%,E(Y)=4")
