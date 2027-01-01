"""Explicit chemistry units carry dimensions and scales even when their values are equal."""

import pytest

from deeptutor.services.practice.stem_verifiers import chemistry as chem


@pytest.mark.parametrize(
    ("expected", "answer", "ok"),
    [
        ("1 kg", "1000 g", True),
        ("1 kg", "1 g", False),
        ("1 kg", "1", True),
        ("1", "1 kg", True),
        ("1 g", "1000 mg", True),
        ("1 g", "1 mg", False),
        ("1 g", "1 mol", False),
        ("0 g", "0 mol", False),
        ("0 g", "0 mg", True),
        ("0.1 mol", "100 mmol", True),
        ("0.1 mol", "0.1 mmol", False),
        ("1 L", "1000 mL", True),
        ("1 L", "1 mL", False),
        ("1 L", "1000 cm³", True),
        ("1 L", "1 mol/L", False),
        ("1 mol/L", "1 mol", False),
        ("1 mol/L", "1000 mmol/L", True),
        ("1 mol/L", "1 mmol/L", False),
        ("1 mol/L", "1 mol·L⁻¹", True),
        (r"1\,\mathrm{mol/L}", "1 mol/L", True),
        ("1 mol/(L*s)", "60 mol/(L*min)", True),
        ("1 mol/(L*s)", "1 mol/(L*min)", False),
        ("1 mol/(L*s)", "1 mol·L^{-1}·s^{-1}", True),
        ("1 mol/(L*s)", "1 mol/L", False),
        ("1 kPa", "1000 Pa", True),
        ("1 MPa", "1000 kPa", True),
        ("1 MPa", "1 kPa", False),
        ("1 kJ", "1000 J", True),
        ("1 kJ", "1 J", False),
        ("1 kJ", "1 kJ/mol", False),
        ("-2 kJ/mol", "-2000 J/mol", True),
        ("-2 kJ/mol", "2000 J/mol", False),
        ("-2 kJ/mol", "-2 J/mol", False),
        ("1 min", "60 s", True),
        ("1 min", "1 s", False),
        ("1 nm", "1000 pm", True),
        ("1 g/mL", "1 g/cm³", True),
        ("1 g/mol", "1 g", False),
        ("25 °C", "298.15 K", True),
        ("25 °C", "25 K", False),
        ("1.5 kg", "1500 mL", False),
        ("m=1 kg", "1000 g", True),
        ("m=1 kg", "1 g", False),
        ("1e-35 g", "1e-32 mg", True),
        ("1e-35 g", "0 mg", False),
        ("1e-35 g", "-1e-32 mg", False),
    ],
)
def test_chemistry_quantities(expected, answer, ok):
    res = chem.verify_chemistry_answer(
        expected, answer, checker="check_equilibrium_k", subject_id="h_chem"
    )
    assert res is not None and res.passed is ok


@pytest.mark.parametrize(
    "bad",
    [
        "1 kJkJ",
        "1 gg",
        "1 g kg",
        "1 s s",
        "1 mol mol",
        "1 mol/L g",
        "1 kJ/mol/mol",
        "1 kJ J",
        "1 mL L",
        "1 MPa Pa",
    ],
)
def test_duplicate_or_combined_suffixes_do_not_turn_into_a_number(bad):
    assert chem._parse_chem_decimal(bad) is None
    assert not chem.verify_chemistry_answer(
        "1", bad, checker="check_equilibrium_k", subject_id="h_chem"
    ).passed


@pytest.mark.parametrize(
    "bad",
    [
        "0 kJkJ",
        "0 kg kg",
        "0 mol mol",
        "0 gg",
        "0 g kg",
        "0 mol/L g",
        "0 kJ/mol/mol",
        "0 kJ J",
        "0 mL L",
        "0 MPa Pa",
        "0 kPa Pa",
    ],
)
@pytest.mark.parametrize("checker", ["check_equilibrium_k", "check_atom_balance", ""])
def test_zero_does_not_erase_invalid_units(bad, checker):
    res = chem.verify_chemistry_answer("0", bad, checker=checker, subject_id="h_chem")
    assert res is None or not res.passed


