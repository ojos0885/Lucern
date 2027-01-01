"""Only bounded radicands may reach the extra checks for simplest radical form."""

from time import monotonic

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import math_school as school


def _grade(expected, given):
    return school.verify_math_school_answer(
        expected, given, subject_id="j_math", checker="check_radical_simplest"
    )


@pytest.mark.parametrize(
    ("expected", "answer", "ok"),
    [
        ("sqrt(8)", "2*sqrt(2)", True),
        ("sqrt(8)", "sqrt(8)", False),
        ("sqrt(12)", r"2\sqrt{3}", True),
        ("sqrt(12)", "12^(1/2)", False),
        ("sqrt(12)", "12^0.5", False),
        ("sqrt(12)", "2*sqrt(2)", False),
        ("sqrt(2)/2", "1/sqrt(2)", False),
        ("sqrt(2)/2", "1/(2^(1/2))", False),
        ("sqrt(2)/2", "1/2^0.5", False),
        ("sqrt(2)/2", "2^(-1/2)", False),
        ("sqrt(2)/2", "sqrt(1/2)", False),
        ("1/sqrt(2)", "sqrt(2)/2", True),
        ("sqrt(1/2)", r"\frac{\sqrt{2}}{2}", True),
        ("1", "sqrt(1)", False),
        ("0", "sqrt(0)", False),
        ("2*sqrt(3)", "sqrt(3)+sqrt(3)", False),
        ("-sqrt(2)/2", "sqrt(2)/(-2)", True),
    ],
)
def test_simplest_form_is_separate_from_pure_equivalence(expected, answer, ok):
    res = _grade(expected, answer)
    assert res is not None and res.passed is ok


@pytest.mark.parametrize("radicand", ["1" + "0" * 20, "1" + "0" * 36, "10^18", "10000000*10000000"])
def test_oversized_radicands_do_not_reach_unbounded_simplest_form_checks(radicand, monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail("large radicand reached a general decomposition")

    monkeypatch.setattr(sp, "factorint", refuse)
    monkeypatch.setattr(sp, "factor_list", refuse)
    start = monotonic()
    res = _grade("sqrt(" + radicand + ")", "sqrt(" + radicand + ")")
    assert res is None or not res.passed
    assert monotonic() - start < 1.0


def test_general_rewrites_still_accept_rationalization_in_both_directions():
    for a, b in [("sqrt(2)/2", "1/sqrt(2)"), ("1/sqrt(2)", "sqrt(2)/2")]:
        res = school.verify_math_school_answer(a, b, subject_id="j_math", checker="check_sign_flip")
        assert res is not None and res.passed


@pytest.mark.parametrize(
    ("expected", "answer", "ok"),
    [
        ("sqrt(2)/2", "2^-0.5", False),
        ("sqrt(2)/2", "sqrt(2)^(-1)", False),
        ("sqrt(2)/2", "2^(-0.50)", False),
        ("sqrt(2)/2", "2^(-2/4)", False),
        ("sqrt(2)", "2^0.5", True),
        ("sqrt(2)", "2^(1/2)", True),
        ("sqrt(2)", "2^(2/4)", True),
        ("2*sqrt(2)", "2^(3/2)", False),
        ("2*sqrt(2)", "2*(2^(1/2))", True),
        ("2*sqrt(2)", "2^0.5+sqrt(2)", False),
        ("2*sqrt(2)", "sqrt(1+1)+sqrt(2)", False),
        ("2", "sqrt(2)*sqrt(2)", False),
        ("sqrt(6)", "sqrt(2)*sqrt(3)", False),
        ("sqrt(2)", "sqrt(6)/sqrt(3)", False),
        ("1/2", "1/(2^(2/2))", True),
        ("sqrt(2)/2", "sqrt(2)/(2^(2/2))", True),
    ],
)
def test_half_power_aliases_do_not_evade_form_requirements(expected, answer, ok):
    res = _grade(expected, answer)
    assert res is not None and res.passed is ok
