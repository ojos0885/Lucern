"""An optional root label is different from a named coordinate assignment."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as u


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ("x=-1 或 x=2", "2,-1"),
        ("x=-1 或 x=2", "x=2 或 x=-1"),
        ("x=-1 或 x=2", r"\{2,-1\}"),
        ("x=-1 或 x=2", "x=2，-1"),
        ("1,2", "x_1=2,x_2=1"),
        ("{1,2}", "2和1"),
        ("x=1,y=2", "y=2,x=1"),
        ("x=1,y=2", "1,2"),
        ("x=1,y=2", "y=4/2 且 x=2/2"),
        ("x_1=1,x_2=2", "x_{2}=2,x_{1}=1"),
        ("x=1,y=2,z=3", "z=3 且 x=1 且 y=2"),
        ("x=-1 或 x=2", "x = -1 or x = 2"),
    ],
)
def test_reordered_solution_sets_and_named_coordinates(expected, actual):
    assert u.verify_univ_calc_answer(expected, actual, checker="check_mvt_aux").passed


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ("x=-1 或 x=2", "y=2 或 y=-1"),
        ("x=1,y=2", "x=2,y=1"),
        ("x=1,y=2", "x=1,x=2"),
        ("x=1,y=2", "x=1,z=2"),
        ("x=1,y=2", "2,1"),
        ("x=1,y=2,z=3", "x=1,z=2,y=3"),
        ("x=1,y=2,z=3", "x=1,2,z=3"),
        ("x=1,y=2", "1,2,"),
        ("x=1,y=2", "1,,2"),
        ("x=1,y=2", ",1,2"),
        ("{1,2}", "{1,2,}"),
        ("1,2", "1;；2"),
        ("1,2", "1,2,3"),
        ("1,2", "1,1"),
        ("1,2", "1,2+0/x"),
        ("1,2", "1,1/0"),
        ("1,2", "1 或 或 2"),
        ("1,2", "1 和"),
    ],
)
def test_different_solutions_incomplete_or_renamed_assignments_fail(expected, actual):
    assert not u.verify_univ_calc_answer(expected, actual, checker="check_mvt_aux").passed


@pytest.mark.parametrize(
    "answer", ["1,,2", "1,2,", ";2,1", "1，、2", r"\{1,2,\}", "或 1 或 2", "1 or or 2"]
)
def test_shared_reader_does_not_drop_empty_roots(answer):
    assert u.parse_number_set(answer) is None


@pytest.mark.parametrize("checker", ["check_rank_and_equiv_form", "check_diagonalizable"])
def test_linear_algebra_parameter_sets_preserve_missing_roots_and_names(checker):
    def ok(actual):
        return u.verify_linalg_answer("a=1 或 a=2", actual, checker=checker).passed

    assert ok("2,1")
    assert ok("a=2 或 a=1")
    assert not ok("b=2 或 b=1")
    assert not ok("1,,2")
    assert not ok("1,2,")


@pytest.mark.parametrize(
    ("ref", "correct", "wrong"),
    [
        ("x_1=1,x_2=2", "x_{2}=2,x_{1}=1", "x_1=1,x_1=2"),
        ("x_1=1,x_2=2", "x_{2}=2,x_{1}=1", "x_{1}=1,x_1=2"),
        ("x_1=1,x_2=2", "1,2", "2,1"),
        ("x_1=1,x_2=2", "x_2=2,x_1=1", "x_2=1,x_1=2"),
        ("x_1=1,x_2=2", "x_2=2,x_1=1", "x_3=1,x_4=2"),
        ("x_1=1,x_2=2", "x_2=2,x_1=1", "x=1,x=2"),
        ("x_1=1,y_1=2", "x_{1}=1,y_{1}=2", "x=1,y=2"),
        ("x=-1 或 x=2", "x_1=2,x_2=-1", "x_1=2,x_1=-1"),
        ("x=-1 或 x=2", "x_{2}=-1,x_{1}=2", "y_1=-1,y_2=2"),
        ("1,2", "x_1=2,x_2=1", "x_1=1,x_{1}=2"),
    ],
)
@pytest.mark.parametrize(
    ("grade", "checker"),
    [
        (u.verify_univ_calc_answer, "check_grad_lagrange"),
        (u.verify_linalg_answer, "check_rank_and_equiv_form"),
    ],
)
def test_indexed_coordinates_do_not_collapse_into_one_repeated_variable(
    ref, correct, wrong, grade, checker
):
    assert grade(ref, correct, checker=checker).passed
    assert not grade(ref, wrong, checker=checker).passed
