"""A trace or degree depends on the actual matrix order in the question."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _grade(reference, answer, question=""):
    return m.verify_linalg_answer(
        reference, answer, checker="check_noncommutativity", question=question
    ).passed


@pytest.mark.parametrize(
    ("question", "dim"),
    [
        ("A 为 2 阶方阵", 2),
        ("A 为 3 阶方阵", 3),
        ("A 为 4 阶方阵", 4),
        ("A 为二阶方阵", 2),
        ("A 为四阶方阵", 4),
        ("A 为 2×2 方阵", 2),
        (r"A 是一个 \(4\times 4\) 矩阵", 4),
        ("A 为４阶矩阵", 4),
    ],
)
def test_declared_dimension_controls_matrix_operations(question, dim):
    assert _grade("tr(I)", str(dim), question)
    assert not _grade("tr(I)", str(2 if dim == 3 else 3), question)
    assert _grade("tr(A+I)", f"tr(A)+{dim}", question)
    assert _grade("det(2*I)", str(2**dim), question)
    assert _grade("tr(I)A", "n*A", question)
    assert not _grade("tr(I)A", f"{dim + 1}A", question)


@pytest.mark.parametrize(
    "question", ["", "方阵 A", "A 为 n 阶矩阵", "A 是 n 阶方阵，某 3 阶子式非零"]
)
def test_arbitrary_order_cannot_be_inferred_from_a_single_sample(question):
    assert _grade("tr(I)A", "n*A", question)
    assert not _grade("tr(I)A", "3*A", question)
    assert not _grade("det(2*I)", "8", question)


def test_four_by_four_environment_really_has_four_rows():
    import sympy as sp

    envs = m._build_blind_matrix_envs(4, sp, include_singular=True)
    assert envs and {env["A"].rank() for env in envs} == {1, 3, 4}
    assert all(env["n"] == 4 for env in envs)
    assert all(
        v.shape == (4, 4) for env in envs for v in env.values() if isinstance(v, sp.MatrixBase)
    )


@pytest.mark.parametrize("question", ["9" * 5000 + "阶矩阵", "12 阶方阵", "24×24 方阵"])
def test_unsupported_or_oversized_orders_cannot_truncate_to_a_small_order(question):
    assert not _grade("tr(I)", "3", question)
    assert not _grade("tr(I)", "2", question)
