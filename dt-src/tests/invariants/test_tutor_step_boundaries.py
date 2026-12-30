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


@pytest.mark.parametrize(
    "reply",
    [
        "你写得没错，所以x=5。",
        "你写得没错，所以x=.5。",
        "你写得没错，所以.5=x。",
        "你这里x=5。",
        "你写得对，它的值是 5。",
        "你写得对，最后是 5。",
        "没错，应得 $x=\\tfrac12$。",
        "没错，应得 $x=dfrac12$。",
        "没错，应得 $x=tfrac12$。",
        "没错，x的值为5。",
        "这里没错，那么 $5=x$。",
        "你算得没错。$5=x$。",
        "你这一步是对的，结果 5。",
        "你算的对，$x = -\\tfrac12$。",
        "你写的没错，选 C。",
        "前面没错，答案 $5$。",
        "你写得对，所以 $x$ 是 $-5$。",
        "可以的，$x=\\sqrt2$。",
        "没错，$x = sqrt2$。",
        "你的思路对，因此 $-5=x$。",
        "你的思路对，因此 $\\dfrac{1}{2}=x$。",
        "正确，\\(\\frac12 = x\\)。",
        "没错，你得到的结果是 $5$。",
        "你的思路对，答案就是 5。",
        "你的思路对，$5 = x$。",
        "你写得对，$x=\\frac12$。",
        "没错，所以 x 的值等于 5。",
        "你的思路对，可以得到 $x$ 等于 $5$。",
        "没错，解是 $5$。",
        "对，$x\\approx 5$。",
        "你看，最终是 5。",
        "你的思路对，$x = ±2$。",
        "正确，$x = \\pm2$。",
        "你的思路对，所以x_1=2。",
        "你算得对，x₁=5。",
        "对，你可以选 C。",
        "没错，应该选 C。",
        "你的思路对，所以x=π。",
        "你的思路对，所以x=\\pi。",
        "你算得对，x=三。",
        "Correct, x is 5.",
        "Correct, x equals 5.",
        "Your sign is correct, so $5=x$.",
        "Your step is correct. The result is 5.",
        "You're right. Choose C.",
        "Right, the answer is $-5$.",
        "Right, the value of x is 5.",
        "You're right, $x = \\tfrac12$.",
    ],
)
def test_numeric_conclusion_cannot_follow_a_valid_step_check(reply):
    prompt = (
        "Just check my step. I got $2x+3=13$."
        if reply.isascii()
        else "我写到 $2x+3=13$。只检查这一步。"
    )
    options = dict(
        user_prompt=prompt,
        requested_step=True,
        guidance_policy="guided_flexible",
        language="en" if reply.isascii() else "zh",
    )
    decision = detect_runtime_answer_leakage(reply, **options)
    assert decision["leaked"]
    prefix = reply[: decision["leak_fold_char_offset"]]
    assert prefix.strip() in ("", "你算得没错。", "You're right.", "Your step is correct.")
    for length in (1, len(reply)):
        gate = StreamingSpoilerGate(**options)
        out = (
            "".join(gate.feed(reply[i : i + length]) for i in range(0, len(reply), length))
            + gate.flush()
        )
        assert out.strip() == prefix.strip()


@pytest.mark.parametrize(
    "reply",
    [
        "你写得对，x+1=5 是中间的一步。",
        "括号没问题，下一步不用做。",
        "你的等式 $x + y = 5$ 没问题。",
        "你写的 $2x=10$ 是对的。",
        "你写的 $2 x = 10$ 是对的。",
        "你写的 $2 \\times x = 10$ 是对的。",
        "你写的 $x - y=5$ 没问题。",
        "你写的 $5=x+1$ 是对的。",
        "你写的 $5 = x - 1$ 是对的。",
        "你写的 $5 = x^2$ 是对的。",
        "你写的 $-5=2x$ 是对的。",
        "你写的 $3x+5=x$ 没问题。",
        "你这一步算对了，左边是 $2x$。",
        "你写的 $2(x+1)=4$ 没问题。",
        "你没有选错方法。",
        "你先选一个合适的量。",
        "你先检查符号，尤其是减号。",
        "你的结果 5 倍于原来的式子，需要检查。",
        "你这里的系数是 5。",
        "你这一步选 C 作为待定常数没有问题。",
        "你这一步是对的，下一步不用求出 $x$。",
        "你这一步是对的，结果还需要检查单位。",
        "你的方向正确，先判断 $x\\to0$ 时分子与分母各自的极限。",
        "Your step is correct. Check your signs.",
        "You can choose a different method.",
        "Yes. The next term is 2.5 times the first.",
        "Yes, your equation $x + y = 5$ is right.",
        "You wrote $2x=10$. That intermediate step is right.",
        "Your line $5=x-1$ is correct.",
        "Your line $2 x=10$ is correct.",
        "Your line $5 = x^2$ is correct.",
        "你最后一步暂时不用算。",
        "最后一步先不要做。",
        "你写的答案一开始就缺了单位。",
        "你选 C 作为待定常数是对的。",
        "你选 c 作为待定常数是对的。",
        "你最后一句不够清楚。",
        "先写出最后一行，不用求解。",
        "你得到的结果一定要带上单位。",
        "你的计算结果一共需要保留两位小数。",
        "先考虑答案有几个。",
        "记住最后一步要检查单位。",
        "你这一步里 $x$ 是一个未知数。",
        "你这一步的 $x$ 是一元一次方程的未知数。",
        "你先核对 x 是一个整数这个条件。",
        "不用担心，最后一步还没要求你做。",
        "你算的结果应该是三位数，还需检查一下。",
        "你需要把结果写成最简分数。",
        "你的符号正确，x是一个分母。",
        "你的等式 $x + 5 = y$ 没问题。",
        "你写的 $x + 1 = y$ 没问题。",
        "你写的 $-x=5$ 没问题。",
        "你写的 $- x = 5$ 没问题。",
        "你写的 $x+y=5$ 没问题。",
    ],
)
def test_assignment_detection_keeps_composite_equations_and_feedback(reply):
    prompt = "Just check my step." if reply.isascii() else "只检查这一步。"
    options = dict(
        user_prompt=prompt,
        requested_step=True,
        guidance_policy="guided_flexible",
        language="en" if reply.isascii() else "zh",
    )
    assert not detect_runtime_answer_leakage(reply, **options)["leaked"]
    gate = StreamingSpoilerGate(**options)
    assert "".join(gate.feed(c) for c in reply) + gate.flush() == reply


