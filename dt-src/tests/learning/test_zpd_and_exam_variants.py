"""Tests for ZPD dual-track mastery honesty, LessonPhaseMachine ZPD invariants & 3-variant exam previews."""

from __future__ import annotations

import re

import pytest

from deeptutor.learning.exam_variants import (
    ExamVariantItem,
    deduplicate_exam_variants,
    ensure_safe_latex,
    generate_exam_variants,
    has_balanced_latex,
    validate_exam_variant_deck,
)
from deeptutor.learning.lesson_phase import LessonPhaseMachine, LessonPhaseTransition
from deeptutor.learning.mastery import (
    DUAL_VERIFICATION_PASS_THRESHOLD,
    ZPD_ASSISTED_SCORE_CAP,
    ZPD_FRUSTRATION_FAIL_STREAK,
    ZPD_LAPSE_SCORE_CAP,
    VerificationAttempt,
    classify_zpd_attempt,
    compute_mastery,
    evaluate_dual_verification,
    evaluate_zpd_dual_track,
    is_stem_echo_or_boilerplate,
    verification_attempt_from_event,
)
from deeptutor.learning.models import LessonPhaseState

_INTERNAL_LEAK_RE = re.compile(
    r"\b(?:L0|L1|L2|KST|BKT|FSRS|ZPD|OATutor|assisted_pass|independent_pass|u_calc|j_chem|j_math)\b"
)


# ─────────────────────────────────────────────────────────────────────────────
# 1. ZPD Dual-Track Mastery Honesty Tests
# ─────────────────────────────────────────────────────────────────────────────


def test_zpd_empty_attempts_starts_unseen_and_guides_scaffold() -> None:
    summary = evaluate_zpd_dual_track([])
    assert summary.track == "unseen"
    assert summary.assisted_mastery_score == 0.0
    assert summary.independent_mastery_score == 0.0
    assert summary.effective_mastery_score == 0.0
    assert summary.independent_mastery_unlocked is False
    assert summary.next_verification_action == "start_guided_scaffold"
    assert not _INTERNAL_LEAK_RE.search(summary.confidence_feedback_zh)
    assert not _INTERNAL_LEAK_RE.search(summary.confidence_feedback_en)
    assert not _INTERNAL_LEAK_RE.search(summary.next_verification_signal_zh)
    assert not _INTERNAL_LEAK_RE.search(summary.next_verification_signal_en)


def test_zpd_consecutive_assisted_passes_advance_progress_but_never_cap_independent_mastery() -> None:
    for count in (1, 3, 8):
        attempts = [
            VerificationAttempt(
                passed=True,
                independent=False,
                unprompted_recall=False,
                hint_level_used=1,
                scaffold_assisted=True,
            )
            for _ in range(count)
        ]
        summary = evaluate_zpd_dual_track(attempts)
        assert summary.track == "assisted_progress"
        assert summary.assisted_pass_count == count
        assert summary.consecutive_assisted_passes == count
        assert summary.independent_pass_count == 0
        assert summary.independent_mastery_score == 0.0
        assert summary.independent_mastery_unlocked is False
        assert 0.0 < summary.assisted_mastery_score <= ZPD_ASSISTED_SCORE_CAP
        assert summary.effective_mastery_score == summary.assisted_mastery_score
        assert summary.effective_mastery_score < DUAL_VERIFICATION_PASS_THRESHOLD
        assert summary.next_verification_action == "verify_independent_parallel"
        assert not _INTERNAL_LEAK_RE.search(summary.confidence_feedback_zh)
        assert not _INTERNAL_LEAK_RE.search(summary.next_verification_signal_zh)


def test_zpd_assistance_firewall_blocks_contradictory_independent_claims() -> None:
    # Even if independent=True is sent alongside hints, worked-example aid, or self_report,
    # both verification_attempt_from_event and evaluate_dual_verification block promotion.
    tricky_events = [
        {"passed": True, "independent": True, "hint_level_used": 1},
        {"is_correct": True, "independent": True, "hints_used": 2},
        {"passed": True, "independent": True, "worked_example_referenced": True},
        {"passed": True, "independent": True, "assisted": True},
        {"passed": True, "independent": True, "sub_scaffold_answered": True},
        {"passed": True, "independent": True, "answer_revealed": True},
        {"outcome": {"correct": True, "self_report": True, "trust_tier": "L1_flashcard"}},
    ]
    converted = [verification_attempt_from_event(e) for e in tricky_events]
    for att in converted:
        assert att.independent is False
        assert att.unprompted_recall is False
        assert classify_zpd_attempt(att) == "assisted_pass"

    summary = evaluate_zpd_dual_track(tricky_events)
    assert summary.independent_pass_count == 0
    assert summary.assisted_pass_count == len(tricky_events)
    assert summary.independent_mastery_unlocked is False
    assert summary.independent_mastery_score == 0.0
    assert summary.effective_mastery_score <= ZPD_ASSISTED_SCORE_CAP

    # Direct VerificationAttempt construction with contradictory hint_level_used > 0
    direct_contradictory = [
        VerificationAttempt(passed=True, independent=True, hint_level_used=1),
        VerificationAttempt(passed=True, independent=True, worked_example_referenced=True),
        VerificationAttempt(passed=True, independent=True, scaffold_assisted=True),
    ]
    dual = evaluate_dual_verification(direct_contradictory)
    assert dual.eligible_for_promotion is False
    assert dual.independent_pass_count == 0


def test_zpd_assisted_then_independent_parallel_unlocks_honest_mastery() -> None:
    # Step 1: 2 assisted passes -> assisted_progress (capped <= 0.72)
    history: list[VerificationAttempt] = [
        VerificationAttempt(passed=True, independent=False, hint_level_used=2),
        VerificationAttempt(passed=True, independent=False, hint_level_used=1),
    ]
    s_assisted = evaluate_zpd_dual_track(history)
    assert s_assisted.track == "assisted_progress"
    assert s_assisted.independent_mastery_unlocked is False
    assert s_assisted.effective_mastery_score == pytest.approx(ZPD_ASSISTED_SCORE_CAP)

    # Step 2: Re-answering the exact same problem verbatim (parallel_unseen=False) twice
    # after assisted passes MUST NOT be misclassified as independent_pass or unlock mastery.
    verbatim_only = [
        *history,
        VerificationAttempt(passed=True, independent=True, parallel_unseen=False),
        VerificationAttempt(passed=True, independent=True, parallel_unseen=False),
    ]
    s_verbatim = evaluate_zpd_dual_track(verbatim_only)
    assert s_verbatim.independent_mastery_unlocked is False
    assert s_verbatim.independent_pass_count == 0
    assert s_verbatim.independent_mastery_score == 0.0
    assert s_verbatim.track == "assisted_progress"
    assert s_verbatim.next_verification_action == "verify_independent_parallel"
    assert s_verbatim.effective_mastery_score <= ZPD_ASSISTED_SCORE_CAP

    # Step 3: 1 unassisted parallel unseen pass -> independent_emerging (still needs 2nd pass)
    one_ind = [
        *history,
        VerificationAttempt(passed=True, independent=True, parallel_unseen=True),
    ]
    s_one = evaluate_zpd_dual_track(one_ind)
    assert s_one.track == "independent_emerging"
    assert s_one.independent_pass_count == 1
    assert s_one.parallel_unseen_independent_pass_count == 1
    assert s_one.independent_mastery_unlocked is False
    assert s_one.next_verification_action == "verify_independent_parallel"

    # Step 4: 2nd unassisted parallel unseen pass -> independent_mastered unlocked!
    two_ind = [
        *one_ind,
        VerificationAttempt(passed=True, independent=True, parallel_unseen=True),
    ]
    s_two = evaluate_zpd_dual_track(two_ind)
    assert s_two.track == "independent_mastered"
    assert s_two.independent_pass_count == 2
    assert s_two.parallel_unseen_independent_pass_count == 2
    assert s_two.consecutive_independent_passes == 2
    assert s_two.consecutive_assisted_passes == 0
    assert s_two.independent_mastery_unlocked is True
    assert s_two.independent_mastery_score == pytest.approx(0.8)
    assert s_two.effective_mastery_score == pytest.approx(0.8)
    assert s_two.next_verification_action == "maintain_spaced_review"


