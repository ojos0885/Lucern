"""A director cannot turn an entire lesson into a series of quizzes."""

import json

import pytest

from deeptutor.learning import custom_lecture_compiler as lecture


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
