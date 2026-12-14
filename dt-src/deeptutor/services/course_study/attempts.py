"""Atomic actions on one attempt. Project only what the student may see now."""

from __future__ import annotations

from base64 import b64encode
import time

from deeptutor.learning.models import ProblemStepSpec, StepAttemptRecord
from deeptutor.reading.page_render import render_studio_region_png

from .access import IndependentLock, active_attempt, require_study_aids
from .attempt_models import (
    AttemptImage,
    BeginStudyAttempt,
    HintStudyAttempt,
    LeaveStudyAttempt,
    ReviewStudyAttempt,
    StudyAttemptExit,
    StudyAttemptGuide,
    StudyAttemptStep,
    StudyAttemptView,
    StudyWork,
    SubmitStudyAttempt,
    WriteStudyDraft,
)
from .attempt_record import AttemptRecord, load_attempt, new_attempt, source_item
from .checks import check_line, mark_work
from .papers import current_paper, validate_references
from .store import StudyError, StudyRecords, StudyStore, check_version


def _guide(store: StudyStore, records: StudyRecords, record: AttemptRecord) -> StudyAttemptGuide:
    exercise = record.exercise
    reveal = record.mode == "example" or record.status != "working"
    src = record.source
    paper = current_paper(records, src.material_id, src.version)
    item = source_item(paper, src.item_id)
    steps = []
    pick_en = record.language == "en"
    for spec in exercise.spec.steps:
        used = record.session.hint_levels_used.get(spec.step_id, 0)
        hints = [h.prompt_en if pick_en else h.prompt_zh for h in spec.hints]
        steps.append(
            StudyAttemptStep(
                step_id=spec.step_id,
                prompt=spec.prompt_en if pick_en else spec.prompt_zh,
                hints=hints[:used],
                # When reviewing a solution, show the relation used in
                # this step. A working guide must still unlock it explicitly.
                basis=hints[1] if reveal and len(hints) >= 3 else None,
                explanation=hints[-1] if reveal else None,
                latest_check=record.latest.get(spec.step_id),
            )
        )
    result = StudyAttemptGuide(
        method={
            "reverse": ("由原图求峰时刻和宽度比", "Find the peak time and width ratio"),
            "delayed": ("用峰的位置辨别两种变换", "Distinguish transforms by their peaks"),
        }.get(record.variant, (item.method, item.method))[pick_en],
        goal=exercise.goal,
        distinguish=exercise.distinguish,
        principle=exercise.principle,
        steps=steps,
        variants=exercise.variants,
    )
    if reveal:
        result.compact = exercise.spec.final_answer
        result.alternate = exercise.alternate
        result.variation = exercise.variation
        result.diagram = exercise.diagram
        if record.variant == "original":
            validate_references(store, records.settings()[1], [item], False)
            result.solution = item.solution
            result.rubric = item.rubric
    return result


def _view(store: StudyStore, records: StudyRecords, record: AttemptRecord) -> StudyAttemptView:
    # Deliberate allowlist. Even the allowed step labels can give away a method.
    src = record.source
    return StudyAttemptView(
        attempt_id=record.session.session_id,
        version=record.version,
        source=src,
        mode=record.mode,
        variant=record.variant,
        status=record.status,
        question=record.question,
        work=record.work,
        updated_at=record.session.updated_at,
        guide=None if record.independent else _guide(store, records, record),
        result=None if record.independent else record.result,
        superseded=current_paper(records, src.material_id).version != src.version,
    )


def _save(records: StudyRecords, record: AttemptRecord) -> None:
    records.put("attempt", record, record.session.session_id)


def begin_attempt(store: StudyStore, body: BeginStudyAttempt) -> StudyAttemptView:
    with store.transaction(write=True) as records:
        existing = records.receipt("start", body, body.request_id)
        if existing:
            return _view(store, records, load_attempt(store, records, existing))
        require_study_aids(records)
        record = new_attempt(store, records, body)
        key = record.session.session_id
        if record.independent:
            records.put("independent", IndependentLock(attempt_id=key))
        _save(records, record)
        records.record("start", body, body.request_id, key)
        return _view(store, records, record)


def read_attempt(store: StudyStore, attempt_id: str) -> StudyAttemptView:
    with store.transaction() as records:
        return _view(store, records, load_attempt(store, records, attempt_id))


def attempt_area(store: StudyStore, attempt_id: str, area_id: str) -> AttemptImage:
    with store.transaction() as records:
        record = load_attempt(store, records, attempt_id)
        region = record.regions.get(area_id)
        if not region or region.kind == "question":
            raise StudyError("record_not_found", 404)
        material_id = record.source.material_id
    # Render the frozen crop, not the page or any caller-provided rectangle.
    png = render_studio_region_png(
        material_id,
        region.page,
        clip_norm=tuple(region.box),
        dpi=135,
        max_pixels=1_500_000,
        store=store.reader,
    )
    if not png:
        raise StudyError("figure_unavailable", 409)
    with store.transaction() as records:
        load_attempt(store, records, attempt_id)
    return AttemptImage(png=b64encode(png).decode("ascii"))


