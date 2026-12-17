from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import lru_cache
import math
import os
import time
from typing import Protocol

from deeptutor.learning.models import (
    KnowledgeType,
    LearningEvidence,
    LearningProgress,
    RepetitionState,
    ReviewTask,
)

# Protocol version tag stored on second-precision review logs for future FSRS-7 dual-track evaluation.
ACTIVE_SCHEDULER_VERSION = "fsrs-6"

INTERVAL_SEQUENCES: dict[KnowledgeType, list[int]] = {
    KnowledgeType.MEMORY: [0, 1, 3, 7, 14, 30, 60],
    KnowledgeType.CONCEPT: [3, 7, 14, 30],
    KnowledgeType.PROCEDURE: [3, 7, 14],
    KnowledgeType.DESIGN: [14, 28],
}


def _normalize_interval_sequences(
    interval_sequences: Mapping[KnowledgeType, Sequence[float]] | None,
) -> dict[KnowledgeType, list[float]]:
    """Merge custom per-round intervals over the default sequences.

    A strategy must cover every knowledge type (model validation enforces it);
    the fallback per type is defensive so a hand-built scheduler can never hit
    a ``KeyError`` mid-schedule.
    """
    sequences: dict[KnowledgeType, list[float]] = {
        kt: [float(days) for days in rounds] for kt, rounds in INTERVAL_SEQUENCES.items()
    }
    if interval_sequences:
        for kt, rounds in interval_sequences.items():
            sequences[KnowledgeType(kt)] = [float(days) for days in rounds]
    return sequences


_TYPE_PRIORITY: dict[KnowledgeType, int] = {
    KnowledgeType.MEMORY: 2,
    KnowledgeType.CONCEPT: 3,
    KnowledgeType.PROCEDURE: 4,
    KnowledgeType.DESIGN: 5,
}

_TYPE_DIFFICULTY: dict[KnowledgeType, float] = {
    KnowledgeType.MEMORY: 0.3,
    KnowledgeType.CONCEPT: 0.4,
    KnowledgeType.PROCEDURE: 0.5,
    KnowledgeType.DESIGN: 0.6,
}

DEFAULT_DESIRED_RETENTION = 0.9
MIN_DESIRED_RETENTION = 0.7
MAX_DESIRED_RETENTION = 0.99
_MIN_STABILITY_DAYS = 0.5
_FAIL_QUALITY = 0.5
_EPS = 1e-6
# Short-interval practice is not another durable retrieval (#1541). The
# threshold uses a fixed baseline interval, not the learner's configurable
# recall target, so changing that target cannot alter replayed transitions.
_SAME_SESSION_DAYS = 0.25
_EVIDENCE_SOURCE_LABELS = {
    "deep_question": "Question Bank",
    "immersive_reading": "Reading",
    "book": "Book",
    "partner_chat": "Study Partner",
    "import": "Imported",
}


def validate_desired_retention(value: float) -> float:
    desired = float(value)
    if not math.isfinite(desired) or not MIN_DESIRED_RETENTION <= desired <= MAX_DESIRED_RETENTION:
        raise ValueError(
            f"desired_retention must be between {MIN_DESIRED_RETENTION} and {MAX_DESIRED_RETENTION}"
        )
    return desired


class RetentionScheduler(Protocol):
    """Pluggable retention model. The default baseline is exponential forgetting
    with type-specific cold-start priors — not a calibrated FSRS fit.
    """

    def get_initial_state(
        self,
        knowledge_type: KnowledgeType,
        *,
        now: float | None = None,
        desired_retention: float | None = None,
    ) -> RepetitionState: ...

    def schedule_review(
        self,
        state: RepetitionState,
        knowledge_type: KnowledgeType,
        evidence: LearningEvidence,
        *,
        now: float | None = None,
    ) -> RepetitionState: ...

    def retrievability(self, state: RepetitionState, *, now: float | None = None) -> float: ...

    def forgetting_risk(
        self,
        state: RepetitionState,
        progress: LearningProgress,
        kp_id: str,
        *,
        now: float | None = None,
    ) -> float: ...

    def build_review_queue(
        self, progress: LearningProgress, *, now: float | None = None
    ) -> list[ReviewTask]: ...

    def replay(
        self,
        knowledge_type: KnowledgeType,
        evidence: list[LearningEvidence],
        *,
        now: float | None = None,
        desired_retention: float | None = None,
        initial_state: RepetitionState | None = None,
    ) -> RepetitionState: ...


def _error_kp_ids(progress: LearningProgress) -> set[str]:
    return {
        rec.knowledge_point_id
        for rec in progress.error_records
        if rec.status in ("active", "retrying")
    }


def review_sort_key(task: ReviewTask, *, now: float) -> tuple[float, float, int]:
    """Higher forgetting risk, then more overdue, then lower type/error priority."""
    overdue = max(0.0, now - task.due_at)
    return (-task.forgetting_risk, -overdue, task.priority)


def _effective_anchor(
    last_review_at: float | None, effective_anchor_at: float | None
) -> float | None:
    """Return the effective memory anchor timestamp for FIRe-adjusted states."""
    if last_review_at is not None and effective_anchor_at is not None:
        return max(float(last_review_at), float(effective_anchor_at))
    if effective_anchor_at is not None:
        return float(effective_anchor_at)
    if last_review_at is not None:
        return float(last_review_at)
    return None


