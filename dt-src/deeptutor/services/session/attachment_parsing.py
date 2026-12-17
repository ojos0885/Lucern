"""Configured parser integration for chat PDF & EPUB attachments."""

from __future__ import annotations

import asyncio
import base64
import binascii
from collections.abc import Callable, Iterable
from html.parser import HTMLParser
import io
import logging
from pathlib import Path
import posixpath
import re
import stat
from typing import Any
from urllib.parse import unquote
import xml.etree.ElementTree as ET
import xml.parsers.expat as expat
import zipfile

from deeptutor.services.config.runtime_settings import get_chat_attachment_limits
from deeptutor.services.storage import AttachmentStore
from deeptutor.utils.document_images import find_markers

logger = logging.getLogger(__name__)
_PDF_PAGE_HEADER = re.compile(r"--- Page (\d+) ---")

_EPUB_MAX_ENTRIES = 500
_EPUB_MAX_COMPRESSED_BYTES = 50 * 1024 * 1024
_EPUB_MAX_ENTRY_BYTES = 10 * 1024 * 1024
_EPUB_MAX_TOTAL_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
_EPUB_MAX_COMPRESSION_RATIO = 100
_EPUB_CHUNK_SIZE = 64 * 1024
_XML_FORBIDDEN_DECL_RE = re.compile(
    rb"<!\s*(?:DOCTYPE|ENTITY|ELEMENT|ATTLIST)\b",
    re.IGNORECASE,
)
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class EpubExtractionError(ValueError):
    """Raised when an EPUB archive fails security validation or cannot be parsed."""

    def __init__(self, message: str, *, security: bool = False) -> None:
        super().__init__(message)
        self.security = security


def _is_pdf_filename(filename: str) -> bool:
    return filename.lower().endswith(".pdf")


def _is_epub_filename(filename: str) -> bool:
    return filename.lower().endswith(".epub")


def _validate_zip_member_path(name: str) -> str:
    """Validate and normalize a POSIX ZIP member path, blocking Zip Slip."""
    if not name or "\x00" in name:
        raise EpubExtractionError(
            "EPUB archive contains an invalid empty or NUL path", security=True
        )
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or _WINDOWS_DRIVE_RE.match(normalized):
        raise EpubExtractionError(
            f"EPUB archive contains absolute path entry: {name!r}", security=True
        )
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise EpubExtractionError(
            f"EPUB archive contains path traversal entry: {name!r}", security=True
        )
    cleaned = posixpath.normpath("/".join(parts)) if parts else ""
    if not cleaned or cleaned == "." or cleaned.startswith("..") or cleaned.startswith("/"):
        raise EpubExtractionError(
            f"EPUB archive contains unsafe member path: {name!r}", security=True
        )
    return cleaned


def _validate_epub_archive(
    zf: zipfile.ZipFile,
    *,
    max_entries: int = _EPUB_MAX_ENTRIES,
    max_entry_bytes: int = _EPUB_MAX_ENTRY_BYTES,
    max_total_bytes: int = _EPUB_MAX_TOTAL_UNCOMPRESSED_BYTES,
    max_ratio: float = _EPUB_MAX_COMPRESSION_RATIO,
) -> dict[str, zipfile.ZipInfo]:
    """Validate all ZIP members up front against Zip Slip, symlinks, and zip bombs."""
    infos = zf.infolist()
    if len(infos) > max_entries:
        raise EpubExtractionError(
            f"EPUB archive exceeds maximum entry limit ({len(infos)} > {max_entries})",
            security=True,
        )

    member_map: dict[str, zipfile.ZipInfo] = {}
    total_declared = 0
    for info in infos:
        mode = (info.external_attr >> 16) & 0xFFFF
        if stat.S_ISLNK(mode):
            raise EpubExtractionError(
                f"EPUB archive contains forbidden symbolic link: {info.filename!r}",
                security=True,
            )
        if info.is_dir():
            # Still reject traversal directory entries.
            raw_dir = info.filename.rstrip("/\\")
            if raw_dir:
                _validate_zip_member_path(raw_dir)
            continue

        safe_name = _validate_zip_member_path(info.filename)
        if info.file_size > max_entry_bytes:
            raise EpubExtractionError(
                f"EPUB entry {safe_name!r} exceeds maximum uncompressed size limit",
                security=True,
            )
        total_declared += info.file_size
        if total_declared > max_total_bytes:
            raise EpubExtractionError(
                "EPUB archive exceeds total uncompressed size limit", security=True
            )
        if info.file_size > 1_048_576:
            if info.compress_size <= 0 or (info.file_size / info.compress_size) > max_ratio:
                raise EpubExtractionError(
                    f"EPUB entry {safe_name!r} exceeds safe compression ratio limit",
                    security=True,
                )
        member_map[safe_name] = info
    return member_map


