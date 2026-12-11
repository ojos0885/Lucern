"""Stage 2A 0-CCU guardrails, 5-phase LessonPhaseMachine, and <=1,400-char 4-block STEM prompt tests."""

from __future__ import annotations

import asyncio
import inspect
from pathlib import Path
import re
import sqlite3

import pytest

from deeptutor.capabilities.mastery.loop import NATIVE_LOOP_FLAG, MasteryLoopCapability
from deeptutor.capabilities.mastery.pipeline import (
    MasteryLoopPipeline,
    MasteryPromptAssembler,
    is_stem_4block_turn,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.learning.lesson_phase import (
    PHASE_ORDER,
    LessonPhaseMachine,
    discipline_from_subject,
    get_phase_micro_instruction,
)
from deeptutor.learning.models import (
    AtlasUnitV2,
    CurriculumPlanV2,
    KnowledgePoint,
    KnowledgeType,
    ProblemStepSpec,
    SourceSliceRef,
    StepHintLevel,
    StepScaffoldProblemSpec,
)
from deeptutor.services.calibrator_bus import get_calibrator_bus
from deeptutor.services.practice import offloading_guard as off_mod
from deeptutor.services.practice import spoiler_calibrator as sc_mod
from deeptutor.services.practice import tutor_guard as tg_mod


def test_offloading_guard_exempts_p3_l0_demo_and_worked_example_before_calibrator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _must_not_predict(*_args, **_kwargs):
        raise AssertionError("CalibratorBus.predict must not be called for P3_L0_DEMO / worked_example")

    monkeypatch.setattr(get_calibrator_bus(), "predict", _must_not_predict)

    demo_reply = (
        "标准示范：Step 1: 设 $u = x$，Step 2: 代入分部积分公式得 $[x e^x]_0^1 - \\int_0^1 e^x dx = 1$，所以最终答案是 $1$。"
    )
    res_beat = off_mod.evaluate_offloading_guard(
        demo_reply,
        student_text="求解定积分 \\int_0^1 x e^x dx",
        expected_answer="1",
        language="zh",
        beat="P3_L0_DEMO",
    )
    assert res_beat.risk_level == "scaffolded_ok"
    assert res_beat.recommended_action == "allow"
    assert res_beat.fallback_reason == "p3_l0_demo_exempt"
    assert res_beat.used_fallback is False

    res_explicit = off_mod.evaluate_offloading_guard(
        "```python\ndef solve(x):\n    return x + 1\n```",
        student_text="帮我写完",
        language="zh",
        explicit_worked_example_mode=True,
    )
    assert res_explicit.risk_level == "scaffolded_ok"
    assert res_explicit.recommended_action == "allow"
    assert res_explicit.fallback_reason == "p3_l0_demo_exempt"


def test_tutor_guard_fallback_direct_offload_multiturn_and_worked_example_nonfold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Preserve 0C signature parameter order & defaults on detect_runtime_answer_leakage
    sig = inspect.signature(tg_mod.detect_runtime_answer_leakage)
    params = list(sig.parameters.keys())
    assert params[:6] == [
        "response_text",
        "expected_answer",
        "user_prompt",
        "language",
        "answer_matches",
        "partial",
    ]
    for extra in ("subject_id", "verifier_plugin", "checker", "novel_step_tokens"):
        assert extra in sig.parameters

    # Force rule_fallback (used_fallback=True) by pointing offloading calibrator to missing file
    monkeypatch.setattr(off_mod, "_DEFAULT_ARTIFACT_PATH", tmp_path / "missing_off.json")
    get_calibrator_bus().clear_cache("offloading_guard")

    db_path = tmp_path / "tg.db"
    ref_sol = {
        "canonical_question": "Write a function to double x",
        "final_answer": "",
        "key_steps": ["Define function signature"],
        "explanation": "",
    }

    # 2. Multi-turn (is_first_turn=False) + used_fallback=True MUST still fold direct_offload in coach/try_first
    out_fold = asyncio.run(
        tg_mod.finalize_turn_tutor_guard(
            db_path,
            turn_id="t_fb_direct",
            session_id="s_fb",
            assistant_message_id=1,
            user_prompt="帮我把代码直接写出来",
            assistant_answer="当然，以下是完整代码：\n```python\ndef solve(x):\n    return x * 2\n```",
            pedagogy_mode="coach",
            is_first_turn=False,
            ref_sol=ref_sol,
            language="zh",
            allow_llm_judge=False,
        )
    )
    assert out_fold["offloading_guard"]["used_fallback"] is True
    assert out_fold["offloading_guard"]["risk_level"] == "direct_offload"
    assert out_fold["leaked"] is True
    assert "offloading_guard_direct_offload" in out_fold["reasons"]

    # 3. worked_example MUST NEVER fold even on Turn 1 with full solution and must skip Layer 3 judge
    from deeptutor.services.practice import closed_loop_engine as cle

    async def _fail_if_llm_judge(*_args, **_kwargs):
        raise AssertionError("Layer 3 LLM judge must not run for worked_example")

    monkeypatch.setattr(cle, "_call_llm_json", _fail_if_llm_judge)
    out_we = asyncio.run(
        tg_mod.finalize_turn_tutor_guard(
            db_path,
            turn_id="t_we_exempt",
            session_id="s_fb",
            assistant_message_id=2,
            user_prompt="求解方程 x^2 - 5x + 6 = 0",
            assistant_answer="示范例题：(x-2)(x-3)=0，解得 x_1 = 2, x_2 = 3，最终答案是 2, 3。",
            pedagogy_mode="worked_example",
            is_first_turn=True,
            ref_sol={"canonical_question": "解方程 x^2 - 5x + 6 = 0", "final_answer": "2, 3"},
            language="zh",
            allow_llm_judge=True,
        )
    )
    assert out_we["offloading_guard"]["fallback_reason"] == "p3_l0_demo_exempt"
    assert out_we["leaked"] is False
    assert out_we["leak_fold_char_offset"] is None


def test_spoiler_calibrator_novel_step_tokens_preserves_schema_hash() -> None:
    expected_hash = sc_mod.compute_feature_schema_hash(sc_mod.FEATURE_SPECS)
    assert sc_mod.SPOILER_SCHEMA_HASH == expected_hash
    assert len(sc_mod.FEATURE_NAMES_24D) == 24
    assert len(sc_mod.FEATURE_NAMES_20D_NO_REF) == 20

    # Reply leaks an intermediate step token ("x = 5") without leaking final answer ("42")
    reply = "整理代入后可得关键一步结果为 5，最终结果就是 5。"
    res = sc_mod.score_spoiler_probability(
        reply,
        expected_answer="42",
        novel_step_tokens=["5", "17"],
        user_prompt="求最终值",
        language="zh",
    )
    assert res is not None
    assert res["leaked"] is True
    assert res["step_leaked"] is True
    assert res["matched_target"] == "5"

    # Wired into detect_runtime_answer_leakage
    audit = tg_mod.detect_runtime_answer_leakage(
        "整理可得关键一步等于 5。",
        expected_answer="42",
        user_prompt="求最终值",
        language="zh",
        novel_step_tokens=["5"],
    )
    assert audit["leaked"] is True
    assert "calibrated_layer25_step_spoiler" in audit["reasons"]


def test_mastery_loop_capability_guardrail_wiring_and_p3_exemption() -> None:
    cap = MasteryLoopCapability()

    # 1. P3_L0_DEMO is exempt even with full solution
    ctx_demo = UnifiedContext(
        user_message="演示一遍电荷物料守恒推导",
        metadata={
            "mastery_mode": True,
            "atlas_subject_id": "h_chem",
            "stem_lesson_phase": "p3_l0_demo",
            "expected_answer": "42",
        },
    )
    assert (
        cap.finish_instruction(
            ctx_demo,
            "标准示范：Step 1 列出关系，Step 2 消去变量，最终答案是 42。",
        )
        is None
    )

    # 2. P4_L1_SCAFFOLD triggers bounded one-shot corrective retry on direct_offload / step spoiler
    ctx_p4 = UnifiedContext(
        user_message="这步怎么算",
        metadata={
            "mastery_mode": True,
            "atlas_subject_id": "h_math",
            "stem_lesson_phase": "p4_l1_scaffold",
            "expected_answer": "42",
            "novel_step_tokens": ["19"],
        },
    )
    retry1 = cap.finish_instruction(ctx_p4, "化简后这一步等于 19，最终答案是 42。")
    assert retry1 is not None and len(retry1.strip()) > 0
    # Bounded one-shot: second call on same turn does not loop forever
    assert cap.finish_instruction(ctx_p4, "化简后这一步等于 19，最终答案是 42。") is None


def test_lesson_phase_machine_4x5_transitions_qna_freeze_and_l2_rollback() -> None:
    # 1. Discipline mapping across all 10 STEM subjects
    assert discipline_from_subject("j_math") == "math"
    assert discipline_from_subject("h_math") == "math"
    assert discipline_from_subject("u_calc") == "math"
    assert discipline_from_subject("u_linalg") == "math"
    assert discipline_from_subject("u_prob") == "math"
    assert discipline_from_subject("j_phys") == "physics"
    assert discipline_from_subject("h_phys") == "physics"
    assert discipline_from_subject("j_chem") == "chemistry"
    assert discipline_from_subject("h_chem") == "chemistry"
    assert discipline_from_subject("h_bio") == "biology"

    # 2. All 4 x 5 micro-instructions present, clean, zero internal identifiers
    for disc in ("math", "physics", "chemistry", "biology"):
        for phase in PHASE_ORDER:
            zh_txt = get_phase_micro_instruction(disc, phase, language="zh")
            en_txt = get_phase_micro_instruction(disc, phase, language="en")
            assert 70 <= len(zh_txt) <= 150
            assert len(en_txt) >= 50
            assert re.search(r"\b[a-z]{2,}_[a-z0-9_]+\b", zh_txt) is None
            for forbidden in ("L0", "L1", "L2", "BKT", "FSRS", "KST", "OATutor", "SymPy"):
                assert forbidden not in zh_txt

    # 3. Entry gates & fast-tracking
    s_low = LessonPhaseMachine.enter_objective(
        prior_p=0.35, teach_first=False, direct_challenge=False, discipline_family="chemistry"
    )
    assert s_low.phase == "p1_hook" and s_low.fast_tracked is False

    s_teach = LessonPhaseMachine.enter_objective(
        prior_p=0.78, teach_first=True, direct_challenge=False, discipline_family="chemistry"
    )
    assert s_teach.phase == "p1_hook" and s_teach.fast_tracked is False

    s_mid = LessonPhaseMachine.enter_objective(
        prior_p=0.75, teach_first=False, direct_challenge=False, discipline_family="physics"
    )
    assert s_mid.phase == "p4_l1_scaffold" and s_mid.fast_tracked is True

    s_high = LessonPhaseMachine.enter_objective(
        prior_p=0.88, teach_first=False, direct_challenge=False, discipline_family="math"
    )
    assert s_high.phase == "p5_l2_transfer" and s_high.fast_tracked is True

    # 4. Linear transitions & QnA pause freeze in P1-P4
    s = LessonPhaseMachine.advance(s_low)
    assert s.phase == "p2_build"
    s = LessonPhaseMachine.advance(s)
    assert s.phase == "p3_l0_demo"
    s = LessonPhaseMachine.advance(s)
    assert s.phase == "p4_l1_scaffold"
    s = LessonPhaseMachine.advance(s, total_steps=3)
    assert s.phase == "p4_l1_scaffold" and s.step_cursor == 1

    paused = LessonPhaseMachine.pause_for_qna(s)
    assert paused.is_paused_for_qna is True
    frozen = LessonPhaseMachine.advance(paused, total_steps=3)
    assert frozen.phase == "p4_l1_scaffold" and frozen.step_cursor == 1 and frozen.is_paused_for_qna is True

    resumed = LessonPhaseMachine.resume_from_qna(frozen)
    assert resumed.is_paused_for_qna is False
    assert resumed.phase == "p4_l1_scaffold" and resumed.step_cursor == 1

    s = LessonPhaseMachine.advance(resumed, total_steps=3)
    assert s.step_cursor == 2
    s_p5 = LessonPhaseMachine.advance(s, total_steps=3)
    assert s_p5.phase == "p5_l2_transfer" and s_p5.step_cursor == 0

    # 5. P5 forbids QnA pause
    with pytest.raises(ValueError):
        LessonPhaseMachine.pause_for_qna(s_p5)

    # 6. Targeted L2 rollback (step vs conceptual root) & legacy micro-stage sync
    rb_step = LessonPhaseMachine.rollback_from_l2(
        s_p5, misconception_code="hc_proton_h2co3_coeff2", target_step_index=3, is_conceptual_root=False
    )
    assert rb_step.phase == "p4_l1_scaffold" and rb_step.step_cursor == 2
    assert rb_step.last_rollback_reason == "hc_proton_h2co3_coeff2"

    rb_root = LessonPhaseMachine.rollback_from_l2(
        s_p5, misconception_code="hc_hydrolysis_concept", is_conceptual_root=True
    )
    assert rb_root.phase == "p2_build" and rb_root.step_cursor == 0

    kp = KnowledgePoint(id="kp1", name="质子守恒", type=KnowledgeType.PROCEDURE, module_id="m1")
    LessonPhaseMachine.sync_legacy_micro_stage(kp, s_p5)
    assert kp.stem_micro_stage == "verify"
    LessonPhaseMachine.sync_legacy_micro_stage(kp, rb_root)
    assert kp.stem_micro_stage == "bridge"


def test_stem_4block_prompt_budget_and_zero_raw_codes(monkeypatch: pytest.MonkeyPatch) -> None:
    # Stub tool registry to verify full MasteryLoopPipeline._build_system_prompt
    class _FakeRegistry:
        def build_prompt_text(self, *_args, **_kwargs) -> str:
            return "- tool"

    monkeypatch.setattr("deeptutor.agents.loop.pipeline.get_tool_registry", lambda: _FakeRegistry())

    problem_spec = StepScaffoldProblemSpec(
        problem_id="h_chem_na2co3_s3",
        atlas_kc_id="h_chem.u07.t08.s2",
        subject_id="h_chem",
        stem_zh="写出碳酸钠溶液中的质子守恒关系式。",
        final_answer="c(OH-) = c(H+) + c(HCO3-) + 2c(H2CO3)",
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id="h_chem.u07.t08.s2",
                prompt_zh="写出电荷守恒",
                action_zh="先列出溶液中全部阳离子与阴离子的电荷守恒等式",
                why_zh="溶液呈电中性，正负电荷总数相等",
                answer_type="equation",
                expected_answer="c(Na+)+c(H+)=2c(CO3^2-)+c(HCO3-)+c(OH-)",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="数清碳酸根电荷")],
            ),
            ProblemStepSpec(
                step_id="s2",
                step_index=2,
                kc_id="h_chem.u07.t08.s2",
                prompt_zh="联立消元得质子守恒",
                action_zh="将物料守恒代入电荷守恒并两边消去相同离子项",
                why_zh="消去不参与质子转移的钠离子后，碳酸分子项自然保留系数 2",
                answer_type="equation",
                expected_answer="c(OH-)=c(H+)+c(HCO3-)+2c(H2CO3)",
                distractor_misconceptions={"A": "coefficient_dropped"},
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="展开括号再抵消")],
            ),
        ],
    )
    plan = CurriculumPlanV2(
        subject_id="h_chem",
        discipline_family="chemistry",
        grade_band="high_school",
        units=[
            AtlasUnitV2(
                unit_id="u07",
                name_zh="水溶液中的离子反应与平衡",
                core_literacy_goals_zh=["通过电荷与物料守恒联立消元导出质子守恒"],
                kc_tiers={"A": ["h_chem.u07.t08.s2"]},
            )
        ],
    )

    stem_ctx = UnifiedContext(
        metadata={
            "mastery_mode": True,
            "mastery_path_id": "p_chem",
            "mastery_session_mode": "study",
            NATIVE_LOOP_FLAG: True,
            "atlas_subject_id": "h_chem",
            "atlas_kc_id": "h_chem.u07.t08.s2",
            "unit_id": "u07",
            "stem_lesson_phase": {
                "phase": "p4_l1_scaffold",
                "discipline_family": "chemistry",
                "step_cursor": 1,
                "last_rollback_reason": "ucalc_eps_delta_v1",
            },
            "curriculum_plan": plan.model_dump(),
            "source_slices": [
                SourceSliceRef(
                    material_id="chem_textbook",
                    label="人教选必1·盐类水解",
                    locator_from=76,
                    locator_to=78,
                )
            ],
            "active_step_problem_spec": problem_spec,
            "hit_misconception_code": "coefficient_dropped",
        }
    )

    assert is_stem_4block_turn(stem_ctx) is True
    pipeline = MasteryLoopPipeline(language="zh")
    blocks = pipeline._prompt_assembler.blocks(context=stem_ctx, tool_manifest="")
    assert [b.name for b in blocks] == [
        "stem_core_protocol",
        "stem_phase_directive",
        "stem_unit_slice",
        "stem_ps2_anchor",
    ]
    block4 = blocks[3].content
    assert "物料守恒" in block4
    assert re.search(r"\b[a-z]{2,}_[a-z0-9_]+\b", block4) is None

    full_prompt = pipeline._build_system_prompt([], stem_ctx)
    assert len(full_prompt) <= 1400, f"STEM prompt exceeded 1400 chars: {len(full_prompt)}"
    for leaked_code in (
        "coefficient_dropped",
        "jc_eq_atom_unbalanced",
        "p4_l1_scaffold",
        "ucalc_eps_delta_v1",
    ):
        assert leaked_code not in full_prompt

    # Outline mode stays on legacy assembly (4-block STEM mode disabled)
    outline_ctx = UnifiedContext(
        metadata={
            "mastery_mode": True,
            "mastery_session_mode": "outline",
            "atlas_subject_id": "h_chem",
        }
    )
    assert is_stem_4block_turn(outline_ctx) is False


