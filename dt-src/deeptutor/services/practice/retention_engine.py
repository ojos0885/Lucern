"""R79 Batch 79.2 — Anti-Backlog Bankruptcy & 5-Minute Minimum Daily Streak Contract.

Addresses the #1 D14–D30 churn cause in FSRS/Anki apps ("backlog bankruptcy"
after missing 3+ days) without corrupting memory science:

1. **Backlog Smoothing (`smooth_overdue_backlog`)**:
   - Keeps the highest-risk due cards (lowest current retrievability) scheduled for TODAY (`keep_today`, default 15).
   - Smoothly spreads remaining overdue backlog across the next ``spread_days``
     (3 or 5 days).
   - **Strict FSRS invariant**: modifies ONLY ``due_at`` and ``version`` — NEVER
     amputates ``stability``, ``difficulty``, ``streak``, or ``review_count``.
2. **5-Minute Minimum Daily Contract (`get_daily_min_contract`)**:
   - Tracks whether the learner has completed today's 5-card minimum habit floor
     (~5 minutes) to preserve momentum even on busy days.

Architectural boundary: belongs to TARN Core (``memory`` domain) and MUST NOT
import ``deeptutor.api``.
"""

from __future__ import annotations

import logging
from pathlib import Path
import sqlite3
import time
from typing import Any, Literal

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .scheduler import (
    DAY,
    DEFAULT_DAILY_BUDGET,
    compute_card_retrievability,
    validate_review_time,
    day_bounds,
    load_study_target,
)

logger = logging.getLogger(__name__)

DEFAULT_MIN_CONTRACT_CARDS = 5
DEFAULT_MIN_READING_ACTIONS = 3
BACKLOG_ALERT_THRESHOLD = 30
COMEBACK_GAP_DAYS_THRESHOLD = 3
COMEBACK_OVERDUE_THRESHOLD = 15
POST_EXAM_DESIRED_RETENTION = 0.75
STANDARD_DESIRED_RETENTION = 0.90
MaintenanceMode = Literal["standard", "post_exam", "frozen"]


def _read_maintenance_mode() -> MaintenanceMode:
    try:
        from deeptutor.services.cognition.preferences import read_preference

        saved = read_preference("practice_maintenance_mode", None)
        mode = str((saved or {}).get("mode") or "").strip().lower()
        if mode in {"standard", "post_exam", "frozen"}:
            return mode  # type: ignore[return-value]
    except Exception:  # noqa: BLE001
        pass
    try:
        target = load_study_target(timezone="UTC")
        if float(target.get("desired_retention") or STANDARD_DESIRED_RETENTION) <= 0.78:
            return "post_exam"
    except Exception:  # noqa: BLE001
        pass
    return "standard"


def _write_maintenance_mode(mode: MaintenanceMode) -> None:
    try:
        from deeptutor.services.cognition.preferences import edit_preference

        with edit_preference("practice_maintenance_mode", None) as pref:
            pref["mode"] = mode
            pref["updated_at"] = time.time()
    except Exception as exc:  # noqa: BLE001
        logger.debug("retention_engine: write maintenance mode skipped: %s", exc)


