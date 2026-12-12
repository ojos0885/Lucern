"""Tests for OATutor StepScaffoldRuntime (Stage 1.1 Track 1A)."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3

import pytest

from deeptutor.api.contracts.responses.mastery import (
    StepHintResponse,
    StepScaffoldSessionResponse,
    StepSubmitResponse,
)
from deeptutor.learning.atlas.loader import AtlasRegistry, get_atlas_registry
from deeptutor.learning.models import (
    LearningProgress,
    ProblemStepSpec,
    StepHintLevel,
    StepScaffoldProblemSpec,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice import step_scaffold_runtime as rt_mod
from deeptutor.services.practice.learner_model import compute_kc_mastery_states
from deeptutor.services.practice.step_scaffold_runtime import (
    HintForbiddenInIndependentModeError,
    StepScaffoldRuntime,
    get_step_scaffold_session,
    request_step_scaffold_hint,
    start_step_scaffold_session,
    submit_step_scaffold_answer,
)


def _sample_bank_payload() -> dict[str, object]:
    return {
        "j_math.m1.k1": {
            "problem_id": "bank_jm_m1_k1",
            "atlas_kc_id": "j_math.m1.k1",
            "subject_id": "j_math",
            "difficulty_b": 0.4,
            "stem_zh": "计算并判断有理数加法 $(-3) + 5$ 的符号与结果 [Eedi: 符号规则校验]",
            "stem_en": "Compute $(-3) + 5$",
            "final_answer": "2",
            "steps": [
                {
                    "step_id": "step_choice",
                    "step_index": 1,
                    "kc_id": "j_math.m1.k1",
                    "prompt_zh": "第一步：判断异号两数相加结果的符号，并选出正确数值表示 [误区: 分数写法混淆]",
                    "action_zh": "比较绝对值大小：$|5| > |-3|$，取正号并作差 $5 - 3 = 2$",
                    "why_zh": "异号两数相加，取绝对值较大加数的符号",
                    "answer_type": "choice",
                    "expected_answer": "A",
                    "checker": "choice.exact_with_misconception",
                    "options": {
                        "A": "0.5 [Eedi: 精确小数选项]",
                        "B": "1/2 [Eedi: 等值但字面不同的分数]",
                        "C": "-0.5 [误区: 符号取反]",
                        "D": "1.5",
                    },
                    "distractor_misconceptions": {
                        "C": "jm_abs_neg_sign_drop",
                        "B": "formula_misapplied",
                    },
                    "hints": [
                        {"level": 1, "kind": "text_hint", "text_zh": "注意选项要求精确的小数形式，先看正负号。"},
                        {
                            "level": 2,
                            "kind": "sub_scaffold",
                            "text_zh": "异号两数相加应取谁的符号？",
                            "sub_answer_type": "choice",
                            "sub_expected": "绝对值较大者",
                            "sub_options": ["绝对值较大者", "永远取负号"],
                        },
                        {"level": 3, "kind": "worked_step", "text_zh": "绝对值较大者为正且按题面选小数 0.5。"},
                    ],
                },
                {
                    "step_id": "step_num",
                    "step_index": 2,
                    "kc_id": "j_math.m1.k2",
                    "prompt_zh": "第二步：计算 $| -3 + 5 |$ 的结果",
                    "action_zh": "先算括号内 $-3 + 5 = 2$，再求绝对值得 $2$",
                    "why_zh": "正数的绝对值是它本身",
                    "answer_type": "numeric",
                    "expected_answer": "2",
                    "checker": "numeric.exact",
                    "hints": [
                        {"level": 1, "kind": "text_hint", "text_zh": "先算绝对值符号里面的和。"},
                        {
                            "level": 2,
                            "kind": "sub_scaffold",
                            "text_zh": "$-3 + 5$ 等于多少？",
                            "sub_answer_type": "numeric",
                            "sub_expected": "2",
                        },
                        {"level": 3, "kind": "worked_step", "text_zh": "$-3 + 5 = 2$，所以 $|2| = 2$。"},
                    ],
                },
            ],
            "unseen_transfer": {
                "problem_id": "bank_jm_m1_k1_l2",
                "atlas_kc_id": "j_math.m1.k1",
                "subject_id": "j_math",
                "variant_family": "unseen_transfer",
                "angle": "unseen_transfer",
                "stem_zh": "【新情境】某气象站清晨气温为 $-4^\\circ\\text{C}$，中午上升了 $9^\\circ\\text{C}$，求中午气温与温差",
                "final_answer": "5",
                "steps": [
                    {
                        "step_id": "l2_s1",
                        "step_index": 1,
                        "kc_id": "j_math.m1.k1",
                        "prompt_zh": "写出中午气温对应的有理数算式结果",
                        "action_zh": "列式 $-4 + 9 = 5$",
                        "why_zh": "升温用加法，取绝对值较大者正号",
                        "answer_type": "numeric",
                        "expected_answer": "5",
                        "checker": "numeric.exact",
                        "distractor_misconceptions": {"-5": "jm_abs_neg_sign_drop"},
                        "hints": [{"level": 1, "kind": "text_hint", "text_zh": "升温为正，降温为负"}],
                    },
                    {
                        "step_id": "l2_s2",
                        "step_index": 2,
                        "kc_id": "j_math.m1.k1",
                        "prompt_zh": "若再下降 $8^\\circ\\text{C}$，最终温度是多少？",
                        "action_zh": "$5 - 8 = -3$",
                        "why_zh": "异号相加取负号",
                        "answer_type": "numeric",
                        "expected_answer": "-3",
                        "checker": "numeric.exact",
                        "distractor_misconceptions": {"3": "jm_concept_boundary_err"},
                        "hints": [{"level": 1, "kind": "text_hint", "text_zh": "用 5 减 8"}],
                    },
                ],
            },
        }
    }


def _make_bank_registry(tmp_path: Path, subject_id: str = "j_math", unit_slug: str = "m1") -> AtlasRegistry:
    bank_dir = tmp_path / "banks" / subject_id
    bank_dir.mkdir(parents=True, exist_ok=True)
    (bank_dir / f"{unit_slug}.json").write_text(
        json.dumps(_sample_bank_payload(), ensure_ascii=False),
        encoding="utf-8",
    )
    v2_root = tmp_path / "v2_atlas"
    subj_dir = v2_root / subject_id
    subj_dir.mkdir(parents=True, exist_ok=True)
    (subj_dir / "curriculum_plan.json").write_text(
        json.dumps(
            {
                "schema_version": "curriculum_plan_v1",
                "subject_id": subject_id,
                "discipline_family": "math",
                "grade_band": "junior_high",
                "units": [
                    {
                        "unit_id": f"{subject_id}.{unit_slug}",
                        "module_id": f"{subject_id}.{unit_slug}",
                        "order": 1,
                        "name_zh": "有理数",
                        "topics": [
                            {
                                "topic_id": f"{subject_id}.{unit_slug}.t01",
                                "unit_id": f"{subject_id}.{unit_slug}",
                                "title_zh": "有理数运算",
                                "sub_kc_ids": [f"{subject_id}.{unit_slug}.k1", f"{subject_id}.{unit_slug}.k2"],
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (subj_dir / "sub_kcs.json").write_text(
        json.dumps(
            [
                {
                    "sub_kc_id": f"{subject_id}.{unit_slug}.k1",
                    "subject_id": subject_id,
                    "unit_id": f"{subject_id}.{unit_slug}",
                    "topic_id": f"{subject_id}.{unit_slug}.t01",
                    "name_zh": "正负数与有理数加法",
                    "kp_type": "concept",
                    "tier": "A",
                    "est_minutes": 6,
                    "difficulty_tier": 2,
                    "misconception_codes": ["jm_abs_neg_sign_drop", "jm_concept_boundary_err"],
                    "verifier_binding": {"plugin": "math_school", "checker": "numeric.exact"},
                },
                {
                    "sub_kc_id": f"{subject_id}.{unit_slug}.k2",
                    "subject_id": subject_id,
                    "unit_id": f"{subject_id}.{unit_slug}",
                    "topic_id": f"{subject_id}.{unit_slug}.t01",
                    "name_zh": "绝对值运算",
                    "kp_type": "procedure",
                    "tier": "A",
                    "est_minutes": 6,
                    "difficulty_tier": 2,
                    "misconception_codes": ["jm_abs_neg_sign_drop", "formula_misapplied"],
                    "verifier_binding": {"plugin": "math_school", "checker": "numeric.exact"},
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    reg = AtlasRegistry(v2_root=v2_root)
    reg._banks_root = tmp_path / "banks"
    assert get_atlas_registry().resolve_v2_kc_ids("j_math.m1.k1")
    return reg


def test_l0_l1_l2_three_mode_scheduling_and_dto_validation(tmp_path: Path) -> None:
    reg = _make_bank_registry(tmp_path)
    runtime = StepScaffoldRuntime(registry=reg)

    # L0: explicit worked example mode, worked_answer/action_zh/why_zh revealed
    l0 = runtime.start_session(path_id="p1", atlas_kc_id="j_math.m1.k1", mode="L0", seed=7)
    l0_dto = StepScaffoldSessionResponse.model_validate(l0)
    assert l0_dto.explicit_worked_example_mode is True
    assert l0_dto.unseen is False
    assert l0_dto.phase == "p3_l0_demo"
    assert l0_dto.steps[0].worked_answer is not None
    assert l0_dto.steps[0].action_zh != ""
    assert l0_dto.steps[0].why_zh != ""
    # Eedi annotations stripped cleanly
    assert "[Eedi:" not in l0_dto.stem_zh
    assert "[误区:" not in l0_dto.steps[0].prompt_zh

    # L1: worked_answer & uncompleted action_zh/why_zh stripped, hints enabled
    l1 = runtime.start_session(path_id="p1", atlas_kc_id="j_math.m1.k1", mode="L1", seed=7)
    l1_dto = StepScaffoldSessionResponse.model_validate(l1)
    assert l1_dto.explicit_worked_example_mode is False
    assert l1_dto.can_use_hints is True
    assert l1_dto.cbm_required is False
    assert l1_dto.steps[0].worked_answer is None
    assert l1_dto.steps[0].action_zh == ""
    assert l1_dto.steps[0].why_zh == ""
    assert l1_dto.steps[0].max_hints == 3

    # L2: unseen=True, hints forbidden, CBM required, L2 stem != L0 stem
    l2 = runtime.start_session(path_id="p1", atlas_kc_id="j_math.m1.k1", mode="L2", seed=7)
    l2_dto = StepScaffoldSessionResponse.model_validate(l2)
    assert l2_dto.unseen is True
    assert l2_dto.can_use_hints is False
    assert l2_dto.cbm_required is True
    assert l2_dto.phase == "p5_l2_transfer"
    assert all(s.max_hints == 0 for s in l2_dto.steps)
    assert l2_dto.stem_zh != l0_dto.stem_zh

    # L2 forbids hint requests & requires CBM confidence on submit
    with pytest.raises(HintForbiddenInIndependentModeError):
        runtime.request_hint(session_id=l2_dto.session_id, step_id=l2_dto.steps[0].step_id)
    with pytest.raises(ValueError, match="CBM confidence"):
        runtime.submit_step(
            session_id=l2_dto.session_id,
            step_id=l2_dto.steps[0].step_id,
            answer="5",
            confidence=None,
        )


def test_dual_priority_grading_choice_before_numeric_key_before_value_and_physics_forwarding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = StepScaffoldRuntime()

    # 1) Choice step: "0.5" != "1/2", "10 m/s" != "36 km/h", key-before-value {"A": "Wrong", "B": "A"}
    choice_spec = StepScaffoldProblemSpec(
        problem_id="p_choice_edge",
        atlas_kc_id="j_phys.m1.k2",
        subject_id="j_phys",
        stem_zh="选择标准表示",
        final_answer="0.5",
        steps=[
            ProblemStepSpec(
                step_id="c1",
                step_index=1,
                kc_id="j_phys.m1.k2",
                prompt_zh="选出小数 0.5",
                action_zh="选 0.5",
                why_zh="题干指定小数",
                answer_type="choice",
                expected_answer="0.5",
                options={"A": "0.5", "B": "1/2", "C": "10 m/s", "D": "36 km/h"},
                distractor_misconceptions={"1/2": "jp_speed_unit_unconverted"},
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="区分形式")],
            ),
            ProblemStepSpec(
                step_id="c2",
                step_index=2,
                kc_id="j_phys.m1.k2",
                prompt_zh="选出代表 A 的选项",
                action_zh="选 B",
                why_zh="键优先于值",
                answer_type="choice",
                expected_answer="A",  # value "Wrong" before shuffle, wait -> test key-before-value unshuffled via direct spec
                options={"A": "Wrong", "B": "A"},
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="注意选项字母")],
            ),
        ],
    )
    sess = runtime.start_session(
        path_id="p_c",
        atlas_kc_id="j_phys.m1.k2",
        mode="L1",
        seed=0,
        problem_spec=choice_spec,
    )
    # "1/2" MUST NOT pass "0.5" on a choice step
    res_frac = runtime.submit_step(session_id=sess["session_id"], step_id="c1", answer="1/2")
    StepSubmitResponse.model_validate(res_frac)
    assert res_frac["is_correct"] is False
    assert res_frac["misconception_code"] == "jp_speed_unit_unconverted"

    # "36 km/h" MUST NOT pass "10 m/s"
    res_speed = runtime.submit_step(session_id=sess["session_id"], step_id="c1", answer="36 km/h")
    assert res_speed["is_correct"] is False

    # Passing exact body "0.5" succeeds
    res_ok = runtime.submit_step(session_id=sess["session_id"], step_id="c1", answer="0.5")
    assert res_ok["is_correct"] is True

    # Key-before-value check directly on _grade_step_answer
    kbv = rt_mod._grade_step_answer(
        expected_answer="B",
        user_answer="A",
        answer_type="choice",
        options={"A": "Wrong", "B": "A"},
        distractor_misconceptions={"A": "jp_speed_unit_unconverted"},
        step_checker="",
        kc_default_checker="",
        kc_default_plugin="physics",
        subject_id="j_phys",
        prompt_zh="key before value",
        language="zh",
    )
    assert kbv.is_correct is False
    assert kbv.misconception_code == "jp_speed_unit_unconverted"

    # Chemistry choice is strictly case-sensitive ("CO" != "Co")
    chem_res = rt_mod._grade_step_answer(
        expected_answer="CO",
        user_answer="Co",
        answer_type="choice",
        options={"A": "CO", "B": "Co"},
        distractor_misconceptions={"Co": "jc_formula_subscript_mix"},
        step_checker="",
        kc_default_checker="",
        kc_default_plugin="chemistry",
        subject_id="j_chem",
        prompt_zh="一氧化碳化学式",
        language="zh",
    )
    assert chem_res.is_correct is False
    assert chem_res.misconception_code == "jc_formula_subscript_mix"

    # 2) Priority 1: step.checker overrides KC default checker & forwards physics kwargs
    captured_calls: list[dict[str, object]] = []
    real_dispatch = rt_mod.dispatch_stem_answer

    def _spy_dispatch(*args, **kwargs):
        captured_calls.append(dict(kwargs))
        return real_dispatch(*args, **kwargs)

    monkeypatch.setattr(rt_mod, "dispatch_stem_answer", _spy_dispatch)

    phys_spec = StepScaffoldProblemSpec(
        problem_id="p_temp_point",
        atlas_kc_id="j_phys.m2.k1",
        subject_id="j_phys",
        stem_zh="摄氏温度与热力学温度换算",
        final_answer="273.15 K",
        steps=[
            ProblemStepSpec(
                step_id="tp1",
                step_index=1,
                kc_id="j_phys.m2.k1",
                prompt_zh="将 0 °C 换算为开尔文温度",
                action_zh="$T = t + 273.15 = 273.15\\text{ K}$",
                why_zh="热力学温标零点差 273.15 K",
                answer_type="numeric",
                expected_answer="273.15 K",
                checker="physics.check_si_dimensions",
                quantity_kind="temp_point",
                enforce_target_unit=True,
                unit_suffix="K",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="加上 273.15")],
            )
        ],
    )
    p_sess = runtime.start_session(
        path_id="p_phys",
        atlas_kc_id="j_phys.m2.k1",
        mode="L1",
        seed=1,
        problem_spec=phys_spec,
    )
    bad_temp = runtime.submit_step(session_id=p_sess["session_id"], step_id="tp1", answer="0 K")
    assert bad_temp["is_correct"] is False
    assert captured_calls[-1]["checker"] == "physics.check_si_dimensions"
    assert captured_calls[-1]["subject_id"] == "j_phys"
    assert captured_calls[-1]["quantity_kind"] == "temp_point"
    assert captured_calls[-1]["enforce_target_unit"] is True
    assert captured_calls[-1]["unit_suffix"] == "K"

    good_temp = runtime.submit_step(session_id=p_sess["session_id"], step_id="tp1", answer="0 °C")
    assert good_temp["is_correct"] is True


def test_three_level_hints_and_red_line_blocks_mastery_and_writes_sqlite(tmp_path: Path) -> None:
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    reg = _make_bank_registry(tmp_path)
    cog_db = tmp_path / "cognition.db"
    SQLiteSessionStore(cog_db)
    with sqlite3.connect(str(cog_db)) as conn:
        initialize_practice(conn)
    store = LearningStore(tmp_path / "learning")
    progress = LearningProgress(book_id="path_redline", atlas_subject_id="j_math")
    store.save(progress)

    runtime = StepScaffoldRuntime(
        registry=reg,
        learning_store=store,
        cognition_db_path=cog_db,
    )

    l1 = runtime.start_session(
        path_id="path_redline",
        atlas_kc_id="j_math.m1.k1",
        mode="L1",
        seed=5,
        progress=progress,
    )
    sid = l1["session_id"]
    step1_id = l1["steps"][0]["step_id"]

    # Hint 1: concept nudge
    h1 = runtime.request_hint(session_id=sid, step_id=step1_id, level=1, progress=progress)
    h1_dto = StepHintResponse.model_validate(h1)
    assert h1_dto.kind == "text_hint"
    assert h1_dto.worked_step is None
    assert h1_dto.mastery_blocked is True

    # Hint 2: interactive sub-scaffold micro-blank deterministically graded
    h2_wrong = runtime.request_hint(
        session_id=sid,
        step_id=step1_id,
        level=2,
        sub_answer="永远取负号",
        progress=progress,
    )
    h2_dto = StepHintResponse.model_validate(h2_wrong)
    assert h2_dto.kind == "sub_scaffold"
    assert h2_dto.sub_answer_checked is True
    assert h2_dto.sub_answer_correct is False
    assert h2_dto.worked_step is None

    h2_ok = runtime.request_hint(
        session_id=sid,
        step_id=step1_id,
        level=2,
        sub_answer="绝对值较大者",
        progress=progress,
    )
    assert h2_ok["sub_answer_checked"] is True
    assert h2_ok["sub_answer_correct"] is True

    # Hint 3: worked step
    h3 = runtime.request_hint(session_id=sid, step_id=step1_id, level=3, progress=progress)
    h3_dto = StepHintResponse.model_validate(h3)
    assert h3_dto.kind == "worked_step"
    assert h3_dto.worked_step is not None

    # Submit step1 correctly AFTER using hints -> HARD RED LINE:
    # verified_attempts_incremented MUST be False, mastery_updated MUST be False,
    # NEVER provisional_mastered, and p_mastery MUST NOT increase.
    sub1 = runtime.submit_step(
        session_id=sid,
        step_id=step1_id,
        answer="0.5",
        progress=progress,
    )
    sub1_dto = StepSubmitResponse.model_validate(sub1)
    assert sub1_dto.is_correct is True
    assert sub1_dto.hint_level_used == 3
    assert sub1_dto.verified_attempts_incremented is False
    assert sub1_dto.mastery_updated is False
    assert sub1_dto.mastery_tier != "provisional_mastered"
    assert "j_math.m1.k1" not in progress.mastery_levels

    # Verify SQLite cognitive_evidence_log, learner_kc_state & compute_kc_mastery_states() respect the red line
    assert cog_db.is_file()
    with sqlite3.connect(str(cog_db)) as conn:
        rows = conn.execute(
            "SELECT hint_level, answer_revealed, evidence_weight FROM cognitive_evidence_log"
        ).fetchall()
        assert len(rows) == 1
        assert rows[0][0] == 3
        assert rows[0][1] == 1
        assert rows[0][2] == 0.0
        lkc = conn.execute(
            "SELECT total_attempts, verified_attempts FROM learner_kc_state WHERE kc_id = 'j_math.m1.k1'"
        ).fetchone()
        assert lkc == (1, 0)

    states = compute_kc_mastery_states(cog_db)
    kc_state = states.get("j_math.m1.k1")
    assert kc_state is not None
    assert kc_state["verified_attempts"] == 0
    assert kc_state["mastery_tier"] != "provisional_mastered"

    # Unhinted L2 independent transfer across 2 steps -> updates BKT, writes verified evidence,
    # promotes to provisional_mastered once verified_attempts >= 2 and p_mastery >= 0.85
    l2 = runtime.start_session(
        path_id="path_redline",
        atlas_kc_id="j_math.m1.k1",
        mode="L2",
        seed=5,
        progress=progress,
    )
    l2_sid = l2["session_id"]
    l2_s1 = runtime.submit_step(
        session_id=l2_sid,
        step_id=l2["steps"][0]["step_id"],
        answer="5",
        confidence="certain",
        progress=progress,
    )
    assert l2_s1["is_correct"] is True
    assert l2_s1["verified_attempts_incremented"] is True
    assert l2_s1["cbm_quadrant"] == "calibrated_hit"

    l2_s2 = runtime.submit_step(
        session_id=l2_sid,
        step_id=l2["steps"][1]["step_id"],
        answer="-3",
        confidence="certain",
        progress=progress,
    )
    assert l2_s2["is_correct"] is True
    assert l2_s2["session_completed"] is True
    assert l2_s2["independent_pass"] is True
    assert progress.mastery_levels["j_math.m1.k1"] > 0.5

    # Run a second L2 pass to ensure p_mastery >= 0.85 and provisional_mastered promotion
    l2_b = runtime.start_session(
        path_id="path_redline",
        atlas_kc_id="j_math.m1.k1",
        mode="L2",
        seed=99,
        progress=progress,
    )
    runtime.submit_step(
        session_id=l2_b["session_id"],
        step_id=l2_b["steps"][0]["step_id"],
        answer="5",
        confidence="certain",
        progress=progress,
    )
    l2_b2 = runtime.submit_step(
        session_id=l2_b["session_id"],
        step_id=l2_b["steps"][1]["step_id"],
        answer="-3",
        confidence="guess",
        progress=progress,
    )
    assert l2_b2["cbm_quadrant"] == "lucky_guess"
    assert l2_b2["mastery_tier"] == "provisional_mastered"


def test_l2_targeted_rollback_and_cbm_quadrants(tmp_path: Path) -> None:
    reg = _make_bank_registry(tmp_path)
    runtime = StepScaffoldRuntime(registry=reg)
    l2 = runtime.start_session(path_id="p_rb", atlas_kc_id="j_math.m1.k1", mode="L2", seed=1)

    # Step 1 wrong with procedural distractor + certain -> hypercorrection_trap & step rollback
    r1 = runtime.submit_step(
        session_id=l2["session_id"],
        step_id=l2["steps"][0]["step_id"],
        answer="-5",
        confidence="certain",
    )
    assert r1["is_correct"] is False
    assert r1["cbm_quadrant"] == "hypercorrection_trap"
    assert r1["rollback_target_phase"] == "p4_l1_scaffold"
    assert r1["rollback_step_index"] == 1

    fixed = runtime.submit_step(
        session_id=l2["session_id"], step_id=l2["steps"][0]["step_id"],
        answer="5", confidence="certain",
    )
    assert fixed["is_correct"] and fixed["assisted"]

    # Step 2 wrong with conceptual-root misconception + unsure -> calibrated_miss & p2_build rollback
    r2 = runtime.submit_step(
        session_id=l2["session_id"],
        step_id=l2["steps"][1]["step_id"],
        answer="3",
        confidence="unsure",
    )
    assert r2["is_correct"] is False
    assert r2["cbm_quadrant"] == "calibrated_miss"
    assert r2["rollback_target_phase"] == "p2_build"
    assert r2["rollback_step_index"] is None


def test_deterministic_choice_shuffle_fallback_and_service_wrappers(tmp_path: Path) -> None:
    reg = _make_bank_registry(tmp_path)
    store = LearningStore(tmp_path / "learning")
    store.save(LearningProgress(book_id="path_svc", atlas_subject_id="j_math"))

    # Same seed -> identical option ordering; different seeds -> deterministic permutation
    rt = StepScaffoldRuntime(registry=reg, learning_store=store)
    a1 = rt.start_session(path_id="path_svc", atlas_kc_id="j_math.m1.k1", mode="L1", seed=42)
    a2 = rt.start_session(path_id="path_svc", atlas_kc_id="j_math.m1.k1", mode="L1", seed=42)
    b1 = rt.start_session(path_id="path_svc", atlas_kc_id="j_math.m1.k1", mode="L1", seed=101)
    assert a1["steps"][0]["options"] == a2["steps"][0]["options"]
    assert a1["steps"][0]["options"] != b1["steps"][0]["options"]

    # Fallback path (no bank file for j_math.m3.k2 -> falls back cleanly to kc_templates / ladder)
    s_fb = start_step_scaffold_session(
        path_id="path_svc",
        atlas_kc_id="j_math.m3.k2",
        mode="L1",
        seed=3,
        learning_store=store,
        registry=reg,
    )
    StepScaffoldSessionResponse.model_validate(s_fb)
    assert len(s_fb["steps"]) >= 1

    # Reload via fresh runtime from persisted LearningStore
    fetched = get_step_scaffold_session(
        s_fb["session_id"],
        path_id="path_svc",
        learning_store=store,
        registry=reg,
    )
    assert fetched["session_id"] == s_fb["session_id"]

    hint_out = request_step_scaffold_hint(
        session_id=s_fb["session_id"],
        step_id=s_fb["steps"][0]["step_id"],
        level=1,
        path_id="path_svc",
        learning_store=store,
        registry=reg,
    )
    StepHintResponse.model_validate(hint_out)

    sub_out = submit_step_scaffold_answer(
        session_id=s_fb["session_id"],
        step_id=s_fb["steps"][0]["step_id"],
        answer="wrong_text_xyz",
        path_id="path_svc",
        learning_store=store,
        registry=reg,
    )
    StepSubmitResponse.model_validate(sub_out)


def test_learning_store_only_service_persists_full_progress_and_recovers_verified_attempts(
    tmp_path: Path,
) -> None:
    from deeptutor.learning.models import LessonPhaseState

    reg = _make_bank_registry(tmp_path)
    store = LearningStore(tmp_path / "learning_rt")
    progress = LearningProgress(book_id="p_rt", atlas_subject_id="j_math")
    progress.lesson_phase_states["j_math.m1.k1"] = LessonPhaseState(
        phase="p5_l2_transfer",
        discipline_family="math",
        step_cursor=0,
    )
    store.save(progress)

    # 1) Start L1 session & request hint with learning_store only (progress=None)
    l1 = start_step_scaffold_session(
        path_id="p_rt",
        atlas_kc_id="j_math.m1.k1",
        mode="L1",
        seed=3,
        learning_store=store,
        registry=reg,
    )
    request_step_scaffold_hint(
        session_id=l1["session_id"],
        step_id=l1["steps"][0]["step_id"],
        level=1,
        path_id="p_rt",
        learning_store=store,
        registry=reg,
    )
    after_hint = store.load("p_rt")
    assert after_hint is not None
    assert (
        after_hint.lesson_phase_states["j_math.m1.k1"].hint_level_per_step[
            l1["steps"][0]["step_id"]
        ]
        == 1
    )

    # 2) Start L2 session & submit wrong conceptual-root answer with learning_store only
    l2 = start_step_scaffold_session(
        path_id="p_rt",
        atlas_kc_id="j_math.m1.k1",
        mode="L2",
        seed=3,
        learning_store=store,
        registry=reg,
    )
    first = submit_step_scaffold_answer(
        session_id=l2["session_id"], step_id=l2["steps"][0]["step_id"],
        answer="5", confidence="certain", path_id="p_rt", learning_store=store, registry=reg,
    )
    assert first["is_correct"]
    res_fail = submit_step_scaffold_answer(
        session_id=l2["session_id"],
        step_id=l2["steps"][1]["step_id"],
        answer="3",
        confidence="unsure",
        path_id="p_rt",
        learning_store=store,
        registry=reg,
    )
    assert res_fail["rollback_target_phase"] == "p2_build"

    reloaded = store.load("p_rt")
    assert reloaded is not None
    assert reloaded.lesson_phase_states["j_math.m1.k1"].phase == "p2_build"
    assert len(reloaded.quiz_attempts) == 2
    assert len(reloaded.learning_evidence) == 2
    assert "j_math.m1.k1" in reloaded.mastery_levels

    # 3) Submit 2 independent correct L2 steps across fresh per-request runtimes (no cognition DB)
    l2_ok1 = start_step_scaffold_session(
        path_id="p_rt",
        atlas_kc_id="j_math.m1.k1",
        mode="L2",
        seed=9,
        learning_store=store,
        registry=reg,
    )
    sub_a = submit_step_scaffold_answer(
        session_id=l2_ok1["session_id"],
        step_id=l2_ok1["steps"][0]["step_id"],
        answer="5",
        confidence="certain",
        path_id="p_rt",
        learning_store=store,
        registry=reg,
    )
    assert sub_a["verified_attempts_incremented"] is True

    # Multiple fresh L2 calls recover verified_attempts from progress.quiz_attempts and promote
    for idx in range(3):
        l2_ok2 = start_step_scaffold_session(
            path_id="p_rt",
            atlas_kc_id="j_math.m1.k1",
            mode="L2",
            seed=20 + idx,
            learning_store=store,
            registry=reg,
        )
        first = submit_step_scaffold_answer(
            session_id=l2_ok2["session_id"], step_id=l2_ok2["steps"][0]["step_id"],
            answer="5", confidence="certain", path_id="p_rt", learning_store=store, registry=reg,
        )
        assert first["is_correct"]
        sub_b = submit_step_scaffold_answer(
            session_id=l2_ok2["session_id"],
            step_id=l2_ok2["steps"][1]["step_id"],
            answer="-3",
            confidence="certain",
            path_id="p_rt",
            learning_store=store,
            registry=reg,
        )
    assert sub_b["mastery_tier"] == "provisional_mastered"


def test_legacy_v1_kc_canonicalizes_in_hybrid_cognition_log_and_nested_eedi_brackets(
    tmp_path: Path,
) -> None:
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    # Nested Eedi bracket annotation must not corrupt $[0, 1]$ or $[NaOH]$
    nested = "函数在 $[0, 1]$ 单调，溶质 $[NaOH]$ 浓度 [Eedi: 闭区间 [0, 1] 端点]"
    stripped = rt_mod._strip_eedi_annotations(nested)
    assert stripped == "函数在 $[0, 1]$ 单调，溶质 $[NaOH]$ 浓度"
    assert "端点]" not in stripped

    hybrid_reg = get_atlas_registry()
    v1_kc = hybrid_reg.get_kc_or_alias("j_math.m1.k1")
    canonical_kc_id = v1_kc.atlas_kc_id
    assert canonical_kc_id != "j_math.m1.k1"

    cog_db = tmp_path / "cog_hybrid.db"
    SQLiteSessionStore(cog_db)
    with sqlite3.connect(str(cog_db)) as conn:
        initialize_practice(conn)

    rt = StepScaffoldRuntime(registry=hybrid_reg, cognition_db_path=cog_db)
    spec = StepScaffoldProblemSpec(
        problem_id="p_v1_alias",
        atlas_kc_id="j_math.m1.k1",
        subject_id="j_math",
        stem_zh="判断正负数",
        final_answer="5",
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id="j_math.m1.k1",
                prompt_zh="写出结果",
                action_zh="计算得 5",
                why_zh="正数意义",
                answer_type="numeric",
                expected_answer="5",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="直接填 5")],
            )
        ],
    )
    sess = rt.start_session(
        path_id="p_hybrid",
        atlas_kc_id="j_math.m1.k1",
        mode="L1",
        seed=1,
        problem_spec=spec,
    )
    rt.request_hint(session_id=sess["session_id"], step_id="s1", level=1)
    rt.submit_step(session_id=sess["session_id"], step_id="s1", answer="5")

    with sqlite3.connect(str(cog_db)) as conn:
        ev_kcs = [
            r[0]
            for r in conn.execute("SELECT kc_id FROM cognitive_evidence_log").fetchall()
        ]
    assert ev_kcs == [canonical_kc_id]
    assert not any(k.startswith("kc_") for k in ev_kcs)
    states = compute_kc_mastery_states(cog_db)
    assert canonical_kc_id in states
    assert states[canonical_kc_id]["verified_attempts"] == 0
