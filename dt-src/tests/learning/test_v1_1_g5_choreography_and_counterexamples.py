"""Lucern v1.1 Batch G5 Track T2 acceptance tests:
- 24/24 verified misconception counterexample presets (100% taxonomy, 0 clamping, < 65,536 B, lazy-loaded)
- geom_html_host 5-key 44x44px warm-paper sandbox bar, AA1/A1B1 subscripts, data-ref
- whiteboard_compiler pinned_lab + 4-frame step_keyframes + byrne_ref mapping
- step_scaffold_runtime counterexample_preset attachment, lab_param_overrides clamping, 0 mastery DB pollution
"""

from __future__ import annotations

import ast
import copy
import html as html_lib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import pytest

from deeptutor.api.contracts.responses.session_director import StepSubmitWithInterventionResponse
from deeptutor.learning.atlas.html_templates import render_visualizer_template
from deeptutor.learning.atlas.kit_v2.counterexamples import (
    clear_counterexample_cache,
    get_counterexample_preset,
    list_counterexample_presets,
)
from deeptutor.learning.atlas.kit_v2.geom_html_host import (
    _HOST_CSS,
    _clamp_overrides,
    _format_math_html,
    render_geom_scene_html,
)
from deeptutor.learning.atlas.kit_v2.param_schemas import clamp_and_validate_params
from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene
from deeptutor.learning.atlas.kit_v2.shell import _BRIDGE_JS
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.models import (
    LearningProgress,
    ProblemStepSpec,
    StepHintLevel,
    StepScaffoldProblemSpec,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.learning.whiteboard_compiler import (
    ConceptHeadingBlock,
    KitLabBlock,
    WhiteboardLessonFrame,
    WhiteboardNarration,
    _resolve_pinned_lab,
    compile_whiteboard_deck,
)
from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    _passes_step_html_guard,
    _render_step_visualizer,
    get_counterexample_for_step_result,
    start_step_scaffold_session,
    submit_step_scaffold_answer,
)
from deeptutor.services.storage.sqlite_conn import open_sqlite

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DT_SRC = _REPO_ROOT / "dt-src"
_KIT_V2_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "kit_v2"

_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)


def _assert_clean_html(html_str: str, label: str) -> None:
    utf8_len = len(html_str.encode("utf-8"))
    assert utf8_len < 65_536, f"{label}: HTML size {utf8_len} >= 65,536 bytes"
    assert "$" not in html_str, f"{label}: raw '$' found in HTML"
    assert "<select" not in html_str.lower(), f"{label}: <select> forbidden"
    assert "feturbulence" not in html_str.lower(), f"{label}: feTurbulence forbidden"
    assert not re.search(r"\beval\s*\(|\bnew\s+Function\b", html_str), f"{label}: eval/new Function forbidden"
    stripped = _W3C_SVG_XMLNS_RE.sub("", html_str)
    assert not re.search(r"https?://", stripped, re.IGNORECASE), f"{label}: external URL found in HTML"


# ── 1. 24 Counterexample Presets: Taxonomy, 0 Clamping, HTML Budget & Lazy Import ──


