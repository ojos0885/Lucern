"""Bound scene metadata and formatting costs before choosing the local or isolated solver."""

import subprocess

import pytest

from deeptutor.learning.atlas.kit_v2 import geom_sympy_verifier as geom


def _scene():
    return {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test.input_budget",
        "title_zh": "点的坐标",
        "engine": "analytic2d",
        "viewport": {"width": 640, "height": 400, "bounds": [-4, 4, -2, 6]},
        "params": [],
        "nodes": [{"id": "P", "op": "point_free", "x": 1, "y": 2}],
    }


def _assert_rejected_before_solve(monkeypatch, scene, *, constraints=None):
    def forbidden(*args, **kwargs):
        pytest.fail("Out-of-bounds data reached the local or isolated solver")

    monkeypatch.setattr(geom, "_check_geom_scene", forbidden)
    monkeypatch.setattr(geom.subprocess, "run", forbidden)
    result = geom.verify_and_repair_geom_scene(scene, constraints=constraints)
    assert not result.ok and result.needs_retry and result.diagnostics
    assert not result.repairs and result.corrected_payload is None


@pytest.mark.parametrize("engine", ["analytic2d", "spatial3d"])
@pytest.mark.parametrize("precision", [-1, 9, False, 2.0, "3", 10**9])
def test_out_of_schema_precision_never_reaches_readout_formatting(monkeypatch, engine, precision):
    scene = _scene()
    scene["engine"] = engine
    scene["readouts"] = [{"id": "r", "label_zh": "值", "expr": "1", "precision": precision}]
    _assert_rejected_before_solve(monkeypatch, scene)


@pytest.mark.parametrize("precision", [0, 8])
def test_schema_boundary_precision_keeps_the_worker_deadline(monkeypatch, precision):
    scene = _scene()
    scene["readouts"] = [{"id": "r", "label_zh": "值", "expr": "1", "precision": precision}]
    calls = []

    def timeout(cmd, **options):
        calls.append(options["timeout"])
        raise subprocess.TimeoutExpired(cmd, options["timeout"])

    monkeypatch.setattr(geom.subprocess, "run", timeout)
    result = geom.verify_and_repair_geom_scene(scene)
    assert not result.ok and result.needs_retry
    assert calls == [6.0]


@pytest.mark.parametrize(
    "extra",
    [
        {"title_zh": "x" * (256 * 1024)},
        {"title_zh": "题" * 50000},
        {"nodes": [{"id": "P", "op": "point_free", "x": 0, "y": 0}] * 161},
        {"params": [{"name": "a", "default": 1}] * 17},
        {"readouts": {}},
        {"sympy_constraints": ""},
        {"invariants": {}},
    ],
)
def test_primitive_scenes_obey_the_same_envelope(monkeypatch, extra):
    _assert_rejected_before_solve(monkeypatch, {**_scene(), **extra})


@pytest.mark.parametrize("embedded", [False, True])
def test_constraint_limits_precede_copy_and_concatenation(monkeypatch, embedded):
    class Oversized(list):
        def __iter__(self):
            pytest.fail("Check length before reading individual constraints")

    scene = _scene()
    entries = Oversized([{"kind": "distance"}] * 129)
    if embedded:
        scene["sympy_constraints"] = entries
        _assert_rejected_before_solve(monkeypatch, scene)
    else:
        _assert_rejected_before_solve(monkeypatch, scene, constraints=entries)


def test_valid_plain_point_still_bypasses_subprocess_and_empty_constraints_work(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("A numeric free point should remain local")

    monkeypatch.setattr(geom.subprocess, "run", forbidden)
    assert geom.verify_and_repair_geom_scene(_scene(), constraints=()).ok


@pytest.mark.parametrize("nodes,params", [(1, 16), (160, 0), (160, 16)])
def test_accepted_limits_precede_schema_specific_solving(monkeypatch, nodes, params):
    scene = _scene()
    scene["nodes"] = [{"id": f"P{i}", "op": "point_free", "x": 0, "y": 0} for i in range(nodes)]
    scene["params"] = [{"name": f"a{i}", "default": 1} for i in range(params)]
    reply = object()
    monkeypatch.setattr(geom, "_check_geom_scene", lambda *args, **kwargs: reply)
    assert geom.verify_and_repair_geom_scene(scene) is reply


@pytest.mark.parametrize(
    "extra",
    [
        {"title_zh": "x" * 300000},
        {"nodes": [{"id": "P", "op": "point_expr", "x": "1" * 300000, "y": "0"}]},
        {"metadata": [{"name": "x" * 1024}] * 300},
    ],
)
def test_excessive_text_is_rejected_before_json_allocation(monkeypatch, extra):
    class NoEncoder:
        def __getattr__(self, name):
            pytest.fail("Oversized text must be rejected before JSON encoding")

    monkeypatch.setattr(geom, "json", NoEncoder())
    _assert_rejected_before_solve(monkeypatch, {**_scene(), **extra})


def test_joint_constraint_count_is_checked_before_scanning(monkeypatch):
    scene = _scene()
    scene["sympy_constraints"] = [{"kind": "distance"}] * 64
    _assert_rejected_before_solve(monkeypatch, scene, constraints=[{"kind": "distance"}] * 65)
