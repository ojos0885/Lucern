"""The solved expression must be the full limit, including the power below the fraction."""

from __future__ import annotations

import pytest

from deeptutor.learning import custom_lecture_compiler as lecture
from deeptutor.learning import lecture_limits

INTEGRAL = r"求极限 $\lim_{x \to 0} \frac{\int_0^x (e^{t^2}-1)\sin t\,dt}{x^4}$。请陪我拆题，先别直接给答案。"


@pytest.mark.parametrize(
    ("line", "invalid"),
    [
        ("分母的导数在去心邻域内恒为零，故可用洛必达法则。", True),
        ("分母导数不存在，仍可使用洛必达法则。", True),
        ("The denominator derivative is zero, so apply L'Hôpital.", True),
        ("分母导数在零点为零，但在去心邻域内非零，可用洛必达。", False),
        ("若分母的导数为零，就不能直接用洛必达。", False),
        ("The denominator derivative is nonzero, so apply L'Hôpital.", False),
        ("求导一次后仍为 $0/0$ 型。", True),
        (r"求导后还是 $\frac{0}{0}$。", True),
        ("After differentiating once, we still get $0/0$.", True),
        ("代入得 $0/0$，求导后不再是 $0/0$。", False),
        ("求导后是否仍为 $0/0$？", False),
    ],
)
def test_linear_denominator_cannot_still_give_zero_over_zero(line, invalid):
    # lim sin(x)/x has denominator derivative 1, including at x=0.
    values = {
        "kind": "power_limit",
        "integral": False,
        "final_answer": "1",
        "derivative_zero_over_zero": False,
    }
    assert lecture_limits.contradicts(line, values) is invalid


@pytest.mark.parametrize(
    ("line", "invalid"),
    [
        ("左极限为 1，右极限为 -1。", True),
        (r"右极限等于 $\dfrac{1}{2}$。", True),
        ("The left-hand limit is -1.", True),
        ("左右极限不相等。", True),
        ("这里不能说左右极限不相等。", False),
        ("若左右极限不相等，则极限不存在。", False),
        ("左极限与右极限是否相等？", False),
        ("The right-hand limit is 1.", False),
        ("求导一次后仍为 $0/0$ 型。", False),
    ],
)
def test_one_sided_claims_must_agree_with_the_verified_limits(line, invalid):
    values = {
        "kind": "power_limit",
        "integral": False,
        "final_answer": "1",
        "left": "1",
        "right": "1",
        "derivative_zero_over_zero": True,
    }
    assert lecture_limits.contradicts(line, values) is invalid


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "expected", "order", "derivative_zero_over_zero"),
    [
        (INTEGRAL, "1/4", 4, True),
        (r"$\lim_{x\to0}\dfrac{\int_{0}^{x} 3t^2\,\mathrm{d}t}{x^{3}}$", "1", 3, True),
        (r"\[\lim_{x\to0}\frac{\int_0^x \cos t\,dt}{x}\]", "1", 1, False),
        (r"$\lim_{x\to0}\frac{e^{4x}-1-4x}{x^2}$", "8", 2, True),
        (r"$\displaystyle\lim_{x\to 0}\frac{\ln(1+2x)-2x}{x^2}$", "-2", 2, True),
        (r"$\lim_{x\to0}\frac{1-\cos x}{x^2}$", "1/2", 2, True),
        (r"$\lim_{x\to0}\frac{x^4}{x^3}$", "0", 4, True),
    ],
)
async def test_zero_limit_verified_from_both_sides(
    question, expected, order, derivative_zero_over_zero
):
    req = lecture.CustomLectureRequest(question_text=question)
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified, facts.verification_summary
    assert facts.solver_domain == "calculus"
    cv = facts.computed_values
    assert cv["kind"] == "power_limit"
    assert cv["final_answer"] == expected
    assert cv["numerator_order"] == order
    assert cv["derivative_zero_over_zero"] is derivative_zero_over_zero
    assert cv["right"] == cv["left"] == expected
    assert "极值" not in lecture._derive_lecture_title(req, facts)
    for lang in ("zh", "en"):
        derivation, pitfall = lecture._format_verified_derivation_markdown(facts, lang)
        assert cv["final_answer_latex"] in derivation
        assert "0/0" in pitfall
        assert "f'(" not in derivation and "驻点" not in derivation
        question_spec = lecture._build_quick_check_from_facts(
            facts, kc_id="test", frame_id="f", board_id="b", language=lang, step_role="inflection"
        )
        assert question_spec and question_spec.expected_answer_canonical == str(order)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        r"$\lim_{x\to0}\frac{\int_0^x t\,dt}{x^3}$",  # opposite infinities
        r"$\lim_{x\to0}\frac{1-\cos x}{x^2}+3$",
        r"$\lim_{x\to0^+}\frac{\sqrt{x}}{x^2}$",
        r"$\lim_{x\to0}\frac{\int_0^x t\,dt}{y^2}$",
        r"$\lim_{x\to0}\frac{\int_0^x x^2\,dt}{x^3}$",
        r"$\lim_{x\to0}\frac{\int_0^x \log(-t)\,dt}{x}$",
        r"$\lim_{x\to0}\frac{f(x)}{x^2}$",
        r"$\lim_{x\to0}\frac{\sin x}{x}$ 和 $\lim_{x\to0}\frac{\sin x}{x^2}$",
        r"$\lim_{x\to0}\frac{\int_0^x \sin t\,dt}{x^2}=5$",
        r"$\lim_{x\to0}\frac{unknown(x)}{x^2}$",
    ],
)
async def test_no_badge_for_ambiguous_nonfinite_or_unsupported_limit(text):
    facts, _ = await lecture.compute_verified_fact_sheet(
        lecture.CustomLectureRequest(question_text=text)
    )
    assert not facts.sympy_verified