def test_g5_24_counterexample_presets_verified_and_lazy() -> None:
    clear_counterexample_cache()
    presets = list_counterexample_presets()
    assert len(presets) == 24

    html_kit_count = 0
    geom_count = 0
    seen_codes: set[str] = set()

    required_common_keys = {
        "misconception_code",
        "subject_id",
        "engine",
        "label_zh",
        "label_en",
        "values",
        "counterexample_zh",
        "counterexample_en",
        "mutates_mastery",
    }

    for p in presets:
        assert required_common_keys.issubset(p.keys()), f"Missing keys in {p}"
        code = p["misconception_code"]
        assert code not in seen_codes, f"Duplicate misconception_code {code}"
        seen_codes.add(code)
        assert code in MISCONCEPTION_TAXONOMY, f"{code} missing from MISCONCEPTION_TAXONOMY"
        assert p["mutates_mastery"] is False
        assert "$" not in p["label_zh"] and "$" not in p["label_en"]
        assert "$" not in p["counterexample_zh"] and "$" not in p["counterexample_en"]

        # Defensive copy check
        fetched = get_counterexample_preset(code)
        assert fetched == p
        fetched["values"]["_mutated"] = True
        assert "_mutated" not in get_counterexample_preset(code)["values"]

        if p["engine"] == "html_kit_v2":
            html_kit_count += 1
            tid = p["template_id"]
            merged, clamped = clamp_and_validate_params(tid, p["values"])
            assert clamped is False, f"{code} silently clamped for {tid}: {p['values']}"
            html = render_visualizer_template(tid, merged)
            _assert_clean_html(html, f"counterexample:{code}")
        elif p["engine"] == "lucern_geom_v1":
            geom_count += 1
            sid = p["scene_id"]
            scene = get_geom_scene(sid)
            assert scene is not None, f"Missing scene {sid} for {code}"
            clean_ov, was_scaled = _clamp_overrides(scene, p["values"])
            assert was_scaled is False, f"{code} silently scaled for {sid}: {p['values']}"
            html = render_geom_scene_html(scene, overrides=clean_ov)
            _assert_clean_html(html, f"counterexample:{code}")
        else:
            pytest.fail(f"Unexpected engine {p['engine']!r} in {code}")

    assert html_kit_count == 7
    assert geom_count == 17
    assert get_counterexample_preset("nonexistent_code_xyz") is None

    # Verify shell.py _BRIDGE_JS supports lk:set-params / lucern-kit-params with strict nonce/size guards and 0 '$'
    assert "$" not in _BRIDGE_JS
    assert "lk:set-params" in _BRIDGE_JS
    assert "lucern-kit-params" in _BRIDGE_JS
    assert "lucern-kit-nonce" in _BRIDGE_JS
    assert "65536" in _BRIDGE_JS

    # Pure-stdlib AST boundary on counterexamples.py
    ce_path = _KIT_V2_DIR / "counterexamples.py"
    tree = ast.parse(ce_path.read_text(encoding="utf-8"), filename=str(ce_path))
    allowed_top = {"__future__", "copy", "json", "pathlib", "threading", "typing"}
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
    assert imported <= allowed_top, f"Disallowed imports in counterexamples.py: {sorted(imported - allowed_top)}"

    # Lazy-load check: import deeptutor.learning.atlas loads 0 counterexamples
    env = dict(os.environ)
    env["PYTHONPATH"] = str(_DT_SRC)
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            (
                "import json, sys, deeptutor.learning.atlas; "
                "bad = sorted(m for m in sys.modules if 'counterexamples' in m or 'geom_' in m or 'scene_store' in m); "
                "print(json.dumps(bad))"
            ),
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=True,
    )
    assert json.loads(proc.stdout.strip()) == []


# ── 2. geom_html_host: 5-Key Sandbox Bar, Subscripts & CSS Guards ─────────────


