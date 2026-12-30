"""SymPy print notation for absolute values retains all ordinary domain restrictions."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u


@pytest.mark.parametrize(
    ("plain", "formatted"),
    [
        ("Abs(x)", "|x|"),
        ("Abs (x-2)", r"\left|x-2\right|"),
        ("2Abs(3*x-4)", "2*abs(3*x-4)"),
        ("Abs(Abs(x)-1)", r"abs(abs(x)-1)"),
        ("ln(Abs(x+5))", r"\ln|x+5|"),
        ("log(Abs(3*x-4))", "log(abs(3*x-4))"),
        ("1/Abs(x+1)", r"\frac{1}{|x+1|}"),
        ("sqrt(Abs(x))", r"\sqrt{|x|}"),
    ],
)
def test_absolute_value_uses_the_same_bounded_scalar_path(plain, formatted):
    a, b = set(), set()
    left = u._parse_calc_sympy(plain, conditions=a)
    right = u._parse_calc_sympy(formatted, conditions=b)
    assert left is not None and left == right
    assert a == b
    assert left.has(sp.Abs)


@pytest.mark.parametrize(
    "text",
    [
        "Abs(x,1)",
        "Abs()",
        "Abs(0/0)",
        "Abs(1/0)",
        "Abs(unknown(x))",
        "Abs(9**9**9)",
        "Abs.__class__",
        "Abs[x]",
        "myAbs(x)",
        "Absx(x)",
        "abs_extra(x)",
        "Abs(x, evaluate=False)",
        "Abs(1)+0*(1/0)",
        "log(Abs(0))",
        "1/Abs(x-x)",
        "Abs(" * 80 + "x" + ")" * 80,
    ],
)
def test_abs_is_not_a_general_function_escape(text):
    assert u._parse_calc_sympy(text) is None


@pytest.mark.parametrize(
    ("expected", "answer", "question", "ok"),
    [
        (r"\frac{5}{3}\ln\left|3 x - 4\right| + C", "(5*log(Abs(3*x-4))/3) + C", "", True),
        (r"\ln|x+5|-\ln|x-3|+C", "(-log(Abs(x-3))+log(Abs(x+5)))+C", "", True),
        ("ln|x|+C", "log(Abs(x)) + C", "", True),
        ("ln|x|+C", "ln(x) + C", "", False),
        ("ln|x|+C", "ln(x) + C", "x>0", True),
        ("ln|x|+C", "log(Abs(x)) + 1", "", False),
        ("ln|x|+C", "log(Abs(-x)) + C", "", True),
        ("ln|x|+C", "log(Abs(x)) + C + 0/x", "", True),
        ("ln|x|+C", "log(Abs(x)) + C + 0/(x-1)", "", False),
        ("ln|x|+C", "log(Abs(x^2)) + C", "", False),
        ("ln|x|+C", "-log(Abs(x)) + C", "", False),
    ],
)
def test_primitive_with_absolute_value(expected, answer, question, ok):
    res = u.verify_univ_calc_answer(
        expected, answer, checker="check_antideriv_const", question=question
    )
    assert res is not None and res.passed is ok
