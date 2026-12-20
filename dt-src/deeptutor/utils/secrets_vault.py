"""Local credential vault. Only wrapped keys and authenticated ciphertext may be persisted."""

from __future__ import annotations

import argparse
import base64
import binascii
from collections import OrderedDict
from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import stat
import sys
from threading import RLock
import time
from typing import Any
from urllib.parse import quote

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from deeptutor.runtime.home import get_runtime_data_root, get_runtime_home
from deeptutor.utils.file_lock import exclusive_lock
from deeptutor.utils.secret_files import (
    checked_private_path,
    ensure_private_directory,
    ensure_private_file,
    write_private_text,
)

PREFIX = "lucern-vault:v1:"
DPAPI_PREFIX = "lucern-dpapi:v1:"
REDACTED = "***REDACTED***"
_SCOPES = {
    "model_catalog",
    "settings_draft",
    "runtime_settings:document_parsing",
    "runtime_settings:llamaindex",
    "runtime_settings:ima",
    "runtime_settings:lightrag_server",
    "runtime_settings:integrations",
    "due_reminders",
    "webdav_sync",
    "auth_secret",
    "invidious",
    "kb_config",
    "legacy_mcp",
    "skill_hub_auth",
    "sync_e2ee_kek",
    "oidc_client_secret",
}
_KID = re.compile(r"[0-9a-f]{8}")
_SLOT_NAMES = {"windows_dpapi", "electron_safestorage", "passphrase"}
_MAX_ENVELOPE = 64 * 1024
_KDF = {"alg": "scrypt", "n": 32768, "r": 8, "p": 1}


class SecretUnavailable(RuntimeError):
    """A credential cannot safely be read or persisted."""

    status_code = 428


class VaultLockedError(SecretUnavailable):
    pass


class VaultUnconfiguredError(VaultLockedError):
    pass


class WrongDeviceKeyError(SecretUnavailable):
    pass


class VaultIntegrityError(SecretUnavailable):
    pass


class VaultConflictError(SecretUnavailable):
    """Another process changed the key envelope before this operation committed."""


def key_id(key: bytes) -> str:
    if len(key) != 32:
        raise VaultIntegrityError("A vault key must be 32 bytes")
    return hashlib.sha256(b"lucern-kek-id:v1:" + key).hexdigest()[:8]


def ciphertext_kid(stored: str) -> str | None:
    if isinstance(stored, str) and stored.startswith(PREFIX):
        kid, sep, _ = stored[len(PREFIX) :].partition(":")
        if sep and _KID.fullmatch(kid):
            return kid
    return None


def resolve_vault_path(*, home: str | Path | None = None) -> Path:
    explicit = os.environ.get("LUCERN_VAULT_PATH")
    # Preserve the supplied path spelling so the private-path guard can reject
    # an alias in the workspace itself. Runtime helpers canonicalize that path.
    raw_home = home if home is not None else os.environ.get("DEEPTUTOR_HOME")
    workspace = Path(raw_home).expanduser().absolute() if raw_home else get_runtime_home()
    sibling = workspace.parent / "vault" / "kek.json"
    if explicit:
        path = Path(explicit).expanduser()
    else:
        try:
            checked_private_path(sibling).lstat()
        except FileNotFoundError:
            path = workspace / ".lucern-vault" / "kek.json"
        except OSError:
            # An unsafe or inaccessible desktop vault is a locked workspace.
            path = sibling
        else:
            path = sibling
    return _outside_data(path, get_runtime_data_root(home))


def _outside_data(path: Path, data_root: Path) -> Path:
    path = path.absolute()
    if path.resolve().is_relative_to(data_root.resolve()):
        raise VaultIntegrityError("The key envelope must be outside the workspace data tree")
    return path


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _decode(value: str, size: int | None = None) -> bytes:
    if not isinstance(value, str):
        raise VaultIntegrityError("Invalid encoded vault data")
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise VaultIntegrityError("Invalid encoded vault data") from None
    if not data or (size is not None and len(data) != size):
        raise VaultIntegrityError("Invalid encoded vault data length")
    return data


