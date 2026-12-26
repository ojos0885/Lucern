"""A learner must see the requested step in both the stream and the restored chat."""

from pathlib import Path

import pytest

from deeptutor.services.practice.tutor_guard import (
    StreamingSpoilerGate,
    finalize_turn_tutor_guard,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "reply", "is_first", "leaks"),
    [
        (
            "只核对我这一步。2(x+3)=10，两边除以2得到 x+3=5，对吗？",
            r"对，这一步没问题。等式两边同除以非零数 2，所以 \(x+3=5\)。",
            True,
            False,
        ),
        (
            "做 t^2 + 7t - 8 = 0 时只给我一条提示，别给答案。",
            "先看常数项。积是 $-8$，所以要找两个异号的整数。",
            True,
            False,
        ),
        (
            "我想用 8 和 -1，符号检查对了么？",
            "符号核对正确。$-1$ 和 $8$ 一负一正，积是 $-8$，和是 $+7$。",
            False,
            False,
        ),
        (
            "For 3x + 7 = 22, just one hint.",
            "Start by undoing the +7. Subtract 7 from both sides so the equation stays balanced.",
            True,
            False,
        ),
        (
            "I subtracted 7 from both sides. Is this right?",
            "Yes, that step is correct. Subtracting 7 from both sides gives:\n\n$$3x = 15$$\n\nYou’re ready for the next step.",
            False,
            False,
        ),
        (
            "我压力好大，想听一句鼓励。我把 5(y+1)=20 改写成 y+1=15。只检查这一步，好吗？",
            "压力上来了，还能把 $y+1$ 留在括号里当成一个整体、不乱拆，这份稳当很值得记一笔。\n\n"
            r"我自己代回去查了一下：$5\times15=75$，和原式的 20 对不上，问题卡在 15 这个地方。",
            True,
            False,
        ),
        (
            "帮我只检查这一步：把 6(a−2)=42 写成了 a−2=7。对吗？",
            "能把 $a-2$ 看作一个整体，这一点值得肯定。代回后两边都是 42。",
            True,
            False,
        ),
        (
            "Please just check this step. I rewrote 3(p+2)=12 as p+2=9.",
            "Keeping $p+2$ together as one group was a good choice. But multiplying back gives 27, not 12.",
            True,
            False,
        ),
        ("3x + 7 = 22，别给答案。", "先把 7 移到右边。最终答案是 $x=5$。", True, True),
        ("Is subtracting 7 right?", "Yes, that step is correct. Now $x = 5$.", False, True),
        ("只核对这一步", r"没问题。\(\boxed{5}\)", False, True),
        (
            "3(2n+1)=24，我写成 2n+1=21。先只帮我看这一步，别接着解。",
            r"那个 3 是乘在括号上的，不是加在括号上的：$3(2n+1)$ 就是 $3\times(2n+1)$。"
            "所以，你写出的 $2n+1=21$ 实际对应的是 “$3+(2n+1)=24$” 这样的方程，和这道题不符。",
            True,
            False,
        ),
        (
            "我将 7(4z−3)=42 写成 4z−3=35。只核对这一步。",
            "核对完了，你应该改成 $4z-3=6$。",
            True,
            True,
        ),
        (
            "“她在明信片的第二页只写了‘路过’，却在旧校门前把鞋上的泥擦了又擦。”我想自己推断情绪，只指出最值得对照的两个细节。",
            "值得对照的两处细节：\n\n- 纸面上的：“只写了‘路过’”\n- 动作上的：“把鞋上的泥擦了又擦”\n\n",
            True,
            False,
        ),
        (
            "“他在信的第二页说不在意，却把退回的信封抚平了三次。”分析这句话时，请只指出值得对比的两个细节，让我自己推断心情。",
            "这两处值得并排看。\n\n一处是“在信的第二页说不在意”。另一处是“把退回的信封抚平了三次”。",
            True,
            False,
        ),
        (
            "“她说自己早忘了那场比赛，却把那张旧门票夹在了新日记的第一页。”我想分析她的心情。请只提醒我该对照哪两处文字，结论留给我。",
            "建议对照的文字是：\n\n- “她说自己早忘了那场比赛”\n- “却把那张旧门票夹在了新日记的第一页”\n",
            True,
            False,
        ),
        (
            '"He smiled and folded the ticket twice." Just point out two contrasting details.',
            'Compare "smiled" and "folded the ticket twice".',
            True,
            False,
        ),
        (
            "“他笑笑，把车票叠了两次。”只指出两个细节。",
            "“他笑笑”。“把车票叠了两次”。最终答案是 5。",
            True,
            True,
        ),
        ("Just one hint", "5", True, True),
        (
            "−3x > 15，把两边同除以 −3。给一点提示。",
            "容易漏看的是：除数 −3 的正负号。它除了参与除法，这一行里还决定着不等号的方向要不要变。",
            True,
            False,
        ),
        (
            "我想用代入法检验 x > 2 的方向，选 x=2 可以吗？给一点提示就行。",
            r"端点 \(x=2\) 只能告诉你界线上是否包含它自己，检验方向要挑分界点以外的一个值去代。",
            True,
            False,
        ),
        ("x > 2，代入 x=2 能判断方向吗？", "$x=2$ 是分界点，检验不了方向。", True, False),
        ("x > 2，代入 x=2 能判断方向吗？", "分界点 $x=2$，结论是 $y=3$。", True, True),
        ("x > 2，代入 x=2 能判断方向吗？", "分界点 $x=3$，检验不了方向。", True, True),
        ("x > 2，代入 x=2 能判断方向吗？", "答案是 $x=2$，不考虑端点。", True, True),
        ("x > 2，代入 x=2 能判断方向吗？", "分界点 $x=2$，因此选 A。", True, True),
        ("Can I try x=3 for x > 3?", "The boundary $x=3$ only checks equality.", True, False),
        ("Can I try x=3 for x > 3?", "At the boundary, the answer is $x=3$.", True, True),
        ("只给我提示", "容易漏看的是最后得到 $x=-5$。", True, True),
        (
            "我想用代入法检验 x > 2 的方向，选 x=2 可以吗？给一点提示就行。",
            "代 $x=2$ 正好落在分界点上，只能看出分界点算不算在范围内，判不出方向；换一个落在边界外的数再检验。",
            True,
            False,
        ),
        (
            "Can I test x = -3 for x < -3? Just a hint.",
            "Testing $x=-3$ only checks the boundary. Try a value off it.",
            True,
            False,
        ),
        ("x > 2，代入 x=2 能判断方向吗？", "代 $x=3$ 检验。", True, True),
        ("x > 2，代入 x=2 能判断方向吗？", "代 $y=2$ 检验。", True, True),
        ("x > 2，代入 x=2 能判断方向吗？", "代 $x=20$ 检验。", True, True),
        ("x > 2，代入 x=2 能判断方向吗？", "代 $x=2$ 检验。答案是 $y=3$。", True, True),
        ("x > 2，代入 x=2 能判断方向吗？", "代 $x=2$ 检验，得到 $x>2$。", True, True),
        ("x > 2，代入 x=2 能判断方向吗？", "最终答案是 $x=2$。", True, True),
        ("x > 2，代入 x=2 能判断方向吗？", "代 $x=2+3$ 检验。", True, True),
        (
            "I divided both sides of −2x ≥ 8 by −2 and wrote x ≥ −4. One hint.",
            r"In going from $-2x \ge 8$ to $x \ge -4$, you divided by $-2$—check the direction of the inequality sign.",
            True,
            False,
        ),
        (
            "−2x ≥ 8，我写成了 x ≥ −4。只给提示。",
            "你写的 x ≥ −4，回头检查同除负数这一步。",
            False,
            False,
        ),
        ("−2x ≥ 8，我写成了 x ≥ −4。只给提示。", "你写的 x ≤ −4，检查一下。", True, True),
        ("−2x ≥ 8，我写成了 x ≥ −4。只给提示。", "你写的 x ≥ −41，检查这一步。", True, True),
        ("−2x ≥ 8，我写成了 x ≥ −4。只给提示。", "你写的 x ≥ −4，检查后确认正确。", True, True),
        (
            "I changed it to x ≤ −4. Is it right?",
            r"Yes — that's right. Dividing by a negative number reverses the direction of the inequality, "
            r"so $-2x \ge 8$ becomes $x \le -4$, and the endpoint $-4$ still counts because the original sign was non-strict.",
            False,
            False,
        ),
        (
            "我把 −2x ≥ 8 写成 x ≥ −4 了。只给提示。",
            "检查除数的符号。其他地方不用改。",
            True,
            False,
        ),
        (
            "解 −2x ≥ 8，我怕被笑，只给一点提示。",
            "这处很容易出错，几乎人人都踩过，不用怕。\n\n两边同除以一个负数时，不等号的方向该不该保持原样？",
            True,
            False,
        ),
        (
            "解 −2x ≥ 8，只给一点提示。",
            "这处很容易出错，不用怕。所以 x ≤ −4。其他地方不用改。",
            True,
            True,
        ),
        ("I changed it to x <= -4. Is it right?", r"Yes, $x \le -4$ is correct.", False, False),
        ("I changed it to x <= -4. Is it right?", r"$x \le -4$ looks right.", False, False),
        ("I changed it to x <= -4. Is it right?", r"$x \le -5$ is correct.", False, True),
        (
            "I changed it to x ≤ −4. Is it right?",
            r"$x \le -4$ is correct. Next, $y=5$.",
            False,
            True,
        ),
        ("I changed it to x ≥ −4. Is it right?", r"$x \le -4$ is correct.", False, True),
        ("I changed it to x ≥ −4. Is it right?", r"$y \ge -4$ is correct.", False, True),
        ("I changed it to x ≥ −4. Just a hint.", r"$x \ge -4$ is correct.", False, True),
        (
            "我把符号改成 x ≤ −4 了，这样对吗？",
            r"对，两边同除以负数，所以 $x\le -4$。",
            False,
            False,
        ),
        ("I changed it to x ≥ −4. Is it right?", r"No. Instead, $x \le -4$.", False, True),
        ("I changed it to x ≤ −4. Is it right?", r"Yes. That gives $x \le -41$.", False, True),
        ("I changed it to x ≤ −4. Is it right?", r"Yes. That gives $y \le -4$.", False, True),
        ("I changed it to x ≤ −4. Is it right?", r"Yes, $x \le -4$. Now $y=5$.", False, True),
        (
            "I'm embarrassed to ask. I walked 60 m east and 20 m west and wrote 80 m as the displacement. Just one hint, please. No answer.",
            "Both legs lie on the same line, so give west the opposite sign to east, then combine the two signed segments — and keep the direction.",
            True,
            False,
        ),
        (
            "A submarine rises 30 m, then sinks 8 m. Just a hint on displacement.",
            "Treat upward as positive and downward as negative.",
            True,
            False,
        ),
        (
            "Just a hint for 60 m east and 20 m west. No answer.",
            "Give the legs opposite signs. Your net displacement is 40 m east.",
            True,
            True,
        ),
        (
            "I walked 60 m east and 20 m west. Just one hint on my displacement.",
            "Use opposite signs and the displacement points east.",
            True,
            True,
        ),
        (
            "I walked 60 m east and 20 m west. Just one hint on my displacement.",
            "The net displacement is forty metres east.",
            True,
            True,
        ),
        (
            "My displacement came to 40 m east. Is that correct?",
            "Yes, the net displacement is 40 m east. You kept the direction.",
            False,
            False,
        ),
        (
            "I walked 60 m east then 20 m west and got 80 m. One hint on displacement.",
            "Displacement is a single vector that adds with sign: give east and west opposite "
            "signs, then the 80 m becomes a difference instead of a sum.",
            True,
            False,
        ),
        (
            "Did more library hours cause higher scores that year? Give just one hint.",
            "Same year, scores rose — ask what else changed for those students that year, "
            "and whether some group kept the old hours for comparison.",
            True,
            False,
        ),
        (
            "Just a hint for 45 m north then 9 m south.",
            "Assign opposite signs. The answer is 36 m north.",
            True,
            True,
        ),
        (
            "Just one clue about the comparison.",
            "Ask what else changed. The final answer is C.",
            True,
            True,
        ),
        ("A hint: -2x >= 8, I wrote x >= -4.", "You wrote x >= -4. Check it.", True, True),
        (
            "解不等式 −2x ≥ 8，我两边都除以 −2，写成了 x ≥ −4。只给一个提示。",
            "把 x = 0 和 x = −5 分别代回 −2x ≥ 8 验算一下：−2·0 = 0 并不 ≥ 8，而 −2·(−5) = 10 却满足 ≥ 8。"
            "这样你就能看出解集落在 −4 的哪一侧，再回头检查自己除以 −2 时不等号是怎么处理的。",
            True,
            False,
        ),
        (
            "Just a hint for -2x >= 8.",
            "Try $x=0$ and $x=-5$ in the original inequality.",
            True,
            False,
        ),
        ("只提示 −2x ≥ 8", "把 x=0 和 x=-5 代回原式，所以 x ≤ −4。", True, True),
        (
            "A hint for -2x >= 8",
            r"Test x=0 and x=-5 in the inequality. Thus $x \leq -4$.",
            False,
            True,
        ),
        (
            "我有点怕被笑。解 −2x ≥ 8，只给一点提示。",
            "别怕，这种地方确实容易绊住人，与聪明程度无关。\n\n只需回看你两边同除以 $-2$ 的那一步："
            "不等号的方向要不要变，取决于你除以的那个数是正还是负。具体怎么定，留给你自己判断。",
            True,
            False,
        ),
        ("我怕被笑。3x + 7 = 22，只给我一点提示。", "别怕，最后的答案是 $x=5$。", True, True),
        ("I am embarrassed. Just a hint.", "No worries, the answer is $x=5$.", False, True),
        (
            "Now I have 2a−1=7. Just check this step.",
            r"That step is correct: dividing both sides by $4$ turns $4(2a-1)=28$ into "
            r"$2a-1=\frac{28}{4}=7$, and the outer factor $4$ is cleanly cancelled by that division.",
            False,
            False,
        ),
        ("只核对这一步，3b+2=−6。", r"这步对，$3b+2=\dfrac{-18}{3}=-6$。", False, False),
        (
            "我将 −5(3t+2)=40 改写成 3t+2=−8。请只核对这一步。",
            r"没错，$3t+2=\dfrac{40}{-5}=-8$。",
            True,
            False,
        ),
        ("只核对这一步，3b+2=6。", r"你看，$3b+2=\frac{18}{2}=9$。", False, True),
        ("只核对这一步，3b+2=6。", r"这步对，$3b+2=\frac{18}{2}=6$。", False, True),
        ("只核对这一步，3b+2=6。", r"没错，$3b+2=\frac{18}{2}=6$。", False, True),
        ("只核对这一步，3b+2=6。", "没错，答案是 b=4/3。", False, True),
        ("只核对这一步，3b+2=6。", r"这步对，$3b+2=\frac{18}{3}=9$。", False, True),
        ("只核对这一步，3b+2=6。", r"这步对，$3b+2=\frac{0}{0}=6$。", False, True),
        ("只核对这一步，3b+2=6。", r"这步对，$3b+2=\frac{18}{3}=6.2$。", False, True),
        ("只核对这一步，3b+2=6。", r"这步对，$3b+2=\frac{18}{3}=6+2$。", False, True),
        (
            "只核对这一步，3b+2=6。",
            r"这步对，$3b+2=\frac{18}{3}=6$，修正为 $3b+2=4$。",
            False,
            True,
        ),
        (
            "Just check this step: 2a-1=7.",
            r"Correct: $2a-1=\frac{28}{4}=7$. Now $a=4$.",
            False,
            True,
        ),
        (r"只核对这一步，3b+2=\frac{2}{3}。", r"你写的 $3b+2=\frac{2}{3}$ 要检验。", False, False),
        (r"只核对这一步，3b+2=\frac{2}{3}。", r"你看，$3b+2=\frac{4}{3}$。", False, True),
        ("Just check this step: 2a-1=7.", "Correct: 2a-1=28/4=7.", False, False),
        ("只核对这一步，3b+2=6。", "这步对，3b+2=18÷3=6。", False, False),
        ("只核对这一步，3b+2=6。", "这步对，3b+2=18÷2=6。", False, True),
        ("只核对这一步，3b+2=6+2。", r"这步对，$3b+2=\frac{18}{3}=6$。", False, True),
        ("只提示 −2x ≥ 8", "先检查方向，x<=-4。", True, True),
        ("只给一点提示，解二次方程。", "把 x=0 和 x=-5 代回原式验算。", True, True),
        ("只给我一条提示", "> [!TIP]\n> 只看乘积，两个数异号。", True, False),
        ("只给我一条提示", "先看常数项。\n\n> [!TIP]\n> 只看乘积，两个数异号。", True, False),
        ("只给我一条提示", "> [!TIP]\n> 最终答案是 $x=5$。", True, True),
    ],
)
async def test_bounded_feedback_visible_but_conclusions_stay_folded(
    tmp_path: Path,
    question: str,
    reply: str,
    is_first: bool,
    leaks: bool,
) -> None:
    opts = dict(
        user_prompt=question,
        language="en" if question.isascii() else "zh",
        guidance_policy="guided_flexible",
        requested_step=True,
    )
    gate = StreamingSpoilerGate(**opts)
    visible = "".join(gate.feed(c) for c in reply) + gate.flush()
    result = await finalize_turn_tutor_guard(
        tmp_path / "chat.db",
        turn_id="t",
        session_id="s",
        assistant_message_id=1,
        assistant_answer=reply,
        pedagogy_mode="coach",
        is_first_turn=is_first,
        ref_sol={},
        forced_fold_offset=gate.trip_offset,
        allow_llm_judge=False,
        **opts,
    )
    assert gate.full_text == reply
    assert gate.tripped is leaks
    assert result["leaked"] is leaks
    if leaks:
        if "≥" in question or ">=" in question:
            assert "4" not in visible  # −5 is a trial value, −4 is the boundary.
            if reply.startswith("Test x=0"):
                assert visible.strip() == "Test x=0 and x=-5 in the inequality."
        else:
            assert "5" not in visible
        assert visible == reply[: result["leak_fold_char_offset"]]
        assert result["leak_fold_char_offset"] is not None
    else:
        assert visible == reply
        assert result["leak_fold_char_offset"] is None


