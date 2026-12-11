"""Account-scoped observations, separate from credentials and the usage ledger."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile

from deeptutor.multi_user.paths import get_owner_path_service
from deeptutor.services.settings.interface_settings import _settings_lock


class FundsConflict(ValueError):
    pass


class FundsUnavailable(RuntimeError):
    pass


def store_path() -> Path:
    return get_owner_path_service().get_user_root() / "provider-funds.json"


def read_store(path: Path) -> dict:
    if not path.exists():
        return {"schema_version": 1, "entries": {}}
    try:
        if path.stat().st_size > 4_000_000:
            raise ValueError("oversized")
        value = json.loads(path.read_bytes())
        if not isinstance(value, dict) or value.get("schema_version") != 1 or not isinstance(value.get("entries"), dict):
            raise ValueError("schema")
        return value
    except (OSError, ValueError, TypeError) as exc:
        raise FundsUnavailable("funds_store_unavailable") from exc


@contextmanager
def _write_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with _settings_lock(path), path.with_suffix(".lock").open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def update_store(path: Path, mutate) -> dict:
    """CAS callers run under both process and file locks; corruption is retained."""
    try:
        with _write_lock(path):
            value = read_store(path)
            mutate(value)
            raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            if len(raw.encode()) > 4_000_000:
                raise FundsUnavailable("funds_store_full")
            fd, temporary = tempfile.mkstemp(prefix=".provider-funds-", suffix=".tmp", dir=path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf8") as handle:
                    handle.write(raw)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, path)
            finally:
                Path(temporary).unlink(missing_ok=True)
            return value
    except OSError as exc:
        raise FundsUnavailable("funds_store_unavailable") from exc


def entry_for(value: dict, identity: str, revision: str) -> dict:
    entry = value["entries"].get(identity)
    if entry is not None and (not isinstance(entry, dict) or not isinstance(entry.get("revision"), str)):
        raise FundsUnavailable("funds_store_unavailable")
    if entry is None or entry["revision"] != revision:
        return {"revision": revision, "version": 0, "official": None, "attempt": None, "snapshot": None, "budget": None, "receipts": []}
    if type(entry.get("version")) is not int or entry["version"] < 0:
        raise FundsUnavailable("funds_store_unavailable")
    return entry
