"""Euler's constant and pi are values in sheet formulas, not disposable unit markup."""

from deeptutor.reading import sheet_sympy_check as checker


def test_constants_stay_distinct_from_scientific_exponents_and_units():
    verified = [
        r"e=\exp(1)",
        r"e^2=\exp(2)",
        r"\mathrm{e}^2=e^2",
        r"2\mathrm{e}=2\exp(1)",
        r"\ln(\mathrm{e})=1",
        r"2e=2*exp(1)",
        r"2e+1=20",
        "1e-3=0.001",
        "1.5E+3=1500",
        "2e+pi=2*exp(1)+pi",
        r"\pi=\pi",
        "2π = 2*pi",
        r"2\pi\,\mathrm{m}=2*pi m",
        r"\sin(\pi)=0",
        r"\cos(\pi/2)=0",
        r"e\approx 2.71828",
    ]
    flagged = [
        r"e=1",
        r"2\mathrm{e}=2",
        r"2\mathrm{e}=2*pi",
        r"e^2=2",
        r"2\pi\,\mathrm{m}=2 m",
        r"e=2.71828",
        "1e-3=1/100",
        r"\pi=3.14",
        r"e=\pi",
    ]
    examples = verified + flagged
    nodes = [{"id": str(i), "microExample": {"stem": v}} for i, v in enumerate(examples)]
    checker.check_deck_sympy({"pages": [{"nodes": nodes}]})
    states = [node["microExample"]["sympyVerified"] for node in nodes]
    assert [s for s, x in zip(verified, states) if x != "verified"] == []
    assert [s for s, x in zip(flagged, states[len(verified) :]) if x != "flagged"] == []
