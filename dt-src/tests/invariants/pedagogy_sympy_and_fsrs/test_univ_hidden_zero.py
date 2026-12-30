"""Exact constant identities must be checked before cancellation, even without symbols."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as u

_LOG_ZERO = "(ln(2)+ln(3)-ln(6))"


@pytest.mark.parametrize(
    "formula",
    [
        f"1/{_LOG_ZERO}",
        f"0/{_LOG_ZERO}",
        f"1/(1/{_LOG_ZERO})",
        f"{_LOG_ZERO}^(-1)",
        f"{_LOG_ZERO}^0",
        f"{_LOG_ZERO}^(-1/2)",
        f"ln({_LOG_ZERO})",
        f"log(3,1+{_LOG_ZERO})",
        f"log(3,{_LOG_ZERO})",
        f"atanh(1+{_LOG_ZERO})",
        f"tan(pi/2+{_LOG_ZERO})",
        "1/(ln(2^4)-4*ln(2))",
        "1/(ln(3/5)+ln(5)-ln(3))",
        "1/(asin(1/3)+acos(1/3)-pi/2)",
        "1/(sin(1)^2+cos(1)^2-1)",
        "1/(exp(2)-exp(1)*exp(1))",
        "1/(sqrt(3+2*sqrt(2))-1-sqrt(2))",
        "1/(atan(1/2)+atan(1/3)-pi/4)",
    ],
)
def test_zero_divisor_or_undefined_argument_cannot_be_hidden(formula):
    for bad in (formula, f"0*({formula})", f"1+({formula})-({formula})"):
        assert u._parse_calc_sympy(bad) is None, bad
    answer = f"2+0*({formula})"
    result = u.verify_univ_calc_answer("2", answer)
    assert result is None or not result.passed


@pytest.mark.parametrize(
    ("formula", "answer"),
    [
        (f"{_LOG_ZERO}", "0"),
        (f"{_LOG_ZERO}^2", "0"),
        (f"sqrt({_LOG_ZERO})", "0"),
        (f"asin(1+{_LOG_ZERO})", "pi/2"),
        (f"1/({_LOG_ZERO}+1e-60)", "1e60"),
        (f"1/({_LOG_ZERO}-1e-60)", "-1e60"),
        (f"ln(exp(1)+{_LOG_ZERO})", "1"),
        ("1/(ln(2)+ln(3)-ln(5))", "1/ln(6/5)"),
        ("1.2e^3", "6*exp(3)/5"),
    ],
)
def test_zero_identities_and_nonzero_neighbours_are_still_valid(formula, answer):
    if "1e-60" in formula:
        # Assert that the cancellation precedes any expensive simplification.
        assert u._parse_calc_sympy(formula) == u._parse_calc_sympy(answer)
    assert u.verify_univ_calc_answer(answer, formula).passed
