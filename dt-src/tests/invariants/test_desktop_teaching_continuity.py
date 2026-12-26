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


@pytest.mark.parametrize(
    "first,question,language,needed",
    [
        (
            "横轴是水平距离，纵轴是山路的高度。用两句话解释斜率。",
            "那我在路上站住了呢？",
            "zh",
            ("位置不变", "速度为零", "横轴", "时间"),
        ),
        (
            "In two sentences, what is the slope of the position vs time graph of a cart?",
            "What if the cart comes to a stop?",
            "en",
            ("position stays constant", "velocity is zero", "time", "axes"),
        ),
        (
            "",
            "滑雪者停下时，位置对时间图的斜率怎样？用一句话回答。",
            "zh",
            ("位置不变", "速度为零", "横轴", "时间"),
        ),
        (
            "",
            "Describe the slope of the height vs distance plot if I stop walking. Use two sentences.",
            "en",
            ("position stays constant", "velocity is zero", "time", "axes"),
        ),
    ],
)
def test_motion_graph_uses_the_plotted_variables(first, question, language, needed):
    from deeptutor.services.cognition.response_scope import brief_reply_goal

    history = [{"role": "user", "content": first}] if first else []
    assert turn_reply_scope(question, history) == "brief"
    note = brief_reply_goal(question, history, language)
    assert all(term in note for term in needed)


@pytest.mark.parametrize(
    "question",
    [
        "A stop sign is painted on a wall. Explain the slope of its edge in one sentence.",
        "A 'stop' order on a stock chart. Give the slope in one sentence.",
        "In two sentences, explain stopping a background job.",
        "What is the slope at a stationary point of a height curve? Use one sentence.",
        "The bus is stationary. Explain its ticket price in two sentences.",
        "另一个问题。停电的原因是什么？用两句话。",
        "用两句话介绍一下斜率为零的直线。",
        "How can I stop? Give a short counterexample.",
    ],
)
def test_motion_graph_excludes_other_topics_and_respects_fresh_requests(question):
    from deeptutor.services.cognition.response_scope import brief_reply_goal

    previous = [{"role": "user", "content": "Explain position vs time slope in two sentences."}]
    for language in ("en", "zh"):
        note = brief_reply_goal(question, previous, language)
        assert "velocity" not in note and "速度" not in note


def test_padded_decimal_in_an_everyday_example_is_attributed_to_the_correct_operand():
    from deeptutor.services.practice.math_verifier import decimal_comparison_note

    note = decimal_comparison_note("0.4 为什么比 0.35 大？只用一个生活例子。", [])
    assert "0.4 写成 0.40" in note and "生活例子" in note
    note = decimal_comparison_note("Compare 0.68 and 0.7 in a real-life example.", [], "en")
    assert "0.7 as 0.70" in note and "example" in note
    assert not decimal_comparison_note("Compare 0.68 and 0.7 in feet.", [], "en")


@pytest.mark.parametrize(
    "first,check,expand",
    [
        ("我需要一个提示。", "我改过了，这一步可以吗？", "这一步可以吗？请完整解出未知数。"),
        ("先不给答案。", "那我换个符号，这样行吗？", "请直接给出答案。"),
        ("One small hint.", "Is this step valid?", "Now please give me the full solution."),
        ("Just a hint.", "Does this look right?", "Can you give me the answer now?"),
    ],
)
def test_verdict_only_follows_a_hint_but_not_a_change_of_task(first, check, expand):
    from deeptutor.services.cognition.response_scope import checks_own_step

    history = [{"role": "user", "content": first}]
    assert turn_reply_scope(check, history) == "hint"
    assert checks_own_step(check)
    assert turn_reply_scope(check) != "hint"
    assert turn_reply_scope(expand, history) != "hint"
    assert turn_reply_scope("下周可以吗？", history) != "hint"
    assert turn_reply_scope("Is this meeting valid?", history) != "hint"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("请给我一条选证据的提示，不要代写。", True),
        ("给一个关于反例的提示。", True),
        ("给一条检查量纲的小提示。", True),
        ("不要给一条选证据的提示。", False),
        ("请给一条建议，省去详细的提示。", False),
        ("请给一条完整的提示词。", False),
        ("请给出问题的提示信息和错误码。", False),
    ],
)
def test_a_hint_can_have_a_subject(text, expected):
    assert (turn_reply_scope(text) == "hint") is expected


def _stream_check(question, pieces):
    from deeptutor.services.cognition.response_scope import HintBodyStream

    policy = HintBodyStream(question)
    published = []
    for piece in pieces:
        published.append(policy.feed(piece, published))
    published.append(policy.feed("", published, final=True))
    return "".join(published)


