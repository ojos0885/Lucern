"""Credential storage facade and read-only compatibility with legacy DPAPI fields."""

from __future__ import annotations

from collections.abc import Callable
import ctypes
import os
from pathlib import Path

from deeptutor.utils.secret_files import (
    PrivateFileError,
    checked_private_path,
)
from deeptutor.utils.secret_files import (
    current_user_sid as current_user_sid,
)
from deeptutor.utils.secret_files import (
    restrict_new_file as restrict_new_file,
)
from deeptutor.utils.secret_files import (
    write_private_text as write_private_text,
)
from deeptutor.utils.secrets_vault import PREFIX as PREFIX
from deeptutor.utils.secrets_vault import SecretUnavailable as SecretUnavailable
from deeptutor.utils.secrets_vault import _regular_bytes, get_vault
from deeptutor.utils.vault_fields import CredentialWrite, credential_file_lock


def windows_protection() -> bool:
    return os.name == "nt"


def dpapi(raw: bytes, *, decrypt: bool) -> bytes:
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    buffer = ctypes.create_string_buffer(raw)
    original = Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    if not windows_protection():
        raise SecretUnavailable("This credential belongs to a Windows account")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    func = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    func.restype = wintypes.BOOL
    func.argtypes = [
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(Blob),
    ]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if not func(ctypes.byref(original), None, None, None, None, 1, ctypes.byref(result)):
        raise SecretUnavailable(
            "Windows could not open or protect this credential for this account"
        )
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree(result.data)


def seal(text: str, *, aad_scope: str = "model_catalog") -> str:
    return get_vault().seal(text, aad_scope=aad_scope)


def unseal(text: str, *, aad_scope: str = "model_catalog") -> str:
    return get_vault().unseal(text, aad_scope=aad_scope)


def _file_scope(path: Path) -> str:
    if path.name == "auth_secret":
        return "auth_secret"
    if path.name == "skill_hub_auth.json":
        return "skill_hub_auth"
    if "video-learning-invidious" in path.parts:
        return "invidious"
    return "legacy_mcp"


def _secret_path(path: Path) -> Path:
    try:
        return checked_private_path(path)
    except OSError:
        raise SecretUnavailable("The credential path is not accessible privately") from None


def _read_text(path: Path) -> str:
    try:
        return _regular_bytes(path, private=False, limit=None).decode("utf-8")
    except (PrivateFileError, UnicodeError):
        raise SecretUnavailable("Cannot read this credential file privately") from None


def write_protected_text(path: Path, text: str, *, aad_scope: str | None = None) -> None:
    path = _secret_path(path)
    with credential_file_lock(path):
        tx = CredentialWrite()
        encoded = tx.track(seal(text, aad_scope=aad_scope or _file_scope(path)))
        with tx.publish_guard():
            write_private_text(path, encoded)


def read_protected_text(
    path: Path,
    *,
    migrate: bool = True,
    create: Callable[[], str] | None = None,
    aad_scope: str | None = None,
) -> str:
    """Read a whole credential file and atomically migrate a verified legacy value."""
    path = _secret_path(path)
    scope = aad_scope or _file_scope(path)
    try:
        data = _read_text(path)
    except FileNotFoundError:
        if create is None:
            raise
        data = ""
    if data.startswith(PREFIX) or (data and not migrate):
        return unseal(data, aad_scope=scope)
    with credential_file_lock(path):
        created = False
        try:
            data = _read_text(path)
        except FileNotFoundError:
            if create is None:
                raise
            data = create()
            created = True
        if data.startswith(PREFIX):
            return unseal(data, aad_scope=scope)
        if not data:
            if create is not None:
                raise SecretUnavailable("The existing signing credential is empty")
            return ""
        value = unseal(data, aad_scope=scope)
        encoded = seal(value, aad_scope=scope)
        if created or encoded != data:
            tx = CredentialWrite()
            tx.track(encoded, previous=data)
            with tx.publish_guard():
                write_private_text(path, encoded)
        return value


def protect_legacy_mcp_files(system_root: Path) -> None:
    """Migrate discontinued whole-file stores without following a link or losing locked data."""

    def children(directory: Path, pattern: str):
        try:
            directory = checked_private_path(directory)
            if directory.is_dir():
                yield from directory.glob(pattern)
        except (FileNotFoundError, PrivateFileError):
            return

    def candidates():
        yield from children(system_root / "user-mcp", "*.json")
        for user in children(system_root / "user-secrets", "*"):
            yield from children(user / "private" / "mcp", "*.json")

    for item in candidates():
        try:
            path = checked_private_path(item)
            if path.is_file():
                read_protected_text(path, aad_scope="legacy_mcp")
        except (FileNotFoundError, PrivateFileError):
            continue
        except SecretUnavailable:
            get_vault().registry.record("legacy_mcp", item.name, "vault_locked")
