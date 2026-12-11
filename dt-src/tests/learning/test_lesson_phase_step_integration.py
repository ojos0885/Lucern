"""Tests for 5-beat QnA freeze, P5 lock, L2 rollback & 4-block STEM prompt integration."""

from __future__ import annotations

import pytest

from deeptutor.agents.loop.prompt_blocks import PromptBlock
from deeptutor.capabilities.mastery.pipeline import (
    MasteryLoopPipeline,
    _find_earliest_unclosed_math_start,
    _sanitize_no_raw_codes,
    _truncate_clean,
    is_stem_4block_turn,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.learning.lesson_phase import LessonPhaseMachine
from deeptutor.learning.models import (
    AtlasTopicV2,
    AtlasUnitV2,
    CurriculumPlanV2,
    KnowledgePoint,
    KnowledgeType,
    LearnerProfile,
    LearningModule,
    LearningProgress,
    LessonPhaseState,
    ProblemStepSpec,
    StepAttemptRecord,
    StepHintLevel,
    StepScaffoldProblemSpec,
    StepScaffoldSessionState,
    TextbookKcLink,
)
from deeptutor.learning.teaching import (
    apply_l2_misconception_rollback,
    pause_for_learner_qna,
    resume_after_learner_qna,
    resolve_or_init_lesson_phase,
    teaching_guidance,
)


def _sample_progress() -> LearningProgress:
    return LearningProgress(
        book_id="path_phase_int",
        atlas_subject_id="j_chem",
        learner_profile=LearnerProfile(teaching_strategy="probe_first"),
        modules=[
            LearningModule(
                id="j_chem.u05",
                name="质量守恒定律与化学方程式",
                order=5,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp_eq",
                        atlas_kc_id="j_chem.u05.t04.s2",
                        subject_id="j_chem",
                        module_id="j_chem.u05",
                        name="化学方程式配平",
                        type=KnowledgeType.PROCEDURE,
                        tier="A",
                    )
                ],
            )
        ],
    )


def test_p1_to_p4_qna_freeze_zero_penalty_and_resume() -> None:
    progress = _sample_progress()
    progress.mastery_levels["kp_eq"] = 0.75

    state = resolve_or_init_lesson_phase(progress, "kp_eq")
    assert state.phase == "p4_l1_scaffold"
    assert state.discipline_family == "chemistry"

    # Advance to step_cursor=2 before learner asks a question
    s2 = LessonPhaseMachine.advance(state, total_steps=4)
    s2 = LessonPhaseMachine.advance(s2, total_steps=4)
    progress.lesson_phase_states["kp_eq"] = s2
    assert s2.step_cursor == 2

    paused_res = pause_for_learner_qna(progress, "kp_eq", intent="concept_qna")
    assert paused_res["allowed"] is True
    assert paused_res["paused"] is True
    assert paused_res["penalty"] == 0
    assert paused_res["phase_state"].is_paused_for_qna is True
    assert paused_res["phase_state"].step_cursor == 2

    # Advance is blocked while paused
    frozen = LessonPhaseMachine.advance(progress.lesson_phase_states["kp_eq"], total_steps=4)
    assert frozen.step_cursor == 2
    assert frozen.phase == "p4_l1_scaffold"
    assert progress.quiz_attempts == []
    assert progress.stage_failure_counts == {}
    assert progress.mastery_levels["kp_eq"] == 0.75

    # teaching_guidance reflects QnA pause state while preserving existing contracts
    g = teaching_guidance(LearnerProfile(), "kp_eq", progress=progress)
    focus = g["teaching_focus"]
    assert focus["lesson_phase"] == "p4_l1_scaffold"
    assert focus["is_paused_for_qna"] is True
    assert focus["step_cursor"] == 2
    assert focus["qna_allowed"] is True
    assert "unknown is not understanding" in focus["instruction"]

    # Resume restores exact cursor and clears pause
    resumed = resume_after_learner_qna(progress, "kp_eq")
    assert resumed.is_paused_for_qna is False
    assert resumed.phase == "p4_l1_scaffold"
    assert resumed.step_cursor == 2


