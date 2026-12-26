"""Tutor intent must survive the trip from learner text to the final prompt."""

import pytest

from deeptutor.core.context import UnifiedContext
from deeptutor.services.cognition.explanation_router import is_plain_talk_request
from deeptutor.services.cognition.microcard_gating import (
    has_explicit_quick_check_request,
    resolve_microcards_gate,
)
from deeptutor.services.cognition.pedagogy_policy import detect_affective_state


def gate(text):
    return resolve_microcards_gate(
        UnifiedContext(
            user_message=text,
            active_capability="chat",
            metadata={"_model_tier": "frontier"},
        )
    )


@pytest.mark.parametrize(
    "text",
    [
        "请用中学生能听懂的话解释贝叶斯公式。",
        "能不能讲给小学生听？",
        "我小学五年级，为什么除一个分数要乘倒数？",
        "用跑步的例子解释加速度，别一次塞太多。",
        "Explain this in a way a high school student can understand.",
    ],
)
def test_plain_language_avoids_unrequested_extra_tasks(text):
    assert is_plain_talk_request(text)
    assert not gate(text).enabled


@pytest.mark.parametrize(
    "text",
    [
        "我连基础题都不会，担心被同学笑。",
        "想再问一次，可是怕被笑。",
        "I am afraid of being laughed at for asking.",
    ],
)
def test_embarrassment_is_not_a_quiz_opportunity(text):
    assert detect_affective_state(text) == "shame_or_self_doubt"
    assert gate(text).reason == "disabled_affective_support"


@pytest.mark.parametrize(
    "text",
    [
        "先不要考考我，讲明白就行。",
        "不要给我出一道题，先解释动能。",
        "Don't quiz me on acceleration.",
        "Please do not give me a quiz.",
        "别给我出一道选择题",
        "不要随堂小测",
        "不用给我出一道判断题",
        "请不要给我做随堂测验。",
        "Don't give me a multiple-choice question.",
        "No practice question for now.",
        "Please don't add a quick check.",
        "Don't test me.",
        "只给一个提示，不要给出答案。",
        "请用两句话解释电阻。",
        "Just one hint, please.",
    ],
)
def test_negative_or_short_scope_never_auto_injects_a_card(text):
    assert not has_explicit_quick_check_request(text)
    assert not gate(text).enabled


@pytest.mark.parametrize(
    "text",
    [
        "别给答案，出一道选择题",
        "Don’t show the answer. Give me a multiple-choice question.",
        "不要直接给答案，考考我",
        "讲人话，再给我出一道题",
        "Quiz me on Newton’s laws",
    ],
)
def test_requested_quiz_still_wins(text):
    assert has_explicit_quick_check_request(text)
    assert gate(text).suggested_kind == "quick_check"


def test_audience_not_inferred_from_topic():
    assert not is_plain_talk_request("研究对象为高中生，给出方差的完整推导。")
    assert detect_affective_state("这是一部被笑声打断的喜剧。") == "none"


@pytest.mark.parametrize("stage", ["one_bite_step", "feynman_diagnose"])
@pytest.mark.parametrize("prev,target,more", [(1, 2, True), (11, 12, False)])
def test_continue_button_sends_destination_not_offset(stage, prev, target, more):
    from deeptutor.services.practice.closed_loop_engine.pedagogy import (
        decide_feynman_one_bite_stage,
    )

    decision = decide_feynman_one_bite_stage(
        user_text="继续下一步",
        one_bite_action="continue",
        one_bite_step_index=target,
        recent_assistant_metas=[{"stage": stage, "one_bite_step_index": prev}],
    )
    assert decision.stage == "one_bite_step"
    assert decision.one_bite_step_index == target
    assert decision.one_bite_has_more is more


@pytest.mark.parametrize(
    "text", ["换个问题，英国的首都是什么？", "我没想法，能先举个具体小例子吗？"]
)
def test_declining_a_guess_does_not_invent_one(text):
    from deeptutor.services.practice.closed_loop_engine.pedagogy import (
        decide_feynman_one_bite_stage,
    )

    decision = decide_feynman_one_bite_stage(
        user_text=text,
        recent_assistant_metas=[{"stage": "feynman_invite"}],
    )
    assert decision.stage == "direct"


def test_learner_can_cancel_a_quiz_from_the_original_question():
    ctx = UnifiedContext(
        user_message="先不要考考我，讲明白就行。",
        active_capability="chat",
        metadata={"feynman_origin_question": "讲讲概率，再考考我。", "_model_tier": "frontier"},
    )
    assert not resolve_microcards_gate(ctx).enabled


@pytest.mark.parametrize(
    "request_text",
    [
        "x² - 5x + 6 = 0，先给一个提示，不要给出答案，我想自己做。",
        "赶时间，但请不要直接给我答案。",
        "别直接告诉我答案，给个小提示。",
        "Just one hint, please.",
        "Please don't give me the answer.",
        "I want a clue, not the full solution.",
    ],
)
def test_explicit_hint_beats_default_walkthrough(request_text):
    from deeptutor.services.practice.closed_loop_engine.pedagogy import classify_learning_intent

    assert classify_learning_intent(request_text) == "stuck_hint"
    assert not gate(request_text).enabled


