"""Match prescribed spectra and geometric multiplicities with bounded matrix arithmetic."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_linalg_answer


def _construct(matrix, roots, defective):
    ctx = {"target_eigenvalues": roots, "require_non_diagonalizable": defective}
    return verify_linalg_answer(
        "构造一个矩阵", matrix, checker="check_diagonalizable", problem_context=ctx
    )


@pytest.mark.parametrize(
    ("matrix", "roots", "defective", "valid"),
    [
        ("[[1,1],[0,1]]", [1, 1], True, True),
        ("[[1,1],[0,1]]", {"1": 2}, False, False),
        ("[[1,1e-60],[0,1]]", {"1.0": "2"}, True, True),
        ("[[1,0],[0,1]]", [1, 1], False, True),
        ("[[1,0],[0,1]]", [1, 1], True, False),
        ("[[1,1],[0,2]]", [1, 2], True, False),
        ("[[1,1],[0,2]]", [2, 1], False, True),
        ("[[1,1],[0,2]]", {"1": 2}, False, False),
        ("[[1,1],[0,2]]", [1, 2, 2], False, False),
        ("[[1,0],[0,1]]", {"1": 1, "1.0": 1}, False, True),
        ("[[1,0],[0,1]]", {"1": 2, "1.0": 2}, False, False),
        ("[[0,2],[1,0]]", ["sqrt(2)", "-sqrt(2)"], False, True),
        ("[[0,2],[1,0]]", ["sqrt(2)", "sqrt(2)"], False, False),
        ("[[1,0,0],[0,1,0],[0,0,2]]", [1, 1, 2], False, True),
        ("[[1,0,0],[0,1,1],[0,0,1]]", [1, 1, 1], True, True),
        ("[[1,0,0],[0,1,1],[0,0,1]]", [1, 1, 2], True, False),
        ("[[1,2,3],[4,5,6]]", [1, 2], False, False),
        ("[[1,0],[0,1]]", {"1": 2.5}, False, False),
        ("[[1,0],[0,1]]", {"1": "2.5"}, False, False),
        ("[[1,0],[0,1]]", {"1": None}, False, False),
        ("[[1,0],[0,1]]", {"1": {}}, False, False),
        ("[[1,0],[0,1]]", {"1": "9999999999999999999999"}, False, False),
        ("[[1,0],[0,1]]", ["1+0/x", 1], False, False),
        ("[[1,0],[0,1]]", ["1/0", 1], False, False),
        ("[[1,0],[0,1]]", ["9**9**9", 1], False, False),
    ],
)
def test_eigenvalue_construction(matrix, roots, defective, valid):
    result = _construct(matrix, roots, defective)
    assert result is not None and result.passed is valid


def test_check_given_roots_without_solving_for_roots(monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("Given eigenvalues can be checked without a general eigensolver")

    monkeypatch.setattr(sp.MatrixBase, "eigenvals", reject)
    monkeypatch.setattr(sp.MatrixBase, "is_diagonalizable", reject)
    assert _construct("[[0,2],[1,0]]", ["sqrt(2)", "-sqrt(2)"], False).passed
    assert not _construct("[[1,0],[0,1]]", [1], False).passed
