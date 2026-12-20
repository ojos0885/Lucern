"""Lucern v1.1 Batch G3 black-box acceptance & regression suite:
- Full ~180 j_math + h_math lucern.geom.v1 scene pack L1 validation & invariant residuals
- 8 Flagships (S1/S2/S3a/S3b/S4/M1/M2/M3) < 1e-9 precision & S4 Delta<0 0-NaN degradation
- Static dual-theme SVG compilation (0 '$', 0 https?://, 0 feTurbulence, 0 var(--, 0 collisions)
- 4-tier unknown-param & abstract schema tests + challenge.mutates_mastery === False hard lock
- 40-expression + red-team cross-language parity (Python geom_expr.py vs Node math-expr-core.ts)
- Runtime wiring & strict lazy-load boundary (0 eager geom/scene_store/subjects imports)
- Wave 1 polish regressions (ingest parse_cache meta cleanup, native_search async vector index, deploy-local-desktop.ps1 *.cjs)
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

import pytest

from deeptutor.learning.atlas.html_templates import has_geom_scene, render_geom_scene_by_id
from deeptutor.learning.atlas.kit_v2.geom_expr import (
    compile_safe_geom_expr_detailed,
    eval_geom_expr,
)
from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
from deeptutor.learning.atlas.kit_v2.geom_solver import solve_scene, verify_scene_invariants
from deeptutor.learning.atlas.kit_v2.label_placer import LabelItem, place_labels
from deeptutor.learning.atlas.kit_v2.scene_store import (
    clear_scene_store_cache,
    get_geom_scene,
    list_subject_scenes,
)
from deeptutor.learning.atlas.kit_v2.shell import resolve_visualizer_id
from deeptutor.learning.atlas.kit_v2.svg_compiler import compile_scene_to_svg
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.models import StepScaffoldProblemSpec
from deeptutor.learning.whiteboard_compiler import _resolve_kit_lab_block
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.doc_hub.ingest import ingest_kb_sources, maybe_upgrade_doc_from_parse_cache
from deeptutor.services.parsing import cache as parse_cache
from deeptutor.services.practice.step_scaffold_runtime import _render_step_visualizer
from deeptutor.services.rag import native_search
from deeptutor.services.rag.document_primitives import RetrievalBundle
from tests._pdf_fixtures import PdfFixture

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DT_SRC = _REPO_ROOT / "dt-src"
_WEB_ROOT = _DT_SRC / "web"
_ATLAS_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas"
_SUBJECTS_DIR = _ATLAS_DIR / "subjects"

_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)

FLAGSHIP_SCENE_IDS: tuple[str, ...] = (
    "j_math.u08.t09.s1.zhaoshuang",
    "j_math.u06.t11.s3.hand_in_hand",
    "j_math.u12.apollonius_circle",
    "j_math.u06.t09.general_horse",
    "j_math.u12.t07.power_of_point",
    "h_math.u11.t06.parabola_focal_chord",
    "h_math.u12.t04.arith_seq_dual",
    "h_math.u11.t07.parabola_optics",
)


def _run_fresh_python(code: str) -> str:
    env = dict(os.environ)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{_DT_SRC}{os.pathsep}{existing_pp}" if existing_pp else str(_DT_SRC)
    proc = subprocess.run(
        [sys.executable, "-B", "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    assert proc.returncode == 0, f"Subprocess failed: {proc.stderr}\n{proc.stdout}"
    return proc.stdout.strip()


def _assert_clean_static_svg(svg: str, label: str) -> None:
    assert svg.startswith("<svg") and svg.endswith("</svg>"), f"{label}: invalid svg envelope"
    assert "$" not in svg, f"{label}: raw '$' found in SVG"
    assert "feturbulence" not in svg.lower(), f"{label}: feTurbulence forbidden"
    assert "var(--" not in svg, f"{label}: var(--...) CSS vars forbidden in static SVG"
    stripped = _W3C_SVG_XMLNS_RE.sub("", svg)
    assert not re.search(r"https?://", stripped, re.IGNORECASE), f"{label}: external URL found in SVG"


def _assert_clean_geom_html(html: str, label: str) -> None:
    utf8_len = len(html.encode("utf-8"))
    assert utf8_len < 65_536, f"{label}: HTML size {utf8_len} >= 65,536 bytes"
    assert "$" not in html, f"{label}: raw '$' found in HTML"
    assert "<select" not in html.lower(), f"{label}: native <select> forbidden"
    assert "feturbulence" not in html.lower(), f"{label}: feTurbulence forbidden"
    assert not re.search(r"\beval\s*\(|\bnew\s+Function\b", html), f"{label}: eval/new Function forbidden"
    assert not re.search(r"\bthree\b", html, re.IGNORECASE), f"{label}: three.js forbidden"
    stripped = _W3C_SVG_XMLNS_RE.sub("", html)
    assert not re.search(r"https?://", stripped, re.IGNORECASE), f"{label}: external URL found in HTML"


# ── 1. Full ~180 Scenes L1 Verification & Flagship < 1e-9 Gates ───────────────


def test_g3_all_scenes_l1_schema_invariants_and_dual_theme_svg() -> None:
    clear_scene_store_cache()
    j_scenes = [s for s in list_subject_scenes("j_math") if s.get("engine") != "spatial3d"]
    h_scenes = [s for s in list_subject_scenes("h_math") if s.get("engine") != "spatial3d"]
    total = len(j_scenes) + len(h_scenes)

    assert len(j_scenes) >= 80, f"Expected >= 80 j_math scenes, got {len(j_scenes)}"
    assert len(h_scenes) >= 80, f"Expected >= 80 h_math scenes, got {len(h_scenes)}"
    assert 170 <= total <= 210, f"Expected total scenes in [170, 210], got {total}"

    all_scenes = j_scenes + h_scenes
    seen_ids: set[str] = set()

    for scene in all_scenes:
        sid = str(scene.get("scene_id") or "")
        assert sid not in seen_ids, f"Duplicate scene_id {sid}"
        seen_ids.add(sid)

        errs = validate_geom_scene(scene)
        assert errs == [], f"{sid} failed schema validation: {errs}"

        report = verify_scene_invariants(scene)
        assert report.ok, f"{sid} invariant check failed: {report.errors}"
        assert report.max_residual < 1e-6, f"{sid} residual {report.max_residual} >= 1e-6"
        assert report.out_of_bounds == 0, f"{sid} OOB count {report.out_of_bounds} != 0: {report.errors}"
        assert report.nan_count == 0, f"{sid} NaN count {report.nan_count} != 0: {report.errors}"

        # Static SVG compilation in both light and dark themes
        svg_light = compile_scene_to_svg(scene, theme="light")
        svg_dark = compile_scene_to_svg(scene, theme="dark")
        _assert_clean_static_svg(svg_light, f"{sid}[light]")
        _assert_clean_static_svg(svg_dark, f"{sid}[dark]")

        # Verify label_placer reports 0 residual collisions for the scene's labels
        sol = solve_scene(scene)
        tf = sol.transform
        vp = scene["viewport"]
        items: list[LabelItem] = []
        segs: list[tuple[float, float, float, float]] = []
        bboxes: list[tuple[float, float, float, float]] = []
        for n in scene["nodes"]:
            if n.get("hidden"):
                continue
            sn = sol.nodes.get(n["id"])
            if sn is None or sn.state != "ok":
                continue
            if sn.kind == "point":
                px, py = tf.to_pixel(sn.x, sn.y)
                bboxes.append((px - 4, py - 4, px + 4, py + 4))
                if n.get("label"):
                    items.append(LabelItem(id=n["id"], text=str(n["label"]), anchor_x=px, anchor_y=py))
            elif sn.kind == "segment":
                p1, p2 = tf.to_pixel(sn.x, sn.y), tf.to_pixel(sn.x2, sn.y2)
                segs.append((p1[0], p1[1], p2[0], p2[1]))
            elif sn.kind == "polygon" and sn.pts:
                ppts = [tf.to_pixel(wx, wy) for wx, wy in sn.pts]
                for i in range(len(ppts)):
                    segs.append((ppts[i][0], ppts[i][1], ppts[(i + 1) % len(ppts)][0], ppts[(i + 1) % len(ppts)][1]))
        if items:
            placed = place_labels(
                items,
                segs,
                float(vp["width"]),
                float(vp["height"]),
                padding_px=float(vp.get("padding_px", 28)),
                geom_bboxes=bboxes,
            )
            assert placed.residual_collisions == 0, (
                f"{sid} had {placed.residual_collisions} label collisions"
            )


def test_g3_flagships_precision_under_1e9_and_s4_delta_lt_0_graceful() -> None:
    for fid in FLAGSHIP_SCENE_IDS:
        scene = get_geom_scene(fid)
        assert scene is not None, f"Missing flagship scene {fid}"
        report = verify_scene_invariants(scene)
        assert report.ok, f"Flagship {fid} failed: {report.errors}"
        assert report.max_residual < 1e-9, f"Flagship {fid} residual {report.max_residual} >= 1e-9"
        assert report.out_of_bounds == 0
        assert report.nan_count == 0

    # S1 bounds lock
    s1 = get_geom_scene("j_math.u08.t09.s1.zhaoshuang")
    assert s1 is not None
    assert s1["viewport"]["bounds"] == [-1.0, 8.2, -1.0, 8.2]

    # S4 Δ<0 graceful state="undefined" with 0 NaN & continuous branch tracking across sweep
    s4 = get_geom_scene("j_math.u12.t07.power_of_point")
    assert s4 is not None
    bs: dict[str, tuple[tuple[float, float], tuple[float, float]]] = {}
    saw_defined = False
    saw_undefined = False
    for deg in (-25.0, -18.0, -10.0, 0.0, 10.0, 18.0, 25.0):
        sol = solve_scene(s4, overrides={"R": 1.8, "sec_deg": deg}, branch_state=bs)
        # Critical angle = arcsin(1.8 / 6.0) ≈ 17.4576°
        if abs(deg) < 17.4:
            saw_defined = True
            assert sol.nodes["A"].state == "ok"
            assert sol.nodes["B"].state == "ok"
            assert sol.nodes["T"].state == "ok"
            assert math.isfinite(sol.nodes["A"].x) and math.isfinite(sol.nodes["A"].y)
            assert math.isfinite(sol.nodes["B"].x) and math.isfinite(sol.nodes["B"].y)
            for ro in sol.readouts:
                assert ro["state"] == "ok"
                assert math.isfinite(ro["value"])
                assert "nan" not in str(ro["text"]).lower()
        else:
            saw_undefined = True
            assert sol.nodes["A"].state == "undefined"
            assert sol.nodes["B"].state == "undefined"
            for ro in sol.readouts:
                assert ro["state"] == "undefined"
                assert "nan" not in str(ro["text"]).lower()
                assert ro["text"]  # fallback text present
    assert saw_defined and saw_undefined

    # M1 all 4 orientations residual < 1e-9
    m1 = get_geom_scene("h_math.u11.t06.parabola_focal_chord")
    assert m1 is not None
    m1_grid = [
        {"opening": ori, "p": 2.0, "alpha_deg": ang}
        for ori in ("right", "left", "up", "down")
        for ang in (45.0, 60.0, 90.0, 120.0, 135.0)
    ]
    m1_rep = verify_scene_invariants(m1, param_grid=m1_grid)
    assert m1_rep.ok and m1_rep.max_residual < 1e-9 and m1_rep.nan_count == 0

    # M2 discrete sequence: no continuous fn_explicit curve, tie-max n0=6.5 & inverted staircase pass < 1e-9
    m2 = get_geom_scene("h_math.u12.t04.arith_seq_dual")
    assert m2 is not None
    assert not any(n.get("op") == "fn_explicit" for n in m2["nodes"])
    m2_tie = solve_scene(m2, overrides={"mode": "peak_max", "a0": 12.0, "d": -2.0, "n_cur": 6})
    s6 = next(ro["value"] for ro in m2_tie.readouts if ro["id"] == "r_sn")
    m2_tie7 = solve_scene(m2, overrides={"mode": "peak_max", "a0": 12.0, "d": -2.0, "n_cur": 7})
    s7 = next(ro["value"] for ro in m2_tie7.readouts if ro["id"] == "r_sn")
    assert abs(s6 - s7) < 1e-9


# ── 2. 4-Tier Unknown-Param & Abstract Schema + Hard Locks ────────────────────


def test_g3_four_tier_unknown_param_and_schema_hard_locks() -> None:
    # Pack scenes exercise unknown_target, witness_init, mask_unknown, branches, break_premise, is_intuition_diagram
    j_scenes = list_subject_scenes("j_math")
    h_scenes = list_subject_scenes("h_math")
    all_scenes = j_scenes + h_scenes

    assert any(
        any(p.get("role") == "unknown_target" and p.get("witness_init") is not None for p in s["params"])
        for s in all_scenes
    )
    assert any(bool(s.get("branches")) for s in all_scenes)
    assert any(bool(s.get("break_premise")) for s in all_scenes)
    assert any(
        bool((s.get("display") or {}).get("is_intuition_diagram"))
        and bool((s.get("display") or {}).get("proof_bridge_zh"))
        for s in all_scenes
    )

    # unknown_target '?' mask readout & intuition badge in HTML host
    unk_scene = get_geom_scene("j_math.u07.t04.perfect_square")
    assert unk_scene is not None
    sol_unk = solve_scene(unk_scene)
    masked_ros = [ro for ro in sol_unk.readouts if ro["id"] in ("r_tot", "r_exp")]
    assert len(masked_ros) == 2
    for ro in masked_ros:
        assert ro["state"] == "masked"
        assert ro["text"] == "?"
        assert ro["masked"] is True

    unk_html = render_geom_scene_html(unk_scene)
    _assert_clean_geom_html(unk_html, "perfect_square")
    assert "直觉图示（非证明）" in unk_html
    assert "面积拼图直观说明" in unk_html

    # _esc(0) regression: zero_neg_exp max=0 and min=0/initial=0 must render literal "0", never ""
    zexp = get_geom_scene("j_math.u07.t02.zero_neg_exp")
    assert zexp is not None
    zexp_html = render_geom_scene_html(zexp)
    _assert_clean_geom_html(zexp_html, "zero_neg_exp")
    assert 'data-param="p_neg"' in zexp_html
    assert 'min="-3" max="0" step="1" value="-2"' in zexp_html

    zero_bound_scene: dict[str, Any] = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test.zero_bounds",
        "engine": "euclid2d",
        "title_zh": "零边界回归",
        "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -4.0, 4.0], "padding_px": 28},
        "params": [
            {"name": "z0", "label_zh": "零起点", "kind": "int", "min": 0, "max": 4, "step": 1, "initial": 0},
        ],
        "nodes": [
            {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A"},
            {"id": "B", "op": "point_expr", "x": "z0 + 1", "y": "0", "label": "B"},
            {"id": "s", "op": "segment", "a": "A", "b": "B"},
        ],
    }
    zb_html = render_geom_scene_html(zero_bound_scene)
    assert 'min="0" max="4" step="1" value="0"' in zb_html

    # Valid witness_family + break_premise + 4-tier roles scene passes schema validation
    base_scene: dict[str, Any] = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "test.four_tier_valid",
        "engine": "euclid2d",
        "title_zh": "四档未知参校验样板",
        "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -4.0, 4.0], "padding_px": 28},
        "display": {
            "label_mode": "symbolic",
            "hide_axes_ticks": True,
            "is_intuition_diagram": True,
            "proof_bridge_zh": "图示帮助建立直觉，不可替代严格演绎证明。",
        },
        "params": [
            {"name": "g", "label_zh": "已知量", "kind": "float", "min": 1.0, "max": 5.0, "initial": 2.0, "role": "given"},
            {"name": "u", "label_zh": "待求量", "kind": "float", "min": 1.0, "max": 5.0, "initial": 3.0, "role": "unknown_target", "witness_init": 1.5},
        ],
        "nodes": [
            {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A"},
            {"id": "B", "op": "point_expr", "x": "g", "y": "u", "label": "B"},
            {"id": "s", "op": "segment", "a": "A", "b": "B"},
        ],
        "branches": [{"id": "b1", "label_zh": "分支一", "values": {"g": 2.0}}],
        "witness_family": [{"id": "w1", "label_zh": "见证族一", "values": {"g": 2.5}}],
        "break_premise": [{"id": "bp1", "label_zh": "破坏前提", "values": {"g": 1.0}, "counterexample_zh": "当 g=1 时前提失效"}],
        "challenge": {
            "prompt_zh": "求待求量 u",
            "lhs_expr": "abs(u - 3)",
            "op": "lt",
            "rhs_expr": "0.1",
            "hint_zh": "尝试调整 u",
            "success_zh": "命中目标",
            "mutates_mastery": False,
        },
    }
    assert validate_geom_scene(base_scene) == []

    # challenge.mutates_mastery === False strict lock: reject True, 0, 1, None, "false", missing
    for bad_mm in (True, 0, 1, None, "false"):
        bad = copy.deepcopy(base_scene)
        bad["challenge"]["mutates_mastery"] = bad_mm
        errs = validate_geom_scene(bad)
        assert any("mutates_mastery" in e for e in errs), f"Expected rejection for mutates_mastery={bad_mm!r}"

    bad_missing = copy.deepcopy(base_scene)
    del bad_missing["challenge"]["mutates_mastery"]
    errs_missing = validate_geom_scene(bad_missing)
    assert any("mutates_mastery" in e for e in errs_missing)

    # Reject unknown top-level key, raw '$', 'https://', cycle, and spatial3d runtime execution
    bad_key = copy.deepcopy(base_scene)
    bad_key["unexpected_field"] = 123
    assert validate_geom_scene(bad_key)

    bad_dollar = copy.deepcopy(base_scene)
    bad_dollar["title_zh"] = "包含 $x^2$ 裸美元"
    assert any("$" in e for e in validate_geom_scene(bad_dollar))

    bad_url = copy.deepcopy(base_scene)
    bad_url["display"]["proof_bridge_zh"] = "参考 https://example.com"
    assert any("http" in e.lower() for e in validate_geom_scene(bad_url))

    bad_cycle = copy.deepcopy(base_scene)
    bad_cycle["nodes"] = [
        {"id": "P", "op": "point_expr", "x": "pt_Q_x + 1", "y": "0"},
        {"id": "Q", "op": "point_expr", "x": "pt_P_x + 1", "y": "0"},
    ]
    assert any("cycle" in e.lower() for e in validate_geom_scene(bad_cycle))
    with pytest.raises(ValueError, match="Cycle"):
        solve_scene(bad_cycle)

    s3d = copy.deepcopy(base_scene)
    s3d["engine"] = "spatial3d"
    s3d["nodes"] = [{"id": "P3", "op": "point3_free", "x": 1.0, "y": 2.0, "z": 3.0}]
    assert validate_geom_scene(s3d) == []
    sol_3d = solve_scene(s3d)
    assert sol_3d.engine == "spatial3d" and sol_3d.nodes["P3"].state == "ok"
    html_3d = render_geom_scene_html(s3d)
    _assert_clean_geom_html(html_3d, "spatial3d_unlocked")


# ── 3. 40-Expression Cross-Language Parity (geom_expr.py vs math-expr-core.ts)


_NODE_PARITY_HARNESS = r"""
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ts = require(path.resolve(process.argv[1], 'node_modules', 'typescript'));

