"""Comprehensive unit & integration tests for Lucern v1.3.0 Boost #2B Diagram Engine.

Covers:
1. Pure-stdlib AST boundaries & line-count caps across kit_v2 & geom_interceptor
2. SymPy deterministic mathematical verifier (< 1e-6) + symbolic coordinate auto-repair
   + hard rejection of impossible/contradictory geometry & physics specs
3. 2D Visual Aesthetic Linter (label overlap, >= 5% viewBox safe margin, light/dark WCAG
   contrast, stroke-width hierarchy & arrowhead proportion) detection + auto-repair
4. Spatial 3D upgrades (canonical projections, viewpoint nudge, HLR occlusion, section
   highlight, plane normal vector, dihedral angle annotation)
5. All 6 physics vector primitives across all sub-modes in light & dark themes through
   the full closed-loop geom_interceptor pipeline
"""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import re

import pytest

from deeptutor.learning.atlas.kit_v2.geom_aesthetic_linter import (
    SAFE_MARGIN_RATIO,
    contrast_ratio,
    lint_svg_aesthetics,
    parse_color_rgb,
)
from deeptutor.learning.atlas.kit_v2.geom_motherboards import (
    EXTENDED_MOTHERBOARD_IDS,
    LIST_MOTHERBOARD_IDS,
    PHYSICS_MOTHERBOARD_IDS,
    instantiate_motherboard,
    instantiate_physics_primitive,
)
from deeptutor.learning.atlas.kit_v2.geom_physics_primitives import (
    PHYSICS_PRIMITIVE_IDS,
    render_physics_primitive_svg,
)
from deeptutor.learning.atlas.kit_v2.geom_spatial3d import (
    AXONOMETRIC_PRESETS,
    build_camera_preset,
    build_front_triangles,
    classify_segment_hlr_detailed,
    compute_dihedral_angle_3d,
    nudge_camera,
    project_point3,
    render_spatial3d_enhanced_svg,
    solve_spatial3d_scene,
)
from deeptutor.learning.atlas.kit_v2.geom_sympy_verifier import (
    SYMPY_HARD_TOL,
    verify_and_repair_geom_scene,
    verify_and_repair_physics_spec,
)
from deeptutor.visualizers.geom_interceptor import (
    _check_red_lines_html,
    compile_verified_diagram,
    intercept_geom_v1_payload,
    is_geom_v1_json_candidate,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_KIT_V2_DIR = _REPO_ROOT / "dt-src" / "deeptutor" / "learning" / "atlas" / "kit_v2"
_VIS_DIR = _REPO_ROOT / "dt-src" / "deeptutor" / "visualizers"


def test_pure_stdlib_boundaries_and_registry_contracts() -> None:
    forbidden_tops = {"sympy", "numpy", "torch", "three", "fastapi", "starlette", "electron", "jsonschema"}
    for fname in (
        "geom_physics_primitives.py",
        "geom_aesthetic_linter.py",
        "geom_spatial3d.py",
        "geom_motherboards.py",
        "geom_motherboards_extra.py",
    ):
        fpath = _KIT_V2_DIR / fname
        assert fpath.is_file(), f"Missing {fname}"
        tree = ast.parse(fpath.read_text(encoding="utf-8"), filename=str(fpath))
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module]
            for mod in mods:
                assert mod.split(".", 1)[0] not in forbidden_tops, f"{fname} imports forbidden {mod!r}"

    # Line count caps preserved
    for path in (_KIT_V2_DIR / "geom_motherboards.py", _KIT_V2_DIR / "geom_motherboards_extra.py", _VIS_DIR / "geom_interceptor.py"):
        assert len(path.read_text(encoding="utf-8").splitlines()) <= 950

    assert len(LIST_MOTHERBOARD_IDS) == 35
    assert len(PHYSICS_MOTHERBOARD_IDS) == 6
    assert len(EXTENDED_MOTHERBOARD_IDS) == 41


