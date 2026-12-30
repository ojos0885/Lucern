"""A review ends at the submitted line, including when replies are streamed or replayed."""

import pytest

from deeptutor.services.cognition.response_scope import reply_scope
from deeptutor.services.practice.tutor_guard import (
    StreamingSpoilerGate,
    detect_runtime_answer_leakage,
    finalize_turn_tutor_guard,
    get_turn_guard,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prompt", "feedback", "extra"),
    [
        (
            "我已经改成 y+1=4 了，只检查这一步。",
            "你写的 $y+1=4$ 没问题。",
            "然后两边同时减去 1。",
        ),
        (
            "5(y+1)=20，我写成 y+1=15，只检查这一步。",
            "这里不对。",
            "下一步两边都除以 5，再减去 1。",
        ),
        (
            "只核对这一步：我把 6(a−2)=42 写成 a−2=7。先别出题。",
            "你写的 $a-2=7$ 没问题。",
            "再来一道类似题：解 $3(x-4)=12$。",
        ),
        (
            "解 2x+7=19，给点提示呗，先别出题。",
            "先想想怎样抵消左边的 7。",
            "接下来试一题：$4x+1=9$。",
        ),
        (
            "为什么两边可以同时减 7？先别出题。",
            "两边减去同一个数，等式仍然成立。",
            "再练一道：$3x+7=22$。",
        ),
        (
            "Just check my step: 2(x+3)=10 became x+3=5.",
            "That step is correct.",
            " Now subtract 3 from both sides.",
        ),
        (
            "Check just this step, no quiz. I wrote x+3=5.",
            "Correct.",
            " Try this one: $3(x+4)=21$.",
        ),
    ],
)
async def test_stop_at_requested_feedback_in_stream_and_history(tmp_path, prompt, feedback, extra):
    options = dict(
        user_prompt=prompt,
        requested_step=reply_scope(prompt) == "hint",
        language="en" if prompt.isascii() else "zh",
        guidance_policy="guided_flexible",
    )
    reply = feedback + extra
    for size in (1, 3, len(reply)):
        gate = StreamingSpoilerGate(**options)
        visible = "".join(gate.feed(reply[i : i + size]) for i in range(0, len(reply), size))
        visible += gate.flush()
        assert gate.full_text == reply
        assert visible == feedback
        assert gate.tripped and gate.trip_offset == len(feedback)

    # An independent replay should agree even without a streaming offset.
    path = tmp_path / "chat.db"
    result = await finalize_turn_tutor_guard(
        path,
        turn_id="correction",
        session_id="guided",
        assistant_message_id=3,
        assistant_answer=reply,
        pedagogy_mode="coach",
        is_first_turn=False,
        ref_sol={},
        allow_llm_judge=False,
        **options,
    )
    restored = get_turn_guard(path, "correction")
    assert restored
    for audit in (result, restored):
        assert audit["leaked"] and audit["leak_fold_char_offset"] == len(feedback)
        assert not audit.get("followup_question")


@pytest.mark.parametrize(
    ("prompt", "reply"),
    [
        ("刚才我改成了 y+1=4。只检查这一步。", "你写的 $y+1=4$ 没问题。"),
        (
            "我算出 12 N / 3 kg = 4，单位还没写。只核对这一步。",
            "算式 $12/3=4$ 没问题，单位还要补上。",
        ),
        ("只检查这一步，我两边都除以 5。", "两边同时除以非零数 5 是可以的。"),
        ("先别出题，只给我一个提示。", "先想想怎样抵消左边的 7。"),
        ("只检查这一步，先别出题。", "不用再做一道题，先核对两边的符号。"),
        ("先检查我这一步，然后给我下一步提示。", "下一步两边都除以 5。"),
        ("先给我提示，然后出一道小测。", "再练一道：试着找出一个反例。"),
        (
            r"只给一点提示，求 $\lim_{x\to0}\frac{1-\cos x}{x^2}$。",
            r"先看 $\lim_{x\to0}\frac{1-\cos x}{x^2}$ 的分子在零点的阶数。",
        ),
    ],
)
def test_legal_feedback_keeps_the_expression_and_requested_scope(prompt, reply):
    options = dict(user_prompt=prompt, requested_step=True, guidance_policy="guided_flexible")
    assert not detect_runtime_answer_leakage(reply, **options)["leaked"]
    gate = StreamingSpoilerGate(**options)
    assert "".join(gate.feed(c) for c in reply) + gate.flush() == reply
    assert not gate.tripped


@pytest.mark.parametrize(
    ("prompt", "reply", "hidden"),
    [
        ("我算到 $v=30/6=$，别直接告诉我，提示一下呗。", r"先看单位，$v=5\,\mathrm{m/s}$。", "5"),
        (
            "我列式 12 N / 3 kg = 4，只核对这一步的单位。",
            r"数值对。加速度是 $8\,\mathrm{m/s^2}$。",
            "8",
        ),
        (
            r"只给一点提示，求 $\lim_{x\to0}\frac{1-\cos x}{x^2}$。",
            r"先看 $\lim_{x\to0}\frac{1-\cos x}{x^2}=\frac12$。",
            r"\frac12",
        ),
    ],
)
def test_units_and_repeated_stems_cannot_hide_an_answer(prompt, reply, hidden):
    gate = StreamingSpoilerGate(
        user_prompt=prompt, requested_step=True, guidance_policy="guided_flexible"
    )
    visible = "".join(gate.feed(c) for c in reply) + gate.flush()
    assert gate.tripped and hidden not in visible


@pytest.mark.parametrize("answer", ["", "5"])
def test_declining_a_quiz_does_not_unlock_an_earlier_result(answer):
    options = dict(
        user_prompt="3x+7=22，提示一下，先别出题。",
        requested_step=True,
        guidance_policy="guided_flexible",
    )
    reply = "先移项。最终答案是 $x=5$。再来一道题：$2x+1=9$。"
    gate = StreamingSpoilerGate(**options)
    visible = "".join(gate.feed(c, expected_answer=answer) for c in reply)
    visible += gate.flush(expected_answer=answer)
    assert gate.tripped and "5" not in visible
    audit = detect_runtime_answer_leakage(reply, expected_answer=answer, **options)
    assert audit["leaked"] and "5" not in reply[: audit["leak_fold_char_offset"]]


def test_a_long_unsolicited_exercise_is_not_streamed_before_its_final_period():
    prompt = "只解释原因，先别出题。"
    reply = "两边减去同一个数，等式仍然成立。"
    extra = "再练一道：" + "请沿用刚才的思路，" * 12 + "$3x+7=22$。"
    gate = StreamingSpoilerGate(user_prompt=prompt, guidance_policy="guided_flexible")
    assert "".join(gate.feed(c) for c in reply + extra) + gate.flush() == reply
