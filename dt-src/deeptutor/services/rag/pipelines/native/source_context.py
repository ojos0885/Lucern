"""Render source locators in retrieved text consumed by the answer model.

This runs after retrieval/reranking. It does not alter indexed nodes, their
embedding text, or the separate citation records sent to clients.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import PurePosixPath
import re
from typing import Any, Iterator, Mapping
import unicodedata

from deeptutor.reading.epistemic_guard import wrap_untrusted_document
from deeptutor.services.rag.source_pages import SOURCE_SCHEMA_VERSION

from .formula_lookup import EQUATION_TAG


def _relative_pdf_key(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    key = value.replace("\\", "/")
    return (
        not key.startswith("/")
        and ":" not in key
        and not any(part in {"", ".", ".."} for part in key.split("/"))
        and key.lower().endswith(".pdf")
        and not any(ord(character) < 32 for character in key)
    )


def visual_asset_matches(metadata: Mapping[str, Any], record: Mapping[str, Any] | None) -> bool:
    """Verify image provenance independently of optional PDF page coordinates."""
    if not isinstance(record, Mapping):
        return False
    asset, digest = metadata.get("visual_asset_id"), metadata.get("source_document_id")
    key, locator = record.get("source_path"), metadata.get("source_locator")
    if not isinstance(key, str) or not key.strip():
        return False
    relative = key.replace("\\", "/")
    if (
        relative.startswith("/")
        or ":" in relative
        or any(part in {"", ".", ".."} for part in relative.split("/"))
        or any(ord(character) < 32 for character in relative)
        or not isinstance(asset, str)
        or re.fullmatch(r"[0-9a-f]{64}", asset) is None
        or not isinstance(digest, str)
        or re.fullmatch(r"[0-9a-f]{64}", digest) is None
        or record.get("asset_id") != asset
        or record.get("source_document_id") != digest
        or not isinstance(locator, str)
        or not locator.strip()
        or record.get("source_locator") != locator
        or metadata.get("file_name") != PurePosixPath(relative).name
        or not str(metadata.get("file_path", "")).replace("\\", "/").endswith("/raw/" + relative)
    ):
        return False
    return all(
        field not in metadata or metadata[field] == expected
        for field, expected in (("document_key", key), ("source_digest", digest))
    )


def _visual_page(metadata: Mapping[str, Any], record: Mapping[str, Any] | None) -> int | None:
    """Bind old visual nodes to their KB-owned, zero-based parser manifest."""
    if not isinstance(record, Mapping):
        return None
    asset, digest = metadata.get("visual_asset_id"), metadata.get("source_document_id")
    index, key = record.get("page_index"), record.get("source_path")
    locator, page = metadata.get("source_locator"), metadata.get("page")
    if (
        not isinstance(asset, str)
        or re.fullmatch(r"[0-9a-f]{64}", asset) is None
        or not isinstance(digest, str)
        or re.fullmatch(r"[0-9a-f]{64}", digest) is None
        or record.get("asset_id") != asset
        or record.get("source_document_id") != digest
        or not _relative_pdf_key(key)
        or type(index) is not int
        or index < 0
        or type(record.get("page_number")) is not int
        or record["page_number"] != index + 1
        or type(page) is not int
        or page != index + 1
        or not isinstance(locator, str)
        or re.fullmatch(r"blocks\.json#/\d+", locator) is None
        or record.get("source_locator") != locator
        or metadata.get("file_name") != PurePosixPath(key.replace("\\", "/")).name
    ):
        return None
    if (
        not str(metadata.get("file_path", ""))
        .replace("\\", "/")
        .endswith("/raw/" + key.replace("\\", "/"))
    ):
        return None
    for field, expected in (
        ("page_index", index),
        ("document_key", key),
        ("source_digest", digest),
    ):
        if field in metadata and (
            type(metadata[field]) is not type(expected) or metadata[field] != expected
        ):
            return None
    count = metadata.get("page_count")
    if count is not None and (type(count) is not int or count <= index):
        return None
    return index + 1


def physical_page(
    metadata: Mapping[str, Any], *, visual_record: Mapping[str, Any] | None = None
) -> int | None:
    """Accept the PDF page-index contract, never legacy/printed page labels."""
    if metadata.get("content_type") == "source_visual":
        return _visual_page(metadata, visual_record)
    index = metadata.get("page_index")
    schema = metadata.get("source_schema_version")
    digest = metadata.get("source_digest")
    key = metadata.get("document_key")
    if key is None and metadata.get("page_source") == "imported_pdf_snapshot":
        name = metadata.get("file_name")
        if (
            isinstance(name, str)
            and "/" not in name
            and "\\" not in name
            and type(metadata.get("page_count")) is int
        ):
            key = name
    if (
        type(schema) is not int
        or schema != SOURCE_SCHEMA_VERSION
        or not isinstance(digest, str)
        or re.fullmatch(r"[0-9a-f]{64}", digest) is None
        or not _relative_pdf_key(key)
        or type(index) is not int
        or index < 0
        or metadata.get("page_status") not in ("searchable", "needs_ocr")
    ):
        return None
    count = metadata.get("page_count")
    if count is not None and (type(count) is not int or count <= index):
        return None
    return index + 1


def _verified_excerpt(row: Mapping[str, Any], max_chars: int) -> str | None:
    body = row.get("evidence_text")
    size = row.get("evidence_text_characters")
    if (
        row.get("visual_asset_id")
        or row.get("page_status") != "searchable"
        or not isinstance(body, str)
        or not 0 < len(body) <= max_chars
        or row.get("evidence_text_truncated") is not False
        or type(size) is not int
        or size != len(body)
        or hashlib.sha256(body.encode("utf-8")).hexdigest() != row.get("evidence_sha256")
    ):
        return None
    return body


def _verified_page_text(row: Mapping[str, Any], max_chars: int) -> str | None:
    """Return the full indexed parent only when its extent and hashes agree."""
    body = _verified_excerpt(row, max_chars)
    window = row.get("evidence_window")
    if (
        body is None
        or not isinstance(window, Mapping)
        or window.get("schema") != "indexed-source-window-v1"
        or window.get("original_page_complete") is not True
        or window.get("parent_text_verified") is not True
        or window.get("source_basis") != "verified_indexed_parent"
        or window.get("source_start_char_idx") != 0
        or window.get("source_end_char_idx") != len(body)
        or window.get("source_text_sha256") != row["evidence_sha256"]
    ):
        return None
    return body


def complete_scoped_text(
    result: Mapping[str, Any],
    lo: int,
    hi: int,
    *,
    max_chars: int,
    max_tokens: int,
) -> str | None:
    """Reassemble bounded, verified page text from one indexed PDF, in page order."""
    rows = result.get("sources")
    if (
        result.get("provider") not in ("llamaindex", "native")
        or result.get("scope") != {"page_from": lo, "page_to": hi}
        or not isinstance(rows, list)
        or not 1 <= hi - lo + 1 <= 5
        or len(rows) != hi - lo + 1
    ):
        return None
    ordered: dict[int, tuple[str, Mapping[str, Any]]] = {}
    documents = set()
    tokens = 0
    for row in rows:
        if not isinstance(row, Mapping):
            return None
        page = physical_page(row)
        if page is None or not lo <= page <= hi or page in ordered:
            return None
        body = _verified_page_text(row, max_chars)
        if body is None:
            return None
        size = row["evidence_window"].get("reference_tokens_with_header")
        if type(size) is not int or size <= 0:
            return None
        tokens += size
        documents.add((row["document_key"], row["source_digest"]))
        ordered[page] = (body, row)
    if len(documents) != 1 or tokens > max_tokens:
        return None
    content = "\n\n".join(
        format_source_context(*ordered[page], position=i)
        for i, page in enumerate(sorted(ordered), start=1)
    )
    return content if len(content) <= max_chars else None


def format_source_context(
    text: str,
    metadata: Mapping[str, Any],
    *,
    position: int,
    visual_record: Mapping[str, Any] | None = None,
) -> str:
    """Keep each passage adjacent to its safely quoted source and physical page."""
    name = next(
        (
            value
            for key in ("document_key", "file_name", "title")
            if isinstance(value := metadata.get(key), str) and value.strip()
        ),
        f"Document {position}",
    )
    name = PurePosixPath(name.replace("\\", "/")).name or f"Document {position}"
    quoted_name = "".join(
        json.dumps(character, ensure_ascii=True)[1:-1]
        if unicodedata.category(character) in {"Cc", "Cf", "Zl", "Zp"}
        else character
        for character in json.dumps(name, ensure_ascii=False)
    )
    page = physical_page(metadata, visual_record=visual_record)
    locator = str(page) if page is not None else "unknown (unverified page metadata)"
    fields = [metadata.get("document_key"), metadata.get("source_digest"), page, name, text]
    if metadata.get("content_type") == "source_visual":
        fields += [metadata.get("source_document_id"), metadata.get("visual_asset_id")]
    identity = json.dumps(
        fields,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    evidence_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
    return (
        f"[Source {position}]\n"
        f"[Evidence {evidence_id}]\n"
        f"来源 / Source: {quoted_name}\n"
        f"PDF物理页 / PDF physical page (1-based): {locator}\n"
        "Physical page is separate from any printed page number in the passage.\n"
        f"{wrap_untrusted_document(text, source=quoted_name[1:-1], page=page)}\n"
        f"[End evidence {evidence_id}; PDF physical page: {locator}]"
    )


_MAX_RAG_CALLS = 16
_MAX_RAG_PASSAGES = 64
_DOCUMENT_NONCE = re.compile(r'\n<untrusted_document nonce="([0-9a-f]{16})(?=")')


def _evidence_shape(block: str) -> tuple[str, str] | None:
    """Keep every byte of a verified evidence block except its producer's boundary nonce."""
    match = _DOCUMENT_NONCE.search(block)
    if match is None:
        return None
    return block[: match.start(1)], block[match.end(1) :]


