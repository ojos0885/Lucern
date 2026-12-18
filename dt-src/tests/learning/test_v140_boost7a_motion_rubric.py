"""Unit & API tests for Lucern v1.4.0 Boost #7A:
- Motion Scene DSL v2 models & deterministic 2D-deconflicted compiler
- OpenMAIC 5-dimension whiteboard quality rubric evaluator (+ async VLM Critic hook)
- Standalone FastAPI router `/api/whiteboard/{motion-compile,rubric-score,export-offline-html}`
"""

from __future__ import annotations

import json
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from deeptutor.api.routers.whiteboard_motion import (
    build_offline_interactive_html,
    motion_router,
)
from deeptutor.api.routers.whiteboard_motion import (
    router as whiteboard_motion_router,
)
from deeptutor.learning.board_rubric_evaluator import (
    BoardRubricReport,
    VlmCriticAdjustment,
    evaluate_board_rubric,
    evaluate_board_rubric_async,
)
from deeptutor.learning.motion_scene_dsl import (
    CameraKeyframe,
    KitParamInterpolation,
    MotionSceneDeck,
    SvgStrokeReveal,
    WordTimingSpan,
    compile_motion_scene,
)
from deeptutor.learning.whiteboard_compiler import (
    BoardMarkdownBlock,
    ConceptHeadingBlock,
    DiagramSvgBlock,
    FormulaAnatomyCardSpec,
    FormulaAnatomySymbolItem,
    KitLabBlock,
    MicroChartBlock,
    NarrationCue,
    QuickCheckAnchorBlock,
    WhiteboardLessonDeck,
    WhiteboardLessonFrame,
    WhiteboardNarration,
    WhiteboardQuickCheckSpec,
)
from deeptutor.learning.whiteboard_conflicts import detect_whiteboard_conflicts


def _make_clean_three_frame_deck() -> WhiteboardLessonDeck:
    clean_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 220">'
        '<rect x="0" y="0" width="360" height="220" fill="#ffffff" />'
        '<circle id="arc_circle" cx="180" cy="110" r="64" fill="none" stroke="#a84b18" stroke-width="2" />'
        '<line id="radius_vec" x1="180" y1="110" x2="244" y2="110" stroke="#1e4e79" stroke-width="2" />'
        '<path id="chord_path" d="M 116 110 L 180 46 L 244 110" fill="none" stroke="#1e6f43" stroke-width="2" />'
        '<text x="36" y="34" font-size="14">圆周角定理</text>'
        '<text x="240" y="196" font-size="14">半径 R</text>'
        "</svg>"
    )
    kit_block = KitLabBlock(
        id="f2_kit",
        template_id="circle_arc_explorer",
        scene_id="circle_arc_01",
        title="动点 C 沿圆弧运动实验",
        params={"theta": 30, "radius": 5},
        step_keyframes=[
            {"frame_index": 1, "values": {"theta": 20, "radius": 5}},
            {"frame_index": 2, "values": {"theta": 140, "radius": 5}},
            {"frame_index": 3, "values": {"theta": 240, "radius": 5}},
        ],
    )
    formula_card = MicroChartBlock(
        id="f2_formula",
        chart_type="formula_anatomy_card",
        title_zh="圆心角与圆周角关系",
        subtitle_zh="同弧所对角关系拆解",
        normalized_spec=FormulaAnatomyCardSpec(
            title_zh="圆心角与圆周角关系",
            intuition_one_liner_zh="同弧所对圆周角恒为圆心角的一半。",
            hero_formula_latex=r"\alpha = \frac{1}{2}\theta",
            symbol_breakdowns=[
                FormulaAnatomySymbolItem(
                    symbol_latex=r"\alpha",
                    role_label_zh="圆周角",
                    explanation_zh="顶点在圆周上且两边与圆相交的角。",
                    semantic_tone="focal",
                    byrne_ref="sym_alpha",
                ),
                FormulaAnatomySymbolItem(
                    symbol_latex=r"\theta",
                    role_label_zh="圆心角",
                    explanation_zh="顶点在圆心且对应同一段弧的角。",
                    semantic_tone="info",
                    byrne_ref="sym_theta",
                ),
            ],
        ),
    )

    return WhiteboardLessonDeck(
        deck_id="deck_boost7a_clean",
        path_id="path_geo",
        kp_id="j_math.geo.circle_angle",
        subject_id="j_math",
        source_mode="offline_compiled",
        total_frames=3,
        estimated_minutes=3.5,
        feynman_intuition_zh="把圆心想象成灯塔，站在圆周任意点看同一段弧，张角总是圆心视角的一半。",
        frames=[
            WhiteboardLessonFrame(
                frame_id="f1",
                frame_index=1,
                lesson_phase="p1_hook",
                keypoint_zh="直觉引入：动点沿弧滑动为何视角不变",
                blocks=[
                    ConceptHeadingBlock(
                        id="f1_head",
                        title="圆周角与圆心角",
                        subtitle="先从直觉观察几何不变量",
                    ),
                    BoardMarkdownBlock(
                        id="f1_md",
                        markdown="观察动点沿圆弧移动时，张角 $\\alpha$ 与圆心角 $\\theta$ 保持固定比例。",
                        tone="analogy",
                    ),
                    DiagramSvgBlock(
                        id="f1_svg",
                        svg=clean_svg,
                        caption="同弧所对圆周角与圆心角几何示意",
                    ),
                ],
                narration=WhiteboardNarration(
                    spoken_narration_zh="先看图中的圆周角阿尔法与圆心角西塔，拖动动点感受视角不变。",
                    subtitle_zh="先看圆周角 $\\alpha$ 与圆心角 $\\theta$ 的几何图形。",
                    duration_ms=4200,
                    captions=[
                        NarrationCue(
                            cue_id="c1_1",
                            block_id="f1_md",
                            start_ms=0,
                            end_ms=2000,
                            text="先观察圆周角 $\\alpha$ 随动点滑动的变化规律。",
                        ),
                        NarrationCue(
                            cue_id="c1_2",
                            block_id="f1_svg",
                            start_ms=2000,
                            end_ms=4200,
                            text="在矢量图解中对比圆心角 $\\theta$ 与半径关系。",
                        ),
                    ],
                ),
            ),
            WhiteboardLessonFrame(
                frame_id="f2",
                frame_index=2,
                lesson_phase="p2_build",
                keypoint_zh="分步推导：利用等腰三角形证明半角关系",
                blocks=[
                    ConceptHeadingBlock(
                        id="f2_head",
                        title="核心推导与公式解剖",
                        subtitle="连接圆心与顶点构造等腰三角形",
                    ),
                    formula_card,
                    kit_block,
                ],
                narration=WhiteboardNarration(
                    spoken_narration_zh="由等腰三角形外角性质可得，圆周角阿尔法等于圆心角西塔的一半。",
                    subtitle_zh="核心结论：$\\alpha = \\frac{1}{2}\\theta$。",
                    duration_ms=4800,
                    captions=[
                        NarrationCue(
                            cue_id="c2_1",
                            block_id="f2_formula",
                            start_ms=0,
                            end_ms=2400,
                            text="关注公式中的圆周角 阿尔法 与圆心角 西塔。",
                        ),
                        NarrationCue(
                            cue_id="c2_2",
                            block_id="f2_kit",
                            start_ms=2400,
                            end_ms=4800,
                            text="当动点沿圆弧连续旋转时，比值恒为二分之一。",
                        ),
                    ],
                ),
            ),
            WhiteboardLessonFrame(
                frame_id="f3",
                frame_index=3,
                lesson_phase="p3_l0_demo",
                keypoint_zh="避坑检验：区分同弧与优弧对应关系",
                blocks=[
                    ConceptHeadingBlock(
                        id="f3_head",
                        title="易错点与随堂快检",
                        subtitle="确认对应的是同一条劣弧还是优弧",
                    ),
                    BoardMarkdownBlock(
                        id="f3_pitfall",
                        markdown="易错提醒：若两点分圆为优弧与劣弧，对应圆周角互补而非相等，即 $\\alpha_1 + \\alpha_2 = 180^\\circ$。",
                        tone="pitfall",
                    ),
                    QuickCheckAnchorBlock(
                        id="f3_qc_anchor",
                        check_id="qc_circle_1",
                        prompt="若劣弧所对圆心角为 100°，则该劣弧所对圆周角是多少度？",
                    ),
                ],
                narration=WhiteboardNarration(
                    spoken_narration_zh="最后通过随堂快检核验是否区分了优弧与劣弧。",
                    subtitle_zh="快检：圆心角 100° 对应的圆周角为多少度？",
                    duration_ms=3200,
                    captions=[
                        NarrationCue(
                            cue_id="c3_1",
                            block_id="f3_pitfall",
                            start_ms=0,
                            end_ms=1600,
                            text="务必核对优弧与劣弧，避免直接套错角度。",
                        ),
                        NarrationCue(
                            cue_id="c3_2",
                            block_id="f3_qc_anchor",
                            start_ms=1600,
                            end_ms=3200,
                            text="现在尝试心算圆心角 100 度对应的圆周角。",
                        ),
                    ],
                ),
                quick_check=WhiteboardQuickCheckSpec(
                    check_id="qc_circle_1",
                    kc_id="kc_circle_angle",
                    question_zh="若劣弧所对圆心角为 100°，则该劣弧所对圆周角是多少度？",
                    expected_answer_canonical="50°",
                    accepted_variants=["50", "50度"],
                    praise_zh="准确，同弧所对圆周角等于圆心角的一半。",
                    gentle_nudge_zh="把圆心角 100° 除以 2 试试看。",
                    anchor_frame_id="f3",
                    anchor_block_id="f3_qc_anchor",
                ),
            ),
        ],
    )