@pytest.mark.parametrize(
    "request_text,verdict,separator,continuation",
    [
        ("只核对这一步。", "括号里的项保留对了。", "；", "后面只需要两边除以 7。"),
        ("只帮我检查这一步。", "这里加错了。", "。", "接下来，你可以先移项。"),
        ("请只核对这一步。", "乘回去结果与原式相符。", "。", "下一步需要解出未知数。"),
        ("这一步可以吗？", "对，两边同乘了正数。", "。\n\n", "接下来，除去系数。"),
        ("Just check this step.", "You're right.", ". ", "Now you can divide both sides by 3."),
        ("Is this step valid?", "The sign is correct.", "; ", "then you can solve for it."),
        ("Only check my step.", "It is valid.", ". ", "Your next step is to subtract 5."),
    ],
)
def test_stop_at_follow_on_instructions_even_with_inline_punctuation(
    request_text, verdict, separator, continuation
):
    given = verdict[:-1] + separator + continuation
    for i in range(len(given) + 1):
        assert _stream_check(request_text, [given[:i], given[i:]]) == verdict
    assert _stream_check(request_text, list(given)) == verdict
    compound = request_text + " Then give a hint for the next step."
    assert _stream_check(compound, list(given)) == given


@pytest.mark.parametrize(
    "text",
    [
        "Yes. The next term is 2.5 times the first.",
        "保留原式。例如，横坐标 1.5 没有变化。",
        "对。接下来的定义包含两个条件。",
        "保留这句话中的引号。“接下来，你可以”是原文。",
        "示例\n~~~txt\nA; then you can call f().\n~~~",
        "Check the string " + chr(96) + "x; then you can" + chr(96) + " in the report.",
    ],
)
def test_keep_feedback_prose_examples_and_code(text):
    assert _stream_check("Only check my step.", list(text)) == text


@pytest.mark.parametrize(
    "text,lang,limit",
    [
        ("只用两句话解释，不出题。", "zh", "2 句话"),
        ("不要出题，用一句话说明理由。", "zh", "1 句话"),
        ("Explain in two sentences, no quiz.", "en", "2 sentences"),
    ],
)
def test_no_quiz_keeps_the_requested_length(text, lang, limit):
    from deeptutor.services.cognition.response_scope import explain_only_goal

    assert turn_reply_scope(text) == "explain_only"
    assert limit in explain_only_goal(text, lang)
    assert turn_reply_scope("如果不出题会有什么影响？") != "explain_only"


@pytest.mark.parametrize(
    "request_text",
    [
        "“他在手账第七页写了再见，却迟迟没有合上本子。”只提醒我该对照哪两处文字，结论留给我。",
        "Analyze the passage “She wrote her name on page 9, then tore it out.” Just point out the two contrasting phrases.",
        "「课本掉进水里，哥哥却笑了。」请只指出要对比的两个细节，不要帮我下结论。",
    ],
)
def test_quoted_scene_does_not_turn_a_request_for_textual_clues_into_a_page_lookup(request_text):
    from deeptutor.core.grounding import should_withhold_local_tools, turn_guard_notice

    assert turn_reply_scope(request_text) == "hint"
    assert turn_guard_notice(user_text=request_text) == ""
    assert should_withhold_local_tools(user_text=request_text)


@pytest.mark.parametrize(
    "request_text",
    [
        "“她没来。”分析这句话，结合教材第 9 页的例子。",
        "Analyze “He waited on page 7.” Which page is the quote from?",
        "请查教材第 8 页。只对照“他没回答”和“他关了门”。",
        "分析“这是他在第七页写的话”。能核实出处吗？",
        "Please find page 4 of the textbook.",
        "“请查第七页”",
    ],
)
def test_real_references_keep_the_missing_book_notice(request_text):
    from deeptutor.core.grounding import turn_guard_notice

    assert turn_guard_notice(user_text=request_text)
    assert turn_guard_notice(user_text=request_text, reading_material_id="book") == ""


@pytest.mark.parametrize(
    "request_text,body,continuation",
    [
        (
            "Just one hint.",
            "Subtract the constant from both sides to keep the balance",
            ", before you divide by 6.",
        ),
        (
            "Give me one hint.",
            "Think about how the sides balance",
            ", then you can simplify both sides.",
        ),
        ("只给一个提示。", "先想想哪一个量没有变", "，然后你可以列方程。"),
        ("请只核对这一步。", "换算的单位和等号两边的值都对", "，接下来继续解出未知数。"),
    ],
)
def test_hint_ends_before_a_second_unsolicited_instruction(request_text, body, continuation):
    output = body + continuation
    wanted = body + ("." if request_text.isascii() else "。")
    for n in range(len(output) + 1):
        assert _stream_check(request_text, [output[:n], output[n:]]) == wanted
    assert _stream_check(request_text, list(output)) == wanted


