"""Account-level SQLite persistence and D-05 DDL for focus_ledger.sqlite3."""

from __future__ import annotations

from pathlib import Path

from deeptutor.multi_user.paths import get_account_path_service
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry

FOCUS_LEDGER_FEATURE = "focus_ledger"
FOCUS_LEDGER_SCHEMA_VERSION = 1

FOCUS_LEDGER_DDL = """
CREATE TABLE IF NOT EXISTS focus_duration_segments (
    segment_id          TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL DEFAULT 'local',
    workspace_id        TEXT NOT NULL DEFAULT 'default',
    surface_kind        TEXT NOT NULL
                        CHECK (surface_kind IN ('whiteboard','step_scaffold','reading','review_card','calc_drill')),
    active_source       TEXT NOT NULL DEFAULT 'interaction'
                        CHECK (active_source IN ('interaction','whiteboard_audio')),
    subject_id          TEXT NOT NULL DEFAULT '',
    path_id             TEXT NOT NULL DEFAULT '',
    kc_id               TEXT NOT NULL DEFAULT '',
    iso_week            TEXT NOT NULL,
    local_date          TEXT NOT NULL,
    started_at          REAL NOT NULL,
    last_heartbeat_at   REAL NOT NULL,
    ended_at            REAL,
    status              TEXT NOT NULL DEFAULT 'open'
                        CHECK (status IN ('open','closed','truncated_suspend','truncated_cap')),
    end_reason          TEXT
                        CHECK (end_reason IS NULL OR end_reason IN ('blur','unload','route_change','idle','suspend','cap')),
    active_seconds      REAL NOT NULL DEFAULT 0.0 CHECK (active_seconds >= 0.0)
);

CREATE TABLE IF NOT EXISTS focus_ledger_events (
    user_id             TEXT NOT NULL DEFAULT 'local',
    client_event_id     TEXT NOT NULL,
    segment_id          TEXT NOT NULL,
    accepted_sec        REAL NOT NULL CHECK (accepted_sec >= 0.0),
    created_at          REAL NOT NULL,
    PRIMARY KEY (user_id, client_event_id)
);

CREATE TABLE IF NOT EXISTS focus_duration_weekly_rollup (
    user_id             TEXT NOT NULL DEFAULT 'local',
    workspace_id        TEXT NOT NULL DEFAULT 'default',
    subject_id          TEXT NOT NULL DEFAULT '',
    iso_week            TEXT NOT NULL,
    local_date          TEXT NOT NULL,
    surface_kind        TEXT NOT NULL
                        CHECK (surface_kind IN ('whiteboard','step_scaffold','reading','review_card','calc_drill')),
    active_seconds      REAL NOT NULL DEFAULT 0.0 CHECK (active_seconds >= 0.0),
    segment_count       INTEGER NOT NULL DEFAULT 0 CHECK (segment_count >= 0),
    updated_at          REAL NOT NULL,
    PRIMARY KEY (user_id, workspace_id, subject_id, iso_week, local_date, surface_kind)
);

CREATE INDEX IF NOT EXISTS idx_focus_segments_open
    ON focus_duration_segments(status, user_id, last_heartbeat_at)
    WHERE status = 'open';
CREATE INDEX IF NOT EXISTS idx_focus_rollup_week_date
    ON focus_duration_weekly_rollup(user_id, iso_week, local_date);
"""


def focus_ledger_db_path() -> Path:
    return get_account_path_service().get_user_root() / "learning_profile" / "focus_ledger.sqlite3"


def ensure_focus_ledger_schema(db_path: Path | None = None) -> Path:
    resolved = (db_path or focus_ledger_db_path()).resolve()

    def _init_schema() -> None:
        resolved.parent.mkdir(parents=True, exist_ok=True)
        with open_sqlite(resolved) as conn:
            conn.executescript(FOCUS_LEDGER_DDL)

    SQLiteStoreRegistry.initialize(
        resolved,
        FOCUS_LEDGER_FEATURE,
        FOCUS_LEDGER_SCHEMA_VERSION,
        _init_schema,
    )
    return resolved
