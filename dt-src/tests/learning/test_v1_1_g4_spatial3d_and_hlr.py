"""Lucern v1.1 Batch G4 black-box acceptance & regression suite for spatial3d & HLR."""

from __future__ import annotations

import ast
import copy
import json
import math
import os
from pathlib import Path
import random
import re
import subprocess
import sys
from typing import Any

import pytest

from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
from deeptutor.learning.atlas.kit_v2.geom_solver import solve_scene, verify_scene_invariants
from deeptutor.learning.atlas.kit_v2.geom_spatial3d import (
    build_camera,
    build_front_triangles,
    camera_eye_world,
    camera_view_dir,
    classify_mesh_hlr,
    project_point3,
    split_segment_hlr,
)
from deeptutor.learning.atlas.kit_v2.label_placer import DEFAULT_PADDING_PX, LabelItem, place_labels
from deeptutor.learning.atlas.kit_v2.svg_compiler import compile_scene_to_svg

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DT_SRC = _REPO_ROOT / "dt-src"
_KIT_V2_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "kit_v2"

_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)


def _base_spatial3d_scene(
    scene_id: str,
    title_zh: str,
    params: list[dict[str, Any]],
    nodes: list[dict[str, Any]],
    **extra: Any,
) -> dict[str, Any]:
    scene: dict[str, Any] = {
        "schema_version": "lucern.geom.v1",
        "scene_id": scene_id,
        "engine": "spatial3d",
        "title_zh": title_zh,
        "viewport": {
            "width": 640,
            "height": 420,
            "padding_px": 28,
            "projection": "oblique_cavalier",
            "camera": {"yaw_deg": 35.0, "pitch_deg": 25.0},
        },
        "params": params,
        "nodes": nodes,
    }
    scene.update(extra)
    assert validate_geom_scene(scene) == [], f"Invalid test scene {scene_id}: {validate_geom_scene(scene)}"
    return scene


