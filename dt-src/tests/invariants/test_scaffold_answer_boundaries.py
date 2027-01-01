"""Step acceptance must not turn a student's intermediate equation into a solved value."""

import pytest

from deeptutor.services.practice import step_scaffold_runtime as steps


def _grade(key, attempt, kind="numeric", *, subject="h_math", prompt="算出所求的值。", **kwargs):
    return steps._grade_step_answer(
        expected_answer=key,
        user_answer=attempt,
        answer_type=kind,
        options={},
        distractor_misconceptions=kwargs.pop("distractors", {}),
        step_checker=kwargs.pop("checker", ""),
        kc_default_checker="",
        kc_default_plugin=kwargs.pop("plugin", ""),
        subject_id=subject,
        prompt_zh=prompt,
        language="zh",
        **kwargs,
    )


@pytest.mark.parametrize("kind", ["numeric", "symbolic", "short"])
@pytest.mark.parametrize(
    "attempt",
    [
        "1=15",
        "5=15",
        "0.15=15",
        "2x=15",
        r"$2x = 15$",
        "３ｘ=15",
        "2*x=15",
        "x+1=15",
        "x^2=15",
        r"\sqrt{x}=15",
        r"\frac{x}{2}=15",
        "x)=15",
        "f(x=15",
        "P(B|A=15",
        "f[x)=15",
        "f((x)=15",
        "x_=15",
        "x^=15",
        "x_{}=15",
        "f()=15",
        "f(x+)=15",
        "f(x,)=15",
        r"x\times 2=15",
        r"x\cdot y=15",
        r"x\div 2=15",
        r"x\pm 1=15",
        r"\sqrt2=15",
        r"\frac12=15",
        r"\sin x=15",
        r"\ln(x)=15",
        r"\int x dx=15",
        "x.=15",
        "x.4=15",
        "x,=15",
        "三=15",
        "sin(x)=15",
        "sqrt(x)=15",
        "dfrac12=15",
    ],
)
def test_a_numeric_step_does_not_strip_an_unfinished_or_composite_left_side(kind, attempt):
    assert not _grade("15", attempt, kind).is_correct


@pytest.mark.parametrize(
    ("prefix", "key"),
    [
        ("x", "15"),
        ("x_1", "15"),
        ("v_{max}", "15"),
        ("f'(1)", "15"),
        ("P(B|A)", "1/3"),
        ("f(x+1)", "15"),
        (r"\Delta U", "15"),
        (r"\alpha", "15"),
        ("A^{-1}", "15"),
        ("A^T", "15"),
        ("f(x^2)", "15"),
        (r"\frac{dy}{dx}", "15"),
        ("答案", "15"),
        ("f(1/2)", "15"),
        ("f(x/y)", "15"),
        ("x_{i+1}", "15"),
        (r"f(\sqrt{x})", "15"),
        (r"f\left(x\right)", "15"),
        (r"P\left(B\mid A\right)", "1/3"),
        ("v₁", "15"),
        ("θ", "15"),
        ("F_0.025", "15"),
    ],
)
def test_plain_value_blanks_still_accept_intact_assignment_labels(prefix, key):
    assert _grade(key, prefix + "=" + key).is_correct


@pytest.mark.parametrize(
    "left", ["x^2", "2x", r"\sqrt{x}", r"\frac{x}{2}", "a+b", "x/2", r"x\times 2", "x²", "x×2"]
)
def test_a_formula_slot_can_serialize_its_own_explicit_left_hand_side(left):
    prompt = "填写：" + left + "={{result}}"
    assert _grade("15", left + "=15", prompt=prompt).is_correct
    assert not _grade("15", left + "=16", prompt=prompt).is_correct
    assert _grade(left + "=15", left + "=15", "equation").is_correct


@pytest.mark.parametrize(
    "subject", ["j_math", "h_math", "u_calc", "u_prob", "u_linalg", "j_phys", "h_phys"]
)
def test_domain_dispatch_cannot_help_an_invalid_assignment_bypass_the_step_check(subject):
    for attempt in ("1=15", "f(x=15", "x^=15", "x_{}=15", "2x=15", "x+1=15", "＝15"):
        assert not _grade("15", attempt, "short", subject=subject).is_correct
    assert _grade("15", "x＝15", "short", subject=subject).is_correct
    assert _grade("15", r"\frac{dy}{dx}=15", "short", subject=subject).is_correct


