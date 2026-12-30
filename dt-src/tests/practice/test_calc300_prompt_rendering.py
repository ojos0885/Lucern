"""Regressions from a 3,600-draw sweep of rendered Calc300 prompts."""

import re

import pytest

from deeptutor.services.practice.calc_drill import DEFAULT_UGLY_FILTER, generate_problem


@pytest.mark.parametrize(
    ("level", "seed"),
    [
        (1, 798259604),
        (9, 1688244129),
        (17, 88558278),
        (23, 1933695972),
        (25, 1486094231),
        (33, 1409557616),
        (41, 1450610946),
        (51, 868),
        (52, 1051035113),
        (81, 1386227976),
        (89, 802336726),
        (98, 1598982751),
        (98, 567051848),
        (104, 768107526),
        (155, 1469879453),
        (193, 27902254),
        (210, 1946308808),
        (217, 1292165040),
        (274, 1332890087),
    ],
)
def test_display_omits_unit_coefficients_and_parenthesized_first_powers(level, seed):
    problem = generate_problem(level, seed)
    assert problem.seed == seed
    assert not re.search(r"(?<![\w.])1(?=[xyzktnuvXY(]|\\(?:sin|cos|tan))", problem.prompt_latex), (
        problem.prompt_latex
    )
    assert r")^{1}" not in problem.prompt_latex


@pytest.mark.parametrize(
    ("level", "seed"), [(179, 819172140), (153, 1496795810), (202, 1745015769)]
)
def test_upper_bound_one_is_preserved(level, seed):
    assert r"}^{1}" in generate_problem(level, seed).prompt_latex


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (r"\sin(1x) - 1(x-3)", r"\sin(x) - (x-3)"),
        (r"\frac{-1x^3 + 5}{x^2 + 1}", r"\frac{-x^3 + 5}{x^2 + 1}"),
        (r"1\cos(1x)+1v^2", r"\cos(x)+v^2"),
        (r"f(x)=\frac{(x+7)^{1}}{(x+2)^{2}}", r"f(x)=\frac{(x+7)}{(x+2)^{2}}"),
        (r"\int_{0}^{1} x\,dx", r"\int_{0}^{1} x\,dx"),
        (r"\frac{1}{x} + 11x + 0.1x", r"\frac{1}{x} + 11x + 0.1x"),
        (r"x_1(x)+f'_1(x)+x^1x", r"x_1(x)+f'_1(x)+x^1x"),
        (r"\log_{10}(x)+1e-3x+(x+1)^{11}", r"\log_{10}(x)+1e-3x+(x+1)^{11}"),
    ],
)
def test_only_redundant_ones_inside_arithmetic_are_removed(raw, expected):
    from deeptutor.services.practice.calc_drill.ugly_filter import _tidy_generated_prompt

    assert _tidy_generated_prompt(raw) == expected
    assert _tidy_generated_prompt(expected) == expected
    assert DEFAULT_UGLY_FILTER.is_clean_latex(expected)
    if raw != expected:
        assert not DEFAULT_UGLY_FILTER.is_clean_latex(raw)
