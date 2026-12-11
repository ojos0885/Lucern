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
from typing import TYPE_CHECKING, Any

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


def compute_mastery(correctness: list[bool | float]) -> float:
    """Return a 0..1 mastery score from a knowledge point's attempt outcomes.

    Args:
        correctness: per-attempt correctness or bounded partial credit, chronologically.
    """
    if not correctness:
        return 0.0
    recent = correctness[-len(_RECENCY_WEIGHTS) :]
    weights = _RECENCY_WEIGHTS[-len(recent) :]
    score = sum(
        w * max(0.0, min(1.0, float(c))) for c, w in zip(recent, weights, strict=True)
    ) / sum(weights)
    return min(score, _CONFIDENCE_CAP.get(len(recent), 1.0))


@dataclass(frozen=True)
class VerificationAttempt:
    """One recorded verification attempt for M8-A dual-verification gating."""

    passed: bool | float
    independent: bool = True
    unprompted_recall: bool = True
    after_direct_explanation: bool = False
    angle: str = "canonical"


def verification_attempt_from_event(
    event: Mapping[str, Any],
    *,
    passed: bool | float | None = None,
    angle: str = "canonical",
) -> VerificationAttempt:
    """Construct a VerificationAttempt from a practice review event.

    Asymmetric Cognitive Trust Firewall: any event marked ``self_report=True``,
    ``trust_tier == "L1_flashcard"``, or ``grading_tier == "self_report"`` is
    strictly forced to ``independent=False, unprompted_recall=False`` so it
    never earns promotion credit toward L2 mastery or Boss unlock.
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
        bool(event.get("self_report"))
        or bool(outcome.get("self_report"))
        or event.get("trust_tier") == "L1_flashcard"
        or outcome.get("trust_tier") == "L1_flashcard"
        or event.get("grading_tier") == "self_report"
        or outcome.get("grading_tier") == "self_report"
    )

    if passed is not None:
        resolved_passed: bool | float = passed
    elif isinstance(outcome.get("correct"), bool):
        resolved_passed = bool(outcome["correct"])
    elif isinstance(outcome.get("correct"), (int, float)):
        resolved_passed = float(outcome["correct"])
    elif event.get("passed") is not None:
        raw_p = event["passed"]
        resolved_passed = bool(raw_p) if isinstance(raw_p, bool) else float(raw_p)
    else:
        resolved_passed = False

    resolved_angle = str(
        event.get("angle") or outcome.get("angle") or angle or "canonical"
    )
    after_direct = bool(
        event.get("after_direct_explanation", outcome.get("after_direct_explanation", False))
    )

    if is_l1_self_report:
        return VerificationAttempt(
            passed=resolved_passed,
            independent=False,
            unprompted_recall=False,
            after_direct_explanation=after_direct,
            angle=resolved_angle,
        )

    hint_used = int(event.get("hint_level_used") or outcome.get("hint_level_used") or 0) > 0
    revealed = bool(event.get("answer_revealed") or outcome.get("answer_revealed"))
    independent = bool(event.get("independent", outcome.get("independent", not (hint_used or revealed))))
    unprompted = bool(
        event.get("unprompted_recall", outcome.get("unprompted_recall", not (hint_used or revealed)))
    )
    return VerificationAttempt(
        passed=resolved_passed,
        independent=independent,
        unprompted_recall=unprompted,
        after_direct_explanation=after_direct,
        angle=resolved_angle,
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
    return float(passed) >= 0.9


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
        if (
            attempt.independent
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
    1. Hinted/assisted attempts (``independent=False``) earn zero promotion credit.
    2. Promotion requires ``>= min_independent`` passing independent verifications.
    3. Promotion requires ``>= min_unprompted`` passing unprompted recall checks.
    4. When a direct explanation was delivered, an unprompted passing re-test from
       a different angle than ``explained_angle`` is mandatory before promotion.
    """
    independent_attempts = [a for a in attempts if a.independent]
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
    if score < threshold:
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
        score=score,
        independent_pass_count=independent_pass_count,
        unprompted_recall_pass_count=unprompted_recall_pass_count,
        requires_different_angle_retest=False,
        different_angle_passed=different_angle_passed,
        reason="verified",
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
    "VerificationAttempt",
    "_check_detour_eligibility",
    "compute_mastery",
    "evaluate_dual_verification",
    "needs_different_angle_retest",
    "verification_attempt_from_event",
]