const corePath = path.resolve(process.argv[1], 'lib', 'math-expr-core.ts');
const src = fs.readFileSync(corePath, 'utf8');
const { outputText } = ts.transpileModule(src, {
  fileName: corePath,
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2020,
    esModuleInterop: true,
  },
});

const mod = { exports: {} };
const fn = new Function('exports', 'require', 'module', '__filename', '__dirname', outputText);
fn(mod.exports, require, mod, corePath, path.dirname(corePath));

const { compileScalarMathExprDetailed, compileScalarMathExprFast } = mod.exports;
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));

const results = payload.cases.map((c) => {
  const det = compileScalarMathExprDetailed(c.expr);
  const fastRaw = compileScalarMathExprFast(c.expr);
  const fast = Array.isArray(fastRaw)
    ? { ok: true, fn: fastRaw[0] }
    : (fastRaw && typeof fastRaw === 'object' ? fastRaw : { ok: false });
  if (!det.ok) {
    return { ok: false, fast_ok: Boolean(fast.ok), code: det.error.code };
  }
  const val = det.fn(c.env || {});
  const fastVal = fast.ok ? fast.fn(c.env || {}) : null;
  return {
    ok: true,
    fast_ok: Boolean(fast.ok),
    is_nan: Number.isNaN(val),
    fast_is_nan: Number.isNaN(fastVal),
    value: Number.isFinite(val) ? val : null,
    fast_value: Number.isFinite(fastVal) ? fastVal : null,
  };
});

