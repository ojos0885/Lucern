"""A finite set of numeric coincidences is not a polynomial identity."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _grade(reference, answer, question=""):
    return m.verify_linalg_answer(
        reference, answer, checker="check_noncommutativity", question=question
    ).passed


@pytest.mark.parametrize(
    "factor",
    [
        "(k-2)*(k-3)*(k-4)*(k-5)",
        "(m-2)*(m-3)*(m-4)*(m-5)",
        "(p-2)*(p-3)*(p-4)*(p-5)",
        "(n-2)*(n-3)*(n-4)",
        "k^4-14*k^3+71*k^2-154*k+120",
        "n^3-9*n^2+26*n-24",
        "*".join(f"(x-{i})" for i in range(6, 16)),
    ],
)
def test_polynomial_that_vanishes_at_sample_values_is_not_identically_zero(factor):
    assert _grade("A", f"A+({factor})*(B*C-B*C)")
    assert not _grade("A", f"A+({factor})*(B*C-C*B)")
    assert not _grade("A", f"A+({factor})*I")


def test_n_is_a_number_only_for_a_declared_dimension():
    rhs = "A+(n-2)*(n-3)*(n-4)*B"
    for n in (2, 3, 4):
        assert _grade("A", rhs, f"A、B 是 {n} 阶方阵")
    assert not _grade("A", rhs, "A、B 是 n 阶方阵")


@pytest.mark.parametrize(
    ("expected", "valid", "wrong"),
    [
        ("(A+B)^2", "A^2+A*B+B*A+B^2", "A^2+2*A*B+B^2"),
        ("(A-B)^2", "A*A+B*B-B*A-A*B", "A^2-2*B*A+B^2"),
        ("(a*A+b*B)^T", "A^T*a+B^T*b", "A^T*b+B^T*a"),
        ("(A*B)^T", "B^T*A^T", "A^T*B^T"),
        ("A*(B*C)", "(A*B)*C", "(B*A)*C"),
        ("(a+b)^2*A", "a^2*A+2*b*A*a+b^2*A", "a^2*A+2*b*A+b^2*A"),
        ("(0.1*A+0.2*A)", "3*A/10", "0.300001*A"),
        ("(A+B)^10", "(A+B)^4*(A+B)^6", "A^10+B^10"),
    ],
)
def test_symbolic_coefficients_and_matrix_word_order(expected, valid, wrong):
    assert _grade(expected, valid)
    assert not _grade(expected, wrong)