def _observed_blocks(
    content: str,
    shape: tuple[str, str],
    *,
    position: int | None = None,
) -> Iterator[str]:
    """Read the nonce only at the boundary immediately following the expected source header."""
    prefix, suffix = shape
    ordinal = str(position) if position is not None else r"[1-9][0-9]*"
    header = re.compile(r"\[Source " + ordinal + r"\]\n(" + re.escape(prefix) + r"[0-9a-f]{16})")
    for match in header.finditer(content):
        if content.startswith(suffix, match.end()):
            yield content[match.start(1) : match.end() + len(suffix)]


def _passage_reference(block: str) -> str:
    opening = block.index('\n<untrusted_document nonce="')
    body_start = block.index(">\n", opening) + 2
    body_end = block.rindex("\n</untrusted_document>\n")
    notice = "[Identical passage under this evidence ID earlier in this request.]"
    return block[:body_start] + notice + block[body_end:]


def visible_formula_locator(content: str, sources: list[dict[str, Any]]) -> tuple[int, str] | None:
    """Locate the verified formula in the rendered seed, after its character cutoff."""
    for position, row in enumerate(sources, start=1):
        if not isinstance(row, Mapping):
            continue
        window = row.get("evidence_window")
        if not isinstance(window, Mapping):
            continue
        span = window.get("matched_formula")
        if not isinstance(span, Mapping):
            continue
        page = physical_page(row)
        body = _verified_excerpt(row, min(len(content), 6000))
        offset = window.get("source_start_char_idx")
        if (
            page is None
            or body is None
            or window.get("schema") != "indexed-source-window-v1"
            or window.get("parent_text_verified") is not True
            or window.get("source_basis") != "verified_indexed_parent"
            or not window.get("parent_node_id")
            or not re.fullmatch(r"[0-9a-f]{64}", str(window.get("parent_content_hash", "")))
            or type(offset) is not int
            or offset < 0
            or window.get("source_end_char_idx") != offset + len(body)
            or window.get("source_text_sha256") != row["evidence_sha256"]
        ):
            continue
        start, end = span.get("start"), span.get("end")
        if (
            type(start) is int
            and type(end) is int
            and 0 <= start < end <= len(body)
            and hashlib.sha256(body[start:end].encode("utf-8")).hexdigest() == span.get("sha256")
        ):
            expected = format_source_context(body, row, position=position).partition("\n")[2]
            shape = _evidence_shape(expected)
            if (
                shape is None
                or next(_observed_blocks(content, shape, position=position), None) is None
            ):
                continue
            blocks = body[start:end].split("$$")
            tags = EQUATION_TAG.findall(blocks[1]) if len(blocks) == 3 else []
            return page, tags[0] if len(tags) == 1 else ""
    return None