def _read_zip_member_bounded(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    budget: list[int],
    *,
    max_entry_bytes: int = _EPUB_MAX_ENTRY_BYTES,
) -> bytes:
    """Stream-read a ZIP member while enforcing per-entry and total byte budgets."""
    chunks: list[bytes] = []
    entry_read = 0
    with zf.open(info, "r") as stream:
        while True:
            chunk = stream.read(_EPUB_CHUNK_SIZE)
            if not chunk:
                break
            entry_read += len(chunk)
            budget[0] -= len(chunk)
            if entry_read > max_entry_bytes:
                raise EpubExtractionError(
                    f"EPUB entry {info.filename!r} exceeded streaming size limit",
                    security=True,
                )
            if budget[0] < 0:
                raise EpubExtractionError(
                    "EPUB archive exceeded total streaming extraction limit",
                    security=True,
                )
            chunks.append(chunk)
    return b"".join(chunks)


def _safe_parse_xml(raw: bytes) -> ET.Element:
    """Parse XML strictly while rejecting DTD/XXE declarations in any encoding (UTF-8/16/32)."""
    if _XML_FORBIDDEN_DECL_RE.search(raw):
        raise EpubExtractionError(
            "EPUB XML contains forbidden DTD or ENTITY declaration", security=True
        )
    checker = expat.ParserCreate()

    def _forbid(*_args: object, **_kwargs: object) -> None:
        raise EpubExtractionError(
            "EPUB XML contains forbidden DTD or ENTITY declaration", security=True
        )

    checker.StartDoctypeDeclHandler = _forbid
    checker.EntityDeclHandler = _forbid
    checker.UnparsedEntityDeclHandler = _forbid
    checker.NotationDeclHandler = _forbid
    checker.ExternalEntityRefHandler = lambda *_a: 0
    try:
        checker.Parse(raw, True)
        return ET.fromstring(raw)
    except EpubExtractionError:
        raise
    except (expat.ExpatError, ET.ParseError) as exc:
        raise EpubExtractionError(f"Malformed XML inside EPUB archive: {exc}") from exc


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1].lower()
    return tag.lower()


class _EpubHtmlTextExtractor(HTMLParser):
    """Lightweight stdlib HTML/XHTML-to-plain-markdown extractor for EPUB chapters."""

    _SKIP_TAGS = frozenset({"script", "style", "noscript", "head", "svg"})
    _BLOCK_BREAK_TAGS = frozenset(
        {"p", "div", "section", "article", "blockquote", "tr", "hr", "pre", "dd", "dt"}
    )
    _HEADING_LEVELS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        if lower in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if lower in self._HEADING_LEVELS:
            level = self._HEADING_LEVELS[lower]
            self._parts.append(f"\n\n{'#' * level} ")
        elif lower == "br":
            self._parts.append("\n")
        elif lower == "li":
            self._parts.append("\n- ")
        elif lower in {"td", "th"}:
            self._parts.append(" | ")
        elif lower in self._BLOCK_BREAK_TAGS:
            self._parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in self._SKIP_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if lower in self._HEADING_LEVELS or lower in self._BLOCK_BREAK_TAGS:
            self._parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth or not data:
            return
        self._parts.append(data)

    def get_text(self) -> str:
        raw = "".join(self._parts)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        collapsed: list[str] = []
        blank_run = 0
        for line in lines:
            if not line:
                blank_run += 1
                if blank_run <= 1 and collapsed:
                    collapsed.append("")
            else:
                blank_run = 0
                collapsed.append(line)
        return "\n".join(collapsed).strip()


