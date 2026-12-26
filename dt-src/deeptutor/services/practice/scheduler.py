"""Unified FSRS-6 21-parameter spaced repetition with exam-deadline & CBM calibration guards.

Unifies Practice spaced repetition onto the calibrated 21-weight FSRS-6 DSR model
in :mod:`deeptutor.learning.scheduler` (with full backward compatibility for legacy
19-weight FSRS-5 saved vectors and SQLite columns):
- Trainable power-law retrievability: R(t, S) = (1 + F * t / S)^(-w20), R(S, S) = 0.90.
- 21-parameter FSRS-6 stability, short-term saturation (w19), and damped difficulty mean-reversion.
- Exam-deadline aware desired retention scaling & pre-exam interval capping (CMRR / Exam Plan).
- Certainty-Based Marking (CBM) lucky-guess intercept & hypercorrection reset.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from heapq import heappop, heappush
import json
import logging
import math
from pathlib import Path
import sqlite3
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from deeptutor.learning.scheduler import (
    DEFAULT_FSRS_WEIGHTS,
    fsrs_decay_for_weights,
    fsrs_factor_for_decay,
    fsrs_next_interval,
    fsrs_power_forgetting_curve,
    fsrs_stability_from_interval,
    fsrs_step_dsr,
    normalize_fsrs_weights,
    validate_desired_retention,
    validate_review_count,
    validate_review_time,
)

logger = logging.getLogger(__name__)

DAY = 86400
FSRS_DECAY = fsrs_decay_for_weights(DEFAULT_FSRS_WEIGHTS)
FSRS_FACTOR = fsrs_factor_for_decay(FSRS_DECAY)
Rating = Literal["again", "hard", "good", "easy"]
# Python caches Optional[Literal[...]] across equal sets, even when two
# domains publish the options in opposite orders. Keep the review scale
# separate from CBM so importing placement cannot reorder the API schema.
ConfidenceLevel = Annotated[Literal["guess", "unsure", "certain"], "review-confidence"]
CardState = Literal["new", "learning", "review", "relearning"]

CONFIDENCE_PROB: dict[str, float] = {
    "guess": 0.35,
    "unsure": 0.70,
    "certain": 0.95,
}
_RATING_TO_GRADE: dict[str, int] = {"again": 1, "hard": 2, "good": 3, "easy": 4}
_STUDY_TARGET_FILENAME = "practice_study_target.json"
DEFAULT_DAILY_BUDGET = 20
DEFAULT_NEW_CARDS_PER_DAY = 15
DEFAULT_DESIRED_RETENTION = 0.90
DEFAULT_EASY_DAYS_WEIGHTS: tuple[float, ...] = (1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0)

_WEEKDAY_NAME_TO_INDEX: dict[str, int] = {
    "0": 0,
    "mon": 0,
    "monday": 0,
    "1": 1,
    "tue": 1,
    "tues": 1,
    "tuesday": 1,
    "2": 2,
    "wed": 2,
    "wednesday": 2,
    "3": 3,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "thursday": 3,
    "4": 4,
    "fri": 4,
    "friday": 4,
    "5": 5,
    "sat": 5,
    "saturday": 5,
    "6": 6,
    "sun": 6,
    "sunday": 6,
}

# Standard FSRS piecewise fuzz factors (MIT reference: open-spaced-repetition/fsrs4anki-helper)
_FSRS_FUZZ_RANGES: tuple[tuple[float, float, float], ...] = (
    (2.5, 7.0, 0.15),
    (7.0, 20.0, 0.10),
    (20.0, math.inf, 0.05),
)


def day_bounds(timezone: str, now: float) -> tuple[float, float]:
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Unknown timezone") from exc
    today = datetime.fromtimestamp(now, zone).date()
    # Construct both midnights: a local day is not necessarily 24 hours (DST).
    return (
        datetime.combine(today, time.min, zone).timestamp(),
        datetime.combine(today + timedelta(days=1), time.min, zone).timestamp(),
    )


def compute_retrievability(
    elapsed_days: float,
    stability_days: float,
    *,
    decay: float | None = None,
    weights: Sequence[float] | None = None,
) -> float:
    """FSRS-6 power-law forgetting curve: R(t, S) = (1 + F * t / S)^(-w20), R(S, S) == 0.90."""
    if elapsed_days <= 0.0:
        return 1.0
    stability = max(0.1, float(stability_days))
    resolved_decay = decay if decay is not None else (
        fsrs_decay_for_weights(weights) if weights is not None else None
    )
    value = fsrs_power_forgetting_curve(float(elapsed_days), stability, decay=resolved_decay)
    return max(0.0, min(1.0, round(value, 4)))


def _resolve_stability(
    state: dict | None,
    base_retention: float = DEFAULT_DESIRED_RETENTION,
    *,
    decay: float | None = None,
) -> float:
    """Resolve true FSRS stability S (days), lazily recovering legacy rows without overwriting S with capped intervals."""
    if not state:
        return DEFAULT_FSRS_WEIGHTS[2]
    raw_s = state.get("stability")
    if raw_s is not None:
        try:
            s_val = float(raw_s)
            if s_val > 0.0:
                return max(0.1, s_val)
        except (TypeError, ValueError) as exc:
            logger.debug("Invalid stored stability %r; recovering from interval: %s", raw_s, exc)
    ivl = max(0.1, float(state.get("interval_days") or 1.0))
    return max(0.1, fsrs_stability_from_interval(ivl, base_retention, decay=decay))


def _resolve_difficulty_norm(state: dict | None) -> float:
    """Resolve normalized difficulty in [0, 1] from native FSRS difficulty [1, 10] or legacy ease."""
    if not state:
        return _ease_to_difficulty_norm(2.5)
    raw_d = state.get("difficulty")
    if raw_d is not None:
        try:
            d10 = min(10.0, max(1.0, float(raw_d)))
            return (d10 - 1.0) / 9.0
        except (TypeError, ValueError) as exc:
            logger.debug("Invalid stored difficulty %r; falling back to ease: %s", raw_d, exc)
    return _ease_to_difficulty_norm(float(state.get("ease", 2.5)))


def _norm_to_d10(d_norm: float) -> float:
    return 1.0 + 9.0 * min(1.0, max(0.0, float(d_norm)))


def _effective_anchor(last_review_at: Any, effective_anchor_at: Any) -> float | None:
    if last_review_at is not None and effective_anchor_at is not None:
        return max(float(last_review_at), float(effective_anchor_at))
    if effective_anchor_at is not None:
        return float(effective_anchor_at)
    if last_review_at is not None:
        return float(last_review_at)
    return None


def has_review_history(row: Mapping[str, Any]) -> bool:
    """Queue priorities are not evidence that a learner has reviewed a card."""
    return int(row.get("review_count") or 0) > 0 and float(row.get("last_review_at") or 0) > 0


def compute_card_retrievability(
    state: dict | None,
    now: float,
    *,
    weights: Sequence[float] | None = None,
) -> float:
    """Compute current memory retrievability in [0, 1] for a practice review state using true FSRS-6 stability & decay."""
    now = validate_review_time(now)
    if not state:
        return 1.0
    review_count = validate_review_count(state.get("review_count", 0))
    anchor = _effective_anchor(state.get("last_review_at"), state.get("effective_anchor_at"))
    if review_count <= 0 or anchor is None:
        return 1.0
    elapsed_days = max(0.0, (float(now) - float(anchor)) / DAY)
    decay = fsrs_decay_for_weights(weights) if weights is not None else None
    stability = _resolve_stability(state, decay=decay)
    return compute_retrievability(elapsed_days, stability, decay=decay)


def classify_schedule_reason(
    state: dict | None,
    retrievability: float,
    *,
    interleaved: bool = False,
) -> str:
    """Return a concise, honest scheduling reason badge key for UI transparency."""
    if interleaved:
        return "interleaved_mix"
    if not state or int(state.get("review_count") or 0) <= 0:
        return "fresh_mistake" if (state and state.get("is_mistake")) else "new_card"
    if retrievability >= 0.60:
        return "rescue_cliff"
    return "deep_backlog"


def enrich_state_with_fsrs(
    state: dict,
    now: float,
    *,
    interleaved: bool = False,
    weights: Sequence[float] | None = None,
) -> dict:
    """Attach live FSRS retrievability telemetry without mutating DB state snapshots."""
    retrievability = compute_card_retrievability(state, now, weights=weights)
    return {
        **state,
        "retrievability": retrievability,
        "schedule_reason": classify_schedule_reason(state, retrievability, interleaved=interleaved),
    }


def _ease_to_difficulty_norm(ease: float) -> float:
    """Map legacy practice ease [1.3, 3.0] onto FSRS normalized difficulty [0.05, 0.95]."""
    clamped = min(3.0, max(1.3, float(ease)))
    # Higher ease == lower difficulty
    ratio = (3.0 - clamped) / 1.7
    return min(0.95, max(0.05, 0.05 + ratio * 0.90))


def _difficulty_norm_to_ease(d_norm: float) -> float:
    """Map FSRS normalized difficulty [0.05, 0.95] back onto practice ease [1.3, 3.0]."""
    clamped = min(0.95, max(0.05, float(d_norm)))
    ratio = (clamped - 0.05) / 0.90
    return round(min(3.0, max(1.3, 3.0 - ratio * 1.7)), 4)


def compute_exam_aware_retention(
    days_to_exam: int | None,
    base_retention: float = DEFAULT_DESIRED_RETENTION,
) -> float:
    """Raise FSRS desired retention smoothly as an active exam deadline nears,
    while enforcing the workload-safe [0.80, 0.90] circuit breaker within 21 days."""
    base = min(0.97, max(0.75, validate_desired_retention(base_retention)))
    if days_to_exam is None or days_to_exam < 0 or days_to_exam > 180:
        return round(base, 3)
    if days_to_exam <= 21:
        return round(min(0.90, max(0.80, base)), 3)
    if days_to_exam <= 45:
        return round(max(base, 0.92), 3)
    return round(base, 3)


def _study_target_path() -> Path | None:
    try:
        from deeptutor.services.path_service import get_path_service

        ps = get_path_service()
        ws_getter = getattr(ps, "get_workspace_dir", None)
        if callable(ws_getter):
            return Path(ws_getter()) / _STUDY_TARGET_FILENAME
        return Path(ps.get_settings_dir()) / _STUDY_TARGET_FILENAME
    except Exception:
        return None


def _resolve_progress_subject_id(prog: Any) -> str:
    subj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
    if subj:
        return subj
    for mod in getattr(prog, "modules", None) or []:
        mid = str(getattr(mod, "id", "") or "")
        if mid == "M0" or mid.endswith(".m0") or getattr(mod, "order", 0) == 0:
            continue
        kps = getattr(mod, "knowledge_points", None) or []
        if kps:
            kp_subj = str(getattr(kps[0], "subject_id", "") or "").strip()
            if kp_subj:
                return kp_subj
    return ""


def _discover_nearest_exam_date(today_date: date) -> tuple[str | None, str]:
    """Auto-discover the nearest unexpired target_exam_date across Mastery Paths read-only."""
    try:
        from deeptutor.learning.storage import LearningStore

        lstore = LearningStore()
        nearest_delta: int | None = None
        nearest_iso: str | None = None
        for pid in lstore.list_all():
            if not pid:
                continue
            prog = lstore.load(pid)
            if prog is None:
                continue
            profile = getattr(prog, "learner_profile", None)
            raw_date = str(getattr(profile, "target_exam_date", None) or "").strip()
            if not raw_date:
                continue
            try:
                parsed = date.fromisoformat(raw_date[:10])
            except ValueError:
                continue
            delta = (parsed - today_date).days
            if delta < 0:
                continue
            if nearest_delta is None or delta < nearest_delta:
                nearest_delta = delta
                nearest_iso = parsed.isoformat()
        if nearest_iso is not None:
            return nearest_iso, "mastery_path"
    except Exception as exc:  # noqa: BLE001
        logger.debug("Mastery path exam date discovery skipped: %s", exc)
    return None, "none"


def get_vacation_mode_state(
    timezone: str = "UTC",
    now: float | None = None,
    *,
    saved: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read honest-R vacation/buffer state from `practice_study_target` without mutating cards."""
    moment = float(now) if now is not None else datetime.now().timestamp()
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    today_date = datetime.fromtimestamp(moment, zone).date()

    if saved is None:
        from deeptutor.services.cognition.preferences import read_preference

        saved = read_preference("practice_study_target", _study_target_path())

    vac = saved.get("vacation") if isinstance(saved, dict) and isinstance(saved.get("vacation"), dict) else {}
    raw_active = bool(vac.get("active", False))
    start_str = str(vac.get("start_date") or "").strip() or None
    until_str = str(vac.get("until") or "").strip() or None
    try:
        daily_cap = max(0, min(20, int(vac.get("daily_cap") or 0)))
    except (TypeError, ValueError):
        daily_cap = 0
    note = str(vac.get("note") or "")[:80]
    vac_tz = str(vac.get("timezone") or timezone or "UTC")
    needs_ramp = bool(vac.get("needs_post_vacation_ramp", False))

    start_d: date | None = None
    until_d: date | None = None
    if start_str:
        try:
            start_d = date.fromisoformat(start_str[:10])
        except ValueError:
            start_d = None
    if until_str:
        try:
            until_d = date.fromisoformat(until_str[:10])
        except ValueError:
            until_d = None

    raw_days = vac.get("days")
    vacation_days: int | None = None
    if raw_days is not None:
        try:
            vacation_days = max(1, min(60, int(raw_days)))
        except (TypeError, ValueError):
            vacation_days = None
    elif start_d is not None and until_d is not None and until_d >= start_d:
        vacation_days = (until_d - start_d).days + 1

    vacation_active = False
    needs_post_vacation_ramp = needs_ramp
    if raw_active and until_d is not None:
        if today_date > until_d:
            # Expired without explicit resume -> auto-transition to post-vacation ramp prompt.
            vacation_active = False
            needs_post_vacation_ramp = True
        elif start_d is not None and today_date < start_d:
            vacation_active = False
        else:
            vacation_active = True
            needs_post_vacation_ramp = False

    return {
        "vacation_active": vacation_active,
        "vacation_start_date": start_d.isoformat() if start_d else None,
        "vacation_until": until_d.isoformat() if until_d else None,
        "vacation_days": vacation_days,
        "vacation_daily_cap": daily_cap,
        "vacation_note": note,
        "needs_post_vacation_ramp": needs_post_vacation_ramp,
        "timezone": vac_tz,
    }