def test_sympy_verifier_geometry_auto_repairs_crooked_coordinates_under_1e6() -> None:
    # 1. Ellipse point + tangent endpoint intentionally crooked
    ellipse_scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test.crooked_ellipse_tangent",
        "engine": "analytic2d",
        "title_zh": "椭圆切线验真测试",
        "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 5.0, -3.5, 3.5], "show_grid": True, "show_axes": True},
        "params": [],
        "nodes": [
            {"id": "ell", "op": "fn_parametric", "x_expr": "3*cos(t)", "y_expr": "2*sin(t)", "t_range": [0.0, 6.2831853], "samples": 160, "tone": "info"},
            # Exact point on x^2/9 + y^2/4 = 1 at x=1.5 is y = sqrt(3) ≈ 1.7320508076; inject crooked y=1.9
            {"id": "T", "op": "point_free", "x": 1.5, "y": 1.9, "label": "T", "tone": "accent"},
            # Crooked tangent endpoint
            {"id": "E", "op": "point_free", "x": 3.5, "y": 0.2, "label": "E", "tone": "ink"},
            {"id": "tan_seg", "op": "segment", "a": "T", "b": "E", "tone": "accent"},
        ],
    }
    res = verify_and_repair_geom_scene(
        ellipse_scene,
        constraints=[{"kind": "conic_tangent", "conic": "ellipse", "a": 3.0, "b": 2.0, "point": "T", "line_end": "E"}],
    )
    assert res.ok is True
    assert res.max_residual < SYMPY_HARD_TOL
    assert len(res.repairs) >= 2
    repaired_T = next(n for n in res.corrected_payload["nodes"] if n["id"] == "T")
    assert abs(repaired_T["y"] - math.sqrt(3.0)) < 1e-8
    repaired_E = next(n for n in res.corrected_payload["nodes"] if n["id"] == "E")
    # Verify repaired E lies on tangent line (1.5*x/9 + sqrt(3)*y/4 = 1)
    tan_res = abs(1.5 * repaired_E["x"] / 9.0 + math.sqrt(3.0) * repaired_E["y"] / 4.0 - 1.0)
    assert tan_res < 1e-8

    # 2. Crooked circle tangent point, skewed right_angle mark, off-line collinear point, and coupled 2-distance point
    euclid_scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test.crooked_euclid",
        "engine": "euclid2d",
        "title_zh": "平面几何综合纠偏",
        "viewport": {"width": 640, "height": 400, "bounds": [-3.0, 6.0, -3.0, 5.0]},
        "params": [],
        "nodes": [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
            {"id": "P", "op": "point_free", "x": 4.0, "y": 0.0, "label": "P"},
            {"id": "circ", "op": "circle", "center": "O", "radius_expr": "2"},
            # Exact upper tangent from (4,0) to r=2 circle is (1, sqrt(3)); inject crooked (1.3, 1.5)
            {"id": "T", "op": "point_free", "x": 1.3, "y": 1.5, "label": "T"},
            # Crooked right-angle leg C (exact 90° from P=(4,0) at O=(0,0) is (0,3))
            {"id": "C", "op": "point_free", "x": 0.4, "y": 2.97, "label": "C"},
            # Off-line collinear midpoint between O(0,0) and P(4,0)
            {"id": "M", "op": "point_free", "x": 2.0, "y": 0.35, "label": "M"},
            # Coupled 2-distance point: dist(O,Q)=5, dist(P,Q)=3 (exact (4,3) since OP=4 -> 3-4-5 right triangle!)
            {"id": "Q", "op": "point_free", "x": 3.7, "y": 2.6, "label": "Q"},
        ],
        "marks": [
            {"id": "ra_O", "kind": "right_angle", "a": "P", "vertex": "O", "c": "C"},
        ],
    }
    res2 = verify_and_repair_geom_scene(
        euclid_scene,
        constraints=[
            {"kind": "tangent_circle", "point": "T", "from": "P", "circle": "circ"},
            {"kind": "collinear", "a": "O", "b": "P", "c": "M"},
            {"kind": "distance", "a": "O", "b": "Q", "value": 5.0},
            {"kind": "distance", "a": "P", "b": "Q", "value": 3.0},
        ],
    )
    assert res2.ok is True
    assert res2.max_residual < SYMPY_HARD_TOL
    nodes_by_id = {n["id"]: n for n in res2.corrected_payload["nodes"]}
    assert abs(nodes_by_id["T"]["x"] - 1.0) < 1e-8 and abs(nodes_by_id["T"]["y"] - math.sqrt(3.0)) < 1e-8
    assert abs(nodes_by_id["C"]["x"]) < 1e-8
    assert abs(nodes_by_id["M"]["y"]) < 1e-8
    assert abs(nodes_by_id["Q"]["x"] - 4.0) < 1e-8 and abs(nodes_by_id["Q"]["y"] - 3.0) < 1e-8

    # 3. Function extremum & real root auto-repair + exact definite integral check
    calc_scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test.calc_extrema_roots",
        "engine": "analytic2d",
        "title_zh": "三次函数极值与零点",
        "viewport": {"width": 640, "height": 400, "bounds": [-3.0, 3.0, -4.0, 4.0], "show_axes": True},
        "params": [],
        "nodes": [
            {"id": "fn", "op": "fn_explicit", "expr": "x*x*x - 3*x", "tone": "info"},
            # Exact local min is (1, -2); inject crooked (1.18, -1.75)
            {"id": "E_min", "op": "point_free", "x": 1.18, "y": -1.75, "label": "E"},
            # Exact positive root is (sqrt(3), 0); inject crooked (1.6, 0.2)
            {"id": "R_pos", "op": "point_free", "x": 1.6, "y": 0.2, "label": "R"},
        ],
    }
    res3 = verify_and_repair_geom_scene(
        calc_scene,
        constraints=[
            {"kind": "fn_extremum", "fn": "x**3 - 3*x", "point": "E_min"},
            {"kind": "fn_root", "fn": "x**3 - 3*x", "point": "R_pos"},
            {"kind": "fn_tangent", "fn": "x**3 - 3*x", "x0": 2.0, "y0": 2.0, "slope": 9.0},
            {"kind": "definite_integral", "fn": "3*x**2 + 1", "a": 0.0, "b": 2.0, "value": 10.0},
        ],
    )
    assert res3.ok is True
    assert res3.max_residual < SYMPY_HARD_TOL
    cnodes = {n["id"]: n for n in res3.corrected_payload["nodes"]}
    assert abs(cnodes["E_min"]["x"] - 1.0) < 1e-8 and abs(cnodes["E_min"]["y"] - (-2.0)) < 1e-8
    assert abs(cnodes["R_pos"]["x"] - math.sqrt(3.0)) < 1e-8 and abs(cnodes["R_pos"]["y"]) < 1e-8


