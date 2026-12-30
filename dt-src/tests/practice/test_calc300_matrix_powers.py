"""Noncommutative matrix grading must preserve exact powers and dimensions."""

import time

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as stem


@pytest.mark.parametrize(
    ("expected", "ok", "wrong"),
    [
        ("A^2", "A*A", "A^2.5"),
        ("A", "A^1", "A^1.1"),
        ("A^2", "A^{2}", "A^{2.1}"),
        ("A^2", "(A^1)^2", "A^(5/2)"),
        ("A^6", "(A^2)^3", "(A^2)^2"),
        ("A^k", "A^{k}", "A^m"),
        ("A^0", "I", "A^0.1"),
        ("A^(-10)", "(A^(-1))^10", "A^(-1)*0"),
        ("A^(-10)", "A^-10", "A^-1"),
        ("A^2", "A^2.0", "A^2.01"),
        ("A^(-2)", "A^{-2}", "A^2"),
        ("(AB)^T", "B^TA^T", "A^TB^T"),
        ("(AB)^(-1)", "B^(-1)A^(-1)", "A^(-1)B^(-1)"),
    ],
)
def test_symbolic_matrix_powers_are_never_truncated(expected, ok, wrong):
    assert stem.verify_linalg_answer(expected, ok, checker="check_matmul_dims").passed
    assert not stem.verify_linalg_answer(expected, wrong, checker="check_matmul_dims").passed


@pytest.mark.parametrize(
    "raw",
    [
        "A^" + "9" * 350,
        "A^30^30^30",
        "((A^30)^30)^30",
        "A^2.5",
        "A^999999999",
        "A^0.1",
        "A^(-1.9)",
        "A^(9^9)",
        "-" * 500 + "A",
        "A*" * 250 + "B",
    ],
)
def test_excessive_matrix_powers_and_tokens_are_rejected_before_computation(raw):
    start = time.monotonic()
    assert stem._parse_noncomm_matrix_expr(raw) is None
    assert time.monotonic() - start < 0.5


def test_unsupported_power_is_not_reinterpreted_as_scalar_commutativity():
    assert not stem.verify_linalg_answer("A^31*B", "B*A^31").passed
    assert not stem.verify_linalg_answer(
        "A^31*B", "B*A^31", checker="check_noncommutativity"
    ).passed
    assert not stem.verify_linalg_answer("A*B", "B*A", checker="check_noncommutativity").passed
