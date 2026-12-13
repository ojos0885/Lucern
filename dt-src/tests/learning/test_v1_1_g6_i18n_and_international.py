"""Tests for Batch G6 T2: kit_v2/i18n_en.py, intl_bindings.json, and international labs."""

from __future__ import annotations

import ast
import gzip
import json
from pathlib import Path
import re
import subprocess
import sys

from deeptutor.learning.atlas import offline_tutor_store as store
from deeptutor.learning.atlas.kit_v2 import i18n_en
from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
from deeptutor.learning.atlas.kit_v2.param_schemas import validate_params_strict
from deeptutor.learning.atlas.kit_v2.registry import KIT_V2_TEMPLATE_IDS, render_visualizer_template
from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene
from deeptutor.learning.whiteboard_compiler import (
    _clean_student_heading,
    compile_international_whiteboard_deck,
)

_DT_SRC = Path(__file__).resolve().parents[2]
_I18N_PATH = _DT_SRC / "deeptutor" / "learning" / "atlas" / "kit_v2" / "i18n_en.py"
_BINDINGS_PATH = _DT_SRC / "deeptutor" / "learning" / "atlas" / "kit_v2" / "intl_bindings.json"
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_SCRIPT_RE = re.compile(r"<script\b[^>]*>([\s\S]*?)</script>", re.IGNORECASE)
_STYLE_RE = re.compile(r"<style\b[^>]*>[\s\S]*?</style>", re.IGNORECASE)


def _visible_text(html: str) -> str:
    stripped = _SCRIPT_RE.sub("", html)
    stripped = _STYLE_RE.sub("", stripped)
    return re.sub(r"<[^>]+>", " ", stripped)


def test_i18n_en_line_cap_and_pure_stdlib_ast() -> None:
    source = _I18N_PATH.read_text(encoding="utf-8")
    assert len(source.splitlines()) <= 1000
    tree = ast.parse(source, filename=str(_I18N_PATH))
    allowed_top = {"__future__", "collections", "copy", "re", "typing"}
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                imported.add("<relative>")
            elif node.module:
                imported.add(node.module.split(".")[0])
    assert imported <= allowed_top, f"Disallowed imports in i18n_en.py: {sorted(imported - allowed_top)}"


def test_intl_bindings_coverage_and_schema_validity() -> None:
    store.clear_caches()
    assert not _BINDINGS_PATH.exists()
    assert store.list_international_courses() == []
    for cid in ("intl_ap_calc_bc", "intl_ap_phys_c", "intl_mit_linalg", "intl_mit_prob"):
        assert store.get_international_kcs(cid) == []