@pytest.mark.parametrize(
    "body",
    [
        "Before you divide by 3, which operation must come first?",
        "Check for zero before you divide by this expression.",
        "Look at how the author uses the phrase “before you divide by 2”.",
        "先把已知条件写在一边，然后你可以吗？",
        "In `if x, then you can` the condition starts before the comma.",
    ],
)
def test_hint_preserves_an_integral_caution_example_or_question(body):
    assert _stream_check("Just one hint.", list(body)) == body


@pytest.mark.parametrize(
    "prompt,language",
    [
        ("有点不好意思。我写了 x > -5。只给一点提示，不要答案。", "zh"),
        ("只指出对照的两个细节，结论留给我。", "zh"),
        ("横轴是距离，纵轴是高度。请用两句话说明斜率。", "zh"),
        ("I am stuck. Just one clue about where to start, please.", "en"),
        ("Why does it feel colder? Two sentences for a beginner, without a quiz.", "en"),
        ("现在请完整解出 a 并代回检查。", "zh"),
        ("Now solve for a and check by substitution.", "en"),
        ("Now show the full calculation and check the result in the original situation.", "en"),
    ],
)
def test_short_requests_do_not_compete_with_default_novice_expansion(prompt, language):
    from deeptutor.services.cognition.pedagogy_policy import (
        ContextOverrideSignal,
        TopicMasterySignal,
        compile_interaction_policy,
    )

    def policy(text):
        return compile_interaction_policy(
            context=ContextOverrideSignal(user_text=text, recent_error_or_stuck=True),
            topic_mastery=TopicMasterySignal(level="novice"),
            base_pedagogy="coach",
            language=language,
        )

    guided, normal = policy(prompt), policy("Explain conservation of energy.")
    assert "EXPAND:" in normal.prompt_block.turn_delta
    assert "EXPAND:" not in guided.prompt_block.turn_delta
    assert not guided.prefer_worked_example and not guided.append_closing_probe
    assert not guided.require_analogy_with_boundary and not guided.analogy_bridge_enabled
    assert guided.enable_spoiler_gate == normal.enable_spoiler_gate
    assert guided.prompt_block.snapshot_base == normal.prompt_block.snapshot_base


def test_sentence_request_and_ceiling_are_different_and_do_not_match_an_object_of_study():
    from deeptutor.services.cognition.response_scope import brief_reply_goal, explain_only_goal

    assert "最多" not in brief_reply_goal("用两句话说。", (), "zh")
    assert "最多 2 句" in brief_reply_goal("最多两句。", (), "zh")
    assert "2 sentences" in explain_only_goal("Why? Two sentences for a beginner, no quiz.", "en")
    assert "at most 2" in brief_reply_goal("At most two sentences.", (), "en")
    assert "at most" not in brief_reply_goal("Explain in two sentences.", (), "en")
    assert turn_reply_scope("Two sentences are grammatically incorrect. Identify both.") == ""
    assert turn_reply_scope("他写了两句话。为什么顺序会影响含义？") == ""


@pytest.mark.parametrize(
    "question,complete,extra",
    [
        (
            "“她说不在乎，却把票根收进信封里。”只指出值得对照的两个细节，让我自己解释。",
            "对照「说不在乎」和「把票根收进信封里」。",
            "\n\n前一句说的是态度，后一句表明她其实很在意。",
        ),
        (
            "Just identify the two phrases in ‘I forgot it, but kept her ticket’.",
            "Compare “I forgot it” and “kept her ticket”.",
            "\n\nThis shows that she still cares.",
        ),
    ],
)
def test_leave_an_inference_to_the_learner_after_quoting_both_requested_clues(
    question, complete, extra
):
    for cut in range(len(complete + extra) + 1):
        body = complete + extra
        assert _stream_check(question, [body[:cut], body[cut:]]).strip() == complete
    assert _stream_check(question, list(body)).strip() == complete
    # An introductory sentence followed by the second quotation must survive.
    separated = complete.replace("和", "\n\n和").replace(" and ", "\n\nand ")
    assert _stream_check(question, list(separated)) == separated
    assert _stream_check("How do those details fit together?", list(body)) == body


@pytest.mark.parametrize(
    "question,check,extra",
    [
        (
            "我把 8(x-2)=40 改成 x-2=32。只检查这一步。",
            "把等式左边看成一个整体是对的。代回去，左边是 256，和 40 不相等。",
            "订正的话，只要两边同时除以 8。",
        ),
        (
            "I replaced 3(y+1)=12 with y+1=9. Just check this step.",
            "The equation no longer balances because the left side is now 27.",
            "To correct it, divide both sides by three.",
        ),
    ],
)
def test_an_unrequested_correction_after_a_complete_step_check(question, check, extra):
    response = check + "\n\n" + extra
    for cut in range(len(response) + 1):
        assert _stream_check(question, [response[:cut], response[cut:]]).strip() == check
    assert _stream_check(question, list(response)).strip() == check
    assert _stream_check("I also need the solution.", list(response)) == response