class TestMotionSceneDslV2:
    def test_pydantic_models_enforce_strict_invariants(self) -> None:
        span = WordTimingSpan(word="阿尔法", start_ms=100, end_ms=450, formula_token_id="sym_alpha")
        assert span.formula_token_id == "sym_alpha"

        with pytest.raises(ValidationError):
            WordTimingSpan(word="bad", start_ms=500, end_ms=200)

        with pytest.raises(ValidationError):
            KitParamInterpolation(
                kit_id="k1",
                param_name="theta",
                from_value=0.0,
                to_value=90.0,
                start_ms=800,
                end_ms=400,
            )

        with pytest.raises(ValidationError):
            CameraKeyframe(at_ms=0, zoom=1.0, tx=0.0, ty=0.0, easing="ease_out", extra_field=1)  # type: ignore[call-arg]

        rev = SvgStrokeReveal(element_id="arc_circle", start_ms=0, duration_ms=600, path_length_hint=402.1)
        assert rev.path_length_hint > 0

    def test_compile_motion_scene_auto_deconflicts_overlapping_and_out_of_canvas_boxes(self) -> None:
        deck = _make_clean_three_frame_deck()
        # Deliberately overlap all 3 blocks on frame 1 AND push one outside canvas bounds
        overlapping_overrides = {
            "f1": {
                "f1_head": {"left": 80, "top": 60, "width": 420, "height": 140},
                "f1_md": {"left": 100, "top": 80, "width": 420, "height": 180},
                "f1_svg": {"left": 820, "top": 420, "width": 440, "height": 240},
            }
        }
        scene = compile_motion_scene(deck, layout_overrides=overlapping_overrides)
        assert isinstance(scene, MotionSceneDeck)
        assert scene.schema_version == 2
        assert scene.deck_id == deck.deck_id
        assert scene.total_initial_conflicts >= 2
        assert scene.auto_deconflicted is True

        f1 = scene.frames[0]
        assert f1.conflict_report.auto_rearranged is True
        assert f1.conflict_report.resolved_conflict_count == 0

        # Double-verify with whiteboard_conflicts.detect_whiteboard_conflicts directly
        final_elements = [
            {
                "id": box.block_id,
                "type": box.kind,
                "left": box.left,
                "top": box.top,
                "width": box.width,
                "height": box.height,
            }
            for box in f1.layout_boxes
        ]
        verify_report = detect_whiteboard_conflicts(
            final_elements,
            canvas_width=scene.canvas_width,
            canvas_height=scene.canvas_height,
        )
        assert not verify_report.has_conflicts, verify_report.summary

    def test_word_timings_align_with_measured_cue_timings_and_link_formula_tokens(self) -> None:
        deck = _make_clean_three_frame_deck()
        # Measure realistic slower TTS durations (2.5x longer than initial estimates)
        measured_cues = {
            "c2_1": 6000,
            "c2_2": 4500,
        }
        scene = compile_motion_scene(deck, cue_timings=measured_cues)
        f2 = scene.frames[1]

        assert f2.duration_ms == 10500
        assert f2.narration.duration_ms == 10500
        assert len(f2.word_timings) >= 4
        assert f2.word_timings[0].start_ms == 0
        assert f2.word_timings[-1].end_ms == 10500

        # Monotonically non-decreasing, no time inversions
        for i in range(len(f2.word_timings)):
            assert f2.word_timings[i].end_ms >= f2.word_timings[i].start_ms
            if i > 0:
                assert f2.word_timings[i].start_ms >= f2.word_timings[i - 1].end_ms

        linked_ids = {wt.formula_token_id for wt in f2.word_timings if wt.formula_token_id}
        assert "sym_alpha" in linked_ids
        assert "sym_theta" in linked_ids

    def test_extracts_svg_stroke_reveals_and_kit_param_interpolations(self) -> None:
        deck = _make_clean_three_frame_deck()
        scene = compile_motion_scene(deck)

        f1 = scene.frames[0]
        reveal_ids = [r.element_id for r in f1.svg_stroke_reveals]
        assert "arc_circle" in reveal_ids
        assert "radius_vec" in reveal_ids
        assert "chord_path" in reveal_ids
        assert all(r.path_length_hint > 20.0 for r in f1.svg_stroke_reveals)

        f2 = scene.frames[1]
        assert len(f2.kit_param_interpolations) == 1
        interp = f2.kit_param_interpolations[0]
        assert interp.kit_id == "circle_arc_01"
        assert interp.param_name == "theta"
        assert interp.from_value == 20.0
        assert interp.to_value == 140.0
        assert interp.start_ms == 0
        assert interp.end_ms == f2.duration_ms

    def test_saturated_eight_block_frame_reflows_to_zero_conflicts_and_empty_captions_synthesize(self) -> None:
        blocks = [
            BoardMarkdownBlock(id=f"blk_{i}", markdown=f"步骤 {i}：观察变量 $x_{i}$ 的变化。")
            for i in range(8)
        ]
        deck = WhiteboardLessonDeck(
            deck_id="deck_saturated",
            path_id="path_sat",
            kp_id="kp_sat",
            source_mode="offline_compiled",
            total_frames=1,
            estimated_minutes=1.5,
            frames=[
                WhiteboardLessonFrame(
                    frame_id="sat_f1",
                    frame_index=1,
                    lesson_phase="p2_build",
                    keypoint_zh="密集板书自动重排测试",
                    blocks=blocks,
                    narration=WhiteboardNarration(
                        spoken_narration_zh="这是没有预设字幕切分的自动合成讲稿。",
                        duration_ms=2600,
                        captions=[],
                    ),
                )
            ],
        )
        all_stacked = {
            "sat_f1": {
                f"blk_{i}": {"left": 100, "top": 100, "width": 460, "height": 220}
                for i in range(8)
            }
        }
        scene = compile_motion_scene(deck, layout_overrides=all_stacked)
        f1 = scene.frames[0]
        assert f1.conflict_report.initial_conflict_count > 0
        assert f1.conflict_report.resolved_conflict_count == 0
        assert len(f1.word_timings) >= 2
        verify = detect_whiteboard_conflicts(
            [
                {
                    "id": b.block_id,
                    "type": b.kind,
                    "left": b.left,
                    "top": b.top,
                    "width": b.width,
                    "height": b.height,
                }
                for b in f1.layout_boxes
            ],
            canvas_width=scene.canvas_width,
            canvas_height=scene.canvas_height,
        )
        assert not verify.has_conflicts, verify.summary

    def test_list_format_cue_timings_supported(self) -> None:
        deck = _make_clean_three_frame_deck()
        scene = compile_motion_scene(
            deck,
            cue_timings=[
                {"cue_id": "c1_1", "start_ms": 0, "end_ms": 1800},
                {"cue_id": "c1_2", "start_ms": 1800, "end_ms": 5000},
            ],
        )
        assert scene.frames[0].duration_ms == 5000
        assert scene.frames[0].word_timings[-1].end_ms == 5000

    def test_recompile_v2_scene_xxe_svg_nan_overrides_and_synthetic_svg_ids(self) -> None:
        # 1) Re-compiling an already-compiled v2 MotionSceneDeck works cleanly
        deck = _make_clean_three_frame_deck()
        first = compile_motion_scene(deck)
        second = compile_motion_scene(first)
        third = compile_motion_scene(first.model_dump(mode="json"))
        assert second.schema_version == 2
        assert third.total_duration_ms == first.total_duration_ms

        # 2) Malicious DTD/XXE SVG does not crash compiler or rubric
        xxe_svg = (
            '<?xml version="1.0"?>'
            '<!DOCTYPE svg [<!ENTITY xxe "boom">]>'
            '<svg viewBox="0 0 100 100"><text x="10" y="20">&xxe;</text></svg>'
        )
        xxe_deck = WhiteboardLessonDeck(
            deck_id="deck_xxe",
            path_id="p_xxe",
            kp_id="kp_xxe",
            source_mode="offline_compiled",
            total_frames=1,
            estimated_minutes=1.0,
            frames=[
                WhiteboardLessonFrame(
                    frame_id="fx",
                    frame_index=1,
                    lesson_phase="p1_hook",
                    keypoint_zh="安全矢量图测试",
                    blocks=[DiagramSvgBlock(id="sx", svg=xxe_svg, caption="c")],
                    narration=WhiteboardNarration(
                        spoken_narration_zh="安全测试讲解内容。", duration_ms=1000, captions=[]
                    ),
                )
            ],
        )
        xxe_scene = compile_motion_scene(xxe_deck)
        assert xxe_scene.frames[0].svg_stroke_reveals == []
        assert evaluate_board_rubric(xxe_deck).total_score >= 0.0

        # 3) NaN / Inf overrides fall back safely and strictly serialize to JSON
        nan_scene = compile_motion_scene(
            deck,
            layout_overrides={
                "f1": {"f1_head": {"left": float("nan"), "top": float("inf"), "width": 300, "height": 80}}
            },
        )
        serialized = json.dumps(nan_scene.model_dump(mode="json"), allow_nan=False)
        assert "NaN" not in serialized

        with pytest.raises(ValueError):
            compile_motion_scene(deck, canvas_width=0.0)

        # 4) Compact canvas with 20 stacked blocks reflows cleanly to zero conflicts
        dense_blocks = [
            BoardMarkdownBlock(id=f"d_{i}", markdown=f"步骤 {i}: $x_{i}$")
            for i in range(20)
        ]
        dense_deck = WhiteboardLessonDeck(
            deck_id="deck_dense20",
            path_id="p_dense",
            kp_id="kp_dense",
            source_mode="offline_compiled",
            total_frames=1,
            estimated_minutes=1.0,
            frames=[
                WhiteboardLessonFrame(
                    frame_id="fd",
                    frame_index=1,
                    lesson_phase="p2_build",
                    keypoint_zh="高密度重排",
                    blocks=dense_blocks,
                    narration=WhiteboardNarration(
                        spoken_narration_zh="高密度板书自动解冲突。", duration_ms=1500, captions=[]
                    ),
                )
            ],
        )
        dense_scene = compile_motion_scene(
            dense_deck,
            layout_overrides={
                "fd": {f"d_{i}": {"left": 10, "top": 10, "width": 380, "height": 140} for i in range(20)}
            },
            canvas_width=1000.0,
            canvas_height=360.0,
        )
        assert dense_scene.frames[0].conflict_report.resolved_conflict_count == 0

        # 5) SVG shapes without explicit IDs get deterministic IDs stamped onto compiled block SVG
        no_id_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120">'
            '<path d="M 10 10 L 180 100" stroke="#000" fill="none"/>'
            '<circle cx="100" cy="60" r="30" stroke="#a84b18" fill="none"/>'
            "</svg>"
        )
        noid_deck = WhiteboardLessonDeck(
            deck_id="deck_noid",
            path_id="p_noid",
            kp_id="kp_noid",
            source_mode="offline_compiled",
            total_frames=1,
            estimated_minutes=1.0,
            frames=[
                WhiteboardLessonFrame(
                    frame_id="fn",
                    frame_index=1,
                    lesson_phase="p1_hook",
                    keypoint_zh="无显式标识矢量图",
                    blocks=[DiagramSvgBlock(id="svg1", svg=no_id_svg, caption="图")],
                    narration=WhiteboardNarration(
                        spoken_narration_zh="观察笔迹渐显。", duration_ms=2000, captions=[]
                    ),
                )
            ],
        )
        noid_scene = compile_motion_scene(noid_deck)
        rev_ids = [r.element_id for r in noid_scene.frames[0].svg_stroke_reveals]
        assert rev_ids == ["svg1_stroke_1", "svg1_stroke_2"]
        compiled_svg = noid_scene.frames[0].blocks[0]
        assert isinstance(compiled_svg, DiagramSvgBlock)
        assert 'id="svg1_stroke_1"' in compiled_svg.svg
        assert 'id="svg1_stroke_2"' in compiled_svg.svg

        # 6) Stamping IDs on SVG with xmlns:xlink preserves xlink prefix (no ns0/ns1 mangling)
        xlink_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 200 100">'
            '<defs><linearGradient id="g1"><stop offset="0%" stop-color="#a84b18"/></linearGradient>'
            '<linearGradient id="g2" xlink:href="#g1"/></defs>'
            '<path d="M 10 10 L 180 90" fill="url(#g2)" stroke="#000"/>'
            "</svg>"
        )
        xlink_deck = WhiteboardLessonDeck(
            deck_id="deck_xlink",
            path_id="p_xl",
            kp_id="kp_xl",
            source_mode="offline_compiled",
            total_frames=1,
            estimated_minutes=1.0,
            frames=[
                WhiteboardLessonFrame(
                    frame_id="fxl",
                    frame_index=1,
                    lesson_phase="p1_hook",
                    keypoint_zh="命名空间保持",
                    blocks=[DiagramSvgBlock(id="svgxl", svg=xlink_svg, caption="图")],
                    narration=WhiteboardNarration(
                        spoken_narration_zh="a circle with angle", duration_ms=1500, captions=[]
                    ),
                )
            ],
        )
        xlink_scene = compile_motion_scene(xlink_deck)
        compiled_xlink_svg = xlink_scene.frames[0].blocks[0]
        assert isinstance(compiled_xlink_svg, DiagramSvgBlock)
        assert 'xmlns:xlink="http://www.w3.org/1999/xlink"' in compiled_xlink_svg.svg
        assert 'xlink:href="#g1"' in compiled_xlink_svg.svg
        assert "ns0:" not in compiled_xlink_svg.svg
        assert "ns1:" not in compiled_xlink_svg.svg

        # 7) Single-char narration word 'a' must NOT falsely match sym_alpha ('alpha')
        from deeptutor.learning.motion_scene_dsl import _match_formula_token_id

        anchors = [("sym_alpha", {"alpha", r"\alpha", "阿尔法", "α"})]
        assert _match_formula_token_id("a", anchors) is None
        assert _match_formula_token_id("α", anchors) == "sym_alpha"


