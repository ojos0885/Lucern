"""Scoped, Write-Only Browser Clipper Token Store (`dt_clip_...`) (R91 · RT-03).

Security invariants:
- Tokens are strictly scoped to `clipper_write_only` and accepted ONLY by
  `POST /api/clipper/ingest`. They NEVER grant read access, settings/MCP admin,
  or access to any other API route.
- Only SHA-256 digests are persisted on disk (`clipper_tokens.json`); plaintext
  tokens are returned exactly once at mint time.
- Token verification uses constant-time `hmac.compare_digest`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import re
from pathlib import Path
import secrets
import threading
from typing import Any
from uuid import uuid4

from deeptutor.runtime.home import get_runtime_data_root
from deeptutor.utils.secret_files import write_private_text
from deeptutor.utils.vault_fields import credential_file_lock

CLIPPER_TOKEN_PREFIX = "dt_clip_"
_LOCK = threading.Lock()


@dataclass(frozen=True, slots=True)
class ClipperTokenRecord:
    token_id: str
    label: str
    created_at: str
    last_used_at: str
    scope: str = "clipper_write_only"


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def clipper_tokens_store_path() -> Path:
    override = os.environ.get("DEEPTUTOR_CLIPPER_TOKEN_STORE", "").strip()
    if override:
        return Path(override)
    return get_runtime_data_root() / "system" / "auth" / "clipper_tokens.json"


class ClipperTokenStoreError(RuntimeError):
    """The existing token store cannot safely be interpreted or replaced."""


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ClipperTokenStoreError("Duplicate fields in clipper token store")
    return row


def _reject_constant(_: str) -> None:
    raise ClipperTokenStoreError("Invalid JSON constant in clipper token store")


def _load_unlocked(path: Path) -> list[dict[str, Any]]:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        try:
            path.lstat()
        except FileNotFoundError:
            return []
        raise
    try:
        data = json.loads(raw, object_pairs_hook=_unique_fields, parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        raise ClipperTokenStoreError("Cannot decode clipper token store") from exc
    if not isinstance(data, list):
        raise ClipperTokenStoreError("Invalid clipper token store")
    seen_ids: set[str] = set()
    seen_hashes: set[str] = set()
    for row in data:
        if not isinstance(row, dict):
            raise ClipperTokenStoreError("Invalid clipper token record")
        tid = row.get("token_id")
        digest = row.get("token_hash")
        if (
            not isinstance(tid, str) or not tid.strip() or tid != tid.strip() or tid in seen_ids
            or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest)
            or digest.lower() in seen_hashes
            or row.get("scope", "clipper_write_only") != "clipper_write_only"
            or any(row.get(key) is not None and not isinstance(row[key], str)
                   for key in ("label", "created_at", "last_used_at", "revoked_at"))
        ):
            raise ClipperTokenStoreError("Invalid or duplicate clipper token record")
        seen_ids.add(tid)
        seen_hashes.add(digest.lower())
        # Legacy rows omitted optional metadata. Preserve extensions and revocations.
        row["token_hash"] = digest.lower()
        row["scope"] = "clipper_write_only"
        row["label"] = row.get("label") or "Browser Clipper"
        row["created_at"] = row.get("created_at") or ""
        row["last_used_at"] = row.get("last_used_at") or ""
    return data


def _save_unlocked(path: Path, records: list[dict[str, Any]]) -> None:
    write_private_text(path, json.dumps(records, indent=2, ensure_ascii=False, allow_nan=False))


def mint_clipper_token(label: str = "Chrome / Edge Clipper") -> dict[str, Any]:
    """Mint a new revocable `dt_clip_...` write-only token (plaintext returned once)."""
    token_id = f"clip_{uuid4().hex[:12]}"
    plaintext = f"{CLIPPER_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    now = _utc_iso()
    clean_label = " ".join(str(label or "Browser Clipper").split())[:80] or "Browser Clipper"
    path = clipper_tokens_store_path()
    with _LOCK, credential_file_lock(path):
        records = _load_unlocked(path)
        records.append(
            {
                "token_id": token_id,
                "label": clean_label,
                "token_hash": _sha256_hex(plaintext),
                "scope": "clipper_write_only",
                "created_at": now,
                "last_used_at": "",
                "revoked_at": None,
            }
        )
        _save_unlocked(path, records)
    return {
        "token_id": token_id,
        "label": clean_label,
        "token": plaintext,
        "scope": "clipper_write_only",
        "created_at": now,
    }


def list_clipper_tokens() -> list[dict[str, Any]]:
    """Return active (non-revoked) token metadata without exposing digests or plaintext."""
    path = clipper_tokens_store_path()
    with _LOCK, credential_file_lock(path):
        records = _load_unlocked(path)
    return [
        {
            "token_id": r["token_id"],
            "label": r["label"],
            "scope": r["scope"],
            "created_at": r["created_at"],
            "last_used_at": r["last_used_at"],
        }
        for r in records
        if not r.get("revoked_at")
    ]


def verify_clipper_token(raw_token: str) -> ClipperTokenRecord | None:
    """Verify a `dt_clip_...` bearer token in constant time."""
    token = str(raw_token or "").strip()
    if not token.startswith(CLIPPER_TOKEN_PREFIX) or len(token) < len(CLIPPER_TOKEN_PREFIX) + 16:
        return None
    digest = _sha256_hex(token)
    matched: ClipperTokenRecord | None = None
    path = clipper_tokens_store_path()
    with _LOCK, credential_file_lock(path):
        records = _load_unlocked(path)
        changed = False
        for r in records:
            if r.get("revoked_at"):
                continue
            if hmac.compare_digest(str(r["token_hash"]), digest):
                now = _utc_iso()
                r["last_used_at"] = now
                changed = True
                matched = ClipperTokenRecord(
                    token_id=str(r["token_id"]),
                    label=str(r["label"]),
                    created_at=str(r["created_at"]),
                    last_used_at=now,
                    scope="clipper_write_only",
                )
                break
        if changed:
            _save_unlocked(path, records)
    return matched


def revoke_clipper_token(token_id: str) -> bool:
    """Permanently revoke one clipper token by id."""
    tid = str(token_id or "").strip()
    if not tid:
        return False
    path = clipper_tokens_store_path()
    with _LOCK, credential_file_lock(path):
        records = _load_unlocked(path)
        for r in records:
            if r["token_id"] == tid and not r.get("revoked_at"):
                r["revoked_at"] = _utc_iso()
                _save_unlocked(path, records)
                return True
    return False
