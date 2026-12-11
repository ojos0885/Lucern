"""Reuse page-located parser output without OCR, model calls or index writes.

Legacy parse caches use a short content hash. The published page catalog binds
that cache signature to the full PDF digest and physical page count. Both the
uploaded bytes and the access-checked KB original must match that full digest.
Ingestion, page repair and outline restoration all use the same verified snapshot.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial
import hashlib
import json
import logging
from pathlib import Path
import re
from typing import Any

from fastapi import HTTPException

from deeptutor.reading.headings import derive_indexed_outline
from deeptutor.reading.models import OutlineEntry

logger = logging.getLogger(__name__)
MAX_CATALOG_BYTES = 8 * 1024 * 1024
MAX_BLOCKS_BYTES = 32 * 1024 * 1024
MAX_PAGE_CHARS = 100_000


@dataclass(frozen=True)
class CachedPages:
    pages: tuple[str, ...]
    source_digest: str
    parser_signature: str
    kb_ref: str
    document_key: str
    outline: tuple[OutlineEntry, ...] = ()


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _json(path: Path, root: Path, maximum: int, expected_digest: str | None = None) -> Any:
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Parser evidence escaped its owned directory")
    with path.open("rb") as handle:
        raw = handle.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("Parser evidence exceeds the bounded reader input")
    if expected_digest is not None and hashlib.sha256(raw).hexdigest() != expected_digest:
        raise ValueError("Cached page text does not match the completed parse")
    return json.loads(raw)


def _document_contract(rows: list[dict], digest: str, page_count: int) -> tuple[str, str] | None:
    """A complete physical-page catalog, never inferred from printed labels."""
    if len(rows) != page_count or page_count <= 0:
        return None
    keys, signatures, indices = set(), set(), set()
    for row in rows:
        key, index, signature = (
            row.get("document_key"),
            row.get("page_index"),
            row.get("parser_signature"),
        )
        if (
            row.get("source_digest") != digest
            or type(row.get("source_schema_version")) is not int
            or row["source_schema_version"] != 1
            or type(row.get("page_count")) is not int
            or row["page_count"] != page_count
            or type(index) is not int
            or not 0 <= index < page_count
            or index in indices
            or not isinstance(signature, str)
            or re.fullmatch(r"[0-9a-f]{16,64}", signature) is None
            or not isinstance(key, str)
            or not key.lower().endswith(".pdf")
            or "\\" in key
            or ":" in key
            or key.startswith("/")
            or any(part in {"", ".", ".."} for part in key.split("/"))
            or any(ord(c) < 32 for c in key)
            or row.get("page_status") not in {"searchable", "needs_ocr"}
        ):
            return None
        keys.add(key)
        signatures.add(signature)
        indices.add(index)
    if len(keys) != 1 or len(signatures) != 1:
        return None
    return next(iter(keys)), next(iter(signatures))


def _page_text(blocks: Any, page_count: int, *, include_furniture: bool = False) -> tuple[str, ...] | None:
    from deeptutor.services.rag.source_pages import is_page_furniture, page_block_text

    if not isinstance(blocks, list) or len(blocks) > 200_000:
        return None
    grouped: list[list[str]] = [[] for _ in range(page_count)]
    sizes = [0] * page_count
    for block in blocks:
        if not isinstance(block, dict):
            return None
        index = block.get("page_idx", block.get("page_index"))
        # Unlocated parser fragments are not assigned to a guessed page.
        if index is None:
            continue
        if type(index) is not int or not 0 <= index < page_count:
            return None
        if (
            "page_idx" in block
            and "page_index" in block
            and (type(block["page_index"]) is not int or block["page_index"] != index)
        ):
            return None
        if not include_furniture and is_page_furniture(block):
            continue
        text = page_block_text(block)
        # Preserve empty located blocks too: the indexing path keeps their
        # paragraph separators, which can matter for quotes and math markup.
        sizes[index] += len(text) + 2
        if sizes[index] > MAX_PAGE_CHARS:
            return None
        grouped[index].append(text)
    return tuple("\n\n".join(parts).strip() for parts in grouped)


def _from_resource(resource: Any, kb_ref: str, digest: str, page_count: int) -> list[CachedPages]:
    from deeptutor.multi_user.knowledge_access import resolve_kb_document_path
    from deeptutor.services.parsing import cache
    from deeptutor.services.rag.index_versioning import resolve_storage_dir_for_read

    base = Path(resource.base_dir).resolve()
    kb_dir = base / resource.name
    if not kb_dir.resolve().is_relative_to(base):
        return []
    storage = resolve_storage_dir_for_read(kb_dir, None)
    if storage is None:
        return []
    catalog = _json(Path(storage) / "source_pages.json", kb_dir, MAX_CATALOG_BYTES)
    if (
        not isinstance(catalog, dict)
        or type(catalog.get("schema_version")) is not int
        or catalog["schema_version"] != 1
    ):
        return []
    pages = catalog.get("pages")
    if not isinstance(pages, list):
        return []
    groups: dict[str, list[dict]] = {}
    for row in pages:
        if (
            isinstance(row, dict)
            and row.get("source_digest") == digest
            and isinstance(row.get("document_key"), str)
        ):
            groups.setdefault(row["document_key"], []).append(row)
    results = []
    for rows in groups.values():
        contract = _document_contract(rows, digest, page_count)
        if contract is None:
            continue
        key, signature = contract
        original = resolve_kb_document_path(kb_ref, key)
        if original is None or _digest(Path(original)) != digest:
            continue
        cache_root = base.parent / "parse_cache"
        workdir = cache.signature_dir(cache_root, digest[:16], signature)
        manifest = _json(workdir / "manifest.json", cache_root, 64 * 1024)
        if (
            not isinstance(manifest, dict)
            or not manifest.get("created_at")
            or manifest.get("source_hash") != digest[:16]
            or manifest.get("signature") != signature
            or (manifest.get("source_digest") is not None and manifest["source_digest"] != digest)
        ):
            continue
        content_dir = cache.find_content_dir(workdir)
        if not content_dir.resolve().is_relative_to(workdir.resolve()):
            continue
        files = (list(content_dir.glob("*_content_list.json")) if any(content_dir.glob("*.md"))
                 else list(workdir.rglob("*_content_list.json")))
        if len(files) != 1:
            continue
        blocks = _json(files[0], workdir, MAX_BLOCKS_BYTES, manifest.get("content_list_sha256"))
        from deeptutor.services.parsing.page_tables import open_page_pdf, page_local_tables

        blocks = page_local_tables(blocks, files[0], open_pdf=partial(open_page_pdf, original))
        extracted = _page_text(blocks, page_count)
        if extracted is None:
            continue
        # The published catalog may explicitly mark pages as unsearchable.
        searchable = {row["page_index"] for row in rows if row["page_status"] == "searchable"}
        extracted = tuple(text if i in searchable else "" for i, text in enumerate(extracted))
        if any(extracted):
            results.append(
                CachedPages(extracted, digest, signature, kb_ref, key, derive_indexed_outline(blocks, searchable))
            )
    return results


def cached_pdf_pages(source: Path, *, page_count: int) -> CachedPages | None:
    """Return an authorized, matching OCR snapshot, or keep native extraction.

    Zero or conflicting matches never choose an arbitrary book/cache. No parser
    is instantiated and no credentials, network, embeddings or database are used
    by this helper. Catalog discovery uses the normal current-user/workspace
    access layer, so an explicit empty resource selection remains authoritative.
    """
    from deeptutor.multi_user.knowledge_access import list_visible_knowledge_bases, resolve_kb

    if type(page_count) is not int or not 0 < page_count <= 20_000:
        return None
    try:
        visible = list_visible_knowledge_bases()
        if not visible or len(visible) > 100:
            return None
        digest = _digest(source)
        matches = []
        for item in visible:
            kb_ref = item.get("id")
            if not isinstance(kb_ref, str) or not kb_ref:
                continue
            try:
                resource = resolve_kb(kb_ref, require_write=False)
                matches.extend(_from_resource(resource, kb_ref, digest, page_count))
            except (OSError, ValueError, TypeError, KeyError, HTTPException):
                logger.debug("Indexed OCR unavailable for a visible knowledge base", exc_info=True)
        if matches and all(row.pages == matches[0].pages for row in matches):
            if any(row.outline != matches[0].outline for row in matches):
                return replace(matches[0], outline=())
            return matches[0]
        if matches:
            logger.warning("Conflicting indexed OCR snapshots; keeping native PDF extraction")
    except (OSError, ValueError, TypeError, KeyError, HTTPException):
        logger.debug("Indexed OCR unavailable for this reading request", exc_info=True)
    return None
