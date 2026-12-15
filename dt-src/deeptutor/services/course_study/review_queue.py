"""Choose one next action per original. Never write course practice into a path."""

from __future__ import annotations

from dataclasses import dataclass

from deeptutor.learning.models import KnowledgeType, LearningEvidence
from deeptutor.learning.pacing import GRADE_BAND_CONFIG
from deeptutor.learning.scheduler import FSRSScheduler, SpacedRepetitionScheduler
from deeptutor.services.practice.retention_engine import BACKLOG_ALERT_THRESHOLD
from deeptutor.services.practice.scheduler import compute_card_retrievability

from .attempt_models import AttemptSource, AttemptVariant
from .attempt_record import AttemptRecord
from .progress_models import CoursePracticeVisit, CourseReviewCounts, CourseReviewTask

DAY = 86_400
SKILL = KnowledgeType.PROCEDURE


@dataclass(frozen=True)
class Observation:
    """Small, answer-free projection of a checked attempt."""

    visit: CoursePracticeVisit
    identity: str
    created_at: float
    practiced_at: float
    variants: tuple[AttemptVariant, ...]


def observe(record: AttemptRecord, current_version: int) -> Observation:
    session = record.session
    result = record.result
    spot = result and result.first_difference
    step_ids = [step.step_id for step in record.exercise.spec.steps]
    final = record.work.final or record.work.responses.get(record.exercise.final_step, "")
    visit = CoursePracticeVisit(
        attempt_id=session.session_id,
        source=record.source,
        number=record.question.number,
        mode=record.mode,
        variant=record.variant,
        status=record.status,
        updated_at=session.updated_at,
        first_exposure=session.unseen,
        focus=session.current_step_index,
        steps=len(step_ids),
        help_count=sum(session.hint_levels_used.values()),
        outcome=result.status if result else None,
        first_difference=step_ids.index(spot.step_id) + 1
        if spot and spot.step_id in step_ids
        else None,
        message=spot.message if spot else "",
        decision=result.decision if result else None,
        superseded=record.source.version != current_version,
        can_carry=record.variant == "original"
        and record.status == "submitted"
        and bool(final.strip()),
    )
    return Observation(
        visit,
        record.origin_identity,
        session.created_at,
        record.submitted_at or session.updated_at,
        tuple(record.exercise.variants),
    )


def summarize(group: list[Observation], counts: CourseReviewCounts) -> None:
    """Chronological within a question, even when a later self-review edited a row."""
    if not group:
        return
    counts.opened += 1
    # One original can be attempted repeatedly, or printed in two papers.
    # The shelf reports how many different originals have been handed in.
    counts.originals_submitted += int(
        any(
            x.visit.variant == "original"
            and x.visit.mode == "independent"
            and x.visit.status == "submitted"
            for x in group
        )
    )
    counts.originals_verified += int(
        any(
            x.visit.variant == "original"
            and x.visit.mode == "independent"
            and x.visit.outcome == "verified"
            for x in group
        )
    )
    last_practice = None
    for event in sorted(group, key=lambda row: row.practiced_at):
        visit = event.visit
        if visit.mode == "example":
            counts.examples += 1
        if visit.help_count:
            counts.used_hints += 1
        if visit.mode == "guided" or visit.status == "left":
            counts.with_help += 1
        if visit.mode != "independent" or visit.status != "submitted":
            continue
        passed = visit.outcome == "verified"
        counts.independent += 1
        counts.verified += int(passed)
        if visit.first_exposure:
            counts.fresh += 1
            counts.fresh_verified += int(passed)
            if visit.variant == "reverse" and passed:
                counts.transfer_verified += 1
            if (
                visit.variant == "delayed"
                and last_practice is not None
                and event.created_at - last_practice >= DAY
            ):
                visit.delayed = True
                counts.delayed += 1
                counts.delayed_verified += int(passed)
        last_practice = event.practiced_at


def scheduler_for_course(store, path_id: str | None) -> tuple[SpacedRepetitionScheduler, bool]:
    if path_id:
        from deeptutor.learning.review_strategy import scheduler_for_path
        from deeptutor.learning.service import LearningService

        from .access import check_path
        from .store import StudyError

        try:
            check_path(store, path_id)
        except (StudyError, PermissionError):
            # The linked path may no longer be visible. Do not read its state.
            pass
        else:
            return scheduler_for_path(LearningService().store, path_id), True
    return FSRSScheduler(), False