def _regular_bytes(path: Path, *, private: bool, limit: int | None) -> bytes:
    path = checked_private_path(path)
    original = path.lstat()
    if (
        not stat.S_ISREG(original.st_mode)
        or original.st_nlink != 1
        or getattr(original, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise VaultIntegrityError("Vault input must be a regular, unlinked file")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as handle:
        actual = os.fstat(handle.fileno())
        if not os.path.samestat(original, actual) or not stat.S_ISREG(actual.st_mode):
            raise VaultIntegrityError("Vault input changed while opening")
        if (
            private
            and os.name != "nt"
            and (stat.S_IMODE(actual.st_mode) != 0o600 or actual.st_uid != os.geteuid())
        ):
            raise VaultIntegrityError(
                "Vault input must be owned by the current user with mode 0600"
            )
        data = handle.read() if limit is None else handle.read(limit + 1)
    if limit is not None and len(data) > limit:
        raise VaultIntegrityError("Vault input is too large")
    return data


def _validate(envelope):
    if (
        not isinstance(envelope, dict)
        or type(envelope.get("schema")) is not int
        or envelope["schema"] != 1
    ):
        raise VaultIntegrityError("Unsupported vault envelope")
    if (
        not envelope.keys() <= {"schema", "kid", "primary_slot", "created_at", "slots"}
        or not isinstance(envelope.get("created_at"), str)
        or len(envelope["created_at"]) > 64
    ):
        raise VaultIntegrityError("Invalid key envelope metadata")
    try:
        created = datetime.fromisoformat(envelope["created_at"].replace("Z", "+00:00"))
        if created.tzinfo is None:
            raise ValueError
    except ValueError:
        raise VaultIntegrityError("Invalid key envelope timestamp") from None
    if not isinstance(envelope.get("kid"), str) or not _KID.fullmatch(envelope["kid"]):
        raise VaultIntegrityError("Invalid key identifier")
    slots = envelope.get("slots")
    if (
        not isinstance(slots, dict)
        or not slots
        or not slots.keys() <= _SLOT_NAMES
        or not isinstance(envelope.get("primary_slot"), str)
        or envelope["primary_slot"] not in slots
    ):
        raise VaultIntegrityError("Invalid key slots")
    for kind, slot in slots.items():
        if not isinstance(slot, dict):
            raise VaultIntegrityError("Invalid key slot")
        allowed = {"wrapped_kek_b64"}
        if kind == "passphrase":
            allowed |= {"kdf", "nonce_b64"}
        elif kind == "electron_safestorage":
            allowed.add("backend_hint")
            if "backend_hint" in slot and slot["backend_hint"] not in (
                "dpapi",
                "keychain",
                "gnome_libsecret",
                "kwallet",
                "kwallet5",
                "kwallet6",
            ):
                raise VaultIntegrityError("Unsupported desktop keychain")
        if not slot.keys() <= allowed:
            raise VaultIntegrityError("Unexpected key slot metadata")
        wrapped = _decode(slot.get("wrapped_kek_b64"), 48 if kind == "passphrase" else None)
        if len(wrapped) == 32 and key_id(wrapped) == envelope["kid"]:
            raise VaultIntegrityError("Vault slots must contain wrapped keys")
        if kind == "passphrase":
            kdf = slot.get("kdf")
            if (
                not isinstance(kdf, dict)
                or kdf.keys() != _KDF.keys() | {"salt_b64"}
                or any(type(kdf[k]) is not type(v) or kdf[k] != v for k, v in _KDF.items())
            ):
                raise VaultIntegrityError("Unsupported passphrase parameters")
            _decode(kdf.get("salt_b64"), 16)
            _decode(slot.get("nonce_b64"), 12)
    return envelope


_ENVELOPE_CACHE_LOCK = RLock()
_ENVELOPE_CACHE: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()
_ENVELOPE_CACHE_MAX = 256
_VAULT_REVISION = 0


def vault_revision() -> int:
    with _ENVELOPE_CACHE_LOCK:
        return _VAULT_REVISION


def _invalidate_envelope_cache(path: Path | str | None = None, *, bump_revision: bool = True) -> None:
    global _VAULT_REVISION
    with _ENVELOPE_CACHE_LOCK:
        if bump_revision:
            _VAULT_REVISION += 1
        if path is None:
            _ENVELOPE_CACHE.clear()
        else:
            abs_target = str(Path(path).absolute())
            for key in [k for k in _ENVELOPE_CACHE if k[0] == abs_target]:
                _ENVELOPE_CACHE.pop(key, None)


def _envelope_cache_key(abs_path: str, info: os.stat_result) -> tuple[Any, ...]:
    return (
        abs_path,
        info.st_dev,
        info.st_ino,
        info.st_mtime_ns,
        info.st_size,
        info.st_mode,
        getattr(info, "st_uid", 0),
        getattr(info, "st_ctime_ns", 0),
    )


def _read_envelope(path):
    raw_path = Path(path)
    abs_path = str(raw_path.absolute())
    try:
        try:
            info = raw_path.lstat()  # A read of an unconfigured workspace must leave no files behind.
        except FileNotFoundError:
            checked_private_path(raw_path)
            return None
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise VaultIntegrityError("The key envelope must be a regular file with a single link")
        if os.name != "nt" and (stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.geteuid()):
            raise VaultIntegrityError(
                "Vault input must be owned by the current user with mode 0600"
            )
        cache_key = _envelope_cache_key(abs_path, info)
        with _ENVELOPE_CACHE_LOCK:
            cached = _ENVELOPE_CACHE.get(cache_key)
            if cached is not None:
                _ENVELOPE_CACHE.move_to_end(cache_key)
                return deepcopy(cached)

        checked = checked_private_path(raw_path)
        ensure_private_directory(checked.parent)
        if os.name == "nt":
            ensure_private_file(checked)
        data = _regular_bytes(checked, private=True, limit=_MAX_ENVELOPE)
        post_info = checked.lstat()
        store_key = _envelope_cache_key(abs_path, post_info)
    except VaultIntegrityError:
        raise
    except OSError:
        raise VaultIntegrityError("Cannot read the key envelope") from None
    try:
        envelope = _validate(json.loads(data))
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise VaultIntegrityError("Invalid key envelope") from None
    with _ENVELOPE_CACHE_LOCK:
        _ENVELOPE_CACHE[store_key] = deepcopy(envelope)
        _ENVELOPE_CACHE.move_to_end(store_key)
        while len(_ENVELOPE_CACHE) > _ENVELOPE_CACHE_MAX:
            _ENVELOPE_CACHE.popitem(last=False)
    return envelope


def _publish(path, expected, envelope):
    """CAS used by Python and the Electron caller. The native lock is released on exit."""
    _validate(envelope)
    serialized = json.dumps(envelope, ensure_ascii=True, indent=2) + "\n"
    if len(serialized) > _MAX_ENVELOPE:
        raise VaultIntegrityError("Key envelope is too large")
    try:
        path = checked_private_path(path)
        lock_path = checked_private_path(path.with_name("." + path.name + ".lock"))
        ensure_private_directory(path.parent)
        with exclusive_lock(lock_path):
            _invalidate_envelope_cache(path, bump_revision=False)
            if _read_envelope(path) != expected:
                raise VaultConflictError("The key envelope changed")
            try:
                write_private_text(path, serialized)
            finally:
                _invalidate_envelope_cache(path, bump_revision=True)
    except OSError:
        raise VaultLockedError("Unable to write the private key envelope") from None


def _new_envelope(key, slot, wrapped):
    return {
        "schema": 1,
        "kid": key_id(key),
        "primary_slot": slot,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "slots": {slot: wrapped},
    }


def _derive(passphrase, salt):
    if not isinstance(passphrase, str) or not 8 <= len(passphrase) <= 4096:
        raise VaultLockedError("The passphrase must contain 8 to 4096 characters")
    try:
        encoded = passphrase.encode("utf-8")
    except UnicodeEncodeError:
        raise VaultLockedError("The passphrase must be valid Unicode text") from None
    return hashlib.scrypt(encoded, salt=salt, n=32768, r=8, p=1, dklen=32, maxmem=64 * 1024 * 1024)


def _wrap(key, passphrase):
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    aad = ("lucern-kek-wrap:v1:" + key_id(key)).encode("ascii")
    data = AESGCM(_derive(passphrase, salt)).encrypt(nonce, key, aad)
    return {
        "kdf": {**_KDF, "salt_b64": _b64(salt)},
        "nonce_b64": _b64(nonce),
        "wrapped_kek_b64": _b64(data),
    }


def _unwrap(envelope, passphrase):
    slot = envelope["slots"].get("passphrase")
    if not slot:
        raise VaultLockedError("No passphrase slot is configured")
    derived = _derive(passphrase, _decode(slot["kdf"]["salt_b64"], 16))
    aad = ("lucern-kek-wrap:v1:" + envelope["kid"]).encode("ascii")
    try:
        key = AESGCM(derived).decrypt(
            _decode(slot["nonce_b64"], 12), _decode(slot["wrapped_kek_b64"], 48), aad
        )
    except InvalidTag:
        raise VaultLockedError("The passphrase could not unlock this vault") from None
    if key_id(key) != envelope["kid"]:
        raise VaultIntegrityError("The passphrase slot does not match the vault")
    return key


def _parse_key(raw):
    if len(raw) == 32:
        return raw
    text = raw.strip()
    if re.fullmatch(rb"[0-9a-fA-F]{64}", text):
        return bytes.fromhex(text.decode("ascii"))
    try:
        return _decode(text.decode("ascii"), 32)
    except UnicodeError:
        raise VaultIntegrityError("Invalid vault key encoding") from None


class LiveSecretRegistry:
    def __init__(self):
        self._values = OrderedDict()
        self._lock = RLock()

    def register(self, value: str):
        if len(value) < 6 or value in {"***", REDACTED, "no-key", "sk-no-key-required"}:
            return
        with self._lock:
            self._values[value] = quote(value, safe="")
            self._values.move_to_end(value)
            if len(self._values) > 256:
                self._values.popitem(last=False)

    def clear(self):
        with self._lock:
            self._values.clear()

    def redact(self, text: str, replacement="[REDACTED]") -> str:
        with self._lock:
            values = sorted(set(self._values) | set(self._values.values()), key=len, reverse=True)
        for value in values:
            text = text.replace(value, replacement)
        return text

    def contains(self, text: str) -> bool:
        with self._lock:
            return any(a in text or b in text for a, b in self._values.items())


class VaultStatusRegistry:
    def __init__(self):
        self._issues = {}
        self._lock = RLock()

    def record(self, file, field, reason):
        with self._lock:
            self._issues[(str(file), str(field))] = reason

    def discard(self, file, field):
        with self._lock:
            self._issues.pop((str(file), str(field)), None)

    def clear(self):
        with self._lock:
            self._issues.clear()

    def issues(self):
        with self._lock:
            return [
                {
                    "file": PureWindowsPath(f).name
                    if Path(f).is_absolute() or PureWindowsPath(f).is_absolute()
                    else f,
                    "field": k,
                    "reason": reason,
                }
                for (f, k), reason in sorted(self._issues.items())
            ]


LIVE_SECRETS = LiveSecretRegistry()
VAULT_STATUS = VaultStatusRegistry()


class SecretsVault:
    def __init__(self, path: Path | str | None = None, *, registry=None, live=None):
        self.path = (
            _outside_data(Path(path), get_runtime_data_root())
            if path is not None
            else resolve_vault_path()
        )
        self.registry = registry if registry is not None else VaultStatusRegistry()
        self.live = live if live is not None else LiveSecretRegistry()
        self._lock = RLock()
        self._key = None
        self._source = None
        self._kid_hint = None
        self._reason = None
        self.managed = False
        self._had_envelope = False
        self._external_error = False
        self._insecure_warned = False
        key_env = os.environ.pop("LUCERN_VAULT_KEY", None)
        if key_env is not None and not os.environ.get("DEEPTUTOR_VAULT_STDIN"):
            try:
                self._load(_parse_key(key_env.encode("utf-8")), "environment")
            except SecretUnavailable:
                self._external_error = True

    def _load(self, key, source):
        kid = key_id(key)
        if self._key is not None:
            self._key[:] = bytes(32)
        self._key = bytearray(key)
        self._source, self._kid_hint, self._reason = source, kid, None
        if source in {"windows_dpapi", "passphrase"}:
            self._had_envelope = True
        _invalidate_envelope_cache(self.path, bump_revision=True)

    def lock(self):
        with self._lock:
            if self._key is not None:
                self._key[:] = bytes(32)
            self._key = self._source = None
            self._reason = "vault_locked"
            self.live.clear()
            _invalidate_envelope_cache(self.path, bump_revision=True)

    def _key_for(self, *, create=False):
        from deeptutor.utils.secret_box import dpapi, windows_protection

        envelope = _read_envelope(self.path)
        if envelope:
            self._had_envelope = True
        elif self._had_envelope:
            self.lock()
            raise VaultLockedError("The existing key envelope is missing")
        if self._key is not None:
            if envelope and envelope["kid"] != key_id(self._key):
                self.lock()
                raise WrongDeviceKeyError("The workspace uses a different vault key")
            return self._key
        if self.managed:
            if envelope or self._kid_hint or self._reason != "unconfigured":
                raise VaultLockedError("The desktop vault is locked")
            raise VaultUnconfiguredError("The desktop vault has not been configured")
        if self._reason == "vault_locked":
            raise VaultLockedError("Unlock the vault before using credentials")
        if self._external_error:
            raise VaultLockedError("The configured external key is not usable")
        try:
            if keyfile := os.environ.get("LUCERN_VAULT_KEY_FILE"):
                raw = _regular_bytes(Path(keyfile), private=True, limit=4096)
                key, source = _parse_key(raw), "key_file"
            elif passfile := os.environ.get("LUCERN_VAULT_PASSPHRASE_FILE"):
                phrase = (
                    _regular_bytes(Path(passfile), private=True, limit=16384)
                    .decode("utf-8")
                    .rstrip("\r\n")
                )
                if envelope:
                    key = _unwrap(envelope, phrase)
                elif create:
                    key = secrets.token_bytes(32)
                    try:
                        _publish(
                            self.path, None, _new_envelope(key, "passphrase", _wrap(key, phrase))
                        )
                    except VaultConflictError:
                        return self._key_for()
                else:
                    raise VaultUnconfiguredError("The vault has not been configured")
                source = "passphrase"
            elif envelope and "windows_dpapi" in envelope["slots"] and windows_protection():
                key = dpapi(
                    _decode(envelope["slots"]["windows_dpapi"]["wrapped_kek_b64"]), decrypt=True
                )
                source = "windows_dpapi"
            elif envelope:
                self._kid_hint = envelope["kid"]
                raise VaultLockedError(
                    "Unlock the vault using its configured keychain or passphrase"
                )
            elif windows_protection() and create:
                key, source = secrets.token_bytes(32), "windows_dpapi"
                wrapped = {"wrapped_kek_b64": _b64(dpapi(key, decrypt=False))}
                try:
                    _publish(self.path, None, _new_envelope(key, source, wrapped))
                except VaultConflictError:
                    return self._key_for()
            else:
                raise VaultUnconfiguredError("A key source is required to save credentials")
        except (OSError, UnicodeError):
            raise VaultLockedError("The configured vault input is not available") from None
        if envelope and key_id(key) != envelope["kid"]:
            raise WrongDeviceKeyError("The configured key does not match this vault")
        self._load(key, source)
        return self._key

    def status(self):
        with self._lock:
            envelope = None
            try:
                envelope = _read_envelope(self.path)
                self._key_for()
                state, reason = "unlocked", None
            except VaultUnconfiguredError:
                state, reason = "unconfigured", "unconfigured"
            except SecretUnavailable:
                state, reason = "locked", self._reason or "vault_locked"
            return {
                "status": state,
                "kid": envelope["kid"] if envelope else self._kid_hint,
                "slots": sorted(envelope["slots"]) if envelope else [],
                "reason": reason,
                "issues": self.registry.issues(),
            }

    def apply_bootstrap(self, frame: Mapping):
        """Install a desktop key without persisting it. Refuse malformed or stale frames."""
        with self._lock:
            self.managed = True
            self.lock()
            self._kid_hint = None
            if not isinstance(frame, Mapping):
                raise VaultIntegrityError("Invalid desktop bootstrap")
            status, kid = frame.get("status"), frame.get("kid")
            if kid is not None and (not isinstance(kid, str) or not _KID.fullmatch(kid)):
                raise VaultIntegrityError("Invalid desktop key identifier")
            if status in {"locked", "unconfigured"}:
                self._kid_hint = kid
                self._reason = "unconfigured" if status == "unconfigured" else "vault_locked"
                _invalidate_envelope_cache(self.path, bump_revision=True)
                return
            if status != "unlocked" or kid is None:
                raise VaultIntegrityError("Invalid desktop bootstrap status")
            self.unlock_from_desktop(kid, frame.get("kek_b64"))

    def unlock_from_desktop(
        self, kid: str, kek_b64: str, *, previous_kid: str | None = None
    ) -> None:
        """Verify a private desktop handoff before changing any live credentials."""
        with self._lock:
            _invalidate_envelope_cache(self.path, bump_revision=True)
            key = _decode(kek_b64, 32)
            envelope = _read_envelope(self.path)
            if not self.managed:
                raise VaultLockedError("Desktop key handoff requires a managed vault")
            if (
                key_id(key) != kid
                or (envelope and envelope["kid"] != kid)
                or (self._had_envelope and not envelope)
            ):
                raise WrongDeviceKeyError("Desktop key does not match the vault")
            if previous_kid is not None and (not envelope or previous_kid != self._kid_hint):
                raise WrongDeviceKeyError("The desktop reset does not match the prior vault")
            if self._kid_hint and self._kid_hint != kid:
                if previous_kid is None:
                    raise WrongDeviceKeyError("Desktop key does not match the current vault")
                self.live.clear()
            self._load(key, "desktop")
            if envelope:
                self._had_envelope = True

    def unlock_with_passphrase(self, passphrase: str):
        with self._lock:
            envelope = _read_envelope(self.path)
            if not envelope:
                raise VaultUnconfiguredError("The vault has not been configured")
            self._load(_unwrap(envelope, passphrase), "passphrase")
            return self.status()

    def unlock_interactively(self, *, create: bool = False):
        """Unlock this CLI process, optionally creating a new passphrase slot at first use."""
        import getpass
        import warnings

        if self.managed:
            raise VaultLockedError("Use the desktop vault to unlock this workspace")
        if not sys.stdin.isatty():
            raise VaultLockedError("Interactive vault unlock requires a terminal")
        with self._lock:
            current = _read_envelope(self.path)
            try:
                self._key_for()
            except VaultLockedError:
                pass
            else:
                return self.status()
            if current and "passphrase" not in current["slots"]:
                raise VaultLockedError("Unlock this vault using its configured keychain")
            if not current and (
                not create
                or self._had_envelope
                or self._kid_hint
                or self._external_error
                or os.environ.get("LUCERN_VAULT_KEY_FILE")
                or os.environ.get("LUCERN_VAULT_PASSPHRASE_FILE")
            ):
                raise VaultLockedError("Configure a key source before unlocking this vault")
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    phrase = getpass.getpass(
                        "Vault passphrase: " if current else "New vault passphrase: "
                    )
                    if current:
                        return self.unlock_with_passphrase(phrase)
                    if not 8 <= len(phrase) <= 4096:
                        raise VaultLockedError("The passphrase must contain 8 to 4096 characters")
                    if phrase != getpass.getpass("Repeat new vault passphrase: "):
                        raise VaultLockedError("The new passphrases did not match")
            except (EOFError, OSError, KeyboardInterrupt, getpass.GetPassWarning):
                raise VaultLockedError("A private terminal passphrase was not available") from None
            key = secrets.token_bytes(32)
            _publish(self.path, None, _new_envelope(key, "passphrase", _wrap(key, phrase)))
            self._load(key, "passphrase")
            return self.status()

    def add_passphrase_slot(self, passphrase: str):
        with self._lock:
            current = _read_envelope(self.path)
            if current:
                key = self._key_for()
                updated = {
                    **current,
                    "slots": {**current["slots"], "passphrase": _wrap(key, passphrase)},
                }
            else:
                try:
                    key = self._key_for()
                except VaultUnconfiguredError:
                    key = secrets.token_bytes(32)
                updated = _new_envelope(key, "passphrase", _wrap(key, passphrase))
            _publish(self.path, current, updated)
            self._load(bytes(key), "passphrase")
            return self.status()

    def reset(self, *, confirmed: bool, expected_kid: str | None, passphrase: str | None = None):
        """Only an explicit reset may replace the key; encrypted business files are preserved."""
        from deeptutor.utils.secret_box import dpapi, windows_protection

        if confirmed is not True:
            raise VaultConflictError("Explicit confirmation is required")
        with self._lock:
            current = _read_envelope(self.path)
            if not current or current["kid"] != expected_kid:
                raise VaultConflictError("The vault changed before reset")
            if self._source in {"environment", "key_file"} or os.environ.get(
                "LUCERN_VAULT_KEY_FILE"
            ):
                raise VaultLockedError("Change the externally managed key at its source")
            key = secrets.token_bytes(32)
            if passphrase is not None:
                slot, wrapped = "passphrase", _wrap(key, passphrase)
            elif not self.managed and windows_protection():
                slot, wrapped = (
                    "windows_dpapi",
                    {"wrapped_kek_b64": _b64(dpapi(key, decrypt=False))},
                )
            else:
                raise VaultUnconfiguredError("Choose a secure key slot before reset")
            _publish(self.path, current, _new_envelope(key, slot, wrapped))
            self.lock()
            self._load(key, slot)
            return self.status()

    def _allow_temporary_plaintext(self):
        env = os.environ
        if (
            self.managed
            or any(
                env.get(k)
                for k in (
                    "DEEPTUTOR_DESKTOP_INSTANCE",
                    "DEEPTUTOR_DESKTOP_NATIVE_ENTRY",
                    "DEEPTUTOR_VAULT_STDIN",
                )
            )
            or env.get("LUCERN_ALLOW_INSECURE_PLAINTEXT_VAULT") != "1"
            or not (env.get("CI", "").lower() in {"true", "1"} or Path("/.dockerenv").is_file())
            or _read_envelope(self.path) is not None
        ):
            return False
        if not self._insecure_warned:
            import logging

            logging.getLogger(__name__).critical(
                "Explicit ephemeral plaintext credential storage is enabled"
            )
            self._insecure_warned = True
        return True

    def seal(self, text: str, *, aad_scope: str):
        if aad_scope not in _SCOPES:
            raise ValueError("Unknown vault purpose")
        if not text:
            return ""
        if not isinstance(text, str):
            raise TypeError("Expected a string credential")
        if text.startswith(("lucern-vault:", "lucern-dpapi:", "enc:")) or text == REDACTED:
            raise VaultIntegrityError(
                "An existing envelope cannot be encrypted as a new credential"
            )
        with self._lock:
            try:
                key = self._key_for(create=True)
            except VaultUnconfiguredError:
                if self._allow_temporary_plaintext():
                    self.live.register(text)
                    return text
                raise
            kid, nonce = key_id(key), secrets.token_bytes(12)
            aad = f"{PREFIX}{kid}:{aad_scope}".encode()
            body = nonce + AESGCM(bytes(key)).encrypt(nonce, text.encode(), aad)
            self.live.register(text)
            return PREFIX + kid + ":" + base64.urlsafe_b64encode(body).rstrip(b"=").decode("ascii")

    def unseal(self, stored: str, *, aad_scope: str):
        if aad_scope not in _SCOPES:
            raise ValueError("Unknown vault purpose")
        if not stored:
            return ""
        if not isinstance(stored, str) or stored == REDACTED:
            raise VaultIntegrityError("Credential must be re-entered")
        with self._lock:
            if stored.startswith(PREFIX):
                kid = ciphertext_kid(stored)
                if not kid:
                    raise VaultIntegrityError("Invalid credential envelope")
                disk = _read_envelope(self.path)
                if disk and kid != disk["kid"]:
                    raise WrongDeviceKeyError("This credential belongs to a different vault")
                key = self._key_for()
                if kid != key_id(key):
                    raise WrongDeviceKeyError("This credential belongs to a different vault")
                encoded = stored[len(PREFIX) + len(kid) + 1 :]
                if not re.fullmatch(r"[A-Za-z0-9_-]+", encoded):
                    raise VaultIntegrityError("Invalid credential envelope")
                try:
                    body = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
                    if (
                        len(body) < 28
                        or base64.urlsafe_b64encode(body).rstrip(b"=").decode("ascii") != encoded
                    ):
                        raise ValueError
                    aad = f"{PREFIX}{kid}:{aad_scope}".encode()
                    text = AESGCM(bytes(key)).decrypt(body[:12], body[12:], aad).decode()
                except (InvalidTag, ValueError, UnicodeError):
                    raise VaultIntegrityError("Credential authentication failed") from None
            else:
                if stored.startswith((DPAPI_PREFIX, "enc:dpapi:v1:")):
                    from deeptutor.utils.secret_box import dpapi

                    try:
                        text = dpapi(
                            _decode(
                                stored.split(":", 2)[2]
                                if stored.startswith(DPAPI_PREFIX)
                                else stored.split(":", 3)[3]
                            ),
                            decrypt=True,
                        ).decode()
                    except (UnicodeError, SecretUnavailable):
                        raise WrongDeviceKeyError(
                            "This credential belongs to a different account"
                        ) from None
                elif stored.startswith(("lucern-vault:", "lucern-dpapi:", "enc:")):
                    raise VaultIntegrityError("Unsupported legacy envelope")
                else:
                    text = stored
                try:
                    self._key_for(create=True)
                except VaultUnconfiguredError:
                    if not self._allow_temporary_plaintext():
                        raise
            self.live.register(text)
            return text

    def read_field(self, stored, *, aad_scope, file, field):
        if not stored:
            self.registry.discard(file, field)
            return ""
        if stored == REDACTED:
            self.registry.record(file, field, "redacted_backup")
            return ""
        try:
            text = self.unseal(stored, aad_scope=aad_scope)
        except WrongDeviceKeyError:
            self.registry.record(file, field, "wrong_device")
            return ""
        except SecretUnavailable:
            self.registry.record(file, field, "vault_locked")
            return ""
        self.registry.discard(file, field)
        return text

    def seal_field(self, value, *, previous, supplied, aad_scope, file, field):
        if not supplied or value == "***":
            return previous
        if not value and not previous:
            return ""
        if value == REDACTED or (
            isinstance(value, str) and value.startswith(("lucern-vault:", "lucern-dpapi:", "enc:"))
        ):
            if value == previous:
                return previous
            raise VaultIntegrityError("External ciphertext cannot replace a credential")
        if not value:
            with self._lock:
                self._key_for()
            return ""
        if previous and ciphertext_kid(previous):
            try:
                if self.unseal(previous, aad_scope=aad_scope) == value:
                    return previous
            except (WrongDeviceKeyError, VaultIntegrityError):
                pass  # An explicit replacement may repair a damaged/restored field.
        return self.seal(value, aad_scope=aad_scope)


_SINGLETON_LOCK = RLock()
_CURRENT = None


def get_vault() -> SecretsVault:
    global _CURRENT
    path = resolve_vault_path()
    with _SINGLETON_LOCK:
        if _CURRENT is None or _CURRENT.path != path:
            if _CURRENT is not None:
                _CURRENT.lock()
            VAULT_STATUS.clear()
            _CURRENT = SecretsVault(path, registry=VAULT_STATUS, live=LIVE_SECRETS)
        return _CURRENT


def read_field(stored, *, aad_scope, file, field):
    return get_vault().read_field(stored, aad_scope=aad_scope, file=file, field=field)


def seal_field(value, *, previous, supplied, aad_scope, file, field):
    return get_vault().seal_field(
        value, previous=previous, supplied=supplied, aad_scope=aad_scope, file=file, field=field
    )


def _read_frame(stream, timeout, limit):
    """A deadline even when the writer never sends a newline or closes its pipe."""
    import io

    deadline = time.monotonic() + min(2.0, max(0.0, timeout))
    if isinstance(stream, (io.BytesIO, io.StringIO)):
        line = stream.readline(limit + 1)
        line = line.encode() if isinstance(line, str) else line
    else:
        fd = stream.fileno()
        if os.isatty(fd):
            raise VaultLockedError("Expected a private bootstrap pipe")
        line = bytearray()
        while len(line) <= limit and b"\n" not in line:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise VaultLockedError("Vault bootstrap timed out")
            if os.name == "nt" and not stat.S_ISREG(os.fstat(fd).st_mode):
                import ctypes
                from ctypes import wintypes
                import msvcrt

                available = wintypes.DWORD()
                peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
                peek.argtypes = (
                    wintypes.HANDLE,
                    ctypes.c_void_p,
                    wintypes.DWORD,
                    ctypes.c_void_p,
                    ctypes.POINTER(wintypes.DWORD),
                    ctypes.c_void_p,
                )
                peek.restype = wintypes.BOOL
                if not peek(msvcrt.get_osfhandle(fd), None, 0, None, ctypes.byref(available), None):
                    break
                if not available.value:
                    time.sleep(min(0.01, remaining))
                    continue
            elif os.name != "nt":
                import select

                if not select.select([fd], [], [], remaining)[0]:
                    raise VaultLockedError("Vault bootstrap timed out")
            chunk = os.read(fd, limit + 1 - len(line))
            if not chunk:
                break
            line.extend(chunk)
    if len(line) > limit or not line.endswith(b"\n") or line.count(b"\n") != 1:
        raise VaultIntegrityError("Invalid vault bootstrap frame length")
    return json.loads(line)


def bootstrap_from_stdin(*, stream=None, timeout=2.0) -> bool:
    """Managed/Gunicorn callers use this sticky result to disable secondary workers and reload."""
    vault = get_vault()
    if os.environ.pop("DEEPTUTOR_VAULT_STDIN", None) != "1":
        return vault.managed
    try:
        frame = _read_frame(stream if stream is not None else sys.stdin.buffer, timeout, 4096)
        vault.apply_bootstrap(frame)
    except (OSError, AttributeError, ValueError, TypeError, SecretUnavailable, RecursionError):
        vault.apply_bootstrap({"status": "locked"})
    return True


def _envelope_command() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["read-envelope", "write-envelope", "unwrap-windows"])
    parser.add_argument("--path", required=True, type=Path)
    args = parser.parse_args()
    try:
        path = _outside_data(args.path, get_runtime_data_root())
        if args.command == "read-envelope":
            print(json.dumps({"ok": True, "envelope": _read_envelope(path)}))
            return 0
        if args.command == "unwrap-windows":
            from deeptutor.utils.secret_box import dpapi

            envelope = _read_envelope(path)
            if not envelope or "windows_dpapi" not in envelope["slots"]:
                raise VaultLockedError("Missing Windows key slot")
            key = dpapi(
                _decode(envelope["slots"]["windows_dpapi"]["wrapped_kek_b64"]), decrypt=True
            )
            if key_id(key) != envelope["kid"]:
                raise VaultIntegrityError("Windows key slot is inconsistent")
            # This protocol is a private parent/child pipe, never a terminal or log.
            if sys.stdout.isatty():
                raise VaultLockedError("Expected a private IPC pipe")
            print(json.dumps({"ok": True, "kid": envelope["kid"], "kek_b64": _b64(key)}))
            return 0
        line = sys.stdin.buffer.readline(2 * _MAX_ENVELOPE + 2049)
        if not line.endswith(b"\n") or len(line) > 2 * _MAX_ENVELOPE + 2048:
            raise VaultIntegrityError("Invalid mutation")
        request = json.loads(line)
        if not isinstance(request, dict) or set(request) != {"expected", "envelope"}:
            raise VaultIntegrityError("Invalid mutation")
        _publish(path, request["expected"], request["envelope"])
    except VaultConflictError:
        print('{"ok":false,"reason":"conflict"}')
        return 3
    except (SecretUnavailable, OSError, ValueError, TypeError, RecursionError):
        print('{"ok":false,"reason":"invalid_envelope"}')
        return 2
    print('{"ok":true}')
    return 0


if __name__ == "__main__":
    raise SystemExit(_envelope_command())