@pytest.mark.parametrize(
    "text",
    [
        "不用提示，直接给我完整答案。",
        "刚才只要一个提示，现在直接给出完整推导。",
        "No more hints. Show the full answer.",
        "Give me a hint. Actually, give me the answer.",
    ],
)
def test_new_full_solution_request_replaces_old_hint(text):
    from deeptutor.services.practice.closed_loop_engine.pedagogy import classify_learning_intent

    assert classify_learning_intent(text) == "direct_escape"


def test_hint_is_preserved_only_across_a_close_follow_up():
    from deeptutor.services.cognition.response_scope import reply_scope

    history = [
        {"role": "user", "content": "只给我一个提示，别直接给答案。"},
        {"role": "assistant", "content": "先看常数项。"},
    ]
    assert reply_scope("我选了 2 和 3，接下来还要注意什么？", history) == "hint"
    assert not reply_scope("我明白了。直接给出完整答案。", history)
    assert not reply_scope("换一道题，解释一下为什么会有潮汐。", history)
    assert not reply_scope("什么是 Python 的类型提示？", [])
    assert not reply_scope("A hint of blue makes the sky look cooler.", [])
    assert reply_scope("给我一个很短的反例即可。", []) == "brief"


@pytest.mark.parametrize("text", ["明天就考试了，一紧张脑子就空白。", "一看时间脑子突然一片空白。"])
def test_exam_pressure_cues_preserve_a_light_load(text):
    assert detect_affective_state(text) == "exam_panic_or_burnout"
    assert not gate(text).enabled


@pytest.mark.parametrize(
    "text",
    [
        "为什么 0.4 比 0.35 大？只用一个生活例子，不要出题。",
        "讲一下导数的直觉，别再追问我了。",
        "Explain torque. No follow-up questions, please.",
        "Tell me why, but don't quiz me.",
    ],
)
def test_explanation_without_quiz_stays_an_explanation(text):
    from deeptutor.services.cognition.response_scope import reply_scope
    from deeptutor.services.practice.closed_loop_engine.pedagogy import (
        decide_feynman_one_bite_stage,
    )

    assert reply_scope(text) == "explain_only"
    assert not gate(text).enabled
    decision = decide_feynman_one_bite_stage(
        user_text=text,
        intent="concept_explain",
        feynman_first="strict",
        recent_assistant_metas=[{"stage": "feynman_invite"}],
    )
    assert decision.stage == "direct"
    assert decision.suppress_micro_check_bar


def test_vulnerable_question_and_explicit_limits():
    from deeptutor.services.cognition.response_scope import reply_scope

    assert detect_affective_state("我想问个可能很蠢的问题，为什么？") == "shame_or_self_doubt"
    assert reply_scope("不要出题，只给我一个提示。") == "hint"
    assert reply_scope("不要直接给答案，考考我。") == "hint"
    assert reply_scope("分别说说各题的不同。") == ""


@pytest.mark.parametrize(
    "text,b,c",
    [
        ("我在做 x² - 5x + 6 = 0，先给我一个小提示。", -5, 6),
        ("Factor t^2 + 12t - 7 = 0.", 12, -7),
        ("$y^{2}−y−9=0$", -1, -9),
    ],
)
def test_quadratic_hint_keeps_signs_and_omits_roots(text, b, c):
    from deeptutor.services.practice.math_verifier import factor_sign_check

    check = factor_sign_check(text)
    assert f"u+v={b}" in check and f"uv={c}" in check
    assert "x=" not in check


@pytest.mark.parametrize(
    "text", ["5x²-5x+6=0", "- x²-5x+6=0", "x²-5y+6=0", "x²-5x+6=0.2", "x²-5x+6=0+z"]
)
def test_no_factor_formula_for_a_different_form(text):
    from deeptutor.services.practice.math_verifier import factor_sign_check

    assert not factor_sign_check(text)


def test_explanation_preference_is_local_and_reversible():
    from deeptutor.services.cognition.response_scope import reply_scope
    from deeptutor.services.practice.closed_loop_engine.pedagogy import (
        decide_feynman_one_bite_stage,
    )

    history = [{"role": "user", "content": "用走路讲讲速度和斜率，不要出题。"}]
    text = "那我走回家的时候，斜率为什么会变负？"
    scope = reply_scope(text, history)
    assert scope == "explain_only"
    stage = decide_feynman_one_bite_stage(
        user_text=text,
        intent="concept_explain",
        resolved_reply_scope=scope,
        feynman_first="strict",
    )
    assert stage.stage == "direct" and stage.suppress_micro_check_bar
    assert not reply_scope("那我想换一道题，讲讲概率。", history)
    assert not reply_scope("那我想试试，考考我。", history)
    assert not reply_scope("为什么会有潮汐？", history)
    assert not reply_scope("Now quiz me.", history)