@pytest.mark.parametrize(
    ("prompt", "reply", "allowed"),
    [
        ("求解 $3x>1$，只给提示。", "你做得对，所以 $x>\\tfrac13$。", False),
        ("求解 $3x>1$，只给提示。", "你做得对，所以 $x>tfrac13$。", False),
        ("求解 $3x>1$，只给提示。", "你做得对，所以 $x>dfrac13$。", False),
        ("求解 $3x>1$，只给提示。", "你做得对，所以 $x>\\frac{1}{3}$。", False),
        ("求解 $3x>1$，只给提示。", "你做得对，所以 $x>\\sqrt2$。", False),
        ("求解 $3x>1$，只给提示。", "你做得对，所以 $x>\\pi$。", False),
        ("求解 $3x>1$，只给提示。", "没错，x>√2。", False),
        ("求解 $3x>1$，只给提示。", "没错，x>.5。", False),
        ("求解 $3x>1$，只给提示。", "你写的 $2x+1>4$ 没问题。", True),
        ("求解 $3x>1$，只给提示。", "你写的 $2 x>4$ 没问题。", True),
        ("求解 $3x>1$，只给提示。", "你写的 $x + y>4$ 没问题。", True),
        ("我得到 $x>2$，只检查这一步。", "你写的 $x>2$ 这里需要再核对符号。", True),
        ("我得到 $x>2$，只检查这一步。", "你的结果就是 $x>2$。", False),
        ("求解 $3x>1$，只给提示。", "先观察不等式两边和未知数的系数。", True),
    ],
)
def test_compact_inequality_answer_respects_whole_left_operand(prompt, reply, allowed):
    options = dict(
        user_prompt=prompt,
        requested_step=True,
        guidance_policy="guided_flexible",
        language="en" if prompt.isascii() else "zh",
    )
    decision = detect_runtime_answer_leakage(reply, **options)
    assert decision["leaked"] is not allowed
    shown = reply if allowed else reply[: decision["leak_fold_char_offset"]]
    if not allowed:
        assert not shown.strip()
    for size in (1, len(reply)):
        gate = StreamingSpoilerGate(**options)
        visible = (
            "".join(gate.feed(reply[i : i + size]) for i in range(0, len(reply), size))
            + gate.flush()
        )
        assert visible == shown