def test_a_fixed_unit_field_supplies_the_unit_only_for_a_complete_value():
    for unit in (None, "m/s"):
        settings = dict(
            subject="j_phys",
            plugin="physics",
            checker="check_si_dimensions",
            enforce_target_unit=True,
            unit_suffix=unit,
            prompt="速度是多少？",
        )
        assert _grade("15 m/s", "15", **settings).is_correct is bool(unit)
        for correct in ("15 m/s", "v=15m/s"):
            assert _grade("15 m/s", correct, **settings).is_correct
        for incomplete in ("15/", "15+", "15 m", "54 km/h", "2v=15", "2v=15 m/s"):
            assert not _grade("15 m/s", incomplete, **settings).is_correct


@pytest.mark.parametrize(
    ("prompt", "target"),
    [
        ("求 $2x$ 的值。", "2x"),
        ("已知 $x=14$，求 $x+1$。", "x+1"),
        ("计算 x/2。", "x/2"),
        ("请算出 $x_1+x_2$。", "x_1+x_2"),
        (r"求 \(\sqrt{x}\) 的值。", r"\sqrt{x}"),
        (r"Find $x^2$.", "x^2"),
        ("What is 2x?", "2x"),
        ("Evaluate x + 1.", "x+1"),
    ],
)
def test_an_explicit_value_target_is_preserved_without_a_slot(prompt, target):
    assert _grade("15", target + "=15", prompt=prompt).is_correct
    assert not _grade("15", target + "=16", prompt=prompt).is_correct
    assert not _grade("15", target + "=15", prompt="已知 $" + target + "=30$，求 $x$。").is_correct
    assert not _grade("15", target + "=15", prompt="求 $" + target + "+1$。").is_correct


def test_a_partial_equation_cannot_advance_or_unlock_later_steps(tmp_path, request):
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.storage.sqlite_conn import checkpoint_and_close_sqlite_pool
    from tests.learning.test_step_scaffold_fire_wiring import (
        _build_prereq_progress,
        _init_cognition_and_practice_db,
        _single_step_l2_spec,
    )

    request.addfinalizer(lambda: checkpoint_and_close_sqlite_pool(tmp_path))
    path = "path_answer"
    store = LearningStore(tmp_path / "learning")
    store.save(_build_prereq_progress(path, 1700200000.0))
    db = tmp_path / "cognition.db"
    _init_cognition_and_practice_db(db, with_notebook_rows=True)
    runtime = steps.StepScaffoldRuntime(learning_store=store, cognition_db_path=db)
    spec = _single_step_l2_spec()
    spec.stem_zh = "解 $2x=30$，再算 $x+1$。"
    spec.final_answer = "16"
    spec.steps = [
        spec.steps[0].model_copy(
            update={
                "step_id": f"s{i}",
                "step_index": i,
                "prompt_zh": prompt,
                "expected_answer": key,
                "action_zh": action,
            }
        )
        for i, (prompt, key, action) in enumerate(
            [("求 x。", "15", "同除以二。"), ("求 x+1。", "16", "代入。")], 1
        )
    ]
    session = runtime.start_session(
        path_id=path, atlas_kc_id="kc.target", mode="L2", problem_spec=spec, seed=1
    )
    sid = session["session_id"]

    def submit(step_id, answer):
        return runtime.submit_step(
            path_id=path,
            session_id=sid,
            step_id=step_id,
            answer=answer,
            confidence="certain",
            now=1700200001.0,
        )

    wrong = submit("s1", "2x=15")
    assert not wrong["is_correct"] and wrong["next_step_index"] == 0
    with pytest.raises(ValueError, match="first unfinished"):
        submit("s2", "16")
    state = store.load(path).step_scaffold_sessions[sid]
    assert not state.completed_step_ids and not state.completed_step_results
    fixed = submit("s1", "x=15")
    assert fixed["is_correct"] and fixed["next_step_index"] == 1
    assert submit("s2", "x+1=16")["session_completed"]


