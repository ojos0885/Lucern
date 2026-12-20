"""Page-bound PDF evidence shared by indexing, tutoring and authorized previews."""

from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import os
from pathlib import Path
import threading
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote, urlencode

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.services.storage.sqlite_conn import (
    checkpoint_and_close_sqlite_pool,
    temporary_sqlite_directory,
)

SOURCE_SCHEMA_VERSION = 1
CATALOG_FILENAME = "source_pages.json"
# MinerU content_list mixes body text with page chrome. These are the layout
# helpers already dropped before LightRAG indexing and exercise lookup.
# Margin notes (aside_text) and page footnotes stay, because they carry text.
_PAGE_FURNITURE_TYPES = frozenset({"header", "footer", "page_header", "page_footer", "page_number"})


class SourcePageError(ValueError):
    """A safe, user-facing source resolution failure."""


class SourceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kb_ref: str
    document_key: str
    source_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    page_index: int = Field(ge=0)
    page_label: str = ""
    parser_signature: str = ""
    node_id: str = ""
    crop: tuple[float, float, float, float] | None = None


_DIGEST_CACHE_LOCK = threading.RLock()
_DIGEST_CACHE: OrderedDict[tuple[str, int, int], str] = OrderedDict()
_DIGEST_CACHE_MAXSIZE = 256


def clear_source_digest_cache() -> None:
    """Clear the process-local ``source_digest`` stat cache (used by tests)."""
    with _DIGEST_CACHE_LOCK:
        _DIGEST_CACHE.clear()


def source_digest(path: Path) -> str:
    p = Path(path)
    resolved = str(p.resolve())
    st = p.stat()
    cache_key = (resolved, int(st.st_mtime_ns), int(st.st_size))
    with _DIGEST_CACHE_LOCK:
        cached = _DIGEST_CACHE.get(cache_key)
        if cached is not None:
            _DIGEST_CACHE.move_to_end(cache_key)
            return cached
    digest = hashlib.sha256()
    with p.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    hex_digest = digest.hexdigest()
    try:
        st_after = p.stat()
        after_key = (resolved, int(st_after.st_mtime_ns), int(st_after.st_size))
    except OSError:
        after_key = None
    if after_key == cache_key:
        with _DIGEST_CACHE_LOCK:
            _DIGEST_CACHE[cache_key] = hex_digest
            _DIGEST_CACHE.move_to_end(cache_key)
            while len(_DIGEST_CACHE) > _DIGEST_CACHE_MAXSIZE:
                _DIGEST_CACHE.popitem(last=False)
    return hex_digest


def resolve_source(ref: SourceRef) -> Path:
    from deeptutor.multi_user.knowledge_access import resolve_kb_document_path

    path = resolve_kb_document_path(ref.kb_ref, ref.document_key)
    if path is None or path.suffix.lower() != ".pdf":
        raise SourcePageError("The selected PDF is unavailable or access was revoked.")
    if source_digest(path) != ref.source_digest:
        raise SourcePageError(
            "The source document has changed. Refresh its index before continuing."
        )
    return path


def render_source_page(ref: SourceRef) -> bytes:
    from deeptutor.multi_user.knowledge_access import resolve_for_rag
    from deeptutor.services.rag.source_visuals import page_image

    # Authorize through the same source resolver as existing lesson snapshots.
    resolve_source(ref)
    resource = resolve_for_rag(ref.kb_ref)
    if resource is None:
        raise SourcePageError("The selected PDF is unavailable or access was revoked.")
    try:
        _, pixels = page_image(
            Path(resource.base_dir) / resource.name,
            ref.document_key,
            ref.page_index + 1,
            expected_hash=ref.source_digest,
            region=list(ref.crop) if ref.crop else None,
        )
        return pixels
    except (OSError, ValueError) as exc:
        raise SourcePageError(str(exc)) from exc


