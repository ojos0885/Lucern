"""Scoped, revocable LAN companion device pairing for single-user local mode.

When DeepTutor runs on a personal computer with ``AUTH_ENABLED=false``, opening
the server to a local Wi-Fi network (for example, to use an iPad for reading or
handwriting) must never expose unauthenticated host-admin endpoints to every
device on the same dorm or coffee-shop network.

Flow:
1. Only the local desktop user (loopback) can create a short-lived, single-use
   pairing session yielding a high-entropy ``pairing_code`` + 6-digit ``pin``.
2. The iPad/companion calls ``POST /api/lan-pairing/claim`` with those values
   (rate-limited to 5 attempts before the session burns) and receives a
   revocable ``dt_lan_<token>`` credential.
3. Only the SHA-256 hash of the token is stored on disk; the plaintext token is
   returned once at claim time.
4. Paired companion tokens allow learning/reading/chat/sync access over LAN
   while remaining permanently blocked from host-execution and security-config
   endpoints (MCP stdio, provider endpoints, plugins, skills, pairing admin).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import json
import os
import re
from pathlib import Path
import secrets
import threading
from typing import Any, Literal
from uuid import uuid4

from deeptutor.runtime.home import get_runtime_data_root
from deeptutor.utils.secret_files import write_private_text
from deeptutor.utils.secrets_vault import LIVE_SECRETS

DEVICE_TOKEN_PREFIX = "dt_lan_"
DEFAULT_SESSION_TTL_SECONDS = 300
MIN_SESSION_TTL_SECONDS = 60
MAX_SESSION_TTL_SECONDS = 600
MAX_ACTIVE_SESSIONS = 10
MAX_PIN_ATTEMPTS = 5
CLAIM_IP_WINDOW_SECONDS = 60
CLAIM_IP_MAX_FAILURES = 20
DEFAULT_FAMILY_PROXY_REQ_LIMIT = 120
DEFAULT_FAMILY_PROXY_TOKEN_LIMIT = 200_000
DEFAULT_FAMILY_PROXY_EXPIRES_HOURS = 720
_LAST_SEEN_FLUSH_INTERVAL_SECONDS = 60

_STORE_LOCK = threading.Lock()
_SESSIONS: dict[str, dict[str, Any]] = {}
_LAST_SEEN_WRITTEN: dict[str, float] = {}
_CLAIM_IP_FAILURES: dict[str, list[float]] = {}

LanScope = Literal["companion", "family_proxy"]


class PairingRateLimitedError(RuntimeError):
    """Raised when a remote peer exceeds failed LAN pairing claim attempts."""


class PairingScopeError(PermissionError):
    """Raised when a pairing session scope is not permitted on this listener."""


@dataclass(frozen=True, slots=True)
class LanCompanionDevice:
    device_id: str
    device_name: str
    created_at: str
    last_seen_at: str
    scope: LanScope = "companion"
    allowed_models: tuple[str, ...] = ()
    daily_req_limit: int = 0
    daily_token_limit: int = 0
    expires_at: str | None = None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_today_str(now: datetime | None = None) -> str:
    return (now or _utc_now()).strftime("%Y-%m-%d")


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _normalize_scope(value: Any) -> LanScope:
    return "family_proxy" if str(value or "").strip() == "family_proxy" else "companion"


def _normalize_allowed_models(values: list[str] | tuple[str, ...] | None) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values or ():
        model = str(raw or "").strip()[:160]
        if not model or model in seen:
            continue
        seen.add(model)
        cleaned.append(model)
        if len(cleaned) >= 64:
            break
    return cleaned


def lan_devices_store_path() -> Path:
    override = os.environ.get("DEEPTUTOR_LAN_PAIRING_STORE", "").strip()
    if override:
        return Path(override)
    return get_runtime_data_root() / "system" / "auth" / "lan_companion_devices.json"


class PairingStoreError(OSError):
    """The device list cannot safely participate in a read-modify-write."""


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise PairingStoreError("Duplicate device field")
    return result


def _load_devices_unlocked() -> list[dict[str, Any]]:
    path = lan_devices_store_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        try:
            path.lstat()
        except FileNotFoundError:
            return []
        raise PairingStoreError("Device list is unavailable") from exc
    except UnicodeError as exc:
        raise PairingStoreError("Invalid device list encoding") from exc
    try:
        data = json.loads(raw, object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError) as exc:
        raise PairingStoreError("Invalid device list JSON") from exc
    if not isinstance(data, list):
        raise PairingStoreError("Invalid device list")
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    hashes: set[str] = set()
    for item in data:
        if not isinstance(item, dict):
            raise PairingStoreError("Invalid device entry")
        device_id = item.get("device_id")
        token_hash = item.get("token_hash")
        scope = item.get("scope", "companion")
        if (
            not isinstance(device_id, str) or not device_id.strip() or device_id in seen
            or not isinstance(token_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", token_hash)
            or token_hash in hashes or scope not in ("companion", "family_proxy")
            or not isinstance(item.get("device_name", ""), str)
            or (scope == "companion" and any(
                k in item for k in ("allowed_models", "daily_req_limit", "daily_token_limit", "expires_at")
            ))
            or any(_parse_iso(item.get(k)) is None for k in ("created_at", "last_seen_at"))
            or (item.get("revoked_at") is not None and _parse_iso(item["revoked_at"]) is None)
        ):
            raise PairingStoreError("Invalid or duplicate device")
        if scope == "family_proxy":
            models = item.get("allowed_models")
            if (
                not isinstance(models, list) or not all(isinstance(m, str) for m in models)
                or models != _normalize_allowed_models(models)
                or _parse_iso(item.get("expires_at")) is None
                or not isinstance(item.get("usage_date"), str)
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", item["usage_date"])
                or _parse_iso(item["usage_date"]) is None
                or any(
                    type(item.get(k)) is not int or item[k] < minimum
                    for k, minimum in (("daily_req_limit", 1), ("daily_token_limit", 1000),
                                       ("daily_req_used", 0), ("daily_token_used", 0))
                )
                or item["daily_req_limit"] > 5000 or item["daily_token_limit"] > 10_000_000
            ):
                raise PairingStoreError("Invalid family proxy policy")
        seen.add(device_id)
        hashes.add(token_hash)
        # Preserve fields outside the current reader's projection on rewrite.
        item.setdefault("scope", "companion")
        item.setdefault("device_name", "Companion Device")
        item.setdefault("revoked_at", None)
        records.append(item)
    return records


def _save_devices_unlocked(records: list[dict[str, Any]]) -> None:
    path = lan_devices_store_path()
    write_private_text(path, json.dumps(records, indent=2, ensure_ascii=False))


def _prune_expired_sessions_unlocked(now: datetime) -> None:
    expired = [
        sid
        for sid, sess in _SESSIONS.items()
        if sess["expires_at"] <= now or sess["failed_attempts"] >= MAX_PIN_ATTEMPTS
    ]
    for sid in expired:
        _SESSIONS.pop(sid, None)


def discover_lan_ipv4_addresses() -> list[str]:
    """Best-effort discovery of non-loopback private IPv4 LAN addresses, physical Wi-Fi first."""
    from deeptutor.services.practice.pocket_server import list_lan_candidates

    found: list[str] = []
    for item in list_lan_candidates():
        raw_ip = str(item.get("ip") or "").strip()
        if not raw_ip:
            continue
        try:
            addr = ipaddress.ip_address(raw_ip)
        except ValueError:
            continue
        if addr.version == 4 and addr.is_private and not addr.is_loopback and not addr.is_link_local:
            text = str(addr)
            if text not in found:
                found.append(text)
    return found


def create_pairing_session(
    *,
    device_hint: str = "",
    ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
    scope: LanScope = "companion",
    allowed_models: list[str] | tuple[str, ...] | None = None,
    daily_req_limit: int = DEFAULT_FAMILY_PROXY_REQ_LIMIT,
    daily_token_limit: int = DEFAULT_FAMILY_PROXY_TOKEN_LIMIT,
    expires_in_hours: int = DEFAULT_FAMILY_PROXY_EXPIRES_HOURS,
) -> dict[str, Any]:
    """Create a short-lived, single-use pairing session for a LAN companion or family proxy."""
    if scope not in ("companion", "family_proxy"):
        raise ValueError("Unsupported LAN pairing scope")
    ttl = max(MIN_SESSION_TTL_SECONDS, min(int(ttl_seconds), MAX_SESSION_TTL_SECONDS))
    lan_addresses = discover_lan_ipv4_addresses()
    session_id = f"lps_{uuid4().hex[:16]}"
    pairing_code = secrets.token_urlsafe(24)
    pin = f"{secrets.randbelow(1_000_000):06d}"

    clean_models = _normalize_allowed_models(allowed_models)
    clean_req_limit = max(1, min(5000, int(daily_req_limit)))
    clean_token_limit = max(1000, min(10_000_000, int(daily_token_limit)))
    clean_expires_hours = max(1, min(8760, int(expires_in_hours)))
    with _STORE_LOCK:
        now = _utc_now()
        expires_at = now + timedelta(seconds=ttl)
        policy_expires_at = (
            _iso(now + timedelta(hours=clean_expires_hours)) if scope == "family_proxy" else None
        )
        _prune_expired_sessions_unlocked(now)
        while len(_SESSIONS) >= MAX_ACTIVE_SESSIONS:
            oldest_id = min(_SESSIONS, key=lambda key: _SESSIONS[key]["created_at"])
            _SESSIONS.pop(oldest_id, None)
        _SESSIONS[session_id] = {
            "session_id": session_id,
            "pairing_code_hash": _sha256_hex(pairing_code),
            "pin_hash": _sha256_hex(pin),
            "device_hint": str(device_hint or "").strip()[:80],
            "scope": scope,
            "allowed_models": clean_models,
            "daily_req_limit": clean_req_limit,
            "daily_token_limit": clean_token_limit,
            "expires_in_hours": clean_expires_hours,
            "policy_expires_at": policy_expires_at,
            "created_at": now,
            "expires_at": expires_at,
            "failed_attempts": 0,
        }

    result: dict[str, Any] = {
        "session_id": session_id,
        "pairing_code": pairing_code,
        "pin": pin,
        "expires_at": _iso(expires_at),
        "ttl_seconds": ttl,
        "lan_addresses": lan_addresses,
        "scope": scope,
    }
    if scope == "family_proxy":
        result["allowed_models"] = clean_models
        result["daily_req_limit"] = clean_req_limit
        result["daily_token_limit"] = clean_token_limit
        result["policy_expires_at"] = policy_expires_at
    return result


def _record_ip_failure_unlocked(client_ip: str, now_ts: float) -> None:
    if not client_ip:
        return
    cutoff = now_ts - CLAIM_IP_WINDOW_SECONDS
    recent = [ts for ts in _CLAIM_IP_FAILURES.get(client_ip, ()) if ts > cutoff]
    recent.append(now_ts)
    _CLAIM_IP_FAILURES[client_ip] = recent


def _is_ip_rate_limited_unlocked(client_ip: str, now_ts: float) -> bool:
    if not client_ip:
        return False
    cutoff = now_ts - CLAIM_IP_WINDOW_SECONDS
    recent = [ts for ts in _CLAIM_IP_FAILURES.get(client_ip, ()) if ts > cutoff]
    if recent:
        _CLAIM_IP_FAILURES[client_ip] = recent
    else:
        _CLAIM_IP_FAILURES.pop(client_ip, None)
    return len(recent) >= CLAIM_IP_MAX_FAILURES


def claim_pairing_session(
    *,
    pairing_code: str,
    pin: str,
    device_name: str = "",
    client_ip: str = "",
    required_scope: LanScope | None = None,
) -> dict[str, Any] | None:
    """Validate pairing_code + 6-digit PIN and issue a revocable scoped token."""
    raw_code = str(pairing_code or "").strip()
    raw_pin = str(pin or "").strip()
    with _STORE_LOCK:
        now = _utc_now()
        now_ts = now.timestamp()
        if _is_ip_rate_limited_unlocked(client_ip, now_ts):
            raise PairingRateLimitedError("Too many failed LAN pairing attempts; wait 60 seconds.")
        if not raw_code or len(raw_pin) != 6 or not raw_pin.isdigit():
            _record_ip_failure_unlocked(client_ip, now_ts)
            return None

        code_hash = _sha256_hex(raw_code)
        pin_hash = _sha256_hex(raw_pin)
        _prune_expired_sessions_unlocked(now)
        matched_id: str | None = None
        for sid, sess in _SESSIONS.items():
            if secrets.compare_digest(sess["pairing_code_hash"], code_hash):
                matched_id = sid
                break
        if matched_id is None:
            _record_ip_failure_unlocked(client_ip, now_ts)
            return None

        sess = _SESSIONS[matched_id]
        sess_scope = _normalize_scope(sess.get("scope"))
        if required_scope is not None and sess_scope != required_scope:
            _record_ip_failure_unlocked(client_ip, now_ts)
            raise PairingScopeError("Session scope is not permitted on this pairing endpoint")

        if not secrets.compare_digest(sess["pin_hash"], pin_hash):
            sess["failed_attempts"] += 1
            _record_ip_failure_unlocked(client_ip, now_ts)
            if sess["failed_attempts"] >= MAX_PIN_ATTEMPTS:
                _SESSIONS.pop(matched_id, None)
            return None

        records = _load_devices_unlocked()
        # A directory fsync can fail *after* atomic replacement. Never issue
        # another token for an attempt already present in the durable list.
        if any(r["device_id"] == sess.get("pending_device_id") for r in records):
            _SESSIONS.pop(matched_id, None)
            return None

        raw_token = f"{DEVICE_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
        LIVE_SECRETS.register(raw_token)
        device_id = f"lan_{uuid4().hex[:16]}"
        default_name = "Family Proxy Child" if sess_scope == "family_proxy" else "Companion Device"
        clean_name = (str(device_name or "").strip() or sess["device_hint"] or default_name)[:80]
        now_iso = _iso(now)
        record: dict[str, Any] = {
            "device_id": device_id,
            "device_name": clean_name,
            "token_hash": _sha256_hex(raw_token),
            "scope": sess_scope,
            "created_at": now_iso,
            "last_seen_at": now_iso,
            "revoked_at": None,
        }
        policy_expires_at: str | None = None
        if sess_scope == "family_proxy":
            hours = max(1, min(8760, int(sess.get("expires_in_hours") or DEFAULT_FAMILY_PROXY_EXPIRES_HOURS)))
            policy_expires_at = _iso(now + timedelta(hours=hours))
            record["allowed_models"] = list(sess.get("allowed_models") or [])
            record["daily_req_limit"] = int(sess.get("daily_req_limit") or DEFAULT_FAMILY_PROXY_REQ_LIMIT)
            record["daily_token_limit"] = int(
                sess.get("daily_token_limit") or DEFAULT_FAMILY_PROXY_TOKEN_LIMIT
            )
            record["expires_at"] = policy_expires_at
            record["usage_date"] = _utc_today_str(now)
            record["daily_req_used"] = 0
            record["daily_token_used"] = 0

        records.append(record)
        if sess["expires_at"] <= _utc_now():
            _SESSIONS.pop(matched_id, None)
            return None
        sess["pending_device_id"] = device_id
        _save_devices_unlocked(records)
        _SESSIONS.pop(matched_id, None)
        _CLAIM_IP_FAILURES.pop(client_ip, None)

    response_payload: dict[str, Any] = {
        "device_id": device_id,
        "device_name": clean_name,
        "token": raw_token,
        "scope": sess_scope,
        "created_at": now_iso,
    }
    if sess_scope == "family_proxy":
        response_payload["allowed_models"] = record["allowed_models"]
        response_payload["daily_req_limit"] = record["daily_req_limit"]
        response_payload["daily_token_limit"] = record["daily_token_limit"]
        response_payload["expires_at"] = policy_expires_at
    return response_payload


def mint_family_proxy_device_token(
    *,
    device_name: str = "Family Proxy Child",
    allowed_models: list[str] | tuple[str, ...] | None = None,
    daily_req_limit: int = DEFAULT_FAMILY_PROXY_REQ_LIMIT,
    daily_token_limit: int = DEFAULT_FAMILY_PROXY_TOKEN_LIMIT,
    expires_in_hours: int = DEFAULT_FAMILY_PROXY_EXPIRES_HOURS,
) -> dict[str, Any]:
    """Mint a revocable, policy-bounded ``dt_lan_`` token directly for ``setup_shortcode``."""
    now = _utc_now()
    now_iso = _iso(now)
    hours = max(1, min(8760, int(expires_in_hours)))
    policy_expires_at = _iso(now + timedelta(hours=hours))
    clean_models = _normalize_allowed_models(allowed_models)
    clean_req_limit = max(1, min(5000, int(daily_req_limit)))
    clean_token_limit = max(1000, min(10_000_000, int(daily_token_limit)))
    clean_name = (str(device_name or "").strip() or "Family Proxy Child")[:80]

    raw_token = f"{DEVICE_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    LIVE_SECRETS.register(raw_token)
    device_id = f"lan_{uuid4().hex[:16]}"
    record: dict[str, Any] = {
        "device_id": device_id,
        "device_name": clean_name,
        "token_hash": _sha256_hex(raw_token),
        "scope": "family_proxy",
        "created_at": now_iso,
        "last_seen_at": now_iso,
        "revoked_at": None,
        "allowed_models": clean_models,
        "daily_req_limit": clean_req_limit,
        "daily_token_limit": clean_token_limit,
        "expires_at": policy_expires_at,
        "usage_date": _utc_today_str(now),
        "daily_req_used": 0,
        "daily_token_used": 0,
    }
    with _STORE_LOCK:
        records = _load_devices_unlocked()
        records.append(record)
        _save_devices_unlocked(records)

    return {
        "device_id": device_id,
        "device_name": clean_name,
        "token": raw_token,
        "scope": "family_proxy",
        "created_at": now_iso,
        "allowed_models": clean_models,
        "daily_req_limit": clean_req_limit,
        "daily_token_limit": clean_token_limit,
        "expires_at": policy_expires_at,
    }


def _is_record_expired(record: dict[str, Any], now: datetime) -> bool:
    exp = _parse_iso(record.get("expires_at"))
    return exp is not None and exp <= now


def verify_lan_token(raw_token: str) -> LanCompanionDevice | None:
    """Verify a ``dt_lan_...`` companion or family_proxy token in constant time."""
    token = str(raw_token or "").strip()
    if not token.startswith(DEVICE_TOKEN_PREFIX) or len(token) < len(DEVICE_TOKEN_PREFIX) + 16:
        return None
    presented_hash = _sha256_hex(token)
    with _STORE_LOCK:
        records = _load_devices_unlocked()
        now = _utc_now()
        now_ts = now.timestamp()
        matched: dict[str, Any] | None = None
        for record in records:
            if record.get("revoked_at"):
                continue
            if secrets.compare_digest(record["token_hash"], presented_hash):
                matched = record
                break
        if matched is None or _is_record_expired(matched, now):
            return None

        device_id = matched["device_id"]
        last_flushed = _LAST_SEEN_WRITTEN.get(device_id, 0.0)
        if now_ts - last_flushed >= _LAST_SEEN_FLUSH_INTERVAL_SECONDS:
            matched["last_seen_at"] = _iso(now)
            _save_devices_unlocked(records)
            _LAST_SEEN_WRITTEN[device_id] = now_ts

        scope = _normalize_scope(matched.get("scope"))
        return LanCompanionDevice(
            device_id=device_id,
            device_name=matched["device_name"],
            created_at=matched["created_at"],
            last_seen_at=matched["last_seen_at"],
            scope=scope,
            allowed_models=tuple(matched.get("allowed_models") or ()),
            daily_req_limit=int(matched.get("daily_req_limit") or 0),
            daily_token_limit=int(matched.get("daily_token_limit") or 0),
            expires_at=matched.get("expires_at"),
        )


def _quota_snapshot_unlocked(record: dict[str, Any], today: str) -> tuple[dict[str, Any], bool]:
    changed = False
    if record.get("usage_date") != today:
        record["usage_date"] = today
        record["daily_req_used"] = 0
        record["daily_token_used"] = 0
        changed = True
    req_limit = int(record.get("daily_req_limit") or DEFAULT_FAMILY_PROXY_REQ_LIMIT)
    req_used = int(record.get("daily_req_used") or 0)
    tok_limit = int(record.get("daily_token_limit") or DEFAULT_FAMILY_PROXY_TOKEN_LIMIT)
    tok_used = int(record.get("daily_token_used") or 0)
    snapshot = {
        "device_id": record["device_id"],
        "daily_req_limit": req_limit,
        "daily_req_used": req_used,
        "daily_req_remaining": max(0, req_limit - req_used),
        "daily_token_limit": tok_limit,
        "daily_token_used": tok_used,
        "daily_token_remaining": max(0, tok_limit - tok_used),
        "expires_at": record.get("expires_at"),
        "allowed_models": list(record.get("allowed_models") or ()),
    }
    return snapshot, changed


def get_family_proxy_quota(device_id: str) -> dict[str, Any] | None:
    """Read current daily quota counters for an active ``family_proxy`` device."""
    target = str(device_id or "").strip()
    if not target:
        return None
    with _STORE_LOCK:
        records = _load_devices_unlocked()
        now = _utc_now()
        today = _utc_today_str(now)
        for record in records:
            if (
                record["device_id"] == target
                and record.get("scope") == "family_proxy"
                and not record.get("revoked_at")
                and not _is_record_expired(record, now)
            ):
                snapshot, changed = _quota_snapshot_unlocked(record, today)
                if changed:
                    _save_devices_unlocked(records)
                return snapshot
    return None


def consume_family_proxy_quota(
    device_id: str,
    *,
    reqs: int = 1,
    tokens: int = 0,
) -> tuple[bool, dict[str, Any] | None]:
    """Atomically check and consume daily request/token quota for a ``family_proxy`` device."""
    target = str(device_id or "").strip()
    if not target:
        return False, None
    req_delta = max(0, int(reqs))
    tok_delta = max(0, int(tokens))

    with _STORE_LOCK:
        records = _load_devices_unlocked()
        now = _utc_now()
        today = _utc_today_str(now)
        matched: dict[str, Any] | None = None
        for record in records:
            if (
                record["device_id"] == target
                and record.get("scope") == "family_proxy"
                and not record.get("revoked_at")
                and not _is_record_expired(record, now)
            ):
                matched = record
                break
        if matched is None:
            return False, None

        snapshot, changed = _quota_snapshot_unlocked(matched, today)
        req_limit = snapshot["daily_req_limit"]
        req_used = snapshot["daily_req_used"]
        tok_limit = snapshot["daily_token_limit"]
        tok_used = snapshot["daily_token_used"]

        if req_delta > 0 and (req_used + req_delta > req_limit or tok_used >= tok_limit):
            if changed:
                _save_devices_unlocked(records)
            return False, snapshot
        if tok_delta > 0 and tok_used + tok_delta > tok_limit:
            if changed:
                _save_devices_unlocked(records)
            return False, snapshot

        matched["daily_req_used"] = req_used + req_delta
        matched["daily_token_used"] = tok_used + tok_delta
        _save_devices_unlocked(records)
        updated, _ = _quota_snapshot_unlocked(matched, today)
        return True, updated


def record_family_proxy_tokens(device_id: str, tokens: int) -> dict[str, Any] | None:
    """Record actual completion/prompt tokens consumed after a ``family_proxy`` response."""
    target = str(device_id or "").strip()
    tok_delta = max(0, int(tokens))
    if not target or tok_delta <= 0:
        return get_family_proxy_quota(target)
    with _STORE_LOCK:
        records = _load_devices_unlocked()
        now = _utc_now()
        today = _utc_today_str(now)
        for record in records:
            if (
                record["device_id"] == target
                and record.get("scope") == "family_proxy"
                and not record.get("revoked_at")
                and not _is_record_expired(record, now)
            ):
                _quota_snapshot_unlocked(record, today)
                record["daily_token_used"] = int(record.get("daily_token_used") or 0) + tok_delta
                _save_devices_unlocked(records)
                snapshot, _ = _quota_snapshot_unlocked(record, today)
                return snapshot
    return None


def has_active_family_proxy_work() -> bool:
    """Return True if any non-expired ``family_proxy`` session or device exists."""
    with _STORE_LOCK:
        now = _utc_now()
        _prune_expired_sessions_unlocked(now)
        if any(_normalize_scope(sess.get("scope")) == "family_proxy" for sess in _SESSIONS.values()):
            return True
        for item in _load_devices_unlocked():
            if (
                _normalize_scope(item.get("scope")) == "family_proxy"
                and not item.get("revoked_at")
                and not _is_record_expired(item, now)
            ):
                return True
    return False


def list_lan_devices() -> list[dict[str, Any]]:
    """List paired LAN devices without exposing credential hashes."""
    with _STORE_LOCK:
        records = _load_devices_unlocked()
        now = _utc_now()
        today = _utc_today_str(now)
    items: list[dict[str, Any]] = []
    for item in records:
        scope = _normalize_scope(item.get("scope"))
        expired = _is_record_expired(item, now)
        entry: dict[str, Any] = {
            "device_id": item["device_id"],
            "device_name": item["device_name"],
            "scope": scope,
            "created_at": item["created_at"],
            "last_seen_at": item["last_seen_at"],
            "revoked_at": item["revoked_at"],
            "active": item["revoked_at"] is None and not expired,
        }
        if scope == "family_proxy":
            snapshot, _ = _quota_snapshot_unlocked(dict(item), today)
            entry["allowed_models"] = snapshot["allowed_models"]
            entry["daily_req_limit"] = snapshot["daily_req_limit"]
            entry["daily_req_used"] = snapshot["daily_req_used"]
            entry["daily_token_limit"] = snapshot["daily_token_limit"]
            entry["daily_token_used"] = snapshot["daily_token_used"]
            entry["expires_at"] = item.get("expires_at")
        items.append(entry)
    return items


def revoke_lan_device(device_id: str) -> bool:
    """Revoke a paired LAN device immediately and stop idle family proxy if needed."""
    target = str(device_id or "").strip()
    if not target:
        return False
    now_iso = _iso(_utc_now())
    revoked_family_proxy = False
    with _STORE_LOCK:
        records = _load_devices_unlocked()
        updated = False
        for item in records:
            if item["device_id"] == target and not item.get("revoked_at"):
                item["revoked_at"] = now_iso
                updated = True
                revoked_family_proxy = _normalize_scope(item.get("scope")) == "family_proxy"
                break
        if updated:
            _save_devices_unlocked(records)
            _LAST_SEEN_WRITTEN.pop(target, None)
    if updated and revoked_family_proxy:
        try:
            from deeptutor.services.practice.family_proxy_server import (
                stop_family_proxy_server_if_idle,
            )

            stop_family_proxy_server_if_idle()
        except Exception:
            pass
    return updated


def reset_pairing_runtime_state() -> None:
    """Clear in-memory pairing sessions (primarily for deterministic tests)."""
    with _STORE_LOCK:
        _SESSIONS.clear()
        _LAST_SEEN_WRITTEN.clear()
        _CLAIM_IP_FAILURES.clear()
