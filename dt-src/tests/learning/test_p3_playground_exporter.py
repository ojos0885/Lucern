"""Tests for P3 Track T2: Playground bundle exporter, static build, and grader.mjs."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_EXPORTER_PATH = _REPO_ROOT / "dt-src" / "scripts" / "export_playground_bundle.py"
_PLAYGROUND_DIR = _REPO_ROOT / "dt-src" / "apps" / "playground"
_BUILD_MJS = _PLAYGROUND_DIR / "build.mjs"
_GRADER_MJS = _PLAYGROUND_DIR / "grader.mjs"
_KATEX_DIST = _REPO_ROOT / "dt-src" / "web" / "node_modules" / "katex" / "dist"

EXPECTED_CN_UNITS = {
    "j_math.u01",
    "j_phys.u01",
    "j_chem.u01",
    "h_math.u02",
    "h_phys.u02",
    "h_chem.u01",
    "h_bio.u03",
    "u_calc.u01",
    "u_linalg.u01",
    "u_prob.u01",
}
EXPECTED_INTL_UNITS = {
    "intl_ap_calc_bc.u01",
    "intl_ap_phys_c.u01",
    "intl_mit_linalg.u01",
    "intl_mit_prob.u01",
}


def test_export_playground_bundle_cli_and_schema(tmp_path: Path) -> None:
    bundle_dir = tmp_path / "bundle"
    res = subprocess.run(
        [sys.executable, str(_EXPORTER_PATH), "--out", str(bundle_dir)],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr

    check_res = subprocess.run(
        [sys.executable, str(_EXPORTER_PATH), "--check", "--out", str(bundle_dir)],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_res.returncode == 0, check_res.stderr

    index_data = json.loads((bundle_dir / "index.json").read_text(encoding="utf-8"))
    units = index_data["units"]
    assert len(units) == 14
    unit_ids = {u["unit_id"] for u in units}
    assert unit_ids == EXPECTED_CN_UNITS | EXPECTED_INTL_UNITS

    for unit in units:
        assert unit["kc_count"] > 0
        shard_path = bundle_dir / unit["shard_path"]
        assert shard_path.is_file()
        shard = json.loads(shard_path.read_text(encoding="utf-8"))
        kcs = shard["kcs"]
        assert len(kcs) == unit["kc_count"]
        assert any(bool(k.get("feynman_card")) for k in kcs)
        assert any(bool(k.get("followup_tree")) for k in kcs)
        if unit["track"] == "cn":
            assert any(bool(k.get("srcdoc")) for k in kcs), f"Missing Kit v2 srcdoc in {unit['unit_id']}"
        else:
            assert unit["license"] == "Apache-2.0"
            assert any(bool(k.get("diagram_svg")) for k in kcs), f"Missing diagram_svg in {unit['unit_id']}"

        for kc in kcs:
            assert kc["steps"], f"Empty steps in {kc['kc_id']}"
            for st in kc["steps"]:
                assert st["expected_answer"], f"Empty answer in {kc['kc_id']}.{st['step_id']}"
            svg = kc.get("diagram_svg") or ""
            if svg:
                assert not re.search(r"<script\b|javascript:|on[a-z]+\s*=", svg, re.I)
            srcdoc = kc.get("srcdoc") or ""
            if srcdoc:
                assert "allow-same-origin" not in srcdoc.lower()
                assert not re.search(r"https?://", re.sub(r"xmlns(?::xlink)?\s*=\s*['\"][^'\"]+['\"]", "", srcdoc))


def test_playground_build_mjs_and_budgets(tmp_path: Path) -> None:
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("node not found in PATH")
    if not _KATEX_DIST.is_dir():
        pytest.skip("offline katex dist not installed in dt-src/web/node_modules")

    bundle_dir = tmp_path / "bundle"
    dist_dir = tmp_path / "dist"
    subprocess.run(
        [sys.executable, str(_EXPORTER_PATH), "--out", str(bundle_dir)],
        cwd=str(_REPO_ROOT),
        check=True,
    )

    build_res = subprocess.run(
        [node_bin, str(_BUILD_MJS), "--out", str(dist_dir), "--bundle-dir", str(bundle_dir)],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert build_res.returncode == 0, build_res.stderr or build_res.stdout
    summary = json.loads(build_res.stdout.strip().splitlines()[-1])
    assert summary["ok"] is True
    assert summary["unit_count"] == 14
    assert summary["initial_shell_gzip_bytes"] < 180 * 1024
    assert summary["katex_fonts_count"] >= 10

    assert (dist_dir / "vendor" / "katex" / "katex.min.css").is_file()
    assert (dist_dir / "vendor" / "katex" / "katex.min.js").is_file()
    assert (dist_dir / "vendor" / "katex" / "contrib" / "auto-render.min.js").is_file()

    html_raw = (dist_dir / "index.html").read_text(encoding="utf-8")
    assert 'sandbox="allow-scripts"' in html_raw
    assert 'referrerpolicy="no-referrer"' in html_raw
    assert "allow-same-origin" not in html_raw


def test_playground_grader_mjs_modes() -> None:
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("node not found in PATH")

    grader_url = _GRADER_MJS.resolve().as_uri()
    script = f"""
