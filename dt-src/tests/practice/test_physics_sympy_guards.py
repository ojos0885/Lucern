"""Bounded arithmetic in both the physics formula and SI quantity channels."""

from fractions import Fraction
from time import monotonic

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import physics as phys


@pytest.mark.parametrize(
    "raw",
    [
        "1/0",
        "1/(1/0)",
        "1/(1/(2-2))",
        "(-1)**(1/2)",
        "0**0",
        "0**-1",
        "0x20",
        "sqrt(-1)",
        "x # comment",
        "x.name",
        "x(1)",
        "foo(x)",
        "sin(1,2)",
        "True",
        "9" * 120,
        "9**(100+1)",
        "x**(9**9)",
        "(x**30)**30",
        "(x+y+z+w+v)**45",
        "2**(10000000*x)",
        "123456789e-9999",
        "_" * 300,
        "(" * 50 + "x" + ")" * 50,
        "log(0)",
        "log(-1)",
        "log(5,1)",
        "exp(99999999)",
        "tan(pi/2)",
        "1/tan(pi/2)",
        "1/log(1-1)",
        "1/(1/(x-x))",
        "a+" * 5000 + "a",
        "-" * 96 + "x",
    ],
)
def test_symbolic_physics_invalid_inputs_are_rejected(raw):
    assert phys._parse_phys_ast_sympy(raw) is None


@pytest.mark.parametrize("raw", ["9**9**9", "9**(9**9)", "x**(2**30)"])
def test_tower_is_rejected_before_any_exponentiation(raw, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Power tower reached symbolic arithmetic")

    monkeypatch.setattr(sp.Integer, "__pow__", unexpected)
    assert phys._parse_phys_ast_sympy(raw) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2**-3", sp.Rational(1, 8)),
        ("sqrt(2)/2", sp.sqrt(2) / 2),
        ("1.00000000000000001", sp.Rational(100000000000000001, 10**17)),
        ("1.6e-19", sp.Rational(16, 10**20)),
        ("10**(-19)", sp.Rational(1, 10**19)),
        ("m*c**2", sp.Symbol("m", real=True) * sp.Symbol("c", real=True) ** 2),
        ("sin(pi/2)", sp.S.One),
        ("log(8,2)", sp.Integer(3)),
        ("exp(-x)", sp.exp(-sp.Symbol("x", real=True))),
    ],
)
def test_small_physics_literals_are_exact(raw, expected):
    assert phys._parse_phys_ast_sympy(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "1/0",
        "1/(1/0)",
        "1e-9999999",
        "(-1)^(1/2)",
        "0^0",
        "1# discarded",
        "0xff",
        "9" * 110,
        "9^101",
        "(2^24)^24",
        "9^9^9",
        "1+" * 5000 + "1",
        "(" * 50 + "1" + ")" * 50,
        "sqrt(-1)",
        "tan(pi/2)",
        "nan",
        "True",
    ],
)
def test_numeric_channel_rejects_invalid_or_oversized_work(raw):
    assert phys._safe_eval_numeric(raw) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.6e-19", Fraction(16, 10**20)),
        ("1.00000000000000001", Fraction(100000000000000001, 10**17)),
        ("1/4", Fraction(1, 4)),
        ("sqrt(1e-30)", Fraction(1, 10**15)),
        ("sqrt(4/9)", Fraction(2, 3)),
        ("2^(-3)", Fraction(1, 8)),
    ],
)
def test_scalar_rationals_preserve_their_physical_scale(raw, expected):
    assert phys._safe_eval_numeric(raw) == expected


@pytest.mark.parametrize(
    "unit", ["m^100", "(cm^10)^10", "((nm^8)^8)^8", "(" * 40 + "m" + ")" * 40, "kg*" * 200 + "m"]
)
def test_dimension_and_scale_growth_are_capped(unit):
    assert phys._parse_unit_expr(unit) is None


