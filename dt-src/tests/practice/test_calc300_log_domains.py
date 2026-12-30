"""Antiderivative sign and denominator checks must not call a general solver."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("reference", "answer", "accepted"),
    [
        ("ln|x|+C", "ln(x)+C", False),
        ("ln|x|+C", "ln(-x)+C", False),
        ("ln|x-10^6|+C", "ln(10^6-x)+C", False),
        ("ln|x^2-2|+C", "ln(x^2-2)+C", False),
        ("ln|sin(x)|+C", "ln(sin(x))+C", False),
        ("ln|cos(x)+1/2|+C", "ln(cos(x)+1/2)+C", False),
        ("ln(x^2)+C", "2*ln(x)+C", False),
        ("ln|(x-1)/(x+1)|+C", "ln(x-1)-ln(x+1)+C", False),
        ("ln|x|+C", "ln(x^2)/2+C", True),
        ("ln|x-1|+C", "ln|1-x|+C", True),
        ("ln|(x-1)/(x+1)|+C", "ln|x-1|-ln|x+1|+C", True),
        ("ln|x^2-1|+C", "ln|x-1|+ln|x+1|+C", True),
        ("ln|sin(x)|+C", "ln|sin(x)|+ C", True),
        ("ln(1+|x|)+C", "ln(1+abs(x))+C", True),
        ("ln(x^2+1)+C", "ln(1+x^2)+C", True),
        ("ln|x|+C", "ln(x)+C+0/x", False),
        ("ln|x|+C", "ln|x|+C+0/(x-2)", False),
    ],
)
def test_domain_checks_are_symbolic_and_do_not_solve_all_roots(
    reference, answer, accepted, monkeypatch
):
    def forbidden(*args, **kwargs):
        pytest.fail("A general root search is not a bounded domain check")

    monkeypatch.setattr(sp, "solve", forbidden)
    result = verify_univ_calc_answer(reference, answer, checker="check_antideriv_const")
    assert result.passed is accepted
    if not accepted and "0/(x-2)" not in answer:
        assert result.misconception_code == "uc_antideriv_abs_ln_miss"


@pytest.mark.parametrize("invalid", ["ln(-1-x^2)+C", "ln(-x^2)+C", "sqrt(-1-x^2)+C", "ln(-|x|)+C"])
def test_an_empty_real_domain_is_not_a_literal_match(invalid):
    assert not verify_univ_calc_answer(invalid, invalid, checker="check_antideriv_const").passed
