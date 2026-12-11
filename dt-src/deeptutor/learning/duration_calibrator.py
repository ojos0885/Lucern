"""7-day self-calibrating pace multiplier over ``director_item_runs`` (Headless Core).

Computes per-(user, workspace, subject[, item_kind]) duration calibration from
completed director runs over the trailing 7 days using:
- Winsorized ratio ``r_i = clip(actual_active_sec / max(60.0, est_minutes * 60.0), 0.4, 2.5)``
- Chronological Exponential Moving Average ``EMA_{alpha=0.35}``
- Bayesian cold-start shrinkage ``(n * EMA + 5.0) / (n + 5.0)`` (exact ``1.0`` when ``n == 0``)
"""

from __future__ import annotations

from pathlib import Path
import sqlite3
import time

from deeptutor.services.storage.store_registry import read_database

CALIBRATION_WINDOW_DAYS = 7.0
CALIBRATION_EMA_ALPHA = 0.35
CALIBRATION_SHRINKAGE_PRIOR = 5.0
MIN_RATIO = 0.4
MAX_RATIO = 2.5
_DAY_SECONDS = 86400.0


def winsorize_ratio(actual_active_sec: float, est_minutes: float) -> float:
    """Return Winsorized [0.4, 2.5] actual-to-estimated duration ratio."""
    denom = max(60.0, float(est_minutes or 1.0) * 60.0)
    raw = float(actual_active_sec) / denom
    return min(MAX_RATIO, max(MIN_RATIO, raw))


def calibrate_minutes(est_minutes: int | float, multiplier: float) -> int:
    """Apply calibrated multiplier to estimated minutes with safe lower bound."""
    clean_est = max(1.0, float(est_minutes or 1.0))
    clean_mult = min(MAX_RATIO, max(MIN_RATIO, float(multiplier or 1.0)))
    return max(1, int(round(clean_est * clean_mult)))


def compute_duration_calibration(
    db_path: Path | str,
    *,
    user_id: str = "local",
    workspace_id: str = "default",
    subject_id: str,
    item_kind: str | None = None,
    now: float | None = None,
) -> tuple[float, int]:
    """Compute ``(calibrated_multiplier, sample_count)`` from trailing 7-day completed runs."""
    clean_subj = str(subject_id or "").strip()
    if not clean_subj:
        return (1.0, 0)

    path = Path(db_path)
    if not path.is_file():
        return (1.0, 0)

    ref_now = float(now) if now is not None else time.time()
    cutoff = ref_now - CALIBRATION_WINDOW_DAYS * _DAY_SECONDS
    uid = str(user_id or "local")
    ws = str(workspace_id or "default")
    clean_kind = str(item_kind).strip() if item_kind else None

    try:
        with read_database(path) as conn:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='director_item_runs'"
            ).fetchone()
            if has_table is None:
                return (1.0, 0)

            if clean_kind:
                rows = conn.execute(
                    """
                    SELECT est_minutes, actual_active_sec
                    FROM director_item_runs
                    WHERE user_id = ?
                      AND workspace_id = ?
                      AND subject_id = ?
                      AND item_kind = ?
                      AND outcome = 'completed'
                      AND actual_active_sec > 0
                      AND created_at >= ?
                    ORDER BY created_at ASC, updated_at ASC, run_id ASC
                    """,
                    (uid, ws, clean_subj, clean_kind, cutoff),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT est_minutes, actual_active_sec
                    FROM director_item_runs
                    WHERE user_id = ?
                      AND workspace_id = ?
                      AND subject_id = ?
                      AND outcome = 'completed'
                      AND actual_active_sec > 0
                      AND created_at >= ?
                    ORDER BY created_at ASC, updated_at ASC, run_id ASC
                    """,
                    (uid, ws, clean_subj, cutoff),
                ).fetchall()
    except (FileNotFoundError, sqlite3.Error, OSError):
        return (1.0, 0)

    if not rows:
        return (1.0, 0)

    ratios: list[float] = []
    for row in rows:
        est_min = float(row[0] if row[0] is not None else 1.0)
        act_sec = float(row[1] if row[1] is not None else 0.0)
        if act_sec <= 0.0:
            continue
        ratios.append(winsorize_ratio(act_sec, est_min))

    n = len(ratios)
    if n == 0:
        return (1.0, 0)

    ema = ratios[0]
    for r_i in ratios[1:]:
        ema = CALIBRATION_EMA_ALPHA * r_i + (1.0 - CALIBRATION_EMA_ALPHA) * ema

    rho_hat = (n * ema + CALIBRATION_SHRINKAGE_PRIOR) / (n + CALIBRATION_SHRINKAGE_PRIOR)
    rho_hat = min(MAX_RATIO, max(MIN_RATIO, rho_hat))
    return (round(rho_hat, 4), n)


__all__ = [
    "CALIBRATION_EMA_ALPHA",
    "CALIBRATION_SHRINKAGE_PRIOR",
    "CALIBRATION_WINDOW_DAYS",
    "MAX_RATIO",
    "MIN_RATIO",
    "calibrate_minutes",
    "compute_duration_calibration",
    "winsorize_ratio",
]
