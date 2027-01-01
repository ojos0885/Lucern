"""Matrix arithmetic stays within the guarded grammar, including ignored terms."""

import time

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _grade(reference, answer, question=""):
    return m.verify_linalg_answer(
        reference, answer, checker="check_noncommutativity", question=question
    ).passed


@pytest.mark.parametrize(
    "bad",
    [
        "unknown(1)",
        "sqrt(4)",
        "eval(1)",
        "tan(1)",
        "NaN",
        "nan",
        "inf",
        "zoo",
        r"\notWhitelisted(A)",
        r"\sqrt{4}",
        "0/0",
        "1/0",
        "A^(9**9**9)",
        "A^(" + ("(" * 50) + "1" + (")" * 50) + ")",
        "9" * 96,
        "(" + "9" * 63 + ")^30",
        "x" * 1025,
        "无效输入+1",
        "det(0)",
        "tr(2)",
    ],
)
def test_zero_factor_does_not_authorize_unknown_tokens_or_invalid_arithmetic(bad):
    assert _grade("A", "A+0*det(B)*I")
    assert not _grade("A", f"A+0*({bad})*I")


def test_matrix_ast_cannot_run_behind_an_expired_deadline():
    import sympy as sp

    matrix = sp.eye(2)
    assert m._eval_noncomm_ast(("MAT", "A"), {"A": matrix}, sp) == matrix
    with pytest.raises(ValueError):
        m._eval_noncomm_ast(("MAT", "A"), {"A": matrix}, sp, deadline=0)


@pytest.mark.parametrize(
    "body",
    [
        "(A+B)^(9^9^9)",
        "(" * 1500 + "A" + ")" * 1500,
        "A+" * 1300 + "A",
        "9" * 10000 + "A",
        r"\frac{" * 900 + "A",
    ],
)
def test_malformed_matrix_rejection_and_recovery(body):
    assert _grade("A", "A*I")
    start = time.monotonic()
    assert not _grade("A", body)
    assert time.monotonic() - start < 1
    assert _grade("A", "I*A")