class SpacedRepetitionScheduler:
    def __init__(
        self,
        *,
        desired_retention: float = DEFAULT_DESIRED_RETENTION,
        interval_sequences: Mapping[KnowledgeType, Sequence[float]] | None = None,
    ) -> None:
        # When True, intervals are in seconds instead of days (for testing)
        self.DEBUG_MODE: bool = os.environ.get("LEARNING_DEBUG", "").lower() in ("1", "true", "yes")
        self.desired_retention = validate_desired_retention(desired_retention)
        # Per-round intervals for each knowledge type. Defaults to the fixed
        # baseline; a bound review strategy supplies its own snapshot.
        self._interval_sequences = _normalize_interval_sequences(interval_sequences)

    @property
    def interval_sequences(self) -> dict[KnowledgeType, list[float]]:
        """The per-round interval sequences this scheduler schedules with."""
        return {kt: list(rounds) for kt, rounds in self._interval_sequences.items()}

    def _rounds(self, knowledge_type: KnowledgeType) -> list[float]:
        return self._interval_sequences[knowledge_type]

    def _uses_custom_intervals(self, knowledge_type: KnowledgeType) -> bool:
        return self._rounds(knowledge_type) != [
            float(days) for days in INTERVAL_SEQUENCES[knowledge_type]
        ]

    def _seconds_per_unit(self) -> float:
        return 1.0 if self.DEBUG_MODE else 86400.0

    @staticmethod
    def _stability_from_interval(interval_days: float, desired_retention: float) -> float:
        retention = min(max(desired_retention, _EPS), 1.0 - _EPS)
        if interval_days <= 0:
            return _MIN_STABILITY_DAYS
        return max(_MIN_STABILITY_DAYS, interval_days / -math.log(retention))

    @staticmethod
    def _interval_from_stability(stability: float, desired_retention: float) -> float:
        retention = min(max(desired_retention, _EPS), 1.0 - _EPS)
        return max(_EPS, max(stability, _EPS) * -math.log(retention))

    def _scheduled_interval_days(
        self, state: RepetitionState, knowledge_type: KnowledgeType
    ) -> float:
        rounds = self._rounds(knowledge_type)
        if state.review_count == 0 and rounds[0] == 0:
            return 0.0
        interval_days = self._interval_from_stability(state.stability, state.desired_retention)
        if self._uses_custom_intervals(knowledge_type):
            configured = float(rounds[min(state.review_count, len(rounds) - 1)])
            target = self._interval_from_stability(
                self._stability_from_interval(configured, DEFAULT_DESIRED_RETENTION),
                state.desired_retention,
            )
            if not state.scheduled_after_failure:
                return target
            interval_days = min(interval_days, target)
        if state.scheduled_after_failure:
            interval_days = min(
                interval_days,
                max(interval_days * 0.5, _MIN_STABILITY_DAYS * 0.2),
            )
        return interval_days

    def hydrate(self, state: RepetitionState, knowledge_type: KnowledgeType) -> RepetitionState:
        """Fill retention fields from a legacy interval-index snapshot.

        Does not change ``next_review_at``: the stored due time remains the
        source of truth for already-scheduled items.
        """
        if state.stability > 0:
            if state.difficulty < 0:
                state.difficulty = _TYPE_DIFFICULTY.get(knowledge_type, 0.3)
            return state
        intervals = self._rounds(knowledge_type)
        max_index = len(intervals) - 1
        state.interval_index = max(0, min(state.interval_index, max_index))
        state.desired_retention = state.desired_retention or DEFAULT_DESIRED_RETENTION
        state.stability = self._stability_from_interval(
            float(intervals[state.interval_index]), state.desired_retention
        )
        state.difficulty = _TYPE_DIFFICULTY.get(knowledge_type, 0.3)
        if state.retrievability <= 0:
            state.retrievability = 1.0
        return state

    def get_initial_state(
        self,
        knowledge_type: KnowledgeType,
        *,
        now: float | None = None,
        desired_retention: float | None = None,
    ) -> RepetitionState:
        intervals = self._rounds(knowledge_type)
        first_interval = float(intervals[0])
        moment = time.time() if now is None else validate_review_time(now)
        desired = (
            self.desired_retention
            if desired_retention is None
            else validate_desired_retention(desired_retention)
        )
        stability = self._stability_from_interval(first_interval, DEFAULT_DESIRED_RETENTION)
        initial_interval = (
            first_interval
            if first_interval == 0
            else self._interval_from_stability(stability, desired)
        )
        return RepetitionState(
            interval_index=0,
            consecutive_correct=0,
            consecutive_wrong=0,
            next_review_at=moment + initial_interval * self._seconds_per_unit(),
            difficulty=_TYPE_DIFFICULTY[knowledge_type],
            stability=stability,
            retrievability=1.0,
            desired_retention=desired,
            review_count=0,
            lapse_count=0,
            last_review_at=None,
            last_scheduled_at=moment,
            scheduled_after_failure=False,
            effective_anchor_at=None,
            last_explicit_stability=None,
            consecutive_implicit_count=0,
            last_fire_credit_at=None,
        )

    def schedule_next(
        self, state: RepetitionState, knowledge_type: KnowledgeType, is_correct: bool
    ) -> RepetitionState:
        evidence = LearningEvidence(
            knowledge_point_id="",
            assessment_type="review",
            result="correct" if is_correct else "incorrect",
            quality=1.0 if is_correct else 0.0,
        )
        return self.schedule_review(state, knowledge_type, evidence)

    def apply_fire_credit(
        self,
        state: RepetitionState,
        knowledge_type: KnowledgeType,
        evidence: LearningEvidence,
        *,
        now: float | None = None,
        days_to_exam: int | None = None,
        last_fire_penalty_at: float | None = None,
    ) -> RepetitionState:
        """Apply fractional FIRe implicit credit (or upward penalty when negative/incorrect)."""
        raw_gamma = float(getattr(evidence, "fire_gamma", 0.0) or 0.0)
        if evidence.result == "incorrect" or raw_gamma < 0.0:
            return self.apply_fire_penalty(
                state,
                knowledge_type,
                evidence,
                now=now,
                last_fire_penalty_at=last_fire_penalty_at,
            )
        moment = validate_review_time(evidence.timestamp if now is None else now)
        validate_review_count(state.review_count)
        validate_desired_retention(state.desired_retention)
        self.hydrate(state, knowledge_type)
        gamma = raw_gamma
        if gamma <= 0.0:
            hop = int(getattr(evidence, "fire_hop", 1) or 1)
            gamma = 0.40 if hop <= 1 else 0.15
        weights = getattr(self, "weights", DEFAULT_FSRS_WEIGHTS)
        res = compute_fire_fsrs_update(
            stability_days=max(0.1, float(state.stability)),
            difficulty_d10=_norm_to_d10(state.difficulty),
            last_review_at=state.last_review_at,
            effective_anchor_at=state.effective_anchor_at,
            old_due_at=state.next_review_at,
            last_explicit_stability=state.last_explicit_stability,
            consecutive_implicit_count=int(state.consecutive_implicit_count or 0),
            last_fire_credit_at=state.last_fire_credit_at,
            w_eff=gamma,
            now=moment,
            desired_retention=state.desired_retention or self.desired_retention,
            weights=weights,
            seconds_per_unit=self._seconds_per_unit(),
            days_to_exam=days_to_exam,
        )
        if not res["applied"]:
            return state
        state.stability = float(res["s_new"])
        state.effective_anchor_at = float(res["t_eff"])
        state.next_review_at = float(res["new_due"])
        state.consecutive_implicit_count = int(res["new_implicit_count"])
        state.last_fire_credit_at = float(moment)
        state.retrievability = self.retrievability(state, now=moment)
        intervals = self._rounds(knowledge_type)
        state.interval_index = _snap_interval_index(
            intervals, float(res["interval_days"]), len(intervals) - 1
        )
        return state

    def apply_fire_penalty(
        self,
        state: RepetitionState,
        knowledge_type: KnowledgeType,
        evidence: LearningEvidence,
        *,
        now: float | None = None,
        last_fire_penalty_at: float | None = None,
    ) -> RepetitionState:
        """Apply conservative bounded FIRe penalty trickle-up from a failed prerequisite."""
        moment = validate_review_time(evidence.timestamp if now is None else now)
        validate_review_count(state.review_count)
        validate_desired_retention(state.desired_retention)
        self.hydrate(state, knowledge_type)
        raw_gamma = abs(float(getattr(evidence, "fire_gamma", 0.0) or 0.0))
        if raw_gamma <= 0.0:
            hop = int(getattr(evidence, "fire_hop", 1) or 1)
            raw_gamma = FIRE_PENALTY_HOP1_WEIGHT if hop <= 1 else FIRE_PENALTY_HOP2_WEIGHT
        weights = getattr(self, "weights", DEFAULT_FSRS_WEIGHTS)
        anchor_s = (
            float(state.last_explicit_stability)
            if state.last_explicit_stability is not None and float(state.last_explicit_stability) > 0.0
            else max(0.1, float(state.stability))
        )
        res = compute_fire_penalty_update(
            stability_days=max(0.1, float(state.stability)),
            last_review_at=state.last_review_at,
            effective_anchor_at=state.effective_anchor_at,
            old_due_at=state.next_review_at,
            last_explicit_stability=anchor_s,
            review_count=int(state.review_count or 0),
            scheduled_after_failure=bool(state.scheduled_after_failure),
            w_pen=raw_gamma,
            now=moment,
            last_fire_penalty_at=last_fire_penalty_at,
            desired_retention=state.desired_retention or self.desired_retention,
            weights=weights,
            seconds_per_unit=self._seconds_per_unit(),
        )
        if not res["applied"]:
            return state
        if state.last_explicit_stability is None and state.stability > 0.0:
            state.last_explicit_stability = float(state.stability)
        state.stability = float(res["s_new"])
        state.next_review_at = float(res["new_due"])
        state.retrievability = self.retrievability(state, now=moment)
        intervals = self._rounds(knowledge_type)
        state.interval_index = _snap_interval_index(
            intervals, float(res["interval_days"]), len(intervals) - 1
        )
        return state

    def schedule_review(
        self,
        state: RepetitionState,
        knowledge_type: KnowledgeType,
        evidence: LearningEvidence,
        *,
        now: float | None = None,
    ) -> RepetitionState:
        event_moment = validate_review_time(evidence.timestamp if now is None else now)
        validate_review_count(state.review_count)
        validate_desired_retention(state.desired_retention)
        self.hydrate(state, knowledge_type)
        if evidence.source == "fire_implicit":
            return self.apply_fire_credit(state, knowledge_type, evidence, now=now)
        # A delayed cross-surface write keeps its source timestamp for audit,
        # but cannot move the learner's last review backwards in time.
        moment = (
            max(event_moment, state.last_review_at)
            if state.last_review_at is not None
            else event_moment
        )
        quality = _resolved_quality(evidence)
        intervals = self._rounds(knowledge_type)
        max_index = len(intervals) - 1

        # A successful delayed retrieval is stronger evidence than an
        # immediate repetition. Measure the state before applying the review;
        # replay uses the event timestamp and therefore follows this exact
        # transition deterministically.
        unit = self._seconds_per_unit()
        previous_stability = max(state.stability, _EPS)
        previous_retrievability = self.retrievability(state, now=moment)
        explicit_elapsed = (
            max(0.0, moment - state.last_review_at) / unit
            if state.last_review_at is not None
            else 0.0
        )
        eff_anchor = _effective_anchor(state.last_review_at, state.effective_anchor_at)
        memory_elapsed = (
            max(0.0, moment - eff_anchor) / unit
            if eff_anchor is not None
            else explicit_elapsed
        )
        same_session_days = min(
            _SAME_SESSION_DAYS,
            self._interval_from_stability(previous_stability, DEFAULT_DESIRED_RETENTION) * 0.5,
        )
        if state.last_review_at is not None and explicit_elapsed < same_session_days:
            if quality >= _FAIL_QUALITY:
                # Repeated practice refreshes recall, but must not repeatedly
                # multiply stability or postpone the original review deadline.
                state.review_count += 1
                state.last_review_at = moment
                state.retrievability = 1.0
                state.consecutive_wrong = 0
                state.last_explicit_stability = float(state.stability)
                state.consecutive_implicit_count = 0
                state.effective_anchor_at = None
                return state
            if state.scheduled_after_failure and (
                evidence.result == "partial" or evidence.assessment_type == "qualitative"
            ):
                # Formative follow-ups within an active repair episode do not count
                # as repeated independent lapses or compound stability loss (#1781).
                state.review_count += 1
                state.last_review_at = moment
                state.retrievability = max(quality, 0.2)
                state.last_explicit_stability = float(state.stability)
                state.consecutive_implicit_count = 0
                state.effective_anchor_at = None
                return state
        step_elapsed = (
            explicit_elapsed
            if quality < _FAIL_QUALITY
            else (max(1.0, memory_elapsed) if explicit_elapsed >= 1.0 else memory_elapsed)
        )
        spacing_ratio = min(step_elapsed / previous_stability, 4.0)

        # Difficulty is an item/learner estimate, not the knowledge-type
        # category. Surprising failures raise it; strong retrieval lowers it.
        outcome_error = (1.0 - quality) - state.difficulty
        surprise = previous_retrievability - quality
        state.difficulty = float(
            min(0.95, max(0.05, state.difficulty + 0.12 * outcome_error + 0.08 * surprise))
        )

        if quality < _FAIL_QUALITY:
            state.consecutive_wrong += 1
            state.consecutive_correct = 0
            state.lapse_count += 1
            # Forgetting something that was predicted to be retrievable is a
            # stronger negative update. A hard item also recovers less of its
            # prior stability after a lapse.
            retention_factor = 0.55 - 0.25 * previous_retrievability
            difficulty_factor = 1.0 - 0.25 * state.difficulty
            state.stability = max(
                _MIN_STABILITY_DAYS * 0.1,
                previous_stability * retention_factor * difficulty_factor,
            )
            state.retrievability = max(quality, 0.2)
            if state.consecutive_wrong >= 2:
                state.consecutive_wrong = 0
        else:
            state.consecutive_wrong = 0
            state.consecutive_correct += 1
            retrieval_effort = 1.0 + (1.0 - previous_retrievability) * 1.5
            spacing_bonus = 1.0 + spacing_ratio * 0.15
            learnability = 1.35 - 0.6 * state.difficulty
            quality_strength = max(0.0, (quality - _FAIL_QUALITY) / (1.0 - _FAIL_QUALITY))
            growth = 1.0 + quality_strength * learnability * retrieval_effort * spacing_bonus
            if quality >= 0.8 and state.consecutive_correct >= 2:
                growth *= 1.15
            state.stability = max(_MIN_STABILITY_DAYS, previous_stability * growth)
            state.retrievability = 1.0
            if state.consecutive_correct >= 2:
                state.consecutive_correct = 0

        state.review_count += 1
        state.last_review_at = moment
        state.last_scheduled_at = moment
        state.scheduled_after_failure = quality < _FAIL_QUALITY
        state.last_explicit_stability = float(state.stability)
        state.consecutive_implicit_count = 0
        state.effective_anchor_at = None
        interval_days = self._scheduled_interval_days(state, knowledge_type)
        state.next_review_at = moment + interval_days * self._seconds_per_unit()
        state.interval_index = _snap_interval_index(intervals, interval_days, max_index)
        return state

    def retrievability(self, state: RepetitionState, *, now: float | None = None) -> float:
        moment = time.time() if now is None else validate_review_time(now)
        validate_review_count(state.review_count)
        validate_desired_retention(state.desired_retention)
        stability = max(state.stability, _EPS)
        eff = _effective_anchor(state.last_review_at, state.effective_anchor_at)
        anchor = eff if eff is not None else state.next_review_at
        elapsed_days = max(0.0, (moment - anchor) / self._seconds_per_unit())
        return float(min(1.0, max(0.0, math.exp(-elapsed_days / stability))))

    def forgetting_risk(
        self,
        state: RepetitionState,
        progress: LearningProgress,
        kp_id: str,
        *,
        now: float | None = None,
    ) -> float:
        moment = time.time() if now is None else validate_review_time(now)
        recall = self.retrievability(state, now=moment)
        risk = 1.0 - recall
        if moment > state.next_review_at:
            overdue_days = (moment - state.next_review_at) / self._seconds_per_unit()
            risk += min(overdue_days / 7.0, 0.25)
        if kp_id in _error_kp_ids(progress):
            risk += 0.2
        if state.lapse_count:
            risk += min(0.1 * state.lapse_count, 0.2)
        return float(min(1.0, max(0.0, risk)))

    def review_reason(
        self,
        state: RepetitionState,
        progress: LearningProgress,
        kp_id: str,
        *,
        now: float | None = None,
        latest_evidence: LearningEvidence | None = None,
    ) -> str:
        moment = time.time() if now is None else validate_review_time(now)
        unit = self._seconds_per_unit()
        recall = self.retrievability(state, now=moment)
        parts: list[str] = []
        delta = moment - state.next_review_at
        if delta >= unit:
            parts.append(f"due {_format_span(delta / unit)} ago")
        elif delta >= 0:
            parts.append("due now")
        else:
            parts.append(f"due in {_format_span(-delta / unit)}")
        desired = state.desired_retention or DEFAULT_DESIRED_RETENTION
        if recall + 1e-9 < desired:
            parts.append(f"retrievability {recall:.0%} below {desired:.0%} target")
        else:
            parts.append(f"retrievability {recall:.0%}")
        failures = state.consecutive_wrong + (1 if kp_id in _error_kp_ids(progress) else 0)
        if state.lapse_count:
            parts.append(f"{state.lapse_count} lapse{'s' if state.lapse_count != 1 else ''}")
        elif failures:
            parts.append("recent failure")
        if latest_evidence is not None:
            source = _EVIDENCE_SOURCE_LABELS.get(latest_evidence.source)
            if source is not None:
                parts.append(f"latest {source} assessment: {latest_evidence.result}")
        return "; ".join(parts) + "."

    def get_due_tasks(self, progress: LearningProgress, max_tasks: int = 5) -> list[ReviewTask]:
        from deeptutor.learning.policy import is_kp_folded

        now = time.time()
        due = [
            t
            for t in progress.review_queue
            if t.due_at <= now and not is_kp_folded(progress, t.knowledge_point_id)
        ]
        due.sort(key=lambda t: review_sort_key(t, now=now))
        return due[:max_tasks]

    def build_review_queue(
        self, progress: LearningProgress, *, now: float | None = None
    ) -> list[ReviewTask]:
        from deeptutor.learning.policy import is_kp_folded

        moment = time.time() if now is None else validate_review_time(now)
        error_kps = _error_kp_ids(progress)
        latest_evidence: dict[str, LearningEvidence] = {}
        for event in progress.learning_evidence:
            # The newest applied event is the last durable append, even if a
            # cross-surface assessment carried an earlier source timestamp.
            latest_evidence[event.knowledge_point_id] = event
        tasks: list[ReviewTask] = []
        for kp_id, state in progress.repetition_states.items():
            if is_kp_folded(progress, kp_id):
                continue
            kp_type = progress.knowledge_types.get(kp_id, KnowledgeType.MEMORY)
            self.hydrate(state, kp_type)
            priority = 1 if kp_id in error_kps else _TYPE_PRIORITY[kp_type]
            risk = self.forgetting_risk(state, progress, kp_id, now=moment)
            evidence = latest_evidence.get(kp_id)
            tasks.append(
                ReviewTask(
                    id=f"review_{kp_id}",
                    knowledge_point_id=kp_id,
                    knowledge_type=kp_type,
                    due_at=state.next_review_at,
                    priority=priority,
                    state=state,
                    forgetting_risk=round(risk, 4),
                    reason=self.review_reason(
                        state, progress, kp_id, now=moment, latest_evidence=evidence
                    ),
                    evidence_source=evidence.source if evidence is not None else "",
                    evidence_id=evidence.evidence_id if evidence is not None else "",
                )
            )
        tasks.sort(key=lambda t: review_sort_key(t, now=moment))
        return tasks

    def set_desired_retention(
        self,
        progress: LearningProgress,
        desired_retention: float,
        *,
        now: float | None = None,
    ) -> None:
        """Change one path's target without rewriting its evidence history.

        Rescale the already scheduled interval, including a shorter failure
        retry. Do not count a settings edit as an assessment (#1541).
        """
        desired = validate_desired_retention(desired_retention)
        moment = time.time() if now is None else validate_review_time(now)
        for kp_id, state in progress.repetition_states.items():
            kp_type = progress.knowledge_types.get(kp_id, KnowledgeType.MEMORY)
            self.hydrate(state, kp_type)
            old_desired = validate_desired_retention(state.desired_retention)
            anchor = _effective_anchor(state.last_scheduled_at, state.effective_anchor_at)
            old_interval = (
                (state.next_review_at - anchor) / self._seconds_per_unit()
                if anchor is not None and state.next_review_at > anchor
                else None
            )
            state.desired_retention = desired
            if anchor is not None:
                interval = self._scheduled_interval_days(state, kp_type)
                # Guard monotonicity when migrating states whose stability was computed under a
                # different scheduler scale (e.g. legacy exponential stability vs FSRS-6 S90):
                # raising desired_retention must never lengthen an existing scheduled interval,
                # and lowering desired_retention must never shorten it.
                if old_interval is not None and old_interval > 0 and (
                    (desired > old_desired and interval >= old_interval)
                    or (desired < old_desired and interval <= old_interval)
                ):
                    state.stability = self._stability_from_interval(old_interval, old_desired)
                    interval = self._scheduled_interval_days(state, kp_type)
                state.next_review_at = anchor + interval * self._seconds_per_unit()
                interval = (state.next_review_at - anchor) / self._seconds_per_unit()
                intervals = self._rounds(kp_type)
                state.interval_index = _snap_interval_index(intervals, interval, len(intervals) - 1)
            elif state.last_review_at is not None:
                # Pre-#1541 states have no schedule anchor. Preserve their
                # existing interval until the next actual review establishes it.
                ratio = -math.log(desired) / -math.log(old_desired)
                state.next_review_at = (
                    state.last_review_at + (state.next_review_at - state.last_review_at) * ratio
                )
            elif state.next_review_at > moment:
                # Legacy snapshots may lack a review anchor; preserve their
                # overdue position and only scale remaining future time.
                ratio = -math.log(desired) / -math.log(old_desired)
                state.next_review_at = moment + (state.next_review_at - moment) * ratio
        progress.desired_retention = desired
        progress.review_queue = self.build_review_queue(progress, now=moment)

    def rebuild_from_evidence(
        self, progress: LearningProgress, *, now: float | None = None
    ) -> None:
        """Replay retention states under this scheduler without new evidence.

        Strategy switches use this so an immediately projected queue matches
        what replaying the same durable evidence produces later.
        """
        moment = time.time() if now is None else validate_review_time(now)
        desired = validate_desired_retention(progress.desired_retention)
        evidence_by_kp: dict[str, list[LearningEvidence]] = {}
        for evidence in progress.learning_evidence:
            evidence_by_kp.setdefault(evidence.knowledge_point_id, []).append(evidence)

        for kp_id in list(progress.repetition_states):
            knowledge_type = progress.knowledge_types.get(kp_id, KnowledgeType.MEMORY)
            kp_evidence = evidence_by_kp.get(kp_id, [])
            if kp_evidence:
                progress.repetition_states[kp_id] = self.replay(
                    knowledge_type,
                    kp_evidence,
                    now=moment,
                    desired_retention=desired,
                )
            else:
                # Legacy imports can have review history without durable evidence.
                # A settings edit must not turn those reviews into a fresh item.
                state = self.hydrate(progress.repetition_states[kp_id], knowledge_type)
                state.desired_retention = desired
                anchor = state.last_scheduled_at
                if anchor is None:
                    anchor = state.last_review_at
                if anchor is not None:
                    interval = self._scheduled_interval_days(state, knowledge_type)
                    state.next_review_at = anchor + interval * self._seconds_per_unit()
                    rounds = self._rounds(knowledge_type)
                    state.interval_index = _snap_interval_index(rounds, interval, len(rounds) - 1)
                # Without any historical anchor, retain the stored due time.

        progress.review_queue = self.build_review_queue(progress, now=moment)

    def replay(
        self,
        knowledge_type: KnowledgeType,
        evidence: list[LearningEvidence],
        *,
        now: float | None = None,
        desired_retention: float | None = None,
        initial_state: RepetitionState | None = None,
    ) -> RepetitionState:
        def _replay_step(
            st: RepetitionState,
            event: LearningEvidence,
            last_pen_ts: float | None,
        ) -> float | None:
            if event.source == "fire_implicit" and (
                event.result == "incorrect" or float(getattr(event, "fire_gamma", 0.0) or 0.0) < 0.0
            ):
                prev_s = st.stability
                prev_due = st.next_review_at
                self.apply_fire_penalty(
                    st,
                    knowledge_type,
                    event,
                    now=event.timestamp,
                    last_fire_penalty_at=last_pen_ts,
                )
                if st.stability != prev_s or st.next_review_at != prev_due:
                    return float(event.timestamp)
                return last_pen_ts
            self.schedule_review(st, knowledge_type, event, now=event.timestamp)
            return last_pen_ts

        if initial_state is not None:
            if desired_retention is not None:
                raise ValueError("initial_state already contains desired_retention")
            state = initial_state.model_copy(deep=True)
            last_pen_ts: float | None = None
            for event in evidence:
                last_pen_ts = _replay_step(state, event, last_pen_ts)
            return state
        if not evidence:
            return self.get_initial_state(
                knowledge_type, now=now, desired_retention=desired_retention
            )
        state = self.get_initial_state(
            knowledge_type,
            now=evidence[0].timestamp,
            desired_retention=desired_retention,
        )
        last_pen_ts = None
        for event in evidence:
            last_pen_ts = _replay_step(state, event, last_pen_ts)
        return state


