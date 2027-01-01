"""Guard numeric domains in displayed Calc300 formulas after the answer simplified away."""

from fractions import Fraction
import random

import pytest

from deeptutor.services.practice.calc_drill import DEFAULT_UGLY_FILTER as clean


@pytest.mark.parametrize(
    ("bad", "good"),
    [
        (r"\log_1(x)", r"\log_2(x)"),
        (r"\log_{\frac{3}{3}}(2)", r"\log_{\frac{1}{3}}(2)"),
        (r"\log_2(-0)", r"\log_2(-x)"),
        (r"\log_{2}\left|0\right|", r"\log_{2}\left|-3\right|"),
        (r"\frac\pi0", r"\frac\pi2"),
        (r"\dfrac{\sqrt{2}}0", r"\dfrac{\sqrt{2}}3"),
        (r"\frac{x}{|0|}", r"\frac{x}{|-2|}"),
        (r"\sqrt[02]{-4}", r"\sqrt[03]{-4}"),
        (r"\sqrt{-\dfrac{.01}{1.}}", r"\sqrt{-\dfrac{.01}{-1.}}"),
        (r"\sqrt{-2.5}", r"\sqrt{2.5}"),
        (r"\sqrt{-.25}", r"\sqrt{.25}"),
        (r"\sqrt{-02.0}", r"\sqrt{-0.0}"),
        (r"\sqrt[4]{-16}", r"\sqrt[3]{-8}"),
        (r"\sqrt[0]{1}", r"\sqrt[1]{1}"),
        (r"\sqrt{(-3)}", r"\sqrt{(-3)^2}"),
        (r"\sqrt{-\frac{1}{2}}", r"\sqrt{\frac{1}{2}}"),
        (r"\sqrt{\frac{1}{-2}}", r"\sqrt{\frac{-1}{-2}}"),
        (r"\ln\left|0\right|", r"\ln\left|-1\right|"),
        (r"\ln\left( -0. \right)", r"\ln\left( .001 \right)"),
        (r"\ln\left(\frac{0}{2}\right)", r"\ln\left(\frac{1}{2}\right)"),
        (r"\log_{1}(2)", r"\log_{10}(2)"),
        (r"\log_{0.0}(x)", r"\log_{0.1}(x)"),
        (r"\log_{-3}{x}", r"\log_{3}{x}"),
        (r"\log_{+01.0}(x)", r"\log_{+01.01}(x)"),
        (r"\log_{2}(0)", r"\log_{2}(0.1)"),
        (r"\log_{3}{-1}", r"\log_{3}{-x}"),
        (r"\frac{x}{\left(-.000\right)}", r"\frac{x}{\left(-.001\right)}"),
        (r"\frac{\sqrt{2}}{\frac{0}{4}}", r"\frac{\sqrt{2}}{\frac{1}{4}}"),
        (r"\frac10", r"\frac12"),
        (r"\tfrac{x}0", r"\tfrac{x}2"),
        (r"\dfrac2{0}", r"\dfrac2{20}"),
    ],
)
def test_numeric_domain_applies_to_displayed_operands(bad, good):
    for latex, ok in [(good, True), (bad, False)]:
        assert clean.is_clean_latex(latex) is ok
        assert (
            clean.is_clean_problem(expressions=(1,), prompt_latex=latex, expected_latex="1") is ok
        )
        assert (
            clean.is_clean_problem(expressions=(1,), prompt_latex="x", expected_latex=latex) is ok
        )


@pytest.mark.parametrize(
    "raw",
    [
        r"\sqrt{-x+3}",
        r"\sqrt{-1+x}",
        r"\sqrt[3]{-0.5}",
        r"\sqrt[2]{0}",
        r"\sqrt[2n]{-1+x}",
        r"\sqrt{-\frac{x}{2}}",
        r"\sqrt[3]{\frac{-7}{3}}",
        r"\sqrt{-(x-1)}",
        r"\ln|0-x|",
        r"\ln(|x|)",
        r"\ln(-x)",
        r"\ln(0.1+x)",
        r"\log_{a}(-1+x)",
        r"\log_{x^2+1}(2)",
        r"\log_{2}x",
        r"\frac{x}{0.1}",
        r"\frac{0}{2}",
        r"\frac{x}{\sqrt{x}}",
        r"\frac{x}{\frac{1}{4}}",
        r"\lim_{x\to0}\frac{\ln(1+x)}{x}",
        r"\int_{0}^{1}\ln(x)\,dx",
    ],
)
def test_variable_domains_and_endpoint_notation_stay_valid(raw):
    assert clean.is_clean_latex(raw)


