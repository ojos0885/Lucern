"""Keep the operands of inequalities defined before comparing their residuals."""

import pytest

from deeptutor.services.practice.stem_verifiers import math_school as m


def _grade(reference, answer, subject="h_math", question=""):
    verdict = m.verify_math_school_answer(
        reference, answer, subject_id=subject, checker="check_sign_flip", question=question
    )
    return bool(verdict and verdict.passed)


@pytest.mark.parametrize("subject", ["j_math", "h_math"])
@pytest.mark.parametrize(
    "reference,valid,invalid",
    [
        ("x>1", "2*x>2", "x+0/(x-2)>1"),
        ("x>=1", "1<=x", "x+0/(x-1)>=1"),
        ("x>0", "-x<0", "x+0*log(x-1)>0"),
        ("0<x<5", "10>2*x>0", "0<x+0/(x-3)<5"),
        ("0<x<=5", "5>=x>0", "0<sqrt(x-1)^2+1<=5"),
        ("x<y", "2*y>2*x", "x+0/z<y"),
        ("x<=y", "y>=x", "x<=y+0*acos(x)"),
        ("x>=1", "x-1>=0", "x>1"),
        ("x<=1", "-2*x>=-2", "-2*x<=-2"),
        ("1/x>2", "2/x>4", "1/x>2+0/(x-0.1)"),
        ("(x^2-1)/(x-1)>0", "2*(x^2-1)/(x-1)>0", "x+1>0"),
        ("x>0", "x+0/(x^2+1)>0", "x+0/(x^2-1)>0"),
        ("x>1", "1e-40*x>1e-40", "-1e-40*x>-1e-40"),
        ("x>=1", "x+0.1>=1.1", "x>=1.00000000000000001"),
    ],
)
def test_order_and_strictness_do_not_erase_exclusions(subject, reference, valid, invalid):
    assert _grade(reference, valid, subject)
    assert not _grade(reference, invalid, subject)


@pytest.mark.parametrize(
    "reference,answer",
    [
        ("x>0", "x+0/(x-2)>0"),
        ("x+0/(x-2)>0", "x>0"),
        ("x>0", "x+0*log(2-x)>0"),
    ],
)
def test_only_a_declared_open_endpoint_removes_the_restriction(reference, answer):
    assert _grade(reference, answer, question="已知 x∈(0,2)")
    assert not _grade(reference, answer, question="已知 x∈(0,2]")
    assert not _grade(reference, answer, question="已知 t∈(0,2)")


@pytest.mark.parametrize("text", [",".join(["x>0"] * 65), "<".join(["x"] * 66)])
def test_inequality_atom_budget_is_checked_before_sympy(monkeypatch, text):
    assert m._parse_inequality_atoms("0<x<2") is not None

    def forbidden(*args, **kw):
        pytest.fail("unbounded inequality reached the symbolic parser")

    monkeypatch.setattr(m, "_parse_safe_sympy", forbidden)
    assert m._parse_inequality_atoms(text) is None


@pytest.mark.parametrize("answer", ["x>0,,x<2", "x>0,x<2,", ",x>0,x<2", "x>0且且x<2"])
def test_missing_inequality_clauses_are_not_ignored(answer):
    assert _grade("0<x<2", "x>0且x<2")
    assert not _grade("0<x<2", answer)


@pytest.mark.parametrize(
    "ref,good,bad",
    [
        ("x < -2 或 x > 1", "1<x 或 -2>x", "x < -2 且 x > 1"),
        ("x<1或x>3", "x>3 or x<1", "x<1或x>=3"),
        ("-1<x<0或x>=1", "x>=1 ∨ 0>x>-1", "x>=1或-1<x<=0"),
        ("x<0 或 x>2", r"2*x>4 \lor -x>0", "x<0或x>2或x>3"),
        ("x<0或x>2", r"4<2*x \vee x<0", "x<0或x>2或"),
        ("x<0或x>2", "x<0或x>2", "x<0或x+0/(x-4)>2"),
        ("1/x<0或x>2", "2/x<0或2*x>4", "x<0或x>2"),
        ("x<-1或x>1", "-x>1或x>1", "x<-1或或x>1"),
    ],
)
def test_inequality_disjunctions_match_whole_branches(ref, good, bad):
    def check(ans):
        result = m.verify_math_school_answer(
            ref, ans, subject_id="j_math", checker="check_ineq_system"
        )
        return bool(result and result.passed)

    assert check(good)
    assert not check(bad)


def test_disjunction_limits_apply_before_cartesian_comparison():
    for raw in ("或".join(f"x>{i}" for i in range(33)), "或".join("0<x<2<3" for _ in range(24))):
        result = m.verify_math_school_answer(
            raw, raw, subject_id="j_math", checker="check_ineq_system"
        )
        assert not result or not result.passed


def test_positive_rational_multiples_avoid_an_expensive_general_simplification(monkeypatch):
    import sympy as sp

    x, y = sp.symbols("x y", real=True)

    def atom(hi, lo, strict=True):
        return (hi - lo, strict, hi, lo)

    pairs = [
        (atom(x, 1), atom(2 * x, 2)),
        (atom(x, 1), atom(x / 4, sp.Rational(1, 4))),
        (atom(y, 2 * x, False), atom(2 * y, 4 * x, False)),
        (atom(1, x), atom(1, x)),
    ]

    def expensive(*args, **kwargs):
        pytest.fail("Affine inequalities should not use a general simplifier")

    with monkeypatch.context() as scope:
        scope.setattr(m, "_simplify_checked", expensive)
        for a, b in pairs:
            assert m._inequality_atoms_equiv(a, b)
        assert not m._inequality_atoms_equiv(atom(x, 1), atom(-x, -1))
        assert not m._inequality_atoms_equiv(atom(-2, x), atom(x, 1))
        assert not m._inequality_atoms_equiv(atom(y, 2 * x), atom(y, 3 * x))
    assert not m._inequality_atoms_equiv(atom(x, 1), atom(2 * x, 2, False))