def _resolved_quality(evidence: LearningEvidence) -> float:
    if evidence.quality is not None:
        quality = float(evidence.quality)
    elif evidence.result == "correct":
        quality = 1.0
    elif evidence.result == "partial":
        quality = 0.4
    else:
        quality = 0.0
    if evidence.quality is None:
        quality -= min(0.25, evidence.hints_used * 0.08)
        quality -= min(0.2, max(0, evidence.attempt_count - 1) * 0.05)
    return max(0.0, min(1.0, quality))


def _snap_interval_index(intervals: Sequence[float], interval_days: float, max_index: int) -> int:
    nearest = min(range(len(intervals)), key=lambda i: abs(float(intervals[i]) - interval_days))
    return max(0, min(nearest, max_index))


def _format_span(days: float) -> str:
    if days < 1.0 / 24.0:
        return "moments"
    if days < 1:
        hours = max(1, int(round(days * 24)))
        return f"{hours} hour{'s' if hours != 1 else ''}"
    if days < 1.5:
        return "1 day"
    return f"{int(round(days))} days"


BaselineRetentionScheduler = SpacedRepetitionScheduler

# ---------------------------------------------------------------------------
# Calibrated FSRS-6 Memory Scheduler (DSR: Difficulty, Stability, Retrievability)
# Reference: open-spaced-repetition FSRS-6 (21 parameters; backward-compatible
# with legacy 19-parameter FSRS-5 saved weight vectors).
# ---------------------------------------------------------------------------