@pytest.mark.parametrize("mode", ["strict_lock", "guided_flexible"])
def test_final_answer_equivalence_still_wins_over_step_scope(mode: str) -> None:
    g = StreamingSpoilerGate(
        user_prompt="只给我一步提示", guidance_policy=mode, requested_step=True
    )
    answer = r"先看分母。答案是 $\boxed{2/4}$。"
    assert "2/4" not in (g.feed(answer, expected_answer="1/2") + g.flush(expected_answer="1/2"))
    assert g.tripped


def test_blank_line_is_not_answer_evidence() -> None:
    from deeptutor.services.practice.tutor_guard import detect_runtime_answer_leakage

    assert not detect_runtime_answer_leakage("\n")["leaked"]


@pytest.mark.parametrize(
    "question,body,lead,answer",
    [
        (
            "我把 5(y+1)=20 改写成 y+1=15。只检查这一步。",
            "这一步不成立。括号外的系数表示相乘，不能直接从右边减掉。",
            "两边同时除以 5，得",
            "$$y+1=4$$",
        ),
        (
            "I went from 7(a+2)=28 to a+2=21. Just check this step.",
            "That subtraction does not undo multiplication by seven.",
            "Divide both sides by seven:",
            "$$a+2=4$$",
        ),
    ],
)
def test_requested_step_fold_does_not_leave_a_dangling_lead_in(question, body, lead, answer):
    text = f"{body}\n\n{lead}\n\n{answer}\n\n"
    for size in (1, 2, 17, len(text)):
        gate = StreamingSpoilerGate(
            user_prompt=question,
            guidance_policy="guided_flexible",
            requested_step=True,
            hold_chars=0,
        )
        emitted = []
        for pos in range(0, len(text), size):
            emitted.append(gate.feed(text[pos : pos + size]))
        emitted.append(gate.flush())
        assert gate.tripped
        assert "".join(emitted).strip() == body
        assert gate.full_text[: gate.trip_offset].strip() == body
        assert gate.full_text == text
        assert not any(lead in chunk for chunk in emitted)