def test_sympy_verifier_rejects_impossible_geometry_and_physics() -> None:
    # 1. Impossible circle tangent (source point strictly inside circle)
    inside_scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test.impossible_tangent",
        "engine": "euclid2d",
        "title_zh": "圆内点切线冲突",
        "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -4.0, 4.0]},
        "params": [],
        "nodes": [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0},
            {"id": "P", "op": "point_free", "x": 0.8, "y": 0.0},
            {"id": "T", "op": "point_free", "x": 1.0, "y": 1.0},
            {"id": "circ", "op": "circle", "center": "O", "radius_expr": "2"},
        ],
    }
    bad_tan = verify_and_repair_geom_scene(
        inside_scene,
        constraints=[{"kind": "tangent_circle", "point": "T", "from": "P", "circle": "circ"}],
    )
    assert bad_tan.ok is False and bad_tan.needs_retry is True
    assert bad_tan.diagnostics[0]["code"] == "TANGENT_POINT_INSIDE_CIRCLE"

    # 2. Nonexistent real root of x^2 + 1 = 0
    no_root_scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test.no_real_root",
        "engine": "analytic2d",
        "title_zh": "无实根冲突",
        "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -1.0, 6.0]},
        "params": [],
        "nodes": [
            {"id": "fn", "op": "fn_explicit", "expr": "x*x + 1"},
            {"id": "R", "op": "point_free", "x": 0.0, "y": 0.0},
        ],
    }
    bad_root = verify_and_repair_geom_scene(
        no_root_scene,
        constraints=[{"kind": "fn_root", "fn": "x**2 + 1", "point": "R"}],
    )
    assert bad_root.ok is False and bad_root.diagnostics[0]["code"] == "NO_REAL_ROOT"

    # 3. Wrong claimed definite integral rejected
    bad_int = verify_and_repair_geom_scene(
        no_root_scene,
        constraints=[{"kind": "definite_integral", "fn": "3*x**2", "a": 0.0, "b": 2.0, "value": 9.5}],
    )
    assert bad_int.ok is False and bad_int.diagnostics[0]["code"] == "INTEGRAL_MISMATCH"

    # 4. Physics auto-repair of inconsistent derived force vs hard rejection of unphysical inputs
    repaired_inc = verify_and_repair_physics_spec(
        "inclined_plane",
        {"m": 2.0, "g": 9.8, "theta_deg": 30.0, "mu": 0.2},
        claimed={"N": 15.0, "Gx": 11.0},  # deliberately wrong derived forces
    )
    assert repaired_inc.ok is True and repaired_inc.max_residual < SYMPY_HARD_TOL
    assert len(repaired_inc.repairs) == 2
    assert abs(repaired_inc.corrected_payload["N"] - 19.6 * math.cos(math.radians(30.0))) < 1e-7
    assert abs(repaired_inc.corrected_payload["Gx"] - 9.8) < 1e-7

    bad_incline = verify_and_repair_physics_spec("inclined_plane", {"m": 2.0, "theta_deg": 95.0})
    assert bad_incline.ok is False and bad_incline.diagnostics[0]["code"] == "INVALID_INCLINE_ANGLE"

    bad_shm = verify_and_repair_physics_spec("spring_oscillator", {"k": 40.0, "m": 1.0, "amplitude": 0.1, "x": 0.25})
    assert bad_shm.ok is False and bad_shm.diagnostics[0]["code"] == "SHM_DISPLACEMENT_EXCEEDS_AMP"

    bad_lens = verify_and_repair_physics_spec("optics_lens", {"mode": "convex_lens", "f": 2.0, "u": 2.0})
    assert bad_lens.ok is False and bad_lens.diagnostics[0]["code"] == "LENS_SINGULAR_U_EQ_F"

    bad_snell = verify_and_repair_physics_spec("optics_lens", {"mode": "snell_refraction", "n1": 1.6, "n2": 1.0, "theta1_deg": 60.0}, claimed={"theta2_deg": 40.0})
    assert bad_snell.ok is False and bad_snell.diagnostics[0]["code"] == "TOTAL_INTERNAL_REFLECTION"