FSRS_VERSION: int = 6

DEFAULT_FSRS_WEIGHTS: tuple[float, ...] = (
    0.21200,   # w0: initial stability (Again)
    1.29310,   # w1: initial stability (Hard)
    2.30650,   # w2: initial stability (Good)
    8.29560,   # w3: initial stability (Easy)
    6.41330,   # w4: initial difficulty base
    0.83340,   # w5: initial difficulty grade exponent
    3.01940,   # w6: difficulty delta weight
    0.00100,   # w7: difficulty mean-reversion weight
    1.87220,   # w8: recall stability growth exponent
    0.16660,   # w9: recall stability saturation power
    0.79600,   # w10: recall retrievability gain exponent
    1.48350,   # w11: post-lapse stability base
    0.06140,   # w12: post-lapse difficulty power
    0.26290,   # w13: post-lapse prior stability power
    1.64830,   # w14: post-lapse retrievability exponent
    0.60140,   # w15: Hard recall penalty multiplier
    1.87290,   # w16: Easy recall bonus multiplier
    0.54250,   # w17: short-term same-day stability rate
    0.09120,   # w18: short-term same-day grade offset
    0.06580,   # w19: FSRS-6 short-term stability saturation power
    0.15420,   # w20: FSRS-6 trainable power-law forgetting decay magnitude
)

_FSRS_DECAY: float = -DEFAULT_FSRS_WEIGHTS[20]
_FSRS_FACTOR: float = (0.9 ** (1.0 / _FSRS_DECAY)) - 1.0  # Ensures R(t=S, S) == 0.90 exactly


