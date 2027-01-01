"""All geometry DSL entry points must go through the bounded worker."""

import subprocess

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
    "field",
    [
        "point_expr",
        "point3_expr",
        "height_expr",
        "turns_expr",
        "pitch_expr",
        "z_expr",
        "ratio_expr",
        "radius_expr",
        "deg_expr",
        "dx_expr",
        "dy_expr",
        "scale_expr",
        "expr",
        "x_expr",
        "y_expr",
        "r_expr",
        "e_expr",
        "p_expr",
        "x0_expr",
        "h_expr",
        "a_expr",
        "b_expr",
        "dy_dx_expr",
        "density_expr",
        "ps_exprs",
        "curve_init",
        "readouts",
        "invariants",
    ],
)
def test_embedded_geometry_expressions_have_the_same_deadline(monkeypatch, field):
    scene = _scene()
    if field in {"readouts", "invariants"}:
        scene[field] = [{"id": "T", "expr": "1+1"}]
    elif field in {"point_expr", "point3_expr"}:
        scene["nodes"] = [{"op": field, "id": "P", "x": "1+1", "y": "0", "z": "1"}]
    else:
        scene["nodes"][0][field] = ["0", "1"] if field in {"ps_exprs", "curve_init"} else "1+1"

    def local(*args, **kwargs):
        pytest.fail("A formula-bearing geometry scene was evaluated in the caller")

    runs = []

    def timeout(cmd, **kwargs):
        runs.append((cmd, kwargs))
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(geom, "_check_geom_scene", local)
    monkeypatch.setattr(geom.subprocess, "run", timeout)
    result = geom.verify_and_repair_geom_scene(scene)
    assert not result.ok and result.needs_retry
    assert result.diagnostics[0]["code"] == "SYMPY_TIMEOUT"
    assert len(runs) == 1 and runs[0][1]["timeout"] == 6.0
    assert runs[0][0][1:3] == ["-I", "-B"]


def test_literal_points_still_use_local_validation(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("A numeric free point should not need to launch a subprocess")

    monkeypatch.setattr(geom.subprocess, "run", forbidden)
    assert geom.verify_and_repair_geom_scene(_scene()).ok


def test_point_formulas_recover_across_the_public_process_boundary():
    scene = _scene()
    scene["nodes"] = [{"id": "P", "op": "point_expr", "x": "unknown_fn(1)", "y": "0"}]
    bad = geom.verify_and_repair_geom_scene(scene)
    assert not bad.ok and bad.needs_retry and bad.diagnostics
    scene["nodes"][0]["x"] = "1+1"
    result = geom.verify_and_repair_geom_scene(scene)
    assert result.ok and result.corrected_payload


@pytest.mark.parametrize("op", ["point_expr", "point3_expr"])
@pytest.mark.parametrize("expression", ["1/0", "unknown_fn(1)", "sqrt(-1)", "1/(2-2)"])
def test_explicit_point_coordinates_must_be_defined_after_solving(op, expression):
    scene = _scene()
    if op == "point3_expr":
        scene["engine"] = "spatial3d"
    node = {"id": "P", "op": op, "x": "1+1", "y": "0", "z": "1"}
    scene["nodes"] = [node]
    assert geom._check_geom_scene(scene).ok
    node["x"] = expression
    result = geom._check_geom_scene(scene)
    assert not result.ok and result.needs_retry and result.diagnostics
    assert result.corrected_payload is None
