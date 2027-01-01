"""The diagram verifier must reject non-numeric claims instead of skipping them."""

from dataclasses import asdict
import json

import pytest

from deeptutor.learning.atlas.kit_v2 import geom_sympy_verifier as geom

verify = geom.verify_and_repair_physics_spec

_CASES = [
    ("inclined_plane", "applied_f", "Gx"),
    ("pulley_rope", "m1", "T"),
    ("spring_oscillator", "x", "F"),
    ("basic_circuit", "emf", "I"),
    ("em_field", "q", "R"),
    ("optics_lens", "u", "v"),
]
_BAD = [
    "NaN",
    "-inf",
    float("nan"),
    float("inf"),
    "1e9999",
    "1e-9999",
    "9**9**9",
    "not a number",
    False,
    None,
    {},
    10**400,
]


@pytest.mark.parametrize("primitive,field,claim", _CASES)
@pytest.mark.parametrize("bad", _BAD)
def test_bad_numeric_claim_is_not_success_or_an_auto_repair(primitive, field, claim, bad):
    result = verify(primitive, claimed={claim: bad})
    assert not result.ok and result.needs_retry and result.diagnostics
    assert not result.repairs and result.corrected_payload is None
    json.dumps(asdict(result), allow_nan=False)


@pytest.mark.parametrize("primitive,field,claim", _CASES)
@pytest.mark.parametrize("bad", _BAD)
def test_invalid_physics_input_is_a_structured_failure(primitive, field, claim, bad):
    result = verify(primitive, {field: bad})
    assert not result.ok and result.needs_retry and result.diagnostics
    assert result.corrected_payload is None
    json.dumps(asdict(result), allow_nan=False)


@pytest.mark.parametrize("primitive,field,claim", _CASES)
def test_recover_and_repair_finite_numeric_text(primitive, field, claim):
    assert verify(primitive).ok
    assert not verify(primitive, claimed={claim: "undefined"}).ok
    result = verify(primitive, claimed={claim: "1.23456789e3"})
    assert result.ok and result.repairs and result.corrected_payload
    assert result.repairs[0].target_id == primitive
    json.dumps(asdict(result), allow_nan=False)


@pytest.mark.parametrize("tol", [0, -1, False, "1e-6", float("inf"), float("nan")])
def test_physics_tolerance_must_be_a_positive_finite_number(tol):
    result = verify("inclined_plane", tol=tol)
    assert not result.ok and result.needs_retry and result.diagnostics


@pytest.mark.parametrize(
    "primitive,params",
    [
        ("pulley_rope", {"incline": {"angle_deg": "NaN"}, "mode": "incline_hanging"}),
        ("em_field", {"mode": "electric_deflection", "plate_length": "NaN"}),
        ("basic_circuit", {"R1": "1e9999999"}),
        ("spring_oscillator", {"x": "0" * 256}),
        ("inclined_plane", {"applied_f": "1#0"}),
        ("optics_lens", {"u": "1" * 110}),
    ],
)
def test_aliases_and_bounded_numeric_notation(primitive, params):
    result = verify(primitive, params)
    assert not result.ok and result.needs_retry and result.diagnostics
