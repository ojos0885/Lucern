"""Replay cognitive state into Mastery after the evidence transaction has completed."""

import json
import time

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .identity import follow_kc, scope_keys
from .schema import ensure_cognition_schema
from .store import _rows, rebuild_kc_projections


def _apply_to_mastery(path_id, objective_id, state, sequence, *, store):
    from deeptutor.learning.models import ErrorRecord, ErrorType, RepetitionState, ReviewTask
    from deeptutor.learning.policy import QUALITATIVE_TYPES, gate_threshold

    with store.transaction(path_id) as tx:
        baseline = tx.accept_cognitive_projection(objective_id, sequence)
        if baseline is None:
            return
        progress = tx.progress
        objective = next(
            (
                kp
                for module in progress.modules
                for kp in module.knowledge_points
                if kp.id == objective_id
            ),
            None,
        )
        if objective is None:
            raise LookupError("The linked mastery objective is unavailable")
        lapse_id = f"rev_lapse_{objective_id}"
        record = next((entry for entry in progress.error_records if entry.id == lapse_id), None)
        lapses = state["fsrs_consecutive_lapses"]
        warning = baseline.get("warning") if state["total_attempts"] == 0 else (lapses or None)
        if warning:
            progress.review_decay_warnings[objective_id] = warning
        else:
            progress.review_decay_warnings.pop(objective_id, None)
        prior_error = baseline.get("error")
        if state["fsrs_lapses"]:
            if record is None:
                record = ErrorRecord(
                    id=lapse_id,
                    question_id=state["first_lapse_event_id"],
                    knowledge_point_id=objective_id,
                    module_id=objective.module_id,
                    error_type=ErrorType.UNDERSTANDING_DEVIATION,
                    created_at=state["first_lapse_at"],
                )
                progress.error_records.append(record)
            elif not prior_error:
                # Undo can change which evidence first opened the lapse.
                record.question_id = state["first_lapse_event_id"]
                record.created_at = state["first_lapse_at"]
            record.status = state["lapse_review_status"]
        else:
            progress.error_records = [
                entry for entry in progress.error_records if entry.id != lapse_id
            ]
            if prior_error:
                restored = ErrorRecord(**prior_error)
                if state["verified_attempts"] and restored.status != "graduated":
                    restored.status = state["lapse_review_status"]
                progress.error_records.append(restored)
        qualitative = baseline.get("qualitative")
        if objective.type in QUALITATIVE_TYPES:
            if lapses >= 2:
                qualitative = False
            elif state["qualitative_status"] == "confirmed":
                qualitative = True
            elif state["qualitative_status"] == "revoked" and baseline.get("qualitative") is None:
                qualitative = False
        if qualitative is None:
            progress.qualitative_mastery.pop(objective_id, None)
        else:
            progress.qualitative_mastery[objective_id] = qualitative
        if state["total_attempts"] == 0:
            if baseline["mastery"] is None:
                progress.mastery_levels.pop(objective_id, None)
            else:
                progress.mastery_levels[objective_id] = baseline["mastery"]
            if baseline["repetition"] is None:
                progress.repetition_states.pop(objective_id, None)
            else:
                progress.repetition_states[objective_id] = RepetitionState(**baseline["repetition"])
            progress.review_queue = [
                t for t in progress.review_queue if t.knowledge_point_id != objective_id
            ]
            progress.review_queue.extend(ReviewTask(**data) for data in baseline.get("tasks", []))
            tx.touch()
            return
        if state["epistemic_tier"] in {
            "mastered_fresh",
            "mastered_decaying",
            "self_claimed",
        }:
            progress.mastery_levels[objective_id] = max(0.9, state["acquisition_score"])
        elif lapses >= 2:
            progress.mastery_levels[objective_id] = min(0.65, state["acquisition_score"])
        elif not state["verified_attempts"] and baseline["mastery"] is not None:
            progress.mastery_levels[objective_id] = baseline["mastery"]
        elif baseline["mastery"] is not None and baseline["mastery"] >= gate_threshold(
            objective.type
        ):
            progress.mastery_levels[objective_id] = baseline["mastery"]
        else:
            progress.mastery_levels[objective_id] = min(
                gate_threshold(objective.type) - 0.001, state["acquisition_score"]
            )
        if state["last_evidence_at"] is not None and state["fsrs_due_at"] is not None:
            existing = progress.repetition_states.get(objective_id)
            values = existing.model_dump() if existing else {}
            values.update(
                next_review_at=state["fsrs_due_at"],
                last_review_at=state["last_verified_at"],
                stability=state["fsrs_stability_days"],
                difficulty=(state["fsrs_difficulty_d10"] - 1) / 9,
                consecutive_wrong=state["fsrs_consecutive_lapses"],
                lapse_count=state["fsrs_lapses"],
                review_count=state["fsrs_reps"],
            )
            progress.repetition_states[objective_id] = RepetitionState(**values)
        else:
            # An unverified answer carries no due date. Preserve the existing
            # task, including after Undo removes the last verified review.
            if baseline.get("repetition"):
                progress.repetition_states[objective_id] = RepetitionState(**baseline["repetition"])
            else:
                progress.repetition_states.pop(objective_id, None)
            progress.review_queue = [
                task for task in progress.review_queue if task.knowledge_point_id != objective_id
            ]
            progress.review_queue.extend(ReviewTask(**task) for task in baseline.get("tasks", []))
            tx.touch()
            return
        rep = progress.repetition_states.get(objective_id)
        tasks = [t for t in progress.review_queue if t.knowledge_point_id == objective_id]
        if rep:
            if tasks:
                for task in tasks:
                    task.due_at = rep.next_review_at
                    task.state = rep.model_copy(deep=True)
            else:
                progress.review_queue.append(
                    ReviewTask(
                        id=f"review_{objective_id}",
                        knowledge_point_id=objective_id,
                        knowledge_type=objective.type,
                        due_at=rep.next_review_at,
                        priority=1,
                        state=rep.model_copy(deep=True),
                    )
                )
        else:
            progress.review_queue = [
                task for task in progress.review_queue if task.knowledge_point_id != objective_id
            ]
        tx.touch()


