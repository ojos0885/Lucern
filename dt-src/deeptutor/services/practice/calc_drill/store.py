"""Account-level SQLite persistence for `calc_drill` (D-05 compliant, zero mastery writes)."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.multi_user.context import current_account_id
from deeptutor.multi_user.paths import get_account_path_service
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry, read_database
from deeptutor.services.workspace.context import current_workspace_id

CALC_DRILL_SCHEMA_VERSION = 1

CALC_DRILL_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS calc_drill_attempts (
    attempt_id          TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL DEFAULT 'local',
    workspace_id        TEXT NOT NULL DEFAULT 'default',
    level_no            INTEGER NOT NULL CHECK (level_no BETWEEN 1 AND 300),
    domain_id           TEXT NOT NULL CHECK (domain_id IN ('D1','D2','D3','D4','D5','D6','D7')),
    generator_id        TEXT NOT NULL,
    track               TEXT NOT NULL DEFAULT 'M1' CHECK (track IN ('M1','M2','M3')),
    seed                INTEGER NOT NULL,
    passed              INTEGER NOT NULL CHECK (passed IN (0, 1)),
    misconception_code  TEXT,
    elapsed_sec         REAL NOT NULL DEFAULT 0.0 CHECK (elapsed_sec >= 0.0),
    first_input_ms      INTEGER CHECK (first_input_ms IS NULL OR first_input_ms >= 0),
    step0_passed        INTEGER CHECK (step0_passed IS NULL OR step0_passed IN (0, 1)),
    created_at          REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS calc_level_progress (
    user_id             TEXT NOT NULL DEFAULT 'local',
    level_no            INTEGER NOT NULL CHECK (level_no BETWEEN 1 AND 300),
    last_workspace_id   TEXT NOT NULL DEFAULT 'default',
    status              TEXT NOT NULL DEFAULT 'available'
                        CHECK (status IN ('available', 'completed', 'mastered')),
    attempts_count      INTEGER NOT NULL DEFAULT 0 CHECK (attempts_count >= 0),
    pass_count          INTEGER NOT NULL DEFAULT 0 CHECK (pass_count >= 0),
    best_elapsed_sec    REAL CHECK (best_elapsed_sec IS NULL OR best_elapsed_sec >= 0.0),
    best_accuracy_pct   REAL CHECK (best_accuracy_pct IS NULL OR (best_accuracy_pct >= 0.0 AND best_accuracy_pct <= 100.0)),
    streak              INTEGER NOT NULL DEFAULT 0 CHECK (streak >= 0),
    best_streak         INTEGER NOT NULL DEFAULT 0 CHECK (best_streak >= 0),
    last_attempted_at   REAL,
    last_cleared_at     REAL,
    PRIMARY KEY (user_id, level_no)
);

CREATE INDEX IF NOT EXISTS idx_calc_attempts_radar
    ON calc_drill_attempts(user_id, domain_id, generator_id, created_at DESC);
"""


def default_calc_drill_db_path() -> Path:
    return get_account_path_service().get_user_root() / "learning_profile" / "calc_drill.sqlite3"


def ensure_calc_drill_schema(db_path: Path | None = None) -> Path:
    resolved = Path(db_path) if db_path is not None else default_calc_drill_db_path()

    def _init_schema() -> None:
        resolved.parent.mkdir(parents=True, exist_ok=True)
        with open_sqlite(resolved) as conn:
            conn.executescript(CALC_DRILL_SCHEMA_SQL)

    SQLiteStoreRegistry.initialize(
        resolved,
        "calc_drill",
        CALC_DRILL_SCHEMA_VERSION,
        _init_schema,
    )
    return resolved


