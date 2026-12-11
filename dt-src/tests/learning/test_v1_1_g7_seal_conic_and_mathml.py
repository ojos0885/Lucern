"""Regression suite for Lucern v1.1 G7-Seal Track T3:
- math_conic_unifier_v1 e=1 nonsingular Cartesian parabola & finite/bounds guards
- Pure-stdlib offline HTML5 <math> (MathML Core) typesetter (<= 350 LOC, 0 forbidden imports)
- geom_html_host.py MathML integration, <title> plain-text preservation, and < 65,536 B cap
"""

from __future__ import annotations

import ast
import gzip
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

from deeptutor.learning.atlas.kit_v2.geom_html_host import (
    _HOST_CSS,
    _format_math_html,
    render_geom_scene_html,
)
from deeptutor.learning.atlas.kit_v2.geom_motherboards import (
    LIST_MOTHERBOARD_IDS,
    instantiate_motherboard,
)
from deeptutor.learning.atlas.kit_v2.mathml_typeset import format_math_ml
from deeptutor.learning.atlas.kit_v2.subjects.h_math import _build_hmath_conic_ecc

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DT_SRC = _REPO_ROOT / "dt-src"
_MATHML_PATH = _DT_SRC / "deeptutor" / "learning" / "atlas" / "kit_v2" / "mathml_typeset.py"
_SCENES_V1_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "offline_packs" / "scenes_v1"

_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)
_SCRIPT_RE = re.compile(r"<script\b[^>]*>[\s\S]*?</script>", re.IGNORECASE)
_STYLE_RE = re.compile(r"<style\b[^>]*>[\s\S]*?</style>", re.IGNORECASE)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def test_t3_conic_unifier_parabola_cartesian_and_guards() -> None:
    html_doc = _build_hmath_conic_ecc({"e": 1.0, "k": 0.8, "m": 0.4})
    assert len(html_doc.encode("utf-8")) < 65_536
    assert "$" not in html_doc
    assert not re.search(r"https?://", _W3C_SVG_XMLNS_RE.sub("", html_doc), re.IGNORECASE)

    # Cartesian nonsingular parabola for e === 1 (no polar 1-Math.cos(th) singularity)
    assert "var yu=-2.6+5.2*i/120,dy=yu*70,yv=fy-dy,xv=fx-p/2+(dy*dy)/(2*p)" in html_doc
    assert "p/(1-Math.cos(th))" not in html_doc
    assert html_doc.count("Number.isFinite(") >= 3
    assert 'figcaption style="padding:0 2px"' in html_doc

    # Verify parametric parabola values at center (i=60) and symmetric branches (i=0, 120)
    fx, fy, p = 286.0, 200.0, 98.0
    pts: list[tuple[float, float]] = []
    for i in range(121):
        yu = -2.6 + 5.2 * i / 120.0
        dy = yu * 70.0
        yv = fy - dy
        xv = fx - p / 2.0 + (dy * dy) / (2.0 * p)
        pts.append((xv, yv))
    assert pts[60] == (237.0, 200.0)
    assert pts[0][0] == pts[120][0] == 406.0
    assert pts[0][1] == 382.0 and pts[120][1] == 18.0


def test_t3_mathml_typeset_pure_stdlib_ast_and_loc_cap() -> None:
    src = _MATHML_PATH.read_text(encoding="utf-8")
    lines = src.splitlines()
    assert len(lines) <= 350, f"mathml_typeset.py has {len(lines)} lines (> 350)"

    tree = ast.parse(src, filename=str(_MATHML_PATH))
    stdlib = set(sys.stdlib_module_names) | {"__future__"}
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            assert not node.level, "Relative imports forbidden in mathml_typeset.py"
            if node.module:
                imported.add(node.module.split(".")[0])
    disallowed = imported - stdlib
    assert not disallowed, f"Non-stdlib imports in mathml_typeset.py: {sorted(disallowed)}"