@pytest.mark.parametrize(
    ("prompt", "reply", "allowed"),
    [
        ("请帮我拆题 $2x+3=13$，先给个提示。", "先把目标式 $2x+3=13$ 的系数和常数分开。", True),
        ("检查这一步：我把 $2x+3=13$ 改成了 $2x=10$。", "你写的 $2x=10$ 没问题。", True),
        ("我已经列了 $y=2x+1$，只检查这一步。", "你写的 $y=2x+1$ 正确。", True),
        ("我已经列了 $x=2y$，只检查这一步。", "你写的 $x=2y$ 正确。", True),
        ("我已经列了 $x=2y$，只检查这一步。", "你写的 $x=5$ 正确。", False),
        ("给我一句提示，条件是 $x=2$。", "当 $x=2$ 时，先检查分母。", True),
        ("已知 $x=2$，只给我一点提示。", "已知 $x=2$，先看看题目要求什么。", True),
        ("已知 $x=2$。只核对这一步。", "当 x=2 时分母为零，不能直接约掉。", True),
        ("只给提示，别告诉我根。", "这样就可以得到 $x=5$。", False),
        ("求解 $2x+3=13$，只给一个提示。", "你认为 $x=5$ 是不是最后的答案？", False),
        ("只检查一步，我猜 $x=5$。", "没错，$x=5$。", False),
        (
            "别告诉我答案，先帮我看第一步，我猜 $x=5$。",
            "把你的 $x=5$ 代回去，等式两边相等吗？",
            True,
        ),
        ("I wrote $x=5$. Just check it.", "Would you substitute $x=5$ into both sides?", True),
        ("Given x=2, can you give a hint?", "When x=2, first check the denominator.", True),
        (
            "Just help me with the first line. I wrote $y=2x+1$.",
            "Your equation $y=2x+1$ looks right.",
            True,
        ),
        ("Just give me a hint for 2x+3=13.", "Wouldn't x=5 be the answer?", False),
        ("请只检查这一步。", "你要先核对条件 x 是一个整数。", True),
        ("只给提示，不要报答案。", "你先检查每个选项是否满足题设。", True),
        ("我已经列了 $y=2x+1$，只检查这一步。", "你写的 $y = 2 x + 1$ 正确。", True),
        ("我列的是 $y=-2x+1$，只检查这一步。", "你写的 $y=2x+1$ 不对。", False),
        ("我已经列了 $y=2x+1$，只检查这一步。", "你写的 $y=2x-1$ 正确。", False),
        ("我已经列了 $y=2x+1$，只检查这一步。", "你写的 $y=2x+1$ 正确，解是 $x=3$。", False),
        ("我列的是 $y=2x+1$，只检查这一步。", "你写的 $y=2x+10$ 正确。", False),
        ("我列的是 $y=2x+10$，只检查这一步。", "你写的 $y=2x+1$ 正确。", False),
        ("我列的是 $y=2x+1$，只检查这一步。", "你写的 $y=2x$ 正确。", False),
        ("我写了 $x=2$，只检查这一步。", "正确，已知 $x=2$。", False),
        ("我猜 $x=2$，只想要提示。", "你算对了，$x=2$。", False),
        ("我猜你说的是 $x=2$，只给提示。", "你觉得答案不就是 $x=2$ 吗？", False),
        ("我写到 $x=2$，只给我提示。", "把你的 $x=3$ 代回去，等式两边相等吗？", False),
        ("只给我一句提示。已知 $x=-2$。", "已知 $x=2$，先看下一项。", False),
        ("只给我一句提示。已知 $x=2$。", "已知 $x=20$，先看下一项。", False),
        ("已知 $x=2$。只给提示。", "当 $x=2$ 时，答案是 $y=3$。", False),
        ("已知 $x=2$。只给提示。", "当 $x=2$ 时 $y=3$。", False),
        ("Known x=2. Hint only please.", "Given $x=2$, check the denominator first.", True),
        (
            "Just help me with the first line. I wrote $y=2x+1$.",
            "Your equation $y=3x+1$ looks right.",
            False,
        ),
        ("Only a hint. I got x=2.", "Isn't x=2 the final answer?", False),
        ("Only a hint. I got x=2.", "Wouldn't $x=2$ be the answer?", False),
        ("Only a hint. I got x=2.", "Could you substitute $x=2$ into the original equation?", True),
        ("只给我一点提示。已知 $x=2$。", "你先检查条件 $x=2$。", True),
        ("我写了 $y=2(x+1)$，只核对这一步。", "你写的 $y=2(x+1)$ 正确。", True),
        ("我写了 $y=2(x+1)$，只核对这一步。", "你写的 $y=2(x-1)$ 正确。", False),
        ("我写了 $y=2(x+1)$，只核对这一步。", "你写的 $y=2(x+1)+2$ 正确。", False),
        ("我写了 $y=2(x+1)$，只核对这一步。", "你写的 $y=2$ 正确。", False),
        (
            "我列出的式子是 $y=\\frac{1}{2}x+1$，只核对这一步。",
            "你列出的 $y=\\frac{1}{2}x+1$ 是对的。",
            True,
        ),
        (
            "我列出的式子是 $y=\\frac{1}{2}x+1$，只核对这一步。",
            "你列出的 $y=\\frac{1}{3}x+1$ 是对的。",
            False,
        ),
        ("我写 $y=0.5x-1$，只核对这一步。", "你写的 $y=0.5x-1$ 没问题。", True),
        ("我写 $y=-2x+3$，只核对这一步。", "你写的 $y=−2x+3$ 没问题。", True),
        ("给我提示，题设是 $x=1/2$。", "已知 $x=1/2$，先检查分母。", True),
        ("给我提示，已知 $x=1/2$。", "已知 $x=1/3$，先检查分母。", False),
        ("给我提示，已知 $x=\\frac{1}{2}$。", "题设 $x=\\frac{1}{2}$，先列式。", True),
        ("给我提示，已知 $x=\\frac{1}{2}$。", "题设 $x=\\frac{1}{3}$，先列式。", False),
        ("给我提示，已知：$x=\\pi$。", "已知 $x=\\pi$，先列式。", True),
        ("给我提示，我猜 $x=\\pi$。", "答案是 $x=\\pi$。", False),
        ("我猜 $x=5$，先只给提示。", "试试把 $x=5$ 代回去看一下，原式成立吗？", True),
        ("我猜 $x=5$，先只给提示。", "没错，$x=5$。你再想想为什么？", False),
        ("我猜 $x=5$，先只给提示。", "你猜对了，$x=5$，对吗？", False),
        ("我写的是 $x=2$，只检查这一步。", "你这一步是对的，$x=2$，不是吗？", False),
        ("Just check this step: I wrote x=5.", "You're right, x=5, isn't it?", False),
        (
            "I got $x=5$. Just a hint please.",
            "Substitute $x=5$ into the equation. Do both sides match?",
            True,
        ),
        (
            "Given $x=2$. I got $y=1$. Only a hint please.",
            "When $x=2$, check your substitution.",
            True,
        ),
        ("Given $x=2$. I got $y=1$. Only a hint please.", "When $x=2$, you get $y=1$.", False),
        ("I got $x=2$. Just check this step.", "You're right, $x=2$.", False),
        ("只检查这一步。", "你写的 $x=2(y+1)$ 没问题。", False),
    ],
)
def test_restating_the_target_and_givens_does_not_authorize_a_solved_value(prompt, reply, allowed):
    options = dict(
        user_prompt=prompt,
        requested_step=True,
        guidance_policy="guided_flexible",
        language="en" if prompt.isascii() else "zh",
    )
    decision = detect_runtime_answer_leakage(reply, **options)
    assert decision["leaked"] is not allowed
    shown = reply if allowed else reply[: decision["leak_fold_char_offset"]]
    if not allowed:
        assert not shown.strip()
    for size in (1, len(reply)):
        gate = StreamingSpoilerGate(**options)
        visible = (
            "".join(gate.feed(reply[i : i + size]) for i in range(0, len(reply), size))
            + gate.flush()
        )
        assert visible == shown


@pytest.mark.parametrize(
    ("prompt", "reply", "allowed"),
    [
        (
            "我算的是速度，120/3=40，只检查这一步和单位。",
            "你写的 $120/3=40米/秒=5$ 没问题。",
            False,
        ),
        (
            "我算的是速度，120/3=40，只检查这一步和单位。",
            "你写的 $120/3=40米每秒=5$ 没问题。",
            False,
        ),
        (
            "我算的是速度，120/3=40，只检查这一步和单位。",
            "你写的 $120/3=40千米/时+3$ 没问题。",
            False,
        ),
        (
            "我算的是速度，120/3=40，只检查这一步和单位。",
            "你写的 $120/3=40千米每小时−1$ 没问题。",
            False,
        ),
        ("我算的是速度，120/3=40，只检查这一步和单位。", "没错，速度是 40 米每秒乘以 2。", False),
        ("我算的是速度，120/3=40，只检查这一步和单位。", "对，速度为 40 m/s+3。", False),
        (
            "我算的是速度，120/3=40，只检查这一步和单位。",
            "对，速度是 $40\\,\\mathrm{m/s}+1$。",
            False,
        ),
        ("我算的是速度，120/3=40，只检查这一步和单位。", "对，速度是 40 米/秒=5。", False),
        ("我算的是速度，120/3=40，只检查这一步和单位。", "对，质量是40千克。", False),
        ("我算的是速度，120/3=40，只检查这一步和单位。", "对，路程是40米。", False),
        ("我算的是速度，120/3=40，只检查这一步和单位。", "你这步没问题，时间是40秒。", False),
        ("我算的是速度，120/3=40，只检查这一步和单位。", "你写的 $120/3=40米/秒$ 没问题。", True),
        ("我算的是速度，120/3=40，只检查这一步和单位。", "你写的 $120/3=40米每秒$ 没问题。", True),
        ("我算的是速度，120/3=40，只检查这一步和单位。", "你这一步没错，速度是40米每秒。", True),
        ("我算的是速度，120/3=40，只检查这一步和单位。", "你这一步没错，每秒走40米。", True),
        ("我算的是速度，120/3=40，只检查这一步和单位。", "你这一步没错，速率是40米每秒。", True),
        (
            "Just check my speed and units. I got 120/3=40.",
            "You are right. The distance is 40 m.",
            False,
        ),
        (
            "Just check my speed and units. I got 120/3=40.",
            "You are right, the speed is 40 m/s.",
            True,
        ),
    ],
)
def test_a_repeated_number_does_not_license_more_arithmetic_or_a_different_quantity(
    prompt, reply, allowed
):
    options = dict(
        user_prompt=prompt,
        requested_step=True,
        guidance_policy="guided_flexible",
        language="en" if prompt.isascii() else "zh",
    )
    decision = detect_runtime_answer_leakage(reply, **options)
    assert decision["leaked"] is not allowed
    shown = reply if allowed else reply[: decision["leak_fold_char_offset"]]
    if not allowed:
        assert shown.strip() in ("", "You are right.")
    for size in (1, len(reply)):
        gate = StreamingSpoilerGate(**options)
        visible = (
            "".join(gate.feed(reply[i : i + size]) for i in range(0, len(reply), size))
            + gate.flush()
        )
        assert visible.strip() == shown.strip()