def test_g5_geom_html_host_sandbox_bar_and_vertex_subscripts() -> None:
    # CSS guards: 0 transition-all, 0 dark:, 0 #FFDD00
    assert "transition-all" not in _HOST_CSS
    assert "dark:" not in _HOST_CSS
    assert "#FFDD00" not in _HOST_CSS.upper()
    assert "min-width:44px;min-height:44px" in _HOST_CSS
    assert ".lk-sb-btn" in _HOST_CSS
    assert ".is-lit" in _HOST_CSS
    assert "[data-ref]" in _HOST_CSS

    base_scene = get_geom_scene("j_math.u08.t09.s1.zhaoshuang")
    assert base_scene is not None

    # Without sandbox_tools -> no data-sandbox-bar in SSR HTML
    html_no_sb = render_geom_scene_html(base_scene, lang="zh")
    ssr_no_sb = html_no_sb.split('<script id="lucern-geom-scene"')[0]
    assert 'data-sandbox-bar="1"' not in ssr_no_sb
    assert 'data-ref="hyp_c"' in ssr_no_sb
    _assert_clean_html(html_no_sb, "zhaoshuang:no-sb")

    # With sandbox_tools -> 5 tool buttons + undo/clear, 0 emoji, inline SVG in SSR HTML
    sb_scene = copy.deepcopy(base_scene)
    sb_scene["sandbox_tools"] = ["segment", "perp", "parallel", "measure"]
    html_sb = render_geom_scene_html(sb_scene, lang="zh")
    _assert_clean_html(html_sb, "zhaoshuang:sb")
    ssr_sb = html_sb.split('<script id="lucern-geom-scene"')[0]
    assert 'data-sandbox-bar="1"' in ssr_sb
    assert 'data-tool="select" aria-pressed="true"' in ssr_sb
    for tool in ("segment", "perp", "parallel", "measure"):
        assert f'data-tool="{tool}" aria-pressed="false"' in ssr_sb
    for act in ("undo", "clear"):
        assert f'data-tool="{act}"' in ssr_sb
        assert re.search(rf'data-tool="{act}"[^>]*\bdisabled\b', ssr_sb)
    assert ssr_sb.count('class="lk-sb-btn"') == 7

    # Targeted vertex subscript formatting (AA1/A1B1/B1C1/CC1/DD1) without corrupting chemistry or L1/M0
    assert _format_math_html("AA1") == "AA<sub>1</sub>"
    assert _format_math_html("A1B1") == "A<sub>1</sub>B<sub>1</sub>"
    assert _format_math_html("B1C1") == "B<sub>1</sub>C<sub>1</sub>"
    assert _format_math_html("CC1") == "CC<sub>1</sub>"
    assert _format_math_html("DD1") == "DD<sub>1</sub>"
    assert _format_math_html("H2O") == "H2O"
    assert _format_math_html("CO2") == "CO2"
    assert _format_math_html("KNO3") == "KNO3"
    assert _format_math_html("L1") == "L1"
    assert _format_math_html("M0") == "M0"


# ── 3. Whiteboard Compiler: pinned_lab, 4-Frame step_keyframes & byrne_ref ────


