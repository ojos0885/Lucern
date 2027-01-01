"""Unordered roots must not hide lost assignments, inconsistent variables or empty fields."""

import pytest

from deeptutor.services.practice.stem_verifiers import math_school as m


def _grade(reference, answer, subject="h_math", question=""):
    verdict = m.verify_math_school_answer(
        reference, answer, subject_id=subject, checker="check_sign_flip", question=question
    )
    return bool(verdict and verdict.passed)


@pytest.mark.parametrize("subject", ["j_math", "h_math"])
@pytest.mark.parametrize(
    "reference,valid,invalid",
    [
        ("x=1,y=2", "y=2;x=1", "x=-1,x=1,y=2"),
        ("x=1,y=2", "x=2/2,y=2.0", "x=1,y=2,y=2"),
        ("x=1,y=2", "x=1且y=2", "x=1,,y=2"),
        ("x=1,y=2", "x=1，y=2", "x=1,y=2,"),
        ("x=1,y=2", "x=1,y=2", "x=2,y=1"),
        ("x_1=1,x_2=2", "x_2=2,x_1=1", "x_1=1,x_1=2"),
        ("x_1=1,x_2=2", "1 和 2", "z_1=1,z_2=2"),
        ("x_1=1,x_2=2", "x1=2,x2=1", "x_1=1,x1=2"),
        ("x_1=1,x_2=2", "x=1 或 x=2", "x=1 或 y=2"),
        ("x=1 或 x=2", "x=2 或 x=1", "y=2 或 y=1"),
        ("x=1 或 x=2", "2;1", "x=1 或 或 x=2"),
        ("1,2", "2,1", "2,,1"),
        ("{1,2}", "{2;1}", "{2,,1}"),
        (r"\{1,2\}", r"\{2,1\}", r"\{1,2,\}"),
        ("{1,2,3}", "{2;3;1}", "{,2;3;1}"),
        ("min=2@1,max=3@2", "max=3@2,min=2@1", "min=2@1,,max=3@2"),
        ("A=(1,2),B=(2,3)", "B=(2,3),A=(1,2)", "A=(1,,2),B=(2,3)"),
    ],
)
def test_distinguish_single_variable_roots_from_systems_and_named_slots(
    reference, valid, invalid, subject
):
    assert _grade(reference, valid, subject)
    assert not _grade(reference, invalid, subject)


@pytest.mark.parametrize(
    "parser,text",
    [
        ("_parse_braced_set_raw", "{" + ",".join(["1"] * 65) + "}"),
        ("_parse_var_bindings_raw", ",".join(f"x_{n}={n}" for n in range(65))),
        ("_parse_general_kv_bindings", ",".join(f"slot{n}={n}" for n in range(65))),
        ("_parse_kv_value", "(" + ",".join(["1"] * 65) + ")"),
    ],
)
def test_reject_oversized_lists_before_evaluating_a_single_value(monkeypatch, parser, text):
    def forbidden(*args, **kw):
        pytest.fail("long field list reached SymPy")

    monkeypatch.setattr(m, "_parse_safe_sympy", forbidden)
    assert getattr(m, parser)(text) is None


def test_expanding_plus_minus_counts_both_values():
    assert m._split_solution_branches(",".join(["1"] * 65)) is None
    assert m._split_solution_branches(",".join(["±1"] * 33)) is None
