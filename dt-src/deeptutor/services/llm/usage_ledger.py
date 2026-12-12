"""Durable per-account LLM accounting, independent of conversations and UI entry points.

Only identifiers, timestamps and numeric measurements are stored. Prompts,
responses, credentials and endpoint URLs never enter this database.
"""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time
from typing import Any

from .attribution import ATTRIBUTION_FIELDS, safe_identifier, sanitize_attribution


class UsageLedgerUnavailableError(RuntimeError):
    """A provider attempt cannot start without a durable local start record."""


_CALL_FIELDS = (
    frozenset(
        {
            "call_id",
            "model",
            "provider",
            "status",
            "estimated",
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
            "cache_read_input_tokens",
            "cache_creation_input_tokens",
            "reasoning_tokens",
            "duration_seconds",
            "stream_open_seconds",
            "ttft_seconds",
            "generation_seconds",
            "tokens_per_second",
            "cache_hit_rate",
            "billing",
            "study_context",
            "media_usage",
            "finished_at",
        }
    )
    | ATTRIBUTION_FIELDS
)


def ledger_path() -> Path:
    from deeptutor.multi_user.paths import get_owner_path_service

    return get_owner_path_service().get_user_root() / "usage.sqlite3"


def record_call(
    path: Path,
    call: dict[str, Any],
    *,
    started_at: float,
    session_id: str = "",
    turn_id: str = "",
    source: str = "",
) -> None:
    _write_call(
        path,
        call,
        started_at=started_at,
        session_id=session_id,
        turn_id=turn_id,
        source=source,
        started_only=False,
    )


def record_call_started(
    path: Path,
    call: dict[str, Any],
    *,
    started_at: float,
    session_id: str = "",
    turn_id: str = "",
    source: str = "",
) -> None:
    """Persist intent before transport; this does not assert provider receipt or cost."""
    _write_call(
        path,
        call,
        started_at=started_at,
        session_id=session_id,
        turn_id=turn_id,
        source=source,
        started_only=True,
    )


def _write_call(
    path: Path,
    call: dict[str, Any],
    *,
    started_at: float,
    session_id: str,
    turn_id: str,
    source: str,
    started_only: bool,
) -> None:
    from deeptutor.utils.secret_files import ensure_private_directory

    ensure_private_directory(path.parent)
    deadline = time.monotonic() + 5.0
    while True:
        remaining = deadline - time.monotonic()
        try:
            _record_call_once(
                path,
                call,
                started_at=started_at,
                session_id=session_id,
                turn_id=turn_id,
                source=source,
                timeout=min(0.25, max(0.0, remaining)),
                started_only=started_only,
            )
            return
        except sqlite3.OperationalError as exc:
            code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
            remaining = deadline - time.monotonic()
            if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or remaining <= 0:
                raise
            # The first WAL transition can fail before SQLite's busy handler
            # waits. Retry the entire rolled-back transaction, using the SAME
            # call_id: INSERT OR IGNORE also covers an already committed call.
            time.sleep(min(0.025, remaining))