# Safe physiological bounds for the 21 FSRS-6 parameters (first 19 also cover legacy FSRS-5)
FSRS_WEIGHT_BOUNDS: tuple[tuple[float, float], ...] = (
    (0.05, 6.0),   # w0: initial S (again)
    (0.15, 10.0),  # w1: initial S (hard)
    (0.40, 18.0),  # w2: initial S (good)
    (1.00, 45.0),  # w3: initial S (easy)
    (1.50, 9.5),   # w4: initial D base
    (0.05, 2.5),   # w5: initial D exp slope
    (0.05, 3.8),   # w6: D delta
    (0.00, 0.65),  # w7: D mean reversion
    (0.20, 3.5),   # w8: recall S growth exp
    (0.01, 0.80),  # w9: recall S saturation
    (0.10, 2.5),   # w10: recall R gain
    (0.20, 3.5),   # w11: forget S base
    (0.01, 0.80),  # w12: forget D power
    (0.05, 0.90),  # w13: forget S power
    (0.10, 3.5),   # w14: forget R exp
    (0.05, 1.00),  # w15: hard penalty
    (1.00, 4.50),  # w16: easy bonus
    (0.00, 1.50),  # w17: short-term S exp
    (0.00, 1.50),  # w18: short-term offset
    (0.00, 0.80),  # w19: FSRS-6 short-term stability saturation power
    (0.10, 0.80),  # w20: FSRS-6 trainable forgetting decay magnitude
)


def validate_review_time(value: float) -> float:
    moment = float(value)
    if isinstance(value, bool) or not math.isfinite(moment) or not 0 <= moment < 253402300800:
        raise ValueError("Invalid review timestamp")
    return moment


def validate_review_count(value: int) -> int:
    if type(value) is not int or not 0 <= value < 2**63 - 1:
        raise ValueError("Invalid review_count")
    return value


FSRS_SCHEDULER_VERSION: str = "fsrs-6"
FSRS6_WEIGHT_COUNT: int = len(FSRS_WEIGHT_BOUNDS)  # 21 (migrated from legacy 19-param FSRS-5)
FSRS7_RESERVED_WEIGHT_COUNT: int = 34  # Reserved forward-compat length for future FSRS-7 dual-power-law


@lru_cache(maxsize=256)
def _checked_vector(raw: tuple[float, ...], expected_len: int = FSRS6_WEIGHT_COUNT) -> tuple[float, ...] | None:
    if expected_len == FSRS6_WEIGHT_COUNT and len(raw) == 19:
        raw += DEFAULT_FSRS_WEIGHTS[19:]
    if len(raw) != expected_len:
        return None
    if expected_len == FSRS6_WEIGHT_COUNT:
        if not all(lo <= x <= hi for x, (lo, hi) in zip(raw, FSRS_WEIGHT_BOUNDS)):
            return None
    elif not all(math.isfinite(x) and -100.0 <= x <= 100.0 for x in raw):
        return None
    return raw


def checked_fsrs_weights(
    weights: Sequence[float] | None,
    *,
    scheduler_version: str = FSRS_SCHEDULER_VERSION,
) -> tuple[float, ...] | None:
    """Validate FSRS weights for ``scheduler_version`` (migrating legacy 19-param FSRS-5 to 21-param FSRS-6)."""
    if weights is None or weights is DEFAULT_FSRS_WEIGHTS:
        return DEFAULT_FSRS_WEIGHTS
    expected_len = FSRS7_RESERVED_WEIGHT_COUNT if scheduler_version == "fsrs-7" else FSRS6_WEIGHT_COUNT
    try:
        raw = tuple(weights)
        if any(type(x) not in (int, float) for x in raw):
            return None
        return _checked_vector(raw, expected_len)
    except (TypeError, ValueError, OverflowError):
        return None


def normalize_fsrs_weights(weights: Sequence[float] | None) -> tuple[float, ...]:
    return checked_fsrs_weights(weights) or DEFAULT_FSRS_WEIGHTS


def fsrs_decay_for_weights(weights: Sequence[float] | None = None) -> float:
    return -normalize_fsrs_weights(weights)[20]


def fsrs_factor_for_decay(decay: float) -> float:
    """Compute exact normalizing factor F so ``(1 + F * (S / S))^decay == 0.90``."""
    d = min(-0.05, max(-0.95, float(decay)))
    return float((0.9 ** (1.0 / d)) - 1.0)


_FSRS_TYPE_STABILITY_PRIOR: dict[KnowledgeType, float] = {
    KnowledgeType.MEMORY: 1.0,
    KnowledgeType.CONCEPT: 1.2,
    KnowledgeType.PROCEDURE: 1.3,
    KnowledgeType.DESIGN: 1.6,
}


def fsrs_power_forgetting_curve(
    elapsed_days: float,
    stability: float,
    *,
    decay: float | None = None,
) -> float:
    """FSRS-6 power-law forgetting curve: ``R(t, S) = (1 + F * t / S)^(-w20)``, ``R(S, S) = 0.90``."""
    s = max(float(stability), _EPS)
    t = max(0.0, float(elapsed_days))
    d = _FSRS_DECAY if decay is None else min(-0.05, max(-0.95, float(decay)))
    f = _FSRS_FACTOR if decay is None else fsrs_factor_for_decay(d)
    return float(min(1.0, max(0.0, (1.0 + f * (t / s)) ** d)))


def fsrs_next_interval(
    stability: float,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    *,
    decay: float | None = None,
) -> float:
    """Exact inverse of the FSRS-6 power-law forgetting curve in days."""
    r = validate_desired_retention(desired_retention)
    s = max(float(stability), _EPS)
    d = _FSRS_DECAY if decay is None else min(-0.05, max(-0.95, float(decay)))
    f = _FSRS_FACTOR if decay is None else fsrs_factor_for_decay(d)
    interval = (s / f) * ((r ** (1.0 / d)) - 1.0)
    return max(_EPS, float(interval))


def fsrs_stability_from_interval(
    interval_days: float,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    *,
    decay: float | None = None,
) -> float:
    """Recover FSRS stability S corresponding to a target interval at desired_retention."""
    if interval_days <= 0:
        return DEFAULT_FSRS_WEIGHTS[0]
    r = validate_desired_retention(desired_retention)
    d = _FSRS_DECAY if decay is None else min(-0.05, max(-0.95, float(decay)))
    f = _FSRS_FACTOR if decay is None else fsrs_factor_for_decay(d)
    denom = ((r ** (1.0 / d)) - 1.0) / f
    if denom <= _EPS:
        return max(_MIN_STABILITY_DAYS, float(interval_days))
    return max(0.1, float(interval_days) / denom)


def _quality_to_fsrs_grade(quality: float) -> int:
    """Map continuous assessment quality [0, 1] onto FSRS discrete ratings {1, 2, 3, 4}."""
    if quality < _FAIL_QUALITY:
        return 1  # Again
    if quality < 0.72:
        return 2  # Hard
    if quality < 0.92:
        return 3  # Good
    return 4  # Easy


def _norm_to_d10(difficulty_norm: float) -> float:
    return min(10.0, max(1.0, 1.0 + 9.0 * max(0.0, min(1.0, float(difficulty_norm)))))


def _d10_to_norm(d10: float) -> float:
    return (min(10.0, max(1.0, float(d10))) - 1.0) / 9.0


FSRS_OVERDUE_DIFFICULTY_MIN_SCALE: float = 0.45
FSRS_OVERDUE_DIFFICULTY_MAX_SCALE: float = 1.10
FSRS_OVERDUE_DIFFICULTY_ANCHOR_OFFSET: float = 0.10


def fsrs_overdue_difficulty_scale(
    retrievability: float,
    *,
    elapsed_days: float,
    grade: int,
) -> float:
    """Bounded ``r_prev`` modulation for low-grade (Again/Hard) difficulty increments.

    - Same-day short-term steps (``elapsed_days < 1.0``) and ``Good/Easy`` (``grade >= 3``)
      return exact ``1.0`` to preserve canonical FSRS-6 short-term & recall semantics.
    - On-time spaced reviews at nominal target retention (``r_prev == 0.90``) evaluate to
      ``0.90 + 0.10 == 1.0`` exact identity, preserving calibrated FSRS-6 ``w[6]`` semantics.
    - Surprising lapses/struggles at high retention (``r_prev > 0.90``) receive a bounded
      boost up to ``1.10``; severely overdue lapses (``r_prev < 0.90``) are damped down to a
      strict positive floor of ``0.45`` to prevent overdue-backlog Difficulty Hell.
    """
    if elapsed_days < 1.0 or int(grade) >= 3:
        return 1.0
    r_clamped = min(1.0, max(0.0, float(retrievability)))
    return float(
        min(
            FSRS_OVERDUE_DIFFICULTY_MAX_SCALE,
            max(
                FSRS_OVERDUE_DIFFICULTY_MIN_SCALE,
                r_clamped + FSRS_OVERDUE_DIFFICULTY_ANCHOR_OFFSET,
            ),
        )
    )


