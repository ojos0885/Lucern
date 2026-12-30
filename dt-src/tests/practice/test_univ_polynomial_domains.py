"""Small polynomial domain conditions use exact endpoints and roots on a stated interval."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("reference", "answer", "bounds", "valid"),
    [
        ("ln|x-2|+C", "ln(x-2)+C", "x>2", True),
        ("ln|x-2|+C", "ln(2-x)+C", "x<2", True),
        ("ln|x-2|+C", "ln(x-2)+C", "x>0", False),
        ("ln|x-2|+C", "ln(x-2)+C", "(1,3)", False),
        ("ln|x-2|+C", "ln(x-2)+C", "t>2", False),
        ("ln|2*x-1|", "ln(2*x-1)", "x>1/2", True),
        ("ln|2*x-1|", "ln(1-2*x)", "[-2,0]", True),
        ("ln|2*x-1|", "ln(2*x-1)", "(0,2)", False),
        ("1", "(x-2)/(x-2)", "(2,4]", True),
        ("1", "(x-2)/(x-2)", "[2,4]", False),
        ("1", "(x-2)/(x-2)", "[1,2)", True),
        ("1", "(x-2)/(x-2)", "(0,3)", False),
        ("1", "(x^2-2)/(x^2-2)", "(0,1)", True),
        ("1", "(x^2-2)/(x^2-2)", "(0,2)", False),
        ("sqrt((x-2)^2)", "x-2", "[2,3]", True),
        ("sqrt((x-2)^2)", "2-x", "[1,2]", True),
        ("sqrt((x-2)^2)", "x-2", "[1,3]", False),
        ("1", "sqrt(x^2-1)^2-x^2+2", "[-2,2]", False),
        ("1", "sqrt(x^2-1)^2-x^2+2", "[1,2]", True),
        ("x", "sin(asin(x))", "[-1,1]", True),
        ("x", "sin(asin(x))", "(-1,1.1)", False),
        ("x", "cos(acos(x))", "0<=x<=1", True),
        ("x", "tanh(atanh(x))", "(-1,1)", True),
        ("x", "tanh(atanh(x))", "[-1,1]", False),
        ("x", "cosh(acosh(x))", "[1,2]", True),
        ("x", "cosh(acosh(x))", "(0,2]", False),
        ("1", "(t-1)/(t-1)", "x>2", False),
    ],
)
def test_shifted_and_quadratic_constraints(reference, answer, bounds, valid):
    result = verify_univ_calc_answer(reference, answer, problem_context={"domain": bounds})
    assert result.passed is valid