@pytest.mark.parametrize(
    ("expected", "answer", "ok"),
    [
        ("0 K", "0 ℃", False),
        ("0 ℃", "0 K", False),
        ("0 ℃", "273.15 K", True),
        ("273.15 K", "0 °C", True),
        ("0 K", "-273.15 °C", True),
        ("0 K", "-273.14 °C", False),
        ("0 kJ", "0 mol", False),
        ("0 mol", "0 g", False),
        ("0 Pa", "0 mol/L", False),
        ("0 J", "0 g", False),
        ("0 mg", "0", True),
        ("0", "0 mg", True),
        ("0 g", "0 kg", True),
        ("0", "0.00", True),
        ("0", "0*N_A", True),
        ("0", "N_A-N_A", True),
    ],
)
@pytest.mark.parametrize("checker", ["check_equilibrium_k", "check_atom_balance", ""])
def test_chem_zero_units(expected, answer, ok, checker):
    res = chem.verify_chemistry_answer(expected, answer, checker=checker, subject_id="h_chem")
    assert bool(res and res.passed) is ok


def test_chem_unit_suffix_overlaps_are_bounded():
    import time

    start = time.monotonic()
    assert chem._parse_chem_decimal("1" + "kJ" * 900 + "?") is None
    assert time.monotonic() - start < 1.0


@pytest.mark.parametrize(
    ("step", "ok"),
    [
        ("T = 25 ℃ = 298.15 K", True),
        ("T = 25 °C = 298.15 K", True),
        ("T = 298.15 K = 25 ℃", True),
        ("T = 25 ℃ = 25 K", False),
        ("T = 0 K = 0 °C", False),
        ("T = 0 ℃ = 273.15 K", True),
        ("m = 0 g = 0 mol", False),
        ("m = 0 kg = 0 mg", True),
        ("v = 0.3 mol/(L·min) = 0.005 mol/(L·s)", True),
        ("v = 0.3 mol/(L·min) = 0.3 mol/(L·s)", False),
        ("ΔH = -2 kJ/mol = -2000 J/mol", True),
        ("ΔH = -2 kJ/mol = -2 J/mol", False),
    ],
)
def test_step_units_and_scalar_units_agree(step, ok):
    result = chem.verify_chemistry_steps([step], subject_id="h_chem")
    assert result is not None and result["all_valid"] is ok


@pytest.mark.parametrize(
    ("expected", "answer", "ok"),
    [
        ("60 mol/(L*min)", "1 mol/(L*s)", True),
        ("1 mol/(L*s)", "60 mol/(L*min)", True),
        ("3600 mol/(L*h)", "1 mol/(L*s)", True),
        ("60 mol/(L*min)", "60 mol/(L*s)", False),
        ("1 mol/(L*s)", "1 mol/(L*h)", False),
        ("0 mol/(L*min)", "0 mol/(L*s)", True),
        ("60 mol/(L*min)", "1 s", False),
        ("1 mol/(L*s)", "60 min", False),
        ("1 s", "60 min", False),
        ("60 s", "1 min", True),
        ("1 mol/(L*s)", "60 s", False),
    ],
)
def test_rate_conversion_requires_compatible_dimensions(expected, answer, ok):
    res = chem.verify_chemistry_answer(
        expected, answer, checker="check_reaction_rate", subject_id="h_chem"
    )
    assert res is not None and res.passed is ok


@pytest.mark.parametrize(("profile", "ok"), [("university", False), ("senior", True)])
def test_rate_conversion_preserves_the_selected_relative_tolerance(profile, ok):
    result = chem.verify_chemistry_answer(
        "60 mol/(L*min)",
        "1.01 mol/(L*s)",
        checker="check_reaction_rate",
        subject_id="h_chem",
        strictness_profile=profile,
    )
    assert result.passed is ok


@pytest.mark.parametrize(
    ("expected", "answer", "ok"),
    [
        ("25%", "0.25", True),
        ("0.25", "25%", True),
        ("25%", "0.25 kg", False),
        ("0.25 mol", "25%", False),
        ("25%", "0.25 mol/L", False),
        ("0.25 s", "25%", False),
    ],
)
def test_percent_equivalence_does_not_discard_another_dimension(expected, answer, ok):
    result = chem.verify_chemistry_answer(
        expected, answer, checker="check_titration_quantitative", subject_id="h_chem"
    )
    assert result.passed is ok
