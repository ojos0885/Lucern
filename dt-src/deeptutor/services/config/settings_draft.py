"""Unapplied settings, held off the runtime path.

Settings offers two promises — "Save Draft" and "Apply" — and until now they
were the same write: both persisted to the live files and both invalidated the
runtime caches, so the only thing distinguishing them was their labels. Worse,
"Save Draft" only ever wrote the model catalog, while half the settings pages
(memory, starting points, network, attachments, document parsing) keep their
state outside it. Editing one of those, pressing Save Draft and reading
"Draft saved" persisted nothing at all, and navigating away lost the edit.

So a draft is now a real place: one envelope, stored beside the live settings
but read by nothing except this module. Apply is what moves it into the files
the runtime resolves against, and clears it.

    Save Draft  → envelope written, runtime untouched
    Apply       → live files written, envelope cleared

The envelope holds the whole catalog and an opaque payload per settings page
that owns state outside it, keyed by the same string the page registers with.
Payloads are opaque on purpose: the pages that produce them are the only code
that understands them, and inventing a server-side schema for each one would
buy validation at the cost of a second definition to keep in sync.
"""

from __future__ import annotations

from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import threading
from typing import Any

from deeptutor.core.errors import AccessError
from deeptutor.services.path_service import get_path_service
from deeptutor.services.settings.interface_settings import migrate_ui_theme
from deeptutor.utils.secret_files import checked_private_path, write_private_text
from deeptutor.utils.secrets_vault import VaultIntegrityError
from deeptutor.utils.vault_fields import CredentialTree, CredentialWrite, credential_file_lock

from .model_catalog import (
    guard_stored_origins,
    private_catalog_field,
    redact_catalog_secrets,
    restore_catalog_secrets,
)

DRAFT_VERSION = 1


def _empty_draft() -> dict[str, Any]:
    return {"version": DRAFT_VERSION, "updated_at": "", "catalog": None, "extensions": {}}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SettingsDraftService:
    """Read/write the unapplied settings envelope."""

    _instances: dict[str, "SettingsDraftService"] = {}

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        # clear() has no payload. Carry its read precondition in the caller's
        # context, never in a shared "last read" property on the singleton.
        self._observed: ContextVar[bytes | None] = ContextVar("draft_snapshot", default=None)

    @classmethod
    def get_instance(cls, path: Path | None = None) -> "SettingsDraftService":
        resolved = checked_private_path(
            path or get_path_service().get_settings_file("settings_draft")
        )
        key = str(resolved)
        if key not in cls._instances:
            cls._instances[key] = cls(resolved)
        return cls._instances[key]

    def load(self) -> dict[str, Any]:
        try:
            self.path.stat()
        except FileNotFoundError:
            # Preserve the read-only fast path. A concurrent creation will
            # conflict with this missing-file precondition at save/clear.
            self._observed.set(b"")
            return _empty_draft()
        with self._lock, credential_file_lock(self.path):
            draft = self._load_locked()
            self._observed.set(self._revision())
            return draft

    def _revision(self) -> bytes:
        # updated_at has only second resolution. Include the whole protected
        # document, and distinguish missing from an existing empty file.
        try:
            return hashlib.sha256(self.path.read_bytes()).digest()
        except FileNotFoundError:
            return b""

    def _check_snapshot(self) -> None:
        observed = self._observed.get()
        if observed is not None and observed != self._revision():
            raise AccessError(
                409, "Draft changed. Reload live settings and the newer draft before retrying."
            )

    def _read_raw(self):
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return loaded if isinstance(loaded, dict) else None

    def _load_locked(self) -> dict[str, Any]:
        raw = self._read_raw()
        if not raw:
            return _empty_draft()
        tree = CredentialTree("settings_draft", self.path, private_field=private_catalog_field)
        loaded = tree.decode(raw)
        if tree.needs_migration:
            self._write(loaded, previous=raw)
        draft = _empty_draft()
        draft.update({key: loaded.get(key, draft[key]) for key in draft})
        if not isinstance(draft.get("extensions"), dict):
            draft["extensions"] = {}
        return draft

    def _write(self, draft: dict[str, Any], *, previous=None) -> None:
        previous = self._read_raw() if previous is None else previous
        if previous is None:
            raise VaultIntegrityError("The stored settings draft is unreadable")
        tree = CredentialTree("settings_draft", self.path, private_field=private_catalog_field)
        guard_stored_origins(draft.get("catalog"), previous.get("catalog"), "settings_draft")
        tx = CredentialWrite()
        protected = tree.encode(draft, previous, write=tx)
        with tx.publish_guard():
            write_private_text(
                self.path, json.dumps(protected, indent=2, ensure_ascii=False) + "\n"
            )

    def save(self, draft: dict[str, Any]) -> dict[str, Any]:
        with self._lock, credential_file_lock(self.path):
            self._check_snapshot()
            normalized = _empty_draft()
            normalized.update({key: draft.get(key, normalized[key]) for key in normalized})
            if not isinstance(normalized.get("extensions"), dict):
                normalized["extensions"] = {}
            normalized["version"] = DRAFT_VERSION
            normalized["updated_at"] = _now()
            self._write(normalized)
            self._observed.set(None)
            return normalized

    def clear(self) -> None:
        with self._lock, credential_file_lock(self.path):
            self._check_snapshot()
            raw = self._read_raw()
            if raw is None:
                raise VaultIntegrityError("The stored settings draft is unreadable")
            tx = CredentialWrite()
            tree = CredentialTree("settings_draft", self.path, private_field=private_catalog_field)
            if tree.has_credentials(raw):
                tx.require_unlocked()
            with tx.publish_guard():
                self.path.unlink(missing_ok=True)
            self._observed.set(None)

    def has_content(self, draft: dict[str, Any] | None = None) -> bool:
        loaded = draft if draft is not None else self.load()
        return bool(loaded.get("catalog")) or bool(loaded.get("extensions"))