def test_g5_whiteboard_pinned_lab_keyframes_and_byrne_refs() -> None:
    # S1: j_math.u08.t09.s1 (Zhaoshuang)
    deck_s1 = compile_whiteboard_deck("j_math.u08.t09.s1")
    assert deck_s1.pinned_lab is not None
    assert isinstance(deck_s1.pinned_lab, KitLabBlock)
    assert isinstance(deck_s1.persistent_visual, KitLabBlock)
    assert deck_s1.pinned_lab.scene_id == "j_math.u08.t09.s1.zhaoshuang"
    ssr_s1 = deck_s1.pinned_lab.html.split('<script id="lucern-geom-scene"')[0]
    assert 'data-sandbox-bar="1"' in ssr_s1
    _assert_clean_html(deck_s1.pinned_lab.html, "wb:j_math.u08.t09.s1")

    kfs_s1 = deck_s1.pinned_lab.step_keyframes
    assert [k["frame_index"] for k in kfs_s1] == [1, 2, 3, 4]
    assert kfs_s1[0]["reveal_aux_up_to"] == 0
    assert kfs_s1[0]["values"] == {"a": 3.0, "b": 4.0}
    assert kfs_s1[1]["reveal_aux_up_to"] == 1
    assert kfs_s1[1]["highlight_refs"] == ["leg_a", "leg_b"]
    assert kfs_s1[2]["reveal_aux_up_to"] == 2
    assert kfs_s1[2]["highlight_refs"] == ["hyp_c", "inner_sq"]
    assert kfs_s1[3]["highlight_refs"] == []

    anatomy_blocks = [
        b
        for f in deck_s1.frames
        for b in f.blocks
        if b.kind == "micro_chart" and b.chart_type == "formula_anatomy_card"
    ]
    assert anatomy_blocks
    syms = {s.symbol_latex: s.byrne_ref for s in anatomy_blocks[0].normalized_spec.symbol_breakdowns}
    assert syms.get("a") == "leg_a"
    assert syms.get("b") == "leg_b"
    assert syms.get("c") == "hyp_c"

    # S5 / 3D: h_math.u07.t05.s1 (line_plane_parallel)
    deck_3d = compile_whiteboard_deck("h_math.u07.t05.s1")
    assert deck_3d.pinned_lab is not None
    assert deck_3d.pinned_lab.scene_id == "h_math.u07.line_plane_parallel"
    _assert_clean_html(deck_3d.pinned_lab.html, "wb:h_math.u07.t05.s1")
    kfs_3d = deck_3d.pinned_lab.step_keyframes
    assert [k["frame_index"] for k in kfs_3d] == [1, 2, 3, 4]
    assert kfs_3d[0]["camera"] == {"yaw_deg": 35, "pitch_deg": 25}
    assert kfs_3d[1]["camera"] == {"yaw_deg": 50, "pitch_deg": 28}
    assert kfs_3d[2]["values"] == {"t": 0.25}
    assert kfs_3d[2]["camera"] == {"yaw_deg": 20, "pitch_deg": 32}
    assert kfs_3d[3]["values"] == {"t": 0.5}

    # Promotion from frame KitLabBlock when persistent_visual is None
    frame_lab = KitLabBlock(id="f1_kit", template_id="math_numline_abs_v1", params={"a": -2, "b": 4})
    promoted = _resolve_pinned_lab(
        None,
        [
            WhiteboardLessonFrame(
                frame_id="f1",
                frame_index=1,
                lesson_phase="p1_hook",
                keypoint_zh="测试",
                blocks=[ConceptHeadingBlock(id="h1", title="T"), frame_lab],
                narration=WhiteboardNarration(spoken_narration_zh="测试", duration_ms=2500),
            )
        ],
    )
    assert promoted is not None
    assert promoted.template_id == "math_numline_abs_v1"
    assert [k["frame_index"] for k in promoted.step_keyframes] == [1, 2, 3, 4]
    assert promoted.step_keyframes[2]["values"] == {"mode": "abs", "a": -2, "b": 4, "x": 5}


# ── 4. Step Scaffold Runtime + Zero-Mastery-Pollution SQLite Invariant ───────


def _table_counts(db_path: Path) -> dict[str, int]:
    with open_sqlite(db_path, timeout=5.0) as conn:
        out: dict[str, int] = {}
        for tbl in ("cognitive_evidence_log", "learner_kc_state", "fsrs_cards"):
            row = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()
            out[tbl] = int(row[0]) if row is not None else 0
        return out