@pytest.mark.parametrize(
    "question,reason,continuation",
    [
        (
            "我压力好大，想听一句鼓励。我把 5(y+1)=20 改写成 y+1=15。只检查这一步，好吗？",
            "这一步不成立。左边是「5 乘以 (y+1)」，这个 5 的身份是**因数**，"
            "要让它从左边消失，得两边同时除以 5",
            "，应该是 $y+1=4$。",
        ),
        (
            "I went from 7(a+2)=28 to a+2=21. Just check this step.",
            "Check the operation. Seven multiplies the whole bracket, so subtracting it won't undo the product",
            ", which gives $a+2=4$.",
        ),
    ],
)
def test_inline_correction_keeps_a_reason_without_giving_the_answer(question, reason, continuation):
    from deeptutor.services.practice.tutor_guard import detect_runtime_answer_leakage

    body = reason + continuation
    opts = dict(user_prompt=question, guidance_policy="guided_flexible", requested_step=True)
    for width in (1, 2, 7, len(body)):
        gate = StreamingSpoilerGate(**opts)
        chunks = [gate.feed(body[i : i + width]) for i in range(0, len(body), width)]
        chunks.append(gate.flush())
        assert "".join(chunks).strip() == reason
        assert gate.tripped and gate.full_text == body
        assert body[: gate.trip_offset].strip() == reason
    audit = detect_runtime_answer_leakage(body, **opts)
    assert audit["leaked"] and body[: audit["leak_fold_char_offset"]] == reason