@pytest.mark.asyncio
async def test_no_retry_or_contradiction_in_local_integral_walkthrough():
    req = lecture.CustomLectureRequest(question_text=INTEGRAL, language="zh", pace_mode="standard")
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified
    director, _ = lecture._build_director_prompts(req, facts)
    assert "0/0" in director and "m+1-n" in director
    deck = lecture._compile_deterministic_custom_deck(
        req,
        facts,
        degraded=True,
        degraded_reason="no_llm_configured",
        reasoning_effort_applied="high",
    )
    board = "\n".join(
        b.markdown for frame in deck.frames for b in frame.blocks if b.kind == "board_markdown"
    )
    check = deck.frames[-1].quick_check
    assert check and check.expected_answer_canonical == "1/4"
    assert r"\to \frac{1}{4}" in check.solution_markdown
    assert r"\frac{1}{4}" not in board and "驻点" not in board
    assert "驻点" not in check.solution_markdown
    assert "不是 0/0" not in board and "不再是" not in board
    assert r"\int_0^x \left(t^{3}\right)\,dt=" in board
    assert "分母的导数" in board and "去心邻域" in board
    assert "先求出导数比的极限" in board
    for lang in ("en", "zh"):
        for pace in ("socratic", "fast_45s", "standard"):
            run = lecture._compile_deterministic_custom_deck(
                req.model_copy(update={"pace_mode": pace, "language": lang}),
                facts,
                degraded=True,
                degraded_reason="no_llm_configured",
                reasoning_effort_applied="high",
            )
            assert len(run.frames) == {"fast_45s": 3, "standard": 4, "socratic": 5}[pace]
            assert "1/4" not in run.frames[0].narration.spoken_narration_zh
            assert "先别直接" not in run.frames[0].model_dump_json()
            assert any(
                getattr(b, "markdown", "") == "$$" + facts.expressions[0] + "$$"
                for b in run.frames[0].blocks
            )
            assert any(
                ("denominator derivative" if lang == "en" else "分母的导数") in b.markdown
                for f in run.frames
                for b in f.blocks
                if b.kind == "board_markdown"
            )


