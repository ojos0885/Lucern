"""The formula-anatomy sandbox keeps its math whitelist and a hard subprocess deadline."""

from __future__ import annotations

import subprocess
import time

import pytest

from deeptutor.services.formula_anatomy import sympy_sandbox as sandbox


@pytest.mark.parametrize(
    "raw",
    [
        "9" * 330,
        "1e-9999999",
        "9**9**9",
        "x**(10**10)",
        "x**(20+40)",
        "9**Rational(100000000,1)",
        "9**(99999999-2)",
        "(x**50)**50",
        "1/0",
        "0**0",
        "0**-1",
        "1/(1/0)",
        "log(0)",
        "log(5,1)",
        "foo(1)",
        "sin(2,3)",
        "sqrt(2,2)",
        "exp(100000)",
        "diff(x,x,999999)",
        "integrate(x,100000)",
        "diff(x,2)",
        "x # comment",
        "0xff",
        "True",
        "1+中文",
        "x.name",
        "(" * 80 + "1" + ")" * 80,
        "x+" * 50000 + "1",
        "-" * 120 + "1",
    ],
)
def test_formula_preflight_fails_closed(raw):
    accepted, reason = sandbox.validate_formula_ast(raw)
    assert not accepted and reason


@pytest.mark.parametrize(
    "raw",
    [
        "x**(1/2)",
        "(x**2+1)**2",
        "exp(-2*x)",
        "x**(-n)",
        "sqrt(2)/2",
        "diff(sin(x),x,2)",
        "integrate(x,(x,0,2))",
        "log(8,2)",
        "Rational(1,2)",
        "sin(pi/2)",
        "1e-8",
    ],
)
def test_formula_preflight_preserves_safe_forms(raw):
    assert sandbox.validate_formula_ast(raw)[0]


def test_formula_rejects_extreme_latex_before_work_or_subprocess(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Rejected input reached the CAS")

    monkeypatch.setattr(sandbox, "_run_isolated_sympy", unexpected)
    before = time.monotonic()
    for raw in (r"\sqrt{" * 5000 + "1" + "}" * 5000, "(" * 40 + "1" + ")" * 40, "1+" * 20000 + "2"):
        assert sandbox.latex_side_to_python(raw) == ""
        verification, steps = sandbox.verify_formula_with_sympy(raw)
        assert not verification.sympy_verified
        assert not steps
    assert time.monotonic() - before < 1.0


def test_formula_timeout_releases_worker(monkeypatch):
    calls = []

    def expire(command, *, timeout, **kwargs):
        assert timeout == 4.0 and "-I" in command and "-B" in command
        calls.append(command)
        raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(subprocess, "run", expire)
    for _ in range(5):
        result, _ = sandbox.verify_formula_with_sympy("1+1=2")
        assert not result.sympy_verified and result.status == "degraded"
    assert len(calls) == 5


@pytest.mark.parametrize(
    "raw",
    [
        "1/(1/(2-2))=0",
        "1.00000000000000001=1",
        r"\frac{1}{\tan(\pi/2)}=0",
        r"\frac{1}{\log(1-1)}=0",
    ],
)
def test_formula_undefined_or_inexact_is_not_verified(raw):
    result, _ = sandbox.verify_formula_with_sympy(raw)
    assert not result.sympy_verified and result.status != "degraded"


@pytest.mark.parametrize("raw", ["1e-8", "1.2e+5", "2.1E-4", "2e3"])
def test_formula_scientific_mantissa_is_not_a_coefficient_of_e(raw):
    assert sandbox.latex_side_to_python(raw) == raw
    assert sandbox.latex_side_to_python("2e^x") == "2*exp(x)"
    assert sandbox.latex_side_to_python("2x") == "2*x"


@pytest.mark.parametrize("raw", ["foo(x)", "arbitrary(12)", r"\unknown{1}", "2foo(x)"])
def test_unlisted_calls_do_not_turn_into_products(raw):
    assert not sandbox.validate_formula_ast(sandbox.latex_side_to_python(raw))[0]


@pytest.mark.parametrize(
    "raw", ["foo (x)", "fizz   (1)", "(x+1}", "[x+1)", r"\frac{1}{2)", "{x+1)"]
)
def test_formula_bad_grouping_or_unknown_function_does_not_turn_into_a_product(raw):
    assert not sandbox.validate_formula_ast(sandbox.latex_side_to_python(raw))[0]


@pytest.mark.parametrize(
    ("raw", "parsed"),
    [
        ("2e3x", "2e3*x"),
        ("1.5E4(x+1)", "1.5E4*(x+1)"),
        ("2(x+1)", "2*(x+1)"),
        ("x (x+1)", "x*(x+1)"),
    ],
)
def test_formula_numeric_products(raw, parsed):
    assert sandbox.latex_side_to_python(raw) == parsed
    assert sandbox.validate_formula_ast(parsed)[0]


@pytest.mark.parametrize(
    "raw",
    [
        "(1,2)",
        "(x,0,1)*100",
        "1/oo",
        "exp(-oo)",
        "sin((x,y))",
        "integrate(x, (x,(y,z),1))",
        "integrate(x,(x,0,oo-oo))",
        "integrate(x, (pi, 0, 1))",
        "diff(x,pi)",
    ],
)
def test_only_integration_bounds_accept_tuples_and_infinities(raw):
    assert not sandbox.validate_formula_ast(raw)[0]


@pytest.mark.parametrize(
    "raw",
    [
        "integrate(exp(-x),(x,0,oo))",
        "integrate(exp(x),(x,-oo,2))",
        "x**(2+1)",
        "x**(2*3)",
        "x**(4-3)",
        "x**(n+1)",
    ],
)
def test_safe_constant_and_symbolic_powers_and_improper_bounds(raw):
    assert sandbox.validate_formula_ast(raw)[0]