def test_t3_mathml_coverage_and_prose_slash_preservation() -> None:
    formula_cases: list[tuple[str, tuple[str, ...]]] = [
        ("裂项相消直观：∑ 1/[k(k+1)] = 1 − 1/(n+1) < 1", ("<math>", "<mo>∑</mo>", "<mfrac>", "&lt;")),
        ("基本不等式半圆几何证明：(a+b)/2 ≥ √(ab)", ("<math>", "<mfrac>", "<msqrt>")),
        ("“1 的代换”与添项配凑最值 y = x + a/(x−k)", ("<math>", "<mfrac>")),
        ("对勾函数 f(x) = ax + b/x 极值拐点 ±√(b/a)", ("<math>", "<mfrac>", "<msqrt>")),
        ("具体函数定义域约束：√(4−x²) 截断在 [−2, 2]", ("<math>", "<msqrt>", "<msup>")),
        ("辅助角公式 a sin x + b cos x = √(a²+b²) sin(x+φ)", ("<math>", "<msqrt>", "<msup>")),
        ("点到直线距离 d = |Ax₀+By₀+C|/√(A²+B²)", ("<math>", "<mfrac>", "<msqrt>", "<msub>", "<msup>")),
        ("双曲线渐近线 y = ±(b/a)x 与焦点到渐近线距恒为 b", ("<math>", "<mfrac>")),
        ("极点极线与切点弦：x₀x/a² + y₀y/b² = 1", ("<math>", "<mfrac>", "<msub>", "<msup>")),
        ("余弦定理：c² = a² + b² − 2ab cos C", ("<math>", "<msup>")),
        ("1/|AF| + 1/|BF| = 2/p", ("<math>", "<mfrac>")),
        ("配合物 [Cu(NH3)4(H2O)2]^2+ 八面体配位几何", ("<math>", "<msup>")),
    ]
    for text, expected_tokens in formula_cases:
        out = format_math_ml(text)
        assert "$" not in out and "^" not in out
        assert "xmlns" not in out and "http" not in out.lower()
        for tok in expected_tokens:
            assert tok in out, f"Missing {tok!r} in MathML for {text!r}: {out}"
        for m in re.finditer(r"<math>.*?</math>", out):
            root = ET.fromstring(m.group(0))
            for el in root.iter():
                if el.tag in ("mfrac", "msup", "msub", "mroot"):
                    assert len(list(el)) == 2, f"Invalid {el.tag} arity in {m.group(0)}"

    # Prose slashes must NOT become <mfrac>
    for prose in (
        "解三角形 (a,b,A) 无解/一解/两解圆弧判据",
        "含参一元二次不等式分类讨论：a>0 / a<0 / a=0 退化",
        "拖动棱上动点 P, Q, R 或切换预设，观察 3/4/5/6 边形截面",
        "二次曲面形态过渡（马鞍面 / 抛物面）",
    ):
        out = format_math_ml(prose)
        assert "<mfrac>" not in out, f"Prose slash wrongly converted to mfrac: {out}"

    # Backward compatibility seam on _format_math_html
    assert _format_math_html("AA1") == "AA<sub>1</sub>"
    assert _format_math_html("H2O") == "H2O"
    assert "math{" in _HOST_CSS and "mfrac{padding:0 2px}" in _HOST_CSS


def test_t3_all_scenes_and_motherboards_mathml_and_byte_cap() -> None:
    scenes: list[dict] = []
    for shard in sorted(_SCENES_V1_DIR.glob("*.jsonl.gz")):
        for line in gzip.decompress(shard.read_bytes()).decode("utf-8").splitlines():
            if line.strip():
                scenes.append(json.loads(line))
    assert len(scenes) >= 311

    for sc in scenes:
        html_doc = render_geom_scene_html(sc, lang="zh")
        assert len(html_doc.encode("utf-8")) < 65_536, f"{sc['scene_id']} exceeds 65,536 B"
        assert "$" not in html_doc
        assert not re.search(r"https?://", _W3C_SVG_XMLNS_RE.sub("", html_doc), re.IGNORECASE)
        m_title = re.search(r"<title>(.*?)</title>", html_doc)
        assert m_title is not None and "<math>" not in m_title.group(1)

    for mb_id in LIST_MOTHERBOARD_IDS:
        for lang in ("zh", "en"):
            sc = instantiate_motherboard(mb_id, lang=lang)
            html_doc = render_geom_scene_html(sc, lang=lang)
            assert len(html_doc.encode("utf-8")) < 65_536, f"{mb_id}:{lang} exceeds 65,536 B"
            vis = _STYLE_RE.sub("", _SCRIPT_RE.sub("", html_doc))
            assert "^" not in vis, f"{mb_id}:{lang} bare '^' in visible HTML"
            if lang == "en":
                assert not _CJK_RE.search(vis), f"{mb_id}:en leaked CJK"
