"""Calc300 general solutions must span the full family of the given ODE."""

from __future__ import annotations

import pytest

from deeptutor.services.practice.calc_drill import generate_problem
from deeptutor.services.practice.calc_drill.registry import _verify_problem_answer


@pytest.mark.parametrize(
    ("level", "seed", "equivalent", "wrong"),
    [
        (209, 0, "y(x)=x^3+2*C/x^3", "x^3"),
        (209, 1, "y=(2*C+1)exp(3*x)+x-3", "C^2*exp(3*x)+x-3"),
        (209, 1, "y=C1*exp(3*x)+x-3", "C*exp(3*x)+x-3+1/10000000"),
        (209, 1, "c*exp(3*x)+x-3", "(C+a)*exp(3*x)+x-3"),
        (209, 1, "y=x-3+C*exp(3*x)", "(C+C_1)*exp(3*x)+x-3"),
        (213, 0, "-1/sqrt(C*exp(2*x)-4)", "1/sqrt((C^2+1)*exp(2*x)-4)"),
        (213, 1, "y=1/(2*C*exp(2*x)-3)", "1/(C*exp(2*x)+3)"),
        (217, 1, "(C1*x+C2)*exp(3*x)", "(C1+C2)*exp(3*x)"),
        (217, 1, "(C1+C2*x)*exp(3*x)", "(C1+C_1*x)*exp(3*x)"),
        (217, 1, "(C1+C2*x)*exp(3*x)", "(C1+C2^2*x)*exp(3*x)"),
        (217, 1, "(C_{1}+C_{2}*x)*exp(3*x)", "(C1+C2*x+a)*exp(3*x)"),
        (217, 1, "(C1-C2*x)*exp(3*x)", "(C1+(C2+C3)*x)*exp(3*x)"),
        (217, 0, "C2*exp(x)+C1*exp(-3*x)+2*exp(2*x)", "C1*exp(x)+C2*exp(-3*x)"),
        (217, 5, "(C1*sin(6*x)+C2*cos(6*x))*exp(x)", "C1*sin(6*x)*exp(x)"),
    ],
)
def test_ode_solution_requires_independent_constants_and_zero_residual(
    level, seed, equivalent, wrong
):
    problem = generate_problem(level, seed)
    assert _verify_problem_answer(problem, problem.expected_answer)[0]
    assert _verify_problem_answer(problem, equivalent)[0], problem.prompt_latex
    assert not _verify_problem_answer(problem, wrong)[0]
