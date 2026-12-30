"""Offline HTML has no grading session. Every exported frame must be safe to inspect."""

import json
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import whiteboard_motion as motion
from deeptutor.learning import whiteboard_compiler as wb
from deeptutor.learning.motion_scene_dsl import WordTimingSpan, compile_motion_scene


def _lesson():
    frames = []
    for index in range(1, 5):
        fid = f"f{index}"
        bid = f"{fid}_board"
        text = "先观察题干。" if index != 4 else "回顾推导。\n解得 $v=87129$。"
        blocks = [wb.BoardMarkdownBlock(id=bid, markdown=text)]
        check = None
        if index in (2, 3):
            answer = "87129" if index == 2 else "99317"
            check = wb.WhiteboardQuickCheckSpec(
                check_id=f"{fid}_qc",
                kc_id="unit",
                question_zh=f"求 $x_{index}$ 的值？",
                expected_answer_canonical=answer,
                accepted_variants=[answer, "PrivateVariant"],
                solution_markdown="PrivateDerivation",
                praise_zh="PrivatePraise",
                gentle_nudge_zh=f"答案是 {answer}。",
                anchor_frame_id=fid,
                anchor_block_id=bid,
            )
            blocks.append(
                wb.QuickCheckAnchorBlock(
                    id=f"{fid}_anchor", check_id=check.check_id, prompt=check.question_zh
                )
            )
        frames.append(
            wb.WhiteboardLessonFrame(
                frame_id=fid,
                frame_index=index,
                lesson_phase="p2_build",
                keypoint_zh="分拆",
                blocks=blocks,
                quick_check=check,
                narration=wb._build_narration(text, frame_id=fid, block_id=bid),
            )
        )
    return wb.WhiteboardLessonDeck(
        deck_id="adversarial",
        path_id="offline",
        kp_id="unit",
        source_mode="offline_compiled",
        total_frames=4,
        estimated_minutes=1,
        frames=frames,
    )


def _data(html):
    return json.loads(
        re.search(
            r'<script type="application/json" id="lucern-scene-data">(.*?)</script>', html, re.S
        )[1]
    )


@pytest.mark.parametrize("as_scene", [False, True])
@pytest.mark.parametrize("include_mask", [False, True])
def test_ungraded_export_never_serializes_the_key_even_without_the_eye_toggle(
    as_scene, include_mask
):
    deck = _lesson()
    source = compile_motion_scene(deck) if as_scene else deck
    original = source.model_dump_json()
    app = FastAPI()
    app.include_router(motion.router)
    with TestClient(app) as client:
        response = client.post(
            "/api/whiteboard/export-offline-html",
            json={"deck": source.model_dump(mode="json"), "include_answer_mask": include_mask},
        )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    html = response.text
    data = _data(html)
    assert data["include_answer_mask"] is include_mask
    for private in (
        "87129",
        "99317",
        "PrivateVariant",
        "PrivateDerivation",
        "PrivatePraise",
        "quick_check.answer",
    ):
        assert private not in html
    for i in (1, 2):
        question = deck.frames[i].quick_check.question_zh
        assert data["frames"][i]["quick_check"] == {"question": question}
    assert "回顾推导" in html
    assert data["frames"][0]["word_timings"]
    assert source.model_dump_json() == original


def test_legacy_scene_cannot_replay_an_answer_from_a_caption_or_split_word_timings():
    scene = compile_motion_scene(_lesson())
    scene.feynman_intuition_zh = "先观察。\n答案是 87129。"
    first = scene.frames[0]
    first.keypoint_zh = "结果为 99317。"
    first.narration.subtitle_zh = "答案是 87129。"
    first.narration.spoken_narration_zh = "解得 99317。"
    first.blocks.extend(
        [
            wb.ConceptHeadingBlock(id="h", title="开始", subtitle="答案是 87129。"),
            wb.BoardMarkdownBlock(id="m", markdown="保留这一步。\nPrivateDerivation"),
            wb.DiagramSvgBlock(
                id="s",
                svg='<svg><path id="keep" d="M0 0"/><text>答案是<tspan>99317</tspan></text></svg>',
            ),
            wb.MicroChartBlock(
                id="c",
                chart_type="formula_anatomy_card",
                title_zh="比较",
                normalized_spec=wb.FormulaAnatomyCardSpec(
                    title_zh="比较",
                    hero_formula_latex="u=99317",
                    symbol_breakdowns=[
                        wb.FormulaAnatomySymbolItem(
                            symbol_latex="u",
                            role_label_zh="变量",
                            explanation_zh="答案是 87129。",
                        )
                    ],
                ),
            ),
        ]
    )
    scene.frames[2].word_timings = [
        WordTimingSpan(word=w, start_ms=i * 50, end_ms=(i + 1) * 50)
        for i, w in enumerate(["答", "案", "是", "87", "129", "。"])
    ]
    original = scene.model_dump_json()
    html = motion.build_offline_interactive_html(scene, title="结果为 87129。")
    data = _data(html)
    assert "保留这一步" in html and "先观察" in html and "keep" in html
    assert "PrivateDerivation" not in html and "99317" not in html and "87129" not in html
    for frame in data["frames"]:
        karaoke = "".join(w["word"] for w in frame["word_timings"])
        assert "87129" not in karaoke and "99317" not in karaoke
    assert scene.model_dump_json() == original


def test_offline_notes_without_an_issued_check_keep_the_solution():
    deck = _lesson()
    for frame in deck.frames:
        frame.quick_check = None
    html = motion.build_offline_interactive_html(deck)
    assert "87129" in html
    assert all(f["quick_check"] is None for f in _data(html)["frames"])


def test_an_echoed_question_or_a_short_key_does_not_erase_the_problem():
    deck = _lesson()
    for i in (1, 2):
        check = deck.frames[i].quick_check
        check.expected_answer_canonical = str(i + 1)
        check.accepted_variants = []
        check.solution_markdown = check.question_zh if i == 1 else check.expected_answer_canonical
    data = _data(motion.build_offline_interactive_html(deck))
    for i in (1, 2):
        assert (
            data["frames"][i]["quick_check"]["question"] == deck.frames[i].quick_check.question_zh
        )
