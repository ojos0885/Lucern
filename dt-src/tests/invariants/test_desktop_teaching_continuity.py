"""User-controlled brevity and one-step tutoring across the desktop chat entry point."""

import pytest

from deeptutor.services.cognition.response_scope import turn_reply_scope


@pytest.mark.parametrize(
    "first,follow_up,expand,new_question",
    [
        (
            "图上横轴为水平距离，纵轴为高度。斜率表示什么？用两句话说。",
            "那我停下来，脚下这段坡的斜率会变吗？",
            "那如果路是弯的呢？请详细解释。",
            "现在换个问题，介绍概率分布。",
        ),
        (
            "Explain the slope of a hill in two sentences.",
            "What if I stop walking on that hill?",
            "What if the hill is curved? Please explain in detail.",
            "Give me a quiz about slopes.",
        ),
    ],
)
def test_follow_up_can_stay_brief_without_locking_the_student_in(
    first, follow_up, expand, new_question
):
    history = [{"role": "user", "content": first}, {"role": "assistant", "content": "…"}]
    assert turn_reply_scope(first) == "brief"
    assert turn_reply_scope(follow_up, history) == "brief"
    assert turn_reply_scope(expand, history) != "brief"
    assert turn_reply_scope(new_question, history) != "brief"
    assert turn_reply_scope("Just one hint, please.", history) == "hint"


def test_one_off_output_requests_do_not_leak_into_follow_ups():
    previous = [{"role": "user", "content": "只给数字，五乘六是多少？"}]
    assert turn_reply_scope("那为什么要用乘法？", previous) != "brief"
    previous = [{"role": "user", "content": "I need a short counterexample."}]
    assert turn_reply_scope("What if the inputs are positive?", previous) != "brief"


@pytest.mark.parametrize(
    "text",
    [
        "我写成了 x > −5。只给我一句提示，不给答案。",
        "请提示一句。",
        "只给我一句小提示。",
        "不给答案，怎么开始？",
        "One short hint, please.",
    ],
)
def test_short_hint_cues_do_not_open_the_solution_or_a_quiz(text):
    assert turn_reply_scope(text) == "hint"


@pytest.mark.parametrize(
    "text",
    ["请不要给我一句提示，直接给答案。", "不要提示一句就结束。", "为什么不给答案？直接解答。"],
)
def test_hint_cues_do_not_override_an_explicit_solution_request(text):
    assert turn_reply_scope(text) != "hint"


@pytest.mark.parametrize(
    "first,follow_up,lang,expected",
    [
        ("用两句话解释斜率。", "那我停下来呢？", "zh", "2 句"),
        ("Explain in one sentence.", "What if it rains?", "en", "1 sentence"),
        ("最多3句。", "那为什么呢？", "zh", "3 句"),
        ("Use at most three sentences.", "Then what if it stops?", "en", "3 sentences"),
    ],
)
def test_brief_followup_receives_the_actual_budget(first, follow_up, lang, expected):
    from deeptutor.services.cognition.response_scope import brief_reply_goal

    history = [{"role": "user", "content": first}, {"role": "assistant", "content": "…"}]
    assert turn_reply_scope(follow_up, history) == "brief"
    assert expected in brief_reply_goal(first, [], lang)
    assert expected in brief_reply_goal(follow_up, history, lang)
    assert "1 句" in brief_reply_goal("只用一句话", history, "zh")
    assert expected not in brief_reply_goal("Give me a short counterexample.", history, lang)


def test_padded_decimal_in_an_everyday_example_is_attributed_to_the_correct_operand():
    from deeptutor.services.practice.math_verifier import decimal_comparison_note

    note = decimal_comparison_note("0.4 为什么比 0.35 大？只用一个生活例子。", [])
    assert "0.4 写成 0.40" in note and "生活例子" in note
    note = decimal_comparison_note("Compare 0.68 and 0.7 in a real-life example.", [], "en")
    assert "0.7 as 0.70" in note and "example" in note
    assert not decimal_comparison_note("Compare 0.68 and 0.7 in feet.", [], "en")
