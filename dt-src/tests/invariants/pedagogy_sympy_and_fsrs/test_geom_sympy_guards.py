"""Fail closed before evaluating an untrusted diagram formula."""

from __future__ import annotations

import time

import pytest


@pytest.fixture(scope="module")
def geom():
    from deeptutor.learning.atlas.kit_v2 import geom_sympy_verifier

    return geom_sympy_verifier


@pytest.mark.parametrize(
    "raw",
    [
        "9**9**9",
        "pow(9, pow(9,9))",
        "2**(10**6)",
        "2**10000000",
        "pow(2, 100000000)",
        "1e999",
        "1e-9999999",
        "9" * 330,
        "True",
        "sqrt(4, 1)",
        "x.__class__",
        "foo(x)",
        "sin(x=1)",
        "Function(x)",
        "Symbol(1)",
        "2 # 注释",
        "1+中文",
        r"\frac{1}{2",
        "(" * 64 + "1" + ")" * 64,
        "(" * 10000 + "1" + ")" * 10000,
        "x+" * 50000 + "x",
        "-" * 120 + "1",
    ],
)
def test_geom_rejects_unsafe_syntax_before_sympy(geom, raw):
    start = time.monotonic()
    with pytest.raises(ValueError):
        geom._assert_safe_math_expr(raw)
    assert time.monotonic() - start < 0.5


@pytest.mark.parametrize(
    "raw",
    [
        "log(0)",
        "1/0",
        "1/(1/0)",
        "0^0",
        "sqrt(-1)",
        "exp(100000)",
        "x%0",
        "x + unknown",
        "a(x)",
        "1+",
    ],
)
def test_undefined_geometry_expressions_never_become_coordinates(geom, raw):
    with pytest.raises(ValueError):
        geom._sympify_expr(raw)


def test_geometry_uses_only_declared_math_and_numeric_parameters(geom):
    import sympy as sp

    x = sp.Symbol("x", real=True)
    assert geom._sympify_expr("a*x^2 + b/2", {"a": 0.5, "b": 4}) == x**2 / 2 + 2
    assert geom._sympify_expr("sin(pi/2)+cos(0)+hypot(3,4)+abs(-2)") == 9
    assert geom._sympify_expr("max(pow(2,3),min(2,4))") == 8
    assert geom._sympify_expr("log(e)+ln(E)+atan2(0,1)") == 2
    assert geom._sympify_expr("sqrt(x^2+1)").subs(x, 0) == 1
    assert geom._sympify_expr("2^(-3)") == sp.Rational(1, 8)
    with pytest.raises(ValueError):
        geom._sympify_expr("a*x", {"a": True})
    with pytest.raises(ValueError):
        geom._sympify_expr("a*x", {"a": float("inf")})


def test_malformed_constraint_returns_diagnostic_and_does_not_mutate_scene(geom):
    scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test.safe_formula",
        "engine": "analytic2d",
        "title_zh": "坐标检验",
        "viewport": {"width": 640, "height": 400, "bounds": [-4, 4, -2, 6]},
        "params": [],
        "nodes": [{"id": "P", "op": "point_free", "x": 1, "y": 0}],
    }

    def verify(fn):
        return geom.verify_and_repair_geom_scene(
            scene, constraints=[{"kind": "fn_root", "fn": fn, "point": "P"}]
        )

    assert verify("x - 1").ok
    bad = verify("1+")
    assert not bad.ok and bad.needs_retry and bad.diagnostics
    assert bad.corrected_payload is None
    assert scene["nodes"][0]["x"] == 1
    assert verify("x - 1").ok


def test_geometry_interpreter_has_a_deadline(geom, monkeypatch):
    ticks = iter([10.0, 20.0])
    monkeypatch.setattr(
        geom, "time", type("Clock", (), {"monotonic": lambda: next(ticks, 20.0)}), raising=False
    )
    with pytest.raises(ValueError, match="time budget"):
        geom._sympify_expr("x+1")


def test_geometry_symbolic_worker_timeout_fails_closed(geom, monkeypatch):
    import subprocess

    calls = []

    def expire(cmd, *, timeout, **kwargs):
        assert 0 < timeout <= 6
        assert "-I" in cmd
        calls.append(cmd)
        raise subprocess.TimeoutExpired(cmd, timeout)

    monkeypatch.setattr(subprocess, "run", expire)
    result = geom.verify_and_repair_geom_scene(
        {"engine": "analytic2d", "nodes": []},
        constraints=[{"kind": "definite_integral", "fn": "sin(x)", "a": 0, "b": 1, "value": 0}],
    )
    assert len(calls) == 1
    assert not result.ok and result.needs_retry and result.corrected_payload is None
    assert result.diagnostics[0]["code"] == "SYMPY_TIMEOUT"
    assert geom._GEOM_WORKERS.acquire(blocking=False)
    try:
        assert geom._GEOM_WORKERS.acquire(blocking=False)
        geom._GEOM_WORKERS.release()
    finally:
        geom._GEOM_WORKERS.release()


def test_geometry_rejects_nonfinite_parameters_and_oversized_powers(geom):
    for raw in ("9**9**9", "pow(9,pow(9,9))", "x**(17+16)", "9**a"):
        with pytest.raises(ValueError):
            geom._sympify_expr(raw, {"a": 10**10})


def test_automatic_names_and_python_parser_never_run(geom, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Expression went through Python/SymPy code evaluation")

    monkeypatch.setattr(geom, "parse_expr", forbidden, raising=False)
    assert geom._sympify_expr("2+3") == 5
