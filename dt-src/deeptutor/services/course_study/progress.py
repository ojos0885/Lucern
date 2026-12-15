"""Course study progress. Read previews do not schedule or create anything."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from datetime import time as clock
import time

from pydantic import Field

from .access import check_source, require_study_aids
from .attempt_models import AttemptSource
from .attempt_record import AttemptRecord
from .models import StudyModel
from .paper_models import PaperIndex, PaperOrigin
from .papers import study_papers
from .progress_models import (
    ConfirmCourseReviewPlan,
    CourseProgressUpdateReceipt,
    CourseReadingPoint,
    CourseReviewBudget,
    CourseReviewCounts,
    CourseReviewPlan,
    CourseReviewTask,
    CourseStudyProgress,
    UpdateCourseProgress,
    WithdrawCourseReviewPlan,
)
from .recall import record_recall
from .review_queue import (
    Observation,
    next_task,
    observe,
    prioritize_overdue_rescue_tasks,
    scheduler_for_course,
    summarize,
)
from .store import StudyError, StudyRecords, StudyStore, check_version, digest, uid


class _Order(StudyModel):
    plan_id: str = ""
    previous: str = ""
    confirmed_at: float | None = None
    order: list[AttemptSource] = Field(default_factory=list)


def _key(entry: AttemptSource | PaperOrigin) -> tuple[str, int, int, str]:
    return (entry.material_id, entry.revision, entry.version, entry.item_id)


def _reference(origin: PaperOrigin) -> AttemptSource:
    return AttemptSource(
        material_id=origin.material_id,
        revision=origin.revision,
        version=origin.version,
        item_id=origin.item_id,
    )


def _catalog(index: PaperIndex):
    allowed = {
        _key(row): row
        for paper in index.papers
        if paper.available
        for row in paper.origins
        if row.ready
    }
    # A duplicate paper may be the only reviewed copy of a particular item.
    # Deduplicate by problem, keeping all valid references for explicit choices.
    unique = {}
    for paper in sorted(index.papers, key=lambda p: (p.role != "paper", bool(p.duplicate_of))):
        for row in paper.origins:
            if _key(row) in allowed:
                unique.setdefault(row.identity, row)
    fingerprint = digest(
        [
            [
                [paper.material_id, paper.revision, paper.role, paper.year, paper.version]
                for paper in index.papers
                if paper.available
            ],
            [[list(k), v.identity, v.method] for k, v in allowed.items()],
        ]
    )
    return allowed, unique, fingerprint


def _version(records: StudyRecords, kind: str) -> int:
    row = records.row(kind)
    return row["version"] if row else 0


def _reading_point(store: StudyStore, records: StudyRecords, point: CourseReadingPoint) -> None:
    check_source(store, records.settings()[1], point)
    if point.lesson_id and not any(x.id == point.lesson_id for x in store.course.syllabus):
        raise StudyError("lesson_changed", 409)


def _order(records: StudyRecords) -> _Order:
    return records.get("review-order", _Order) or _Order()


def _plan(records: StudyRecords, allowed) -> CourseReviewPlan:
    raw = _order(records)
    order = [entry for entry in raw.order if _key(entry) in allowed]
    return CourseReviewPlan(
        version=_version(records, "review-order"),
        plan_id=raw.plan_id or None,
        confirmed_at=raw.confirmed_at,
        order=order,
        needs_review=len(order) != len(raw.order),
    )


def _history(records: StudyRecords, index: PaperIndex) -> list[Observation]:
    editions = {
        (p.material_id, p.revision): p.version for p in index.papers if p.available and p.version
    }
    if not editions:
        return []
    rows = []
    for record in records.items("attempt", AttemptRecord):
        key = (record.source.material_id, record.source.revision)
        if version := editions.get(key):
            rows.append(observe(record, version))
    return rows


_PRIORITY = {
    "resume": 0,
    "review_error": 1,
    "retry": 2,
    "delayed": 3,
    "transfer": 4,
    "compare": 5,
    "try_alone": 6,
    "repeat": 7,
    "start": 8,
    "waiting": 9,
}


def _today(
    tasks: list[CourseReviewTask],
    plan: CourseReviewPlan,
    minutes: int,
    *,
    now: float | None = None,
) -> int:
    # Priority proposes an order. An explicit, confirmed choice overrides it.
    # Skip an oversized task instead of hiding later short reviews.
    selected = {_key(item): i for i, item in enumerate(plan.order)}
    for task in tasks:
        task.in_plan = _key(task.source) in selected
    rescue_now = float(now) if now is not None else time.time()
    rescued, rescue_active = prioritize_overdue_rescue_tasks(tasks, now=rescue_now)
    if rescue_active and not plan.plan_id:
        tasks[:] = rescued
    else:
        tasks.sort(
            key=lambda t: (
                bool(plan.plan_id) and not t.in_plan,
                selected.get(_key(t.source), len(selected)),
                _PRIORITY[t.reason],
                t.due_at or 0,
            )
        )
    used = 0
    for task in tasks:
        if task.reason == "waiting" or (plan.plan_id and not task.in_plan):
            continue
        if used + task.minutes <= minutes:
            used += task.minutes
            task.today = True
    return used


def _view(
    store: StudyStore, records: StudyRecords, *, offset: int = 0, limit: int = 30
) -> CourseStudyProgress:
    require_study_aids(records)
    now = time.time()
    index = study_papers(store, records)
    allowed, defaults, catalog_key = _catalog(index)
    plan = _plan(records, allowed)
    for entry in plan.order:
        row = allowed[_key(entry)]
        defaults[row.identity] = row

    budget = records.get("budget", CourseReviewBudget) or CourseReviewBudget()
    reading = records.get("reading", CourseReadingPoint)
    if reading:
        try:
            _reading_point(store, records, reading)
        except StudyError:
            reading = None

    counts = CourseReviewCounts(available=len(defaults))
    history = _history(records, index)
    grouped = defaultdict(list)
    for event in history:
        grouped[event.identity].append(event)
    scheduler, linked = scheduler_for_course(store, records.settings()[1].path_id)
    days_left = (budget.exam_on - date.fromtimestamp(now)).days if budget.exam_on else None
    exam_at = (
        datetime.combine(budget.exam_on, clock.min).timestamp()
        if budget.exam_on and days_left is not None and days_left >= 0
        else None
    )
    tasks = []
    for identity, row in defaults.items():
        group = grouped.get(identity, [])
        summarize(group, counts)
        tasks.append(
            next_task(
                _reference(row), identity, group, now=now, scheduler=scheduler, exam_at=exam_at
            )
        )
    used = _today(tasks, plan, budget.minutes, now=now)
    return CourseStudyProgress(
        catalog_key=catalog_key,
        budget=budget,
        budget_version=_version(records, "budget"),
        reading=reading,
        reading_version=_version(records, "reading"),
        read_at=records.row("reading")["modified"] if reading else None,
        plan=plan,
        counts=counts,
        tasks=tasks,
        history=[row.visit for row in history[offset : offset + limit]],
        history_count=len(history),
        today_minutes=used,
        days_left=days_left,
        server_time=now,
        path_schedule=linked,
    )


def progress(store: StudyStore, *, offset: int = 0, limit: int = 30) -> CourseStudyProgress:
    with store.transaction() as records:
        return _view(store, records, offset=offset, limit=limit)


def save_progress(store: StudyStore, body: UpdateCourseProgress) -> CourseProgressUpdateReceipt:
    with store.transaction(write=True) as records:
        require_study_aids(records)
        replay = bool(records.receipt("progress", body, body.request_id))
        recall = None
        if body.recall:
            recall = record_recall(
                store, records, body.recall, body.base_version, body.request_id, replay=replay
            )
        if not replay:
            if body.reading:
                check_version(body.base_version, _version(records, "reading"))
                _reading_point(store, records, body.reading)
                records.put("reading", body.reading)
            elif body.budget:
                check_version(body.base_version, _version(records, "budget"))
                records.put("budget", body.budget)
            records.record("progress", body, body.request_id)
        receipt = records.row("receipt.progress", body.request_id)
        return CourseProgressUpdateReceipt(
            version=body.base_version + 1, saved_at=receipt["modified"], recall=recall
        )


def confirm_plan(store: StudyStore, body: ConfirmCourseReviewPlan) -> CourseStudyProgress:
    with store.transaction(write=True) as records:
        require_study_aids(records)
        if not records.receipt("review-confirm", body, body.request_id):
            check_version(body.base_version, _version(records, "review-order"))
            allowed, _, key = _catalog(study_papers(store, records))
            if key != body.catalog_key or any(_key(entry) not in allowed for entry in body.order):
                raise StudyError("plan_changed", 409)
            if len({allowed[_key(entry)].identity for entry in body.order}) != len(body.order):
                raise StudyError("duplicate_question")
            updated = _Order(
                plan_id=uid("plan"),
                previous=_order(records).plan_id,
                confirmed_at=time.time(),
                order=body.order,
            )
            records.put("review-plan", updated, updated.plan_id)
            records.put("review-order", updated)
            records.record("review-confirm", body, body.request_id, updated.plan_id)
        return _view(store, records)


def withdraw_plan(store: StudyStore, body: WithdrawCourseReviewPlan) -> CourseStudyProgress:
    with store.transaction(write=True) as records:
        require_study_aids(records)
        if not records.receipt("review-withdraw", body, body.request_id):
            check_version(body.base_version, _version(records, "review-order"))
            current = _order(records)
            if not current.plan_id or current.plan_id != body.plan_id:
                raise StudyError("plan_changed", 409)
            previous = (
                records.require("review-plan", _Order, current.previous)
                if current.previous
                else _Order()
            )
            records.put("review-order", previous)
            records.record("review-withdraw", body, body.request_id)
        return _view(store, records)
