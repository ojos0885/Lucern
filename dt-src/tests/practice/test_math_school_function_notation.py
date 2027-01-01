"""Textbook notation is still evaluated under the original function's domain."""

import pytest

from deeptutor.services.practice.stem_verifiers import math_school as m


def _grade(reference, answer, question="", checker="check_sign_flip"):
    verdict = m.verify_math_school_answer(
        reference, answer, subject_id="h_math", checker=checker, question=question
    )
    return bool(verdict and verdict.passed)


@pytest.mark.parametrize(
    "raw",
    [
        r"\ln|x|",
        r"\ln |x|",
        r"\ln\left|x\right|",
        r"\ln\lvert x\rvert",
        "ln|x|",
        "ln(abs(x))",
    ],
)
def test_logarithm_of_absolute_value_requires_the_correct_side(raw):
    assert _grade(raw, "ln(x)", "已知 x>0")
    assert _grade("ln(x)", raw, "已知 x∈(0,3)")
    assert _grade(raw, "ln(-x)", "已知 x<0")
    assert not _grade(raw, "ln(x)", "已知 x<0")
    assert not _grade(raw, "ln(x)", "已知 t>0")
    assert not _grade(raw, "ln(x)")


@pytest.mark.parametrize(
    "question,reference,valid,invalid",
    [
        ("已知 x>1", r"\ln|x-1|", "ln(x-1)", "ln(1-x)"),
        ("已知 x∈(0,1)", r"\ln |1-x|", "ln(1-x)", "ln(x-1)"),
        ("已知 x>0", "2*ln(x)", r"2\ln|x|", r"\ln|x|"),
        ("已知 x>0", r"\ln|x|+1", "ln(x)+1", "ln(x+1)"),
        ("已知 x>0", "ln(x)+ln(2)", r"\ln|x|+\ln|2|", r"\ln|x|-\ln|2|"),
        ("已知 x>0", "ln(x)", r"\ln|x|", r"\ln|x"),
    ],
)
def test_absolute_log_grouping(question, reference, valid, invalid):
    assert _grade(reference, valid, question)
    assert not _grade(reference, invalid, question)


@pytest.mark.parametrize(
    "reference,valid,invalid",
    [
        ("1", r"\sin^2(x)+\cos^2(x)", r"\sin^2(x)-\cos^2(x)"),
        ("1", r"\sin^{2}{x}+\cos^{2}{x}", r"\sin^{2}{x}+\cos^{3}{x}"),
        ("1", "sin²(x)+cos²(x)", "sin²(x)-cos²(x)"),
        ("sin(x)^2", "sin^2(x)", "sin(x^2)"),
        ("sin(x)^2", r"\sin^{2}\left(x\right)", r"\sin(2x)"),
        ("cos(2*x)", "1-2*sin(x)^2", "1-2*cos(x)^2"),
        ("sin(2*x)", r"2\sin(x)\cos(x)", r"\sin(x)\cos(x)"),
        ("tan(x)^2", r"\tan^{2}(x)", "tan(2*x)"),
    ],
)
def test_trig_power_binds_to_the_function_result(reference, valid, invalid):
    assert _grade(reference, valid)
    assert not _grade(reference, invalid)


@pytest.mark.parametrize(
    "invalid",
    [
        r"\unknown|x|",
        r"\ln||",
        r"\ln|x-1",
        r"\ln|x|)",
        r"\sin^9999(x)",
        r"\sin^{2**30}(x)",
        r"\cos^2{x",
        r"\ln|1/0|",
        r"\ln|x-x|",
        r"\sin^2(unknown(x))",
    ],
)
def test_malformed_function_forms_cannot_be_multiplied_away(invalid):
    assert not _grade("1", "1+0*(" + invalid + ")", "已知 x>0")
