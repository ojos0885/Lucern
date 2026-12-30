"""A quantile fallback must preserve signs, degrees of freedom and the expression domain."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_prob_answer


@pytest.mark.parametrize(
    ("alpha", "expected", "answer", "valid"),
    [
        ("0.05", "1.645", "1.644853626951", True),
        ("0.05", "1.64", "1.644853626951", True),
        ("0.05", "1.645", "-1.644853626951", False),
        ("0.05", "1.645", "1.645+0/x", False),
        ("0.05", "1.645", "1.645+ln(x)-ln(x)", False),
        ("0.05", "1.645", "1.645+(x-1)/(x-1)-1", False),
        ("0.499999", "0.00000250662827463", "0", False),
        ("0.499999", "0.00000250662827463", "-0.00000250662827463", False),
        ("0.499999", "0.00000250662827463", "0.00002", False),
        ("0.499999", "0.00000250662827463", "2.5066e-6", True),
        ("0.500001", "-0.00000250662827463", "0", False),
        ("0.500001", "-0.00000250662827463", "0.00000250662827463", False),
        ("0.500001", "-0.00000250662827463", "-2.5066e-6", True),
        ("0.5", "0", "0", True),
        ("0.5", "0", "1e-30", False),
        ("0.5", "0", "-1e-30", False),
    ],
)
def test_near_central_normal_quantile(alpha, expected, answer, valid):
    result = verify_prob_answer(
        expected,
        answer,
        checker="check_normal_z_score",
        problem_context={"dist": "normal", "alpha": alpha},
    )
    assert result.passed is valid


@pytest.mark.parametrize(
    ("context", "answer", "valid"),
    [
        ({"dist": "t", "df": 2.5}, "2.91998558", False),
        ({"dist": "t", "df": 2.5}, "2.55821861", True),
        ({"dist": "t", "df": 2}, "2.91998558", True),
        ({"dist": "chi2", "df": 2.5}, "5.99146455", False),
        ({"dist": "chi2", "df": 2.5}, "6.92807611", True),
        ({"dist": "chi2", "df": 2}, "5.99146455", True),
        ({"dist": "f", "d1": 2.5, "d2": 4}, "6.94427191", False),
        ({"dist": "f", "d1": 2, "d2": 4}, "6.94427191", True),
    ],
)
def test_sampling_statistics_keep_fractional_degrees_of_freedom(context, answer, valid):
    # No explicit table value, so use the stated upper-tail area.
    result = verify_prob_answer(
        "查上侧分位数",
        answer,
        checker="check_sampling_dist",
        problem_context={**context, "alpha": 0.05},
    )
    assert result.passed is valid