def test_aesthetic_linter_detects_and_auto_repairs_all_four_defect_classes() -> None:
    # Construct deliberately defective dark-theme SVG violating ALL 4 checks simultaneously:
    # ① Overlapping text labels on top of a line segment
    # ② Clipped/OOB circle + zero margin inside viewBox="0 0 240 160"
    # ③ Dark-on-dark unreadable text (#111111 on #161412) + wrong light halo (#ffffff)
    # ④ Inverted stroke hierarchy (main=1.0px < aux dashed=3.2px, grid=2.2px) + bloated 30px arrowhead
    bad_dark_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 160">'
        '<rect x="0" y="0" width="240" height="160" fill="#161412" data-role="canvas-bg"/>'
        '<g class="lk-grid"><line x1="0" y1="80" x2="240" y2="80" stroke="#2c2824" stroke-width="2.2"/></g>'
        '<line x1="40" y1="80" x2="210" y2="80" stroke="#e0834f" stroke-width="1.0"/>'
        '<line x1="40" y1="120" x2="210" y2="120" stroke="#aba398" stroke-width="3.2" stroke-dasharray="5 4" data-aux="true"/>'
        '<circle cx="10" cy="10" r="24" fill="none" stroke="#6cb0e8" stroke-width="1.0"/>'
        '<polygon data-role="arrowhead" points="210,80 180,68 180,92" fill="#e0834f"/>'
        '<text x="120" y="80" text-anchor="middle" font-size="13" fill="#111111" stroke="#ffffff" stroke-width="3">Force F</text>'
        '<text x="122" y="81" text-anchor="middle" font-size="13" fill="#1e1b18" stroke="#ffffff" stroke-width="3">Normal N</text>'
        '</svg>'
    )
    scan_only = lint_svg_aesthetics(bad_dark_svg, theme="dark", auto_fix=False)
    assert scan_only.ok is False
    rules_found = {iss.rule for iss in scan_only.issues}
    assert {"label_overlap", "viewbox_margin", "theme_contrast", "stroke_hierarchy", "arrow_ratio"} <= rules_found

    repaired = lint_svg_aesthetics(bad_dark_svg, theme="dark", auto_fix=True)
    assert repaired.ok is True, f"Repaired SVG still had issues: {repaired.issues} metrics={repaired.metrics}"
    assert repaired.metrics["label_label_overlaps"] == 0
    assert repaired.metrics["oob_elements"] == 0
    assert repaired.metrics["min_margin_ratio_x"] >= SAFE_MARGIN_RATIO - 1e-4
    assert repaired.metrics["min_margin_ratio_y"] >= SAFE_MARGIN_RATIO - 1e-4
    assert repaired.metrics["min_text_contrast"] >= 4.5
    assert repaired.metrics["stroke_hierarchy_ok"] is True
    assert repaired.metrics["arrow_ratio_ok"] is True
    assert "ns0:" not in repaired.svg

    # Also verify light-on-light detection & auto-repair (#fafafa text on #ffffff canvas)
    light_on_light = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 220">'
        '<rect x="0" y="0" width="320" height="220" fill="#ffffff" data-role="canvas-bg"/>'
        '<line x1="60" y1="110" x2="260" y2="110" stroke="#1e1b18" stroke-width="2.2"/>'
        '<text x="160" y="70" text-anchor="middle" font-size="13" fill="#f7f7f7">Invisible White Text</text>'
        '</svg>'
    )
    ll_scan = lint_svg_aesthetics(light_on_light, theme="light", auto_fix=False)
    assert ll_scan.ok is False and any(i.rule == "theme_contrast" for i in ll_scan.issues)
    ll_fix = lint_svg_aesthetics(light_on_light, theme="light", auto_fix=True)
    assert ll_fix.ok is True and ll_fix.metrics["min_text_contrast"] >= 4.5
    assert contrast_ratio(parse_color_rgb("#1e1b18"), parse_color_rgb("#ffffff")) > 15.0


def test_spatial3d_upgrades_projections_hlr_section_and_dihedral() -> None:
    # Projections & viewpoint nudging
    center = (2.0, 2.0, 2.0)
    pt = (4.0, 0.0, 4.0)
    projs = {}
    for pname in AXONOMETRIC_PRESETS:
        cam = build_camera_preset(pname, center, scale_ref=4.0)
        u, v, d = project_point3(pt, cam)
        assert all(math.isfinite(c) for c in (u, v, d))
        projs[pname] = (round(u, 3), round(v, 3))
    assert projs["isometric"] != projs["cavalier"]
    assert projs["perspective_textbook"] != projs["front"]

    cam_iso = build_camera_preset("isometric", center, scale_ref=4.0)
    cam_nudged = nudge_camera(cam_iso, delta_yaw_deg=12.0, delta_pitch_deg=-6.0)
    assert project_point3(pt, cam_iso)[:2] != project_point3(pt, cam_nudged)[:2]

    # Exact HLR detailed occlusion on cube back vs front edges
    cube_scene = instantiate_motherboard("mb_cube_three_point_section", lang="zh")
    sol = solve_spatial3d_scene(cube_scene)
    mesh = sol.nodes["cube"].extra["mesh"]
    cam = sol.nodes["cube"].extra["cam"]
    tris = build_front_triangles([mesh], cam)
    # Interior space diagonal from back-bottom corner A=(0,0,0) to front-top C1=(4,4,4)
    hlr_diag = classify_segment_hlr_detailed((0.0, 0.0, 0.0), (4.0, 4.0, 4.0), cam, tris)
    assert 0.0 <= hlr_diag["visible_ratio"] <= 1.0
    assert len(hlr_diag["subsegments"]) >= 1

    # Dihedral angle exact computation for square pyramid base z=0 vs lateral face through M=(4,2,0), P=(2,2,4)
    dih = compute_dihedral_angle_3d(
        n1=(0.0, 0.0, 1.0),
        n2=(4.0, 0.0, 2.0),
        hinge_a=(4.0, 0.0, 0.0),
        hinge_b=(4.0, 4.0, 0.0),
        ref_pt1=(2.0, 2.0, 0.0),
        ref_pt2=(2.0, 2.0, 4.0),
    )
    expected_deg = math.degrees(math.atan2(4.0, 2.0))
    assert abs(dih["angle_deg"] - expected_deg) < 1e-9
    assert len(dih["arc_pts3d"]) >= 10

    # Enhanced 3D SVG rendering for both cube section & pyramid dihedral passes Aesthetic Linter in both themes
    for mb_id in ("mb_cube_three_point_section", "mb_pyramid_dihedral_angle"):
        sc = instantiate_motherboard(mb_id, lang="zh")
        for theme in ("light", "dark"):
            svg = render_spatial3d_enhanced_svg(sc, theme=theme, show_normals=True, show_dihedral_arc=True, highlight_section=True)
            assert svg.startswith("<svg") and "var(--" not in svg and "$" not in svg
            lint = lint_svg_aesthetics(svg, theme=theme, auto_fix=True)
            assert lint.ok is True, f"{mb_id}:{theme} lint failed: {lint.issues}"