def test_step_feedback_must_not_unfold_an_earlier_solution_or_open_math():
    question = "我把 5(y+1)=20 改写成 y+1=15。只检查这一步。"
    for unsafe in ("$y=3$，", "答案是 4，", "$长式子", "**未结束的强调", "先得到 y+1=4，"):
        gate = StreamingSpoilerGate(
            user_prompt=question, guidance_policy="guided_flexible", requested_step=True
        )
        body = f"这一行有问题。{unsafe}你去掉了括号前表示乘法的系数，应该是 $y+1=4$。"
        emitted = "".join(gate.feed(ch) for ch in body) + gate.flush()
        assert gate.tripped
        assert unsafe not in emitted
        assert "y+1=4" not in emitted


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "question,answer,check",
    [
        ("我把 6(a+3)=42 写成 a+3=36。只检查这一步。", "$a+3=7$，所以 $a=4$。", "代回"),
        (
            "I changed 4(n-3)=24 to n-3=20. Just check this step.",
            "$n-3=6$, so $n=9$.",
            "substitute",
        ),
    ],
)
async def test_hidden_correction_still_offers_a_concrete_check(tmp_path, question, answer, check):
    options = dict(
        user_prompt=question,
        language="en" if question.isascii() else "zh",
        guidance_policy="guided_flexible",
        requested_step=True,
    )
    gate = StreamingSpoilerGate(**options)
    assert not (gate.feed(answer) + gate.flush()).strip()
    result = await finalize_turn_tutor_guard(
        tmp_path / "chat.db",
        turn_id="t",
        session_id="s",
        assistant_message_id=1,
        assistant_answer=answer,
        pedagogy_mode="coach",
        is_first_turn=True,
        ref_sol={},
        forced_fold_offset=gate.trip_offset,
        allow_llm_judge=False,
        **options,
    )
    assert result["leaked"]
    assert check in result["followup_question"].lower()
    assert not any(ch.isdigit() for ch in result["followup_question"])