def test_zpd_independent_failure_fallback_and_recovery() -> None:
    # Case A: Assisted passes followed by independent failure -> visible rollback under ZPD_LAPSE_SCORE_CAP
    assisted_then_fail = [
        VerificationAttempt(passed=True, independent=False, hint_level_used=1),
        VerificationAttempt(passed=True, independent=False, hint_level_used=1),
        VerificationAttempt(passed=False, independent=True, parallel_unseen=True),
    ]
    s_fail = evaluate_zpd_dual_track(assisted_then_fail)
    assert s_fail.recent_independent_lapse is True
    assert s_fail.independent_mastery_unlocked is False
    assert s_fail.independent_mastery_score == 0.0
    assert s_fail.effective_mastery_score <= ZPD_LAPSE_SCORE_CAP
    assert s_fail.track == "scaffolding_needed"
    assert s_fail.next_verification_action == "remediate_after_independent_lapse"

    # Case B: Previously mastered, then independent failure -> revokes independent unlock
    mastered_then_lapse = [
        VerificationAttempt(passed=True, independent=True, parallel_unseen=True),
        VerificationAttempt(passed=True, independent=True, parallel_unseen=True),
        VerificationAttempt(passed=False, independent=True, parallel_unseen=True),
    ]
    s_lapse = evaluate_zpd_dual_track(mastered_then_lapse)
    assert s_lapse.recent_independent_lapse is True
    assert s_lapse.independent_mastery_unlocked is False
    assert s_lapse.track == "independent_emerging"
    assert s_lapse.effective_mastery_score < DUAL_VERIFICATION_PASS_THRESHOLD
    assert s_lapse.next_verification_action == "remediate_after_independent_lapse"

    # Case C: Recovery after lapse requires clean independent passes to push recency score >= 0.8
    recovered_not_yet = [
        *assisted_then_fail,
        VerificationAttempt(passed=True, independent=True, parallel_unseen=True),
        VerificationAttempt(passed=True, independent=True, parallel_unseen=True),
    ]
    # [False, True, True] -> compute_mastery = (0.95+1.0)/(0.85+0.95+1.0) = 0.6964 < 0.8
    s_mid = evaluate_zpd_dual_track(recovered_not_yet)
    assert s_mid.recent_independent_lapse is False
    assert s_mid.independent_mastery_unlocked is False
    assert s_mid.independent_mastery_score == pytest.approx(compute_mastery([False, True, True]), abs=1e-4)

    recovered_full = [
        *recovered_not_yet,
        VerificationAttempt(passed=True, independent=True, parallel_unseen=True),
    ]
    # [False, True, True, True] -> compute_mastery = 2.8 / 3.5 = 0.80 >= 0.8
    s_done = evaluate_zpd_dual_track(recovered_full)
    assert s_done.independent_mastery_unlocked is True
    assert s_done.track == "independent_mastered"
    assert s_done.effective_mastery_score == pytest.approx(0.8)


def test_zpd_legacy_records_degrade_smoothly_without_breaking_existing_promotion() -> None:
    # Legacy QuizAttempt / LearningEvidence dicts missing independent/assisted/parallel_unseen keys
    legacy_records = [
        {"is_correct": True},
        {"result": "correct"},
    ]
    summary = evaluate_zpd_dual_track(legacy_records)
    assert summary.independent_pass_count == 2
    assert summary.assisted_pass_count == 0
    assert summary.independent_mastery_unlocked is True
    assert summary.effective_mastery_score == pytest.approx(0.8)

    # Partial credit legacy record does not count as full independent pass
    partial_only = [{"result": "partial"}, {"result": "partial"}]
    s_partial = evaluate_zpd_dual_track(partial_only)
    assert s_partial.independent_pass_count == 0
    assert s_partial.independent_mastery_unlocked is False

    # Direct explanation still enforces different-angle retest
    after_direct_same_angle = [
        VerificationAttempt(passed=True, independent=True, after_direct_explanation=True, angle="canonical"),
        VerificationAttempt(passed=True, independent=True, after_direct_explanation=True, angle="canonical"),
    ]
    s_angle = evaluate_zpd_dual_track(after_direct_same_angle)
    assert s_angle.independent_mastery_unlocked is False
    assert s_angle.next_verification_action == "verify_different_angle"


# ─────────────────────────────────────────────────────────────────────────────
# 2. LessonPhaseMachine ZPD Transition Invariants
# ─────────────────────────────────────────────────────────────────────────────


def test_lesson_phase_machine_zpd_transitions_and_honesty_guards() -> None:
    # Default enter_objective remains 100% backward compatible
    legacy_fast = LessonPhaseMachine.enter_objective(
        prior_p=0.9, teach_first=False, direct_challenge=False, discipline_family="math"
    )
    assert legacy_fast.phase == "p5_l2_transfer"
    assert legacy_fast.fast_tracked is True

    # assisted_only=True prevents inflated assisted prior from claiming fast-tracked bypass
    assisted_entry = LessonPhaseMachine.enter_objective(
        prior_p=0.9,
        teach_first=False,
        direct_challenge=False,
        discipline_family="math",
        assisted_only=True,
    )
    assert assisted_entry.phase == "p5_l2_transfer"
    assert assisted_entry.fast_tracked is False

    # P4 multi-step scaffold with hint usage advances into P5 with clean hints, never claims mastery
    p4_state = LessonPhaseState(phase="p4_l1_scaffold", discipline_family="math", step_cursor=0)
    p4_hinted = LessonPhaseMachine.record_hint_usage(p4_state, step_key=1, hint_level=2)
    assert LessonPhaseMachine.has_step_assistance(p4_hinted, step_key=1) is True

    t1 = LessonPhaseMachine.record_phase_outcome(p4_hinted, passed=True, total_steps=2)
    assert isinstance(t1, LessonPhaseTransition)
    assert t1.outcome_kind == "assisted_pass"
    assert t1.advances_progress is True
    assert t1.independent_mastery_claimed is False
    assert t1.state.phase == "p4_l1_scaffold"
    assert t1.state.step_cursor == 1

    # Finishing final step of P4 -> enters fresh P5 with cleared hints, still no independent mastery
    t2 = LessonPhaseMachine.record_phase_outcome(t1.state, passed=True, total_steps=2)
    assert t2.outcome_kind == "assisted_pass"  # step 1 used hint -> whole P4 problem was assisted
    assert t2.advances_progress is True
    assert t2.independent_mastery_claimed is False
    assert t2.requires_independent_verification is True
    assert t2.state.phase == "p5_l2_transfer"
    assert t2.state.step_cursor == 0
    assert t2.state.hint_level_per_step == {}

    # Hint escalation is strictly forbidden during P5
    with pytest.raises(ValueError):
        LessonPhaseMachine.record_hint_usage(t2.state, step_key=1, hint_level=1)

    # Passing P5 while referencing worked example / hints is downgraded to assisted_pass (no mastery claim)
    t3_assisted_p5 = LessonPhaseMachine.record_phase_outcome(
        t2.state, passed=True, worked_example_referenced=True, parallel_unseen=True
    )
    assert t3_assisted_p5.outcome_kind == "assisted_pass"
    assert t3_assisted_p5.advances_progress is True
    assert t3_assisted_p5.independent_mastery_claimed is False
    assert t3_assisted_p5.requires_independent_verification is True
    assert t3_assisted_p5.state.phase == "p5_l2_transfer"
    assert t3_assisted_p5.next_verification_signal == "retry_clean_parallel_unseen"

    # Passing P5 on non-parallel repeat (parallel_unseen=False) downgrades to assisted_pass and blocks mastery claim
    t3_repeat = LessonPhaseMachine.record_phase_outcome(
        t3_assisted_p5.state, passed=True, parallel_unseen=False
    )
    assert t3_repeat.outcome_kind == "assisted_pass"
    assert t3_repeat.independent_mastery_claimed is False
    assert t3_repeat.next_verification_signal == "p5_parallel_unseen_required"

    # Failing P5 triggers targeted rollback to P4 step or P2 conceptual root
    t_fail_step = LessonPhaseMachine.record_phase_outcome(
        t3_repeat.state,
        passed=False,
        misconception_code="sign_flip",
        target_step_index=2,
        is_conceptual_root=False,
    )
    assert t_fail_step.outcome_kind == "independent_fail"
    assert t_fail_step.advances_progress is False
    assert t_fail_step.independent_mastery_claimed is False
    assert t_fail_step.state.phase == "p4_l1_scaffold"
    assert t_fail_step.state.step_cursor == 1
    assert t_fail_step.state.last_rollback_reason == "sign_flip"

    t_fail_root = LessonPhaseMachine.record_phase_outcome(
        t3_repeat.state,
        passed=False,
        misconception_code="domain_concept_root",
        is_conceptual_root=True,
    )
    assert t_fail_root.state.phase == "p2_build"
    assert t_fail_root.state.step_cursor == 0

    # Clean unassisted parallel unseen pass in P5 finally claims independent mastery
    t_mastered = LessonPhaseMachine.record_phase_outcome(
        t3_repeat.state, passed=True, parallel_unseen=True
    )
    assert t_mastered.outcome_kind == "independent_pass"
    assert t_mastered.advances_progress is True
    assert t_mastered.independent_mastery_claimed is True
    assert t_mastered.requires_independent_verification is False

    # QnA pause freezes outcome progression cleanly
    paused = LessonPhaseMachine.pause_for_qna(p4_state)
    t_paused = LessonPhaseMachine.record_phase_outcome(paused, passed=True, total_steps=2)
    assert t_paused.advances_progress is False
    assert t_paused.state.step_cursor == 0
    assert t_paused.reason == "paused_for_qna"


