"""Objective link from a reading material to the knowledge base indexed from it.

Why this module exists (L1): a conversation opened from the reader already
*knows* what the learner is reading — the reading catalog records the material
on the session, and the material records its ``filename`` and ``source_hash``.
What it does **not** record is the knowledge base that same file was indexed
into, so a reading companion turn used to arrive with ``knowledge_bases: []``
and fell back to the L0 guard / filesystem hunt even though the book was open
two panes away.

The link is not guessed: a knowledge base writes the sha256 of every ingested
file into ``<kb>/metadata.json`` → ``file_hashes``. The reading material keeps
the same digest (as ``source_hash``, truncated to its 16-hex material id), so a
hash-prefix match is an exact content identity, not a filename heuristic.

Fail closed on purpose. Zero matches, several matches, unreadable metadata or a
material without a digest all resolve to ``None`` — the turn then behaves
exactly as it did before L1 (L0 guard), because a wrong knowledge base is worse
than a missing one.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from deeptutor.services.rag.memory_governor import GovernedCache

logger = logging.getLogger(__name__)

#: A material id is the 16-hex prefix of the file's sha256. Refuse shorter
#: digests: a 6-character prefix could collide across a large library.
_MIN_HASH_PREFIX = 12

#: ``(path, size, mtime_ns) -> sha256``. Raw files never change in place (a
#: re-upload becomes a new material), so the key is enough to stay correct.
_RAW_HASH_CACHE = GovernedCache(capacity=512, location=lambda key: key[0])


def _knowledge_bases_root() -> Path:
    from deeptutor.services.path_service import get_path_service

    return get_path_service().get_knowledge_bases_root()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def _raw_file_digest(path: Path) -> str:
    try:
        stat = path.stat()
    except OSError:
        return ""
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    with _RAW_HASH_CACHE.lock:
        cached = _RAW_HASH_CACHE.get(key)
        epoch = _RAW_HASH_CACHE.generation
    if cached:
        return cached
    try:
        digest = _sha256_file(path)
    except OSError:
        return ""
    with _RAW_HASH_CACHE.lock:
        if epoch == _RAW_HASH_CACHE.generation:
            _RAW_HASH_CACHE[key] = digest
    return digest


def _metadata_hashes(kb_dir: Path) -> dict[str, str]:
    """The ``file_hashes`` map a KB writes for its ingested documents."""
    metadata = kb_dir / "metadata.json"
    try:
        with open(metadata, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    hashes = data.get("file_hashes") if isinstance(data, dict) else None
    if not isinstance(hashes, dict):
        return {}
    return {
        str(name): str(value).strip().lower()
        for name, value in hashes.items()
        if isinstance(value, str) and value.strip()
    }


def _raw_matches(kb_dir: Path, filename: str) -> str:
    """Digest of the KB's raw copy of ``filename``, when it has one.

    The incremental-add path is the only writer of ``file_hashes``; a KB built
    through the create path carries none, but its ``raw/`` tree still holds the
    original bytes. Hashing that copy (cached by stat) is the same identity test
    without trusting a filename alone.
    """
    raw = kb_dir / "raw"
    if not raw.is_dir() or not filename:
        return ""
    try:
        candidates = [
            path
            for path in raw.rglob(filename)
            if path.is_file() and path.name == filename
        ]
    except OSError:
        return ""
    if len(candidates) != 1:
        # Missing, or the same name appears twice with different content: the
        # name alone cannot decide, so this path gives up.
        return ""
    return _raw_file_digest(candidates[0])


def knowledge_bases_for_digest(filename: str, source_hash: str) -> list[str]:
    """Every local KB whose ingested bytes match ``(filename, source_hash)``.

    Pure filesystem read; no index is opened and nothing is written. Ordered by
    KB name so callers stay deterministic.
    """
    prefix = str(source_hash or "").strip().lower()
    if len(prefix) < _MIN_HASH_PREFIX:
        return []
    root = _knowledge_bases_root()
    if not root.is_dir():
        return []
    matches: list[str] = []
    for kb_dir in sorted(root.iterdir(), key=lambda path: path.name):
        if not kb_dir.is_dir():
            continue
        hashes = _metadata_hashes(kb_dir)
        matched = any(
            digest.startswith(prefix) for digest in hashes.values()
        )
        if not matched:
            raw_digest = _raw_matches(kb_dir, str(filename or "").strip())
            matched = bool(raw_digest) and raw_digest.startswith(prefix)
        if matched:
            matches.append(kb_dir.name)
    return matches


def material_identity(material_id: str) -> tuple[str, str] | None:
    """``(filename, source_hash)`` for one reading material, or ``None``."""
    material = str(material_id or "").strip()
    if not material:
        return None
    try:
        from deeptutor.reading.catalog_store import ReadingCatalogStore
        from deeptutor.reading.store import ReadingStore

        catalog = ReadingCatalogStore()
        manifest = ReadingStore(catalog.root).manifest(material)
    except Exception:
        logger.debug("reading kb link: material %s unreadable", material, exc_info=True)
        return None
    return (
        str(manifest.filename or ""),
        str(manifest.source_hash or "").strip().lower(),
    )


def knowledge_base_for_material(material_id: str) -> str | None:
    """The single knowledge base indexed from this material, if there is one."""
    identity = material_identity(material_id)
    if identity is None:
        return None
    filename, source_hash = identity
    matches = knowledge_bases_for_digest(filename, source_hash)
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        logger.info(
            "reading kb link: material %s is indexed in several KBs (%s); not inheriting",
            material_id,
            ", ".join(matches),
        )
    return None


def reading_material_for_session(session_id: str) -> str | None:
    """The material a chat session is reading, straight from the reading catalog.

    ``reading_workspace_sessions`` records the material the conversation was
    opened on; a session row without one falls back to the workspace's active
    material. Neither is inferred from the transcript.
    """
    session = str(session_id or "").strip()
    if not session:
        return None
    try:
        from deeptutor.reading.catalog_store import ReadingCatalogStore

        catalog = ReadingCatalogStore()
        context = catalog.session_material(session)
    except Exception:
        logger.debug(
            "reading kb link: no reading workspace for session %s", session, exc_info=True
        )
        return None
    if not context:
        return None
    workspace_id, material_id = context
    if material_id:
        return material_id
    if not workspace_id:
        return None
    try:
        workspace = catalog.get_workspace(workspace_id)
    except Exception:
        return None
    return str(getattr(workspace, "active_material_id", "") or "") or None


__all__ = [
    "knowledge_base_for_material",
    "knowledge_bases_for_digest",
    "material_identity",
    "reading_material_for_session",
]