@pytest.mark.parametrize("text", ["继续", "继续讲吧", "Continue.", "Keep going!"])
def test_short_continuations_do_not_inject_an_unrequested_quiz_schema(text):
    from deeptutor.services.cognition.microcard_gating import is_smalltalk_or_plain_fact

    assert is_smalltalk_or_plain_fact(text)
    assert not is_smalltalk_or_plain_fact(text + " 给我出一道题")


@pytest.mark.parametrize(
    "check",
    [
        "我想用 8 和 -1，符号检查对了么？",
        "这样对吗？",
        "这一步我选得正确吗？",
        "Am I right?",
        "Is my sign correct?",
    ],
)
def test_local_hint_follows_multiple_checks_but_releases_on_change(check):
    from deeptutor.services.cognition.response_scope import reply_scope

    def exchange(text):
        return [{"role": "user", "content": text}, {"role": "assistant", "content": "…"}]

    h = exchange("Give me just a hint, no solution.")
    assert reply_scope(check, h) == "hint"
    h += exchange(check)
    assert reply_scope("那下一步呢？", h) == "hint"
    assert not reply_scope("另一道题，这一步对吗？", h)
    assert not reply_scope("Now give me the full solution.", h)
    assert not reply_scope("这样对吗？", h + exchange("直接给我完整答案。"))
    assert not reply_scope("这样对吗？", h + exchange("什么是细胞代谢？"))


@pytest.mark.parametrize(
    "query,zh",
    [
        ("坐标是有向位置，导数为什么是瞬时速度？", True),
        ("Can a position-time graph have a negative slope?", False),
    ],
)
def test_motion_definition_without_forcing_a_calculator(query, zh):
    from deeptutor.services.practice.math_verifier import motion_quantity_note

    note = motion_quantity_note(query, "zh" if zh else "en")
    assert ("位移" if zh else "displacement") in note
    assert ("路程" if zh else "distance") in note
    assert "exec" not in note
    assert not motion_quantity_note("图片在屏幕上的位置怎么调整？")
    assert not motion_quantity_note("Explain the slope of an income distribution", "en")


def test_decimal_follow_up_checks_the_order_without_repeating_context():
    from deeptutor.services.practice.math_verifier import decimal_comparison_note

    prior = [{"role": "user", "content": "比较 0.70 和 0.68，哪个大？"}]
    cue = decimal_comparison_note("那 0.07 和 0.068 也一样吗？", prior)
    assert "0.70 > 0.68" in cue and "0.07 > 0.068" in cue
    assert "0.07 < 0.08" in decimal_comparison_note("那 0.07 和 0.08 也一样吗？", prior)
    assert "-1.20 = -1.2" in decimal_comparison_note("Compare -1.20 and -1.2", [], "en")
    assert not decimal_comparison_note("版本 3.5 和 3.7 怎么安装？", prior)
    assert not decimal_comparison_note("1.5 和 3.0% 哪个大？", prior)
    assert "-0.8 < 0.65" in decimal_comparison_note("−0.8 和 0.65 哪个大？", prior)
    assert "-0.8 < 0.65" in decimal_comparison_note("Compare −0.8 and 0.65", [], "en")
    for q in (
        "0.8 and 0.65. Can you help me compare them without a quiz?",
        "Which is larger, 0.8 or 0.65?",
    ):
        assert "0.8 > 0.65" in decimal_comparison_note(q, [], "en")
    fine = decimal_comparison_note(
        "What about 0.08 and 0.065, does the same idea work?", prior, "en"
    )
    assert "0.080 is 80 thousandths" in fine and "0.065 is 65 thousandths" in fine
    assert "hundredths" not in fine
    assert "-0.080 是 -80 个千分之一" in decimal_comparison_note("−0.08 和 0.065 哪个大？", prior)
    assert "0.80 is 80 hundredths" in decimal_comparison_note("Compare 0.8 and 0.65.", prior, "en")
    for expression in (
        "0.2 和 0.65×0.1 哪个大？",
        "Compare 0.2 and 0.65.1",
        "0.2 和 0.65小时哪个大？",
        "比较0.2和0.65万元",
        "Which is larger, 0.8 or 0.65 times two?",
        "0.2 和 0.65 × 0.1 哪个大？",
        "0.2 和 0.65² 哪个小？",
        "0.2 和 0.65 的平方谁大？",
        "0.2 和 0.65 米哪个大？",
        "0.2 和 0.65% 比较",
        "0.2 和 0.65 ＋ 1 哪个大？",
        "负0.8 和 0.65 哪个大？",
        "Compare 0.2 and 0.65 kg",
        "Compare 0.2 / 0.3 and 0.65",
        "Compare − 0.8 and 0.65",
        "Is 1.2 and 0.65 × 0.2 bigger?",
    ):
        assert not decimal_comparison_note(expression, prior), expression


