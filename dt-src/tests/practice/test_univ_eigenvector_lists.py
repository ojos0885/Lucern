"""Compare eigenpairs by eigenvalue, multiplicity and independent directions."""

import json

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as u


def _pairs(values):
    return [{"lambda": lam, "v": v} for lam, v in values]


_TRIPLE = [(1, [1, 0, 0]), (1, [0, 1, 0]), (2, [0, 0, 1])]
_A = [[1, 0, 0], [0, 1, 0], [0, 0, 2]]


def _verify(expected, actual, A=None):
    ref = {"kind": "eigenvector_list", "pairs": _pairs(expected)}
    if A is not None:
        ref["A"] = A
    given = {"pairs": _pairs(actual)}
    res = u.verify_linalg_answer(
        json.dumps(ref), json.dumps(given), checker="check_eigen_trace_det"
    )
    return bool(res and res.passed)


@pytest.mark.parametrize("matrix", [_A, None])
@pytest.mark.parametrize(
    ("actual", "ok"),
    [
        (_TRIPLE, True),
        ([(2, [0, 0, -3]), (1, [0, 5, 0]), (1, [9, 0, 0])], True),
        ([(1, [1, 1, 0]), (2, [0, 0, 1]), (1, [1, -1, 0])], True),
        ([(1, [1, 1, 0]), (1, [1, "1+1e-45", 0]), (2, [0, 0, 1])], True),
        ([("1/1", ["1e-50", 0, 0]), ("1.0", [0, -1, 0]), ("4/2", [0, 0, 7])], True),
        ([("sin(t)^2+cos(t)^2", [1, 0, 0]), *_TRIPLE[1:]], True),
        ([(1, [1, 0, 0]), (1, [-3, 0, 0]), (2, [0, 0, 1])], False),
        ([(1, [1, 1, 0]), (1, [2, 2, 0]), (2, [0, 0, 1])], False),
        ([(1, [1, 1, 0]), (1, [2, 2, 1]), (2, [0, 0, 1])], False),
        ([(1, [1, 0, 0]), (2, [0, 1, 0]), (1, [0, 0, 1])], False),
        ([(1, [1, 0, 0]), (1, [0, 1, 0]), (2, [0, 0, 0])], False),
        ([(1, [1, 0, 0]), (1, [0, 1, 0]), (2, [0, 0])], False),
        (_TRIPLE[:2], False),
        (_TRIPLE + [_TRIPLE[0]], False),
        ([("1+0/x", [1, 0, 0]), *_TRIPLE[1:]], False),
        ([("1/0", [1, 0, 0]), *_TRIPLE[1:]], False),
        ([("1+1e-35", [1, 0, 0]), *_TRIPLE[1:]], False),
        ([(1, ["1+0/x", 0, 0]), *_TRIPLE[1:]], False),
        ([(1, ["x", 0, 0]), *_TRIPLE[1:]], False),
    ],
)
def test_independent_eigenspace_representatives(matrix, actual, ok):
    assert _verify(_TRIPLE, actual, matrix) is ok


@pytest.mark.parametrize(
    ("actual", "ok"),
    [
        ([(1, [0, 1, 0])], True),
        ([(1, [1, 2, 0])], True),
        ([(1, [0, 0, 1])], False),
        ([(1, [0, 0, 0])], False),
        ([(1, [1, 0, 0]), (1, [0, 1, 0])], False),
    ],
)
def test_one_requested_example_can_be_any_nonzero_vector_when_matrix_is_known(actual, ok):
    assert _verify(_TRIPLE[:1], actual, _A) is ok


@pytest.mark.parametrize(
    "bad", [{}, None, 0, {"lambda": 1}, {"v": [1, 0]}, {"lambda": "9**9**9", "v": [1, 0]}]
)
def test_malformed_pairs_never_match_by_fallback(bad):
    reference = {"kind": "eigenvector_list", "pairs": [{"lambda": 1, "v": [1, 0]}]}
    result = u.verify_linalg_answer(
        json.dumps(reference), json.dumps({"pairs": [bad]}), checker="check_eigen_trace_det"
    )
    assert result is None or not result.passed


def test_known_matrix_may_only_specify_the_required_eigenvalues():
    reference = {
        "kind": "eigenvector_list",
        "A": _A,
        "pairs": [{"lambda": 1}, {"lambda": 1}, {"lambda": 2}],
    }

    def check(pairs):
        return u.verify_linalg_answer(
            json.dumps(reference),
            json.dumps({"pairs": _pairs(pairs)}),
            checker="check_eigen_trace_det",
        ).passed

    assert check(_TRIPLE)
    assert not check([_TRIPLE[0], _TRIPLE[0], _TRIPLE[2]])


@pytest.mark.parametrize("invalid_A", [[[1, 0], [0, "1/0"]], [[1, 0]], ["wrong"]])
def test_invalid_system_does_not_turn_into_a_matrix_free_comparison(invalid_A):
    expected = [(1, [1, 0])]
    assert not _verify(expected, expected, invalid_A)


def test_oversized_pair_list_rejected_before_component_parsing(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("the pair budget must be checked before parsing vectors")

    monkeypatch.setattr(u, "parse_vector_or_multiset_literal", forbidden)
    assert not _verify(_TRIPLE * 6, _TRIPLE * 6)
