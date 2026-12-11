"""Tests for Lucern v1.1 G7 Track T1:
- 35 pure-stdlib parametric motherboards (schema, invariants < 1e-9, SVG, HTML < 64 KiB, 9 red lines, hide_unknowns, zh/en)
- /chat visualizer="html" geom_interceptor (trigger guard, thinking/fence/alias/trailing-comma, <= 2 repair rounds, >= 3 honest degradation)
- geogebra deprioritization (priority=90) and LUCERN_OFFLINE_MODE prompt_catalog filtering while preserving public_catalog (10 items)
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import time
from typing import Any

import pytest

from deeptutor.agents.visualize.utils import validate_and_audit_visualization
from deeptutor.core.context import UnifiedContext
from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
from deeptutor.learning.atlas.kit_v2.geom_motherboards import (
    LIST_MOTHERBOARD_IDS,
    get_motherboard_spec,
    instantiate_motherboard,
)
from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
from deeptutor.learning.atlas.kit_v2.geom_solver import solve_scene, verify_scene_invariants
from deeptutor.learning.atlas.kit_v2.svg_compiler import compile_scene_to_svg
from deeptutor.visualizers.geom_interceptor import (
    _check_red_lines_html,
    intercept_geom_v1_payload,
    is_geom_v1_json_candidate,
)
from deeptutor.visualizers.protocol import VISUALIZATION_RESULT_KEY
from deeptutor.visualizers.registry import VisualizerRegistry
from deeptutor.visualizers.store import VisualizerStore
from deeptutor.visualizers.tool import SubmitVisualizationTool

_REPO_ROOT = Path(__file__).resolve().parents[3]
_KIT_V2_DIR = _REPO_ROOT / "dt-src" / "deeptutor" / "learning" / "atlas" / "kit_v2"
_VIS_DIR = _REPO_ROOT / "dt-src" / "deeptutor" / "visualizers"

_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)
_FORBIDDEN_RE = re.compile(
    r"\$|\beval\s*\(|\bnew\s+Function\b|feturbulence|<select\b|#FFDD00|https?://"
    r"|violet|indigo|purple|fuchsia|#a855f7|#8b5cf6|#7c3aed|#9333ea",
    re.IGNORECASE,
)
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_RAW_BLOCKS_RE = re.compile(r"<(script|style)\b[^>]*>[\s\S]*?</\1>", re.IGNORECASE)


def _assert_red_lines_clean(html_doc: str, label: str) -> None:
    utf8_bytes = len(html_doc.encode("utf-8"))
    assert utf8_bytes < 65_536, f"{label}: size {utf8_bytes} >= 65,536 B"
    cleaned = _W3C_SVG_XMLNS_RE.sub("", html_doc)
    m = _FORBIDDEN_RE.search(cleaned)
    assert m is None, f"{label}: forbidden token {m.group(0)!r} found"
    em = _EMOJI_RE.search(cleaned)
    assert em is None, f"{label}: emoji {em.group(0)!r} found"
    visible_html = _RAW_BLOCKS_RE.sub("", cleaned)
    assert "^" not in visible_html, f"{label}: bare '^' found in visible HTML"


def _registry(tmp_path: Path) -> VisualizerRegistry:
    return VisualizerRegistry(
        store=VisualizerStore(
            root=tmp_path / "visualizers",
            state_file=tmp_path / "settings" / "visualizers.json",
        )
    )


def test_motherboards_line_limits_and_pure_stdlib_ast() -> None:
    mb_file = _KIT_V2_DIR / "geom_motherboards.py"
    mb_extra = _KIT_V2_DIR / "geom_motherboards_extra.py"
    inter_file = _VIS_DIR / "geom_interceptor.py"

    for path in (mb_file, mb_extra, inter_file):
        assert path.is_file(), f"Missing {path}"
        lines = path.read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 950, f"{path.name} has {len(lines)} lines (> 950)"

    forbidden_tops = {
        "fastapi",
        "starlette",
        "electron",
        "jsonschema",
        "sympy",
        "numpy",
        "torch",
        "three",
    }
    forbidden_prefixes = ("deeptutor.api", "deeptutor.agents", "deeptutor.config")
    for path in (mb_file, mb_extra):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module]
            for mod in mods:
                top = mod.split(".", 1)[0]
                assert top not in forbidden_tops, f"{path.name} imports forbidden {mod!r}"
                assert not any(
                    mod == p or mod.startswith(p + ".") for p in forbidden_prefixes
                ), f"{path.name} imports forbidden {mod!r}"


def test_all_35_motherboards_compile_verify_and_mask_unknowns() -> None:
    assert len(LIST_MOTHERBOARD_IDS) == 35
    assert len(set(LIST_MOTHERBOARD_IDS)) == 35

    with pytest.raises(KeyError):
        get_motherboard_spec("mb_nonexistent_id")

    for mb_id in LIST_MOTHERBOARD_IDS:
        spec = get_motherboard_spec(mb_id)
        assert spec["id"] == mb_id
        assert spec["engine"] in ("euclid2d", "analytic2d", "spatial3d")
        assert isinstance(spec["param_defaults"], dict)

        for lang in ("zh", "en"):
            for hu in (False, True):
                t0 = time.perf_counter()
                scene = instantiate_motherboard(mb_id, lang=lang, hide_unknowns=hu)
                dt_ms = (time.perf_counter() - t0) * 1000.0
                assert dt_ms < 50.0, f"{mb_id} instantiate took {dt_ms:.1f} ms"

                errs = validate_geom_scene(scene)
                assert errs == [], f"{mb_id} ({lang}, hu={hu}) schema errors: {errs}"

                sol = solve_scene(scene)
                bad_nodes = [nid for nid, sn in sol.nodes.items() if sn.state != "ok"]
                assert bad_nodes == [], f"{mb_id} ({lang}, hu={hu}) unsolved nodes: {bad_nodes}"

                rep = verify_scene_invariants(scene)
                assert rep.ok, f"{mb_id} ({lang}, hu={hu}) invariants failed: {rep.errors}"
                assert rep.max_residual < 1e-9, f"{mb_id} max_residual={rep.max_residual}"
                assert rep.nan_count == 0
                assert rep.out_of_bounds == 0

                svg = compile_scene_to_svg(scene, theme="light")
                assert svg.startswith("<svg") and "NaN" not in svg and "var(--" not in svg

                html_doc = render_geom_scene_html(scene, lang=lang)
                _assert_red_lines_clean(html_doc, f"{mb_id}:{lang}:hu={hu}")

                if lang == "en":
                    visible_html = re.sub(r"<script[^>]*>.*?</script>", "", html_doc, flags=re.DOTALL)
                    assert not _CJK_RE.search(visible_html), f"{mb_id} leaked CJK in lang='en'"

                if hu:
                    assert "?" in html_doc
                    expected_badge = "Intuition Diagram (Not a Proof)" if lang == "en" else "直觉图示（非证明）"
                    assert expected_badge in html_doc

    titled = instantiate_motherboard("mb_right_triangle_pythagoras", title="Custom $Title$ " + "x" * 130, lang="en")
    assert "$" not in titled["title_en"]
    assert len(titled["title_en"]) <= 120


def test_geom_interceptor_guards_aliases_and_trailing_comma_safety() -> None:
    normal_html = "<!doctype html><html lang='en'><body><div>Normal HTML</div></body></html>"
    assert is_geom_v1_json_candidate(normal_html) is False
    assert intercept_geom_v1_payload(normal_html).intercepted is False

    chart_json = json.dumps({"type": "bar", "data": {"labels": ["A"], "datasets": [{"data": [1]}]}})
    assert is_geom_v1_json_candidate(chart_json) is False
    assert intercept_geom_v1_payload(chart_json).intercepted is False

    # Valid JSON string literal containing ',}' and ',]' must NOT be corrupted
    valid_with_commas = json.dumps({
        "motherboard_id": "mb_triangle_sss_altitude",
        "params": {"a": 5, "b": 6, "c": 7},
        "title": "Literal ,} and ,] preserved",
        "lang": "en",
    })
    assert is_geom_v1_json_candidate(valid_with_commas) is True
    res = intercept_geom_v1_payload(valid_with_commas, attempt=1)
    assert res.intercepted is True
    assert res.motherboard_id == "mb_triangle_sss_altitude"
    assert res.honest_degradation is False
    assert res.report.ok is True
    assert "Literal ,} and ,] preserved" in res.report.data
    _assert_red_lines_clean(res.report.data, "valid_with_commas")

    # Orphan </think> + markdown fence + trailing comma fallback
    wrapped_trailing = (
        "</think>\n```json\n"
        '{"geom_template_id": "mb_parabola_focal_chord", "params": {"p": 1.4,}, "lang": "zh",}\n'
        "```"
    )
    res2 = intercept_geom_v1_payload(wrapped_trailing, attempt=1)
    assert res2.intercepted is True
    assert res2.report.ok is True
    assert res2.motherboard_id == "mb_parabola_focal_chord"
    _assert_red_lines_clean(res2.report.data, "wrapped_trailing")

    # _check_red_lines_html catches bare '^' in visible HTML while allowing it inside <script>
    assert _check_red_lines_html("<html><body><p>x^2</p></body></html>") is not None
    assert _check_red_lines_html("<html><body><script>var s='x^2';</script><p>x²</p></body></html>") is None


@pytest.mark.asyncio
async def test_submit_visualization_two_round_repair_and_honest_degradation(tmp_path: Path) -> None:
    reg = _registry(tmp_path)
    tool = SubmitVisualizationTool()

    # Tool definition stays 100% unchanged
    defn = tool.get_definition()
    assert defn.name == "submit_visualization"
    assert [p.name for p in defn.parameters] == ["visualizer", "payload", "title", "description", "alt_text"]

    # Conflicting triangle constraints: a=3, b=3, c=9.5 -> C (intersect_cc) undefined (d=9.50 > r1+r2=6.00)
    conflict_payload = json.dumps({
        "geom_template_id": "mb_triangle_sss_altitude",
        "params": {"a": 3.0, "b": 3.0, "c": 9.5},
        "lang": "en",
    })
    ctx = UnifiedContext(user_message="Draw impossible triangle 3-3-9.5")

    r1 = await tool.execute(
        _visualize_context=ctx,
        _visualizer_registry=reg,
        visualizer="html",
        payload=conflict_payload,
    )
    assert r1.success is False
    assert r1.metadata["geom_intercepted"] is True
    assert r1.metadata["motherboard_id"] == "mb_triangle_sss_altitude"
    assert r1.metadata["honest_degradation"] is False
    assert "NODE 'C' (intersect_cc)" in r1.content

    r2 = await tool.execute(
        _visualize_context=ctx,
        _visualizer_registry=reg,
        visualizer="html",
        payload=conflict_payload,
    )
    assert r2.success is False
    assert r2.metadata["attempt"] == 2
    assert r2.metadata["honest_degradation"] is False

    # Round 3 -> Honest Degradation warm-paper card with 0 <svg> tags
    r3 = await tool.execute(
        _visualize_context=ctx,
        _visualizer_registry=reg,
        visualizer="html",
        payload=conflict_payload,
    )
    assert r3.success is True
    assert r3.metadata["geom_intercepted"] is True
    assert r3.metadata["honest_degradation"] is True
    assert ctx.metadata["_visualizer_audit"]["honest_degradation"] is True

    envelope: dict[str, Any] = ctx.metadata[VISUALIZATION_RESULT_KEY]
    honest_html = str(envelope["payload"]["data"])
    assert 'data-honest-degradation="true"' in honest_html
    assert "<svg" not in honest_html.lower()
    assert "<li>1. " not in honest_html
    assert "NODE &#x27;C&#x27; (intersect_cc)" in honest_html or "intersect_cc" in honest_html
    _assert_red_lines_clean(honest_html, "honest_degradation_en")

    # Direct validate_and_audit_visualization compatibility (default lang="zh")
    rep_zh = validate_and_audit_visualization("html", conflict_payload, attempt=3)
    assert rep_zh.ok is True and rep_zh.honest_degradation is True
    assert "<li>1. " not in str(rep_zh.data)


def test_geogebra_deprioritization_and_offline_mode_registry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg = _registry(tmp_path)
    ggb = reg.get("geogebra")
    assert ggb is not None
    assert ggb.manifest.priority == 90

    # public_catalog ALWAYS preserves all 10 enabled items regardless of LUCERN_OFFLINE_MODE
    monkeypatch.setenv("LUCERN_OFFLINE_MODE", "1")
    pub = reg.public_catalog()
    assert len(pub) == 10 and all(item["enabled"] for item in pub)

    # prompt_catalog("auto") hides geogebra when LUCERN_OFFLINE_MODE is 1/true/yes
    for flag in ("1", "true", "yes"):
        monkeypatch.setenv("LUCERN_OFFLINE_MODE", flag)
        auto_prompt = reg.prompt_catalog("auto")
        assert "### geogebra —" not in auto_prompt
        assert "### html —" in auto_prompt
        assert "geom_template_id" in auto_prompt
        # Explicit request still resolves geogebra
        explicit_prompt = reg.prompt_catalog("geogebra")
        assert "### geogebra —" in explicit_prompt

    monkeypatch.setenv("LUCERN_OFFLINE_MODE", "0")
    assert "### geogebra —" in reg.prompt_catalog("auto")
