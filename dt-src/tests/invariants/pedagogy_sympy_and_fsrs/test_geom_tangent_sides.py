"""A symbolic derivative at a cusp can return a finite midpoint slope."""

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
    "fn,x0,y0,k",
    [
        ("abs(x)", 0, 0, 0),
        ("Abs(x-1)", 1, 0, 0),
        ("sqrt(x^2)", 0, 0, 0),
        ("x+abs(x)", 0, 0, 1),
        ("abs(sin(x))", 0, 0, 0),
        ("max(x,-x)", 0, 0, 0),
        ("min(x,-x)", 0, 0, 0),
        ("max(0,x)", 0, 0, 0.5),
        ("min(0,x)", 0, 0, 0.5),
        ("sqrt(x)^2", 0, 0, 1),
        ("sqrt(1-x)^2", 1, 0, -1),
        ("x+0*asin(x)", 1, 1, 1),
        ("x+0*acos(x)", -1, -1, 1),
        ("x+0*sqrt(x^3)", 0, 0, 1),
        ("x+0*sqrt(sin(x))", 0, 0, 1),
        ("atan2(x,-1)", 0, 3.141592653589793, -1),
    ],
)
def test_no_finite_two_sided_slope(fn, x0, y0, k):
    out = _check({"kind": "fn_tangent", "fn": fn, "x0": x0, "y0": y0, "slope": k})
    assert not out.ok and out.diagnostics and out.needs_retry


@pytest.mark.parametrize(
    "fn,x0,y0,k",
    [
        ("abs(x)", -1, 1, -1),
        ("sqrt(x^2)", 2, 2, 1),
        ("(x-1)*abs(x-1)", 1, 0, 0),
        ("abs(sin(x))^2", 0, 0, 0),
        ("abs(x^3)", 0, 0, 0),
        ("abs(x^2)", 0, 0, 0),
        ("max(x,-x)", -2, 2, -1),
        ("min(0,x)", -1, -1, 1),
        ("max(x,x+x^2)", 0, 0, 1),
        ("x+0*sqrt(x^2)", 0, 0, 1),
        ("x+0*sqrt(x^4)", 0, 0, 1),
        ("sqrt(1+x)^2", 0, 1, 1),
        ("sqrt(1-x)^2", 0, 1, -1),
        ("x+0*sqrt(1-cos(x))", 0, 0, 1),
        ("x+asin(x)", 0, 0, 2),
        ("atan2(x,1)", 0, 0, 1),
        ("0*abs(x)", 0, 0, 0),
        ("1+0*sqrt(x-x)", 0, 1, 0),
    ],
)
def test_matching_one_sided_slopes_still_accepted(fn, x0, y0, k):
    def tangent(slope):
        return _check({"kind": "fn_tangent", "fn": fn, "x0": x0, "y0": y0, "slope": slope})

    assert tangent(k).ok
    assert not tangent(k + 1).ok


def test_nonreal_neighborhood_is_rejected_by_the_public_process_boundary():
    # SymPy may already expose the imaginary unit during construction.
    result = geom.verify_and_repair_geom_scene(
        _scene(),
        constraints=[{"kind": "fn_tangent", "fn": "x+0*sqrt(-x^2)", "x0": 0, "y0": 0, "slope": 1}],
    )
    assert not result.ok and result.needs_retry and result.diagnostics
    assert result.diagnostics[0]["code"] not in {"SYMPY_UNAVAILABLE", "SYMPY_TIMEOUT"}