@pytest.mark.parametrize(
    ("query", "scope"),
    [
        ("我只核对这一步。", "hint"),
        ("只核对我这一步，移项对吗？", "hint"),
        ("Just check my step, please.", "hint"),
        ("Please compare them without a quiz.", "explain_only"),
        ("Explain without asking me questions.", "explain_only"),
        ("这道题最多两句话。", "brief"),
        ("Please use at most two sentences.", "brief"),
    ],
)
def test_limited_chat_does_not_remount_a_blocking_question(query, scope):
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from deeptutor.core.context import UnifiedContext
    from deeptutor.services.cognition.response_scope import reply_scope

    assert reply_scope(query) == scope
    pipeline = AgenticChatPipeline(language="zh")
    context = UnifiedContext(
        session_id="limited_chat",
        user_message=query,
        enabled_tools=["ask_user", "web_search"],
        metadata={"reply_scope": scope},
    )
    quiet = pipeline._compose_enabled_tools(context)
    assert "ask_user" not in quiet
    context.metadata.clear()
    regular = pipeline._compose_enabled_tools(context)
    assert "ask_user" in regular
    assert quiet == [name for name in regular if name != "ask_user"]


def test_inequality_hints_distinguish_directions_from_endpoint_inclusion() -> None:
    from deeptutor.services.practice.math_verifier import inequality_hint_note

    for prompt in (
        "−2x ≥ 8，我两边都除以 −2，写成了 x ≥ −4",
        r"提示一下 $4-2y\leq 1$",
        "不等号应不应该转向？",
        "不要用代入法讲不等式",
    ):
        hint = inequality_hint_note(prompt, "zh-CN")
        assert "大小顺序" in hint and "代入" not in hint and "分界点" not in hint
        assert "−4" not in hint
    for prompt in (
        "How do I check my inequality?",
        "3a > -9",
        "2z<=0",
        r"$y\ge 4$",
        "Explain x > 2 without substituting.",
    ):
        hint = inequality_hint_note(prompt, "en")
        assert "relative order" in hint and "boundary" not in hint and "substitution" not in hint
    for prompt in ("能用代入法判断不等号吗", "−2x ≥ 8，代入端点行吗？", "不等式怎么选测试点"):
        hint = inequality_hint_note(prompt, "zh-CN")
        assert "不能判断方向" in hint and "分界点以外" in hint
    for prompt in (
        "Can I plug in 4 to check x > 4?",
        "Can I check my inequality by substitution?",
        "Test point for x ≤ 7?",
    ):
        hint = inequality_hint_note(prompt, "en")
        assert "never direction" in hint and "non-boundary" in hint
    for prompt in ("x = 5", "比较 0.2 与 0.12", "Use <strong> for emphasis.", "点到直线的距离"):
        assert not inequality_hint_note(prompt, "zh")


def test_learner_request_for_derivation_gets_an_explanation_except_when_limited():
    from deeptutor.services.cognition.response_scope import reply_scope

    for q in (
        "公式的推导过程是什么？",
        "能讲解一下反射定律的推导步骤吗？",
        "How do we derive the cosine rule?",
        "Show me the derivation.",
    ):
        assert reply_scope(q) == "explain_only"
    assert reply_scope("怎么推导？只给一个提示") == "hint"
    assert reply_scope("Show me the derivation in two sentences.") == "brief"
    assert reply_scope("How do we derive it? Give me a quick quiz.") != "explain_only"


@pytest.mark.parametrize("key", ["points", "criteria", "rubric", "keywords"])
def test_structured_rubric_points_survive_grade_extraction(key):
    import json

    from deeptutor.services.practice.closed_loop_engine.pedagogy import _extract_entry_rubric_points

    points = ["列出受力方向", "写明合力为零的条件"]
    encoded = json.dumps({key: points}, ensure_ascii=False)
    assert _extract_entry_rubric_points({}, encoded, kp_checklist=["fallback"]) == points
    assert _extract_entry_rubric_points({"rubric_points": ["teacher"]}, encoded) == ["teacher"]
    assert _extract_entry_rubric_points({}, "{2,3}", kp_checklist=["set"]) == ["set"]


def test_last_step_cannot_be_extended_by_the_model():
    from deeptutor.services.session.turns.executor import _apply_pace_meta

    for index in (11, 12):
        meta = {"one_bite_step_index": index}
        _apply_pace_meta(
            meta,
            "one_bite_step",
            {
                "has_more": True,
                "estimated_total": 4,
                "next_label": "下一步",
            },
        )
        assert meta["one_bite_has_more"] is (index < 12)
        assert ("next_bite_label" in meta) is (index < 12)
        assert "one_bite_estimated_total" not in meta


@pytest.mark.parametrize(
    "text", ["请出一道选择题，但不要告诉我答案。", "Quiz me, but don't give me the answer."]
)
def test_hide_the_correct_option_when_quiz_requested(text):
    from deeptutor.services.cognition.response_scope import turn_reply_scope
    from deeptutor.services.practice.closed_loop_engine.pedagogy import classify_learning_intent

    assert turn_reply_scope(text) == "quiz_only"
    assert classify_learning_intent(text) == "concept_explain"
    assert gate(text).suggested_kind == "quick_check"