# ─────────────────────────────────────────────────────────────────────────────
# 3. Deterministic 3-Variant Examiner Shell Preview Tests
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("topic", "subject_id", "kc_id", "expected_disc"),
    [
        ("极限与洛必达法则", "u_calc", "u_calc.u01.t01.s1", "math"),
        ("导数单调性与极值", "h_math", "h_math.u04.t02.s1", "math"),
        ("矩阵秩与特征值", "u_linalg", "u_linalg.u03.t01.s1", "math"),
        ("贝叶斯条件概率", "u_prob", "u_prob.u01.t03.s1", "math"),
        ("斜面静摩擦力临界分析", "h_phys", "h_phys.u02.t01.s1", "physics"),
        ("弹性与非弹性碰撞动量守恒", "h_phys", "h_phys.u05.t02.s1", "physics"),
        ("含内阻闭合电路动态分析", "h_phys", "h_phys.u07.t01.s1", "physics"),
        ("缺项氧化还原方程式配平", "h_chem", "h_chem.u02.t03.s1", "chemistry"),
        ("化学平衡与恒容恒压移动", "h_chem", "h_chem.u04.t02.s1", "chemistry"),
        ("遗传系谱图与伴性遗传", "h_bio", "h_bio.u03.t01.s1", "biology"),
        ("光合作用净速率与补偿点曲线", "h_bio", "h_bio.u02.t02.s1", "biology"),
    ],
)
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_exam_variants_curated_stem_packs_bilingual_deterministic_and_valid(
    topic: str,
    subject_id: str,
    kc_id: str,
    expected_disc: str,
    lang: str,
) -> None:
    deck_a = generate_exam_variants(
        topic=topic,
        subject_id=subject_id,
        kc_id=kc_id,
        language=lang,  # type: ignore[arg-type]
    )
    deck_b = generate_exam_variants(
        topic=topic,
        subject_id=subject_id,
        kc_id=kc_id,
        language=lang,  # type: ignore[arg-type]
    )
    assert deck_a == deck_b  # 100% deterministic
    assert deck_a.discipline_family == expected_disc
    assert deck_a.dedup_verified is True
    assert len(deck_a.variants) == 3
    assert validate_exam_variant_deck(deck_a) == []
    for idx, item in enumerate(deck_a.variants, start=1):
        assert item.variant_index == idx
        assert len(item.change_point) >= 4
        assert len(item.opening_move) >= 4
        assert len(item.common_trap) >= 4
        assert item.difficulty_label
        assert item.question_type_label


def test_exam_variants_fallback_sanitization_deduplication_and_latex_safety() -> None:
    # 1. Generic unseen topic with adversarial HTML, broken LaTeX, and internal code tokens
    dirty_deck = generate_exam_variants(
        topic="<script>alert(1)</script> 未知综合专题 $x + {1 u_calc.u01.t01.s1 L2 FSRS",
        subject_id="j_phys",
        misconception_note="漏看 <b>单位换算</b> coefficient_dropped $a + b",
        language="zh",
    )
    assert dirty_deck.discipline_family == "physics"
    assert len(dirty_deck.variants) == 3
    assert validate_exam_variant_deck(dirty_deck) == []
    assert "<script>" not in dirty_deck.topic
    assert "u_calc" not in dirty_deck.topic
    assert "FSRS" not in dirty_deck.topic
    assert "单位换算" in dirty_deck.variants[0].common_trap

    # 2. Empty topic still produces clean, valid 3-variant fallback in both languages
    for lang in ("zh", "en"):
        empty_deck = generate_exam_variants(topic="", subject_id="", language=lang)  # type: ignore[arg-type]
        assert len(empty_deck.variants) == 3
        assert validate_exam_variant_deck(empty_deck) == []

    # 3. Duplicate custom candidates are deduplicated and backfilled to 3 unique items
    dup_a = ExamVariantItem(
        variant_id="dup_1",
        variant_index=1,
        title="含参边界变式",
        change_point="加入参数 $a$ 考查区间边界取值。",
        opening_move="先写定义域再按临界值分类。",
        common_trap="漏检端点等号是否可取。",
        difficulty="standard",
        question_type="parameter_range",
        difficulty_label="高频考法",
        question_type_label="含参临界",
    )
    dup_b = dup_a.model_copy(update={"variant_id": "dup_2", "variant_index": 2})
    deduped_deck = generate_exam_variants(
        topic="函数单调性",
        subject_id="h_math",
        language="zh",
        custom_candidates=[dup_a, dup_b],
    )
    assert len(deduped_deck.variants) == 3
    assert deduped_deck.dedup_verified is True
    assert validate_exam_variant_deck(deduped_deck) == []
    assert deduped_deck.variants[0].variant_id == "dup_1"
    assert deduped_deck.variants[1].variant_id != "dup_2"

    # Direct deduplicate_exam_variants utility check
    only_one = deduplicate_exam_variants([dup_a, dup_b])
    assert len(only_one) == 1

    # 4. LaTeX helper safety checks
    assert has_balanced_latex(r"公式 $a^2 + b^2 = c^2$ 与 $$\frac{1}{2}$$") is True
    assert has_balanced_latex(r"漏闭合 $a^2 + b^2") is False
    assert has_balanced_latex(r"漏括号 $\frac{1}{2$") is False
    cleaned = ensure_safe_latex(r"<b>危险</b> 文本 $x + {1")
    assert "<b>" not in cleaned
    assert has_balanced_latex(cleaned) is True


