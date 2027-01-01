"""Substitution points at reference poles cannot decide an identity."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _grade(reference, answer, question=""):
    return m.verify_linalg_answer(
        reference, answer, checker="check_noncommutativity", question=question
    ).passed


@pytest.mark.parametrize(
    "symbol,offset",
    [(s, k) for s in ("k", "m", "p", "a", "b", "x") for k in (2, 3, 4, 5, 7, 11, 13)],
)
def test_probe_may_not_assume_every_coefficient_value_is_admissible(symbol, offset):
    den = f"({symbol}-{offset})"
    same = f"(2*{symbol}-{2 * offset})"
    assert _grade(f"A/{den}", f"2*A/{same}")
    assert not _grade(f"A/{den}", f"3*A/{same}")
    assert not _grade(f"A/{den}", f"2*A/{same}+0*B/({den}-1)")


def test_identically_zero_denominators_cannot_be_skipped():
    for zero in ("k-k", "det(A-A)", "det(A)-det(A)", "0"):
        assert not _grade(f"A/({zero})", f"A/({zero})")
    assert not _grade("(A-A)^(-1)", "(A-A)^(-1)")


@pytest.mark.parametrize("offset", [2, 3, 4, 5])
def test_synthetic_endpoint_outside_the_proven_domain(offset):
    answer = f"A+0*B/(k-{offset})"
    assert _grade("A", answer, f"已知 k∈({offset},10)")
    assert not _grade("A", answer, f"已知 k∈[{offset},10]")


def test_a_singular_answer_is_not_a_reason_to_change_an_admissible_probe(monkeypatch):
    def forbidden(*args, **kw):
        pytest.fail("Cannot choose another point to rescue an invalid answer")

    monkeypatch.setattr(m, "_move_matrix_probe", forbidden, raising=False)
    assert not _grade("A", "A+0*B/(k-2)")
    assert not _grade("A", "A+(B-B)^(-1)")
