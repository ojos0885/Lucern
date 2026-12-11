"""Lightweight External Due-Review Reminders (Bark / Feishu / WeCom / ServerChan) (R76 · Batch 3.3).

Privacy-by-construction:
- Outgoing notifications contain ONLY due card count, estimated review minutes,
  and an optional local/Pocket hint URL — NEVER question content, subjects, or notes.
- Enforces strict HTTPS + non-private-IP SSRF checks on webhook URLs.
- Deduplicates reminders per (local_date, slot) so a user is never spammed.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
import time
from typing import Any, Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from deeptutor.services.path_service import get_path_service
from deeptutor.utils.pinned_http import routed_public_client
from deeptutor.utils.secret_files import checked_private_path, write_private_text
from deeptutor.utils.secrets_vault import PREFIX, REDACTED, get_vault
from deeptutor.utils.vault_fields import CredentialWrite, credential_file_lock

logger = logging.getLogger(__name__)

ReminderChannel = Literal["bark", "feishu", "wecom", "serverchan"]
ALLOWED_CHANNELS: frozenset[str] = frozenset({"bark", "feishu", "wecom", "serverchan"})
WEBHOOK_MASK = "***configured***"
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def default_reminder_config_path() -> Path:
    settings_dir = get_path_service().get_settings_dir()
    settings_dir.mkdir(parents=True, exist_ok=True)
    return settings_dir / "due_reminders.json"


def _default_raw_config() -> dict[str, Any]:
    return {
        "enabled": False,
        "channel": "bark",
        "webhook_url": "",
        "schedule_times": ["08:30", "21:00"],
        "timezone": "Asia/Shanghai",
        "min_due_count": 1,
        "language": "zh",
        "pocket_hint_url": "",
        "last_sent_at": None,
        "last_sent_slot": "",
        "last_status": "",
    }


def validate_webhook_url(raw_url: str) -> str:
    """Require strict HTTPS and reject loopback/private/link-local/DNS-rebound SSRF targets."""
    from deeptutor.utils.net_guard import validate_outbound_url

    return validate_outbound_url(
        raw_url,
        allowed_schemes=("https",),
        allow_private=False,
        resolve_dns=True,
        context="Reminder webhook URL",
    )


def _mask_webhook(url: str) -> str:
    clean = (url or "").strip()
    if not clean:
        return ""
    parsed = urlparse(clean)
    if not parsed.hostname:
        return WEBHOOK_MASK
    return f"{parsed.scheme}://{parsed.hostname}/***"


def _normalize_times(times: list[str] | Any) -> list[str]:
    if not isinstance(times, list):
        return ["08:30", "21:00"]
    valid = []
    for item in times:
        s = str(item or "").strip()
        if _TIME_RE.match(s) and s not in valid:
            valid.append(s)
    return valid[:6] or ["08:30", "21:00"]


def _stored_reminder(target: Path) -> dict[str, Any]:
    try:
        saved = json.loads(checked_private_path(target).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(saved, dict):
        raise ValueError("Invalid reminder settings")
    return saved


def load_reminder_config_raw(*, config_path: Path | None = None) -> dict[str, Any]:
    target = checked_private_path(config_path or default_reminder_config_path())
    cfg = _default_raw_config()
    if not target.exists():
        return cfg
    with credential_file_lock(target):
        try:
            disk = _stored_reminder(target)
        except (ValueError, UnicodeError):
            return cfg
        cfg.update(disk)
        stored = str(disk.get("webhook_url") or "")
        vault = get_vault()
        text = vault.read_field(stored, aad_scope="due_reminders", file="due_reminders", field="webhook_url")
        cfg["webhook_url"] = text
        if stored and not text:
            cfg["last_status"] = "credential_reentry_required"
        if text and not stored.startswith(PREFIX):
            _save_raw_config({"webhook_url": text}, config_path=target)
    return cfg


def _save_raw_config(changes: dict[str, Any], *, config_path: Path | None = None) -> None:
    target = config_path or default_reminder_config_path()
    with credential_file_lock(target):
        disk = _stored_reminder(target)
        tx = CredentialWrite()
        updated = {**disk, **changes}
        if "webhook_url" in changes:
            updated["webhook_url"] = tx.seal_field(
                changes["webhook_url"], previous=disk.get("webhook_url", ""), supplied=True,
                aad_scope="due_reminders", file="due_reminders", field="webhook_url", clear=True,
            )
        with tx.publish_guard():
            write_private_text(target, json.dumps(updated, ensure_ascii=False, indent=2) + "\n")
        if "webhook_url" in changes:
            tx.vault.registry.discard("due_reminders", "webhook_url")


def load_reminder_config_public(*, config_path: Path | None = None) -> dict[str, Any]:
    raw = load_reminder_config_raw(config_path=config_path)
    raw_url = str(raw.get("webhook_url") or "").strip()
    return {
        "enabled": bool(raw.get("enabled", False)),
        "channel": str(raw.get("channel") or "bark"),
        "webhook_url": _mask_webhook(raw_url) if raw_url else "",
        "has_webhook": bool(raw_url),
        "schedule_times": _normalize_times(raw.get("schedule_times")),
        "timezone": str(raw.get("timezone") or "Asia/Shanghai"),
        "min_due_count": max(1, int(raw.get("min_due_count") or 1)),
        "language": "zh" if str(raw.get("language") or "zh").lower().startswith("zh") else "en",
        "pocket_hint_url": str(raw.get("pocket_hint_url") or ""),
        "last_sent_at": raw.get("last_sent_at"),
        "last_sent_slot": str(raw.get("last_sent_slot") or ""),
        "last_status": str(raw.get("last_status") or ""),
    }


def save_reminder_config(
    patch: dict[str, Any],
    *,
    config_path: Path | None = None,
) -> dict[str, Any]:
    raw = {}
    if "enabled" in patch:
        raw["enabled"] = bool(patch["enabled"])
    if "channel" in patch:
        ch = str(patch["channel"] or "").strip().lower()
        if ch not in ALLOWED_CHANNELS:
            raise ValueError(f"Unsupported reminder channel: {ch!r}")
        raw["channel"] = ch
    if patch.get("clear_webhook") is True:
        raw["webhook_url"] = ""
    elif "webhook_url" in patch:
        url_val = str(patch["webhook_url"] or "").strip()
        if url_val and not url_val.endswith("/***") and url_val not in {WEBHOOK_MASK, REDACTED}:
            raw["webhook_url"] = validate_webhook_url(url_val)
    if "schedule_times" in patch:
        raw["schedule_times"] = _normalize_times(patch["schedule_times"])
    if "timezone" in patch:
        tz = str(patch["timezone"] or "Asia/Shanghai").strip()[:64]
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Invalid timezone: {tz!r}") from exc
        raw["timezone"] = tz
    if "min_due_count" in patch:
        raw["min_due_count"] = max(1, min(500, int(patch["min_due_count"] or 1)))
    if "language" in patch:
        raw["language"] = "zh" if str(patch["language"]).lower().startswith("zh") else "en"
    if "pocket_hint_url" in patch:
        raw["pocket_hint_url"] = str(patch["pocket_hint_url"] or "").strip()[:240]
    _save_raw_config(raw, config_path=config_path)
    return load_reminder_config_public(config_path=config_path)


def count_due_cards(db_path: Path, *, timezone_name: str = "Asia/Shanghai") -> int:
    from .storage import PracticeStore, initialize_practice

    if not db_path.exists():
        return 0
    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        has_ne = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_ne:
            return 0
        initialize_practice(conn)
    return len(pstore.queue(timezone_name or "UTC", limit=500, due_only=True))


def build_reminder_payload(
    channel: str,
    due_count: int,
    *,
    zh: bool = True,
    pocket_hint_url: str = "",
) -> dict[str, Any]:
    """Build strictly privacy-safe notification payload (only counts & est minutes)."""
    est_minutes = max(1, min(60, (max(1, due_count) + 2) // 3))
    title = "Lucern 复习提醒" if zh else "Lucern Review Reminder"
    if due_count > 0:
        body = (
            f"今日待复习 {due_count} 张卡片（预计约 {est_minutes} 分钟），趁碎片时间保持记忆曲线。"
            if zh
            else f"{due_count} cards due today (~{est_minutes} min). Keep your FSRS memory curve fresh."
        )
    else:
        body = (
            "Lucern 到期提醒测试成功！当有待复习卡片时，系统将在设定时段准时提醒你。"
            if zh
            else "Lucern due-reminder test succeeded! You'll be notified at your scheduled times when cards are due."
        )
    clean_link = (pocket_hint_url or "").strip()
    if clean_link:
        body_with_link = f"{body}\n{clean_link}"
    else:
        body_with_link = body

    if channel == "bark":
        payload: dict[str, Any] = {"title": title, "body": body, "group": "Lucern"}
        if clean_link:
            payload["url"] = clean_link
        return payload
    if channel == "feishu":
        return {"msg_type": "text", "content": {"text": f"{title}\n{body_with_link}"}}
    if channel == "wecom":
        return {"msgtype": "text", "text": {"content": f"{title}\n{body_with_link}"}}
    if channel == "serverchan":
        return {"title": title, "desp": body_with_link}
    raise ValueError(f"Unsupported reminder channel: {channel!r}")


def _current_slot_key(cfg: dict[str, Any], now_ts: float) -> str:
    try:
        tz = ZoneInfo(str(cfg.get("timezone") or "Asia/Shanghai"))
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo("UTC")
    dt = datetime.fromtimestamp(now_ts, tz=tz)
    return dt.strftime("%Y-%m-%d %H:%M")


def matching_due_slot(
    cfg: dict[str, Any],
    now_ts: float,
    *,
    window_minutes: int = 15,
) -> str | None:
    """Return ``YYYY-MM-DD HH:MM`` if ``now_ts`` falls within ``[slot, slot + window)`` for a configured time.

    Uses a bounded forward tolerance window (default 15 minutes) so a 5-minute background
    poll — or waking a laptop slightly after 08:30 — still fires the 08:30 slot exactly once
    and never double-fires because ``last_sent_slot`` records the canonical ``YYYY-MM-DD HH:MM``.
    """
    if not cfg.get("enabled"):
        return None
    times = _normalize_times(cfg.get("schedule_times"))
    try:
        tz = ZoneInfo(str(cfg.get("timezone") or "Asia/Shanghai"))
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo("UTC")
    dt = datetime.fromtimestamp(now_ts, tz=tz)
    now_minutes = dt.hour * 60 + dt.minute
    local_date = dt.strftime("%Y-%m-%d")
    win = max(1, min(60, int(window_minutes or 15)))
    for hhmm in times:
        h_str, m_str = hhmm.split(":", 1)
        slot_minutes = int(h_str) * 60 + int(m_str)
        delta = now_minutes - slot_minutes
        if 0 <= delta < win:
            slot_key = f"{local_date} {hhmm}"
            if cfg.get("last_sent_slot") != slot_key:
                return slot_key
    return None


async def dispatch_due_reminder(
    db_path: Path,
    *,
    force: bool = False,
    dry_run: bool = False,
    override: dict[str, Any] | None = None,
    config_path: Path | None = None,
    now: float | None = None,
    slot_override: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Check due cards and dispatch a privacy-strict webhook reminder when eligible."""
    cfg = load_reminder_config_raw(config_path=config_path)
    if override:
        if override.get("channel") in ALLOWED_CHANNELS:
            cfg["channel"] = str(override["channel"])
        if override.get("webhook_url") and not str(override["webhook_url"]).endswith("/***"):
            cfg["webhook_url"] = validate_webhook_url(str(override["webhook_url"]))
        if override.get("language"):
            cfg["language"] = "zh" if str(override["language"]).lower().startswith("zh") else "en"
        if "pocket_hint_url" in override and override["pocket_hint_url"] is not None:
            cfg["pocket_hint_url"] = str(override["pocket_hint_url"]).strip()

    now_ts = float(now) if now is not None else time.time()
    channel = str(cfg.get("channel") or "bark")
    tz_name = str(cfg.get("timezone") or "Asia/Shanghai")
    zh = str(cfg.get("language") or "zh").lower().startswith("zh")
    due_count = count_due_cards(db_path, timezone_name=tz_name)
    min_due = max(1, int(cfg.get("min_due_count") or 1))
    slot_key = (slot_override or "").strip() or _current_slot_key(cfg, now_ts)

    if not force:
        if not cfg.get("enabled"):
            return {"sent": False, "reason": "disabled", "due_count": due_count}
        if due_count < min_due:
            return {"sent": False, "reason": "below_threshold", "due_count": due_count}
        if cfg.get("last_sent_slot") == slot_key:
            return {"sent": False, "reason": "already_sent_in_slot", "due_count": due_count}

    payload = build_reminder_payload(
        channel,
        due_count,
        zh=zh,
        pocket_hint_url=str(cfg.get("pocket_hint_url") or ""),
    )

    if dry_run:
        return {
            "sent": False,
            "dry_run": True,
            "channel": channel,
            "due_count": due_count,
            "payload": payload,
        }

    webhook_url = validate_webhook_url(str(cfg.get("webhook_url") or ""))
    async with routed_public_client(timeout=10.0, transport=transport) as client:
        if channel == "serverchan":
            resp = await client.post(webhook_url, data=payload)
        else:
            resp = await client.post(webhook_url, json=payload)

    ok = 200 <= resp.status_code < 300
    if not override:
        fields = {"last_sent_at": now_ts, "last_status": "ok" if ok else f"http_{resp.status_code}"}
        if not force:
            fields["last_sent_slot"] = slot_key
        _save_raw_config(fields, config_path=config_path)

    return {
        "sent": ok,
        "channel": channel,
        "due_count": due_count,
        "http_status": resp.status_code,
        "payload": payload,
    }


