"""Probability intervals retain endpoint direction, domain, scale and inclusivity."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_prob_answer


def _ci(expected, answer, **options):
    return verify_prob_answer(expected, answer, checker="check_ci_pivot", **options)


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("[1,2]", "[2/2,2.0]"),
        ("[-1.5,3/2]", "［−1.5，1.5］"),
        (r"\left[0,\frac{\pi}{2}\right)", r"[0;pi/2)"),
        ("[0.01,0.12]", "[1%,12%]"),
        ("[1,2)", "[1.0001,1.9999)"),
        (r"(-\infty,1]", "(-∞,1]"),
        (r"[0,\infty)", "[0,+∞)"),
        (r"[1/\sqrt{2},\sqrt{3}]", r"[\sqrt{2}/2, sqrt(3)]"),
        ("[1e-10,2e-10]", "[1.00001e-10,2.0001e-10]"),
        ("[0,1]", "[0,sin(t)^2+cos(t)^2]"),
    ],
)
def test_confidence_interval_equivalences(expected, answer):
    assert _ci(expected, answer).passed


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("[1,2]", "(1,2)"),
        ("(1,2]", "[1,2)"),
        ("[0,1]", "[0,1)"),
        ("[0,1]", "[0,1e-100]"),
        ("[0,1]", "[1e-6,1]"),
        ("[1e-10,2e-10]", "[0,0]"),
        ("[1e-10,2e-10]", "[-1e-10,-2e-10]"),
        ("[1e-10,2e-10]", "[2e-10,1e-10]"),
        ("[0.5,0.50001]", "[0.50001,0.5]"),
        ("[0.5,0.50001]", "[0.50001,0.50001]"),
        ("[1e-20,2e-20]", "[1e-20,3e-20]"),
        ("[1,2]", "[x/x,2]"),
        ("[0,1]", "[0,1+0/x]"),
        ("[0,1]", "[0,1+ln(x)-ln(x)]"),
        ("[0,1]", "[0,1/(1/0)]"),
        ("[0,1]", "[0,,1]"),
        ("[0,1]", "[0,1,]"),
        (r"[0,\infty)", r"[0,\infty]"),
        (r"[-\infty,2]", r"[-\infty,2]"),
        ("[1,0]", "[1,0]"),
        ("[0,0)", "[0,0)"),
        ("[1e-100,3e-100]", "[-1e-100,3e-100]"),
    ],
)
def test_confidence_interval_cannot_pass_with_a_wrong_boundary(expected, answer):
    assert not _ci(expected, answer).passed


@pytest.mark.parametrize(
    ("profile", "student", "passed"),
    [
        ("university", "[1.0002,2]", False),
        ("university", "[1.00005,2]", True),
        ("senior", "[1.0002,2]", True),
        ("senior", "[1.003,2]", False),
        ("junior", "[1.003,2]", True),
    ],
)
def test_named_interval_checker_honors_the_selected_precision(profile, student, passed):
    assert _ci("[1,2]", student, strictness_profile=profile).passed is passed


def test_swapped_endpoints_keep_the_diagnostic_for_small_intervals():
    result = _ci("[1e-10,2e-10]", "[2e-10,1e-10]")
    assert not result.passed
    assert result.misconception_code == "up_ci_var_chi2_bounds_swap"
    ratio = _ci("[1e-10,2e-10]", "[2e-10,1e-10]", question="方差比的置信区间")
    assert not ratio.passed and ratio.misconception_code == "up_ci_var_ratio_f_swap"
