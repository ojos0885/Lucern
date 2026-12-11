"""Reflect a committed Mastery correction or void in the scoped immutable ledger."""

import time

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .identity import scope_keys
from .outbox import drain_cognitive_outbox
from .practice import scoped_event_id
from .store import EVENT_FIELDS, _rows, append_cognitive_evidence


def reconcile_mastery_repair(db_path, *, path_id, details):
    user, workspace = scope_keys(None, None)
    with open_sqlite(db_path) as conn:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='cognitive_evidence_log'"
        ).fetchone():
            return
        conn.execute("BEGIN IMMEDIATE")
        source = details["question_id"]
        rows = _rows(
            conn.execute(
                """SELECT * FROM cognitive_evidence_log WHERE user_id=? AND workspace_id=?
                   AND path_id=? AND source_brain IN ('mastery_path','fire_implicit') AND source_ref_id=?
                   AND voided_at IS NULL AND event_kind!='undo_reversal' ORDER BY observed_at,event_id""",
                (user, workspace, path_id, source),
            )
        )
        corrected = details.get("is_correct")
        for row in rows:
            if row["event_kind"] == "fire_credit":
                if details["action"] == "correct" and corrected is True:
                    continue
            elif details["action"] == "correct" and (
                corrected is None or row["is_correct"] == int(corrected)
            ):
                continue
            original = row["event_id"]
            change = scoped_event_id(
                user, workspace, "mastery-repair", (original, details["action"], corrected)
            )
            append_cognitive_evidence(
                conn,
                user_id=user,
                workspace_id=workspace,
                event={
                    "event_id": change,
                    "kc_id": row["kc_id"],
                    "source_brain": row["source_brain"],
                    "path_id": path_id,
                    "source_ref_id": source,
                    "event_kind": "undo_reversal",
                    "material_id": row["material_id"],
                    "observed_at": time.time(),
                    "reverses": original,
                },
            )
            if details["action"] == "correct" and row["event_kind"] != "fire_credit":
                replacement = {key: row[key] for key in EVENT_FIELDS if row[key] is not None}
                replacement.update(
                    event_id=scoped_event_id(user, workspace, "corrected", change),
                    is_correct=int(corrected),
                    fsrs_rating=3 if corrected else 1,
                    score=float(corrected),
                )
                append_cognitive_evidence(
                    conn, user_id=user, workspace_id=workspace, event=replacement
                )
    drain_cognitive_outbox(db_path, user_id=user, workspace_id=workspace)
