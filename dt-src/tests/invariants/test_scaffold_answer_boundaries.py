"""Step acceptance must not turn a student's intermediate equation into a solved value."""

import pytest

from deeptutor.services.practice import step_scaffold_runtime as steps


def _grade(key, attempt, kind="numeric", *, subject="h_math", prompt="算出所求的值。", **kwargs):
    return steps._grade_step_answer(
        expected_answer=key,
        user_answer=attempt,
        answer_type=kind,
        options={},
        distractor_misconceptions={},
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