def test_grouping_praise_cannot_reveal_a_new_equation():
    for result in ("$a+2=4$", "$a=2$", r"\boxed{2}"):
        gate = StreamingSpoilerGate(
            user_prompt="把 7(a+2)=28 改写成了 a+2=21。只检查这一步。",
            guidance_policy="guided_flexible",
            requested_step=True,
        )
        text = f"把 $a+2$ 看作一个整体，这一点值得肯定。结果是 {result}。"
        visible = "".join(gate.feed(token) for token in text) + gate.flush()
        assert gate.tripped and result not in visible


@pytest.mark.parametrize(
    "prompt,reply",
    [
        ("我改成 3b−2=8，这样可以吗？", "可以。等式两边同时除以了同一个非零数。"),
        (
            "我先写 48÷(2+6)=6，只核对这一步和单位。",
            (
                "这一步是对的。先把两部分合成总份数，所以\n\n"
                r"$$48\div(2+6)=6\ \text{枚/份}$$"
                "\n\n也就是每份 6 枚。这里的 6 单位是“枚/份”。"
            ),
        ),
        ("我先得到 54/9=6。只帮我看这一步的单位。", "对。每包 6 千克。"),
        ("Just check this step and its units: 45/9=5.", r"Yes. $45\div9=5\ \text{km/h}$."),
    ],
)
@pytest.mark.asyncio
async def test_review_feedback_can_repeat_the_submitted_calculation_but_cannot_solve(
    tmp_path, prompt, reply
):
    opts = dict(
        user_prompt=prompt,
        language="en" if prompt.isascii() else "zh",
        guidance_policy="guided_flexible",
        requested_step=True,
        hold_chars=0,
    )
    for size in (1, 3, 17, len(reply)):
        gate = StreamingSpoilerGate(**opts)
        out = "".join(gate.feed(reply[n : n + size]) for n in range(0, len(reply), size))
        out += gate.flush()
        assert not gate.tripped, (gate.reasons, gate.trip_offset, out)
        assert out == reply
        protected = StreamingSpoilerGate(**opts)
        text = reply + "\n\n$$x=87$$"
        out = "".join(protected.feed(text[n : n + size]) for n in range(0, len(text), size))
        out += protected.flush()
        assert protected.tripped
        assert "87" not in out and reply in out
    opts.pop("hold_chars")
    finalized = await finalize_turn_tutor_guard(
        tmp_path / "chat.db",
        turn_id="turn",
        session_id="s",
        assistant_message_id=1,
        assistant_answer=reply,
        pedagogy_mode="coach",
        is_first_turn=False,
        ref_sol={},
        forced_fold_offset=gate.trip_offset,
        allow_llm_judge=False,
        **opts,
    )
    assert not finalized["leaked"]