@pytest.mark.asyncio
async def test_generated_frames_cannot_contradict_verified_limit_in_board_or_speech():
    import json

    req = lecture.CustomLectureRequest(question_text=INTEGRAL)
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert facts.sympy_verified
    solution = r"首项为 $x^4/4$，所以原式的极限是 $\frac{1}{4}$。"

    def parse(body: str, narration: str):
        frames = [
            {"keypoint": "起手", "board_markdown": "直接代入先判型。"},
            {"keypoint": "比较阶数", "board_markdown": solution},
            {"keypoint": "再验型", "board_markdown": body, "spoken_narration": narration},
            {"keypoint": "验算", "board_markdown": "对照分母的幂次。"},
        ]
        return lecture._parse_and_validate_llm_lecture(
            json.dumps({"title": "变上限积分的极限", "frames": frames}),
            req,
            facts,
            reasoning_effort_applied="high",
        )

    assert parse("求导后仍是 0/0，比较分子与分母的首项。", "还不能直接代值。") is not None
    assert parse("此时已不是 0/0，而是可以用等价无穷小拆分。", "") is None
    assert parse("再比较次数。", "求导后不再是零比零型。") is None
    assert parse("因为分子分母都趋于 0，且分母在 0 附近不为 0，可用洛必达。", "") is None
    assert parse("分母的导数在去心邻域内不为零，可用洛必达。", "") is not None
    assert parse("The denominator is nonzero, so apply L’Hôpital.", "") is None
    assert parse("The denominator derivative is nonzero, so apply L’Hôpital.", "") is not None
    assert parse(r"$$\ne^{x^2}-1\sim x^2$$", "") is None
    assert parse(r"$$\int_0^0=0$$", "") is None
    assert parse("$$\ne^{x^2}-1\\sim x^2\n$$", "") is not None
    assert (
        parse(
            r"$$\frac{\int_0^x f(t)dt}{x^n}=\begin{cases}0,&n>k+1\\ \infty,&n<k+1\end{cases}$$", ""
        )
        is None
    )
    assert (
        parse(
            r"$$\frac{\int_0^x f(t)dt}{x^n}=\begin{cases}0,&n<k+1\\ a/(k+1),&n=k+1\end{cases}$$", ""
        )
        is not None
    )
    assert parse(r"所以原式的极限是 $\frac{1}{3}$。", "") is None
    assert parse(r"所以原式的极限是 $0.25$。", "") is not None
    assert parse("一开始不能直接求值。", "The limit is 0.") is None
    target = facts.expressions[0]
    assert parse("$$" + target + "=0.5$$", "") is None
    assert parse("$$" + target + r"=\frac{2}{8}$$", "") is not None
    assert parse("$$" + target + r"=\frac{1}{8}+\frac{1}{8}$$", "") is not None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "question",
    [
        r"$\lim_{x\to0}\frac{x^2}{x^2}$ + 7",
        r"$\lim_{x\to0}\frac{x^2}{x^2}$ = 12",
        r"$\lim_{x\to0}\frac{\int_0^1 t\,dt}{x^2}$",
        r"$\lim_{x\to0}\frac{\int_0^x \sin (1/t)\,dt}{x^2}$",
        r"$\lim_{x\to0}\frac{e^{x}-1}{x^2}$",
        r"$\lim_{x\to0}\frac{x^{-2}}{x^2}$",
        r"$\lim_{x\to0}\frac{x^2}{x^{99999}}$",
    ],
)
async def test_only_the_intended_whole_limit_can_be_credited(question):
    req = lecture.CustomLectureRequest(question_text=question)
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    assert not facts.sympy_verified and "纯概念" not in facts.verification_summary


@pytest.mark.parametrize("power", ["x^{2+x}", "x^{2x}", "x^2^3", "x^2^{3}", "e^x^2", "x^{-1}"])
def test_variable_or_ambiguous_powers_do_not_reach_the_worker(power):
    def unexpected(*_):
        pytest.fail("ambiguous power reached the compiler")

    target = r"\lim_{x\to0}\frac{" + power + "}{x^2}"
    assert lecture_limits.extract([target], unexpected) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "question",
    [
        r"求 2 + $\lim_{x\to0}\frac{x^2}{x^2}$",
        r"$\lim_{x\to0}\frac{x^2}{x^2}$ × 3",
        r"求 $\lim_{x\to0}\frac{x^2}{x^2}$ 的平方",
        r"$\lim_{x\to0}\frac{x^2}{x^2}$ 和 $\int_0^1 x\,dx$",
        r"求 $\lim_{x\to0}\frac{x^2}{x^2}$ − 1",
    ],
)
async def test_no_badge_for_operations_or_second_exercises_around_delimiters(question):
    facts, _ = await lecture.compute_verified_fact_sheet(
        lecture.CustomLectureRequest(question_text=question)
    )
    assert not facts.sympy_verified


@pytest.mark.asyncio
async def test_later_arithmetic_in_guidance_is_not_an_extension_of_the_target():
    question = INTEGRAL + "代入后还要算 $x$ + 1 吗？"
    facts, _ = await lecture.compute_verified_fact_sheet(
        lecture.CustomLectureRequest(question_text=question)
    )
    assert facts.sympy_verified and facts.computed_values["final_answer"] == "1/4"


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["zh", "en"])
async def test_custom_check_hides_work_until_review_without_losing_limit_stem(language):
    import json

    req = lecture.CustomLectureRequest(question_text=INTEGRAL, language=language)
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    target = r"\lim_{x\to0}\frac{\int_0^x (e^t-1)\,dt}{x^2}"
    worked = "$$" + target + r"\stackrel{\text{洛}}{=}\lim_{x\to0}\frac{e^x-1}{2x}=\frac{1}{2}$$"
    question = "用四步法算该极限等于多少？" if language == "zh" else "What is this limit?"
    solution = "试算得 1/2" if language == "zh" else "The new result is 1/2."
    normal = {"keypoint": "对照", "board_markdown": "保留普通板书。"}
    test_frame = {
        "keypoint": solution,
        "board_markdown": worked,
        "spoken_narration": solution,
        "quick_check": {
            "question": question,
            "expected_answer": "1/2",
            "praise": solution,
            "nudge": "看一眼最低次项。",
        },
    }
    deck = lecture._parse_and_validate_llm_lecture(
        json.dumps({"title": "积分与极限", "frames": [normal, normal, normal, test_frame]}),
        req,
        facts,
        reasoning_effort_applied="high",
    )
    assert deck
    assert any(getattr(b, "markdown", "") == "保留普通板书。" for b in deck.frames[0].blocks)
    frame = deck.frames[-1]
    qc = frame.quick_check
    assert qc and question in qc.question_zh and target in qc.question_zh
    public = json.dumps(frame.model_dump(exclude={"quick_check"}), ensure_ascii=False)
    for answer in ("1/2", "frac{1}{2}", "stackrel", "1/4", "Verified Anchor", "验算"):
        assert answer not in public
    assert "stackrel" in qc.solution_markdown and "frac{1}{2}" in qc.solution_markdown
    assert qc.expected_answer_canonical == "1/2"
    assert qc.anchor_block_id in {block.id for block in frame.blocks}
    assert deck.to_whiteboard_deck().frames[-1].quick_check == qc
    director, _ = lecture._build_director_prompts(req, facts)
    assert "worked_solution" in director