def _count_reading_actions_today(
    conn: sqlite3.Connection,
    db_path: Path,
    start_today: float,
    end_today: float,
) -> int:
    """Strictly read-only count of genuine reading/study actions today (never creates DB files)."""
    total = 0
    try:
        has_fb = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_feedback_events'"
        ).fetchone()
        if has_fb:
            total += int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM practice_feedback_events
                    WHERE voided_at IS NULL
                      AND rating IN ('reading_section', 'reading_note', 'reading_highlight')
                      AND created_at >= ? AND created_at < ?
                    """,
                    (start_today, end_today),
                ).fetchone()[0]
                or 0
            )
    except sqlite3.Error:
        pass

    # Also inspect read-only `reading_activities` if present in the same DB or sibling learning store
    from deeptutor.learning.storage import LearningStore

    candidate_dbs = [db_path, LearningStore.default_db_path()]
    seen: set[Path] = set()
    for cand in candidate_dbs:
        try:
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved in seen or not resolved.is_file():
            continue
        seen.add(resolved)
        try:
            with open_sqlite(resolved.as_uri() + "?mode=ro", uri=True, timeout=2.0) as rconn:
                has_ra = rconn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='reading_activities'"
                ).fetchone()
                if has_ra:
                    total += int(
                        rconn.execute(
                            """
                            SELECT COUNT(*) FROM reading_activities
                            WHERE created_at >= ? AND created_at < ?
                            """,
                            (start_today, end_today),
                        ).fetchone()[0]
                        or 0
                    )
        except sqlite3.Error:
            continue
    return total


def _resolve_daily_budget(timezone_name: str) -> int:
    try:
        target = load_study_target(timezone=timezone_name or "UTC")
        return max(5, min(200, int(target.get("daily_budget") or DEFAULT_DAILY_BUDGET)))
    except Exception:  # noqa: BLE001
        return DEFAULT_DAILY_BUDGET


def _finalize_contract_dict(
    *,
    target: int,
    reviewed_today: int,
    reading_actions_today: int,
    overdue_count: int,
    due_today_count: int,
    total_cards: int,
    daily_budget: int,
    days_since_last_review: int | None = None,
    maintenance_mode: MaintenanceMode = "standard",
    desired_retention: float = STANDARD_DESIRED_RETENTION,
    frozen_count: int = 0,
) -> dict[str, Any]:
    completed_by_reviews = reviewed_today >= target
    completed_by_reading = reading_actions_today >= DEFAULT_MIN_READING_ACTIONS
    completed = completed_by_reviews or completed_by_reading
    completed_via = (
        "reviews" if completed_by_reviews else ("reading" if completed_by_reading else "none")
    )
    remaining = 0 if completed else max(0, target - reviewed_today)
    review_ratio = reviewed_today / target if target > 0 else 1.0
    reading_ratio = reading_actions_today / DEFAULT_MIN_READING_ACTIONS
    progress_pct = 100 if completed else min(100, int(round(max(review_ratio, reading_ratio) * 100)))
    backlog_alert = overdue_count >= BACKLOG_ALERT_THRESHOLD
    comeback_gap_detected = bool(
        days_since_last_review is not None
        and days_since_last_review >= COMEBACK_GAP_DAYS_THRESHOLD
        and overdue_count >= COMEBACK_OVERDUE_THRESHOLD
    )
    recommended_spread = 5 if overdue_count >= 90 else 3
    today_target_cards = min(due_today_count, daily_budget)
    backlog_pool_count = max(0, due_today_count - daily_budget)

    return {
        "min_cards": target,
        "reviewed_today": reviewed_today,
        "reading_actions_today": reading_actions_today,
        "min_reading_actions": DEFAULT_MIN_READING_ACTIONS,
        "remaining": remaining,
        "completed": completed,
        "completed_via": completed_via,
        "progress_pct": progress_pct,
        "overdue_count": overdue_count,
        "due_today_count": due_today_count,
        "daily_budget": daily_budget,
        "today_target_cards": today_target_cards,
        "backlog_pool_count": backlog_pool_count,
        "total_cards": total_cards,
        "backlog_alert": backlog_alert,
        "recommended_spread_days": recommended_spread,
        "days_since_last_review": days_since_last_review,
        "comeback_gap_detected": comeback_gap_detected,
        "maintenance_mode": maintenance_mode,
        "desired_retention": round(float(desired_retention), 3),
        "frozen_count": frozen_count,
    }


def get_daily_min_contract(
    db_path: Path,
    *,
    min_cards: int = DEFAULT_MIN_CONTRACT_CARDS,
    timezone_name: str = "Asia/Shanghai",
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Return today's 5-minute minimum study rhythm contract status and backlog pressure."""
    from .storage import PracticeStore, initialize_practice

    target = max(1, min(30, int(min_cards or DEFAULT_MIN_CONTRACT_CARDS)))
    now_ts = float(now) if now is not None else time.time()
    try:
        start_today, end_today = day_bounds(timezone_name or "UTC", now_ts)
    except ValueError:
        start_today, end_today = day_bounds("UTC", now_ts)

    reviewed_today = 0
    reading_actions_today = 0
    overdue_count = 0
    due_today_count = 0
    total_cards = 0
    frozen_count = 0
    days_since_last_review: int | None = None

    from deeptutor.multi_user.learning_access import notebook_entry_acl_sql
    from .learner_model import exclude_paper_fsrs_entry_sql

    acl_sql, acl_params = notebook_entry_acl_sql(allowed_material_ids, alias="n")

    if db_path.exists():
        pstore = PracticeStore(db_path)
        with pstore.connect() as conn:
            has_ne = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if has_ne:
                initialize_practice(conn)
                paper_guard = exclude_paper_fsrs_entry_sql(conn, alias="n")
                total_cards = int(
                    conn.execute(
                        f"""
                        SELECT COUNT(*) FROM notebook_entries n
                        LEFT JOIN sessions s ON s.id = n.session_id
                        WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
                          AND {paper_guard}
                          {acl_sql}
                        """,  # nosec B608
                        acl_params,
                    ).fetchone()[0]
                    or 0
                )
                reviewed_today = int(
                    conn.execute(
                        f"""
                        SELECT COUNT(*) FROM practice_review_events e
                        JOIN notebook_entries n ON n.id = e.entry_id
                        LEFT JOIN sessions s ON s.id = n.session_id
                        WHERE e.undone_at IS NULL
                          AND COALESCE(e.is_cram, 0) = 0
                          AND e.reviewed_at >= ? AND e.reviewed_at < ?
                          AND (n.session_id IS NULL OR s.deleted_at IS NULL)
                          AND {paper_guard}
                          {acl_sql}
                        """,  # nosec B608 - fixed scope SQL; values bound
                        (start_today, end_today, *acl_params),
                    ).fetchone()[0]
                    or 0
                )
                overdue_count = int(
                    conn.execute(
                        f"""
                        SELECT COUNT(*) FROM practice_review_state r
                        JOIN notebook_entries n ON n.id = r.entry_id
                        LEFT JOIN sessions s ON s.id = n.session_id
                        WHERE COALESCE(r.suspended, 0) = 0 AND r.due_at IS NOT NULL AND r.due_at < ?
                          AND (n.session_id IS NULL OR s.deleted_at IS NULL)
                          AND {paper_guard}
                          {acl_sql}
                        """,  # nosec B608 - fixed scope SQL; values bound
                        (start_today, *acl_params),
                    ).fetchone()[0]
                    or 0
                )
                due_today_count = int(
                    conn.execute(
                        f"""
                        SELECT COUNT(*) FROM practice_review_state r
                        JOIN notebook_entries n ON n.id = r.entry_id
                        LEFT JOIN sessions s ON s.id = n.session_id
                        WHERE COALESCE(r.suspended, 0) = 0 AND r.due_at IS NOT NULL AND r.due_at < ?
                          AND (n.session_id IS NULL OR s.deleted_at IS NULL)
                          AND {paper_guard}
                          {acl_sql}
                        """,  # nosec B608 - fixed scope SQL; values bound
                        (end_today, *acl_params),
                    ).fetchone()[0]
                    or 0
                )
                frozen_count = int(
                    conn.execute(
                        f"""
                        SELECT COUNT(*) FROM practice_review_state r
                        JOIN notebook_entries n ON n.id = r.entry_id
                        LEFT JOIN sessions s ON s.id = n.session_id
                        WHERE COALESCE(r.suspended, 0) = 1
                          AND (n.session_id IS NULL OR s.deleted_at IS NULL)
                          AND {paper_guard}
                          {acl_sql}
                        """,  # nosec B608 - fixed scope SQL; values bound
                        acl_params,
                    ).fetchone()[0]
                    or 0
                )
                last_rev_row = conn.execute(
                    f"""
                    SELECT MAX(e.reviewed_at) FROM practice_review_events e
                    JOIN notebook_entries n ON n.id = e.entry_id
                    LEFT JOIN sessions s ON s.id = n.session_id
                    WHERE e.undone_at IS NULL
                      AND COALESCE(e.is_cram, 0) = 0
                      AND e.reviewed_at < ?
                      AND (n.session_id IS NULL OR s.deleted_at IS NULL)
                      AND {paper_guard}
                      {acl_sql}
                    """,  # nosec B608 - fixed scope SQL; values bound
                    (start_today, *acl_params),
                ).fetchone()
                last_rev_ts = float(last_rev_row[0]) if last_rev_row and last_rev_row[0] is not None else None
                if last_rev_ts is not None and reviewed_today == 0:
                    gap_days = int((start_today - last_rev_ts) // DAY) + 1
                    days_since_last_review = max(1, gap_days)
                elif reviewed_today > 0:
                    days_since_last_review = 0
            reading_actions_today = _count_reading_actions_today(
                conn, db_path, start_today, end_today
            )

    maintenance_mode = _read_maintenance_mode()
    try:
        study_target = load_study_target(timezone=timezone_name or "UTC")
        desired_retention = float(study_target.get("desired_retention") or STANDARD_DESIRED_RETENTION)
    except Exception:  # noqa: BLE001
        desired_retention = (
            POST_EXAM_DESIRED_RETENTION if maintenance_mode == "post_exam" else STANDARD_DESIRED_RETENTION
        )

    return _finalize_contract_dict(
        target=target,
        reviewed_today=reviewed_today,
        reading_actions_today=reading_actions_today,
        overdue_count=overdue_count,
        due_today_count=due_today_count,
        total_cards=total_cards,
        daily_budget=_resolve_daily_budget(timezone_name),
        days_since_last_review=days_since_last_review,
        maintenance_mode=maintenance_mode,
        desired_retention=desired_retention,
        frozen_count=frozen_count,
    )


def aggregate_daily_min_contracts(
    contracts: list[dict[str, Any]],
    *,
    min_cards: int = DEFAULT_MIN_CONTRACT_CARDS,
    timezone_name: str = "Asia/Shanghai",
) -> dict[str, Any]:
    """Aggregate per-workspace daily minimum contract rows for ``all_workspaces=True`` views."""
    target = max(1, min(30, int(min_cards or DEFAULT_MIN_CONTRACT_CARDS)))
    reviewed_today = sum(int(row.get("reviewed_today") or 0) for row in contracts)
    reading_actions_today = sum(int(row.get("reading_actions_today") or 0) for row in contracts)
    overdue_count = sum(int(row.get("overdue_count") or 0) for row in contracts)
    due_today_count = sum(int(row.get("due_today_count") or 0) for row in contracts)
    total_cards = sum(int(row.get("total_cards") or 0) for row in contracts)
    frozen_count = sum(int(row.get("frozen_count") or 0) for row in contracts)
    gap_values = [
        int(row["days_since_last_review"])
        for row in contracts
        if row.get("days_since_last_review") is not None
    ]
    days_since_last_review = min(gap_values) if gap_values else None
    daily_budget = _resolve_daily_budget(timezone_name)
    maintenance_mode = _read_maintenance_mode()
    try:
        study_target = load_study_target(timezone=timezone_name or "UTC")
        desired_retention = float(study_target.get("desired_retention") or STANDARD_DESIRED_RETENTION)
    except Exception:  # noqa: BLE001
        desired_retention = (
            POST_EXAM_DESIRED_RETENTION if maintenance_mode == "post_exam" else STANDARD_DESIRED_RETENTION
        )
    return _finalize_contract_dict(
        target=target,
        reviewed_today=reviewed_today,
        reading_actions_today=reading_actions_today,
        overdue_count=overdue_count,
        due_today_count=due_today_count,
        total_cards=total_cards,
        daily_budget=daily_budget,
        days_since_last_review=days_since_last_review,
        maintenance_mode=maintenance_mode,
        desired_retention=desired_retention,
        frozen_count=frozen_count,
    )


def smooth_overdue_backlog(
    db_path: Path,
    *,
    spread_days: int = 3,
    keep_today: int = 15,
    timezone_name: str = "Asia/Shanghai",
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Spread overdue cards smoothly over ``spread_days`` while preserving FSRS stability."""
    from .storage import PracticeStore, initialize_practice

    days = max(2, min(14, int(spread_days or 3)))
    keep = max(5, min(60, int(keep_today or 15)))
    now_ts = validate_review_time(now) if now is not None else time.time()
    try:
        start_today, _ = day_bounds(timezone_name or "UTC", now_ts)
    except ValueError:
        start_today, _ = day_bounds("UTC", now_ts)

    if not db_path.exists():
        return {
            "ok": True,
            "rescheduled_count": 0,
            "kept_today": 0,
            "spread_days": days,
            "per_day_counts": {},
        }

    from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

    acl_sql, acl_params = notebook_entry_acl_sql(allowed_material_ids, alias="n")

    pstore = PracticeStore(db_path)
    per_day_counts: dict[str, int] = {}
    rescheduled = 0
    kept_today = 0

    with pstore.connect() as conn:
        has_ne = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_ne:
            return {
                "ok": True,
                "rescheduled_count": 0,
                "kept_today": 0,
                "spread_days": days,
                "per_day_counts": {},
            }
        initialize_practice(conn)
        from .learner_model import exclude_paper_fsrs_entry_sql

        paper_guard = exclude_paper_fsrs_entry_sql(conn, alias="n")
        rows = conn.execute(
            f"""
            SELECT r.entry_id, r.due_at, r.interval_days, r.stability, r.difficulty,
                   r.review_count, r.last_review_at, r.effective_anchor_at, r.version
            FROM practice_review_state r
            JOIN notebook_entries n ON n.id = r.entry_id
            LEFT JOIN sessions s ON s.id = n.session_id
            WHERE COALESCE(r.suspended, 0) = 0
              AND r.due_at IS NOT NULL
              AND r.due_at <= ?
              AND (n.session_id IS NULL OR s.deleted_at IS NULL)
              AND {paper_guard}
              {acl_sql}
            """,  # nosec B608 - fixed scope SQL; values bound
            (now_ts, *acl_params),
        ).fetchall()

        if len(rows) <= keep:
            return {
                "ok": True,
                "rescheduled_count": 0,
                "kept_today": len(rows),
                "spread_days": days,
                "per_day_counts": {},
            }

        # Protect the least retrievable due cards. Later-today cards never consume this quota.
        from .fsrs_optimizer_local import get_active_fsrs_weights

        weights = get_active_fsrs_weights(db_path)
        scored = []
        for r in rows:
            rd = dict(r)
            retr = compute_card_retrievability(rd, now_ts, weights=weights)
            scored.append((retr, float(rd["due_at"]), int(rd["entry_id"]), int(rd.get("version") or 0)))
        scored.sort()

        kept_today = keep
        overflow = scored[keep:]

        conn.execute("BEGIN IMMEDIATE")
        overflow_len = len(overflow)
        for idx, (_retr, _old_due, entry_id, ver) in enumerate(overflow):
            # The riskiest remaining cards get the earliest available day.
            day_offset = min(days, (idx * days) // max(1, overflow_len) + 1)  # +1 .. +days
            # Place cleanly near morning of target local day (+9h after midnight)
            target_due = start_today + day_offset * DAY + 9 * 3600
            changed = conn.execute(
                """
                UPDATE practice_review_state
                SET due_at = ?, version = version + 1
                WHERE entry_id = ? AND version = ? AND due_at = ? AND COALESCE(suspended, 0) = 0
                """,
                (target_due, entry_id, ver, _old_due),
            )
            if changed.rowcount != 1:
                continue
            bucket_key = f"+{day_offset}d"
            per_day_counts[bucket_key] = per_day_counts.get(bucket_key, 0) + 1
            rescheduled += 1
        conn.commit()

    if rescheduled > 0:
        try:
            from .background_scheduler import notify_practice_mutated

            notify_practice_mutated(db_path)
        except Exception as exc:  # noqa: BLE001
            logger.debug("retention_engine:L367 fallback skipped: %s", exc)

    return {
        "ok": True,
        "rescheduled_count": rescheduled,
        "kept_today": kept_today,
        "spread_days": days,
        "per_day_counts": per_day_counts,
    }


def apply_maintenance_mode(
    db_path: Path,
    *,
    mode: MaintenanceMode,
    timezone_name: str = "Asia/Shanghai",
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Switch between standard (90%), post-exam low-maintenance (75%), and frozen/archived mode.

    Strict FSRS invariant: NEVER alters ``stability``, ``difficulty``, ``streak``, or ``review_count``.
    """
    from deeptutor.learning.scheduler import fsrs_next_interval
    from .scheduler import save_study_target
    from .storage import PracticeStore, initialize_practice

    if mode not in {"standard", "post_exam", "frozen"}:
        raise ValueError(f"Unsupported maintenance mode: {mode}")

    now_ts = validate_review_time(now) if now is not None else time.time()
    target_retention = (
        POST_EXAM_DESIRED_RETENTION if mode == "post_exam" else STANDARD_DESIRED_RETENTION
    )

    if mode in {"standard", "post_exam"}:
        save_study_target(desired_retention=target_retention, timezone=timezone_name or "UTC")
    _write_maintenance_mode(mode)

    affected_cards = 0
    if db_path.exists():
        from deeptutor.multi_user.learning_access import notebook_entry_acl_sql
        from .learner_model import exclude_paper_fsrs_entry_sql

        acl_sql, acl_params = notebook_entry_acl_sql(allowed_material_ids, alias="n")
        pstore = PracticeStore(db_path)
        with pstore.connect() as conn:
            has_ne = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if has_ne:
                initialize_practice(conn)
                paper_guard = exclude_paper_fsrs_entry_sql(conn, alias="n")
                rows = conn.execute(
                    f"""
                    SELECT r.entry_id, r.due_at, r.stability, r.last_review_at,
                           COALESCE(r.suspended, 0) AS suspended, r.version
                    FROM practice_review_state r
                    JOIN notebook_entries n ON n.id = r.entry_id
                    LEFT JOIN sessions s ON s.id = n.session_id
                    WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
                      AND {paper_guard}
                      {acl_sql}
                    """,  # nosec B608 - fixed scope SQL; values bound
                    acl_params,
                ).fetchall()

                conn.execute("BEGIN IMMEDIATE")
                for row in rows:
                    entry_id = int(row["entry_id"])
                    ver = int(row["version"] or 0)
                    was_suspended = int(row["suspended"] or 0)
                    if mode == "frozen":
                        if was_suspended == 0:
                            cur = conn.execute(
                                """
                                UPDATE practice_review_state
                                SET suspended = 1, version = version + 1
                                WHERE entry_id = ? AND version = ?
                                """,
                                (entry_id, ver),
                            )
                            affected_cards += int(cur.rowcount or 0)
                    else:
                        stability = row["stability"]
                        last_rev = row["last_review_at"]
                        new_due = row["due_at"]
                        if stability is not None and float(stability) > 0 and last_rev is not None:
                            ivl_days = max(1.0, float(fsrs_next_interval(float(stability), target_retention)))
                            projected = float(last_rev) + ivl_days * DAY
                            if mode == "post_exam":
                                new_due = max(float(new_due or projected), projected)
                            else:
                                new_due = projected
                        if was_suspended == 1 or new_due != row["due_at"]:
                            cur = conn.execute(
                                """
                                UPDATE practice_review_state
                                SET suspended = 0, due_at = ?, version = version + 1
                                WHERE entry_id = ? AND version = ?
                                """,
                                (new_due, entry_id, ver),
                            )
                            affected_cards += int(cur.rowcount or 0)
                conn.commit()

        if affected_cards > 0:
            try:
                from .background_scheduler import notify_practice_mutated

                notify_practice_mutated(db_path)
            except Exception as exc:  # noqa: BLE001
                logger.debug("retention_engine: maintenance notify skipped: %s", exc)

    return {
        "ok": True,
        "mode": mode,
        "desired_retention": round(target_retention, 3),
        "affected_cards": affected_cards,
    }


__all__ = [
    "DEFAULT_MIN_CONTRACT_CARDS",
    "DEFAULT_MIN_READING_ACTIONS",
    "BACKLOG_ALERT_THRESHOLD",
    "COMEBACK_GAP_DAYS_THRESHOLD",
    "COMEBACK_OVERDUE_THRESHOLD",
    "POST_EXAM_DESIRED_RETENTION",
    "STANDARD_DESIRED_RETENTION",
    "MaintenanceMode",
    "aggregate_daily_min_contracts",
    "apply_maintenance_mode",
    "get_daily_min_contract",
    "smooth_overdue_backlog",
]