@pytest.mark.parametrize("kind", ["numeric", "equation", "symbolic", "short"])
@pytest.mark.parametrize(
    ("subject", "target", "wrong"),
    [
        ("u_calc", "x=15", "y=15"),
        ("u_calc", "x=15", "x+1=15"),
        ("u_calc", "x+1=15", "x=15"),
        ("u_calc", "x+1=15", "y=15"),
        ("u_calc", "x＝15", "y＝15"),
        ("j_phys", "x=15", "x=y=15"),
        ("u_calc", "x=15", "2x=15"),
        ("u_calc", "x=15", "1=15"),
        ("u_calc", "x=15", "x)=15"),
        ("u_calc", "x=15", "x,=15"),
        ("u_calc", "x=15", "x.=15"),
        ("u_calc", "x=15", "x=﹦15"),
        ("j_phys", "v_1=15", "v₂=15"),
        ("j_phys", "v_2=15", "v²=15"),
        ("u_calc", "x=2*y", "y=2*y"),
        ("u_calc", "f'(2)=15", "f'(1)=15"),
        ("u_calc", "f'(2)=15", "f(2)=15"),
        ("u_calc", "P(B|A)=1/3", "P(A|B)=1/3"),
        ("j_phys", "v=15 m/s", "s=15 m/s"),
        ("h_phys", "v=15 m/s", "t=54 km/h"),
        ("j_phys", "v_1=15", "v_2=15"),
        ("j_phys", "s=15", "S=15"),
    ],
)
def test_scaffold_assignments_preserve_the_named_target(kind, subject, target, wrong):
    assert not _grade(target, wrong, kind, subject=subject).is_correct


@pytest.mark.parametrize(
    ("subject", "target", "right"),
    [
        ("h_math", "x=15", "15=x"),
        ("u_calc", "x=15", "2x=30"),
        ("u_calc", "x+1=15", "x=14"),
        ("u_calc", "x＝15", "x＝15"),
        ("u_calc", "x=2*y", "y=x/2"),
        ("h_math", "x=2*y", "2*y=x"),
        ("j_phys", "v=15 m/s", "v=54 km/h"),
        ("j_phys", "v=15 m/s", "54 km/h=v"),
        ("j_phys", "v_1=15", "v1=15"),
        ("j_phys", "v_1=15", "v₁=15"),
        ("j_phys", "v_{12}=15", "v₁₂=15"),
        ("u_calc", "f'(x)=3", r"\frac{df}{dx}=3"),
        ("u_prob", "P(B|A)=1/3", r"P(B\mid A)=\frac13"),
        ("u_prob", "P(B|A)=1/3", r"P(B \vert A)=2/6"),
        ("u_calc", "f'(2)=15", r"f'(2)=\frac{30}{2}"),
    ],
)
def test_scaffold_assignment_variants_and_equivalent_rearrangements(subject, target, right):
    assert _grade(target, right, "equation", subject=subject).is_correct


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("subject", "target", "attempt", "right"),
    [
        ("custom", "v=15 m/s", "s=15 m/s", False),
        ("j_phys", "v=15 m/s", "v=54 km/h", True),
        ("h_phys", "v=15 m/s", "s=54 km/h", False),
        ("u_calc", "x=15", "y=15", False),
        ("u_calc", "x=15", "2x=15", False),
        ("u_calc", "x=15", "2x=30", True),
        ("u_calc", "x=15", "15=x", True),
        ("u_calc", "x=15", "x=30/2", True),
        ("u_calc", "x+1=15", "x=15", False),
        ("u_calc", "x+1=15", "x=14", True),
        ("u_calc", "x＝15", "y＝15", False),
        ("j_phys", "x=15", "x=y=15", False),
        ("u_calc", "x=15", "x＝15", True),
        ("j_phys", "v_1=15", "v_2=15", False),
        ("j_phys", "v_1=15", "v₁=15", True),
        ("j_phys", "v_1=15", "v₂=15", False),
        ("u_calc", "x=15", "x,=15", False),
        ("u_calc", "x=15", "x=﹦15", False),
        ("u_calc", "f'(x)=3", r"\frac{df}{dx}=3", True),
        ("u_calc", "f'(2)=15", "f(2)=15", False),
        ("u_calc", "f'(2)=15", "f'(1)=15", False),
        ("u_calc", "P(B|A)=1/3", "P(A|B)=1/3", False),
    ],
)
async def test_whiteboard_and_pure_grading_keep_declared_targets(subject, target, attempt, right):
    from deeptutor.services.practice import quick_check_grader as quick

    kp = subject + ".kc"
    spec = quick.WhiteboardQuickCheckSpec(
        check_id="q",
        kc_id=kp,
        question_zh="核对当前这一步。",
        expected_answer_canonical=target,
        anchor_frame_id="f",
        anchor_block_id="b",
    )
    pure = quick.grade_short_answer_pure(attempt, expected_answer=target, kp_id=kp)
    result = await quick.grade_quick_check(
        path_id="",
        kp_id=kp,
        check_id="q",
        frame_id="f",
        learner_answer=attempt,
        quick_check_spec=spec,
        learning_store=object(),
        guidance_policy="guided_flexible",
    )
    assert (pure["verdict"] == "correct") is right
    assert (result.verdict == "correct") is right
    assert not result.mutates_verified_mastered and not result.mutates_fsrs