def is_empty_draft(draft: dict[str, Any] | None) -> bool:
    if not draft:
        return True
    return not draft.get("catalog") and not draft.get("extensions")


def redact_draft(draft: dict[str, Any]) -> dict[str, Any]:
    """Return an API-safe envelope.

    Catalog credentials use the catalog's mask/restore protocol. Extension
    payloads round-trip only to their owning authenticated account, including
    parser credentials entered into an unapplied draft. They are never shared
    through the administrator's runtime settings scope.
    """
    safe = deepcopy(draft)
    extensions = safe.get("extensions")
    if isinstance(extensions, dict) and isinstance(extensions.get("ui"), dict):
        extensions["ui"] = migrate_ui_theme(extensions["ui"])
    catalog = safe.get("catalog")
    if isinstance(catalog, dict):
        safe["catalog"] = redact_catalog_secrets(catalog)
    return safe


def merge_draft_secrets(
    proposed: dict[str, Any],
    stored: dict[str, Any],
    live_catalog: dict[str, Any],
) -> dict[str, Any]:
    """Resolve masked credentials in an incoming draft.

    A key typed into a draft and never applied lives only in the draft file, so
    the placeholder that comes back has to resolve against the draft first and
    the live catalog second. Getting that order wrong would quietly replace a
    newly typed key with the old one every time the draft was re-saved.
    """
    merged = deepcopy(proposed)
    catalog = merged.get("catalog")
    if not isinstance(catalog, dict):
        return merged
    stored_catalog = stored.get("catalog")
    if isinstance(stored_catalog, dict):
        catalog = restore_catalog_secrets(catalog, stored_catalog, preserve_empty_mask=True)
    merged["catalog"] = restore_catalog_secrets(catalog, live_catalog)
    return merged


def get_settings_draft_service() -> SettingsDraftService:
    """Drafts belong to the acting user, including personal UI preferences.

    Runtime model visibility may inherit the admin catalog; an unapplied draft
    must never inherit that scope or expose another user's pending credentials.
    """
    return SettingsDraftService.get_instance(get_path_service().get_settings_file("settings_draft"))


__all__ = [
    "SettingsDraftService",
    "get_settings_draft_service",
    "is_empty_draft",
    "merge_draft_secrets",
    "redact_draft",
]