@pytest.mark.asyncio
async def test_custom_check_covers_local_and_injected_socratic_checks():
    import json

    req = lecture.CustomLectureRequest(question_text=INTEGRAL, pace_mode="socratic")
    facts, _ = await lecture.compute_verified_fact_sheet(req)
    local = lecture._compile_deterministic_custom_deck(
        req, facts, degraded=True, degraded_reason="timeout", reasoning_effort_applied="high"
    )
    normal = {"keypoint": "首项", "board_markdown": "积分后为四次，答案为 1/4。"}
    injected = lecture._parse_and_validate_llm_lecture(
        json.dumps({"title": "先比较次数", "frames": [normal] * 5}),
        req,
        facts,
        reasoning_effort_applied="high",
    )
    for deck in (local, injected):
        assert deck
        checks = [frame for frame in deck.frames if frame.quick_check]
        assert checks
        for frame in checks:
            assert frame.quick_check.solution_markdown
            assert "1/4" not in frame.model_dump_json(exclude={"quick_check"})
            assert not frame.narration.audio_url
            assert all("答案" not in cue.text for cue in frame.narration.captions)


@pytest.mark.parametrize(
    ("line", "invalid"),
    [
        ("先看两侧\n左极限是 1/3。", True),
        ("先比较次数\n\n右极限不存在。", True),
        ("**结论**\n- 左极限是 $1/3$。", True),
        ("从左侧趋近时，左极限为 1/3 而右极限为 1/2。", True),
        ("左极限为 1/2，而右极限为 1/3。", True),
        ("左极限为 1/2，右极限却是 1/3。", True),
        ("若左极限为 1/2，而右极限为 1/3，则如何判断？", False),
        ("分别检查左右极限是否存在。", False),
        ("先假设左右极限不同，再反证。", False),
        ("若左极限与右极限不等，那么原极限不存在。", False),
        ("分母非零，可以用洛必达法则吗？", False),
        ("若分母在零点为零，可直接用洛必达吗？", False),
        ("分子在零点不可导，所以用洛必达。", False),
        ("分母在零点的导数非零，所以应用洛必达。", False),
        ("因为分母在零点附近不为零，所以不能直接使用洛必达。", False),
        ("分母的导数为零，但是仍可用洛必达法则。", True),
        ("分母的导数在去心邻域处处等于0，但我们依然能用洛必达。", True),
        ("分母的导数在去心邻域内恒为 0，可以使用洛必达。", True),
        ("求导一次后，不再为 0/0 型。", True),
        ("一次求导后，已经不是零比零。", True),
        ("如果求导后不再是 0/0，该怎么做？", False),
        ("求导后，分母导数在 $x=0$ 处为 0，可以应用洛必达。", False),
        ("The denominator is nonzero, so can we apply L'Hôpital?", False),
        ("The denominator is nonzero, so we can use L'Hôpital's rule?", False),
        ("The derivative of the denominator is zero, so we can apply L'Hôpital's rule.", True),
        ("Check both sides. The left-hand limit is 1/3.", True),
        ("The left-hand limit is 1/2 and the right-hand limit is 1/3.", True),
        ("The left-hand limit is 1/3 and the right-hand limit is 1/2.", True),
        ("The left-hand limit is 1/2 and the right-hand limit is 1/2.", False),
        (
            "If the left-hand limit is 1/2 and the right-hand limit is 1/3, what can you infer?",
            False,
        ),
        ("左极限是 $1/3$ 吗？", False),
        ("左极限不是 $1/2$。", True),
        ("若左极限不是 $1/2$，该怎么办？", False),
        ("分子在这一点的左极限为 0。", False),
        ("左右极限存在但不相等。", True),
        ("由此可得原式的极限并不存在。", True),
        ("最终答案为 $\\frac{1}{2}$（即 0.5）。", False),
        ("最终答案为 $\\frac{1}{3}$（化简后）。", True),
        ("左极限为 $\\frac{1}{3}-\\frac{1}{6}$。", False),
        ("左、右极限分别为 0.5，0.333。", True),
        ("原极限为 $\\frac{1}{2}$，分母为 $x^2$。", False),
        ("原极限为 $0.5x$。", False),
        ("The original limit is 0.5 times 2.", False),
        ("左极限是 0.5 倍的右极限。", False),
        ("右极限为 .25。", True),
        ("左极限为 +.50。", False),
        ("左极限是 -0.5。", True),
        ("左极限就是二分之一。", False),
        ("右极限是三分之一。", True),
        ("若分母的导数在去心邻域处处为零，就可以使用洛必达。", True),
        ("如果分母非零，则可直接用洛必达。", True),
        ("如果分母非零，就可直接用洛必达法则吗？", False),
        ("If the denominator is nonzero, then we can apply L'Hôpital.", True),
        ("If the denominator is nonzero, can we apply L'Hôpital?", False),
        ("左极限为 1/2，右极限等于三分之一。", True),
        ("Look at both sides\n- The left limit is 1/3.", True),
        ("先想想若左极限等于 3 会怎样。", False),
        ("检查：\n$$\\lim_{x\\to0^+}\n\\frac{1-\\cos x}{x^2}=1/3$$", True),
        ("检查：\n$$\\lim_{x\\to0^+}\n\\frac{1-\\cos x}{x^2}=1/2$$", False),
        ("若\n$$\\lim_{x\\to0^+}\\frac{1-\\cos x}{x^2}=1/3$$，怎么判断？", False),
        ("先从右侧趋近。\n因此左极限为 -0.5。", True),
        ("原极限为 $-\\frac{-1}{2}$。", False),
        ("原极限为 $\\frac{1}{-2}$。", True),
        ("左极限是 $\\frac{2}{4}$，而右极限是 $\\frac{1}{3}$。", True),
        (r"$2\,\lim_{x\to0}\frac{1-\cos x}{x^2}=1$", False),
        (r"$\lim_{x\to0}\frac{1-\cos x}{x^2}\,=\,1/3$", True),
        ("左极限与右极限都不存在。", True),
        (r"右极限是 $+\infty$。", True),
        (r"左侧极限趋于 $-\infty$。", True),
        ("所求极限发散。", True),
        ("左极限和右极限不相等。", True),
        ("The left and right limits are unequal.", True),
        ("The limit diverges.", True),
        ("The left-hand limit is infinite.", True),
        ("Both one-sided limits are 0.50.", False),
        ("If the limit is 3, what would change?", False),
        ("如果原式的极限是 2，是否矛盾？", False),
        ("若右极限为 2，则需要重新验算。", False),
        ("左侧极限为 -1。", True),
        ("左极限是 1/0。", True),
        ("左极限是 1/4 + 1/4。", False),
        (r"所以左极限为 $+\frac{1}{2}$。", False),
        (r"右极限为 \(\frac{2}{4}\)。", False),
        (r"右极限为 \(\frac{2}{5}\)。", True),
        (r"右极限为 $dfrac13$。", True),
        (
            r"计算后得到 $\displaystyle \lim_{x\rightarrow 0^{+}}\dfrac{1-\cos x}{x^{2}}=0.4$。",
            True,
        ),
        (r"另外，$\lim_{x\to1^+}\frac{1-\cos x}{x^2}=0.4$。", False),
        (r"假设 $\lim_{x\to0^+}\frac{1-\cos x}{x^2}=3$，会怎样？", False),
        ("分母不可导，但仍能直接用洛必达。", True),
        ("分母的导数在去心邻域处处为零，因此可以使用洛必达。", True),
        ("分母的导数在去心邻域中不存在，所以可以用洛必达。", True),
        ("分母的导数在零点为零，可以用洛必达法则。", False),
        ("分母的导数在零点不存在，可以用洛必达法则。", False),
        ("分母导数为零，可以用洛必达法则吗？", False),
        ("分母导数为零，不可以用洛必达法则。", False),
        ("分子可导，分母在去心邻域内可导且导数非零，可以用洛必达。", False),
        ("The derivative of the denominator is zero, so use L’Hôpital.", True),
        ("The denominator derivative is zero at zero, so we may apply L'Hôpital.", False),
        ("The numerator is differentiable, so first check the other conditions.", False),
        ("The derivative of the denominator is nonzero, so apply L'Hôpital.", False),
        ("The derivative of denominator is nonzero, so apply L'Hôpital.", False),
        ("分母的导数是零，就可用洛必达。", True),
        ("求导后不再是0/0型吗？", False),
        ("The left- and right-hand limits are different.", True),
        ("The right-hand limit doesn't exist.", True),
        ("左、右极限不相等。", True),
        ("左右两侧极限不相等。", True),
        ("分母的导数在零点附近为 0，所以使用洛必达。", True),
        ("原极限为3。", True),
        ("因此右极限为零。", True),
        ("所以左右极限分别是 1/2 和 -1/2。", True),
        ("左右极限分别是 0.5 和 1/2。", False),
        ("The left-hand limit is negative infinity.", True),
        ("The limit is not 1/2.", True),
        ("The limit is not 3.", False),
        ("本题的左极限存在且等于 1/3。", True),
        ("计算得左极限为 1/3。", True),
        ("如果本题的左极限存在且等于 1/3，会怎样？", False),
        ("左极限为 $0.25 * 2$。", False),
        ("右极限为 $0.25 × 2$。", False),
        (r"右极限为 $\boxed{\frac{2}{5}}$。", True),
        (r"因此左极限是 $\boxed{\frac{1}{2}}$。", False),
        ("左极限是 ０．４。", True),
        ("左极限为 ０．５。", False),
        ("左极限不存在。", True),
        ("右极限发散到无穷。", True),
        ("左右极限均为 3。", True),
        ("左极限和右极限都为 2。", True),
        (r"右极限是 $\frac13$。", True),
        ("右极限是 $\tfrac13$。", True),
        (r"所以左极限等于 $-\tfrac12$。", True),
        ("The right-hand limit does not exist.", True),
        ("Both one-sided limits are 1/3.", True),
        (r"$\lim_{x\to0^+}\frac{1-\cos x}{x^2}=\frac13$", True),
        (r"$\lim_{x\to 0^{-}}\frac{1-\cos x}{x^2}=-1/2$", True),
        (r"$\lim_{x\to0^-}\frac{1-\cos x}{x^2}=\frac{1}{2}$", False),
        (r"$\lim_{x\to0^+}\frac{\sin x}{x}=1$", False),
        ("如果左极限不存在，双侧极限就不存在。", False),
        ("右极限不为 3。", False),
        ("右极限为 0.50。", False),
        ("右极限不存在吗？", False),
        ("假如左右极限均为 3，原式会怎样？", False),
        ("The right-hand limit is 0.5.", False),
        ("The left-hand limit does not exist?", False),
        (r"左右极限均为 $\dfrac{2}{4}$。", False),
        ("分母的导数在去心邻域中处处为 0，所以用洛必达。", True),
        ("分子在去心邻域中不可导，仍然可以用洛必达法则。", True),
        ("分子不可导，不可用洛必达。", False),
        ("若分母导数为零，应避免直接使用洛必达。", False),
        ("分母导数在零点为零，但去心邻域内不为零，可以用洛必达。", False),
        ("The numerator is not differentiable, so we can apply L'Hôpital.", True),
        ("The numerator is not differentiable, so we cannot apply L'Hôpital.", False),
    ],
)
def test_only_claims_about_this_verified_limit_can_invalidate_a_frame(line, invalid):
    values = dict(
        kind="power_limit",
        integral=False,
        derivative_zero_over_zero=True,
        final_answer="1/2",
        left="1/2",
        right="1/2",
    )
    target = r"\lim_{x\to0}\frac{1-\cos x}{x^2}"
    assert lecture_limits.contradicts(line, values, target) is invalid


