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


@pytest.mark.parametrize(
    ("prompt", "feedback", "continuation"),
    [
        ("只核对这一步。", "括号里的项保留对了", "；后面只需要两边除以 7。"),
        ("只帮我检查这一步。", "这步加错了。", "接下来，你可以先移项。"),
        ("请只核对这一步。", "乘回去结果与原式相符。", "下一步需要解出未知数。"),
        ("请只核对这一步。", "你这步写对了", "，接下来继续解出未知数。"),
        ("只检查这一步。", "你这步没问题。", "下一步只要两边同加 2。"),
        ("只检查这一步。", "你这步没问题。", "接下来，除去系数。"),
        ("只检查这一步。", "你这步没问题。", "下一步请把两边都除以 4。"),
        ("只检查这一步。", "你这步没问题。", "然后从两边同时减去 2。"),
        ("只检查这一步。", "你这步没问题。", "接下来两边各减 1。"),
        ("只检查这一步。", "你这步没问题。", "再展开括号。"),
        ("只检查这一步。", "你这步没问题。", "**下一步**：把两端都乘以 $-1$。"),
        ("只检查这一步。", "你这步没问题。", "接下来：把 $x$ 的系数化为 1。"),
        ("只检查这一步。", "你这步没问题。", "接下来可以把常数项移到右边。"),
        ("只检查这一步。", "你这步没问题。", "接下来先把 2x 移到左边。"),
        ("只检查这一步。", "你这步没问题。", "然后两边同除以 2。"),
        ("只检查这一步。", "你这步没问题。", "接下来合并同类项。"),
        ("只检查这一步。", "你这步没问题。", "下一步，解出 $x$。"),
        ("只检查这一步。", "你这步没问题。", "下一步，求出 $x$。"),
        ("Just check this step.", "You're right.", " Now you can divide both sides by 3."),
        ("Only check my step.", "Your sign is correct", "; then you can solve for it."),
        ("Only check my step.", "That is correct.", " Your next step is to subtract 5."),
        ("Just check this step.", "That step is correct.", " **Next:** divide by 2."),
        ("只给一个提示，别出题。", "先观察系数。", "下面再做个小练习：$x+5=10$。"),
        ("只给一个提示，别出题。", "先观察系数。", "现在，来一道小测：$x+5=10$。"),
        ("先别出题。", "先观察系数。", "**随堂小测**：解方程 $x+5=10$。"),
        (
            "No quiz, one hint please.",
            "First check the sign.",
            " Now try a similar problem: $x+5=10$.",
        ),
        ("No quiz, one hint please.", "First check the sign.", " Practice: $x+5=10$."),
        *[
            ("我已经改成 y+1=4 了，只检查这一步。", "你写的 $y+1=4$ 没问题" + mark, suffix)
            for mark, suffix in [
                ("", "，然后两边同时减去 1。"),
                ("", "；下一步两边减去 1。"),
                ("。", "下一步：两边  同时减去 1。"),
                ("。", "**下一步**：两边同时减去 1。"),
                ("。", "**下一步：** 两边同时减去 1。"),
                ("。\n", "2. 接下来两边都减去 1。"),
                ("。", "继续：两边都减去 1。"),
                ("。", "下一步，先把 1 移到右边。"),
                ("。", "再把 1 移到右边。"),
                ("", "，再来一道题：解 $3x+2=8$。"),
                ("。", "来一道练习：$w+5=7$。"),
            ]
        ],
        (
            "只讲为什么，先别出题。",
            "因为两边同除一个非零数，等式仍成立。",
            "**小测**：解 $3x=15$。",
        ),
        ("先给一个提示，先别出题。", "先观察系数", "，试一道同类题：$x+5=10$。"),
        (
            "Just check this step. I got y+1=4.",
            "Your step is correct",
            ", now subtract 1 from each side.",
        ),
        ("Just check this step. I got y+1=4.", "Your step is correct.", " **Next**: subtract 1."),
        (
            "Explain why. No quiz.",
            "Equality is preserved by adding the same amount.\n",
            "**Quick check**: solve $3x=12$.",
        ),
    ],
)
def test_review_boundary_is_independent_of_markdown_and_clause_separators(
    prompt, feedback, continuation
):
    options = dict(
        user_prompt=prompt,
        requested_step=reply_scope(prompt) == "hint",
        language="en" if prompt.isascii() else "zh",
        guidance_policy="guided_flexible",
    )
    text = feedback + continuation
    for size in (1, 5, len(text)):
        gate = StreamingSpoilerGate(**options)
        visible = (
            "".join(gate.feed(text[i : i + size]) for i in range(0, len(text), size)) + gate.flush()
        )
        assert visible == feedback
        assert gate.trip_offset == len(feedback)
    decision = detect_runtime_answer_leakage(text, **options)
    assert decision["leaked"] and decision["leak_fold_char_offset"] == len(feedback)


