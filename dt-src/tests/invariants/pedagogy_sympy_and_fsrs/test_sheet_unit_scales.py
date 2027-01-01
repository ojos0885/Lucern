"""Inline unit powers and prefixes must scale the entire measurement."""

from deeptutor.reading import sheet_sympy_check as checker


def test_area_volume_and_speed_prefixes():
    valid = [
        "1 m² = 10000 cm²",
        "1 cm² = 1e-4 m^2",
        "1 m³=1000000 cm^3",
        r"1\,\mathrm{m}^{2}=10000\,\mathrm{cm}^{2}",
        "1 dm³ = 1 L",
        "1 L = 1000 mL",
        "1 L = 1000 cm³",
        "1 m³ = 1000 L",
        "1 m/s = 100 cm/s",
        "1 m/s² = 100 cm/s²",
        r"1\,\mathrm{m/s^2} = 100\,\mathrm{cm/s^2}",
        "2 ms=0.002 s",
        "4 μm=4000 nm",
        "1 kPa=1000 Pa",
        "2 MW=2000 kW",
        r"1\,\mathrm{m^3}=1000\,\mathrm{L}",
    ]
    invalid = [
        "1 m²=1 cm²",
        "1 m³=1 cm³",
        "1 dm³=1000 L",
        "1 L=1 mL",
        "1 m/s=1 cm/s",
        "1 m/s²=1 cm/s²",
        "2 ms=2 s",
        "4 μm=4 nm",
        "1 kPa=1 Pa",
        "1 MW=1 kW",
    ]
    unsafe = [
        "0 m²=0 m",
        "0 m³=0 m²",
        "0 L=0 m",
        "0 m/s²=0 m/s",
        "0 m m=0 m",
        "0 m s=0 s",
        "0 kg kg=0",
        "1 s=1 unknown",
        r"0\,\text{unknown}=0",
        r"0\,\mathrm{kg}\,\mathrm{kg}=0",
    ]
    examples = valid + invalid + unsafe
    nodes = [{"id": str(i), "microExample": {"stem": s}} for i, s in enumerate(examples)]
    checker.check_deck_sympy({"pages": [{"nodes": nodes}]})
    got = [n["microExample"]["sympyVerified"] for n in nodes]
    assert [(case, status) for case, status in zip(valid, got) if status != "verified"] == []
    assert [
        (case, status) for case, status in zip(invalid, got[len(valid) :]) if status != "flagged"
    ] == []
    assert [
        (case, status) for case, status in zip(unsafe, got[-len(unsafe) :]) if status == "verified"
    ] == []
