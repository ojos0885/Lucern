"""Use one work budget for the entire finite set or union of intervals."""

from time import monotonic
from types import SimpleNamespace

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u


@pytest.mark.parametrize(
    ("reader", "raw"),
    [
        (u.parse_interval_set, "[0,1]"),
        (u.parse_interval_set, "x<0 或 x>1"),
        (u.parse_interval_set, "{1,2,3}"),
        (u.parse_number_set, "1,2,3"),
    ],
)
def test_expired_set_budget_declines_completed_children(monkeypatch, reader, raw):
    # Isolate the parent budget. Every endpoint is individually valid.
    ticks = iter(range(2000))
    monkeypatch.setattr(u, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    monkeypatch.setattr(
        u,
        "_parse_checked_scalar",
        lambda s: sp.Integer(int(s)) if s.isdecimal() else (-sp.oo if s.startswith("-") else sp.oo),
    )
    assert reader(raw) is None


@pytest.mark.parametrize(
    "raw",
    [
        "∪".join(f"[a_{i},b_{i}]" for i in range(10)),
        "∩".join(f"(a_{i},b_{i})" for i in range(10)),
        "∪".join("∩".join(["[0,1]"] * 6) for _ in range(8)),
        "∪".join(["{1,2,3,4,5,6,7,8}"] * 12),
    ],
)
def test_set_algebra_is_rejected_before_unbounded_combination(raw, monkeypatch):
    def no_union(*_args, **_kwargs):
        pytest.fail("An oversized family should not reach set reduction")

    monkeypatch.setattr(sp, "Union", no_union)
    start = monotonic()
    assert u.parse_interval_set(raw) is None
    assert monotonic() - start < 1


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("[0,1]∩(0,2)", sp.Interval.Lopen(0, 1)),
        ("[0,1)∪[1,2]", sp.Interval(0, 2)),
        ("x=1 或 x=2", sp.FiniteSet(1, 2)),
        ("[0,1]∪[2,3]", sp.Union(sp.Interval(0, 1), sp.Interval(2, 3))),
        ("x∈ℝ 且 x!=0", sp.Complement(sp.S.Reals, sp.FiniteSet(0))),
        ("∪".join(f"[{i},{i + 1}]" for i in range(16)), sp.Interval(0, 16)),
        ("∪".join("{" + str(i) + "}" for i in range(16)), sp.FiniteSet(*range(16))),
    ],
)
def test_small_exact_sets_remain_supported(raw, expected):
    assert u.parse_interval_set(raw) == expected


def test_finite_set_and_root_vector_field_caps():
    values = list(map(str, range(32)))
    assert u.parse_number_set(",".join(values)) == list(map(sp.Integer, values))
    assert u.parse_number_set(",".join(values + ["32"])) is None
    assert u.parse_interval_set("{" + ",".join(values) + "}") == sp.FiniteSet(*range(32))
    assert u.parse_interval_set("{" + ",".join(values + ["32"]) + "}") is None


@pytest.mark.parametrize("raw", ["1,oo", "x=1 或 x=-oo", r"\{1,\infty\}", "1,0/0", "1,1/0"])
def test_finite_root_lists_never_contain_infinite_or_undefined_values(raw):
    assert u.parse_number_set(raw) is None


def test_infinity_remains_a_valid_open_endpoint():
    assert u.parse_interval_set(r"(-\infty,1]") == sp.Interval(-sp.oo, 1)
    assert u.parse_interval_set(r"[-\infty,1]") is None