def test_p5_independent_transfer_forbids_hint_qna_allows_literal_and_abandon() -> None:
    progress = _sample_progress()
    progress.lesson_phase_states["kp_eq"] = LessonPhaseState(
        phase="p5_l2_transfer",
        discipline_family="chemistry",
        step_cursor=0,
    )

    blocked = pause_for_learner_qna(progress, "kp_eq", intent="concept_qna")
    assert blocked["allowed"] is False
    assert blocked["paused"] is False
    assert blocked["mode"] == "p5_qna_locked"
    assert progress.lesson_phase_states["kp_eq"].is_paused_for_qna is False

    hint_blocked = pause_for_learner_qna(progress, "kp_eq", intent="hint_request")
    assert hint_blocked["allowed"] is False
    assert hint_blocked["mode"] == "p5_qna_locked"

    with pytest.raises(ValueError):
        pause_for_learner_qna(progress, "kp_eq", intent="concept_qna", strict=True)

    literal_ok = pause_for_learner_qna(progress, "kp_eq", intent="literal_term")
    assert literal_ok["allowed"] is True
    assert literal_ok["paused"] is False
    assert literal_ok["mode"] == "literal_clarification_only"

    abandon_ok = pause_for_learner_qna(progress, "kp_eq", intent="abandon")
    assert abandon_ok["allowed"] is True
    assert abandon_ok["paused"] is False
    assert abandon_ok["mode"] == "abandon_only"

    g = teaching_guidance(LearnerProfile(), "kp_eq", progress=progress)
    assert g["teaching_focus"]["qna_allowed"] is False
    assert g["teaching_focus"]["p5_transfer_locked"] is True


def test_l2_misconception_targeted_rollback_to_step_or_p2_build() -> None:
    progress = _sample_progress()
    spec = StepScaffoldProblemSpec(
        problem_id="prob_chem_eq",
        atlas_kc_id="j_chem.u05.t04.s2",
        subject_id="j_chem",
        stem_zh="配平铁在氧气中燃烧的化学方程式",
        final_answer="3Fe + 2O2 = Fe3O4",
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id="j_chem.u05.t04.s2",
                prompt_zh="写出反应物和生成物化学式",
                action_zh="写 Fe、O2 与 Fe3O4",
                why_zh="四氧化三铁化学式下标不可改动",
                answer_type="short",
                expected_answer="Fe + O2 -> Fe3O4",
                distractor_misconceptions={"FeO": "jc_formula_subscript_mix"},
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="核对生成物")],
            ),
            ProblemStepSpec(
                step_id="s2",
                step_index=2,
                kc_id="j_chem.u05.t04.s2",
                prompt_zh="补全系数与反应条件",
                action_zh="配平系数并在等号上方标注点燃",
                why_zh="原子个数守恒且必须标注条件",
                answer_type="equation",
                expected_answer="3Fe + 2O2 = Fe3O4",
                distractor_misconceptions={"no_cond": "jc_eq_missing_cond_arrow"},
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="别漏点燃条件")],
            ),
        ],
    )

    # Step-level distractor rolls back precisely to p4_l1_scaffold step 2 (cursor=1)
    rb_step = apply_l2_misconception_rollback(
        progress,
        "kp_eq",
        misconception_code="jc_eq_missing_cond_arrow",
        problem_spec=spec,
    )
    assert rb_step.phase == "p4_l1_scaffold"
    assert rb_step.step_cursor == 1
    assert rb_step.last_rollback_reason == "jc_eq_missing_cond_arrow"
    assert progress.modules[0].knowledge_points[0].stem_micro_stage == "ladder"

    # Conceptual root rolls back to p2_build (cursor=0)
    rb_root = apply_l2_misconception_rollback(
        progress,
        "kp_eq",
        misconception_code="jc_mass_conserv_concept_root",
    )
    assert rb_root.phase == "p2_build"
    assert rb_root.step_cursor == 0
    assert progress.modules[0].knowledge_points[0].stem_micro_stage == "bridge"


