"""The exact fraction grader must apply the same bounds inside percentages."""

from fractions import Fraction
from time import monotonic

import pytest

from deeptutor.services.practice.stem_verifiers import biology as grader


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (r"2.5\times 10^{1}\%", Fraction(1, 4)),
        (r"\frac{1}{2}\%", Fraction(1, 200)),
        ("-2.5e+1%", Fraction(-1, 4)),
        ("1e30%", Fraction(10**28)),
        ("1e-30%", Fraction(1, 10**32)),
        ("1.25E2", Fraction(125)),
        ("10^30", Fraction(10**30)),
        ("-10^{-30}", Fraction(-1, 10**30)),
        ("25％", Fraction(1, 4)),
        ("−.5%", Fraction(-1, 200)),
        (r"-\dfrac{1}{2}", Fraction(-1, 2)),
        (r"\tfrac{-1}{2}", Fraction(-1, 2)),
        (r"\frac{1}{-2}", Fraction(-1, 2)),
        (r"$-\frac{-1}{2}$", Fraction(1, 2)),
        ("1/-2", Fraction(-1, 2)),
        ("1.5/3", Fraction(1, 2)),
        ("10 × 10^-1", Fraction(1)),
        ("1e1/2", None),
        ("1.00 cm", Fraction(1)),
    ],
)
def test_exact_fraction_literal(raw, expected):
    assert grader._parse_fraction(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "0e-31%",
        "1e-31%",
        "1e31%",
        "0e+2000%",
        "0e-2000%",
        "1e-31",
        "1e31",
        "1e" + "9" * 4900,
        "10^" + "9" * 4900,
        "1×10^" + "3" * 4900,
        "1" * 1200,
        " " * 5000 + "1",
        "1/0%",
        r"\frac{1}{0}\%",
        "1%%",
        "1_0%",
        "1e%",
        "10^{2",
        "10^2}",
        "2*10^{2",
        "10^{}",
        "1+1",
        "1/2/3",
        "1.000..0",
        "1$2",
        "$12",
        "12$",
        r"1\frac{2}{3}",
        r"\frac{1}{2}3",
        r"\frac{1}{2}{3}",
        r"\unknown{2}",
        r"\frac{1}{-0}",
        "9**9**9%",
        "1E+4.0%",
        "1\x00%",
    ],
    ids=lambda raw: raw[:27],
)
def test_invalid_literal_is_declined_before_fraction_expansion(raw):
    start = monotonic()
    assert grader._parse_fraction_with_unit(raw) == (None, "")
    assert monotonic() - start < 0.5


@pytest.mark.parametrize(
    ("expected", "valid", "invalid"),
    [
        ("1/4", r"25\%", "2.5%"),
        ("0.25", "2.5e1%", "-2.5e1%"),
        ("-0.5", r"\frac{1}{-2}", r"\frac{-1}{-2}"),
        ("10 mm", "1 cm", "1 min"),
        ("1", r"$\frac{-2}{-2}$", "10^{0"),
        ("100", "1e2", "10^2}"),
        ("0", "0e-30%", "0e-31%"),
        ("0.1", "10%", "1_0%"),
        ("12", "1.2e1", "1$2"),
        ("12", "$12$", "1 2"),
        ("12", "$12$", "12$"),
        ("11/2", "5.5", r"1\frac{1}{2}"),
    ],
)
def test_fraction_grading_accepts_only_the_complete_value(expected, valid, invalid):
    assert grader.verify_biology_answer(expected, valid).passed
    assert not grader.verify_biology_answer(expected, invalid).passed


@pytest.mark.parametrize("raw", ["1e" + "9" * 4800, " " * 6000 + "0", "10^" + "9" * 4800])
def test_public_fraction_grader_rejects_long_input_and_recovers(raw):
    start = monotonic()
    result = grader.verify_biology_answer("0", raw)
    assert result is None or not result.passed
    assert monotonic() - start < 1
    assert grader.verify_biology_answer("0", "0%").passed