def _make_s5_cube_section_scene() -> dict[str, Any]:
    params = [
        {"name": "eP", "label_zh": "P所在棱", "kind": "enum", "initial": "AB", "options": [
            {"value": "AB", "label_zh": "AB"}, {"value": "AA1", "label_zh": "AA1"}, {"value": "BC", "label_zh": "BC"},
        ]},
        {"name": "t_A", "label_zh": "tA", "kind": "float", "initial": 0.5, "min": 0.0, "max": 1.0, "step": 0.05},
        {"name": "eQ", "label_zh": "Q所在棱", "kind": "enum", "initial": "AD", "options": [
            {"value": "AD", "label_zh": "AD"}, {"value": "DD1", "label_zh": "DD1"}, {"value": "CD", "label_zh": "CD"},
        ]},
        {"name": "t_B", "label_zh": "tB", "kind": "float", "initial": 0.5, "min": 0.0, "max": 1.0, "step": 0.05},
        {"name": "eR", "label_zh": "R所在棱", "kind": "enum", "initial": "AA1", "options": [
            {"value": "AA1", "label_zh": "AA1"}, {"value": "BB1", "label_zh": "BB1"}, {"value": "A1B1", "label_zh": "A1B1"},
        ]},
        {"name": "t_C", "label_zh": "tC", "kind": "float", "initial": 0.5, "min": 0.0, "max": 1.0, "step": 0.05},
    ]
    nodes = [
        {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
        {"id": "P", "op": "point3_on_edge", "mesh": "cube", "edge_param": "eP", "t_param": "t_A", "label": "P", "tone": "accent", "draggable": True},
        {"id": "Q", "op": "point3_on_edge", "mesh": "cube", "edge_param": "eQ", "t_param": "t_B", "label": "Q", "tone": "accent", "draggable": True},
        {"id": "R", "op": "point3_on_edge", "mesh": "cube", "edge_param": "eR", "t_param": "t_C", "label": "R", "tone": "accent", "draggable": True},
        {"id": "pl", "op": "plane_3pt", "a": "P", "b": "Q", "c": "R", "hidden": True},
        {"id": "sec", "op": "section_poly", "mesh": "cube", "plane": "pl", "hlr_split": True, "tone": "info", "fill_alpha": 0.24},
        {"id": "m_nv", "op": "measure_poly3", "poly": "sec", "prop": "nv", "hidden": True},
        {"id": "m_area", "op": "measure_poly3", "poly": "sec", "prop": "area", "hidden": True},
        {"id": "m_perim", "op": "measure_poly3", "poly": "sec", "prop": "perim", "hidden": True},
    ]
    readouts = [
        {"id": "ro_nv", "label_zh": "顶点数", "expr": "m_nv", "precision": 0, "skip_if_undefined": ["sec"], "fallback_zh": "未定义"},
        {"id": "ro_area", "label_zh": "截面面积", "expr": "m_area", "precision": 4, "skip_if_undefined": ["sec"], "fallback_zh": "未定义"},
        {"id": "ro_perim", "label_zh": "截面周长", "expr": "m_perim", "precision": 4, "skip_if_undefined": ["sec"], "fallback_zh": "未定义"},
    ]
    invariants = [
        {"name": "area_pos", "expr": "m_area - abs(m_area)", "tol": 1e-9, "skip_if_undefined": ["sec"]},
    ]
    return _base_spatial3d_scene("s5_cube_section_test", "正方体三点截面", params, nodes, readouts=readouts, invariants=invariants)


# ── 1. S5 Analytic Presets (< 1e-9) & 19^3 Grid 0-NaN ─────────────────────────


def test_s5_four_analytic_presets_and_19_cube_zero_nan() -> None:
    s5 = _make_s5_cube_section_scene()
    L = 4.0

    # 4 analytic presets: tri, quad, pent, hex
    presets = {
        "tri": (
            {"eP": "AB", "t_A": 0.5, "eQ": "AD", "t_B": 0.5, "eR": "AA1", "t_C": 0.5},
            3,
            (math.sqrt(3.0) / 8.0) * (L ** 2),
            (3.0 / math.sqrt(2.0)) * L,
        ),
        "quad": (
            # Plane through A=(0,0,0), D=(0,L,0), B1=(L,0,L): rectangle A-D-C1-B1
            {"eP": "AA1", "t_A": 0.0, "eQ": "DD1", "t_B": 0.0, "eR": "BB1", "t_C": 1.0},
            4,
            math.sqrt(2.0) * (L ** 2),
            2.0 * (1.0 + math.sqrt(2.0)) * L,
        ),
        "pent": (
            # Plane through P=(4,2,0), Q=(2,4,0), R=(0,0,2) -> x + y + 3z = 6
            # Vertices: (4,2,0), (2,4,0), (0,4,2/3), (0,0,2), (4,0,2/3)
            {"eP": "BC", "t_A": 0.5, "eQ": "CD", "t_B": 0.5, "eR": "AA1", "t_C": 0.5},
            5,
            2.0 * math.sqrt(11.0) + (2.0 / 3.0) * (2.0 + 4.0) * (math.sqrt(11.0) / 6.0) * 0.0
            + 0.0,  # replaced below with exact polygon shoelace in local plane
            0.0,
        ),
        "hex": (
            {"eP": "BC", "t_A": 0.5, "eQ": "DD1", "t_B": 0.5, "eR": "A1B1", "t_C": 0.5},
            6,
            (3.0 * math.sqrt(3.0) / 4.0) * (L ** 2),
            3.0 * math.sqrt(2.0) * L,
        ),
    }

    # Exact analytic pentagon values for x + y + 3z = 6 on [0, 4]^3:
    # Edges: (4,2,0)->(2,4,0) len 2*sqrt(2); (2,4,0)->(0,4,2/3) len sqrt(4 + 4/9) = 2*sqrt(10)/3;
    # (0,4,2/3)->(0,0,2) len sqrt(16 + 16/9) = 4*sqrt(10)/3;
    # (0,0,2)->(4,0,2/3) len 4*sqrt(10)/3; (4,0,2/3)->(4,2,0) len 2*sqrt(10)/3.
    pent_perim = 2.0 * math.sqrt(2.0) + 4.0 * math.sqrt(10.0)
    # 3D area via cross products from R=(0,0,2) to (4,0,2/3),(4,2,0),(2,4,0),(0,4,2/3):
    # n = (1, 1, 3)/sqrt(11); projection onto xy-plane has area = 4*4 - 0.5*2*2 = 14, divided by |n_z| = 3/sqrt(11) => 14*sqrt(11)/3!
    pent_area = 14.0 * math.sqrt(11.0) / 3.0
    presets["pent"] = (presets["pent"][0], 5, pent_area, pent_perim)

    for pname, (ov, exp_nv, exp_area, exp_perim) in presets.items():
        sol = solve_scene(s5, overrides=ov)
        sec = sol.nodes["sec"]
        assert sec.state == "ok", f"Preset {pname} failed to solve"
        assert int(round(sol.env["m_nv"])) == exp_nv, f"{pname}: nv mismatch"
        assert abs(sol.env["m_area"] - exp_area) < 1e-9, f"{pname}: area err {abs(sol.env['m_area'] - exp_area)}"
        assert abs(sol.env["m_perim"] - exp_perim) < 1e-9, f"{pname}: perim err {abs(sol.env['m_perim'] - exp_perim)}"

    # Collinear plane_3pt -> state="undefined" & 0 NaN in readouts
    collinear_sol = solve_scene(s5, overrides={"eP": "AB", "t_A": 0.0, "eQ": "AD", "t_B": 0.0, "eR": "AA1", "t_C": 0.0})
    assert collinear_sol.nodes["pl"].state == "undefined"
    assert collinear_sol.nodes["sec"].state == "undefined"
    assert collinear_sol.nodes["m_area"].state == "undefined"
    for ro in collinear_sol.readouts:
        assert ro["state"] == "undefined"
        assert "nan" not in ro["text"].lower()

    # Invariant verification on degenerate + valid points
    rep = verify_scene_invariants(
        s5,
        param_grid=[
            presets["tri"][0],
            presets["quad"][0],
            presets["pent"][0],
            presets["hex"][0],
            {"eP": "AB", "t_A": 0.0, "eQ": "AD", "t_B": 0.0, "eR": "AA1", "t_C": 0.0},
            {"eP": "AB", "t_A": 1.0, "eQ": "AD", "t_B": 0.0, "eR": "AA1", "t_C": 0.5},
        ],
    )
    assert rep.ok and rep.nan_count == 0 and rep.out_of_bounds == 0

    # Full 19^3 = 6,859 parameter sweep (t_A, t_B, t_C) -> 0 NaN leaks
    vals = [i / 18.0 for i in range(19)]
    saw_ok = False
    saw_undef = False
    for ta in vals:
        for tb in vals:
            for tc in vals:
                sol = solve_scene(s5, overrides={"t_A": ta, "t_B": tb, "t_C": tc})
                if sol.nodes["sec"].state == "ok":
                    saw_ok = True
                else:
                    saw_undef = True
                for ro in sol.readouts:
                    assert "nan" not in str(ro["text"]).lower()
                    if ro["state"] == "ok":
                        assert math.isfinite(float(ro["value"]))
                assert all(math.isfinite(x) for x in sol.transform.bounds)
    assert saw_ok and saw_undef


# ── 2. Two-Tier Exact HLR & 24 Random Quaternion Checks ───────────────────────


def _unit_quat_from_rng(rng: random.Random) -> tuple[float, float, float, float]:
    # Shoemake uniform random unit quaternion
    u1, u2, u3 = rng.random(), rng.random() * 2.0 * math.pi, rng.random() * 2.0 * math.pi
    return (
        math.sqrt(1.0 - u1) * math.sin(u2),
        math.sqrt(1.0 - u1) * math.cos(u2),
        math.sqrt(u1) * math.sin(u3),
        math.sqrt(u1) * math.cos(u3),
    )


def test_two_tier_hlr_cavalier_and_24_quaternions() -> None:
    cube_scene = _base_spatial3d_scene(
        "hlr_cube_test",
        "正方体消隐测试",
        [],
        [
            {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True},
            {"id": "A_pt", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
            {"id": "C1_pt", "op": "point3_free", "x": 4.0, "y": 4.0, "z": 4.0, "hidden": True},
            {"id": "diag", "op": "segment3", "a": "A_pt", "b": "C1_pt", "tone": "accent"},
        ],
    )
    sol = solve_scene(cube_scene)
    mesh = sol.nodes["cube"].extra["mesh"]
    cam_cav = sol.nodes["cube"].extra["cam"]

    face_front, edge_vis = classify_mesh_hlr(mesh, cam_cav)
    assert sum(1 for f in face_front if f) == 3
    hidden_edges = {mesh.edges[i][2] for i, v in enumerate(edge_vis) if not v}
    assert hidden_edges == {"AA1", "AB", "DA"}

    svg_cav = compile_scene_to_svg(cube_scene, theme="light")
    back_group = re.search(r'<g class="lk3d-back">(.*?)</g>', svg_cav)
    front_group = re.search(r'<g class="lk3d-front">(.*?)</g>', svg_cav)
    assert back_group and front_group
    # 3 dashed back cube edges + hidden diagonal subsegment(s)
    assert back_group.group(1).count('stroke-dasharray="5 4"') >= 3
    assert front_group.group(1).count("<line") == 9

    # 24 random quaternion orientations: Tier 1 face/edge ground truth (0 inversions) + Tier 2 HLR
    rng = random.Random(20261208)
    for mode in ("ortho", "perspective"):
        vp_mode = {
            "width": 640,
            "height": 420,
            "padding_px": 28,
            "projection": mode,
            "camera": {"yaw_deg": 0.0, "pitch_deg": 0.0, "distance": 14.0},
        }
        for _ in range(24):
            q = _unit_quat_from_rng(rng)
            cam = build_camera(vp_mode, mesh.centroid, scale_ref=4.0, quat_override=q)
            ff, ev = classify_mesh_hlr(mesh, cam)
            vdir = camera_view_dir(cam)
            eye = camera_eye_world(cam)

            for fi, (fn, fc) in enumerate(zip(mesh.face_normals, mesh.face_centers)):
                # Ground-truth dot product check
                vec = (eye[0] - fc[0], eye[1] - fc[1], eye[2] - fc[2]) if mode == "perspective" else vdir
                expected_front = (fn[0] * vec[0] + fn[1] * vec[1] + fn[2] * vec[2]) > 1e-9
                assert ff[fi] == expected_front, f"Tier 1 HLR inversion on face {fi} ({mode})"

            for ei, adj in enumerate(mesh.edge_adj_faces):
                assert ev[ei] == any(ff[fi] for fi in adj), f"Tier 1 edge visibility mismatch on edge {ei}"

            # Tier 2: interior diagonal (0,0,0)->(4,4,4) must be occluded (not 100% visible)
            tris = build_front_triangles([mesh], cam)
            subs_diag = split_segment_hlr((0.0, 0.0, 0.0), (4.0, 4.0, 4.0), cam, tris)
            assert len(subs_diag) >= 1
            assert any(st == "hidden" for _, _, st in subs_diag)
            # Adjacent subsegments must have strictly alternating visibility (merged)
            for k in range(len(subs_diag) - 1):
                assert subs_diag[k][2] != subs_diag[k + 1][2]

            # Exterior segment in front of cube along camera view direction is 100% visible
            ext_a = (mesh.centroid[0] + 20.0 * vdir[0] - 1.0, mesh.centroid[1] + 20.0 * vdir[1], mesh.centroid[2] + 20.0 * vdir[2])
            ext_b = (mesh.centroid[0] + 20.0 * vdir[0] + 1.0, mesh.centroid[1] + 20.0 * vdir[1], mesh.centroid[2] + 20.0 * vdir[2])
            subs_ext = split_segment_hlr(ext_a, ext_b, cam, tris)
            assert len(subs_ext) == 1 and subs_ext[0][2] == "visible"


# ── 3. Rodrigues unfold_net Edge-Length Invariance (< 1e-9) & Geodesic ────────


@pytest.mark.parametrize(
    "preset",
    ["cube", "rect_prism", "tetrahedron", "regular_pyramid", "triangular_prism", "octahedron"],
)
def test_unfold_net_edge_length_invariance_and_geodesic(preset: str) -> None:
    scene = _base_spatial3d_scene(
        f"unfold_{preset}_test",
        f"展开图_{preset}",
        [{"name": "fold", "label_zh": "展开", "kind": "float", "initial": 1.0, "min": 0.0, "max": 1.0, "step": 0.05}],
        [
            {"id": "solid", "op": "polyhedron", "preset": preset, "size": 4.0},
            {"id": "net", "op": "unfold_net", "mesh": "solid", "fold_param": "fold", "show_geodesic": preset == "cube"},
        ],
    )
    base_sol = solve_scene(scene, overrides={"fold": 0.0})
    mesh = base_sol.nodes["solid"].extra["mesh"]

    ref_lengths: list[list[float]] = []
    for face in mesh.faces:
        lens = []
        for k in range(len(face)):
            p0, p1 = mesh.verts[face[k]], mesh.verts[face[(k + 1) % len(face)]]
            lens.append(math.dist(p0, p1))
        ref_lengths.append(lens)

    for fv in (0.0, 0.25, 0.5, 0.75, 1.0):
        sol = solve_scene(scene, overrides={"fold": fv})
        uf = sol.nodes["net"].extra["unfold"]
        faces3d = uf["faces3d"]
        assert len(faces3d) == len(mesh.faces)
        for fi, fpts in enumerate(faces3d):
            for k in range(len(fpts)):
                d_cur = math.dist(fpts[k], fpts[(k + 1) % len(fpts)])
                assert abs(d_cur - ref_lengths[fi][k]) < 1e-9, f"{preset} fold={fv} edge length drift"

        if preset == "cube" and fv == 1.0:
            # Shortest planar path A -> C1 across two unit-L faces is sqrt(5) * L
            assert abs(uf["geodesic_len"] - math.sqrt(5.0) * 4.0) < 1e-9
            assert len(uf["geodesic3d"]) >= 2


# ── 4. Cross-Subject 3D Primitives & Crystal / VSEPR Presets ──────────────────


def test_cross_subject_3d_primitives_and_presets() -> None:
    # Primitives: sphere, cylinder_cone, surface_3d (with contours), vector3, helix3
    prim_scene = _base_spatial3d_scene(
        "primitives_3d_test",
        "跨学科3D图元",
        [{"name": "r", "label_zh": "半径", "kind": "float", "initial": 2.0, "min": 1.0, "max": 4.0, "step": 0.2}],
        [
            {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O"},
            {"id": "P", "op": "point3_free", "x": 2.0, "y": 1.0, "z": 2.0, "label": "P"},
            {"id": "sph", "op": "sphere", "center": "O", "radius_expr": "r", "wireframe_rings": 3, "tone": "info"},
            {"id": "cyl", "op": "cylinder_cone", "kind": "cone", "base_center": "O", "radius_expr": "r", "height_expr": "3.0", "tone": "accent"},
            {"id": "vec", "op": "vector3", "origin": "O", "tip": "P", "tone": "ok"},
            {"id": "hlx", "op": "helix3", "r_expr": "r", "pitch_expr": "1.5", "turns_expr": "2.0", "tone": "warn"},
            {"id": "surf", "op": "surface_3d", "z_expr": "0.2*(x^2 - y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 12, "project_contours": True},
        ],
    )
    sol_p = solve_scene(prim_scene)
    assert sol_p.nodes["sph"].state == "ok"
    assert sol_p.nodes["cyl"].state == "ok"
    assert sol_p.nodes["vec"].state == "ok"
    assert sol_p.nodes["hlx"].state == "ok" and len(sol_p.nodes["hlx"].extra["pts3d"]) >= 48
    surf_data = sol_p.nodes["surf"].extra["surface"]
    assert sol_p.nodes["surf"].state == "ok"
    assert len(surf_data["quads"]) == 144
    assert len(surf_data["contours"]) > 0
    svg_p = compile_scene_to_svg(prim_scene, theme="light")
    assert 'data-engine="spatial3d"' in svg_p

    # Crystal cell presets
    crystal_expected = {
        "nacl_cell": (12, 27),
        "cscl_cell": (12, 9),
        "bcc_cell": (12, 9),
        "fcc_cell": (12, 14),
        "diamond_cell": (12, 18),
    }
    for preset, (n_edges, n_atoms) in crystal_expected.items():
        sc = _base_spatial3d_scene(
            f"crystal_{preset}",
            f"晶体_{preset}",
            [],
            [{"id": "cell", "op": "polyhedron", "preset": preset, "size": 4.0}],
        )
        csol = solve_scene(sc)
        mesh = csol.nodes["cell"].extra["mesh"]
        assert len(mesh.edges) == n_edges
        assert len(mesh.atoms) == n_atoms
        if preset == "nacl_cell":
            assert sum(1 for a in mesh.atoms if a["label"] == "Cl-") == 14
            assert sum(1 for a in mesh.atoms if a["label"] == "Na+") == 13
        c_svg = compile_scene_to_svg(sc, theme="dark")
        assert "<circle" in c_svg

    # VSEPR bond angles: CH4 (~109.5°), NH3 (107.0°), H2O (104.5°)
    vsepr_expected = {
        "vsepr_ch4": math.degrees(math.acos(-1.0 / 3.0)),  # 109.4712° (~109.5°)
        "vsepr_nh3": 107.0,
        "vsepr_h2o": 104.5,
    }
    for preset, target_deg in vsepr_expected.items():
        vs = _base_spatial3d_scene(
            f"vsepr_{preset}",
            f"分子_{preset}",
            [],
            [{"id": "mol", "op": "polyhedron", "preset": preset, "size": 4.0}],
        )
        vsol = solve_scene(vs)
        atoms = vsol.nodes["mol"].extra["mesh"].atoms
        c_pos = atoms[0]["pos"]
        ligands = [a["pos"] for a in atoms[1:]]
        for i in range(len(ligands)):
            for j in range(i + 1, len(ligands)):
                u = (ligands[i][0] - c_pos[0], ligands[i][1] - c_pos[1], ligands[i][2] - c_pos[2])
                v = (ligands[j][0] - c_pos[0], ligands[j][1] - c_pos[1], ligands[j][2] - c_pos[2])
                ang = math.degrees(math.acos(max(-1.0, min(1.0, sum(a * b for a, b in zip(u, v)) / (math.dist(c_pos, ligands[i]) * math.dist(c_pos, ligands[j]))))))
                assert abs(ang - target_deg) < 1e-6, f"{preset} bond angle {ang} != {target_deg}"


# ── 5. Light/Dark SVG Hygiene, 0 Label Collisions, HTML Host & AST Boundary ───


def _assert_clean_spatial3d_svg(svg: str, label: str) -> None:
    assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"')
    assert 'data-lucern-theme="semantic-hex-v1"' in svg
    assert 'data-engine="spatial3d"' in svg
    assert svg.endswith("</svg>")
    assert "var(--" not in svg, f"{label}: var(-- forbidden"
    assert "$" not in svg, f"{label}: $ forbidden"
    assert "feturbulence" not in svg.lower(), f"{label}: feTurbulence forbidden"
    stripped = _W3C_SVG_XMLNS_RE.sub("", svg)
    assert not re.search(r"https?://", stripped, re.IGNORECASE), f"{label}: external URL forbidden"
    for fs_m in re.finditer(r'font-size="([0-9.]+)"', svg):
        assert float(fs_m.group(1)) >= 12.0, f"{label}: font-size {fs_m.group(1)} < 12px"


def test_svg_hygiene_label_collisions_html_host_and_ast_boundary() -> None:
    s5 = _make_s5_cube_section_scene()
    unfold = _base_spatial3d_scene(
        "unfold_hygiene",
        "正方体展开图",
        [{"name": "fold", "label_zh": "展开", "kind": "float", "initial": 0.6, "min": 0.0, "max": 1.0, "step": 0.1}],
        [
            {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0},
            {"id": "net", "op": "unfold_net", "mesh": "cube", "fold_param": "fold", "show_geodesic": True},
        ],
    )
    nacl = _base_spatial3d_scene(
        "nacl_hygiene",
        "氯化钠晶胞",
        [],
        [{"id": "cell", "op": "polyhedron", "preset": "nacl_cell", "size": 4.0}],
    )

    for sc in (s5, unfold, nacl):
        for theme in ("light", "dark"):
            svg = compile_scene_to_svg(sc, theme=theme)
            _assert_clean_spatial3d_svg(svg, f"{sc['scene_id']}[{theme}]")

        # Verify 0 label collisions & 0 OOB (>= 28px padding) via label_placer
        sol = solve_scene(sc)
        tf = sol.transform
        vp = sc["viewport"]
        items: list[LabelItem] = []
        segs: list[tuple[float, float, float, float]] = []
        bboxes: list[tuple[float, float, float, float]] = []
        for n in sc["nodes"]:
            sn = sol.nodes.get(n["id"])
            if sn is None or sn.state != "ok" or n.get("hidden"):
                continue
            cam = sn.extra["cam"]
            if sn.kind == "point3":
                px, py = tf.to_pixel(sn.x, sn.y)
                bboxes.append((px - 4.0, py - 4.0, px + 4.0, py + 4.0))
                if n.get("label"):
                    items.append(LabelItem(id=n["id"], text=str(n["label"]), anchor_x=px, anchor_y=py, font_size=13.0))
            elif sn.kind == "polyhedron":
                mesh = sn.extra["mesh"]
                ppts = [tf.to_pixel(*project_point3(v, cam)[:2]) for v in mesh.verts]
                for px, py in ppts:
                    bboxes.append((px - 3.0, py - 3.0, px + 3.0, py + 3.0))
                for i0, i1, _ in mesh.edges:
                    segs.append((ppts[i0][0], ppts[i0][1], ppts[i1][0], ppts[i1][1]))
                if sn.extra.get("label_vertices") and ppts and not mesh.atoms:
                    cx = sum(p[0] for p in ppts) / len(ppts)
                    cy = sum(p[1] for p in ppts) / len(ppts)
                    for i, (px, py) in enumerate(ppts):
                        items.append(LabelItem(id=f"{n['id']}_{mesh.v_names[i]}", text=mesh.v_labels[i], anchor_x=px, anchor_y=py, outward_dx=px - cx, outward_dy=py - cy, font_size=13.0))
        if items:
            placed = place_labels(items, segs, float(vp["width"]), float(vp["height"]), padding_px=max(DEFAULT_PADDING_PX, float(vp.get("padding_px", 28))), geom_bboxes=bboxes)
            assert placed.residual_collisions == 0
            vx, vy, vbw, vbh = placed.view_box
            for lbl in placed.labels:
                assert vx - 1e-6 <= lbl.x and lbl.x + lbl.width <= vx + vbw + 1e-6
                assert vy - 1e-6 <= lbl.y and lbl.y + lbl.height <= vy + vbh + 1e-6

    # HTML host: 5 view-preset pills ONLY for spatial3d + < 65,536 B
    for lang, cav_lbl in (("zh", "斜二测"), ("en", "Cavalier")):
        doc_3d = render_geom_scene_html(s5, lang=lang)
        assert len(doc_3d.encode("utf-8")) < 65_536
        for vp_id in ("cavalier", "front", "top", "left", "persp"):
            assert f'data-view-preset="{vp_id}"' in doc_3d
        assert f'data-view-preset="cavalier" aria-pressed="true">{cav_lbl}</button>' in doc_3d

    scene_2d = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test_2d_no_view_presets",
        "engine": "euclid2d",
        "title_zh": "平面两点",
        "viewport": {"width": 520, "height": 340, "bounds": [-1.0, 5.0, -1.0, 4.0]},
        "params": [],
        "nodes": [
            {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A"},
            {"id": "B", "op": "point_free", "x": 3.0, "y": 2.0, "label": "B"},
            {"id": "AB", "op": "segment", "a": "A", "b": "B"},
        ],
    }
    doc_2d = render_geom_scene_html(scene_2d, lang="zh")
    assert len(doc_2d.encode("utf-8")) < 65_536
    assert "data-view-preset" not in doc_2d

    # Pure-stdlib & Headless AST boundary on geom_spatial3d.py & svg_spatial3d.py
    forbidden_tops = {"three", "numpy", "sympy", "fastapi", "starlette", "electron", "jsonschema"}
    forbidden_prefixes = ("deeptutor.api", "deeptutor.agents", "deeptutor.config")
    for fname in ("geom_spatial3d.py", "svg_spatial3d.py"):
        fpath = _KIT_V2_DIR / fname
        tree = ast.parse(fpath.read_text(encoding="utf-8"), filename=str(fpath))
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module]
            for mod in mods:
                top = mod.split(".", 1)[0]
                assert top not in forbidden_tops, f"{fname} imports forbidden {mod}"
                assert not any(mod == p or mod.startswith(p + ".") for p in forbidden_prefixes), f"{fname} imports forbidden {mod}"

    # PEP 562 lazy-load check in fresh subprocess
    env = dict(os.environ)
    env["PYTHONPATH"] = str(_DT_SRC)
    probe = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            (
                "import json, sys, deeptutor.learning.atlas; "
                "bad = sorted(m for m in sys.modules if 'geom_' in m or 'scene_store' in m or 'kit_v2.subjects.' in m); "
                "print(json.dumps(bad))"
            ),
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=True,
    )
    assert json.loads(probe.stdout.strip()) == []