def drain_cognitive_outbox(db_path, *, user_id, workspace_id, store=None, limit=100):
    user, workspace = scope_keys(user_id, workspace_id)
    with open_sqlite(db_path) as conn:
        ensure_cognition_schema(conn)
        pending = _rows(
            conn.execute(
                """SELECT o.outbox_id,o.target_id,o.payload_json FROM cognitive_projection_outbox o
              WHERE o.status='pending' AND o.target_store='mastery_sqlite' AND o.user_id=? AND o.workspace_id=?
              ORDER BY o.outbox_id LIMIT ?""",
                (user, workspace, min(1000, max(1, limit))),
            )
        )
    if pending and store is None:
        from deeptutor.learning.storage import LearningStore

        store = LearningStore()
    applied = 0
    for item in pending:
        details = json.loads(item["payload_json"])
        with open_sqlite(db_path) as conn:
            kc = follow_kc(conn, user, workspace, details["kc_id"])
            rows = _rows(
                conn.execute(
                    """SELECT s.* FROM learner_kc_state s WHERE s.user_id=? AND s.workspace_id=? AND s.kc_id=?""",
                    (user, workspace, kc),
                )
            )
            if rows and (
                rows[0]["verified_attempts"]
                and not rows[0]["lapse_review_status"]
                or rows[0]["fsrs_lapses"]
                and not rows[0]["first_lapse_event_id"]
            ):
                # Rebuild pre-upgrade projections from the original evidence on first delivery.
                rows[0] = rebuild_kc_projections(
                    conn, user_id=user, workspace_id=workspace, kc_id=kc
                )
        try:
            if not rows:
                raise LookupError("The source projection is unavailable")
            _apply_to_mastery(
                details["path_id"], details["objective_id"], rows[0], item["outbox_id"], store=store
            )
        except Exception as exc:
            with open_sqlite(db_path) as conn:
                conn.execute(
                    "UPDATE cognitive_projection_outbox SET attempts=attempts+1,last_error=? WHERE outbox_id=? AND status='pending'",
                    (type(exc).__name__, item["outbox_id"]),
                )
            continue
        with open_sqlite(db_path) as conn:
            conn.execute(
                "UPDATE cognitive_projection_outbox SET status='applied',attempts=attempts+1,last_error='',applied_at=? WHERE outbox_id=? AND status='pending'",
                (time.time(), item["outbox_id"]),
            )
        applied += 1
    return applied