def test_hint_after_warmup_keeps_the_learners_limit():
    from deeptutor.services.cognition.response_scope import reply_scope
    from deeptutor.services.practice.closed_loop_engine.pedagogy import (
        decide_feynman_one_bite_stage,
    )

    for text in (
        "Can I have a hint?",
        "请只给我一个能让我自己改过来的小提示",
        "只告诉我这一步对不对",
        "只给一步提示",
    ):
        assert reply_scope(text) == "hint"
        decision = decide_feynman_one_bite_stage(
            user_text=text,
            recent_assistant_metas=[{"stage": "feynman_invite"}],
        )
        assert decision.stage == "coach"
    for text in ("新问题，什么是概率？", "New question. How does a magnet work?"):
        decision = decide_feynman_one_bite_stage(
            user_text=text,
            recent_assistant_metas=[{"stage": "feynman_invite"}],
        )
        assert decision.stage != "feynman_diagnose"
    history = [{"role": "user", "content": "Can I have a hint?"}]
    for follow in ("我写的是 x+3=5，对吗？", "I got 5. Is it right?"):
        assert reply_scope(follow, history) == "hint"
    assert reply_scope("New question. Is it right to divide by zero?", history) == ""


def test_hint_and_simplified_chinese_are_explicit_language_requests():
    from deeptutor.core.response_languages import resolve_reply_language

    for text in ("请用中文给我一个提示", "Please reply in Simplified Chinese."):
        assert resolve_reply_language("en", text) == "zh"
        assert resolve_reply_language("en", text, fixed="en") == "en"
        assert resolve_reply_language("en", f'"{text}"') == "en"


@pytest.mark.parametrize(
    ("text", "language", "instruction", "conflict"),
    [
        ("关于氧气和臭氧，给我出一道选择题，但不要告诉我答案。", "zh", "只输出 1 张", "讲解收尾"),
        (
            "Give me a multiple-choice question about rainfall, but don't reveal the answer.",
            "en",
            "Return only one",
            "at the end of your explanation",
        ),
    ],
)
def test_quiz_only_card_does_not_request_a_lecture(text, language, instruction, conflict):
    from deeptutor.services.cognition.microcard_gating import build_microcards_runtime_hint

    decision = gate(text)
    hint = build_microcards_runtime_hint(language, decision)
    assert decision.enabled and decision.quiz_only
    assert instruction in hint and conflict not in hint
    assert "lucern-card" in hint and "feedback" in hint
    assert not gate("Explain photosynthesis and give me a quiz question.").quiz_only


@pytest.mark.parametrize(
    "prompt",
    [
        "I feel stupid asking this. Can I have a hint?",
        "I feel really dumb asking.",
        "我怕问这个显得很笨，给我一点提示。",
    ],
)
def test_self_doubt_with_an_explicit_hint_request(prompt):
    assert detect_affective_state(prompt) == "shame_or_self_doubt"


def test_plain_comparison_does_not_require_hunting_for_an_unattached_book():
    from deeptutor.services.cognition.explanation_router import _select_prompt_block

    assert is_plain_talk_request(
        "Explain mass and weight in simple English, then give me a quick quiz."
    )
    for key in ("explain", "distinguish", "misconception", "why_invent", "lookup"):
        for plain in (True, False):
            en = _select_prompt_block(key, "en", plain_talk=plain)
            zh = _select_prompt_block(key, "zh", plain_talk=plain)
            assert "[p.N] when grounded" in en, en
            assert any(term in zh for term in ("有教材依据", "引用教材结论时", "有据再附")), zh
    assert "[p.N]" in _select_prompt_block("strict_textbook", "en")


def test_hint_appendix_boundaries_preserve_math_and_code() -> None:
    from deeptutor.services.cognition.response_scope import HintBodyStream

    def render(pieces):
        gate = HintBodyStream("Please give one hint.")
        seen = []
        for piece in pieces:
            seen.append(gate.feed(piece, seen))
        return ("".join(seen) + gate.feed("", seen, final=True)).strip()

    body = "Compare -2 < 0 with the sign of the divisor."
    for tag in ("<details>", "<DETAILS open>"):
        text = body + "\r\n  " + tag + "\n<summary>Answer</summary>extra</details>second draft"
        for i in range(len(text) + 1):
            assert render([text[:i], text[i:]]) == body
        assert render(list(text)) == body
    for text in (
        body,
        "x <",
        "Use `<details>` once.",
        "Example:\n```html\n<details>text</details>\n```",
    ):
        assert render(list(text)) == text


@pytest.mark.parametrize(
    "language,prompt,goal",
    [
        ("en", "I changed it. Is this right?", "verdict"),
        ("zh", "我把等号补上了，这样对吗？", "判断"),
        ("zh", "我怕问这个显得很笨。为什么要通分？", "一个直观理由"),
        ("en", "I feel stupid asking. Why does a shadow get shorter?", "intuitive reason"),
        ("zh", "我卡在化简这一步，只给一点提示。", "值得检查"),
        ("en", "I'm lost. Can you give me a hint?", "worth checking"),
    ],
)
def test_each_hint_selects_a_single_job(language, prompt, goal):
    from deeptutor.services.cognition.response_scope import single_hint_goal

    instruction = single_hint_goal(prompt, language, self_doubt=True)
    assert goal in instruction
    assert not any(word in instruction for word in ("stupid", "笨", "feynman_invite"))
    if goal in ("verdict", "判断"):
        assert "why" not in instruction and "提示" not in instruction