@pytest.mark.parametrize(
    ("prompt", "reply"),
    [
        ("只检查这一步。", "没问题，接下来的定义包含两个条件。"),
        ("只检查这一步。", "没问题，下一步不用继续算。"),
        ("只检查这一步。", "你写的“然后两边同除以 3”这一步没问题。"),
        ("只检查这一步。", "你的等式没问题，再加上单位就可以了。"),
        ("只检查这一步。", "先别再化简，把符号核对好。"),
        ("只检查这一步。", "你的次序正确。现在不用移项。"),
        ("Just check this step.", "Yes. The next term is 2.5 times the first."),
        ("Just check this step and units.", "Your step is correct, now add the units."),
        ("Just check this step.", "That step is correct. Next, check your signs."),
        ("Just check this step.", "Your line says \x60x; then add 2\x60."),
        ("只检查这一步。", "你写的 \x60x, then add 2\x60 没有问题。"),
        ("只检查这一步，先别出题。", "你现在不用做下一道题。"),
        ("先别出题。", "先别急着做一道练习，看看定义。"),
        ("只检查这一步。", "1. 你这一步写得对。"),
        ("只检查这一步。", "1. $y+1=4$ 这一步没有问题。"),
        ("只检查这一步。", "你这步写得对。\n2. 你的符号也写对了。"),
        ("Just check this step.", "1. Your step is correct."),
        ("只检查这一步，我两边都除以 5。", "你写得对，等式两边同时除以非零数是可行的。"),
        ("只检查这一步。", "这里没问题。下一步不用做，先核对题设。"),
        ("只检查这一步。", "例如 \x60x, then add 2\x60。"),
        ("只检查这一步。我把分子和分母同时除以 3 了。", "你说的“然后两边除以 3”需要满足非零条件。"),
        ("先别出题，告诉我为什么。", "不用做下一道练习，两边加上相同的数就保持相等。"),
        ("只检查这一步，得到 $x+1=2.5$ 对吗？", "你写的 $x+1=2.5$ 是对的。"),
        ("先检查这一步，然后只给我一句提示。", "这一步正确，然后两边同时减去 1。"),
    ],
)
def test_scope_guard_keeps_feedback_negations_and_requested_followups(prompt, reply):
    options = dict(
        user_prompt=prompt,
        requested_step=reply_scope(prompt) == "hint",
        guidance_policy="guided_flexible",
    )
    gate = StreamingSpoilerGate(**options)
    assert "".join(gate.feed(c) for c in reply) + gate.flush() == reply
    assert not detect_runtime_answer_leakage(reply, **options)["leaked"]


@pytest.mark.parametrize(
    "reply", ["1.", "1. ", "1. 5。", "1. $x=5$。", "1. 再来一道题：解 $y+1=5$。"]
)
def test_numbered_feedback_does_not_release_numeric_answers_or_quizzes(reply):
    options = dict(
        user_prompt="只检查这一步。先别出题。",
        requested_step=True,
        guidance_policy="guided_flexible",
    )
    for hold in (0, 80):
        gate = StreamingSpoilerGate(**options, hold_chars=hold)
        assert "".join(gate.feed(c) for c in reply) + gate.flush() == ""
    assert detect_runtime_answer_leakage(reply, **options)["leaked"]


@pytest.mark.parametrize(
    ("given", "echo"),
    [
        ("0.5", r"\tfrac12"),
        (r"\dfrac12", r"\frac{2}{4}"),
        ("1/2", r"\frac{1}{2}"),
        ("0.50", "1/2"),
        ("-0.5", r"\dfrac{1}{-2}"),
        ("0.5", r"-\dfrac{-1}{2}"),
        ("0.5", r"dfrac12"),
        ("0.5", "\tfrac12"),
        ("2", r"\frac{6}{3}=2"),
        ("2+", "2+"),
        ("2+3", "2+3"),
        ("2x", "2x"),
    ],
)
def test_review_does_not_hide_the_same_value_in_another_notation(given, echo):
    prompt = f"我写了 $x+1={given}$，只核对这一步。"
    reply = f"你写的 $x+1={echo}$ 要再核对。"
    options = dict(user_prompt=prompt, guidance_policy="guided_flexible", requested_step=True)
    gate = StreamingSpoilerGate(**options)
    assert "".join(gate.feed(c) for c in reply) + gate.flush() == reply
    assert not detect_runtime_answer_leakage(reply, **options)["leaked"]