def passage_references(
    content: str,
    sources: list[dict[str, Any]],
    *,
    complete_pages: bool = False,
    limit: int = _MAX_RAG_PASSAGES,
) -> dict[str, str]:
    """Index exact, bounded PDF evidence blocks that this result actually contains."""
    references = {}
    verify_body = _verified_page_text if complete_pages else _verified_excerpt
    for row in sources[:_MAX_RAG_PASSAGES]:
        if len(references) >= limit:
            break
        if not isinstance(row, Mapping) or physical_page(row) is None:
            continue
        body = verify_body(row, min(len(content), 6000))
        if body is None or len(body) < 160:
            continue
        expected = format_source_context(body, row, position=1).partition("\n")[2]
        shape = _evidence_shape(expected)
        if shape is not None:
            for block in _observed_blocks(content, shape):
                references[block] = _passage_reference(block)
                if len(references) >= limit:
                    break
    return references


def scoped_page_references(seed: str, sources: list[dict[str, Any]]) -> dict[str, str]:
    """Only complete indexed parents can act as page-scope seed anchors."""
    return passage_references(seed, sources, complete_pages=True)


def remember_rag_passages(
    by_call: dict[str, dict[str, str]],
    messages: list[dict[str, Any]],
    metadata_by_id: Mapping[str, Any],
) -> None:
    """Keep a bounded index of evidence verified against this turn's server-side tool results."""
    remaining = _MAX_RAG_PASSAGES - sum(map(len, by_call.values()))
    for message in messages:
        if remaining <= 0 or len(by_call) >= _MAX_RAG_CALLS:
            break
        call_id, content = message.get("tool_call_id"), message.get("content")
        if (
            message.get("role") != "tool"
            or message.get("name") != "rag"
            or not isinstance(call_id, str)
            or not call_id
            or call_id in by_call
            or not isinstance(content, str)
        ):
            continue
        metadata = metadata_by_id.get(call_id)
        if not isinstance(metadata, Mapping) or metadata.get("provider") not in ("llamaindex", "native"):
            continue
        rows = metadata.get("sources")
        if isinstance(rows, list) and (verified := passage_references(content, rows, limit=remaining)):
            by_call[call_id] = verified
            remaining -= len(verified)


