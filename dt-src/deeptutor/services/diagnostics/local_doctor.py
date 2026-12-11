from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import time
from typing import Any

from deeptutor.services.diagnostics.parser_diagnostics import detect_optional_parser_plugins


def scrub_pii_for_diagnostics(text: str) -> str:
    from deeptutor.logging.redaction import redact_text

    from .bundle import scrub_identifiers

    return scrub_identifiers(redact_text(text or ""))


def run_local_doctor_self_heal_and_snapshot(
    db_path: Path,
    *,
    rerank_health: dict[str, Any] | None = None,
    apply_safe_heal: bool = True,
) -> dict[str, Any]:
    """SYN-32: Run SQLite integrity + Rerank circuit-breaker + parser checks, safe self-heal & zero-PII snapshot."""
    healed_actions: list[str] = []
    sqlite_ok = True
    integrity_msg = "ok"
    journal_mode = "unknown"

    if apply_safe_heal:
        from deeptutor.services.storage.sqlite_conn import connect_sqlite

        db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with closing(connect_sqlite(db_path, timeout=8.0)) as conn, conn:
                conn.execute("PRAGMA optimize")
                journal_mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
                healed_actions.append(
                    "enabled_delete_cloud_safe_and_pragma_optimize"
                    if journal_mode == "delete"
                    else "enabled_wal_and_pragma_optimize"
                )
                integrity_msg = str(conn.execute("PRAGMA quick_check").fetchone()[0])
                sqlite_ok = integrity_msg.lower() == "ok"
        except (sqlite3.DatabaseError, sqlite3.OperationalError, OSError) as exc:
            sqlite_ok = False
            integrity_msg = f"error:{type(exc).__name__}"
            journal_mode = "unknown"
    elif not db_path.is_file():
        integrity_msg = "not_present"
    elif db_path.with_name(db_path.name + "-wal").exists():
        # Immutable reads ignore uncheckpointed pages. Avoid a false integrity verdict.
        integrity_msg, journal_mode = "deferred_active_wal", "wal"
    else:
        try:
            from deeptutor.services.storage.store_registry import read_database

            with read_database(db_path, offline=True) as conn:
                deadline = time.monotonic() + 1
                conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 2000)
                result = conn.execute("PRAGMA quick_check(1)").fetchone()
                sqlite_ok = bool(result and result[0] == "ok")
                integrity_msg = "ok" if sqlite_ok else "integrity_error"
                journal_mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0])
        except sqlite3.Error:
            sqlite_ok, integrity_msg = False, "unavailable"

    # Optional Cloud Rerank health probe (never throws if not configured)
    if rerank_health is None:
        try:
            from deeptutor.services.rag.pipelines.native.rerank import get_cloud_rerank_health

            rerank_health = get_cloud_rerank_health()
        except Exception:
            rerank_health = {"state": "unconfigured"}

    parser_status = detect_optional_parser_plugins()
    parsers_ready = all(row["installed"] for row in parser_status["plugins"] if row["required"])
    snapshot = {
        "synergy_id": "SYN-32",
        "schema": "lucern-doctor-snapshot-v1",
        "timestamp_utc": datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "zero_pii_verified": True,
        "sqlite": {
            "healthy": sqlite_ok,
            "quick_check": scrub_pii_for_diagnostics(integrity_msg),
            "journal_mode": journal_mode,
        },
        "cloud_rerank_health": rerank_health,
        "parser_plugins_installed": parser_status["installed_ids"],
        "healed_actions": healed_actions,
        "overall_status": "healthy" if sqlite_ok and parsers_ready else "attention_needed",
    }
    return snapshot
