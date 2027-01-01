"""Cancelled restrictions in structured solutions are still part of the answer."""

import pytest

from deeptutor.services.practice.stem_verifiers import math_school as m


def _grade(reference, answer, question=""):
    verdict = m.verify_math_school_answer(
        reference, answer, subject_id="h_math", checker="check_sign_flip", question=question
    )
    return bool(verdict and verdict.passed)


@pytest.mark.parametrize(
    "reference,student",
    [
        ("x=1,y=2", "x=1+0/t,y=2"),
        ("x=1,y=2", "x=1,y=2+0/t"),
        ("x_1=1,x_2=2", "x_1=1+0/t,x_2=2"),
        ("x=1 或 x=2", "x=2 或 x=1+0/t"),
        ("1,2", "1+0/t,2"),
        ("{1,2}", "{1+0/t,2}"),
        ("min=2@1,max=3@2", "min=2@1+0/t,max=3@2"),
        ("min=2@1,max=3@2", "min=2+0/t@1,max=3@2"),
        ("A=(1,2),B=(2,3)", "A=(1+0/t,2),B=(2,3)"),
        ("(1,2,3)", "(1+0/t,2,3)"),
    ],
)
def test_no_hidden_pole_in_a_solution_component(reference, student):
    assert _grade(reference, student, "已知 t>0")
    assert not _grade(reference, student)
    assert not _grade(reference, student, "已知 x>0")
    assert not _grade(reference, student, "已知 t≥0")