def test_zpd_event_coercion_prompted_honesty_non_parallel_and_threshold_edges() -> None:
    # Null/None optional fields degrade smoothly; string booleans & NaN never crash or spoof
    a_null = verification_attempt_from_event({"passed": True, "independent": None})
    assert a_null.independent is True
    assert a_null.unprompted_recall is True

    a_null_fallback = verification_attempt_from_event(
        {"passed": True, "independent": None, "outcome": {"independent": False}}
    )
    assert a_null_fallback.independent is False
    assert a_null_fallback.unprompted_recall is False

    a_str_false = verification_attempt_from_event({"passed": True, "independent": "false"})
    assert a_str_false.independent is False
    assert a_str_false.unprompted_recall is False

    a_assist_false = verification_attempt_from_event({"passed": True, "assisted": "false"})
    assert a_assist_false.independent is True
    assert a_assist_false.scaffold_assisted is False

    a_str_passed = verification_attempt_from_event({"passed": "true"})
    assert a_str_passed.passed is True

    a_nan = verification_attempt_from_event({"passed": float("nan")})
    assert a_nan.passed is False
    assert compute_mastery([float("nan")]) == 0.0

    # Prompted-only recall must NEVER inflate independent_mastery_score or count toward unlock
    s_prompted = evaluate_zpd_dual_track(
        [
            VerificationAttempt(passed=True, independent=True, unprompted_recall=False),
            VerificationAttempt(passed=True, independent=True, unprompted_recall=False),
            VerificationAttempt(passed=True, independent=True, unprompted_recall=False),
        ]
    )
    assert s_prompted.track == "assisted_progress"
    assert s_prompted.independent_pass_count == 0
    assert s_prompted.independent_mastery_score == 0.0
    assert s_prompted.independent_mastery_unlocked is False

    s_one_prompted_one_ind = evaluate_zpd_dual_track(
        [
            VerificationAttempt(passed=True, independent=True, unprompted_recall=False),
            VerificationAttempt(passed=True, independent=True, unprompted_recall=True, parallel_unseen=True),
        ]
    )
    assert s_one_prompted_one_ind.independent_pass_count == 1
    assert s_one_prompted_one_ind.independent_mastery_unlocked is False

    # Explicit non-parallel repeats cannot unlock mastery even after assisted_fail (0 assisted passes)
    s_non_parallel_after_fail = evaluate_zpd_dual_track(
        [
            VerificationAttempt(passed=False, independent=False, hint_level_used=2),
            VerificationAttempt(passed=True, independent=True, parallel_unseen=False),
            VerificationAttempt(passed=True, independent=True, parallel_unseen=False),
        ]
    )
    assert s_non_parallel_after_fail.independent_mastery_unlocked is False
    assert s_non_parallel_after_fail.next_verification_action == "verify_independent_parallel"

    # Custom threshold < ZPD_ASSISTED_SCORE_CAP still caps assisted score below threshold
    s_low_thresh = evaluate_zpd_dual_track(
        [
            VerificationAttempt(passed=True, independent=False, hint_level_used=1),
            VerificationAttempt(passed=True, independent=False, hint_level_used=1),
            VerificationAttempt(passed=True, independent=False, hint_level_used=1),
        ],
        threshold=0.6,
    )
    assert s_low_thresh.assisted_mastery_score < 0.6
    assert s_low_thresh.effective_mastery_score < 0.6

    # LessonPhaseMachine: assisted_only honors teach_first=True and P4 zero-hint stays assisted_pass
    assisted_teach_first = LessonPhaseMachine.enter_objective(
        prior_p=0.72,
        teach_first=True,
        direct_challenge=False,
        discipline_family="math",
        assisted_only=True,
    )
    assert assisted_teach_first.phase == "p1_hook"
    assert assisted_teach_first.fast_tracked is False

    p4_zero_hint = LessonPhaseState(phase="p4_l1_scaffold", discipline_family="math", step_cursor=0)
    t_p4 = LessonPhaseMachine.record_phase_outcome(p4_zero_hint, passed=True, total_steps=1)
    assert t_p4.outcome_kind == "assisted_pass"
    assert t_p4.independent_mastery_claimed is False
    assert t_p4.reason == "p4_completed_requires_p5"
    assert t_p4.state.phase == "p5_l2_transfer"

    with pytest.raises(ValueError):
        LessonPhaseMachine.record_hint_usage(p4_zero_hint, step_key=1, hint_level=True)  # type: ignore[arg-type]


def test_exam_variants_preserves_math_inequalities_pins_discipline_and_sanitizes_custom() -> None:
    # Math inequalities with `<` and `>` must NOT be stripped as HTML tags
    ineq = "已知 $0 < x < 1$ 且 $y > 0$ 时求最值"
    assert ensure_safe_latex(ineq) == ineq
    en_ineq = "If a < b and c > d then prove the bound"
    assert ensure_safe_latex(en_ineq) == en_ineq

    # Script body is removed completely; truncating inside $$ preserves earlier valid $a=1$
    script_cleaned = ensure_safe_latex("<script>alert(1)</script> 正常内容")
    assert "alert(1)" not in script_cleaned
    assert "正常内容" in script_cleaned

    long_dbl = "先看 $a=1$ 再 " + ("A" * 255) + "$$x^2 + y^2 = R^2$$"
    trimmed_dbl = ensure_safe_latex(long_dbl, max_len=275)
    assert "$a=1$" in trimmed_dbl
    assert has_balanced_latex(trimmed_dbl) is True

    # Case-insensitive pH matches chemistry equilibrium pack; homework does NOT match physics work
    ph_deck = generate_exam_variants(topic="pH calculation", subject_id="h_chem", language="en")
    assert ph_deck.variants[0].variant_id.startswith("var_chem_")
    assert "chem_fb_" not in ph_deck.variants[0].variant_id
    assert validate_exam_variant_deck(ph_deck) == []

    # Explicit biology subject must never fall into math quadratic pack even if topic mentions 函数方程
    bio_deck = generate_exam_variants(
        topic="酶促反应动力学函数方程 homework",
        subject_id="h_bio",
        language="zh",
    )
    assert bio_deck.discipline_family == "biology"
    assert all(v.variant_id.startswith("var_bio_") for v in bio_deck.variants)
    assert validate_exam_variant_deck(bio_deck) == []

    # Uppercase/digit internal phase & KC codes are stripped cleanly
    code_deck = generate_exam_variants(
        topic="极限 P4_L1_SCAFFOLD p5_l2_transfer diag.j_chem.u05.t01",
        subject_id="u_calc",
        language="zh",
    )
    assert "P4_L1_SCAFFOLD" not in code_deck.topic
    assert "p5_l2_transfer" not in code_deck.topic
    assert "diag" not in code_deck.topic
    assert validate_exam_variant_deck(code_deck) == []

    # Dirty custom candidates are sanitized before returning a deck
    dirty_cand = ExamVariantItem(
        variant_id="custom_dirty",
        variant_index=1,
        title="<script>x()</script><b>含参</b> u_calc.u01 讨论",
        change_point="保留 $0 < x < 1$ 并修复未闭合 $y + {1",
        opening_move="先写定义域再分类讨论。",
        common_trap="注意端点边界是否可取。",
        difficulty="standard",
        question_type="parameter_range",
        difficulty_label="高频考法",
        question_type_label="含参临界",
    )
    sanitized_deck = generate_exam_variants(
        topic="函数单调性",
        subject_id="h_math",
        language="zh",
        custom_candidates=[dirty_cand],
    )
    assert validate_exam_variant_deck(sanitized_deck) == []
    assert "alert" not in sanitized_deck.variants[0].title
    assert "u_calc" not in sanitized_deck.variants[0].title
    assert "$0 < x < 1$" in sanitized_deck.variants[0].change_point