def _decode_xhtml_bytes(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if (
        len(raw) >= 4
        and raw[0] == 0x00
        and raw[1] == 0x3C
        and raw[2] == 0x00
        and (raw[3] in (0x3F, 0x21) or 0x41 <= raw[3] <= 0x7A)
    ):
        return raw.decode("utf-16-be", errors="replace")
    if (
        len(raw) >= 4
        and raw[0] == 0x3C
        and raw[1] == 0x00
        and (raw[2] in (0x3F, 0x21) or 0x41 <= raw[2] <= 0x7A)
        and raw[3] == 0x00
    ):
        return raw.decode("utf-16-le", errors="replace")
    return raw.decode("utf-8", errors="replace")


def _extract_html_text(raw: bytes) -> str:
    text = _decode_xhtml_bytes(raw)
    if re.search(r"<!\s*ENTITY\b", text, re.IGNORECASE):
        raise EpubExtractionError(
            "EPUB chapter contains forbidden ENTITY declaration", security=True
        )
    parser = _EpubHtmlTextExtractor()
    parser.feed(text)
    parser.close()
    return parser.get_text()


def _resolve_epub_href(base_dir: str, href: str) -> str:
    """Resolve an OPF manifest href against the OPF directory safely."""
    clean_href = unquote(href.split("#", 1)[0].split("?", 1)[0]).strip()
    if not clean_href:
        raise EpubExtractionError("EPUB manifest contains empty href")
    if clean_href.startswith("/") or _WINDOWS_DRIVE_RE.match(clean_href):
        raise EpubExtractionError(
            f"EPUB manifest href escapes archive root: {href!r}", security=True
        )
    joined = posixpath.join(base_dir, clean_href) if base_dir else clean_href
    normalized = posixpath.normpath(joined.replace("\\", "/"))
    if normalized.startswith("..") or normalized.startswith("/"):
        raise EpubExtractionError(
            f"EPUB manifest href traverses outside archive: {href!r}", security=True
        )
    return _validate_zip_member_path(normalized)


def extract_epub_text_from_bytes(
    data: bytes,
    *,
    max_chars: int | None = None,
    max_entries: int = _EPUB_MAX_ENTRIES,
    max_entry_bytes: int = _EPUB_MAX_ENTRY_BYTES,
    max_total_bytes: int = _EPUB_MAX_TOTAL_UNCOMPRESSED_BYTES,
    max_ratio: float = _EPUB_MAX_COMPRESSION_RATIO,
) -> str:
    """Extract ordered readable text from an EPUB archive using pure Python stdlib."""
    if len(data) > _EPUB_MAX_COMPRESSED_BYTES:
        raise EpubExtractionError("EPUB file exceeds maximum compressed size limit")

    try:
        zf = zipfile.ZipFile(io.BytesIO(data), "r")
    except zipfile.BadZipFile as exc:
        raise EpubExtractionError("Invalid EPUB archive (not a valid ZIP container)") from exc

    with zf:
        member_map = _validate_epub_archive(
            zf,
            max_entries=max_entries,
            max_entry_bytes=max_entry_bytes,
            max_total_bytes=max_total_bytes,
            max_ratio=max_ratio,
        )
        member_map_lower = {path.lower(): path for path in member_map}
        budget = [max_total_bytes]

        ordered_chapters: list[str] = []
        book_title = ""

        container_key = (
            "META-INF/container.xml"
            if "META-INF/container.xml" in member_map
            else member_map_lower.get("meta-inf/container.xml")
        )
        container_info = member_map.get(container_key) if container_key else None
        if container_info is not None:
            container_bytes = _read_zip_member_bounded(
                zf, container_info, budget, max_entry_bytes=max_entry_bytes
            )
            container_root = _safe_parse_xml(container_bytes)
            opf_path = ""
            for elem in container_root.iter():
                if _local_tag(elem.tag) == "rootfile":
                    candidate = elem.attrib.get("full-path", "").strip()
                    if candidate:
                        opf_path = _validate_zip_member_path(candidate)
                        break

            resolved_opf = (
                opf_path
                if opf_path in member_map
                else member_map_lower.get(opf_path.lower(), "")
            )
            if resolved_opf and resolved_opf in member_map:
                opf_bytes = _read_zip_member_bounded(
                    zf, member_map[resolved_opf], budget, max_entry_bytes=max_entry_bytes
                )
                opf_root = _safe_parse_xml(opf_bytes)
                opf_dir = posixpath.dirname(resolved_opf)

                manifest: dict[str, tuple[str, str]] = {}
                spine_ids: list[str] = []
                for elem in opf_root.iter():
                    tag = _local_tag(elem.tag)
                    if tag == "title" and not book_title and (elem.text or "").strip():
                        book_title = (elem.text or "").strip()
                    elif tag == "item":
                        item_id = elem.attrib.get("id", "").strip()
                        href = elem.attrib.get("href", "").strip()
                        media_type = elem.attrib.get("media-type", "").strip().lower()
                        if item_id and href:
                            manifest[item_id] = (href, media_type)
                    elif tag == "itemref":
                        idref = elem.attrib.get("idref", "").strip()
                        if idref:
                            spine_ids.append(idref)

                seen_paths: set[str] = set()
                for idref in spine_ids:
                    entry = manifest.get(idref)
                    if not entry:
                        continue
                    href, media_type = entry
                    if media_type and not (
                        "html" in media_type or "xml" in media_type or media_type == "text/plain"
                    ):
                        continue
                    resolved = _resolve_epub_href(opf_dir, href)
                    actual = (
                        resolved
                        if resolved in member_map
                        else member_map_lower.get(resolved.lower())
                    )
                    if actual and actual not in seen_paths:
                        seen_paths.add(actual)
                        ordered_chapters.append(actual)

        if not ordered_chapters:
            ordered_chapters = sorted(
                path
                for path in member_map
                if path.lower().endswith((".xhtml", ".html", ".htm"))
            )

        sections: list[str] = []
        if book_title:
            sections.append(f"# {book_title}")

        accumulated = len(sections[0]) if sections else 0
        for chapter_path in ordered_chapters:
            raw_chapter = _read_zip_member_bounded(
                zf, member_map[chapter_path], budget, max_entry_bytes=max_entry_bytes
            )
            chapter_text = _extract_html_text(raw_chapter)
            if not chapter_text:
                continue
            sections.append(chapter_text)
            accumulated += len(chapter_text) + 2
            if max_chars is not None and accumulated >= max_chars + 128:
                break

    combined = "\n\n".join(section for section in sections if section).strip()
    if max_chars is not None and len(combined) > max_chars:
        return combined[:max_chars]
    return combined


def extract_epub_text_from_path(
    path: Path,
    *,
    max_chars: int | None = None,
    max_file_bytes: int = _EPUB_MAX_COMPRESSED_BYTES,
) -> str:
    """Extract ordered readable text from an EPUB file on disk."""
    size = path.stat().st_size
    if size > max_file_bytes:
        raise EpubExtractionError("EPUB exceeds the per-file size limit")
    return extract_epub_text_from_bytes(path.read_bytes(), max_chars=max_chars)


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
    """Parse every chat PDF and EPUB attachment and update model context in order."""
    updated = [dict(record) for record in records]
    contexts = list(document_texts)
    has_pdf = any(_is_pdf_filename(str(record.get("filename") or "")) for record in updated)
    has_epub = any(_is_epub_filename(str(record.get("filename") or "")) for record in updated)
    if not has_pdf and not has_epub:
        return updated, contexts

    get_parse_service = None
    if has_pdf:
        from deeptutor.modules.catalog import require_module

        require_module("parsing")
        from deeptutor.services.parsing import get_parse_service as _get_parse_service

        get_parse_service = _get_parse_service

    limits = get_chat_attachment_limits()
    total_chars = sum(
        int(record.get("extracted_chars") or 0)
        for record in updated
        if not (
            _is_pdf_filename(str(record.get("filename") or ""))
            or _is_epub_filename(str(record.get("filename") or ""))
        )
    )
    claimed_indices: set[int] = set()

    for record in updated:
        filename = str(record.get("filename") or "")
        is_pdf = _is_pdf_filename(filename)
        is_epub = _is_epub_filename(filename)
        if not is_pdf and not is_epub:
            continue

        attachment_id = str(record.get("id") or "")
        previous_text = str(record.get("extracted_text") or "")
        cap = max(0, min(limits.max_chars_per_doc, limits.max_chars_total - total_chars))

        if is_epub:
            if on_progress:
                on_progress(attachment_id, "parsing", "Extracting text from EPUB archive")
            path = attachment_store.resolve_path(
                session_id=session_id,
                attachment_id=attachment_id,
                filename=filename,
            )
            error = ""
            text = ""
            security_rejected = False
            fallback_text = previous_text.strip()[:cap]
            if not cap:
                error = "total extracted-text quota exceeded"
            else:
                try:
                    if path is not None:
                        if (await asyncio.to_thread(path.stat)).st_size > limits.max_file_bytes:
                            raise EpubExtractionError("EPUB exceeds the per-file size limit")
                        text = await asyncio.to_thread(
                            extract_epub_text_from_path,
                            path,
                            max_chars=cap + 256,
                            max_file_bytes=limits.max_file_bytes,
                        )
                    elif record.get("base64"):
                        raw_bytes = base64.b64decode(str(record.get("base64") or ""), validate=False)
                        if len(raw_bytes) > limits.max_file_bytes:
                            raise EpubExtractionError("EPUB exceeds the per-file size limit")
                        text = await asyncio.to_thread(
                            extract_epub_text_from_bytes, raw_bytes, max_chars=cap + 256
                        )
                    else:
                        error = "stored EPUB attachment could not be found"
                    if not error and not text.strip():
                        error = "EPUB archive contained no readable text"
                except (EpubExtractionError, binascii.Error, ValueError, OSError) as exc:
                    logger.info("EPUB extraction failed for chat attachment %s: %s", filename, exc)
                    error = str(exc)
                    if isinstance(exc, EpubExtractionError) and exc.security:
                        security_rejected = True

            if text:
                if len(text) > cap:
                    note = "\n[truncated: chat quota hit]"
                    text = text[: cap - len(note)] + note if cap > len(note) else text[:cap]
                    record["truncated"] = True
                record["extracted_text"] = text
                record["extracted_chars"] = len(text)
                record.pop("extraction_error", None)
                record.pop("parser_error", None)
                total_chars += len(text)
                _replace_context(
                    contexts,
                    filename,
                    text,
                    "",
                    claimed_indices=claimed_indices,
                    previous_text=previous_text,
                )
                phase = "completed"
                detail = "EPUB extraction completed"
            elif fallback_text and not security_rejected:
                text = fallback_text
                record["extracted_text"] = text
                record["extracted_chars"] = len(text)
                record.pop("extraction_error", None)
                record["parser_error"] = error
                total_chars += len(text)
                _replace_context(
                    contexts,
                    filename,
                    text,
                    "",
                    claimed_indices=claimed_indices,
                    previous_text=previous_text,
                )
                phase = "fallback"
                detail = f"EPUB extraction failed; keeping prior text: {error}"
            else:
                record["extracted_text"] = ""
                record["extracted_chars"] = 0
                record["extraction_error"] = error
                _replace_context(
                    contexts,
                    filename,
                    "",
                    error,
                    claimed_indices=claimed_indices,
                    previous_text=previous_text,
                )
                phase = "failed"
                detail = f"EPUB extraction failed: {error}"

            if on_progress:
                on_progress(attachment_id, phase, detail)
            continue

        # PDF path
        if on_progress:
            on_progress(attachment_id, "submitting", "Submitting to the configured document parser")
        path = attachment_store.resolve_path(
            session_id=session_id,
            attachment_id=attachment_id,
            filename=filename,
        )
        error = ""
        text = ""
        fallback_text = _pdf_content(previous_text[:cap])
        if path is None:
            error = "stored attachment could not be found for configured parsing"
        elif not cap:
            error = "total extracted-text quota exceeded"
        else:
            try:
                if (await asyncio.to_thread(path.stat)).st_size > limits.max_file_bytes:
                    raise ValueError("PDF exceeds the per-file size limit")
                assert get_parse_service is not None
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
            _replace_context(
                contexts,
                filename,
                text,
                "",
                claimed_indices=claimed_indices,
                previous_text=previous_text,
            )
            phase = "fallback"
            detail = f"Configured parser failed; using local PDF text: {error}"
        else:
            record["extracted_text"] = ""
            record["extracted_chars"] = 0
            record["extraction_error"] = error
            _replace_context(
                contexts,
                filename,
                text,
                error,
                claimed_indices=claimed_indices,
                previous_text=previous_text,
            )
            phase = "failed"
            detail = f"Document parsing failed: {error}"
        if text and phase in {"completed", "partial"}:
            _replace_context(
                contexts,
                filename,
                text,
                "",
                claimed_indices=claimed_indices,
                previous_text=previous_text,
            )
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


def _matches_filename_context(context: str, filename: str) -> bool:
    exact_header = f"[File: {filename}]"
    return (
        context == exact_header
        or context.startswith(f"{exact_header}\n")
        or context.startswith(f"[File: {filename} - ")
        or context.startswith(f"[File: {filename} \u2014 ")
        or context.startswith(f"[File: {filename} \u2013 ")
    )


def _replace_context(
    contexts: list[str],
    filename: str,
    text: str,
    error: str,
    *,
    claimed_indices: set[int] | None = None,
    previous_text: str = "",
) -> None:
    replacement = (
        f"[File: {filename}]\n{text}"
        if not error
        else f"[File: {filename} - could not be read: {error}]"
    )
    claimed = claimed_indices if claimed_indices is not None else set()

    if previous_text:
        expected_prior = f"[File: {filename}]\n{previous_text}"
        for index, context in enumerate(contexts):
            if index in claimed:
                continue
            if context == expected_prior:
                contexts[index] = replacement
                claimed.add(index)
                return

    for index, context in enumerate(contexts):
        if index in claimed:
            continue
        if _matches_filename_context(context, filename):
            contexts[index] = replacement
            claimed.add(index)
            return

    contexts.append(replacement)
    claimed.add(len(contexts) - 1)