process.stdout.write(JSON.stringify(results));
"""


def test_g3_cross_language_expr_parity_40_cases_and_rejections() -> None:
    node_bin = shutil.which("node")
    assert node_bin is not None, "node executable not found on PATH"

    # 40 diverse expressions covering all 29 functions, constants, lookahead, precedence, implicit '*', and NaN bounds
    valid_cases: list[dict[str, Any]] = [
        {"expr": "sin(0.7) + cos(0.7)", "env": {}},
        {"expr": "tan(0.5) - sinh(0.2)", "env": {}},
        {"expr": "asin(0.6) + acos(0.6) - pi/2", "env": {}},
        {"expr": "atan(1) * 4 - pi", "env": {}},
        {"expr": "atan2(3, -4)", "env": {}},
        {"expr": "cosh(1.2)^2 - sinh(1.2)^2", "env": {}},
        {"expr": "tanh(1.5) * exp(-0.5)", "env": {}},
        {"expr": "log(1000) + log10(0.01)", "env": {}},
        {"expr": "log(243, 3) + log2(64)", "env": {}},
        {"expr": "ln(e^3) - 3", "env": {}},
        {"expr": "sqrt(144) + cbrt(-27)", "env": {}},
        {"expr": "cbrt(-8) * cbrt(-0.125)", "env": {}},
        {"expr": "abs(-4.25) + sign(-9.5) + sign(0) + sign(7.2)", "env": {}},
        {"expr": "floor(3.9) + ceil(-3.1) + floor(-2.3)", "env": {}},
        {"expr": "round(2.5) + round(-2.5) + round(3.49) + round(-3.51)", "env": {}},
        {"expr": "fact(0) + fact(1) + fact(6) + fact(10)", "env": {}},
        {"expr": "min(3, -5, 2, 9, -1, 4, 0, 7)", "env": {}},
        {"expr": "max(-3, -5, 2, 9, -1, 4, 0, 7)", "env": {}},
        {"expr": "clamp(12, 0, 5) + clamp(-3, 5, 1)", "env": {}},
        {"expr": "mod(17, 5) + mod(-3, 5)", "env": {}},
        {"expr": "pow(2, 10) - 2^10", "env": {}},
        {"expr": "hypot(3, 4) + hypot(1, 2, 2, 4)", "env": {}},
        {"expr": "tau / pi", "env": {}},
        {"expr": "2e-x + 1.5e-3 + 2.5e+2", "env": {"x": 1.25}},
        {"expr": "2e+x - 3e-y", "env": {"x": 0.5, "y": 1.5}},
        {"expr": "2(x + 1) + 3x(y - 2) + (x + 1)(y + 1)", "env": {"x": 2.5, "y": -1.5}},
        {"expr": "2pi * r^2", "env": {"r": 3.0}},
        {"expr": "-2^2 + (-2)^2", "env": {}},
        {"expr": "2^-1 + 4^-0.5", "env": {}},
        {"expr": "2^3^2", "env": {}},
        {"expr": "log(x + y, 2) / ln(x + 2)", "env": {"x": 3.0, "y": 5.0}},
        {"expr": "clamp(sin(x), -0.5, 0.5) * hypot(x, y)", "env": {"x": 1.2, "y": -0.9}},
        {"expr": "1 / 0", "env": {}, "expect_nan": True},
        {"expr": "2^200", "env": {}, "expect_nan": True},
        {"expr": "pow(2, -129)", "env": {}, "expect_nan": True},
        {"expr": "fact(21)", "env": {}, "expect_nan": True},
        {"expr": "log(-1)", "env": {}, "expect_nan": True},
        {"expr": "log(8, 1)", "env": {}, "expect_nan": True},
        {"expr": "mod(5, 0)", "env": {}, "expect_nan": True},
        {"expr": "x + 1", "env": {}, "expect_nan": True},
    ]
    assert len(valid_cases) == 40

    rejected_cases: list[dict[str, Any]] = [
        {"expr": "constructor(1)"},
        {"expr": "__proto__ + 1"},
        {"expr": "toString(1)"},
        {"expr": "valueOf(1)"},
        {"expr": "hasOwnProperty(1)"},
        {"expr": "eval(1)"},
        {"expr": "Function(1)"},
        {"expr": "window + 1"},
        {"expr": "globalThis + 1"},
        {"expr": "document + 1"},
        {"expr": "process + 1"},
        {"expr": "__defineGetter__(1)"},
        {"expr": "P.x + 1"},
        {"expr": "x == 1"},
        {"expr": "x && y"},
        {"expr": ""},
        {"expr": "1..2"},
        {"expr": "."},
        {"expr": "sin"},
        {"expr": "clamp(1, 2)"},
        {"expr": "x" * 260},
        {"expr": "(" * 26 + "x" + ")" * 26},
        {"expr": "+".join(["1"] * 90)},
        {"expr": "+".join(["1"] * 70)},
    ]

    all_cases = valid_cases + rejected_cases
    proc = subprocess.run(
        [node_bin, "-e", _NODE_PARITY_HARNESS, str(_WEB_ROOT)],
        input=json.dumps({"cases": all_cases}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, f"Node parity harness failed: {proc.stderr}\n{proc.stdout}"
    node_results = json.loads(proc.stdout)
    assert len(node_results) == len(all_cases)

    for idx, case in enumerate(valid_cases):
        expr = case["expr"]
        env = case["env"]
        py_res = compile_safe_geom_expr_detailed(expr)
        ts_res = node_results[idx]
        assert py_res.ok and py_res.compiled is not None, f"Python rejected valid expr {expr!r}: {py_res}"
        assert ts_res["ok"] and ts_res["fast_ok"], f"TS rejected valid expr {expr!r}: {ts_res}"
        py_val = py_res.compiled(env)
        if case.get("expect_nan"):
            assert math.isnan(py_val), f"Expected Python NaN for {expr!r}, got {py_val}"
            assert ts_res["is_nan"] and ts_res["fast_is_nan"], f"Expected TS NaN for {expr!r}, got {ts_res}"
        else:
            assert math.isfinite(py_val), f"Expected finite Python value for {expr!r}, got {py_val}"
            assert ts_res["value"] is not None and ts_res["fast_value"] is not None, f"TS non-finite for {expr!r}"
            diff_det = abs(py_val - float(ts_res["value"]))
            diff_fast = abs(py_val - float(ts_res["fast_value"]))
            assert diff_det < 1e-12, f"Detailed parity mismatch for {expr!r}: py={py_val}, ts={ts_res['value']}"
            assert diff_fast < 1e-12, f"Fast parity mismatch for {expr!r}: py={py_val}, ts={ts_res['fast_value']}"

    for offset, case in enumerate(rejected_cases):
        expr = case["expr"]
        py_res = compile_safe_geom_expr_detailed(expr)
        ts_res = node_results[len(valid_cases) + offset]
        assert not py_res.ok, f"Python unexpectedly accepted invalid expr {expr!r}"
        assert not ts_res["ok"] and not ts_res["fast_ok"], f"TS unexpectedly accepted invalid expr {expr!r}: {ts_res}"
        assert abs(eval_geom_expr("2 + 3") - 5.0) < 1e-12


# ── 4. Runtime Wiring, Bindings & Strict Lazy-Load Boundary ──────────────────


def test_g3_runtime_wiring_whiteboard_scaffold_and_lazy_boundary() -> None:
    assert resolve_visualizer_id("lucern_geom_v1") == "html"
    assert resolve_visualizer_id("html_kit_v2") == "html"

    # Existing html_kit_v2 KC with optional_upgrade_engine="lucern_geom_v1" (S1)
    block_s1 = _resolve_kit_lab_block("j_math.u08.t09.s1", "blk_s1", "赵爽弦图")
    assert block_s1 is not None
    assert 'data-lucern-geom="v1"' in block_s1.html
    _assert_clean_geom_html(block_s1.html, "whiteboard:s1")

    # Empty-window KC upgraded directly to engine="lucern_geom_v1" (h_math.u12.*)
    block_m2 = _resolve_kit_lab_block("h_math.u12.t04.s3", "blk_m2", "等差数列")
    assert block_m2 is not None
    assert block_m2.template_id == "h_math.u12.t04.arith_seq_dual"
    assert 'data-lucern-geom="v1"' in block_m2.html
    _assert_clean_geom_html(block_m2.html, "whiteboard:h_math.u12.t04.s3")

    block_u12_1 = _resolve_kit_lab_block("h_math.u12.t01.s1", "blk_u12_1", "数列离散")
    assert block_u12_1 is not None
    assert 'data-lucern-geom="v1"' in block_u12_1.html
    _assert_clean_geom_html(block_u12_1.html, "whiteboard:h_math.u12.t01.s1")

    # step_scaffold_runtime._render_step_visualizer for both j_math.u08.t09.s1 and h_math.u12.*
    reg = get_atlas_registry()
    kc_s1 = reg.get_kc_or_none("j_math.u08.t09.s1")
    kc_m2 = reg.get_kc_or_none("h_math.u12.t04.s3")
    assert kc_s1 is not None and kc_m2 is not None

    spec_s1 = StepScaffoldProblemSpec(
        problem_id="p_s1",
        atlas_kc_id="j_math.u08.t09.s1",
        subject_id="j_math",
        stem_zh="已知直角三角形两直角边为 3 和 4",
        final_answer="5",
        lab_param_overrides={"a": 3.0, "b": 4.0},
    )
    html_s1, meta_s1 = _render_step_visualizer(kc_s1, spec_s1, kc_id="j_math.u08.t09.s1")
    assert 'data-lucern-geom="v1"' in html_s1
    assert meta_s1["scaled_for_display"] is False
    _assert_clean_geom_html(html_s1, "scaffold:s1")

    spec_m2 = StepScaffoldProblemSpec(
        problem_id="p_m2",
        atlas_kc_id="h_math.u12.t04.s3",
        subject_id="h_math",
        stem_zh="等差数列前 n 项和最值",
        final_answer="42",
        lab_param_overrides={"a0": 12.0, "d": -2.0, "n_cur": 6},
    )
    html_m2, meta_m2 = _render_step_visualizer(kc_m2, spec_m2, kc_id="h_math.u12.t04.s3")
    assert 'data-lucern-geom="v1"' in html_m2
    assert meta_m2["scaled_for_display"] is False
    _assert_clean_geom_html(html_m2, "scaffold:h_math.u12.t04.s3")

    # Lazy facade exports in html_templates
    assert has_geom_scene("j_math.u08.t09.s1.zhaoshuang") is True
    assert has_geom_scene("nonexistent.scene.id") is False
    rendered_direct = render_geom_scene_by_id("h_math.u12.t04.arith_seq_dual", overrides={"n_cur": 7})
    assert 'data-lucern-geom="v1"' in rendered_direct
    _assert_clean_geom_html(rendered_direct, "direct:m2")

    # Unit JSON size budget (< 60 KiB) and h_math.u07 / u09 3D exclusion
    for subj in ("j_math", "h_math"):
        for ufile in sorted((_SUBJECTS_DIR / subj / "units").glob("u*.json")):
            assert ufile.stat().st_size < 60 * 1024, f"{ufile.name} exceeds 60 KiB"
            if subj == "h_math" and ufile.name in ("u07.json", "u09.json"):
                udata = json.loads(ufile.read_text(encoding="utf-8"))
                for kc in udata.get("sub_kcs", []):
                    vb = kc.get("visualizer_binding") or {}
                    if vb.get("engine") == "lucern_geom_v1" or vb.get("optional_upgrade_engine") == "lucern_geom_v1":
                        sc3 = get_geom_scene(str(vb.get("scene_id") or ""))
                        assert sc3 is not None and sc3.get("engine") == "spatial3d"

    # Strict lazy-load boundary in fresh subprocess: import deeptutor.learning.atlas loads 0 geom_*/scene_store/subjects.*
    probe_atlas = (
        "import json, sys; "
        "import deeptutor.learning.atlas; "
        "loaded = sorted(m for m in sys.modules if "
        "'geom_' in m or 'scene_store' in m or 'kit_v2.subjects.' in m or 'kit_v2.registry' in m or 'deeptutor.agents.visualize' in m); "
        "print(json.dumps(loaded))"
    )
    assert json.loads(_run_fresh_python(probe_atlas)) == []

    # Importing has_geom_scene/render_geom_scene_by_id from html_templates loads 0 geom_*/scene_store until called
    probe_facade = (
        "import json, sys; "
        "from deeptutor.learning.atlas.html_templates import has_geom_scene, render_geom_scene_by_id; "
        "loaded = sorted(m for m in sys.modules if 'geom_' in m or 'scene_store' in m or 'kit_v2.subjects.' in m); "
        "print(json.dumps(loaded))"
    )
    assert json.loads(_run_fresh_python(probe_facade)) == []


# ── 5. Wave 1 Polish Regressions ─────────────────────────────────────────────


def _write_ready_parse_cache(
    cache_root: Path,
    source_digest: str,
    sig_hash: str,
    *,
    engine: str,
    stem: str,
    blocks: list[dict[str, Any]],
    markdown: str,
) -> Path:
    workdir = parse_cache.signature_dir(cache_root, source_digest[:16], sig_hash)
    auto_dir = workdir / "auto"
    auto_dir.mkdir(parents=True, exist_ok=True)
    (auto_dir / f"{stem}.md").write_text(markdown, encoding="utf-8")
    (auto_dir / f"{stem}_content_list.json").write_text(
        json.dumps(blocks, ensure_ascii=False), encoding="utf-8"
    )
    parse_cache.write_manifest(
        workdir,
        {
            "engine": engine,
            "signature": sig_hash,
            "source_hash": source_digest[:16],
            "source_digest": source_digest,
            "source_name": f"{stem}.pdf",
        },
    )
    return workdir


def test_g3_wave1_ingest_upgrade_clears_stale_scan_meta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    global_cache = tmp_path / "global_data" / "parse_cache"
    ws_root = tmp_path / "ws" / ".deeptutor" / "data"
    kb_dir = ws_root / "knowledge_bases" / "scanned_kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)

    pdf_path = raw_dir / "linear_alg.pdf"
    pdf_doc = PdfFixture()
    for _ in range(3):
        pdf_doc.add_page(width=400, height=500)
    pdf_doc.save(str(pdf_path))
    pdf_doc.close()

    from deeptutor.services import path_service
    from deeptutor.services.path_service import PathService

    ws_paths = PathService(workspace_root=ws_root)
    monkeypatch.setattr(path_service, "get_path_service", lambda: ws_paths)
    monkeypatch.setattr(
        path_service,
        "get_parse_cache_roots",
        lambda: (ws_paths.get_parse_cache_root(), global_cache),
    )

    class _FakeParser:
        def active_engine(self) -> str:
            return "text_only"

        def supports(self, source_path: Any, *, engine: Any = None) -> bool:
            return False

    monkeypatch.setattr("deeptutor.services.parsing.get_parse_service", lambda: _FakeParser())

    async def _fake_vectors(hub: Any, *, kb_id: Any, doc_id: Any, chunks: Any) -> dict[str, Any]:
        return {"embedded": 0, "reused": 0, "mode": "disabled"}

    monkeypatch.setattr("deeptutor.services.rag.vector_retrieval.index_native_vectors", _fake_vectors)

    # Initial ingest produces empty-shell scan_pending metadata
    ok = asyncio.run(ingest_kb_sources(kb_dir, [pdf_path], replace=True))
    assert ok is True

    hub = DocumentHub.for_kb(kb_dir)
    with hub.connect() as conn:
        row = conn.execute("SELECT doc_id, sha256 FROM documents LIMIT 1").fetchone()
        assert row is not None
        doc_id = str(row["doc_id"])
        digest = str(row["sha256"])
        meta_row = conn.execute(
            "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc_id,)
        ).fetchone()
        meta_before = json.loads(meta_row["metadata_json"])
        meta_before["scan_empty_pages"] = [0, 1, 2]
        meta_before["garbled_text_pages"] = [0]
        meta_before["extractor"] = "pdfbackend+scan_pending"
        meta_before["searchable_text_ratio"] = 0.0
        meta_before["scan_ocr_required"] = True
        conn.execute(
            "UPDATE ir_source_meta SET metadata_json=? WHERE doc_id=?",
            (json.dumps(meta_before, ensure_ascii=False), doc_id),
        )

    blocks = [
        {"type": "text", "text_level": 1, "page_idx": 0, "text": "第1章 行列式与矩阵"},
        {"type": "text", "page_idx": 0, "text": "二阶与三阶行列式的计算方法及性质证明。"},
        {"type": "text", "text_level": 1, "page_idx": 1, "text": "第2章 线性方程组"},
        {"type": "text", "page_idx": 1, "text": "高斯消元法与矩阵初等行变换求解线性方程组。"},
        {"type": "text", "text_level": 1, "page_idx": 2, "text": "第3章 特征值与特征向量"},
        {"type": "text", "page_idx": 2, "text": "实对称矩阵必可正交相似对角化。"},
    ]
    _write_ready_parse_cache(
        global_cache,
        digest,
        "sig_mineru_upgrade",
        engine="mineru",
        stem="linear_alg",
        blocks=blocks,
        markdown="# 第1章 行列式与矩阵\n\n高斯消元法与特征值分解。\n",
    )

    upgraded = maybe_upgrade_doc_from_parse_cache(hub, doc_id, kb_dir=kb_dir)
    assert upgraded is True

    with hub.connect(read_only=True) as conn:
        meta_after = json.loads(
            conn.execute("SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc_id,)).fetchone()[0]
        )
    assert meta_after["searchable_text_ratio"] >= 0.05
    assert meta_after["scan_ocr_required"] is False
    assert meta_after.get("scan_empty_pages") == []
    assert meta_after.get("garbled_text_pages") == []
    assert meta_after.get("extractor") == "mineru"
    assert meta_after.get("parse_cache_reused") is True


def test_g3_wave1_native_search_schedules_dedup_async_vector_index_without_blocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.rag import vector_retrieval

    class _FakeHub:
        def __init__(self, root: Path) -> None:
            self.root = root

        def iter_chunks(self, doc_id: str) -> list[dict[str, Any]]:
            return [{"chunk_id": f"{doc_id}:0", "text": "线性代数"}]

    class _FakeRouter:
        async def retrieve(self, scope: Any, query: str, budget: Any, precomputed_docs: Any = None) -> RetrievalBundle:
            return RetrievalBundle(
                1,
                [
                    {
                        "doc_id": "doc_1",
                        "source": "linear_alg.pdf",
                        "locator": 1,
                        "evidence_text": "矩阵乘法定义",
                    }
                ],
            )

    fake_hub = _FakeHub(tmp_path / "kb_root")
    fake_scope = native_search.RetrievalScope(frozenset({"kb_math"}), frozenset({"doc_1"}))

    monkeypatch.setattr(
        native_search,
        "_registered_scope_with_docs",
        lambda base, kb_name, provider, options: (
            fake_hub,
            fake_scope,
            True,
            {"doc_1": {"doc_role": "textbook"}},
            ["doc_1"],
        ),
    )
    monkeypatch.setattr(native_search, "make_router", lambda hub, scope, owner: _FakeRouter())

    async def _run() -> None:
        native_search._ACTIVE_VECTOR_UPGRADE_TASKS.clear()
        release_event = asyncio.Event()
        calls: list[tuple[str, str]] = []

        async def _slow_index(hub: Any, *, kb_id: str, doc_id: str, chunks: Any) -> int:
            calls.append((kb_id, doc_id))
            await release_event.wait()
            return 1

        monkeypatch.setattr(vector_retrieval, "index_native_vectors", _slow_index)

        # Search returns immediately without waiting on release_event!
        res1 = await asyncio.wait_for(
            native_search.search_registered(tmp_path, "kb_math", "矩阵", "native", {}),
            timeout=1.5,
        )
        assert res1 is not None and len(res1["sources"]) == 1
        assert len(native_search._ACTIVE_VECTOR_UPGRADE_TASKS) == 1

        # Second concurrent search deduplicates the pending background task
        res2 = await asyncio.wait_for(
            native_search.search_registered(tmp_path, "kb_math", "矩阵", "native", {}),
            timeout=1.5,
        )
        assert res2 is not None and len(res2["sources"]) == 1
        assert len(native_search._ACTIVE_VECTOR_UPGRADE_TASKS) == 1

        key = (str(fake_hub.root), "kb_math", "doc_1")
        task = native_search._ACTIVE_VECTOR_UPGRADE_TASKS[key]
        release_event.set()
        await asyncio.wait_for(task, timeout=1.5)
        await asyncio.sleep(0)
        assert len(calls) == 1
        assert key not in native_search._ACTIVE_VECTOR_UPGRADE_TASKS

        # Error in background task is cleanly retrieved via done_callback
        # Let the foreground read finish before releasing the failing worker.
        fail_index = asyncio.Event()

        async def _failing_index(hub: Any, *, kb_id: str, doc_id: str, chunks: Any) -> int:
            await fail_index.wait()
            raise RuntimeError("simulated gpu oom")

        monkeypatch.setattr(vector_retrieval, "index_native_vectors", _failing_index)
        res3 = await asyncio.wait_for(
            native_search.search_registered(tmp_path, "kb_math", "矩阵", "native", {}),
            timeout=1.5,
        )
        assert res3 is not None
        task_fail = native_search._ACTIVE_VECTOR_UPGRADE_TASKS[key]
        fail_index.set()
        with pytest.raises(RuntimeError, match="simulated gpu oom"):
            await asyncio.wait_for(task_fail, timeout=1.5)
        await asyncio.sleep(0)
        assert key not in native_search._ACTIVE_VECTOR_UPGRADE_TASKS

    asyncio.run(_run())


def test_g3_wave1_deploy_local_desktop_syncs_and_verifies_cjs_scripts() -> None:
    deploy_ps1 = _REPO_ROOT / "scripts" / "deploy-local-desktop.ps1"
    assert deploy_ps1.is_file()
    txt = deploy_ps1.read_text(encoding="utf-8")

    # Both *.mjs and *.cjs are mirrored & verified
    assert "'.mjs', '.cjs'" in txt
    assert "learning-browser-preload.cjs" in txt
    assert "Get-FileHash -LiteralPath $srcScript -Algorithm SHA256" in txt
    assert "Get-FileHash -LiteralPath $dstScript -Algorithm SHA256" in txt

    native_src = _DT_SRC / "apps" / "desktop" / "src"
    mjs_files = sorted(p.name for p in native_src.glob("*.mjs"))
    cjs_files = sorted(p.name for p in native_src.glob("*.cjs"))
    assert len(mjs_files) >= 35
    assert "learning-browser-preload.cjs" in cjs_files
    assert "learning-guest-preload.cjs" in cjs_files
    assert "preload.cjs" in cjs_files
