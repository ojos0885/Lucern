"""Unit-sum weights still need one coefficient per observation."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as u


def _grade(answer, reference="0.5,0.5"):
    return u.verify_prob_answer(
        reference,
        answer,
        checker="check_estimator_criteria",
        problem_context={"require_sum_one": True},
    )


@pytest.mark.parametrize(
    "answer",
    [
        "1/3,2/3",
        "0.4 和 0.6",
        "a=1/4, b=3/4",
        "1,0",
        "-1,2",
        "[1/2,1/2]",
        "（0.75，0.25）",
        "(0.3,0.7)",
        r"\{1/4,3/4\}",
        r"30\%,70\%",
        "20%；80%",
        "(1/4+1/4),1/2",
        "x,1-x",
    ],
)
def test_same_number_of_weights_and_exact_sum(answer):
    assert _grade(answer).passed


@pytest.mark.parametrize(
    "answer",
    [
        "1",
        "1/3,1/3,1/3",
        "0.5,0.5,0",
        "(0.3,0.7,0.0)",
        "[1/3,1/3,1/3]",
        "c=1",
        "0.5,0.5,",
        ",0.5,0.5",
        "0.5,,0.5",
        "0.5，；0.5",
        "1,",
        "0.5,0.50001",
        "0.333,0.666",
        "1.5,0.5",
        "0.5,-0.5",
        "40%,59.99%",
        "0.5,0.5+0/x",
        "1/3,2/3+ln(0)",
        "1,0^0",
        "1,0*9**9**9",
        "0.1,0.2,0.3,0.4",
        "1,1",
        "1,0,0",
        "1,0,0,0",
        "a=1/3,a=2/3",
        "1/2 或 1/2",
        "[0.5,0.5)",
        "1/x,1-1/x",
        "ln(x),1-ln(x)",
    ],
)
def test_sum_without_the_required_dimension_or_well_formed_terms_is_insufficient(answer):
    result = _grade(answer)
    assert not result.passed


@pytest.mark.parametrize("reference", ["[0.5,0.5]", "(1/2,1/2)", "[0.4,0.6]"])
def test_declared_weight_vector_is_not_a_confidence_interval(reference):
    assert _grade("0.7,0.3", reference).passed
    assert not _grade("1", reference).passed


def test_dimension_follows_reference_and_no_implicit_context():
    ref = "1/3,1/3,1/3"
    assert _grade("1,0,0", ref).passed
    assert not _grade("0.5,0.5", ref).passed
    assert not u.verify_prob_answer(ref, "1,0,0", checker="check_estimator_criteria").passed
    assert not _grade("0.5,0.3", "0.5,0.3").passed