def _due(
    events: list[Observation], scheduler: SpacedRepetitionScheduler, exam_at: float | None
) -> float:
    """Replay only independently checked results. A self-rating is not evidence.

    The first retention check uses a 24–72 hour window. After that the
    scheduler's own interval applies. Never call an immediate retry delayed.
    """
    ordered = sorted(events, key=lambda e: e.practiced_at)
    last = ordered[-1].practiced_at
    state = scheduler.get_initial_state(SKILL, now=ordered[0].practiced_at)
    for event in ordered:
        entry = event.visit
        if entry.outcome not in ("verified", "revise") or entry.decision == "dispute":
            continue
        evidence = LearningEvidence(
            evidence_id=entry.attempt_id,
            question_id=entry.source.item_id,
            knowledge_point_id=event.identity,
            timestamp=event.practiced_at,
            source="course_study",
            assessment_type="review",
            result="correct" if entry.outcome == "verified" else "incorrect",
            hints_used=int(entry.help_count or 0),
        )
        state = scheduler.schedule_review(state, SKILL, evidence, now=event.practiced_at)
    due = max(last + DAY, state.next_review_at)
    if not any(x.visit.delayed for x in events):
        due = min(last + 3 * DAY, due)
    # Assisted-pass FIRe guard: a hint-assisted pass never skips a near-term
    # independent verification window (<= 2 days).
    latest_entry = ordered[-1].visit
    if latest_entry.outcome == "verified" and int(latest_entry.help_count or 0) > 0:
        due = min(due, last + 2 * DAY)
    if exam_at is not None and exam_at > last:
        due = max(last + DAY, min(due, exam_at))
    return due


def prioritize_overdue_rescue_tasks(
    tasks: list[CourseReviewTask],
    *,
    now: float,
    backlog_threshold: int = BACKLOG_ALERT_THRESHOLD,
    grade_band: str = "university",
) -> tuple[list[CourseReviewTask], bool]:
    """Order overdue course-study tasks by forgetting risk when backlog pressure spikes.

    Bridges ``course_study`` to ``pacing`` (grade-band target retention) and
    ``retention_engine`` (overdue rescue threshold) without mutating stored FSRS state.
    """
    overdue = [
        t for t in tasks if t.due_at is not None and t.due_at <= now and t.reason != "waiting"
    ]
    if len(overdue) < max(1, int(backlog_threshold)):
        return tasks, False

    band_cfg = GRADE_BAND_CONFIG.get(grade_band) or GRADE_BAND_CONFIG["university"]
    target_r = float(band_cfg.target_retention)

    def _risk_key(task: CourseReviewTask) -> tuple[int, float, float]:
        if task.due_at is None or task.due_at > now:
            return (1, 1.0, float(task.due_at or 0.0))
        overdue_days = max(0.0, (now - task.due_at) / DAY)
        # Approximate retrievability drop via retention_engine / FSRS-6 power-law helper
        est_stability = max(1.0, 2.0 / max(0.05, 1.0 - target_r))
        retr = compute_card_retrievability(
            {
                "stability": est_stability,
                "interval_days": est_stability,
                "last_review_at": task.due_at - est_stability * DAY,
            },
            now,
        )
        return (0, retr, -overdue_days)

    ordered = sorted(tasks, key=_risk_key)
    return ordered, True


def next_task(
    source: AttemptSource,
    identity: str,
    group: list[Observation],
    *,
    now: float,
    scheduler: SpacedRepetitionScheduler,
    exam_at: float | None,
) -> CourseReviewTask:
    task = CourseReviewTask(
        source=source,
        identity=identity,
        reason="start",
        mode="example",
        variant="original",
        minutes=8,
    )
    if not group:
        return task
    # A later glance at the worked example is useful history but cannot
    # destroy a pending draft, a demonstrated error or a scheduled check.
    evidence = [event for event in group if event.visit.mode != "example"]
    last = max(evidence or group, key=lambda x: x.practiced_at)
    visit = last.visit
    task.latest = visit
    if visit.mode == "guided" and visit.status == "working" and not visit.superseded:
        task.reason = "resume"
        task.mode = "guided"
        task.variant = visit.variant
        task.attempt_id = visit.attempt_id
        task.minutes = 5
        return task
    if (
        visit.decision in ("dispute", "revisit")
        or visit.outcome == "revise"
        or (visit.outcome == "review" and visit.decision != "understood")
    ):
        if visit.decision == "revisit" or (
            visit.outcome == "revise" and visit.decision != "dispute"
        ):
            task.reason = "review_error" if visit.first_difference else "retry"
            task.mode = "guided"
        else:
            task.reason = "compare"
            task.attempt_id = visit.attempt_id
        task.variant = visit.variant
        task.minutes = 5
        return task
    independent = [
        x for x in group if x.visit.mode == "independent" and x.visit.status == "submitted"
    ]
    task.mode = "independent"
    task.minutes = 6
    if visit.status == "left" or visit.mode != "independent" or not independent:
        task.reason = "try_alone"
        task.variant = visit.variant
        return task
    variants = {variant for x in group for variant in x.variants}
    due = _due(independent, scheduler, exam_at)
    task.due_at = due
    if "delayed" in variants and due <= now:
        task.reason = "delayed"
        task.variant = "delayed"
        task.minutes = 4
    elif "reverse" in variants and not any(x.visit.variant == "reverse" for x in independent):
        task.reason = "transfer"
        task.variant = "reverse"
    elif due <= now:
        task.reason = "repeat"
    else:
        task.reason = "waiting"
        task.variant = "delayed" if "delayed" in variants else "original"
    return task