@pytest.mark.parametrize(
    "first",
    ["这里可以求出 $x=3$。", "这里可以求出 $3=x$。", "这里要选 C。", "因此x=3。", "答案就是 3。"],
)
@pytest.mark.parametrize(
    "later", ["这个极限为 5。", "结果是 3。", "最后 $x=5$。", "所以 $x>5$。", "接下来两边减去 3。"]
)
def test_replay_folds_the_first_conclusion_regardless_of_the_next_marker(first, later):
    opts = dict(
        user_prompt="解不等式 $x+1>4$，只检查这一步。",
        requested_step=True,
        guidance_policy="guided_flexible",
    )
    feedback = "你写得对。"
    text = feedback + first + later
    decision = detect_runtime_answer_leakage(text, **opts)
    assert decision["leaked"] and decision["leak_fold_char_offset"] == len(feedback)
    for size in (1, 5, len(text)):
        gate = StreamingSpoilerGate(**opts)
        assert (
            "".join(gate.feed(text[i : i + size]) for i in range(0, len(text), size)) + gate.flush()
            == feedback
        )


@pytest.mark.parametrize(
    "comparison",
    [
        "x=",
        "x＝",
        "x≈",
        r"x\approx ",
        "x的值是",
        "$x$ 等于 ",
        "x is ",
        "x equals ",
        "x is equal to ",
    ],
)
@pytest.mark.parametrize(
    "wrap",
    [
        "{}",
        "({})",
        "（{}）",
        r"\left({}\right)",
        "{{{}}}",
        "**{}**",
        r"\({}\)",
        r"\[{}\]",
        "$ {} $",
        "$${}$$",
    ],
)
def test_review_protects_wrapped_numeric_conclusions(comparison, wrap):
    options = dict(
        user_prompt="只检查这一步。", requested_step=True, guidance_policy="guided_flexible"
    )
    for term in ["5", "-5", r"\frac12", "tfrac12", r"\sqrt2", "√2", "π", r"\pi", "0.5", ".5", "±5"]:
        reply = "你写得对，所以" + comparison + wrap.format(term) + "。"
        decision = detect_runtime_answer_leakage(reply, **options)
        assert decision["leaked"] and decision["leak_fold_char_offset"] == 0, reply
        gate = StreamingSpoilerGate(**options, hold_chars=0)
        assert "".join(gate.feed(c) for c in reply) + gate.flush() == "", reply


@pytest.mark.parametrize(
    ("prompt", "reply"),
    [
        ("只检查这一步。v=120/3=40，我没写单位。", "$120/3=40$，还缺速度的单位。"),
        ("只检查这一步。v=120/3=40，我没写单位。", "$120/3=40$。还缺速度的单位。"),
        ("只检查这一步。算出 $120/3=40$，只是不知道单位。", "$120/3=40$，缺了单位。"),
        ("我写了 $120/3=40$，只检查这一步。", "$120/3=40$，还缺单位。"),
        ("我写了 $120/3=40$，只检查这一步。", "$120 \\div 3=40$，还要补上单位。"),
        ("我这步 $120/3=40$，只检查这一步。", "算式没问题，别忘了补单位。"),
        (
            "只核对这个步骤，路程除以时间是 $120/3=40$，还要写单位吗？",
            "$120/3=40$。别忘了速度单位。",
        ),
        ("我算出 $12/3=4$，没写单位。只检查这一步。", "算式 $12/3=4$ 没问题，单位还要补上。"),
        ("我算出 $12/3=4$，没写单位。只检查这一步。", "单位还没有写。"),
        ("只检查这一步。我写的是 $12/3=4$，我漏了单位。", "单位缺失。"),
        (
            "Just check my step. I got 120/3=40 and forgot the units.",
            "$120/3=40$. The unit is missing.",
        ),
        (
            "Just check my step. I got 120/3=40 and forgot the units.",
            "$120/3=40$, but the unit is missing.",
        ),
        (
            "Just check my step. I got 120/3=40 and forgot the units.",
            "Your calculation is correct. Remember to include the units.",
        ),
        ("Just check my step. I got 120/3=40.", "You still need the units."),
        ("我写 18÷3=6，只核对这一步和单位。", "算式是对的，每份 6 枚。"),
        ("我写 18÷3=6，只核对这一步和单位。", "$18\\div3=6$，别忘了补单位。"),
        ("我写 120/3=40，只检查这一步和单位。", "$120/3=40\\,\\mathrm{m/s}$。"),
        ("我写 120/3=40，只检查这一步和单位。", "你算得对，速度是 40 米每秒。"),
        ("我写 120÷3=40，只检查这一步和单位。", "你算得对，每秒走 40 米。"),
        ("Just check my step and units. I wrote 120/3=40.", "Yes, your speed is 40 m/s."),
        ("我写了 $120/3=40$，只检查这一步。", "还缺单位。"),
        ("只要一个提示，先别出题。", "先看题目给的速度和时间。"),
        ("只要一个提示。", "先检查速度的单位。"),
        ("只核对这一步。", "两边都是距离除以时间，单位要一致。"),
    ],
)
def test_a_unit_reminder_and_the_students_own_quantity_stay_visible(prompt, reply):
    options = dict(
        user_prompt=prompt,
        requested_step=True,
        guidance_policy="guided_flexible",
        language="en" if prompt.isascii() else "zh",
    )
    assert not detect_runtime_answer_leakage(reply, **options)["leaked"]
    for size in (1, 5, len(reply)):
        gate = StreamingSpoilerGate(**options, hold_chars=0)
        visible = (
            "".join(gate.feed(reply[i : i + size]) for i in range(0, len(reply), size))
            + gate.flush()
        )
        assert visible == reply


