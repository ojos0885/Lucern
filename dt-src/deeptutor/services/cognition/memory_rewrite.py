"""Apply pending memory audits off the request thread using optimistic text hashes."""

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import json
import logging
import threading
import time

from deeptutor.services.cognition.memory_claims import (
    MemoryScope,
    digest,
    document_entries,
    evidence_conflict,
)
from deeptutor.services.file_io import atomic_write_text
from deeptutor.services.memory import paths

logger = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="memory-audit")
_active = set()
_lock = threading.Lock()


def schedule_rewrites(scope):
    captured = {}
    from deeptutor.services.cognition.memory_documents import scoped_slot

    for key in paths.L3_SLOTS:
        path = paths.l3_file(key)
        captured[("L3", key)] = (
            scoped_slot(path, scope.workspace) if key in {"preferences", "profile"} else path
        )
    with _lock:
        if scope in _active:
            return
        _active.add(scope)

    def run():
        try:
            if MemoryScope.current() == scope:
                drain_rewrites(scope, captured)
        except Exception:
            logger.exception("Deferred memory audit will retry at the next memory read")
        finally:
            with _lock:
                _active.discard(scope)

    return _pool.submit(copy_context().run, run)


def drain_rewrites(scope, documents):
    from deeptutor.services.memory.recording import is_memory_recording_paused

    if is_memory_recording_paused():
        return
    with scope.connect() as conn:
        ids = [
            r[0]
            for r in conn.execute(
                """SELECT outbox_id FROM cognitive_projection_outbox
            WHERE user_id=? AND workspace_id=? AND target_store='memory_audit' AND status='pending'
            ORDER BY outbox_id LIMIT 25""",
                (scope.user, scope.workspace),
            )
        ]
    for job in ids:
        with scope.connect() as conn:
            # All normal memory writes take this database's write lock before the
            # filesystem replacement. A retry sees either the old or the new hash.
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """SELECT o.payload_json,c.raw_text_hash,c.arbitration_status,c.claimed_polarity,c.kc_ids_json,k.display_name
                FROM cognitive_projection_outbox o JOIN memory_claims_index c ON c.claim_id=o.target_id
                JOIN cognitive_evidence_log e ON e.event_id=o.event_id AND e.user_id=o.user_id AND e.workspace_id=o.workspace_id
                JOIN cognitive_kcs k ON k.kc_id=e.kc_id AND k.user_id=e.user_id AND k.workspace_id=e.workspace_id
                WHERE o.outbox_id=? AND o.user_id=? AND o.workspace_id=? AND o.status='pending'
                    AND o.target_store='memory_audit' AND c.user_id=o.user_id AND c.workspace_id=o.workspace_id
                    AND e.voided_at IS NULL AND (? IS NULL OR e.material_id='' OR e.material_id IN (SELECT value FROM json_each(?)))""",
                (
                    job,
                    scope.user,
                    scope.workspace,
                    None if scope.allowed_materials is None else 1,
                    json.dumps(sorted(scope.allowed_materials or ())),
                ),
            ).fetchone()
            if row:
                payload = json.loads(row["payload_json"])
                path = documents.get((payload["layer"], payload["key"]))
                from deeptutor.services.cognition.store import list_kc_snapshot

                states = {
                    s["kc_id"]: s
                    for s in list_kc_snapshot(
                        conn,
                        user_id=scope.user,
                        workspace_id=scope.workspace,
                        allowed_material_ids=scope.allowed_materials,
                        limit=500,
                    )
                }
                linked = json.loads(row["kc_ids_json"])
                valid = (
                    linked
                    and all(k in states for k in linked)
                    and any(
                        evidence_conflict(row["claimed_polarity"], states[k]) == payload["status"]
                        for k in linked
                    )
                )
                if (
                    valid
                    and path
                    and path.is_file()
                    and row["raw_text_hash"] == payload["raw_hash"]
                    and row["arbitration_status"] == payload["status"]
                ):
                    original = path.read_text(encoding="utf8")
                    text = dict(document_entries(original)).get(payload["entry_id"])
                    if text and digest(text) == payload["raw_hash"]:
                        name = row["display_name"][:90]
                        replacement = (
                            f"Review {name} again at its scheduled interval."
                            if payload["status"] == "superseded_by_decay"
                            else f"Verified exercises updated the earlier observation about {name}."
                        )
                        lines = original.splitlines(keepends=True)
                        positions = [
                            i
                            for i, line in enumerate(lines)
                            if text in line
                            and (
                                payload["entry_id"] in line
                                or (
                                    payload["entry_id"].startswith("legacy_")
                                    and line.strip() in {text, "- " + text}
                                )
                            )
                        ]
                        if len(positions) == 1:
                            idx = positions[0]
                            lines[idx] = lines[idx].replace(text, replacement, 1)
                            atomic_write_text(path, "".join(lines))
            conn.execute(
                """UPDATE cognitive_projection_outbox SET status='applied',applied_at=?,attempts=attempts+1
                WHERE outbox_id=? AND user_id=? AND workspace_id=? AND target_store='memory_audit' AND status='pending'""",
                (time.time(), job, scope.user, scope.workspace),
            )


def visible_memory_audits(scope):
    from deeptutor.services.cognition.store import list_kc_snapshot
    from deeptutor.services.memory import get_memory_store

    result = []
    seen = set()
    with scope.connect() as conn:
        allowed = (
            None
            if scope.allowed_materials is None
            else {
                r["kc_id"]
                for r in list_kc_snapshot(
                    conn,
                    user_id=scope.user,
                    workspace_id=scope.workspace,
                    allowed_material_ids=scope.allowed_materials,
                    limit=500,
                )
            }
        )
        rows = conn.execute(
            """SELECT o.target_id,o.status,o.payload_json,c.kc_ids_json FROM cognitive_projection_outbox o
            JOIN memory_claims_index c ON c.claim_id=o.target_id AND c.user_id=o.user_id AND c.workspace_id=o.workspace_id
            JOIN cognitive_evidence_log e ON e.event_id=o.event_id AND e.user_id=o.user_id AND e.workspace_id=o.workspace_id AND e.voided_at IS NULL
            WHERE o.user_id=? AND o.workspace_id=? AND o.target_store='memory_audit'
            AND (? IS NULL OR e.material_id='' OR e.material_id IN (SELECT value FROM json_each(?)))
            ORDER BY o.outbox_id DESC LIMIT 40""",
            (
                scope.user,
                scope.workspace,
                None if allowed is None else 1,
                json.dumps(sorted(scope.allowed_materials or ())),
            ),
        )
        for row in rows:
            if row["target_id"] in seen or (
                allowed is not None and not set(json.loads(row["kc_ids_json"])).issubset(allowed)
            ):
                continue
            seen.add(row["target_id"])
            job = json.loads(row["payload_json"])
            if job.get("layer") != "L3" or job.get("key") not in paths.L3_SLOTS:
                continue
            entry = get_memory_store().read_doc("L3", job["key"]).find(job["entry_id"])
            if entry:
                result.append(
                    {
                        "entry_id": entry.id,
                        "key": job["key"],
                        "text": entry.text,
                        "status": job["status"],
                        "queued": row["status"] == "pending",
                    }
                )
            if len(result) == 12:
                break
    return result
