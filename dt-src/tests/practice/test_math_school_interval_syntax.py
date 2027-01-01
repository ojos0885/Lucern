"""Real interval notation keeps nonempty fields, boundaries and the named variable."""

import pytest

from deeptutor.services.practice.stem_verifiers import math_school as m


def _grade(reference, answer, checker="check_domain_guard", question=""):
    result = m.verify_math_school_answer(
        reference, answer, subject_id="h_math", checker=checker, question=question
    )
    return bool(result and result.passed)


@pytest.mark.parametrize(
    "reference,valid,invalid",
    [
        ("(1,2]", "(1;2]", "(1,,2]"),
        ("(1,2]", "(1，2］", "(1，，2］"),
        ("(1,2]", "（1，2］", "(1,2,]"),
        ("[-2,1)", "[-2；1)", "[-2,,1)"),
        ("(0,1]", "(0;1]", "(0;1)"),
        ("(0,1]", "(0;1]", "(0 cm;1]"),
        ("(1,2)", "(1.0,2)", "(1+0/x,2)"),
        ("(1,2)", "(1,2)", "(1,2)∪(9,3)"),
        ("(1,2)", "(1,2)", "(1,2)∪(4,4]"),
        ("(1,2)", "(1,2)", "(1,2)∪(+oo,2)"),
        ("(1,2)", "(1,2)", "(1,2)∪"),
        ("(1,2)", "(1,2)", "∪(1,2)"),
        ("(1,2)", "(1,2)", "(1,2)∪∪(1,2)"),
        ("[1,1]", "[1.0;1]", "(1,1)"),
        ("(1/2,2]", "(0.5;2]", "[0.5;2]"),
        ("(1,2]", "(1;2]", "(1;2.00000000000000001]"),
        ("(-oo,0)∪(1,+oo)", r"(1;+\infty)\cup(-\infty;0)", "(-oo,0)∪(1,+oo]"),
        ("(-oo,0)∪(1,+oo)", "(1,+oo)；(-oo,0)", "(-oo,0),,(1,+oo)"),
        ("(0,2)", "(0,1]∪(1,2)", "(0,1)∪(1,2)"),
        ("(0,2)", "(0,1)∪[1,2)", "(0,1)∪[1.00000000000000001,2)"),
    ],
)
def test_interval_spelling_and_real_nonempty_components(reference, valid, invalid):
    assert _grade(reference, valid)
    assert not _grade(reference, invalid)


@pytest.mark.parametrize("target", ["x", "t", "a"])
def test_interval_target_may_be_omitted_but_not_changed(target):
    reference = target + r"\in (0,2]"
    assert _grade(reference, "(0,2]")
    assert _grade(reference, target + "∈(0;2]")
    assert not _grade(reference, "y∈(0;2]")
    assert not _grade(reference, target + "∈(0,2)")


def test_monotone_intervals_are_not_automatically_unioned():
    for checker in ["check_monotone_intervals", "check_interval_union_mono"]:
        assert _grade("(0,2),(3,5)", "(3;5)和(0;2)", checker, "求单调增区间")
        assert not _grade("(0,2),(3,5)", "(3;5)∪(0;2)", checker, "求单调增区间")


def test_atom_limit_is_checked_before_parsing_endpoints(monkeypatch):
    assert m._parse_interval_union("(-oo,1)∪(2,3]") is not None

    def forbidden(*args, **kwargs):
        pytest.fail("too many interval endpoints reached SymPy")

    monkeypatch.setattr(m, "_parse_safe_sympy", forbidden)
    assert m._parse_interval_union("∪".join(["(1,2)"] * 33)) is None


def test_named_empty_intervals_remain_attached_to_the_same_variable():
    assert _grade("x∈∅", r"x\in\emptyset")
    assert not _grade("x∈∅", r"y\in\emptyset")


@pytest.mark.parametrize("bad", ["[1+0/x,2]", "[1+0/(x-1),2]"])
def test_implicit_interval_restrictions_are_not_lost_to_cancellation(bad):
    assert not _grade("[1,2]", bad)
    assert _grade("[1,2]", bad, question="已知 x>2")