def test_sanitize_no_raw_codes_strips_dotted_snake_enums_and_preserves_katex() -> None:
    dirty = (
        "请按照 j_math.u11.t01.s1（diag.j_chem.u05.t04.s2 / ldr.j_math.m1.k1）和 "
        "chemistry.check_jchem_equation 核对 coefficient_dropped；"
        "当前不要使用 L0/L1/L2、KST、BKT、FSRS、PAUSED_QNA 或 P4_L1_SCAFFOLD。"
        "保留公式 $x_1 + 3.14 = 5$ 与 $$H_2O$$。"
    )
    cleaned = _sanitize_no_raw_codes(dirty)
    for leaked in (
        "j_math.u11.t01.s1",
        "diag.j_chem.u05.t04.s2",
        "ldr.j_math.m1.k1",
        "chemistry.check_jchem_equation",
        "coefficient_dropped",
        "L0",
        "L1",
        "L2",
        "KST",
        "BKT",
        "FSRS",
        "PAUSED_QNA",
        "P4_L1_SCAFFOLD",
    ):
        assert leaked not in cleaned
    assert "$x_1 + 3.14 = 5$" in cleaned
    assert "$$H_2O$$" in cleaned


def test_pipeline_block3_block4_session_wiring_and_hard_1400_char_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _HugeToolRegistry:
        def build_prompt_text(self, *_args, **_kwargs) -> str:
            return "- tool_a: " + ("说明" * 120)

    monkeypatch.setattr("deeptutor.agents.loop.pipeline.get_tool_registry", lambda: _HugeToolRegistry())

    plan = CurriculumPlanV2(
        subject_id="j_chem",
        discipline_family="chemistry",
        grade_band="junior_high",
        units=[
            AtlasUnitV2(
                unit_id="j_chem.u01",
                module_id="u01",
                order=1,
                name_zh="走进化学世界",
                core_literacy_goals_zh=["区分物理变化与化学变化"],
            ),
            AtlasUnitV2(
                unit_id="j_chem.u05",
                module_id="u05",
                order=5,
                name_zh="质量守恒定律与化学方程式",
                core_literacy_goals_zh=["理解原子种类数目守恒并规范配平"],
                kc_tiers={"A": ["j_chem.u05.t04.s2"]},
                topics=[
                    AtlasTopicV2(
                        topic_id="j_chem.u05.t04",
                        unit_id="j_chem.u05",
                        title_zh="化学方程式配平",
                        textbook_section="人教九上·课题2 P99–P101",
                        sub_kc_ids=["j_chem.u05.t04.s2"],
                    )
                ],
            ),
        ],
    )
    spec = StepScaffoldProblemSpec(
        problem_id="p_chem_s5",
        atlas_kc_id="j_chem.u05.t04.s2",
        subject_id="j_chem",
        stem_zh="写出并配平氯酸钾制氧气方程式",
        final_answer="2KClO3 = 2KCl + 3O2↑",
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id="j_chem.u05.t04.s2",
                prompt_zh="写出反应物和生成物",
                action_zh="第一步写出反应物与生成物",
                why_zh="先确定化学式",
                answer_type="short",
                expected_answer="KClO3 -> KCl + O2",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="写化学式")],
            ),
            ProblemStepSpec(
                step_id="s2",
                step_index=2,
                kc_id="j_chem.u05.t04.s2",
                prompt_zh="配平最小公倍数并补条件与气体符号",
                action_zh="用最小公倍数配平氧原子并标注二氧化锰加热及气体向上箭头",
                why_zh="反应前后各原子个数必须守恒",
                answer_type="equation",
                expected_answer="2KClO3 = 2KCl + 3O2↑",
                distractor_misconceptions={"no_arrow": "jc_eq_missing_cond_arrow"},
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="注意气体符号")],
            ),
        ],
    )
    session_state = StepScaffoldSessionState(
        session_id="sess_block4",
        path_id="path_chem",
        problem_id="p_chem_s5",
        atlas_kc_id="j_chem.u05.t04.s2",
        subject_id="j_chem",
        mode="L1",
        phase="p4_l1_scaffold",
        current_step_index=1,
        total_steps=2,
        attempts=[
            StepAttemptRecord(
                step_id="s2",
                step_index=2,
                kc_id="j_chem.u05.t04.s2",
                is_correct=False,
                misconception_code="jc_eq_missing_cond_arrow",
            )
        ],
    )

    ctx = UnifiedContext(
        metadata={
            "mastery_mode": True,
            "mastery_path_id": "path_chem",
            "mastery_session_mode": "study",
            "atlas_subject_id": "j_chem",
            "atlas_kc_id": "j_chem.u05.t04.s2",
            "unit_id": "u05",  # matches j_chem.u05 via suffix!
            "curriculum_plan": plan.model_dump(),
            "active_step_problem_spec": spec,
            "step_scaffold_session": session_state,
        }
    )
    assert is_stem_4block_turn(ctx) is True

    pipeline = MasteryLoopPipeline(language="zh")
    blocks = pipeline._prompt_assembler.blocks(
        context=ctx,
        tool_manifest="工具列表：" + ("非常长的工具描述" * 30),
        deferred_tools_manifest="扩展工具：" + ("非常长的扩展描述" * 30),
        capability_blocks=[PromptBlock("extra_cap", "附加说明" * 200)],
    )
    block3 = blocks[2].content
    block4 = blocks[3].content
    assert "质量守恒定律与化学方程式" in block3
    assert "人教九上·课题2 P99–P101" in block3
    assert "最小公倍数配平氧原子" in block4
    assert "jc_eq_missing_cond_arrow" not in block4

    # Monkeypatch _capability_system_blocks to inject huge extra block and verify hard <=1400 cap
    monkeypatch.setattr(
        pipeline,
        "_capability_system_blocks",
        lambda _ctx: [PromptBlock("huge_cap", "超长补充内容" * 300)],
    )
    full_prompt = pipeline._build_system_prompt(
        ["mastery_quiz", "mastery_grade"],
        ctx,
        include_tool_manifest=True,
    )
    assert len(full_prompt) <= 1400
    assert "$...$" in full_prompt
    assert "$$...$$" in full_prompt
    assert _find_earliest_unclosed_math_start(full_prompt) is None
    # Verify TextbookKcLink conversion helper shape works cleanly with curriculum_plan
    lnk = TextbookKcLink(
        link_id="lnk1",
        material_id="chem_book",
        subject_id="j_chem",
        unit_id="j_chem.u05",
        atlas_kc_id="j_chem.u05.t04.s2",
        locator_from=99,
        locator_to=101,
        label="九上化学",
    )
    assert lnk.locator_from == 99


