"""Do not let malformed student input become a valid scalar or consume unbounded work."""

from __future__ import annotations

import time

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as stem


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (r"\frac{2^4}{2}", 8),
        ("x^2*(x+1)", sp.Symbol("x", real=True) ** 2 * (sp.Symbol("x", real=True) + 1)),
        (r"\binom{6}{2}", 15),
        (r"\binom{n}{k}", sp.binomial(*sp.symbols("n k", real=True))),
        ("exp(-45)", sp.exp(-45)),
        ("1e-30", sp.Rational(1, 10**30)),
        (r"\sqrt[3]{-8}", -2),
        (r"\sqrt{1+x^2}", sp.sqrt(1 + sp.Symbol("x", real=True) ** 2)),
        ("2sin(pi/2)", 2),
    ],
)
def test_bounded_calc_arithmetic(raw, expected):
    assert stem._parse_calc_sympy(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "0^0",
        "0^(-2)",
        "ln(0)",
        "log(4,1)",
        "log(4,0)",
        "log(4,-1)",
        "tan(pi/2)",
        "1/0",
        "1/(1/0)",
        "1/(x-x)",
        "1/(2-2)",
        "0/(x-x)",
        "1#ignored",
        "1+1#答错了",
        "True",
        "1e400",
        "1e-400",
        "0x10",
        "0b10",
        "0o10",
        "1_000",
        "2**3**4",
        "9**9**9",
        "9^9^9",
        "1e999999",
        "1e-999999",
        "exp(1e8)",
        "binomial(2000,1)",
        "binomial(2000,k)",
        "binomial(n,100000)",
        "exp(2**9)",
        "real_root(2,0)",
        "real_root(2,1/2)",
        "real_root(2,100000)",
        "foo(x)",
        "abc(1)",
        "sqrt(4,2)",
        "sin(x=0)",
        "x.__class__",
        "a[1]",
        "sin(1}",
        "((1+2)",
        r"\frac{1}{}",
        r"\sqrt{1",
        r"\bad{1}",
        "1+中文",
        "1\\\n+1",
        "1\0+1",
        "zoo",
        "nan",
        "Inf",
        "None",
    ],
)
def test_calc_parser_refuses_nonfinite_or_non_math_inputs(raw):
    assert stem._parse_calc_sympy(raw) is None


@pytest.mark.parametrize(
    ("raw", "looks_like"),
    [
        ("1/(1/0)", "0"),
        ("2 # extra", "2"),
        ("0^0", "1"),
        ("1/0", "1/0"),
        ("9**9**9", "9**9**9"),
        ("ln(0)", "ln(0)"),
        ("sqrt(-1)", "sqrt(-1)"),
        (r"\frac{1}{}", r"\frac{1}{}"),
        ("x.__class__", "x.__class__"),
        ("foo(1)", "f*o*o"),
    ],
)
def test_calc_does_not_accept_undefined_subexpressions_or_raw_text(raw, looks_like):
    result = stem.verify_univ_calc_answer(looks_like, raw, checker="check_limit_exact")
    assert result is not None and not result.passed


def test_invalid_scalar_cannot_become_a_valid_matrix_element():
    assert stem.parse_matrix_literal("[[1/(1/0),1]]") is None
    assert stem.parse_matrix_literal("[[1,1/0]]") is None
    assert stem.parse_matrix_literal("[[1,2]]") == sp.Matrix([[1, 2]])


@pytest.mark.parametrize("verify", [stem.verify_linalg_answer, stem.verify_prob_answer])
@pytest.mark.parametrize("raw", ["1/0", "1/(1/0)", "9**9**9", "foo(x)", "nan", "zoo", "2#note"])
def test_other_numeric_graders_reject_undefined_input_on_both_sides(verify, raw):
    assert not verify(raw, raw).passed
    assert not verify("0", raw).passed
    assert verify("2", "1+1").passed


def test_parser_tracks_wall_time(monkeypatch):
    ticks = iter((1.0, 10.0))
    clock = type("Clock", (), {"monotonic": lambda: next(ticks, 10.0)})
    monkeypatch.setattr(stem, "time", clock)
    assert stem._parse_calc_sympy("1+1") is None


@pytest.mark.parametrize(
    "verify", [stem.verify_univ_calc_answer, stem.verify_linalg_answer, stem.verify_prob_answer]
)
def test_all_grading_entry_points_reject_oversized_input_before_normalization(verify, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Oversized input reached normalization")

    monkeypatch.setattr(stem, "normalize_colloquial_math", forbidden)
    huge = "（1＋中文）" * 10000
    result = verify("1", huge)
    assert result is not None and not result.passed
    assert len(str(result.details or {})) < 1000


def test_short_extreme_inputs_fail_fast_and_do_not_break_next_request():
    assert stem._parse_calc_sympy("2") == 2
    started = time.monotonic()
    for raw in (
        "(" * 100000 + "1" + ")" * 100000,
        r"\sqrt{" * 1000 + "1" + "}" * 1000,
        r"\frac{1}{" * 300 + "2" + "}" * 300,
        "-" * 350 + "1",
        "a+" * 400 + "b",
        "x" * 20000,
        "sin " + "pi " * 150 + "(",
        "((x**100)**100)**100",
        "exp(exp(100))",
        "x**(9**9)",
        "9**(9**9)",
        "(9**99)**99",
        "(1+2+3+" * 40 + "x" + ")" * 40,
        "NAN",
        "1e+99999",
        "中文" * 10000,
        "sqrt(3)+恶意",
    ):
        assert stem._parse_calc_sympy(raw) is None, raw[:60]
    assert time.monotonic() - started < 1.0
    assert stem.verify_univ_calc_answer("2", "1+1", checker="check_limit_exact").passed
