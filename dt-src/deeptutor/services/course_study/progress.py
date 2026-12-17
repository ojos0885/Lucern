"""Course study progress. Read previews do not schedule or create anything."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from datetime import time as clock
import time

from pydantic import Field

from .access import check_source, require_study_aids
from .attempt_models import AttemptSource
from .attempt_record import AttemptRecord
from .models import StudyModel
from .outline import current_outline_for_playbook
from .paper_models import PaperEdition, PaperIndex, PaperOrigin
from .papers import study_papers
from .playbook import grade_recognition_submission, parse_natural_plan_adjustment
from .playbook_models import (
    PlanAdjustmentState,
    RecognitionDrillReceipt,
    RecognitionStats,
)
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
    adjustment_order: list[AttemptSource] | None = None,
) -> int:
    # Priority proposes an order. An explicit, confirmed choice overrides it.
    # Skip an oversized task instead of hiding later short reviews.
    selected = {_key(item): i for i, item in enumerate(plan.order)}
    for task in tasks:
        task.in_plan = _key(task.source) in selected
    rescue_now = float(now) if now is not None else time.time()
    rescued, rescue_active = prioritize_overdue_rescue_tasks(tasks, now=rescue_now)
    adj_rank = (
        {_key(item): i for i, item in enumerate(adjustment_order)}
        if adjustment_order and not plan.plan_id
        else None
    )
    if adj_rank is not None:
        tasks.sort(
            key=lambda t: (
                0 if _key(t.source) in adj_rank else 1,
                adj_rank.get(_key(t.source), len(adj_rank)),
                _PRIORITY[t.reason],
                t.due_at or 0,
            )
        )
    elif rescue_active and not plan.plan_id:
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
        if adj_rank is not None and _key(task.source) not in adj_rank:
            continue
        if used + task.minutes <= minutes:
            used += task.minutes
            task.today = True
    return used


def _active_adjustment(records: StudyRecords) -> PlanAdjustmentState | None:
    adj = records.get("plan-adjustment", PlanAdjustmentState)
    return adj if adj and adj.instruction else None


def _paper_editions(records: StudyRecords, index: PaperIndex) -> dict[str, PaperEdition]:
    editions: dict[str, PaperEdition] = {}
    for paper in index.papers:
        if paper.available and paper.version:
            edition = records.get("paper", PaperEdition, paper.material_id)
            if edition and edition.revision == paper.revision:
                editions[paper.material_id] = edition
    return editions


def _view(
    store: StudyStore, records: StudyRecords, *, offset: int = 0, limit: int = 30
) -> CourseStudyProgress:
    require_study_aids(records)
    now = time.time()
    index = study_papers(store, records, include_playbook=False)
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
    adjustment = _active_adjustment(records)
    adjustment_order = (
        [s for s in adjustment.reordered_task_sources if _key(s) in allowed]
        if adjustment and not plan.plan_id and adjustment.reordered_task_sources
        else None
    )
    used = _today(tasks, plan, budget.minutes, now=now, adjustment_order=adjustment_order or None)
    stats = records.get("recognition-stats", RecognitionStats)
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
        plan_adjustment=adjustment,
        plan_adjustment_version=_version(records, "plan-adjustment"),
        recognition_stats=stats,
    )


def progress(store: StudyStore, *, offset: int = 0, limit: int = 30) -> CourseStudyProgress:
    with store.transaction() as records:
        return _view(store, records, offset=offset, limit=limit)


def save_progress(store: StudyStore, body: UpdateCourseProgress) -> CourseProgressUpdateReceipt:
    if body.plan_adjustment and body.plan_adjustment.preview_only:
        with store.transaction() as records:
            require_study_aids(records)
            _, settings = records.settings()
            index = study_papers(store, records, include_playbook=False)
            editions = _paper_editions(records, index)
            outline = current_outline_for_playbook(store, records, settings)
            budget = records.get("budget", CourseReviewBudget) or CourseReviewBudget()
            days_left = (
                (budget.exam_on - date.fromtimestamp(time.time())).days if budget.exam_on else None
            )
            parsed = parse_natural_plan_adjustment(
                body=body.plan_adjustment,
                course_title=store.course.name,
                papers=index.papers,
                editions=editions,
                outline=outline,
                default_daily_minutes=budget.minutes,
                days_left=days_left,
            )
            return CourseProgressUpdateReceipt(
                version=_version(records, "plan-adjustment"),
                saved_at=time.time(),
                plan_adjustment=parsed,
            )

    with store.transaction(write=True) as records:
        require_study_aids(records)
        replay = bool(records.receipt("progress", body, body.request_id))
        recall = None
        plan_adj: PlanAdjustmentState | None = None
        rec_receipt: RecognitionDrillReceipt | None = None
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
            elif body.plan_adjustment:
                check_version(body.base_version, _version(records, "plan-adjustment"))
                if body.plan_adjustment.reset:
                    plan_adj = PlanAdjustmentState(
                        instruction="",
                        summary="",
                        updated_at=time.time(),
                    )
                    records.put("plan-adjustment", plan_adj)
                else:
                    _, settings = records.settings()
                    index = study_papers(store, records, include_playbook=False)
                    editions = _paper_editions(records, index)
                    outline = current_outline_for_playbook(store, records, settings)
                    budget = records.get("budget", CourseReviewBudget) or CourseReviewBudget()
                    days_left = (
                        (budget.exam_on - date.fromtimestamp(time.time())).days
                        if budget.exam_on
                        else None
                    )
                    plan_adj = parse_natural_plan_adjustment(
                        body=body.plan_adjustment,
                        course_title=store.course.name,
                        papers=index.papers,
                        editions=editions,
                        outline=outline,
                        default_daily_minutes=budget.minutes,
                        days_left=days_left,
                    )
                    records.put("plan-adjustment", plan_adj)
                    if plan_adj.days_limit is not None or plan_adj.daily_minutes is not None:
                        next_budget = CourseReviewBudget(
                            minutes=plan_adj.daily_minutes
                            if plan_adj.daily_minutes is not None
                            else budget.minutes,
                            exam_on=(date.today() + timedelta(days=plan_adj.days_limit))
                            if plan_adj.days_limit is not None
                            else budget.exam_on,
                        )
                        records.put("budget", next_budget)
            elif body.recognition:
                _, settings = records.settings()
                index = study_papers(store, records, include_playbook=False)
                editions = _paper_editions(records, index)
                outline = current_outline_for_playbook(store, records, settings)
                stats = records.get("recognition-stats", RecognitionStats) or RecognitionStats()
                rec_receipt, next_stats = grade_recognition_submission(
                    submission=body.recognition,
                    papers=index.papers,
                    editions=editions,
                    outline=outline,
                    stats=stats,
                )
                records.put("recognition-stats", next_stats)
                records.put("recognition-receipt", rec_receipt, body.request_id)
            records.record("progress", body, body.request_id)
        else:
            if body.plan_adjustment:
                plan_adj = records.get("plan-adjustment", PlanAdjustmentState)
            elif body.recognition:
                rec_receipt = records.get("recognition-receipt", RecognitionDrillReceipt, body.request_id)
        receipt = records.row("receipt.progress", body.request_id)
        return CourseProgressUpdateReceipt(
            version=body.base_version + 1,
            saved_at=receipt["modified"],
            recall=recall,
            plan_adjustment=plan_adj,
            recognition=rec_receipt,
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


_COURSE_TASK_REASON_ZH: dict[str, str] = {
    "resume": "继续未完成的课程真题草稿",
    "review_error": "复盘上次真题错因",
    "retry": "重新挑战课程真题",
    "delayed": "到期延时巩固检验",
    "transfer": "变式迁移检验",
    "compare": "对照核验解题步骤",
    "try_alone": "独立重做课程真题",
    "repeat": "到期真题复练",
    "start": "已排入今日课程计划",
}


def summarize_due_course_study_tasks(
    *,
    course_id: str = "",
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
    courses: object | None = None,
    reader: object | None = None,
) -> dict[str, object]:
    """Read-only aggregation of due course_study review tasks for the global daily review pool.

    Strictly fail-closed: respects reading surface ACL, skips courses under strict lock
    or active independent attempt lock, and never writes to ``study-v1.sqlite3``.
    """
    from deeptutor.multi_user.learning_access import assert_learning_surface
    from deeptutor.services.courses import CourseNotFoundError, get_course_service

    from .store import is_locked

    empty = {
        "due": 0,
        "overdue": 0,
        "estimate_minutes": 0,
        "next_due_at": None,
        "items": [],
    }
    try:
        assert_learning_surface("reading")
        if is_locked():
            return empty
        svc = courses if courses is not None else get_course_service()
        if course_id:
            try:
                course_list = [svc.get(course_id)]
            except CourseNotFoundError:
                return empty
        else:
            course_list = [
                c for c in svc.list_courses() if getattr(c, "status", "active") != "archived"
            ]
    except Exception:
        return empty

    moment = float(now) if now is not None else time.time()
    due_total = 0
    overdue_total = 0
    est_minutes = 0
    earliest_next: float | None = None
    items: list[dict[str, object]] = []

    for course in course_list:
        try:
            cstore = StudyStore(course.id, courses=svc, reader=reader)
            with cstore.transaction() as records:
                view = _view(cstore, records, limit=0)
        except (StudyError, PermissionError):
            continue
        except Exception:
            continue

        for task in view.tasks:
            mat_id = task.source.material_id
            if allowed_material_ids is not None and mat_id not in allowed_material_ids:
                continue
            if task.reason == "waiting":
                if task.due_at is not None and (earliest_next is None or task.due_at < earliest_next):
                    earliest_next = float(task.due_at)
                continue
            # Unopened items ("start") only enter the global due badge when explicitly
            # confirmed in today's course review plan (avoiding unseen-import badge noise).
            if task.reason == "start":
                if not (task.in_plan and task.today):
                    continue
            elif task.due_at is not None and float(task.due_at) > moment:
                if earliest_next is None or float(task.due_at) < earliest_next:
                    earliest_next = float(task.due_at)
                continue

            due_total += 1
            if task.due_at is not None and float(task.due_at) < moment - 86_400:
                overdue_total += 1
            est_minutes += max(1, int(task.minutes or 5))

            q_label = (
                f"{course.name} · 第 {task.latest.number} 题"
                if task.latest is not None and str(task.latest.number or "").strip()
                else f"{course.name} · 课程真题复练"
            )
            items.append(
                {
                    "kind": "course_study",
                    "id": f"cs:{course.id}:{mat_id}:{task.source.item_id}",
                    "course_id": course.id,
                    "course_name": course.name,
                    "material_id": mat_id,
                    "kc_id": f"course:{course.id}",
                    "kc_label": course.name,
                    "title": q_label[:90],
                    "subtitle": _COURSE_TASK_REASON_ZH.get(task.reason, "课程真题复练"),
                    "reason": task.reason,
                    "minutes": max(1, int(task.minutes or 5)),
                    "due_at": task.due_at,
                    "retrievability": None,
                    "p_mastery": None,
                    "href": f"/courses/{course.id}",
                }
            )

    return {
        "due": due_total,
        "overdue": overdue_total,
        "estimate_minutes": est_minutes,
        "next_due_at": earliest_next,
        "items": items,
    }
