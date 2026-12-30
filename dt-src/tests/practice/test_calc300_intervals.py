"""Set notation must preserve endpoints, exclusions and the side of a pole."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers.univ_stem import (
    parse_interval_set,
    verify_linalg_answer,
    verify_univ_calc_answer,
)


@pytest.mark.parametrize(
    ("expected", "equivalent", "wrong"),
    [
        ("[0,1)", "x∈［0，1）", "x∈（0，1）"),
        ("[0,1)", r"0\leq x<1", r"0\leq x\leq 1"),
        ("[0,1)", r"1>x\geq 0", r"1\geq x>0"),
        ("[0,1)", "x≥0 且 x<1", "x≥0 且 y<1"),
        ("[0,1)", r"[0,+\infty)\cap(-\infty,1)", r"[0,+\infty)\cup(-\infty,1)"),
        ("[0,1)", "【0；1）", "[0,1]"),
        ("(-1,1]", r"x\in\left(-1,1\right]", "[-1,1)"),
        ("(0,+∞)", "0<x", "0≤x"),
        ("(-∞,2]", "2≥x", "x≥2"),
        ("(-∞,-1)∪(1,+∞)", "x<-1 或 x>1", "x≤-1 或 x>1"),
        ("(-∞,0)∪(0,+∞)", r"x\neq0", r"x\geq0"),
        ("(-∞,-1)∪(-1,1)∪(1,∞)", r"x\neq\pm1", "x≠1"),
        ("[0,2)", r"[0,\sqrt{4})", "(0,2)"),
        ("[1,1]", r"\{1\}", "(1,1)"),
        ("x>=0", "x≥0", "x=0"),
        ("x!=0", "(-∞,0)∪(0,+∞)", "x=0"),
        ("[1,1]", "x=1", "x!=1"),
        ("∅", r"\varnothing", "{0}"),
    ],
)
def test_domain_and_convergence_interval_equivalence(expected, equivalent, wrong):
    parsed = parse_interval_set(expected)
    assert parsed is not None and parse_interval_set(equivalent) == parsed
    for checker in ("check_func_domain", "check_power_series"):
        assert verify_univ_calc_answer(expected, equivalent, checker=checker).passed
        assert not verify_univ_calc_answer(expected, wrong, checker=checker).passed


@pytest.mark.parametrize(
    "raw",
    [
        "(0,1)∪",
        r"\cup(0,1)",
        "(0,1)∩∩(0,1)",
        "(0,,1)",
        "{0,,1}",
        "(0,+∞]",
        "[-∞,1)",
        "[+∞,+∞]",
        r"[0,\ln(0)]",
        "[0,sqrt(-1)]",
        "[0,1/0]",
        "[0,1]∪[1/0,2]",
        "x>0 且 y<1",
    ],
)
def test_invalid_intervals_fail_closed(raw):
    assert parse_interval_set(raw) is None
    assert not verify_univ_calc_answer("(0,1)", raw, checker="check_func_domain").passed


def test_linalg_parameter_range_uses_the_same_interval_semantics():
    checker = "check_quad_congruence_and_sylvester"
    assert parse_interval_set(r"0\leq a<2") == sp.Interval.Ropen(0, 2)
    assert verify_linalg_answer("[0,2)", r"0\leq a<2", checker=checker).passed
    assert not verify_linalg_answer("[0,2)", "[0,2]", checker=checker).passed
