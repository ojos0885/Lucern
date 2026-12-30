"""Substitution into an ODE must retain the domain of the displayed solution."""

import pytest

from deeptutor.services.practice.calc_drill import generate_problem
from deeptutor.services.practice.calc_drill.registry import _verify_problem_answer


@pytest.mark.parametrize(
    ("level", "seed", "factor", "accepted"),
    [
        (209, 0, "x/x", True),
        (209, 0, "(x+1)/(1+x)", True),
        (209, 0, "(x-1)/(x-1)", False),
        (209, 0, "(C-1)/(C-1)", False),
        (209, 1, "x/x", False),
        (209, 1, "exp(x)/exp(x)", True),
        (209, 1, "cos(x)/cos(x)", False),
        (209, 1, "(x^2+1)/(1+x^2)", True),
        (209, 1, "(1+ln(x)-ln(x))", False),
        (217, 1, "C1/C1", False),
        (217, 0, "x/x", False),
        (217, 5, "cos(x)/cos(x)", False),
        (217, 0, "(x^2+1)/(1+x^2)", True),
        (213, 0, "x/x", False),
        (213, 1, "(x-1)/(x-1)", False),
    ],
)
def test_cancelling_a_factor_must_not_remove_a_valid_point(level, seed, factor, accepted):
    problem = generate_problem(level, seed)
    rhs = problem.expected_answer.partition("=")[2] or problem.expected_answer
    assert _verify_problem_answer(problem, f"y=({rhs})*({factor})")[0] is accepted


@pytest.mark.parametrize(
    ("level", "seed", "answer"),
    [
        (209, 0, "C/x^3+x^3"),
        (209, 1, "(C+5)*exp(3x)+x-3"),
        (213, 1, "1/(2*C*exp(2*x)-3)"),
        (213, 0, "-1/sqrt(C*exp(2*x)-4)"),
        (217, 0, "C2*exp(x)+C1*exp(-3*x)+2*exp(2*x)"),
    ],
)
def test_preserves_legitimate_parameter_dependent_denominators(level, seed, answer):
    assert _verify_problem_answer(generate_problem(level, seed), answer)[0]
