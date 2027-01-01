"""Integrate a real-valued curve only on the interval where it is defined."""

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
    "fn,a,b,value",
    [
        ("x+0*log(x)", 1, 2, 1.5),
        ("x+0*log(x)", 2, 1, -1.5),
        ("sqrt(x)^2", 0, 1, 0.5),
        ("(x-1)^2/(x-1)", 0, 2, 0),
        ("1/sqrt(x)", 0, 1, 2),
        ("log(x)", 0, 1, -1),
        ("(1-cos(x))/x^2", 1, 1, 0),
    ],
)
def test_real_interval_and_integrable_endpoints(fn, a, b, value):
    assert _check({"kind": "definite_integral", "fn": fn, "a": a, "b": b, "value": value}).ok


@pytest.mark.parametrize(
    "fn,a,b,value",
    [
        ("x+0*log(x)", -1, 1, 0),
        ("x+0*log(x)", 1, -1, 0),
        ("sqrt(x)^2", -1, 1, 0),
        ("sqrt(x^2-1)^2", -2, 2, 4 / 3),
        ("0*asin(x)", -2, 2, 0),
        ("0*acos(x)", -2, 2, 0),
        ("0*ln((x-0.1)^2-1e-22)", 0, 1, 0),
        ("0*log(1,x-1)", 0, 2, 0),
        ("0*(x-1)^(-1)", 1, 1, 0),
        ("0*ln(x)", 0, 0, 0),
        ("1/(x-1)", 0, 2, 0),
        ("x/(x^2-1)", -2, 2, 0),
        ("1/x", -1, 1, 0),
        ("1/x^2", -1, 1, -2),
        ("1/abs(x)", -1, 1, 0),
        ("tan(x)", 0, 3.141592653589793, 0),
    ],
)
def test_cancelled_branches_and_nonintegrable_poles(fn, a, b, value):
    result = _check({"kind": "definite_integral", "fn": fn, "a": a, "b": b, "value": value})
    assert not result.ok and result.needs_retry and result.corrected_payload is None
    assert any(d["code"] == "INTEGRAL_UNDEFINED" for d in result.diagnostics)


def test_integral_domain_checks_cross_the_public_process_boundary():
    result = geom.verify_and_repair_geom_scene(
        _scene(),
        constraints=[
            {"kind": "definite_integral", "fn": "sqrt(x)^2", "a": 0, "b": 1, "value": 0.5},
            {"kind": "definite_integral", "fn": "sqrt(x)^2", "a": -1, "b": 1, "value": 0},
        ],
    )
    assert not result.ok and result.needs_retry
    assert len(result.checks) == 2 and result.checks[0].passed and not result.checks[1].passed
    assert result.diagnostics[0]["code"] == "INTEGRAL_UNDEFINED"
