"""Distinct symbols and determinants must be independently testable."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _grade(reference, answer, question=""):
    return m.verify_linalg_answer(
        reference, answer, checker="check_noncommutativity", question=question
    ).passed


@pytest.mark.parametrize(
    ("left", "right"),
    [("A", "P"), ("B", "Q"), ("C", "X"), ("D", "Y"), ("M", r"\Lambda")],
)
def test_matrix_names_are_not_aliases(left, right):
    assert _grade(left, "I*" + left)
    assert not _grade(left, right)
    assert _grade(left + "^{-1}", f"({left}^T)^{{-1}}^T")
    assert not _grade(left + "^{-1}", right + "^{-1}")


@pytest.mark.parametrize(
    ("reference", "valid", "invalid"),
    [
        ("det(A)", "det(A^T)", "det(B)"),
        ("A^* A", "det(A) I", "det(B) I"),
        ("det(AB)", "det(A)*det(B)", "det(A)^2"),
        ("(AB)^*", "B^* A^*", "A^* B^*"),
        ("A^* A B", "det(A)*B", "B^* B B"),
        ("tr(AB)", "tr(BA)", "tr(AQ)"),
        ("tr(A)", "tr(A^T)", "tr(P)"),
        ("a*A", "A*a", "(31-b-c)*A"),
        ("x*A", "A*x", "y*A"),
        ("x*A", "A*x", "3*A"),
        ("x*A+y*B", "y*B+x*A", "y*A+x*B"),
        ("k*A", "A*k", "(10-p-m)*A"),
        ("A^k", "A^{k}", "A^{10-m-p}"),
        ("A^k", "A^{k}", "A^{k+(k-2)*(k-3)*(k-5)}"),
        ("a*b*c*A", "c*b*a*A", "1001*A"),
        ("A", "A*I", "A+(a-7)*(a-11)*(a-13)*B"),
    ],
)
def test_no_fixed_relations_between_independent_parameters(reference, valid, invalid):
    assert _grade(reference, valid)
    assert not _grade(reference, invalid)


def test_matrix_evaluation_cannot_replace_unbound_scalars_with_three():
    import sympy as sp

    with pytest.raises((KeyError, ValueError)):
        m._eval_noncomm_ast(("SCAL", "x"), {}, sp)
