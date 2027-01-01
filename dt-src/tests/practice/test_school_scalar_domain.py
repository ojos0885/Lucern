"""A school-level rewrite must remain defined at all required real arguments."""

import pytest

from deeptutor.services.practice.stem_verifiers import math_school as m


def _grade(reference, answer, subject="j_math", question=""):
    result = m.verify_math_school_answer(
        reference, answer, checker="check_sign_flip", subject_id=subject, question=question
    )
    return result is not None and result.passed


@pytest.mark.parametrize("subject", ["j_math", "h_math"])
@pytest.mark.parametrize(
    ("reference", "valid", "invalid"),
    [
        ("1", "2/2", "1+0/x"),
        ("1", "1+0/(x^2+1)", "x/x"),
        ("x", "2*x-x", "x+0/(x-2)"),
        ("x", "x+0/(x^2+4)", "x+0*ln(x)"),
        ("x", "x+(2-2)/3", "sqrt(x)^2"),
        ("x^2", "x*x", "x^2+0*sqrt(x-1)"),
        ("x+1", "1+x", "(x^2-1)/(x-1)"),
        ("x+1", "1+x", "x+1+ln(x)-ln(x)"),
        ("1/(x-1)", "2/(2*x-2)", "1/(x-1)+0/(x+1)"),
        ("1/(x-1)", "1/(x-1)+0/(2*x-2)", "1/(x-1)+0/(x^2-1)"),
        ("1", "sin(x)^2+cos(x)^2", "sin(x)/sin(x)"),
        ("x", "x+0*sqrt(x^2+1)", "x+0*tan(x)"),
        ("2", "2.0", "2+0*acos(x)"),
        ("y=x", "x", "x+0/x"),
        ("1", "y=1", "y=1+0/x"),
    ],
)
def test_cancelled_restrictions_do_not_vanish(reference, valid, invalid, subject):
    assert _grade(reference, valid, subject)
    assert not _grade(reference, invalid, subject)


@pytest.mark.parametrize(
    ("reference", "answer", "allowed", "forbidden"),
    [
        ("1", "x/x", "已知 x>0", "已知 t>0"),
        ("x", "sqrt(x)^2", "已知 x>0", "已知 x<0"),
        ("x", "x+0*ln(x)", "已知 x>0", "已知 x<0"),
        ("x", "x+0/(x-2)", "已知 x∈(2,5)", "已知 x∈[2,5]"),
    ],
)
def test_only_declared_domains_can_discharge_restrictions(reference, answer, allowed, forbidden):
    assert _grade(reference, answer, question=allowed)
    assert not _grade(reference, answer, question=forbidden)


def test_domain_from_context_is_attached_to_the_declared_variable():
    def ok(var):
        grade = m.verify_math_school_answer(
            "x",
            "sqrt(x)^2",
            subject_id="h_math",
            checker="check_sign_flip",
            problem_context={"domain": {var: "[0,5]"}},
        )
        return grade is not None and grade.passed

    assert ok("x")
    assert not ok("t")
