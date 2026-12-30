"""Accept the isolated constant printed by SymPy without changing uppercase variables."""

from dataclasses import replace

import pytest

from deeptutor.services.practice.calc_drill import generate_problem
from deeptutor.services.practice.calc_drill.registry import _verify_problem_answer
from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("level", "seed", "correct"),
    [
        (42, 410232934, "-3 + 3*E"),
        (179, 1887026635, "-3 + 3*exp(-2) + 3*E"),
        (183, 955840355, "-3 + 3/E^2 + 3*E"),
        (202, 461497269, "-3/2 + 3*E/2"),
        (203, 370346931, "-3+3*E"),
        (206, 553553857, "-3/2 + 3*E/2"),
        (207, 497577983, "-5/2 + 5*E/2"),
    ],
)
def test_printed_euler_constant_in_real_draws(level, seed, correct):
    problem = generate_problem(level, seed)
    assert _verify_problem_answer(problem, correct) == (True, None)
    for wrong in (correct.replace("E", "1"), correct.replace("E", "-E"), correct + "+0*(1/0)"):
        assert not _verify_problem_answer(problem, wrong)[0]


@pytest.mark.parametrize(
    ("expected", "answer", "allowed"),
    [
        ("e", "E", True),
        ("e^2", "E**2", True),
        ("e", "exp(1)", True),
        ("2*e", "2*E", True),
        ("e+20", "E+2E+1", True),
        ("e+0.001", "E+1.0E-3", True),
        ("2*e+1", "2E+1", False),
        ("e", "E(1)", False),
        ("e", "E_1", False),
        ("e", "Extra", False),
        ("e", "1E-999999", False),
        ("e", "E+0/(x-1)", False),
        ("e", "E(unknown(x))", False),
        ("E", "e", False),
        ("E", "E", True),
    ],
)
def test_euler_alias_has_token_boundaries(expected, answer, allowed):
    template = generate_problem(42, 410232934)
    p = replace(
        template, expected_answer=expected, expected_latex=expected, checker="check_limit_exact"
    )
    assert _verify_problem_answer(p, answer)[0] is allowed


def test_named_parameters_in_a_question_and_unrelated_graders_keep_case():
    template = generate_problem(42, 410232934)
    p = replace(
        template,
        prompt_latex="E=1, x=0",
        expected_answer="e",
        expected_latex="e",
        checker="check_limit_exact",
    )
    assert not _verify_problem_answer(p, "E")[0]
    assert not verify_univ_calc_answer("E", "e", checker="check_limit_exact").passed
    assert verify_univ_calc_answer("E+1", "1+E", checker="check_limit_exact").passed
