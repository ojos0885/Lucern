"""The optional target of an interval or exclusion cannot silently change."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as u


@pytest.mark.parametrize(
    ("ref", "equivalent", "wrong"),
    [
        ("x>=1", r"1\leq x", "y>=1"),
        ("0<x<=2", r"2\geq x>0", "2>=t>0"),
        ("x!=0", r"x\ne0", "a!=0"),
        ("x=1 或 x=2", "x=2 或 x=1", "y=2 或 y=1"),
        ("x<0 或 x>1", "x∈(-∞,0)∪(1,∞)", "t<0 或 t>1"),
        ("a∈(0,1]", "0<a<=1", "b∈(0,1]"),
        ("x∈(0,1]", "(0,1]", "t∈(0,1]"),
        ("[0,1)", r"t\in[0,1)", "t∈(0,1)"),
        ("a=0", "{0}", "x=0"),
        ("x∈{1,2}", "{2,1}", "y∈{1,2}"),
        ("a>1 且 a<=2", "(1,2]", "x>1 且 x<=2"),
    ],
)
@pytest.mark.parametrize(
    ("grade", "checker"),
    [
        (u.verify_univ_calc_answer, "check_func_domain"),
        (u.verify_univ_calc_answer, "check_power_series"),
        (u.verify_linalg_answer, "check_rank_and_equiv_form"),
        (u.verify_linalg_answer, "check_diagonalizable"),
    ],
)
def test_explicit_target_must_match_across_interval_notation(
    grade, checker, ref, equivalent, wrong
):
    assert grade(ref, equivalent, checker=checker).passed
    assert not grade(ref, wrong, checker=checker).passed
