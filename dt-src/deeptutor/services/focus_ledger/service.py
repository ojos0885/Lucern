"""Silent focus ledger heartbeat, flush, weekly summary & OS suspend truncation."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import logging
import math
from pathlib import Path
import time
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from deeptutor.multi_user.context import current_account_id
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.storage.store_registry import read_database
from deeptutor.services.workspace.context import current_workspace_id

from .models import (
    IDLE_GAP_SEC,
    MAX_DAILY_SEC,
    MAX_HEARTBEAT_DELTA_SEC,
    MAX_SEGMENT_SEC,
    VALID_ACTIVE_SOURCES,
    VALID_FLUSH_REASONS,
    VALID_SURFACE_KINDS,
    subject_label_zh,
)
from .store import ensure_focus_ledger_schema, focus_ledger_db_path

logger = logging.getLogger(__name__)


def _resolve_zone(timezone: str) -> ZoneInfo:
    try:
        return ZoneInfo(str(timezone or "UTC").strip() or "UTC")
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Unknown timezone: {timezone}") from exc


def _resolve_observed_at(observed_at: float | None) -> float:
    if observed_at is None:
        return time.time()
    val = float(observed_at)
    if math.isnan(val) or math.isinf(val) or val < 0.0:
        raise ValueError("observed_at must be a finite non-negative timestamp")
    return val


def record_heartbeat(
    *,
    client_event_id: str,
    surface_kind: str,
    delta_sec: float,
    subject_id: str | None = None,
    path_id: str | None = None,
    kc_id: str | None = None,
    workspace_id: str | None = None,
    active_source: str = "interaction",
    observed_at: float | None = None,
    timezone: str = "UTC",
    db_path: Path | None = None,
) -> dict[str, Any]:
    event_id = str(client_event_id or "").strip()
    if not event_id or len(event_id) > 128:
        raise ValueError("client_event_id must be between 1 and 128 characters")
    if surface_kind not in VALID_SURFACE_KINDS:
        raise ValueError(f"Unsupported surface_kind: {surface_kind}")
    if active_source not in VALID_ACTIVE_SOURCES:
        raise ValueError(f"Unsupported active_source: {active_source}")

    raw_delta = float(delta_sec)
    if math.isnan(raw_delta) or math.isinf(raw_delta):
        raise ValueError("delta_sec must be finite")

    obs_ts = _resolve_observed_at(observed_at)
    zone = _resolve_zone(timezone)
    user_id = current_account_id()
    ws_id = (
        str(workspace_id if workspace_id is not None else (current_workspace_id() or "")).strip()
        or "default"
    )
    subj_id = str(subject_id or "").strip()
    p_id = str(path_id or "").strip()
    k_id = str(kc_id or "").strip()

    accepted_sec = max(0.0, min(MAX_HEARTBEAT_DELTA_SEC, raw_delta))
    truncated_reason: str | None = "clamped_45s" if raw_delta > MAX_HEARTBEAT_DELTA_SEC else None

    local_dt = datetime.fromtimestamp(obs_ts, zone)
    local_date = local_dt.date().isoformat()
    iso_year, iso_week_num, _ = local_dt.isocalendar()
    iso_week = f"{iso_year}-W{iso_week_num:02d}"

    resolved_db = ensure_focus_ledger_schema(db_path)

    with open_sqlite(resolved_db, timeout=15.0) as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")

        existing = conn.execute(
            """
            SELECT e.segment_id, COALESCE(s.active_seconds, 0.0)
            FROM focus_ledger_events e
            LEFT JOIN focus_duration_segments s ON s.segment_id = e.segment_id
            WHERE e.user_id = ? AND e.client_event_id = ?
            """,
            (user_id, event_id),
        ).fetchone()
        if existing is not None:
            return {
                "segment_id": str(existing[0]),
                "accepted_sec": 0.0,
                "total_segment_sec": round(float(existing[1] or 0.0), 3),
                "truncated_reason": "duplicate_event",
            }

        prev = conn.execute(
            """
            SELECT segment_id, started_at, last_heartbeat_at, active_seconds, kc_id
            FROM focus_duration_segments
            WHERE user_id = ?
              AND workspace_id = ?
              AND surface_kind = ?
              AND subject_id = ?
              AND path_id = ?
              AND status = 'open'
            ORDER BY last_heartbeat_at DESC, started_at DESC, segment_id DESC
            LIMIT 1
            """,
            (user_id, ws_id, surface_kind, subj_id, p_id),
        ).fetchone()

        if prev is not None:
            prev_last_hb = float(prev[2])
            if (obs_ts - prev_last_hb) > IDLE_GAP_SEC:
                conn.execute(
                    """
                    UPDATE focus_duration_segments
                    SET status = 'closed',
                        end_reason = 'idle',
                        ended_at = last_heartbeat_at
                    WHERE segment_id = ? AND status = 'open'
                    """,
                    (str(prev[0]),),
                )
                prev = None

        daily_used = float(
            conn.execute(
                """
                SELECT COALESCE(SUM(active_seconds), 0.0)
                FROM focus_duration_weekly_rollup
                WHERE user_id = ? AND local_date = ?
                """,
                (user_id, local_date),
            ).fetchone()[0]
            or 0.0
        )
        daily_remaining = max(0.0, MAX_DAILY_SEC - daily_used)
        if accepted_sec > daily_remaining:
            accepted_sec = daily_remaining
            truncated_reason = "daily_cap"

        is_new_segment = False
        if prev is not None:
            seg_id = str(prev[0])
            seg_last_hb = float(prev[2])
            seg_active = float(prev[3])
            seg_kc = str(prev[4] or "")
            seg_remaining = max(0.0, MAX_SEGMENT_SEC - seg_active)
            hit_seg_cap = (seg_active + accepted_sec) >= MAX_SEGMENT_SEC
            if hit_seg_cap:
                if seg_remaining <= accepted_sec:
                    accepted_sec = seg_remaining
                truncated_reason = "truncated_cap"

            new_total = seg_active + accepted_sec
            new_last_hb = max(seg_last_hb, obs_ts)
            new_kc = k_id or seg_kc

            if hit_seg_cap:
                conn.execute(
                    """
                    UPDATE focus_duration_segments
                    SET active_seconds = ?,
                        last_heartbeat_at = ?,
                        ended_at = ?,
                        status = 'truncated_cap',
                        end_reason = 'cap',
                        kc_id = ?,
                        active_source = ?
                    WHERE segment_id = ?
                    """,
                    (new_total, new_last_hb, obs_ts, new_kc, active_source, seg_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE focus_duration_segments
                    SET active_seconds = ?,
                        last_heartbeat_at = ?,
                        kc_id = ?,
                        active_source = ?
                    WHERE segment_id = ?
                    """,
                    (new_total, new_last_hb, new_kc, active_source, seg_id),
                )
        else:
            seg_id = f"fsg_{uuid4().hex[:12]}"
            started_at = max(0.0, obs_ts - accepted_sec)
            new_total = accepted_sec
            is_new_segment = True
            conn.execute(
                """
                INSERT INTO focus_duration_segments (
                    segment_id, user_id, workspace_id, surface_kind, active_source,
                    subject_id, path_id, kc_id, iso_week, local_date,
                    started_at, last_heartbeat_at, ended_at, status, end_reason, active_seconds
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'open', NULL, ?)
                """,
                (
                    seg_id,
                    user_id,
                    ws_id,
                    surface_kind,
                    active_source,
                    subj_id,
                    p_id,
                    k_id,
                    iso_week,
                    local_date,
                    started_at,
                    obs_ts,
                    new_total,
                ),
            )

        conn.execute(
            """
            INSERT INTO focus_ledger_events (
                user_id, client_event_id, segment_id, accepted_sec, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, event_id, seg_id, accepted_sec, obs_ts),
        )

        seg_inc = 1 if is_new_segment else 0
        conn.execute(
            """
            INSERT INTO focus_duration_weekly_rollup (
                user_id, workspace_id, subject_id, iso_week, local_date, surface_kind,
                active_seconds, segment_count, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, workspace_id, subject_id, iso_week, local_date, surface_kind)
            DO UPDATE SET
                active_seconds = focus_duration_weekly_rollup.active_seconds + excluded.active_seconds,
                segment_count = CASE
                    WHEN focus_duration_weekly_rollup.segment_count = 0 AND excluded.active_seconds > 0
                        THEN MAX(1, excluded.segment_count)
                    ELSE focus_duration_weekly_rollup.segment_count + excluded.segment_count
                END,
                updated_at = excluded.updated_at
            """,
            (
                user_id,
                ws_id,
                subj_id,
                iso_week,
                local_date,
                surface_kind,
                accepted_sec,
                seg_inc,
                obs_ts,
            ),
        )

    return {
        "segment_id": seg_id,
        "accepted_sec": round(accepted_sec, 3),
        "total_segment_sec": round(new_total, 3),
        "truncated_reason": truncated_reason,
    }


def flush_focus_segments(
    *,
    segment_id: str | None = None,
    reason: str = "unload",
    observed_at: float | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    if reason not in VALID_FLUSH_REASONS:
        raise ValueError(f"Unsupported flush reason: {reason}")
    obs_ts = _resolve_observed_at(observed_at)
    user_id = current_account_id()
    target_db = (db_path or focus_ledger_db_path()).resolve()
    if not target_db.is_file():
        return {"closed_count": 0, "total_closed_sec": 0.0}

    resolved_db = ensure_focus_ledger_schema(target_db)
    target_status = "truncated_suspend" if reason == "suspend" else "closed"
    clean_seg_id = str(segment_id or "").strip()

    with open_sqlite(resolved_db, timeout=15.0) as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")

        if clean_seg_id:
            rows = conn.execute(
                """
                SELECT segment_id, active_seconds
                FROM focus_duration_segments
                WHERE user_id = ? AND status = 'open' AND segment_id = ?
                """,
                (user_id, clean_seg_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT segment_id, active_seconds
                FROM focus_duration_segments
                WHERE user_id = ? AND status = 'open'
                """,
                (user_id,),
            ).fetchall()

        if not rows:
            return {"closed_count": 0, "total_closed_sec": 0.0}

        total_closed_sec = sum(float(r[1] or 0.0) for r in rows)
        if reason == "suspend":
            if clean_seg_id:
                conn.execute(
                    """
                    UPDATE focus_duration_segments
                    SET status = ?,
                        end_reason = ?,
                        ended_at = MIN(?, last_heartbeat_at + ?)
                    WHERE user_id = ? AND status = 'open' AND segment_id = ?
                    """,
                    (target_status, reason, obs_ts, MAX_HEARTBEAT_DELTA_SEC, user_id, clean_seg_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE focus_duration_segments
                    SET status = ?,
                        end_reason = ?,
                        ended_at = MIN(?, last_heartbeat_at + ?)
                    WHERE user_id = ? AND status = 'open'
                    """,
                    (target_status, reason, obs_ts, MAX_HEARTBEAT_DELTA_SEC, user_id),
                )
        else:
            if clean_seg_id:
                conn.execute(
                    """
                    UPDATE focus_duration_segments
                    SET status = ?,
                        end_reason = ?,
                        ended_at = ?
                    WHERE user_id = ? AND status = 'open' AND segment_id = ?
                    """,
                    (target_status, reason, obs_ts, user_id, clean_seg_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE focus_duration_segments
                    SET status = ?,
                        end_reason = ?,
                        ended_at = ?
                    WHERE user_id = ? AND status = 'open'
                    """,
                    (target_status, reason, obs_ts, user_id),
                )

    return {
        "closed_count": len(rows),
        "total_closed_sec": round(total_closed_sec, 3),
    }


def truncate_open_focus_segments(home: Path, *, suspend_at: float | None = None) -> int:
    """Truncate open focus segments across admin & multi-user stores on OS suspend.

    Never raises so suspend lifecycle handlers are never blocked.
    """
    try:
        suspend_ts = time.time() if suspend_at is None else float(suspend_at)
        if math.isnan(suspend_ts) or math.isinf(suspend_ts):
            suspend_ts = time.time()
        root = Path(home)
        candidates: list[Path] = [
            root / "data" / "user" / "learning_profile" / "focus_ledger.sqlite3",
        ]
        users_dir = root / "data" / "users"
        if users_dir.is_dir():
            candidates.extend(
                sorted(users_dir.glob("*/user/learning_profile/focus_ledger.sqlite3"))
            )

        seen: set[Path] = set()
        total_truncated = 0
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
                if resolved in seen or not resolved.is_file():
                    continue
                seen.add(resolved)
                with open_sqlite(resolved, timeout=2.0) as conn:
                    has_table = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='focus_duration_segments'"
                    ).fetchone()
                    if not has_table:
                        continue
                    if not conn.in_transaction:
                        conn.execute("BEGIN IMMEDIATE")
                    open_rows = conn.execute(
                        "SELECT COUNT(*) FROM focus_duration_segments "
                        "WHERE status = 'open' AND last_heartbeat_at <= ?",
                        (suspend_ts,),
                    ).fetchone()
                    open_count = int(open_rows[0] or 0) if open_rows else 0
                    if open_count <= 0:
                        continue
                    conn.execute(
                        """
                        UPDATE focus_duration_segments
                        SET status = 'truncated_suspend',
                            end_reason = 'suspend',
                            ended_at = MIN(?, last_heartbeat_at + ?)
                        WHERE status = 'open' AND last_heartbeat_at <= ?
                        """,
                        (suspend_ts, MAX_HEARTBEAT_DELTA_SEC, suspend_ts),
                    )
                    total_truncated += open_count
            except Exception:
                logger.debug(
                    "Focus ledger suspend truncation failed for %s", candidate, exc_info=True
                )
                continue
        return total_truncated
    except Exception:
        logger.debug("Focus ledger suspend truncation failed", exc_info=True)
        return 0


