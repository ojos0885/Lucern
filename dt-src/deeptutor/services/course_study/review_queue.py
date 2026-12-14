"""Choose one next action per original. Never write course practice into a path."""

from __future__ import annotations

from dataclasses import dataclass

from deeptutor.learning.models import KnowledgeType, LearningEvidence
from deeptutor.learning.scheduler import FSRSScheduler, SpacedRepetitionScheduler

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
        )
        state = scheduler.schedule_review(state, SKILL, evidence, now=event.practiced_at)
    due = max(last + DAY, state.next_review_at)
    if not any(x.visit.delayed for x in events):
        due = min(last + 3 * DAY, due)
    if exam_at is not None and exam_at > last:
        due = max(last + DAY, min(due, exam_at))
    return due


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
