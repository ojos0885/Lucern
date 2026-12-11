"""Material registration for a source that was indexed into a knowledge base.

Why this module exists: retrieval citations identify a book by the knowledge
base that indexed it (``kb_name``), the path inside that KB (``document_key``)
and the sha256 of the file. The reader, however, only knows its own catalog,
whose material id *is* the leading 16 hex characters of that same sha256. A
book that was indexed for retrieval but never opened in the reader therefore
has no material record, and ``POST /workspaces`` correctly refuses the unknown
id with ``unknown reading materials`` — the click then dies with a toast even
though the bytes are right there.

The bridge is deterministic and uses the existing writer, not a second
ingestion path: resolve the KB file with the same access-checked resolver the
page preview uses, verify the citation digest against its bytes, then
``ReadingStore.ingest`` (idempotent on content, the same call the upload route
makes) and ``ReadingCatalogStore.register_manifest`` (the same call that
publishes an upload into the catalog). No model, no guessing from filenames:
zero matches or a digest mismatch fail closed with a reason the client can
explain.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from deeptutor.reading.models import ReadingError
from deeptutor.reading.store import ReadingStore

logger = logging.getLogger(__name__)

#: ``reading_materials.material_id`` is ``sha256(file)[:16]``; anything shorter
#: cannot identify a material unambiguously.
MIN_DIGEST_PREFIX = 12
FULL_DIGEST_LENGTH = 64

#: Reasons the client turns into a specific, actionable message. They are part
#: of the endpoint contract; unknown values must fall back to generic copy.
REASON_NOT_INDEXED = "not_indexed"
REASON_SOURCE_MISSING = "source_missing"
REASON_SOURCE_CHANGED = "source_changed"
REASON_NO_TEXT_LAYER = "no_text_layer"
REASON_INGEST_FAILED = "ingest_failed"


class MaterialUnavailable(Exception):
    """The citation names a source that cannot become a reading material."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail or reason


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
    except OSError as exc:
        raise MaterialUnavailable(
            REASON_SOURCE_MISSING, f"{path.name}: could not be read ({exc})"
        ) from exc
    return digest.hexdigest()


def _digest_matches_actual(actual: str, digest: str) -> bool:
    if len(digest) >= FULL_DIGEST_LENGTH:
        return actual == digest
    return actual.startswith(digest)


def _digest_matches(path: Path, digest: str) -> bool:
    return _digest_matches_actual(_sha256_file(path), digest)