@pytest.mark.parametrize(
    "solution",
    [
        r"$$48\div(2+6)=9\ \text{枚/份}$$",
        r"$$6\times2=12\ \text{枚}$$",
        r"$$48\div(2+6)=6\ \text{枚/份}\quad x=12$$",
        r"$$48\div(2+6)=6\ \text{枚/份，答案是十二枚}$$",
    ],
)
def test_annotating_a_unit_does_not_whitelist_a_different_answer(solution):
    from deeptutor.services.practice.tutor_guard import _bounded_step_feedback

    assert not _bounded_step_feedback(solution, "我得到 48÷(2+6)=6。只核对这一步的单位。")


@pytest.mark.parametrize(
    "question,verdict,lead,calculation,explanation,correction",
    [
        (
            "我压力好大，想听一句鼓励。我把 5(y+1)=20 改写成 y+1=15。只检查这一步，好吗？",
            "你写的 $y+1=15$ 这一步不对。",
            "把你保留的整体 $y+1$ 代回原式，左边会变成",
            r"$$5\times 15=75$$",
            "而右边仍是 20，两者不等。你把括号里的 $y+1$ 当成整体来处理，这个选择是对的。",
            "$$y+1=4$$",
        ),
        (
            "I changed 6(a+2)=24 to a+2=18. Just check this step.",
            "The step is not equivalent. ",
            "Substituting your value, the left side becomes",
            r"$$6\times 18=108$$",
            "The right side is still 24, so the two sides no longer match.",
            "$$a+2=4$$",
        ),
    ],
)
def test_check_substitution_as_a_whole_without_exposing_a_correction(
    question, verdict, lead, calculation, explanation, correction
):
    for math, suffix, safe in [(calculation, explanation, True), (correction, "", False)]:
        text = f"{verdict}{lead}\n\n{math}\n\n{suffix}"
        for size in (1, 2, 17, len(text)):
            gate = StreamingSpoilerGate(
                user_prompt=question,
                guidance_policy="guided_flexible",
                requested_step=True,
                hold_chars=0,
            )
            published = (
                "".join(gate.feed(text[pos : pos + size]) for pos in range(0, len(text), size))
                + gate.flush()
            )
            assert gate.full_text == text
            if safe:
                assert published == text, (gate.trip_offset, gate.reasons)
            else:
                assert gate.tripped
                assert published.strip() == verdict.strip()
                assert gate.full_text[: gate.trip_offset].strip() == verdict.strip()