def get_weekly_summary(
    *,
    week_start: str = "",
    timezone: str = "UTC",
    db_path: Path | None = None,
) -> dict[str, Any]:
    zone = _resolve_zone(timezone)
    clean_ws = str(week_start or "").strip()
    if clean_ws:
        try:
            start_d = date.fromisoformat(clean_ws)
        except ValueError as exc:
            raise ValueError(f"Invalid week_start ISO date: {week_start}") from exc
    else:
        today = datetime.now(zone).date()
        start_d = today - timedelta(days=today.weekday())

    end_d = start_d + timedelta(days=6)
    prev_start_d = start_d - timedelta(days=7)
    prev_end_d = start_d - timedelta(days=1)

    user_id = current_account_id()
    target_db = (db_path or focus_ledger_db_path()).resolve()

    day_secs: dict[str, float] = {(start_d + timedelta(days=i)).isoformat(): 0.0 for i in range(7)}
    subj_secs: dict[str, float] = {}
    surface_secs: dict[str, float] = {}
    prev_sec = 0.0

    if target_db.is_file():
        try:
            with read_database(target_db) as conn:
                has_table = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='focus_duration_weekly_rollup'"
                ).fetchone()
                if has_table:
                    cur_rows = conn.execute(
                        """
                        SELECT local_date, subject_id, surface_kind, COALESCE(SUM(active_seconds), 0.0)
                        FROM focus_duration_weekly_rollup
                        WHERE user_id = ? AND local_date >= ? AND local_date <= ?
                        GROUP BY local_date, subject_id, surface_kind
                        """,
                        (user_id, start_d.isoformat(), end_d.isoformat()),
                    ).fetchall()
                    for row in cur_rows:
                        d_iso = str(row[0] or "")
                        sid = str(row[1] or "")
                        skind = str(row[2] or "")
                        secs = float(row[3] or 0.0)
                        if d_iso in day_secs:
                            day_secs[d_iso] += secs
                        if secs > 0.0:
                            subj_secs[sid] = subj_secs.get(sid, 0.0) + secs
                            surface_secs[skind] = surface_secs.get(skind, 0.0) + secs

                    prev_row = conn.execute(
                        """
                        SELECT COALESCE(SUM(active_seconds), 0.0)
                        FROM focus_duration_weekly_rollup
                        WHERE user_id = ? AND local_date >= ? AND local_date <= ?
                        """,
                        (user_id, prev_start_d.isoformat(), prev_end_d.isoformat()),
                    ).fetchone()
                    prev_sec = float(prev_row[0] or 0.0) if prev_row else 0.0
        except Exception:
            logger.debug("Failed reading focus_ledger weekly summary", exc_info=True)

    total_sec = sum(day_secs.values())
    total_minutes = round(total_sec / 60.0, 1)
    prev_week_minutes = round(prev_sec / 60.0, 1)
    delta_pct = (
        None
        if prev_week_minutes == 0.0
        else round(((total_minutes - prev_week_minutes) / prev_week_minutes) * 100.0, 1)
    )
    active_days = sum(1 for secs in day_secs.values() if secs > 0.0)

    subjects = [
        {
            "subject_id": sid,
            "label_zh": subject_label_zh(sid),
            "minutes": round(secs / 60.0, 1),
            "share_pct": round((secs / total_sec) * 100.0, 1) if total_sec > 0.0 else 0.0,
        }
        for sid, secs in sorted(subj_secs.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    daily_7d = [
        {
            "date": (start_d + timedelta(days=i)).isoformat(),
            "weekday_index": (start_d + timedelta(days=i)).weekday(),
            "minutes": round(day_secs[(start_d + timedelta(days=i)).isoformat()] / 60.0, 1),
        }
        for i in range(7)
    ]

    surfaces = [
        {
            "surface_kind": skind,
            "minutes": round(secs / 60.0, 1),
        }
        for skind, secs in sorted(surface_secs.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    return {
        "week_start": start_d.isoformat(),
        "week_end": end_d.isoformat(),
        "timezone": zone.key,
        "total_minutes": total_minutes,
        "prev_week_minutes": prev_week_minutes,
        "delta_pct": delta_pct,
        "active_days": active_days,
        "subjects": subjects,
        "daily_7d": daily_7d,
        "surfaces": surfaces,
    }
