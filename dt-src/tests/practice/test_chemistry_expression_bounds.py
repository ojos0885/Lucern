"""Resource limits and real arithmetic in chemistry's restricted scalar grammar."""

from decimal import Decimal
from time import monotonic

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import chemistry as chem


@pytest.mark.parametrize(
    ("source", "result"),
    [
        ("10^-14", sp.Rational(1, 10**14)),
        (r"10^{-1000}", sp.Rational(1, 10**1000)),
        ("0.0592", sp.Rational(592, 10000)),
        ("6.02e23", sp.Integer(602) * 10**21),
        ("1.8×10⁻⁵", sp.Rational(18, 10**6)),
        ("0.5N_A", sp.Symbol("NA") / 2),
        (r"\frac{N_A}{2}", sp.Symbol("NA") / 2),
        ("sqrt(4/9)", sp.Rational(2, 3)),
        ("lg(0.01)", -2),
        ("log(8,2)", 3),
        (r"-\lg 10^{-7}", 7),
        ("ln(1)", 0),
        ("2^(-3)", sp.Rational(1, 8)),
    ],
)
def test_bounded_chemistry_arithmetic(source, result):
    value = chem._chem_ast_to_sympy(source)
    assert value is not None and sp.simplify(value - result) == 0


@pytest.mark.parametrize(
    "bad",
    [
        "1/0",
        "0^0",
        "0^-1",
        "log(0)",
        "lg(-1)",
        "ln(0)",
        "log(1,1)",
        "log(2,0)",
        "sqrt(-1)",
        "sqrt(-1)^2",
        "1/(1/0)",
        "1/ln(1)",
        "1/ln(0)",
        "x^(1+10^3)",
        "(x^20)^20",
        "((1001/1000)^20)^20",
        "(a+b+c+d+e)^20",
        "9**9**9",
        "9**(9**9)",
        "10^1001",
        "x^(1000000*a)",
        "10^(-1001)",
        "1e9999",
        "1e-1001",
        "0e-1500",
        "True",
        "0x10",
        "NaN",
        "zoo",
        "inf",
        "1# trailing",
        "3_4",
        "_num0+0.5",
        "x.__class__",
        "__import__('x')",
        "unknown(2)",
        "(" * 44 + "1" + ")" * 44,
        "-" * 90 + "1",
        "1+" * 600 + "1",
        "9" * 120,
    ],
)
def test_undefined_or_over_budget_values_never_enter_chemistry_equivalence(bad):
    assert chem._chem_ast_to_sympy(bad) is None


@pytest.mark.parametrize("raw", ["0e-2000", "0e2000", "0.0e-100000000", "1e-1001"])
def test_even_zero_must_check_decimal_scale_before_fraction_allocation(raw, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unbounded Decimal reached Fraction construction")

    monkeypatch.setattr(chem, "Fraction", forbidden)
    assert chem._chem_ast_to_sympy(raw) is None
    assert chem._parse_chem_decimal(raw) is None


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("1e-1000", Decimal("1e-1000")),
        ("1e1000", Decimal("1e1000")),
        ("0e-3", Decimal(0)),
        (r"\frac{1}{8}", Decimal("0.125")),
        ("1.5×10⁻⁴", Decimal("0.00015")),
    ],
)
def test_decimal_bounds_keep_exact_scientific_notation(raw, value):
    assert chem._parse_chem_decimal(raw) == value


@pytest.mark.parametrize(
    ("reference", "answer", "accepted"),
    [
        ("1", "0^0", False),
        ("0", "1/ln(0)", False),
        ("1", "1#invalid", False),
        ("10^-3", "1e-3", True),
        ("N_A/2", "0.5N_A", True),
        ("0", "10^{-400} / 2", False),
        ("0", "10^{-400}", False),
        ("10^{-400}/2", "-10^{-400}/2", False),
    ],
)
def test_invalid_arithmetic_never_passes_the_equilibrium_checker(reference, answer, accepted):
    assert (
        chem.verify_chemistry_answer(
            reference, answer, checker="check_equilibrium_k", subject_id="h_chem"
        ).passed
        is accepted
    )


def test_chemistry_limits_before_scanning_or_rewriting(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unbounded input reached LaTeX rewriting")

    monkeypatch.setattr(chem, "_replace_balanced_latex_math_cmds", forbidden)
    start = monotonic()
    for raw in (
        "1+" * 9000 + "1",
        "(" * 5000 + "2" + ")" * 5000,
        "中文" * 8000,
        r"\sqrt{" * 5000 + "2" + "}" * 5000,
    ):
        assert chem._chem_ast_to_sympy(raw) is None
        assert chem._parse_chem_decimal(raw) is None
        result = chem.verify_chemistry_answer(
            "1", raw, checker="check_equilibrium_k", subject_id="h_chem"
        )
        assert result is not None and not result.passed
    assert monotonic() - start < 1


@pytest.mark.parametrize(
    "invalid", ["0^0", "1/0", "0^-1", "sqrt(-1)", "ln(0)", "1#ignored", "unknown(1)", "9**(2**8)"]
)
def test_chemistry_text_fallback_does_not_rescue_rejected_arithmetic(invalid):
    assert not chem.verify_chemistry_answer(
        invalid, invalid, checker="check_equilibrium_k", subject_id="h_chem"
    ).passed


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("[A]^2/[B]", "c(A)^2/c(B)"),
        ("1/4", "0.25"),
        ("4s^3", "4*s*s*s"),
        ("10^-14", "1E-14"),
    ],
)
def test_chemistry_quantity_and_concentration_equivalence(expected, answer):
    assert chem.verify_chemistry_answer(
        expected, answer, checker="check_equilibrium_k", subject_id="h_chem"
    ).passed


@pytest.mark.parametrize(
    "raw",
    [
        "1/(ln(2)+ln(3)-ln(6))",
        "0/(ln(2)+ln(3)-ln(6))",
        "1+0*(1/(ln(2)+ln(3)-ln(6)))",
        "(ln(2)+ln(3)-ln(6))^0",
        "log(2,1+ln(2)+ln(3)-ln(6))",
        "ln(ln(2)+ln(3)-ln(6))",
        "10^(x+5000)",
        "2^(x+100)",
    ],
)
def test_invalid_chemistry_logarithmic_identities_are_not_cancelled(raw):
    assert chem._chem_ast_to_sympy(raw) is None


def test_chemistry_positive_neighbours_of_simplified_logarithms():
    assert chem._chem_ast_to_sympy("ln(2)+ln(3)-ln(6)+1e-30") == sp.Rational(1, 10**30)
    assert chem._chem_ast_to_sympy("1/(ln(2)+ln(3)-ln(6)+1e-30)") == 10**30