def preview_url(ref: SourceRef) -> str:
    query = {
        "source_path": ref.document_key,
        "source_hash": ref.source_digest,
        "page": str(ref.page_index + 1),
    }
    if ref.crop:
        query["region"] = ",".join(str(v) for v in ref.crop)
    return f"/api/knowledge-bases/{quote(ref.kb_ref, safe='')}/source-page?{urlencode(query)}"


def public_source(ref: SourceRef) -> dict[str, Any]:
    return {
        "type": "rag",
        "kb_name": ref.kb_ref,
        "title": f"{ref.document_key} · PDF page {ref.page_index + 1}",
        "source": ref.document_key,
        "page": ref.page_index + 1,
        "url": (
            f"/api/knowledge-bases/{quote(ref.kb_ref, safe='')}/files/"
            f"{quote(ref.document_key, safe='/')}#page={ref.page_index + 1}"
        ),
        "preview_url": preview_url(ref),
        "source_ref": ref.model_dump(),
    }


def is_page_furniture(block: dict[str, Any]) -> bool:
    """True for MinerU page-chrome blocks that must not become chunks."""
    return str(block.get("type") or "").strip().lower() in _PAGE_FURNITURE_TYPES


def _list_item_pieces(value: Any) -> list[str]:
    """Flatten MinerU ``list_items`` strings.

    Reference lists are ``type="list"`` blocks, with ``sub_type="ref_text"`` for
    a bibliography. Entries are an array of strings; other shapes are ignored
    so a nested object is not indexed as its Python repr.
    """
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        pieces: list[str] = []
        for item in value:
            pieces.extend(_list_item_pieces(item))
        return pieces
    return []


def page_block_text(block: dict[str, Any]) -> str:
    """Readable text of one content_list block, including list entries (with MinerU OCR LaTeX compacted)."""
    from deeptutor.utils.latex.text_safe import compact_ocr_latex_in_markdown

    pieces = [block[k] for k in ("text", "content", "table_body") if isinstance(block.get(k), str)]
    for name in ("image_caption", "table_caption", "table_footnote"):
        value = block.get(name)
        if isinstance(value, list):
            pieces.extend(v for v in value if isinstance(v, str))
        elif isinstance(value, str):
            pieces.append(value)
    pieces.extend(_list_item_pieces(block.get("list_items")))
    raw = "\n".join(piece for piece in pieces if piece.strip())
    return compact_ocr_latex_in_markdown(raw)


def _pdf_page_toc_paths(pdf: Any, filename: str, *, max_chars: int = 180) -> dict[int, str]:
    """Build free zero-LLM per-page heading paths from embedded PDF outlines.

    Maps each 0-indexed page to ``"<filename> > <Chapter> > <Section>"`` so
    both vector embeddings and BM25S lexical indexing receive hierarchical
    context via ``MetadataMode.EMBED`` without mutating verbatim ``Document.text``.
    """
    try:
        toc = pdf.toc()
    except Exception:
        return {}
    if not toc or pdf.page_count <= 0:
        return {}
    events: dict[int, list[tuple[int, str]]] = {}
    for entry in toc:
        level = entry.level
        title = " ".join(entry.title.split())
        page_no = entry.page
        if level < 1 or not title or not 1 <= page_no <= pdf.page_count:
            continue
        events.setdefault(page_no - 1, []).append((level, title[:80]))
    if not events:
        return {}

    paths: dict[int, str] = {}
    stack: list[tuple[int, str]] = []
    prefix_name = Path(filename).name[:60]
    for page_idx in range(pdf.page_count):
        for level, title in events.get(page_idx, ()):
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
        if stack:
            parts = [prefix_name, *(item[1] for item in stack[-3:])]
            joined = " > ".join(part for part in parts if part)
            paths[page_idx] = joined[:max_chars]
    return paths


def _resolve_reading_cache_root(override: Path | None = None) -> Path | None:
    if override is not None:
        return Path(override)
    try:
        from deeptutor.services.path_service import get_path_service

        return get_path_service().get_workspace_feature_dir("reading")
    except Exception:
        return None


