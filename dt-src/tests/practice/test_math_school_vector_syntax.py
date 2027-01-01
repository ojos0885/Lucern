"""Coordinate and direction answers have different scale semantics."""

import pytest

from deeptutor.services.practice.stem_verifiers import math_school as m


def _grade(reference, answer, checker="check_vec_coord", question=""):
    verdict = m.verify_math_school_answer(
        reference, answer, subject_id="h_math", checker=checker, question=question
    )
    return bool(verdict and verdict.passed)


@pytest.mark.parametrize(
    "reference,valid,invalid",
    [
        ("(1,2)", "[1,2]", "[1,2,0]"),
        ("(1,2)", "(1;2)", "(1,,2)"),
        ("(1,2)", "[1；2]", "(1,2,)"),
        ("(1,2)", "（1，2）", "(1,,2,)"),
        ("(1,2,3)", "[1;2;3]", "(1,2,,3)"),
        ("(1,2,3)", "(1，2，3)", "(,1,2,3)"),
        ("(1,2)", "(1.0,2.0)", "(1+0/x,2)"),
        ("(1,2)", "(1+0/(x^2+1),2)", "(1+0/(x-2),2)"),
        ("(1,2)", "(cos(0),2)", "(cos(0),-2)"),
        ("(1/2,1)", "(0.5;1.0)", "(1,2)"),
        ("(1,2)", "(1,2)", "(2,1)"),
        ("(1,2)", "(1;2)", "(1;2]"),
        ("(1,2)", "(1;2)", "(1;2;3)"),
        ("(1,2)", "(1;(1+1))", "(1;(1+2))"),
        (r"(1/\sqrt{2},1/2)", r"[\sqrt{2}/2;0.5]", r"[-\sqrt{2}/2;0.5]"),
        ("v=(1,2)", r"\vec{v}=[1,2]", "w=(1,2)"),
        ("v=(1,2)", "(1,2)", "v=(2,1)"),
    ],
)
def test_coordinate_order_dimension_and_domain(reference, valid, invalid):
    assert _grade(reference, valid)
    assert not _grade(reference, invalid)


@pytest.mark.parametrize(
    "reference,valid,invalid",
    [
        ("(1,2)", "[-1;-2]", "(1,-2)"),
        ("(1,2,3)", "(1/3,2/3,1)", "(1,2)"),
        ("(1,2,3)", "(-2;-4;-6)", "(0;0;0)"),
        ("(1,2)", "(1e-40,2e-40)", "(0,0)"),
        ("(1,2)", "(t^2+1,2*t^2+2)", "(t,2*t)"),
        ("(1,2)", "(1,2)", "(1/x,2/x)"),
        ("(1,2)", "(1,2)", "(x-1,2*x-2)"),
    ],
)
def test_parallel_answers_need_a_provably_nonzero_multiplier(reference, valid, invalid):
    assert _grade(reference, valid, "check_space_normal_vec")
    assert not _grade(reference, invalid, "check_space_normal_vec")


def test_nonzero_multiplier_depends_on_the_declared_parameter():
    assert _grade("(1,2)", "(t,2*t)", "check_space_normal_vec", "已知 t>0")
    assert not _grade("(1,2)", "(t,2*t)", "check_space_normal_vec", "已知 x>0")
    assert not _grade("(1,2)", "(t,2*t)", "check_space_normal_vec", "已知 t≥0")


@pytest.mark.parametrize("answer", ["(0,0)", "(1,0)", "(0,1)"])
def test_a_zero_reference_cannot_certify_any_direction(answer):
    assert not _grade("(0,0)", answer, "check_space_normal_vec")


def test_matching_a_reference_preserves_its_nonzero_requirement():
    assert _grade("(a,2*a)", "(2*a,4*a)", "check_space_normal_vec")
    assert not _grade("(a,2*a)", "(t*a,2*t*a)", "check_space_normal_vec")


@pytest.mark.parametrize(
    "reference,valid,invalid",
    [
        ("(1,2)", "1,2", "1,,2"),
        ("(1,2)", "1;2", "1;2;"),
        ("(1,2,3)", "1,2,3", "1,2,3,"),
        ("(1,2)", "1、2", "1、2、3"),
        ("(1,2)", "1,2", "2,1"),
        ("v=(1,2)", "v=1,2", "w=1,2"),
        ("(1,2)", "(1;2)", "[1;2)"),
    ],
)
def test_unwrapped_coordinates_still_have_exact_fields(reference, valid, invalid):
    assert _grade(reference, valid)
    assert not _grade(reference, invalid)