_HALF_TARGET = r"\lim_{x\to0}\frac{1-\cos x}{x^2}"


def _half_limit_deck(check, board="先写出分母的次数。", **extra):
    import json

    req = lecture.CustomLectureRequest(question_text=f"求 ${_HALF_TARGET}$。", pace_mode="standard")
    facts = lecture.VerifiedFactSheet(
        solver_domain="calculus",
        sympy_verified=True,
        verification_mode="sympy_verified",
        expressions=[_HALF_TARGET],
        computed_values=dict(
            kind="power_limit",
            integral=False,
            derivative_zero_over_zero=True,
            denominator_power=2,
            numerator_order=2,
            left="1/2",
            right="1/2",
            final_answer="1/2",
            value_latex=r"\frac{1}{2}",
        ),
    )
    step = dict(keypoint="比较次数", board_markdown="核对分子和分母的最低次项。")
    final = dict(keypoint="核验", board_markdown=board, quick_check=check)
    return lecture._parse_and_validate_llm_lecture(
        json.dumps(dict(title="比较次数", frames=[step, step, step, final], **extra)),
        req,
        facts,
        reasoning_effort_applied="high",
    )


def test_same_limit_in_either_direction_but_not_an_extra_example():
    values = dict(
        kind="power_limit",
        integral=False,
        derivative_zero_over_zero=True,
        final_answer="1/2",
        left="1/2",
        right="1/2",
    )
    for sign in ("^-", "^+", "⁻", "⁺", "-", "+", "^{-}", "^{+}"):
        for prefix in ("", "代入得", "可见", "计算得", "假设"):
            for denominator, numerator in [
                ("x^2", r"1-\cos x"),
                ("x^{2}", r"1-\cos x"),
                ("x", r"\sin x"),
            ]:
                expr = rf"\lim_{{x\to 0{sign}}}\dfrac{{{numerator}}}{{{denominator}}}"
                for value in ("0.5", r"\frac12", "1/2", "1/3", r"\frac13", r"\dfrac{1}{3}", "0.33"):
                    line = prefix + "$" + expr + "=" + value + "$。"
                    mismatch = value not in ("0.5", r"\frac12", "1/2")
                    should_reject = prefix != "假设" and denominator != "x" and mismatch
                    assert (
                        lecture_limits.contradicts(line, values, _HALF_TARGET) is should_reject
                    ), line


