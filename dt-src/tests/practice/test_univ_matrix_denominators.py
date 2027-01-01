"""Cancelling a matrix or scalar denominator requires the original domain."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _grade(reference, answer, question=""):
    return m.verify_linalg_answer(
        reference, answer, checker="check_noncommutativity", question=question
    ).passed


@pytest.mark.parametrize(
    ("reference", "answer", "allowed", "forbidden"),
    [
        ("I", "A A^{-1}", "已知 A 可逆", "已知 B 可逆"),
        ("I", "A^{-1} A", "矩阵 A 可逆", "矩阵 A 不可逆"),
        ("I", "A^{-2} A^2", "A 是可逆矩阵", "已知 A 为方阵"),
        ("A", "A B^{-1} B", "设 B 为可逆矩阵", "设 A 为可逆矩阵"),
        ("A^{-1}", "A^{-1} B^{0-1} B", "B 可逆", "A 可逆"),
        ("A^{-1}", "A^{-1} B^{1-k} B^{k-1}", "B 可逆", "A 可逆"),
        ("A^{-1}", "A^{-1} B B^{-1}", "B 可逆", "A 可逆"),
        ("I", "(AB)^{-1} AB", "A、B 均可逆", "A 可逆"),
        ("I", "A^* A/det(A)", "A 可逆", "B 不可逆"),
        ("I", "A A^{-1}", "A is invertible", "A+B 可逆"),
        ("I", "A A^{-1}", "设 A 可逆", "A 是否可逆"),
        ("A", "A*a/a", "已知 a>0", "已知 b>0"),
        ("A", "A+0/(x-2)*B", "已知 x∈(2,5)", "已知 x∈[2,5]"),
    ],
)
def test_no_new_invertibility_assumption(reference, answer, allowed, forbidden):
    assert _grade(reference, answer, allowed)
    assert not _grade(reference, answer)
    assert not _grade(reference, answer, forbidden)


@pytest.mark.parametrize(
    ("reference", "valid", "invalid"),
    [
        ("A^{-1}", "A^*/det(A)", "A^{-1} Q Q^{-1}"),
        ("(kA)^*", "k^{n-1} A^*", "k^n A^*"),
        ("A^n", "A^{n-1} A", "A^{1-n} A^{n-1} A^n"),
        ("A", "A*n/n", "A*(n-2)/(n-2)"),
        ("A^*/det(A)", "A^{-1}", "A^{-1} Q^{-1} Q"),
        ("(AB)^{-1}", "B^{-1} A^{-1}", "A^{-1} B^{-1}"),
        ("A^{-2}", "A^{-1}A^{-1}", "A^{-1}*B^{-1}"),
        ("(A^T B^{-1} C)^{-1}", "C^{-1} B (A^T)^{-1}", "C^{-1} B A^{-1}"),
        ("A^*/det(A)", "A^* / det(A)", "A^* / det(B)"),
        ("A+B", "I(A+B)", "(A+B)(A+B)^{-1}(A+B)"),
        ("A", "A/2+A/2", "A+0/det(B)*B"),
        ("A/a", "2*A/(2*a)", "A/a+0/b*A"),
        ("A", "A*(x^2+1)/(x^2+1)", "A*(x^2-1)/(x^2-1)"),
    ],
)
def test_original_denominators_and_invertible_products(reference, valid, invalid):
    assert _grade(reference, valid)
    assert not _grade(reference, invalid)
