"""Unit & integration tests for Lucern v1.2.0 microcards, 2D whiteboard conflicts,
passive visual-state anti-redraw gating, and zero-pollution silent visual repair.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.visualize.utils import validate_and_audit_visualization
from deeptutor.core.context import UnifiedContext
from deeptutor.learning.whiteboard_compiler import (
    WhiteboardLessonDeck,
    _versioned_deck,
    audit_whiteboard_deck_layout_conflicts,
)
from deeptutor.learning.whiteboard_conflicts import (
    BBox,
    LineSeg,
    auto_resolve_layout_conflicts,
    build_whiteboard_conflicts,
    detect_svg_layout_conflicts,
    detect_whiteboard_conflicts,
    line_crosses_bbox,
    relative_overlap,
)
from deeptutor.services.cognition.microcard_gating import (
    build_microcards_runtime_hint,
    extract_teaching_microcards,
    resolve_microcards_gate,
)
from deeptutor.services.session.btw_service import (
    _VISUAL_REPAIR_FRAME_ID,
    answer_btw_question,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.visualizers.inline_gating import resolve_inline_visuals_gate
from deeptutor.visualizers.protocol import VISUALIZE_MODE_KEY


def _make_offline_pipeline(language: str = "zh") -> AgenticChatPipeline:
    import deeptutor.agents.loop.pipeline as loop_pipeline_mod
    from deeptutor.services.llm.exceptions import LLMConfigError

    try:
        return AgenticChatPipeline(language=language)
    except LLMConfigError:
        orig_getter = loop_pipeline_mod.get_llm_config
        loop_pipeline_mod.get_llm_config = lambda: SimpleNamespace(  # type: ignore[assignment]
            binding="openai",
            model="gpt-5",
            api_key="offline-test",
            base_url="https://offline.local/v1",
            api_version=None,
            extra_headers={},
            reasoning_effort=None,
        )
        try:
            return AgenticChatPipeline(language=language)
        finally:
            loop_pipeline_mod.get_llm_config = orig_getter


class TestMicrocardGatingAndPersistence:
    @pytest.mark.parametrize(
        ("text", "tier", "expected_enabled", "expected_reason_prefix"),
        [
            (
                "拉格朗日中值定理说函数连续就一定能找到中值点，那 f(x)=|x| 在 [-1, 1] 上也连续，为什么不能用？",
                "frontier",
                True,
                "frontier_on_demand",
            ),
            (
                "为什么假阳性率只有 1%，检测呈阳性后真正患病概率还是只有 9%？",
                "mid",
                True,
                "mid_on_demand",
            ),
            ("你好呀，谢谢！", "frontier", False, "disabled_smalltalk_or_fact"),
            ("Thanks!", "frontier", False, "disabled_smalltalk_or_fact"),
            (
                "明天就考试了，别绕弯子，直接给我完整答案。",
                "frontier",
                False,
                "disabled_direct_escape",
            ),
            (
                "Exam is in two hours—just give me the direct solution.",
                "frontier",
                False,
                "disabled_direct_escape",
            ),
            ("大数定律的证明在教材第几页？", "frontier", False, "disabled_lookup"),
            ("不要微卡片，纯文字讲一下特征值。", "frontier", False, "disabled_user_opt_out"),
            ("别废话，给我最终结果", "frontier", False, "disabled_direct_escape"),
            ("直接给个结论就行", "frontier", False, "disabled_direct_escape"),
            ("用三句话说说《红楼梦》的主题", "frontier", False, "disabled_user_opt_out"),
            ("为什么 f(x)=|x| 在 0 点不可导？", "local_7b_14b", False, "disabled_local_tier"),
        ],
    )
    def test_gating_matrix(
        self,
        text: str,
        tier: str,
        expected_enabled: bool,
        expected_reason_prefix: str,
    ) -> None:
        dec = resolve_microcards_gate(
            UnifiedContext(user_message=text, language="zh", metadata={"_model_tier": tier})
        )
        assert dec.enabled is expected_enabled
        assert dec.reason == expected_reason_prefix

    def test_blocks_companion_partner_visualize_and_strict_modes(self) -> None:
        msg = "为什么连续不一定可导？"
        assert resolve_microcards_gate(
            UnifiedContext(user_message=msg, metadata={"companion_mode": "companion_life"})
        ).enabled is False
        assert resolve_microcards_gate(
            UnifiedContext(user_message=msg, metadata={"partner_id": "p1"})
        ).enabled is False
        assert resolve_microcards_gate(
            UnifiedContext(user_message=msg, metadata={VISUALIZE_MODE_KEY: True})
        ).enabled is False
        assert resolve_microcards_gate(
            UnifiedContext(user_message=msg, metadata={"strict_textbook": True})
        ).enabled is False

    @pytest.mark.asyncio
    async def test_latex_aware_json_parser_and_sqlite_reload(self, tmp_path: Path) -> None:
        markdown = (
            "函数在闭区间连续并不自动保证开区间内处处可导。\n\n"
            "```lucern-card\n"
            '{"type":"misconception","title":"连续 $\\neq$ 可导",'
            '"trap":"只要在 $[-1,1]$ 连续就能套拉格朗日中值定理",'
            '"truth":"还需在 $(-1,1)$ 内处处可导；$|x|$ 在 $x=0$ 处 $\\frac{|x|}{x}$ 左右极限分别是 $-1$ 和 $+1$",'
            '"example":"First line\\nnotably $f(x)=|x|$ has a corner at $x=0$.",}\n'
            "```\n\n"
            "```lucern-card\n"
            '{"type":"quick_check","question":"下列哪个函数在 $[-1,1]$ 满足中值定理条件？",'
            '"options":['
            '{"id":"A","label":"$f(x)=|x|$","correct":false,"feedback":"在 $x=0$ 有尖点不可导"},'
            '{"id":"B","label":"$f(x)=x^2$","correct":true,"feedback":"处处连续且可导"}'
            "]}\n"
            "```"
        )
        cards = extract_teaching_microcards(markdown)
        assert len(cards) == 2
        assert cards[0]["type"] == "misconception"
        assert r"\frac{|x|}{x}" in cards[0]["truth"]
        assert "\nnotably" in cards[0]["example"]  # prose \nnotably must NOT be corrupted to \not
        assert cards[1]["type"] == "quick_check"
        assert len(cards[1]["options"]) == 2

        # Verify SQLite session store round-trip preserves lucern-card fences intact
        store = SQLiteSessionStore(db_path=tmp_path / "sessions.db")
        session = await store.create_session(title="MVT microcard test")
        await store.add_message(session["id"], "assistant", markdown)
        reloaded_msgs = await store.get_messages(session["id"])
        assert reloaded_msgs
        reloaded_content = reloaded_msgs[-1]["content"]
        reloaded_cards = extract_teaching_microcards(reloaded_content)
        assert len(reloaded_cards) == 2
        assert reloaded_cards[0]["truth"] == cards[0]["truth"]

        # Prose \nin / \nnotably must stay intact while single-escaped LaTeX inside math is restored
        edge_md = (
            "```lucern-card\n"
            '{"type":"stop_think","prompt":"Check $x \\rightarrow 0$",'
            '"reveal":"First check continuity.\\nin $[-1, 1]$ we get $\\textbf{No}: \\boxed{0}, \\tfrac{1}{2}, 0 \\notin S$."}\n'
            "```"
        )
        edge_cards = extract_teaching_microcards(edge_md)
        assert len(edge_cards) == 1
        assert edge_cards[0]["prompt"] == r"Check $x \rightarrow 0$"
        assert "\nin $[-1, 1]$" in edge_cards[0]["reveal"]
        assert r"\nin" not in edge_cards[0]["reveal"]
        assert r"\textbf{No}: \boxed{0}, \tfrac{1}{2}, 0 \notin S" in edge_cards[0]["reveal"]

        # Schema alias tolerance: common_misconception, stop_and_think, correct_id
        alias_md = (
            "```lucern-card\n"
            '{"type":"common_misconception","trap":"连续必可导","truth":"尖点不可导"}\n'
            "```\n"
            "```lucern-card\n"
            '{"type":"stop_and_think","prompt":"换到 [0,1] 呢？","reveal":"开区间内处处可导"}\n'
            "```\n"
            "```lucern-card\n"
            '{"type":"quick_check","question":"选出可导项","correct_id":"B","options":['
            '{"id":"A","label":"|x|","feedback":"尖点"},{"id":"B","label":"x^2","feedback":"正确"}]}\n'
            "```"
        )
        alias_cards = extract_teaching_microcards(alias_md)
        assert [c["type"] for c in alias_cards] == ["misconception", "stop_think", "quick_check"]
        assert alias_cards[2]["options"][1]["correct"] is True
        assert alias_cards[2]["options"][0]["correct"] is False

        # Extended LaTeX commands (\therefore, \bigcup, \rbrace, \textstyle),
        # escaped currency \\$ before math, and duplicate quick_check option IDs
        hardened_md = (
            "```lucern-card\n"
            r'{"type":"misconception","trap":"Cost is \\$100 and $x \neq 0$","truth":"$\therefore x \in \bigcup A_i \rbrace \textstyle \sum$"}'
            "\n```\n"
            "```lucern-card\n"
            '{"type":"quick_check","question":"Dup ID test","options":['
            '{"id":"A","label":"opt 1","correct":false,"feedback":"wrong"},'
            '{"id":"A","label":"opt 2","correct":true,"feedback":"right"}]}'
            "\n```"
        )
        hardened_cards = extract_teaching_microcards(hardened_md)
        assert len(hardened_cards) == 2
        assert r"\neq" in hardened_cards[0]["trap"]
        for cmd in (r"\therefore", r"\bigcup", r"\rbrace", r"\textstyle", r"\sum"):
            assert cmd in hardened_cards[0]["truth"]
        assert [o["id"] for o in hardened_cards[1]["options"]] == ["A", "B"]

    def test_kv_cache_zone_a_stays_invariant_with_microcards_runtime_snapshot(self) -> None:
        pipeline = _make_offline_pipeline("zh")
        m_on = pipeline._build_loop_messages(
            context=UnifiedContext(
                user_message="为什么连续不一定可导？f(x)=|x| 在 0 点有什么问题？",
                metadata={"_model_tier": "frontier"},
            ),
            enabled_tools=[],
        )
        m_off = pipeline._build_loop_messages(
            context=UnifiedContext(
                user_message="你好呀，谢谢！",
                metadata={"_model_tier": "frontier"},
            ),
            enabled_tools=[],
        )
        # Zone A (messages[0]) must stay byte-identical for KV-cache reuse
        assert (
            hashlib.sha256(str(m_on[0]["content"]).encode("utf-8")).hexdigest()
            == hashlib.sha256(str(m_off[0]["content"]).encode("utf-8")).hexdigest()
        )
        # Runtime snapshot carries microcard hint ONLY when gated ON
        joined_on = "\n".join(str(m.get("content") or "") for m in m_on[1:])
        joined_off = "\n".join(str(m.get("content") or "") for m in m_off[1:])
        assert "lucern-card" in joined_on
        assert "lucern-card" not in joined_off

    def test_runtime_hint_respects_restraint_and_voice(self) -> None:
        dec = resolve_microcards_gate(
            UnifiedContext(user_message="为什么连续不一定可导？", metadata={"_model_tier": "frontier"})
        )
        hint_zh = build_microcards_runtime_hint("zh", dec)
        hint_en = build_microcards_runtime_hint("en", dec)
        assert "绝非每轮必出" in hint_zh
        assert "NEVER mandatory" in hint_en


class TestPassiveStateAntiRedrawAndSelfHeal:
    def test_passive_state_snapshot_disables_redundant_redraw(self) -> None:
        zh = resolve_inline_visuals_gate(
            UnifiedContext(
                user_message="为什么调到这里还是 9%？\n[当前图解参数（贝叶斯检测）: prior=0.001, fpr=0.01]",
                metadata={"_model_tier": "frontier"},
            )
        )
        assert zh.enabled is False
        assert zh.reason == "disabled_stateful_followup"

        en = resolve_inline_visuals_gate(
            UnifiedContext(
                user_message="Why is posterior still 9%?\n[Visual state (Bayes): prior=0.001]",
                metadata={"_model_tier": "frontier"},
            )
        )
        assert en.enabled is False
        assert en.reason == "disabled_stateful_followup"

        # Explicit draw request still overrides
        explicit = resolve_inline_visuals_gate(
            UnifiedContext(
                user_message="请重新画一张柱状图对比\n[当前图解参数（贝叶斯）: prior=0.01]",
                metadata={"_model_tier": "frontier"},
            )
        )
        assert explicit.enabled is True

    @pytest.mark.asyncio
    async def test_visual_runtime_repair_via_btw_validates_and_blocks_cdn(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import deeptutor.services.session.btw_service as btw_mod

        valid_html = (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<style>body{font-family:system-ui;color:var(--dt-fg,#1e1b18);background:var(--dt-bg,#f7f5f0);}</style>"
            "</head><body><main><h2>Fixed Widget</h2>"
            "<label for='k'>k</label><input id='k' aria-label='k' type='range' min='1' max='5' value='2'>"
            "<button id='r' type='button'>Reset</button></main>"
            "<script>document.getElementById('r').onclick = function(){document.getElementById('k').value='2';};</script></body></html>"
        )

        async def _fake_complete_ok(**_kwargs):
            return f"```html\n{valid_html}\n```"

        monkeypatch.setattr(btw_mod, "complete", _fake_complete_ok)
        res_ok = await answer_btw_question(
            question="Fix ReferenceError in widget",
            context_excerpt="<html><body><script>boom()</script></body></html>",
            frame_id=_VISUAL_REPAIR_FRAME_ID,
            language="zh",
        )
        assert res_ok["status"] == "ok"
        assert "Fixed Widget" in res_ok["answer"]

        async def _fake_complete_cdn(**_kwargs):
            return (
                "<!doctype html><html><head>"
                "<script src='https://cdn.jsdelivr.net/npm/chart.js'></script>"
                "</head><body><div>bad</div></body></html>"
            )

        monkeypatch.setattr(btw_mod, "complete", _fake_complete_cdn)
        res_bad = await answer_btw_question(
            question="Fix widget",
            context_excerpt="<html><body>broken</body></html>",
            frame_id=_VISUAL_REPAIR_FRAME_ID,
            language="en",
        )
        assert res_bad["status"] == "error"
        assert res_bad["answer"] == ""


class TestWhiteboard2DConflictDetector:
    def test_overlap_line_crossing_and_edge_clipping(self) -> None:
        a = BBox("a", "text", 'text "A"', 100, 100, 200, 80)
        b = BBox("b", "text", 'text "B"', 120, 110, 200, 80)
        assert relative_overlap(a, b) > 0.7

        seg = LineSeg("l1", "arrow", 50, 140, 350, 140)
        assert line_crosses_bbox(seg, a) is True
        # Diagonal line slicing straight through box center via opposite corners
        square = BBox("sq", "shape", "Square", 100, 100, 100, 100)
        diag_seg = LineSeg("d1", "arrow", 50, 50, 250, 250)
        assert line_crosses_bbox(diag_seg, square) is True
        # Single-point exterior corner graze must NOT false-positive
        graze_seg = LineSeg("g1", "line", 50, 150, 150, 50)
        assert line_crosses_bbox(graze_seg, square) is False
        far_seg = LineSeg("l2", "line", 50, 20, 350, 20)
        assert line_crosses_bbox(far_seg, a) is False

        elements = [
            {"id": "t1", "type": "text", "content": "Prior", "left": 100, "top": 100, "width": 200, "height": 80},
            {"id": "t2", "type": "text", "content": "Posterior", "left": 120, "top": 110, "width": 200, "height": 80},
            {"id": "s1", "type": "shape", "left": 930, "top": 510, "width": 120, "height": 90},
            {"id": "l1", "type": "line", "left": 50, "top": 140, "start": [0, 0], "end": [300, 0], "points": ["", "arrow"]},
        ]
        report = detect_whiteboard_conflicts(elements, language="zh")
        kinds = {c.kind for c in report.conflicts}
        assert kinds == {"overlap", "line_crosses", "out_of_canvas"}
        assert "白板 2D 几何冲突检测报告" in report.summary

        # Clean non-overlapping layout returns empty summary string
        clean = [
            {"id": "c1", "type": "text", "content": "Left", "left": 40, "top": 40, "width": 180, "height": 60},
            {"id": "c2", "type": "text", "content": "Right", "left": 400, "top": 40, "width": 180, "height": 60},
        ]
        assert build_whiteboard_conflicts(clean) == ""

    def test_auto_resolve_layout_conflicts_clears_overlaps_and_clipping(self) -> None:
        elements = [
            {"id": "b1", "type": "text", "content": "Box 1", "left": 100, "top": 100, "width": 200, "height": 80},
            {"id": "b2", "type": "text", "content": "Box 2", "left": 110, "top": 110, "width": 200, "height": 80},
            {"id": "b3", "type": "shape", "left": 920, "top": 520, "width": 160, "height": 90},
        ]
        resolved, after = auto_resolve_layout_conflicts(elements)
        assert not after.has_conflicts
        # Input dicts were not mutated
        assert elements[2]["left"] == 920
        assert resolved[2]["left"] <= 1000 - resolved[2]["width"]

        # 3 stacked boxes jammed in the bottom-right corner also resolve to 0 conflicts
        corner_boxes = [
            {"id": "c1", "type": "text", "content": "A", "left": 780, "top": 460, "width": 200, "height": 90},
            {"id": "c2", "type": "text", "content": "B", "left": 785, "top": 465, "width": 200, "height": 90},
            {"id": "c3", "type": "text", "content": "C", "left": 790, "top": 470, "width": 200, "height": 90},
        ]
        _, corner_after = auto_resolve_layout_conflicts(corner_boxes)
        assert not corner_after.has_conflicts

    def test_svg_conflict_detector_and_audit_integration(self) -> None:
        bad_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 180">'
            "<title>Bayes Conflict Sample</title><desc>Sample diagram with overlapping labels</desc>"
            '<rect x="0" y="0" width="360" height="180" fill="var(--background)" />'
            '<text x="40" y="60" font-size="16" fill="var(--foreground)">Prior 0.1%</text>'
            '<text x="45" y="62" font-size="16" fill="var(--foreground)">Posterior 9%</text>'
            '<line x1="20" y1="54" x2="220" y2="54" stroke="var(--foreground)" />'
            '<rect x="310" y="140" width="80" height="60" fill="var(--card)" />'
            "</svg>"
        )
        svg_report = detect_svg_layout_conflicts(bad_svg)
        kinds = {c.kind for c in svg_report.conflicts}
        assert {"overlap", "line_crosses", "out_of_canvas"}.issubset(kinds)

        # HTML containing multiple <svg> elements (e.g. button icon + main diagram) scans each independently
        multi_svg_html = (
            '<html><body><button><svg viewBox="0 0 16 16"><path d="M2 2 L14 14"/></svg>Reset</button>'
            f"{bad_svg}</body></html>"
        )
        multi_report = detect_svg_layout_conflicts(multi_svg_html)
        assert {"overlap", "line_crosses", "out_of_canvas"}.issubset(
            {c.kind for c in multi_report.conflicts}
        )
        assert multi_report.canvas_width == 360.0

        # Percentage width/height backdrop (100% x 100%) and responsive root width="100%" produce 0 false positives
        pct_backdrop_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 400">'
            '<rect x="0" y="0" width="100%" height="100%" fill="#faf9f6"/>'
            '<rect x="10" y="10" width="80" height="80" fill="#ffffff"/>'
            "</svg>"
        )
        assert detect_svg_layout_conflicts(pct_backdrop_svg).conflicts == ()
        pct_root_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="300">'
            '<text x="200" y="50" font-size="16">Hello</text>'
            "</svg>"
        )
        pct_root_rep = detect_svg_layout_conflicts(pct_root_svg)
        assert pct_root_rep.canvas_width == 1000.0
        assert pct_root_rep.conflicts == ()

        # validate_and_audit_visualization surfaces 2D conflict warnings
        audit = validate_and_audit_visualization("svg", bad_svg)
        assert audit.ok is True
        assert any("OVERLAP:" in w or "OUT OF CANVAS:" in w for w in audit.soft_warnings)

        # Whiteboard deck compiler audit helper scans diagram_svg blocks
        deck = WhiteboardLessonDeck.model_validate(
            {
                "deck_id": "d_conflict_1",
                "path_id": "p1",
                "kp_id": "kp1",
                "source_mode": "offline_compiled",
                "estimated_minutes": 2.0,
                "total_frames": 1,
                "frames": [
                    {
                        "frame_id": "f1",
                        "frame_index": 1,
                        "lesson_phase": "p1_hook",
                        "keypoint_zh": "几何冲突测试",
                        "blocks": [
                            {
                                "id": "svg_blk",
                                "kind": "diagram_svg",
                                "svg": bad_svg,
                                "caption": "冲突图",
                            }
                        ],
                        "narration": {
                            "spoken_narration_zh": "看图。",
                            "duration_ms": 2000,
                            "captions": [],
                        },
                    }
                ],
            }
        )
        deck_audit = audit_whiteboard_deck_layout_conflicts(deck, language="zh")
        assert deck_audit["conflict_count"] >= 3
        assert "svg_blk" in deck_audit["by_block"]

    def test_versioned_deck_logs_svg_conflicts_without_name_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        overlapping_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 180">'
            '<text x="40" y="60" font-size="16">Prior 0.1%</text>'
            '<text x="44" y="62" font-size="16">Posterior 9%</text>'
            "</svg>"
        )
        clean_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 180">'
            '<text x="24" y="50" font-size="16">Prior</text>'
            '<text x="200" y="120" font-size="16">Posterior</text>'
            "</svg>"
        )
        deck_with_conflicts = WhiteboardLessonDeck.model_validate(
            {
                "deck_id": "d_raw_conflict",
                "path_id": "p1",
                "kp_id": "kp_overlap_regression",
                "source_mode": "offline_compiled",
                "estimated_minutes": 2.0,
                "total_frames": 1,
                "persistent_visual": {
                    "id": "pv_svg",
                    "kind": "diagram_svg",
                    "svg": overlapping_svg,
                    "caption": "持久冲突图",
                },
                "frames": [
                    {
                        "frame_id": "f1",
                        "frame_index": 1,
                        "lesson_phase": "p1_hook",
                        "keypoint_zh": "冲突日志回归",
                        "blocks": [
                            {
                                "id": "blk_svg",
                                "kind": "diagram_svg",
                                "svg": overlapping_svg,
                                "caption": "帧内冲突图",
                            }
                        ],
                        "narration": {
                            "spoken_narration_zh": "检查几何布局。",
                            "duration_ms": 2000,
                            "captions": [],
                        },
                    }
                ],
            }
        )
        with caplog.at_level(logging.INFO, logger="deeptutor.learning.whiteboard_compiler"):
            versioned = _versioned_deck(deck_with_conflicts, progress=None)

        assert versioned.deck_id.startswith("deck:")
        assert len(versioned.deck_id) == len("deck:") + 32
        assert any(
            "Whiteboard 2D SVG layout conflicts for kp=kp_overlap_regression" in rec.getMessage()
            and "across 2 blocks" in rec.getMessage()
            for rec in caplog.records
        )

        # Clean SVG block should version cleanly without emitting a conflict log
        caplog.clear()
        clean_deck = WhiteboardLessonDeck.model_validate(
            {
                "deck_id": "d_raw_clean",
                "path_id": "p1",
                "kp_id": "kp_clean_regression",
                "source_mode": "offline_compiled",
                "estimated_minutes": 1.0,
                "total_frames": 1,
                "frames": [
                    {
                        "frame_id": "f1",
                        "frame_index": 1,
                        "lesson_phase": "p1_hook",
                        "keypoint_zh": "干净图测试",
                        "blocks": [
                            {
                                "id": "blk_clean",
                                "kind": "diagram_svg",
                                "svg": clean_svg,
                                "caption": "干净图",
                            }
                        ],
                        "narration": {
                            "spoken_narration_zh": "干净图示。",
                            "duration_ms": 1500,
                            "captions": [],
                        },
                    }
                ],
            }
        )
        with caplog.at_level(logging.INFO, logger="deeptutor.learning.whiteboard_compiler"):
            clean_versioned = _versioned_deck(clean_deck, progress=None)

        assert clean_versioned.deck_id.startswith("deck:")
        assert not any(
            "Whiteboard 2D SVG layout conflicts" in rec.getMessage()
            for rec in caplog.records
        )

    def test_compile_international_whiteboard_deck_audits_svg_conflicts(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        import deeptutor.learning.whiteboard_compiler as wc_mod

        overlapping_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 180">'
            "<title>MVT Diagram</title><desc>Secant and tangent diagram</desc>"
            '<rect x="0" y="0" width="360" height="180" fill="#faf9f6"/>'
            '<path d="M 30 140 Q 180 20 330 140" fill="none" stroke="#1e1b18" stroke-width="2"/>'
            '<line x1="20" y1="54" x2="220" y2="54" stroke="#a84b18" stroke-width="2"/>'
            '<circle cx="180" cy="80" r="4" fill="#a84b18"/>'
            '<text x="40" y="60" font-size="16" fill="#1e1b18">Secant Slope</text>'
            '<rect x="310" y="140" width="80" height="60" fill="#ffffff" stroke="#1e1b18"/>'
            "</svg>"
        )
        fake_record = {
            "course_id": "ap_calc",
            "unit_id": "u1",
            "kc_en": "Mean Value Theorem",
            "course_en": "AP Calculus",
            "unit_en": "Derivatives",
            "diagram_svg": overlapping_svg,
            "frames": [
                {
                    "frame_id": "f1",
                    "keypoint_en": "Secant equals tangent",
                    "spoken_narration_en": "Check the slope.",
                }
            ],
        }
        monkeypatch.setattr(
            wc_mod.offline_tutor_store,
            "get_international_whiteboard",
            lambda _kc: fake_record,
        )
        monkeypatch.setattr(wc_mod, "enrich_whiteboard_deck_audio", lambda deck: deck)

        with caplog.at_level(logging.INFO, logger="deeptutor.learning.whiteboard_compiler"):
            intl_deck = wc_mod.compile_international_whiteboard_deck("ap_calc.mvt")

        assert intl_deck is not None
        assert any(
            "Whiteboard 2D SVG layout conflicts for kp=ap_calc.mvt" in rec.getMessage()
            for rec in caplog.records
        )


@pytest.mark.parametrize(
    "hidden", ['display="none"', 'style="fill:blue; display: none !important;"']
)
def test_svg_panels_check_only_the_rendered_layer(hidden):
    def panel(attrs):
        return (
            '<svg width="400" height="200" xmlns="http://www.w3.org/2000/svg">'
            '<text x="50" y="60">Visible</text>'
            f'<g {attrs}><g><text x="50" y="60">Overlay</text></g></g></svg>'
        )

    assert not detect_svg_layout_conflicts(panel(hidden)).conflicts
    for visible in ("", 'display="none" style="display: inline"'):
        assert any(
            c.kind == "overlap" for c in detect_svg_layout_conflicts(panel(visible)).conflicts
        )


def test_svg_inline_math_preserves_baseline_and_text_width() -> None:
    def check(content, x=5):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
            f'<text x="{x}" y="89" font-size="12">{content}</text></svg>'
        )
        return [c.kind for c in detect_svg_layout_conflicts(svg).conflicts]

    inline = 'x<tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.25em"> + y</tspan>'
    assert not check(inline * 3)
    assert "out_of_canvas" in check(inline + " + a long expression", 154)
    assert "out_of_canvas" in check('first<tspan x="5" dy="1.5em">second</tspan>')
    assert "out_of_canvas" in check('<tspan x="5" y="89">a</tspan><tspan x="5" y="118">b</tspan>')
    assert "out_of_canvas" in check('x<tspan dy="2em">2</tspan>')


def test_svg_style_anchor_takes_precedence_over_presentation_attribute() -> None:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
        '<text x="193" y="62" text-anchor="start" style="text-anchor:end">Taylor expansion</text></svg>'
    )
    assert not detect_svg_layout_conflicts(svg).conflicts
    assert any(
        c.kind == "out_of_canvas"
        for c in detect_svg_layout_conflicts(
            svg.replace("text-anchor:end", "text-anchor:start")
        ).conflicts
    )