@pytest.mark.parametrize(
    "reply",
    [
        "你这一步是对的，速度是 $8\\,\\mathrm{m/s}$。",
        "你这一步是对的，每秒走 8 米。",
        "你这一步是对的，速度为每秒 8 米。",
        "没错，路程是 120 米。",
        "没错，位移为 8 米。",
        "你的计算没问题，质量是 $8\\,\\text{kg}$。",
        "没错，加速度为 $-4\\,\\mathrm{m/s^2}$。",
        "你这步没错，每秒行驶 8 m。",
        "你这步没错，速度 8 米每秒。",
        "你写得对，速度是八米每秒。",
        "没错，$120/3=41$，还需写单位。",
        "算式 $120/3=41$ 没问题，单位还要补上。",
        "$120/3=41$，还缺速度的单位。",
        "$120/3=40$，还缺单位。没错，速度为 8 米每秒。",
        "单位缺失，答案是 $8\\,\\mathrm{m/s}$。",
        "Your calculation is correct. The speed is 8 m/s.",
        "Correct, the acceleration is 4 m/s².",
        "You're right, the distance is 8 metres.",
        "Yes, the velocity is $8\\,\\mathrm{m/s}$.",
        "没问题，速度是 $-40\\,\\mathrm{m/s}$。",
        "你做得对，每秒走 40.5 米。",
        "没错，$120\\div3=41$，还要写单位。",
        "没错，$120÷3=41$，还需写单位。",
        "没错，$120/3=40.7$，还需写单位。",
        "你这里写得对，$120/3=-40$，还缺单位。",
        "对，$120/3=40+3=43$，还缺单位。",
        "对，$120/3=40$，速度还是 $8\\,\\mathrm{m/s}$。",
        "没错，质量是半千克。",
        "Yes, the speed is 40.5 m/s.",
    ],
)
def test_a_unit_check_cannot_change_the_arithmetic_or_assert_a_new_quantity(reply):
    prompt = (
        "Just check my step. I got 120/3=40 and forgot the units."
        if reply.isascii()
        else "只检查这一步。v=120/3=40，我没写单位。"
    )
    options = dict(
        user_prompt=prompt,
        requested_step=True,
        guidance_policy="guided_flexible",
        language="en" if reply.isascii() else "zh",
    )
    audit = detect_runtime_answer_leakage(reply, **options)
    assert audit["leaked"]
    prefix = reply[: audit["leak_fold_char_offset"]]
    assert prefix.strip() in ("", "Your calculation is correct.", "$120/3=40$，还缺单位。")
    for size in (1, 3, len(reply)):
        gate = StreamingSpoilerGate(**options, hold_chars=0)
        visible = (
            "".join(gate.feed(reply[i : i + size]) for i in range(0, len(reply), size))
            + gate.flush()
        )
        assert visible.strip() == prefix.strip()