def _record_call_once(
    path: Path,
    call: dict[str, Any],
    *,
    started_at: float,
    session_id: str,
    turn_id: str,
    source: str,
    timeout: float,
    started_only: bool = False,
) -> None:
    from deeptutor.services.storage.sqlite_conn import connect_sqlite
    from deeptutor.utils.secret_files import ensure_private_file

    with closing(connect_sqlite(path, timeout=timeout)) as conn, conn:
        ensure_private_file(path)
        # Serialize the additive index migration with writers from other processes.
        conn.execute("BEGIN IMMEDIATE")
        from . import usage_rollups

        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage_rollup_state'"
        ).fetchone():
            conn.execute("""CREATE TABLE IF NOT EXISTS llm_calls (
                call_id TEXT PRIMARY KEY, started_at REAL NOT NULL,
                session_id TEXT NOT NULL, turn_id TEXT NOT NULL, source TEXT NOT NULL,
                usage_json TEXT NOT NULL)""")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_llm_calls_time ON llm_calls(started_at)")
            # Keep the original six columns: an older release writes six positional
            # values, so adding a column would silently break accounting on rollback.
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_llm_calls_operation_json ON llm_calls(json_extract(usage_json, '$.operation_id'), started_at)"
            )
            # Separate start records keep older six-column writers/readers compatible.
            # They are never fed into token totals as fabricated zero-token calls.
            conn.execute("""CREATE TABLE IF NOT EXISTS llm_call_starts (
                call_id TEXT PRIMARY KEY, started_at REAL NOT NULL,
                session_id TEXT NOT NULL, turn_id TEXT NOT NULL, source TEXT NOT NULL,
                metadata_json TEXT NOT NULL)""")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_llm_call_starts_time ON llm_call_starts(started_at)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_llm_calls_turn ON llm_calls(turn_id, session_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_llm_starts_turn ON llm_call_starts(turn_id, session_id)"
            )
            usage_rollups.initialize(conn)
        usage_rollups.catch_up(conn)
        if started_only:
            call_id = safe_identifier(call.get("call_id"))
            if call_id is None:
                raise ValueError("A bounded call identifier is required")
            metadata = {
                "model": safe_identifier(call.get("model")),
                "provider": safe_identifier(call.get("provider")),
                **sanitize_attribution(call),
            }
            from .billing_prices import safe_billing
            metadata['billing'] = safe_billing(call.get('billing'))
            from .study_cost_context import safe_context
            metadata['study_context'] = safe_context(call.get('study_context'))
            budget = call.get("_budget")
            if budget and budget[0] and budget[0].get("hard_stop"):
                metadata["hard_stop"] = True
            cur = conn.execute(
                """INSERT OR IGNORE INTO llm_call_starts
                   (call_id, started_at, session_id, turn_id, source, metadata_json)
                   SELECT ?, ?, ?, ?, ?, ?
                   WHERE NOT EXISTS (SELECT 1 FROM llm_calls WHERE call_id = ?)""",
                (
                    call_id,
                    started_at,
                    safe_identifier(session_id) or "",
                    safe_identifier(turn_id) or "",
                    safe_identifier(source) or "",
                    json.dumps(metadata, allow_nan=False),
                    call_id,
                ),
            )
            if cur.rowcount == 1 and call.get("_budget") is not None:
                from deeptutor.services.model_router.budget import reserve

                policy, prompt, output = call["_budget"]
                reserve(conn, {**metadata, "call_id": call_id}, started_at, policy, prompt, output)
            return
        safe_call = {
            k: v for k, v in call.items() if k in _CALL_FIELDS and k not in ATTRIBUTION_FIELDS
        }
        safe_call.update(sanitize_attribution(call))
        if "media_usage" in safe_call:
            from deeptutor.services.media_budget import safe_media_usage

            safe_call["media_usage"] = safe_media_usage(safe_call["media_usage"])
        from .billing_prices import safe_billing
        safe_call['billing'] = safe_billing(call.get('billing'))
        from .study_cost_context import safe_context
        safe_call['study_context'] = safe_context(call.get('study_context'))
        from .rate_limit_evidence import sanitize_upstream_rate_limit
        evidence = sanitize_upstream_rate_limit(
            call.get('upstream_rate_limit'), started_at=started_at, now=time.time()
        )
        if (evidence is not None and call.get('provider') == 'kilo_free'
                and call.get('status') == 'failed'):
            safe_call['upstream_rate_limit'] = evidence
        import math
        finished = call.get('finished_at')
        safe_call['finished_at'] = finished if type(finished) in (int, float) and math.isfinite(finished) and finished >= started_at else None
        cur = conn.execute(
            """INSERT OR IGNORE INTO llm_calls
               (call_id, started_at, session_id, turn_id, source, usage_json)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                call["call_id"],
                started_at,
                session_id,
                turn_id,
                source,
                json.dumps(safe_call, allow_nan=False),
            ),
        )
        if cur.rowcount == 1:
            settled_currency = usage_rollups.record(conn, started_at, safe_call, source)
            # Keep hard-stop exposure on an unpriced final. Finalized unknown
            # calls no longer count as pending and never fabricate a cost.
            conn.execute(
                """DELETE FROM usage_reservations WHERE call_id=? AND
                   (currency=? OR NOT EXISTS (
                       SELECT 1 FROM llm_call_starts s WHERE s.call_id=usage_reservations.call_id
                       AND json_extract(s.metadata_json, '$.hard_stop')=1
                   ))""",
                (call["call_id"], settled_currency),
            )
            conn.execute("UPDATE usage_rollup_state SET last_rowid=? WHERE id=1", (cur.lastrowid,))
        # Commit the first authoritative final record and remove its start marker
        # together. A duplicate finish cannot replace the original usage.
        conn.execute("DELETE FROM llm_call_starts WHERE call_id = ?", (call["call_id"],))


def unresolved_call_records(
    start_at: float, end_at: float, *, path: Path | None = None
) -> list[dict[str, Any]]:
    """Read unfinalized ledger attempts, including live calls; never infer a charge.

    A start marker alone cannot distinguish an active request, a pre-transport
    crash, or an interrupted request. Age alone must not settle these records.
    An older release may have written the final row without deleting its marker;
    the LEFT JOIN makes that final row authoritative on rollback as well.
    """
    path = path or ledger_path()
    if not path.exists():
        return []
    from deeptutor.services.storage.sqlite_conn import connect_sqlite

    with closing(
        connect_sqlite(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
    ) as conn:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'llm_call_starts'"
        ).fetchone():
            return []
        rows = conn.execute(
            """SELECT s.call_id, s.started_at, s.session_id, s.turn_id, s.source, s.metadata_json
               FROM llm_call_starts AS s LEFT JOIN llm_calls AS c ON c.call_id = s.call_id
               WHERE s.started_at >= ? AND s.started_at < ? AND c.call_id IS NULL
               ORDER BY s.started_at, s.call_id""",
            (start_at, end_at),
        )
        return [
            {
                **json.loads(raw),
                "call_id": call_id,
                "started_at": stamp,
                "session_id": session,
                "turn_id": turn,
                "source": source,
                "usage_state": "unresolved",
                "provider_submission": "unknown",
                "reported_usage": None,
            }
            for call_id, stamp, session, turn, source, raw in rows
        ]


def unresolved_call_count(start_at: float, end_at: float, *, path: Path | None = None) -> int:
    """Count markers separately from reported/estimated token and call totals."""
    path = path or ledger_path()
    if not path.exists():
        return 0
    from deeptutor.services.storage.sqlite_conn import connect_sqlite

    with closing(
        connect_sqlite(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
    ) as conn:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'llm_call_starts'"
        ).fetchone():
            return 0
        return conn.execute(
            """SELECT COUNT(*) FROM llm_call_starts AS s
               LEFT JOIN llm_calls AS c ON c.call_id = s.call_id
               WHERE s.started_at >= ? AND s.started_at < ? AND c.call_id IS NULL""",
            (start_at, end_at),
        ).fetchone()[0]


def usage_records(
    start_at: float, end_at: float, *, path: Path | None = None
) -> list[dict[str, Any]]:
    path = path or ledger_path()
    if not path.exists():
        return []
    from deeptutor.services.storage.sqlite_conn import connect_sqlite

    from .metrics import TurnUsage

    with closing(connect_sqlite(f"{path.as_uri()}?mode=ro", uri=True, timeout=5.0)) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'llm_calls'").fetchone():
            return []
        rows = conn.execute(
            """SELECT started_at, session_id, turn_id, source, usage_json
                               FROM llm_calls WHERE started_at >= ? AND started_at < ?
                               ORDER BY started_at, call_id""",
            (start_at, end_at),
        )
        records = []
        for stamp, session, turn, source, raw in rows:
            collector = TurnUsage()
            collector.calls.append(json.loads(raw))
            records.append(
                {
                    "created_at": stamp,
                    "session_id": session,
                    "turn_id": turn,
                    "activity_id": turn
                    or collector.calls[0].get("operation_id")
                    or collector.calls[0]["call_id"],
                    "operation_id": collector.calls[0].get("operation_id"),
                    "source": source,
                    "summaries": [collector.summary()],
                }
            )
        return records


def merge_records(
    history: list[dict[str, Any]],
    ledger: list[dict[str, Any]],
    *,
    persisted_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Call IDs prevent ledger/snapshot overlap; keep history-only calls on partial writes."""
    ids = (persisted_ids or set()) | {
        call["call_id"]
        for record in ledger
        for summary in record["summaries"]
        for call in summary["call_details"]
        if call.get("call_id")
    }
    from .metrics import TurnUsage

    merged = []
    for record in history:
        summaries = []
        for summary in record.get("summaries") or []:
            details = summary.get("call_details") or []
            unique = []
            for detail in details:
                call_id = detail.get("call_id")
                if isinstance(call_id, str) and call_id.strip():
                    if call_id in ids:
                        continue
                    ids.add(call_id)
                unique.append(detail)
            if len(unique) != len(details):
                collector = TurnUsage()
                collector.calls = unique
                if rest := collector.summary():
                    summaries.append(rest)
            else:
                summaries.append(summary)
        merged.append({**record, "summaries": summaries})
    return merged + ledger


def combined_usage_records(
    history: list[dict[str, Any]], start_at: float, end_at: float
) -> list[dict[str, Any]]:
    path = ledger_path()
    ledger = usage_records(start_at, end_at, path=path)
    # A request can start before New Year and finish after it. Its ledger date
    # remains authoritative even when that call lies outside this year's query.
    candidates = list(
        {
            str(c["call_id"])
            for record in history
            for summary in record.get("summaries", [])
            for c in summary.get("call_details", [])
            if c.get("call_id")
        }
    )
    persisted: set[str] = set()
    if candidates and path.exists():
        from deeptutor.services.storage.sqlite_conn import connect_sqlite

        with closing(connect_sqlite(f"{path.as_uri()}?mode=ro", uri=True, timeout=5.0)) as conn:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'llm_calls'").fetchone():
                return merge_records(history, ledger)
            for start in range(0, len(candidates), 500):
                batch = candidates[start : start + 500]
                marks = ",".join("?" for _ in batch)
                persisted.update(
                    row[0]
                    for row in conn.execute(
                        f"SELECT call_id FROM llm_calls WHERE call_id IN ({marks})",  # nosec B608 - placeholders only
                        batch,
                    )
                )
    return merge_records(history, ledger, persisted_ids=persisted)