def _count_unescaped_math_delimiters(text: str) -> tuple[int, int]:
    """Return (unescaped_display_count, unescaped_single_count) for KaTeX parity checks."""
    disp = 0
    single = 0
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\":
            i += 2 if i + 1 < n else 1
            continue
        if text[i] == "$":
            if i + 1 < n and text[i + 1] == "$":
                disp += 1
                i += 2
            else:
                single += 1
                i += 1
            continue
        i += 1
    return disp, single


def test_sanitize_cjk_adjacent_codes_and_preserve_katex_subscripts_logs() -> None:
    assert "L0" not in _sanitize_no_raw_codes("用L0示范和KST/BKT/FSRS评估")
    for tok in ("KST", "BKT", "FSRS"):
        assert tok not in _sanitize_no_raw_codes("用L0示范和KST/BKT/FSRS评估")

    assert "coefficient_dropped" not in _sanitize_no_raw_codes("命中coefficient_dropped误区")
    assert "j_math.u11.t01.s1" not in _sanitize_no_raw_codes("核对j_math.u11.t01.s1步骤")

    chem_clean = _sanitize_no_raw_codes("学科j_chem的check_jchem_equation")
    assert "j_chem" not in chem_clean
    assert "check_jchem_equation" not in chem_clean

    misc_clean = _sanitize_no_raw_codes(
        "禁止输出j_math、j_phys、h_bio、u_calc、sub_kc_id、univ_stem、dedicated_verified、OATutor与P2_BUILD。"
    )
    for forbidden in (
        "j_math",
        "j_phys",
        "h_bio",
        "u_calc",
        "sub_kc_id",
        "univ_stem",
        "dedicated_verified",
        "OATutor",
        "P2_BUILD",
    ):
        assert forbidden not in misc_clean

    katex_text = (
        "计算 $\\log_2 x + \\log_a b$，公式 $v_{max} = v_0 + a t$, "
        "$p_{atm} = 101.3$, $ke_1 = 5$, $x_1 = 3.14$, $$H_2O$$"
    )
    sanitized_math = _sanitize_no_raw_codes(katex_text)
    assert "$\\log_2 x + \\log_a b$" in sanitized_math
    assert "$v_{max} = v_0 + a t$" in sanitized_math
    assert "$p_{atm} = 101.3$" in sanitized_math
    assert "$ke_1 = 5$" in sanitized_math
    assert "$x_1 = 3.14$" in sanitized_math
    assert "$$H_2O$$" in sanitized_math


