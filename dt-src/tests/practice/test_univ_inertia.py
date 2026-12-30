"""Real congruence depends on exact inertia, including arbitrarily small entries."""

import json

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_linalg_answer

_ID = [[1, 0], [0, 1]]
_TEMPLATE = json.dumps(
    {
        "kind": "counterexample_pair",
        "predicate": "congruent_not_similar",
        "A": _ID,
        "B": [[1, 0], [0, 2]],
    }
)


def _check(a, b):
    return verify_linalg_answer(
        _TEMPLATE, json.dumps({"A": a, "B": b}), checker="check_three_relations_invariants"
    ).passed


@pytest.mark.parametrize(
    ("a", "b", "valid"),
    [
        ([["1e-40", 0], [0, 1]], [["-1e-40", 0], [0, 1]], False),
        ([["1e-40", 0], [0, 1]], [[0, 0], [0, 1]], False),
        ([["-1e-45", 0], [0, 1]], [[0, 0], [0, 1]], False),
        ([["1e-50", 0], [0, 1]], _ID, True),
        ([["-1e-40", 0], [0, 1]], [[-1, 0], [0, 1]], True),
        ([[1, 1], [1, "1+1e-32"]], _ID, True),
        ([[1, 1], [1, "1-1e-32"]], _ID, False),
        ([[1, 1], [1, "1-1e-32"]], [[1, 1], [1, "1+1e-32"]], False),
        ([[0, "1e-100"], ["1e-100", 0]], [[-1, 0], [0, 1]], True),
        ([[0, "1e-40"], ["1e-40", 0]], [[0, 0], [0, 0]], False),
        ([[0, 1], [1, 0]], [[1, 0], [0, -1]], False),
        ([[0, 1], [1, 0]], [[1, 0], [0, -2]], True),
        ([[0, 1], [0, 0]], _ID, False),
        ([[1, 0, 0], [0, 0, 0], [0, 0, -1]], [[0, 2, 0], [2, 0, 0], [0, 0, 0]], True),
        ([[1, 0, 0], [0, 0, 0], [0, 0, -1]], [[0, 0, 0], [0, 0, 0], [0, 0, -1]], False),
        ([["sqrt(2)", 0], [0, "sqrt(3)"]], _ID, True),
    ],
)
def test_congruence_never_rounds_a_pivot_to_zero(a, b, valid):
    assert _check(a, b) is valid


def test_symmetric_inertia_does_not_require_solving_a_characteristic_equation(monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail(
            "Inertia of a real symmetric matrix needs only the signs of the polynomial coefficients"
        )

    monkeypatch.setattr(sp.MatrixBase, "eigenvals", reject)
    assert _check([[1, 1], [1, 2]], _ID)
    assert not _check([[1, 2], [2, 3]], _ID)
