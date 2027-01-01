"""Check product order and dimensions for explicitly sized rectangular matrices."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _grade(reference, answer, question=""):
    return m.verify_linalg_answer(
        reference, answer, checker="check_noncommutativity", question=question
    ).passed


@pytest.mark.parametrize(
    "question",
    [
        "已知 A 为 2×3 矩阵，B 为 3×4 矩阵",
        r"设 \(A_{2\times 3}\) 和 \(B_{3\times 4}\)",
        "A is 2x3, B is 3x4",
        r"A\in\mathbb{R}^{2\times 3}, B\in\mathbb{R}^{3\times 4}",
    ],
)
def test_transpose_reverses_the_rectangular_product(question):
    assert _grade("(AB)^T", "B^T A^T", question)
    assert _grade("A*B", "I*A*B*I", question)
    assert _grade("A*B", "(B^T*A^T)^T", question)
    assert not _grade("(A*B)^T", "A^T*B^T", question)
    assert not _grade("A*B", "B*A", question)
    assert not _grade("A*B", "A*B+B*A-B*A", question)


@pytest.mark.parametrize(
    ("reference", "valid", "invalid"),
    [
        ("A", "I*A", "A^T"),
        ("A", "A*I", "A*A"),
        ("A", "A+O", "A+A^T"),
        ("A^T", "(2*A)^T/2", "A^{-1}"),
        ("A*A^T", "(A*A^T)^T", "A^T*A"),
        ("tr(A*A^T)", "tr(A^T*A)", "tr(A)"),
        ("A", "A+0*A", "A+0*det(A)*A"),
    ],
)
def test_unlabelled_identities_follow_the_adjacent_shape(reference, valid, invalid):
    question = "A 是 2×3 矩阵"
    assert _grade(reference, valid, question)
    assert not _grade(reference, invalid, question)


def test_two_sized_matrices_can_have_different_square_orders():
    q = "A 为 2×3 矩阵，B 为 3×2 矩阵"
    assert _grade("tr(AB)", "tr(BA)", q)
    assert not _grade("det(AB)", "det(BA)", q)
    assert not _grade("AB", "BA", q)


@pytest.mark.parametrize(
    "q", ["A 为 2×3 矩阵，B 是 2×3 矩阵", "A 为 2×3 矩阵，A 为 3×2 矩阵", "A 是 2×300000 矩阵"]
)
def test_declared_shape_errors_are_not_evaluated_on_square_surrogates(q):
    assert not _grade("AB", "AB", q)
