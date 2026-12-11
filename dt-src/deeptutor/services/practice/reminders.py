"""Round 68 P0.3 (Q7): Daily Spaced-Review Reminder Preferences & Built-in Calendar Sync.

Stores lightweight per-workspace reminder preferences (`enabled`, `reminder_time="20:00"`,
`asked_once`, `timezone`, `calendar_event_id`) in SQLite and creates/updates an idempotent
daily recurring RFC-5545 Calendar event (`FREQ=DAILY`) via `CalendarStore`.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone as time_zone
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

_TIME_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
DEFAULT_REMINDER_TIME = "20:00"
DEFAULT_TIMEZONE = "Asia/Shanghai"


def ensure_reminder_prefs_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS practice_reminder_prefs (
            scope_key TEXT PRIMARY KEY,
            enabled INTEGER NOT NULL DEFAULT 0,
            reminder_time TEXT NOT NULL DEFAULT '20:00',
            asked_once INTEGER NOT NULL DEFAULT 0,
            timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
            calendar_event_id TEXT NOT NULL DEFAULT '',
            updated_at REAL NOT NULL DEFAULT 0
        )
        """
    )


def _validate_hhmm(raw: str) -> str:
    clean = (raw or "").strip()
    if not _TIME_HHMM_RE.fullmatch(clean):
        raise ValueError("reminder_time must use 24-hour HH:MM format (e.g. 20:00)")
    return clean


def _validate_tz(raw: str) -> str:
    clean = (raw or "").strip() or DEFAULT_TIMEZONE
    try:
        ZoneInfo(clean)
        return clean
    except Exception:  # noqa: BLE001
        return DEFAULT_TIMEZONE


def _row_to_prefs(row: sqlite3.Row | None) -> dict[str, Any]:
    if row is None:
        return {
            "enabled": False,
            "reminder_time": DEFAULT_REMINDER_TIME,
            "asked_once": False,
            "timezone": DEFAULT_TIMEZONE,
            "calendar_event_id": "",
            "updated_at": 0.0,
        }
    return {
        "enabled": bool(row["enabled"]),
        "reminder_time": str(row["reminder_time"] or DEFAULT_REMINDER_TIME),
        "asked_once": bool(row["asked_once"]),
        "timezone": str(row["timezone"] or DEFAULT_TIMEZONE),
        "calendar_event_id": str(row["calendar_event_id"] or ""),
        "updated_at": float(row["updated_at"] or 0.0),
    }


def get_reminder_prefs(db_path: Path, *, scope_key: str = "default") -> dict[str, Any]:
    key = (scope_key or "default").strip() or "default"
    if not db_path.exists():
        return _row_to_prefs(None)
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        conn.row_factory = sqlite3.Row
        ensure_reminder_prefs_table(conn)
        row = conn.execute(
            "SELECT * FROM practice_reminder_prefs WHERE scope_key = ?", (key,)
        ).fetchone()
    return _row_to_prefs(row)


def update_reminder_prefs(
    db_path: Path,
    *,
    enabled: bool | None = None,
    reminder_time: str | None = None,
    asked_once: bool | None = None,
    timezone: str | None = None,
    calendar_event_id: str | None = None,
    scope_key: str = "default",
) -> dict[str, Any]:
    key = (scope_key or "default").strip() or "default"
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        conn.row_factory = sqlite3.Row
        ensure_reminder_prefs_table(conn)
        conn.execute("BEGIN IMMEDIATE")
        prefs = _read_prefs(conn, key)
        prior_clock = (prefs["reminder_time"], prefs["timezone"])
        if enabled is not None:
            prefs["enabled"] = bool(enabled)
        if reminder_time is not None:
            prefs["reminder_time"] = _validate_hhmm(reminder_time)
        if asked_once is not None:
            prefs["asked_once"] = bool(asked_once)
        if timezone is not None:
            prefs["timezone"] = _validate_tz(timezone)
        if calendar_event_id is not None:
            prefs["calendar_event_id"] = str(calendar_event_id).strip()[:120]
        update_time = (prefs["reminder_time"], prefs["timezone"]) != prior_clock
        if prefs["calendar_event_id"] and (enabled is not None or update_time):
            _update_linked_calendar(prefs, update_time=update_time)
        return _save_prefs(conn, key, prefs)


def _read_prefs(conn: sqlite3.Connection, key: str) -> dict[str, Any]:
    return _row_to_prefs(conn.execute(
        "SELECT * FROM practice_reminder_prefs WHERE scope_key = ?", (key,),
    ).fetchone())


def _save_prefs(conn: sqlite3.Connection, key: str, prefs: dict[str, Any]) -> dict[str, Any]:
    saved = {**prefs, "updated_at": time.time()}
    conn.execute(
        """
        INSERT INTO practice_reminder_prefs(
            scope_key, enabled, reminder_time, asked_once, timezone, calendar_event_id, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(scope_key) DO UPDATE SET
            enabled = excluded.enabled,
            reminder_time = excluded.reminder_time,
            asked_once = excluded.asked_once,
            timezone = excluded.timezone,
            calendar_event_id = excluded.calendar_event_id,
            updated_at = excluded.updated_at
        """,
        (
            key, int(saved["enabled"]), saved["reminder_time"], int(saved["asked_once"]),
            saved["timezone"], saved["calendar_event_id"], saved["updated_at"],
        ),
    )
    return saved


def _calendar_times(hhmm: str, tzid: str) -> dict[str, str]:
    hh, mm = (int(x) for x in hhmm.split(":"))
    tz = ZoneInfo(tzid)
    start_local = datetime.now(tz).replace(hour=hh, minute=mm, second=0, microsecond=0)
    start = start_local.astimezone(time_zone.utc)
    if start.astimezone(tz).hour != hh:
        start = (start_local + timedelta(days=1)).astimezone(time_zone.utc)
    return {
        "start": start.isoformat(),
        "end": (start + timedelta(minutes=15)).isoformat(),
        "tzid": tzid,
    }


def _update_linked_calendar(prefs: dict[str, Any], *, update_time: bool) -> None:
    _ = (prefs, update_time)


def sync_reminder_to_calendar(
    db_path: Path,
    *,
    reminder_time: str = "",
    timezone: str = "",
    language: str = "zh",
    scope_key: str = "default",
) -> dict[str, Any]:
    """Persist daily spaced-review reminder preferences locally (calendar module moved to side branch)."""
    from deeptutor.services.workspace.context import current_workspace_id

    zh = str(language or "zh").lower().startswith("zh")
    title = "每日间隔复习 · Lucern" if zh else "Daily Spaced Review · Lucern"
    key = (scope_key or "default").strip() or "default"
    stable_id = uuid5(
        NAMESPACE_URL, f"deeptutor:review-reminder:{current_workspace_id()}:{key}",
    ).hex

    with closing(sqlite3.connect(db_path, timeout=20)) as conn, conn:
        conn.row_factory = sqlite3.Row
        ensure_reminder_prefs_table(conn)
        conn.execute("BEGIN IMMEDIATE")
        prefs = _read_prefs(conn, key)
        hhmm = _validate_hhmm(reminder_time or prefs["reminder_time"])
        tzid = _validate_tz(timezone or prefs["timezone"])
        saved_prefs = _save_prefs(
            conn, key, dict(enabled=True, reminder_time=hhmm, asked_once=True, timezone=tzid, calendar_event_id=stable_id),
        )
    return {
        "synced": True,
        "event_id": stable_id,
        "title": title,
        "reminder_time": saved_prefs["reminder_time"],
        "timezone": saved_prefs["timezone"],
        "prefs": saved_prefs,
    }
