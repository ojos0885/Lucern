"""Contrast ordered coordinates with eigenvalues counted with multiplicity."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers.univ_stem import (
    parse_vector_or_multiset_literal,
    parse_vector_tuple,
    verify_linalg_answer,
    verify_univ_calc_answer,
)


@pytest.mark.parametrize(
    "answer",
    [
        "（1，-2，0.5）",
        r"\langle 1,-2,\frac{1}{2}\rangle",
        "〈1、-2、1/2〉",
        "(1; -2; 1/2)",
        "[1, -2, 0.5]",
        r"(1,-2,1/2)^{\top}",
        r"\begin{pmatrix}1\\-2\\1/2\end{pmatrix}",
        r"\vec{v}=1\vec{i}-2\vec{j}+\frac{1}{2}\vec{k}",
    ],
)
def test_vector_coordinates_in_order(answer):
    assert verify_univ_calc_answer("(1,-2,1/2)", answer, checker="check_vector_geom").passed


@pytest.mark.parametrize(
    "answer",
    [
        "(1,-2,1/2]",
        "<1,-2,1/2)",
        "(1,, -2, 1/2)",
        "(,1,-2,1/2)",
        "(1,-2,1/2,)",
        "(1,-2,,1/2)^T",
        "(1,-2;1/2,0)",
        "[[1,-2],[1/2,0]]",
    ],
)
def test_vector_parser_cannot_drop_delimiters_or_flatten_a_matrix(answer):
    assert parse_vector_tuple(answer) is None
    assert parse_vector_or_multiset_literal(answer) is None
    assert not verify_univ_calc_answer("(1,-2,1/2)", answer, checker="check_vector_geom").passed


@pytest.mark.parametrize(
    "answer", ["(1,-2)", "(1,-2,1/2,0)", "(1,1/2,-2)", "(-1,2,-1/2)", "(1,-2,-1/2)"]
)
def test_coordinates_preserve_dimension_and_sign(answer):
    assert not verify_univ_calc_answer("(1,-2,1/2)", answer, checker="check_vector_geom").passed


def test_linalg_dimension_pairs_are_ordered_even_with_chinese_delimiters():
    verify = verify_linalg_answer
    assert verify("(2,3)", "（2；3）", checker="check_matmul_dims").passed
    assert not verify("(2,3)", "（3；2）", checker="check_matmul_dims").passed
    assert not verify("(2,3)", "(2,,3)", checker="check_matmul_dims").passed
    assert parse_vector_or_multiset_literal(r"(\sqrt{4}, -1/2)") == sp.Matrix([2, -sp.S.Half])


@pytest.mark.parametrize(
    ("equivalent", "wrong"),
    [
        ("（2；1；1）", "{1,2}"),
        ("{2,1,1}", "{1,2,2}"),
        (r"\{1,2,1\}", "[1,1,2)"),
        ("[2,1,1]", "[1,,1,2]"),
        ("2、1、1", "(2,1,1,)"),
        (r"(\sqrt{4},1,1)", "(2,1,-1)"),
    ],
)
def test_spectrum_preserves_multiplicity(equivalent, wrong):
    checker = "check_eigen_trace_det"
    assert verify_linalg_answer("[1,1,2]", equivalent, checker=checker).passed
    assert not verify_linalg_answer("[1,1,2]", wrong, checker=checker).passed


def test_column_solution_accepts_an_ordered_tuple_not_a_row_matrix():
    reference = "[[1],[-2],[3]]"
    checker = "check_rref_solution"
    assert verify_linalg_answer(reference, "(1,-2,3)", checker=checker).passed
    assert not verify_linalg_answer(reference, "(3,-2,1)", checker=checker).passed
    assert not verify_linalg_answer(reference, "[[1,-2,3]]", checker=checker).passed
    assert not verify_linalg_answer(reference, "(1,-2)", checker=checker).passed
    assert not verify_linalg_answer(reference, "(1,-2,3,0)", checker=checker).passed
