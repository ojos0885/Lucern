"""Avoid materializing large integers through symbolic log and power transformations."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u


@pytest.mark.parametrize(
    ("reference", "student", "ok"),
    [
        ("0", "1000000*ln(2)", False),
        ("1", "1/(ln(2)+1e-60)", False),
        ("1", "ln(2)+1e-60", False),
        ("x", "x+1e-60*ln(2)", False),
        ("1000000*ln(2)+1", "2+1000000*ln(2)", False),
        ("1e-60*ln(2)", "0.5e-60*ln(4)", True),
        ("1000000*ln(2)", "500000*ln(4)", True),
        ("1.12345*ln(2)", "2.2469*ln(2)/2", True),
        ("1.12345*ln(2)", "2.2469*ln(2)/3", False),
        ("ln(6)", "ln(2)+ln(3)", True),
        ("1/(ln(2)+ln(3)-ln(6)+1e-60)", "1e60", True),
    ],
)
def test_logarithms_with_large_integer_coefficients_never_reach_generic_logcombine(
    monkeypatch, reference, student, ok
):
    original = sp.simplify

    def protect(expr, *args, **kwargs):
        if (
            isinstance(expr, sp.Basic)
            and expr.has(sp.log)
            and any(abs(r.p) > 4096 or r.q > 4096 for r in expr.atoms(sp.Rational))
        ):
            pytest.fail("Oversized logarithm coefficient reached general-purpose simplification")
        return original(expr, *args, **kwargs)

    monkeypatch.setattr(sp, "simplify", protect)
    assert u.verify_univ_calc_answer(reference, student).passed is ok


@pytest.mark.parametrize(
    "formula",
    [
        "exp(5000*ln(2)+x)",
        "exp(x-5000*ln(2))",
        "e^(5000*ln(3)+t)",
        "2^(x+5000)",
        "3^(x-5000)",
        "exp(5000+x)",
    ],
)
def test_oversized_power_offsets_are_checked_before_parent_evaluation(formula):
    assert u._parse_calc_sympy(formula) is None


@pytest.mark.parametrize(
    "formula",
    [
        "2^(x+10)",
        "exp(2*ln(2)+x)",
        "e^(x-1)",
        "x^(n+1)",
        "exp(5*x)",
        "ln(1e-60)",
    ],
)
def test_normal_decimal_and_symbolic_powers_remain_available(formula):
    assert u._parse_calc_sympy(formula) is not None


@pytest.mark.parametrize(
    "formula",
    [
        "exp(5000*ln(1025/1024))",
        "exp(x*5000*ln(2))",
        "exp(x+5000*ln(1025/1024))",
        "exp(1000*ln(1048577/1048576))",
    ],
)
def test_logarithm_offset_is_checked_before_expanding_a_power(formula, monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("A small numeric exponent can still require enormous integer powers")

    monkeypatch.setattr(sp, "exp", reject)
    assert u._parse_calc_sympy(formula) is None
