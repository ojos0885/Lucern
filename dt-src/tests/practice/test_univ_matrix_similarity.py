"""Counterexample pairs require matrix similarity, including defective repeated roots."""

import json

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_linalg_answer

_I = [[1, 0], [0, 1]]
_D = [[1, 0], [0, 2]]
_J = [[1, 1], [0, 1]]
_N = [[1, 2], [0, 1]]


def _grade(reference, a, b, **ctx):
    return verify_linalg_answer(
        json.dumps({"kind": "counterexample_pair", **reference}),
        json.dumps({"A": a, "B": b}),
        checker="check_three_relations_invariants",
        problem_context=ctx,
    ).passed


@pytest.mark.parametrize(
    ("reference", "a", "b", "ok"),
    [
        ({"A": _I, "B": _D}, _I, _J, True),
        ({"A": _I, "B": _J}, _I, _D, True),
        ({"A": _I, "B": _J}, _I, _I, False),
        ({"A": _I, "B": _J}, _J, _N, False),
        ({"A": _I, "B": _J}, _I, [[1, "1e-75"], [0, 1]], True),
        ({"A": _I, "B": _D}, _J, _N, False),
        ({"A": _I, "B": _D}, _I, [[1, 0], [0, 0]], False),
        ({"A": _I, "B": _D}, _I, [[1, 0, 0], [0, 1, 0], [0, 0, 2]], False),
        ({"A": _I, "B": _D}, _I, [[1, 0], [0, 1], [1, 0]], False),
        ({"A": _J, "B": _N}, _I, _J, False),
        ({"A": _J, "B": _N}, _J, _N, True),
        ({"predicate": "similar_not_congruent"}, _J, _N, True),
        ({"predicate": "similar_not_congruent"}, _I, _J, False),
        ({"predicate": "similar_not_congruent"}, _I, _I, False),
        ({"predicate": "congruent_not_similar"}, _I, _D, True),
        ({"predicate": "congruent_not_similar"}, _I, _J, False),
    ],
)
def test_rank_and_similarity_are_separate_relations(reference, a, b, ok):
    assert _grade(reference, a, b) is ok


def test_rational_similarity_does_not_solve_for_jordan_roots(monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("Use exact polynomial ranks for repeated roots")

    monkeypatch.setattr(sp.MatrixBase, "jordan_form", reject)
    monkeypatch.setattr(sp.MatrixBase, "eigenvals", reject)
    nonsim = {"A": _I, "B": _D}
    assert _grade(nonsim, _I, _J)
    assert not _grade(nonsim, _J, _N)
    assert _grade({"predicate": "similar_not_congruent"}, _J, _N)
    c = [[0, -2], [1, 0]]
    first = sp.diag(sp.Matrix(c), sp.Matrix(c))
    other = first.copy()
    other[0, 2] = 1
    other[1, 3] = 1
    # The two companion matrices have the same irreducible quadratic twice.
    # Only one has a minimal polynomial of degree four.
    assert _grade(
        nonsim,
        [[int(n) for n in row] for row in first.tolist()],
        [[int(n) for n in row] for row in other.tolist()],
    )


def test_explicit_dimension_in_a_construction_task():
    target = {"predicate": "congruent_not_similar"}
    assert _grade(target, _I, _D, n=2)
    assert not _grade(target, _I, _D, n=3)
    assert not _grade(target, _I, _D, shape=[3, 3])