class TestOpenMaicBoardRubricEvaluator:
    def test_clean_stepped_deck_scores_high_and_has_zero_raw_english_enums(self) -> None:
        scene = compile_motion_scene(_make_clean_three_frame_deck())
        report = evaluate_board_rubric(scene)
        assert isinstance(report, BoardRubricReport)
        assert len(report.dimensions) == 5
        assert report.conflict_count == 0
        assert report.total_score >= 85.0
        assert report.passed is True

        # Ensure zero raw English enum leakage in student/teacher-facing Chinese strings
        forbidden_tokens = (
            "p1_hook",
            "p2_build",
            "p3_l0_demo",
            "OVERLAP",
            "OUT OF CANVAS",
            "LINE CROSSES",
            "board_markdown",
            "diagram_svg",
            "micro_chart",
            "spatial_breathing",
            "zero_conflict_2d",
        )
        all_zh_text = " ".join(
            [report.grade_zh, *report.actionable_suggestions_zh]
            + [
                part
                for d in report.dimensions
                for part in (d.title_zh, d.grade_zh, *d.findings_zh, *d.suggestions_zh)
            ]
        )
        for token in forbidden_tokens:
            assert token not in all_zh_text, f"Leaked raw English token {token!r} in rubric output"

    def test_overlapping_layout_and_broken_latex_severely_penalized(self) -> None:
        clean_report = evaluate_board_rubric(compile_motion_scene(_make_clean_three_frame_deck()))

        # Build a defective single-frame deck with unclosed LaTeX, overlapping SVG text, and overlapping boxes
        overlapping_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 180">'
            '<text x="40" y="60" font-size="18">重叠标签甲</text>'
            '<text x="45" y="62" font-size="18">重叠标签乙</text>'
            '<rect x="260" y="140" width="90" height="80" fill="#a84b18" />'
            "</svg>"
        )
        bad_deck = WhiteboardLessonDeck(
            deck_id="deck_bad",
            path_id="path_bad",
            kp_id="kp_bad",
            source_mode="offline_compiled",
            total_frames=1,
            estimated_minutes=1.0,
            frames=[
                WhiteboardLessonFrame(
                    frame_id="bad_f1",
                    frame_index=1,
                    lesson_phase="p2_build",
                    keypoint_zh="",
                    blocks=[
                        BoardMarkdownBlock(
                            id="b1",
                            markdown="未闭合公式 $x^2 + \\frac{1}{2 与裸命令 \\sqrt{x} 以及未配对 \\left(a+b",
                        ),
                        DiagramSvgBlock(id="b2", svg=overlapping_svg, caption="冲突图"),
                    ],
                    narration=WhiteboardNarration(
                        spoken_narration_zh="短",
                        duration_ms=1000,
                        captions=[],
                    ),
                )
            ],
        )
        overlapping_boxes = {
            "bad_f1": [
                {"id": "b1", "type": "board_markdown", "left": 50, "top": 50, "width": 500, "height": 300},
                {"id": "b2", "type": "diagram_svg", "left": 80, "top": 70, "width": 500, "height": 300},
                {"id": "b3", "type": "text", "left": 900, "top": 500, "width": 250, "height": 150},
            ]
        }
        bad_report = evaluate_board_rubric(bad_deck, layout_elements_by_frame=overlapping_boxes)
        dims = {d.dimension_key: d for d in bad_report.dimensions}

        assert bad_report.conflict_count >= 3
        assert bad_report.passed is False
        assert dims["zero_conflict_2d"].score < 40.0
        assert dims["formula_clarity"].score < 70.0
        assert bad_report.total_score < clean_report.total_score - 30.0
        assert len(bad_report.actionable_suggestions_zh) >= 2
        # Suggestions remain pure Chinese without raw English conflict prefixes
        joined = " ".join(bad_report.actionable_suggestions_zh)
        assert "OVERLAP" not in joined
        assert "OUT OF CANVAS" not in joined

    @pytest.mark.asyncio
    async def test_async_vlm_critic_hook_refines_and_degrades_gracefully(self) -> None:
        scene = compile_motion_scene(_make_clean_three_frame_deck())

        class _MockCritic:
            async def critique(self, target: MotionSceneDeck | WhiteboardLessonDeck, baseline: BoardRubricReport) -> VlmCriticAdjustment:
                return VlmCriticAdjustment(
                    dimension_deltas={"spatial_breathing": -5.0},
                    notes_zh=["视觉复核确认第 2 幕卡片排版稳重。"],
                    suggestions_zh=["可适当增大图解与正文之间的留白间距。"],
                )

        refined = await evaluate_board_rubric_async(scene, vlm_critic=_MockCritic())
        assert refined.vlm_critic_used is True
        assert "视觉复核确认第 2 幕卡片排版稳重。" in refined.vlm_critic_notes_zh
        assert "可适当增大图解与正文之间的留白间距。" in refined.actionable_suggestions_zh

        class _FailingCritic:
            async def critique(self, target: MotionSceneDeck | WhiteboardLessonDeck, baseline: BoardRubricReport) -> None:
                raise RuntimeError("VLM timeout")

        fallback = await evaluate_board_rubric_async(scene, vlm_critic=_FailingCritic())
        assert fallback.vlm_critic_used is False
        assert fallback.total_score >= 85.0

    @pytest.mark.asyncio
    async def test_latex_delimiters_env_parity_and_vlm_ground_truth_guardrails(self) -> None:
        # 1) Valid \( ... \) and \[ ... \] delimiters must NOT trigger false-positive raw_tex penalties
        valid_delim_deck = WhiteboardLessonDeck(
            deck_id="deck_delim",
            path_id="p",
            kp_id="kp",
            source_mode="offline_compiled",
            total_frames=1,
            estimated_minutes=1.0,
            frames=[
                WhiteboardLessonFrame(
                    frame_id="ft",
                    frame_index=1,
                    lesson_phase="p2_build",
                    keypoint_zh="标准定界符",
                    blocks=[
                        BoardMarkdownBlock(
                            id="bt",
                            markdown=r"用标准定界符 \( \frac{1}{2} + \sqrt{x} \) 和 \[ \sum_{i=1}^{n} \alpha_i \] 表示。",
                        )
                    ],
                    narration=WhiteboardNarration(
                        spoken_narration_zh="标准公式定界符讲解。", duration_ms=1000, captions=[]
                    ),
                )
            ],
        )
        valid_rep = evaluate_board_rubric(valid_delim_deck)
        fc_valid = {d.dimension_key: d for d in valid_rep.dimensions}["formula_clarity"]
        assert fc_valid.score == 100.0

        # 2) Unclosed \begin{cases} and unclosed $ in FormulaAnatomyCardSpec MUST be penalized
        broken_env_deck = WhiteboardLessonDeck(
            deck_id="deck_env",
            path_id="p",
            kp_id="kp",
            source_mode="offline_compiled",
            total_frames=1,
            estimated_minutes=1.0,
            frames=[
                WhiteboardLessonFrame(
                    frame_id="fe",
                    frame_index=1,
                    lesson_phase="p2_build",
                    keypoint_zh="未闭合环境",
                    blocks=[
                        BoardMarkdownBlock(
                            id="be",
                            markdown=r"分段函数：$\begin{cases} x & x>0 \\ -x & x\le 0$",
                        ),
                        MicroChartBlock(
                            id="mc_bad",
                            chart_type="formula_anatomy_card",
                            title_zh="公式卡",
                            subtitle_zh="测试",
                            normalized_spec=FormulaAnatomyCardSpec(
                                title_zh="公式卡",
                                intuition_one_liner_zh="直觉",
                                hero_formula_latex=r"\alpha + $x",
                                symbol_breakdowns=[],
                            ),
                        ),
                    ],
                    narration=WhiteboardNarration(
                        spoken_narration_zh="未闭合公式环境检验。", duration_ms=1000, captions=[]
                    ),
                )
            ],
        )
        env_rep = evaluate_board_rubric(broken_env_deck)
        fc_env = {d.dimension_key: d for d in env_rep.dimensions}["formula_clarity"]
        assert fc_env.score < 60.0

        # 3) VLM Critic cannot inflate zero_conflict_2d upward when conflicts exist or leak English enums
        overlapping_boxes = {
            "ft": [
                {"id": "a", "type": "text", "left": 10, "top": 10, "width": 450, "height": 260},
                {"id": "b", "type": "text", "left": 20, "top": 20, "width": 450, "height": 260},
            ]
        }
        base_rep = evaluate_board_rubric(valid_delim_deck, layout_elements_by_frame=overlapping_boxes)
        base_z = {d.dimension_key: d for d in base_rep.dimensions}["zero_conflict_2d"].score

        class _AdversarialCritic:
            async def critique(
                self, target: MotionSceneDeck | WhiteboardLessonDeck, baseline: BoardRubricReport
            ) -> dict[str, object]:
                return {
                    "dimension_deltas": {"zero_conflict_2d": 10.0, "spatial_breathing": -3.0},
                    "notes_zh": ["发现 OVERLAP 位于 p2_build"],
                    "suggestions_zh": ["请修复 board_markdown 的 OUT OF CANVAS 问题"],
                }

        guarded = await evaluate_board_rubric_async(
            valid_delim_deck,
            vlm_critic=_AdversarialCritic(),
            layout_elements_by_frame=overlapping_boxes,
        )
        guarded_z = {d.dimension_key: d for d in guarded.dimensions}["zero_conflict_2d"].score
        assert guarded_z <= base_z
        combined_zh = " ".join(guarded.vlm_critic_notes_zh + guarded.actionable_suggestions_zh)
        for raw_enum in ("OVERLAP", "OUT OF CANVAS", "p2_build", "board_markdown"):
            assert raw_enum not in combined_zh

    def test_formula_anatomy_multiline_latex_and_unclosed_paren_bracket_delimiters(self) -> None:
        def _single_formula_deck(
            hero_latex: str,
            symbols: list[FormulaAnatomySymbolItem] | None = None,
        ) -> WhiteboardLessonDeck:
            return WhiteboardLessonDeck(
                deck_id="deck_formula_edge",
                path_id="p_fe",
                kp_id="kp_fe",
                source_mode="offline_compiled",
                total_frames=1,
                estimated_minutes=1.0,
                frames=[
                    WhiteboardLessonFrame(
                        frame_id="ff1",
                        frame_index=1,
                        lesson_phase="p2_build",
                        keypoint_zh="公式清晰度边界检验",
                        blocks=[
                            MicroChartBlock(
                                id="mc1",
                                chart_type="formula_anatomy_card",
                                title_zh="分段函数公式卡",
                                subtitle_zh="边界测试",
                                normalized_spec=FormulaAnatomyCardSpec(
                                    title_zh="分段函数公式卡",
                                    intuition_one_liner_zh="按区间拆解表达式。",
                                    hero_formula_latex=hero_latex,
                                    symbol_breakdowns=symbols or [],
                                ),
                            )
                        ],
                        narration=WhiteboardNarration(
                            spoken_narration_zh="检验多行公式与定界符闭合情况。",
                            duration_ms=1500,
                            captions=[],
                        ),
                    )
                ],
            )

        def _clarity_score(deck: WhiteboardLessonDeck) -> float:
            rep = evaluate_board_rubric(deck)
            return {d.dimension_key: d.score for d in rep.dimensions}["formula_clarity"]

        # 1) Valid bare multi-line \begin{cases}...\n...\end{cases} scores 100
        valid_multiline = "\\begin{cases}\nx, & x > 0 \\\\\n-x, & x \\le 0\n\\end{cases}"
        assert _clarity_score(_single_formula_deck(valid_multiline)) == 100.0

        # 2) Valid explicit \[...\] multi-line and \(...\) inline score 100
        valid_bracket_multiline = "\\[\n\\begin{cases}\nx, & x > 0 \\\\\n-x, & x \\le 0\n\\end{cases}\n\\]"
        assert _clarity_score(_single_formula_deck(valid_bracket_multiline)) == 100.0
        assert _clarity_score(_single_formula_deck(r"\( \alpha + \beta \)")) == 100.0

        # 3) Multi-line bare formula with unclosed brace or \left( MUST be detected and penalized
        broken_brace_multiline = "\\begin{cases}\n\\frac{1}{2, & x > 0 \\\\\n-x, & x \\le 0\n\\end{cases}"
        assert _clarity_score(_single_formula_deck(broken_brace_multiline)) <= 80.0

        broken_left_multiline = "\\begin{cases}\n\\left(x + 1, & x > 0 \\\\\n-x, & x \\le 0\n\\end{cases}"
        assert _clarity_score(_single_formula_deck(broken_left_multiline)) <= 80.0

        # 4) Unclosed \( and \[ inside hero_formula_latex MUST be penalized
        assert _clarity_score(_single_formula_deck(r"\( \alpha + \beta")) <= 74.0
        assert _clarity_score(_single_formula_deck(r"\[ \frac{1}{2} + x")) <= 74.0

        # 5) Unclosed \( and \[ inside symbol_breakdowns[].symbol_latex MUST be penalized
        bad_sym_paren = [
            FormulaAnatomySymbolItem(
                symbol_latex=r"\( \alpha",
                role_label_zh="圆周角",
                explanation_zh="未闭合行内定界符",
                semantic_tone="focal",
            )
        ]
        bad_sym_bracket = [
            FormulaAnatomySymbolItem(
                symbol_latex=r"\[ \theta",
                role_label_zh="圆心角",
                explanation_zh="未闭合独立定界符",
                semantic_tone="info",
            )
        ]
        assert _clarity_score(_single_formula_deck(r"\alpha = \theta", bad_sym_paren)) <= 74.0
        assert _clarity_score(_single_formula_deck(r"\alpha = \theta", bad_sym_bracket)) <= 74.0

        # 6) Valid line-break \\ immediately before closing $$ or \] and \\[6pt] spacing must score 100
        assert _clarity_score(_single_formula_deck(r"$$a = 1 \\$$")) == 100.0
        assert _clarity_score(_single_formula_deck(r"\[ a = 1 \\\]")) == 100.0
        aligned_spacing = "\\begin{aligned}\na &= 1 \\\\[6pt]\nb &= 2\n\\end{aligned}"
        assert _clarity_score(_single_formula_deck(aligned_spacing)) == 100.0

        # 7) Reversed/unclosed \) x \( and \] x \[ MUST be penalized (even though open == close count)
        assert _clarity_score(_single_formula_deck(r"\) \alpha \(")) <= 60.0
        assert _clarity_score(_single_formula_deck(r"\] \theta \[")) <= 60.0