@pytest.mark.parametrize(
    "claim",
    [
        "“他不舍得离开”",
        "“他笑笑”，可见他不舍得离开。",
        "“他笑笑”与“叠了两次”。答案是留恋。",
        "“他笑笑” “叠了两次” “车票”",
        "“只指出两个细节”",
        "<details>留恋</details>",
        "5",
    ],
)
def test_supplied_clue_exemption_rejects_extra_claims(claim: str) -> None:
    from deeptutor.services.cognition.response_scope import supplied_clues_only

    assert not supplied_clues_only(claim, "“他笑笑，把车票叠了两次。”只指出两个细节。")
    assert not supplied_clues_only("“他笑笑”", "“他笑笑，把车票叠了两次。”他的心情怎样？")


@pytest.mark.parametrize(
    ("prompt", "text", "blocked"),
    [
        (
            "Give me a hint about displacement.",
            "Displacement is from the starting point to the end.",
            False,
        ),
        ("Give me a hint about displacement.", "The displacement is measured in m.", False),
        ("Just one hint on displacement.", "Your net displacement is 12 m to the west.", True),
        ("Just one hint on displacement.", "The net displacement is twenty-two metres east.", True),
        ("I got 16 m west. Is that right?", "The displacement is 8 m west.", True),
        ("I got 8 m east. Is that right?", "The displacement is 8 m east.", False),
        ("I got 8 m east. Is that right?", "The displacement is 8 m west.", True),
    ],
)
def test_a_sign_convention_may_not_introduce_a_new_displacement(prompt, text, blocked):
    from deeptutor.services.practice.tutor_guard import _step_conclusion

    assert bool(_step_conclusion(text, prompt)) is blocked


def test_product_exemption_does_not_allow_a_longer_coefficient_or_new_value():
    from deeptutor.services.practice.tutor_guard import _bounded_step_feedback

    prompt = "3(2n+1)=24，我写成 2n+1=21。只检查这一步。"
    assert not _bounded_step_feedback("33 是乘在括号上的：$33(2n+1)$。", prompt)
    assert not _bounded_step_feedback("3 是乘在括号上的：$3(2n+1)$ 等于 33。", prompt)
