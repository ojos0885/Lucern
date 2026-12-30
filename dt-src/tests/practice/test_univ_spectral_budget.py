"""Dense algebraic entries can make even a small characteristic polynomial impractical."""

import json
import time

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u


def _dense(n):
    primes = list(sp.primerange(1, 401))
    return [[f"sqrt({primes[max(i, j) * n + min(i, j)]})" for j in range(n)] for i in range(n)]


def _literal(rows):
    return "[" + ",".join("[" + ",".join(map(str, row)) + "]" for row in rows) + "]"


def _construct(rows, roots, defective=False):
    return u.verify_linalg_answer(
        "构造矩阵",
        _literal(rows),
        checker="check_diagonalizable",
        problem_context={"target_eigenvalues": roots, "require_non_diagonalizable": defective},
    )


@pytest.mark.parametrize("dimension", [4, 5, 6, 8])
@pytest.mark.parametrize("mode", ["spectrum", "inertia", "similarity", "relation"])
def test_dense_radicals_do_not_enter_characteristic_polynomials(monkeypatch, dimension, mode):
    rows = _dense(dimension)
    mat = u.parse_matrix_literal(_literal(rows))
    assert mat is not None

    def forbidden(*args, **kwargs):
        pytest.fail("dense radicals must be rejected before characteristic expansion")

    monkeypatch.setattr(sp.MatrixBase, "charpoly", forbidden)
    start = time.monotonic()
    if mode == "spectrum":
        assert not _construct(rows, [1] * dimension).passed
    elif mode == "inertia":
        assert u._symmetric_inertia(mat) is None
    elif mode == "similarity":
        assert u._matrices_similar(mat, sp.eye(dimension)) is None
    else:
        expected = json.dumps({"kind": "counterexample_pair", "predicate": "congruent_not_similar"})
        answer = json.dumps({"A": rows, "B": sp.eye(dimension).tolist()}, default=str)
        assert not u.verify_linalg_answer(
            expected, answer, checker="check_three_relations_invariants"
        ).passed
    assert time.monotonic() - start < 1.0


def test_literal_equality_does_not_need_any_spectrum():
    raw = _literal(_dense(5))
    assert u.verify_linalg_answer(raw, raw, checker="check_matmul_dims").passed


def test_rational_and_simple_algebraic_examples_still_work():
    m = sp.eye(8)
    m[0, 1] = sp.Rational(1, 10**60)
    assert _construct(m.tolist(), [1] * 8, True).passed
    assert not _construct(m.tolist(), [1] * 8).passed
    assert _construct([[0, 2], [1, 0]], ["sqrt(2)", "-sqrt(2)"]).passed
    assert not _construct([[0, 2], [1, 0]], ["sqrt(2)", "0"]).passed


def test_diagonal_radicals_use_entry_comparisons(monkeypatch):
    roots = [f"sqrt({p})" for p in (2, 3, 5, 7, 11, 13, 17, 19)]
    rows = [[x if i == j else 0 for j in range(len(roots))] for i, x in enumerate(roots)]
    mat = u.parse_matrix_literal(_literal(rows))

    def forbidden(*args, **kwargs):
        pytest.fail("a diagonal matrix already gives the roots")

    monkeypatch.setattr(sp.MatrixBase, "charpoly", forbidden)
    assert _construct(rows, roots[::-1]).passed
    assert not _construct(rows, roots, True).passed
    assert u._symmetric_inertia(mat) == (8, 0, 0)
    assert u._matrices_similar(mat, mat[::-1, ::-1]) is True
