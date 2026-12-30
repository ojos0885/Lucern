"""A short sum of rational functions can hide a large common denominator."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u


def _sum(count):
    return "+".join(f"1/(x+{n})" for n in range(1, count + 1))


@pytest.mark.parametrize(
    "raw",
    [
        _sum(5),
        _sum(8),
        _sum(12),
        "sin(" + _sum(7) + ")",
        "1/(" + _sum(6) + ")",
        "(1/(x+1)+1/(x+2)+1/(x+3))^3",
        "1/(x+y+1)+1/(x+y+2)+1/(x+y+3)+1/(x+y+4)",
        "1/(x+1)^3+1/(x+2)^4+1/(x+3)^5",
    ],
)
def test_cost_of_clearing_the_denominators_is_bounded_before_algebra(raw, monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("Checking denominator growth must not build the common denominator")

    monkeypatch.setattr(sp, "together", reject)
    monkeypatch.setattr(sp, "expand", reject)
    assert u._parse_calc_sympy(raw) is None


@pytest.mark.parametrize(
    "raw",
    [
        _sum(2),
        _sum(3),
        _sum(4),
        "+".join(["1/(x+1)"] * 12),
        "1/(x+1)^2+1/(x+2)^2",
        "1/(x+1)+3/(x+1)+5/(x+2)",
        "x/(x+1)+x/(x+2)+1",
        "1/2+1/3+1/5+1/7+1/11+1/13",
    ],
)
def test_small_repeated_or_scalar_denominators_remain_available(raw):
    assert u._parse_calc_sympy(raw) is not None
