"""Rounding in school math is relative to a nonzero answer of the same sign."""

import pytest

from deeptutor.services.practice.stem_verifiers.math_school import verify_math_school_answer


@pytest.mark.parametrize(
    ("reference", "answer", "accepted"),
    [
        ("pi", "3.142", True),
        ("sqrt(2)", "1.414", True),
        ("1/3", "0.333", True),
        ("1/10000000", "0.0000001", True),
        ("0.00001", "0.000010003", True),
        ("0.00001", "0", False),
        ("0.00001", "-0.00001", False),
        ("0.00001", "0.0001", False),
        ("-0.0001", "-0.0002", False),
        ("0", "0.000001", False),
        ("0", "-0.000001", False),
        ("1e-10", "0", False),
        ("10000", "9999", False),
        ("10000", "10001", False),
    ],
)
def test_junior_profile_never_uses_an_absolute_error_floor(reference, answer, accepted):
    result = verify_math_school_answer(
        reference,
        answer,
        subject_id="j_math",
        checker="check_sign_flip",
        strictness_profile="junior",
    )
    assert result is not None and result.passed is accepted


@pytest.mark.parametrize(
    ("question", "reference", "answer", "accepted"),
    [
        ("求概率", "1", "1.00001", False),
        ("求概率", "0", "-0.00000001", False),
        ("求概率", "0", "0.00001", False),
        ("求概率", "1/100000", "0", False),
        ("求概率", "1/100000", "-0.00001", False),
        ("求概率", "1/100000", "0.00005", False),
        ("求概率", "1/100000", "0.000010003", True),
        ("求概率", "0.158655254", "0.1587", True),
        ("求相关系数", "1", "1.00001", False),
        ("求相关系数", "-1", "-1.00001", False),
        ("求相关系数", "-0.00001", "0.00001", False),
        ("求样本方差", "1.1", "1.10005", True),
        ("按卡方统计量判断", "3.84146", "3.841", True),
    ],
)
def test_school_statistics_rounding_respects_scale_and_range(question, reference, answer, accepted):
    result = verify_math_school_answer(
        reference,
        answer,
        question=question,
        subject_id="h_math",
        checker="check_prob_dist_stats_reg",
    )
    assert result is not None and result.passed is accepted


@pytest.mark.parametrize(
    "reference,answer,accepted",
    [
        ("1/3", "0.333", True),
        ("0.333", "1/3", True),
        ("sqrt(2)", "1.4142", True),
        ("10000", "10000.0", True),
        ("10000", "9999.9", False),
        ("10000", "999999/100", False),
        ("1", "1.00000000000000001", False),
        ("10000*pi", "9999*pi", False),
        ("10000*pi", "9999.0*pi", False),
        ("10000*sqrt(2)", "9999*sqrt(2)", False),
        ("1/1000", "1/1001", False),
        ("1/1000", "1/1001.0", False),
        ("1/1000", "1e-3+1e-9", False),
        ("1/1000", "1/1000+1/10000000", False),
    ],
)
@pytest.mark.parametrize(
    "checker,subject,profile",
    [
        ("check_sign_flip", "j_math", "junior"),
        ("check_prob_dist_stats_reg", "h_math", "senior"),
    ],
)
def test_school_rounding_requires_a_displayed_decimal(
    reference, answer, accepted, checker, subject, profile
):
    if subject == "h_math" and (reference, answer) in {("1/3", "0.333"), ("0.333", "1/3")}:
        # Senior statistics retains the tighter absolute tolerance.
        accepted = False
    grade = verify_math_school_answer(
        reference, answer, subject_id=subject, checker=checker, strictness_profile=profile
    )
    assert grade is not None and grade.passed is accepted


@pytest.mark.parametrize(
    "token,accepted",
    [
        ("0.333", True),
        ("0.33299999999999999999", False),
        ("0.33300000000000000001", True),
    ],
)
@pytest.mark.parametrize("sign", ["", "-"])
def test_rounding_measures_error_against_the_exact_fraction_in_either_order(token, accepted, sign):
    exact = sign + "1/3"
    rounded = sign + token
    for expected, answer in ((exact, rounded), (rounded, exact)):
        result = verify_math_school_answer(
            expected,
            answer,
            subject_id="j_math",
            checker="check_sign_flip",
            strictness_profile="junior",
        )
        assert result.passed is accepted