# ─────────────────────────────────────────────────────────────────────────────
# 4. Adversarial ZPD Boundaries (Stem Echo / Post-Hint Retry / Frustration Step-Down)
# ─────────────────────────────────────────────────────────────────────────────


def test_zpd_blocks_stem_echo_boilerplate_and_post_hint_same_problem_retry() -> None:
    stem_zh = "已知函数 $f(x)=x^2-2x+3$，求 $f(x)$ 在闭区间 $[0, 3]$ 上的最小值。"
    stem_en = "Given f(x) = x^2 - 4x + 1, find the minimum value on [0, 5]."

    # Pure boilerplate clichés & stem echoes MUST be flagged
    for bad_reply, stem in (
        ("懂了", stem_zh),
        ("明白了，直接套公式就行", stem_zh),
        ("根据题意，按步骤推导即可", ""),
        ("Got it, just plug into the formula", stem_en),
        ("obviously", ""),
        ("已知函数 f(x)=x^2-2x+3，求 f(x) 在闭区间 [0, 3] 上的最小值", stem_zh),
        ("题目已知函数 f(x)=x^2-2x+3，求 f(x) 在闭区间 [0, 3] 上的最小值，懂了，套公式就行", stem_zh),
        ("The problem says given f(x) = x^2 - 4x + 1, find the minimum value on [0, 5], got it.", stem_en),
        ("老师讲得很清楚，我完全掌握了", stem_zh),
        ("老师说得有道理，我这就去算", stem_zh),
        ("这道题其实就是考这个知识点，按照常规思路一步步化简就行", stem_zh),
        ("这题就是求函数 f(x)=x^2-2x+3 在闭区间 [0, 3] 上的最小值嘛，懂了", stem_zh),
        ("哦，我明白了，套一下刚才讲的方法就能算出来了", stem_zh),
        ("嗯嗯，思路已经很明确了，直接按公式代入就行", stem_zh),
        ("好的老师，我知道怎么做了", stem_zh),
        ("题目要求我们在闭区间 [0, 3] 上找 f(x)=x^2-2x+3 的最小值", stem_zh),
        ("题目已知函数 f(x)=x^2-2x+3，求 f(x) 在闭区间 [0, 3] 上的最小值，答案是什么？", stem_zh),
        ("I see what you mean, I will just follow the steps to solve it.", stem_en),
        ("Makes total sense now, I can solve it using the formula.", stem_en),
        ("这题答案是套公式就行", stem_zh),
        ("这题答案是套公式就行", ""),
        ("答案是显而易见", stem_zh),
        ("答案是显而易见的", ""),
        ("答案是如题所示", stem_zh),
        ("答案是如题所示", ""),
        ("这题的答案其实就是代入公式即可", stem_zh),
        ("答案：套公式就行", stem_zh),
        ("答案 = 显而易见", stem_zh),
        ("已知函数 f(x)=x^2-2x+3，求 f(x) 在闭区间 [0, 3] 上的最小值，答案是显而易见", stem_zh),
        ("已知函数 f(x)=x^2-2x+3，求 f(x) 在闭区间 [0, 3] 上的最小值，答案是套公式就行", stem_zh),
        ("The answer is obvious", stem_en),
        ("The answer is obvious", ""),
        ("The answer is trivial", stem_en),
        ("The answer is trivial", ""),
        ("The answer is very obvious and trivial.", stem_en),
        ("The answer is just plug into the formula.", stem_en),
        ("The answer is as stated in the problem.", stem_en),
        ("Answer = obvious", stem_en),
        ("It is obvious.", stem_en),
        ("Given f(x) = x^2 - 4x + 1, find the minimum value on [0, 5]. The answer is obvious.", stem_en),
        ("The answer is f(x) = x^2 - 4x + 1", stem_en),
        ("答案是 f(x)=x^2-2x+3", stem_zh),
        ("答案是已知函数 f(x)=x^2-2x+3", stem_zh),
        ("答案是闭区间 [0, 3] 上的最小值", stem_zh),
        ("The answer is the minimum value on [0, 5]", stem_en),
        ("The answer is to apply the formula", stem_en),
        ("The answer is just using the formula", stem_en),
        ("The answer is obvious from the problem", stem_en),
        ("The answer is trivial by inspection", stem_en),
        ("The answer is left as an exercise", stem_en),
        ("The answer is self-explanatory", stem_en),
        ("The answer is in the textbook", stem_en),
        ("The answer is really straightforward to compute", stem_en),
        ("The answer is a trivial one", stem_en),
        ("答案是见教材", stem_zh),
        ("答案是略去过程", stem_zh),
        ("答案是直接算就行", stem_zh),
        ("答案是容易得出", stem_zh),
        ("答案是上面讲的", stem_zh),
        ("答案是看题干就行", stem_zh),
        ("答案是照抄就行", stem_zh),
        ("答案是：直接代入即可", stem_zh),
        ("f(x)=x^3 在 R 上单调递增还是单调递减", "f(x)=x^3 在 R 上单调递增还是单调递减？"),
        ("f(x)=x^3 在 R 上", "f(x)=x^3 在 R 上单调递增还是单调递减？"),
        ("可导与连续哪个是充分条件", "可导与连续哪个是充分条件？"),
        ("Is f(x) = x^2 even or odd on [-1, 1]", "Is f(x) = x^2 even or odd on [-1, 1]?"),
        ("Does the series sum(1/n^2) converge or diverge", "Does the series sum(1/n^2) converge or diverge?"),
    ):
        assert is_stem_echo_or_boilerplate(bad_reply, stem) is True
        attempt = VerificationAttempt(
            passed=True,
            independent=True,
            response_text=bad_reply,
            problem_stem=stem,
            parallel_unseen=True,
        )
        assert classify_zpd_attempt(attempt) == "assisted_fail"

    # Legitimate concise answers & genuine derivations/conclusions that restate givens MUST NOT false-positive
    for valid_reply, stem in (
        ("A", stem_zh),
        ("2", stem_zh),
        ("x = 1", stem_zh),
        ("True", ""),
        ("False", ""),
        ("收敛", ""),
        ("H2O", ""),
        ("clear", "What is the appearance of the filtrate after filtering CaCO3?"),
        ("简单扩散", "氧气通过细胞膜的方式是什么？"),
        ("f(x)=x^2-2x+3 在 [0, 3] 上的最小值是 2", stem_zh),
        ("f(x)=x^2-2x+3 在闭区间 [0, 3] 上的最小值 = 2", stem_zh),
        ("已知函数 f(x)=x^2-2x+3，求 f(x) 在闭区间 [0, 3] 上的最小值，答案是 2", stem_zh),
        ("The minimum value of f(x) = x^2 - 4x + 1 on [0, 5] is -3.", stem_en),
        ("因此 lim_{x->0} sin(x)/x = 1", "计算 $\\lim_{x\\to 0} \\frac{\\sin x}{x}$ 的值"),
        ("已知函数 f(x)=x^2-2x+3，求导得 f'(x)=2x-2=0，驻点 x=1，最小值为 f(1)=2", stem_zh),
        ("f'(x) = 2x - 4 = 0 so x = 2 and the minimum is f(2) = -3", stem_en),
        ("答案是 2", stem_zh),
        ("答案是 2", ""),
        ("最小值是 2", stem_zh),
        ("最小值", "函数在 x=1 处取到什么？"),
        ("是", "该函数在 x=0 处是否连续？"),
        ("The answer is -3", stem_en),
        ("The answer is -3", ""),
        ("The answer is A", stem_en),
        ("The answer is clear", "What is the appearance of the filtrate after filtering CaCO3?"),
        ("The answer is obviously -3", stem_en),
        ("The answer is the trivial solution", "Find the solution set of Ax = 0 when det(A) != 0."),
        ("The answer is non-trivial", "Does Ax = 0 have a trivial or non-trivial solution?"),
        ("slope", "What does the derivative represent geometrically?"),
        ("The answer is the easy axis", "In a ferromagnetic crystal, is the preferred magnetization axis called the easy axis or the hard axis?"),
        ("The answer is a trivial ring", "What ring has 0 = 1?"),
        ("The answer is trivial subspace", "What is the intersection of two linearly independent lines through the origin?"),
        ("f(x)=x^3 在 R 上单调递增", "f(x)=x^3 在 R 上单调递增还是单调递减？"),
        ("可导是连续的充分条件", "可导与连续哪个是充分条件？"),
        ("f(x) = x^2 is even", "Is f(x) = x^2 even or odd on [-1, 1]?"),
        ("the series sum(1/n^2) converges", "Does the series sum(1/n^2) converge or diverge?"),
        ("The answer is to the left", "Which direction does the equilibrium shift when pressure increases?"),
        ("The answer is by parts", "Which integration technique evaluates integral x*e^x dx?"),
        ("答案是容易氧化", "为什么亚铁离子在空气中不稳定？"),
        ("答案是略大于 0", "比较该值与 0 的大小。"),
        ("策略 A", "哪个策略占优？"),
    ):
        assert is_stem_echo_or_boilerplate(valid_reply, stem) is False
        attempt = VerificationAttempt(
            passed=True,
            independent=True,
            response_text=valid_reply,
            problem_stem=stem,
            parallel_unseen=True,
        )
        assert classify_zpd_attempt(attempt) == "independent_pass"

    # Spoofing 2 independent passes via stem echo / cliché events gets 0 credit
    echo_events = [
        {"passed": True, "independent": True, "user_answer": "明白了，按公式算就行", "stem": stem_zh},
        {"passed": True, "independent": True, "user_answer": stem_zh, "stem": stem_zh},
    ]
    s_echo = evaluate_zpd_dual_track(echo_events)
    assert s_echo.independent_pass_count == 0
    assert s_echo.assisted_pass_count == 0
    assert s_echo.stem_echo_rejected_count == 2
    assert s_echo.independent_mastery_unlocked is False
    assert s_echo.track == "scaffolding_needed"
    assert not _INTERNAL_LEAK_RE.search(s_echo.confidence_feedback_zh)
    assert not _INTERNAL_LEAK_RE.search(s_echo.next_verification_signal_zh)

    # Stem echo WITHOUT hint on prob_clean does NOT taint prob_clean when student subsequently solves it cleanly
    echo_then_real = [
        VerificationAttempt(
            passed=True,
            independent=True,
            problem_id="prob_clean",
            response_text="懂了，套公式就行",
            problem_stem=stem_zh,
        ),
        VerificationAttempt(
            passed=True,
            independent=True,
            problem_id="prob_clean",
            response_text="求导 f'(x)=2x-2=0，x=1，最小值为 2",
            problem_stem=stem_zh,
            parallel_unseen=True,
        ),
    ]
    s_clean_recover = evaluate_zpd_dual_track(echo_then_real)
    assert s_clean_recover.independent_pass_count == 1
    assert s_clean_recover.stem_echo_rejected_count == 1

    # Viewing hint on prob_1 then re-answering prob_1 (even claiming independent=True & parallel_unseen=True)
    # MUST be downgraded to assisted_pass and NEVER combine with 1 unseen problem to unlock mastery.
    post_hint_attack = [
        VerificationAttempt(passed=False, independent=False, hint_level_used=1, problem_id="prob_1"),
        VerificationAttempt(passed=True, independent=True, parallel_unseen=True, problem_id="prob_1"),
        VerificationAttempt(passed=True, independent=True, parallel_unseen=True, problem_id="prob_2"),
    ]
    s_attack = evaluate_zpd_dual_track(post_hint_attack)
    assert s_attack.independent_pass_count == 1
    assert s_attack.assisted_pass_count == 1
    assert s_attack.post_hint_repeat_count == 1
    assert s_attack.independent_mastery_unlocked is False
    assert s_attack.track == "independent_emerging"

    # Explicit retry_after_hint event flag also blocks independent_pass standalone
    ev_retry = verification_attempt_from_event(
        {"passed": True, "independent": True, "reanswered_after_hint": True}
    )
    assert classify_zpd_attempt(ev_retry) == "assisted_pass"

    # Re-answering the exact same problem_stem after a hint (even without problem_id or parallel_unseen=False)
    # is also downgraded from independent_pass to assisted_pass.
    same_stem_retry = [
        VerificationAttempt(passed=False, independent=False, hint_level_used=1, problem_stem=stem_zh),
        VerificationAttempt(
            passed=True,
            independent=True,
            problem_stem=stem_zh,
            response_text="求导得 f'(x)=2x-2=0，驻点 x=1，最小值为 2",
        ),
    ]
    s_same_stem = evaluate_zpd_dual_track(same_stem_retry)
    assert s_same_stem.independent_pass_count == 0
    assert s_same_stem.assisted_pass_count == 1
    assert s_same_stem.post_hint_repeat_count == 1
    assert s_same_stem.independent_mastery_unlocked is False

    # Adding a 2nd genuinely unseen parallel problem (prob_3) finally unlocks independent mastery
    s_verified = evaluate_zpd_dual_track(
        [
            *post_hint_attack,
            VerificationAttempt(passed=True, independent=True, parallel_unseen=True, problem_id="prob_3"),
        ]
    )
    assert s_verified.independent_pass_count == 2
    assert s_verified.independent_mastery_unlocked is True
    assert s_verified.track == "independent_mastered"

    # LessonPhaseMachine P5 guards against stem echo & post-hint same-problem repeat
    p5_state = LessonPhaseState(phase="p5_l2_transfer", discipline_family="math", active_problem_id="prob_1")
    t_echo = LessonPhaseMachine.record_phase_outcome(
        p5_state,
        passed=True,
        parallel_unseen=True,
        response_text="懂了，直接套公式就行",
        problem_stem=stem_zh,
    )
    assert t_echo.outcome_kind == "assisted_fail"
    assert t_echo.advances_progress is False
    assert t_echo.independent_mastery_claimed is False
    assert t_echo.reason == "stem_echo_or_boilerplate_rejected"

    t_hint_repeat = LessonPhaseMachine.record_phase_outcome(
        p5_state,
        passed=True,
        problem_id="prob_1",
        hinted_problem_ids=["prob_1"],
    )
    assert t_hint_repeat.outcome_kind == "assisted_pass"
    assert t_hint_repeat.independent_mastery_claimed is False
    assert t_hint_repeat.requires_independent_verification is True
    assert t_hint_repeat.next_verification_signal == "p5_parallel_unseen_required"

    # Omitting explicit problem_id falls back to state.active_problem_id against hinted_problem_ids
    t_active_pid_repeat = LessonPhaseMachine.record_phase_outcome(
        p5_state,
        passed=True,
        hinted_problem_ids=["prob_1"],
    )
    assert t_active_pid_repeat.outcome_kind == "assisted_pass"
    assert t_active_pid_repeat.independent_mastery_claimed is False

    # Anonymous post-hint retries without parallel_unseen=True or new problem identity stay assisted_pass
    s_anon_retry = evaluate_zpd_dual_track(
        [
            VerificationAttempt(passed=False, independent=False, hint_level_used=1),
            VerificationAttempt(passed=True, independent=True),
            VerificationAttempt(passed=True, independent=True),
        ]
    )
    assert s_anon_retry.independent_pass_count == 0
    assert s_anon_retry.assisted_pass_count == 2
    assert s_anon_retry.independent_mastery_unlocked is False

    # Short math stems (<8 chars) also catch exact-stem post-hint retries
    s_short_stem = evaluate_zpd_dual_track(
        [
            VerificationAttempt(passed=False, independent=False, hint_level_used=1, problem_stem="求 x^2=4"),
            VerificationAttempt(passed=True, independent=True, problem_stem="求 x^2=4", response_text="x = ±2"),
        ]
    )
    assert s_short_stem.independent_pass_count == 0
    assert s_short_stem.assisted_pass_count == 1

    # P4 stem-echo with hint_level_used preserves hint history on state
    p4_clean = LessonPhaseState(phase="p4_l1_scaffold", discipline_family="math", step_cursor=0)
    t_p4_echo = LessonPhaseMachine.record_phase_outcome(
        p4_clean, passed=True, hint_level_used=2, response_text="懂了，套公式就行"
    )
    assert t_p4_echo.outcome_kind == "assisted_fail"
    assert t_p4_echo.state.hint_level_per_step.get("1") == 2

    # Boolean hints_used=True marks assistance (not silently coerced to 0), while hints_used=False stays independent
    ev_hints_true = verification_attempt_from_event({"passed": True, "hints_used": True})
    assert ev_hints_true.hint_level_used == 1
    assert classify_zpd_attempt(ev_hints_true) == "assisted_pass"
    ev_hints_false = verification_attempt_from_event({"passed": True, "hints_used": False})
    assert ev_hints_false.hint_level_used == 0
    assert classify_zpd_attempt(ev_hints_false) == "independent_pass"

    # Anonymous failed scaffold_assisted retry without parallel_unseen stays assisted_pass
    s_anon_scaf = evaluate_zpd_dual_track(
        [
            VerificationAttempt(passed=False, independent=False, scaffold_assisted=True),
            VerificationAttempt(passed=True, independent=True),
            VerificationAttempt(passed=True, independent=True),
        ]
    )
    assert s_anon_scaf.independent_pass_count == 0
    assert s_anon_scaf.independent_mastery_unlocked is False

    # Non-finite NaN hint_level_used does not crash record_phase_outcome; record_hint_usage raises ValueError
    t_nan_hint = LessonPhaseMachine.record_phase_outcome(
        p5_state,
        passed=True,
        parallel_unseen=True,
        hint_level_used=float("nan"),  # type: ignore[arg-type]
    )
    assert t_nan_hint.outcome_kind == "independent_pass"
    with pytest.raises(ValueError):
        LessonPhaseMachine.record_hint_usage(
            p4_clean,
            step_key=1,
            hint_level=float("nan"),  # type: ignore[arg-type]
        )