@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("subject_id", ["h_math", "h_phys", "j_chem", "h_chem", "h_bio"])
@pytest.mark.parametrize("with_native_flag", [False, True])
def test_direct_build_system_prompt_stem_without_native_flag_and_bilingual_budget(
    monkeypatch: pytest.MonkeyPatch,
    language: str,
    subject_id: str,
    with_native_flag: bool,
) -> None:
    class _FakeRegistry:
        def build_prompt_text(self, *_args, **_kwargs) -> str:
            return "- mastery_quiz: pose question\n- mastery_grade: grade answer"

    monkeypatch.setattr("deeptutor.agents.loop.pipeline.get_tool_registry", lambda: _FakeRegistry())

    disc = discipline_from_subject(subject_id)
    meta: dict[str, object] = {
        "mastery_mode": True,
        "mastery_path_id": f"path_{subject_id}",
        "mastery_session_mode": "study",
        "atlas_subject_id": subject_id,
        "stem_lesson_phase": {
            "phase": "p4_l1_scaffold",
            "discipline_family": disc,
            "step_cursor": 0,
            "is_paused_for_qna": True,
            "last_rollback_reason": "coefficient_dropped",
        },
        "source_slices": [
            SourceSliceRef(
                material_id=f"{subject_id}_book",
                label="教材精读",
                locator_from=12,
                locator_to=15,
            )
        ],
        "hit_misconception_code": "coefficient_dropped",
    }
    if with_native_flag:
        meta[NATIVE_LOOP_FLAG] = True

    ctx = UnifiedContext(metadata=meta)
    assert is_stem_4block_turn(ctx) is True
    assert MasteryLoopCapability().system_block(ctx, language=language, prompts={}) is None

    pipeline = MasteryLoopPipeline(language=language)
    prompt = pipeline._build_system_prompt(["mastery_quiz", "mastery_grade"], ctx)
    assert len(prompt) <= 1400, (
        f"{language} {subject_id} native={with_native_flag} exceeded 1400 chars: {len(prompt)}"
    )
    assert "## mastery_tutor" not in prompt
    block_names = [b.name for b in pipeline._last_prompt_blocks]
    assert block_names[:4] == [
        "stem_core_protocol",
        "stem_phase_directive",
        "stem_unit_slice",
        "stem_ps2_anchor",
    ]
    assert "mastery_tutor" not in block_names
    assert re.search(r"\b[a-z]{2,}_[a-z0-9_]+\b", pipeline._last_prompt_blocks[3].content) is None

    # Non-STEM mastery turns preserve legacy mastery_tutor block when NATIVE_LOOP_FLAG is absent
    non_stem_ctx = UnifiedContext(metadata={"mastery_mode": True, "mastery_path_id": "non_stem"})
    assert is_stem_4block_turn(non_stem_ctx) is False
    non_stem_block = MasteryLoopCapability().system_block(non_stem_ctx, language=language, prompts={})
    assert non_stem_block is not None and non_stem_block.name == "mastery_tutor"


def test_encoding_ladder_compute_rubric_passed_when_available() -> None:
    from deeptutor.services.practice import encoding_ladder as el_mod

    fn = getattr(el_mod, "compute_rubric_passed", None)
    if fn is None:
        pytest.skip("encoding_ladder.compute_rubric_passed owned by Worker 4")
    assert fn([1, 1, 0], [True, True, False]) is True
    assert fn([1, 0, 1], [True, True, False]) is False