def save_vacation_mode(
    *,
    days: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    daily_cap: int = 0,
    note: str = "",
    timezone: str = "UTC",
    now: float | None = None,
    active: bool = True,
) -> dict[str, Any]:
    """Activate or clear honest-R vacation protection mode in `practice_study_target` preference.

    Zero card `stability`, `due_at`, or `last_review_at` columns are modified.
    """
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Unknown timezone") from exc

    moment = float(now) if now is not None else datetime.now().timestamp()
    today_date = datetime.fromtimestamp(moment, zone).date()

    try:
        cap_val = int(daily_cap)
    except (TypeError, ValueError) as exc:
        raise ValueError("daily_cap must be an integer between 0 and 20") from exc
    if cap_val < 0 or cap_val > 20:
        raise ValueError("daily_cap must be between 0 and 20")

    clean_note = str(note or "").strip()
    if len(clean_note) > 80:
        raise ValueError("note must be at most 80 characters")

    from deeptutor.services.cognition.preferences import edit_preference

    if not active:
        with edit_preference("practice_study_target", _study_target_path()) as existing:
            existing["vacation"] = {
                "active": False,
                "start_date": None,
                "until": None,
                "days": None,
                "daily_cap": 0,
                "note": "",
                "needs_post_vacation_ramp": False,
                "timezone": timezone,
                "updated_at": moment,
            }
        return get_vacation_mode_state(timezone=timezone, now=moment)

    start_d = today_date
    if start_date is not None and str(start_date).strip():
        try:
            start_d = date.fromisoformat(str(start_date).strip()[:10])
        except ValueError as exc:
            raise ValueError("start_date must be YYYY-MM-DD") from exc

    until_d: date
    eff_days: int
    if end_date is not None and str(end_date).strip():
        try:
            until_d = date.fromisoformat(str(end_date).strip()[:10])
        except ValueError as exc:
            raise ValueError("end_date must be YYYY-MM-DD") from exc
        if until_d < start_d:
            raise ValueError("end_date must not be earlier than start_date")
        eff_days = (until_d - start_d).days + 1
    else:
        if days is None:
            raise ValueError("Either days or end_date is required")
        try:
            eff_days = int(days)
        except (TypeError, ValueError) as exc:
            raise ValueError("days must be an integer between 1 and 60") from exc
        if eff_days < 1 or eff_days > 60:
            raise ValueError("days must be between 1 and 60")
        until_d = start_d + timedelta(days=eff_days - 1)

    if eff_days < 1 or eff_days > 60:
        raise ValueError("Vacation window must be between 1 and 60 days")

    with edit_preference("practice_study_target", _study_target_path()) as existing:
        existing["vacation"] = {
            "active": True,
            "start_date": start_d.isoformat(),
            "until": until_d.isoformat(),
            "days": eff_days,
            "daily_cap": cap_val,
            "note": clean_note,
            "needs_post_vacation_ramp": False,
            "timezone": timezone,
            "updated_at": moment,
        }

    return get_vacation_mode_state(timezone=timezone, now=moment)


