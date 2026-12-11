"""Serialize credential-file updates against other writers and vault-key rotation."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import stat
import threading

from deeptutor.utils.file_lock import exclusive_lock
from deeptutor.utils.secret_files import (
    PrivateFileError,
    checked_private_path,
    ensure_private_directory,
)
from deeptutor.utils.secrets_vault import (
    PREFIX,
    REDACTED,
    SecretUnavailable,
    VaultConflictError,
    ciphertext_kid,
    get_vault,
    key_id,
)

_HELD = threading.local()


@contextmanager
def credential_file_lock(path: Path):
    """Reentrant per thread, with the same native sibling lock in every process."""
    path = checked_private_path(path)
    lock = checked_private_path(path.with_name("." + path.name + ".lock"))
    for item in (path, lock):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise PrivateFileError("Credential files and locks must be regular single-link files")
    held = getattr(_HELD, "paths", None)
    if held is None:
        held = _HELD.paths = set()
    if lock in held:
        yield
        return
    ensure_private_directory(path.parent)
    with exclusive_lock(lock):
        held.add(lock)
        try:
            yield
        finally:
            held.remove(lock)


class CredentialWrite:
    """Track only newly encrypted values in one business-file write."""

    def __init__(self):
        self.vault = get_vault()
        self._kids = set()
        self._resolved = set()

    def require_unlocked(self):
        """Bind explicit deletions of credential-bearing records to the active key."""
        with self.vault._lock:
            self._kids.add(key_id(self.vault._key_for()))

    def track(self, stored, *, previous=None):
        kid = ciphertext_kid(stored)
        if kid and stored != previous:
            self._kids.add(kid)
        return stored

    def seal_field(self, value, *, previous, supplied, aad_scope, file, field, clear=False):
        if supplied and value == "***" and previous is None:
            return ""
        if supplied and not value and previous and not clear:
            # A safe in-memory read of an opaque retained credential is an empty string.
            # Saving an unrelated non-secret change must preserve the only stored copy.
            try:
                self.vault.unseal(previous, aad_scope=aad_scope)
            except SecretUnavailable:
                return previous
        encoded = self.vault.seal_field(
            value, previous=previous, supplied=supplied, aad_scope=aad_scope, file=file, field=field
        )
        if encoded != previous:
            self._resolved.add((file, field))
        return self.track(encoded, previous=previous)

    @contextmanager
    def publish_guard(self):
        if self._kids:
            # Python and Electron envelope mutations acquire this same sibling lock.
            with self.vault._lock, credential_file_lock(self.vault.path):
                if self._kids != {key_id(self.vault._key_for())}:
                    raise VaultConflictError("The vault key changed before writing credentials")
                yield
        else:
            yield
        for file, field in self._resolved:
            self.vault.registry.discard(file, field)


def opaque(value):
    return isinstance(value, str) and (
        value.startswith(("lucern-vault:", "lucern-dpapi:", "enc:")) or value == REDACTED
    )


def _items(previous, proposed):
    """Match identified records by ID and scalar array items by their original position."""
    previous = previous if isinstance(previous, list) else []
    indexed = {
        item["id"]: item
        for item in previous
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]
    }
    for index, value in enumerate(proposed):
        if isinstance(value, dict) and isinstance(value.get("id"), str) and value["id"]:
            old = indexed.get(value["id"])
            if (
                old is None
                and index < len(previous)
                and isinstance(previous[index], dict)
                and not previous[index].get("id")
            ):
                old = previous[index]
            yield value, old, "[id=" + value["id"] + "]"
        else:
            old = previous[index] if index < len(previous) else None
            if isinstance(value, dict) and isinstance(old, dict) and old.get("id"):
                # A new record without an ID cannot pick up another profile's key by position.
                old = None
            yield value, old, "[" + str(index) + "]"


class CredentialTree:
    """Transform private leaves while retaining raw unavailable fields through normalization."""

    def __init__(self, aad_scope, file, *, private_field: Callable[[tuple[str, ...], str], bool]):
        self.scope = aad_scope
        self.file = file
        self.private_field = private_field
        self.needs_migration = False

    def decode(self, raw):
        vault = get_vault()

        def visit(path, value):
            if isinstance(value, dict):
                return {k: visit((*path, k), v) for k, v in value.items()}
            if isinstance(value, list):
                return [visit((*path, key), v) for v, _, key in _items([], value)]
            if isinstance(value, str) and (self.private_field(path, value) or opaque(value)):
                text = vault.read_field(
                    value, aad_scope=self.scope, file=self.file, field=".".join(path)
                )
                if text and not value.startswith(PREFIX):
                    self.needs_migration = True
                return text
            return value

        self.needs_migration = False
        return visit((), raw)

    def has_credentials(self, value, path=()):
        if isinstance(value, dict):
            return any(self.has_credentials(v, (*path, k)) for k, v in value.items())
        if isinstance(value, list):
            return any(self.has_credentials(v, (*path, key)) for v, _, key in _items([], value))
        return (
            isinstance(value, str)
            and bool(value)
            and (self.private_field(path, value) or opaque(value))
        )

    def encode(self, proposed, previous, *, write: CredentialWrite):
        def retain(path, old):
            if isinstance(old, dict):
                return {k: retain((*path, k), v) for k, v in old.items()}
            if isinstance(old, list):
                return [retain((*path, key), v) for v, _, key in _items([], old)]
            if isinstance(old, str) and old and old != REDACTED and not old.startswith(PREFIX):
                text = write.vault.read_field(
                    old, aad_scope=self.scope, file=self.file, field=".".join(path)
                )
                if text:
                    return write.seal_field(
                        text,
                        previous=old,
                        supplied=True,
                        aad_scope=self.scope,
                        file=self.file,
                        field=".".join(path),
                    )
            return deepcopy(old)

        def visit(path, value, prior):
            if isinstance(value, dict):
                old = prior if isinstance(prior, dict) else {}
                out = {k: visit((*path, k), v, old.get(k)) for k, v in value.items()}
                # A record still present can omit a secret leaf (notably nested headers).
                for k in old.keys() - value.keys():
                    leaf = old[k]
                    if self.private_field(
                        (*path, k), leaf if isinstance(leaf, str) else ""
                    ) or opaque(leaf):
                        out[k] = retain((*path, k), leaf)
                    elif self.has_credentials(leaf, (*path, k)):
                        try:
                            write.require_unlocked()
                        except SecretUnavailable:
                            out[k] = deepcopy(leaf)
                return out
            if isinstance(value, list):
                compared = list(_items(prior, value))
                if isinstance(prior, list):
                    retained = {id(old) for _, old, _ in compared}
                    if any(
                        id(old) not in retained and self.has_credentials(old, path) for old in prior
                    ):
                        write.require_unlocked()
                return [visit((*path, key), v, old) for v, old, key in compared]
            if (
                value is None
                and isinstance(prior, (dict, list))
                and self.has_credentials(prior, path)
            ):
                write.require_unlocked()
            if value is None and opaque(prior):
                return prior
            if isinstance(value, str) and (
                self.private_field(path, value) or opaque(prior) or opaque(value)
            ):
                return write.seal_field(
                    value,
                    previous=prior,
                    supplied=True,
                    aad_scope=self.scope,
                    file=self.file,
                    field=".".join(path),
                )
            return value

        return visit((), proposed, previous)