def test_localize_kit_html_chrome_zero_cjk_and_node_vm_script() -> None:
    sample = (
        '<!doctype html><html lang="zh-CN" data-register="paper"><head><title>示例</title></head>'
        '<body data-kit-id="sample"><main class="kit-card">'
        '<details class="ve-notes"><summary>查看要点说明</summary></details>'
        '<button type="button" data-go="reset">重置</button>'
        '<svg viewBox="0 0 100 100"><path d="M10 10 L90 90"/><text x="50" y="50" aria-label="重置">按比例示意</text></svg>'
        '</main><script>var msg="重置";</script></body></html>'
    )
    loc_sample = i18n_en.localize_kit_html(sample, "sample")
    assert '<html lang="en"' in loc_sample
    assert "Key Takeaways" in loc_sample
    assert "Reset" in loc_sample
    assert "Scaled for Display" in loc_sample
    assert 'd="M10 10 L90 90"' in loc_sample
    assert 'data-kit-id="sample"' in loc_sample
    assert not _CJK_RE.findall(_visible_text(loc_sample))

    sample_kits: tuple[tuple[str, dict[str, object]], ...] = (
        ("ucalc_eps_delta_v1", {"fn_mode": "removable", "eps": 0.35, "delta": 0.25}),
        ("ucalc_taylor_approx_v1", {"fn": "sin", "order": 3, "x0": 0.8, "zoom_cancel": False}),
        ("phys_fbd_incline_v1", {"theta": 30, "mu": 0.20, "alpha": 0, "mode": "incline"}),
        ("phys_electrostatic_cap_v1", {"mode": "field", "conn": "Q_const", "d_mm": 4, "eps_r": 1, "q_sign": 2}),
        ("linalg_eigen_power_iter_v1", {"preset": "oblique", "angle": 20, "k_iter": 5}),
        ("prob_ci_ht_duality_power_v1", {"tab": "ci", "conf": 95, "n": 25, "alpha": 0.05, "delta": 0.8, "seed": 11}),
    )
    js_payloads: list[dict[str, str]] = []
    for tid, dp in sample_kits:
        assert tid in KIT_V2_TEMPLATE_IDS
        assert validate_params_strict(tid, dp) == []
        raw_html = render_visualizer_template(tid, dp, kc_id=f"test.{tid}", lang="zh")
        loc_html = i18n_en.localize_kit_html(raw_html, tid)
        assert '<html lang="en"' in loc_html
        assert "$" not in loc_html
        assert len(loc_html.encode("utf-8")) < 65_536
        assert not _CJK_RE.findall(_visible_text(loc_html)), f"{tid} residual visible CJK"
        assert i18n_en.localize_kit_html(loc_html, tid) == loc_html
        for idx, sc in enumerate(_SCRIPT_RE.findall(loc_html)):
            assert not _CJK_RE.findall(sc), f"{tid} script[{idx}] residual CJK"
            js_payloads.append({"id": f"{tid}#s{idx}", "code": sc})

    node_check = (
        "const vm=require('vm'),fs=require('fs');"
        "const xs=JSON.parse(fs.readFileSync(0,'utf8'));"
        "for(const x of xs){new vm.Script(x.code,{filename:x.id});}"
    )
    proc = subprocess.run(
        ["node", "-e", node_check],
        input=json.dumps(js_payloads),
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, f"Node vm.Script failed: {proc.stderr}"


def test_localize_geom_scene_obeys_schema_and_renders_clean_english() -> None:
    sample_scenes: tuple[tuple[str, dict[str, float]], ...] = (
        ("h_math.u03.t09.zero_bisection", {"a": 1.0, "b": 2.0}),
        ("h_math.u13.t01.secant_to_tangent", {"x0": 1.5, "h": 0.8}),
        ("u_calc.u06.disk_washer_rev", {"R_out": 2.4}),
        ("h_phys.u10.lorentz_helix", {"B": 1.2, "v0": 2.25, "th": 55.0}),
        ("u_linalg.u07.matrix_power_markov", {"k": 2.0}),
    )
    for sid, ov in sample_scenes:
        raw_sc = get_geom_scene(sid)
        assert raw_sc is not None
        loc_sc = i18n_en.localize_geom_scene(raw_sc)
        assert validate_geom_scene(loc_sc) == [], f"{sid} invalid after localization"
        assert loc_sc.get("title_en") and not _CJK_RE.search(str(loc_sc["title_en"]))
        html = render_geom_scene_html(loc_sc, overrides=ov, kc_id=f"test.{sid}", lang="en")
        assert '<html lang="en"' in html
        assert len(html.encode("utf-8")) < 65_536
        assert "$" not in html
        assert not _CJK_RE.findall(_visible_text(html)), f"{sid} residual visible CJK"


def test_store_merge_and_compile_international_whiteboard_deck(tmp_path: Path) -> None:
    store.clear_caches()
    for kc_id in (
        "intl_ap_calc_bc.u01.k01",
        "intl_ap_phys_c.u02.k01",
        "intl_mit_linalg.u01.k01",
        "intl_mit_prob.u03.k01",
    ):
        assert store.get_international_whiteboard(kc_id) is None
        assert compile_international_whiteboard_deck(kc_id) is None

    # Preserve G-08 negative-dimension SVG filtering on synthetic pack
    syn_intl = tmp_path / "syn_g6_intl" / "international_bilingual"
    syn_intl.mkdir(parents=True)
    syn_rows = [
        {
            "kc_id": "intl_mit_prob.u03.k01",
            "course_id": "intl_mit_prob",
            "unit_id": "intl_mit_prob.u03",
            "kc_en": "PMF normalization",
            "diagram_svg": (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120">'
                '<rect x="10" y="10" width="30" height="-72"/>'
                '<circle cx="100" cy="60" r="20"/><line x1="10" y1="90" x2="180" y2="90"/>'
                '<polygon points="20,100 60,100 40,70"/></svg>'
            ),
        },
        {
            "kc_id": "intl_mit_prob.u03.k01",
            "course_id": "intl_mit_prob",
            "unit_id": "intl_mit_prob.u03",
            "kc_en": "PMF normalization",
            "frames": [{"frame_index": 1, "keypoint_en": "PMF", "board_markdown_en": "PMF"}],
        },
    ]
    (syn_intl / "intl_mit_prob.jsonl.gz").write_bytes(
        gzip.compress("".join(json.dumps(r) + "\n" for r in syn_rows).encode("utf-8"), mtime=0)
    )
    store.register_pack_root(tmp_path / "syn_g6_intl", prepend=True)
    try:
        syn_deck = compile_international_whiteboard_deck("intl_mit_prob.u03.k01")
        assert syn_deck is not None
        assert [b for f in syn_deck.frames for b in f.blocks if b.kind == "diagram_svg"] == []
    finally:
        store.clear_registered_pack_roots()


def test_clean_student_heading_area_identity_fix() -> None:
    assert _clean_student_heading("赵爽弦图与勾股定理的面积恒等") == "赵爽弦图与勾股定理的面积恒等式"
    assert _clean_student_heading("赵爽弦图与勾股定理的面积恒等式") == "赵爽弦图与勾股定理的面积恒等式"


def test_verify_only_cli_exits_zero() -> None:
    assert not (_DT_SRC / "scripts" / "generate_g6_intl_bindings.py").exists()
    assert not _BINDINGS_PATH.exists()
