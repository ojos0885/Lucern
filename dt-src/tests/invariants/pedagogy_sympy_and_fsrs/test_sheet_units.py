"""Real units in a worked example must not disappear into numerical equality."""

import pytest

from deeptutor.reading import sheet_sympy_check as checker


def _check(examples):
    nodes = [
        {"id": str(i), "microExample": {"stem": raw, "solutionSteps": []}}
        for i, raw in enumerate(examples)
    ]
    deck = {"pages": [{"nodes": nodes}]}
    checker.check_deck_sympy(deck)
    return [node["microExample"]["sympyVerified"] for node in nodes]


def test_same_or_compatible_sheet_units_convert_before_verification():
    cases = [
        "10 m + 5 m = 15 m",
        r"10\,\mathrm{m}+5\,\mathrm{m}=15\,\mathrm{m}",
        "5*2=10 N",
        r"5 * 2 = 10\,\mathrm{N}",
        "1 m=100 cm",
        r"1000\,\mathrm{g}=1\,\text{kg}",
        "1 h = 3600 s",
        "36 km/h=10 m/s",
        r"v = 36\,\mathrm{km/h} = 10\,\mathrm{m/s}",
        "1 m + 2 cm = 1.02 m",
        "1 kg + 500 g = 1.5 kg",
        "3 m^2 = 30000 cm^2",
        r"1000\,\mathrm{mA}=1\,\mathrm{A}",
        "1 kJ=1000 J",
        r"10\,\mathrm{m}/\mathrm{s}=36\,\mathrm{km}/\mathrm{h}",
        r"\frac{1}{2}\,\mathrm{m}=50\,\mathrm{cm}",
        r"1.6\times10^{-19}\,\mathrm{C}=1.6e-19 C",
    ]
    got = _check(cases)
    assert [pair for pair in zip(cases, got) if pair[1] != "verified"] == []


def test_different_units_or_scales_are_not_the_same_measurement():
    wrong = [
        "10 m=10 s",
        "0 m=0 s",
        "1 g=1 kg",
        "1 N=1 J",
        "1 m + 1 s=2 m",
        "1 m/s=1 m/s^2",
        "1 m^2=1 m",
        "1 m=1 cm",
        "1 kJ=1 J",
        "36 km/h=36 m/s",
        r"10\,\text{m}=10\,\mathrm{s}",
        r"1\,\mathrm{A}=1\,\text{mA}",
        r"5\,\mathrm{m/s}=5\,\mathrm{s/m}",
        r"2\,\mathrm{m}^2=4\,\mathrm{m}",
        r"2\,\mathrm{m}^{2}=4",
        r"2\,\mathrm{unknown}=2",
        r"1\text{1/0}=1",
        r"1\mathrm{not_a_unit}=1",
        r"1\,\operatorname{bad}=1",
    ]
    got = _check(wrong)
    assert [s for s, result in zip(wrong, got) if result == "verified"] == []
    assert got[2] == "flagged" and got[7] == "flagged"
