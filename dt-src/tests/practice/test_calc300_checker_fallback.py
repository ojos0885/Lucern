"""A declined grade cannot award credit, but exact omissions still have a diagnosis."""

import pytest

from deeptutor.services.practice.calc_drill import generate_problem, registry


@pytest.mark.parametrize("level", [105, 113, 121, 129, 137, 145])
@pytest.mark.parametrize("seed", [0, 17])
def test_exact_omission_is_diagnosed_even_when_symbolic_verification_is_unavailable(
    level, seed, monkeypatch
):
    problem = generate_problem(level, seed)
    core, marker = problem.expected_answer.rsplit("+", 1)
    assert marker.strip() == "C"
    assert registry._verify_problem_answer(problem, core + "+ C") == (True, None)
    monkeypatch.setattr(registry, "verify_univ_calc_answer", lambda *args, **kwargs: None)
    for answer in [core.strip(), f"$ {core.strip()} $"]:
        assert registry._verify_problem_answer(problem, answer) == (
            False,
            "uc_indef_const_c_missing",
        )
    # This shortcut must never award credit on a failed parse, even with +C.
    assert not registry._verify_problem_answer(problem, problem.expected_answer)[0]


def test_the_omission_diagnosis_does_not_mask_other_errors(monkeypatch):
    problem = generate_problem(129, 0)
    monkeypatch.setattr(registry, "verify_univ_calc_answer", lambda *args, **kwargs: None)
    for unrelated in ("x", "not an answer", "1/0", "x+C"):
        assert registry._verify_problem_answer(problem, unrelated) == (
            False,
            problem.primary_misconception_code,
        )


@pytest.mark.parametrize("level", [1, 50, 92, 113, 145, 175, 191, 201])
def test_no_second_parser_can_award_credit_after_an_abstention(level, monkeypatch):
    problem = generate_problem(level, 17)
    assert problem.subject_id == "u_calc" and not problem.problem_context.get("ode_kind")
    assert registry._verify_problem_answer(problem, problem.expected_answer) == (True, None)

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected second parser after calculus verification declined the input")

    monkeypatch.setattr(registry, "verify_univ_calc_answer", lambda *args, **kwargs: None)
    monkeypatch.setattr(registry, "check_symbolic_equivalence", forbidden, raising=False)
    for answer in [problem.expected_answer, "x/x", "9**9**9", "1/(1/0)"]:
        assert not registry._verify_problem_answer(problem, answer)[0]
