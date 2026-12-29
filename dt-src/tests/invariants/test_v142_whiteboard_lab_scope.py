"""A pinned experiment must stay available on a mixed-topic lesson."""

import gzip
import json
from pathlib import Path

from deeptutor.learning import whiteboard_compiler as board
from deeptutor.learning.whiteboard_lab_scope import other_lab_frames, scope_pinned_lab


def test_one_lab_for_the_whole_lesson_stays_open_when_ambiguous():
    labels = {"a": "分子空间构型", "b": "按分散质粒子直径分类"}
    diff = {"a": "crystal", "b": "filter"}
    frames = [
        {"frame_index": 1, "keypoint_zh": "分子空间构型"},
        {"frame_index": 2, "keypoint_zh": "按分散质粒径分类"},
        {"frame_index": 3, "keypoint_zh": "分子空间构型与分散质粒子的直径"},
        {"frame_index": 4, "keypoint_zh": "换个角度想一想"},
    ]
    assert other_lab_frames(frames, "a", labels, diff) == {2}
    assert other_lab_frames(frames, "b", labels, diff) == {1}
    assert not other_lab_frames(frames, "a", labels, {"a": "shared", "b": "shared"})
    assert not other_lab_frames(frames, "a", labels, {"a": "shared"})
    assert not other_lab_frames(frames, "unknown", labels, diff)
    assert not other_lab_frames(frames[1:2], "a", labels, diff)


def test_carbon_crystal_does_not_follow_the_student_into_colloid_preparation():
    key = "h_chem.u01.t01.s1"
    record = board.offline_tutor_store.get_whiteboard_frames(key)
    assert record
    base = board.compile_whiteboard_deck(key, path_id="lesson", subject_id="h_chem")
    assert base.pinned_lab and [
        s["frame_index"] for s in base.pinned_lab.step_keyframes if s.get("collapsed_by_default")
    ] == [2, 3, 4]
    before = base.model_dump_json()
    deck = scope_pinned_lab(base, record)
    assert deck.pinned_lab and deck.pinned_lab.html
    assert deck.deck_id == base.deck_id
    assert base.model_dump_json() == before
    assert [
        step["frame_index"]
        for step in deck.pinned_lab.step_keyframes
        if step.get("collapsed_by_default")
    ] == [2, 3, 4]
    assert not any(
        step.get("collapsed_by_default")
        for frame in deck.frames
        for block in frame.blocks
        if block.kind == "kit_lab"
        for step in block.step_keyframes
    )


def test_mixed_topics_keep_a_visible_experiment_and_use_only_existing_step_indices():
    atlas = Path(board.__file__).parent / "atlas"
    registry = {}
    for path in (atlas / "subjects").glob("*/units/u*.json"):
        for kc in json.loads(path.read_text(encoding="utf-8"))["sub_kcs"]:
            registry[kc["sub_kc_id"]] = kc
    mixed, examined = 0, 0
    for path in (atlas / "offline_packs/whiteboard_frames").glob("*.jsonl.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                topic = json.loads(line)
                frames = topic["frames"]
                indices = {frame["frame_index"] for frame in frames}
                keys = topic["sub_kc_ids"]
                names = {key: registry[key]["name_zh"] for key in keys}
                bindings = {key: registry[key].get("visualizer_binding") or {} for key in keys}
                labs = {
                    key: value.get("scene_id") or value.get("template_id") or ""
                    for key, value in bindings.items()
                }
                for key in keys:
                    collapsed = other_lab_frames(frames, key, names, labs)
                    assert collapsed < indices, (path, key)
                    if len(set(labs.values())) == 1 or not labs[key]:
                        assert not collapsed
                    examined += 1
                    mixed += bool(collapsed)
    assert examined >= 3900 and mixed > 0


def test_stacked_labs_offer_notes_before_the_diagram_and_keep_panels_in_bounds():
    import re

    from deeptutor.learning.atlas.html_templates import (
        KIT_V2_TEMPLATE_IDS,
        render_visualizer_template,
    )

    stacked = set()
    for name in KIT_V2_TEMPLATE_IDS:
        html = render_visualizer_template(name, {})
        body = html.split("<body", 1)[1].split("<script", 1)[0]
        for figure in re.findall(r"<figure\b.*?</figure>", body, re.DOTALL):
            bounds = re.search(r'data-zoom-view="0 0 (\d+) (\d+)"', figure)
            if not bounds:
                continue
            stacked.add(name)
            assert figure.index("<summary>") < figure.index('class="frame"')
            assert ".frame.lk-expanded>.ve-svg[data-zoom-view]" in html
            width, height = map(int, bounds.groups())
            panels = re.findall(
                r'<g [^>]*data-zoom-shift="translate\((-?\d+) (\d+)\)"[^>]*>\s*'
                r'<rect x="(\d+)" y="(\d+)" width="(\d+)" height="(\d+)"',
                figure,
            )
            assert panels
            for values in panels:
                dx, dy, x, y, w, h = map(int, values)
                assert 0 <= x + dx < x + dx + w <= width
                assert 0 <= y + dy < y + dy + h <= height
    assert "prob_bayes_rect_v1" in stacked


def test_bayes_screening_experiment_starts_with_the_same_counts_as_the_lesson():
    key = "u_prob.u01.t09.s1"
    deck = board.compile_whiteboard_deck(key, path_id="lesson", subject_id="u_prob")
    assert deck.pinned_lab and deck.pinned_lab.html
    html = deck.pinned_lab.html
    # The two branches are 95 out of 100 and 99 out of 9900, on a base of 10,000.
    for control, per_thousand in (("prior", 10), ("tpr", 950), ("fpr", 10)):
        slider = html.split(f'id="pb-{control}"', 1)[1].split(">", 1)[0]
        assert f'value="{per_thousand}"' in slider
    # All positives have denominator 10000, the posterior has denominator 194.
    assert f"P(+) = {(95 + 99) / 10000:.2%}" in html
    assert f"P(D|+) = {95 / (95 + 99):.1%}" in html
