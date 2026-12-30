"""Missing or invalid coordinates must never become an implicit zero vector."""

import json

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u


def _verify(reference, answer):
    result = u.verify_linalg_answer(
        json.dumps(reference), json.dumps(answer), checker="check_subspace_affine_equiv"
    )
    return result is not None and result.passed


@pytest.mark.parametrize("kind", ["affine_subspace", "affine_solution_set", "solution_set"])
@pytest.mark.parametrize(
    ("given", "ok"),
    [
        ({}, True),
        ({"x_p": [0, 0]}, True),
        ({"particular": ["0.0", "1-1"]}, True),
        ({"x_p": [0]}, False),
        ({"x_p": [0, 0, 0]}, False),
        ({"x_p": []}, False),
        ({"x_p": None}, True),
        ({"x_p": [0, "1/0"]}, False),
        ({"x_p": [0, "0^0"]}, False),
        ({"x_p": [0, "0/x"]}, False),
        ({"x_p": [0, "9**9**9"]}, False),
        ({"x_p": [0, "unknown(1)"]}, False),
        ({"x_p": [[0, 1], [0, 1]]}, False),
        ({"x_p": "not a vector"}, False),
        ({"x_p": [1, 0]}, False),
        ({"x_p": [0, 0], "particular": [1, 0]}, False),
        ({"x_p": [0, 0], "particular": [0, 0]}, True),
    ],
)
def test_affine_invalid_particular_is_not_the_default(kind, given, ok):
    reference = {"kind": kind, "A": [[1, 0]], "b": [0], "x_p": [0, 0], "basis": [[0, 1]]}
    assert _verify(reference, {**given, "basis": [[0, 2]]}) is ok


@pytest.mark.parametrize(
    ("given", "ok"),
    [
        ({"basis": [[1, 1]]}, True),
        ({"basis": [[-2, -2]]}, True),
        ({"basis": [["1e-50", "1e-50"]]}, True),
        ({"basis": [[1, 2]]}, False),
        ({"basis": [[0, 0]]}, False),
        ({"basis": [[0, "0/x"]]}, False),
        ({"basis": [[1, 1], [2, 2]]}, False),
        ({"basis": [[1, 1, 1]]}, False),
        ({"basis": [[1]]}, False),
        ({"basis": None}, False),
        ({"basis": ["x"]}, False),
        ({"basis": [[1, 1]], "vectors": [[1, 2]]}, False),
    ],
)
def test_basis_scaling_and_shape(given, ok):
    assert _verify({"kind": "basis", "basis": [[1, 1]]}, given) is ok


@pytest.mark.parametrize(
    ("given", "ok"),
    [
        ({"x_p": [1, 2], "basis": [[-1, 1]]}, True),
        ({"x_p": [5, -2], "basis": [[1, -1]]}, True),
        ({"x_p": [2, 1], "basis": [[-1, 1]]}, True),
        ({"x_p": [1, 2], "basis": [[1, 1]]}, False),
        ({"x_p": [1, 1], "basis": [[-1, 1]]}, False),
        ({"x_p": [1, 2], "basis": []}, False),
        ({"basis": [[1, -1]]}, False),
        ({"x_p": None, "basis": [[1, -1]]}, False),
        ({"x_p": ["1/0", 2], "basis": [[-1, 1]]}, False),
    ],
)
def test_nonhomogeneous_shift_within_the_span(given, ok):
    assert _verify({"kind": "solution_set", "x_p": [1, 2], "basis": [[-1, 1]]}, given) is ok


@pytest.mark.parametrize("key", ["x_p", "basis", "b", "A"])
def test_corrupt_reference_data_is_not_silently_ignored(key):
    reference = {"kind": "solution_set", "x_p": [0, 0], "A": [[1, 0]], "b": [0], "basis": [[0, 1]]}
    reference[key] = [["1/0", 0]] if key in {"A", "basis"} else ["1/0"]
    assert not _verify(reference, {"x_p": [0, 0], "basis": [[0, 1]]})


@pytest.mark.parametrize(
    ("provided", "ok"),
    [
        ({"vectors": [[1, 1]], "basis": [[1, 2]]}, False),
        ({"vectors": [[1, 1]], "basis": [[1, 1]]}, True),
        ({"vectors": [[1, 1]], "basis": [["1.0", "2/2"]]}, True),
        ({"vectors": [[1, 1]], "basis": None}, False),
        ({"vectors": [[1, 1]], "basis": [[1, "0/0"]]}, False),
        ({"vectors": [[1, 1]], "basis": [[1, 1], [1, 2]]}, False),
    ],
)
def test_duplicated_basis_aliases_must_agree(provided, ok):
    assert _verify({"kind": "basis", "vectors": [[1, 1]]}, provided) is ok


@pytest.mark.parametrize(
    ("given", "ok"),
    [
        ({"x_p": [0, 0], "particular": [[0], ["1-1"]]}, True),
        ({"x_p": [0, 0], "particular": [0, "1/0"]}, False),
        ({"x_p": [0, 0], "particular": [0]}, False),
        ({"x_p": [0, 0], "particular": [1, 0]}, False),
        ({"x_p": [0, "0/x"]}, False),
        ({"particular": None}, False),
    ],
)
def test_unique_zero_solution_aliases(given, ok):
    assert _verify({"kind": "solution_set", "x_p": [0, 0], "basis": []}, given) is ok


@pytest.mark.parametrize(
    ("given", "ok"),
    [
        ({}, False),
        ({"anything": [0, 0]}, False),
        ({"x_p": [0, 0]}, True),
        ({"x_p": [0, 0], "basis": []}, True),
        ({"x_p": None, "basis": []}, True),
    ],
)
def test_empty_json_does_not_prove_a_unique_zero_solution(given, ok):
    assert _verify({"kind": "solution_set", "x_p": [0, 0], "basis": []}, given) is ok