def test_zpd_frustration_threshold_triggers_clear_step_down_signal_and_breaks_loop() -> None:
    assert ZPD_FRUSTRATION_FAIL_STREAK == 3

    # 2 consecutive assisted fails: still in normal scaffolding_needed (below frustration threshold)
    two_fails = [
        VerificationAttempt(passed=False, independent=False, hint_level_used=1),
        VerificationAttempt(passed=False, independent=False, hint_level_used=2),
    ]
    s_two = evaluate_zpd_dual_track(two_fails)
    assert s_two.consecutive_failures == 2
    assert s_two.frustration_triggered is False
    assert s_two.step_down_ladder_level == "none"
    assert s_two.track == "scaffolding_needed"

    # 3 consecutive assisted fails (even after an earlier assisted pass!) -> triggers frustrated_step_down
    pass_then_three_fails = [
        VerificationAttempt(passed=True, independent=False, hint_level_used=1),
        VerificationAttempt(passed=False, independent=False, hint_level_used=1),
        VerificationAttempt(passed=False, independent=False, hint_level_used=2),
        VerificationAttempt(passed=False, independent=False, hint_level_used=3),
    ]
    s_frust = evaluate_zpd_dual_track(pass_then_three_fails)
    assert s_frust.frustration_triggered is True
    assert s_frust.consecutive_failures == 3
    assert s_frust.consecutive_assisted_failures == 3
    assert s_frust.track == "frustrated_step_down"
    assert s_frust.step_down_ladder_level == "prerequisite_bridge"
    assert s_frust.next_verification_action == "step_down_worked_example_or_prereq"
    assert s_frust.independent_mastery_unlocked is False
    assert s_frust.effective_mastery_score <= ZPD_LAPSE_SCORE_CAP
    assert not _INTERNAL_LEAK_RE.search(s_frust.confidence_feedback_zh)
    assert not _INTERNAL_LEAK_RE.search(s_frust.confidence_feedback_en)
    assert not _INTERNAL_LEAK_RE.search(s_frust.next_verification_signal_zh)
    assert not _INTERNAL_LEAK_RE.search(s_frust.next_verification_signal_en)

    # 3 consecutive independent fails -> steps down to worked_example_demo; 4th escalates to prerequisite_bridge
    three_ind_fails = [
        VerificationAttempt(passed=False, independent=True, parallel_unseen=True),
        VerificationAttempt(passed=False, independent=True, parallel_unseen=True),
        VerificationAttempt(passed=False, independent=True, parallel_unseen=True),
    ]
    s_demo = evaluate_zpd_dual_track(three_ind_fails)
    assert s_demo.frustration_triggered is True
    assert s_demo.track == "frustrated_step_down"
    assert s_demo.step_down_ladder_level == "worked_example_demo"
    assert s_demo.next_verification_action == "step_down_worked_example_or_prereq"

    s_prereq = evaluate_zpd_dual_track(
        [*three_ind_fails, VerificationAttempt(passed=False, independent=True, parallel_unseen=True)]
    )
    assert s_prereq.step_down_ladder_level == "prerequisite_bridge"

    # Passing after step-down clears frustration state cleanly
    s_recovered = evaluate_zpd_dual_track(
        [*pass_then_three_fails, VerificationAttempt(passed=True, independent=False, hint_level_used=1)]
    )
    assert s_recovered.frustration_triggered is False
    assert s_recovered.consecutive_failures == 0
    assert s_recovered.step_down_ladder_level == "none"
    assert s_recovered.track == "assisted_progress"

    # LessonPhaseMachine breaks P4 questioning loop at 3 consecutive failures -> steps down to P3 demo, then P2 build
    p4_state = LessonPhaseState(phase="p4_l1_scaffold", discipline_family="math", step_cursor=1)
    t1 = LessonPhaseMachine.record_phase_outcome(
        p4_state, passed=False, hint_level_used=1, prior_consecutive_failures=0
    )
    assert t1.consecutive_failures == 1
    assert t1.frustration_triggered is False
    assert t1.state.phase == "p4_l1_scaffold"

    t2 = LessonPhaseMachine.record_phase_outcome(
        t1.state, passed=False, hint_level_used=2, prior_consecutive_failures=t1.consecutive_failures
    )
    assert t2.consecutive_failures == 2
    assert t2.frustration_triggered is False
    assert t2.state.phase == "p4_l1_scaffold"

    t3 = LessonPhaseMachine.record_phase_outcome(
        t2.state, passed=False, hint_level_used=3, prior_consecutive_failures=t2.consecutive_failures
    )
    assert t3.consecutive_failures == 3
    assert t3.frustration_triggered is True
    assert t3.step_down_ladder_level == "worked_example_demo"
    assert t3.state.phase == "p3_l0_demo"
    assert t3.state.step_cursor == 0
    assert t3.state.hint_level_per_step == {}
    assert t3.next_verification_signal == "step_down_to_worked_example_demo"

    t4 = LessonPhaseMachine.record_phase_outcome(
        t3.state, passed=False, prior_consecutive_failures=t3.consecutive_failures
    )
    assert t4.consecutive_failures == 4
    assert t4.frustration_triggered is True
    assert t4.step_down_ladder_level == "prerequisite_bridge"
    assert t4.state.phase == "p2_build"
    assert t4.next_verification_signal == "step_down_to_prereq_and_concept_build"

    # Further failure inside P2 steps down to P1 intuition hook instead of deadlocking in P2
    t5 = LessonPhaseMachine.record_phase_outcome(
        t4.state, passed=False, prior_consecutive_failures=t4.consecutive_failures
    )
    assert t5.consecutive_failures == 5
    assert t5.frustration_triggered is True
    assert t5.step_down_ladder_level == "prerequisite_bridge"
    assert t5.state.phase == "p1_hook"