def _expected_kb_file_digest(kb_name: str, document_key: str, source_path: Path) -> str:
    """Return the recorded ``file_hashes`` digest for ``document_key`` in ``kb_name``, if any."""
    import json

    metadata: dict[str, object] | None = None
    try:
        from deeptutor.multi_user.knowledge_access import resolve_kb_metadata

        candidate = resolve_kb_metadata(kb_name)
        if isinstance(candidate, dict) and isinstance(candidate.get("file_hashes"), dict):
            metadata = candidate
    except Exception:  # noqa: BLE001 - fall back to on-disk metadata.json check
        metadata = None

    if metadata is None and kb_name:
        try:
            from deeptutor.multi_user.knowledge_access import resolve_kb

            resource = resolve_kb(kb_name, require_write=False)
            on_disk_meta = resource.base_dir / resource.name / "metadata.json"
            if on_disk_meta.is_file():
                loaded = json.loads(on_disk_meta.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    metadata = loaded
        except Exception:  # noqa: BLE001 - fall back to path walk if KB not registered
            metadata = None

    normalized_key = str(document_key or "").strip().replace("\\", "/").lstrip("/")
    if (not isinstance(metadata, dict) or not isinstance(metadata.get("file_hashes"), dict)) and normalized_key:
        # Support direct filesystem / unit-test callers where resolve_kb_document_path
        # was resolved without full KnowledgeBaseManager registration.
        parts = [p for p in Path(normalized_key).parts if p not in ("", ".")]
        probe = source_path.parent
        for _ in range(len(parts)):
            probe = probe.parent
        candidate_meta = probe / "metadata.json"
        if probe.name != "raw" and candidate_meta.is_file():
            try:
                loaded = json.loads(candidate_meta.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    metadata = loaded
            except (OSError, ValueError):
                metadata = None

    if not isinstance(metadata, dict):
        return ""
    file_hashes = metadata.get("file_hashes")
    if not isinstance(file_hashes, dict):
        return ""

    lookup_keys = []
    for candidate in (
        document_key,
        normalized_key,
        Path(normalized_key).name if "/" not in normalized_key else "",
    ):
        if candidate and candidate not in lookup_keys:
            lookup_keys.append(candidate)
    for k in lookup_keys:
        raw_val = file_hashes.get(k)
        if isinstance(raw_val, str) and raw_val.strip():
            return raw_val.strip().lower()
    return ""


def _resolve_candidates(
    *, kb_name: str, document_key: str, digest: str, title: str
) -> list[tuple[str, str, Path]]:
    """Access-checked KB files that could be the citation's source.

    The cited KB and path are tried first. When that fails (a renamed KB, a
    moved document, or an old citation that never carried ``kb_name``), the
    content identity is authoritative: every KB whose ``file_hashes`` record
    this exact sha256 is asked for the same relative path. Ambiguity is not
    resolved by picking one — the caller sees no candidate and reports the
    file as missing, because opening the wrong book is worse than a toast.
    """
    from deeptutor.multi_user.knowledge_access import resolve_kb_document_path
    from deeptutor.reading.kb_link import knowledge_bases_for_digest

    candidates: list[tuple[str, str, Path]] = []
    seen: set[str] = set()

    def add(kb: str, key: str) -> None:
        if not kb or not key:
            return
        path = resolve_kb_document_path(kb, key)
        if path is None:
            return
        marker = str(path.resolve()).lower()
        if marker in seen:
            return
        seen.add(marker)
        candidates.append((kb, key, path))

    add(kb_name, document_key)
    if not candidates and digest:
        keys = [document_key, title] if document_key != title else [title]
        for kb in knowledge_bases_for_digest(title or document_key, digest):
            if kb == kb_name:
                continue
            for key in keys:
                add(kb, key)
    return candidates


def ensure_reading_material(
    *,
    kb_name: str = "",
    document_key: str = "",
    source_digest: str = "",
    title: str = "",
) -> dict[str, object]:
    """Register (or reuse) the reading material behind one citation.

    Returns ``{"available": True, "material_id": ..., ...}``. Raises
    :class:`MaterialUnavailable` with a stable ``reason`` when the source cannot
    be read; never raises for a material that simply already exists.
    """
    from deeptutor.reading.catalog_store import ReadingCatalogStore

    digest = str(source_digest or "").strip().lower()
    key = str(document_key or "").strip()
    kb = str(kb_name or "").strip()
    display_title = str(title or key or "").strip()

    if not (kb or key or digest):
        raise MaterialUnavailable(
            REASON_NOT_INDEXED, "The citation carries no knowledge-base source."
        )

    catalog = ReadingCatalogStore()
    store = ReadingStore(catalog.root)
    material_id = digest[:16] if len(digest) >= MIN_DIGEST_PREFIX else ""

    if material_id:
        from deeptutor.multi_user.learning_access import assert_learning_material

        assert_learning_material(material_id)

    # Already registered: a second click (or another page of the same book)
    # must not re-extract a 70 MB PDF, and a material whose extraction is gone
    # falls through to a re-ingest.
    if material_id and catalog.get_material(material_id) is not None:
        try:
            store.manifest(material_id)
        except Exception:  # noqa: BLE001 - missing extraction means re-ingest
            logger.info("reading kb import: material %s has no manifest", material_id)
        else:
            return {
                "available": True,
                "material_id": material_id,
                "reason": "",
                "reused": True,
            }

    candidates = _resolve_candidates(
        kb_name=kb, document_key=key, digest=digest, title=display_title
    )
    if not candidates:
        raise MaterialUnavailable(
            REASON_SOURCE_MISSING,
            f"The source file is not present in knowledge base {kb or '(unknown)'}.",
        )

    if digest:
        matches = [
            (candidate_kb, key_name, path)
            for candidate_kb, key_name, path in candidates
            if len(digest) >= MIN_DIGEST_PREFIX and _digest_matches(path, digest)
        ]
        if not matches:
            # A resolvable file whose bytes differ from the index is a stale index,
            # not a missing file; the fix is a re-index, so say that.
            raise MaterialUnavailable(
                REASON_SOURCE_CHANGED,
                f"{candidates[0][2].name}: the indexed digest does not match the file.",
            )
        if len(matches) > 1:
            # Same digest under several paths is still one content id; the first
            # candidate is the cited path, which is the one the learner clicked.
            logger.info(
                "reading kb import: %s matched %s candidate paths; using %s",
                digest[:16],
                len(matches),
                matches[0][2],
            )
        source_kb, source_key, source_path = matches[0]
    else:
        source_kb, source_key, source_path = candidates[0]
        actual_digest = _sha256_file(source_path)
        expected_digest = _expected_kb_file_digest(source_kb, source_key, source_path)
        if expected_digest and not _digest_matches_actual(actual_digest, expected_digest):
            raise MaterialUnavailable(
                REASON_SOURCE_CHANGED,
                f"{source_path.name}: the indexed digest does not match the file.",
            )
        material_id = actual_digest[:16]
        from deeptutor.multi_user.learning_access import assert_learning_material

        assert_learning_material(material_id)
        if catalog.get_material(material_id) is not None:
            try:
                store.manifest(material_id)
            except Exception:  # noqa: BLE001 - missing extraction means re-ingest
                logger.info("reading kb import: material %s has no manifest", material_id)
            else:
                return {
                    "available": True,
                    "material_id": material_id,
                    "reason": "",
                    "reused": True,
                }
    filename = Path(source_key).name or source_path.name
    try:
        manifest = store.ingest(source_path, filename=filename)
    except ReadingError as exc:
        message = str(exc)
        if "no readable text" in message.lower() or "scanned" in message.lower():
            raise MaterialUnavailable(REASON_NO_TEXT_LAYER, message) from exc
        raise MaterialUnavailable(REASON_INGEST_FAILED, message) from exc
    except OSError as exc:
        raise MaterialUnavailable(REASON_SOURCE_MISSING, str(exc)) from exc

    if int(getattr(manifest, "unit_count", 0) or 0) <= 0:
        raise MaterialUnavailable(
            REASON_NO_TEXT_LAYER,
            f"{filename}: extraction produced no readable units.",
        )

    record = catalog.register_manifest(manifest)
    logger.info(
        "reading kb import: registered %s from KB %s (%s)",
        record.material_id,
        source_kb,
        source_key,
    )
    return {
        "available": True,
        "material_id": record.material_id,
        "reason": "",
        "reused": False,
    }


__all__ = [
    "MaterialUnavailable",
    "REASON_INGEST_FAILED",
    "REASON_NOT_INDEXED",
    "REASON_NO_TEXT_LAYER",
    "REASON_SOURCE_CHANGED",
    "REASON_SOURCE_MISSING",
    "ensure_reading_material",
]