def build_pdf_documents(
    path: Path,
    parsed: Any,
    kb_dir: Path,
    *,
    vision_ocr_cache_root: Path | None = None,
    indexed_input: bool = False,
    document_factory=None,
) -> list[Any]:
    """Prefer located IR; native PDF pages provide physical locators otherwise.

    MinerU bibliographies are ``list`` blocks whose entries live in
    ``list_items``. Page numbers, running headers, and footers are left out so
    they are not embedded as their own chunks. Pages previously transcribed via
    Reader VLM OCR (``vision_ocr_cache.sqlite3``) are automatically reused at
    $0 when native extraction is sparse or garbled, and embedded PDF outline
    heading paths are attached as ``section_context`` for contextual retrieval.
    """
    from deeptutor.utils.document_extractor import safe_pdf_text

    if document_factory is None:
        from deeptutor.services.rag.chunk_types import Document as document_factory
    from deeptutor.reading.vision_ocr import lookup_cached_page_ocr, page_needs_vision_ocr
    from deeptutor.services.pdf_backend import PdfEncryptedError, open_pdf

    resolved = path.resolve()
    raw = (kb_dir / "raw").resolve()
    if resolved.is_relative_to(raw):
        source_identity = {"document_key": resolved.relative_to(raw).as_posix()}
    elif indexed_input and not path.absolute().is_relative_to(raw):
        # The public indexing API also accepts explicitly supplied files that
        # were never copied into KB/raw. Their original PDF positions are
        # observable, but there is no KB document key for navigation.
        source_identity = {"page_source": "imported_pdf_snapshot"}
    else:
        return []
    digest = source_digest(path)
    cache_root = _resolve_reading_cache_root(vision_ocr_cache_root)
    grouped: dict[int, list[str]] = {}
    furniture_pages: set[int] = set()
    content_pages: set[int] = set()
    unlocated: list[str] = []
    for block in parsed.blocks or []:
        if not isinstance(block, dict):
            continue
        index = block.get("page_idx", block.get("page_index"))
        on_page = type(index) is int and index >= 0
        if is_page_furniture(block):
            if on_page:
                furniture_pages.add(index)
            continue
        text = page_block_text(block)
        if on_page:
            content_pages.add(index)
            grouped.setdefault(index, []).append(text)
        elif text:
            unlocated.append(text)
    documents = []
    try:
        opened = open_pdf(path)
    except PdfEncryptedError as exc:
        raise SourcePageError("Password protected PDFs cannot supply teaching evidence.") from exc
    with opened as pdf:
        toc_paths = _pdf_page_toc_paths(pdf, path.name)
        for index, page in enumerate(pdf):
            located = "\n\n".join(grouped.get(index, []))
            has_images = bool(page.image_count())
            has_visuals = has_images or bool(page.drawing_count())
            parse_engine = parsed.engine if located.strip() else "native_pdf"
            # Furniture-only pages must not fall back to the text layer, or the
            # printed page number is indexed after its block was dropped.
            # Pages with other blocks keep the previous native-text fallback.
            if located.strip():
                text = located.strip()
            elif index in furniture_pages and index not in content_pages:
                text = ""
            else:
                text = safe_pdf_text(page, sort=True).strip()
                if not text or page_needs_vision_ocr(text, has_images=has_images):
                    cached_ocr = lookup_cached_page_ocr(cache_root, digest, index + 1)
                    if cached_ocr is not None:
                        text = cached_ocr["ocr_markdown"]
                        parse_engine = "vision_ocr_cache"
            metadata: dict[str, Any] = {
                "file_name": path.name,
                "file_path": str(path),
                **source_identity,
                "source_digest": digest,
                "source_schema_version": SOURCE_SCHEMA_VERSION,
                "page_index": index,
                "page": index + 1,
                "page_label": page.page_label() or "",
                "page_count": pdf.page_count,
                "parser_signature": parsed.parser_signature,
                "parse_engine": parse_engine,
                "page_status": "searchable" if text else "needs_ocr",
                "visual_status": "present" if has_visuals else "unknown",
            }
            section_context = toc_paths.get(index, "")
            if section_context:
                metadata["section_context"] = section_context
            # Keep Document.text verbatim for SHA-256 evidence windows while letting
            # section_context enrich both FAISS embeddings and BM25S lexical index.
            excluded_embed = [k for k in metadata if k != "section_context"]
            documents.append(
                document_factory(
                    id_=f"pdf-{digest}-{index}",
                    text=text or f"[Unsearchable PDF page {index + 1}]",
                    metadata=metadata,
                    excluded_embed_metadata_keys=excluded_embed,
                    excluded_llm_metadata_keys=["file_path"],
                )
            )
    for index in grouped:
        if index >= len(documents):
            unlocated.extend(grouped[index])
    if unlocated or (not grouped and parsed.engine not in {"text_only", "native_pdf"}):
        extra = "\n\n".join(unlocated) or parsed.markdown.strip()
        if extra:
            documents.append(
                document_factory(
                    text=extra,
                    metadata={
                        "file_name": path.name,
                        "file_path": str(path),
                        **source_identity,
                        "source_digest": digest,
                        "source_schema_version": SOURCE_SCHEMA_VERSION,
                        "page_status": "unlocated",
                        "parse_engine": parsed.engine,
                    },
                )
            )
    return documents


