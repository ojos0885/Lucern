"""Non-finite values must never satisfy a tolerance check."""

import pytest

from deeptutor.learning.atlas.kit_v2 import geom_sympy_verifier as geom


def _scene(x=1, y=0):
    return {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test.geometry_domains",
        "engine": "analytic2d",
        "title_zh": "原函数定义域",
        "viewport": {"width": 640, "height": 400, "bounds": [-4, 4, -2, 6]},
        "params": [],
        "nodes": [{"id": "P", "op": "point_free", "x": x, "y": y}],
    }


def _check(constraint, x=1, y=0):
    # Only small fixed polynomials and elementary functions in direct worker tests.
    return geom._check_geom_scene(_scene(x, y), constraints=[constraint])


@pytest.mark.parametrize(
    "bad",
    [
        "NaN",
        "-nan",
        " +nAn ",
        "Inf",
        "-Infinity",
        "1e9999",
        float("nan"),
        float("inf"),
        False,
        "0_0",
        "bad",
    ],
)
@pytest.mark.parametrize(
    "kind,key",
    [
        ("fn_tangent", "x0"),
        ("fn_tangent", "y0"),
        ("fn_tangent", "slope"),
        ("definite_integral", "a"),
        ("definite_integral", "b"),
        ("definite_integral", "value"),
    ],
)
def test_claims_require_finite_numbers(kind, key, bad):
    if kind == "fn_tangent":
        c = {"kind": kind, "fn": "0*x", "x0": "1.0", "y0": "0", "slope": "0"}
    else:
        c = {"kind": kind, "fn": "0*x", "a": "0.0", "b": "1.0", "value": "0"}
    assert _check(c).ok
    result = _check({**c, key: bad})
    assert not result.ok and result.needs_retry
    assert result.corrected_payload is None and result.diagnostics


@pytest.mark.parametrize(
    "c,value",
    [
        ({"kind": "distance", "a": "O", "b": "P"}, 1),
        ({"kind": "angle_deg", "a": "P", "vertex": "O", "c": "Q"}, 90),
    ],
)
def test_nonfinite_claim_cannot_be_hidden_in_a_repair(c, value):
    scene = _scene()
    scene["nodes"].extend(
        [
            {"id": "O", "op": "point_free", "x": 0, "y": 0},
            {"id": "Q", "op": "point_free", "x": 0, "y": 1},
        ]
    )

    def verify(v):
        return geom.verify_and_repair_geom_scene(scene, constraints=[{**c, "value": v}])

    assert verify(str(value)).ok
    result = verify("nan")
    assert not result.ok and result.needs_retry and result.diagnostics
    assert not result.repairs and result.corrected_payload is None
    assert scene["nodes"][0]["x"] == 1


def test_numeric_input_caps_precede_parsing_and_dispatch(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Invalid claim reached symbolic execution")

    monkeypatch.setattr(geom.subprocess, "run", forbidden)
    for value in ("NaN", "0" * 2048, "1e9999999", True):
        c = {"kind": "definite_integral", "fn": "x", "a": 0, "b": 1, "value": value}
        result = geom.verify_and_repair_geom_scene(_scene(), constraints=[c])
        assert not result.ok and result.needs_retry
