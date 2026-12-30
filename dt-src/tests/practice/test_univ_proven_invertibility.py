"""A basis or a change of coordinates must stay nonsingular for every allowed value."""

import json

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as u

_I = [[1, 0], [0, 1]]
_O = [[0, 0], [0, 0]]


def _verify(kind, rows):
    if kind == "basis":
        ref = {"vectors": _I}
        ans = {"vectors": rows}
    elif kind == "affine_solution_set":
        ref = {"x_p": [0, 0], "basis": _I}
        ans = {"x_p": [0, 0], "basis": rows}
    elif kind == "equiv_transform_pair":
        ref = {"A": _O, "std_form": _O}
        ans = {"P": rows, "Q": _I}
    elif kind == "congruence_pair":
        ref = {"A": _O}
        ans = {"C": rows, "D": _O}
    else:
        ref = {"A": _I}
        ans = {"P": rows, "Lambda": _I}
    result = u.verify_linalg_answer(
        json.dumps({"kind": kind, **ref}), json.dumps(ans), checker="check_rank_and_equiv_form"
    )
    return result is not None and result.passed


@pytest.mark.parametrize(
    "kind", ["basis", "affine_solution_set", "diag_pair", "equiv_transform_pair", "congruence_pair"]
)
@pytest.mark.parametrize(
    ("rows", "ok"),
    [
        ([[1, "sqrt(x)"], [0, 1]], False),
        ([[1, "ln(x^2+1)"], [0, 1]], True),
        (_I, True),
        ([[0, 1], [1, 0]], True),
        ([["1e-50", 0], [0, -1]], True),
        ([[1, "x"], [0, 1]], True),
        ([["x^2+1", 0], [0, 1]], True),
        ([["cos(t)", "-sin(t)"], ["sin(t)", "cos(t)"]], True),
        ([[1, 0], [0, 0]], False),
        ([["x", 0], [0, 1]], False),
        ([[1, 1], [1, "1+x^2"]], False),
        ([[1, 0], [0, "sin(t)"]], False),
        ([["1/x", 0], [0, "x"]], False),
        ([[1, "ln(x)"], [0, 1]], False),
        ([[1, 1], [1, "sin(x)^2+cos(x)^2"]], False),
    ],
)
def test_proven_invertibility(kind, rows, ok):
    assert _verify(kind, rows) is ok


@pytest.mark.parametrize(
    ("coordinate", "ok"),
    [("1", True), ("1e-50", True), ("x^2+1", True), ("x", False), ("1/x", False)],
)
def test_basis_of_a_line_needs_a_nonzero_representative(coordinate, ok):
    ref = {"kind": "basis", "vectors": [[0, 1, 0]]}
    actual = {"vectors": [[0, coordinate, 0]]}
    result = u.verify_linalg_answer(
        json.dumps(ref), json.dumps(actual), checker="check_subspace_affine_equiv"
    )
    assert result is not None and result.passed is ok


@pytest.mark.parametrize(
    ("F", "G", "ok"),
    [
        ([[1, "x"], [0, 1]], [[1, "-x"], [0, 1]], True),
        ([[1, "ln(x)"], [0, 1]], [[1, "-ln(x)"], [0, 1]], False),
        ([["x", 0], [0, 1]], [["1/x", 0], [0, 1]], False),
        ([["1e-45", 0], [0, 1]], [["1e45", 0], [0, 1]], True),
    ],
)
def test_full_rank_factors_cannot_cancel_a_pole(F, G, ok):
    result = u.verify_linalg_answer(
        json.dumps({"kind": "full_rank_decomp", "A": _I}),
        json.dumps({"F": F, "G": G}),
        checker="check_rank_and_equiv_form",
    )
    assert result is not None and result.passed is ok