def test_truncate_clean_index_zero_and_e2e_escaped_dollar_system_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trunc_single = _truncate_clean("$x + y + z + a + b + c + d = 0$ 后面的文字", 15)
    assert len(trunc_single) <= 15
    d_cnt, s_cnt = _count_unescaped_math_delimiters(trunc_single)
    assert d_cnt % 2 == 0 and s_cnt % 2 == 0

    trunc_disp = _truncate_clean("$$x^2 + y^2 + z^2 = R^2$$ 后面的文字", 15)
    assert len(trunc_disp) <= 15
    d_cnt2, s_cnt2 = _count_unescaped_math_delimiters(trunc_disp)
    assert d_cnt2 % 2 == 0 and s_cnt2 % 2 == 0

    class _DummyCfg:
        model = "test-model"
        provider = "openai"

    monkeypatch.setattr("deeptutor.agents.loop.pipeline.get_llm_config", lambda: _DummyCfg())
    pipeline = MasteryLoopPipeline(language="zh")
    ctx = UnifiedContext(
        metadata={
            "mastery_mode": True,
            "mastery_session_mode": "study",
            "atlas_subject_id": "j_math",
            "atlas_kc_id": "j_math.u01.t01.s1",
            "stem_ps2_step": {
                "action_zh": "单价为 \\$50 元，设数量为 x，满足方程 "
                + ("a" * 287)
                + "，代入 $x + y + z + w + t = 100$。",
                "why_zh": "列方程求解",
            },
        }
    )
    prompt = pipeline._build_system_prompt([], ctx, include_tool_manifest=False)
    assert len(prompt) <= 1400
    assert "\\$50" in prompt
    assert _find_earliest_unclosed_math_start(prompt) is None
    p_disp, p_single = _count_unescaped_math_delimiters(prompt)
    assert p_disp % 2 == 0
    assert p_single % 2 == 0


def test_truncate_clean_preserves_closed_display_math_and_tracks_delimiters() -> None:
    assert _find_earliest_unclosed_math_start("$$a^2 + b^2 = c^2$$") is None
    assert _find_earliest_unclosed_math_start("单价 \\$50 且 $a = 1$") is None
    assert _find_earliest_unclosed_math_start("路径 C:\\\\$x + y$") is None
    assert _find_earliest_unclosed_math_start("路径 C:\\\\$x + y") == 7

    t_mid = _truncate_clean("方程 $$x^2 + y^2 = R^2$$ 的几何意义是圆，请写出圆心坐标和半径", 30)
    assert "$$x^2 + y^2 = R^2$$" in t_mid
    assert len(t_mid) <= 30
    assert _find_earliest_unclosed_math_start(t_mid) is None

    t_head = _truncate_clean("$$E = mc^2$$ 是质能方程，在物理学中有非常重要的应用价值", 25)
    assert t_head.startswith("$$E = mc^2$$")
    assert len(t_head) <= 25
    assert _find_earliest_unclosed_math_start(t_head) is None

    t_mixed = _truncate_clean("先看 $$a=1$$ 再看 $x + y + z + w$", 22)
    assert "$$a=1$$" in t_mixed
    assert len(t_mixed) <= 22
    assert _find_earliest_unclosed_math_start(t_mixed) is None
    d_cnt, s_cnt = _count_unescaped_math_delimiters(t_mixed)
    assert d_cnt % 2 == 0 and s_cnt % 2 == 0


def test_sanitize_no_raw_codes_strips_lowercase_phase_and_m0_tokens() -> None:
    raw = "回退到p2_build或p4_l1_scaffold或p5_l2_transfer和m0_patch，也可从p1_hook到p3_l0_demo"
    cleaned = _sanitize_no_raw_codes(raw)
    for tok in (
        "p1_hook",
        "p2_build",
        "p3_l0_demo",
        "p4_l1_scaffold",
        "p5_l2_transfer",
        "m0_patch",
    ):
        assert tok not in cleaned
    # Preserves math content inside KaTeX spans
    math_kept = _sanitize_no_raw_codes("保持公式 $p_1 + m_0 = 1$ 与 $$p2_build$$ 不变")
    assert "$p_1 + m_0 = 1$" in math_kept
    assert "$$p2_build$$" in math_kept
