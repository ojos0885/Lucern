"""Symbolic physics keeps the same logarithm and exponent safeguards as calculus."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import physics as phys


@pytest.mark.parametrize(
    "formula",
    [
        "1/(ln(2)+ln(3)-ln(6))",
        "1/(sin(1)**2+cos(1)**2-1)",
        "0/(ln(2)+ln(3)-ln(6))",
        "ln(ln(2)+ln(3)-ln(6))",
        "log(2,1+ln(2)+ln(3)-ln(6))",
        "(ln(2)+ln(3)-ln(6))**0",
        "exp(5000+x)",
        "exp(x-5000)",
        "exp(5000*ln(1025/1024)+x)",
    ],
)
def test_physics_scalar_guard_precedes_zero_multiplication(formula):
    for expression in (formula, "1+0*(" + formula + ")"):
        assert phys._parse_phys_ast_sympy(expression) is None


@pytest.mark.parametrize(
    ("given", "answer", "ok"),
    [
        ("1", "1000000*ln(2)", False),
        ("F", "F+0*(1/(ln(2)+ln(3)-ln(6)))", False),
        ("F", "F+ln(2)+ln(3)-ln(6)", True),
        ("F", "F+0*(1/(sin(1)^2+cos(1)^2-1))", False),
        ("F", "F+1e-60*ln(2)", False),
        ("1000000*ln(2)", "500000*ln(4)", True),
        ("F=1000000*ln(2)", "2*F=1000000*ln(4)", True),
        ("F=1000000*ln(2)", "F=1000000*ln(4)", False),
        ("F", "F+0*exp(5000+x)", False),
        ("exp(-x)", "1/exp(x)", True),
    ],
)
def test_physics_log_arithmetic_has_no_unsafe_simplification(monkeypatch, given, answer, ok):
    original = sp.simplify

    def protected(expr, *args, **kwargs):
        if (
            isinstance(expr, sp.Basic)
            and expr.has(sp.log)
            and any(abs(r.p) > 4096 or r.q > 4096 for r in expr.atoms(sp.Rational))
        ):
            pytest.fail("Unbounded log combination in physics comparison")
        return original(expr, *args, **kwargs)

    monkeypatch.setattr(sp, "simplify", protected)
    assert phys.verify_physics_answer(given, answer, checker="check_symbolic_formula").passed is ok