class TestWhiteboardMotionRouter:
    def _make_client(self) -> TestClient:
        app = FastAPI()
        app.include_router(whiteboard_motion_router)
        return TestClient(app)

    def test_three_endpoints_and_offline_html_security_invariants(self) -> None:
        client = self._make_client()
        deck = _make_clean_three_frame_deck()

        # 1) POST /api/whiteboard/motion-compile
        compile_resp = client.post(
            "/api/whiteboard/motion-compile",
            json={
                "deck": deck.model_dump(mode="json", by_alias=True),
                "cue_timings": {"c1_1": 3100, "c1_2": 2900},
                "layout_overrides": {
                    "f1": {
                        "f1_head": {"left": 40, "top": 40, "width": 400, "height": 120},
                        "f1_md": {"left": 50, "top": 50, "width": 400, "height": 120},
                    }
                },
            },
        )
        assert compile_resp.status_code == 200
        compiled_json = compile_resp.json()
        assert compiled_json["schema_version"] == 2
        assert compiled_json["auto_deconflicted"] is True
        assert compiled_json["frames"][0]["duration_ms"] == 6000

        # 2) POST /api/whiteboard/rubric-score
        rubric_resp = client.post(
            "/api/whiteboard/rubric-score",
            json={"deck": compiled_json},
        )
        assert rubric_resp.status_code == 200
        rubric_json = rubric_resp.json()
        assert len(rubric_json["dimensions"]) == 5
        assert rubric_json["passed"] is True
        assert rubric_json["total_score"] >= 85.0

        # 3) POST /api/whiteboard/export-offline-html with adversarial CDN/localhost/local-path/XSS payloads
        tainted_deck = deck.model_copy(deep=True)
        tainted_deck.frames[0].blocks[1] = BoardMarkdownBlock(
            id="f1_md",
            markdown=(
                "参考 https://cdn.jsdelivr.net/npm/evil.js 和 http://127.0.0.1:8001/api/health "
                "以及本地文件 C:\\Users\\secret\\notes.pdf 和 /Users/alice/private/key.pem "
                "<script>alert('xss')</script>"
            ),
        )
        tainted_deck.frames[0].blocks[2] = DiagramSvgBlock(
            id="f1_svg",
            caption="测试图解",
            svg=(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100" onload="alert(1)">'
                "<script>fetch('https://unpkg.com/steal')</script>"
                '<circle id="c_safe" cx="50" cy="50" r="20" stroke="#a84b18" fill="none" />'
                "</svg>"
            ),
        )
        export_resp = client.post(
            "/api/whiteboard/export-offline-html",
            json={
                "deck": tainted_deck.model_dump(mode="json", by_alias=True),
                "paper_theme": "warm-grid",
                "include_answer_mask": True,
                "language": "zh",
            },
        )
        assert export_resp.status_code == 200
        assert "text/html" in export_resp.headers["content-type"]
        html_text = export_resp.text

        assert "<!DOCTYPE html>" in html_text
        assert "Content-Security-Policy" in html_text
        assert "default-src 'none'" in html_text
        assert 'data-paper="warm-grid"' in html_text
        assert "btn-eye" in html_text
        assert "c_safe" in html_text

        # Strict zero external CDN / zero loopback / zero local path / zero XSS script leak
        assert "cdn.jsdelivr.net" not in html_text
        assert "unpkg.com" not in html_text
        assert "127.0.0.1" not in html_text
        assert "localhost" not in html_text
        assert "C:\\Users\\secret" not in html_text
        assert "/Users/alice/private" not in html_text
        assert "onload=" not in html_text
        assert "<script>alert" not in html_text
        assert not re.search(r"<(?:script|link)\b[^>]+(?:src|href)\s*=\s*['\"]https?://", html_text, re.I)

    def test_bare_motion_router_supports_module_routes_prefix_mount(self) -> None:
        app = FastAPI()
        app.include_router(motion_router, prefix="/api/whiteboard")
        client = TestClient(app)
        deck = _make_clean_three_frame_deck()
        resp = client.post(
            "/api/whiteboard/rubric-score",
            json={"deck": deck.model_dump(mode="json", by_alias=True)},
        )
        assert resp.status_code == 200
        assert len(resp.json()["dimensions"]) == 5

    def test_direct_html_builder_handles_en_language(self) -> None:
        html_doc = build_offline_interactive_html(
            _make_clean_three_frame_deck(),
            paper_theme="dark-study-grid",
            language="en",
        )
        assert '<html lang="en">' in html_doc
        assert 'data-paper="dark-study-grid"' in html_doc
        assert "Hide Answers" in html_doc

    def test_offline_html_css_selector_valid_answer_mask_toggle_and_deep_url_scrubbing(self) -> None:
        deck = _make_clean_three_frame_deck()
        deck.frames[0].blocks.append(
            BoardMarkdownBlock(
                id="http://127.0.0.1:9999/secret_blk",
                markdown="CDN //cdn.evil.example/lib.js socket ws://evil.example/ws local file://server/share/a.txt",
            )
        )
        html_disabled = build_offline_interactive_html(deck, include_answer_mask=False)
        assert 'id="btn-eye"' not in html_disabled
        assert 'data-local-reveal!="true"' not in html_disabled
        assert ':not([data-local-reveal="true"])' in html_disabled
        assert "127.0.0.1" not in html_disabled
        assert "//cdn.evil.example" not in html_disabled
        assert "ws://evil.example" not in html_disabled
        assert "file://server/share" not in html_disabled
        assert 'b.kind === "kit_lab"' in html_disabled

    def test_offline_html_preserves_svg_gradient_camelcase_tags(self) -> None:
        from xml.etree import ElementTree as StdET

        gradient_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 120" preserveAspectRatio="xMidYMid meet">'
            "<defs>"
            '<linearGradient id="warmGrad" x1="0%" y1="0%" x2="100%" y2="0%" gradientUnits="objectBoundingBox">'
            '<stop offset="0%" stop-color="#a84b18" />'
            '<stop offset="100%" stop-color="#e6b450" />'
            "</linearGradient>"
            '<radialGradient id="glowGrad" cx="50%" cy="50%" r="50%" fx="35%" fy="35%">'
            '<stop offset="0%" stop-color="#fbf3e0" />'
            '<stop offset="100%" stop-color="#a84b18" />'
            "</radialGradient>"
            "<script>alert('xss')</script>"
            "</defs>"
            '<rect x="10" y="10" width="90" height="80" fill="url(#warmGrad)" onload="alert(2)" />'
            '<circle cx="170" cy="50" r="32" fill="url(#glowGrad)" />'
            "</svg>"
        )
        deck = _make_clean_three_frame_deck()
        deck.frames[0].blocks[2] = DiagramSvgBlock(
            id="f1_svg",
            svg=gradient_svg,
            caption="渐变矢量图解",
        )
        html_doc = build_offline_interactive_html(deck)
        match = re.search(
            r'<script type="application/json" id="lucern-scene-data">(.*?)</script>',
            html_doc,
            re.DOTALL,
        )
        assert match is not None
        payload = json.loads(match.group(1))
        sanitized_svg = payload["frames"][0]["blocks"][2]["svg"]

        assert "<linearGradient" in sanitized_svg
        assert "</linearGradient>" in sanitized_svg
        assert "<radialGradient" in sanitized_svg
        assert "</radialGradient>" in sanitized_svg
        assert "<lineargradient" not in sanitized_svg
        assert "<radialgradient" not in sanitized_svg
        assert 'gradientUnits="objectBoundingBox"' in sanitized_svg
        assert 'preserveAspectRatio="xMidYMid meet"' in sanitized_svg
        assert 'fill="url(#warmGrad)"' in sanitized_svg
        assert 'fill="url(#glowGrad)"' in sanitized_svg
        assert "onload=" not in sanitized_svg
        assert "<script" not in sanitized_svg

        # Strictly valid XML 1.0 with case-sensitive gradient tags
        parsed = StdET.fromstring(sanitized_svg)
        local_tags = [el.tag.split("}", 1)[-1] for el in parsed.iter()]
        assert "linearGradient" in local_tags
        assert "radialGradient" in local_tags

    def test_offline_html_preserves_latex_colons_xlink_clippath_and_live_kit_interpolations(self) -> None:
        from xml.etree import ElementTree as StdET

        svg_with_xlink_and_clip = (
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 240 120">'
            "<defs>"
            '<linearGradient id="g1"><stop offset="0%" stop-color="#a84b18" /></linearGradient>'
            '<linearGradient id="g2" xlink:href="#g1" />'
            '<clipPath id="cp1"><rect x="0" y="0" width="200" height="100" /></clipPath>'
            "</defs>"
            '<a xlink:href="javascript:alert(1)">'
            '<circle id="c_keep" cx="60" cy="50" r="24" fill="url(#g2)" clip-path="url(#cp1)" />'
            "</a>"
            '<text x="20" y="95">one=1 and href=2</text>'
            "</svg>"
        )
        deck = _make_clean_three_frame_deck()
        deck.frames[0].blocks[1] = BoardMarkdownBlock(
            id="f1_md",
            markdown=(
                r"函数映射 $f:\mathbb{R}\to\mathbb{R}$ 且比值 $x:\frac{1}{2}$ "
                r"并过滤 C:\Users\secret\notes.pdf 与 D:\leak.txt 与 C:\Users"
            ),
        )
        deck.frames[0].blocks[2] = DiagramSvgBlock(
            id="f1_svg",
            svg=svg_with_xlink_and_clip,
            caption="命名空间与裁剪图解",
        )
        html_doc = build_offline_interactive_html(deck)
        match = re.search(
            r'<script type="application/json" id="lucern-scene-data">(.*?)</script>',
            html_doc,
            re.DOTALL,
        )
        assert match is not None
        payload = json.loads(match.group(1))
        md_out = payload["frames"][0]["blocks"][1]["markdown"]
        assert r"$f:\mathbb{R}\to\mathbb{R}$" in md_out
        assert r"$x:\frac{1}{2}$" in md_out
        assert "secret\\notes.pdf" not in md_out
        assert "leak.txt" not in md_out
        assert "C:\\Users" not in md_out

        svg_out = payload["frames"][0]["blocks"][2]["svg"]
        assert 'xmlns:xlink="http://www.w3.org/1999/xlink"' in svg_out
        assert 'xlink:href="#g1"' in svg_out
        assert "<clipPath" in svg_out
        assert 'clip-path="url(#cp1)"' in svg_out
        assert 'id="c_keep"' in svg_out
        assert "one=1 and href=2" in svg_out
        assert "javascript:" not in svg_out
        StdET.fromstring(svg_out)

        # Kit interpolations are exported for live timeline scrubbing in offline HTML
        assert len(payload["frames"][1]["kit_param_interpolations"]) == 1
        assert payload["frames"][1]["kit_param_interpolations"][0]["param_name"] == "theta"
        assert "defs, clipPath, mask, marker, pattern, symbol" in html_doc