import assert from "node:assert/strict";
import {{ gradeAnswer, gradeStep }} from {json.dumps(grader_url)};

// 1. MCQ + misconception feedback (zero-spoiler)
const mcqStep = {{
  answer_type: "choice",
  expected_answer: "A",
  options: {{ A: "$-3$", B: "$+3$", C: "$0$" }},
  distractor_misconceptions: {{ B: "jm_neg_num_order" }},
  misconception_feedback: {{
    B: {{ code: "jm_neg_num_order", reason_zh: "相反方向应加负号", reason_en: "Opposite direction takes minus sign" }}
  }},
  hints: [{{ level: 1, prompt_zh: "注意正负方向约定", prompt_en: "Check positive direction convention" }}]
}};
assert.equal(gradeStep(mcqStep, "A", "zh").correct, true);
const wrongMcq = gradeStep(mcqStep, "b", "en");
assert.equal(wrongMcq.correct, false);
assert.equal(wrongMcq.misconceptionCode, "jm_neg_num_order");
assert.match(wrongMcq.feedbackEn, /minus sign/i);
assert.equal(wrongMcq.hintEn, "Check positive direction convention");

// 2. Numeric tolerance: fractions, scientific notation, constants
assert.equal(gradeAnswer({{ answer_type: "numeric", expected_answer: "0.75" }}, "\\\\frac{{3}}{{4}}").correct, true);
assert.equal(gradeAnswer({{ answer_type: "numeric", expected_answer: "0.0015" }}, "1.5\\\\times 10^{{-3}}").correct, true);
assert.equal(gradeAnswer({{ answer_type: "numeric", expected_answer: "2*pi" }}, "6.2832").correct, true);
assert.equal(gradeAnswer({{ answer_type: "numeric", expected_answer: "\\\\sqrt{{2}}" }}, "1.4142").correct, true);

// 3. Canonical sets and intervals
assert.equal(gradeAnswer({{ expected_answer: "{{1, -1}}" }}, "\\\\{{-1, 1\\\\}}").correct, true);
assert.equal(gradeAnswer({{ expected_answer: "{{0, \\\\pi}}" }}, "{{3.14159, 0}}").correct, true);
assert.equal(gradeAnswer({{ expected_answer: "(-inf, 2) U [3, 5]" }}, "(-\\\\infty, 2) \\\\cup [3, 5]").correct, true);
assert.equal(gradeAnswer({{ expected_answer: "[1, 3) U [3, 5]" }}, "[1, 5]").correct, true);
assert.equal(gradeAnswer({{ expected_answer: "(-inf, 2) U [3, 5]" }}, "(-inf, 2] U [3, 5]").correct, false);

