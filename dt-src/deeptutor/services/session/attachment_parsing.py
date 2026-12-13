"""Configured parser integration for chat PDF attachments."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
import logging
import re
from typing import Any

from deeptutor.services.config.runtime_settings import get_chat_attachment_limits
from deeptutor.services.storage import AttachmentStore
from deeptutor.utils.document_images import find_markers

logger = logging.getLogger(__name__)
_PDF_PAGE_HEADER = re.compile(r"--- Page (\d+) ---")


def _pdf_content(markdown: str) -> str:
    text = markdown.strip()
    if all(
        not line.strip() or _PDF_PAGE_HEADER.fullmatch(line.strip()) for line in text.splitlines()
    ):
        return ""
    return text


async def parse_chat_pdf_attachments(
    records: Iterable[dict[str, Any]],
    *,
    attachment_store: AttachmentStore,
    session_id: str,
    document_texts: Iterable[str],
    on_progress: Callable[[str, str, str], None] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse every chat PDF with the active engine and update model context."""
    updated = [dict(record) for record in records]
    contexts = list(document_texts)
    if not any(str(record.get("filename") or "").lower().endswith(".pdf") for record in updated):
        return updated, contexts
    from deeptutor.modules.catalog import require_module

    require_module("parsing")
    from deeptutor.services.parsing import get_parse_service

    limits = get_chat_attachment_limits()
    total_chars = sum(
        int(record.get("extracted_chars") or 0)
        for record in updated
        if not str(record.get("filename") or "").lower().endswith(".pdf")
    )

    for record in updated:
        filename = str(record.get("filename") or "")
        if not filename.lower().endswith(".pdf"):
            continue
        attachment_id = str(record.get("id") or "")
        if on_progress:
            on_progress(attachment_id, "submitting", "Submitting to the configured document parser")
        path = attachment_store.resolve_path(
            session_id=session_id,
            attachment_id=str(record.get("id") or ""),
            filename=filename,
        )
        error = ""
        text = ""
        cap = max(0, min(limits.max_chars_per_doc, limits.max_chars_total - total_chars))
        fallback_text = _pdf_content(str(record.get("extracted_text") or "")[:cap])
        if path is None:
            error = "stored attachment could not be found for configured parsing"
        elif not cap:
            error = "total extracted-text quota exceeded"
        else:
            try:
                if (await asyncio.to_thread(path.stat)).st_size > limits.max_file_bytes:
                    raise ValueError("PDF exceeds the per-file size limit")
                parsed = await asyncio.to_thread(
                    get_parse_service().parse,
                    path,
                    on_output=lambda message: (
                        on_progress(attachment_id, "parsing", message) if on_progress else None
                    ),
                )
                if on_progress:
                    on_progress(attachment_id, "retrieving", "Retrieving parsed document result")
                text = _pdf_content(str(parsed.markdown or ""))
                if not text:
                    error = "configured parser produced no content"
            except Exception as exc:
                logger.info("Configured parser failed for chat PDF %s: %s", filename, exc)
                error = str(exc)
        if text:
            image_locations = _pdf_image_locations(fallback_text, text)
            if image_locations:
                # Reserve room for the original page-to-image mapping even if
                # the configured parser's Markdown fills the text quota.
                note = "\n\n[Embedded image locations in original PDF]"
                for location in image_locations:
                    if len(note) + 1 + len(location) > cap:
                        break
                    note += "\n" + location
                if note != "\n\n[Embedded image locations in original PDF]":
                    text = text[: cap - len(note)] + note
                else:
                    text = text[:cap]
            elif len(text) > cap:
                note = "\n[truncated: chat quota hit]"
                text = text[: cap - len(note)] + note if cap > len(note) else text[:cap]
                record["truncated"] = True
            record["extracted_text"] = text
            record["extracted_chars"] = len(text)
            record.pop("extraction_error", None)
            record.pop("parser_error", None)
            total_chars += len(text)
            partial = text.startswith("[PDF partial:")
            phase = "partial" if partial else "completed"
            detail = text.splitlines()[0] if partial else "Document parsing completed"
        elif fallback_text:
            # A configured cloud/local engine can be temporarily unavailable.
            # Preserve usable native text rather than turning a readable PDF
            # into a failed attachment; the parser error remains observable.
            text = fallback_text
            record["extracted_text"] = text
            record["extracted_chars"] = len(text)
            record.pop("extraction_error", None)
            record["parser_error"] = error
            total_chars += len(text)
            _replace_context(contexts, filename, text, "")
            phase = "fallback"
            detail = f"Configured parser failed; using local PDF text: {error}"
        else:
            record["extracted_text"] = ""
            record["extracted_chars"] = 0
            record["extraction_error"] = error
            _replace_context(contexts, filename, text, error)
            phase = "failed"
            detail = f"Document parsing failed: {error}"
        if text and phase in {"completed", "partial"}:
            _replace_context(contexts, filename, text, "")
        if on_progress:
            on_progress(
                attachment_id,
                phase,
                detail,
            )
    return updated, contexts


def _pdf_image_locations(native_text: str, parsed_text: str) -> list[str]:
    """Keep native PDF page markers for images omitted by configured parsers."""
    page_number: str | None = None
    locations: list[str] = []
    for line in native_text.splitlines():
        stripped = line.strip()
        page = _PDF_PAGE_HEADER.fullmatch(stripped)
        if page:
            page_number = page.group(1)
        elif page_number:
            for index, name in find_markers(stripped):
                location = f"--- Page {page_number} ---\n[图片 {index}: {name}]"
                if location not in parsed_text and location not in locations:
                    locations.append(location)
    return locations


def _replace_context(contexts: list[str], filename: str, text: str, error: str) -> None:
    replacement = (
        f"[File: {filename}]\n{text}"
        if not error
        else f"[File: {filename} - could not be read: {error}]"
    )
    for index, context in enumerate(contexts):
        if context.startswith(f"[File: {filename}]"):
            contexts[index] = replacement
            return
    contexts.append(replacement)
