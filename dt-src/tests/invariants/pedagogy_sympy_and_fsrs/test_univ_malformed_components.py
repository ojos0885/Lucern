"""Malformed subexpressions must fail before multiplication by zero or simplification."""

import random
from time import monotonic

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import (
    verify_linalg_answer,
    verify_prob_answer,
    verify_univ_calc_answer,
)


@pytest.mark.parametrize(
    "bad",
    [
        "1/0",
        "0^0",
        "0^(-2)",
        "1/(1/0)",
        "1/ln(1)",
        "sqrt(-1)",
        "log(4,1)",
        "ln(-1-x^2)",
        "sqrt(-1-x^2)",
        "sqrt(-1)^2",
        "ln(0)",
        "tan(pi/2)",
        "exp(999999)",
        "1e-99999999",
        "9**9**9",
        "2^(4^5)",
        "2^(-3^4)",
        "x**(2**7)",
        "(x^50)^50",
        "1#ignored",
        "unknown(4)",
        "ghost(0)",
        r"\badfunc{3}",
        r"\frac{3}{0}",
        r"\frac{1}{",
        r"\sqrt{3/0}",
        "(1+2]",
        "(1+2}",
        "(1 + @)",
        "含有中文乘以π",
        "NaN",
        "zoo",
        "True",
        "0x30",
        "(" * 40 + "1" + ")" * 40,
        "1+" * 200 + "1",
        "1" * 160,
    ],
)
def test_zero_times_invalid_arithmetic_is_not_a_valid_scalar_or_component(bad):
    n = random.Random(bad).randint(2, 50)
    poisoned = f"{n}+0*({bad})"
    for grade, expected, answer, checker in [
        (verify_univ_calc_answer, str(n), poisoned, "check_limit_exact"),
        (verify_univ_calc_answer, rf"({n},1)", f"({poisoned},1)", "check_vector_geom"),
        (verify_linalg_answer, f"[[{n},1],[2,3]]", f"[[{poisoned},1],[2,3]]", "check_matmul_dims"),
        (verify_prob_answer, f"{n}/100", f"({poisoned})/100", "check_prob_bounds"),
    ]:
        start = monotonic()
        result = grade(expected, answer, checker=checker)
        assert result is None or not result.passed, (grade.__name__, expected, answer)
        assert monotonic() - start < 4