@pytest.mark.parametrize(
    ("primitive", "params"),
    [
        ("inclined_plane", {"theta_deg": 37.0, "m": 5.0, "g": 10.0, "mu": 0.25}),
        ("pulley_rope", {"mode": "atwood", "m1": 2.0, "m2": 4.0, "g": 9.8}),
        ("pulley_rope", {"mode": "table_pulley", "m1": 3.0, "m2": 2.0, "mu": 0.1}),
        ("pulley_rope", {"mode": "incline_pulley", "m1": 2.0, "m2": 3.0, "theta_deg": 30.0}),
        ("spring_oscillator", {"orientation": "horizontal", "k": 50.0, "m": 0.5, "amplitude": 0.12, "x": 0.08}),
        ("spring_oscillator", {"orientation": "vertical", "k": 40.0, "m": 1.0, "amplitude": 0.1, "x": 0.06}),
        ("basic_circuit", {"topology": "dc_series", "emf": 12.0, "R": 4.0, "R2": 8.0, "r_internal": 0.0}),
        ("basic_circuit", {"topology": "dc_parallel", "emf": 12.0, "R": 6.0, "R2": 12.0, "r_internal": 1.0}),
        ("basic_circuit", {"topology": "rc_circuit", "emf": 9.0, "R": 10.0, "C_uF": 200.0}),
        ("basic_circuit", {"topology": "rlc_series", "emf": 220.0, "R": 30.0, "L_mH": 100.0, "C_uF": 80.0, "freq_Hz": 50.0}),
        ("em_field", {"mode": "magnetic_cyclotron", "field_dir": "in", "q": 1.0, "m": 1.0, "v0": 3.0, "B": 1.5, "deflect_deg": 180.0}),
        ("em_field", {"mode": "electric_deflection", "q": 1.0, "m": 1.0, "v0": 4.0, "E": 2.5}),
        ("optics_lens", {"mode": "convex_lens", "f": 2.0, "u": 3.6, "h_obj": 1.3}),
        ("optics_lens", {"mode": "convex_lens", "f": 2.0, "u": 1.2, "h_obj": 1.0}),
        ("optics_lens", {"mode": "concave_lens", "f": 2.0, "u": 3.2, "h_obj": 1.2}),
        ("optics_lens", {"mode": "snell_refraction", "n1": 1.0, "n2": 1.5, "theta1_deg": 45.0}),
    ],
)
def test_all_6_physics_primitives_compile_verify_and_lint_dual_theme(primitive: str, params: dict) -> None:
    payload = instantiate_physics_primitive(primitive, params=params, lang="zh")
    raw_json = json.dumps(payload, ensure_ascii=False)
    assert is_geom_v1_json_candidate(raw_json) is True

    for theme in ("light", "dark"):
        out = compile_verified_diagram(payload, theme=theme, lang="zh")
        assert out.ok is True, f"{primitive}({params}) failed: {out.error}"
        assert out.sympy_result is not None and out.sympy_result.max_residual < SYMPY_HARD_TOL
        assert out.aesthetic_report is not None and out.aesthetic_report.ok is True
        assert out.svg.startswith("<svg") and "var(--" not in out.svg and "$" not in out.svg
        assert "data-elem-id=" in out.svg
        assert _check_red_lines_html(out.html) is None

    # Interceptor route passes seamlessly too
    ires = intercept_geom_v1_payload(raw_json, attempt=1, lang="zh")
    assert ires.intercepted is True and ires.report.ok is True and ires.honest_degradation is False
    assert _check_red_lines_html(ires.report.data) is None
    assert len(PHYSICS_PRIMITIVE_IDS) == 6
    svg_en, _ = render_physics_primitive_svg(primitive, params, theme="light", lang="en")
    assert not re.search(r"[\u4e00-\u9fff]", svg_en)


def test_aesthetic_linter_liang_barsky_catches_wire_bisecting_wide_label() -> None:
    """Regression: a vertical wire slicing straight through a wide label must register d=0 and get moved clear."""
    wire_bisect_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 260">'
        '<rect x="0" y="0" width="400" height="260" fill="#ffffff" data-role="canvas-bg"/>'
        '<line x1="200" y1="30" x2="200" y2="230" stroke="#1e1b18" stroke-width="2.2"/>'
        '<text x="190" y="130" text-anchor="middle" font-size="13" fill="#a84b18">U=220V, 50Hz</text>'
        '</svg>'
    )
    scan = lint_svg_aesthetics(wire_bisect_svg, theme="light", auto_fix=False)
    assert scan.metrics["label_segment_overlaps"] == 1
    fixed = lint_svg_aesthetics(wire_bisect_svg, theme="light", auto_fix=True)
    assert fixed.ok is True
    assert fixed.metrics["label_segment_overlaps"] == 0


def test_interceptor_normalizes_real_llm_schema_aliases_and_perpendicular_vertex() -> None:
    """Regression from live DeepSeek-V4.1-Flash probe: readout `label`, `invariants[].kind`, `line_through`, `(a,vertex,b)`."""
    llm_payload = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "v130.llm_alias_regression",
        "engine": "analytic2d",
        "register": "paper",
        "lang": "zh",
        "title_zh": "圆切线别名兼容测试",
        "viewport": {"width": 640, "height": 400, "bounds": [-2.8, 5.2, -2.6, 2.8], "padding_px": 32, "show_grid": True, "show_axes": True},
        "params": [],
        "nodes": [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "ink"},
            {"id": "P", "op": "point_free", "x": 4.0, "y": 0.0, "label": "P", "tone": "accent"},
            {"id": "T", "op": "point_expr", "x_expr": "1", "y_expr": "sqrt(3)", "label": "T", "tone": "ok"},
            {"id": "circ", "op": "circle", "center": "O", "radius_expr": "2", "tone": "info", "stroke_w": 2.2},
            {"id": "tan_line", "op": "line_through", "a": "P", "b": "T", "tone": "accent", "stroke_w": 2.2},
        ],
        "readouts": [
            {"id": "pt_len", "label": "|PT|", "expr": "2*sqrt(3)", "precision": 3},
            {"id": "tx_val", "label": "T横坐标", "expr": "T_x", "precision": 3},
            {"id": "t_coord", "label": "切点 T", "expr": "T", "precision": 2},
        ],
        "invariants": [{"id": "ot_perp_pt", "kind": "perpendicular", "a": "O", "vertex": "T", "b": "P"}],
    }
    out = compile_verified_diagram(llm_payload, theme="light", lang="zh")
    assert out.ok is True, f"LLM alias payload failed: {out.error}"
    assert out.sympy_result is not None and out.sympy_result.max_residual < SYMPY_HARD_TOL
    assert out.aesthetic_report is not None and out.aesthetic_report.ok is True
    assert 'data-elem-id="pt_T"' in out.svg
    ro_by_id = {r["id"]: r for r in out.readouts}
    assert ro_by_id["tx_val"]["state"] == "ok" and ro_by_id["tx_val"]["text"] == "1.000"
    assert ro_by_id["t_coord"]["state"] == "ok" and ro_by_id["t_coord"]["text"] == "(1.00, 1.73)"


