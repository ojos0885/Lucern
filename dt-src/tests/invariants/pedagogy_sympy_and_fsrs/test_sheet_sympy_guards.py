"""The deck checker must not verify undefined expressions or lose precision."""

from __future__ import annotations

import subprocess
import time

import pytest

from deeptutor.reading import sheet_sympy_check as checker


@pytest.mark.parametrize(
    "expr",
    [
        "1/0",
        "0**0",
        "0**-1",
        "log(0)",
        "log(2, 1)",
        "sqrt(-1)",
        "sin(1, 2)",
        "exp(99999)",
        "1e-999999",
        "1e999999",
        "1 # text",
        "True",
        "0xFF",
        "foo(x)",
        "x.y",
        "9**9**9",
        "x**(1e14/1e14)",
        "(2**100)**100",
        "1+中文",
        "(" * 40 + "1" + ")" * 40,
        "-" * 80 + "2",
        "1+" * 9000 + "1",
    ],
)
def test_deck_preflight_rejects_out_of_budget_or_non_math(expr):
    ok, reason = checker.validate_math_ast(expr)
    assert not ok and reason


@pytest.mark.parametrize(
    "expr",
    ["x**(1/2)", "2**-3", "sqrt(2)/2", "Rational(1, 2)", "log(8,2)", "sin(pi/2)", "(x**2+1)**2"],
)
def test_deck_preflight_accepts_bounded_mathematics(expr):
    assert checker.validate_math_ast(expr)[0]


def test_deck_batch_does_not_verify_invalid_intermediates_or_round_exact_literals():
    pairs = [
        ("1/(1/0)", "0"),
        ("1/(1/(x-x))", "0"),
        ("0**0", "1"),
        ("1/log(0)", "0"),
        ("1/(tan(pi/2))", "0"),
        ("1#note", "1"),
        ("sqrt(-1)**2", "-1"),
        ("1.00000000000000001", "1"),
        ("1.00000000000000001", "1.00000000000000001"),
        ("1e-9", "≈0"),
        ("1e-9", "≈-1e-9"),
        ("2+2", "≈4.07"),
        ("2+2", "4.07"),
        ("sqrt(2)/2", "1/sqrt(2)"),
    ]
    statuses = checker.run_sympy_batch(pairs)
    assert statuses[:7] == ["rejected_unsafe"] * 7
    assert statuses[7:] == [
        "flagged",
        "verified",
        "flagged",
        "flagged",
        "verified",
        "flagged",
        "verified",
    ]


def test_deck_invalid_rows_and_timeout_do_not_poison_other_items(monkeypatch):
    calls = []

    def expire(command, *, timeout, **options):
        assert timeout == 4.0 and "-I" in command
        calls.append(command)
        raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(subprocess, "run", expire)
    for _ in range(3):
        assert checker.run_sympy_batch([(None, "2"), ("2",), ("4", "2+2")]) == [
            "rejected_unsafe",
            "rejected_unsafe",
            "not_applicable",
        ]
    assert len(calls) == 3


def test_deck_latex_input_limits_apply_before_normalization():
    before = time.monotonic()
    for raw in (r"\sqrt{" * 5000 + "1" + "}" * 5000, "1+" * 10000 + "2", "(" * 40 + "1" + ")" * 40):
        assert not checker.normalize_latex_to_python_math(raw)
    assert time.monotonic() - before < 1.0