def fsrs_step_dsr(
    *,
    stability_days: float,
    difficulty_d10: float,
    elapsed_days: float,
    grade: int = 3,
    weights: Sequence[float] = DEFAULT_FSRS_WEIGHTS,
    overdue_difficulty_protection: bool = False,
) -> tuple[float, float, float]:
    """Pure FSRS-6 single-step transition (backward-compatible with legacy 19-weight FSRS-5).

    Defaults to the exact canonical 21-parameter FSRS-6 equations (preserving optimizer and
    reference-equation parity). When ``overdue_difficulty_protection=True`` (enabled by online
    schedulers ``FSRSScheduler`` and ``services.practice.scheduler.schedule``), low-grade spaced
    reviews (``elapsed_days >= 1.0`` and ``grade < 3``) modulate ``delta_d`` via
    :func:`fsrs_overdue_difficulty_scale` anchored at exact ``1.0`` for ``r_prev == 0.90``.

    Returns ``(new_stability_days, new_difficulty_d10, pre_review_retrievability)``.
    """
    if not all(math.isfinite(x) for x in (stability_days, difficulty_d10, elapsed_days)):
        raise ValueError("Non-finite FSRS transition")
    w = normalize_fsrs_weights(weights)
    decay = -w[20]
    w19 = w[19]
    g = max(1, min(4, int(grade)))
    s_prev = max(0.1, float(stability_days))
    d_prev = min(10.0, max(1.0, float(difficulty_d10)))
    r_prev = fsrs_power_forgetting_curve(max(0.0, elapsed_days), s_prev, decay=decay)

    d0_easy = min(10.0, max(1.0, w[4] - math.exp(w[5] * 3.0) + 1.0))
    d_scale = (
        fsrs_overdue_difficulty_scale(r_prev, elapsed_days=elapsed_days, grade=g)
        if overdue_difficulty_protection
        else 1.0
    )
    delta_d = -w[6] * (g - 3.0) * d_scale
    d_damped = d_prev + delta_d * ((10.0 - d_prev) / 9.0)
    d_next = min(10.0, max(1.0, w[7] * d0_easy + (1.0 - w[7]) * d_damped))

    if elapsed_days < 1.0:
        # FSRS-6 short-term same-day stability formula: S' = S * exp(w17 * (G - 3 + w18)) * S^(-w19)
        s_inc = math.exp(w[17] * (g - 3.0 + w[18])) * (s_prev ** (-w19))
        if g >= 3:
            s_inc = max(1.0, s_inc)
        s_next = max(0.1, min(3650.0, s_prev * s_inc))
    elif g == 1:
        s_forget = (
            w[11]
            * (d_next ** (-w[12]))
            * (((s_prev + 1.0) ** w[13]) - 1.0)
            * math.exp(w[14] * (1.0 - r_prev))
        )
        s_next = max(0.1, min(s_prev, s_forget))
    else:
        hard_penalty = w[15] if g == 2 else 1.0
        easy_bonus = w[16] if g == 4 else 1.0
        inc = (
            math.exp(w[8])
            * (11.0 - d_next)
            * (s_prev ** (-w[9]))
            * (math.exp(w[10] * (1.0 - r_prev)) - 1.0)
            * hard_penalty
            * easy_bonus
        )
        s_next = max(0.1, min(3650.0, s_prev * (1.0 + max(0.0, inc))))

    return float(s_next), d_next, float(r_prev)


def compute_fire_fsrs_update(
    *,
    stability_days: float,
    difficulty_d10: float,
    last_review_at: float | None,
    effective_anchor_at: float | None,
    old_due_at: float,
    last_explicit_stability: float | None,
    consecutive_implicit_count: int,
    last_fire_credit_at: float | None,
    w_eff: float,
    now: float,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    weights: Sequence[float] = DEFAULT_FSRS_WEIGHTS,
    seconds_per_unit: float = 86400.0,
    days_to_exam: int | None = None,
    recent_24h_weight_sum: float = 0.0,
) -> dict[str, float | int | bool | str]:
    """Shared pure FIRe x FSRS-6 update with 4 zombie-stability guards & exam cap.

    Receives standard D10 in [1.0, 10.0] and NEVER mutates difficulty.
    """
    unit = float(seconds_per_unit) if seconds_per_unit > 0 else 86400.0
    s_cur = max(0.1, float(stability_days))
    d10 = min(10.0, max(1.0, float(difficulty_d10)))
    w_capped = min(0.60, max(0.0, float(w_eff)))
    t_now = validate_review_time(now)
    r_target = validate_desired_retention(desired_retention)
    due_cur = float(old_due_at)

    if w_capped <= 0.0:
        return {"applied": False, "reason": "zero_weight"}

    # Pre-exam freeze guard (<= 1d)
    if days_to_exam is not None and days_to_exam <= 1:
        return {"applied": False, "reason": "exam_freeze"}

    # Guard 2: 24h cooldown & cumulative 24h weight cap <= 0.75
    if last_fire_credit_at is not None and (t_now - float(last_fire_credit_at)) < unit:
        return {"applied": False, "reason": "cooldown_24h"}
    if float(recent_24h_weight_sum) + w_capped > 0.75 + 1e-9:
        return {"applied": False, "reason": "daily_weight_cap"}

    # Guard 3: consecutive implicit streak hard cap (< 2)
    imp_count = int(consecutive_implicit_count or 0)
    if imp_count >= 2:
        return {"applied": False, "reason": "consecutive_implicit_cap"}

    t_anc = _effective_anchor(last_review_at, effective_anchor_at)
    if t_anc is None:
        t_anc = due_cur

    delta_t = max(0.0, (t_now - t_anc) / unit)
    decay = fsrs_decay_for_weights(weights)
    r_now = fsrs_power_forgetting_curve(delta_t, s_cur, decay=decay)

    suppression = 1.0
    if r_now > 0.96:
        suppression = max(0.0, (1.0 - r_now) / 0.04)
        if suppression <= 1e-4:
            return {"applied": False, "reason": "recently_reviewed_high_r"}

    # Hypothetical full Good step (clamped elapsed_days >= 1.0 to avoid short-term branch)
    s_full, _, _ = fsrs_step_dsr(
        stability_days=s_cur,
        difficulty_d10=d10,
        elapsed_days=max(delta_t, 1.0),
        grade=3,
        weights=weights,
    )

    delta_s_raw = (
        w_capped
        * (0.35 + 0.65 * (1.0 - r_now))
        * suppression
        * max(0.0, s_full - s_cur)
    )
    # Guard 1: per-step cap min(0.35 * S, 10d)
    delta_s_step = min(delta_s_raw, 0.35 * s_cur, 10.0)
    # Guard 4: relative explicit anchor cap & absolute 90d ceiling (with legacy fallback)
    anchor_s = (
        float(last_explicit_stability)
        if last_explicit_stability is not None and float(last_explicit_stability) > 0.0
        else max(s_cur, 0.1)
    )
    s_new = max(s_cur, min(s_cur + delta_s_step, 1.80 * anchor_s, 90.0))

    # Fractional virtual anchor advancement (never sets t_eff == now)
    t_eff = t_anc + min(0.85, w_capped) * max(0.0, t_now - t_anc)

    i_old = fsrs_next_interval(s_cur, r_target, decay=decay)
    i_new = fsrs_next_interval(s_new, r_target, decay=decay)
    overdue_days = max(0.0, (t_now - due_cur) / unit)

    if overdue_days > 0.5 * i_old:
        # Deep overdue protection: never clear debt or push past now
        max_push = 0.5 * w_capped * i_old
        candidate_due = max(due_cur, min(t_now, due_cur + max_push * unit))
    else:
        candidate_due = min(
            due_cur + 14.0 * unit,
            max(due_cur, t_eff + i_new * unit),
        )

    if days_to_exam is not None and 2 <= days_to_exam <= 180:
        exam_cap = t_now + (days_to_exam - 1) * unit
        new_due = due_cur if due_cur >= exam_cap else min(candidate_due, exam_cap)
    else:
        new_due = candidate_due

    return {
        "applied": True,
        "s_new": round(float(s_new), 4),
        "t_eff": float(t_eff),
        "new_due": float(new_due),
        "new_implicit_count": imp_count + 1,
        "r_now": float(r_now),
        "w_eff": float(w_capped),
        "interval_days": round(float(i_new), 4),
    }


FIRE_PENALTY_HOP1_WEIGHT: float = 0.22
FIRE_PENALTY_HOP2_WEIGHT: float = 0.08
FIRE_PENALTY_MAX_WEIGHT: float = 0.30
FIRE_PENALTY_MAX_SINGLE_STEP_DECAY: float = 0.20
FIRE_PENALTY_CUMULATIVE_FLOOR_RATIO: float = 0.50
FIRE_PENALTY_HIGH_STABILITY_SHIELD_DAYS: float = 30.0
FIRE_PENALTY_ABSOLUTE_SHIELD_DAYS: float = 45.0
FIRE_PENALTY_SHIELD_MIN_REVIEWS: int = 3
FIRE_PENALTY_MAX_DUE_PULLBACK_FRAC: float = 0.25
FIRE_PENALTY_MAX_DUE_PULLBACK_DAYS: float = 7.0


