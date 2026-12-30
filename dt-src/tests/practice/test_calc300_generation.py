"""Regression seeds for Calc300 prompt rendering and bounded resampling."""

from __future__ import annotations

import pytest

from deeptutor.services.practice.calc_drill import (
    DEFAULT_UGLY_FILTER,
    generate_problem,
    generate_with_filter,
    get_level_spec,
)
from deeptutor.services.practice.calc_drill.registry import _verify_problem_answer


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