@pytest.mark.parametrize(
    "field",
    [
        "question",
        "expected_answer",
        "worked_solution",
        "nudge",
        "praise",
        "feynman_intuition",
        "suggested_questions",
    ],
)
@pytest.mark.parametrize(
    "wrong", ["左极限不存在。", r"右极限等于 $\frac13$。", "分子在去心邻域内不可导，所以用洛必达。"]
)
def test_false_limit_claims_do_not_survive_in_optional_fields(field, wrong):
    check = dict(
        question="分母是几次幂？",
        expected_answer="2",
        nudge="只看分母。",
        worked_solution="分母为 $x^2$。",
    )
    extra = {}
    if field == "suggested_questions":
        extra[field] = [wrong, "怎样比较次数？"]
    elif field == "feynman_intuition":
        extra[field] = wrong
    else:
        check[field] = wrong
    deck = _half_limit_deck(check, **extra)
    assert deck
    assert "左极限不存在" not in deck.model_dump_json()
    assert "右极限等于" not in deck.model_dump_json()
    assert "不可导" not in deck.model_dump_json()
    qc = deck.frames[-1].quick_check
    if field in ("question", "expected_answer"):
        assert qc is None
    else:
        assert qc and qc.expected_answer_canonical == "2"
    if field == "suggested_questions":
        assert deck.suggested_questions_zh == ["怎样比较次数？"]


