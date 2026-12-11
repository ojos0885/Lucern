"""Read-only wrapped snapshot export combining focus_ledger, calc_drill, and mastery ROI."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from pathlib import Path
import time
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from deeptutor.multi_user.context import current_account_id
from deeptutor.multi_user.paths import get_account_path_service, get_current_path_service
from deeptutor.services.storage.store_registry import read_database

from .models import WrappedFocusAndRoiSnapshot, subject_label_zh

logger = logging.getLogger(__name__)


def _has_table(conn: Any, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def get_wrapped_snapshot(
    *,
    days: int = 30,
    timezone: str = "UTC",
    now: float | None = None,
) -> dict[str, Any]:
    if days < 1 or days > 365:
        raise ValueError("days must be between 1 and 365")
    try:
        zone = ZoneInfo(str(timezone or "UTC").strip() or "UTC")
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Unknown timezone: {timezone}") from exc

    now_ts = time.time() if now is None else float(now)
    user_id = current_account_id()

    end_d = datetime.fromtimestamp(now_ts, zone).date()
    start_d = end_d - timedelta(days=days - 1)
    cutoff = now_ts - float(days) * 86400.0

    user_root = get_account_path_service().get_user_root()
    focus_db = (user_root / "learning_profile" / "focus_ledger.sqlite3").resolve()
    calc_db = (user_root / "learning_profile" / "calc_drill.sqlite3").resolve()
    mastery_db = (
        get_current_path_service().get_workspace_dir() / "learning" / "mastery" / "mastery.sqlite3"
    ).resolve()

    total_focus_sec = 0.0
    active_days = 0
    top_subjects: list[dict[str, Any]] = []
    truncated_suspend_count = 0

    if focus_db.is_file():
        try:
            with read_database(focus_db) as conn:
                if _has_table(conn, "focus_duration_weekly_rollup"):
                    day_row = conn.execute(
                        """
                        SELECT COALESCE(SUM(active_seconds), 0.0),
                               COUNT(DISTINCT CASE WHEN active_seconds > 0 THEN local_date END)
                        FROM focus_duration_weekly_rollup
                        WHERE user_id = ? AND local_date >= ? AND local_date <= ?
                        """,
                        (user_id, start_d.isoformat(), end_d.isoformat()),
                    ).fetchone()
                    if day_row is not None:
                        total_focus_sec = float(day_row[0] or 0.0)
                        active_days = int(day_row[1] or 0)

                    subj_rows = conn.execute(
                        """
                        SELECT subject_id, COALESCE(SUM(active_seconds), 0.0) AS total_sec
                        FROM focus_duration_weekly_rollup
                        WHERE user_id = ? AND local_date >= ? AND local_date <= ?
                        GROUP BY subject_id
                        HAVING total_sec > 0
                        ORDER BY total_sec DESC, subject_id ASC
                        LIMIT 5
                        """,
                        (user_id, start_d.isoformat(), end_d.isoformat()),
                    ).fetchall()
                    top_subjects = [
                        {
                            "subject_id": str(r[0] or ""),
                            "label_zh": subject_label_zh(str(r[0] or "")),
                            "minutes": round(float(r[1] or 0.0) / 60.0, 1),
                            "share_pct": (
                                round((float(r[1] or 0.0) / total_focus_sec) * 100.0, 1)
                                if total_focus_sec > 0.0
                                else 0.0
                            ),
                        }
                        for r in subj_rows
                    ]

                if _has_table(conn, "focus_duration_segments"):
                    susp_row = conn.execute(
                        """
                        SELECT COUNT(*)
                        FROM focus_duration_segments
                        WHERE user_id = ?
                          AND status = 'truncated_suspend'
                          AND COALESCE(ended_at, last_heartbeat_at) >= ?
                        """,
                        (user_id, cutoff),
                    ).fetchone()
                    if susp_row is not None:
                        truncated_suspend_count = int(susp_row[0] or 0)
        except Exception:
            logger.debug("Wrapped snapshot focus_ledger read skipped", exc_info=True)

    calc_drill_attempts = 0
    calc_drill_levels_passed = 0
    if calc_db.is_file():
        try:
            with read_database(calc_db) as conn:
                if _has_table(conn, "calc_drill_attempts"):
                    att_row = conn.execute(
                        """
                        SELECT COUNT(*)
                        FROM calc_drill_attempts
                        WHERE user_id = ? AND created_at >= ?
                        """,
                        (user_id, cutoff),
                    ).fetchone()
                    if att_row is not None:
                        calc_drill_attempts = int(att_row[0] or 0)
                if _has_table(conn, "calc_level_progress"):
                    lvl_row = conn.execute(
                        """
                        SELECT COUNT(*)
                        FROM calc_level_progress
                        WHERE user_id = ? AND status IN ('completed', 'mastered')
                        """,
                        (user_id,),
                    ).fetchone()
                    if lvl_row is not None:
                        calc_drill_levels_passed = int(lvl_row[0] or 0)
        except Exception:
            logger.debug("Wrapped snapshot calc_drill read skipped", exc_info=True)

    roi_goldmine_resolved = 0
    if mastery_db.is_file():
        try:
            with read_database(mastery_db) as conn:
                if _has_table(conn, "director_item_runs"):
                    roi_row = conn.execute(
                        """
                        SELECT COUNT(*)
                        FROM director_item_runs
                        WHERE user_id = ?
                          AND quadrant = 'Q1_goldmine'
                          AND outcome = 'completed'
                          AND updated_at >= ?
                        """,
                        (user_id, cutoff),
                    ).fetchone()
                    if roi_row is not None:
                        roi_goldmine_resolved = int(roi_row[0] or 0)
        except Exception:
            logger.debug("Wrapped snapshot mastery read skipped", exc_info=True)

    snapshot = WrappedFocusAndRoiSnapshot(
        schema_version=1,
        days=days,
        timezone=zone.key,
        total_focus_minutes=round(total_focus_sec / 60.0, 1),
        active_days=active_days,
        top_subjects=top_subjects,
        calc_drill_levels_passed=calc_drill_levels_passed,
        calc_drill_attempts=calc_drill_attempts,
        roi_goldmine_resolved=roi_goldmine_resolved,
        truncated_suspend_count=truncated_suspend_count,
        generated_at=now_ts,
    )
    return snapshot.to_dict()
