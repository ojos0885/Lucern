"""Strictly local Teacher Taste Feedback store & PII-free JSONL exporter (Batch W3)."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.storage.store_registry import record_store_version

TASTE_FEEDBACK_FEATURE = "mistake_triage_v1"
TASTE_FEEDBACK_VERSION = 1

VALID_TASTE_VERDICTS: frozenset[str] = frozenset({"gem", "awkward"})
EXPORT_ALLOWLIST_FIELDS: tuple[str, ...] = (
    "problem_hash",
    "subject_id",
    "kc_id",
    "verdict",
    "reason_code",
    "date_bucket",
)

_REQUIRED_INDEXES: tuple[str, ...] = (
    "idx_taste_feedback_scope_hash",
    "idx_taste_feedback_subject_verdict",
)

_DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS question_taste_feedback (
        feedback_id     TEXT PRIMARY KEY,
        user_id         TEXT NOT NULL DEFAULT 'local',
        workspace_id    TEXT NOT NULL DEFAULT 'default',
        problem_hash    TEXT NOT NULL,
        entry_id        INTEGER,
        subject_id      TEXT NOT NULL DEFAULT '',
        kc_id           TEXT NOT NULL DEFAULT '',
        verdict         TEXT NOT NULL CHECK (verdict IN ('gem', 'awkward')),
        reason_code     TEXT NOT NULL DEFAULT '',
        date_bucket     TEXT NOT NULL,
        created_at      REAL NOT NULL,
        updated_at      REAL NOT NULL
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_taste_feedback_scope_hash
        ON question_taste_feedback(user_id, workspace_id, problem_hash)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_taste_feedback_subject_verdict
        ON question_taste_feedback(user_id, workspace_id, subject_id, verdict)
    """,
)


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _index_exists(conn: sqlite3.Connection, index_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='index' AND name=?",
        (index_name,),
    ).fetchone()
    return row is not None


def ensure_taste_feedback_schema(conn: sqlite3.Connection) -> None:
    """Idempotently create ``question_taste_feedback`` & indexes and register ``mistake_triage_v1``."""
    try:
        if _table_exists(conn, "lucern_store_versions"):
            ver_row = conn.execute(
                "SELECT version FROM lucern_store_versions WHERE feature = ?",
                (TASTE_FEEDBACK_FEATURE,),
            ).fetchone()
            if (
                ver_row is not None
                and int(ver_row[0]) >= TASTE_FEEDBACK_VERSION
                and _table_exists(conn, "question_taste_feedback")
                and all(_index_exists(conn, idx) for idx in _REQUIRED_INDEXES)
            ):
                return
    except sqlite3.OperationalError:
        pass

    for stmt in _DDL_STATEMENTS:
        conn.execute(stmt)
    record_store_version(conn, TASTE_FEEDBACK_FEATURE, TASTE_FEEDBACK_VERSION)