_OTHER_LIMIT = r"\lim_{t\to0}\frac{\sin t}{t}"


@pytest.mark.parametrize(
    "factor,suffix,key",
    [
        ("-", "", "-1/2"),
        ("2", "", "1"),
        (r"2\,", "", "1"),
        (r"2\cdot", "", "1"),
        (r"\frac{1}{2}\times", "", "1/4"),
        ("3-", "", "5/2"),
        ("", "+1", "3/2"),
        (r"-\left(", r"\right)^2", "-1/4"),
        (r"\frac{", "}{2}", "1/4"),
        (r"\sqrt{", "}", r"\frac{\sqrt{2}}{2}"),
    ],
)
def test_limit_stem_keeps_the_entire_quantity_being_graded(factor, suffix, key):
    target = factor + _HALF_TARGET + suffix
    check = {"question": "这个极限等于多少？", "expected_answer": key}
    for lhs in (target, "L=" + target, r"\begin{aligned}L&=" + target):
        board = (
            "$$" + lhs + "=" + key + (r"\end{aligned}" if lhs.startswith(r"\begin") else "") + "$$"
        )
        deck = _half_limit_deck(check, board)
        assert deck, board
        frame = deck.frames[-1]
        qc = frame.quick_check
        expected = "$" + target + "$\n" + check["question"]
        assert qc and qc.question_zh == expected, board
        assert qc.expected_answer_canonical == key
        assert qc.solution_markdown and "=" + key in qc.solution_markdown
        assert frame.blocks[0].markdown == expected
        assert frame.blocks[1].prompt == expected
        assert "=" + key not in frame.model_dump_json(exclude={"quick_check"})
        assert not lecture.has_incomplete_board_math(qc.question_zh)


@pytest.mark.parametrize(
    "tail",
    [
        r"\stackrel{\text{洛}}{=}1",
        r"\approx 1",
        r"\rightarrow 1",
        r"\to 1",
        r"\Rightarrow 1",
        r"\quad\text{答案为 }1",
        r"\;\text{解得 }1",
    ],
)
def test_limit_stem_stops_at_the_derivation_of_a_new_example(tail):
    for question in ["这个极限等于多少？", "What is this limit?", "求原式的值。"]:
        check = dict(question=question, expected_answer="1")
        deck = _half_limit_deck(check, "$$" + _OTHER_LIMIT + tail + "$$")
        assert deck, tail
        expected = "$" + _OTHER_LIMIT + "$\n" + question
        frame = deck.frames[-1]
        assert frame.quick_check and frame.quick_check.question_zh == expected
        assert frame.blocks[0].markdown == expected