def test_sympy_verifier_aliases_missing_points_unknown_kind_and_multi_constraint_conflicts() -> None:
    base_scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test.strict_constraints",
        "engine": "analytic2d",
        "title_zh": "严格约束校验",
        "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 6.0, -4.0, 4.0]},
        "params": [],
        "nodes": [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
            {"id": "P", "op": "point_free", "x": 4.0, "y": 0.0, "label": "P"},
            {"id": "T", "op": "point_free", "x": 9.0, "y": 9.0, "label": "T"},
            {"id": "Q", "op": "point_free", "x": 3.5, "y": 2.4, "label": "Q"},
        ],
    }
    # 1. circle_tangent alias with ext/r auto-repairs crooked T to (1, sqrt(3))
    r_alias = verify_and_repair_geom_scene(
        base_scene,
        constraints=[{"kind": "circle_tangent", "center": "O", "r": 2.0, "point": "T", "ext": "P"}],
    )
    assert r_alias.ok is True and r_alias.max_residual < SYMPY_HARD_TOL
    t_fixed = next(n for n in r_alias.corrected_payload["nodes"] if n["id"] == "T")
    assert abs(t_fixed["x"] - 1.0) < 1e-8 and abs(t_fixed["y"] - math.sqrt(3.0)) < 1e-8

    # 2. Coupled 2-distance works even when free point Q is in the 'a' slot
    r_coup = verify_and_repair_geom_scene(
        base_scene,
        constraints=[
            {"kind": "distance", "a": "Q", "b": "O", "value": 5.0},
            {"kind": "distance", "a": "P", "b": "Q", "value": 3.0},
        ],
    )
    assert r_coup.ok is True and r_coup.max_residual < SYMPY_HARD_TOL
    q_fixed = next(n for n in r_coup.corrected_payload["nodes"] if n["id"] == "Q")
    assert abs(q_fixed["x"] - 4.0) < 1e-8 and abs(q_fixed["y"] - 3.0) < 1e-8

    # 3. Unknown constraint kind is strictly rejected
    r_unk = verify_and_repair_geom_scene(base_scene, constraints=[{"kind": "nonexistent_rule", "point": "T"}])
    assert r_unk.ok is False and r_unk.diagnostics[0]["code"] == "UNKNOWN_CONSTRAINT_KIND"

    # 4. Missing/misspelled point ID is strictly rejected
    r_miss = verify_and_repair_geom_scene(base_scene, constraints=[{"kind": "collinear", "a": "O", "b": "P", "c": "TYPO"}])
    assert r_miss.ok is False and r_miss.diagnostics[0]["code"] == "MISSING_POINT_NODE"

    # 5. Mutually contradictory constraints on same free point caught by global post-repair re-verification
    r_conf = verify_and_repair_geom_scene(
        base_scene,
        constraints=[
            {"kind": "distance", "a": "O", "b": "Q", "value": 3.0},
            {"kind": "collinear", "a": "O", "b": "P", "c": "Q"},
            {"kind": "perpendicular", "a": "P", "vertex": "O", "c": "Q"},
        ],
    )
    assert r_conf.ok is False and any(d["code"] == "CONFLICTING_CONSTRAINTS" for d in r_conf.diagnostics)