def compute_problem_hash(question_id: str = "", question_text: str = "") -> str:
    """Compute a deterministic 16-char SHA-256 hex digest without storing source text."""
    canon_id = " ".join(str(question_id or "").split())
    canon_text = " ".join(str(question_text or "").split())
    canonical = canon_id or canon_text
    if not canonical:
        raise ValueError("question_id or question_text is required to compute problem_hash")
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def upsert_taste_feedback(
    conn: sqlite3.Connection,
    *,
    verdict: str,
    reason_code: str = "",
    problem_hash: str = "",
    entry_id: int | None = None,
    question_id: str = "",
    question_text: str = "",
    subject_id: str = "",
    kc_id: str = "",
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """Store local-only teacher taste verdict (0 network calls, 0 raw stem retention)."""
    clean_verdict = str(verdict or "").strip().lower()
    if clean_verdict not in VALID_TASTE_VERDICTS:
        raise ValueError(f"Invalid taste verdict: {verdict!r}")

    clean_hash = str(problem_hash or "").strip()
    if not clean_hash:
        clean_hash = compute_problem_hash(question_id=question_id, question_text=question_text)

    clean_reason = str(reason_code or "").strip()[:64]
    clean_sid = str(subject_id or "").strip()[:128]
    clean_kc = str(kc_id or "").strip()[:160]
    clean_entry_id = int(entry_id) if entry_id is not None else None
    date_bucket = datetime.now(tz=timezone.utc).strftime("%Y-%m")

    ensure_taste_feedback_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)

    now = time.time()
    new_id = f"tfb_{uuid.uuid4().hex[:16]}"
    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(
            """INSERT INTO question_taste_feedback (
                   feedback_id, user_id, workspace_id, problem_hash, entry_id,
                   subject_id, kc_id, verdict, reason_code, date_bucket,
                   created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(user_id, workspace_id, problem_hash) DO UPDATE SET
                   entry_id = COALESCE(excluded.entry_id, question_taste_feedback.entry_id),
                   subject_id = CASE
                       WHEN excluded.subject_id != '' THEN excluded.subject_id
                       ELSE question_taste_feedback.subject_id
                   END,
                   kc_id = CASE
                       WHEN excluded.kc_id != '' THEN excluded.kc_id
                       ELSE question_taste_feedback.kc_id
                   END,
                   verdict = excluded.verdict,
                   reason_code = excluded.reason_code,
                   date_bucket = excluded.date_bucket,
                   updated_at = excluded.updated_at""",
            (
                new_id,
                uid,
                ws,
                clean_hash,
                clean_entry_id,
                clean_sid,
                clean_kc,
                clean_verdict,
                clean_reason,
                date_bucket,
                now,
                now,
            ),
        )
        saved = conn.execute(
            """SELECT feedback_id, problem_hash, subject_id, kc_id,
                      verdict, reason_code, date_bucket, updated_at
               FROM question_taste_feedback
               WHERE user_id = ? AND workspace_id = ? AND problem_hash = ?""",
            (uid, ws, clean_hash),
        ).fetchone()
        assert saved is not None
        return {
            "feedback_id": str(saved["feedback_id"]),
            "problem_hash": str(saved["problem_hash"]),
            "subject_id": str(saved["subject_id"] or ""),
            "kc_id": str(saved["kc_id"] or ""),
            "verdict": str(saved["verdict"]),
            "reason_code": str(saved["reason_code"] or ""),
            "date_bucket": str(saved["date_bucket"]),
            "updated_at": float(saved["updated_at"]),
        }
    finally:
        conn.row_factory = prev_rf


def export_anonymized_taste_jsonl(
    conn: sqlite3.Connection,
    *,
    verdict: str = "",
    subject_id: str = "",
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """Export strictly allowlisted PII-free taste feedback records as JSONL."""
    clean_verdict = str(verdict or "").strip().lower()
    if clean_verdict and clean_verdict not in VALID_TASTE_VERDICTS:
        raise ValueError(f"Invalid taste verdict: {verdict!r}")
    clean_sid = str(subject_id or "").strip()

    ensure_taste_feedback_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)

    clauses = ["user_id = ?", "workspace_id = ?"]
    params: list[Any] = [uid, ws]
    if clean_verdict:
        clauses.append("verdict = ?")
        params.append(clean_verdict)
    if clean_sid:
        clauses.append("subject_id = ?")
        params.append(clean_sid)

    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            f"""SELECT problem_hash, subject_id, kc_id, verdict, reason_code, date_bucket
                FROM question_taste_feedback
                WHERE {' AND '.join(clauses)}
                ORDER BY updated_at DESC, feedback_id ASC""",  # nosec B608
            tuple(params),
        ).fetchall()
        records: list[dict[str, str]] = []
        gem_count = 0
        awkward_count = 0
        for row in rows:
            raw = dict(row)
            rec = {field: str(raw.get(field) or "") for field in EXPORT_ALLOWLIST_FIELDS}
            if rec["verdict"] == "gem":
                gem_count += 1
            elif rec["verdict"] == "awkward":
                awkward_count += 1
            records.append(rec)
        jsonl = "\n".join(json.dumps(rec, ensure_ascii=False) for rec in records)
        return {
            "jsonl": jsonl,
            "records": records,
            "total_count": len(records),
            "gem_count": gem_count,
            "awkward_count": awkward_count,
            "pii_stripped": True,
            "schema_fields": list(EXPORT_ALLOWLIST_FIELDS),
        }
    finally:
        conn.row_factory = prev_rf


__all__ = [
    "EXPORT_ALLOWLIST_FIELDS",
    "TASTE_FEEDBACK_FEATURE",
    "TASTE_FEEDBACK_VERSION",
    "VALID_TASTE_VERDICTS",
    "compute_problem_hash",
    "ensure_taste_feedback_schema",
    "export_anonymized_taste_jsonl",
    "upsert_taste_feedback",
]