@pytest.mark.parametrize(
    ("bad", "good"),
    [
        (r"\sqrt", r"\sqrt2"),
        (r"\sqrt[3]", r"\sqrt[3]\pi"),
        (r"\sqrt[]{1}", r"\sqrt[n]{1}"),
        (r"\sqrt[3{5}", r"\sqrt[3]{5}"),
        (r"\sqrt[-3]{0}", r"\sqrt[-3]{-8}"),
        (r"\sqrt[-2]{0}", r"\sqrt[-2]{4}"),
        (r"\frac", r"\frac1x"),
        (r"\dfrac{2}", r"\dfrac{2}x"),
        (r"\tfrac\pi", r"\tfrac\pi3"),
        (r"\ln|0.0|", r"\ln|x+0.0|"),
        (r"\ln(|0|)", r"\ln(|-2|)"),
        (r"\ln 0", r"\ln 0.1"),
        (r"\log_2 0", r"\log_2 10"),
        (r"\log_{3}0", r"\log_{3}0.2"),
    ],
)
def test_missing_arguments_and_zero_operands(bad, good):
    assert clean.is_clean_latex(good)
    assert not clean.is_clean_latex(bad)


def _signed_decimal(rng: random.Random, *, nonzero: bool = False) -> tuple[str, Fraction]:
    number = rng.choice([0, 0, 1, -1, 10, -10, 100, 1000, rng.randint(-999, 999)])
    if nonzero and not number:
        number = rng.choice([-1, 2, 3])
    precision = rng.randint(0, 3)
    digits = str(abs(number)).rjust(precision + 1, "0")
    body = (digits[:-precision] + "." + digits[-precision:]) if precision else digits
    if precision and body.startswith("0.") and rng.randrange(2):
        body = body[1:]
    elif not precision and rng.randrange(2):
        body += "."
    sign = "-" if number < 0 else rng.choice(["", "+", "-"] if not number else ["", "+"])
    return sign + body, Fraction(number, 10**precision)


def _signed_literal(rng: random.Random) -> tuple[str, Fraction]:
    numerator, a = _signed_decimal(rng)
    if rng.randrange(2):
        return numerator, a
    denominator, b = _signed_decimal(rng, nonzero=True)
    outer = rng.choice(["", "+", "-"])
    command = rng.choice(["frac", "tfrac", "dfrac"])
    return outer + "\\" + command + "{" + numerator + "}{" + denominator + "}", (
        -a if outer == "-" else a
    ) / b


def test_rendered_literals_against_independent_rational_signs():
    """Determine sign and zero from integers before rendering any TeX."""
    rng = random.Random(3017227)
    for i in range(5000):
        body, value = _signed_literal(rng)
        power = rng.choice([-4, -3, -1, 0, 1, 2, 3, 4, 6, 7])
        forms = [
            ("denominator", r"\frac{\sqrt{3}}{" + body + "}", value != 0),
            ("logarithm", r"\ln\left(" + body + r"\right)", value > 0),
            ("log_abs", r"\ln\left|" + body + r"\right|", value != 0),
            ("base", r"\log_{" + body + "}(5)", value > 0 and value != 1),
            ("log_argument", r"\log_{3}{" + body + "}", value > 0),
            ("root", r"\sqrt{" + body + "}", value >= 0),
            (
                "degree",
                r"\sqrt[" + str(power) + "]{" + body + "}",
                power != 0 and (value >= 0 or power % 2 == 1) and (value != 0 or power > 0),
            ),
        ]
        for name, raw, ok in forms:
            assert clean.is_clean_latex(raw) is ok, (i, name, body, value, raw, ok)