def persist_page_catalog(documents: list[Any], storage_dir: Path) -> None:
    pages = []
    for document in documents:
        meta = getattr(document, "metadata", {})
        if meta.get("document_key") and meta.get("source_schema_version") == SOURCE_SCHEMA_VERSION and "page_index" in meta:
            pages.append({k: v for k, v in meta.items() if k != "file_path"})
    if not pages:
        return
    target = storage_dir / CATALOG_FILENAME
    if target.exists():
        old = json.loads(target.read_text(encoding="utf-8")).get("pages", [])
        replaced = {p["document_key"] for p in pages}
        pages = [p for p in old if p.get("document_key") not in replaced] + pages
    temp = target.with_suffix(".tmp")
    temp.write_text(
        json.dumps({"schema_version": SOURCE_SCHEMA_VERSION, "pages": pages}, ensure_ascii=False),
        encoding="utf-8",
    )
    temp.replace(target)


def prepare_page_fts(
    kb_dir: Path, storage_dir: Path, document_keys: list[str] | None, *, build: bool = False
) -> Path:
    """Prepare a content-addressed lexical page index without OCR or embedding calls."""
    from deeptutor.services.doc_hub.models import page_chunks
    from deeptutor.services.parsing import cache, get_parse_service
    from deeptutor.services.parsing.engines.factory import get_parser
    from deeptutor.services.path_service import get_path_service
    from deeptutor.services.rag.doc_fts import DocumentFtsIndex

    raw = (kb_dir / "raw").resolve()
    candidates = (
        sorted(raw.rglob("*.pdf")) if document_keys is None else [raw / k for k in document_keys]
    )
    paths = [p for p in candidates if p.suffix.lower() == ".pdf" and p.is_file()]
    if not paths:
        raise SourcePageError("No selected PDF is available for page lookup.")
    try:
        engine = get_parse_service().active_engine()
        parser = get_parser(engine)
        signature = parser.signature(parser.resolve_config()).hash()
    except Exception:
        engine, signature = "native_pdf", "native-pdf-page-v1"
    inventory = []
    for path in paths:
        if not path.resolve().is_relative_to(raw):
            raise SourcePageError("A selected document is outside the knowledge-base directory.")
        digest = source_digest(path)
        hit = cache.lookup(get_path_service().get_parse_cache_root(), digest[:16], signature)
        inventory.append((path, digest, hit))
    identity = [
        (p.relative_to(raw).as_posix(), digest, signature if hit else "native-pdf-page-v1")
        for p, digest, hit in inventory
    ]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:24]
    target = storage_dir / ".mastery-pages" / key
    if (target / CATALOG_FILENAME).is_file() and any(
        (target / name).is_file() for name in ("page_fts.sqlite3", "docstore.json")
    ):
        return target
    if not build:
        raise SourcePageError("The original-page lookup needs preparation. Retry the lesson.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with temporary_sqlite_directory(prefix=".preparing-", dir=target.parent) as temporary:
        stage = Path(temporary)
        index = DocumentFtsIndex(stage / "page_fts.sqlite3")
        count = 0
        for path, digest, hit in inventory:
            markdown, blocks, assets = (
                cache.load_ir(hit, source_pdf=path) if hit else ("", None, None)
            )
            parsed = SimpleNamespace(
                markdown=markdown,
                blocks=blocks,
                asset_dir=assets,
                engine=engine if hit else "native_pdf",
                parser_signature=signature if hit else "native-pdf-page-v1",
            )
            pages = build_pdf_documents(path, parsed, kb_dir, document_factory=SimpleNamespace)
            key = path.relative_to(raw).as_posix()
            chunks = (
                (chunk_id, page.metadata["page_index"] + 1, part)
                for page in pages
                if page.metadata.get("page_status") == "searchable"
                for chunk_id, part in page_chunks(key, page.metadata["page_index"] + 1, page.text)
            )
            count += index.replace_chunks(kb_id="pages", doc_id=key, revision=digest, chunks=chunks)
            persist_page_catalog(pages, stage)
        if not count:
            raise SourcePageError(
                "These PDFs have no searchable page text. Finish their OCR first."
            )
        checkpoint_and_close_sqlite_pool(stage)
        try:
            os.replace(stage, target)
        except OSError:
            if not (
                (target / CATALOG_FILENAME).is_file() and (target / "page_fts.sqlite3").is_file()
            ):
                raise
    return target


def search_page_fts(directory: Path, query: str, *, allowed_keys, top_k=8):
    """Resolve excerpts through the selected catalog, including older on-disk snapshots."""
    from deeptutor.services.rag.doc_fts import DocumentFtsIndex

    allowed = set(allowed_keys)
    if not allowed or not query.strip():
        return []
    database = directory / "page_fts.sqlite3"
    if database.is_file():
        catalog = json.loads((directory / CATALOG_FILENAME).read_text(encoding="utf8"))
        meta = {
            (page["document_key"], page["page_index"] + 1): page
            for page in catalog["pages"]
            if page.get("document_key") in allowed
        }
        index = DocumentFtsIndex(database, read_only=True)
        rows = (
            (hit.chunk_id, hit.text, meta.get((hit.doc_id, hit.locator)))
            for hit in index.search_chunks(
                query, kb_ids={"pages"}, allowed_doc_ids=allowed, top_k=top_k
            )
        )
    else:
        # Old snapshots keep their chunk IDs. Their original node file is streamed once
        # into SQLite by the same versioned importer used for ordinary historical KBs.
        from deeptutor.services.rag.pipelines.native.retrievers import open_node_retriever

        retriever, _ = open_node_retriever(directory, top_k=top_k)
        rows = (
            (hit.node.node_id, hit.node.text, hit.node.metadata)
            for hit in retriever.retrieve_scoped(query, document_keys=allowed)
        )
    return [
        {
            **metadata,
            "chunk_id": chunk_id,
            "evidence_text": body[:6000],
            "evidence_text_truncated": len(body) > 6000,
            "evidence_text_characters": len(body),
            "evidence_sha256": hashlib.sha256(body.encode("utf8")).hexdigest(),
        }
        for chunk_id, body, metadata in rows
        if metadata and metadata.get("document_key") in allowed
    ]
