"""Exclusions must survive reordering of compound inequalities."""

import pytest

from deeptutor.services.practice.stem_verifiers import math_school as m


def _grade(reference, answer, subject="j_math", question=""):
    result = m.verify_math_school_answer(
        reference, answer, subject_id=subject, checker="check_ineq_system", question=question
    )
    return bool(result and result.passed)


@pytest.mark.parametrize("subject", ["j_math", "h_math"])
@pytest.mark.parametrize(
    "expected,valid,invalid",
    [
        ("a <= 3 & a != 1", r"a \ne 1 且 3 >= a", "a<=3"),
        ("a <= 3 & a != 1", r"a \neq 1 且 6 >= 2*a", "a != 1"),
        ("a<=3且a!=1", "a≤3,1≠a", "a<3,a≠1"),
        ("a<=3且a!=1", "-2*a!=-2 & -3<=-a", "a<=3,a≠-1"),
        ("1<x<=4且x!=2", "4>=x>1,x!=2", "4>=x>1,x!=3"),
        ("1<x<=4且x!=2", "x!=2;4>=x;x>1", "4>x>1,x!=2"),
        ("x!=3,x!=2", "2*x!=4 且 3!=x", "x!=2,x!=2"),
        ("x>0 & x!=3", "x!=3,x>0", "x>0,x>3"),
        ("x>=0且x!=2", "0<=x 且 4!=2*x", "0<=x 且 4=2*x"),
        ("x<=2且x!=1或x>4", "4<x 或 1!=x,2>=x", "x<=2 或 x>4,x!=1"),
        ("x<=2且x!=1或x>4", "x>4 or x<=2 and x!=1", "x>4 且 x<=2 或 x!=1"),
        ("x!=0且y!=0", "y!=0;x!=0", "x!=0;z!=0"),
        ("x>=1,x!=2", "x>=1,x!=2.0", "x>=1,x!=2.00000000000000001"),
        ("x>=1,x!=2", "x+0/(x^2+1)>=1,x!=2", "x+0/(x-3)>=1,x!=2"),
        ("x>=1,x!=2", "x>=1,x+0/(x^2+1)!=2", "x>=1,x+0/(x-3)!=2"),
        ("x<=3,1/(x-2)!=0", "x<=3,2/(x-2)!=0", "x<=3,x-3!=0"),
    ],
)
def test_constraint_lists_keep_operators_multiplicities_and_domains(
    expected, valid, invalid, subject
):
    assert _grade(expected, valid, subject)
    assert _grade(valid, expected, subject)
    assert not _grade(expected, invalid, subject)


@pytest.mark.parametrize(
    "raw",
    [
        "x<=3 & x!=1/0",
        "x<=3 & x!=log(0)",
        "x<=3 & x!=sqrt(-1)",
        "x<=3 & x!=unknown(3)",
        "x<=3 & x!=1,",
        "x<=3 & x!=",
        "x<=3 && x!=1",
        "x<=3或或x!=1",
        "x<=3,x!=1,e!=",
        ",".join(["x!=0"] * 65),
    ],
)
def test_identical_invalid_exclusion_does_not_bypass_parsing(raw):
    assert not _grade(raw, raw)


def test_explicit_boundary_is_checked_in_both_directions():
    a, b = "x>=1 且 x!=2", "x>=1 且 x+0/(x-3)!=2"
    for left, right in ((a, b), (b, a)):
        assert _grade(left, right, question="已知 x∈[0,3)")
        assert not _grade(left, right, question="已知 x∈[0,3]")
