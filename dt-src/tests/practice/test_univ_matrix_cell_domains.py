"""A non-polynomial remainder cannot hide an additional excluded point."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _grade(reference, answer, question=""):
    return m.verify_linalg_answer(
        reference, answer, checker="check_noncommutativity", question=question
    ).passed


@pytest.mark.parametrize(
    ("expected", "valid", "bad"),
    [
        ("1/x", "2/(2*x)", "1/x+0/(x-1)"),
        ("1/x", "1/x+0/x", "1/x+0/(x^2-1)"),
        ("1/x", "x/(x^2)", "1/x+ln(x)-ln(x)"),
        ("ln(x)", "ln(x)+0/x", "ln(x)+0/(x-2)"),
        ("sin(x)", "sin(x)+0/(x^2+1)", "sin(x)+0/(x-1)"),
        ("1/(x-1)", "1/(x-1)+0/(2*x-2)", "1/(x-1)+0/(x+1)"),
        ("sqrt(x)", "sqrt(x)+0*sqrt(x)", "sqrt(x)+0/x"),
        ("1/(x^2+1)", "1/(x^2+1)+0/(x^2+2)", "1/(x^2+1)+0*tan(x)"),
    ],
)
def test_restrictions_survive_simplifying_a_non_polynomial_cell(expected, valid, bad):
    def matrix(cell):
        return f"[[{cell},0],[0,1]]"

    assert _grade(matrix(expected), matrix(valid))
    assert not _grade(matrix(expected), matrix(bad))


def test_restrictions_survive_matrix_products():
    assert _grade("[[1]]", r"2\begin{bmatrix}1/2\end{bmatrix}")
    assert not _grade("[[1]]", r"x\begin{bmatrix}1/x\end{bmatrix}")
    assert not _grade("[[1]]", r"\begin{bmatrix}x\end{bmatrix}\begin{bmatrix}1/x\end{bmatrix}")


@pytest.mark.parametrize(
    "literal",
    [
        "[[x/x]]",
        r"\begin{bmatrix}x\end{bmatrix}/x",
        r"\frac{\begin{bmatrix}x\end{bmatrix}}{x}",
        r"x\begin{bmatrix}1/x\end{bmatrix}",
    ],
)
def test_restrictions_may_be_proved_by_the_stated_interval(literal):
    assert _grade("[[1]]", literal, "已知 x>0")
    assert not _grade("[[1]]", literal, "已知 x≥0")
    assert not _grade("[[1]]", literal, "已知 t>0")