def _step(record: AttemptRecord, key: str) -> ProblemStepSpec:
    for step in record.exercise.spec.steps:
        if step.step_id == key:
            return step
    raise StudyError("invalid_step")


def _work(record: AttemptRecord, work: StudyWork) -> None:
    if record.independent and (work.responses or work.focus):
        raise StudyError("independent_attempt", 409)
    if work.focus >= len(record.exercise.spec.steps):
        raise StudyError("invalid_step")
    for key in work.responses:
        _step(record, key)
    record.latest = {k: v for k, v in record.latest.items() if v.observed == work.responses.get(k)}
    record.work = work
    record.session.current_step_index = work.focus


def _hint(record: AttemptRecord, step_id: str) -> None:
    if record.independent:
        raise StudyError("independent_attempt", 409)
    session = record.session
    level = session.hint_levels_used.get(step_id, 0) + 1
    if record.mode != "guided" or level > len(_step(record, step_id).hints):
        raise StudyError("no_more_hints")
    session.hint_levels_used[step_id] = level
    if level == 3:
        session.worked_example_revealed = True


def _draft(record: AttemptRecord, body: WriteStudyDraft) -> None:
    _work(record, body.work)
    key = body.check_step
    if not key:
        return
    if record.independent:
        raise StudyError("independent_attempt", 409)
    step = _step(record, key)
    answer = record.work.responses.get(key, "")
    result = check_line(step, answer, record.language)
    record.latest[key] = result
    session = record.session
    if result.outcome in ("match", "mismatch"):
        session.attempts.append(
            StepAttemptRecord(
                step_id=key,
                step_index=step.step_index,
                kc_id=step.kc_id,
                user_answer=answer,
                attempt_number=1 + sum(s.step_id == key for s in session.attempts),
                is_correct=result.outcome == "match",
                assisted=True,
                hint_level_used=session.hint_levels_used.get(key, 0),
            )
        )
        session.attempts = session.attempts[-64:]


def _submit(record: AttemptRecord, work: StudyWork) -> None:
    if record.mode == "example":
        raise StudyError("example_only", 409)
    _work(record, work)
    if not any(v.strip() for v in [work.final, work.reasoning, *work.responses.values()]):
        raise StudyError("empty_answer")
    session = record.session
    record.result = mark_work(
        record.exercise,
        work,
        record.language,
        independent=record.independent,
        first=session.unseen,
        help_count=sum(session.hint_levels_used.values()),
    )
    session.completed = True
    session.independent_pass = record.independent and record.result.status == "verified"
    session.completed_step_ids = list(
        dict.fromkeys(c.step_id for c in record.result.checks if c.outcome == "match")
    )
    record.submitted_at = time.time()
    record.status = "submitted"


def change_attempt(
    store: StudyStore,
    attempt_id: str,
    body: HintStudyAttempt | SubmitStudyAttempt | WriteStudyDraft | ReviewStudyAttempt,
) -> StudyAttemptView:
    with store.transaction(write=True) as records:
        record = load_attempt(store, records, attempt_id)
        operation = f"{type(body).__name__}.{attempt_id}"
        if records.receipt(operation, body, body.request_id):
            return _view(store, records, record)
        check_version(body.base_version, record.version)
        if isinstance(body, ReviewStudyAttempt):
            if record.status != "submitted" or not record.result:
                raise StudyError("attempt_not_submitted", 409)
            record.result.decision = body.decision
            record.result.comment = body.comment
        elif record.status != "working":
            raise StudyError("attempt_closed", 409)
        elif isinstance(body, WriteStudyDraft):
            _draft(record, body)
        elif isinstance(body, HintStudyAttempt):
            _hint(record, body.step_id)
        else:
            _submit(record, body.work)
            if active_attempt(records) == attempt_id:
                records.put("independent", IndependentLock())
        record.version += 1
        record.session.updated_at = time.time()
        _save(records, record)
        records.record(operation, body, body.request_id, attempt_id)
        return _view(store, records, record)


def leave_attempt(store: StudyStore, attempt_id: str, body: LeaveStudyAttempt) -> StudyAttemptExit:
    with store.transaction(write=True) as records:
        operation = f"leave.{attempt_id}"
        if records.receipt(operation, body, body.request_id):
            return StudyAttemptExit(attempt_id=attempt_id)
        # On revocation the student must still be able to release their own lock.
        # This path never returns any work or referenced content.
        record = records.require("attempt", AttemptRecord, attempt_id)
        if not record.independent or active_attempt(records) != attempt_id:
            raise StudyError("attempt_closed", 409)
        if body.base_version is not None:
            check_version(body.base_version, record.version)
        if body.work is not None:
            if body.base_version is None:
                raise StudyError("version_conflict", 409)
            _work(record, body.work)
        record.status = "left"
        record.session.worked_example_revealed = True
        record.session.updated_at = time.time()
        record.version += 1
        records.put("independent", IndependentLock())
        _save(records, record)
        records.record(operation, body, body.request_id, attempt_id)
        return StudyAttemptExit(attempt_id=attempt_id)