def compute_fire_penalty_update(
    *,
    stability_days: float,
    last_review_at: float | None,
    effective_anchor_at: float | None,
    old_due_at: float,
    last_explicit_stability: float | None,
    review_count: int,
    scheduled_after_failure: bool = False,
    w_pen: float,
    now: float,
    last_fire_penalty_at: float | None = None,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    weights: Sequence[float] = DEFAULT_FSRS_WEIGHTS,
    seconds_per_unit: float = 86400.0,
) -> dict[str, float | int | bool | str]:
    """Conservative bounded FIRe Penalty Trickle-Up from a failed prerequisite.

    Explicit mathematical invariants:
    - Never applies to unseen items (``review_count < 1``).
    - Shields high-stability consolidated items (``S >= 30d`` with ``review_count >= 3``,
      or ``S >= 45d``, when not already post-failure) from friendly fire.
    - 24h cooldown per target node prevents same-day stacking/avalanche.
    - Single-step decay strictly bounded in ``[0, 0.20]`` (``0.80 * S <= S_new <= S``).
    - Cumulative lower bound strictly guaranteed: ``S_new >= min(S, max(0.5, 0.50 * S_explicit))``.
    - Pulls future ``due_at`` moderately closer (at most ``min(25% remaining, 7d)`` and never
      before ``now``); never postpones ``due_at`` and never mutates explicit review/lapse counters.
    """
    unit = float(seconds_per_unit) if seconds_per_unit > 0 else 86400.0
    s_cur = max(0.1, float(stability_days))
    w_capped = min(FIRE_PENALTY_MAX_WEIGHT, max(0.0, abs(float(w_pen))))
    t_now = validate_review_time(now)
    r_target = validate_desired_retention(desired_retention)
    due_cur = float(old_due_at)

    if w_capped <= 0.0:
        return {"applied": False, "reason": "zero_penalty_weight", "s_new": s_cur, "new_due": due_cur}
    if int(review_count or 0) < 1:
        return {"applied": False, "reason": "unseen_node", "s_new": s_cur, "new_due": due_cur}

    # Anti-friendly-fire shield for consolidated high-stability nodes
    if not scheduled_after_failure and (
        (s_cur >= FIRE_PENALTY_HIGH_STABILITY_SHIELD_DAYS and int(review_count) >= FIRE_PENALTY_SHIELD_MIN_REVIEWS)
        or s_cur >= FIRE_PENALTY_ABSOLUTE_SHIELD_DAYS
    ):
        return {"applied": False, "reason": "high_stability_shielded", "s_new": s_cur, "new_due": due_cur}

    # 24h per-node penalty cooldown (prevents multi-prereq same-day stacking)
    if last_fire_penalty_at is not None and (t_now - float(last_fire_penalty_at)) < unit:
        return {"applied": False, "reason": "penalty_cooldown_24h", "s_new": s_cur, "new_due": due_cur}

    anchor_s = (
        float(last_explicit_stability)
        if last_explicit_stability is not None and float(last_explicit_stability) > 0.0
        else s_cur
    )
    s_floor = min(s_cur, max(0.5, FIRE_PENALTY_CUMULATIVE_FLOOR_RATIO * anchor_s))
    if s_cur <= s_floor + 1e-6:
        return {"applied": False, "reason": "penalty_floor_reached", "s_new": s_cur, "new_due": due_cur}

    # Smooth stability damping between 10d and 30d so firmer nodes decay more gently.
    stability_damp = 1.0 if s_cur <= 10.0 else max(0.25, 1.0 - (s_cur - 10.0) / 25.0)
    decay_frac = min(
        FIRE_PENALTY_MAX_SINGLE_STEP_DECAY,
        max(0.02, w_capped * 0.65 * stability_damp),
    )
    s_new = max(s_floor, min(s_cur, s_cur * (1.0 - decay_frac)))
    s_new_out = round(float(s_new), 4)
    if s_new_out < s_floor:
        # Never round below the exact mathematical cumulative floor (0.50 * S_explicit).
        s_new_out = min(s_cur, math.ceil(s_floor * 10000.0) / 10000.0)
    if s_cur - s_new_out < 1e-6:
        return {"applied": False, "reason": "penalty_floor_reached", "s_new": s_cur, "new_due": due_cur}

    decay = fsrs_decay_for_weights(weights)
    i_new = fsrs_next_interval(s_new_out, r_target, decay=decay)
    t_anc = _effective_anchor(last_review_at, effective_anchor_at)
    if t_anc is None:
        t_anc = t_now

    if due_cur <= t_now:
        new_due = due_cur
    else:
        remaining = due_cur - t_now
        max_pullback = min(
            FIRE_PENALTY_MAX_DUE_PULLBACK_FRAC * remaining,
            FIRE_PENALTY_MAX_DUE_PULLBACK_DAYS * unit,
        )
        min_allowed_due = max(t_now, due_cur - max_pullback)
        due_from_s = max(t_now, t_anc + i_new * unit)
        new_due = min(due_cur, max(min_allowed_due, due_from_s))

    return {
        "applied": True,
        "reason": "applied",
        "s_new": float(s_new_out),
        "s_floor": round(float(s_floor), 4),
        "decay_frac": round(float(decay_frac), 4),
        "new_due": float(new_due),
        "w_pen": float(w_capped),
        "interval_days": round(float(i_new), 4),
    }


def fsrs_step_specimen_memory(
    *,
    stability_days: float,
    difficulty_norm: float,
    elapsed_days: float,
    grade: int = 3,
    weights: Sequence[float] = DEFAULT_FSRS_WEIGHTS,
    overdue_difficulty_protection: bool = False,
) -> tuple[float, float, float]:
    """Compatibility adapter for the normalized difficulty in old specimen records."""
    stability, d10, retrievability = fsrs_step_dsr(
        stability_days=stability_days,
        difficulty_d10=_norm_to_d10(difficulty_norm),
        elapsed_days=elapsed_days,
        grade=grade,
        weights=weights,
        overdue_difficulty_protection=overdue_difficulty_protection,
    )
    return stability, (d10 - 1.0) / 9.0, retrievability