def test_sympy_physics_static_friction_em_modes_and_lorentz_left_hand_rule() -> None:
    # 1. Static friction equilibrium on table_pulley & incline_pulley (a = 0, never negative friction pull)
    r_tab = verify_and_repair_physics_spec(
        "pulley_rope",
        {"mode": "table_pulley", "m1": 5.0, "m2": 1.0, "g": 10.0, "mu": 0.5},
        claimed={"a": 0.0, "T": 10.0},
    )
    assert r_tab.ok is True and len(r_tab.repairs) == 0

    r_inc_stat = verify_and_repair_physics_spec(
        "pulley_rope",
        {"mode": "incline_pulley", "m1": 4.0, "m2": 2.0, "g": 10.0, "theta_deg": 30.0, "mu": 0.3},
        claimed={"a": 0.0, "T": 20.0},
    )
    assert r_inc_stat.ok is True and len(r_inc_stat.repairs) == 0

    # Downward sliding on incline_pulley (friction opposes downward motion -> +mu*m1*g*cos(theta))
    r_inc_dn = verify_and_repair_physics_spec(
        "pulley_rope",
        {"mode": "incline_pulley", "m1": 10.0, "m2": 1.0, "g": 10.0, "theta_deg": 30.0, "mu": 0.2},
        claimed={"a": 5.0},
    )
    exp_a = (10.0 - 50.0 + 20.0 * math.cos(math.radians(30.0))) / 11.0
    assert r_inc_dn.ok is True and abs(r_inc_dn.corrected_payload["a"] - exp_a) < 1e-7

    # 2. Pure B-field (E=0) and pure E-field (B=0) accepted; electric deflection verified & auto-repaired
    assert verify_and_repair_physics_spec("em_field", {"mode": "magnetic_cyclotron", "q": 1.0, "m": 1.0, "v0": 3.0, "B": 1.5, "E": 0.0}).ok is True
    r_el = verify_and_repair_physics_spec(
        "em_field",
        {"mode": "electric_deflection", "q": 1.0, "m": 1.0, "v0": 4.0, "E": 2.5, "B": 0.0, "plate_length": 4.0},
        claimed={"y": 9.9},
    )
    assert r_el.ok is True and abs(r_el.corrected_payload["y"] - 1.25) < 1e-7

    # 3. Lorentz Left-Hand Rule curvature direction (F_L = q v × B for upward v0)
    # q>0, B in (⊗) -> bends LEFT (SVG sweep=0); q<0, B in -> bends RIGHT (sweep=1);
    # q>0, B out (⊙) -> bends RIGHT (sweep=1); q<0, B out -> bends LEFT (sweep=0)
    for q_val, fdir, expected_sweep in (
        (1.0, "in", "0"),
        (-1.0, "in", "1"),
        (1.0, "out", "1"),
        (-1.0, "out", "0"),
    ):
        svg, _ = render_physics_primitive_svg(
            "em_field",
            {"mode": "magnetic_cyclotron", "field_dir": fdir, "q": q_val, "m": 1.0, "v0": 3.0, "B": 1.5, "deflect_deg": 180.0},
        )
        m_arc = re.search(r'<path d="M[^"]+ A[^ ]+ 0 \d ([01]) [^"]+"[^>]+data-elem-id="arc_orbit"', svg)
        assert m_arc is not None and m_arc.group(1) == expected_sweep, f"Wrong Lorentz curvature for q={q_val}, dir={fdir}"

    # 4. High incline angle (70°) preserves exact SymPy force readout without clamping drift & labels applied_f
    svg_70, ro_70 = render_physics_primitive_svg("inclined_plane", {"m": 2.0, "g": 10.0, "theta_deg": 70.0, "mu": 0.1, "applied_f": 5.0})
    assert abs(ro_70[0]["value"] - 20.0 * math.sin(math.radians(70.0))) < 1e-9
    assert "F=5N" in svg_70

    # 5. Snell rejects invalid negative incident angle
    bad_ang = verify_and_repair_physics_spec("optics_lens", {"mode": "snell_refraction", "n1": 1.0, "n2": 1.5, "theta1_deg": -20.0})
    assert bad_ang.ok is False and bad_ang.diagnostics[0]["code"] == "INVALID_INCIDENT_ANGLE"


def test_aesthetic_linter_default_black_pct_bg_rgba_alpha_and_thick_grid_autofix() -> None:
    # Default black <text> (omitted fill) on dark background caught & fixed
    svg_def = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200">'
        '<rect x="0" y="0" width="320" height="200" fill="#161412" data-role="canvas-bg"/>'
        '<text x="160" y="100" text-anchor="middle" font-size="14">Default Black</text>'
        '</svg>'
    )
    assert lint_svg_aesthetics(svg_def, theme="dark", auto_fix=False).ok is False
    fx_def = lint_svg_aesthetics(svg_def, theme="dark", auto_fix=True)
    assert fx_def.ok is True and fx_def.metrics["min_text_contrast"] >= 4.5

    # Percentage width/height background rect detected
    svg_pct = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 400">'
        '<rect x="0" y="0" width="100%" height="100%" fill="#161412"/>'
        '<text x="320" y="200" text-anchor="middle" font-size="14" fill="#111111">Dark Text</text>'
        '</svg>'
    )
    sc_pct = lint_svg_aesthetics(svg_pct, theme="light", auto_fix=False)
    assert sc_pct.ok is False and sc_pct.metrics["detected_dark_bg"] is True and sc_pct.metrics["contrast_failures"] == 1

    # Low-alpha rgba text caught via alpha compositing & fixed
    svg_rgba = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200">'
        '<rect x="0" y="0" width="320" height="200" fill="#161412" data-role="canvas-bg"/>'
        '<text x="160" y="100" text-anchor="middle" font-size="14" fill="rgba(255,255,255,0.08)">Ghost</text>'
        '</svg>'
    )
    sc_rgba = lint_svg_aesthetics(svg_rgba, theme="dark", auto_fix=False)
    assert sc_rgba.ok is False and sc_rgba.metrics["min_text_contrast"] < 2.0
    fx_rgba = lint_svg_aesthetics(svg_rgba, theme="dark", auto_fix=True)
    assert fx_rgba.ok is True and fx_rgba.metrics["min_text_contrast"] >= 4.5

    # Thick grid stroke only: auto_fix=True sets hierarchy_ok=True and ok=True
    svg_grid = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200">'
        '<rect x="0" y="0" width="320" height="200" fill="#ffffff" data-role="canvas-bg"/>'
        '<g class="lk-grid"><line x1="40" y1="100" x2="280" y2="100" stroke="#e8e2d6" stroke-width="2.0"/></g>'
        '<line x1="40" y1="100" x2="280" y2="100" stroke="#1e1b18" stroke-width="2.5"/>'
        '</svg>'
    )
    fx_grid = lint_svg_aesthetics(svg_grid, theme="light", auto_fix=True)
    assert fx_grid.ok is True and fx_grid.metrics["stroke_hierarchy_ok"] is True