def test_exam_variants_weak_model_fallback_fences_missing_fields_and_corrupted_inputs() -> None:
    # 1. All-None / corrupted scalar inputs never raise and still produce 3 valid deterministic cards
    none_deck = generate_exam_variants(
        topic=None,
        subject_id=None,
        kc_id=None,
        problem_stem=None,
        misconception_note=None,
        language=None,
        custom_candidates=None,
    )
    assert len(none_deck.variants) == 3
    assert none_deck.dedup_verified is True
    assert validate_exam_variant_deck(none_deck) == []

    # 2. Fenced JSON string with missing opening_move/common_trap smoothly backfills missing fields + remaining slots
    partial_fenced_json = (
        "Here are the exam variants:\n"
        "```json\n"
        '{"variants": [{"title": "含参单调边界变式", "change_point": "在原式加入参数 $k$ 考查分段临界点。", "difficulty": "hard"}]}\n'
        "```"
    )
    fenced_deck = generate_exam_variants(
        topic="```markdown\n### 导数单调性\n```",
        subject_id="h_math",
        language="zh",
        custom_candidates=partial_fenced_json,
    )
    assert len(fenced_deck.variants) == 3
    assert validate_exam_variant_deck(fenced_deck) == []
    assert "```" not in fenced_deck.topic
    assert "###" not in fenced_deck.topic
    assert fenced_deck.variants[0].title == "含参单调边界变式"
    assert fenced_deck.variants[0].difficulty == "challenge"
    assert len(fenced_deck.variants[0].opening_move) >= 4
    assert len(fenced_deck.variants[0].common_trap) >= 4

    # 3. Truncated/broken JSON fence & raw JSON leaked inside fields never crash or leak raw fences/JSON
    broken_deck = generate_exam_variants(
        topic='```json\n{"variants": [{"title": "broken',
        subject_id="h_phys",
        language="en",
        custom_candidates=[
            None,
            123,
            "```json\n[{\"title\": \"truncated",
            {
                "title": "```json\n{\"foo\": 1}\n```",
                "change_point": "{\"change_point\": \"raw json leak\"}",
            },
            {
                "title": "### Critical Slope Reversal",
                "change_point": "~~~markdown\nVaries incline angle $\\theta$ across the $f=\\mu N$ slip threshold.\n~~~",
                "opening_move": None,
                "common_trap": "",
                "difficulty": "unknown_tier",
            },
        ],
    )
    assert broken_deck.discipline_family == "physics"
    assert len(broken_deck.variants) == 3
    assert validate_exam_variant_deck(broken_deck) == []
    for item in broken_deck.variants:
        for txt in (item.title, item.change_point, item.opening_move, item.common_trap, item.preview_prompt):
            assert "```" not in txt
            assert "~~~" not in txt
            assert '"change_point"' not in txt
            assert '"variants"' not in txt

    # 4. Nested JSON blob embedded inside prose is stripped cleanly without leftover `]}`
    nested_cleaned = ensure_safe_latex('前置说明 {"variants": [{"title": "x"}]} 保留不等式 $0 < x < 1$')
    assert "variants" not in nested_cleaned
    assert "]}" not in nested_cleaned
    assert "$0 < x < 1$" in nested_cleaned

    # 5. Weak-model JSON quirks: trailing commas, alternate wrappers (exam_variants/data),
    #    single-escaped LaTeX (\frac/\to/\sin), single-quoted dict leaks, raw Markdown, and broken \begin envs
    repaired_deck = generate_exam_variants(
        topic="## **极限**\n> 引用",
        subject_id="u_calc",
        language="zh",
        custom_candidates=(
            "```json\n"
            '{"exam_variants": ['
            r'{"title": "**单斜杠公式** `code`", "change_point": "> 求 $\frac{1}{x}$ 当 $x \to 0$ 且 $\sin x$ 时的极限行为。",},'
            "]}\n"
            "```"
        ),
    )
    assert len(repaired_deck.variants) == 3
    assert validate_exam_variant_deck(repaired_deck) == []
    assert "**" not in repaired_deck.topic
    assert ">" not in repaired_deck.topic
    assert repaired_deck.variants[0].title == "单斜杠公式 code"
    assert r"$\frac{1}{x}$" in repaired_deck.variants[0].change_point
    assert r"$x \to 0$" in repaired_deck.variants[0].change_point
    assert r"$\sin x$" in repaired_deck.variants[0].change_point

    single_quote_and_env_deck = generate_exam_variants(
        topic="极限",
        subject_id="u_calc",
        language="zh",
        custom_candidates=[
            {"title": "{'title': 'raw'}", "change_point": "{'change_point': 'leak'}"},
            {"title": "坏环境变式", "change_point": r"考虑 $\begin{aligned} x = 1$ 与 \(a + b 的情况。"},
        ],
    )
    assert len(single_quote_and_env_deck.variants) == 3
    assert validate_exam_variant_deck(single_quote_and_env_deck) == []
    assert all("{'title'" not in v.title for v in single_quote_and_env_deck.variants)
    assert all(r"\begin{aligned}" not in v.change_point for v in single_quote_and_env_deck.variants)

    # 6. Weak-model single-escaped LaTeX control commands (\tfrac, \textbf, \tanh, \boxed, \therefore, \boldsymbol, \fbox)
    #    and Markdown links with nested parens ([label](javascript:alert(1))) recover with zero control chars.
    ctrl_cmd_json = (
        "```json\n"
        '{"variants": ['
        r'{"title": "[向量](javascript:alert(1)) 控制转义测试", '
        r'"change_point": "计算 $\tfrac{1}{2}$、$\textbf{F}$、$\tanh x$ 与 $\boxed{0}$ 的极限。", '
        r'"opening_move": "利用 $\therefore$ 与 $\boldsymbol{v}$ 化简表达式。", '
        r'"common_trap": "注意 $\fbox{a}$ 边界条件与符号。"}'
        "]}\n"
        "```"
    )
    ctrl_deck = generate_exam_variants(
        topic="微积分",
        subject_id="u_calc",
        language="zh",
        custom_candidates=ctrl_cmd_json,
    )
    assert len(ctrl_deck.variants) == 3
    assert validate_exam_variant_deck(ctrl_deck) == []
    v_ctrl = ctrl_deck.variants[0]
    assert v_ctrl.title == "向量 控制转义测试"
    assert r"\tfrac{1}{2}" in v_ctrl.change_point
    assert r"\textbf{F}" in v_ctrl.change_point
    assert r"\tanh x" in v_ctrl.change_point
    assert r"\boxed{0}" in v_ctrl.change_point
    assert r"\therefore" in v_ctrl.opening_move
    assert r"\boldsymbol{v}" in v_ctrl.opening_move
    assert r"\fbox{a}" in v_ctrl.common_trap
    assert not any(
        ord(ch) < 32
        for field in (v_ctrl.title, v_ctrl.change_point, v_ctrl.opening_move, v_ctrl.common_trap)
        for ch in field
    )