class FSRSScheduler(SpacedRepetitionScheduler):
    """Calibrated FSRS-6 DSR memory scheduler implementing ``RetentionScheduler``.

    Supports 21-parameter FSRS-6 (trainable forgetting decay ``w20`` and short-term
    same-day saturation ``w19``) while preserving full backward compatibility with
    legacy 19-parameter FSRS-5 saved weight vectors.
    """

    def __init__(
        self,
        *,
        desired_retention: float = DEFAULT_DESIRED_RETENTION,
        interval_sequences: Mapping[KnowledgeType, Sequence[float]] | None = None,
        weights: Sequence[float] | None = None,
    ) -> None:
        super().__init__(
            desired_retention=desired_retention,
            interval_sequences=interval_sequences,
        )
        self.weights = normalize_fsrs_weights(weights)
        self._decay: float = fsrs_decay_for_weights(self.weights)

    def _stability_from_interval(self, interval_days: float, desired_retention: float) -> float:
        return fsrs_stability_from_interval(interval_days, desired_retention, decay=self._decay)

    def _interval_from_stability(self, stability: float, desired_retention: float) -> float:
        return fsrs_next_interval(stability, desired_retention, decay=self._decay)

    def _initial_d10(self, grade: int) -> float:
        w = self.weights
        return min(10.0, max(1.0, w[4] - math.exp(w[5] * (grade - 1)) + 1.0))

    def get_initial_state(
        self,
        knowledge_type: KnowledgeType,
        *,
        now: float | None = None,
        desired_retention: float | None = None,
    ) -> RepetitionState:
        moment = time.time() if now is None else validate_review_time(now)
        desired = (
            self.desired_retention
            if desired_retention is None
            else validate_desired_retention(desired_retention)
        )
        intervals = self._rounds(knowledge_type)
        first_interval = float(intervals[0])
        prior_mult = _FSRS_TYPE_STABILITY_PRIOR.get(knowledge_type, 1.0)
        stability = max(0.1, self.weights[2] * prior_mult)
        initial_interval = (
            0.0 if first_interval == 0 else fsrs_next_interval(stability, desired, decay=self._decay)
        )
        return RepetitionState(
            interval_index=0,
            consecutive_correct=0,
            consecutive_wrong=0,
            next_review_at=moment + initial_interval * self._seconds_per_unit(),
            difficulty=_TYPE_DIFFICULTY[knowledge_type],
            stability=stability,
            retrievability=1.0,
            desired_retention=desired,
            review_count=0,
            lapse_count=0,
            last_review_at=None,
            last_scheduled_at=moment,
            scheduled_after_failure=False,
            effective_anchor_at=None,
            last_explicit_stability=None,
            consecutive_implicit_count=0,
            last_fire_credit_at=None,
        )

    def retrievability(self, state: RepetitionState, *, now: float | None = None) -> float:
        moment = time.time() if now is None else validate_review_time(now)
        validate_review_count(state.review_count)
        validate_desired_retention(state.desired_retention)
        stability = max(state.stability, _EPS)
        eff = _effective_anchor(state.last_review_at, state.effective_anchor_at)
        anchor = eff if eff is not None else state.next_review_at
        elapsed_days = max(0.0, (moment - anchor) / self._seconds_per_unit())
        return fsrs_power_forgetting_curve(elapsed_days, stability, decay=self._decay)

    def schedule_review(
        self,
        state: RepetitionState,
        knowledge_type: KnowledgeType,
        evidence: LearningEvidence,
        *,
        now: float | None = None,
    ) -> RepetitionState:
        event_moment = validate_review_time(evidence.timestamp if now is None else now)
        validate_review_count(state.review_count)
        validate_desired_retention(state.desired_retention)
        self.hydrate(state, knowledge_type)
        if evidence.source == "fire_implicit":
            return self.apply_fire_credit(state, knowledge_type, evidence, now=now)
        moment = (
            max(event_moment, state.last_review_at)
            if state.last_review_at is not None
            else event_moment
        )
        quality = _resolved_quality(evidence)
        grade = _quality_to_fsrs_grade(quality)
        intervals = self._rounds(knowledge_type)
        max_index = len(intervals) - 1

        unit = self._seconds_per_unit()
        previous_stability = max(state.stability, 0.1)
        explicit_elapsed = (
            max(0.0, moment - state.last_review_at) / unit
            if state.last_review_at is not None
            else 0.0
        )
        eff_anchor = _effective_anchor(state.last_review_at, state.effective_anchor_at)
        memory_elapsed = (
            max(0.0, moment - eff_anchor) / unit
            if eff_anchor is not None
            else explicit_elapsed
        )
        same_session_days = min(
            _SAME_SESSION_DAYS,
            fsrs_next_interval(previous_stability, DEFAULT_DESIRED_RETENTION) * 0.5,
        )

        # Preserve same-session anti-grinding & formative repair semantics (#1541, #1781)
        if state.last_review_at is not None and explicit_elapsed < same_session_days:
            if grade >= 2:
                state.review_count += 1
                state.last_review_at = moment
                state.retrievability = 1.0
                state.consecutive_wrong = 0
                state.last_explicit_stability = float(state.stability)
                state.consecutive_implicit_count = 0
                state.effective_anchor_at = None
                return state
            if state.scheduled_after_failure and (
                evidence.result == "partial" or evidence.assessment_type == "qualitative"
            ):
                state.review_count += 1
                state.last_review_at = moment
                state.retrievability = max(quality, 0.2)
                state.last_explicit_stability = float(state.stability)
                state.consecutive_implicit_count = 0
                state.effective_anchor_at = None
                return state

        w = self.weights
        prior_mult = _FSRS_TYPE_STABILITY_PRIOR.get(knowledge_type, 1.0)

        if state.review_count == 0 and state.last_review_at is None:
            # First real graded retrieval initializes S0(G) and D0(G) directly
            d_next = self._initial_d10(grade)
            type_d_bias = (_TYPE_DIFFICULTY[knowledge_type] - 0.3) * 2.5
            d_next = min(10.0, max(1.0, d_next + type_d_bias))
            s_next = max(0.1, w[grade - 1] * prior_mult)
            state.difficulty = _d10_to_norm(d_next)
            state.stability = float(s_next)
        else:
            if grade == 1:
                step_elapsed = max(explicit_elapsed, 0.25)
            else:
                step_elapsed = (
                    max(1.0, memory_elapsed)
                    if explicit_elapsed >= 1.0
                    else max(memory_elapsed, 0.25)
                )
            s_next, d_norm_next, _ = fsrs_step_specimen_memory(
                stability_days=previous_stability,
                difficulty_norm=state.difficulty,
                elapsed_days=step_elapsed,
                grade=grade,
                weights=w,
                overdue_difficulty_protection=True,
            )
            state.difficulty = d_norm_next
            state.stability = s_next

        if grade == 1:
            state.consecutive_wrong += 1
            state.consecutive_correct = 0
            state.lapse_count += 1
            state.retrievability = max(quality, 0.2)
            if state.consecutive_wrong >= 2:
                state.consecutive_wrong = 0
        else:
            state.consecutive_wrong = 0
            state.consecutive_correct += 1
            state.retrievability = 1.0
            if state.consecutive_correct >= 2:
                state.consecutive_correct = 0

        state.review_count += 1
        state.last_review_at = moment
        state.last_scheduled_at = moment
        state.scheduled_after_failure = grade == 1
        state.last_explicit_stability = float(state.stability)
        state.consecutive_implicit_count = 0
        state.effective_anchor_at = None
        interval_days = self._scheduled_interval_days(state, knowledge_type)
        state.next_review_at = moment + interval_days * self._seconds_per_unit()
        state.interval_index = _snap_interval_index(intervals, interval_days, max_index)
        return state


def recommend_cost_aware_retention(
    stability_days: float,
    *,
    review_cost_seconds: float = 25.0,
    lapse_penalty_seconds: float = 120.0,
    days_until_exam: float | None = None,
    weights: Sequence[float] = DEFAULT_FSRS_WEIGHTS,
    min_retention: float = 0.75,
    max_retention: float = 0.96,
) -> dict[str, float]:
    """Lightweight Cost-ADR over FSRS-6 21-param forgetting curve.

    Selects the target retention ``R`` that minimizes expected daily review cost
    per retained knowledge point ``(c_pass + (1 - R) * c_lapse) / (I(R) * R)``,
    with a bounded recall floor when an exam deadline is imminent.
    """
    s = max(float(stability_days), 0.25)
    c_pass = max(1.0, float(review_cost_seconds))
    c_lapse = max(0.0, float(lapse_penalty_seconds))
    lo = validate_desired_retention(max(MIN_DESIRED_RETENTION, float(min_retention)))
    hi = validate_desired_retention(min(MAX_DESIRED_RETENTION, float(max_retention)))
    if lo > hi:
        lo, hi = hi, lo
    decay = fsrs_decay_for_weights(weights)

    if days_until_exam is not None and math.isfinite(days_until_exam) and days_until_exam > 0:
        if days_until_exam <= 7:
            lo = max(lo, min(hi, 0.92))
        elif days_until_exam <= 21:
            lo = max(lo, min(hi, 0.88))

    best_r = lo
    best_cost = float("inf")
    best_interval = fsrs_next_interval(s, lo, decay=decay)
    steps = max(1, int(round((hi - lo) * 100)))
    for i in range(steps + 1):
        r = min(hi, round(lo + i * 0.01, 4))
        interval = fsrs_next_interval(s, r, decay=decay)
        expected_review_cost = c_pass + (1.0 - r) * c_lapse
        daily_cost_per_retained = expected_review_cost / max(_EPS, interval * r)
        if daily_cost_per_retained < best_cost:
            best_cost = daily_cost_per_retained
            best_r = r
            best_interval = interval

    return {
        "desired_retention": round(best_r, 2),
        "recommended_interval_days": round(best_interval, 2),
        "expected_daily_cost_seconds": round(best_cost, 4),
    }


__all__ = [
    "BaselineRetentionScheduler",
    "DEFAULT_FSRS_WEIGHTS",
    "FIRE_PENALTY_ABSOLUTE_SHIELD_DAYS",
    "FIRE_PENALTY_CUMULATIVE_FLOOR_RATIO",
    "FIRE_PENALTY_HIGH_STABILITY_SHIELD_DAYS",
    "FIRE_PENALTY_HOP1_WEIGHT",
    "FIRE_PENALTY_HOP2_WEIGHT",
    "FIRE_PENALTY_MAX_SINGLE_STEP_DECAY",
    "FIRE_PENALTY_MAX_WEIGHT",
    "FSRS_OVERDUE_DIFFICULTY_ANCHOR_OFFSET",
    "FSRS_OVERDUE_DIFFICULTY_MAX_SCALE",
    "FSRS_OVERDUE_DIFFICULTY_MIN_SCALE",
    "FSRS_VERSION",
    "FSRSScheduler",
    "INTERVAL_SEQUENCES",
    "RetentionScheduler",
    "SpacedRepetitionScheduler",
    "compute_fire_fsrs_update",
    "compute_fire_penalty_update",
    "fsrs_decay_for_weights",
    "fsrs_factor_for_decay",
    "fsrs_next_interval",
    "fsrs_overdue_difficulty_scale",
    "fsrs_power_forgetting_curve",
    "fsrs_stability_from_interval",
    "fsrs_step_specimen_memory",
    "recommend_cost_aware_retention",
    "review_sort_key",
]