@pytest.mark.parametrize("subject", ["u_calc", "j_phys", "h_math"])
@pytest.mark.parametrize("key", ["15", "x=15"])
@pytest.mark.parametrize(
    "relation",
    [
        "!=",
        "≠",
        "<=",
        ">=",
        "≤",
        "≥",
        r"\ne ",
        r"\neq ",
        r"\le ",
        r"\ge ",
        r"\leq ",
        r"\geq ",
        r"\geqslant ",
        r"\not= ",
        "＞＝",
        "≦",
        "≧",
        r"\neq = ",
        r"\leqq ",
        r"\notin ",
    ],
)
def test_a_bound_or_exclusion_never_resolves_a_numeric_target(subject, key, relation):
    from deeptutor.services.practice import quick_check_grader as quick

    for answer in ("x" + relation + "15", "$x" + relation + "15$"):
        assert not _grade(key, answer, "short", subject=subject).is_correct
        result = quick.grade_short_answer_pure(answer, expected_answer=key, kp_id=subject + ".test")
        assert result["verdict"] != "correct"


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("x<=15", "x<=15"),
        ("x>=15", "x>=15"),
        ("x≠15", "x≠15"),
        ("[1,15]", "[1,15]"),
        ("(-oo,15]", "(-oo,15]"),
        ("x<15", "x<15"),
        (r"P(X\leq 1)=1/2", r"P(X\leq 1)=1/2"),
        ("x=15", "x=15"),
        ("15", "15"),
        ("15", r"\frac{30}{2}"),
    ],
)
def test_relation_tasks_still_accept_the_written_relation(expected, answer):
    from deeptutor.services.practice import quick_check_grader as quick

    assert _grade(expected, answer, "short", subject="u_calc").is_correct
    assert (
        quick.grade_short_answer_pure(answer, expected_answer=expected, kp_id="u_calc.test")[
            "verdict"
        ]
        == "correct"
    )


@pytest.mark.parametrize(
    ("key", "bound"),
    [
        ("1/2", r"v\neq 0.5"),
        ("sqrt(2)", r"x\leq sqrt(2)"),
        ("v=15 m/s", "v>=15 m/s"),
        ("15 m/s", "v!=15m/s"),
        ("3V", "U≤3V"),
        ("pi", "x!=pi"),
        (r"\pi", r"x\ne\pi"),
        ("e", "x<=e"),
        ("x", "y≠x"),
        ("x=y", "x!=y"),
        ("sin(x)", r"y\geq sin(x)"),
    ],
)
def test_fractions_roots_and_units_do_not_drop_the_inequality(key, bound):
    from deeptutor.services.practice import quick_check_grader as quick

    for subject in ("u_calc", "j_phys"):
        assert not _grade(key, bound, "short", subject=subject).is_correct
        result = quick.grade_short_answer_pure(bound, expected_answer=key, kp_id=subject + ".test")
        assert result["verdict"] != "correct"


@pytest.mark.parametrize("label", [r"P(X\leq 0)", "P(X≤0)", "P(X<0)", r"F_{X\ge1}", r"P(A\mid B)"])
def test_a_condition_inside_the_name_does_not_change_the_value_check(label):
    assert _grade("1/2", label + "=1/2", "short", subject="u_prob").is_correct
    assert not _grade("1/2", label + "=1/3", "short", subject="u_prob").is_correct
    assert not _grade("1/2", label + r"=x\neq 0.5", "short", subject="u_prob").is_correct