@pytest.mark.parametrize(
    "language,question",
    [
        ("zh", "我写成 x+1=15，帮我看看。只检查这一步。"),
        ("en", "Just one hint about the sign."),
        ("zh", "只用两句话说清楚。"),
        ("en", "Why does this happen? Two sentences for a beginner, without a quiz."),
        ("en", "Show the full solution, including a check."),
        ("zh", "算出来，用总数和比例各核对一次。"),
    ],
)
def test_scoped_answers_do_not_inherit_a_second_walkthrough(language, question):
    from deeptutor.services.session.turns.executor import _format_answer_bands

    guidance = _format_answer_bands(has_material=False, user_text=question, language=language)
    assert "<details>" not in guidance
    assert "2–3" not in guidance
    assert "[原文]" in guidance
    assert "页码" in guidance or "page" in guidance


def test_task_scope_wins_over_optional_examples_but_not_over_citations():
    from deeptutor.services.cognition.response_scope import limited_tutoring_request
    from deeptutor.services.session.turns.executor import _format_answer_bands

    check = "Please solve this and check by substitution."
    assert limited_tutoring_request(check)
    assert not limited_tutoring_request("How should I check an invoice?")
    assert not limited_tutoring_request(check + " Include a second worked example.")
    grounded = _format_answer_bands(has_material=True, user_text=check, language="en")
    assert "[原文]" in grounded and "citation" in grounded


@pytest.mark.parametrize(
    "question,clues",
    [
        (
            "“嘴上说已经忘了，却把旧票根压平。”只圈出值得对照的两个细节。",
            "- “已经忘了”\n- “把旧票根压平”",
        ),
        (
            "Just identify two clues in ‘A folded map and a torn ticket’.",
            '1. "folded map"\n2. "torn ticket"',
        ),
    ],
)
def test_quoted_list_stops_even_without_sentence_punctuation(question, clues):
    reply = clues + "\n\n" + "Here is what they mean."
    for cut in range(len(reply) + 1):
        assert _stream_check(question, [reply[:cut], reply[cut:]]).strip() == clues
    assert _stream_check(question, list(reply)).strip() == clues


def test_no_extra_steering_when_the_learner_requests_a_verdict_only():
    check = "Correct. Subtracting the flat fee leaves only the cost of the visits."
    continuation = " From here, the remaining question is how many blocks of five fit."
    reply = check + continuation
    assert _stream_check("Just check this step.", list(reply)).strip() == check
    assert _stream_check("Just check this step and give me the next step.", list(reply)) == reply


@pytest.mark.parametrize(
    "text,language",
    [
        ("What does the slope of elevation against horizontal distance tell us?", "en"),
        ("The second graph plots height against distance. What does its slope mean?", "en"),
        (
            "The horizontal axis is distance and the vertical axis is pressure. Why is this slope negative?",
            "en",
        ),
        ("一张图的横轴是沿管道的位置，纵轴是水温。斜率的含义是什么？", "zh"),
    ],
)
def test_a_spatial_gradient_is_not_velocity(text, language):
    from deeptutor.services.practice.math_verifier import motion_quantity_note

    assert motion_quantity_note(text, language) == ""


def test_a_review_does_not_continue_after_the_reason():
    q = "那我改成 2a−1=7，这一步可以吗？"
    a = "这一步可以。等式两边除以同一个非零数，不会改变等式成立的条件"
    body = a + "；接下来解 2a−1=7 就行。"
    for i in range(len(body) + 1):
        assert _stream_check(q, [body[:i], body[i:]]).strip() == a + "。"
    assert _stream_check("请检查后再告诉我下一步。", list(body)) == body


@pytest.mark.parametrize(
    "question,review,tail",
    [
        (
            "我把 3(2n+1)=24 写成 2n+1=21。先只帮我看这一步，别接着解。",
            "3 乘的是整个括号。你的式子和这道题不符。",
            r"要拿掉外面这层 3，应当两边都除以 3，于是 $24\div 3=8$。",
        ),
        (
            "我写 900÷15=60，只核对这一步和单位。",
            "数值成立。单位是距离除以时间。\n\n"
            + r"$$900\text{ 米} \div 15\text{ 分} = 60\text{ 米/分}$$",
            "\n\n也就是说，60 后面要带“米/分”。",
        ),
        (
            "Just check this step and the unit.",
            "That step is correct: $23-5=18$ L. Subtracting volumes leaves litres.",
            "\n\n> [!KEY]\n> Divide those 18 L by the rate next.",
        ),
    ],
)
def test_review_only_stops_at_its_completed_check(question, review, tail):
    text = review + tail
    for i in range(len(text) + 1):
        assert _stream_check(question, [text[:i], text[i:]]).strip() == review
    assert _stream_check(question, list(text)).strip() == review
    assert _stream_check("Please show the whole solution.", list(text)) == text


