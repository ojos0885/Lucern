"""Matrix literals should preserve rows, columns and every entry."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers.univ_stem import (
    parse_matrix_literal,
    verify_linalg_answer,
)


@pytest.mark.parametrize(
    "answer",
    [
        "[1 -2; 3 4]",
        "[1,-2;3,4]",
        "（1，−2；3，4）",
        "((1,-2),(3,4))",
        "[[1, '-2'], [3, 4]]",
        "[1\t-2\n3\t4]",
        r"A = \left[\begin{array}{rr}1&-2\\3&4\end{array}\right]",
        r"\frac{1}{2}\begin{bmatrix}2&-4\\6&8\end{bmatrix}",
        r"\begin{pmatrix}{1}&-2\\ 3&4\\\end{pmatrix}",
        r"[\sqrt{4}/2, -2; 3, 2^2]",
    ],
)
def test_equivalent_matrix_rows_and_scalar_factors(answer):
    result = verify_linalg_answer("[[1,-2],[3,4]]", answer, checker="check_matmul_dims")
    assert result.passed, result


@pytest.mark.parametrize(
    "answer",
    [
        "[1,3;-2,4]",
        "[1,-2,3,4]",
        "[[1,-2,3,4]]",
        "[1,-2;3,-4]",
        "[1,-2;3,4;5,6]",
        "[1,-2;3]",
        "[1,,-2;3,4]",
        "[[1,-2],,[3,4]]",
        "[1,-2;;3,4]",
        "[1,-2;3,4)",
        r"\begin{bmatrix}1&-2\\3&4\end{pmatrix}",
        r"\begin{bmatrix}1&-2\\\\3&4\end{bmatrix}",
        r"\begin{bmatrix}1&-2\\3&4\end{bmatrix}/0",
        r"\begin{bmatrix}1&-2\\3&4\end{bmatrix}*",
        r"*\begin{bmatrix}1&-2\\3&4\end{bmatrix}",
        r"\begin{bmatrix}1&-2\\3&4\end{bmatrix}\begin{pmatrix}1&0\end{pmatrix}",
    ],
)
def test_matrix_shape_sign_and_syntax_are_significant(answer):
    assert not verify_linalg_answer("[[1,-2],[3,4]]", answer, checker="check_matmul_dims").passed


def test_matrix_columns_and_explicit_rows_are_distinct():
    for column in ("[1;2]", "(1,2)^T", r"(1,2)^{\top}", r"\begin{pmatrix}1\\2\end{pmatrix}"):
        assert parse_matrix_literal(column) == sp.Matrix([[1], [2]])
        assert not verify_linalg_answer("[[1,2]]", column).passed
    assert parse_matrix_literal("[[1, 2]]") == sp.Matrix([[1, 2]])
    assert parse_matrix_literal("[1 2]") == sp.Matrix([[1, 2]])


def test_matrix_chains_and_cells_are_bounded_before_symbolic_evaluation():
    unit = r"\begin{bmatrix}1\end{bmatrix}"
    assert parse_matrix_literal(unit * 2) == sp.eye(1)
    assert parse_matrix_literal(unit * 30) is None
    assert parse_matrix_literal("[[" + ",".join("1" for _ in range(300)) + "]]") is None