def test_spatial3d_inferred_hull_hlr_on_rotated_pyramid_and_physics_html_highlight() -> None:
    # Rotated pyramid (Q03 yaw=62, pitch=22) MUST draw silhouette edges pd, cd solid and occluded back edges pa, ab, da dashed!
    out = compile_verified_diagram(
        {
            "geom_template_id": "mb_pyramid_dihedral_angle",
            "params": {"h": 3.4},
            "camera": {"projection": "ortho", "yaw_deg": 62.0, "pitch_deg": 22.0, "distance": 16.0},
            "lang": "zh",
        },
        theme="light",
        lang="zh",
        enhanced_3d=True,
    )
    assert out.ok is True and out.aesthetic_report is not None and out.aesthetic_report.ok is True
    # Silhouette edges pd, cd, pb, pc, bc must be solid main-edge lines (data-elem-id="pd", "cd")
    assert 'data-elem-id="pd"' in out.svg
    assert 'data-elem-id="cd"' in out.svg
    assert 'data-elem-id="pb"' in out.svg
    assert 'data-elem-id="pc"' in out.svg
    assert 'data-elem-id="bc"' in out.svg
    # Hidden back edges pa, ab, da must be rendered as hidden-edge dashed lines (NOT solid main-edge)
    assert out.svg.count('data-role="hidden-edge"') == 3
    assert 'data-elem-id="pa"' not in out.svg
    assert 'data-params-json=' in out.svg

    # Physics HTML host includes real visual highlight class toggling
    phys = compile_verified_diagram({"schema_version": "lucern.physics.v1", "primitive": "inclined_plane", "params": {"theta_deg": 30}}, lang="zh")
    assert phys.ok is True and ".dt-has-sel" in phys.html and ".dt-sel" in phys.html


def test_sympy_expr_blocks_non_math_python_injection() -> None:
    import sympy as sp
    from deeptutor.learning.atlas.kit_v2.geom_sympy_verifier import _sympify_expr

    # Valid mathematical expressions still parse cleanly
    expr = _sympify_expr("sin(pi*x/3) + sqrt(x^2 + 1)")
    assert abs(float(expr.subs(sp.Symbol("x", real=True), 0)) - 1.0) < 1e-12

    # Untrusted Python payloads must raise ValueError before reaching parse_expr/eval
    for payload in (
        "__import__('os').system('echo pwn')",
        "().__class__.__bases__",
        "[x for x in (1, 2)]",
        "lambda x: x + 1",
        "open('secret.txt')",
    ):
        with pytest.raises(ValueError):
            _sympify_expr(payload)


def test_physics_param_alias_normalization_prevents_silent_default_fallback() -> None:
    # 1. LLM-style nested incline + blocks payload maps to incline_pulley with exact masses (not default Atwood 2.0/3.5!)
    pulley = compile_verified_diagram(
        {
            "geom_template_id": "phys_pulley_rope",
            "lang": "zh",
            "params": {
                "g": 9.8,
                "incline": {"angle_deg": 30, "mu": 0.2},
                "blocks": [{"mass": 4.0}, {"mass": 3.0}],
            },
        },
        theme="light",
        lang="zh",
    )
    assert pulley.ok is True and pulley.sympy_result is not None and pulley.sympy_result.max_residual < SYMPY_HARD_TOL
    plain_svg = re.sub(r"<[^>]+>", "", pulley.svg)
    assert "m1=4.0kg" in plain_svg and "m2=3.0kg" in plain_svg
    assert "30°" in plain_svg
    # w1_par = 4*9.8*0.5 = 19.6, f_max = 0.2*4*9.8*cos(30) ≈ 6.7896, w2 = 29.4 -> net = 9.8 > 6.7896 -> a ≈ 0.4301 m/s²
    ro_map = {r["id"]: r["value"] for r in pulley.readouts}
    assert abs(ro_map["accel"] - (29.4 - 19.6 - 0.2 * 4.0 * 9.8 * math.cos(math.radians(30))) / 7.0) < 1e-6

    # 2. LLM-style DC circuit aliases (topology='parallel'/'series', E, r, R1, R2) never silently fall back to RLC defaults!
    par = compile_verified_diagram(
        {
            "geom_template_id": "phys_basic_circuit",
            "lang": "zh",
            "params": {"topology": "parallel", "E": 12, "r": 1, "R1": 3, "R2": 6, "closed": True},
        },
        theme="light",
        lang="zh",
    )
    assert par.ok is True
    par_ro = {r["id"]: r["value"] for r in par.readouts}
    assert abs(par_ro["impedance"] - 3.0) < 1e-6
    assert abs(par_ro["current"] - 4.0) < 1e-6
    assert "mH" not in par.svg and "μF" not in par.svg

    ser = compile_verified_diagram(
        {
            "geom_template_id": "phys_basic_circuit",
            "lang": "zh",
            "params": {"topology": "series", "emf": 12, "internal_resistance": 1, "R1": 3, "R2": 6},
        },
        theme="light",
        lang="zh",
    )
    assert ser.ok is True
    ser_ro = {r["id"]: r["value"] for r in ser.readouts}
    assert abs(ser_ro["impedance"] - 10.0) < 1e-6
    assert abs(ser_ro["current"] - 1.2) < 1e-6
    assert "mH" not in ser.svg and "μF" not in ser.svg
