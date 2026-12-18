"""Pure-local 0-Token FSRS-6 Anti-Backlog Soft Recovery & Control Engine (Lucern v1.4.0 Boost #7C).

Design invariants:
1. 100% deterministic local computation — **0 LLM tokens**, works completely offline.
2. **Gentle comeback trigger**: activates warm, non-punitive recovery guidance when
   either ``days_since_last_review >= 3`` OR ``overdue_count > 40``.
3. **Strict FSRS-6 integrity**: ``build_gentle_recovery_plan`` and ``nudge_card_interval``
   NEVER mutate caller inputs and NEVER damage a card's underlying FSRS-6 stability ``S``
   or difficulty ``D`` — only scheduled ``due_at`` timestamps are smoothly redistributed.
4. **Pre-exam stop-bleeding & slip guards**: supports pausing new cards while clearing
   overdue debt, plus transparent single-card interval nudges with safety bounds clamping.

Architectural boundary: belongs to practice services and MUST NOT import ``deeptutor.api``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
import math
from typing import Any

from deeptutor.services.practice.scheduler import (
    DAY,
    DEFAULT_DESIRED_RETENTION,
    DEFAULT_NEW_CARDS_PER_DAY,
    _resolve_stability,
    compute_card_retrievability,
    compute_retrievability,
    day_bounds,
    load_study_target,
    save_study_target,
    validate_review_time,
)

STREAK_GAP_TRIGGER_DAYS = 3
OVERDUE_PILEUP_TRIGGER_COUNT = 40
DEFAULT_DAILY_CAP = 15
DEFAULT_SPREAD_DAYS = 5
MIN_DAILY_CAP = 1
MAX_DAILY_CAP = 60
MIN_SPREAD_DAYS = 1
MAX_SPREAD_DAYS = 30
MIN_SAFE_INTERVAL_DAYS = 1.0
MAX_SAFE_INTERVAL_DAYS = 365.0
MAX_NUDGE_SCALE_UP = 3.0
MIN_UPWARD_FLOOR_DAYS = 14.0
MAX_SAFE_DESIRED_RETENTION = 0.90
MIN_SAFE_DESIRED_RETENTION = 0.75


def _clamp_int(value: Any, default: int, low: int, high: int) -> int:
    if isinstance(value, bool):
        parsed = default
    else:
        try:
            parsed = int(value)
        except (TypeError, ValueError, OverflowError):
            parsed = default
    return max(low, min(high, parsed))


def _coerce_optional_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _safe_resolve_stability(stability_raw: Any, interval_raw: Any) -> float:
    """Safely resolve positive finite FSRS-6 stability without crashing on bad card fields."""
    clean_s = _coerce_optional_float(stability_raw)
    clean_ivl = _coerce_optional_float(interval_raw)
    return _resolve_stability(
        {
            "stability": clean_s if (clean_s is not None and clean_s > 0.0) else None,
            "interval_days": clean_ivl if (clean_ivl is not None and clean_ivl > 0.0) else None,
        }
    )


def _extract_stability_value(card: Mapping[str, Any]) -> Any:
    if "stability" in card:
        return card["stability"]
    if "S" in card:
        return card["S"]
    return None


def _extract_difficulty_value(card: Mapping[str, Any]) -> Any:
    if "difficulty" in card:
        return card["difficulty"]
    if "D" in card:
        return card["D"]
    return None


def _extract_card_id(card: Mapping[str, Any], fallback_index: int) -> int | str:
    for key in ("entry_id", "card_id", "id"):
        if key in card and card[key] is not None:
            return card[key]
    return fallback_index


def _estimate_card_retrievability(card: Mapping[str, Any], now_ts: float) -> float:
    """Estimate current FSRS-6 retrievability R in [0, 1] without mutating card state."""
    explicit_r = _coerce_optional_float(card.get("retrievability"))
    if explicit_r is not None:
        return round(max(0.0, min(1.0, explicit_r)), 4)

    stability_raw = _extract_stability_value(card)
    resolved_s = _safe_resolve_stability(stability_raw, card.get("interval_days"))
    clean_ivl = _coerce_optional_float(card.get("interval_days"))
    interval_days = clean_ivl if (clean_ivl is not None and clean_ivl > 0.0) else resolved_s

    last_review = _coerce_optional_float(card.get("last_review_at"))
    effective_anchor = _coerce_optional_float(card.get("effective_anchor_at"))
    review_count_raw = card.get("review_count")
    review_count = (
        _clamp_int(review_count_raw, 1, 0, 1_000_000)
        if review_count_raw is not None and not isinstance(review_count_raw, bool)
        else 1
    )
    if last_review is not None and last_review > 0.0 and review_count > 0:
        state_proxy = {
            "stability": resolved_s,
            "interval_days": interval_days,
            "last_review_at": last_review,
            "effective_anchor_at": effective_anchor if (effective_anchor is not None and effective_anchor > 0.0) else None,
            "review_count": review_count,
        }
        return compute_card_retrievability(state_proxy, now_ts)

    overdue_days = _coerce_optional_float(card.get("overdue_days"))
    due_at = _coerce_optional_float(card.get("due_at"))
    if overdue_days is None and due_at is not None:
        overdue_days = max(0.0, (now_ts - due_at) / DAY)
    if overdue_days is not None:
        elapsed = max(0.0, interval_days + max(0.0, overdue_days))
        return compute_retrievability(elapsed, resolved_s)

    return compute_retrievability(max(1.0, interval_days), resolved_s)


def evaluate_backlog_trigger(
    *,
    days_since_last_review: int | None = None,
    overdue_count: int = 0,
    daily_cap: int = DEFAULT_DAILY_CAP,
    spread_days: int = DEFAULT_SPREAD_DAYS,
) -> dict[str, Any]:
    """Check whether gentle comeback recovery should be suggested (0-Token, non-punitive)."""
    gap_days = (
        _clamp_int(days_since_last_review, 0, 0, 10_000)
        if days_since_last_review is not None
        else 0
    )
    overdue = _clamp_int(overdue_count or 0, 0, 0, 1_000_000)
    cap = _clamp_int(daily_cap, DEFAULT_DAILY_CAP, MIN_DAILY_CAP, MAX_DAILY_CAP)
    spread = _clamp_int(spread_days, DEFAULT_SPREAD_DAYS, MIN_SPREAD_DAYS, MAX_SPREAD_DAYS)

    reasons: list[str] = []
    if gap_days >= STREAK_GAP_TRIGGER_DAYS:
        reasons.append("streak_gap")
    if overdue > OVERDUE_PILEUP_TRIGGER_COUNT:
        reasons.append("overdue_pileup")

    should_trigger = bool(reasons)
    today_cards_count = min(overdue, cap)
    deferred_count = max(0, overdue - today_cards_count)

    if should_trigger:
        if deferred_count > 0:
            message_zh = (
                f"欢迎回来！今日仅为你安排 {today_cards_count} 张最紧迫复习，"
                f"其余 {deferred_count} 张平滑顺延至未来 {spread} 天（不损伤原有记忆稳定度）。"
            )
            message_en = (
                f"Welcome back! Only the {today_cards_count} most urgent reviews are scheduled today; "
                f"the remaining {deferred_count} are smoothly spread across the next {spread} days "
                f"without altering your memory stability."
            )
        elif today_cards_count > 0:
            message_zh = (
                f"欢迎回来！今日仅为你安排 {today_cards_count} 张核心复习，按自己的节奏慢慢找回手感。"
            )
            message_en = (
                f"Welcome back! {today_cards_count} core review(s) are queued today so you can ease back in calmly."
            )
        else:
            message_zh = "欢迎回来！目前暂无积压到期卡，按自己的节奏轻松重新开始即可。"
            message_en = "Welcome back! You have no overdue backlog right now—ease back in at your own pace."
    else:
        message_zh = "当前复习节奏平稳，无需启动护肝归队。"
        message_en = "Your review pace is steady; no backlog recovery is needed."

    return {
        "should_trigger": should_trigger,
        "reasons": reasons,
        "tone": "warm_gentle",
        "days_since_last_review": gap_days if days_since_last_review is not None else None,
        "overdue_count": overdue,
        "recommended_daily_cap": cap,
        "recommended_spread_days": spread,
        "today_target_count": today_cards_count,
        "deferred_count": deferred_count,
        "message_zh": message_zh,
        "message_en": message_en,
        "zero_token": True,
    }


def build_gentle_recovery_plan(
    cards: Sequence[Mapping[str, Any]],
    daily_cap: int = DEFAULT_DAILY_CAP,
    spread_days: int = DEFAULT_SPREAD_DAYS,
    *,
    days_since_last_review: int | None = None,
    now: float | None = None,
    timezone_name: str = "UTC",
) -> dict[str, Any]:
    """Build a soft-restart FSRS-6 recovery schedule without damaging S or D.

    - Selects at most ``daily_cap`` (default 15) highest-forgetting-risk overdue cards for Day 0 (today).
    - Smoothly spreads all remaining overdue cards across Days ``1..spread_days`` (default 5),
      placing higher-risk deferred cards on earlier days with balanced daily counts.
    - Guarantees 100% preservation of original FSRS-6 ``stability`` (S) and ``difficulty`` (D),
      and never mutates the caller's ``cards`` sequence or dicts.
    """
    cap = _clamp_int(daily_cap, DEFAULT_DAILY_CAP, MIN_DAILY_CAP, MAX_DAILY_CAP)
    spread = _clamp_int(spread_days, DEFAULT_SPREAD_DAYS, MIN_SPREAD_DAYS, MAX_SPREAD_DAYS)
    now_ts = validate_review_time(now) if now is not None else datetime.now().timestamp()
    try:
        start_today, end_today = day_bounds(timezone_name or "UTC", now_ts)
    except ValueError:
        start_today, end_today = day_bounds("UTC", now_ts)

    # Anchor planned timestamps cleanly inside each local day (09:00 local)
    today_anchor = start_today + 9 * 3600

    overdue_items: list[tuple[tuple[float, int, float, str], dict[str, Any]]] = []
    untouched_future_cards: list[dict[str, Any]] = []

    for idx, raw_card in enumerate(cards):
        card_copy = dict(raw_card)
        due_at = _coerce_optional_float(card_copy.get("due_at"))
        card_id = _extract_card_id(card_copy, idx)
        retrievability = _estimate_card_retrievability(card_copy, now_ts)
        forgetting_risk = round(1.0 - retrievability, 4)

        if due_at is not None and due_at > end_today:
            untouched_future_cards.append(card_copy)
            continue

        lapses = _clamp_int(card_copy.get("lapses"), 0, 0, 100000)
        original_s = _extract_stability_value(card_copy)
        original_d = _extract_difficulty_value(card_copy)

        planned_entry: dict[str, Any] = {
            **card_copy,
            "card_id": card_id,
            "retrievability": retrievability,
            "forgetting_risk": forgetting_risk,
            "original_due_at": due_at,
            "fsrs_parameters_preserved": True,
        }
        # Preserve exact original S and D values without coercion or loss
        if original_s is not None:
            if "stability" in card_copy:
                planned_entry["stability"] = original_s
            if "S" in card_copy:
                planned_entry["S"] = original_s
        if original_d is not None:
            if "difficulty" in card_copy:
                planned_entry["difficulty"] = original_d
            if "D" in card_copy:
                planned_entry["D"] = original_d

        sort_key = (
            retrievability,  # lowest retrievability == highest forgetting risk first
            -lapses,  # higher lapse history prioritized on tie
            due_at if due_at is not None else now_ts,  # earlier due first
            str(card_id),  # deterministic tie-breaker
        )
        overdue_items.append((sort_key, planned_entry))

    overdue_items.sort(key=lambda pair: pair[0])
    ordered_overdue = [entry for _, entry in overdue_items]
    total_overdue = len(ordered_overdue)

    trigger = evaluate_backlog_trigger(
        days_since_last_review=days_since_last_review,
        overdue_count=total_overdue,
        daily_cap=cap,
        spread_days=spread,
    )

    today_cards: list[dict[str, Any]] = []
    for item in ordered_overdue[:cap]:
        planned_today = dict(item)
        planned_today["day_offset"] = 0
        planned_today["planned_due_at"] = (
            item["original_due_at"] if item["original_due_at"] is not None else today_anchor
        )
        planned_today["due_at"] = planned_today["planned_due_at"]
        today_cards.append(planned_today)

    remaining = ordered_overdue[cap:]
    deferred_schedule: dict[int, list[dict[str, Any]]] = {
        day_offset: [] for day_offset in range(1, spread + 1)
    }

    if remaining:
        base_chunk, remainder = divmod(len(remaining), spread)
        cursor = 0
        for day_offset in range(1, spread + 1):
            bucket_size = base_chunk + (1 if day_offset <= remainder else 0)
            bucket_due_at = today_anchor + day_offset * DAY
            # Keep every card inside its assigned day's 12-hour daytime window [09:00, 21:00)
            step_seconds = min(60.0, (12 * 3600.0) / max(1, bucket_size))
            for offset_in_day, item in enumerate(remaining[cursor : cursor + bucket_size]):
                planned_later = dict(item)
                planned_later["day_offset"] = day_offset
                planned_later["planned_due_at"] = round(bucket_due_at + offset_in_day * step_seconds, 3)
                planned_later["due_at"] = planned_later["planned_due_at"]
                deferred_schedule[day_offset].append(planned_later)
            cursor += bucket_size

    per_day_counts: dict[str, int] = {"day_0": len(today_cards)}
    all_planned_cards: list[dict[str, Any]] = list(today_cards)
    for day_offset in range(1, spread + 1):
        bucket = deferred_schedule[day_offset]
        per_day_counts[f"day_{day_offset}"] = len(bucket)
        all_planned_cards.extend(bucket)

    return {
        "triggered": trigger["should_trigger"],
        "trigger_reasons": trigger["reasons"],
        "tone": "warm_gentle",
        "zero_token": True,
        "fsrs_parameters_preserved": True,
        "daily_cap": cap,
        "spread_days": spread,
        "total_input_cards": len(cards),
        "total_overdue": total_overdue,
        "kept_today": len(today_cards),
        "deferred_count": len(remaining),
        "untouched_future_count": len(untouched_future_cards),
        "today_cards": today_cards,
        "deferred_schedule": deferred_schedule,
        "per_day_counts": per_day_counts,
        "all_planned_cards": all_planned_cards,
        "untouched_future_cards": untouched_future_cards,
        "message_zh": trigger["message_zh"],
        "message_en": trigger["message_en"],
    }


def build_pause_new_cards_config(
    paused: bool,
    *,
    previous_new_cards_per_day: int = DEFAULT_NEW_CARDS_PER_DAY,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
) -> dict[str, Any]:
    """Compute pre-exam stop-bleeding new-card pause state with safe DR clamping."""
    restore_quota = _clamp_int(previous_new_cards_per_day, DEFAULT_NEW_CARDS_PER_DAY, 1, 100)
    raw_dr = _coerce_optional_float(desired_retention)
    safe_dr = round(
        max(
            MIN_SAFE_DESIRED_RETENTION,
            min(MAX_SAFE_DESIRED_RETENTION, raw_dr if raw_dr is not None else DEFAULT_DESIRED_RETENTION),
        ),
        2,
    )
    effective_new = 0 if paused else restore_quota

    if paused:
        notice_zh = (
            f"考前止血已开启：暂停新卡导入（每日新卡设为 0），专注清理到期旧债；"
            f"恢复后将回到每日 {restore_quota} 张新卡。"
        )
        notice_en = (
            f"Pre-exam stop-bleeding active: new cards paused (0/day) so you can focus on due reviews; "
            f"resuming will restore {restore_quota} new cards/day."
        )
    else:
        notice_zh = f"已恢复每日新卡导入（每日 {effective_new} 张新卡）。"
        notice_en = f"New-card intake resumed ({effective_new} new cards/day)."

    return {
        "pause_new_cards": bool(paused),
        "new_cards_per_day": effective_new,
        "restore_new_cards_per_day": restore_quota,
        "desired_retention": safe_dr,
        "notice_zh": notice_zh,
        "notice_en": notice_en,
        "zero_token": True,
    }


def apply_pause_new_cards_preference(
    paused: bool,
    *,
    restore_new_cards_per_day: int = DEFAULT_NEW_CARDS_PER_DAY,
    timezone_name: str = "UTC",
) -> dict[str, Any]:
    """Persist pre-exam new-card pause state via scheduler's study target storage."""
    tz = timezone_name or "UTC"
    current = load_study_target(timezone=tz)
    current_new = _clamp_int(current.get("new_cards_per_day"), 0, 0, 100)
    remembered = current_new if current_new > 0 else restore_new_cards_per_day
    current_dr = _coerce_optional_float(current.get("desired_retention"))
    config = build_pause_new_cards_config(
        paused,
        previous_new_cards_per_day=remembered,
        desired_retention=current_dr if current_dr is not None else DEFAULT_DESIRED_RETENTION,
    )
    save_study_target(
        new_cards_per_day=config["new_cards_per_day"],
        desired_retention=config["desired_retention"],
        timezone=tz,
    )
    return config