def test_restating_a_unit_can_be_the_first_answer_to_that_part():
    body = "计算对了。\n\n$$18\\div 3=6$$\n\n也就是说，答案要带上米/秒。"
    assert _stream_check("我写 18÷3=6，只检查这一步和单位。", list(body)) == body


@pytest.mark.parametrize(
    "body",
    [
        "核对一下。\n\n> [!KEY]\n> 数值要乘回去检查。",
        "数值对了。\n\n$$18\\text{米} \\div 3=6$$\n\n也就是说，要补上米/秒。",
    ],
)
def test_review_does_not_stop_at_an_intro_or_unit_on_the_input_quantity(body):
    assert _stream_check("我写 18÷3=6，只检查这一步和单位。", list(body)) == body


@pytest.mark.parametrize(
    "review",
    [
        "这是我的推导，先只指出错在哪，我想自己改。",
        "3x=12 变成了 x=9，帮我看看，别往下算了。",
        "Only show me where I went wrong with this proof.",
        "Here is my attempt. Please check it, but don't solve the rest.",
    ],
)
def test_identifying_a_mistake_is_a_review_until_the_student_asks_for_more(review):
    from deeptutor.services.cognition.response_scope import checks_own_step, review_only

    assert turn_reply_scope(review) == "hint"
    assert checks_own_step(review) and review_only(review)
    assert turn_reply_scope(review + " Now give me the answer.") != "hint"


@pytest.mark.parametrize(
    "topic",
    [
        "别往下翻页，直接给出这一段的意思。",
        "How do I solve the rest?",
        "只想知道错误率是多少。",
        "不要只指出错在哪，告诉我答案。",
        "不要只指出错在哪。",
    ],
)
def test_nearby_phrases_do_not_turn_a_full_request_into_a_review(topic):
    assert turn_reply_scope(topic) != "hint"


_GROUP_HINT = "My solution was 4(2a−1)=28 → 2a−1=24. Could I have one hint? Please do not give the right result yet."


@pytest.mark.parametrize(
    "bad",
    [
        "Check what 28 becomes after the 4 is undone — a little larger than 24.",
        r"The 4 in front of $(2a-1)=28$ should be undone.",
        r"Try replacing the group: $4\times24=92$.",
        r"Just use $2a-1=7$ now.",
        "Yes, that step is correct.",
    ],
)
def test_check_a_group_hint_before_any_chunk_becomes_visible(bad):
    from deeptutor.services.cognition.response_scope import HintBodyStream

    for i in range(len(bad) + 1):
        stream = HintBodyStream(_GROUP_HINT, group_language="en")
        assert not stream.feed(bad[:i], [])
        assert not stream.feed(bad[i:], [])
        hint = stream.feed("", [], final=True)
        assert stream.ended and not stream.pending
        assert hint.endswith("?") and all(n in hint for n in ("24", "4", "28"))
        assert all(s not in hint for s in ("larger", "7", "92", "correct", "96"))


def test_group_review_uses_signed_witness_and_honours_scope():
    from deeptutor.services.cognition.response_scope import HintBodyStream
    from deeptutor.services.practice.signed_step import group_hint

    assert "4 × 24 = 96" in group_hint(_GROUP_HINT, "en")
    assert "no estimate" in group_hint(_GROUP_HINT, "en").lower()
    assert not group_hint("Give me a hint about x=3.", "en")
    assert "−" not in group_hint("我把 −4(2t+1)=28 写成 2t+1=−7。提示一下。", "zh")

    def render(q, answer, language="en"):
        policy = HintBodyStream(q, group_language=language)
        return policy.feed(answer, []) + policy.feed("", [], final=True)

    true_answer = "What happens if you multiply your proposed 24 by 4 and compare it with 28?"
    assert render(_GROUP_HINT, true_answer) == true_answer
    assert (
        render(_GROUP_HINT, r"Try checking $4\times24$ against 28.")
        == r"Try checking $4\times24$ against 28."
    )
    reverse = "我把 −4(2t+1)=28 写成 2t+1=−7。只核对这一步。"
    fixed = render(reverse, "这一步不对。", "zh-CN")
    assert "正确" in fixed and "(-4) × (-7) = 28" in fixed
    wrong = render(reverse.replace("−7", "7"), "这一步正确。", "zh")
    assert "不符" in wrong and "(-4) × 7 = -28" in wrong
    assert (
        render(_GROUP_HINT.replace("2a−1=24", "3a−1=24"), "Yes, that step is correct.")
        == "Yes, that step is correct."
    )
    # Strict tasks are not opted in by the session executor.
    assert (
        _stream_check(_GROUP_HINT, ["Yes, that step is correct."]) == "Yes, that step is correct."
    )
    full = "4(2a−1)=28 → 2a−1=24. Give me the full solution."
    assert render(full, "The correct value is 7.") == "The correct value is 7."