console.log("GRADER_OK");
"""
    res = subprocess.run(
        [node_bin, "--input-type=module", "-e", script],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr or res.stdout
    assert "GRADER_OK" in res.stdout


def test_playground_grader_mjs_nested_frac_and_cjk_operators() -> None:
    """Regression test for Gate 2 Challenger bugs: nested braces in \\frac and full-width CJK operators."""
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("node not found in PATH")

    grader_url = _GRADER_MJS.resolve().as_uri()
    script = f"""
import assert from "node:assert/strict";
import {{ gradeAnswer }} from {json.dumps(grader_url)};

// Nested brace inside \\frac (e.g. \\frac{{\\sqrt{{2}}}}{{2}})
assert.equal(
  gradeAnswer({{ answer_type: "numeric", expected_answer: "\\\\frac{{\\\\sqrt{{2}}}}{{2}}" }}, "\\\\sqrt{{2}}/2").correct,
  true,
  "Expected \\\\frac{{\\\\sqrt{{2}}}}{{2}} == \\\\sqrt{{2}}/2"
);

// Full-width CJK IME operators (－ U+FF0D, ／ U+FF0F, ＝ U+FF1D)
assert.equal(
  gradeAnswer({{ answer_type: "numeric", expected_answer: "-0.5" }}, "\\uff0d0.5").correct,
  true,
  "Expected full-width minus －0.5 == -0.5"
);
assert.equal(
  gradeAnswer({{ answer_type: "numeric", expected_answer: "-0.5" }}, "\\uff0d1\\uff0f2").correct,
  true,
  "Expected full-width slash －1／2 == -0.5"
);
assert.equal(
  gradeAnswer({{ answer_type: "symbolic", expected_answer: "x = 2" }}, "x \\uff1d 2").correct,
  true,
  "Expected full-width equals x ＝ 2 == x = 2"
);
"""
    res = subprocess.run(
        [node_bin, "--input-type=module", "-e", script],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr or res.stdout


def _load_exported_bundle(tmp_path: Path) -> tuple[dict, dict[str, dict]]:
    bundle_dir = tmp_path / "bundle"
    res = subprocess.run(
        [sys.executable, str(_EXPORTER_PATH), "--out", str(bundle_dir)],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    index_data = json.loads((bundle_dir / "index.json").read_text(encoding="utf-8"))
    shards: dict[str, dict] = {}
    for unit in index_data["units"]:
        shards[unit["unit_id"]] = json.loads((bundle_dir / unit["shard_path"]).read_text(encoding="utf-8"))
    return index_data, shards


def _selected_answer_value(step: dict) -> str:
    expected = str(step.get("expected_answer") or "").strip()
    options = step.get("options") or {}
    if step.get("answer_type") == "choice" and expected in options:
        return str(options[expected]).strip()
    return expected


def test_playground_static_cleanliness_regression() -> None:
    """Regression 1: no v1.7.2/HKUDS/DeepTutor/fake SHA-256/YaHei/!important/raw unit_id, convert bar at bottom."""
    html = (_PLAYGROUND_DIR / "index.html").read_text(encoding="utf-8")
    css = (_PLAYGROUND_DIR / "styles.css").read_text(encoding="utf-8")
    app_mjs = (_PLAYGROUND_DIR / "app.mjs").read_text(encoding="utf-8")

    for name, content in (("index.html", html), ("styles.css", css), ("app.mjs", app_mjs)):
        assert "v1.7.2" not in content, f"Stale v1.7.2 found in {name}"
        assert "HKUDS" not in content, f"HKUDS reference found in {name}"
        assert "DeepTutor" not in content, f"DeepTutor reference found in {name}"
        for fake_hash in ("e3b0c442", "9f86d081", "4b227777", "0000000000000000"):
            assert fake_hash not in content, f"Fake hash {fake_hash} found in {name}"

    assert "#pg-copy-sha-btn" not in html and "pg-copy-sha-btn" not in html
    assert "v1.1.0" in html and "SHA256SUMS.txt" in html
    assert "v1.1.0" in app_mjs and "SHA256SUMS.txt" in app_mjs

    assert "Microsoft YaHei" not in css
    assert "!important" not in css

    main_start = html.index("<main")
    main_end = html.index("</main>")
    workspace_pos = html.index('class="pg-workspace"')
    convert_pos = html.index('class="pg-convert-bar"')
    assert main_start < workspace_pos < convert_pos < main_end

    meta_line_match = re.search(r"el\.unitMeta\.textContent\s*=\s*([^\n;]+)", app_mjs)
    assert meta_line_match is not None
    assert "shard.unit_id" not in meta_line_match.group(1)


def test_playground_css_and_iframe_height_fixes_regression() -> None:
    """Regression 2: explicit [hidden] rules, min-height 480px, postMessage height clamping & KC reset."""
    css = (_PLAYGROUND_DIR / "styles.css").read_text(encoding="utf-8")
    app_mjs = (_PLAYGROUND_DIR / "app.mjs").read_text(encoding="utf-8")

    assert "!important" not in css
    assert re.search(r"\[hidden\]\s*\{[^}]*display\s*:\s*none", css)
    assert re.search(r"\.pg-kit-frame\s*\{[^}]*min-height\s*:\s*480px", css)

    assert "ev.source !== el.kitFrame.contentWindow" in app_mjs
    assert "lucern-kit-height" in app_mjs and "lk:height" in app_mjs
    assert "Math.max(380, Math.min(760" in app_mjs
    assert 'el.kitFrame.style.height = ""' in app_mjs


def test_exported_shards_zero_black_filled_svg_paths(tmp_path: Path) -> None:
    """Regression 3: 0 unclosed <path stroke=...> elements missing fill= across all exported shards."""
    _, shards = _load_exported_bundle(tmp_path)
    path_tag_re = re.compile(r"<path\b([^>]*?)>", re.IGNORECASE)
    missing_fill: list[str] = []
    for unit_id, shard in shards.items():
        for kc in shard["kcs"]:
            svg = kc.get("diagram_svg") or ""
            for m in path_tag_re.finditer(svg):
                attrs = m.group(1)
                if re.search(r"\bstroke\s*=", attrs, re.I) and not re.search(r"\bfill\s*=", attrs, re.I):
                    missing_fill.append(f"{unit_id}/{kc['kc_id']}: <path{attrs}>")
    assert not missing_fill, f"SVG <path> elements missing fill attribute: {missing_fill}"


def test_exported_intl_frames_zero_naked_latex(tmp_path: Path) -> None:
    """Regression 4: 0 naked LaTeX lines across exported intl frames[].board_markdown_en."""
    _, shards = _load_exported_bundle(tmp_path)
    latex_cmd_re = re.compile(
        r"\\(?:lim|frac|quad|text|infty|to|implies|left|right|sin|cos|tan|Omega|sqrt|cdot|times|sum|int)\b"
    )
    naked: list[str] = []
    for unit_id in EXPECTED_INTL_UNITS:
        for kc in shards[unit_id]["kcs"]:
            for fr in kc.get("frames") or []:
                md = str(fr.get("board_markdown_en") or "").strip()
                if latex_cmd_re.search(md) and "$" not in md and "\\(" not in md and "\\[" not in md:
                    naked.append(f"{kc['kc_id']}#f{fr.get('frame_index')}: {md}")
    assert not naked, f"Naked LaTeX lines found in exported frames: {naked}"


def test_exported_intl_kcs_math_correctness(tmp_path: Path) -> None:
    """Regression 5: 0 literal 'undefined' and exact mathematical fixes across international KCs."""
    _, shards = _load_exported_bundle(tmp_path)
    js_undef_re = re.compile(r"(?:^\s*undefined\s*$|\{\s*undefined\s*\}|[=:]\s*undefined\b)")
    by_kc: dict[str, dict] = {}

    def _walk_strings(obj: object, ctx: str) -> None:
        if isinstance(obj, str):
            assert not js_undef_re.search(obj), f"Literal 'undefined' token leaked in {ctx}: {obj!r}"
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                _walk_strings(item, f"{ctx}[{idx}]")
        elif isinstance(obj, dict):
            for key, val in obj.items():
                _walk_strings(val, f"{ctx}.{key}")

    for unit_id in EXPECTED_INTL_UNITS:
        _walk_strings(shards[unit_id], unit_id)
        for kc in shards[unit_id]["kcs"]:
            by_kc[kc["kc_id"]] = kc

    assert len(by_kc) == 32

    k01 = by_kc["intl_ap_calc_bc.u01.k01"]
    assert "x^2 - 7x + 10" in k01["stem_en"]
    assert _selected_answer_value(k01["steps"][0]) == "-3"
    assert _selected_answer_value(k01["steps"][1]) == "DNE"

    k02 = by_kc["intl_ap_calc_bc.u01.k02"]
    assert _selected_answer_value(k02["steps"][1]) == "-inf"

    k04 = by_kc["intl_ap_calc_bc.u01.k04"]
    assert "x^2 \\sin(7/x)" in k04["stem_en"]
    assert "x^2 / 6" in k04["diagram_svg"] and "x^0.3333" not in k04["diagram_svg"]
    assert _selected_answer_value(k04["steps"][0]) == "1"
    assert _selected_answer_value(k04["steps"][1]) == "0"

    k05 = by_kc["intl_ap_calc_bc.u01.k05"]
    assert "[-2, 0]" in k05["stem_en"]
    assert "-8(7) + 2(6) + 1" in k05["steps"][0]["prompt_en"]
    assert "-87 + 26" not in k05["steps"][0]["prompt_en"]

    k06 = by_kc["intl_ap_calc_bc.u01.k06"]
    assert "a x^2 + 6" in k06["stem_en"]
    assert _selected_answer_value(k06["steps"][0]) == "10"
    assert _selected_answer_value(k06["steps"][1]) == "1"

    pk01 = by_kc["intl_ap_phys_c.u01.k01"]
    assert _selected_answer_value(pk01["steps"][0]).startswith("112")
    assert _selected_answer_value(pk01["steps"][1]) == "96"

    pk06 = by_kc["intl_ap_phys_c.u01.k06"]
    assert "{param." not in json.dumps(pk06, ensure_ascii=False)

    pk07 = by_kc["intl_ap_phys_c.u01.k07"]
    assert "10" in pk07["stem_en"]
    assert _selected_answer_value(pk07["steps"][0]) == "2"
    assert _selected_answer_value(pk07["steps"][1]) == "20"

    lk03 = by_kc["intl_mit_linalg.u01.k03"]
    assert _selected_answer_value(lk03["steps"][1]) == "13"

    lk04 = by_kc["intl_mit_linalg.u01.k04"]
    assert "$(2,2)$ pivot" in lk04["steps"][0]["prompt_en"]
    assert _selected_answer_value(lk04["steps"][0]) == "36/7"

    lk05 = by_kc["intl_mit_linalg.u01.k05"]
    assert _selected_answer_value(lk05["steps"][1]) == "1681"

    lk07 = by_kc["intl_mit_linalg.u01.k07"]
    assert _selected_answer_value(lk07["steps"][1]) == "13"

    mk02 = by_kc["intl_mit_prob.u01.k02"]
    assert "14 people were surveyed" in mk02["stem_en"]
    assert _selected_answer_value(mk02["steps"][0]) == "14"
    assert _selected_answer_value(mk02["steps"][1]) == "2"

    mk03 = by_kc["intl_mit_prob.u01.k03"]
    assert "12 students" in mk03["stem_en"]
    assert _selected_answer_value(mk03["steps"][0]) == "369600"
    assert _selected_answer_value(mk03["steps"][1]) == "15400"

    mk05 = by_kc["intl_mit_prob.u01.k05"]
    assert "{c - 2}" not in mk05["steps"][1]["prompt_en"]
    assert _selected_answer_value(mk05["steps"][1]) == "1575"

    mk06 = by_kc["intl_mit_prob.u01.k06"]
    assert _selected_answer_value(mk06["steps"][0]) == "5/18"
    assert _selected_answer_value(mk06["steps"][1]) == "13/18"


def test_g5_r4_playground_k04_svg_frames_and_l10n_regression(tmp_path: Path) -> None:
    """R4.5 regression: k04 Squeeze Theorem SVG/frames, [hidden] cascade at bottom, and zh/en l10n."""
    _, shards = _load_exported_bundle(tmp_path)
    calc_kcs = {kc["kc_id"]: kc for kc in shards["intl_ap_calc_bc.u01"]["kcs"]}
    k04 = calc_kcs["intl_ap_calc_bc.u01.k04"]
    svg = k04["diagram_svg"]

    assert "a1,1 0 0 1 0,-51" not in svg
    assert 'viewBox="0 0 360 220"' in svg
    assert "#2c6a9e" in svg and "#a84b18" in svg and "#1e6f43" in svg
    assert "M45,38 Q180,182 315,38" in svg
    assert "M45,182 Q180,38 315,182" in svg

    poly_m = re.search(r'<polyline\b[^>]*\bpoints="([^"]+)"', svg)
    assert poly_m is not None
    pts = [tuple(float(v) for v in p.split(",")) for p in poly_m.group(1).split()]
    assert len(pts) == 160
    # Every sampled point (px, py) stays within the ±x^2/6 envelope around (180, 110)
    for px, py in pts:
        x_val = (px - 180.0) / 45.0
        max_dy = (x_val * x_val / 6.0) * 48.0 + 0.15
        assert abs(py - 110.0) <= max_dy

    pos_m = re.search(r'<text\b[^>]*\by="(\d+(?:\.\d+)?)"[^>]*>y\s*=\s*x\^2\s*/\s*6</text>', svg)
    neg_m = re.search(r'<text\b[^>]*\by="(\d+(?:\.\d+)?)"[^>]*>y\s*=\s*-x\^2\s*/\s*6</text>', svg)
    assert pos_m is not None and neg_m is not None
    assert float(pos_m.group(1)) < float(neg_m.group(1))

    frames_by_idx = {int(fr["frame_index"]): fr for fr in k04["frames"]}
    for idx in (2, 3):
        bm = frames_by_idx[idx]["board_markdown_en"]
        assert r"$g(x) = x \sin(\frac{1}{x})$" not in bm
        assert r"x^2 \sin" in bm

    css = (_PLAYGROUND_DIR / "styles.css").read_text(encoding="utf-8")
    assert "!important" not in css
    media_pos = css.index("@media (max-width: 960px)")
    hidden_btn_pos = css.index(".pg-btn[hidden]")
    assert hidden_btn_pos > media_pos
    for sel in (
        "[hidden]",
        ".pg-btn[hidden]",
        ".pg-convert-bar[hidden]",
        ".pg-iframe-wrap[hidden]",
        ".pg-svg-box[hidden]",
        ".pg-frames-list[hidden]",
        ".pg-feedback[hidden]",
        ".pg-hint-box[hidden]",
        ".pg-feynman-block[hidden]",
        "#pg-lab-empty[hidden]",
    ):
        assert sel in css[media_pos:], f"Missing {sel} at bottom of styles.css"

    app_mjs = (_PLAYGROUND_DIR / "app.mjs").read_text(encoding="utf-8")
    for token in ("Lucern 双许可", "Apache-2.0 开源", "国内", "国际", "Lucern Dual-License", "Intl"):
        assert token in app_mjs