def nudge_card_interval(
    card: Mapping[str, Any],
    target_interval_days: float,
    *,
    now: float | None = None,
    min_days: float = MIN_SAFE_INTERVAL_DAYS,
    max_days: float = MAX_SAFE_INTERVAL_DAYS,
    max_scale_up: float = MAX_NUDGE_SCALE_UP,
) -> dict[str, Any]:
    """Transparently adjust a single card's next-review interval with slip-proof safety bounds.

    Safety bounds:
    - Minimum: ``max(1.0, min_days)`` (never <= 0 or negative).
    - Maximum: ``min(365.0, max_days, max(14.0, current_interval * max_scale_up))``
      (prevents accidental multi-year hand-slips while allowing pragmatic pre-exam tweaks).
    - Preserves FSRS-6 ``stability`` (S) and ``difficulty`` (D) 100% untouched.
    """
    if isinstance(target_interval_days, bool):
        raise ValueError("target_interval_days must be a number.")
    try:
        requested = float(target_interval_days)
    except (TypeError, ValueError) as exc:
        raise ValueError("target_interval_days must be a valid number.") from exc
    if math.isnan(requested):
        raise ValueError("target_interval_days cannot be NaN.")

    min_val = _coerce_optional_float(min_days)
    max_val = _coerce_optional_float(max_days)
    scale_val = _coerce_optional_float(max_scale_up)
    if min_val is None or max_val is None or scale_val is None:
        raise ValueError("min_days, max_days, and max_scale_up must be finite numbers.")
    if min_val > max_val:
        raise ValueError("min_days cannot exceed max_days.")

    now_ts = validate_review_time(now) if now is not None else datetime.now().timestamp()

    original_s = _extract_stability_value(card)
    original_d = _extract_difficulty_value(card)
    current_interval = _coerce_optional_float(card.get("interval_days"))
    if current_interval is None or current_interval <= 0:
        current_interval = _safe_resolve_stability(original_s, card.get("interval_days"))
    current_interval = round(max(MIN_SAFE_INTERVAL_DAYS, current_interval), 2)

    safe_min = round(min(MAX_SAFE_INTERVAL_DAYS, max(MIN_SAFE_INTERVAL_DAYS, min_val)), 2)
    abs_max = min(MAX_SAFE_INTERVAL_DAYS, max(safe_min, max_val))
    scale = max(1.0, scale_val)
    relative_cap = max(MIN_UPWARD_FLOOR_DAYS, round(current_interval * scale, 2))
    safe_max = round(max(safe_min, min(abs_max, relative_cap)), 2)

    clamped = False
    clamp_reason: str | None = None
    if requested < safe_min:
        applied = safe_min
        clamped = True
        clamp_reason = "below_safe_min"
    elif requested > safe_max:
        applied = safe_max
        clamped = True
        clamp_reason = "above_safe_max"
    else:
        applied = round(requested, 2)

    new_due_at = now_ts + applied * DAY
    card_id = _extract_card_id(card, 0)

    if clamped:
        note_zh = (
            f"为防极端手滑，已将下次复习间隔安全夹紧至 {applied:g} 天"
            f"（安全区间 {safe_min:g}–{safe_max:g} 天）；卡片原有记忆稳定度与难度保持不变。"
        )
        note_en = (
            f"Clamped next-review interval safely to {applied:g} days "
            f"(safe range {safe_min:g}–{safe_max:g} days) to guard against accidental slips; "
            f"underlying memory stability and difficulty are unchanged."
        )
    else:
        note_zh = (
            f"已将下次复习间隔由 {current_interval:g} 天微调至 {applied:g} 天；"
            f"卡片原有记忆稳定度与难度保持不变。"
        )
        note_en = (
            f"Adjusted next-review interval from {current_interval:g} to {applied:g} days; "
            f"underlying memory stability and difficulty are unchanged."
        )

    return {
        "card_id": card_id,
        "previous_interval_days": current_interval,
        "requested_interval_days": requested if math.isfinite(requested) else (safe_max if requested > 0 else safe_min),
        "applied_interval_days": applied,
        "safe_min_days": safe_min,
        "safe_max_days": safe_max,
        "clamped": clamped,
        "clamp_reason": clamp_reason,
        "new_due_at": new_due_at,
        "stability": original_s,
        "difficulty": original_d,
        "fsrs_parameters_preserved": True,
        "transparency_note_zh": note_zh,
        "transparency_note_en": note_en,
        "zero_token": True,
    }