def resolve_calc_identity(
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> tuple[str, str]:
    uid = str(user_id or current_account_id() or "local")
    ws = str(workspace_id or current_workspace_id() or "default")
    return uid, ws


class CalcDrillStore:
    """Account-level storage for calc_drill attempts and level progress."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._explicit_db_path = Path(db_path) if db_path is not None else None

    @property
    def db_path(self) -> Path:
        return self._explicit_db_path if self._explicit_db_path is not None else default_calc_drill_db_path()

    def ensure_schema(self) -> Path:
        return ensure_calc_drill_schema(self.db_path)

    def get_all_level_progress(self, *, user_id: str | None = None) -> dict[int, dict[str, Any]]:
        uid, _ = resolve_calc_identity(user_id=user_id)
        path = self.db_path
        if not path.is_file():
            return {}
        try:
            with read_database(path) as conn:
                conn.row_factory = sqlite3.Row
                has_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='calc_level_progress'"
                ).fetchone()
                if not has_tbl:
                    return {}
                rows = conn.execute(
                    """
                    SELECT level_no, last_workspace_id, status, attempts_count, pass_count,
                           best_elapsed_sec, best_accuracy_pct, streak, best_streak,
                           last_attempted_at, last_cleared_at
                    FROM calc_level_progress
                    WHERE user_id = ?
                    """,
                    (uid,),
                ).fetchall()
                return {int(r["level_no"]): dict(r) for r in rows}
        except (FileNotFoundError, sqlite3.Error):
            return {}

    def record_attempt(
        self,
        *,
        level_no: int,
        domain_id: str,
        generator_id: str,
        track: str,
        seed: int,
        passed: bool,
        misconception_code: str | None,
        elapsed_sec: float | None = None,
        first_input_ms: int | None = None,
        step0_passed: bool | None = None,
        user_id: str | None = None,
        workspace_id: str | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        uid, ws = resolve_calc_identity(user_id=user_id, workspace_id=workspace_id)
        path = self.ensure_schema()
        ts = float(now) if now is not None else time.time()
        clean_elapsed = max(0.0, float(elapsed_sec)) if elapsed_sec is not None else 0.0
        attempt_id = f"cda_{uuid.uuid4().hex[:16]}"
        step0_int = None if step0_passed is None else (1 if step0_passed else 0)

        with open_sqlite(path, timeout=15.0, row_factory=sqlite3.Row) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    INSERT INTO calc_drill_attempts (
                        attempt_id, user_id, workspace_id, level_no, domain_id,
                        generator_id, track, seed, passed, misconception_code,
                        elapsed_sec, first_input_ms, step0_passed, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        attempt_id,
                        uid,
                        ws,
                        int(level_no),
                        str(domain_id),
                        str(generator_id),
                        str(track),
                        int(seed),
                        1 if passed else 0,
                        misconception_code if not passed else None,
                        clean_elapsed,
                        first_input_ms,
                        step0_int,
                        ts,
                    ),
                )

                existing = conn.execute(
                    """
                    SELECT status, attempts_count, pass_count, best_elapsed_sec,
                           best_accuracy_pct, streak, best_streak, last_cleared_at
                    FROM calc_level_progress
                    WHERE user_id = ? AND level_no = ?
                    """,
                    (uid, int(level_no)),
                ).fetchone()

                prev_attempts = int(existing["attempts_count"]) if existing else 0
                prev_pass = int(existing["pass_count"]) if existing else 0
                prev_best_elapsed = existing["best_elapsed_sec"] if existing else None
                prev_best_acc = existing["best_accuracy_pct"] if existing else None
                prev_streak = int(existing["streak"]) if existing else 0
                prev_best_streak = int(existing["best_streak"]) if existing else 0
                prev_cleared_at = existing["last_cleared_at"] if existing else None
                prev_status = str(existing["status"]) if existing else "available"

                attempts_count = prev_attempts + 1
                pass_count = prev_pass + (1 if passed else 0)
                streak = (prev_streak + 1) if passed else 0
                best_streak = max(prev_best_streak, streak)

                if prev_status == "mastered" or best_streak >= 2:
                    status = "mastered"
                elif pass_count >= 1:
                    status = "completed"
                else:
                    status = "available"

                if passed and elapsed_sec is not None:
                    best_elapsed_sec = (
                        clean_elapsed
                        if prev_best_elapsed is None
                        else min(float(prev_best_elapsed), clean_elapsed)
                    )
                else:
                    best_elapsed_sec = float(prev_best_elapsed) if prev_best_elapsed is not None else None

                cur_acc = 100.0 if passed else 0.0
                best_accuracy_pct = cur_acc if prev_best_acc is None else max(float(prev_best_acc), cur_acc)
                last_cleared_at = ts if passed else prev_cleared_at

                conn.execute(
                    """
                    INSERT INTO calc_level_progress (
                        user_id, level_no, last_workspace_id, status, attempts_count,
                        pass_count, best_elapsed_sec, best_accuracy_pct, streak,
                        best_streak, last_attempted_at, last_cleared_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, level_no) DO UPDATE SET
                        last_workspace_id = excluded.last_workspace_id,
                        status = excluded.status,
                        attempts_count = excluded.attempts_count,
                        pass_count = excluded.pass_count,
                        best_elapsed_sec = excluded.best_elapsed_sec,
                        best_accuracy_pct = excluded.best_accuracy_pct,
                        streak = excluded.streak,
                        best_streak = excluded.best_streak,
                        last_attempted_at = excluded.last_attempted_at,
                        last_cleared_at = excluded.last_cleared_at
                    """,
                    (
                        uid,
                        int(level_no),
                        ws,
                        status,
                        attempts_count,
                        pass_count,
                        best_elapsed_sec,
                        best_accuracy_pct,
                        streak,
                        best_streak,
                        ts,
                        last_cleared_at,
                    ),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise

        return {
            "status": status,
            "attempts_count": attempts_count,
            "pass_count": pass_count,
            "best_elapsed_sec": best_elapsed_sec,
            "streak": streak,
        }

    def list_attempts(self, *, user_id: str | None = None) -> list[dict[str, Any]]:
        uid, _ = resolve_calc_identity(user_id=user_id)
        path = self.db_path
        if not path.is_file():
            return []
        try:
            with read_database(path) as conn:
                conn.row_factory = sqlite3.Row
                has_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='calc_drill_attempts'"
                ).fetchone()
                if not has_tbl:
                    return []
                rows = conn.execute(
                    """
                    SELECT attempt_id, workspace_id, level_no, domain_id, generator_id,
                           track, seed, passed, misconception_code, elapsed_sec, created_at
                    FROM calc_drill_attempts
                    WHERE user_id = ?
                    ORDER BY created_at DESC
                    """,
                    (uid,),
                ).fetchall()
                return [dict(r) for r in rows]
        except (FileNotFoundError, sqlite3.Error):
            return []
