"""A director cannot turn an entire lesson into a series of quizzes."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier

import pytest

from deeptutor.learning import custom_lecture_compiler as lecture
from deeptutor.learning.models import LearningProgress
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice import quick_check_grader as grader


def _director_deck(frames, *, pace="standard", lang="zh", facts=None, **fields):
    return lecture._parse_and_validate_llm_lecture(
        json.dumps({"title": "对照" if lang == "zh" else "Compare", "frames": frames, **fields}),
        lecture.CustomLectureRequest(
            question_text="比较两个量" if lang == "zh" else "Compare the two quantities",
            language=lang,
            pace_mode=pace,
        ),
        facts or lecture.VerifiedFactSheet(),
        reasoning_effort_applied="high",
    )


def test_simultaneous_submissions_commit_the_same_issued_check_once(tmp_path):
    step = dict(keypoint="分拆", board_markdown="先算十位，再看个位。")
    check = dict(question="$23+14$ 是多少？", expected_answer="37", worked_solution="$23+14=37$")
    compiled = _director_deck([step] * 3 + [dict(step, quick_check=check)])
    assert compiled
    deck = compiled.to_whiteboard_deck().model_copy(update={"path_id": "pace_test"})
    store = LearningStore(tmp_path)
    store.save(LearningProgress(book_id=deck.path_id, mastery_levels={deck.kp_id: 0.2}))
    before = store.load(deck.path_id)
    grader.remember_whiteboard_deck(store, deck)
    issued = deck.frames[-1].quick_check
    start = Barrier(5)

    def submit(_):
        start.wait(timeout=20)
        return asyncio.run(
            grader.grade_quick_check(
                path_id=deck.path_id,
                kp_id=deck.kp_id,
                deck_id=deck.deck_id,
                check_id=issued.check_id,
                frame_id=issued.anchor_frame_id,
                learner_answer="37",
                guidance_policy="guided_flexible",
                learning_store=store,
            )
        )

    with ThreadPoolExecutor(max_workers=start.parties) as pool:
        results = list(pool.map(submit, range(start.parties)))
    assert all(r.verdict == "correct" and r.familiar_progress == 1.0 for r in results)
    after = store.load(deck.path_id)
    assert after.version == before.version + 1
    assert after.quick_check_passed_ids[deck.kp_id] == [issued.check_id]
    assert after.mastery_levels == before.mastery_levels
    assert after.repetition_states == before.repetition_states


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize(
    ("pace", "count"),
    [
        ("fast_45s", 3),
        ("standard", 4),
        ("standard", 5),
        ("socratic", 4),
        ("socratic", 5),
        ("socratic", 6),
    ],
)
def test_all_director_quiz_placements_follow_the_selected_pace(pace, count, lang):
    for mask in range(1 << count):
        frames = []
        for i in range(count):
            label = f"观察第 {i + 1} 项" if lang == "zh" else f"Inspect term {i + 1}"
            item = dict(keypoint=label, board_markdown=label, lesson_phase="p2_build")
            if mask & (1 << i):
                item["quick_check"] = {
                    "question": f"$a_{i + 1}$ 是什么？"
                    if lang == "zh"
                    else f"What is $a_{i + 1}$?",
                    "expected_answer": f"Result{i + 1}",
                    "worked_solution": f"Review{i + 1}",
                }
            frames.append(item)
        deck = _director_deck(frames, pace=pace, lang=lang)
        assert deck and len(deck.frames) == count
        active = [i for i, f in enumerate(deck.frames) if f.quick_check]
        if pace == "socratic":
            assert 1 <= len(active) <= 2
            assert any(
                ("微停顿" if lang == "zh" else "Pause") in f.keypoint_zh for f in deck.frames
            )
            if mask == (1 << count) - 1:
                assert active == [1, count - 1]
        elif pace == "standard" and mask & (1 << (count - 1)):
            assert active == [count - 1]
            assert deck.frames[-1].lesson_phase == "p3_l0_demo"
        else:
            assert not active
        for i, frame in enumerate(deck.frames):
            anchors = [b for b in frame.blocks if b.kind == "quick_check_anchor"]
            if not frame.quick_check:
                assert not anchors
                assert frames[i]["board_markdown"] in frame.model_dump_json()
                continue
            check = frame.quick_check
            assert check.anchor_frame_id == frame.frame_id
            assert len(anchors) == 1 and anchors[0].check_id == check.check_id
            assert check.anchor_block_id in {b.id for b in frame.blocks}
            if mask:
                assert check.expected_answer_canonical == f"Result{i + 1}"
                assert check.solution_markdown == f"Review{i + 1}"
            public = frame.model_dump_json(exclude={"quick_check"})
            assert "Result" not in public and "Review" not in public


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("slots", [(1, 2, 3, 4), (1, 3), (4,), ()])
def test_standard_checks_never_replace_the_derivation(lang, slots):
    req = lecture.CustomLectureRequest(
        question_text="Which limit is uniform?" if lang == "en" else "逐点收敛与一致收敛怎么区分？",
        language=lang,
        pace_mode="standard",
    )
    steps = (
        ["先定输入点", "观察误差依赖谁", "把输入点移到截断号之后", "换个例子检验"]
        if lang == "zh"
        else ["Fix an input", "Identify the dependence", "Try a moving input", "Test a new case"]
    )
    frames = []
    for i, label in enumerate(steps, 1):
        frame = dict(keypoint=label, board_markdown=label + f" $x_{i}$", spoken_narration=label)
        if i in slots:
            frame["quick_check"] = {
                "question": "哪一个量词在前？" if lang == "zh" else "Which quantifier comes first?",
                "expected_answer": f"Result{i}",
                "worked_solution": f"Explanation{i}",
            }
        frames.append(frame)
    facts = lecture.VerifiedFactSheet()
    deck = lecture._parse_and_validate_llm_lecture(
        json.dumps({"title": "Limits" if lang == "en" else "比较收敛条件", "frames": frames}),
        req,
        facts,
        reasoning_effort_applied="high",
    )
    assert deck and len(deck.frames) == 4
    for i, frame in enumerate(deck.frames):
        if i == 3 and 4 in slots:
            assert frame.quick_check and frame.quick_check.solution_markdown == "Explanation4"
            public = frame.model_dump_json(exclude={"quick_check"})
            assert "Explanation4" not in public and "Result4" not in public
        else:
            assert frame.quick_check is None
            assert any(steps[i] in getattr(b, "markdown", "") for b in frame.blocks)
            assert steps[i] in frame.narration.spoken_narration_zh
            assert not any(isinstance(b, lecture.QuickCheckAnchorBlock) for b in frame.blocks)
            assert "Result" not in frame.model_dump_json()
    director, _ = lecture._build_director_prompts(req, facts)
    assert ("final frame only" if lang == "en" else "仅最后一幕") in director


def test_offline_standard_derivation_preserves_the_pitfall_board():
    req = lecture.CustomLectureRequest(
        question_text="牛顿第二定律有什么适用条件？", language="zh", pace_mode="standard"
    )
    deck = lecture._compile_deterministic_custom_deck(
        req,
        lecture.VerifiedFactSheet(),
        degraded=True,
        degraded_reason="no_llm_configured",
        reasoning_effort_applied="high",
    )
    assert len(deck.frames) == 4
    assert all(not f.quick_check for f in deck.frames[:-1])
    assert any(b.kind == "board_markdown" for b in deck.frames[2].blocks)
    assert "核查" in deck.frames[2].narration.spoken_narration_zh
    check = deck.frames[-1].quick_check
    assert check and not check.sympy_expr and not check.accepted_variants
    assert not check.must_include_any
    assert "删去" in check.gentle_nudge_zh
    assert "核心条件与因果机制" not in check.expected_answer_canonical


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize(
    ("integral", "order", "denominator", "value"), [(True, 4, 4, "1/4"), (False, 5, 3, "0")]
)
def test_limit_walkthrough_keeps_last_quotient_for_the_learner(
    lang, integral, order, denominator, value
):
    expression = (
        r"\lim_{x\to0}\frac{\int_0^x t^3\,dt}{x^4}" if integral else r"\lim_{x\to0}\frac{x^5}{x^3}"
    )
    req = lecture.CustomLectureRequest(
        question_text="$" + expression + "$", language=lang, pace_mode="standard"
    )
    facts = lecture.VerifiedFactSheet(
        solver_domain="calculus",
        sympy_verified=True,
        verification_mode="sympy_verified",
        expressions=[expression],
        computed_values={
            "kind": "power_limit",
            "numerator_order": order,
            "denominator_power": denominator,
            "integral": integral,
            "derivative_zero_over_zero": True,
            "leading_term_latex": r"t^{3}" if integral else r"x^{5}",
            "numerator_term_latex": r"\frac{x^{4}}{4}" if integral else r"x^{5}",
            "final_answer": value,
            "value_latex": r"\frac{1}{4}" if integral else value,
        },
    )
    deck = lecture._compile_deterministic_custom_deck(
        req,
        facts,
        degraded=True,
        degraded_reason="no_llm_configured",
        reasoning_effort_applied="medium",
    )
    first, middle, pitfall, final = deck.frames
    assert all(not f.quick_check for f in (first, middle, pitfall))
    boards = [
        "\n".join(b.markdown for b in f.blocks if b.kind == "board_markdown") for f in deck.frames
    ]
    assert expression in boards[0] and expression in boards[3]
    assert ("denominator" if lang == "en" else "分母") in boards[1]
    assert ("denominator derivative" if lang == "en" else "分母的导数") in boards[2]
    assert final.quick_check and final.quick_check.expected_answer_canonical == value
    answer = facts.computed_values["value_latex"]
    assert not any(f"={answer}$$" in b for b in boards)
    assert rf"\to {answer}$$" in final.quick_check.solution_markdown
    assert boards[2] not in final.quick_check.solution_markdown