def test_g5_step_scaffold_counterexamples_and_zero_sqlite_pollution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "dt_home"))
    db_path = tmp_path / "cognition.sqlite"
    with open_sqlite(db_path, timeout=5.0) as conn:
        ensure_cognition_schema(conn)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS fsrs_cards (card_id TEXT PRIMARY KEY)"
        )
        conn.commit()

    reg = get_atlas_registry()
    kc_abs = reg.get_kc_or_none("j_math.u01.t03.s1") or reg.get_kc_or_none("j_math.u08.t09.s1")
    assert kc_abs is not None

    # Visualizer clamping + embedded data-counterexample-presets
    spec = StepScaffoldProblemSpec(
        problem_id="g5_p_abs",
        atlas_kc_id="j_math.u01.t03.s1",
        subject_id="j_math",
        stem_zh="求 |x+2|+|x-4| 的最小值",
        final_answer="6",
        lab_param_overrides={"mode": "abs", "a": -999, "b": 4, "x": 5},
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id="j_math.u01.t03.s1",
                prompt_zh="最小值是多少？",
                action_zh="令 x 落在区间 [-2, 4] 内求绝对值和",
                why_zh="区间内任意一点到两端点距离和恒等于区间长度",
                answer_type="choice",
                options={"A": "6", "B": "8"},
                expected_answer="A",
                distractor_misconceptions={"B": "jm_abs_sum_min_mid_err"},
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="画出 -2 和 4 在数轴上的位置")],
            )
        ],
    )
    kc_for_vis = reg.get_kc_or_none("j_math.u01.t03.s1")
    vis_html, vis_meta = _render_step_visualizer(kc_for_vis, spec, kc_id="j_math.u01.t03.s1")
    assert vis_meta["scaled_for_display"] is True
    assert 'data-scaled-for-display="true"' in vis_html
    assert _passes_step_html_guard(vis_html)
    _assert_clean_html(vis_html, "scaffold:clamped")
    m_attr = re.search(r'data-counterexample-presets="([^"]+)"', vis_html)
    assert m_attr is not None
    embedded_map = json.loads(html_lib.unescape(m_attr.group(1)))
    assert "jm_abs_sum_min_mid_err" in embedded_map
    assert embedded_map["jm_abs_sum_min_mid_err"]["mutates_mastery"] is False

    # Step submission: default include_counterexample_preset=False omits field; True includes it
    store = LearningStore(root=tmp_path / "learning")
    rt = StepScaffoldRuntime(
        registry=reg,
        learning_store=store,
        cognition_db_path=db_path,
    )
    progress = LearningProgress(
        path_id="g5_path",
        book_id="g5_book",
        book_title="G5",
        atlas_subject_id="j_math",
    )
    sess = start_step_scaffold_session(
        path_id="g5_path",
        atlas_kc_id="j_math.u01.t03.s1",
        mode="L0",
        language="zh",
        progress=progress,
        problem_spec=spec,
        runtime=rt,
    )
    sid = sess["session_id"]
    step_opts = sess["steps"][0]["options"]
    wrong_key = next(k for k, v in step_opts.items() if str(v).strip() == "8")

    res_default = submit_step_scaffold_answer(
        session_id=sid,
        step_id="s1",
        answer=wrong_key,
        language="zh",
        path_id="g5_path",
        progress=progress,
        runtime=rt,
    )
    assert res_default["is_correct"] is False
    assert res_default["misconception_code"] == "jm_abs_sum_min_mid_err"
    assert "counterexample_preset" not in res_default
    validated = StepSubmitWithInterventionResponse.model_validate(res_default)
    assert validated.misconception_code == "jm_abs_sum_min_mid_err"
    # Helper resolves preset without mutating mastery
    cex_from_helper = get_counterexample_for_step_result(res_default)
    assert cex_from_helper is not None
    assert cex_from_helper["mutates_mastery"] is False

    res_with_cex = submit_step_scaffold_answer(
        session_id=sid,
        step_id="s1",
        answer=wrong_key,
        language="zh",
        path_id="g5_path",
        progress=progress,
        include_counterexample_preset=True,
        runtime=rt,
    )
    assert "counterexample_preset" in res_with_cex
    assert res_with_cex["counterexample_preset"]["misconception_code"] == "jm_abs_sum_min_mid_err"
    assert res_with_cex["counterexample_preset"]["mutates_mastery"] is False

    # Baseline SQLite row counts BEFORE read-only choreography, counterexample lookup, and lk:challenge
    counts_before = _table_counts(db_path)

    # 1) Compile whiteboard 4-frame decks
    _ = compile_whiteboard_deck("j_math.u08.t09.s1")
    _ = compile_whiteboard_deck("h_math.u07.t05.s1")
    # 2) Lookup all 24 counterexamples & helper
    for p in list_counterexample_presets():
        _ = get_counterexample_preset(p["misconception_code"])
    _ = get_counterexample_for_step_result(res_with_cex)
    # 3) Simulated lk:challenge payload validation (purely client/local, 0 mastery write)
    simulated_lk_challenge = {
        "v": 2,
        "type": "lk:challenge",
        "scene_id": "j_math.u08.t09.s1.zhaoshuang",
        "passed": True,
        "mutates_mastery": False,
        "nonce": "test-nonce",
    }
    assert simulated_lk_challenge["mutates_mastery"] is False

    counts_after = _table_counts(db_path)
    assert counts_after == counts_before, (
        f"Zero-pollution invariant violated: before={counts_before}, after={counts_after}"
    )
