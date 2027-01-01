"""The same exact decimal value must govern parsing, power limits and grading."""

import pytest

from deeptutor.services.practice.stem_verifiers import chemistry, math_school, physics, univ_stem

CALC = univ_stem._parse_calc_sympy
PHYSICS = physics._parse_phys_ast_sympy
SCHOOL = math_school._parse_safe_sympy
CHEM = chemistry._chem_ast_to_sympy


@pytest.mark.parametrize(
    "parse,base,limit",
    [
        (CALC, "2", 100),
        (CALC, "y", 100),
        (SCHOOL, "2", 100),
        (SCHOOL, "y", 100),
        (PHYSICS, "2", 100),
        (PHYSICS, "y", 100),
        (CHEM, "2", 20),
        (CHEM, "y", 20),
        (CHEM, "10", 1000),
    ],
)
@pytest.mark.parametrize("exponent", ["{n}", "-{n}", "x+{n}", "x-{n}"])
def test_exact_decimal_exponent_and_symbolic_offset(parse, base, limit, exponent):
    def expr(digit):
        power = exponent.format(n=f"{limit}.0000000000000000{digit}")
        return f"{base}**({power})"

    assert parse(expr("0")) is not None
    assert parse(expr("1")) is None


@pytest.mark.parametrize(
    "parse,func",
    [
        (CALC, "exp"),
        (SCHOOL, "exp"),
        (PHYSICS, "exp"),
        (CALC, "cosh"),
        (CALC, "sinh"),
        (CALC, "tanh"),
    ],
)
@pytest.mark.parametrize("arg", ["{n}", "-{n}", "x+{n}", "x-{n}"])
def test_exponential_arguments_are_not_rounded_onto_the_limit(parse, func, arg):
    def expr(digit):
        return f"{func}(" + arg.format(n=f"300.0000000000000000{digit}") + ")"

    assert parse(expr("0")) is not None
    assert parse(expr("1")) is None


def test_large_unit_base_exception_requires_a_true_integer():
    assert CALC("1**101") == 1
    assert CALC("(-1)**101") == -1
    assert CALC("1**100.00000000000000001") is None
    assert CALC("1**101.00000000000000001") is None


@pytest.mark.parametrize("parse", [CALC, SCHOOL])
@pytest.mark.parametrize("sign", ["", "-"])
def test_fractional_power_expansion_budget_rounds_the_degree_up(parse, sign):
    base = "(a+b+c+d+j+k+l+m+n+t+x)"
    # An exponent of one is legal. The ceiling of the next exact decimal
    # gives 66 candidate monomials, above the expansion budget of 64.
    assert parse(f"{base}**({sign}1.00000000000000000)") is not None
    assert parse(f"{base}**({sign}1.00000000000000001)") is None


@pytest.mark.parametrize("parse", [CALC, SCHOOL, PHYSICS])
def test_constant_irrational_exponents_still_respect_the_same_limit(parse):
    assert parse("2**(31*pi)") is not None
    assert parse("2**(32*pi)") is None
    assert parse("exp(95*pi)") is not None
    assert parse("exp(96*pi)") is None


@pytest.mark.parametrize("parse", [CALC, SCHOOL])
@pytest.mark.parametrize(
    "base,limit",
    [
        ("(a+b+c+d+j+k+l+m+n+t+x)", 1),
        ("(a+b+c)", 9),
        ("(a+b)", 63),
    ],
)
@pytest.mark.parametrize("sign", ["", "-"])
def test_exact_irrational_power_uses_the_next_monomial_count(parse, base, limit, sign):
    # Both exponents round to the integer limit in binary64. Only the lower
    # one fits the expansion budget, even when the base moves downstairs.
    tiny = "pi/100000000000000000000"
    assert parse(f"{base}**({sign}({limit}-{tiny}))") is not None
    assert parse(f"{base}**({sign}({limit}+{tiny}))") is None
