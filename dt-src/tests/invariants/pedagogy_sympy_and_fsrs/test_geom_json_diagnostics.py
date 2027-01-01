"""Even negative results should survive the same strict JSON as an HTTP response."""

from dataclasses import asdict
import json
import math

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


def _failure(result):
    assert not result.ok and result.needs_retry and result.diagnostics
    assert result.corrected_payload is None
    payload = json.loads(json.dumps(asdict(result), allow_nan=False))
    assert not payload["ok"] and payload["diagnostics"][0]["code"]
    assert all(not c["passed"] or c["residual"] < c["tolerance"] for c in payload["checks"])
    assert not result.format_diagnostic_summary().startswith("SymPy verification passed")


@pytest.mark.parametrize(
    "constraint",
    [
        {"kind": "fn_root", "fn": "x^2+1", "point": "P"},
        {"kind": "fn_tangent", "fn": "sqrt(x)", "x0": 0, "slope": 0},
        {"kind": "definite_integral", "fn": "1/x", "a": -1, "b": 1, "value": 0},
        {"kind": "distance", "a": "P", "b": "missing", "value": 2},
        {"kind": "not_a_curve"},
    ],
)
def test_undefined_residuals_are_rejected_and_serializable(constraint):
    _failure(_check(constraint))


@pytest.mark.parametrize(
    "primitive,params",
    [
        ("unknown", {}),
        ("inclined_plane", {"m": 0}),
        ("optics_lens", {"f": 2, "u": 2}),
        ("spring_oscillator", {"k": 0}),
        ("pulley_rope", {"m1": -1}),
        ("em_field", {"m": 0}),
        ("basic_circuit", {"R": -1}),
    ],
)
def test_invalid_physics_domains_also_yield_strict_json(primitive, params):
    _failure(geom.verify_and_repair_physics_spec(primitive, params))


@pytest.mark.parametrize("tol", [0, -1, True, False, float("nan"), float("inf"), "1"])
def test_tolerance_is_not_a_boolean_or_nonfinite_number(tol):
    _failure(geom.verify_and_repair_geom_scene(_scene(), tol=tol))


@pytest.mark.parametrize("value", [float("inf"), float("nan"), -float("inf")])
def test_non_finite_free_point_cannot_enter_a_corrected_payload(value):
    _failure(geom.verify_and_repair_geom_scene(_scene(value)))


def test_worker_failure_retains_a_specific_diagnostic_across_the_public_process_boundary():
    result = geom.verify_and_repair_geom_scene(
        _scene(), constraints=[{"kind": "fn_on_curve", "fn": "1/(x-1)", "point": "P"}]
    )
    _failure(result)
    assert result.diagnostics[0]["code"] == "FN_DOMAIN_ERR"


def test_ordinary_mismatches_retain_their_measured_residuals():
    r = _check({"kind": "fn_tangent", "fn": "x^2", "x0": 1, "slope": 4})
    _failure(r)
    assert math.isclose(r.checks[0].residual, 2)
    assert math.isclose(r.max_residual, 2)


@pytest.mark.parametrize("raw", ["nan", "inf", "-Infinity", True])
def test_numeric_strings_do_not_bypass_free_point_validation(raw):
    _failure(geom.verify_and_repair_geom_scene(_scene(raw)))
    spatial = _scene()
    spatial["engine"] = "spatial3d"
    spatial["nodes"][0].update(op="point3_free", z=raw)
    _failure(geom.verify_and_repair_geom_scene(spatial))