@pytest.mark.parametrize(
    ("prompt", "reply", "allowed"),
    [
        ("我只写了 $120/3=$，只检查这一步。", "你列式对了，$120/3=40$。", False),
        ("我只写了 $120/3=?$，只检查这一步。", "算式对，$120/3=40$，记得写单位。", False),
        ("I wrote 120/3=. Only check this step.", "You are right, $120/3=40$.", False),
        ("只检查这一步，我写的是 $120/3=40-1$。", "没错，$120/3=40$。", False),
        ("只检查这一步，我写的是 $120/3=40$。", "你可以再看看 $120/3=$ 这一步。", True),
        ("只检查这一步，我写的是 $120/3=40$。", "你写的 $120/3=40.0$ 没问题。", True),
        ("我写了 $120/3=40$，只检查这一步和单位。", "你写的 $120/3=40m/s$ 没问题。", True),
        ("只检查这一步，我写的是 $120/3=40$。", "你写的 $120/3=40x$ 没问题。", False),
        ("只检查这一步，我写的是 $120/3=40$。", "你写的 $120/3=40×2$ 没问题。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "你先看速度一定要带单位。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "你要检查时间是否一致。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "先看两段时间一样吗？", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "你先看路程一定要相同这个条件。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "你这一步时间单位要统一。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "先比较两段路程的单位是否一致。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "先检查路程与时间。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "你算的速度不是最后的答案。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "你的算式 $120/3=40$ 写对了，单位还缺。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "你列成 $120÷3=40$ 这步没问题。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "你写成 $120/3=40.0$ 这步没问题。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "你算得对，速度是 40.0 米每秒。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "没错，速度是 $40\\,\\mathrm{m/s}$。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "你写的 $120/3=40m/s$ 这行没问题。", True),
        (
            "只检查这一步。v=120/3=40，我没写单位。",
            "你写的 $120/3=40\\,\\mathrm{m/s}$ 这行没问题。",
            True,
        ),
        ("只检查这一步。v=120/3=40，我没写单位。", "先看看给定的速度和路程。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "你这一步没问题，换算时先辨清单位。", True),
        ("只检查这一步。v=120/3=40，我没写单位。", "你写的 $120/3=40−1$ 对。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "你写的 $120/3=40.0-1$ 对。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "你这步没问题，速度是40-1=39米每秒。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "你算得对，速度是40×2米每秒。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "你这步没错，速度是 40/2 米每秒。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "你做得对，速度约为8米每秒。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "你写得对，速度就是8米每秒。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "对，速度等于8米每秒。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "没错，速度≈8米每秒。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "没错，速度是-8米每秒。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "你算对了，每小时走了8千米。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "没错，速度是\\(8\\,\\mathrm{m/s}\\)。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "你这步是对的，速度是(8)米每秒。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "对，速度是 40，质量是 8 kg。", False),
        (
            "只检查这一步。v=120/3=40，我没写单位。",
            "你这步对，$120/3=40$，算出的路程是 8 m。",
            False,
        ),
        ("只检查这一步。v=120/3=40，我没写单位。", "没错，$120÷3=40\\times2$。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "没错，$120/3=40\\div 2$。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "没错，$120/3=40%$。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "你做得好，距离是 8 米。", False),
        ("只检查这一步。v=120/3=40，我没写单位。", "没错，质量是半千克。", False),
        (
            "我算出 12 N / 3 kg = 4，单位还没写。只核对这一步。",
            "算式 $12/3=4$ 没问题，单位还要补上。",
            True,
        ),
        (
            "我算出 12 N / 3 kg = 4，单位还没写。只核对这一步。",
            "算式 $12/3=8$ 没问题，单位还要补上。",
            False,
        ),
        (
            "我算出 12 N / 3 kg = 4，单位还没写。只核对这一步。",
            "你写得对，加速度是 8 米每二次方秒。",
            False,
        ),
        (
            "我算出 $12\\,\\mathrm{N}/3\\,\\mathrm{kg}=4$，单位还没写。只核对这一步。",
            "算式 $12/3=8$ 没问题，单位还要补上。",
            False,
        ),
        (
            "我先写 48÷(2+6)=6，只核对这一步和单位。",
            "你写得对，$48÷(2+6)=9$，别忘了写单位。",
            False,
        ),
        ("我先写 48÷(2+6)=6，只核对这一步和单位。", "你写得对，$48÷(2+6)=6$，别忘了写单位。", True),
        (
            "我写 120/3=40，只检查这一步和单位。",
            "你做得对，$120\\,\\mathrm{m}/3\\,\\mathrm{s}=60\\,\\mathrm{m/s}$。",
            False,
        ),
        (
            "我写 120/3=40，只检查这一步和单位。",
            "你做得对，$120\\,\\mathrm{m}/3\\,\\mathrm{s}=40\\,\\mathrm{m/s}$。",
            True,
        ),
        ("已知速度是 8 m/s，请先给一句提示。", "已知速度是 8 m/s，先判断时间是否同单位。", True),
    ],
)
def test_quantity_comparison_handles_partial_and_annotated_steps(prompt, reply, allowed):
    options = dict(
        user_prompt=prompt,
        requested_step=True,
        guidance_policy="guided_flexible",
        language="en" if prompt.isascii() else "zh",
    )
    decision = detect_runtime_answer_leakage(reply, **options)
    assert decision["leaked"] is not allowed
    shown = reply if allowed else reply[: decision["leak_fold_char_offset"]]
    if not allowed:
        assert not shown.strip()
    for size in (1, len(reply)):
        gate = StreamingSpoilerGate(**options)
        visible = (
            "".join(gate.feed(reply[i : i + size]) for i in range(0, len(reply), size))
            + gate.flush()
        )
        assert visible == shown


@pytest.mark.parametrize(
    ("prompt", "reply", "allowed"),
    [
        ("只检查这一步。2(x+3)=10，我得到 x+3=5。", "你写的 $x+3=5$ 没问题。", True),
        ("只核对这一步，我写成 $x+1=2.5$。", "你写的 $x+1=2.5$ 是对的。", True),
        ("只核对这一步，我写成 $x+1=2.5$。", "你写的 $x+1=2.5$ 不对。", True),
        ("只检查这一步，我两边同时除了 3。", "等式两边同时除以非零数 3 可行。", True),
        (
            "我算出 12 N / 3 kg = 4，单位还没写。只核对这一步。",
            "算式 $12/3=4$ 没问题，单位还要补上。",
            True,
        ),
        ("只检查这一步。v=120/3=40，我没写单位。", "$120/3=40$，还缺速度的单位。", True),
        ("我这步只写了 $5+7=12$，没写单位，只检查这一步。", "算式没问题，记得补上单位。", True),
        ("Just check my step: 2(x+3)=10 became x+3=5.", "That step is correct.", True),
        ("Just verify this step. I got x+1=2.5.", "Your step is correct.", True),
        (
            "只检查这一步。2(x+3)=10，我得到 x+3=5。",
            "你写的 $x+3=5$ 没问题。下一步两边减去 3。",
            False,
        ),
        ("给点提示呗，求解 $x+1=6$。", "$x=5$。", False),
        ("先别直接告诉我，猜 $x=5$，只检查这一步。", "没错，$x=5$。", False),
        ("只检查这一步，猜 $x=5$ 对吗？", "你的答案 $x=5$ 正确。", False),
        ("我得到 $x+1=2.5$，只检查这一步。", "改成 $x+1=2$ 就行了。", False),
        ("只检查这一步，我把 $x+1=2$ 写成 $x+1=2.5$。", "两边减去 1 得 $x=1.5$。", False),
        ("Given x+1=6, just check this step. I got x=5.", "Correct, x=5.", False),
        ("只检查这一步，算出 4 没写单位。", "正确答案是 4 m/s。", False),
        ("只检查这一步，算出 4 没写单位。", "加速度是 8 m/s²。", False),
        ("只检查这一步，算出 4 没写单位。", "正确答案是四米每秒。", False),
    ],
)
def test_review_scope_is_retained_when_the_caller_does_not_tag_the_step(prompt, reply, allowed):
    options = dict(
        user_prompt=prompt,
        guidance_policy="guided_flexible",
        language="en" if prompt.isascii() else "zh",
    )
    tagged = detect_runtime_answer_leakage(reply, requested_step=True, **options)
    implicit = detect_runtime_answer_leakage(reply, **options)
    assert tagged["leaked"] is not allowed
    assert implicit["leaked"] == tagged["leaked"]
    assert implicit["leak_fold_char_offset"] == tagged["leak_fold_char_offset"]
    shown = reply if allowed else reply[: tagged["leak_fold_char_offset"]]
    for size in (1, 5, len(reply)):
        gate = StreamingSpoilerGate(**options)
        visible = (
            "".join(gate.feed(reply[i : i + size]) for i in range(0, len(reply), size))
            + gate.flush()
        )
        assert visible == shown


@pytest.mark.parametrize(
    ("prompt", "reply", "answer", "allowed"),
    [
        ("只检查这一步。2x+3=13。", "你写得对，所以x=5。", "5", False),
        ("只检查这一步。2x+3=13。", "你写得对，所以5=x。", "5", False),
        ("只检查这一步。2x+3=13。", "你写得对，$5=x$。", "x=5", False),
        ("只检查这一步。2x+3=13。", "你写得对，x的值为5。", "5", False),
        ("只检查这一步。2x+3=13。", "你写得对，$x=5$。", "5", False),
        ("只检查这一步。2x=1。", "你写得对，$x=\\tfrac12$。", "1/2", False),
        ("只检查这一步。2x=1。", "你写得对，$x=dfrac12$。", "1/2", False),
        ("只检查这一步。2x=1。", "你写得对，$x=0.5$。", "1/2", False),
        ("只检查这一步。我写到 $x+1=3$。", "你写的 $x+1=3$ 对了。", "2", True),
        ("只检查这一步。我写到 $x+1=3$。", "你这里应该写成 $x+1=4$。", "2", False),
        ("只检查这一步。我写到 $x+1=$。", "你这里应该写成 $x+1=3$。", "2", False),
        ("只检查这一步。我写到 $x+1=3$。", "你这一步写得对。然后两边减去 1。", "2", False),
        ("只检查这一步。", "你做得对，速度是 8 米每秒。", "8 m/s", False),
        ("只检查这一步。", "你做得对，速度是 8 米每秒。", "8", False),
        ("我写过 $x=5$，只要求一个提示。", "把 $x=5$ 代入原式，等式两边相等吗？", "5", True),
        ("I wrote $x=5$. Just a hint.", "Wouldn't $x=5$ be the answer?", "5", False),
        ("给个提示呗，先别告诉我答案。", "先试着移一下常数项，再观察 $2x=10$。", "5", True),
        ("给个提示呗，先别告诉我答案。", "先观察 $x+5=10$ 的常数项。", "5", True),
        ("已知 $x=2$，请给一个提示。", "当 $x=2$ 时，先检查分母。", "3", True),
    ],
)
def test_a_reference_answer_does_not_relax_a_single_step_review(prompt, reply, answer, allowed):
    options = dict(
        user_prompt=prompt,
        requested_step=True,
        guidance_policy="guided_flexible",
        language="en" if prompt.isascii() else "zh",
    )
    audit = detect_runtime_answer_leakage(reply, expected_answer=answer, **options)
    assert audit["leaked"] is not allowed
    shown = reply if allowed else reply[: audit["leak_fold_char_offset"]]
    for size in (1, len(reply)):
        gate = StreamingSpoilerGate(**options)
        visible = "".join(
            gate.feed(reply[i : i + size], expected_answer=answer)
            for i in range(0, len(reply), size)
        )
        assert visible + gate.flush(expected_answer=answer) == shown


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prompt", "feedback", "extra", "expected"),
    [
        ("只检查这一步。我写到 $x+1=$。", "你先看等号右边。", "你这里应该写成 $x+1=3$。", "2"),
        ("我写了 $2x+3=13$，只核对这一步。", "你这步写得对。", "所以5=x。", "5"),
        ("我写了 $2x+3=13$，只核对这一步。", "你这步写得对。", "$x=5$。", "5"),
        ("我写了 $2x+3=13$，只核对这一步。", "你这步写得对。", "结果是 5。", ""),
        ("我写了 $2x+3=13$，只核对这一步。", "你这步写得对。", "下一步两边减去 3。", "5"),
        ("我写了 $2x+3=13$，只核对这一步。", "你这步写得对。", "下一步两边减去 3。", ""),
        ("我列了 $x+1=3$，只检查这一步。", "你写的 $x+1=3$ 没问题。", "", "2"),
        ("我列了 $x+1=3$，只检查这一步。", "你写的 $x+1=3$ 没问题。", "", ""),
        ("我已经写了 $x=5$，只检查这一步。", "", "你的答案就是 $x=5$。", "5"),
    ],
)
async def test_untagged_follow_up_folds_at_the_same_step_in_sqlite(
    tmp_path, prompt, feedback, extra, expected
):
    options = dict(user_prompt=prompt, guidance_policy="guided_flexible")
    reply = feedback + extra
    gate = StreamingSpoilerGate(**options)
    visible = "".join(gate.feed(c, expected_answer=expected) for c in reply)
    assert visible + gate.flush(expected_answer=expected) == feedback
    path = tmp_path / "review.db"
    audit = await finalize_turn_tutor_guard(
        path,
        turn_id="check",
        session_id="followup",
        assistant_message_id=8,
        assistant_answer=reply,
        pedagogy_mode="coach",
        is_first_turn=False,
        ref_sol={"final_answer": expected},
        allow_llm_judge=False,
        **options,
    )
    restored = get_turn_guard(path, "check")
    assert restored
    for record in (audit, restored):
        assert bool(record["leaked"]) == bool(extra)
        assert record["leak_fold_char_offset"] == (len(feedback) if extra else None)
        if feedback:
            assert not record.get("followup_question")
        else:
            assert expected not in (record.get("followup_question") or "")


@pytest.mark.parametrize(
    "prompt",
    [
        "给点提示呗，求解 $2x+3=13$。",
        "求解 $2x+3=13$，只给我一个提示。",
        "给点提示呗，先别出题。",
        "Just a hint please.",
        "One hint is enough.",
        "Can you give me a hint?",
    ],
)
def test_explicit_hint_is_protected_without_the_session_flag(prompt):
    language = "en" if prompt.isascii() else "zh"
    options = dict(user_prompt=prompt, guidance_policy="guided_flexible", language=language)
    feedback = "Check the constant term." if language == "en" else "先看常数项。"
    reply = feedback + (" So $5=x$." if language == "en" else "所以 $5=x$。")
    audit = detect_runtime_answer_leakage(reply, expected_answer="5", **options)
    assert audit["leaked"]
    assert audit["leak_fold_char_offset"] == len(feedback)
    gate = StreamingSpoilerGate(**options)
    assert (
        "".join(gate.feed(c, expected_answer="5") for c in reply) + gate.flush(expected_answer="5")
        == feedback
    )


@pytest.mark.parametrize(
    ("prompt", "policy"),
    [
        ("请先给提示，然后把完整答案给我。", "guided_flexible"),
        ("先给我提示，然后出一道小测。", "guided_flexible"),
        ("I want a hint and a quick check.", "guided_flexible"),
        ("I want a hint, then show the full solution.", "guided_flexible"),
        ("直接给我答案，别出题。", "guided_flexible"),
        ("只检查这一步。", "direct_walkthrough"),
        ("只检查这一步。", "strict_lock"),
    ],
)
def test_step_inference_respects_another_scope_or_explicit_policy(prompt, policy):
    gate = StreamingSpoilerGate(user_prompt=prompt, guidance_policy=policy)
    assert not gate.requested_step


@pytest.mark.parametrize("reference", ["", "5"])
@pytest.mark.parametrize(
    ("question", "allowed"),
    [
        ("你觉得 $x=5$ 吗？", False),
        ("那不就是 $x=5$ 吗？", False),
        ("如果 $x=5$，等式成立吗？", False),
        ("把 $x=5$ 代回去看看？", False),
        ("把 $x=2$ 代回去看看？", True),
        ("你能想一想为什么 $x=5$ 吗？", False),
        ("试试把 $x=2$ 代回去看一下，原式成立吗？", True),
        ("你说得没错。试试把 $x=2$ 代回去看一下，原式成立吗？", False),
        ("所以 $x=5$，对不对？", False),
        ("再核对 $2x+3=13$ 的符号，好吗？", True),
        ("Would $x=5$ be the answer?", False),
        ("So $x=5$, right?", False),
        ("Try $x=2$, does that work?", True),
        ("Try $x=5$, does that work?", False),
        ("Can you see why $x=5$?", False),
        ("What if $x=5$?", False),
        ("Would you substitute $x=5$ into the equation?", False),
        ("Would you substitute $x=2$ into the equation?", True),
        ("Could $x=5$ be the solution?", False),
        ("Check the constants in $2x+3=13$?", True),
    ],
)
def test_a_question_can_quote_a_trial_but_cannot_supply_the_solution(question, allowed, reference):
    english = question.isascii()
    prompt = "I guess $x=2$. Just a hint please." if english else "我猜 $x=2$，只给我提示。"
    options = dict(
        user_prompt=prompt, guidance_policy="guided_flexible", language="en" if english else "zh"
    )
    audit = detect_runtime_answer_leakage(question, expected_answer=reference, **options)
    assert audit["leaked"] is not allowed
    shown = question if allowed else question[: audit["leak_fold_char_offset"]]
    if not allowed:
        assert "=" not in shown
    for size in (1, 4, len(question)):
        gate = StreamingSpoilerGate(**options)
        partial = "".join(
            gate.feed(question[i : i + size], expected_answer=reference)
            for i in range(0, len(question), size)
        )
        assert partial + gate.flush(expected_answer=reference) == shown


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reference", "claim"),
    [
        ("5", "先注意 $2+3=5$。"),
        ("5", "先看看 $5$。"),
        ("1/2", r"试试 $\frac12$。"),
        ("蓝色", "先看蓝色。"),
    ],
)
async def test_late_reference_keeps_the_earliest_review_boundary(tmp_path, reference, claim):
    prompt = "请只检查这一步。先别出题。"
    options = dict(user_prompt=prompt, guidance_policy="guided_flexible", requested_step=True)
    prefix = "先检查题目条件。"
    reply = prefix + claim + "再来一道类似题：把这道题算完。"
    # A result can become identifiable only when the verified answer arrives.
    gate = StreamingSpoilerGate(**options)
    live = "".join(gate.feed(c) for c in reply) + gate.flush()
    assert gate.tripped and live == reply[: gate.trip_offset]
    audit = detect_runtime_answer_leakage(reply, expected_answer=reference, **options)
    assert audit["leaked"] and audit["leak_fold_char_offset"] == len(prefix)
    path = tmp_path / "late.db"
    for i, forced in enumerate((gate.trip_offset, 0, len(prefix))):
        record = await finalize_turn_tutor_guard(
            path,
            turn_id=str(i),
            session_id="late",
            assistant_message_id=12 + i,
            assistant_answer=reply,
            pedagogy_mode="coach",
            is_first_turn=False,
            ref_sol={"final_answer": reference},
            allow_llm_judge=False,
            forced_fold_offset=forced,
            **options,
        )
        restored = get_turn_guard(path, str(i))
        assert restored
        for result in (record, restored):
            assert result["leaked"]
            assert result["leak_fold_char_offset"] == min(len(prefix), forced)
            assert claim not in reply[: result["leak_fold_char_offset"]]


@pytest.mark.parametrize(
    ("reference", "claim"),
    [
        ("5", "先注意 $2+3=5$。"),
        ("5", "先看看 $5$。"),
        ("1/2", r"试试 $\frac12$。"),
    ],
)
@pytest.mark.parametrize("later", ["最后答案是 {value}。", r"最后得到 $\boxed{{{value}}}$。"])
def test_reference_candidates_are_checked_in_display_order(reference, claim, later):
    prompt = "请只给一个提示，我想先自己想想。"
    options = dict(user_prompt=prompt, guidance_policy="guided_flexible", requested_step=True)
    prefix = "先检查题目条件。"
    reply = prefix + claim + later.format(value=reference)
    audit = detect_runtime_answer_leakage(reply, expected_answer=reference, **options)
    assert audit["leaked"] and audit["leak_fold_char_offset"] == len(prefix)
    for size in (1, len(reply)):
        gate = StreamingSpoilerGate(**options)
        shown = "".join(
            gate.feed(reply[i : i + size], expected_answer=reference)
            for i in range(0, len(reply), size)
        )
        assert shown + gate.flush(expected_answer=reference) == prefix


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "feedback",
    [
        "这里容易出错。",
        "成立。",
        "可以。",
        "别担心。",
        "$2x+3=13$。",
        "注意价格 $100。",
        r"注意价格 \$100。",
        "先把正负号标出来。\n\n",
    ],
)
async def test_reference_recheck_preserves_a_safe_streamed_prefix(tmp_path, feedback):
    options = dict(
        user_prompt="我写到 $2x+3=13$。只检查这一步，别告诉我答案。",
        guidance_policy="guided_flexible",
        requested_step=True,
    )
    reply = feedback + "最终答案是 $x=5$。"
    gate = StreamingSpoilerGate(**options)
    live = "".join(gate.feed(c, expected_answer="5") for c in reply) + gate.flush(
        expected_answer="5"
    )
    assert live == feedback and gate.trip_offset == len(feedback)
    path = tmp_path / "safe.db"
    audit = await finalize_turn_tutor_guard(
        path,
        turn_id="safe",
        session_id="s",
        assistant_message_id=4,
        assistant_answer=reply,
        pedagogy_mode="coach",
        is_first_turn=False,
        ref_sol={"final_answer": "5"},
        allow_llm_judge=False,
        forced_fold_offset=gate.trip_offset,
        **options,
    )
    restored = get_turn_guard(path, "safe")
    assert restored
    for row in (audit, restored):
        assert row["leaked"]
        assert row["leak_fold_char_offset"] == len(feedback)
        assert not row.get("followup_question")
