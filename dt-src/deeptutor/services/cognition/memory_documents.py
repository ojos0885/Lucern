"""Account-wide Markdown with workspace-private entries in the same logical slot."""

from __future__ import annotations

import hashlib
import json
import re

from deeptutor.services.file_io import atomic_write_text, file_write_lock


def shared_slot(path):
    return path.parent.name == "L3" and path.stem in {"preferences", "profile"}


def _overlay(path, key):
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("Invalid workspace memory journal")
    return path.parent.parent / "workspaces" / key / "conceptual" / path.name


def workspace_key(workspace):
    return hashlib.sha256(workspace.encode()).hexdigest()


def scoped_slot(path, workspace):
    return _overlay(path, workspace_key(workspace))


def _read(path):
    return path.read_text(encoding="utf8") if path.is_file() else ""


def _intent(path):
    return path.with_suffix(".pending.json")


def _apply_intent(path):
    pending = _intent(path)
    if not pending.is_file():
        return
    data = json.loads(pending.read_text(encoding="utf8"))
    if not isinstance(data, dict) or not all(
        isinstance(data.get(k), str) for k in ("workspace_key", "general", "local")
    ):
        raise ValueError("Invalid workspace memory journal")
    target = _overlay(path, data["workspace_key"])
    atomic_write_text(target, data["local"])
    atomic_write_text(path, data["general"])
    pending.unlink()


def _document(raw):
    from deeptutor.services.memory.document import Entry, parse
    from deeptutor.services.memory.ids import new_entry_id

    doc = parse(raw, adopt_plain_bullets=True)
    # Preserve plain workbench prose when a structured edit first partitions it.
    for line in raw.splitlines():
        value = line.strip()
        if value and not value.startswith(("#", "- ", "<!--", "[^", "---")):
            doc.section_entries("Notes").append(Entry(new_entry_id(), "Notes", value, []))
    return doc


def _combine(general, local):
    from deeptutor.services.memory.document import serialize

    if not local.strip():
        return general
    if not general.strip():
        return local
    result = _document(general)
    for name, entries in _document(local).sections:
        result.section_entries(name).extend(entries)
    return serialize(result)


def _legacy_unpartitioned(path):
    return path.is_file() and not path.with_suffix(".scope-v1").is_file()


def _partition_legacy(path, scope, conn):
    # Old account files have no workspace. Their conceptual entries belong to
    # the account's original workspace, including when another workspace opens first.
    from dataclasses import replace

    from deeptutor.services.cognition.memory_claims import _names

    if _legacy_unpartitioned(path):
        default = replace(scope, workspace="default")
        write_document_locked(
            path, _read(path), default, _names(conn, default), preserve_scoped=True
        )
        atomic_write_text(path.with_suffix(".scope-v1"), "1")


def _read_locked(path, workspace, *, general_only=False, scope=None, conn=None):
    if not shared_slot(path):
        return _read(path)
    _apply_intent(path)
    if scope is not None and conn is not None:
        _partition_legacy(path, scope, conn)
    general = _read(path)
    return general if general_only else _combine(general, _read(scoped_slot(path, workspace)))


def read_document(path, *, general_only=False):
    from contextlib import nullcontext

    from deeptutor.services.cognition.identity import scope_keys
    from deeptutor.services.cognition.memory_claims import MemoryScope

    if not shared_slot(path):
        return _read(path)
    _, workspace = scope_keys(None, None)
    if (
        not path.is_file()
        and not scoped_slot(path, workspace).is_file()
        and not _intent(path).is_file()
    ):
        return ""
    scope = MemoryScope.current() if _legacy_unpartitioned(path) else None
    # As in the write path, acquire a database writer before the inter-process file lock.
    with scope.connect() if scope else nullcontext(None) as conn:
        if conn is not None:
            conn.execute("BEGIN IMMEDIATE")
        with file_write_lock(path):
            return _read_locked(path, workspace, general_only=general_only, scope=scope, conn=conn)


def write_document_locked(path, raw, scope, names, *, preserve_scoped=False):
    from deeptutor.services.cognition.memory_claims import classify, match_concepts
    from deeptutor.services.memory.document import Document, serialize

    if not shared_slot(path):
        atomic_write_text(path, raw)
        return
    local_path = scoped_slot(path, scope.workspace)
    local_before = _document(_read(local_path))
    existing = {e.id for e in local_before.all_entries()}
    proposed = _document(raw)
    general = Document(title=proposed.title)
    local = Document(title=proposed.title)
    for name, entries in proposed.sections:
        for e in entries:
            scoped = (
                e.id in existing
                or classify(e.text, "L3", path.stem).polarity != "neutral"
                or match_concepts(names, e.text)
                or any(
                    ref.startswith(("reading:", "quiz:", "mastery:")) or ":ws:" in ref
                    for ref in e.refs
                )
            )
            (local if scoped else general).section_entries(name).append(e)
    if preserve_scoped:
        ids = {e.id for e in proposed.all_entries()}
        for entry in local_before.all_entries():
            if entry.id not in ids:
                local.section_entries(entry.section).append(entry)
    if not existing and not local.all_entries():
        atomic_write_text(path, raw)
        if not path.with_suffix(".scope-v1").exists():
            atomic_write_text(path.with_suffix(".scope-v1"), "1")
        return
    shared_text = serialize(general) if general.all_entries() else ""
    scoped_text = serialize(local) if local.all_entries() else ""
    data = {
        "workspace_key": workspace_key(scope.workspace),
        "general": shared_text,
        "local": scoped_text,
    }
    atomic_write_text(_intent(path), json.dumps(data, ensure_ascii=False))
    _apply_intent(path)
    if not path.with_suffix(".scope-v1").exists():
        atomic_write_text(path.with_suffix(".scope-v1"), "1")
