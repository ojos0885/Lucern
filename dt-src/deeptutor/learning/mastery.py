"""Mastery scoring policy — intentionally simple and swappable.

``compute_mastery`` maps a knowledge point's attempt history to a 0..1 mastery
score. The current policy is a recency-weighted accuracy with a low-confidence
cap: a single lucky answer cannot "master" a point — mastery is capped until
there is enough evidence.

This is the one place the pedagogy math lives. To plug in a richer model
(e.g. an IRT/BKT estimate or a tuned spec), replace ``compute_mastery`` alone;
callers (`LearningService.calculate_mastery`) need not change.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
import math
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from deeptutor.learning.models import LearningProgress

# Recency weights for the most recent attempts (oldest -> newest). Newer
# attempts count more, so recovery after early mistakes is rewarded.
_RECENCY_WEIGHTS: tuple[float, ...] = (0.5, 0.7, 0.85, 0.95, 1.0)

# Mastery cannot exceed this until enough attempts accumulate, so one or two
# correct answers cannot declare a point "mastered".
_CONFIDENCE_CAP: dict[int, float] = {1: 0.5, 2: 0.8}

MIN_INDEPENDENT_VERIFICATIONS: int = 2
MIN_UNPROMPTED_RECALL_VERIFICATIONS: int = 1
DUAL_VERIFICATION_PASS_THRESHOLD: float = 0.8

# ZPD dual-track mastery honesty caps:
# - Assisted passes (with hints, step scaffolding, or worked-example reference)
#   can advance learner progress & confidence up to ZPD_ASSISTED_SCORE_CAP,
#   strictly below DUAL_VERIFICATION_PASS_THRESHOLD so assisted success alone
#   never claims or caps out independent mastery.
# - An unassisted failure after assisted passes visibly pulls the headline score
#   back under ZPD_LAPSE_SCORE_CAP until remediation + clean independent retry.
ZPD_ASSISTED_SCORE_CAP: float = 0.72
ZPD_LAPSE_SCORE_CAP: float = 0.55

ZpdAttemptKind = Literal[
    "independent_pass",
    "assisted_pass",
    "independent_fail",
    "assisted_fail",
]
ZpdMasteryTrack = Literal[
    "unseen",
    "scaffolding_needed",
    "assisted_progress",
    "independent_emerging",
    "independent_mastered",
]
NextVerificationAction = Literal[
    "start_guided_scaffold",
    "continue_scaffold_step",
    "verify_independent_parallel",
    "verify_different_angle",
    "remediate_after_independent_lapse",
    "maintain_spaced_review",
]


def compute_mastery(correctness: list[bool | float]) -> float:
    """Return a 0..1 mastery score from a knowledge point's attempt outcomes.

    Args:
        correctness: per-attempt correctness or bounded partial credit, chronologically.
    """
    if not correctness:
        return 0.0
    recent = correctness[-len(_RECENCY_WEIGHTS) :]
    weights = _RECENCY_WEIGHTS[-len(recent) :]

    def _clamp_credit(raw: bool | float) -> float:
        if isinstance(raw, bool):
            return 1.0 if raw else 0.0
        val = float(raw)
        if not math.isfinite(val):
            return 0.0
        return max(0.0, min(1.0, val))

    score = sum(
        w * _clamp_credit(c) for c, w in zip(recent, weights, strict=True)
    ) / sum(weights)
    return min(score, _CONFIDENCE_CAP.get(len(recent), 1.0))


@dataclass(frozen=True)
class VerificationAttempt:
    """One recorded verification attempt for M8-A / ZPD dual-track gating."""

    passed: bool | float
    independent: bool = True
    unprompted_recall: bool = True
    after_direct_explanation: bool = False
    angle: str = "canonical"
    hint_level_used: int = 0
    scaffold_assisted: bool = False
    worked_example_referenced: bool = False
    parallel_unseen: bool | None = None


def _coerce_optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "1", "yes"}:
            return True
        if low in {"false", "0", "no"}:
            return False
    return None


def _coerce_nonneg_int(value: Any) -> int:
    if value is None or isinstance(value, bool):
        return 0
    try:
        parsed = float(value)
        if not math.isfinite(parsed):
            return 0
        return max(0, int(parsed))
    except (TypeError, ValueError):
        return 0


def _coerce_passed_value(value: Any) -> bool | float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        val = float(value)
        if not math.isfinite(val):
            return False
        return max(0.0, min(1.0, val))
    if isinstance(value, str):
        low = value.strip().lower()
        if not low:
            return None
        if low in {"true", "yes", "correct", "pass", "passed"}:
            return True
        if low in {"false", "no", "incorrect", "wrong", "fail", "failed"}:
            return False
        if low == "partial":
            return 0.5
        try:
            val = float(low)
            if not math.isfinite(val):
                return False
            return max(0.0, min(1.0, val))
        except ValueError:
            return None
    return None


def _first_present_bool(
    *values: Any,
    default: bool = False,
) -> bool:
    for val in values:
        coerced = _coerce_optional_bool(val)
        if coerced is not None:
            return coerced
    return default


def _any_truthy_flag(*values: Any) -> bool:
    return any(_coerce_optional_bool(val) is True for val in values)


def _effective_independent(attempt: VerificationAttempt) -> bool:
    """Return True iff *attempt* had zero hints, zero scaffolding, and zero worked-example aid."""
    return (
        bool(attempt.independent)
        and _coerce_nonneg_int(attempt.hint_level_used) == 0
        and not bool(attempt.scaffold_assisted)
        and not bool(attempt.worked_example_referenced)
    )


def _normalize_verification_attempt(
    attempt: VerificationAttempt | Mapping[str, Any],
) -> VerificationAttempt:
    if isinstance(attempt, VerificationAttempt):
        eff_ind = _effective_independent(attempt)
        eff_unprompted = bool(attempt.unprompted_recall) and eff_ind
        if eff_ind == attempt.independent and eff_unprompted == attempt.unprompted_recall:
            return attempt
        return VerificationAttempt(
            passed=attempt.passed,
            independent=eff_ind,
            unprompted_recall=eff_unprompted,
            after_direct_explanation=attempt.after_direct_explanation,
            angle=attempt.angle,
            hint_level_used=_coerce_nonneg_int(attempt.hint_level_used),
            scaffold_assisted=bool(attempt.scaffold_assisted),
            worked_example_referenced=bool(attempt.worked_example_referenced),
            parallel_unseen=attempt.parallel_unseen,
        )
    return verification_attempt_from_event(attempt)


def verification_attempt_from_event(
    event: Mapping[str, Any],
    *,
    passed: bool | float | None = None,
    angle: str = "canonical",
) -> VerificationAttempt:
    """Construct a VerificationAttempt from a practice review or legacy mastery event.

    Asymmetric Cognitive Trust & ZPD Assistance Firewall:
    - Any event marked ``self_report=True``, ``trust_tier == "L1_flashcard"``,
      or ``grading_tier == "self_report"`` is strictly forced to
      ``independent=False, unprompted_recall=False`` so it never earns promotion
      credit toward L2 mastery or Boss unlock.
    - Any explicit assistance signal (``hint_level_used > 0``, ``hints_used > 0``,
      ``answer_revealed=True``, ``assisted=True``, ``scaffold_assisted=True``,
      ``sub_scaffold_answered=True``, ``worked_example_referenced=True``)
      likewise forces ``independent=False, unprompted_recall=False`` even if a
      caller also sets ``independent=True``.
    - Legacy records omitting assistance/independence keys degrade smoothly to
      ``independent=True, unprompted_recall=True`` without breaking old data.
    """
    raw_outcome = event.get("outcome")
    if isinstance(raw_outcome, Mapping):
        outcome: Mapping[str, Any] = raw_outcome
    elif isinstance(event.get("outcome_json"), str):
        try:
            parsed = json.loads(str(event["outcome_json"]) or "{}")
            outcome = parsed if isinstance(parsed, Mapping) else {}
        except ValueError:
            outcome = {}
    else:
        outcome = {}

    is_l1_self_report = (
        _any_truthy_flag(event.get("self_report"), outcome.get("self_report"))
        or event.get("trust_tier") == "L1_flashcard"
        or outcome.get("trust_tier") == "L1_flashcard"
        or event.get("grading_tier") == "self_report"
        or outcome.get("grading_tier") == "self_report"
    )

    resolved_passed: bool | float = False
    if passed is not None:
        coerced_explicit = _coerce_passed_value(passed)
        resolved_passed = coerced_explicit if coerced_explicit is not None else False
    else:
        for candidate in (
            outcome.get("correct"),
            event.get("passed"),
            event.get("is_correct"),
            event.get("correct"),
            event.get("result"),
            outcome.get("result"),
        ):
            coerced = _coerce_passed_value(candidate)
            if coerced is not None:
                resolved_passed = coerced
                break

    resolved_angle = str(
        event.get("angle") or outcome.get("angle") or angle or "canonical"
    )
    after_direct = _first_present_bool(
        event.get("after_direct_explanation"),
        outcome.get("after_direct_explanation"),
        default=False,
    )
    hint_level = max(
        _coerce_nonneg_int(event.get("hint_level_used")),
        _coerce_nonneg_int(outcome.get("hint_level_used")),
        _coerce_nonneg_int(event.get("hints_used")),
        _coerce_nonneg_int(outcome.get("hints_used")),
    )
    revealed = _any_truthy_flag(
        event.get("answer_revealed"),
        outcome.get("answer_revealed"),
    )
    scaffold_assisted = _any_truthy_flag(
        event.get("assisted"),
        outcome.get("assisted"),
        event.get("scaffold_assisted"),
        outcome.get("scaffold_assisted"),
        event.get("sub_scaffold_answered"),
        outcome.get("sub_scaffold_answered"),
    )
    worked_example_ref = _any_truthy_flag(
        event.get("worked_example_referenced"),
        outcome.get("worked_example_referenced"),
        event.get("after_worked_example"),
        outcome.get("after_worked_example"),
        event.get("worked_example_revealed"),
        outcome.get("worked_example_revealed"),
    )
    parallel_unseen = _coerce_optional_bool(
        event.get("parallel_unseen")
        if event.get("parallel_unseen") is not None
        else (
            outcome.get("parallel_unseen")
            if outcome.get("parallel_unseen") is not None
            else (
                event.get("unseen")
                if event.get("unseen") is not None
                else outcome.get("unseen")
            )
        )
    )

    if is_l1_self_report:
        return VerificationAttempt(
            passed=resolved_passed,
            independent=False,
            unprompted_recall=False,
            after_direct_explanation=after_direct,
            angle=resolved_angle,
            hint_level_used=hint_level,
            scaffold_assisted=True,
            worked_example_referenced=worked_example_ref,
            parallel_unseen=parallel_unseen,
        )

    explicitly_assisted = hint_level > 0 or revealed or scaffold_assisted or worked_example_ref
    raw_independent = _first_present_bool(
        event.get("independent"),
        outcome.get("independent"),
        default=not explicitly_assisted,
    )
    raw_unprompted = _first_present_bool(
        event.get("unprompted_recall"),
        outcome.get("unprompted_recall"),
        default=not explicitly_assisted,
    )
    independent = False if explicitly_assisted else raw_independent
    unprompted = False if explicitly_assisted else (raw_unprompted and independent)
    return VerificationAttempt(
        passed=resolved_passed,
        independent=independent,
        unprompted_recall=unprompted,
        after_direct_explanation=after_direct,
        angle=resolved_angle,
        hint_level_used=hint_level,
        scaffold_assisted=scaffold_assisted or revealed,
        worked_example_referenced=worked_example_ref,
        parallel_unseen=parallel_unseen,
    )


@dataclass(frozen=True)
class DualVerificationDecision:
    """Outcome of M8-A dual independent verification & different-angle re-test."""

    eligible_for_promotion: bool
    score: float
    independent_pass_count: int
    unprompted_recall_pass_count: int
    requires_different_angle_retest: bool
    different_angle_passed: bool
    reason: str


def _is_passing_outcome(passed: bool | float) -> bool:
    if isinstance(passed, bool):
        return passed
    val = float(passed)
    return math.isfinite(val) and val >= 0.9


def _normalize_angle(angle: str) -> str:
    return " ".join(str(angle or "").strip().casefold().split()) or "canonical"


def needs_different_angle_retest(
    attempts: Sequence[VerificationAttempt],
    *,
    direct_explanation_given: bool = False,
    explained_angle: str = "canonical",
) -> bool:
    """Return True when a direct explanation requires a passing unprompted re-test from a new angle."""
    after_indices = [i for i, a in enumerate(attempts) if a.after_direct_explanation]
    had_direct = bool(direct_explanation_given) or bool(after_indices)
    if not had_direct:
        return False

    base_angle = _normalize_angle(explained_angle)
    relevant_attempts = attempts[after_indices[0] :] if after_indices else attempts
    for attempt in relevant_attempts:
        eff_ind = _effective_independent(attempt)
        if (
            eff_ind
            and attempt.unprompted_recall
            and _is_passing_outcome(attempt.passed)
            and _normalize_angle(attempt.angle) != base_angle
        ):
            return False
    return True


def evaluate_dual_verification(
    attempts: Sequence[VerificationAttempt],
    *,
    direct_explanation_given: bool = False,
    explained_angle: str = "canonical",
    threshold: float = DUAL_VERIFICATION_PASS_THRESHOLD,
    min_independent: int = MIN_INDEPENDENT_VERIFICATIONS,
    min_unprompted: int = MIN_UNPROMPTED_RECALL_VERIFICATIONS,
) -> DualVerificationDecision:
    """Evaluate M8-A dual independent verification discipline for mastery promotion.

    Enforces:
    1. Hinted/assisted attempts (``independent=False`` or any hint/scaffold/worked-example aid)
       earn zero promotion credit.
    2. Promotion requires ``>= min_independent`` passing independent verifications.
    3. Promotion requires ``>= min_unprompted`` passing unprompted recall checks.
    4. When a direct explanation was delivered, an unprompted passing re-test from
       a different angle than ``explained_angle`` is mandatory before promotion.
    """
    independent_attempts = [a for a in attempts if _effective_independent(a)]
    score = compute_mastery([a.passed for a in independent_attempts])
    independent_pass_count = sum(
        1 for a in independent_attempts if _is_passing_outcome(a.passed)
    )
    unprompted_recall_pass_count = sum(
        1 for a in independent_attempts if a.unprompted_recall and _is_passing_outcome(a.passed)
    )
    had_direct = bool(direct_explanation_given) or any(
        a.after_direct_explanation for a in attempts
    )
    retest_needed = needs_different_angle_retest(
        attempts,
        direct_explanation_given=direct_explanation_given,
        explained_angle=explained_angle,
    )
    different_angle_passed = had_direct and not retest_needed

    if independent_pass_count < min_independent:
        return DualVerificationDecision(
            eligible_for_promotion=False,
            score=min(score, DUAL_VERIFICATION_PASS_THRESHOLD),
            independent_pass_count=independent_pass_count,
            unprompted_recall_pass_count=unprompted_recall_pass_count,
            requires_different_angle_retest=retest_needed,
            different_angle_passed=different_angle_passed,
            reason="insufficient_independent_verifications",
        )
    if unprompted_recall_pass_count < min_unprompted:
        return DualVerificationDecision(
            eligible_for_promotion=False,
            score=min(score, DUAL_VERIFICATION_PASS_THRESHOLD),
            independent_pass_count=independent_pass_count,
            unprompted_recall_pass_count=unprompted_recall_pass_count,
            requires_different_angle_retest=retest_needed,
            different_angle_passed=different_angle_passed,
            reason="missing_unprompted_recall",
        )
    if retest_needed:
        return DualVerificationDecision(
            eligible_for_promotion=False,
            score=min(score, DUAL_VERIFICATION_PASS_THRESHOLD),
            independent_pass_count=independent_pass_count,
            unprompted_recall_pass_count=unprompted_recall_pass_count,
            requires_different_angle_retest=True,
            different_angle_passed=False,
            reason="requires_different_angle_retest",
        )
    if score + 1e-9 < threshold:
        return DualVerificationDecision(
            eligible_for_promotion=False,
            score=score,
            independent_pass_count=independent_pass_count,
            unprompted_recall_pass_count=unprompted_recall_pass_count,
            requires_different_angle_retest=False,
            different_angle_passed=different_angle_passed,
            reason="score_below_threshold",
        )
    return DualVerificationDecision(
        eligible_for_promotion=True,
        score=round(score, 6),
        independent_pass_count=independent_pass_count,
        unprompted_recall_pass_count=unprompted_recall_pass_count,
        requires_different_angle_retest=False,
        different_angle_passed=different_angle_passed,
        reason="verified",
    )


def classify_zpd_attempt(
    attempt: VerificationAttempt | Mapping[str, Any],
) -> ZpdAttemptKind:
    """Classify one attempt into ``independent_pass`` / ``assisted_pass`` / fail tracks.

    An attempt qualifies as ``independent_pass`` only when it passes without
    hints, scaffolding, worked-example aid, or prompted recall.
    """
    norm = _normalize_verification_attempt(attempt)
    passed = _is_passing_outcome(norm.passed)
    is_clean_independent = norm.independent and norm.unprompted_recall
    if is_clean_independent:
        return "independent_pass" if passed else "independent_fail"
    return "assisted_pass" if passed else "assisted_fail"


@dataclass(frozen=True)
class ZpdDualTrackSummary:
    """Honest ZPD dual-track mastery state separating assisted vs independent passes."""

    track: ZpdMasteryTrack
    assisted_mastery_score: float
    independent_mastery_score: float
    effective_mastery_score: float
    independent_mastery_unlocked: bool
    assisted_pass_count: int
    assisted_fail_count: int
    independent_pass_count: int
    independent_fail_count: int
    parallel_unseen_independent_pass_count: int
    consecutive_assisted_passes: int
    consecutive_independent_passes: int
    recent_independent_lapse: bool
    confidence_feedback_zh: str
    confidence_feedback_en: str
    next_verification_action: NextVerificationAction
    next_verification_signal_zh: str
    next_verification_signal_en: str
    dual_verification: DualVerificationDecision


def evaluate_zpd_dual_track(
    attempts: Sequence[VerificationAttempt | Mapping[str, Any]],
    *,
    direct_explanation_given: bool = False,
    explained_angle: str = "canonical",
    threshold: float = DUAL_VERIFICATION_PASS_THRESHOLD,
    min_independent: int = MIN_INDEPENDENT_VERIFICATIONS,
    min_unprompted: int = MIN_UNPROMPTED_RECALL_VERIFICATIONS,
    require_explicit_parallel_unseen: bool = False,
) -> ZpdDualTrackSummary:
    """Compute honest ZPD dual-track mastery from chronological verification attempts.

    Invariants:
    1. ``assisted_pass`` advances assisted progress & confidence feedback, but is
       strictly capped at ``ZPD_ASSISTED_SCORE_CAP`` (< ``DUAL_VERIFICATION_PASS_THRESHOLD``)
       and NEVER unlocks ``independent_mastery_unlocked``.
    2. ``independent_mastery_score`` is derived strictly from non-assisted attempts.
    3. Re-answering the exact same problem verbatim (``parallel_unseen=False``)
       after assisted practice cannot alone unlock independent mastery.
    4. A trailing independent failure (``recent_independent_lapse=True``) revokes
       independent mastery unlock until remediation + clean independent verification.
    5. Legacy attempts lacking assistance/parallel fields degrade smoothly without
       breaking existing mastery progression semantics.
    """
    normalized = [_normalize_verification_attempt(a) for a in attempts]
    dual_decision = evaluate_dual_verification(
        normalized,
        direct_explanation_given=direct_explanation_given,
        explained_angle=explained_angle,
        threshold=threshold,
        min_independent=min_independent,
        min_unprompted=min_unprompted,
    )

    if not normalized:
        return ZpdDualTrackSummary(
            track="unseen",
            assisted_mastery_score=0.0,
            independent_mastery_score=0.0,
            effective_mastery_score=0.0,
            independent_mastery_unlocked=False,
            assisted_pass_count=0,
            assisted_fail_count=0,
            independent_pass_count=0,
            independent_fail_count=0,
            parallel_unseen_independent_pass_count=0,
            consecutive_assisted_passes=0,
            consecutive_independent_passes=0,
            recent_independent_lapse=False,
            confidence_feedback_zh="尚未开始该考点的作答，先从直观例题与分步引导起步即可。",
            confidence_feedback_en="No attempts recorded yet; start with a worked example and guided steps.",
            next_verification_action="start_guided_scaffold",
            next_verification_signal_zh="完成分步引导后，再做 1 道无提示平行新题检验独立掌握。",
            next_verification_signal_en="Finish the guided step practice, then verify with an unassisted parallel problem.",
            dual_verification=dual_decision,
        )

    kinds = [classify_zpd_attempt(a) for a in normalized]
    assisted_pass_count = sum(1 for k in kinds if k == "assisted_pass")
    assisted_fail_count = sum(1 for k in kinds if k == "assisted_fail")
    independent_pass_count = sum(1 for k in kinds if k == "independent_pass")
    independent_fail_count = sum(1 for k in kinds if k == "independent_fail")

    independent_passing_attempts = [
        a for a, k in zip(normalized, kinds, strict=True) if k == "independent_pass"
    ]
    parallel_unseen_pass_count = sum(
        1 for a in independent_passing_attempts if a.parallel_unseen is True
    )

    non_mastered_cap = min(ZPD_ASSISTED_SCORE_CAP, max(0.0, threshold - 0.05))

    # Assisted track score reflects real progress inside the learner's ZPD,
    # strictly capped below independent mastery threshold.
    assisted_raw = compute_mastery([a.passed for a in normalized])
    assisted_score = round(min(assisted_raw, non_mastered_cap), 4)

    # Independent track score uses ONLY clean unassisted, unprompted attempts
    # (consistent with classify_zpd_attempt so prompted-only attempts never inflate it).
    clean_independent_attempts = [
        a for a in normalized if a.independent and a.unprompted_recall
    ]
    independent_score = round(
        compute_mastery([a.passed for a in clean_independent_attempts]), 4
    )

    # Trailing streaks
    consecutive_assisted = 0
    for k in reversed(kinds):
        if k == "assisted_pass":
            consecutive_assisted += 1
        else:
            break

    consecutive_independent = 0
    for k in reversed(kinds):
        if k == "independent_pass":
            consecutive_independent += 1
        else:
            break

    # Detect whether the most recent independent attempt failed.
    latest_independent_kind: ZpdAttemptKind | None = None
    for k in reversed(kinds):
        if k in {"independent_pass", "independent_fail"}:
            latest_independent_kind = k
            break
    recent_independent_lapse = latest_independent_kind == "independent_fail"

    # Parallel unseen honesty check:
    # - If require_explicit_parallel_unseen=True, require >=1 parallel_unseen=True pass.
    # - Otherwise, legacy records (parallel_unseen=None) degrade smoothly, while
    #   histories whose ONLY independent passes are explicitly non-parallel repeats
    #   (parallel_unseen=False) still require a genuinely parallel unseen check.
    explicit_same_problem_only = (
        parallel_unseen_pass_count == 0
        and bool(independent_passing_attempts)
        and all(a.parallel_unseen is False for a in independent_passing_attempts)
    )
    missing_required_parallel = (
        require_explicit_parallel_unseen and parallel_unseen_pass_count < 1
    ) or explicit_same_problem_only

    independent_unlocked = (
        dual_decision.eligible_for_promotion
        and independent_pass_count >= min_independent
        and independent_score + 1e-9 >= threshold
        and not recent_independent_lapse
        and not missing_required_parallel
    )

    if independent_unlocked:
        track: ZpdMasteryTrack = "independent_mastered"
        effective_score = round(independent_score, 4)
        next_action: NextVerificationAction = "maintain_spaced_review"
        fb_zh = (
            f"已连续 {max(1, consecutive_independent)} 次无提示独立做对，"
            "你已经稳定具备独立迁移解题能力。"
        )
        fb_en = (
            f"Solved {max(1, consecutive_independent)} unassisted check(s) in a row; "
            "independent mastery is solidly verified."
        )
        sig_zh = "已达成独立掌握，后续按间隔复习节奏轻量回顾即可保持稳固。"
        sig_en = "Independent mastery verified; maintain retention with lightweight spaced reviews."
    elif recent_independent_lapse:
        track = "independent_emerging" if independent_pass_count > 0 else "scaffolding_needed"
        if independent_pass_count > 0:
            effective_score = round(min(independent_score, non_mastered_cap), 4)
        else:
            effective_score = round(
                min(assisted_score * 0.75, ZPD_LAPSE_SCORE_CAP), 4
            )
        next_action = "remediate_after_independent_lapse"
        if assisted_pass_count > 0:
            fb_zh = (
                "有提示时你能顺畅推进，但去掉提示后在关键步骤出现回落，"
                "说明思路接近稳固、只差独立起手这一步。"
            )
            fb_en = (
                "Guided steps went smoothly, while the unassisted check slipped—you are close "
                "and mainly need to lock in the independent opening step."
            )
        else:
            fb_zh = "这次无提示独立检验出现失误，已回退到定向补漏，先把卡点理顺再复测。"
            fb_en = "The unassisted check missed a key step; review the snag briefly and retry independently."
        sig_zh = "先针对刚才卡住的环节做 1 步定向复盘，随后重做 1 道无提示平行新题。"
        sig_en = "Review the missed step once, then retry a fresh unassisted parallel problem."
    elif dual_decision.requires_different_angle_retest and independent_pass_count >= min_independent:
        track = "independent_emerging"
        effective_score = round(min(max(independent_score, assisted_score), non_mastered_cap), 4)
        next_action = "verify_different_angle"
        fb_zh = "你已经能按原角度独立做对，下一步只需换一个设问角度确认真正迁移。"
        fb_en = "You solved the standard angle independently; verify transfer from a fresh angle next."
        sig_zh = "再完成 1 道不同角度的无提示新题即可正式解锁独立掌握。"
        sig_en = "Complete 1 unassisted problem from a different angle to unlock independent mastery."
    elif independent_pass_count > 0:
        track = "independent_emerging"
        effective_score = round(min(max(independent_score, assisted_score), non_mastered_cap), 4)
        next_action = "verify_independent_parallel"
        remaining = max(1, min_independent - independent_pass_count)
        if missing_required_parallel:
            fb_zh = "原题已经能独立完成，但还需要用一道全新的平行题确认不是照搬记忆。"
            fb_en = "You solved the original item without hints; now confirm on a fresh parallel item."
            sig_zh = "请完成 1 道无提示平行新题，通过后即可封顶独立掌握。"
            sig_en = "Solve 1 unseen parallel problem with zero hints to unlock independent mastery."
        else:
            fb_zh = (
                f"已经完成 {independent_pass_count} 次无提示独立过关，独立解题能力正在成形。"
            )
            fb_en = (
                f"Completed {independent_pass_count} unassisted pass(es); "
                "independent mastery is emerging steadily."
            )
            sig_zh = f"再无提示独立做对 {remaining} 道平行新题，即可解锁独立掌握。"
            sig_en = f"Pass {remaining} more unassisted parallel problem(s) to unlock independent mastery."
    elif assisted_pass_count > 0:
        track = "assisted_progress"
        effective_score = assisted_score
        next_action = "verify_independent_parallel"
        fb_zh = (
            f"在提示或分步引导下已做对 {assisted_pass_count} 次，说明这一考点正处在你的可突破区间内。"
        )
        fb_en = (
            f"Completed {assisted_pass_count} guided pass(es) with hints—this concept is right "
            "inside your growth zone."
        )
        sig_zh = "受助过关暂不封顶独立掌握；接下来独立完成无提示平行新题即可正式晋级。"
        sig_en = (
            "Guided passes build momentum without inflating independent mastery; "
            "solve an unassisted parallel problem next to promote."
        )
    else:
        track = "scaffolding_needed"
        effective_score = assisted_score
        next_action = "continue_scaffold_step"
        fb_zh = "目前在引导下仍有卡壳，先放慢一步拆解核心条件与起手思路。"
        fb_en = "Still hitting snags even with guidance; slow down and unpack the core condition step by step."
        sig_zh = "先跟着分步引导完成当前拆解，稳定后再尝试无提示平行新题。"
        sig_en = "Work through the guided breakdown first, then move to an unassisted parallel check."

    return ZpdDualTrackSummary(
        track=track,
        assisted_mastery_score=assisted_score,
        independent_mastery_score=independent_score,
        effective_mastery_score=effective_score,
        independent_mastery_unlocked=independent_unlocked,
        assisted_pass_count=assisted_pass_count,
        assisted_fail_count=assisted_fail_count,
        independent_pass_count=independent_pass_count,
        independent_fail_count=independent_fail_count,
        parallel_unseen_independent_pass_count=parallel_unseen_pass_count,
        consecutive_assisted_passes=consecutive_assisted,
        consecutive_independent_passes=consecutive_independent,
        recent_independent_lapse=recent_independent_lapse,
        confidence_feedback_zh=fb_zh,
        confidence_feedback_en=fb_en,
        next_verification_action=next_action,
        next_verification_signal_zh=sig_zh,
        next_verification_signal_en=sig_en,
        dual_verification=dual_decision,
    )


def _check_detour_eligibility(
    progress: LearningProgress,
    target_kc_id: str,
    *,
    parent_kp_id: str = "",
    enforce_backward_only: bool = True,
) -> tuple[bool, str]:
    """Check whether *target_kc_id* is eligible for prerequisite detour.

    Returns ``(False, "folded_tier_blocked")``, ``(False, "forward_target_blocked")``,
    or ``(True, "")``.
    """
    from collections import deque

    from deeptutor.learning.policy import (
        is_kp_folded,
        is_kp_kaoyan_pruned,
        resolve_active_objective,
    )

    target_id = str(target_kc_id or "").strip()
    if not target_id:
        return False, "forward_target_blocked"

    if is_kp_folded(progress, target_id) or is_kp_kaoyan_pruned(progress, target_id):
        return False, "folded_tier_blocked"

    parent_raw = str(parent_kp_id or "").strip()
    if not enforce_backward_only or not parent_raw:
        return True, ""

    parent_kp, _, _ = resolve_active_objective(progress, parent_raw)
    parent_kc_id = (parent_kp.atlas_kc_id or parent_kp.id) if parent_kp is not None else parent_raw
    if parent_kc_id.startswith("detour:"):
        parts = parent_kc_id.split(":", 2)
        if len(parts) == 3 and parts[2]:
            parent_kc_id = parts[2]

    if target_id == parent_raw or target_id == parent_kc_id:
        return False, "forward_target_blocked"

    prereqs_by_id: dict[str, set[str]] = {}
    pos_by_id: dict[str, tuple[int, int]] = {}
    for mod in sorted(progress.modules, key=lambda m: m.order):
        for idx, kp in enumerate(mod.knowledge_points):
            ids = [kp.id]
            if kp.atlas_kc_id and kp.atlas_kc_id != kp.id:
                ids.append(kp.atlas_kc_id)
            p_set = set(kp.prerequisite_ids or ()) | set(kp.atlas_prerequisite_ids or ())
            for kid in ids:
                pos_by_id[kid] = (int(mod.order), idx)
                prereqs_by_id.setdefault(kid, set()).update(p_set)

    reg = None
    try:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        reg = get_atlas_registry()
    except Exception:
        reg = None

    def _ancestors(start: str) -> set[str]:
        visited: set[str] = set()
        queue: deque[str] = deque([start])
        hops = 0
        while queue and hops < 256:
            cur = queue.popleft()
            hops += 1
            preds = set(prereqs_by_id.get(cur, ()))
            if reg is not None:
                try:
                    lookup = getattr(reg, "get_kc_or_alias", reg.get_kc)
                    kc_spec = lookup(cur)
                    preds.update(getattr(kc_spec, "prerequisite_ids", ()) or ())
                except Exception:
                    pass
            for pred in preds:
                if pred and pred != start and pred not in visited:
                    visited.add(pred)
                    queue.append(pred)
        return visited

    target_canon = target_id
    if reg is not None:
        try:
            lookup = getattr(reg, "get_kc_or_alias", reg.get_kc)
            target_canon = str(getattr(lookup(target_id), "atlas_kc_id", target_id) or target_id)
        except Exception:
            target_canon = target_id

    if target_canon != target_id and (
        is_kp_folded(progress, target_canon) or is_kp_kaoyan_pruned(progress, target_canon)
    ):
        return False, "folded_tier_blocked"

    target_ancestors = _ancestors(target_id)
    if parent_raw in target_ancestors or parent_kc_id in target_ancestors:
        return False, "forward_target_blocked"

    parent_ancestors = _ancestors(parent_kc_id) | _ancestors(parent_raw)
    if target_id in parent_ancestors or target_canon in parent_ancestors:
        return True, ""

    parent_pos = pos_by_id.get(parent_raw) or pos_by_id.get(parent_kc_id)
    target_pos = pos_by_id.get(target_id)
    if parent_pos is not None and target_pos is not None:
        if target_pos >= parent_pos:
            return False, "forward_target_blocked"
        return True, ""

    if reg is not None:
        try:
            lookup = getattr(reg, "get_kc_or_alias", reg.get_kc)
            p_spec = lookup(parent_kc_id)
            t_spec = lookup(target_id)
        except Exception:
            p_spec = None
            t_spec = None
        if p_spec is not None and t_spec is not None:
            p_subj = str(getattr(p_spec, "subject_id", "") or "")
            t_subj = str(getattr(t_spec, "subject_id", "") or "")
            p_canon = str(getattr(p_spec, "atlas_kc_id", parent_kc_id) or parent_kc_id)
            t_canon = str(getattr(t_spec, "atlas_kc_id", target_id) or target_id)
            if (
                p_subj
                and t_subj
                and p_subj != t_subj
                and target_id not in parent_ancestors
                and t_canon not in parent_ancestors
            ):
                return False, "forward_target_blocked"
            band_rank = {"junior_high": 1, "high_school": 2, "university": 3}
            p_band = band_rank.get(str(getattr(p_spec, "grade_band", "") or ""), 0)
            t_band = band_rank.get(str(getattr(t_spec, "grade_band", "") or ""), 0)
            if p_band and t_band and t_band > p_band:
                return False, "forward_target_blocked"
            if p_subj == t_subj and p_subj:
                p_sem = int(getattr(p_spec, "semester_order", 1) or 1)
                t_sem = int(getattr(t_spec, "semester_order", 1) or 1)
                if t_sem > p_sem:
                    return False, "forward_target_blocked"
                if t_sem == p_sem:
                    subj_kcs = [
                        kc.atlas_kc_id for kc in reg.iter_subject_kcs(p_spec.subject_id)
                    ]
                    if p_canon in subj_kcs and t_canon in subj_kcs:
                        if subj_kcs.index(t_canon) >= subj_kcs.index(p_canon):
                            return False, "forward_target_blocked"

    return True, ""


__all__ = [
    "DUAL_VERIFICATION_PASS_THRESHOLD",
    "DualVerificationDecision",
    "MIN_INDEPENDENT_VERIFICATIONS",
    "MIN_UNPROMPTED_RECALL_VERIFICATIONS",
    "NextVerificationAction",
    "VerificationAttempt",
    "ZPD_ASSISTED_SCORE_CAP",
    "ZPD_LAPSE_SCORE_CAP",
    "ZpdAttemptKind",
    "ZpdDualTrackSummary",
    "ZpdMasteryTrack",
    "_check_detour_eligibility",
    "classify_zpd_attempt",
    "compute_mastery",
    "evaluate_dual_verification",
    "evaluate_zpd_dual_track",
    "needs_different_angle_retest",
    "verification_attempt_from_event",
]
