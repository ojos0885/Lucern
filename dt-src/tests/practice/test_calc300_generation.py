"""Regression seeds for Calc300 prompt rendering and bounded resampling."""

from __future__ import annotations

import re

import pytest

from deeptutor.services.practice.calc_drill import (
    DEFAULT_UGLY_FILTER,
    generate_problem,
    generate_with_filter,
    get_level_spec,
)
from deeptutor.services.practice.calc_drill.registry import _verify_problem_answer
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_verifiers.univ_stem import _parse_calc_sympy


@pytest.mark.parametrize(
    ("level", "seed", "numerator", "denominator", "limit"),
    [(50, 0, 8, 1, 56), (51, 6, 6, 1, 24), (51, 1, 3, 3, 5)],
)
def test_floor_squeeze_keeps_a_nonempty_denominator(level, seed, numerator, denominator, limit):
    problem = generate_problem(level, seed)
    assert (
        rf"\lfloor \frac{{{numerator}}}{{x}} \right\rfloor}}{{{denominator}}}"
        in problem.prompt_latex
    )
    assert _verify_problem_answer(problem, str(limit))[0]
    assert not _verify_problem_answer(problem, str(-limit))[0]


def test_rejected_canonical_seed_does_not_bypass_the_filter():
    # Eight oversized derivatives for seed 50. The raw canonical derivative is 2916.
    first = generate_problem(92, 50)
    assert first.seed == 50
    assert first == generate_problem(92, 50)
    assert abs(int(first.expected_answer)) <= DEFAULT_UGLY_FILTER.max_numerator_abs
    assert _verify_problem_answer(first, first.expected_answer)[0]
    assert not _verify_problem_answer(first, "2916")[0]


def test_fallback_checks_the_same_filter_and_stops_when_unsatisfiable():
    level = get_level_spec(92)
    calls = []
    template = generate_problem(92, 17)

    def build(seed):
        calls.append(seed)
        return template, (1000,)

    with pytest.raises(ValueError, match=level.code):
        generate_with_filter(build, level, 7, max_retries=2)
    assert level.canonical_seed in calls
    assert 2 < len(calls) <= 10
    assert len(set(calls)) == len(calls)


def test_clean_canonical_fallback_keeps_requested_seed():
    level = get_level_spec(1)
    template = generate_problem(1, level.canonical_seed)
    calls = []

    def build(seed):
        calls.append(seed)
        return template, (1 if seed == level.canonical_seed else 1000,)

    result = generate_with_filter(build, level, 22, max_retries=1)
    assert calls == [22, level.canonical_seed]
    assert result.seed == 22


@pytest.mark.parametrize(
    ("level", "seed"), [(90, 407127514), (93, 421911273), (96, 231131858), (89, 17)]
)
def test_high_derivatives_stay_clean_after_expansion(level, seed):
    import sympy as sp

    problem = generate_problem(level, seed)
    match = re.fullmatch(r"f\(x\) = (.*),\\; f\^\{\((\d+)\)\}\((x|0)\)", problem.prompt_latex)
    assert match, problem.prompt_latex
    function, order, at = match.groups()
    x = sp.Symbol("x", real=True)
    derivative = sp.diff(_parse_calc_sympy(function), x, int(order))
    if at == "0":
        derivative = derivative.subs(x, 0)
    key = _parse_calc_sympy(problem.expected_answer)
    assert key is not None and sp.simplify(key - derivative) == 0
    assert DEFAULT_UGLY_FILTER.is_clean_expr(sp.expand(key))
    assert _verify_problem_answer(problem, problem.expected_answer)[0]
    assert not _verify_problem_answer(problem, f"({problem.expected_answer})+1")[0]


@pytest.mark.parametrize("level", range(81, 89))
def test_log_power_distractors_miss_a_factor_and_have_registered_codes(level):
    import sympy as sp

    x = sp.Symbol("x", real=True)
    for seed in (0, 1, 5, 34):
        problem = generate_problem(level, seed)
        match = re.fullmatch(r"f\(x\) = (.*),\\; f'\((\d+)\)", problem.prompt_latex)
        assert match, problem.prompt_latex
        expression, at = match.groups()
        derivative = sp.diff(_parse_calc_sympy(expression), x).subs(x, int(at))
        assert derivative == _parse_calc_sympy(problem.expected_answer)
        assert _verify_problem_answer(problem, str(derivative))[0]
        assert problem.primary_misconception_code in MISCONCEPTION_TAXONOMY
        assert problem.distractor_misconceptions
        for distractor, code in problem.distractor_misconceptions.items():
            assert code in MISCONCEPTION_TAXONOMY
            value = _parse_calc_sympy(distractor)
            assert DEFAULT_UGLY_FILTER.is_clean_expr(value)
            assert (value - derivative).is_zero is False
            assert _verify_problem_answer(problem, distractor) == (False, code)


@pytest.mark.parametrize(
    ("level", "seed"),
    [
        (81, 923030132),
        (81, 671790843),
        (82, 1516265913),
        (82, 1287110104),
        (83, 167229748),
        (85, 421247083),
        (86, 655965982),
        (86, 369696394),
        (88, 882730704),
    ],
)
def test_log_quotient_stays_inside_the_scalar_budget(level, seed):
    import sympy as sp

    problem = generate_problem(level, seed)
    assert problem.seed == seed
    formula, target = problem.prompt_latex.split(r",\;")
    assert formula.startswith(r"f(x) = \frac{(x+")
    expression = _parse_calc_sympy(formula.split(" = ")[1])
    assert expression is not None, problem.prompt_latex
    (x,) = expression.free_symbols
    at = int(re.fullmatch(r" f'\((\d+)\)", target)[1])
    derivative = sp.diff(expression, x).subs(x, at)
    assert derivative == _parse_calc_sympy(problem.expected_answer)
    assert _verify_problem_answer(problem, str(derivative))[0]
    (distractor,) = problem.distractor_misconceptions
    assert _parse_calc_sympy(distractor) != derivative
    assert _verify_problem_answer(problem, distractor) == (False, "sign_inversion")


def test_log_quotient_preserves_allowed_degrees_and_parser_limit():
    # Exactly 64 terms, or a repeated base merged before division.
    assert generate_problem(84, 2285).expected_answer == "75"
    assert generate_problem(84, 220).expected_answer == "243"
    # Even a common factor must not bypass the bound on the unsimplified quotient.
    assert _parse_calc_sympy(r"\frac{(x+7)^2(x+4)^4}{(x+4)^4}") is None
