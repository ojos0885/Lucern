"""Limits apply to both the K-12 expression parser and discrete counting paths."""

from time import monotonic

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import math_school as school


@pytest.mark.parametrize(
    "raw",
    [
        "0**0",
        "1/0",
        "1/(1/0)",
        "1/(x-x)",
        "1/(1/(x-x))",
        "sqrt(-1)",
        "log(0)",
        "log(-1)",
        "log(1,1)",
        "1/log(1)",
        "tan(pi/2)",
        "0x20",
        "True",
        "0b101",
        "1 # 2",
        "nan",
        "inf",
        "1e-400",
        "9" * 120,
        "10^99999",
        "(x^30)^30",
        "9**(8**2)",
        "x**(9**9)",
        "x^2^3",
        "x^100001",
        "exp(123456)",
        "sin(" * 10 + "x" + ")" * 10,
        "(" * 40 + "2" + ")" * 40,
        "-" * 35 + "1",
        "1+" * 2048 + "1",
        "x.__class__",
        "unknown(x)",
        "other(1)",
        "sqrt(x,2)",
        "sin(1,2)",
        "x[0]",
        "f(x,3)",
    ],
)
def test_undefined_or_unsupported_school_scalars(raw):
    assert school._parse_safe_sympy(raw) is None


@pytest.mark.parametrize(
    ("source", "value"),
    [
        (r"\frac{-1}{2}", -sp.Rational(1, 2)),
        ("1/√2", sp.sqrt(2) / 2),
        ("1.00000000000000001", sp.Rational(100000000000000001, 10**17)),
        ("sqrt(2)/2", sp.sqrt(2) / 2),
        ("1.3e-5", sp.Rational(13, 10**6)),
        ("sin(pi/2)", sp.S.One),
        ("log(8,2)", sp.Integer(3)),
        ("(x+1)**2", (sp.Symbol("x", real=True) + 1) ** 2),
        ("2(x+3)", 2 * (sp.Symbol("x", real=True) + 3)),
    ],
)
def test_legitimate_small_school_scalars(source, value):
    assert school._parse_safe_sympy(source) == value