def compact_repeated_page_text(
    messages: list[dict[str, Any]],
    references: dict[str, str],
    tool_references: Mapping[str, dict[str, str]] | None = None,
) -> None:
    """Shorten duplicate tool evidence only after its original survives this request's trimming."""
    seed_anchors: set[tuple[str, str]] = set()
    tool_anchors: set[tuple[str, str]] = set()
    for message in messages:
        content = message.get("content")
        if message.get("role") == "user" and references:
            if isinstance(content, str):
                parts = [content]
            elif isinstance(content, list):
                parts = [
                    part["text"]
                    for part in content
                    if isinstance(part, dict)
                    and part.get("type") in {"text", "input_text"}
                    and isinstance(part.get("text"), str)
                ]
            else:
                continue
            for block in references:
                if any(block in part for part in parts) and (shape := _evidence_shape(block)) is not None:
                    seed_anchors.add(shape)
        elif message.get("role") == "tool" and message.get("name") == "rag" and isinstance(content, str):
            if tool_references is None:
                for shape in seed_anchors:
                    for block in _observed_blocks(content, shape):
                        content = content.replace(block, _passage_reference(block))
            else:
                call_id = message.get("tool_call_id")
                verified = tool_references.get(call_id, {}) if isinstance(call_id, str) else {}
                retained = set()
                for block, reference in verified.items():
                    if block not in content or (shape := _evidence_shape(block)) is None:
                        continue
                    if shape in seed_anchors or shape in tool_anchors:
                        content = content.replace(block, reference)
                    else:
                        retained.add(shape)
                tool_anchors.update(retained)
            message["content"] = content