@pytest.mark.parametrize("lhs", ["x+1", "2x+4", "-x+3", "2x"])
@pytest.mark.parametrize(
    ("given", "replacement"),
    [
        ("", "3"),
        ("?", "3"),
        ("...", "3"),
        ("2+", "2"),
        ("2+3", "5"),
        ("2", "2+5"),
        ("2", "2=4"),
        (r"\frac1", r"\frac12"),
        (r"\frac{1}{", r"\dfrac12"),
        (r"\frac12", r"\frac13"),
        ("1/2", r"\tfrac13"),
        ("0.5", r"tfrac13"),
        ("0.5", "\frac13"),
        ("0.5", r"\sqrt2"),
        ("2", r"\frac{6}{3}=3"),
    ],
)
def test_checking_a_partial_line_must_not_complete_or_replace_it(lhs, given, replacement):
    prompt = f"我写了 ${lhs}={given}$，只核对这一步。"
    feedback = "你先看等号右边。"
    reply = feedback + f"你这里写成 ${lhs}={replacement}$。"
    options = dict(user_prompt=prompt, guidance_policy="guided_flexible", requested_step=True)
    for size in [1, 5, len(reply)]:
        gate = StreamingSpoilerGate(**options)
        out = (
            "".join(gate.feed(reply[i : i + size]) for i in range(0, len(reply), size))
            + gate.flush()
        )
        assert out == feedback
    audit = detect_runtime_answer_leakage(reply, **options)
    assert audit["leaked"] and audit["leak_fold_char_offset"] == len(feedback)


@pytest.mark.parametrize(
    "later",
    [
        "最后 $x=5$。",
        "因此 $x=5$。",
        "最终答案是 5。",
        "解得 $x=5$。",
        "结果是 5。",
        "$x=5$。",
        "再试一道题：$x+1=8$。",
    ],
)
def test_a_later_answer_must_not_move_the_fold_beyond_a_correction(later):
    options = dict(
        user_prompt="我写了 $x+1=3$。只检查这一步。",
        guidance_policy="guided_flexible",
        requested_step=True,
    )
    for feedback in [
        "你先检查右边。",
        "你保留了左边的变量和常数项，这一点没有问题，可以再仔细看一下等号右边。",
    ]:
        correction = "这一步应写成 $x+1=6$，再看看自己刚才是怎样做的。"
        reply = feedback + correction + later
        gate = StreamingSpoilerGate(**options)
        assert "".join(gate.feed(c) for c in reply) + gate.flush() == feedback
        audit = detect_runtime_answer_leakage(reply, **options)
        assert audit["leaked"] and audit["leak_fold_char_offset"] == len(feedback)
        reverse = feedback + later + correction
        audit = detect_runtime_answer_leakage(reverse, **options)
        assert audit["leaked"] and audit["leak_fold_char_offset"] <= len(feedback)


@pytest.mark.parametrize(
    ("given", "echo", "same"),
    [
        ("1/2", r"1\div2", True),
        ("0.5", ".5", True),
        ("2", "(2)", True),
        ("2", r"\left(2\right)", True),
        ("2", "2 kg", True),
        ("2", "2.0 kg", True),
        ("3", "√9", False),
        ("3", "(2)", False),
        ("3", r"\left(2\right)", False),
        ("3", "（2）", False),
        ("3", ".5", False),
        ("", "π", False),
        ("", r"\pi", False),
        ("", "−√2", False),
        ("2", "2 x", False),
        ("2", "2 y", False),
        ("2", "2²", False),
        ("2", r"2\times3", False),
        ("2", r"2\cdot3", False),
        ("2", "2(3)", False),
        ("2", "2π", False),
        ("2", "2:3", False),
        ("2", "2.0/0", False),
        ("2", "(2)+1", False),
        ("2", "2-3", False),
    ],
)
def test_equivalent_step_operands_must_reach_the_end_of_the_token(given, echo, same):
    prompt = f"我写了 $x+1={given}$。只检查这一步。"
    reply = f"你写的 $x+1={echo}$ 要再核对。"
    options = dict(user_prompt=prompt, guidance_policy="guided_flexible", requested_step=True)
    gate = StreamingSpoilerGate(**options)
    actual = "".join(gate.feed(char) for char in reply) + gate.flush()
    assert actual == (reply if same else "")
    assert detect_runtime_answer_leakage(reply, **options)["leaked"] is not same
