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


def _emit_course_study_fire_credit(
    records: StudyRecords,
    record: AttemptRecord,
    request_id: str,
) -> int:
    """Propagate conservative FIRe implicit credit into ``practice_implicit_credit_events``
    after an independent, unhinted, machine-verified course_study pass.

    Never mutates Mastery Path ``LearningProgress`` or course resources, enforces
    material ACLs fail-closed, and respects the ``consecutive_implicit_count < 2``
    and high-difficulty circuit breakers.
    """
    if (
        record.mode != "independent"
        or not record.session.independent_pass
        or not record.result
        or record.result.status != "verified"
        or sum(record.session.hint_levels_used.values()) > 0
    ):
        return 0

    try:
        from pathlib import Path
        import sqlite3

        from deeptutor.multi_user.learning_access import (
            assigned_reading_material_ids,
            notebook_entry_acl_sql,
        )
        from deeptutor.services.practice.storage import (
            _ensure_review_state_columns,
            ensure_implicit_credit_schema,
        )
        from deeptutor.services.session import get_sqlite_session_store
        from deeptutor.services.storage.sqlite_conn import open_sqlite
    except Exception:
        return 0

    # Gather prerequisite candidate labels / KC IDs from steps & paper item metadata
    candidates: list[str] = []
    for step in record.exercise.spec.steps:
        if getattr(step, "kc_id", ""):
            candidates.append(str(step.kc_id).strip())
    try:
        paper = current_paper(records, record.source.material_id, record.source.version)
        item = source_item(paper, record.source.item_id)
        for concept in getattr(item, "concepts", ()) or ():
            c_txt = str(concept or "").strip()
            if c_txt:
                candidates.append(c_txt)
        method_txt = str(getattr(item, "method", "") or "").strip()
        if method_txt:
            candidates.append(method_txt)
    except Exception:
        pass

    # Expand 1-hop atlas prerequisites when any candidate is a known atlas KC ID
    expanded = list(dict.fromkeys(c for c in candidates if c))
    try:
        from deeptutor.learning.atlas import load_subject_atlas

        seen_subjects: set[str] = set()
        for cand in list(expanded):
            if "." in cand:
                subj = cand.split(".", 1)[0]
                if subj and subj not in seen_subjects:
                    seen_subjects.add(subj)
                    atlas = load_subject_atlas(subj)
                    if atlas:
                        for node in getattr(atlas, "nodes", ()) or ():
                            if getattr(node, "id", "") == cand:
                                for pre in getattr(node, "prerequisites", ()) or ():
                                    pre_id = str(pre or "").strip()
                                    if pre_id and pre_id not in expanded:
                                        expanded.append(pre_id)
    except Exception:
        pass

    norm_cands = [c.casefold() for c in expanded if c]
    if not norm_cands:
        return 0

    try:
        db_path = Path(get_sqlite_session_store().db_path)
    except Exception:
        return 0
    if not db_path.is_file():
        return 0

    now = time.time()
    source_req_id = f"course_study:{record.session.session_id}:{request_id}"
    gamma = 0.35
    credited = 0

    try:
        assigned = assigned_reading_material_ids()
        acl_sql, acl_params = notebook_entry_acl_sql(assigned, alias="n", leading_and=True)
        with open_sqlite(db_path, timeout=4.0) as conn:
            conn.row_factory = sqlite3.Row
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "notebook_entries" not in tables or "practice_review_state" not in tables:
                return 0
            _ensure_review_state_columns(conn)
            ensure_implicit_credit_schema(conn)

            # Optional source entry tied to this paper material (for FK provenance)
            src_row = conn.execute(
                f"SELECT n.id FROM notebook_entries n WHERE n.material_id=? {acl_sql} ORDER BY n.id DESC LIMIT 1",  # nosec B608
                [record.source.material_id, *acl_params],
            ).fetchone()
            src_entry_id = int(src_row["id"]) if src_row is not None else None

            ph = ",".join("?" for _ in norm_cands)
            rows = conn.execute(
                f"""
                SELECT n.id AS entry_id,
                       COALESCE(NULLIF(TRIM(n.knowledge_point_id), ''), TRIM(n.section_title)) AS kp_label,
                       prs.due_at,
                       prs.stability,
                       prs.interval_days,
                       prs.difficulty,
                       COALESCE(prs.lapses, 0) AS lapses,
                       COALESCE(prs.is_mistake, 0) AS is_mistake,
                       COALESCE(prs.suspended, 0) AS suspended,
                       COALESCE(prs.consecutive_implicit_count, 0) AS consecutive_implicit_count,
                       COALESCE(prs.version, 0) AS version,
                       prs.effective_anchor_at
                FROM notebook_entries n
                JOIN practice_review_state prs ON prs.entry_id = n.id
                WHERE (
                    LOWER(TRIM(COALESCE(n.knowledge_point_id, ''))) IN ({ph})
                    OR LOWER(TRIM(COALESCE(n.section_title, ''))) IN ({ph})
                )
                  AND COALESCE(prs.suspended, 0) = 0
                  AND COALESCE(prs.is_mistake, 0) = 0
                  AND COALESCE(prs.consecutive_implicit_count, 0) < 2
                  AND prs.due_at IS NOT NULL
                  {acl_sql}
                ORDER BY prs.due_at ASC
                LIMIT 5
                """,  # nosec B608
                [*norm_cands, *norm_cands, *acl_params],
            ).fetchall()

            for r in rows:
                # Circuit breaker: skip high-difficulty / repeated-lapse prerequisites (speed < 1 proxy)
                diff = float(r["difficulty"]) if r["difficulty"] is not None else 5.0
                if int(r["lapses"] or 0) >= 2 or diff >= 8.5:
                    continue

                tgt_id = int(r["entry_id"])
                exists = conn.execute(
                    "SELECT 1 FROM practice_implicit_credit_events WHERE source_request_id=? AND target_entry_id=?",
                    (source_req_id, tgt_id),
                ).fetchone()
                if exists is not None:
                    continue

                prev_due = float(r["due_at"])
                prev_s = float(r["stability"] or r["interval_days"] or 1.0)
                prev_s = max(0.5, prev_s)
                new_s = round(prev_s * (1.0 + gamma * 0.5), 4)
                delta_days = max(0.5, min(7.0, prev_s * gamma))
                new_due = max(prev_due, now) + delta_days * 86_400.0
                prev_imp = int(r["consecutive_implicit_count"] or 0)
                new_imp = prev_imp + 1
                prev_anchor = r["effective_anchor_at"]
                new_anchor = now
                next_ver = int(r["version"] or 0) + 1
                eff_src_id = src_entry_id if src_entry_id is not None else tgt_id

                conn.execute(
                    """UPDATE practice_review_state
                       SET due_at=?, stability=?, effective_anchor_at=?,
                           consecutive_implicit_count=?, version=?
                       WHERE entry_id=?""",
                    (new_due, new_s, new_anchor, new_imp, next_ver, tgt_id),
                )
                conn.execute(
                    """INSERT INTO practice_implicit_credit_events(
                        source_entry_id, target_entry_id, prereq_kp_id, gamma,
                        prev_due_at, new_due_at, credited_at, source_request_id,
                        target_version, hop_depth,
                        prev_effective_anchor_at, new_effective_anchor_at,
                        prev_stability, new_stability,
                        prev_implicit_count, new_implicit_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        eff_src_id,
                        tgt_id,
                        str(r["kp_label"] or norm_cands[0]),
                        gamma,
                        prev_due,
                        new_due,
                        now,
                        source_req_id,
                        next_ver,
                        1,
                        prev_anchor,
                        new_anchor,
                        prev_s,
                        new_s,
                        prev_imp,
                        new_imp,
                    ),
                )
                credited += 1

            if credited:
                conn.commit()
    except Exception:
        return 0
    return credited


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
        fire_eligible = False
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
            fire_eligible = bool(
                record.mode == "independent"
                and record.session.independent_pass
                and record.result is not None
                and record.result.status == "verified"
                and sum(record.session.hint_levels_used.values()) == 0
            )
            if active_attempt(records) == attempt_id:
                records.put("independent", IndependentLock())
        record.version += 1
        record.session.updated_at = time.time()
        _save(records, record)
        records.record(operation, body, body.request_id, attempt_id)
        if fire_eligible:
            _emit_course_study_fire_credit(records, record, body.request_id)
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