def test_keep_both_excerpts_when_the_tutor_supplies_punctuation_and_labels():
    from deeptutor.services.cognition.response_scope import supplied_clues_only
    from deeptutor.services.practice.tutor_guard import StreamingSpoilerGate

    ask = "“他在信的第二页说不在意，却把退回的信封抚平了三次。”请只指出值得对比的两个细节，让我自己推断心情。"
    body = "这两个细节可以并排放在一起看：\n\n- 他说：“他在信的第二页说不在意。”\n- 信封的状态：“却把退回的信封抚平了三次。”\n\n他说“不在意”，答案是他舍不得。"
    for n in range(len(body) + 1):
        clues = _stream_check(ask, [body[:n], body[n:]])
        assert supplied_clues_only(clues, ask)
        gate = StreamingSpoilerGate(
            user_prompt=ask,
            guidance_policy="guided_flexible",
            requested_step=True,
            language="zh",
        )
        assert gate.feed(clues) + gate.flush() == clues
        assert gate.trip_offset is None
        assert "第二页说不在意" in clues and "抚平了三次" in clues and "答案" not in clues
    assert not supplied_clues_only(_stream_check(ask, [body.replace("三次", "四次")]), ask)
    assert not supplied_clues_only(
        _stream_check(ask, [body.replace("却把退回的信封抚平了三次", "他在信的第二页说不在意")]),
        ask,
    )


@pytest.mark.parametrize(
    "request_text",
    [
        "What does a slope of 0.12 mean? Use two sentences for a beginner.",
        "Use at most 2 sentences to explain how sound travels.",
        "Explain it using two sentences.",
        "Can you keep it to two sentences?",
    ],
)
def test_direct_english_sentence_limits_preempt_warmup(request_text):
    from deeptutor.services.cognition.response_scope import brief_reply_goal

    assert turn_reply_scope(request_text) == "brief"
    assert "2 sentences" in brief_reply_goal(request_text, [], "en")
    assert turn_reply_scope("What is the use of two sentences in this stanza?") != "brief"
    assert turn_reply_scope("Explain the two sentences in this paragraph.") != "brief"


def test_height_difference_alone_does_not_specify_the_direction_of_travel():
    from deeptutor.services.cognition.response_scope import brief_reply_goal, explain_only_goal

    zh = "两端相差 30 厘米，水平相距 3 米。高度差除以距离是什么意思？用两句话。"
    en = "Two ends differ in height by 30 cm over 3 m of horizontal distance. Use two sentences."
    assert "方向" in brief_reply_goal(zh, [], "zh")
    assert "direction" in explain_only_goal(en, "en")
    assert "direction" not in brief_reply_goal("Define distance in one sentence.", [], "en")
    for question in (
        "The ends of a bridge differ in height by 45 cm and are 9 m apart horizontally. "
        "Explain what 45 divided by 9 means in two sentences.",
        "Two supports have different heights and are 6 m apart horizontally. Explain in two sentences.",
    ):
        note = brief_reply_goal(question, [], "en")
        assert "direction" in note and "difference" in note
    generic = brief_reply_goal(
        "A trail has slope 0.2. What does this mean? Use two sentences.", [], "en"
    )
    assert "given interval" in generic and "endpoints" not in generic
    assert "给出区间" in brief_reply_goal("已知坡度为 0.2，表示什么？用两句话。", [], "zh")


def test_totals_call_for_an_explicit_average_with_no_constant_rate_assumption():
    from deeptutor.services.cognition.response_scope import brief_reply_goal

    en = "An access road rises 9 m over 300 m of horizontal distance. Explain 9 / 300 in one sentence."
    zh = "两处车站相隔的水平距离为 2 千米，高度差为 40 米，两者相除是什么含义？两句话解释。"
    assert turn_reply_scope(zh) == "brief"
    for example in ("这两句话解释了什么？", "两句话解释得清楚吗？", "两句话的主语是谁？"):
        assert turn_reply_scope(example) == ""
    english = brief_reply_goal(en, [], "en")
    chinese = brief_reply_goal(zh, [], "zh")
    assert "on average" in english and "constant" in english
    assert "平均" in chinese and "匀速" not in chinese and "每一段" in chinese
    assert "on average" not in brief_reply_goal("Explain slope 0.3 in two sentences.", [], "en")