def test_negative_scale_and_order_are_different_facts():
    from deeptutor.services.practice.math_verifier import inequality_hint_note

    en = inequality_hint_note("Why does dividing by -2 turn my inequality around?", "en")
    zh = inequality_hint_note("不等式为什么要换方向？提示就好。", "zh")
    assert "magnitude preserves" in en and "minus sign" in en
    assert "绝对值" in zh and "负号" in zh
    assert not any(word in en + zh for word in ("plug", "example", "代入", "取值"))


def test_short_follow_up_with_a_longer_chinese_correction():
    from deeptutor.services.cognition.response_scope import reply_scope

    history = [{"role": "user", "content": "面积也加倍了吗？只给我一点提示。"}]
    correction = "我把半径平方也算上了，面积应该是原来的四倍，对吗？"
    assert reply_scope(correction, history) == "hint"
    assert not reply_scope("换个问题。地球是行星，对吗？", history)
    assert not reply_scope("我想换个话题。", history)


def test_fraction_check_uses_student_signs_and_direction_no_assistant_claims():
    from deeptutor.services.practice.signed_step import division_review

    history = [
        {"role": "user", "content": "我解 −2x ≥ 8，把两边除以 −2 后写成了 x ≥ −4。只给提示。"},
        {"role": "assistant", "content": "8 ÷ 2 得到 −4。"},
    ]
    note = division_review("我把符号改成 x ≤ −4 了，这样对吗？", history, "zh")
    assert "正确" in note and "8 ÷ (-2) = -4" in note
    assert "方向" in division_review("我还是写 x ≥ -4，对吗？", history, "zh")
    assert "除数" in division_review("我写 x ≤ 4，对吗？", history, "zh")
    assert "4" not in division_review("我写 x ≤ 4，对吗？", history, "zh")
    assert not division_review("Is x ≤ -4 right?", history[1:], "en")


@pytest.mark.parametrize("op", [">", "<", "≤", "≥", "="])
def test_step_evidence_varies_operands_not_problem_wording(op):
    from deeptutor.services.practice.signed_step import division_review

    for a in (-11, -3, -1, 1, 2, 7):
        for rhs in (-5, 0, 3):
            original = [{"role": "user", "content": f"I started with {a}y {op} {rhs * a}."}]
            direct = {"≤": "<=", "≥": ">="}.get(op, op)
            flipped = {">": "<", "<": ">", "≤": ">=", "≥": "<=", "=": "="}[op]
            sign = flipped if a < 0 else direct
            note = division_review(f"I got y {sign} {rhs}. Is it right?", original, "en")
            assert f"{rhs * a} ÷ ({a}) = {rhs}" in note
            assert "still needs" in division_review(
                f"I got y {sign} {rhs + 1}. Is it right?", original, "en"
            )


@pytest.mark.parametrize(
    "source",
    [
        "0x > 4",
        "2 + 3x > 6",
        "7 - 3x > 6",
        "2x > 3y",
        "a -3x > 6",
        "3x > 6 kg",
        "3x > 6米",
        "3x > 6 + 5",
        "7 < 3x > 6",
        "2y > 4",
        "2x > 4 and 3x > 6",
        "2x > 4.2e3",
        "2x = 4",
        "4x² > 8",
        "3x > 6%",
        "1/2x > 6",
    ],
)
def test_no_evidence_for_compound_or_uncertain_sources(source):
    from deeptutor.services.practice.signed_step import division_review

    assert not division_review(
        "I changed it to x > 2. Is it right?", [{"role": "user", "content": source}], "en"
    )


@pytest.mark.parametrize(
    "language,original,revision,expected",
    [
        (
            "zh",
            "我怕被笑，圆半径加倍，面积也加倍？只给我提示。",
            "我改成面积是四倍，这样对吗？",
            (r"写出|提交|作答", r"理解|掌握|学会", r"担忧|情绪|担心"),
        ),
        (
            "en",
            "I feel stupid. My change in position is 80 m. Just a hint.",
            "I changed it to 40 m east. Is this right?",
            (r"written|submitted", r"understand|mastery", r"worr|anxiety|feelings"),
        ),
    ],
)
def test_step_feedback_stays_with_evidence_across_turns(language, original, revision, expected):
    import re

    from deeptutor.services.cognition.pedagogy_policy import detect_affective_state
    from deeptutor.services.cognition.response_scope import single_hint_goal, turn_reply_scope

    history = [{"role": "user", "content": original}]
    assert detect_affective_state(original) == "shame_or_self_doubt"
    assert detect_affective_state(revision) == "none"
    assert turn_reply_scope(revision, history) == "hint"
    instruction = single_hint_goal(revision, language, self_doubt=False)
    assert all(re.search(item, instruction, re.I) for item in expected)
    cue = single_hint_goal(original, language, self_doubt=True)
    # A quoted opening was being copied verbatim across unrelated subjects.
    assert "容易漏看的是" not in cue and "The easy part to miss" not in cue


