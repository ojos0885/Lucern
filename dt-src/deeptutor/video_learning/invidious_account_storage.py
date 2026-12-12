"""Owner-private persistence for Invidious account authorization.

This module owns filesystem layout, permissions, atomic publication, and the
one-time pending-flow claim.  It deliberately knows nothing about HTTP or the
authorization workflow that consumes the records.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import secrets
import time
from typing import Any

from deeptutor.multi_user.paths import owner_secrets_dir
from deeptutor.utils.secret_box import read_protected_text, write_protected_text
from deeptutor.utils.secret_files import ensure_private_directory
from deeptutor.utils.secrets_vault import SecretUnavailable, WrongDeviceKeyError, get_vault
from deeptutor.utils.vault_fields import credential_file_lock

_SECRETS_SUBDIR = ("private", "video-learning-invidious")


@dataclass(frozen=True, slots=True)
class PendingFlow:
    owner_id: str
    api_base_url: str
    callback_url: str
    expires_at: float



def asset_dir(owner_id: str) -> Path:
    path = owner_secrets_dir(owner_id)
    for part in _SECRETS_SUBDIR:
        path = path / part
        ensure_private_directory(path)
    return path


def account_path(owner_id: str) -> Path:
    return asset_dir(owner_id) / "account.json"


def pending_dir(owner_id: str) -> Path:
    path = asset_dir(owner_id) / "pending"
    return ensure_private_directory(path)


def flow_path(owner_id: str, state: str) -> Path:
    # State never becomes a path segment. Besides avoiding traversal hazards,
    # hashing keeps a filesystem backup from disclosing a still-live callback
    # state to someone who can list filenames but not read owner-private files.
    digest = hashlib.sha256(state.encode("utf-8")).hexdigest()
    return pending_dir(owner_id) / f"{digest}.json"


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(read_protected_text(path, migrate=False, aad_scope="invidious"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def write_private_json(path: Path, payload: dict[str, Any]) -> None:
    write_protected_text(path, json.dumps(payload, ensure_ascii=False, indent=2), aad_scope="invidious")


def pending_flow(path: Path) -> PendingFlow | None:
    payload = read_json(path)
    owner_id = payload.get("owner_id")
    api_base_url = payload.get("api_base_url")
    callback_url = payload.get("callback_url")
    expires_at = payload.get("expires_at")
    if (
        not isinstance(owner_id, str)
        or not owner_id
        or not isinstance(api_base_url, str)
        or not api_base_url
        or not isinstance(callback_url, str)
        or not callback_url
        or not isinstance(expires_at, (int, float))
    ):
        return None
    return PendingFlow(
        owner_id=owner_id,
        api_base_url=api_base_url,
        callback_url=callback_url,
        expires_at=float(expires_at),
    )


def purge_expired(owner_id: str, now: float | None = None) -> None:
    current = time.time() if now is None else now
    for path in pending_dir(owner_id).glob("*.json"):
        flow = pending_flow(path)
        if flow is None or flow.owner_id != owner_id or flow.expires_at <= current:
            path.unlink(missing_ok=True)


def replace_pending_flow(*, state: str, flow: PendingFlow) -> None:
    """Publish one flow after invalidating older flows for the same instance."""
    for path in pending_dir(flow.owner_id).glob("*.json"):
        existing = pending_flow(path)
        if (
            existing is None
            or existing.owner_id != flow.owner_id
            or existing.api_base_url == flow.api_base_url
        ):
            path.unlink(missing_ok=True)
    write_private_json(
        flow_path(flow.owner_id, state),
        {"version": 1, **asdict(flow)},
    )


def consume_pending_flow(owner_id: str, state: str) -> PendingFlow | None:
    if not state:
        return None
    source = flow_path(owner_id, state)
    claim = source.with_name(f".{source.name}.{secrets.token_hex(8)}.claim")
    if not source.exists():
        return None
    # Read and claim under the same lock as the writer. A locked vault leaves the nonce usable.
    with credential_file_lock(source):
        flow = pending_flow(source)
        try:
            source.rename(claim)
        except FileNotFoundError:
            return None
        claim.unlink(missing_ok=True)
    if flow is None or flow.owner_id != owner_id or flow.expires_at <= time.time():
        return None
    return flow


class AccountUnavailable(RuntimeError):
    """The record exists but cannot be safely read or changed."""


@dataclass(frozen=True)
class AccountSnapshot:
    payload: dict[str, Any]
    revision: str


def _snapshot(path: Path) -> AccountSnapshot | None:
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    # Never rewrite a legacy record just to inspect it before a destructive action.
    record = json.loads(read_protected_text(path, migrate=False, aad_scope="invidious"))
    if not isinstance(record, dict) or not record:
        raise AccountUnavailable()
    stamp = path.stat()
    revision = hashlib.sha256(path.read_bytes()).hexdigest()
    return AccountSnapshot(record, f"{stamp.st_ino}:{stamp.st_mtime_ns}:{revision}")


def account_snapshot(owner_id: str) -> AccountSnapshot | None:
    try:
        path = account_path(owner_id)
        with credential_file_lock(path):
            snapshot = _snapshot(path)
        get_vault().registry.discard("invidious", "account")
        return snapshot
    except SecretUnavailable as exc:
        reason = "wrong_device" if isinstance(exc, WrongDeviceKeyError) else "vault_locked"
        get_vault().registry.record("invidious", "account", reason)
        raise AccountUnavailable() from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise AccountUnavailable() from exc


def read_account(owner_id: str) -> dict[str, Any]:
    snapshot = account_snapshot(owner_id)
    return snapshot.payload if snapshot else {}


def write_account(owner_id: str, payload: dict[str, Any]) -> None:
    write_private_json(account_path(owner_id), payload)
    get_vault().registry.discard("invidious", "account")


def forget_account(owner_id: str, *, revision: str) -> bool:
    """Compare and delete under the writer's lock, without holding it over HTTP."""
    try:
        path = account_path(owner_id)
        with credential_file_lock(path):
            current = _snapshot(path)
            if current is None:
                return True
            if current.revision != revision:
                return False
            path.unlink()
            return True
    except (OSError, ValueError, RuntimeError, SecretUnavailable) as exc:
        raise AccountUnavailable() from exc


__all__ = [
    "AccountSnapshot",
    "AccountUnavailable",
    "account_snapshot",
    "PendingFlow",
    "consume_pending_flow",
    "flow_path",
    "forget_account",
    "purge_expired",
    "read_account",
    "read_json",
    "replace_pending_flow",
    "write_account",
    "write_private_json",
]