def _ics_escape(value: str) -> str:
    return (
        str(value or "")
        .replace("\\", "\\\\")
        .replace(";", r"\;")
        .replace(",", r"\,")
        .replace("\r\n", r"\n")
        .replace("\n", r"\n")
    )


def build_reminder_ics(cfg: dict[str, Any] | None = None, *, now: float | None = None) -> str:
    """Build a standards-compliant RFC 5545 `.ics` recurring calendar reminder file.

    Works on iOS Calendar, Android/Google Calendar, macOS, and Windows even when the
    learner's desktop laptop is powered off. Strictly zero PII, zero question text,
    and zero webhook credentials.
    """
    raw = cfg if isinstance(cfg, dict) else load_reminder_config_raw()
    times = _normalize_times(raw.get("schedule_times"))
    tz_name = str(raw.get("timezone") or "Asia/Shanghai").strip() or "Asia/Shanghai"
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        tz_name = "UTC"
        tz = ZoneInfo("UTC")

    zh = str(raw.get("language") or "zh").lower().startswith("zh")
    pocket_hint = str(raw.get("pocket_hint_url") or "").strip()
    now_ts = float(now) if now is not None else time.time()
    dt_local = datetime.fromtimestamp(now_ts, tz=tz)
    dt_stamp = datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    date_ymd = dt_local.strftime("%Y%m%d")

    cal_name = "Lucern 每日复习提醒" if zh else "Lucern Daily Review Reminder"
    summary = "Lucern 5 分钟复习" if zh else "Lucern 5-Min Review"
    desc = (
        "打开 Lucern 或 Lucern Pocket 完成今日 5 张卡片复习，保持 FSRS 记忆节奏。"
        if zh
        else "Open Lucern or Lucern Pocket to complete today's 5-card review and keep your FSRS rhythm."
    )
    if pocket_hint and pocket_hint.startswith(("https://", "http://")):
        desc = f"{desc}\n{pocket_hint}"

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Lucern//Daily Review Reminder//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_ics_escape(cal_name)}",
        f"X-WR-TIMEZONE:{_ics_escape(tz_name)}",
    ]

    for idx, hhmm in enumerate(times, start=1):
        hh, mm = hhmm.split(":", 1)
        dtstart = f"{date_ymd}T{hh}{mm}00"
        uid = f"lucern-review-slot-{idx}-{hh}{mm}@lucern.local"
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{dt_stamp}",
                f"DTSTART;TZID={_ics_escape(tz_name)}:{dtstart}",
                "DURATION:PT10M",
                "RRULE:FREQ=DAILY",
                f"SUMMARY:{_ics_escape(summary)}",
                f"DESCRIPTION:{_ics_escape(desc)}",
            ]
        )
        if pocket_hint and pocket_hint.startswith(("https://", "http://")):
            lines.append(f"URL:{pocket_hint}")
        lines.extend(
            [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                "TRIGGER:PT0M",
                f"DESCRIPTION:{_ics_escape(summary)}",
                "END:VALARM",
                "END:VEVENT",
            ]
        )

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