def end_vacation_and_smooth_ramp(
    db_path: Path | str,
    spread_days: int = 3,
    keep_today: int = 15,
    timezone: str = "Asia/Shanghai",
    *,
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Exit vacation protection mode and gently spread overdue backlog via `smooth_overdue_backlog`."""
    from deeptutor.services.cognition.preferences import edit_preference

    from .retention_engine import smooth_overdue_backlog

    moment = float(now) if now is not None else datetime.now().timestamp()
    with edit_preference("practice_study_target", _study_target_path()) as existing:
        vac = existing.get("vacation")
        if not isinstance(vac, dict):
            vac = {}
        vac["active"] = False
        vac["needs_post_vacation_ramp"] = False
        vac["resumed_at"] = moment
        existing["vacation"] = vac

    smooth_res = smooth_overdue_backlog(
        Path(db_path),
        spread_days=spread_days,
        keep_today=keep_today,
        timezone_name=timezone,
        now=now,
        allowed_material_ids=allowed_material_ids,
    )
    return {
        "ok": bool(smooth_res.get("ok", True)),
        "vacation_active": False,
        "needs_post_vacation_ramp": False,
        "rescheduled_count": int(smooth_res.get("rescheduled_count") or 0),
        "kept_today": int(smooth_res.get("kept_today") or 0),
        "spread_days": int(smooth_res.get("spread_days") or spread_days),
        "per_day_counts": dict(smooth_res.get("per_day_counts") or {}),
    }


def load_study_target(
    timezone: str = "UTC",
    now: float | None = None,
    *,
    material_id: str | None = None,
    subject_id: str | None = None,
) -> dict[str, Any]:
    """Return active exam deadline, daily budget, and effective FSRS desired retention."""
    moment = float(now) if now is not None else datetime.now().timestamp()
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    today_date = datetime.fromtimestamp(moment, zone).date()

    from deeptutor.services.cognition.preferences import read_preference

    saved = read_preference("practice_study_target", _study_target_path())

    exam_date_str = str(saved.get("exam_date") or "").strip() or None
    source = "manual" if exam_date_str else "none"
    if exam_date_str is None:
        exam_date_str, source = _discover_nearest_exam_date(today_date)

    days_to_exam: int | None = None
    if exam_date_str:
        try:
            parsed = date.fromisoformat(exam_date_str[:10])
            delta = (parsed - today_date).days
            if delta >= 0:
                days_to_exam = delta
                exam_date_str = parsed.isoformat()
            else:
                exam_date_str = None
                source = "none"
        except ValueError:
            exam_date_str = None
            source = "none"

    raw_budget = saved.get("daily_budget")
    try:
        daily_budget = max(5, min(120, int(raw_budget))) if raw_budget is not None else DEFAULT_DAILY_BUDGET
    except (TypeError, ValueError):
        daily_budget = DEFAULT_DAILY_BUDGET

    raw_new = saved.get("new_cards_per_day")
    try:
        new_cards_per_day = (
            max(0, min(100, int(raw_new)))
            if raw_new is not None
            else DEFAULT_NEW_CARDS_PER_DAY
        )
    except (TypeError, ValueError):
        new_cards_per_day = DEFAULT_NEW_CARDS_PER_DAY

    extra_new_today = 0
    if str(saved.get("extra_new_date") or "") == today_date.isoformat():
        try:
            extra_new_today = max(0, min(200, int(saved.get("extra_new_count") or 0)))
        except (TypeError, ValueError):
            extra_new_today = 0

    raw_ret = saved.get("desired_retention")
    try:
        base_ret = (
            min(0.97, max(0.75, float(raw_ret)))
            if raw_ret is not None
            else DEFAULT_DESIRED_RETENTION
        )
    except (TypeError, ValueError):
        base_ret = DEFAULT_DESIRED_RETENTION

    triage_dr_lock = bool(saved.get("triage_dr_lock", False))
    active_goal_plan_id = str(saved.get("active_goal_plan_id") or "").strip() or None
    active_goal_tier = str(saved.get("active_goal_tier") or "").strip() or None
    active_verification_gate = str(saved.get("active_verification_gate") or "").strip() or None
    raw_mat_tiers = saved.get("material_tiers")
    material_tiers: dict[str, dict[str, Any]] = (
        {str(k): dict(v) for k, v in raw_mat_tiers.items() if isinstance(v, dict)}
        if isinstance(raw_mat_tiers, dict)
        else {}
    )
    overview_only_material_ids = sorted(
        mid for mid, info in material_tiers.items() if bool(info.get("overview_only_no_debt"))
    )
    active_exam_material_ids = sorted(
        mid for mid, info in material_tiers.items() if not bool(info.get("overview_only_no_debt"))
    )
    raw_subj_targets = saved.get("subject_targets")
    subject_targets: dict[str, dict[str, Any]] = (
        {str(k): dict(v) for k, v in raw_subj_targets.items() if isinstance(v, dict)}
        if isinstance(raw_subj_targets, dict)
        else {}
    )
    clean_query_mid = str(material_id or "").strip()
    clean_query_subj = str(subject_id or "").strip()
    if clean_query_mid and clean_query_mid in material_tiers:
        mat_info = material_tiers[clean_query_mid]
        try:
            if mat_info.get("desired_retention") is not None:
                base_ret = min(0.97, max(0.75, float(mat_info["desired_retention"])))
            if "exam_date" in mat_info:
                exam_date_str = mat_info["exam_date"]
                days_to_exam = (
                    max(0, (date.fromisoformat(exam_date_str) - today_date).days)
                    if exam_date_str
                    else None
                )
        except (TypeError, ValueError):
            pass
        overview_only_no_debt = bool(mat_info.get("overview_only_no_debt", False))
        active_goal_tier = str(mat_info.get("tier") or active_goal_tier or "").strip() or None
        active_goal_plan_id = str(mat_info.get("plan_id") or active_goal_plan_id or "").strip() or None
    elif clean_query_subj and clean_query_subj in subject_targets:
        subj_info = subject_targets[clean_query_subj]
        try:
            if subj_info.get("desired_retention") is not None:
                base_ret = min(0.97, max(0.75, float(subj_info["desired_retention"])))
            if subj_info.get("daily_budget") is not None:
                daily_budget = max(5, min(120, int(subj_info["daily_budget"])))
            if subj_info.get("new_cards_per_day") is not None:
                new_cards_per_day = max(0, min(100, int(subj_info["new_cards_per_day"])))
            if "exam_date" in subj_info:
                exam_date_str = subj_info["exam_date"]
                days_to_exam = (
                    max(0, (date.fromisoformat(exam_date_str) - today_date).days)
                    if exam_date_str
                    else None
                )
        except (TypeError, ValueError):
            pass
        if "triage_dr_lock" in subj_info:
            triage_dr_lock = bool(subj_info.get("triage_dr_lock"))
        overview_only_no_debt = bool(subj_info.get("overview_only_no_debt", False))
        active_goal_tier = str(subj_info.get("tier") or active_goal_tier or "").strip() or None
        active_goal_plan_id = str(subj_info.get("plan_id") or active_goal_plan_id or "").strip() or None
    else:
        overview_only_no_debt = bool(saved.get("overview_only_no_debt", False))
    tier_governed_retention = active_goal_tier in {
        "L0_overview",
        "L1_pass60",
        "L2_solid80",
        "L3_high90",
        "L4_mastery95",
    }
    in_sprint_window = days_to_exam is not None and 0 <= days_to_exam <= 21
    safe_dr_clamped = False
    if triage_dr_lock or in_sprint_window:
        clamped = round(min(0.90, max(0.80, base_ret)), 3)
        safe_dr_clamped = abs(clamped - round(base_ret, 3)) > 1e-6
        effective_retention = clamped
    elif overview_only_no_debt or tier_governed_retention:
        # Respect the 5-tier goal planner's CMRR-safe desired retention without silently
        # escalating L1_pass60 (0.85) into L4 mastery volume (0.95) near an exam.
        effective_retention = round(base_ret, 3)
    else:
        effective_retention = compute_exam_aware_retention(days_to_exam, base_ret)
    vac_state = get_vacation_mode_state(timezone=timezone, now=moment, saved=saved)
    easy_cfg = get_easy_days_config(saved=saved)
    return {
        "exam_date": exam_date_str,
        "exam_source": source,
        "days_to_exam": days_to_exam,
        "daily_budget": daily_budget,
        "new_cards_per_day": new_cards_per_day,
        "extra_new_today": extra_new_today,
        "desired_retention": effective_retention,
        "base_retention": round(base_ret, 3),
        "safe_dr_clamped": safe_dr_clamped,
        "triage_dr_lock": triage_dr_lock,
        "active_goal_plan_id": active_goal_plan_id,
        "active_goal_tier": active_goal_tier,
        "active_verification_gate": active_verification_gate,
        "overview_only_no_debt": overview_only_no_debt,
        "overview_only_material_ids": overview_only_material_ids,
        "active_exam_material_ids": active_exam_material_ids,
        "material_tiers": material_tiers,
        "subject_targets": subject_targets,
        "tier_governed_retention": tier_governed_retention,
        "require_closed_book_verification": active_goal_tier
        in {"L2_solid80", "L3_high90", "L4_mastery95"},
        "require_step_audit": active_goal_tier in {"L3_high90", "L4_mastery95"},
        "vacation_active": vac_state["vacation_active"],
        "vacation_start_date": vac_state["vacation_start_date"],
        "vacation_until": vac_state["vacation_until"],
        "vacation_days": vac_state["vacation_days"],
        "vacation_daily_cap": vac_state["vacation_daily_cap"],
        "vacation_note": vac_state["vacation_note"],
        "vacation_suppressed_due_count": 0,
        "needs_post_vacation_ramp": vac_state["needs_post_vacation_ramp"],
        "easy_days_weights": list(easy_cfg["weekday_weights"]),
        "easy_specific_dates": list(easy_cfg["specific_dates"]),
    }


def _write_through_exam_date_to_learning_paths(
    *,
    exam_date_value: str,
    subject_id: str | None = None,
) -> None:
    """Best-effort write-through of exam_date to matching or active LearningStore paths."""
    try:
        import inspect

        from deeptutor.learning.pacing import update_pacing_preferences_for_path
        from deeptutor.learning.storage import LearningStore

        lstore = LearningStore()
        sig = inspect.signature(update_pacing_preferences_for_path)
        supports_sync_flag = "_sync_from_scheduler" in sig.parameters
        clean_subj = str(subject_id or "").strip()

        for pid in lstore.list_all():
            if not pid:
                continue
            prog = lstore.load(pid)
            if prog is None:
                continue
            if clean_subj:
                if _resolve_progress_subject_id(prog) != clean_subj:
                    continue
            else:
                try:
                    topic = lstore.get_topic(pid, progress=prog)
                    if str(getattr(topic, "status", "active") or "active") != "active":
                        continue
                except Exception:  # noqa: BLE001
                    logger.warning(
                        "Could not verify topic status while updating the exam date", exc_info=True
                    )
                    continue
            kwargs: dict[str, Any] = {"learning_store": lstore}
            if supports_sync_flag:
                kwargs["_sync_from_scheduler"] = True
            try:
                update_pacing_preferences_for_path(
                    pid,
                    {"target_exam_date": exam_date_value},
                    **kwargs,
                )
            except (TypeError, Exception) as exc:  # noqa: BLE001
                logger.debug("Write-through exam_date skipped for path %s: %s", pid, exc)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Write-through exam_date to LearningStore skipped: %s", exc)


def save_study_target(
    *,
    exam_date: str | None = None,
    daily_budget: int | None = None,
    new_cards_per_day: int | None = None,
    add_extra_new_today: int | None = None,
    desired_retention: float | None = None,
    triage_dr_lock: bool | None = None,
    active_goal_plan_id: str | None = None,
    active_goal_tier: str | None = None,
    active_verification_gate: str | None = None,
    overview_only_no_debt: bool | None = None,
    easy_days_weights: Sequence[float] | Mapping[int | str, float] | None = None,
    easy_specific_dates: Sequence[str] | None = None,
    material_id: str | None = None,
    subject_id: str | None = None,
    timezone: str = "UTC",
    now: float | None = None,
    _sync_from_pacing: bool = False,
) -> dict[str, Any]:
    """Persist practice exam deadline, daily workload budget, Anki V3 new-card quota & active 5-tier goal policy."""
    moment = float(now) if now is not None else datetime.now().timestamp()
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    today_iso = datetime.fromtimestamp(moment, zone).date().isoformat()

    clean_date: str | None = None
    if exam_date is not None:
        trimmed = str(exam_date).strip()
        if trimmed:
            try:
                clean_date = date.fromisoformat(trimmed[:10]).isoformat()
            except ValueError as exc:
                raise ValueError("exam_date must be YYYY-MM-DD") from exc

    from deeptutor.services.cognition.preferences import edit_preference

    with edit_preference("practice_study_target", _study_target_path()) as existing:
        clean_mid = str(material_id or "").strip()
        clean_subj = str(subject_id or "").strip()
        scoped_values = {
            "plan_id": active_goal_plan_id,
            "tier": active_goal_tier,
            "desired_retention": None
            if desired_retention is None
            else round(min(0.97, max(0.75, float(desired_retention))), 3),
            "overview_only_no_debt": overview_only_no_debt,
        }
        if clean_mid:
            material_tiers = existing.get("material_tiers")
            if not isinstance(material_tiers, dict):
                material_tiers = {}
            target = dict(material_tiers.get(clean_mid) or {})
            target.update({key: value for key, value in scoped_values.items() if value is not None})
            if exam_date is not None:
                target["exam_date"] = clean_date
            material_tiers[clean_mid] = target
            existing["material_tiers"] = material_tiers
        if clean_subj and not clean_mid:
            subj_targets = existing.get("subject_targets")
            if not isinstance(subj_targets, dict):
                subj_targets = {}
            starget = dict(subj_targets.get(clean_subj) or {})
            starget.update({key: value for key, value in scoped_values.items() if value is not None})
            if exam_date is not None:
                starget["exam_date"] = clean_date
            if daily_budget is not None:
                starget["daily_budget"] = max(5, min(120, int(daily_budget)))
            if new_cards_per_day is not None:
                starget["new_cards_per_day"] = max(0, min(100, int(new_cards_per_day)))
            if triage_dr_lock is not None:
                starget["triage_dr_lock"] = bool(triage_dr_lock)
            subj_targets[clean_subj] = starget
            existing["subject_targets"] = subj_targets

        scoped_write = bool(clean_mid or clean_subj)
        if exam_date is not None and not scoped_write:
            if clean_date != existing.get("exam_date") and triage_dr_lock is None:
                existing["triage_dr_lock"] = False
            existing["exam_date"] = clean_date
        if daily_budget is not None and not clean_subj:
            existing["daily_budget"] = max(5, min(120, int(daily_budget)))
        if new_cards_per_day is not None and not clean_subj:
            existing["new_cards_per_day"] = max(0, min(100, int(new_cards_per_day)))
        if add_extra_new_today is not None and int(add_extra_new_today) > 0:
            cur_extra = (
                int(existing.get("extra_new_count") or 0)
                if str(existing.get("extra_new_date") or "") == today_iso
                else 0
            )
            existing["extra_new_date"] = today_iso
            existing["extra_new_count"] = max(0, min(200, cur_extra + int(add_extra_new_today)))
        if desired_retention is not None and not scoped_write:
            existing["desired_retention"] = round(min(0.97, max(0.75, float(desired_retention))), 3)
        if triage_dr_lock is not None and not clean_subj:
            existing["triage_dr_lock"] = bool(triage_dr_lock)
        if active_goal_plan_id is not None and not scoped_write:
            existing["active_goal_plan_id"] = str(active_goal_plan_id).strip() or None
        if active_goal_tier is not None and not scoped_write:
            existing["active_goal_tier"] = str(active_goal_tier).strip() or None
        if active_verification_gate is not None:
            existing["active_verification_gate"] = str(active_verification_gate).strip() or None
        if overview_only_no_debt is not None and not scoped_write:
            existing["overview_only_no_debt"] = bool(overview_only_no_debt)
        if easy_days_weights is not None or easy_specific_dates is not None:
            cur_easy = dict(existing.get("easy_days") or {}) if isinstance(existing.get("easy_days"), dict) else {}
            if easy_days_weights is not None:
                cur_easy["weekday_weights"] = list(normalize_easy_days_weights(easy_days_weights))
            if easy_specific_dates is not None:
                cur_easy["specific_dates"] = _normalize_specific_dates(easy_specific_dates)
            cur_easy["updated_at"] = moment
            existing["easy_days"] = cur_easy
    if exam_date is not None and not _sync_from_pacing and not clean_mid:
        _write_through_exam_date_to_learning_paths(
            exam_date_value=clean_date if clean_date is not None else "",
            subject_id=clean_subj or None,
        )
    return load_study_target(
        timezone=timezone,
        now=moment,
        material_id=material_id,
        subject_id=subject_id,
    )


def _resolve_zone(timezone: str) -> ZoneInfo:
    try:
        return ZoneInfo(timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _timestamp_to_local_date(ts: float, zone: ZoneInfo) -> date:
    return datetime.fromtimestamp(float(ts), zone).date()


def _shift_timestamp_by_local_days(ts: float, delta_days: int, zone: ZoneInfo) -> float:
    if delta_days == 0:
        return float(ts)
    dt = datetime.fromtimestamp(float(ts), zone)
    shifted_date = dt.date() + timedelta(days=int(delta_days))
    candidate = datetime(
        shifted_date.year,
        shifted_date.month,
        shifted_date.day,
        dt.hour,
        dt.minute,
        dt.second,
        dt.microsecond,
        tzinfo=zone,
    ).timestamp()
    # Guard nonexistent DST gap wall times (e.g. 23:30 on a 23:00->00:00 spring-forward day
    # such as America/Nuuk) so the shifted timestamp ALWAYS falls on shifted_date.
    got_date = datetime.fromtimestamp(candidate, zone).date()
    if got_date != shifted_date:
        step = -1 if got_date > shifted_date else 1
        adj_hour = dt.hour + step
        if 0 <= adj_hour <= 23:
            near = datetime(
                shifted_date.year,
                shifted_date.month,
                shifted_date.day,
                adj_hour,
                dt.minute,
                dt.second,
                dt.microsecond,
                tzinfo=zone,
            ).timestamp()
            if datetime.fromtimestamp(near, zone).date() == shifted_date:
                return near
        for h in (12, 18, 6, 22, 2, 0):
            probe = datetime(
                shifted_date.year, shifted_date.month, shifted_date.day, h, 0, tzinfo=zone
            ).timestamp()
            if datetime.fromtimestamp(probe, zone).date() == shifted_date:
                return probe
    return candidate


def _normalize_specific_dates(raw_dates: Sequence[str] | None) -> list[str]:
    if not raw_dates:
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in raw_dates:
        trimmed = str(raw or "").strip()
        if not trimmed:
            continue
        try:
            iso = date.fromisoformat(trimmed[:10]).isoformat()
        except ValueError as exc:
            raise ValueError(f"easy_specific_dates must contain YYYY-MM-DD strings, got {raw!r}") from exc
        if iso not in seen:
            seen.add(iso)
            cleaned.append(iso)
    cleaned.sort()
    return cleaned


def normalize_easy_days_weights(
    weights: Sequence[float] | Mapping[int | str, float] | None,
) -> tuple[float, ...]:
    """Normalize Mon..Sun (0..6) easy-day load factors in ``[0.0, 1.0]``.

    At least one weekday must remain positive (``> 0.0``) so the weekly queue
    always has legal capacity to land on.
    """
    if weights is None:
        return DEFAULT_EASY_DAYS_WEIGHTS

    resolved = [1.0] * 7
    if isinstance(weights, Mapping):
        for raw_key, raw_val in weights.items():
            if isinstance(raw_key, bool):
                raise ValueError(f"Invalid weekday key: {raw_key!r}")
            if isinstance(raw_key, int):
                idx = raw_key
            else:
                key_norm = str(raw_key or "").strip().lower()
                if key_norm not in _WEEKDAY_NAME_TO_INDEX:
                    raise ValueError(f"Unknown weekday key: {raw_key!r}")
                idx = _WEEKDAY_NAME_TO_INDEX[key_norm]
            if not 0 <= idx <= 6:
                raise ValueError(f"Weekday index must be in 0..6, got {idx}")
            val = float(raw_val)
            if isinstance(raw_val, bool) or not math.isfinite(val) or not 0.0 <= val <= 1.0:
                raise ValueError(f"Easy-day weight must be finite in [0.0, 1.0], got {raw_val!r}")
            resolved[idx] = round(val, 4)
    else:
        seq = list(weights)
        if len(seq) != 7:
            raise ValueError(f"easy_days_weights sequence must have length 7 (Mon..Sun), got {len(seq)}")
        for idx, raw_val in enumerate(seq):
            val = float(raw_val)
            if isinstance(raw_val, bool) or not math.isfinite(val) or not 0.0 <= val <= 1.0:
                raise ValueError(f"Easy-day weight must be finite in [0.0, 1.0], got {raw_val!r}")
            resolved[idx] = round(val, 4)

    if max(resolved) <= 0.0:
        raise ValueError("At least one weekday must have an easy-day load weight > 0.0")
    return tuple(resolved)


def get_easy_days_config(
    *,
    saved: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Read persisted Easy Days weekday weights and specific low-load dates."""
    if saved is None:
        try:
            from deeptutor.services.cognition.preferences import read_preference

            saved = read_preference("practice_study_target", _study_target_path())
        except Exception:  # noqa: BLE001
            saved = {}
    raw_cfg = saved.get("easy_days") if isinstance(saved, Mapping) else None
    if not isinstance(raw_cfg, Mapping):
        return {
            "weekday_weights": DEFAULT_EASY_DAYS_WEIGHTS,
            "specific_dates": [],
            "active": False,
        }
    try:
        weights = normalize_easy_days_weights(raw_cfg.get("weekday_weights"))
    except (TypeError, ValueError):
        weights = DEFAULT_EASY_DAYS_WEIGHTS
    try:
        specific = _normalize_specific_dates(raw_cfg.get("specific_dates"))
    except (TypeError, ValueError):
        specific = []
    active = any(w < 1.0 - 1e-6 for w in weights) or bool(specific)
    return {
        "weekday_weights": weights,
        "specific_dates": specific,
        "active": active,
    }


def preview_easy_days_config(
    weekday_weights: Sequence[float] | Mapping[int | str, float] | None = None,
    *,
    specific_dates: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Validate and merge Easy Days settings without persisting to disk (for ``dry_run=True``)."""
    current = get_easy_days_config()
    weights = (
        normalize_easy_days_weights(weekday_weights)
        if weekday_weights is not None
        else tuple(current["weekday_weights"])
    )
    specific = (
        _normalize_specific_dates(specific_dates)
        if specific_dates is not None
        else list(current["specific_dates"])
    )
    active = any(w < 1.0 - 1e-6 for w in weights) or bool(specific)
    return {
        "weekday_weights": weights,
        "specific_dates": specific,
        "active": active,
    }


def save_easy_days_config(
    weekday_weights: Sequence[float] | Mapping[int | str, float] | None = None,
    *,
    specific_dates: Sequence[str] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Persist weekday load factors (0..6, Mon..Sun) and optional specific easy dates."""
    moment = float(now) if now is not None else datetime.now().timestamp()
    norm_weights = normalize_easy_days_weights(weekday_weights) if weekday_weights is not None else None
    norm_dates = _normalize_specific_dates(specific_dates) if specific_dates is not None else None

    from deeptutor.services.cognition.preferences import edit_preference

    with edit_preference("practice_study_target", _study_target_path()) as existing:
        cur = dict(existing.get("easy_days") or {}) if isinstance(existing.get("easy_days"), dict) else {}
        if norm_weights is not None:
            cur["weekday_weights"] = list(norm_weights)
        elif "weekday_weights" not in cur:
            cur["weekday_weights"] = list(DEFAULT_EASY_DAYS_WEIGHTS)
        if norm_dates is not None:
            cur["specific_dates"] = norm_dates
        elif "specific_dates" not in cur:
            cur["specific_dates"] = []
        cur["updated_at"] = moment
        existing["easy_days"] = cur
    return get_easy_days_config()


def compute_fsrs_fuzz_range(
    interval_days: float,
    *,
    last_interval_days: float = 0.0,
    maximum_interval: int = 365,
    days_to_exam: int | None = None,
) -> tuple[int, int]:
    """Compute legal inclusive integer FSRS fuzz interval bounds ``(min_ivl, max_ivl)``.

    Uses standard piecewise FSRS fuzz factors (15% for 2.5–7d, 10% for 7–20d,
    5% for 20d+) and enforces both ``maximum_interval`` and exam-deadline caps.
    """
    max_ivl_cap = max(1, int(maximum_interval))
    if days_to_exam is not None and 1 <= int(days_to_exam) <= 180:
        exam_cap = max(1, int(days_to_exam) - 1)
        max_ivl_cap = min(max_ivl_cap, exam_cap)
    elif days_to_exam is not None and int(days_to_exam) == 0:
        max_ivl_cap = 1

    raw_ivl = max(1.0, float(interval_days))
    if raw_ivl <= 2.5:
        fixed = max(1, min(max_ivl_cap, int(round(raw_ivl))))
        return (fixed, fixed)

    delta = 1.0
    for start, end, factor in _FSRS_FUZZ_RANGES:
        delta += factor * max(min(raw_ivl, end) - start, 0.0)

    clamped_ivl = min(raw_ivl, float(max_ivl_cap))
    min_ivl = max(2, int(round(clamped_ivl - delta)))
    max_ivl = min(max_ivl_cap, int(round(clamped_ivl + delta)))
    last_ivl_int = max(0, int(round(float(last_interval_days or 0.0))))
    if clamped_ivl > last_ivl_int and last_ivl_int > 0:
        min_ivl = max(min_ivl, last_ivl_int + 1)
    min_ivl = min(min_ivl, max_ivl)
    return (max(1, min_ivl), max(1, max_ivl))


def _day_load_weight(
    day_date: date,
    weekday_weights: Sequence[float],
    specific_dates_set: set[str],
) -> float:
    if specific_dates_set and day_date.isoformat() in specific_dates_set:
        return 0.0
    return float(weekday_weights[day_date.weekday()])


def _choose_load_balanced_day(
    candidate_days: Sequence[int],
    counts_by_day: Mapping[int, int],
    *,
    ideal_day: float,
    today_date: date,
    today_ord: int,
    weekday_weights: Sequence[float],
    specific_dates_set: set[str],
) -> int:
    """Pick a legal day minimizing D'Hondt proportional load without creating next-day cliffs."""
    def _key(day_ord: int) -> tuple[int, float, float, float, int]:
        d_date = today_date + timedelta(days=day_ord - today_ord)
        w = _day_load_weight(d_date, weekday_weights, specific_dates_set)
        cnt = int(counts_by_day.get(day_ord, 0))
        dist = abs(float(day_ord) - float(ideal_day))
        if w <= 1e-6:
            # Hard off-day: strictly avoided whenever any positive-weight day exists in the window.
            return (1, float(cnt), dist, 0.0, day_ord)
        # D'Hondt highest-averages water-filling: (cnt + 1) / w converges to exact w_i : w_j load ratios
        # and automatically diverts overflow across all neighboring normal days instead of piling onto day+1.
        return (0, round((cnt + 1.0) / w, 9), dist, -w, day_ord)

    return min(candidate_days, key=_key)


def apply_fsrs_fuzz_load_balance(
    conn: Any,
    *,
    entry_id: int,
    base_interval_days: float,
    now: float,
    days_to_exam: int | None = None,
    easy_days_weights: Sequence[float] | Mapping[int | str, float] | None = None,
    easy_specific_dates: Sequence[str] | None = None,
    timezone: str = "UTC",
) -> tuple[float, float]:
    """Anki/FSRS-Helper load balancer + Easy Days proportional smoothing within legal fuzz bounds.

    Preserves exact deterministic intervals when Easy Days are inactive and the target day has
    zero competing due cards; when Easy Days or batch crowding apply, shifts smoothly inside the
    legal FSRS fuzz window while strictly respecting ``days_to_exam`` and never mutating stability.
    """
    ivl = float(base_interval_days)
    if ivl < 4.0:
        return (ivl, now + ivl * DAY)

    if easy_days_weights is not None or easy_specific_dates is not None:
        w_vec = normalize_easy_days_weights(easy_days_weights)
        spec_set = set(_normalize_specific_dates(easy_specific_dates))
        easy_active = any(w < 1.0 - 1e-6 for w in w_vec) or bool(spec_set)
    else:
        cfg = get_easy_days_config()
        w_vec = cfg["weekday_weights"]
        spec_set = set(cfg["specific_dates"])
        easy_active = bool(cfg["active"])

    if easy_active:
        low_d, high_d = compute_fsrs_fuzz_range(
            ivl,
            maximum_interval=365,
            days_to_exam=days_to_exam,
        )
    else:
        low_d = max(3, int(round(ivl * 0.92)))
        high_d = max(low_d, int(round(ivl * 1.08)))
        if days_to_exam is not None and 2 <= days_to_exam <= 180:
            pre_cap = max(1, int(days_to_exam) - 1)
            high_d = min(high_d, pre_cap)
            low_d = min(low_d, high_d)
    if high_d <= low_d:
        return (ivl, now + ivl * DAY)

    zone = _resolve_zone(timezone)
    today_date = _timestamp_to_local_date(now, zone)
    today_ord = today_date.toordinal()
    low_date = today_date + timedelta(days=low_d)
    high_next_date = today_date + timedelta(days=high_d + 1)
    # Include a 1-hour DST safety margin on the SQL filter, then bucket by exact local calendar date.
    win_start = datetime(low_date.year, low_date.month, low_date.day, 0, 0, tzinfo=zone).timestamp() - 3600.0
    win_end = (
        datetime(high_next_date.year, high_next_date.month, high_next_date.day, 0, 0, tzinfo=zone).timestamp()
        + 3600.0
    )
    rows = conn.execute(
        """
        SELECT due_at FROM practice_review_state
        WHERE entry_id != ? AND COALESCE(suspended, 0) = 0
          AND due_at IS NOT NULL AND due_at >= ? AND due_at <= ?
        """,
        (int(entry_id), win_start, win_end),
    ).fetchall()
    if not rows and not easy_active:
        return (ivl, now + ivl * DAY)

    counts = {d: 0 for d in range(low_d, high_d + 1)}
    for r in rows:
        d_val = _timestamp_to_local_date(float(r[0]), zone).toordinal() - today_ord
        if low_d <= d_val <= high_d:
            counts[d_val] += 1

    target_d = min(max(low_d, int(round(ivl))), high_d)
    if not easy_active:
        if counts.get(target_d, 0) == 0:
            return (ivl, now + ivl * DAY)
        best_d = min(
            range(low_d, high_d + 1),
            key=lambda d: (counts[d], abs(d - ivl), d),
        )
    else:
        counts_by_ord = {today_ord + d: cnt for d, cnt in counts.items()}
        cand_ords = [today_ord + d for d in range(low_d, high_d + 1)]
        best_ord = _choose_load_balanced_day(
            cand_ords,
            counts_by_ord,
            ideal_day=float(today_ord) + ivl,
            today_date=today_date,
            today_ord=today_ord,
            weekday_weights=w_vec,
            specific_dates_set=spec_set,
        )
        best_d = best_ord - today_ord

    if best_d == target_d and abs(ivl - target_d) < 1e-6:
        return (ivl, now + ivl * DAY)
    balanced_ivl = round(float(best_d), 3)
    balanced_due = _shift_timestamp_by_local_days(now, int(best_d), zone)
    return (balanced_ivl, balanced_due)


# ---------------------------------------------------------------------------
# FSRS Scheduling Suite (MIT reference: open-spaced-repetition/fsrs4anki-helper)
# 1) O(n log n) Exact Disperse Siblings (Garey-Johnson-Simons-Tarjan Alg B)
# 2) Easy Days Proportional Load Leveling (cliff-safe within legal fuzz bounds)
# 3) Schedule Break Pre-Trip / Pre-Exam Front-Loading (with retention telemetry)
# ---------------------------------------------------------------------------


class _GapFenwickTree:
    """Counts with O(log n) point updates, prefix sums, and order-statistic selection."""

    def __init__(self, size: int, *, full: bool = False) -> None:
        self.size = size
        self.tree = [0] + ([i & -i for i in range(1, size + 1)] if full else [0] * size)
        self.top_bit = 1 << (size.bit_length() - 1) if size else 0

    def add(self, index: int, delta: int) -> None:
        index += 1
        while index <= self.size:
            self.tree[index] += delta
            index += index & -index

    def prefix_sum(self, end: int) -> int:
        total = 0
        while end:
            total += self.tree[end]
            end -= end & -end
        return total

    def select(self, rank: int) -> int:
        index = 0
        bit = self.top_bit
        while bit:
            candidate = index + bit
            if candidate <= self.size and self.tree[candidate] < rank:
                rank -= self.tree[candidate]
                index = candidate
            bit >>= 1
        return index


class _GapOffsets:
    """Pseudo-offset groups indexed by ``(deadline - offset) % gap`` in O(log n)."""

    def __init__(self, deadlines: Sequence[int], gap: int) -> None:
        self.gap = gap
        self.phases: list[int] = []
        for phase in sorted(deadline % gap for deadline in deadlines):
            if not self.phases or phase != self.phases[-1]:
                self.phases.append(phase)
        self.present = _GapFenwickTree(len(self.phases))
        self.roots = [-1] * len(self.phases)
        self.parents = [-1] * len(deadlines)
        self.sizes = [1] * len(deadlines)
        self.weights = [0] * len(deadlines)

    def offset(self, index: int) -> int:
        if self.parents[index] < 0:
            return 0
        value = self.weights[index]
        while self.parents[index] != index:
            index = self.parents[index]
            value += self.weights[index]
        return value

    def _union(self, first: int, second: int) -> int:
        if self.sizes[first] < self.sizes[second]:
            first, second = second, first
        self.parents[second] = first
        self.weights[second] -= self.weights[first]
        self.sizes[first] += self.sizes[second]
        return first

    def activate(self, index: int, deadline: int) -> None:
        self.parents[index] = index
        phase = bisect_left(self.phases, deadline % self.gap)
        if self.roots[phase] < 0:
            self.roots[phase] = index
            self.present.add(phase, 1)
        else:
            self.roots[phase] = self._union(self.roots[phase], index)

    def forbid(self, start: int, end: int) -> None:
        left = start % self.gap
        right = end % self.gap
        target = bisect_left(self.phases, left)
        if not (target < len(self.phases) and self.phases[target] == left and self.roots[target] >= 0):
            raise RuntimeError("Critical deadline residue was not activated before forbid()")
        if left < right:
            self._merge_phases(
                target, bisect_right(self.phases, left), bisect_left(self.phases, right)
            )
        else:
            self._merge_phases(target, bisect_right(self.phases, left), len(self.phases))
            self._merge_phases(target, 0, bisect_left(self.phases, right))

    def _merge_phases(self, target: int, start: int, end: int) -> None:
        rank = self.present.prefix_sum(start) + 1
        phase = self.present.select(rank)
        while phase < end:
            root = self.roots[phase]
            self.weights[root] += (self.phases[phase] - self.phases[target]) % self.gap
            self.roots[target] = self._union(self.roots[target], root)
            self.roots[phase] = -1
            self.present.add(phase, -1)
            phase = self.present.select(rank)


def _dispatch_sibling_points(
    points: Sequence[tuple[int, int]],
    min_gap: int,
    release_order: Sequence[int],
    starts: Sequence[int],
    ends: Sequence[int],
) -> list[int] | None:
    """Earliest-deadline dispatch respecting inclusive forbidden start regions."""
    ready: list[tuple[int, int, int]] = []
    pending = 0
    cur_date = points[release_order[0]][0]
    arrangement = [0] * len(points)
    for _ in points:
        if not ready:
            cur_date = max(cur_date, points[release_order[pending]][0])
        region = bisect_right(starts, cur_date) - 1
        if region >= 0 and cur_date <= ends[region]:
            cur_date = ends[region] + 1
        while pending < len(points) and points[release_order[pending]][0] <= cur_date:
            i = release_order[pending]
            left, right = points[i]
            heappush(ready, (right, left, i))
            pending += 1
        right, _, i = heappop(ready)
        if cur_date > right:
            return None
        arrangement[i] = cur_date
        cur_date += min_gap
    return arrangement


def _sibling_forbidden_regions(
    points: Sequence[tuple[int, int]],
    min_gap: int,
    release_order: Sequence[int],
) -> tuple[list[int], list[int]] | None:
    """Exact O(n log n) forbidden-region construction (Garey et al., 1981 Algorithm B)."""
    deadlines: list[int] = []
    for right in sorted(right for _, right in points):
        deadline = right + min_gap
        if not deadlines or deadline != deadlines[-1]:
            deadlines.append(deadline)
    count = len(deadlines)
    loads = _GapFenwickTree(count)
    relevant = _GapFenwickTree(count, full=True)
    predecessor = list(range(-1, count - 1))
    offsets = _GapOffsets(deadlines, min_gap)

    def _critical(index: int) -> int:
        return (
            deadlines[index]
            - min_gap * loads.prefix_sum(index + 1)
            - offsets.offset(index)
        )

    forbidden_starts: list[int] = []
    forbidden_ends: list[int] = []
    first_active = count
    next_offset = count - 1
    pending = len(points) - 1
    while pending >= 0:
        release = points[release_order[pending]][0]
        while pending >= 0 and points[release_order[pending]][0] == release:
            _, right = points[release_order[pending]]
            index = bisect_left(deadlines, right + min_gap)
            loads.add(index, 1)
            successor = relevant.select(relevant.prefix_sum(index) + 1)
            successor_time = _critical(successor)
            while (
                predecessor[successor] >= 0
                and _critical(predecessor[successor]) > successor_time
            ):
                removed = predecessor[successor]
                relevant.add(removed, -1)
                predecessor[successor] = predecessor[removed]
                if first_active == removed:
                    first_active = successor
            first_active = min(first_active, successor)
            pending -= 1

        latest_start = _critical(first_active)
        if latest_start < release:
            return None

        lower = latest_start - min_gap + 1
        upper = release - 1
        if lower <= upper:
            while next_offset >= 0 and deadlines[next_offset] > latest_start:
                offsets.activate(next_offset, deadlines[next_offset])
                next_offset -= 1
            offsets.forbid(latest_start - min_gap, release)
            if forbidden_starts and upper >= forbidden_starts[-1] - 1:
                forbidden_starts[-1] = min(forbidden_starts[-1], lower)
            else:
                forbidden_starts.append(lower)
                forbidden_ends.append(upper)

    forbidden_starts.reverse()
    forbidden_ends.reverse()
    return forbidden_starts, forbidden_ends


def _place_siblings_with_gap(
    points: Sequence[tuple[int, int]],
    min_gap: int,
) -> list[int] | None:
    """Return a feasible placement with pairwise spacing >= ``min_gap``, or ``None``."""
    if not points or min_gap <= 0:
        return [left for left, _ in points]

    release_order = sorted(
        range(len(points)), key=lambda i: (points[i][0], points[i][1], i)
    )
    arrangement = _dispatch_sibling_points(points, min_gap, release_order, [], [])
    if arrangement is not None:
        return arrangement
    if all(
        points[first][1] <= points[second][1]
        for first, second in zip(release_order, release_order[1:])
    ):
        return None
    regions = _sibling_forbidden_regions(points, min_gap, release_order)
    if regions is None:
        return None
    return _dispatch_sibling_points(points, min_gap, release_order, *regions)


def find_max_min_gap_and_arrangement(
    points: Sequence[tuple[int, int]],
) -> tuple[int, list[int]]:
    """Binary-search the globally maximum integer min-gap across inclusive windows ``[L, R]``."""
    norm_points = [(int(lo), max(int(lo), int(hi))) for lo, hi in points]
    arrangement = [left for left, _ in norm_points]
    if len(norm_points) < 2:
        return 0, arrangement

    lo_gap = 1
    hi_gap = (max(right for _, right in norm_points) - min(arrangement)) // (
        len(norm_points) - 1
    )
    best_gap = 0

    while lo_gap <= hi_gap:
        mid_gap = (lo_gap + hi_gap) // 2
        candidate = _place_siblings_with_gap(norm_points, mid_gap)
        if candidate is not None:
            best_gap = mid_gap
            arrangement = candidate
            lo_gap = mid_gap + 1
        else:
            hi_gap = mid_gap - 1

    return best_gap, arrangement


def maximize_siblings_due_gap(
    points_dict: Mapping[Any, tuple[int, int]],
) -> tuple[int, dict[Any, int]]:
    """Maximize the minimum pairwise day gap among sibling windows without mutating inputs."""
    if not points_dict:
        return 0, {}
    points_list = sorted(
        ((k, (int(lo), max(int(lo), int(hi)))) for k, (lo, hi) in points_dict.items()),
        key=lambda item: (str(type(item[0]).__name__), item[0]),
    )
    intervals = [interval for _, interval in points_list]
    max_min_gap, arrangement = find_max_min_gap_and_arrangement(intervals)

    if max_min_gap > 0:
        # Right-shift pass: preserve later dates within [L, R] while preserving max_min_gap.
        order = sorted(range(len(points_list)), key=arrangement.__getitem__)
        for position in range(len(order) - 1, -1, -1):
            i = order[position]
            right_limit = points_list[i][1][1]
            if position + 1 < len(order):
                right_limit = min(
                    right_limit, arrangement[order[position + 1]] - max_min_gap
                )
            arrangement[i] = max(points_list[i][1][0], right_limit)
    elif len(points_list) >= 2:
        # When two pinned windows force global min_gap == 0, still spread movable windows
        # away from crowded points rather than collapsing everything onto left endpoints.
        placed: list[int] = []
        fixed_indices = [i for i, (_, (lo, hi)) in enumerate(points_list) if lo == hi]
        movable_indices = [i for i, (_, (lo, hi)) in enumerate(points_list) if lo < hi]
        for i in fixed_indices:
            arrangement[i] = points_list[i][1][0]
            placed.append(arrangement[i])
        movable_indices.sort(key=lambda i: (points_list[i][1][1] - points_list[i][1][0], points_list[i][1][0]))
        for i in movable_indices:
            lo, hi = points_list[i][1]
            if not placed:
                arrangement[i] = hi
            else:
                sorted_placed = sorted(placed)
                candidates_set = {lo, hi}
                for a, b in zip(sorted_placed, sorted_placed[1:]):
                    for mid in ((a + b) // 2, (a + b + 1) // 2):
                        if lo <= mid <= hi:
                            candidates_set.add(mid)
                best_day = max(
                    candidates_set,
                    key=lambda d: (min(abs(d - p) for p in sorted_placed), d),
                )
                arrangement[i] = best_day
            placed.append(arrangement[i])

    return max_min_gap, {cid: arrangement[i] for i, (cid, _) in enumerate(points_list)}


def compute_sibling_due_range(
    card: Mapping[str, Any],
    *,
    today_ord: int,
    zone: ZoneInfo,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    maximum_interval: int = 365,
    days_to_exam: int | None = None,
    weights: Sequence[float] | None = None,
) -> tuple[tuple[int, int], int, int]:
    """Compute legal inclusive local-day ordinal window ``((min_day, max_day), last_review_day, cur_due_day)``."""
    decay = fsrs_decay_for_weights(weights) if weights is not None else None
    card_ret = validate_desired_retention(
        float(card.get("desired_retention") or desired_retention)
    )
    stability = _resolve_stability(dict(card), base_retention=card_ret, decay=decay)
    raw_due_at = card.get("due_at")
    if raw_due_at is not None:
        cur_due_ord = _timestamp_to_local_date(float(raw_due_at), zone).toordinal()
    else:
        cur_due_ord = int(today_ord)

    raw_last_rev = card.get("last_review_at")
    if raw_last_rev is not None:
        last_review_ord = _timestamp_to_local_date(float(raw_last_rev), zone).toordinal()
    else:
        ivl_fallback = max(1, int(round(float(card.get("interval_days") or 1.0))))
        last_review_ord = cur_due_ord - ivl_fallback

    last_interval = float(card.get("last_interval_days") or 0.0)
    card_exam = card.get("days_to_exam") if card.get("days_to_exam") is not None else days_to_exam
    card_exam_int = int(card_exam) if card_exam is not None else None

    exam_cap_ord: int | None = None
    if card_exam_int is not None and 0 <= card_exam_int <= 180:
        exam_cap_ord = today_ord + max(0, card_exam_int - 1) if card_exam_int >= 1 else today_ord

    opt_ivl = fsrs_next_interval(stability, card_ret, decay=decay)
    if opt_ivl <= 2.5 or (card_exam_int is not None and card_exam_int <= 1):
        return (cur_due_ord, cur_due_ord), last_review_ord, cur_due_ord

    min_ivl, max_ivl = compute_fsrs_fuzz_range(
        opt_ivl,
        last_interval_days=last_interval,
        maximum_interval=maximum_interval,
        days_to_exam=None,
    )

    # Preserve cards already scheduled outside their optimal fuzz range by fuzzing locally
    # without extending an already-over-long interval or shortening an already-tight interval.
    if cur_due_ord > last_review_ord + max_ivl + 2:
        current_ivl = max(1, cur_due_ord - last_review_ord)
        min_ivl, max_ivl = compute_fsrs_fuzz_range(
            current_ivl,
            last_interval_days=last_interval,
            maximum_interval=current_ivl,
        )
    elif cur_due_ord < last_review_ord + min_ivl - 2:
        current_ivl = max(1, cur_due_ord - last_review_ord)
        min_ivl, max_ivl = compute_fsrs_fuzz_range(
            current_ivl,
            last_interval_days=last_interval,
            maximum_interval=maximum_interval,
        )
        min_ivl = max(current_ivl, min_ivl)

    if cur_due_ord >= today_ord:
        lo_ord = max(last_review_ord + min_ivl, today_ord)
        hi_ord = max(last_review_ord + max_ivl, today_ord)
    elif last_review_ord + max_ivl > today_ord:
        lo_ord = today_ord
        hi_ord = last_review_ord + max_ivl
    else:
        return (cur_due_ord, cur_due_ord), last_review_ord, cur_due_ord

    # Hard exam-deadline invariant: never push any card past exam_cap_ord.
    if exam_cap_ord is not None:
        if cur_due_ord <= exam_cap_ord:
            hi_ord = min(hi_ord, exam_cap_ord)
            lo_ord = min(lo_ord, hi_ord)
        else:
            hi_ord = min(hi_ord, cur_due_ord)
            lo_ord = min(lo_ord, hi_ord)

    lo_ord = max(last_review_ord + 1, lo_ord)
    hi_ord = max(lo_ord, hi_ord)
    return (lo_ord, hi_ord), last_review_ord, cur_due_ord


def disperse_sibling_group(
    cards: Sequence[Mapping[str, Any]],
    *,
    now: float,
    timezone: str = "UTC",
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    maximum_interval: int = 365,
    days_to_exam: int | None = None,
    weights: Sequence[float] | None = None,
    reviewed_entry_id: int | None = None,
) -> dict[str, Any]:
    """Disperse one sibling group within each card's legal FSRS fuzz window in O(n log n).

    Strictly preserves ``stability`` and ``days_to_exam`` deadlines.
    """
    moment = validate_review_time(now)
    zone = _resolve_zone(timezone)
    today_ord = _timestamp_to_local_date(moment, zone).toordinal()

    due_ranges: dict[Any, tuple[int, int]] = {}
    last_reviews: dict[Any, int] = {}
    cur_dues: dict[Any, int] = {}
    cards_by_id: dict[Any, Mapping[str, Any]] = {}
    reserved_ids = _collect_explicit_card_identities(cards)

    for idx, card in enumerate(cards):
        if card.get("suspended"):
            continue
        cid = _card_identity(card, idx, reserved_ids=reserved_ids)
        if cid in cards_by_id:
            continue
        due_range, last_rev_ord, cur_due_ord = compute_sibling_due_range(
            card,
            today_ord=today_ord,
            zone=zone,
            desired_retention=desired_retention,
            maximum_interval=maximum_interval,
            days_to_exam=days_to_exam,
            weights=weights,
        )
        # A post-review pass may adjust siblings, but the reviewed card's
        # exact due date and version have already been committed to the receipt.
        # Nor may a background pass remove another item from today's queue.
        # Explicit batch scheduling keeps its normal exam and fuzz windows.
        pinned = reviewed_entry_id is not None and (
            cid == reviewed_entry_id or cur_due_ord <= today_ord
        )
        due_ranges[cid] = (cur_due_ord, cur_due_ord) if pinned else due_range
        last_reviews[cid] = last_rev_ord
        cur_dues[cid] = cur_due_ord
        cards_by_id[cid] = card

    if len(cards_by_id) < 2:
        return {
            "card_count": len(cards_by_id),
            "moved_count": 0,
            "before_min_gap_days": 0,
            "min_gap_days": 0,
            "assignments": {},
        }

    sorted_cur = sorted(cur_dues.values())
    before_min_gap = min(b - a for a, b in zip(sorted_cur, sorted_cur[1:]))

    # Include latest sibling review date as a pinned sentinel ONLY when it overlaps the
    # upcoming due windows (preventing an imminent sibling collision right after reviewing
    # another sibling), without artificially shrinking the optimal pairwise gap of future siblings.
    latest_review = max(last_reviews.values())
    sentinel_key = "__latest_sibling_review__"
    while sentinel_key in due_ranges:
        sentinel_key += "_"
    min_window_lo = min(lo for lo, _ in due_ranges.values())
    has_pinned_collision = any(lo == latest_review == hi for lo, hi in due_ranges.values())

    if latest_review >= min_window_lo and not has_pinned_collision:
        with_sentinel = dict(due_ranges)
        with_sentinel[sentinel_key] = (latest_review, latest_review)
        sentinel_gap, sentinel_dates = maximize_siblings_due_gap(with_sentinel)
        sentinel_dates.pop(sentinel_key, None)
        if sentinel_gap > 0:
            best_dates = sentinel_dates
        else:
            _, best_dates = maximize_siblings_due_gap(due_ranges)
    else:
        _, best_dates = maximize_siblings_due_gap(due_ranges)

    sorted_new = sorted(best_dates.values())
    after_min_gap = min(b - a for a, b in zip(sorted_new, sorted_new[1:]))

    assignments: dict[Any, dict[str, Any]] = {}
    moved_count = 0
    for cid, new_due_ord in best_dates.items():
        card = cards_by_id[cid]
        old_due_ord = cur_dues[cid]
        raw_due_at = card.get("due_at")
        old_due_at = float(raw_due_at if raw_due_at is not None else moment)
        delta_days = int(new_due_ord - old_due_ord)
        new_due_at = _shift_timestamp_by_local_days(old_due_at, delta_days, zone)
        new_ivl = max(1.0, float(new_due_ord - last_reviews[cid]))
        if delta_days != 0:
            moved_count += 1
        assignments[cid] = {
            "old_due_at": old_due_at,
            "new_due_at": new_due_at,
            "old_due_day": old_due_ord,
            "new_due_day": new_due_ord,
            "old_due_date": date.fromordinal(old_due_ord).isoformat(),
            "new_due_date": date.fromordinal(new_due_ord).isoformat(),
            "due_range": due_ranges[cid],
            "interval_days": round(new_ivl, 3),
            "stability": card.get("stability"),
            "moved": delta_days != 0,
        }

    return {
        "card_count": len(cards_by_id),
        "moved_count": moved_count,
        "before_min_gap_days": int(before_min_gap),
        "min_gap_days": int(after_min_gap),
        "assignments": assignments,
    }


@contextmanager
def _use_practice_conn(
    db_path_or_conn: Path | str | sqlite3.Connection,
) -> Iterator[sqlite3.Connection]:
    if isinstance(db_path_or_conn, sqlite3.Connection):
        prev_factory = db_path_or_conn.row_factory
        if prev_factory is None:
            db_path_or_conn.row_factory = sqlite3.Row
        try:
            yield db_path_or_conn
        finally:
            if prev_factory is None:
                db_path_or_conn.row_factory = prev_factory
        return
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    with open_sqlite(Path(db_path_or_conn), timeout=10.0, row_factory=sqlite3.Row) as conn:
        yield conn


def _apply_review_state_due_updates(
    conn: sqlite3.Connection,
    updates: Sequence[tuple[float, float, int, int]],
) -> int:
    """Persist ``(new_due_at, new_ivl, entry_id, prev_version)`` updates schema-adaptively."""
    if not updates:
        return 0
    r_cols = {
        str(r[1]).lower()
        for r in conn.execute("PRAGMA table_info(practice_review_state)").fetchall()
    }
    has_version = "version" in r_cols
    has_suspended = "suspended" in r_cols
    set_sql = "due_at = ?, interval_days = ?" + (", version = version + 1" if has_version else "")
    where_parts = ["entry_id = ?"]
    if has_version:
        where_parts.append("version = ?")
    if has_suspended:
        where_parts.append("COALESCE(suspended, 0) = 0")
    update_sql = f"UPDATE practice_review_state SET {set_sql} WHERE {' AND '.join(where_parts)}"  # nosec B608 - fixed schema checks

    applied = 0
    own_tx = not conn.in_transaction
    if own_tx:
        conn.execute("BEGIN IMMEDIATE")
    try:
        for new_due_at, new_ivl, eid, prev_ver in updates:
            params: tuple[Any, ...] = (
                (new_due_at, new_ivl, eid, prev_ver) if has_version else (new_due_at, new_ivl, eid)
            )
            cur = conn.execute(update_sql, params)
            if cur.rowcount == 1:
                applied += 1
        if own_tx:
            conn.commit()
    except BaseException:
        if own_tx and conn.in_transaction:
            conn.rollback()
        raise
    return applied


def _explicit_card_identity(card: Mapping[str, Any]) -> Any | None:
    """Extract an explicit card identity preferring non-blank ``entry_id``, then ``card_id``."""
    for field in ("entry_id", "card_id"):
        cid = card.get(field)
        if cid is None:
            continue
        if isinstance(cid, str) and not cid.strip():
            continue
        return cid
    return None


def _collect_explicit_card_identities(cards: Sequence[Mapping[str, Any]]) -> set[Any]:
    """Collect explicit non-blank card IDs from active cards so positional fallbacks never collide."""
    out: set[Any] = set()
    for card in cards:
        if card.get("suspended"):
            continue
        cid = _explicit_card_identity(card)
        if cid is not None:
            out.add(cid)
    return out


def _card_identity(
    card: Mapping[str, Any],
    fallback_idx: int,
    *,
    reserved_ids: set[Any] | frozenset[Any] = frozenset(),
) -> Any:
    """Resolve a stable, collision-free card identity.

    Prefers non-blank ``entry_id``, then ``card_id``, else ``fallback_idx`` (falling back to a
    unique ``__card_idx_<n>`` key if ``fallback_idx`` collides with an explicit card ID).
    """
    explicit = _explicit_card_identity(card)
    if explicit is not None:
        return explicit
    if fallback_idx not in reserved_ids:
        return fallback_idx
    anon_key = f"__card_idx_{fallback_idx}"
    while anon_key in reserved_ids:
        anon_key += "_"
    return anon_key


def _resolve_effective_allowed_materials(
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> set[str] | None:
    """Intersect an explicit material allowlist with the active learner's assigned materials."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    norm_caller = (
        {str(m).strip() for m in allowed_material_ids if str(m or "").strip()}
        if allowed_material_ids is not None
        else None
    )
    assigned = assigned_reading_material_ids()
    if assigned is None:
        return norm_caller
    norm_assigned = {str(m).strip() for m in assigned if str(m or "").strip()}
    if norm_caller is None:
        return norm_assigned
    return norm_assigned.intersection(norm_caller)


def _notebook_entry_acl_clause(
    n_cols: set[str],
    allowed_material_ids: set[str] | frozenset[str] | None,
    *,
    alias: str = "n",
    leading_and: bool = True,
) -> tuple[str, list[str]]:
    """Build a fail-closed, schema-adaptive ACL SQL predicate for ``notebook_entries``.

    Returns ``("", [])`` when unrestricted, fails closed (``1=0``) when ``notebook_entries``
    lacks ``id`` or ``material_id``, delegates to :func:`notebook_entry_acl_sql` when
    ``origin_type`` and ``origin_ref`` exist, and falls back to direct ``material_id``
    filtering on minimal schemas without referencing missing columns.
    """
    if allowed_material_ids is None:
        return "", []
    if alias and (not alias.isascii() or not alias.isidentifier()):
        raise ValueError("Expected a simple SQL table alias")
    cols_l = {str(c).lower() for c in n_cols}
    norm_allowed = {str(m).strip() for m in allowed_material_ids if str(m or "").strip()}
    prefix = " AND " if leading_and else ""
    if "id" not in cols_l or "material_id" not in cols_l:
        return f"{prefix}1=0", []
    if "origin_type" in cols_l and "origin_ref" in cols_l:
        from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

        return notebook_entry_acl_sql(
            norm_allowed, alias=alias, leading_and=leading_and
        )
    p = f"{alias}." if alias else ""
    eff = f"TRIM(COALESCE({p}material_id, ''))"
    id_guard = f"{p}id IS NOT NULL AND "
    if norm_allowed:
        ph = ",".join("?" for _ in norm_allowed)
        return (
            f"{prefix}{id_guard}({eff} = '' OR {eff} IN ({ph}))",
            sorted(norm_allowed),
        )
    return f"{prefix}{id_guard}{eff} = ''", []


def _fetch_eligible_review_cards(
    conn: sqlite3.Connection,
    *,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Load active review-stage cards from ``practice_review_state`` (schema-adaptive)."""
    allowed_material_ids = _resolve_effective_allowed_materials(allowed_material_ids)
    has_prs = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
    ).fetchone()
    if not has_prs:
        return []
    r_cols = {
        str(r[1]).lower()
        for r in conn.execute("PRAGMA table_info(practice_review_state)").fetchall()
    }
    has_ne = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        is not None
    )
    if allowed_material_ids is not None and not has_ne:
        return []
    has_sess = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'"
        ).fetchone()
        is not None
    )
    has_anki = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_anki_sources'"
        ).fetchone()
        is not None
    )

    select_parts = [
        "r.entry_id",
        "r.due_at",
        "r.interval_days",
        "r.stability" if "stability" in r_cols else "NULL AS stability",
        "r.difficulty" if "difficulty" in r_cols else "NULL AS difficulty",
        "r.ease" if "ease" in r_cols else "2.5 AS ease",
        "r.card_state" if "card_state" in r_cols else "'review' AS card_state",
        "r.review_count" if "review_count" in r_cols else "1 AS review_count",
        "r.last_review_at" if "last_review_at" in r_cols else "NULL AS last_review_at",
        "r.version" if "version" in r_cols else "0 AS version",
        "r.is_mistake" if "is_mistake" in r_cols else "0 AS is_mistake",
    ]
    where_parts = ["r.due_at IS NOT NULL"]
    if "suspended" in r_cols:
        where_parts.append("COALESCE(r.suspended, 0) = 0")
    if "card_state" in r_cols:
        where_parts.append("LOWER(COALESCE(r.card_state, 'review')) = 'review'")
    if "review_count" in r_cols:
        where_parts.append("COALESCE(r.review_count, 0) >= 1")

    join_sql = ""
    params: list[Any] = []
    if has_ne:
        n_cols = {
            str(r[1]).lower()
            for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        if allowed_material_ids is not None and (
            "id" not in n_cols or "material_id" not in n_cols
        ):
            return []
        for col in (
            "origin_type",
            "origin_ref",
            "turn_id",
            "question_id",
            "question_type",
            "material_id",
            "section_id",
            "knowledge_point_id",
            "sibling_group_id",
        ):
            if col in n_cols:
                select_parts.append(f"n.{col} AS {col}")
            else:
                select_parts.append(f"'' AS {col}")
        join_sql += " JOIN notebook_entries n ON n.id = r.entry_id"
        if "suppress_fsrs" in n_cols:
            where_parts.append("COALESCE(n.suppress_fsrs, 0) = 0")
        if has_sess and "session_id" in n_cols:
            join_sql += " LEFT JOIN sessions s ON s.id = n.session_id"
            where_parts.append("(n.session_id IS NULL OR s.deleted_at IS NULL)")
        if allowed_material_ids is not None:
            acl_sql, acl_params = _notebook_entry_acl_clause(
                n_cols, allowed_material_ids, alias="n", leading_and=False
            )
            if acl_sql:
                where_parts.append(acl_sql)
                params.extend(acl_params)
    else:
        for col in (
            "origin_type",
            "origin_ref",
            "turn_id",
            "question_id",
            "question_type",
            "material_id",
            "section_id",
            "knowledge_point_id",
            "sibling_group_id",
        ):
            select_parts.append(f"'' AS {col}")

    if has_anki:
        select_parts.append("COALESCE(a.sync_key, '') AS anki_sync_key")
        join_sql += " LEFT JOIN practice_anki_sources a ON a.entry_id = r.entry_id"
    else:
        select_parts.append("'' AS anki_sync_key")

    rows = conn.execute(
        f"SELECT {', '.join(select_parts)} FROM practice_review_state r {join_sql} "
        f"WHERE {' AND '.join(where_parts)} ORDER BY r.entry_id ASC",  # nosec B608 - fixed schema checks
        tuple(params),
    ).fetchall()
    return [{str(k).lower(): r[k] for k in r.keys()} for r in rows]


def _resolve_sibling_group_key(card: Mapping[str, Any], *, group_strategy: str = "auto") -> str:
    explicit_gid = str(card.get("sibling_group_id") or "").strip()
    if explicit_gid:
        return f"explicit:{explicit_gid}"

    anki_key = str(card.get("anki_sync_key") or "").strip()
    if anki_key:
        base_anki = anki_key.split("::c", 1)[0].split("#", 1)[0].strip()
        if base_anki:
            return f"anki:{base_anki}"

    origin_type = str(card.get("origin_type") or "").strip().lower()
    origin_ref = str(card.get("origin_ref") or "").strip()
    turn_id = str(card.get("turn_id") or "").strip()
    qtype = str(card.get("question_type") or "").strip().lower()
    mat_id = str(card.get("material_id") or "").strip()
    kp_id = str(card.get("knowledge_point_id") or "").strip()

    if group_strategy == "knowledge_point":
        return f"kp:{mat_id}:{kp_id}" if kp_id else ""

    if (
        origin_ref
        and (
            origin_type in {"image_occlusion", "cloze", "leech_split", "external_import", "anki", "document_analysis"}
            or qtype == "image_occlusion"
        )
    ):
        return f"{origin_type or qtype}:{origin_ref}"
    if origin_ref and turn_id:
        return f"{origin_type}:{origin_ref}:{turn_id}"
    # Plain chat items can share an inferred topic even across sessions.
    # Without a source turn or material, moving prior reviews on every tap
    # churns versions and defeats the per-day balancer. Explicit groups
    # and the opt-in knowledge_point strategy are handled above.
    if origin_type == "conversation" and not mat_id and not turn_id:
        return ""
    if kp_id:
        return f"kp:{mat_id}:{kp_id}"
    return ""


def disperse_siblings_in_db(
    db_path_or_conn: Path | str | sqlite3.Connection,
    *,
    now: float | None = None,
    timezone: str = "UTC",
    sibling_groups: Mapping[str, Sequence[int]] | None = None,
    group_strategy: Literal["auto", "knowledge_point"] = "auto",
    desired_retention: float | None = None,
    maximum_interval: int = 365,
    days_to_exam: int | None = None,
    weights: Sequence[float] | None = None,
    dry_run: bool = False,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
    reviewed_entry_id: int | None = None,
) -> dict[str, Any]:
    """Disperse sibling cards stored in SQLite without mutating ``stability`` or violating exam caps."""
    moment = validate_review_time(now) if now is not None else datetime.now().timestamp()
    target = load_study_target(timezone=timezone, now=moment)
    eff_ret = validate_desired_retention(
        float(desired_retention if desired_retention is not None else target.get("desired_retention", DEFAULT_DESIRED_RETENTION))
    )
    eff_exam = days_to_exam if days_to_exam is not None else target.get("days_to_exam")

    if not isinstance(db_path_or_conn, sqlite3.Connection) and not Path(db_path_or_conn).exists():
        return {
            "ok": True,
            "dry_run": bool(dry_run),
            "groups_processed": 0,
            "cards_evaluated": 0,
            "moved_count": 0,
            "groups": {},
        }

    with _use_practice_conn(db_path_or_conn) as conn:
        cards = _fetch_eligible_review_cards(conn, allowed_material_ids=allowed_material_ids)
        by_id = {int(c["entry_id"]): c for c in cards}

        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        if sibling_groups is not None:
            claimed_eids: set[int] = set()
            for gkey in sorted(sibling_groups, key=str):
                seen_in_group: set[int] = set()
                for raw_id in sibling_groups[gkey]:
                    eid = int(raw_id)
                    if eid in by_id and eid not in seen_in_group and eid not in claimed_eids:
                        groups[str(gkey)].append(by_id[eid])
                        seen_in_group.add(eid)
                        claimed_eids.add(eid)
        else:
            for card in cards:
                gkey = _resolve_sibling_group_key(card, group_strategy=group_strategy)
                if gkey:
                    groups[gkey].append(card)

        active_groups = {
            k: v
            for k, v in groups.items()
            if len(v) >= 2
            and (reviewed_entry_id is None or any(c["entry_id"] == reviewed_entry_id for c in v))
        }
        group_summaries: dict[str, dict[str, Any]] = {}
        updates: list[tuple[float, float, int, int]] = []
        total_moved = 0
        total_cards = 0

        for gkey in sorted(active_groups):
            g_cards = active_groups[gkey]
            total_cards += len(g_cards)
            res = disperse_sibling_group(
                g_cards,
                now=moment,
                timezone=timezone,
                desired_retention=eff_ret,
                maximum_interval=maximum_interval,
                days_to_exam=eff_exam,
                weights=weights,
                reviewed_entry_id=reviewed_entry_id,
            )
            group_summaries[gkey] = {
                "card_count": res["card_count"],
                "moved_count": res["moved_count"],
                "before_min_gap_days": res["before_min_gap_days"],
                "min_gap_days": res["min_gap_days"],
            }
            for eid, info in res["assignments"].items():
                if info["moved"]:
                    card = by_id[int(eid)]
                    updates.append(
                        (
                            float(info["new_due_at"]),
                            float(info["interval_days"]),
                            int(eid),
                            int(card.get("version") or 0),
                        )
                    )

        if not dry_run and updates:
            total_moved = _apply_review_state_due_updates(conn, updates)
        else:
            total_moved = len(updates)

        return {
            "ok": True,
            "dry_run": bool(dry_run),
            "groups_processed": len(active_groups),
            "cards_evaluated": total_cards,
            "moved_count": total_moved,
            "groups": group_summaries,
        }


def plan_easy_days_schedule(
    cards: Sequence[Mapping[str, Any]],
    *,
    easy_days_weights: Sequence[float] | Mapping[int | str, float],
    now: float,
    timezone: str = "UTC",
    easy_specific_dates: Sequence[str] | None = None,
    horizon_days: int = 35,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    maximum_interval: int = 365,
    days_to_exam: int | None = None,
    weights: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Smooth upcoming due dates within legal FSRS fuzz windows to honor Easy Days without next-day cliffs."""
    moment = validate_review_time(now)
    zone = _resolve_zone(timezone)
    today_date = _timestamp_to_local_date(moment, zone)
    today_ord = today_date.toordinal()
    horizon = max(1, min(180, int(horizon_days or 35)))
    end_ord = today_ord + horizon - 1

    w_vec = normalize_easy_days_weights(easy_days_weights)
    spec_set = set(_normalize_specific_dates(easy_specific_dates))

    counts_by_ord: dict[int, int] = defaultdict(int)
    horizon_before_by_ord: dict[int, int] = defaultdict(int)
    horizon_after_by_ord: dict[int, int] = defaultdict(int)
    candidate_records: list[tuple[int, int, Any, Mapping[str, Any], tuple[int, int], int, int]] = []
    seen_cids: set[Any] = set()
    reserved_ids = _collect_explicit_card_identities(cards)

    for idx, card in enumerate(cards):
        if card.get("suspended"):
            continue
        cid = _card_identity(card, idx, reserved_ids=reserved_ids)
        if cid in seen_cids:
            continue
        seen_cids.add(cid)
        due_range, last_rev_ord, cur_due_ord = compute_sibling_due_range(
            card,
            today_ord=today_ord,
            zone=zone,
            desired_retention=desired_retention,
            maximum_interval=maximum_interval,
            days_to_exam=days_to_exam,
            weights=weights,
        )
        counts_by_ord[cur_due_ord] += 1
        if today_ord <= cur_due_ord <= end_ord:
            horizon_before_by_ord[cur_due_ord] += 1
            horizon_after_by_ord[cur_due_ord] += 1
            width = due_range[1] - due_range[0]
            candidate_records.append(
                (width, cur_due_ord, cid, card, due_range, last_rev_ord, cur_due_ord)
            )

    # Sort narrowest fuzz windows first: tightly constrained short-interval cards take their few
    # legal normal days first, letting wider-interval cards spread cleanly across normal days.
    candidate_records.sort(key=lambda item: (item[0], item[1], str(item[2])))

    # Multi-pass Gauss-Seidel coordinate-descent relaxation inside legal [lo_ord, hi_ord] fuzz
    # windows: Pass 0 offloads easy-day cards first, then alternating backward/forward sweeps
    # diffuse any pre-/post-easy-day wave (e.g., Fri/Mon on short-interval 4d decks) across
    # adjacent normal weekdays without ever violating fuzz bounds or stability.
    cur_ord_by_idx = [rec[6] for rec in candidate_records]
    movable_indices = [i for i, rec in enumerate(candidate_records) if rec[0] > 0]
    easy_first_order = sorted(
        movable_indices,
        key=lambda i: (
            0
            if _day_load_weight(date.fromordinal(candidate_records[i][6]), w_vec, spec_set)
            < 1.0 - 1e-6
            else 1,
            candidate_records[i][0],
            candidate_records[i][1],
            str(candidate_records[i][2]),
        ),
    )
    sweep_orders = (
        easy_first_order,
        list(reversed(movable_indices)),
        list(movable_indices),
        list(reversed(movable_indices)),
    )
    for sweep_idx, order in enumerate(sweep_orders):
        moved_in_sweep = 0
        for rec_idx in order:
            _, _, _, _, (lo_ord, hi_ord), _, orig_due_ord = candidate_records[rec_idx]
            prev_ord = cur_ord_by_idx[rec_idx]
            counts_by_ord[prev_ord] = max(0, counts_by_ord[prev_ord] - 1)
            horizon_after_by_ord[prev_ord] = max(0, horizon_after_by_ord[prev_ord] - 1)
            cand_ords = list(range(lo_ord, hi_ord + 1))
            best_ord = _choose_load_balanced_day(
                cand_ords,
                counts_by_ord,
                ideal_day=float(orig_due_ord),
                today_date=today_date,
                today_ord=today_ord,
                weekday_weights=w_vec,
                specific_dates_set=spec_set,
            )
            counts_by_ord[best_ord] += 1
            horizon_after_by_ord[best_ord] += 1
            if best_ord != prev_ord:
                cur_ord_by_idx[rec_idx] = best_ord
                moved_in_sweep += 1
        if sweep_idx >= 1 and moved_in_sweep == 0:
            break

    assignments: dict[Any, dict[str, Any]] = {}
    rescheduled_count = 0
    for rec_idx in movable_indices:
        _, _, cid, card, (lo_ord, hi_ord), last_rev_ord, old_due_ord = candidate_records[rec_idx]
        best_ord = cur_ord_by_idx[rec_idx]
        delta_days = best_ord - old_due_ord
        raw_due_at = card.get("due_at")
        old_due_at = float(raw_due_at if raw_due_at is not None else moment)
        new_due_at = _shift_timestamp_by_local_days(old_due_at, delta_days, zone)
        new_ivl = max(1.0, float(best_ord - last_rev_ord))
        if delta_days != 0:
            rescheduled_count += 1
        assignments[cid] = {
            "old_due_at": old_due_at,
            "new_due_at": new_due_at,
            "old_due_day": old_due_ord,
            "new_due_day": best_ord,
            "old_due_date": date.fromordinal(old_due_ord).isoformat(),
            "new_due_date": date.fromordinal(best_ord).isoformat(),
            "due_range": (lo_ord, hi_ord),
            "interval_days": round(new_ivl, 3),
            "stability": card.get("stability"),
            "moved": delta_days != 0,
        }

    all_active_ords = sorted(
        set(range(today_ord, end_ord + 1))
        | {d for d, cnt in horizon_before_by_ord.items() if cnt > 0}
        | {d for d, cnt in horizon_after_by_ord.items() if cnt > 0}
    )
    before_per_day: dict[str, int] = {}
    after_per_day: dict[str, int] = {}
    before_easy_total = 0
    after_easy_total = 0
    normal_after_loads: list[int] = []
    post_easy_after_loads: list[int] = []

    for d_ord in all_active_ords:
        d_date = date.fromordinal(d_ord)
        d_iso = d_date.isoformat()
        b_cnt = int(horizon_before_by_ord.get(d_ord, 0))
        a_cnt = int(horizon_after_by_ord.get(d_ord, 0))
        if b_cnt > 0:
            before_per_day[d_iso] = b_cnt
        if a_cnt > 0:
            after_per_day[d_iso] = a_cnt
        w_cur = _day_load_weight(d_date, w_vec, spec_set)
        if w_cur < 1.0 - 1e-6:
            before_easy_total += b_cnt
            after_easy_total += a_cnt
        elif today_ord <= d_ord <= end_ord:
            normal_after_loads.append(a_cnt)
            prev_date = d_date - timedelta(days=1)
            if _day_load_weight(prev_date, w_vec, spec_set) < 1.0 - 1e-6:
                post_easy_after_loads.append(a_cnt)

    avg_normal = (
        sum(normal_after_loads) / len(normal_after_loads) if normal_after_loads else 0.0
    )
    peak_post_easy = max(post_easy_after_loads) if post_easy_after_loads else 0
    next_day_cliff_ratio = round(peak_post_easy / avg_normal, 4) if avg_normal > 0.0 else 0.0

    return {
        "ok": True,
        "evaluated_count": len(candidate_records),
        "rescheduled_count": rescheduled_count,
        "horizon_days": horizon,
        "easy_days_weights": list(w_vec),
        "easy_specific_dates": sorted(spec_set),
        "before_per_day": dict(sorted(before_per_day.items())),
        "after_per_day": dict(sorted(after_per_day.items())),
        "before_max_daily": max(before_per_day.values(), default=0),
        "after_max_daily": max(after_per_day.values(), default=0),
        "before_easy_day_total": before_easy_total,
        "after_easy_day_total": after_easy_total,
        "next_day_cliff_ratio": next_day_cliff_ratio,
        "assignments": assignments,
    }


def apply_easy_days_in_db(
    db_path_or_conn: Path | str | sqlite3.Connection,
    *,
    easy_days_weights: Sequence[float] | Mapping[int | str, float] | None = None,
    easy_specific_dates: Sequence[str] | None = None,
    now: float | None = None,
    timezone: str = "UTC",
    horizon_days: int = 35,
    desired_retention: float | None = None,
    maximum_interval: int = 365,
    days_to_exam: int | None = None,
    weights: Sequence[float] | None = None,
    dry_run: bool = False,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Apply Easy Days smoothing in SQLite without mutating ``stability`` or breaking exam caps."""
    moment = validate_review_time(now) if now is not None else datetime.now().timestamp()
    target = load_study_target(timezone=timezone, now=moment)
    eff_ret = validate_desired_retention(
        float(desired_retention if desired_retention is not None else target.get("desired_retention", DEFAULT_DESIRED_RETENTION))
    )
    eff_exam = days_to_exam if days_to_exam is not None else target.get("days_to_exam")
    if easy_days_weights is None and easy_specific_dates is None:
        cfg = get_easy_days_config()
        eff_weights = cfg["weekday_weights"]
        eff_dates = cfg["specific_dates"]
    else:
        eff_weights = normalize_easy_days_weights(easy_days_weights)
        eff_dates = _normalize_specific_dates(easy_specific_dates)

    if not isinstance(db_path_or_conn, sqlite3.Connection) and not Path(db_path_or_conn).exists():
        plan = plan_easy_days_schedule(
            [],
            easy_days_weights=eff_weights,
            easy_specific_dates=eff_dates,
            now=moment,
            timezone=timezone,
            horizon_days=horizon_days,
            desired_retention=eff_ret,
            maximum_interval=maximum_interval,
            days_to_exam=eff_exam,
            weights=weights,
        )
        return {**plan, "dry_run": bool(dry_run), "rescheduled_count": 0}

    with _use_practice_conn(db_path_or_conn) as conn:
        cards = _fetch_eligible_review_cards(conn, allowed_material_ids=allowed_material_ids)
        by_id = {int(c["entry_id"]): c for c in cards}
        plan = plan_easy_days_schedule(
            cards,
            easy_days_weights=eff_weights,
            easy_specific_dates=eff_dates,
            now=moment,
            timezone=timezone,
            horizon_days=horizon_days,
            desired_retention=eff_ret,
            maximum_interval=maximum_interval,
            days_to_exam=eff_exam,
            weights=weights,
        )
        applied = 0
        if not dry_run:
            updates = [
                (
                    float(info["new_due_at"]),
                    float(info["interval_days"]),
                    int(eid),
                    int(by_id[int(eid)].get("version") or 0),
                )
                for eid, info in plan["assignments"].items()
                if info["moved"]
            ]
            if updates:
                applied = _apply_review_state_due_updates(conn, updates)
        else:
            applied = int(plan["rescheduled_count"])

        return {
            **plan,
            "dry_run": bool(dry_run),
            "rescheduled_count": applied,
        }


def _water_fill_target_capacities(
    candidate_days: Sequence[int],
    base_counts: Mapping[int, int],
    extra_cards: int,
    *,
    day_weights: Mapping[int, float] | None = None,
) -> dict[int, int]:
    """Distribute ``extra_cards`` across ``candidate_days`` via water-filling to minimize daily peaks."""
    if not candidate_days or extra_cards <= 0:
        return {d: 0 for d in candidate_days}
    alloc = {d: 0 for d in candidate_days}
    totals = {d: int(base_counts.get(d, 0)) for d in candidate_days}
    weights_map = {
        d: float(day_weights.get(d, 1.0)) if day_weights is not None else 1.0
        for d in candidate_days
    }
    has_positive = any(w > 1e-6 for w in weights_map.values())

    for _ in range(extra_cards):
        def _slot_key(day_ord: int) -> tuple[int, float, int, int]:
            w = weights_map[day_ord]
            t = totals[day_ord]
            if has_positive and w <= 1e-6:
                return (1, float(t), t, day_ord)
            eff_w = w if w > 1e-6 else 1.0
            return (0, round((t + 1.0) / eff_w, 9), t, day_ord)

        chosen = min(candidate_days, key=_slot_key)
        alloc[chosen] += 1
        totals[chosen] += 1
    return alloc


def plan_schedule_break(
    cards: Sequence[Mapping[str, Any]],
    *,
    break_days: int,
    spread_days: int,
    now: float,
    timezone: str = "UTC",
    break_start_date: str | date | None = None,
    direction: Literal["advance", "postpone"] = "advance",
    easy_days_weights: Sequence[float] | Mapping[int | str, float] | None = None,
    days_to_exam: int | None = None,
    weights: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Plan pre-break front-loading (default ``advance``) or post-break spreading (``postpone``).

    Moves cards due during ``break_days`` smoothly across ``spread_days`` using water-filling
    capacity targets and interval-sensitivity ordering, while never mutating ``stability``
    and returning explainable retention & daily peak forecasts.
    """
    moment = validate_review_time(now)
    b_days = int(break_days)
    s_days = int(spread_days)
    if not 1 <= b_days <= 60:
        raise ValueError("break_days must be between 1 and 60")
    if not 1 <= s_days <= 180:
        raise ValueError("spread_days must be between 1 and 180")
    if direction not in ("advance", "postpone"):
        raise ValueError("direction must be 'advance' or 'postpone'")

    zone = _resolve_zone(timezone)
    today_date = _timestamp_to_local_date(moment, zone)
    today_ord = today_date.toordinal()

    if break_start_date is not None:
        if isinstance(break_start_date, date):
            b_start_date = break_start_date
        else:
            b_start_date = date.fromisoformat(str(break_start_date).strip()[:10])
        break_start_ord = b_start_date.toordinal()
    elif direction == "advance":
        break_start_ord = today_ord + s_days
    else:
        break_start_ord = today_ord

    break_end_ord = break_start_ord + b_days - 1

    if direction == "advance":
        spread_start_ord = max(today_ord, break_start_ord - s_days)
        spread_end_ord = break_start_ord - 1
        if spread_end_ord < spread_start_ord:
            raise ValueError(
                "break_start_date must be at least 1 day after today for pre-break front-loading ('advance')"
            )
    else:
        spread_start_ord = max(today_ord, break_end_ord + 1)
        spread_end_ord = break_end_ord + s_days
        if spread_end_ord < spread_start_ord:
            raise ValueError(
                "break_start_date produces a post-break spread window entirely in the past"
            )

    candidate_days = list(range(spread_start_ord, spread_end_ord + 1))
    break_day_set = set(range(break_start_ord, break_end_ord + 1))
    candidate_day_set = set(candidate_days)
    horizon_days_list = sorted(candidate_day_set | break_day_set)

    exam_cap_ord: int | None = None
    if days_to_exam is not None and 0 <= int(days_to_exam) <= 180:
        exam_cap_ord = today_ord + max(0, int(days_to_exam) - 1) if int(days_to_exam) >= 1 else today_ord

    w_vec = normalize_easy_days_weights(easy_days_weights) if easy_days_weights is not None else None
    day_weight_map = (
        {d: float(w_vec[date.fromordinal(d).weekday()]) for d in candidate_days}
        if w_vec is not None
        else None
    )

    decay = fsrs_decay_for_weights(weights) if weights is not None else None
    base_counts: dict[int, int] = defaultdict(int)
    daily_load_before_ord: dict[int, int] = {d: 0 for d in horizon_days_list}
    break_entries: list[dict[str, Any]] = []
    seen_cids: set[Any] = set()
    reserved_ids = _collect_explicit_card_identities(cards)
    skipped_count = 0

    for idx, card in enumerate(cards):
        if card.get("suspended"):
            continue
        cid = _card_identity(card, idx, reserved_ids=reserved_ids)
        if cid in seen_cids:
            continue
        seen_cids.add(cid)
        raw_due_at = card.get("due_at")
        due_at = float(raw_due_at if raw_due_at is not None else moment)
        orig_due_ord = _timestamp_to_local_date(due_at, zone).toordinal()
        if orig_due_ord in daily_load_before_ord:
            daily_load_before_ord[orig_due_ord] += 1
        if orig_due_ord in candidate_day_set:
            base_counts[orig_due_ord] += 1
            continue
        if orig_due_ord not in break_day_set:
            continue

        raw_last = card.get("last_review_at")
        if raw_last is not None:
            last_rev_ord = _timestamp_to_local_date(float(raw_last), zone).toordinal()
        else:
            ivl_fb = max(1, int(round(float(card.get("interval_days") or 1.0))))
            last_rev_ord = orig_due_ord - ivl_fb

        stability = _resolve_stability(dict(card), decay=decay)
        orig_ivl = max(1, orig_due_ord - last_rev_ord)

        # Verify at least one candidate day is strictly after last_review_ord and within exam cap.
        feasible_any = [
            d
            for d in candidate_days
            if d > last_rev_ord
            and (exam_cap_ord is None or orig_due_ord > exam_cap_ord or d <= exam_cap_ord)
        ]
        if not feasible_any:
            skipped_count += 1
            continue

        break_entries.append(
            {
                "entry_id": cid,
                "card": card,
                "old_due_at": due_at,
                "orig_due_ord": orig_due_ord,
                "last_rev_ord": last_rev_ord,
                "orig_ivl": orig_ivl,
                "stability": stability,
                "legal_days": feasible_any,
            }
        )

    # Water-fill extra capacities ONLY across candidate days that are legal for at least one
    # break entry, preventing quota waste on universally-illegal days (e.g., exam-capped or
    # reviewed-today days) that would otherwise trigger overflow cliffs.
    legal_union = {d for entry in break_entries for d in entry["legal_days"]}
    active_candidate_days = [d for d in candidate_days if d in legal_union]
    active_weight_map = (
        {d: day_weight_map[d] for d in active_candidate_days}
        if day_weight_map is not None
        else None
    )
    remaining_cap = _water_fill_target_capacities(
        active_candidate_days,
        base_counts,
        len(break_entries),
        day_weights=active_weight_map,
    )

    # Allocate shortest-interval cards first (highest sensitivity to day shifts).
    break_entries.sort(key=lambda e: (e["orig_ivl"], e["orig_due_ord"], str(e["entry_id"])))

    daily_load_after_ord = dict(daily_load_before_ord)
    card_moves: list[dict[str, Any]] = []
    assignments: dict[Any, dict[str, Any]] = {}
    ret_orig_sum = 0.0
    ret_new_sum = 0.0

    for entry in break_entries:
        last_rev_ord = entry["last_rev_ord"]
        orig_due_ord = entry["orig_due_ord"]
        orig_ivl = entry["orig_ivl"]
        stability = entry["stability"]
        legal_days = entry["legal_days"]

        feasible = [d for d in legal_days if remaining_cap.get(d, 0) > 0]
        using_overflow_fallback = False
        if not feasible:
            feasible = legal_days
            using_overflow_fallback = True
        if not feasible:
            skipped_count += 1
            continue

        r_orig = fsrs_power_forgetting_curve(float(orig_ivl), stability, decay=decay)

        if using_overflow_fallback:
            has_pos_w = day_weight_map is not None and any(
                day_weight_map.get(d, 1.0) > 1e-6 for d in feasible
            )

            def _fallback_cost(day_ord: int) -> tuple[int, float, float, float, int]:
                w = day_weight_map.get(day_ord, 1.0) if day_weight_map is not None else 1.0
                load_now = int(daily_load_after_ord.get(day_ord, 0))
                rel_shift = abs(day_ord - orig_due_ord) / max(1.0, float(orig_ivl))
                new_ivl_d = max(1, day_ord - last_rev_ord)
                r_cand = fsrs_power_forgetting_curve(float(new_ivl_d), stability, decay=decay)
                if has_pos_w and w <= 1e-6:
                    return (1, float(load_now), round(rel_shift, 9), round(abs(r_cand - r_orig), 9), day_ord)
                eff_w = w if w > 1e-6 else 1.0
                return (
                    0,
                    round((load_now + 1.0) / eff_w, 9),
                    round(rel_shift, 9),
                    round(abs(r_cand - r_orig), 9),
                    day_ord,
                )

            best_ord = min(feasible, key=_fallback_cost)
        else:
            def _day_cost(day_ord: int) -> tuple[float, float, int]:
                rel_shift = abs(day_ord - orig_due_ord) / max(1.0, float(orig_ivl))
                new_ivl_d = max(1, day_ord - last_rev_ord)
                r_cand = fsrs_power_forgetting_curve(float(new_ivl_d), stability, decay=decay)
                return (round(rel_shift, 9), round(abs(r_cand - r_orig), 9), day_ord)

            best_ord = min(feasible, key=_day_cost)
        if remaining_cap.get(best_ord, 0) > 0:
            remaining_cap[best_ord] -= 1

        new_ivl = max(1, best_ord - last_rev_ord)
        r_new = fsrs_power_forgetting_curve(float(new_ivl), stability, decay=decay)
        delta_days = best_ord - orig_due_ord
        new_due_at = _shift_timestamp_by_local_days(entry["old_due_at"], delta_days, zone)

        daily_load_after_ord[orig_due_ord] = max(0, daily_load_after_ord.get(orig_due_ord, 0) - 1)
        daily_load_after_ord[best_ord] = daily_load_after_ord.get(best_ord, 0) + 1

        ret_orig_sum += r_orig
        ret_new_sum += r_new
        move_rec = {
            "entry_id": entry["entry_id"],
            "original_due_date": date.fromordinal(orig_due_ord).isoformat(),
            "new_due_date": date.fromordinal(best_ord).isoformat(),
            "original_due_at": entry["old_due_at"],
            "new_due_at": new_due_at,
            "original_interval": orig_ivl,
            "new_interval": new_ivl,
            "stability": round(float(stability), 4),
            "retention_original": round(float(r_orig), 4),
            "retention_new": round(float(r_new), 4),
        }
        card_moves.append(move_rec)
        assignments[entry["entry_id"]] = move_rec

    migrated_count = len(card_moves)
    mean_ret_orig = round(ret_orig_sum / migrated_count, 4) if migrated_count else None
    mean_ret_new = round(ret_new_sum / migrated_count, 4) if migrated_count else None
    ret_delta = (
        round(mean_ret_new - mean_ret_orig, 4)
        if mean_ret_orig is not None and mean_ret_new is not None
        else 0.0
    )

    daily_load_before = {
        date.fromordinal(d).isoformat(): int(daily_load_before_ord[d])
        for d in horizon_days_list
    }
    daily_load_after = {
        date.fromordinal(d).isoformat(): int(daily_load_after_ord[d])
        for d in horizon_days_list
    }

    return {
        "ok": True,
        "direction": direction,
        "break_start_date": date.fromordinal(break_start_ord).isoformat(),
        "break_end_date": date.fromordinal(break_end_ord).isoformat(),
        "break_days": b_days,
        "spread_start_date": date.fromordinal(spread_start_ord).isoformat(),
        "spread_end_date": date.fromordinal(spread_end_ord).isoformat(),
        "spread_days": len(candidate_days),
        "total_break_cards": migrated_count + skipped_count,
        "migrated_count": migrated_count,
        "rescheduled_count": migrated_count,
        "skipped_count": skipped_count,
        "retention_original": mean_ret_orig,
        "retention_new": mean_ret_new,
        "retention_delta": ret_delta,
        "peak_daily_before": max(daily_load_before.values(), default=0),
        "peak_daily_after": max(daily_load_after.values(), default=0),
        "daily_load_before": daily_load_before,
        "daily_load_after": daily_load_after,
        "card_moves": card_moves,
        "assignments": assignments,
    }


def schedule_break_in_db(
    db_path_or_conn: Path | str | sqlite3.Connection,
    *,
    break_days: int,
    spread_days: int,
    now: float | None = None,
    timezone: str = "UTC",
    break_start_date: str | date | None = None,
    direction: Literal["advance", "postpone"] = "advance",
    easy_days_weights: Sequence[float] | Mapping[int | str, float] | None = None,
    days_to_exam: int | None = None,
    weights: Sequence[float] | None = None,
    dry_run: bool = False,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Persist Schedule Break front-loading (or post-break spreading) in SQLite without mutating stability."""
    moment = validate_review_time(now) if now is not None else datetime.now().timestamp()
    target = load_study_target(timezone=timezone, now=moment)
    eff_exam = days_to_exam if days_to_exam is not None else target.get("days_to_exam")

    if not isinstance(db_path_or_conn, sqlite3.Connection) and not Path(db_path_or_conn).exists():
        plan = plan_schedule_break(
            [],
            break_days=break_days,
            spread_days=spread_days,
            now=moment,
            timezone=timezone,
            break_start_date=break_start_date,
            direction=direction,
            easy_days_weights=easy_days_weights,
            days_to_exam=eff_exam,
            weights=weights,
        )
        return {**plan, "dry_run": bool(dry_run), "migrated_count": 0, "rescheduled_count": 0}

    with _use_practice_conn(db_path_or_conn) as conn:
        cards = _fetch_eligible_review_cards(conn, allowed_material_ids=allowed_material_ids)
        by_id = {int(c["entry_id"]): c for c in cards}
        plan = plan_schedule_break(
            cards,
            break_days=break_days,
            spread_days=spread_days,
            now=moment,
            timezone=timezone,
            break_start_date=break_start_date,
            direction=direction,
            easy_days_weights=easy_days_weights,
            days_to_exam=eff_exam,
            weights=weights,
        )
        applied = 0
        if not dry_run and plan["card_moves"]:
            updates = [
                (
                    float(move["new_due_at"]),
                    round(float(move["new_interval"]), 3),
                    int(move["entry_id"]),
                    int(by_id[int(move["entry_id"])].get("version") or 0),
                )
                for move in plan["card_moves"]
            ]
            applied = _apply_review_state_due_updates(conn, updates)
        else:
            applied = int(plan["migrated_count"])

        return {
            **plan,
            "dry_run": bool(dry_run),
            "migrated_count": applied,
            "rescheduled_count": applied,
        }


def compute_target_pace_ms(entry: dict[str, Any] | None) -> int:
    """Round 69 P1 (Q6): Length- and question-type-adaptive target retrieval pace (in ms).

    Used to detect labored `slow_correct` retrieval (`response_time_ms > 2.0 * target_pace_ms`)
    on objectively auto-graded cards without penalizing long reading passages or multi-step stems.
    """
    if not isinstance(entry, dict):
        return 45_000
    qtype = str(entry.get("question_type") or "").strip().lower()
    q_text = str(entry.get("question") or "")
    opts = entry.get("options")
    if isinstance(opts, str) and opts.strip().startswith("{"):
        try:
            opts = json.loads(opts)
        except ValueError:
            opts = {}
    if not isinstance(opts, dict):
        raw_opts_json = entry.get("options_json")
        if isinstance(raw_opts_json, str) and raw_opts_json.strip().startswith("{"):
            try:
                opts = json.loads(raw_opts_json)
            except ValueError:
                opts = {}
    opt_chars = sum(len(str(v or "")) for v in opts.values()) if isinstance(opts, dict) else 0
    total_chars = len(q_text) + opt_chars

    if qtype == "true_false":
        base_ms = 25_000
    elif qtype in {"choice", "single_choice", "fill_in_blank", "fill_blank"}:
        base_ms = 35_000
    elif qtype in {"multi_choice", "multiple_choice", "multiple_select", "short_answer"}:
        base_ms = 50_000
    elif qtype in {"open", "essay", "derivation", "code", "calculation"}:
        base_ms = 75_000
    else:
        base_ms = 45_000

    length_allowance_ms = min(45_000, max(0, total_chars - 80) * 140)
    return max(25_000, min(120_000, int(base_ms + length_allowance_ms)))


def schedule(
    state: dict,
    rating: Rating,
    now: float,
    *,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    days_to_exam: int | None = None,
    skip_exam_retention_escalation: bool = False,
    confidence: ConfidenceLevel | None = None,
    self_report: bool = False,
    weights: Sequence[float] | None = None,
) -> dict:
    """Compute next FSRS-5 review state (true DSR state machine aligned with py-fsrs)
    with exam-deadline capping & CBM guards.

    Round 72 Batch 1 (D4):
    - Persists true `stability` (days, independent of `desired_retention` and `pre_exam_cap`),
      true `difficulty` (1..10), and `card_state` (`new | learning | review | relearning`).
    - On `again` for a mature `review` card, computes & preserves FSRS-5 post-lapse stability
      `S'_f(D, S, R)` while setting `card_state='relearning'` and 10m display due step, so
      in-session graduation recovers cleanly to `S'_f` instead of wiping history back to `w[2]`.
    - Exam-deadline `pre_exam_cap` and `desired_retention` scale ONLY display `interval_days`/`due_at`
      and NEVER amputate underlying `stability`.
    - Delegates all spaced FSRS-6 difficulty/stability transitions through ``fsrs_step_dsr``,
      including bounded ``r_prev`` overdue difficulty protection on low-grade reviews.
    """
    if rating not in _RATING_TO_GRADE:
        raise ValueError("Unknown review rating")
    now = validate_review_time(now)
    desired_retention = validate_desired_retention(desired_retention)
    w = normalize_fsrs_weights(weights)
    decay = fsrs_decay_for_weights(w)
    import math

    for field in ("last_review_at", "effective_anchor_at", "interval_days", "stability", "difficulty", "ease"):
        if state.get(field) is not None and not math.isfinite(float(state[field])):
            raise ValueError(f"Non-finite review state: {field}")
    interval = float(state.get("interval_days", 1.0))
    ease = float(state.get("ease", 2.5))
    streak = int(state.get("streak", 0))
    lapses = int(state.get("lapses", 0))
    review_count = validate_review_count(state.get("review_count", 0))
    last_review_at = state.get("last_review_at")
    is_mistake = bool(state.get("is_mistake"))
    raw_card_state = str(state.get("card_state") or "").strip().lower()
    if raw_card_state in {"new", "learning", "review", "relearning"}:
        prev_card_state: CardState = raw_card_state  # type: ignore[assignment]
    else:
        prev_card_state = "new" if review_count <= 0 else "review"

    has_prior_stability = state.get("stability") is not None or review_count > 0
    s_prev = _resolve_stability(state, DEFAULT_DESIRED_RETENTION, decay=decay) if has_prior_stability else float(w[2])
    d_norm = _resolve_difficulty_norm(state)
    d10_prev = _norm_to_d10(d_norm)

    # R22-HIGH-03: Tier-governed plans (`L1..L4`) lock `effective_retention` to the tier's
    # explicit retention target without escalating to 0.95, while STILL honoring `days_to_exam`
    # for the pre-exam hard interval cutoff below so cards are never pushed past the exam date.
    if skip_exam_retention_escalation:
        effective_retention = round(max(0.70, min(0.97, float(desired_retention))), 4)
    else:
        effective_retention = compute_exam_aware_retention(days_to_exam, desired_retention)

    # Round 65 P0.1: Pre-answer "skip & mark familiar" (`self_report=True`) is NOT verified mastery.
    # Schedule a bounded spot-check (`hard`: 1–2d, `good`/`easy`: 3–4d) without inflating streak or FSRS stability.
    if self_report and rating in {"hard", "good", "easy"}:
        exam_capped = False
        if rating == "hard":
            spot_ivl = min(2.0, max(1.0, interval))
        else:
            spot_ivl = min(4.0, max(3.0, interval))
        if days_to_exam is not None and 2 <= days_to_exam <= 180:
            pre_exam_cap = float(max(1, days_to_exam - 1))
            if spot_ivl > pre_exam_cap:
                spot_ivl = pre_exam_cap
                exam_capped = True
        spot_ivl = round(spot_ivl, 3)
        prior_stability = state.get("stability")
        prior_difficulty = state.get("difficulty")
        return {
            "interval_days": spot_ivl,
            "ease": ease,
            "stability": round(float(prior_stability), 4) if prior_stability is not None else None,
            "difficulty": round(float(prior_difficulty), 4) if prior_difficulty is not None else None,
            "card_state": prev_card_state,
            "streak": streak,
            "lapses": lapses,
            "due_at": now + spot_ivl * DAY,
            "last_review_at": now,
            "review_count": review_count + 1,
            "version": int(state.get("version", 0)) + 1,
            "effective_retention": effective_retention,
            "exam_capped": exam_capped,
            "lucky_guess_clamped": False,
            "familiar_skip": True,
            # Preserve FIRe state on self_report (never reset implicit counter)
            "effective_anchor_at": state.get("effective_anchor_at"),
            "last_explicit_stability": state.get("last_explicit_stability"),
            "consecutive_implicit_count": int(state.get("consecutive_implicit_count") or 0),
        }

    # Dual-interval isolation:
    # - explicit_elapsed governs `again` forgetting formula and same-day >= 1.0d threshold
    # - memory_elapsed governs `hard/good/easy` stability growth (clamped >= 1.0 when explicit_elapsed >= 1.0)
    explicit_elapsed = (
        max(0.0, (float(now) - float(last_review_at)) / DAY)
        if last_review_at is not None
        else None
    )
    eff_anchor = _effective_anchor(last_review_at, state.get("effective_anchor_at"))
    memory_elapsed = (
        max(0.0, (float(now) - float(eff_anchor)) / DAY)
        if eff_anchor is not None
        else None
    )
    if memory_elapsed is not None and explicit_elapsed is not None and explicit_elapsed >= 1.0:
        memory_elapsed_recall = max(1.0, memory_elapsed)
    else:
        memory_elapsed_recall = memory_elapsed

    # Certainty-Based Marking (CBM) Guard:
    # A lucky guess ("guess" + "good"/"easy") must NOT jump into long-term spacing.
    effective_rating: Rating = rating
    lucky_guess_clamped = False
    if confidence == "guess" and rating in {"good", "easy"}:
        effective_rating = "hard"
        lucky_guess_clamped = True

    grade = _RATING_TO_GRADE[effective_rating]
    s_next = s_prev
    d_norm_next = d_norm
    next_card_state: CardState = prev_card_state

    if effective_rating == "again":
        interval = 10 / 1440
        streak = 0
        lapses += 1
        if review_count <= 0 or prev_card_state == "new":
            # First-contact miss on a brand-new card: initialize S0(1), D0(1), enter `learning`
            s_next = max(0.1, float(w[0]))
            d0 = min(10.0, max(1.0, float(w[4])))
            if confidence == "certain":
                d0 = min(10.0, d0 + 0.35)
            d_norm_next = (d0 - 1.0) / 9.0
            next_card_state = "learning"
        elif prev_card_state in {"learning", "relearning"}:
            # Missed again inside an intra-session learning/relearning loop: gentle FSRS-6 short-term decay
            elapsed = explicit_elapsed if explicit_elapsed is not None else s_prev
            s_next, d10, _ = fsrs_step_dsr(
                stability_days=s_prev,
                difficulty_d10=d10_prev,
                elapsed_days=elapsed,
                grade=grade,
                weights=w,
                overdue_difficulty_protection=True,
            )
            d_norm_next = (min(10.0, d10 + (0.35 if confidence == "certain" else 0.0)) - 1.0) / 9.0
            next_card_state = prev_card_state
        else:
            # Mature `review` card forgotten: compute & preserve FSRS-5 post-lapse stability S'_f(D, S, R)!
            elapsed = explicit_elapsed if explicit_elapsed is not None else max(0.5, s_prev)
            s_forget, d10_next, _ = fsrs_step_dsr(
                stability_days=max(0.5, s_prev),
                difficulty_d10=d10_prev,
                elapsed_days=elapsed,
                grade=1,
                weights=w,
                overdue_difficulty_protection=True,
            )
            d_norm_next = (d10_next - 1.0) / 9.0
            s_next = max(0.2, min(s_prev, float(s_forget)))
            if confidence == "certain":
                d10_h = min(10.0, _norm_to_d10(d_norm_next) + 0.35)
                d_norm_next = (d10_h - 1.0) / 9.0
            next_card_state = "relearning"
        penalty = 0.25 if confidence == "certain" else 0.20
        ease = max(1.3, round(min(ease - penalty, _difficulty_norm_to_ease(d_norm_next)), 4))
    elif prev_card_state in {"relearning", "learning"}:
        elapsed = memory_elapsed_recall if memory_elapsed_recall is not None else s_prev
        s_next, d10, _ = fsrs_step_dsr(
            stability_days=s_prev,
            difficulty_d10=d10_prev,
            elapsed_days=elapsed,
            grade=grade,
            weights=w,
            overdue_difficulty_protection=True,
        )
        d_norm_next = (d10 - 1.0) / 9.0
        next_card_state = "review"
        if prev_card_state == "learning" and grade != 4:
            interval = 1.0
        else:
            interval = max(
                2.0 if grade == 4 else 1.0,
                fsrs_next_interval(s_next, effective_retention, decay=decay),
            )
        streak = 0 if grade == 2 else streak + 1
        if lucky_guess_clamped:
            interval = min(interval, 1.0)
    elif effective_rating == "hard":
        next_card_state = "review"
        if review_count <= 0 or prev_card_state == "new":
            s_next = max(0.1, float(w[1]))
            d0 = min(10.0, max(1.0, w[4] - math.exp(w[5] * (2.0 - 1.0)) + 1.0))
            d_norm_next = (d0 - 1.0) / 9.0
            interval = max(1.0, min(1.5, fsrs_next_interval(s_next, effective_retention, decay=decay)))
            ease = max(1.3, round(ease - 0.12, 4))
        else:
            elapsed = memory_elapsed_recall if memory_elapsed_recall is not None else max(0.5, s_prev)
            s_next, d10_next, _ = fsrs_step_dsr(
                stability_days=max(0.5, s_prev),
                difficulty_d10=d10_prev,
                elapsed_days=elapsed,
                grade=2,
                weights=w,
                overdue_difficulty_protection=True,
            )
            d_norm_next = (d10_next - 1.0) / 9.0
            fsrs_ivl = fsrs_next_interval(s_next, effective_retention, decay=decay)
            # Keep hard strictly conservative relative to prior stability & good.
            interval = max(1.0, min(max(interval, s_prev) * 1.25, fsrs_ivl))
            ease = max(1.3, round(min(ease - 0.08, _difficulty_norm_to_ease(d_norm_next)), 4))
        if lucky_guess_clamped:
            s_next = min(s_next, max(1.0, s_prev if review_count > 0 else float(w[1])))
            interval = min(interval, 1.0)
        streak = 0
    else:
        # FSRS-6 calibrated stability growth for `good` (grade=3) and `easy` (grade=4).
        next_card_state = "review"
        if review_count <= 0 or prev_card_state == "new":
            s_next = max(0.1, float(w[2] if grade == 3 else w[3]))
            d0 = min(10.0, max(1.0, w[4] - math.exp(w[5] * (grade - 1.0)) + 1.0))
            d_norm_next = (d0 - 1.0) / 9.0
            interval = max(2.0 if grade == 3 else 3.5, fsrs_next_interval(s_next, effective_retention, decay=decay))
            if grade == 4:
                interval = max(interval, fsrs_next_interval(w[2], effective_retention, decay=decay) * 1.35)
                ease = min(3.0, round(ease + 0.15, 4))
            else:
                ease = min(3.0, round(ease + 0.05 * (2.5 - ease), 4))
        else:
            elapsed = memory_elapsed_recall if memory_elapsed_recall is not None else s_prev
            s_next, d10_next, _ = fsrs_step_dsr(
                stability_days=max(0.5, s_prev),
                difficulty_d10=d10_prev,
                elapsed_days=elapsed,
                grade=grade,
                weights=w,
                overdue_difficulty_protection=True,
            )
            d_norm_next = (d10_next - 1.0) / 9.0
            # WP-10: Keep online stability transition 100% mathematically identical to
            # `fsrs_step_specimen_memory` and the local FSRS-6 optimizer (no ad-hoc
            # un-fitted multipliers). `desired_retention` and `pre_exam_cap` scale
            # ONLY display `interval`/`due_at` while preserving pure `s_next`.
            fsrs_ivl = fsrs_next_interval(s_next, effective_retention, decay=decay)
            interval = max(1.0, fsrs_ivl)
            # Mean reversion toward 2.5 escapes SM-2 Ease Hell
            target_ease = _difficulty_norm_to_ease(d_norm_next)
            ease = min(3.0, round(max(ease + 0.04 * (2.5 - ease), target_ease * 0.35 + ease * 0.65), 4))
            if grade == 4:
                ease = min(3.0, round(ease + 0.12, 4))
        streak += 1

    # Exam-Deadline Hard Cutoff: caps ONLY display `interval`/`due_at` — NEVER amputates `stability`!
    exam_capped = False
    if days_to_exam is not None and 2 <= days_to_exam <= 180 and effective_rating != "again":
        pre_exam_cap = float(max(1, days_to_exam - 1))
        if (is_mistake or effective_rating != "easy") and interval > pre_exam_cap:
            interval = pre_exam_cap
            exam_capped = True

    interval = min(365.0, round(interval, 3))
    stability_out = round(max(0.1, min(3650.0, float(s_next))), 4)
    difficulty_out = _norm_to_d10(d_norm_next)
    return {
        "interval_days": interval,
        "ease": ease,
        "stability": stability_out,
        "difficulty": difficulty_out,
        "card_state": next_card_state,
        "streak": streak,
        "lapses": lapses,
        "due_at": now + interval * DAY,
        "last_review_at": now,
        "review_count": review_count + 1,
        "version": int(state.get("version", 0)) + 1,
        "effective_retention": effective_retention,
        "exam_capped": exam_capped,
        "lucky_guess_clamped": lucky_guess_clamped,
        "effective_anchor_at": None,
        "last_explicit_stability": stability_out,
        "consecutive_implicit_count": 0,
    }