def test_average_rate_is_not_a_uniformity_assumption():
    from deeptutor.services.cognition.response_scope import brief_reply_goal, explain_only_goal

    ask = "高度从 0 增到 1.5 米，横向相隔 2 米。我算的 1.5÷2 表示什么？只用两句话。"
    assert "平均" in brief_reply_goal(ask, [], "zh")
    assert "平均" in explain_only_goal(
        "前进 8 米升高 20 厘米。2.5 表示什么？请用两句话，别出题。", "zh"
    )
    assert "average" in brief_reply_goal(
        "Graph of height against distance. Explain the slope in two sentences.", [], "en"
    )
    assert "average" not in brief_reply_goal(
        "What does altitude mean? Use two sentences.", [], "en"
    )
    assert "平均" not in brief_reply_goal("解释一下相对高度。用两句话。", [], "zh")


def test_learner_reports_an_operation_between_the_equations():
    from deeptutor.services.practice.signed_step import grouped_step

    q = "我一看方程就慌。算 3(2n+1)=24 时我两边同时减了 3，写成 2n+1=21。先只帮我看这一步，别接着解。"
    pair = grouped_step(q)
    assert pair and pair.witness == "3 × 21 = 63"
    assert not grouped_step(q.replace("同时减了 3", "同时减了 3x"))
    assert not grouped_step(q.replace("同时减了 3", "又算了一道题"))
    assert not grouped_step(q.replace("2n+1=21", "2n-1=21"))
    assert not pair.valid
    long = "你两边同时减 3 并不能撤掉乘法。把 21 代回，3×21=63。现在两边同时除以 3 就可以了。"
    fixed = pair.checked_reply(long, "zh", review=True)
    assert "63" in fixed and "24" in fixed and "同时除" not in fixed


def test_preserve_the_verified_model_check_without_its_unasked_appendix():
    from deeptutor.services.practice.signed_step import grouped_step

    good = grouped_step("I turned 3(x−2)=9 into x−2=3. Please just check this step.")
    answer = r"That step is correct. Checking gives $3\times 3=9$, and you kept the group intact."
    assert (
        good.checked_reply(
            answer + "\n\nAfter a long stretch that takes real skill.", "en", review=True
        )
        == answer
    )
    wrong = grouped_step("我把 5(y+1)=20 改写成 y+1=15。只检查这一步。")
    first = r"你保留了括号整体。代回去，$5\times 15=75$，和 20 不符。"
    assert wrong.checked_reply(first + "\n\n订正后是 $y+1=4$。", "zh", review=True) == first
    assert wrong.checked_reply(
        "你保留了括号整体。代回去 5×15=75，和 20 不符。", "zh", review=True
    ).startswith("你保留")


@pytest.mark.parametrize(
    "question,language,model,good,math",
    [
        (
            "我压力好大，想听一句鼓励。我把 5(y+1)=20 改写成 y+1=15。只检查这一步，好吗？",
            "zh",
            "这一步不成立。把 15 代回，5×15=75，与原来的 20 对不上。",
            "整体",
            "75",
        ),
        (
            "I'm exhausted. I turned 3(x−2)=9 into x−2=3. Please just check this step. I could use a little encouragement.",
            "en",
            "Yes, that step is right. I checked it by multiplying back: 3 × 3 = 9.",
            "group",
            "9",
        ),
        (
            "能鼓励我一下吗？我把 −2(3g−1)=12 改写成 3g−1=6。只检查这一步。",
            "zh",
            "结果不对。",
            "整体",
            "-12",
        ),
        (
            "Encourage me, but only check this step. I rewrote 7(4y+3)=35 as 4y+3=28.",
            "en",
            "That is incorrect.",
            "group",
            "196",
        ),
    ],
)
def test_requested_encouragement_points_to_a_real_choice(question, language, model, good, math):
    from deeptutor.services.cognition.response_scope import HintBodyStream

    for n in range(len(model) + 1):
        stream = HintBodyStream(question, group_language=language)
        before = stream.feed(model[:n], []) + stream.feed(model[n:], [])
        assert not before
        answer = stream.feed("", [], final=True)
        assert good in answer and math in answer
        assert all(s not in answer for s in ("坚持了", "after a long", "genius", "聪明", "y+1=4"))
        assert stream.ended


def test_avoid_replacing_genuine_feedback_or_adding_unrequested_praise():
    from deeptutor.services.cognition.response_scope import HintBodyStream

    def reply(q, answer):
        flow = HintBodyStream(q, group_language="en")
        return flow.feed(answer, []) + flow.feed("", [], final=True)

    question = "I turned 3(x−2)=9 into x−2=3. Just check this step."
    response = "Correct. The reverse check is 3 × 3 = 9."
    for extra in (
        "",
        " Please don't encourage me.",
        " No praise, please.",
        " No need to give me any encouragement.",
    ):
        assert reply(question + extra, response) == response
    asked = question + " Please encourage me."
    actual = (
        "You kept the entire bracket together. Multiplying back gives 9, so this step is correct."
    )
    assert reply(asked, actual) == actual
    assert reply(question.replace("x−2=3", "y+2=3") + " Encourage me.", response) == response


