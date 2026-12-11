"""Regression tests for Lucern v1.1 G7 Track T4: G6 micro-polish & i18n_en cleanup."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from deeptutor.learning.atlas.kit_v2 import i18n_en
from deeptutor.learning.atlas.kit_v2.registry import (
    KIT_V2_TEMPLATE_IDS,
    render_visualizer_template,
)
from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
    _parse_html_for_node,
    _run_node_templates,
)

_DT_SRC = Path(__file__).resolve().parents[2]
_KIT_V2 = _DT_SRC / "deeptutor" / "learning" / "atlas" / "kit_v2"
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_SCRIPT_RE = re.compile(r"<script\b[^>]*>([\s\S]*?)</script>", re.IGNORECASE)
_STYLE_RE = re.compile(r"<style\b[^>]*>[\s\S]*?</style>", re.IGNORECASE)

_G6_POLISHED_IDS: tuple[str, ...] = (
    "phys_connected_pulley_sys_v1",
    "phys_kinematics_chase_vt_v1",
    "phys_thermo_pv_ideal_gas_v1",
    "phys_modern_photoelectric_v1",
    "phys_wheatstone_halfdeflect_v1",
    "chem_organic_retrosyn_mech_v1",
    "chem_ionic_coexist_mole_v1",
)


def _visible_text(html: str) -> str:
    stripped = _SCRIPT_RE.sub(" ", html)
    stripped = _STYLE_RE.sub(" ", stripped)
    return re.sub(r"<[^>]+>", " ", stripped)


def _js_string_literals(html: str) -> list[str]:
    out: list[str] = []
    for sc in _SCRIPT_RE.findall(html):
        for m in re.finditer(r"(['\"])((?:\\.|(?!\1).)*)\1", sc):
            out.append(m.group(2))
    return out


def test_t4_module_line_caps_and_i18n_en_stdlib_ast() -> None:
    targets = (
        _KIT_V2 / "subjects" / "h_phys_g6.py",
        _KIT_V2 / "subjects" / "h_chem_g6.py",
        _KIT_V2 / "i18n_en.py",
    )
    for path in targets:
        lines = path.read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 1000, f"{path.name} exceeded 1000 lines ({len(lines)})"

    i18n_src = (_KIT_V2 / "i18n_en.py").read_text(encoding="utf-8")
    tree = ast.parse(i18n_src, filename=str(_KIT_V2 / "i18n_en.py"))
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


def test_t4_exact_zh_en_dict_has_no_raw_asterisks_underscores_carets_or_html() -> None:
    for k, v in i18n_en._EXACT_ZH_EN.items():
        assert "_" not in v, f"Raw underscore in _EXACT_ZH_EN[{k!r}] -> {v!r}"
        assert "^" not in v, f"Raw caret in _EXACT_ZH_EN[{k!r}] -> {v!r}"
        assert not re.search(
            r"</?(?:sub|sup|i|b|span|div|tspan|p|br|strong|em)\b[^>]*>", v, re.IGNORECASE
        ), f"HTML tag in _EXACT_ZH_EN[{k!r}] -> {v!r}"
        if "*" in v and not any(tok in v for tok in ("AA*", "A*", "δ*", "eta*")):
            raise AssertionError(f"Raw multiplication '*' in _EXACT_ZH_EN[{k!r}] -> {v!r}")


def test_t4_all_94_templates_zh_and_en_polish_and_node_vm_script() -> None:
    assert len(KIT_V2_TEMPLATE_IDS) == 100
    js_payloads: list[dict[str, str]] = []
    dup_v0_patterns = (
        "Init v₀ v 0",
        "Block v₀ v 0",
        "Init/Top v₀ v",
        "Init v₀ v 1",
        "Init v₀ v 2",
        "v₀ v 0",
    )

    for tid in KIT_V2_TEMPLATE_IDS:
        for lang in ("zh", "en"):
            html = render_visualizer_template(tid, {}, lang=lang)
            assert "$" not in html, f"Bare '$' in {tid} ({lang})"
            vis = _visible_text(html)
            assert "^" not in vis, f"Bare '^' in visible text of {tid} ({lang})"
            if lang == "en":
                assert not _CJK_RE.search(vis), f"Residual CJK in visible {tid} (en)"
                vis_norm = re.sub(r"\s+", " ", vis)
                for pat in dup_v0_patterns:
                    assert pat not in vis_norm, f"Duplicate {pat!r} in {tid} (en)"
                for idx, sc in enumerate(_SCRIPT_RE.findall(html)):
                    assert not _CJK_RE.search(sc), f"Residual CJK in {tid} (en) script[{idx}]"

            if tid in _G6_POLISHED_IDS:
                for m in re.finditer(r"\S*_\S*", vis):
                    raise AssertionError(f"Visible underscore in {tid} ({lang}): {m.group(0)!r}")
                for lit in _js_string_literals(html):
                    if "_" in lit and not re.match(r"^[a-zA-Z0-9_.:#-]+$", lit):
                        raise AssertionError(f"Visible JS string underscore in {tid} ({lang}): {lit!r}")

            for idx, sc in enumerate(_SCRIPT_RE.findall(html)):
                js_payloads.append({"id": f"{tid}:{lang}#s{idx}", "code": sc})

    if shutil.which("node") is None:
        pytest.skip("node executable not available for vm.Script verification")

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


def test_t4_thermo_pv_process_localization_and_no_isotherm_leak_in_node() -> None:
    if shutil.which("node") is None:
        pytest.skip("node executable not available")

    for lang, expected_title, expected_elbl in (
        ("zh", "p-V 曲线: 等温 (T₂=300 K)", "Q = ΔU + W外"),
        ("en", "p-V Curve: Isothermal (T₂=300 K)", "Q = ΔU + Wext"),
    ):
        html = render_visualizer_template(
            "phys_thermo_pv_ideal_gas_v1", {"process": "isotherm", "t_k": 300}, lang=lang
        )
        scripts = _SCRIPT_RE.findall(html)
        assert scripts, "Missing script in phys_thermo_pv_ideal_gas_v1"
        runner = r"""
