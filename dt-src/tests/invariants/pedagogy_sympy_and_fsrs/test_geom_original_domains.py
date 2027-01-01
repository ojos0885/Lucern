"""Check the original formula at both submitted and repaired coordinates."""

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


@pytest.mark.parametrize("kind", ["fn_root", "fn_on_curve", "fn_extremum", "fn_tangent"])
@pytest.mark.parametrize(
    "factor",
    [
        "(x-1)/(x-1)",
        "pow(x-1,-1)*(x-1)",
        "1+0*ln(x-1)",
        "1+0*sqrt(x-2)",
        "1+0*log(2,x)",
        "1+0*tan(pi*x/2)",
        "1+0*acos(x+1)",
        "1+0*atan2(x-1,x-1)",
        "1+0*asin(x+1)",
        "1+0*((x-1)^0)",
    ],
)
def test_cancelled_terms_do_not_define_an_invalid_point(kind, factor):
    def check(expr):
        target = {"x0": 1, "y0": 0, "slope": 0} if kind == "fn_tangent" else {"point": "P"}
        return _check({"kind": kind, "fn": f"(x-1)^2*({expr})", **target})

    assert check("x/x").ok
    result = check(factor)
    assert not result.ok and result.needs_retry and result.diagnostics
    assert result.corrected_payload is None


@pytest.mark.parametrize("kind", ["fn_root", "fn_extremum"])
def test_repair_skips_the_nearer_removed_root(kind):
    expr = "(x-1)^2*(x-3)/(x-1)" if kind == "fn_root" else "((x-2)^3/3-x)*(x-1)/(x-1)"
    result = _check({"kind": kind, "fn": expr, "point": "P"}, x=1.1)
    assert result.ok and result.repairs
    point = result.corrected_payload["nodes"][0]
    assert point["x"] == pytest.approx(3)


@pytest.mark.parametrize(
    "fn,point,y",
    [
        ("(x-1)^2/(x-1)", 2, 1),
        ("sqrt(x-1)^2", 1, 0),
        ("1/(x-1)", 2, 1),
        ("log(x,2)", 1, 0),
        ("asin(x)", 0, 0),
        ("ln(x)", 1, 0),
        ("atan2(x,1)", 0, 0),
        ("pow(x,0)", 1, 1),
        ("exp(log(x))", 1, 1),
    ],
)
def test_regular_point_on_same_curve_is_preserved(fn, point, y):
    result = _check({"kind": "fn_on_curve", "fn": fn, "point": "P"}, point, y)
    assert result.ok and not result.repairs


def test_original_domain_checks_fn_id_and_public_process_boundary():
    scene = _scene()
    scene["nodes"].insert(0, {"id": "F", "op": "fn_explicit", "expr": "(x-1)^2/(x-1)"})
    result = geom.verify_and_repair_geom_scene(
        scene, constraints=[{"kind": "fn_root", "fn_id": "F", "point": "P"}]
    )
    assert not result.ok and result.needs_retry
    assert result.diagnostics and result.diagnostics[0]["code"] not in {
        "SYMPY_TIMEOUT",
        "SYMPY_UNAVAILABLE",
    }
    assert result.corrected_payload is None


def test_explicit_decimal_in_a_denominator_is_compared_at_the_original_point():
    c = {"kind": "fn_on_curve", "point": "P", "fn": "(x-0.1)^2/(x-0.1)"}
    assert not _check(c, 0.1).ok
    assert _check(c, 0.2, 0.1).ok


@pytest.mark.parametrize("kind", ["conic_on_curve", "conic_tangent"])
@pytest.mark.parametrize(
    "equation",
    [
        "(x-1)^2/(x-1)+y",
        "x-1+y+0*ln(x-1)",
        "x-1+y+0*sqrt(y-1)",
        "x-1+y+0*log(x,y+1)",
        "x-1+y+0*acos(x+y+1)",
    ],
)
def test_implicit_curve_keeps_both_coordinate_domains(kind, equation):
    def check(expr):
        return _check({"kind": kind, "equation": expr, "point": "P"})

    assert check("x-1+y").ok
    result = check(equation)
    assert not result.ok and result.needs_retry and result.diagnostics
    assert result.corrected_payload is None
