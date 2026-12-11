"""Private JSON boundaries for runtime settings and external knowledge-base credentials."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from urllib.parse import urlsplit

from deeptutor.runtime.home import get_runtime_data_root
from deeptutor.utils.secret_files import (
    checked_private_path,
    ensure_private_directory,
    ensure_private_file,
    write_private_text,
)
from deeptutor.utils.secrets_vault import REDACTED, VaultIntegrityError, get_vault
from deeptutor.utils.vault_fields import CredentialWrite, credential_file_lock

_ABSENT = object()
_FIELDS = {
    "ima": [("api_key",)],
    "llamaindex": [("reranker_api_key",), ("reranker_api_url",)],
    "lightrag_server": [("api_key",), ("server_url",)],
    "integrations": [("turn_coordination", "redis_url")],
    "document_parsing": [
        ("engines", "mineru", "api_token"),
        ("engines", "docling", "api_token"),
        ("engines", "mineru", "api_base_url"),
        ("engines", "docling", "api_base_url"),
    ],
}
PRIVATE_RUNTIME = frozenset(_FIELDS) | {"auth"}


def _label(path: Path) -> str:
    try:
        return path.relative_to(get_runtime_data_root()).as_posix()
    except ValueError:
        return path.name


def _get(tree, keys):
    for key in keys:
        if not isinstance(tree, dict) or key not in tree:
            return _ABSENT
        tree = tree[key]
    return tree


def _put(tree, keys, value):
    for key in keys[:-1]:
        child = tree.get(key)
        if not isinstance(child, dict):
            child = tree[key] = {}
        tree = child
    tree[keys[-1]] = value


def _effective(domain, path, tree):
    if domain == "document_parsing" and path[:2] == ("engines", "mineru") and path[-1] in tree:
        return (path[-1],)
    return path


def _fields(domain, tree):
    if domain == "kb_config":
        entries = tree.get("knowledge_bases")
        if isinstance(entries, dict):
            return [
                ("knowledge_bases", key, "api_key")
                for key, value in entries.items()
                if isinstance(value, dict)
            ]
        return []
    return _FIELDS.get(domain, ())


def _private(path, value):
    if not path[-1].endswith("_url"):
        return True
    if not isinstance(value, str):
        return False
    if value.startswith(("lucern-vault:", "lucern-dpapi:", "enc:")) or value in {REDACTED, "***"}:
        return True
    try:
        return "@" in urlsplit(value).netloc
    except ValueError:
        return "@" in value


def _raw(path: Path) -> dict:
    checked_private_path(path)
    if not path.exists():
        return {}
    ensure_private_file(path)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeError, ValueError):
        raise VaultIntegrityError("Private settings JSON is unreadable") from None
    if not isinstance(value, dict):
        raise VaultIntegrityError("Private settings JSON is not an object")
    return value


class _Fields:
    def __init__(self, path, raw):
        self.domain = path.stem
        self.scope = (
            "kb_config" if self.domain == "kb_config" else "runtime_settings:" + self.domain
        )
        self.file = _label(path)
        self.raw = raw
        self.vault = get_vault() if self.domain != "auth" else None
        self.blocked = set()
        self.plain = deepcopy(raw)
        for keys in _fields(self.domain, raw):
            location = _effective(self.domain, keys, raw)
            old = _get(raw, location)
            if old is _ABSENT or not _private(keys, old):
                continue

            def decode(value, pointer):
                text = self.vault.read_field(
                    value, aad_scope=self.scope, file=self.file, field=pointer
                )
                if value and not text:
                    self.blocked.add(keys)
                return text

            pointer = ".".join(keys)
            if isinstance(old, list) and keys == ("engines", "mineru", "api_token"):
                result = [decode(value, f"{pointer}[{index}]") for index, value in enumerate(old)]
            else:
                result = decode(old, pointer)
            _put(self.plain, location, result)

    def project(self, defaults, normalizer):
        public = normalizer({**deepcopy(defaults), **deepcopy(self.plain)})
        for keys in self.blocked:
            # Existing normalizers may supply a default URL or drop unavailable list slots.
            _put(public, keys, _get(self.plain, _effective(self.domain, keys, self.plain)))
        return public

    def encode(self, proposed, supplied, write, *, migrating=False):
        stored = deepcopy(proposed)
        for keys in _fields(self.domain, proposed):
            current = _get(proposed, keys)
            if current is _ABSENT:
                continue
            old = _get(self.raw, _effective(self.domain, keys, self.raw))
            old = None if old is _ABSENT else old
            visible = _get(self.plain, _effective(self.domain, keys, self.plain))
            explicit = _get(supplied, _effective(self.domain, keys, supplied))
            if not (_private(keys, old) or _private(keys, current)):
                continue
            if keys in self.blocked and (
                explicit is _ABSENT
                or not explicit
                or explicit == visible
                or (isinstance(visible, list) and explicit == [v for v in visible if v])
            ):
                _put(stored, keys, old)
                continue
            if explicit is _ABSENT and old is not None and not migrating:
                # Unsupplied credential fields retain their existing values on partial saves.
                current = visible
            if current in ("***", REDACTED):
                _put(stored, keys, old if old is not None else "")
                continue
            if not _private(keys, current):
                if old and _private(keys, old):
                    # A changed public endpoint is an explicit credential replacement.
                    write.seal_field(
                        "",
                        previous=old,
                        supplied=True,
                        clear=True,
                        aad_scope=self.scope,
                        file=self.file,
                        field=".".join(keys),
                    )
                continue
            pointer = ".".join(keys)

            def seal(value, previous, field):
                return write.seal_field(
                    value,
                    previous=previous,
                    supplied=True,
                    aad_scope=self.scope,
                    file=self.file,
                    field=field,
                )

            if isinstance(current, list) and keys == ("engines", "mineru", "api_token"):
                previous = old if isinstance(old, list) else []
                encoded = [
                    seal(value, previous[i] if i < len(previous) else None, f"{pointer}[{i}]")
                    for i, value in enumerate(current)
                ]
            else:
                encoded = seal(current, old, pointer)
            _put(stored, keys, encoded)
        return stored


def _write(path, payload, transaction):
    with transaction.publish_guard():
        write_private_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def runtime_document(path, defaults, normalizer, changes=None):
    """Read/migrate or save a private document under its cross-process lock."""
    ensure_private_directory(path.parent)
    with credential_file_lock(path):
        try:
            raw = _raw(path)
        except VaultIntegrityError:
            get_vault().registry.record(_label(path), "$", "vault_locked")
            if changes is not None:
                raise
            return normalizer(deepcopy(defaults))
        fields = _Fields(path, raw)
        public = fields.project(defaults, normalizer)
        if changes is not None:
            proposed = normalizer({**deepcopy(defaults), **deepcopy(changes)})
        else:
            proposed = public
        transaction = CredentialWrite()
        encoded = fields.encode(proposed, changes or {}, transaction, migrating=changes is None)
        if not path.exists() or encoded != raw:
            _write(path, encoded, transaction)
        if changes is not None:
            public = _Fields(path, encoded).project(defaults, normalizer)
        if fields.vault:
            fields.vault.registry.discard(fields.file, "$")
        return public


def read_kb_config(path):
    if not path.exists():
        return {}
    with credential_file_lock(path):
        try:
            raw = _raw(path)
        except VaultIntegrityError:
            get_vault().registry.record(_label(path), "$", "vault_locked")
            return {}
        fields = _Fields(path, raw)
        transaction = CredentialWrite()
        encoded = fields.encode(fields.plain, {}, transaction, migrating=True)
        if encoded != raw:
            _write(path, encoded, transaction)
        fields.vault.registry.discard(fields.file, "$")
        return fields.plain


def _merge_changed(latest, previous, proposed):
    """Apply the caller's field edits to the latest snapshot, including explicit removals."""
    if not all(isinstance(node, dict) for node in (latest, previous, proposed)):
        return deepcopy(latest if previous == proposed else proposed)
    merged = deepcopy(latest)
    for key in previous.keys() - proposed.keys():
        merged.pop(key, None)
    for key, value in proposed.items():
        if key not in previous:
            merged[key] = deepcopy(value)
        elif value != previous[key]:
            merged[key] = _merge_changed(latest.get(key), previous[key], value)
    return merged


def write_kb_config(path, proposed, *, previous):
    ensure_private_directory(path.parent)
    with credential_file_lock(path):
        raw = _raw(path)
        fields = _Fields(path, raw)
        merged = _merge_changed(fields.plain, previous, proposed) if raw else deepcopy(proposed)
        transaction = CredentialWrite()
        encoded = fields.encode(merged, merged, transaction)
        if encoded != raw or not path.exists():
            _write(path, encoded, transaction)
        return _Fields(path, encoded).plain
