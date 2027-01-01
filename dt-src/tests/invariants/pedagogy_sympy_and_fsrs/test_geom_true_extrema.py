"""A horizontal tangent alone does not certify an extremum."""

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
    "fn,x0",
    [
        ("x^3", 0),
        ("x^5", 0),
        ("(x-1)^7", 1),
        ("-(x+2)^3", -2),
        ("x*abs(x)", 0),
        ("sin(x)^3", 0),
        ("sin(x)-x", 0),
        ("x-cos(x)*x", 0),
        ("x^3*(1+x^2)", 0),
    ],
)
def test_stationary_inflection_is_not_an_extremum(fn, x0):
    result = _check({"kind": "fn_extremum", "fn": fn, "point": "P"}, x0, 0)
    assert not result.ok and result.diagnostics and result.needs_retry


@pytest.mark.parametrize(
    "fn,x0",
    [
        ("x^2", 0),
        ("x^4", 0),
        ("(x-1)^6", 1),
        ("-(x+2)^8", -2),
        ("abs(x)", 0),
        ("-abs(x)", 0),
        ("sin(x)^2", 0),
        ("cos(x)-1", 0),
        ("x^4*(1+x^2)", 0),
        ("x^12", 0),
        ("x^2*exp(x)", 0),
    ],
)
def test_true_extrema_including_flat_and_nonsmooth_points(fn, x0):
    result = _check({"kind": "fn_extremum", "fn": fn, "point": "P"}, x0, 0)
    assert result.ok and not result.repairs


def test_repair_selects_an_extremum_instead_of_a_nearer_stationary_inflection():
    # f'(x)=12*x^2*(x-1) has a double root at zero and a simple one at 1.
    result = _check({"kind": "fn_extremum", "fn": "3*x^4-4*x^3", "point": "P"}, 0.1, 0)
    assert result.ok and result.repairs
    p = result.corrected_payload["nodes"][0]
    assert p["x"] == pytest.approx(1.0) and p["y"] == pytest.approx(-1.0)
