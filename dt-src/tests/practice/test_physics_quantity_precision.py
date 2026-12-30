"""Physics quantities retain their units, scale and sign even near zero."""

from fractions import Fraction
import math

import pytest

from deeptutor.services.practice.stem_verifiers.physics import (
    parse_quantity_with_unit,
    verify_physics_answer,
)


@pytest.mark.parametrize(
    ("expected", "given"),
    [
        ("1.6e-19", "0"),
        ("-1.6e-19", "1.6e-19"),
        ("1e-10", "2e-10"),
        ("0", "1e-12"),
        ("1e-20", "1e-50"),
        ("1.6e-19", "1e-19"),
        ("2e-9", "1.1e-9"),
        ("1e-25", "-1e-25"),
        ("1/10000000000000000", "1/100000000000000000"),
    ],
)
def test_symbolic_numeric_fallback_is_relative(expected, given):
    assert not verify_physics_answer(expected, given, checker="check_symbolic_formula").passed


@pytest.mark.parametrize(
    ("expected", "given"),
    [
        ("0 C", "1.6e-19 C"),
        ("0 J", "1 eV"),
        ("0 A", "1 pA"),
        ("0 m", "0 s"),
        ("0 N", "-1e-100 N"),
        ("0", "-1e-300"),
        ("0 m/s, 1 s", "0 kg, 1 s"),
        ("0 m, 1 s", "0 s, 1 s"),
        ("0 C,1 J", "1.6e-19 C, 1 J"),
        ("1e-19 C,1 J", "-1e-19 C,1 J"),
        ("1e-19 C, 5 m", "0 C,5 m"),
        ("0.1 m,1 s", "01 m,1 s"),
        ("1 eV", "-1.602176634e-19 J"),
        ("1e-20 m", "1e-20 s"),
    ],
)
def test_small_si_magnitudes_and_dimensions_are_not_interchangeable(expected, given):
    assert not verify_physics_answer(expected, given).passed


@pytest.mark.parametrize(
    ("expected", "given"),
    [
        ("1 eV", "1.602176634e-19 J"),
        ("1.6e-19 C", r"1.6\times10^{-19} C"),
        ("1.6e-19 C", "1.60×10⁻¹⁹ C"),
        ("1 eV", "1.602e-19 J"),
        ("0 m/s", "0 km/h"),
        ("1 m,1 pA", "100 cm, 1e-12 A"),
        ("-1.6e-19 C, 5 m", "-1.6×10⁻¹⁹ C,500 cm"),
        ("1/2 N", "0.5 kg·m·s⁻²"),
        ("1 N", "1000 g*m/s^2"),
        ("1 m", "100 cm"),
        ("1.4142 m", "sqrt(2) m"),
    ],
)
def test_equivalent_quantities_convert_to_si_and_tolerate_rounding(expected, given):
    assert verify_physics_answer(expected, given).passed


@pytest.mark.parametrize(
    ("source", "value"),
    [
        ("1 pA", 1e-12),
        ("sqrt(1e-30) m", 1e-15),
        ("1e-20*pi J", math.pi * 1e-20),
        ("sqrt(2)*1e-25 C", math.sqrt(2) * 1e-25),
        ("1e-26/3 A", 1e-26 / 3),
    ],
)
def test_public_parser_does_not_round_a_positive_si_quantity_to_zero(source, value):
    actual, _, _ = parse_quantity_with_unit(source)
    assert isinstance(actual, Fraction)
    assert actual > 0
    assert math.isclose(float(actual), value, rel_tol=1e-12, abs_tol=0)


@pytest.mark.parametrize(
    ("expected", "given", "unit", "required", "passes"),
    [
        ("5 m", "5", "m", True, True),
        ("5 m", "5", "", True, False),
        ("5 m", "500 cm", "", True, False),
        ("5 m", "500 cm", "", False, True),
        ("5", "5 cm", "m", False, False),
        ("5", "500 cm", "m", False, True),
        ("5", "5", "m", True, True),
        ("5", "5 s", "m", True, False),
        ("5 m", "5 s", "m", False, False),
    ],
)
def test_fixed_unit_suffix_does_not_overwrite_explicit_student_units(
    expected, given, unit, required, passes
):
    assert (
        verify_physics_answer(
            expected, given, unit_suffix=unit, enforce_target_unit=required
        ).passed
        is passes
    )


@pytest.mark.parametrize("tiny", ["1e-300*sqrt(2)*1e-300", "1e-300*sqrt(2)/1e300", "(1e-300)^1.5"])
def test_float_underflow_cannot_become_an_exact_zero(tiny):
    assert parse_quantity_with_unit(f"{tiny} C") is None
    assert not verify_physics_answer("0 C", f"{tiny} C").passed


@pytest.mark.parametrize(
    ("reading", "ok"),
    [
        ("0.9 nm/s", True),
        ("1 nm/s", True),
        ("1.1 nm/s", False),
        ("0.00000000324 km/h", True),
        ("-1.1 nm/s", False),
        ("-0.9 nm/s", True),
        ("0.9 nm", False),
    ],
)
def test_zero_speed_keeps_the_existing_si_readout_resolution(reading, ok):
    assert verify_physics_answer("0 m/s", reading, subject_id="h_phys").passed is ok
    assert verify_physics_answer("0 m/s,1 s", f"{reading},1 s", subject_id="h_phys").passed is ok