@pytest.mark.parametrize(
    "task,lang,unit,one,two",
    [
        (
            "我想问个可能很蠢的问题，0.4 为什么比 0.35 大？只用一个生活例子，不要出题。",
            "zh",
            "厘米",
            "40",
            "35",
        ),
        ("Compare 0.68 and 0.7 in a real-life example.", "en", "cm", "68", "70"),
        ("用一个生活例子说明 0.035 和 0.12 谁大。", "zh", "毫米", "35", "120"),
    ],
)
def test_decimal_example_has_a_quantity_per_count(task, lang, unit, one, two):
    from deeptutor.services.practice.math_verifier import decimal_comparison_note

    note = decimal_comparison_note(task, [], lang)
    assert f"{one} {unit}" in note and f"{two} {unit}" in note
    assert ("同一单位" if lang == "zh" else "same unit") in note


def test_no_invented_length_for_money_negative_values_or_unrequested_analogies():
    from deeptutor.services.practice.math_verifier import decimal_comparison_note

    for task in (
        "0.8 和 0.75 哪个大？用钱举个生活例子。",
        "−0.3 和 0.51 谁大？给个生活例子。",
        "0.4 为什么比 0.35 大？不要生活例子。",
        "0.4 和 0.35 哪个大？",
    ):
        assert "厘米" not in decimal_comparison_note(task, [], "zh")


@pytest.mark.parametrize(
    "ask, language",
    [
        ("Now solve for a and check by substitution.", "en"),
        ("Work it out and verify the result in the original equation.", "en"),
        ("现在请完整解出未知数并代回检查。", "zh"),
    ],
)
@pytest.mark.parametrize("policy", ["guided_flexible", "direct_walkthrough", "strict_lock"])
def test_solution_check_wins_over_default_example_but_keeps_guard(ask, language, policy):
    from deeptutor.services.cognition.pedagogy_policy import ContextOverrideSignal
    from deeptutor.services.cognition.topic_mastery import TopicMasterySignal
    from deeptutor.services.session.turns.executor import (
        _format_answer_bands,
        _resolve_turn_pedagogy_and_guard_controls,
    )
    from deeptutor.services.settings.cognitive_profile import (
        UnifiedLearningProfile,
        resolve_effective_learning_profile,
    )

    prior = [
        {"role": "user", "content": "A hint for 8(3a + 2)=88, please."},
        {"role": "user", "content": "Just check this step: 3a+2=11."},
    ]
    scope = turn_reply_scope(ask, prior)
    strict = policy == "strict_lock"
    controls = _resolve_turn_pedagogy_and_guard_controls(
        effective_guidance_policy=policy,
        is_mastery_cap=False,
        mm_mode="none",
        turn_intent="problem_solving",
        has_prior_attempt=True,
        effective_pedagogy="worked_example",
        configured_pedagogy_mode="auto",
        context_override_sig=ContextOverrideSignal(user_text=ask),
        effective_profile=resolve_effective_learning_profile(
            account=UnifiedLearningProfile(cognitive_band="undergrad_exam")
        ),
        topic_mastery_signal=TopicMasterySignal(level="novice"),
        turn_lang=language,
        raw_user_content=ask,
        cognitive_lens=None,
        prior_overflow=False,
        consecutive_pace_clicks=0,
        needs_tail_anchor=False,
        explanation_move=None,
        feynman_action="auto",
        one_bite_action="auto",
        one_bite_step_index_req=0,
        material_kind="general",
        is_page_lookup_stage1=False,
        recent_pedagogy_metas=(),
        resolved_reply_scope=scope,
        conversation_history=prior,
    )
    expected = "coach" if strict else "direct"
    assert controls["fsm_decision"].stage == expected
    assert controls["effective_pedagogy_for_guard"] == expected
    if strict:
        assert controls["should_run_reference"]
        assert controls["interaction_policy"].enable_spoiler_gate
    else:
        assert controls["fsm_decision"].suppress_micro_check_bar
    guidance = _format_answer_bands(
        has_material=False,
        user_text=ask,
        language=language,
        resolved_reply_scope=scope,
        strict_lock=strict,
    )
    assert (
        ("只解这一题" if language == "zh" else "Solve only this problem") in guidance
    ) is not strict


@pytest.mark.parametrize(
    "q",
    [
        "Solve and check, then give me a quiz.",
        "Show a worked example, then solve and check.",
        "请完整解出并检查，再给我一道练习题。",
        "Check the units, don't solve it.",
        "请检查单位，不要求解。",
        "Only give me a hint, do not solve the problem or check my result.",
    ],
)
def test_solution_check_never_overrides_a_different_request(q):
    from deeptutor.services.cognition.response_scope import solution_with_check

    assert not solution_with_check(q)