def test_limit_stem_distinguishes_conditions_and_cases_from_worked_relations():
    for target, key in [
        (r"\lim_{\substack{x\to0\\y=x}}\frac{\sin x}{x}", "1"),
        (r"\lim_{x\to0}\begin{cases}x, & x>0\\ -x, & x\le 0\end{cases}", "0"),
        ("2-" + _HALF_TARGET, "3/2"),
    ]:
        for expr in [target + "=" + key, r"\boxed{" + target + "=" + key + "}"]:
            question = "这个极限的结果是几？"
            deck = _half_limit_deck(
                dict(question=question, expected_answer=key), "$$" + expr + "$$"
            )
            assert deck, expr
            check = deck.frames[-1].quick_check
            assert check and check.question_zh == "$" + target + "$\n" + question


@pytest.mark.parametrize(
    "question,answer,board,accepted",
    [
        ("What is the limit?", "DNE", "", False),
        ("What is the limit?", "does not exist", "", False),
        ("What is the limit?", "undefined", "", False),
        ("What is the limit?", "infinity", "", False),
        ("What is the limit?", "1/0", "", False),
        ("求该极限。", "发散", "", False),
        ("求该极限。", "无极限", "", False),
        ("求该极限。", "0.333", "", False),
        ("求该极限。", "L=0.5", "", True),
        ("求该极限。", "-0.5", "", False),
        ("求该极限。", "2/4", "", True),
        ("求该极限。", "二分之一", "", True),
        ("求该极限。", "三分之一", "", False),
        ("求该极限。", "1/2", "", True),
        ("求该极限。", r"\boxed{\frac{1}{3}}", "", False),
        ("求该极限。", r"\boxed{\frac{1}{2}}", "", True),
        ("求该极限。", r"\(\frac{1}{3}\)", "", False),
        ("求该极限。", "½", "", True),
        ("What is the original expression?", "1", "", False),
        ("What is the limit squared?", "0.25", "", True),
        ("求这个极限的左极限。", "1/3", "", False),
        ("这个极限的右极限是多少？", "1/3", "", False),
        ("What is the left-hand limit?", "1/3", "", False),
        ("求右极限。", "1/2", "", True),
        ("请问所求极限是多少？", "1/3", "", False),
        ("你算出的极限值是几？", "1/3", "", False),
        ("这道题的极限是几？", "1/3", "", False),
        ("求原式的值。", "0.4", "", False),
        ("求极限。", "L=0.333", "", False),
        ("求极限。", "1/2 + 0", "", True),
        ("求极限。", "0.5", "", True),
        ("求该极限。", "1/3", "", False),
        ("求该极限的分子极限。", "0", "", True),
        ("直接写出极限值。", "1", "", False),
        ("What is the value of the original limit?", "1", "", False),
        ("Compute the following limit.", "1", "", False),
        ("Give the value of this limit.", "1", "", False),
        ("What is the limit of the numerator?", "0", "", True),
        ("写出所求极限的两倍。", "1", "", True),
        (f"求 $2{_HALF_TARGET}$。", "1", "", True),
        (f"求 $-{_HALF_TARGET}$。", "-1/2", "", True),
        (f"求 ${_HALF_TARGET}$ 与 1 的和。", "1.5", "", True),
        (f"写出 ${_HALF_TARGET}$ 的结果。", "2/3", "", False),
        (f"写出 ${_HALF_TARGET}$ 的值。", "1", "", False),
        (f"求 ${_HALF_TARGET}$。", "1/3", "", False),
        (f"计算 ${_HALF_TARGET}$ 的值。", r"\frac13", "", False),
        ("所求极限是多少？", "不存在", "", False),
        ("原式的极限是多少？", "-0.5", "", False),
        ("What is this limit?", "0.25", "", False),
        ("What limit does the quotient approach?", r"\infty", "", False),
        ("这个极限等于多少？", r"\dfrac{2}{4}", "", True),
        ("这个极限等于多少？", "0.50", "", True),
        ("分子的极限是多少？", "0", "", True),
        ("分母的次数是多少？", "2", "", True),
        (f"求 ${_HALF_TARGET}+1$。", "3/2", "", True),
        (f"求 ${_HALF_TARGET}$ 的两倍。", "1", "", True),
        (r"求 $\lim_{x\to0}\frac{\sin x}{x}$。", "1", "", True),
        ("What is this limit?", "1", r"$$\lim_{x\to0}\frac{\sin x}{x}=1$$", True),
        ("该极限等于多少？", "1", r"$$\lim_{x\to0}\frac{\sin x}{x}=1$$", True),
    ],
)
def test_direct_limit_check_uses_the_verified_value_only_for_the_matching_whole_target(
    question, answer, board, accepted
):
    deck = _half_limit_deck(
        dict(question=question, expected_answer=answer), board=board or "比较分子与分母的次数。"
    )
    if not accepted:
        assert deck is None
        return
    assert deck and deck.frames[-1].quick_check
    assert deck.frames[-1].quick_check.expected_answer_canonical == answer