const vm = require('vm');
const code = process.argv[1];
const els = {};
function mkEl(id) {
  const pressed = id === 'tpv-proc';
  return {
    id, value: id === 'tpv-tk' ? '300' : (id === 'tpv-vr' ? '2.0' : ''),
    textContent: '', style: { setProperty() {} }, attrs: {},
    classList: { contains: () => false },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k] || ''; },
    addEventListener() {},
    querySelector(sel) {
      if (pressed && sel.includes('aria-pressed')) {
        return { getAttribute: (k) => (k === 'data-val' ? 'isotherm' : ''), value: 'isotherm' };
      }
      return null;
    },
    querySelectorAll() { return []; },
  };
}
const ctx = {
  Math, Number, String, Array, Object, JSON, isFinite, parseFloat,
  setTimeout: () => 0, ResizeObserver: undefined, matchMedia: () => ({ matches: false }),
  window: null,
  document: {
    documentElement: { getAttribute: () => '', dataset: {}, scrollHeight: 400 },
    body: { getAttribute: () => '' },
    getElementById(id) { return (els[id] ||= mkEl(id)); },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    addEventListener() {},
  },
};
ctx.window = ctx;
vm.runInNewContext(code, ctx);
process.stdout.write(JSON.stringify({
  title: els['tpv-tit']?.textContent || '',
  elbl: els['tpv-elbl']?.textContent || '',
}));
"""
        proc = subprocess.run(
            ["node", "-e", runner, scripts[0]],
            text=True,
            capture_output=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert out["title"] == expected_title
        assert out["elbl"] == expected_elbl
        assert not re.search(r"\bisotherm\b", out["title"], re.IGNORECASE)
        assert "_" not in out["title"] and "_" not in out["elbl"]


def test_t4_modified_templates_execute_cleanly_in_node_v8_dom_harness_zh_and_en() -> None:
    if shutil.which("node") is None:
        pytest.skip("node executable not available")

    target_ids = (
        "phys_thermo_pv_ideal_gas_v1",
        "phys_wheatstone_halfdeflect_v1",
        "phys_kinematics_chase_vt_v1",
        "phys_connected_pulley_sys_v1",
        "phys_modern_photoelectric_v1",
        "chem_ionic_coexist_mole_v1",
    )
    cases = []
    for tid in target_ids:
        for lang in ("zh", "en"):
            html = render_visualizer_template(tid, {}, lang=lang)
            dom, tpl_scripts, _ = _parse_html_for_node(html)
            cases.append(
                {
                    "id": f"{tid}:{lang}",
                    "dom": dom,
                    "scripts": tpl_scripts,
                    "exerciseAll": True,
                }
            )

    results = _run_node_templates(cases)
    assert len(results) == len(target_ids) * 2
    bad_non_finite = re.compile(r"\b(?:NaN|Infinity|undefined)\b")

    for res in results:
        cid = res["id"]
        assert res["ok"], f"{cid} threw in Node V8 DOM harness: {res.get('error')}"
        is_en = cid.endswith(":en")
        for st in res["states"]:
            tag = st["tag"]
            for kpi in st["kpis"]:
                txt = kpi["text"]
                assert not bad_non_finite.search(txt), f"{cid} ({tag}) KPI non-finite: {txt!r}"
                assert "_" not in txt, f"{cid} ({tag}) KPI underscore: {txt!r}"
                if is_en:
                    assert not _CJK_RE.search(txt), f"{cid} ({tag}) KPI CJK: {txt!r}"
            for node_txt in st["texts"]:
                txt = node_txt["text"]
                assert not bad_non_finite.search(txt), f"{cid} ({tag}) SVG text non-finite: {txt!r}"
                assert "_" not in txt, f"{cid} ({tag}) SVG text underscore: {txt!r}"
                if is_en:
                    assert not _CJK_RE.search(txt), f"{cid} ({tag}) SVG text CJK: {txt!r}"