def test_invalid_quantities_reject_before_symbolic_fallback(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Oversized quantity reached symbolic evaluation")

    monkeypatch.setattr(phys, "_check_symbolic_physics_equiv", unexpected)
    started = monotonic()
    for bad in [
        "a+" * 10000 + "1",
        "(" * 2000 + "1" + ")" * 2000,
        r"\sqrt{" * 2000 + "1" + "}" * 2000,
        "中文" * 8000,
    ]:
        assert not phys.verify_physics_answer("1", bad).passed
        assert phys.parse_quantity_with_unit_meta(bad) is None
    assert monotonic() - started < 1


@pytest.mark.parametrize(
    "raw", ["1/(1/0)", "0^0", "sqrt(-1)", "1/0", "__import__('os')", "2 #ignore", "foo(2)"]
)
def test_exact_text_cannot_rescue_an_invalid_expression(raw):
    assert not phys.verify_physics_answer(raw, raw).passed


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("f*o*o*x", "foo(x)"),
        ("s*p*a*m*x", "spam(x)"),
        ("0", "1/(1/(5-5))"),
        ("1", "0**0"),
        ("1", "x/0*0+1"),
        ("1", "2**0#typo"),
    ],
)
def test_symbolic_fallback_does_not_turn_invalid_functions_into_products(expected, answer):
    assert not phys.verify_physics_answer(expected, answer, checker="check_symbolic_formula").passed


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("m*g*(h_1-h_2)", "mg(h1-h2)"),
        ("m*c^2", "mc²"),
        ("v_0*t+a*t^2/2", r"v_0 t+\frac{1}{2}at^2"),
        ("F*(L_1+L_2)", "F(L_1+L_2)"),
        ("E=m*c^2", "E=mc^2"),
        (r"\frac{1}{2}mv^2", "m*v^2/2"),
    ],
)
def test_physics_notation_still_accepts_conventional_products(expected, answer):
    assert phys.verify_physics_answer(expected, answer, checker="check_symbolic_formula").passed


@pytest.mark.parametrize(
    "raw",
    ["nan", "NaN", "zoo", "inf", "True", "False", "None", "__SCI0__", "sin(", "∞", "9**(10000)"],
)
def test_nonfinite_or_bad_literals_are_never_valid_physics_labels(raw):
    assert not phys.verify_physics_answer(raw, raw).passed


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("m*g*(h_1-h_2)", "mg(h₁−h₂)"),
        ("v_0*t", "v₀ t"),
        ("x_12^2", "x₁₂²"),
        ("1.6e-19", "1.6×10⁻¹⁹"),
        (r"\Delta U/\Delta I", "ΔU/ΔI"),
        ("2*pi*r", r"2\pi r"),
    ],
)
def test_symbolic_unicode_products_and_indices(expected, answer):
    assert phys.verify_physics_answer(expected, answer, checker="check_symbolic_formula").passed


@pytest.mark.parametrize("value", ["向右", "增大", "A", "West"])
def test_ordinary_physics_labels_remain_valid(value):
    assert phys.verify_physics_answer(value, value).passed


@pytest.mark.parametrize("bad", ["0/0", "1/(1/0)", "0^0", "sqrt(-4)", "1/0", "foo(1)", "NaN"])
def test_a_tuple_cannot_approve_an_unparseable_component(bad):
    pair = f"({bad}, 1 m)"
    assert not phys.verify_physics_answer(pair, pair).passed


def test_time_budget_covers_each_arithmetic_node(monkeypatch):
    from types import SimpleNamespace

    ticks = iter(i * 0.3 for i in range(40))
    monkeypatch.setattr(phys, "time", SimpleNamespace(monotonic=lambda: next(ticks)), raising=False)
    assert phys._safe_eval_numeric("1+2") is None
    assert phys._parse_phys_ast_sympy("m*v**2/2") is None
    assert phys.parse_quantity_with_unit_meta("1 m") is None


@pytest.mark.parametrize("checker", ["check_closed_choice", "check_symbolic_formula", ""])
@pytest.mark.parametrize("bad", ["foo(x)", "1/0", "0**0", "1/(1/0)"])
def test_fallback_labels_cannot_erase_bad_arithmetic(checker, bad):
    assert not phys.verify_physics_answer(bad, bad, checker=checker).passed


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("A", "a"),
        ("A", "(A)"),
        ("虚像，正立", "虚像、正立"),
        ("清晰", "清晰。"),
        ("1", "1"),
        ("小车2向右", "小车2向右"),
    ],
)
def test_closed_choice_still_matches_option_labels(expected, answer):
    assert phys.verify_physics_answer(expected, answer, checker="check_closed_choice").passed


@pytest.mark.parametrize(
    ("expected", "given", "passed"),
    [
        ("P == V", "P == V", True),
        ("P == V", "P=V", True),
        ("I_1 + I_2 = I_3", "I_1+I_2==I_3", True),
        ("P_1V_1 = P_2V_2", "P_1V_1=P_2V_2", True),
        ("W = Pt", "W=P*t", True),
        ("P==V", "P===V", False),
        ("P==V", "P==Q", False),
        ("P==V", "P=0/0", False),
        ("P==0/0", "P==0/0", False),
    ],
)
def test_physics_equations_are_validated_even_with_a_double_equals(expected, given, passed):
    assert phys.verify_physics_answer(expected, given, subject_id="h_phys").passed is passed