@pytest.mark.parametrize(
    "previous, current, language, description",
    [
        ("-6z < 30, z < -5", "z > -5.00", "en", "unchanged"),
        ("−2x ≥ 8，我写了 x ≥ −4", "x ≤ −4", "zh", "原来就对"),
        ("2t < 8, t < 8", "t < 4", "en", "same comparison"),
        ("5n >= 35, n ≥ 7", "n >= 7", "zh", "没有变化"),
    ],
)
def test_step_review_attributes_only_observed_changes(previous, current, language, description):
    from deeptutor.services.practice.signed_step import division_review

    history = [
        {"role": "user", "content": previous},
        {"role": "assistant", "content": "Your previous endpoint was 99."},
    ]
    review = division_review(current, history, language)
    assert description in review
    assert "99" not in review
    assert not division_review(current, history[1:], language)


@pytest.mark.parametrize(
    "lang,question",
    [
        (
            "en",
            "I'm exhausted. I turned 3(x−2)=9 into x−2=3. Just check this step. I could use a little encouragement.",
        ),
        ("zh", "我好累，把 5(y+1)=20 化成 y+1=4。只核对我这一步，请给我一点鼓励。"),
    ],
)
def test_encouragement_is_grounded_in_the_written_step(lang, question):
    import re

    from deeptutor.services.cognition.pedagogy_policy import (
        compile_turn_delta,
        detect_affective_state,
    )
    from deeptutor.services.cognition.response_scope import (
        checks_own_step,
        single_hint_goal,
        turn_reply_scope,
    )
    from deeptutor.services.session.turns.executor import _build_turn4_empathy_directive

    assert turn_reply_scope(question) == "hint"
    assert detect_affective_state(question) == "vulnerable_reassurance"
    assert checks_own_step(question)
    signals = [
        compile_turn_delta(language=lang, sincere_affirmation=True),
        _build_turn4_empathy_directive(lang, "vulnerable_reassurance"),
        _build_turn4_empathy_directive(lang, "vulnerable_reassurance", strict_lock=True),
        single_hint_goal(question, lang, self_doubt=False),
    ]
    for cue in signals:
        assert re.search(r"时长|用时|学了多久|duration|time spent|how long", cue, re.I)
        assert re.search(r"写出|作答|提交|步骤|尝试|written|step|attempt", cue, re.I)
        assert not re.search(r"late-night|熬夜高压|早点休息|鼓励休息|encourage rest", cue, re.I)
    assert re.search(r"剧透|spoiler|final answer", signals[2], re.I)


@pytest.mark.parametrize(
    "question,verdict,extra",
    [
        ("只检查我这一步，这样对吗？", "对。两边都除了同一个非零数。", "下一步只要两边同加 2。"),
        (
            "只核对我这一步，请给我一点鼓励。",
            "对，括号内的项保留得很完整。",
            "**接下来**，先移项。",
        ),
        (
            "Please just check this step.",
            "Yes, you kept the bracket intact.",
            "Your move next: solve for y.",
        ),
        (
            "Only verify my step.",
            "The sign should reverse when dividing by a negative.",
            "**Next step:** try subtracting.",
        ),
    ],
)
def test_one_step_verdict_stops_before_an_unrequested_next_move(question, verdict, extra):
    from deeptutor.services.cognition.response_scope import HintBodyStream

    def stream(request, chunks):
        policy = HintBodyStream(request)
        shown = []
        for piece in chunks:
            shown.append(policy.feed(piece, shown))
        return ("".join(shown) + policy.feed("", shown, final=True)).strip()

    text = verdict + "\n\n" + extra
    for index in range(len(text) + 1):
        assert stream(question, (text[:index], text[index:])) == verdict
    assert stream(question, list(text)) == verdict
    assert stream("One hint for the next step?", list(text)) == text
    assert stream(question + " Then give a hint for the next step.", list(text)) == text
    example = verdict + "\n" + chr(96) * 3 + "\n" + extra + "\n" + chr(96) * 3
    assert stream(question, list(example)) == example
    another = verdict + "\n\n" + "Next term in the sequence means a different quantity."
    assert stream(question, list(another)) == another