def test_special_symbols_stay_context_sensitive():
    assert school._parse_safe_sympy("i^2", allow_complex_i=True) == -1
    assert school._parse_safe_sympy("i^2") == sp.Symbol("i", real=True) ** 2
    assert school._parse_safe_sympy("e^2", bare_e_symbol=True) == sp.Symbol("e", real=True) ** 2
    assert school._parse_safe_sympy("e^2") == sp.E**2


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("C(5,2)", 10),
        ("C_6^3", 20),
        (r"C_{10}^{4}", 210),
        (r"\binom{8}{2}", 28),
        ("A_5^2", 20),
        ("A(6,3)", 120),
        ("C(7,0)", 1),
        ("C(5,2)+C(5,3)", 20),
    ],
)
def test_bounded_counts(raw, expected):
    assert school._eval_counting_sympy(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "C(10000000,5000000)",
        r"\binom{100000000}{10000000}",
        "binomial(10000000,10000000)",
        "A(1000000,30)",
        "factorial(1000000)",
        "C(9**9,9**9)",
        "C(1001,2)",
        "A_999999^5",
    ],
)
def test_oversized_counts_never_reach_combinatorial_arithmetic(raw, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unbounded argument passed to SymPy")

    monkeypatch.setattr(sp, "binomial", forbidden)
    monkeypatch.setattr(sp, "factorial", forbidden)
    assert school._eval_counting_sympy(raw) is None


@pytest.mark.parametrize(
    ("expected", "bad"),
    [
        ("1", "0^0"),
        ("0", "1/(1/0)"),
        ("0", "1e-9999"),
        ("1", "1#ignored"),
        ("2", "2+(1/0-1/0)"),
        ("1", "1.00000000000000001"),
        ("1/0", "1/0"),
        ("unknown(2)", "unknown(2)"),
        ("0", "1/(1/(x-x))"),
        ("1", "1.0e0#garbage"),
        ("1", "True"),
        ("nan", "nan"),
        ("1", "1/0*0+1"),
    ],
)
def test_no_fallback_can_approve_invalid_school_arithmetic(expected, bad):
    result = school.verify_math_school_answer(
        expected, bad, checker="check_sign_flip", subject_id="j_math"
    )
    assert result is None or not result.passed


def test_early_input_limits(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Oversized input reached token conversion")

    monkeypatch.setattr(school, "latex_to_python_v2", forbidden)
    t0 = monotonic()
    for raw in (
        "1+" * 8192 + "1",
        "(" * 2000 + "1" + ")" * 2000,
        "中" * 20000,
        r"\sqrt{" * 5000 + "1" + "}" * 5000,
    ):
        result = school.verify_math_school_answer(
            "1", raw, checker="check_sign_flip", subject_id="j_math"
        )
        assert result is not None and not result.passed
        assert school._parse_safe_sympy(raw) is None
        assert school._eval_counting_sympy(raw) is None
    assert monotonic() - t0 < 1


@pytest.mark.parametrize(
    "raw",
    [
        "1/(ln(2)+ln(3)-ln(6))",
        "1/(sin(1)^2+cos(1)^2-1)",
        "0/(ln(2)+ln(3)-ln(6))",
        "2^(5000+x)",
        "exp(5000+x)",
        "(ln(2)+ln(3)-ln(6))^0",
        "1+0*(1/(ln(2)+ln(3)-ln(6)))",
    ],
)
def test_school_preserves_implicit_zero_and_exponent_checks(raw):
    assert school._parse_safe_sympy(raw) is None


@pytest.mark.parametrize(
    ("a", "b", "valid"),
    [
        ("1.0", "1000000*ln(2)", False),
        ("1000000*ln(2)", "500000*ln(4)", True),
        ("ln(2)+ln(3)-ln(6)", "0", True),
        ("1e-60*ln(2)", "0", False),
    ],
)
def test_school_symbolic_log_comparison(a, b, valid, monkeypatch):
    original = sp.simplify

    def protected(expr, *args, **kwargs):
        if (
            isinstance(expr, sp.Basic)
            and expr.has(sp.log)
            and any(abs(r.p) > 4096 or r.q > 4096 for r in expr.atoms(sp.Rational))
        ):
            pytest.fail("Large log coefficients reached direct simplification")
        return original(expr, *args, **kwargs)

    monkeypatch.setattr(sp, "simplify", protected)
    left, right = school._parse_safe_sympy(a), school._parse_safe_sympy(b)
    assert left is not None and right is not None
    assert school._sympy_equiv(left, right) is valid


@pytest.mark.parametrize(
    "raw,value",
    [
        ("i^{2025}", sp.I),
        ("i^2026", -1),
        ("i^{-2025}", -sp.I),
        ("(-i)^2025", -sp.I),
        ("i^1000000", 1),
        ("2*i^2025+1", 1 + 2 * sp.I),
    ],
)
def test_bounded_imaginary_unit_period(raw, value):
    assert school._parse_safe_sympy(raw, allow_complex_i=True) == value
    assert school._parse_safe_sympy(raw, allow_complex_i=False) is None


@pytest.mark.parametrize(
    "raw",
    [
        "i^1000001",
        "i^(-1000001)",
        "i^2025.00000000000000001",
        "i^(9**9**9)",
        "(i+1)^2025",
        "(2*i)^2025",
        "x^2025",
        "2^2025",
        "i^(i^2025)",
    ],
)
def test_only_a_literal_integer_and_an_actual_unit_get_period_reduction(raw):
    assert school._parse_safe_sympy(raw, allow_complex_i=True) is None


@pytest.mark.parametrize(
    "label,other",
    [
        (r"$\{(0,3),(2,5)\}$", r"$\{(0,3),(2,-5)\}$"),
        (r"$14^\circ$", r"$-14^\circ$"),
        (r"北偏东 $17^\circ$", r"北偏西 $17^\circ$"),
        (r"先经过 $B$，$-3<-2$", r"先经过 $B$，$-3>-2$"),
        (r"最大值为 $5$，没有最小值", r"最小值为 $5$，没有最大值"),
        (r"$f(b)-f(a)=(b-a)(a+b-4)>0$", r"$f(b)-f(a)=(b-a)(a+b-4)<0$"),
        (r"$x=-1$ 或 $x=5$", r"$x=-1$ 且 $x=5$"),
        (
            r"定义域 $\mathbb R$，值域 $[\ln 2,+\infty)$",
            r"定义域 $\mathbb R$，值域 $(\ln 2,+\infty)$",
        ),
        (r"$B(3,4/9)$", r"$B(4/9,3)$"),
    ],
)
def test_published_school_option_preserves_literal_wording(label, other):
    def grade(submission):
        return school.verify_math_school_answer(
            label, submission, checker="choice.exact_with_misconception", subject_id="h_math"
        )

    assert grade(label).passed
    assert not grade(other).passed


@pytest.mark.parametrize(
    "raw",
    [
        "1/0",
        "nan",
        "unknown(2)",
        "0**0",
        "1e-400",
        "9**9**9",
        r"$1/0$",
        r"$unknown(2)$",
        r"$\badcommand{1},2$",
        r"北偏东 $1/0$",
        r"最大值为 $1",
        "结论 unknown(2)",
        "$1, 2$#comment",
    ],
)
def test_scalar_or_invalid_notation_is_not_a_prose_option(raw):
    for check in ("choice.exact_with_misconception", "check_sign_flip"):
        result = school.verify_math_school_answer(raw, raw, checker=check, subject_id="j_math")
        assert result is None or not result.passed


@pytest.mark.parametrize(
    "reference,bad",
    [
        ("x < -2 或 x > 1", "x < -2 且 x > 1"),
        ("x<1或x>3", "x<1或x>=3"),
        ("x < -3 或 x > 2", "x < -3 或 x > -2"),
    ],
)
def test_disjoint_school_inequalities_are_not_scalar_text(reference, bad):
    def grade(expected, submission):
        return school.verify_math_school_answer(
            expected, submission, checker="check_ineq_system", subject_id="j_math"
        )

    assert grade(reference, reference).passed
    assert not grade(reference, bad).passed
    for invalid in ("x<1或", "或x>3", "x>1或或x<2", "x>1或x<1/0", "x>1或x<nan"):
        assert not grade(invalid, invalid).passed


@pytest.mark.parametrize(
    "label,wrong",
    [
        (r"$\{(0,3),(2,5)\}$", r"$\{(0,3),(5,2)\}$"),
        (r"北偏东 $17^\circ$", r"北偏东 $71^\circ$"),
        ("x < -2 或 x > 1", "x < -2 或 x < 1"),
    ],
)
def test_choice_and_inequality_labels_through_dispatch(label, wrong):
    from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

    checker = "check_ineq_system" if label.startswith("x ") else "choice.exact_with_misconception"

    def check(reference, response, **kwargs):
        return dispatch_stem_answer(
            reference, response, subject_id="j_math", checker=checker, **kwargs
        )

    assert check(label, label).passed
    assert not check(label, wrong).passed
    assert not check(label, label, distractor_misconceptions={label: "incorrect_choice"}).passed
    assert not check("1/0", "1/0").passed


@pytest.mark.parametrize(
    "label", ["64", "-17", "0", "3.25", ".125", "$64$", r"$-0.25$", "2/3", "-3/4"]
)
def test_literal_numeric_choices_do_not_invoke_a_symbolic_solver(monkeypatch, label):
    from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

    def forbidden(*args, **kwargs):
        pytest.fail("Matching an identical finite numeric option reached the symbolic solver")

    with monkeypatch.context() as scope:
        scope.setattr(school, "_parse_safe_sympy", forbidden)
        result = dispatch_stem_answer(
            label, label, subject_id="h_math", checker="choice.exact_with_misconception"
        )
    assert result is not None and result.passed
    wrong = dispatch_stem_answer(
        label, "-" + label, subject_id="h_math", checker="choice.exact_with_misconception"
    )
    if label != "0":
        assert not wrong.passed


@pytest.mark.parametrize(
    "bad",
    [
        "1/0",
        "1/00",
        "$1/0$",
        "0/0",
        "0^0",
        "1e-400",
        r"$1e-400$",
        "$nan$",
        "64..",
        "$64",
        "64$",
        "$1/0",
        "1" + "0" * 110,
    ],
)
def test_raw_invalid_values_are_not_numeric_options(bad):
    assert not school._school_option_label(bad)
