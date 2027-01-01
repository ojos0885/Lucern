"""A director cannot turn an entire lesson into a series of quizzes."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from itertools import product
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


def _visible_until(deck, index):
    parts = [deck.feynman_intuition_zh, *deck.suggested_questions_zh]
    if deck.persistent_visual:
        parts.append(deck.persistent_visual.model_dump_json())
    for frame in deck.frames[: index + 1]:
        parts.append(frame.model_dump_json(exclude={"quick_check"}))
        if frame.quick_check:
            parts.extend([frame.quick_check.question_zh, frame.quick_check.gentle_nudge_zh])
    return "\n".join(parts)


@pytest.mark.parametrize("pace", ["standard", "socratic"])
@pytest.mark.parametrize(
    "leak",
    [
        r"由此可得 $u=-\dfrac{1}{2}$。",
        r"答案是 $\boxed{-\frac12}$。",
        r"结果为 $\displaystyle -\frac{1}{2}$。",
        r"$$\lim_{x\to0}g(x)\to -\tfrac12$$",
        "试算得 -1/2。",
        "答案是负二分之一。",
        "所以结果为 −0.5。",
        "The answer is -1/2.",
        "核对用的私有解法",
    ],
)
def test_future_check_protects_earlier_boards_cues_and_summary(pace, leak):
    first = dict(
        keypoint="观察符号",
        board_markdown="先看 $u^2$ 的系数。\n" + leak,
        spoken_narration="保留负号。" + leak,
    )
    step = dict(keypoint="化简", board_markdown="先通分，后约分。")
    check = dict(
        question="求 $u$ 的值？",
        expected_answer="-1/2",
        worked_solution="核对用的私有解法",
        nudge=leak,
    )
    frames = [first, step, dict(step, keypoint=leak), dict(step, quick_check=check)]
    deck = _director_deck(
        frames,
        pace=pace,
        title=leak,
        feynman_intuition=leak,
        suggested_questions=["为什么要通分？", leak],
    )
    assert deck
    visible = _visible_until(deck, 3)
    assert "先看" in visible and "保留负号" in visible and "为什么要通分" in visible
    for token in ("-1/2", "−0.5", "frac", "boxed", "私有解法", "除以 2", "负二分之一"):
        assert token not in visible
    issued = deck.frames[-1].quick_check
    assert issued.expected_answer_canonical == "-1/2"
    assert issued.solution_markdown == check["worked_solution"]
    assert "$u$" in issued.question_zh


def test_pending_answers_cover_result_phrases_without_swallowing_equations():
    prefixes = [
        "",
        "答案：",
        "结果为 ",
        "解得 ",
        "代入可得 ",
        "算出 ",
        "答案应该是 ",
        "The answer is ",
        "The result equals ",
        "所以 $x=",
        "Thus $x=",
        r"因此 $a\approx ",
        "所以",
        "=> ",
        "u = ",
    ]
    for answer, forms in [
        (
            "1/2",
            [
                "1/2",
                "0.5",
                "０.５",
                r"\frac12",
                r"\frac{1}{2}",
                r"\tfrac{1}2",
                r"\boxed{\frac12}",
                "二分之一",
                r"\dfrac12",
                "1 除以 2",
                "2 分之 1",
            ],
        ),
        ("37", ["37", "37.00", r"\boxed{37}", r"\text{37}"]),
        ("Result4", ["Result4"]),
    ]:
        qc = lecture.WhiteboardQuickCheckSpec(
            check_id="q",
            kc_id="k",
            anchor_frame_id="f",
            anchor_block_id="b",
            question_zh="结果是多少？",
            expected_answer_canonical=answer,
        )
        pending = lecture.PendingQuickChecks([qc])
        for prefix, form in product(prefixes, forms):
            conclusion = prefix + form + ("$" if "$" in prefix else "") + "。"
            assert pending.discloses(conclusion), conclusion
    pending = lecture.PendingQuickChecks([qc.model_copy(update={"expected_answer_canonical": "0"})])
    for given in [r"令 $f'(x)=0$ 找到驻点。", r"先化为 $x^2-3x=0$。", r"先看 $0/0$ 型。"]:
        assert not pending.discloses(given)
    assert pending.discloses("令 $f'(x)=0$，解得 $x=0$。")


def test_socratic_pending_answers_are_scoped_to_each_check():
    def step(text, **kw):
        return dict(keypoint="核对", board_markdown=text, spoken_narration=text, **kw)

    a = dict(question="求 $a$ 的值？答案是 137。", expected_answer="137")
    b = dict(question="求 $b$ 的值？", expected_answer="239")
    frames = [
        step("先写出关系式。\n$a=137$"),
        step("继续代入。", quick_check=a),
        step("代入 $a=137$。\n得到 $b=239$。"),
        step("核对", quick_check=b),
        step("回顾 $b=239$。"),
    ]
    deck = _director_deck(frames, pace="socratic")
    assert deck
    assert "137" not in _visible_until(deck, 1)
    assert "239" not in _visible_until(deck, 3)
    assert "$a$" in deck.frames[1].quick_check.question_zh
    assert "137" in deck.frames[2].model_dump_json()
    assert "239" in deck.frames[4].model_dump_json()


def test_a_director_cannot_issue_an_empty_question_after_redaction():
    step = dict(keypoint="代入", board_markdown="先列出等式")
    check = dict(question="答案为 37。", expected_answer=37)
    assert _director_deck([step] * 3 + [dict(step, quick_check=check)]) is None


def test_pending_value_does_not_erase_exponents_givens_or_longer_numbers():
    board = r"已知 $f(x)=2x^2-2$，考察 $x=20$ 与 $x=-2$，保留 $\lim_{x\to2}f(x)$。"
    step = dict(keypoint="对照", board_markdown=board)
    check = dict(question="计算 $f(1)+2$。", expected_answer="2")
    deck = _director_deck([step] * 3 + [dict(step, quick_check=check)])
    assert deck
    assert all(
        any(getattr(block, "markdown", "") == board for block in frame.blocks)
        for frame in deck.frames[:3]
    )


@pytest.mark.parametrize(
    "question",
    [
        "当 $x=2$ 时，求 $x^2-2$ 的值？",
        "Given $x=2$, what is $x^2-2$?",
        "将驻点 $x=2$ 代回原函数，$f(2)$ 是多少？",
    ],
)
def test_givens_and_list_numbers_are_not_worked_answers(question):
    board = "1. 已知 $x=2$，先代入。\n2. **计算平方**，再作差。"
    step = dict(keypoint="代入", board_markdown=board)
    check = dict(question=question, expected_answer=2)
    deck = _director_deck([step] * 3 + [dict(step, quick_check=check)])
    assert deck
    assert deck.frames[-1].quick_check.question_zh == question
    assert any(getattr(b, "markdown", "") == board for b in deck.frames[0].blocks)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stem", "leaks", "retain"),
    [
        (r"求极限 $\lim_{x\to0}\frac{1-\cos x}{x^2}$", ("1/2", "frac{1}{2}"), "cos"),
        ("求函数 f(x)=x^3-3x^2+2 的极值点。", ("f(0) = 2", "f(0)=2", "(0, 2)"), "导数"),
        ("解方程 2x^2-5x-3=0。", ("-1/2", "frac{1}{2}", "x = 3", "x=3"), "判别式"),
    ],
)
async def test_verified_boards_defer_values_including_chart_labels(stem, leaks, retain):
    req = lecture.CustomLectureRequest(question_text=stem, pace_mode="socratic")
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified
    for pace in ("standard", "socratic", "fast_45s"):
        deck = lecture._compile_deterministic_custom_deck(
            req.model_copy(update={"pace_mode": pace}),
            facts,
            degraded=True,
            degraded_reason="no_llm_configured",
            reasoning_effort_applied="high",
        )
        assert deck.persistent_visual
        if pace == "fast_45s":
            assert any(token in _visible_until(deck, 2) for token in leaks)
            continue
        visible = _visible_until(deck, 3)
        assert retain in visible
        assert deck.frames[3].quick_check
        for token in leaks:
            assert token not in visible
        if pace == "socratic":
            before_pause = _visible_until(deck, 1)
            assert "3*x**2 - 6*x" not in before_pause
            assert "Δ = 49" not in before_pause
            if "极值点" in stem:
                assert any("一阶导数" in getattr(b, "markdown", "") for b in deck.frames[2].blocks)


@pytest.mark.asyncio
async def test_a_single_correct_root_cannot_pass_a_whole_solution_set(tmp_path):
    req = lecture.CustomLectureRequest(question_text="解方程 2x^2-5x-3=0。")
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified
    compiled = lecture._compile_deterministic_custom_deck(
        req,
        facts,
        degraded=True,
        degraded_reason="no_llm_configured",
        reasoning_effort_applied="medium",
    )
    deck = compiled.to_whiteboard_deck().model_copy(update={"path_id": "equations"})
    issued = deck.frames[-1].quick_check
    assert issued and issued.expected_answer_canonical == "-1/2, 3"
    store = LearningStore(tmp_path)
    store.save(LearningProgress(book_id=deck.path_id))
    grader.remember_whiteboard_deck(store, deck)

    async def submit(answer):
        return await grader.grade_quick_check(
            path_id=deck.path_id,
            kp_id=deck.kp_id,
            deck_id=deck.deck_id,
            check_id=issued.check_id,
            frame_id=issued.anchor_frame_id,
            learner_answer=answer,
            guidance_policy="guided_flexible",
            learning_store=store,
        )

    for answer in ("3", "{3}", "-1/2", "-0.5", "3,3", "-1/2, 3, 8", "1/2, 3", "y=3,y=-1/2"):
        result = await submit(answer)
        assert result.verdict != "correct", answer
        assert result.familiar_progress == 0
        assert not store.load(deck.path_id).quick_check_passed_ids.get(deck.kp_id)
    for answer in (
        "3，-1/2",
        "-1/2, 3",
        "3,-0.5",
        "x=3, x=-1/2",
        r"$x_1=3, x_2=-\frac12$",
        "{3, -0.5}",
        r"$\{3,-\frac12\}$",
    ):
        assert (await submit(answer)).verdict == "correct", answer
    progress = store.load(deck.path_id)
    assert progress.quick_check_passed_ids[deck.kp_id] == [issued.check_id]
    # Single roots are still spoilers even though they no longer pass the check.
    pending = lecture.PendingQuickChecks([issued])
    assert pending.discloses("其中一个根是 $x=3$。")
    assert pending.discloses(r"另一根为 $x=-\frac{1}{2}$。")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("equation", "spoilers"),
    [
        ("x^2-2=0", ("sqrt", "根号 2", "根号2")),
        ("x^2+2x-1=0", ("sqrt", "根号 2", "根号2")),
        ("x^2+3x+1=0", ("sqrt", "根号 5", "根号5")),
        ("x^2-2x+1=0", ("x = 1", "x=1", "根 x=1")),
        ("x^2-3x=0", ("根 x=0", "x = 0,", "x = 3", "x=3")),
    ],
)
async def test_roots_hide_complete_symbolic_solutions_without_erasing_equations(equation, spoilers):
    req = lecture.CustomLectureRequest(question_text=f"解方程 {equation}。")
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified
    deck = lecture._compile_deterministic_custom_deck(
        req,
        facts,
        degraded=True,
        degraded_reason="no_llm_configured",
        reasoning_effort_applied="medium",
    )
    assert deck.frames[-1].quick_check
    visible = _visible_until(deck, 3)
    assert equation in visible and "因式分解" in visible and "根号，必须检验" in visible
    for spoiler in spoilers:
        assert spoiler not in visible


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


@pytest.mark.parametrize("explicit_solution", [False, True])
@pytest.mark.parametrize("language", ["zh", "en"])
def test_reviewing_a_micro_pause_does_not_reveal_the_later_check(explicit_solution, language):
    def step(text="比较", **kw):
        return dict(keypoint="核对", board_markdown=text, spoken_narration=text, **kw)

    leak = "下一题得到 $b=239$。" if language == "zh" else "Next, the result is $b=239$."
    later_solution = "第二题的独立推导。" if language == "zh" else "Second derivation."
    review = "移项得 $a=137$。" if language == "zh" else "Rearrange to get $a=137$."
    praise = "正确。" if language == "zh" else "Correct!"
    first = dict(
        question="求 $a$？", expected_answer="137", praise=praise + leak, nudge="先移项。" + leak
    )
    later = dict(question="求 $b$？", expected_answer="239", worked_solution=later_solution)
    early = "\n".join([review, leak, later_solution])
    if explicit_solution:
        first["worked_solution"] = early
    deck = _director_deck(
        [
            step(),
            step(early, quick_check=first),
            step(),
            step("代入。", quick_check=later),
            step("回顾。"),
        ],
        pace="socratic",
        lang=language,
    )
    assert deck
    pause = deck.frames[1].quick_check
    closing = deck.frames[3].quick_check
    assert "137" not in _visible_until(deck, 1)
    assert "239" not in _visible_until(deck, 3)
    assert pause.gentle_nudge_zh == "先移项。"
    assert pause.praise_zh == praise
    assert pause.solution_markdown == review
    assert pause.expected_answer_canonical == "137"
    assert closing.expected_answer_canonical == "239"
    assert closing.solution_markdown == later_solution


def test_a_review_without_a_safe_sentence_falls_back_to_only_its_own_key():
    step = dict(keypoint="设未知量", board_markdown="代入已知关系。")
    pause = dict(
        question="求 $a$？",
        expected_answer="137",
        worked_solution=r"$a=137,\ b=239$",
        praise=r"正确，接着算出 $b=239$。",
    )
    later = dict(question="求 $b$？", expected_answer="239")
    deck = _director_deck(
        [step, dict(step, quick_check=pause), step, dict(step, quick_check=later)],
        pace="socratic",
    )
    assert deck
    early = deck.frames[1].quick_check
    assert "239" not in early.praise_zh
    assert early.solution_markdown == "137"
    assert deck.frames[-1].quick_check.expected_answer_canonical == "239"


@pytest.mark.parametrize(
    "key,leak",
    [
        ("37", "结论是三十七。"),
        ("37", "所以得到 37。"),
        ("37", "计算得到 37。"),
        ("37", "化简得三十七。"),
        ("37", "整理得 37。"),
        ("37", "从而得 37。"),
        ("37", "由此得 37。"),
        ("37", "所以得出 37。"),
        ("37", "可得到 37。"),
        ("37", "解出了 37。"),
        ("37", "算出来 37。"),
        ("37", "得到了 37。"),
        ("37", "合计 37。"),
        ("37", "共计 37。"),
        ("1/2", "因此得 .5。"),
        ("37 kg", "所以得到了三十七千克。"),
        ("0.5", r"所以得到 $\dfrac12$。"),
        ("37", "We obtain thirty-seven."),
        ("37", "We have 37."),
        ("37", "Simplify, yielding 37."),
        ("37", "This yields 37."),
        ("37", "That gives 37."),
        ("37", "It gives 37."),
        ("37", "Thus 37."),
        ("37", "Thus, 37."),
        ("37", "So 37."),
        ("37", "This is 37."),
        ("37", "It is 37."),
        ("37", "Finally, 37."),
        ("37", "The final result is 37."),
        ("37", "即 37。"),
        ("37", "所以，37。"),
        ("37", "化简后可得 37。"),
        ("37", "The total is 37."),
        ("37", "The answer should be 37."),
        ("37", "The answer will be 37."),
        ("37", "The result comes to 37."),
        ("37", "不能得到 0，但能得到 37。"),
        ("0", "分母不能为零，所以结果就是零。"),
        ("0", "若分母不等于零，那么极限为零。"),
        ("6", "所以 $3! = 6$。"),
        ("37", "The answer is thirty-seven."),
        ("37", "The result is thirty seven."),
        ("137", "The answer is one hundred and thirty-seven."),
        ("-37", "The answer is negative thirty-seven."),
        ("2", "The answer is two."),
        ("2", r"结论为 \$2。"),
        ("37", r"The answer is \$37."),
        ("2", r"最终结果是 $2~\text{A}$。"),
        ("37", r"结果为 $F=37\ \mathrm{N}$。"),
        ("37", r"结果为 $F=37N$。"),
        ("37", r"因此电压为 $U=37 V$。"),
        ("37", r"加速度为 $37\,\mathrm{m/s^2}$。"),
        ("-1/2", r"$x=-0.5\,\text{m}$。"),
        ("37", "所以得三十七。"),
        ("37", "一共 37 千克。"),
        ("37kg", "所以结果为 37。"),
        ("37", "结果为 37 秒。"),
        (r"37\,\mathrm{s}", "结果为三十七秒。"),
        (r"37\,\text{h}", "结果为三十七小时。"),
        ("37 kg", "算得三十七千克。"),
        ("37 kg", "答案为三十七公斤。"),
        ("37千克", "结果为 37.0 kg。"),
        ("37kg", r"所以 $m=3.7\times 10^{1}\,\text{kg}$。"),
        (r"m=37\,\mathrm{kg}", "答案为三十七。"),
        ("37 kg", "The result is thirty-seven kilograms."),
        ("37 kg", "The answer is thirty seven."),
        ("1/2 kg", "结果为零点五公斤。"),
        ("0.50 千克", r"结果为 $\frac12\,\mathrm{kg}$。"),
        ("37km", "一共三十七千米。"),
        ("37mm", "答案为三十七毫米。"),
        ("37cm", "故为三十七厘米。"),
        (r"37\,\text{m}", "一共三十七米。"),
        ("37N", "所以结果为三十七牛顿。"),
        ("1/2 N", r"所以 $F=\frac12\,\mathrm{N}$。"),
        ("37m/s^2", "加速度为 37.0 米/秒²。"),
        (r"37\,\mathrm{m/s^2}", "答案是三十七米每二次方秒。"),
        ("37 m/s²", r"结果为 $37\,\mathrm{m}/\mathrm{s}^2$。"),
        ("37 m/s²", r"结果为 $37\,\frac{\mathrm m}{\mathrm s^2}$。"),
        ("37 m/s²", "所以是三十七米每秒平方。"),
        ("37 km/h", "所以速度为三十七千米每小时。"),
        ("37 N", "The answer is thirty-seven N."),
        ("37 V", "所以是三十七V。"),
        ("1/2 A", "所以是 ½ A。"),
        ("37Ω", r"所以 $R=37.0\,\Omega$。"),
        ("37 V", "所以结果为三十七伏。"),
        ("37A", "所以结果为三十七安培。"),
        ("37", "结果是 3.7×10¹。"),
        ("37", r"答案为 $3.7\cdot 10^{1}$。"),
        ("1/2", r"所以 $u=5\times10^{-1}$。"),
        ("37", r"代入后 $x\simeq 37$。"),
        ("37", r"答案为 \[37\]。"),
        ("37", r"算得 \(37\)。"),
        ("37", r"故 $37$。"),
        ("37", r"$\therefore 37$。"),
        ("37", r"因此 37。"),
        ("37", r"最终结果为（37）。"),
        ("37", r"答案 $x=37$ kg。"),
        ("37 kg", r"所以 $x=37\,\mathrm{kg}$。"),
        ("37", r"结果是 $37~\mathrm{kg}$。"),
        ("37", r"This gives \(37\)."),
        ("37", r"Hence $\mathbf{37}$."),
        ("37", r"The solution is $\textcolor{red}{37}$."),
        ("137", "算得一百三十七。"),
        ("137", "所以为一三七。"),
        ("1/2", r"结果是 \(\frac12\)。"),
        ("1/2", "答案是零点五。"),
        ("1/2", "答案为½。"),
        ("1/2", r"所以 $u=50\%$。"),
        ("1/2", r"于是 $1\div 2$。"),
        ("-1/2", "答案为负的二分之一。"),
        ("-1/2", "结果是负零点五。"),
        ("-1/2", "Here the answer is " + r"\(-0.5\)."),
        ("-1/2", r"答案是 $\mathbf{-\frac12}$。"),
        ("-1/2", r"最终结果为（-0.5）。"),
        ("1/2", "最后得到 .5。"),
        ("1/2", "所以是 50％。"),
        ("1/2", "结果是一半。"),
        ("1/2", "所以是 ¹⁄₂。"),
        ("-1/2", "答案为负的一半。"),
        ("-1/2", "答案为 −.50。"),
        ("-1/2", "答案为 -(1/2)。"),
        ("-1/2", "答案为 −（0.5）。"),
        ("-1/2", r"答案为 $\frac1{-2}$。"),
        ("-1/2", "The answer is negative one-half."),
        ("50%", "The answer is one half."),
        ("50%", "所以是二分之一。"),
        (r"50\%", "所以是 0.5。"),
        ("50％", "所以是 0.5。"),
        ("0.5", "得到 1 ÷ 2。"),
        ("0.5", r"化简得到 $\frac{1.0}{2.0}$。"),
        ("0.5", r"所以是 $\frac{-1.5}{-3}$。"),
        (r"\frac{0.5}{1}", "答案为二分之一。"),
        ("1/2.0", "答案为 0.5。"),
        ("u=37", "结论为三十七。"),
        ("u=1/2", "答案为 0.5。"),
        ("$u=0.5$", "答案为 50%。"),
        (r"$u=\frac{1}{2}$", "所以是百分之五十。"),
        (r"\boxed{\frac12}", "答案为 0.50。"),
        (r"\fbox{0.5}", "所以是 50%。"),
        (r"u=\boxed{0.5}", "所以是二分之一。"),
        (r"\boxed{u=\frac12}", "所以是百分之五十。"),
        (r"\text{答案：}\frac12", "结果是 0.5。"),
        ("结果是0.5", "答案为 1/2。"),
        ("The answer is 0.50", "The answer is one-half."),
        (r"f'(2)=-0.5", "所以是负二分之一。"),
    ],
)
def test_spoken_numbers_delimiters_and_unit_labels_cannot_disclose_a_pending_key(key, leak):
    first = dict(
        keypoint="比较",
        board_markdown="先列出关系式。\n" + leak,
        spoken_narration="先核对符号。" + leak,
    )
    step = dict(keypoint="移项", board_markdown="等式两端做同样的变换。")
    check = dict(question="求 $u$ 的值？", expected_answer=key, nudge=leak)
    deck = _director_deck(
        [first, step, step, dict(step, quick_check=check)], feynman_intuition=leak
    )
    assert deck
    shown = deck.frames[0]
    assert [b.markdown for b in shown.blocks if b.kind == "board_markdown"] == ["先列出关系式。"]
    assert shown.narration.subtitle_zh == "先核对符号。"
    assert deck.frames[-1].quick_check.expected_answer_canonical == key
    assert deck.frames[-1].quick_check.gentle_nudge_zh == ""
    assert leak not in _visible_until(deck, 3)


@pytest.mark.parametrize(
    "key,text",
    [
        ("1", "先把同类项移到一边。"),
        ("0", "先检查分母的导数不为零。"),
        ("0", "分母不能为零。"),
        ("0", "分母不应等于零。"),
        ("0", "分母导数不一定为零。"),
        ("0", r"若分母不等于 $0$，再除以分母。"),
        ("0", r"若 $x != 0$，先约分。"),
        ("0", "判断分母的导数是否为零。"),
        ("0", "检查分母是否等于零。"),
        ("0", "这个值不是零。"),
        ("1", "This is one step toward the goal."),
        ("2", "There are two options."),
        ("37", r"已知票价为 \$37，求总价。"),
        ("37", r"Budget \$37, then compare $x^2$."),
        ("2", r"第二区间的值是 $20$。"),
        ("1", "结果是一 次函数。"),
        ("2", r"得到 $x=2n+1$ 和 $y=2a-1$。"),
        ("2", r"求 $x=2n$ 的形式。"),
        ("2", r"转为 $x=2m$ 和 $y=2a$。"),
        ("2", r"算出 $E=2v^2$。"),
        ("23", r"代入后 $u=2\cdot 3$。"),
        ("23", r"代入后 $u=2 \times 3$。"),
        ("1", "判断它是否为一次函数。"),
        ("2", "判断它是否为二次函数。"),
        ("2", r"设 $x=2$，求 $x^2-2$ 的值。"),
        ("2", r"考虑 $x=2m+1$ 和 $x=2x_1$。"),
        ("2", r"先化为 $f(2)=2x$。"),
        ("2", r"代入 $x=(2)+5$。"),
        ("37", "先看第三十七项的符号。"),
        ("37", r"若 $x=37$，代入原式。"),
        ("37", "这一步还没得到 37。"),
        ("37", "没有得到 37。"),
        ("37", "尚未得到 37。"),
        ("37", "这里无法得到 37。"),
        ("37", "不能得到 37。"),
        ("37", "目前不能得出 37。"),
        ("37", "不一定得到 37。"),
        ("37", "未必得到 37。"),
        ("37", "结果不会是 37。"),
        ("37", "假定 $u=37$，代入原式。"),
        ("37", "令 $u=37$，代入原式。"),
        ("37", "Consider $x=37$."),
        ("37", "We do not obtain 37."),
        ("37", "The trial is not yielding 37."),
        ("37", "先假设为 37。"),
        ("37", "假设待定系数为 37。"),
        ("37", "The total is 37n."),
        ("1", "This is one step."),
        ("1", "It is one example."),
        ("37", "There are also 37."),
        ("37", "We have 37 students."),
        ("37", "目前不能算出 37。"),
        ("37", "This gives 37.2."),
        ("37", r"所以得到 $37\times2$。"),
        ("37", r"$x=37.1$ 与 $x=370$。"),
        ("37", r"得到 $P=37\%$。"),
        ("37 kg", "算得 37 伏。"),
        ("37 kg", "一共三十七小时。"),
        ("0.5 kg", "结果为 50%。"),
        ("37 kg", "算得三十七牛顿。"),
        ("37 kg", r"算得 $x=37.00\,\mathrm{N}$。"),
        ("37 kg", "结果为 37.0 m/s。"),
        ("37 kg", "结果为 37 吨。"),
        ("37 kg", "结果为 37.1 千克。"),
        ("37 kg", "一共 37 公斤力。"),
        ("37 kg", "结果为 37 公斤/秒。"),
        ("37 kg", "得到 $x=37n+1$。"),
        ("37 kg", "The answer is thirty-seven volts."),
        ("37 N", "结果是三十七牛顿米。"),
        ("37 N", "结果为 37 N·m。"),
        ("37 N", "所以结果为 37n。"),
        ("37 N", "结果是 37 牛顿秒。"),
        ("37 A", "结果是 37 安培时。"),
        ("37 V", "结果是 37 伏每米。"),
        ("37 km/h", "这段距离一共三十七千米。"),
        ("37 V", "算得三十七伏安。"),
        ("37 km", "一共三十七米。"),
        ("37 km", "答案为 37 千米/小时。"),
        ("37m/s", "加速度为 37 米/秒²。"),
        ("37m/s^2", "速度为 37 米每秒。"),
        ("37Ω", "因此电压为 37 V。"),
        ("2m", "结论为二。"),
        ("2n", "结论为二。"),
        ("1/2", "已知增长率为百分之五。"),
        ("1/2", r"取 $x=-\frac12$，观察 $0.55$ 的位置。"),
        ("u=1/2", "设 $u=0.5$，再看 $2u$。"),
        ("u=1/2", "结果是 .50n+2。"),
        ("u=1/2", "结论为 .55。"),
        ("u=1/2", "结果为 0.50%。"),
        ("u=1/2", "答案为 1/2+3。"),
        ("u=1/2", "答案为 .5×2。"),
        ("u=1/2", "结果是一半以上。"),
        ("50%", "结果是 50。"),
        ("50%", "The result is half of the base."),
        ("50%", r"得到 $u=50\%+5\%$。"),
        ("50%", "已知 $x=50%$，求 $x+1$。"),
        ("x^2-1=0", "结果为零。"),
        (r"\boxed{2a=10}", "所以是 10。"),
        (r"\boxed{2x+3}", "答案是 2。"),
        (r"u=\boxed{0.5}", "结果为 5。"),
        ("结果是 1/2", "结论为 0.5n。"),
        ("2a=10", "答案是 10。"),
        ("u=2n+1", "答案为 2。"),
        ("1/0", "答案为 1。"),
        ("1/0.0", "答案为 1。"),
        ("1/2", "结果为 1/2.1。"),
        ("1/2", "答案为 0.5/2。"),
        ("0.5", r"结果为 $\frac{1}{0.0}$。"),
        ("u=1/2,v=0", "答案是 0。"),
        ("1/2", "得到 $u=-(1/2)$。"),
        ("-1/2", "结论是 50％。"),
    ],
)
def test_result_redaction_keeps_words_targets_and_other_quantities(key, text):
    check = lecture.WhiteboardQuickCheckSpec(
        check_id="q",
        kc_id="k",
        anchor_frame_id="f",
        anchor_block_id="b",
        question_zh="结果是多少？",
        expected_answer_canonical=key,
    )
    pending = lecture.PendingQuickChecks([check])
    assert pending.visible(text) == text


@pytest.mark.asyncio
async def test_a_verified_integral_is_graded_once_without_losing_the_inflection_pause():
    req = lecture.CustomLectureRequest(
        question_text=r"求积分 $\int_0^1 x^2\,dx$", pace_mode="socratic"
    )
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified
    for language in ("zh", "en"):
        deck = lecture._compile_deterministic_custom_deck(
            req.model_copy(update={"language": language}),
            facts,
            degraded=True,
            degraded_reason="no_llm_configured",
            reasoning_effort_applied="high",
        )
        assert [i for i, f in enumerate(deck.frames) if f.quick_check] == [3]
        assert ("微停顿" if language == "zh" else "Micro-Pause") in deck.frames[1].keypoint_zh
        assert deck.frames[3].quick_check.expected_answer_canonical == "1/3"
        assert "1/3" not in _visible_until(deck, 3)
        assert r"\frac{1}{3}" not in _visible_until(deck, 3)


@pytest.mark.parametrize("alternate", [False, True])
@pytest.mark.parametrize(
    ("early", "late"),
    [
        ("37", "37"),
        ("0.5", "1/2"),
        (r"\dfrac12", "50%"),
        ("三十七", "37 kg"),
        ("x=37", "37.0"),
        ("37 千克", "37 kg"),
        ("-1/2", "-.5"),
    ],
)
def test_an_early_review_cannot_unlock_the_closing_answer(early, late, alternate):
    step = dict(keypoint="观察", board_markdown="先列出关系式。")
    pause = dict(
        keypoint="拐点微停顿",
        board_markdown="注意符号。\n所以得到 " + early + "。",
        spoken_narration="先列式。所以得到 " + early + "。",
        quick_check=dict(
            question="求 $a$？", expected_answer=early, worked_solution="所以结果为 " + early + "。"
        ),
    )
    other = (
        dict(step, quick_check=dict(question="求 $c$？", expected_answer="239"))
        if alternate
        else step
    )
    closing = dict(step, quick_check=dict(question="求 $b$？", expected_answer=late))
    deck = _director_deck([step, pause, other, step, closing], pace="socratic")
    assert deck
    assert [i for i, f in enumerate(deck.frames) if f.quick_check] == ([2, 4] if alternate else [4])
    assert "微停顿" in deck.frames[1].keypoint_zh
    assert not any(b.kind == "quick_check_anchor" for b in deck.frames[1].blocks)
    assert [b.markdown for b in deck.frames[1].blocks if b.kind == "board_markdown"] == [
        "注意符号。"
    ]
    assert deck.frames[1].narration.subtitle_zh == "先列式。"
    assert deck.frames[4].quick_check.expected_answer_canonical == late
    if alternate:
        assert deck.frames[2].quick_check.expected_answer_canonical == "239"


@pytest.mark.parametrize(
    ("early", "late"), [("2", "2n"), ("37 V", "37 A"), ("37", "-37"), ("3/2", "1/2")]
)
def test_distinct_inflection_and_closing_keys_still_get_separate_checks(early, late):
    step = dict(keypoint="观察", board_markdown="先列出关系式。")
    first = dict(step, quick_check=dict(question="求 $a$？", expected_answer=early))
    final = dict(step, quick_check=dict(question="求 $b$？", expected_answer=late))
    deck = _director_deck([step, first, step, final], pace="socratic")
    assert [f.quick_check.expected_answer_canonical for f in deck.frames if f.quick_check] == [
        early,
        late,
    ]


@pytest.mark.asyncio
async def test_a_verified_result_of_ten_does_not_erase_the_ten_second_question():
    req = lecture.CustomLectureRequest(question_text="求函数 f(x)=x^3-3x^2+10 的极值点。")
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified
    for pace in ("standard", "socratic"):
        deck = lecture._compile_deterministic_custom_deck(
            req.model_copy(update={"pace_mode": pace}),
            facts,
            degraded=True,
            degraded_reason="no_llm_configured",
            reasoning_effort_applied="high",
        )
        active = [f for f in deck.frames if f.quick_check]
        assert active[-1].quick_check.expected_answer_canonical == "10"
        assert len(active) == (1 if pace == "standard" else 2)
        for frame in active:
            question = frame.quick_check.question_zh
            assert question.startswith("10 秒") and "？" in question
            assert question in [b.markdown for b in frame.blocks if b.kind == "board_markdown"]
            assert question in [b.prompt for b in frame.blocks if b.kind == "quick_check_anchor"]
            assert frame.narration.subtitle_zh.strip()
            assert frame.narration.spoken_narration_zh.strip()
        visible = _visible_until(deck, active[-1].frame_index - 1)
        assert not any(v in visible for v in ("f(0) = 10", "f(0)=10", "(0, 10)"))


@pytest.mark.parametrize(
    ("label", "key"),
    [
        ("10 秒快检", "10"),
        ("10 秒拐点微测", "10"),
        ("十秒快检", "10"),
        ("15 秒小测", "15"),
        ("10s check", "10"),
    ],
)
def test_timing_labels_do_not_hide_an_answer_in_the_same_sentence(label, key):
    check = lecture.WhiteboardQuickCheckSpec(
        check_id="q",
        kc_id="k",
        anchor_frame_id="f",
        anchor_block_id="b",
        question_zh="速度是多少？",
        expected_answer_canonical=key,
    )
    pending = lecture.PendingQuickChecks([check])
    for text in (label, label + "：求速度。", "提示：" + label + "：先读题。"):
        assert pending.visible(text) == text
    for suffix in (key, "结果是 " + key + "。", "得到 $v=" + key + "$。"):
        assert pending.discloses(label + "：" + suffix)
    assert pending.discloses("运行时间为 " + key + " 秒。")