@pytest.mark.parametrize(
    "language,text,stressed",
    [
        ("zh", "我写成 x+1=5 了。只核对我这一步，请给我一点鼓励。", False),
        ("en", "I got x+1=5. Please just check this step. I could use some encouragement.", False),
        ("zh", "我好累，写成 x+1=5 了。只核对我这一步，请给我一点鼓励。", True),
        (
            "en",
            "I'm exhausted. I got x+1=5. Please just check this step. I could use some encouragement.",
            True,
        ),
    ],
)
def test_single_review_does_not_require_an_example_or_follow_up(language, text, stressed):
    from deeptutor.services.cognition.pedagogy_policy import (
        ContextOverrideSignal,
        TopicMasterySignal,
        compile_interaction_policy,
    )

    def policy(question):
        return compile_interaction_policy(
            context=ContextOverrideSignal(user_text=question, recent_error_or_stuck=True),
            topic_mastery=TopicMasterySignal(level="novice"),
            base_pedagogy="coach",
            language=language,
        )

    normal = policy(
        text.replace("只核对我这一步", "请解释一下这里").replace(
            "just check this step", "explain this step"
        )
    )
    review = policy(text)
    assert (
        normal.require_analogy_with_boundary and "[DELTA: novice]" in normal.prompt_block.turn_delta
    )
    assert review.topic_mastery == normal.topic_mastery
    assert review.enable_spoiler_gate == normal.enable_spoiler_gate
    assert review.sincere_affirmation_active is stressed
    assert not review.append_closing_probe and not review.prefer_worked_example
    assert not review.require_analogy_with_boundary and not review.analogy_bridge_enabled
    assert "[DELTA: novice]" not in review.prompt_block.turn_delta
    assert ("[DELTA: sincere_affirmation]" in review.prompt_block.turn_delta) is stressed
    assert review.prompt_block.snapshot_base == normal.prompt_block.snapshot_base
    assert normal.prompt_block.turn_delta_tokens_est > review.prompt_block.turn_delta_tokens_est


@pytest.mark.parametrize(
    "text,lang,witness,correct",
    [
        ("我把 5(y+1)=20 改写成 y+1=15。只检查这一步。", "zh", "5 × 15 = 75", False),
        ("把 3(x−2)=9 化成 x−2=3。只检查这一步，对吗？", "zh", "3 × 3 = 9", True),
        ("From 7(a + 2) = 28 to a+2=21. Just check this step.", "en", "7 × 21 = 147", False),
        ("From -2(X − 3) = 8 to X-3=-4. Just check this step.", "en", "(-2) × (-4) = 8", True),
        ("我把 4(2a−1)=28 改成 2a−1=24。只给一个提示。", "zh", "4 × 24 = 96", False),
        ("I rewrote −3(2q+1)=18 as 2q+1=21. One hint?", "en", "(-3) × 21 = -63", False),
        ("I turned 6(3b-1)=42 into 3b-1=36.", "en", "6 × 36 = 216", False),
        ("从 −4(2t+1)=28 到 2t+1=−7。只核对这一步。", "zh", "(-4) × (-7) = 28", True),
        ("5(12M-10)=40 -> 12M-10=8. Just check this step.", "en", "5 × 8 = 40", True),
    ],
)
def test_check_a_group_by_reinserting_the_submitted_value(text, lang, witness, correct):
    from deeptutor.services.practice.signed_step import division_review

    evidence = division_review(text, [], lang)
    assert witness in evidence
    # The product check is new work by the tutor. It is not evidence that the
    # learner already checked it or used a particular operation.
    assert ("教师核验" if lang == "zh" else "Tutor check") in evidence
    assert ("不符" in evidence or "mismatch" in evidence) is not correct
    if not correct:
        assert "=4" not in evidence.replace(" ", "")


@pytest.mark.parametrize(
    "text",
    [
        "3(2x-2)=9 to 4x-2=3.",
        "3(2x-2)=9 to x-2=3.",
        "2.3(2x-2)=9 to 2x-2=3.",
        "3(0x-2)=9 to 0x-2=3.",
        "3(2x-2)=9 to 2x-2=3m.",
        "3(2x-2)=9 to 2x-2=3/2.",
        "3(2x-2)=9 to 2x-2=3. Let a=1.",
        "v -3(2x-2)=9 to 2x-2=3.",
        "3(x-2)=9 to x+2=3.",
        "3(x-2)=9 to X-2=3.",
        "3(x-2)=9 to x-2=3/4.",
        "2+3(x-2)=9 to x-2=3.",
        "0(x-2)=0 to x-2=4.",
        "3(x-2)=9 to x-2=3米。",
        "3(x-2)=9 to x-2=3 or x-2=5.",
        "f3(x-2)=9 to x-2=3.",
        "3(x-2)=9 to 2x-2=3.",
        "3(x-2)=9 to x-2=3.5e2.",
        "3(x-2)=9 to x-2=3+1.",
        "3(x-2)=9 to x-2=3=7.",
        "3(x-2)=9 to x-2=3. Also t=2.",
        "3(x-2)=9 to x-2=3.5 times as much.",
        "v -3(x-2)=9 to x-2=-3.",
        "f(t) +3(x-2)=9 to x-2=3.",
        "3(x-2)=9 to x-2=3.14x.",
        "3(x-2)=9 to x-2=3.5 cm.",
        "3(x-2)=9 to x-2=3 × 2.",
    ],
)
def test_no_group_witness_for_ambiguous_or_different_equations(text):
    from deeptutor.services.practice.signed_step import division_review

    assert not division_review(text + " Just check this step.", [], "en")
