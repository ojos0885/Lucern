"""Simplifying a fraction cannot silently remove an excluded input."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import (
    parse_matrix_literal,
    parse_vector_or_multiset_literal,
    verify_linalg_answer,
    verify_prob_answer,
    verify_univ_calc_answer,
)


@pytest.mark.parametrize(
    "verify", [verify_univ_calc_answer, verify_linalg_answer, verify_prob_answer]
)
@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("1", "x/x"),
        ("1", "(x-1)/(x-1)"),
        ("1", "0/x+1"),
        ("0", "0/(x+1)"),
        ("1", "(1/x)^0"),
        ("1", "x*x^(-1)"),
        ("x", "x^2/x"),
        ("x", "1/(1/x)"),
        ("x+1", "(x^2-1)/(x-1)"),
        ("1", "sqrt(x)^2-x+1"),
        ("1", "log(x)-log(x)+1"),
    ],
)
def test_simplification_cannot_add_undefined_points(verify, expected, answer):
    result = verify(expected, answer)
    assert result is not None and not result.passed


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("1", "(x^2+1)/(x^2+1)"),
        ("1", "sin(x)^2+cos(x)^2"),
        ("x", "x*(x^2+1)/(1+x^2)"),
        ("1/x", "x^(-1)"),
        ("-a/b", "a/(-b)"),
        ("1/x", "x/(x*x)"),
        ("1/(x+1)", "2/(2+2*x)"),
        ("1/(x-1)", "(x-1)^(-1)"),
        ("1/(x^2-1)", "1/((x-1)*(x+1))"),
        ("tan(x)", "sin(x)/cos(x)"),
        ("sin(x)/cos(x)", "tan(x)"),
        ("sqrt(x)", "x^(1/2)"),
        ("ln(x)", "log(x)"),
        ("1", "log(2)-log(2)+1"),
    ],
)
def test_safe_denominators_and_shared_exclusions(expected, answer):
    assert verify_univ_calc_answer(expected, answer).passed


@pytest.mark.parametrize(
    ("expected", "answer", "domain", "ok"),
    [
        ("1", "x/x", "x>0", True),
        ("1", "x/x", r"x\ne 0", True),
        ("1", "x/x", "x≠0", True),
        ("1", "x/x", "x<0", True),
        ("1", "x/x", "y>0", False),
        ("1", "x/x", "x>=0", False),
        ("1", "x/x", "x>0 或 x=0", False),
        ("1", "(x-1)/(x-1)", "x>0", False),
        ("x", "x^2/x", "x>0", True),
        (r"\ln|x|", r"\ln(x)", "x>0", True),
        (r"\ln(x)", r"\ln|x|", r"(0,+\infty)", True),
        (r"\ln(x)", r"\ln|x|", "x<0", False),
        (r"\ln|x|", r"\ln(x)", "y>0", False),
        (r"\ln|x|", r"\ln(x)", "", False),
        ("x", "sqrt(x)^2", "x>0", True),
        ("x", "sqrt(x)^2", "x<0", False),
        ("x", "sqrt(x^2)", "x>0", True),
        ("x", "sqrt(x^2)", "x<0", False),
    ],
)
def test_only_the_relevant_explicit_domain_can_remove_a_guard(expected, answer, domain, ok):
    assert (
        verify_univ_calc_answer(expected, answer, problem_context={"domain": domain}).passed is ok
    )


@pytest.mark.parametrize(
    ("expected", "answer", "ok"),
    [
        ("1", "y=x/x", False),
        ("x=1", "(x-1)^2/(x-1)=0", False),
        ("y=x", "y=x^2/x", False),
        ("x+y=1", "x+y+x/x=2", False),
        ("x+C", "x+0/x+C", False),
        ("x+C", "x+x/x+C", False),
        ("x+C", "x+sqrt(x)^2-x+C", False),
        ("x+C", "x+2+C", True),
        (r"\ln|x|+C", r"\ln|2x|+C", True),
        (r"\ln|x|+C", r"\ln(x^2)/2+C", True),
        ("1/sqrt(x)", "sqrt(x)/x", True),
        ("1/x", "cos(x)^2/x+sin(x)^2/x", True),
        (r"\ln(x)", "ln(2*x)-ln(2)", True),
        ("x", "x^2/x", False),
        ("x", "exp(log(x))", False),
        ("1", "sin(x)/sin(x)", False),
        ("1", "tan(x)-tan(x)+1", False),
    ],
)
def test_preserve_domains_in_labels_equations_and_basic_primitives(expected, answer, ok):
    assert verify_univ_calc_answer(expected, answer).passed is ok


@pytest.mark.parametrize("question", ["已知 x>0，求函数", r"当 x\in(0,+\infty) 时", "若 x>0，求值"])
def test_positive_domain_from_the_question(question):
    assert verify_univ_calc_answer(r"\ln|x|", r"\ln(x)", question=question).passed
    assert verify_univ_calc_answer("x+C", "x+x/x+C", question=question).passed
    assert not verify_univ_calc_answer("1", "y/y", question=question).passed


@pytest.mark.parametrize("bad", ["x/x", "1+0/x", "1+log(x)-log(x)", "1+sqrt(x)^2-x"])
def test_scalar_units_and_numeric_cells_keep_symbol_restrictions(bad):

    assert not verify_univ_calc_answer("1 m", bad + " m", problem_context={"unit": "m"}).passed
    assert parse_matrix_literal(f"[[{bad},0],[0,1]]") is None
    assert parse_vector_or_multiset_literal(f"({bad},2)") is None


def test_ordinary_matrix_functions_and_positive_domain_remain_available():

    assert parse_matrix_literal("[[sqrt(x),1/x],[log(t),1/(x^2+1)]]") is not None
    assert parse_matrix_literal("[[(x^2+1)/(x^2+1),sin(x)^2+cos(x)^2]]") is not None
    assert verify_univ_calc_answer(
        "1 m", "x/x m", problem_context={"unit": "m", "domain": "x>0"}
    ).passed
    assert verify_univ_calc_answer("x", "sqrt(x)^2", problem_context={"domain": "x>=0"}).passed
    assert not verify_univ_calc_answer("1", "x/x", problem_context={"domain": "x>=0"}).passed


@pytest.mark.parametrize(
    ("question", "ok"),
    [
        (r"若 x\ne 0，化简", True),
        ("已知 x≠0，求值", True),
        ("已知 x<0，求值", True),
        ("已知 x≤0，求值", False),
        ("假设 y>0，求值", False),
        ("若 x>0 或 x=0，求值", False),
        ("若 x>-1，求值", False),
        ("若 x<0.5，求值", False),
    ],
)
def test_nonzero_domain_from_question_must_exclude_zero(question, ok):
    assert verify_univ_calc_answer("x", "x^2/x", question=question).passed is ok


def test_univariate_domain_on_primitives_does_not_apply_to_constants():
    assert verify_univ_calc_answer(
        "ln(abs(t))+C",
        "ln(t)+C",
        question=r"\int 1/t\,dt",
        problem_context={"domain": r"(0,+\infty)"},
    ).passed
    assert not verify_univ_calc_answer(
        "x+C", "x+C+0/C", question=r"\int 1\,dx", problem_context={"domain": r"(0,+\infty)"}
    ).passed


@pytest.mark.parametrize(
    ("level", "seed"),
    [
        (145, 86694563),
        (147, 292127244),
        (148, 1403679892),
        (150, 77228352),
        (151, 1030643547),
    ],
)
def test_expanded_absolute_reciprocal_keeps_both_exclusions(level, seed):
    import sympy as sp

    from deeptutor.services.practice.calc_drill import generate_problem
    from deeptutor.services.practice.calc_drill.registry import _verify_problem_answer
    from deeptutor.services.practice.stem_verifiers.univ_stem import _parse_calc_sympy

    problem = generate_problem(level, seed)
    primitive = _parse_calc_sympy(problem.expected_answer)
    core = primitive.subs(sp.Symbol("C", real=True), 0)
    alternate = sp.latex(core)
    assert _verify_problem_answer(problem, alternate + "+C")[0]
    assert not _verify_problem_answer(problem, alternate)[0]
    assert not _verify_problem_answer(problem, "-(" + alternate + ") + C")[0]
    assert not _verify_problem_answer(problem, alternate + "+1/(x-1)+C")[0]


@pytest.mark.parametrize(
    ("expected", "answer", "correct"),
    [
        ("-ln(abs(x))+C", "ln(1/abs(x))+C", True),
        ("-ln(abs(x))+C", "ln(abs(1/x))+C", True),
        ("-ln(abs(x))+C", "ln(1/abs(2*x))+C", True),
        ("-ln(abs(x))+C", "ln(1/x)+C", False),
        ("-ln(abs(x))+C", "ln(-1/abs(x))+C", False),
        ("-ln(abs(x))+C", "ln(1/abs(x+1))+C", False),
        ("-ln(abs(x))+C", "ln(1/abs(x))+0/(x-1)+C", False),
        ("-ln(abs(x))+C", "ln(1/abs(x))", False),
        ("ln(abs(x))+C", "ln(abs(x)^2)/2+C", True),
    ],
)
def test_reciprocal_sign_does_not_discard_a_real_restriction(expected, answer, correct):
    assert verify_univ_calc_answer(expected, answer).passed is correct
