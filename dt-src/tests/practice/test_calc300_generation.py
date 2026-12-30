"""Regression seeds for Calc300 prompt rendering and bounded resampling."""

from __future__ import annotations

import pytest

from deeptutor.services.practice.calc_drill import generate_problem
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
