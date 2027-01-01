"""A^H is the conjugate transpose. A^* denotes the classical adjugate here."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _grade(reference, answer, question=""):
    return m.verify_linalg_answer(
        reference, answer, question=question, checker="check_noncommutativity"
    ).passed


@pytest.mark.parametrize("spelling", ["A^H", "A^h", "A^{H}", "A ^ H", r"A^{\mathrm{H}}"])
def test_exact_complex_and_real_matrix(spelling):
    a = sp.Matrix([[1, 2 + sp.I], [3, 4 - sp.I]])
    tree = m._parse_noncomm_matrix_expr(spelling)
    assert tree is not None
    assert m._eval_noncomm_ast(tree, {"A": a}, sp) == a.H
    assert _grade("A^H", spelling)
    assert not _grade("A^*", spelling)
    assert not _grade("A^T", spelling, "设 A 为复矩阵")
    assert _grade("A^T", spelling, "设 A 为实矩阵")


@pytest.mark.parametrize(
    "reference,valid,bad",
    [
        ("(AB)^H", "B^H A^H", "A^H B^H"),
        ("(AB)^H", "B^{H}A^{H}", "B^T A^T"),
        ("(A^H)^H", "A", "A^T"),
        ("A^H+A", "(A^H+A)^H", "A^T+A"),
        ("A^H A", "(A^H A)^H", "A A^H"),
        ("(A+B)^H", "A^H+B^H", "A^H+B^T"),
        ("(A^T)^H", "(A^H)^T", "A"),
        ("(A^H)^(-1)", "(A^(-1))^H", "(A^(-1))^T"),
        ("A^*", "adj(A)", "A^H"),
    ],
)
def test_conjugation_reverses_order_and_respects_nonreal_entries(reference, valid, bad):
    assert _grade(reference, valid)
    assert not _grade(reference, bad)