@pytest.mark.parametrize("attempt", ["x<=15", r"x\neq 15", "f(x=15", "2x=15"])
def test_rejected_relations_and_equations_keep_the_configured_misconception(attempt):
    result = _grade("15", attempt, "short", subject="u_calc", distractors={attempt: "wrong_value"})
    assert not result.is_correct
    assert result.misconception_code == "wrong_value"
    assert result.grading_tier == "stem_distractor"


@pytest.mark.parametrize(
    ("key", "answer"),
    [
        ("1/2", "$0.5"),
        ("1/2", "0.5$"),
        ("1/2", "$$0.5"),
        ("1/2", "0.5$$"),
        ("1/2", "$0.5$$"),
        ("1/2", "$$0.5$"),
        ("1/2", "$$$0.5$$$"),
        ("1/2", r"\(0.5\]"),
        ("1/2", r"\[0.5"),
        ("1/2", r"\frac{1}{2}}"),
        ("1/2", "(1/2"),
        ("1/2", r"\left(0.5"),
        ("15", r"\boxed{15} + 1"),
        ("15", r"\boxed{15"),
        ("15", r"\boxed{15}\boxed{16}"),
        ("x=15", "x=$15"),
        ("x=15", "$x=15"),
        ("x=15", "$x=15$$"),
    ],
)
def test_broken_math_delimiters_cannot_turn_a_fragment_into_a_completed_value(key, answer):
    from deeptutor.services.practice import quick_check_grader as quick

    for subject in ("h_math", "u_calc", "j_phys", "custom"):
        assert not _grade(key, answer, "short", subject=subject).is_correct
        assert (
            quick.grade_short_answer_pure(answer, expected_answer=key, kp_id=subject + ".test")[
                "verdict"
            ]
            != "correct"
        )


@pytest.mark.parametrize(
    ("key", "answer"),
    [
        ("1/2", "0.5"),
        ("1/2", "$0.5$"),
        ("1/2", "$$0.5$$"),
        ("1/2", r"\(0.5\)"),
        ("1/2", r"\[0.5\]"),
        ("1/2", r"\left(0.5\right)"),
        ("1/2", r"$$\frac{1}{2}$$"),
        ("1/2", "(1/2)"),
        ("15", r"\boxed{15}"),
        ("15", r"$\boxed{15}$"),
        ("x=15", r"\boxed{x=15}"),
        ("1/2", r"$\boxed{\frac{1}{2}}$"),
        ("x=15", "$x=15$"),
        ("x=15", "$x$=$15$"),
        ("x=15", r"\[x=15\]"),
        ("(-oo,15]", "(-oo,15]"),
        ("(-∞,15]", "(-∞,15]"),
    ],
)
def test_complete_math_wrappers_and_interval_ends_survive_validation(key, answer):
    from deeptutor.services.practice import quick_check_grader as quick

    for subject in ("h_math", "u_calc", "j_phys", "custom"):
        assert _grade(key, answer, "short", subject=subject).is_correct
        assert (
            quick.grade_short_answer_pure(answer, expected_answer=key, kp_id=subject + ".test")[
                "verdict"
            ]
            == "correct"
        )


@pytest.mark.parametrize(
    ("key", "answer", "correct"),
    [
        ("100", "$100", False),
        ("100", r"\$100", False),
        ("100", "$100$", True),
        ("$100", "100", False),
        ("$100", "$100$", False),
        (r"\$100", "100", False),
        ("$100", r"\$100", True),
        (r"\$100", "$100", True),
        ("$100", "$100.00", True),
        ("$1,000", "$1,001", False),
        ("$10000", "$10000.01", False),
        ("$100", r"$\$100$", True),
        ("$0.50", "$.5", True),
        ("-$100", r"\$-100", True),
        ("-$100", "$100", False),
        ("$0", "$0.00", True),
        ("$1,234.50", r"\$1234.5", True),
        ("$100", r"\$10", False),
    ],
)
def test_literal_dollar_prices_keep_their_unit_instead_of_opening_math(key, answer, correct):
    from deeptutor.services.practice import quick_check_grader as quick

    for subject in ("h_math", "u_calc", "j_phys", "custom"):
        assert _grade(key, answer, "short", subject=subject).is_correct is correct
        result = quick.grade_short_answer_pure(answer, expected_answer=key, kp_id=subject + ".test")
        assert (result["verdict"] == "correct") is correct
