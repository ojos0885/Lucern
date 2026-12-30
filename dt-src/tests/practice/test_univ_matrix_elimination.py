"""Bound costly matrix operations before sending user-supplied columns to SymPy."""

import json

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u


def _verify(reference, submitted):
    res = u.verify_linalg_answer(
        json.dumps(reference), json.dumps(submitted), checker="check_rank_and_equiv_form"
    )
    return bool(res and res.passed)


def _identity(n):
    return [[int(i == j) for i in range(n)] for j in range(n)]


def _problem(kind, n, given):
    eye = _identity(n)
    if kind in ("basis", "vector_set", "orthonormal_basis"):
        return {"vectors": eye}, {"vectors": given}
    if kind == "affine_solution_set":
        return {"basis": eye, "x_p": [0] * n}, {"basis": given, "x_p": [0] * n}
    if kind == "full_rank_decomp":
        return {"A": eye}, {"F": given, "G": eye}
    if kind == "diag_pair":
        return {"A": eye}, {"P": given, "Lambda": eye}
    if kind == "orthog_diag_pair":
        return {"A": eye}, {"Q": given, "Lambda": eye}
    if kind == "congruence_pair":
        return {"A": eye}, {"C": given, "D": eye}
    assert kind == "equiv_transform_pair"
    return {"A": eye, "std_form": eye}, {"P": given, "Q": eye}


_KINDS = [
    "basis",
    "vector_set",
    "orthonormal_basis",
    "affine_solution_set",
    "full_rank_decomp",
    "diag_pair",
    "orthog_diag_pair",
    "congruence_pair",
    "equiv_transform_pair",
]


@pytest.mark.parametrize("kind", _KINDS)
def test_dense_radicals_stop_before_high_cost_operations(kind, monkeypatch):
    n = 5
    primes = list(sp.primerange(1, 201))
    ref, ans = _problem(
        kind, n, [[f"sqrt({primes[n * i + j]})" for j in range(n)] for i in range(n)]
    )

    def reject(*args, **kwargs):
        pytest.fail("unbounded elimination of algebraic entries")

    for method in ("rank", "det", "inv", "multiply"):
        monkeypatch.setattr(sp.MatrixBase, method, reject)
    assert not _verify({"kind": kind, **ref}, ans)


@pytest.mark.parametrize("kind", _KINDS)
def test_simple_high_dimensional_inputs_still_work(kind):
    ref, ans = _problem(kind, 8, _identity(8))
    assert _verify({"kind": kind, **ref}, ans)
    wrong = _identity(8)
    wrong[-1] = wrong[0]
    _, ans = _problem(kind, 8, wrong)
    assert not _verify({"kind": kind, **ref}, ans)


@pytest.mark.parametrize("kind", ["basis", "orthonormal_basis", "affine_solution_set"])
@pytest.mark.parametrize("count", [17, 120])
def test_too_many_columns_are_rejected_before_matrix_construction(kind, count, monkeypatch):
    ref, ans = _problem(kind, 2, [[1, 0]] * count)
    original = u.parse_vector_or_multiset_literal
    calls = 0

    def count_parse(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls > 6:
            pytest.fail("excess columns should have been rejected before parsing")
        return original(*args, **kwargs)

    monkeypatch.setattr(u, "parse_vector_or_multiset_literal", count_parse)
    assert not _verify({"kind": kind, **ref}, ans)
