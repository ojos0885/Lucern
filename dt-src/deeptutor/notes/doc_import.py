"""Import external documents (.docx, .md, text-layer .pdf) into editable note pages."""

from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path
import posixpath
import re
import stat
from typing import Any
import xml.etree.ElementTree as ET
import xml.parsers.expat as expat
import zipfile

from deeptutor.notes.blocks import blocks_to_markdown, import_markdown_blocks

SUPPORTED_NOTE_IMPORT_EXTENSIONS = frozenset({".md", ".markdown", ".docx", ".pdf"})
MAX_NOTE_IMPORT_BYTES = 25 * 1024 * 1024
_DOCX_MAX_ENTRIES = 500
_DOCX_MAX_ENTRY_BYTES = 16 * 1024 * 1024
_DOCX_MAX_TOTAL_BYTES = 64 * 1024 * 1024
_DOCX_MAX_RATIO = 100
_PDF_MAX_PAGES = 300
_CHUNK_SIZE = 64 * 1024

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_XML_FORBIDDEN_DECL_RE = re.compile(
    rb"<!\s*(?:DOCTYPE|ENTITY|ELEMENT|ATTLIST)\b",
    re.IGNORECASE,
)
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_HEADING_STYLE_RE = re.compile(r"^(?:heading|标题)\s*([1-6])$", re.IGNORECASE)


class NoteDocumentImportError(ValueError):
    """Raised when a document cannot be imported into an editable note page."""

    def __init__(self, message: str, *, code: str = "import_error") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ImportedNoteDocument:
    """Structured editable note representation produced from an external document."""

    title: str
    markdown: str
    blocks: list[dict[str, Any]]
    source_format: str
    source_filename: str
    page_count: int | None = None


def _validate_archive_path(name: str) -> str:
    if not name or "\x00" in name:
        raise NoteDocumentImportError(
            "Document archive contains an invalid path", code="security_violation"
        )
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or _WINDOWS_DRIVE_RE.match(normalized):
        raise NoteDocumentImportError(
            f"Document archive contains an absolute path: {name!r}", code="security_violation"
        )
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise NoteDocumentImportError(
            f"Document archive contains a path traversal entry: {name!r}",
            code="security_violation",
        )
    cleaned = posixpath.normpath("/".join(parts)) if parts else ""
    if not cleaned or cleaned == "." or cleaned.startswith("..") or cleaned.startswith("/"):
        raise NoteDocumentImportError(
            f"Document archive contains an unsafe entry path: {name!r}",
            code="security_violation",
        )
    return cleaned


def _read_bounded_member(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    budget: list[int],
    *,
    max_entry_bytes: int = _DOCX_MAX_ENTRY_BYTES,
) -> bytes:
    chunks: list[bytes] = []
    entry_read = 0
    with zf.open(info, "r") as stream:
        while True:
            chunk = stream.read(_CHUNK_SIZE)
            if not chunk:
                break
            entry_read += len(chunk)
            budget[0] -= len(chunk)
            if entry_read > max_entry_bytes:
                raise NoteDocumentImportError(
                    f"DOCX entry {info.filename!r} exceeds uncompressed size limit",
                    code="too_large",
                )
            if budget[0] < 0:
                raise NoteDocumentImportError(
                    "DOCX archive exceeds total uncompressed extraction limit",
                    code="too_large",
                )
            chunks.append(chunk)
    return b"".join(chunks)


def _safe_parse_xml(raw: bytes) -> ET.Element:
    if _XML_FORBIDDEN_DECL_RE.search(raw):
        raise NoteDocumentImportError(
            "DOCX XML contains forbidden DTD or ENTITY declaration",
            code="security_violation",
        )
    checker = expat.ParserCreate()

    def _forbid(*_args: object, **_kwargs: object) -> None:
        raise NoteDocumentImportError(
            "DOCX XML contains forbidden DTD or ENTITY declaration",
            code="security_violation",
        )

    checker.StartDoctypeDeclHandler = _forbid
    checker.EntityDeclHandler = _forbid
    checker.UnparsedEntityDeclHandler = _forbid
    checker.NotationDeclHandler = _forbid
    checker.ExternalEntityRefHandler = lambda *_a: 0
    try:
        checker.Parse(raw, True)
        return ET.fromstring(raw)
    except NoteDocumentImportError:
        raise
    except (expat.ExpatError, ET.ParseError) as exc:
        raise NoteDocumentImportError(
            f"Malformed DOCX XML content: {exc}", code="invalid_archive"
        ) from exc


def _w_attr(elem: ET.Element, name: str) -> str:
    return elem.attrib.get(f"{_W_NS}{name}", elem.attrib.get(name, ""))


def _is_toggle_enabled(rpr: ET.Element | None, tag: str) -> bool:
    if rpr is None:
        return False
    node = rpr.find(f"{_W_NS}{tag}")
    if node is None:
        return False
    val = _w_attr(node, "val").strip().lower()
    return val not in {"0", "false", "off", "none"}


def _extract_run_markdown(run: ET.Element) -> str:
    parts: list[str] = []
    for child in run:
        if child.tag == f"{_W_NS}t":
            if child.text:
                parts.append(child.text)
        elif child.tag == f"{_W_NS}tab":
            parts.append("    ")
        elif child.tag in {f"{_W_NS}br", f"{_W_NS}cr"}:
            parts.append("\n")
    text = "".join(parts)
    if not text:
        return ""
    if not text.strip():
        return text

    rpr = run.find(f"{_W_NS}rPr")
    bold = _is_toggle_enabled(rpr, "b")
    italic = _is_toggle_enabled(rpr, "i")
    if not (bold or italic):
        return text

    def _style_segment(segment: str) -> str:
        if not segment.strip():
            return segment
        leading_ws = segment[: len(segment) - len(segment.lstrip(" \t"))]
        trailing_ws = segment[len(segment.rstrip(" \t")) :]
        core = segment.strip(" \t")
        if bold and italic:
            core = f"***{core}***"
        elif bold:
            core = f"**{core}**"
        elif italic:
            core = f"*{core}*"
        return f"{leading_ws}{core}{trailing_ws}"

    return "\n".join(_style_segment(line) for line in text.split("\n"))


def _extract_paragraph_markdown(para: ET.Element) -> str:
    ppr = para.find(f"{_W_NS}pPr")
    style_val = ""
    is_list = False
    if ppr is not None:
        pstyle = ppr.find(f"{_W_NS}pStyle")
        if pstyle is not None:
            style_val = _w_attr(pstyle, "val").strip()
        if ppr.find(f"{_W_NS}numPr") is not None:
            is_list = True

    pieces: list[str] = []
    for child in para:
        if child.tag == f"{_W_NS}r":
            pieces.append(_extract_run_markdown(child))
        elif child.tag == f"{_W_NS}hyperlink":
            for sub in child.findall(f"{_W_NS}r"):
                pieces.append(_extract_run_markdown(sub))
    raw_text = "".join(pieces).strip()
    if not raw_text:
        return ""

    # Normalize multi-line soft breaks inside a paragraph cleanly.
    text = re.sub(r"[ \t]+\n", "\n", raw_text)

    if style_val:
        lower = style_val.lower()
        if lower == "title":
            return f"# {text}"
        if lower == "subtitle":
            return f"## {text}"
        match = _HEADING_STYLE_RE.match(style_val)
        if match:
            level = int(match.group(1))
            return f"{'#' * level} {text}"
        if "list" in lower:
            is_list = True

    if is_list:
        single_line = " ".join(part.strip() for part in text.splitlines() if part.strip())
        return f"- {single_line}"
    return text


def _extract_table_markdown(tbl: ET.Element) -> str:
    rows: list[list[str]] = []
    for tr in tbl.findall(f"{_W_NS}tr"):
        row_cells: list[str] = []
        for tc in tr.findall(f"{_W_NS}tc"):
            cell_lines = [
                _extract_paragraph_markdown(p)
                .replace("|", "\\|")
                .replace("\n", "<br>")
                for p in tc.findall(f"{_W_NS}p")
            ]
            cell_text = " ".join(line.strip() for line in cell_lines if line.strip())
            row_cells.append(cell_text)
        if any(row_cells):
            rows.append(row_cells)
    if not rows:
        return ""
    col_count = max(len(r) for r in rows)
    normalized = [r + [""] * (col_count - len(r)) for r in rows]
    header = "| " + " | ".join(normalized[0]) + " |"
    divider = "| " + " | ".join("---" for _ in range(col_count)) + " |"
    body = ["| " + " | ".join(r) + " |" for r in normalized[1:]]
    return "\n".join([header, divider, *body])


def extract_docx_markdown(
    data: bytes,
    *,
    max_entries: int = _DOCX_MAX_ENTRIES,
    max_entry_bytes: int = _DOCX_MAX_ENTRY_BYTES,
    max_total_bytes: int = _DOCX_MAX_TOTAL_BYTES,
    max_ratio: float = _DOCX_MAX_RATIO,
) -> str:
    """Safely extract structured Markdown from a `.docx` file using pure Python."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data), "r")
    except zipfile.BadZipFile as exc:
        raise NoteDocumentImportError(
            "Invalid DOCX file (not a valid ZIP archive)", code="invalid_archive"
        ) from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > max_entries:
            raise NoteDocumentImportError(
                f"DOCX archive exceeds maximum entry limit ({len(infos)} > {max_entries})",
                code="too_large",
            )
        members: dict[str, zipfile.ZipInfo] = {}
        total_declared = 0
        for info in infos:
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise NoteDocumentImportError(
                    f"DOCX archive contains symbolic link: {info.filename!r}",
                    code="security_violation",
                )
            if info.is_dir():
                raw_dir = info.filename.rstrip("/\\")
                if raw_dir:
                    _validate_archive_path(raw_dir)
                continue
            safe = _validate_archive_path(info.filename)
            if info.file_size > max_entry_bytes:
                raise NoteDocumentImportError(
                    f"DOCX entry {safe!r} exceeds size limit", code="too_large"
                )
            total_declared += info.file_size
            if total_declared > max_total_bytes:
                raise NoteDocumentImportError(
                    "DOCX archive exceeds total uncompressed size limit", code="too_large"
                )
            if info.file_size > 1_048_576:
                if info.compress_size <= 0 or (info.file_size / info.compress_size) > max_ratio:
                    raise NoteDocumentImportError(
                        f"DOCX entry {safe!r} exceeds safe compression ratio",
                        code="too_large",
                    )
            members[safe] = info

        doc_info = members.get("word/document.xml")
        if doc_info is None:
            for member_name, member_info in members.items():
                if member_name.lower() == "word/document.xml":
                    doc_info = member_info
                    break
        if doc_info is None:
            raise NoteDocumentImportError(
                "DOCX archive is missing word/document.xml", code="invalid_archive"
            )
        budget = [max_total_bytes]
        raw_xml = _read_bounded_member(zf, doc_info, budget, max_entry_bytes=max_entry_bytes)

    root = _safe_parse_xml(raw_xml)
    body = root.find(f"{_W_NS}body")
    if body is None:
        return ""

    blocks: list[str] = []

    def _collect_body_blocks(container: ET.Element) -> None:
        for child in container:
            if child.tag == f"{_W_NS}p":
                md = _extract_paragraph_markdown(child)
                if md:
                    blocks.append(md)
            elif child.tag == f"{_W_NS}tbl":
                table_md = _extract_table_markdown(child)
                if table_md:
                    blocks.append(table_md)
            elif child.tag == f"{_W_NS}sdt":
                sdt_content = child.find(f"{_W_NS}sdtContent")
                if sdt_content is not None:
                    _collect_body_blocks(sdt_content)

    _collect_body_blocks(body)
    return "\n\n".join(blocks).strip()


def extract_markdown_from_bytes(data: bytes) -> str:
    """Decode Markdown bytes (stripping UTF-8 BOM and normalizing line endings)."""
    text = data.decode("utf-8", errors="replace").lstrip("\ufeff")
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def extract_text_layer_pdf_markdown(
    data: bytes, *, max_pages: int = _PDF_MAX_PAGES
) -> tuple[str, int]:
    """Extract editable Markdown from a PDF that carries an embedded text layer."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise NoteDocumentImportError(
            "PDF text-layer extraction requires pypdf to be installed",
            code="dependency_missing",
        ) from exc

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise NoteDocumentImportError(
            f"Unable to open PDF document: {exc}", code="invalid_archive"
        ) from exc

    if getattr(reader, "is_encrypted", False):
        try:
            decrypted = reader.decrypt("")
        except Exception as exc:
            raise NoteDocumentImportError(
                "Encrypted PDF cannot be imported into notes directly",
                code="invalid_archive",
            ) from exc
        if not decrypted:
            raise NoteDocumentImportError(
                "Encrypted PDF cannot be imported into notes directly",
                code="invalid_archive",
            )

    try:
        total_pages = len(reader.pages)
    except Exception as exc:
        raise NoteDocumentImportError(
            f"Unable to read PDF pages: {exc}", code="invalid_archive"
        ) from exc
    if total_pages == 0:
        raise NoteDocumentImportError("PDF contains no pages", code="empty_document")

    pages_to_read = min(total_pages, max_pages)
    sections: list[str] = []
    non_ws_chars = 0

    for idx in range(pages_to_read):
        try:
            raw_page_text = reader.pages[idx].extract_text() or ""
        except Exception as exc:
            raise NoteDocumentImportError(
                f"Unable to extract text from PDF page {idx + 1}: {exc}",
                code="invalid_archive",
            ) from exc
        cleaned_lines = [
            re.sub(r"[ \t]+", " ", line).strip()
            for line in raw_page_text.replace("\r\n", "\n").splitlines()
        ]
        paragraphs: list[str] = []
        current: list[str] = []
        for line in cleaned_lines:
            if not line:
                if current:
                    paragraphs.append(" ".join(current))
                    current = []
            else:
                current.append(line)
        if current:
            paragraphs.append(" ".join(current))
        page_body = "\n\n".join(paragraphs).strip()
        non_ws_chars += len(re.sub(r"\s+", "", page_body))
        if page_body:
            if pages_to_read > 1:
                sections.append(f"## Page {idx + 1}\n\n{page_body}")
            else:
                sections.append(page_body)

    if non_ws_chars == 0:
        raise NoteDocumentImportError(
            "This PDF has no extractable text layer (likely a scanned image PDF). "
            "Run OCR or MinerU parsing first before importing as an editable note.",
            code="empty_text_layer",
        )

    return "\n\n".join(sections).strip(), total_pages


def _derive_import_title(markdown: str, filename: str, explicit_title: str | None) -> str:
    if explicit_title and explicit_title.strip():
        return explicit_title.strip()[:120]
    for raw in markdown.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
            if heading:
                return heading[:120]
        break
    stem = Path(filename).stem.strip()
    return (stem or "Imported Note")[:120]


def parse_document_for_note(
    data: bytes,
    filename: str,
    *,
    title: str | None = None,
    max_bytes: int = MAX_NOTE_IMPORT_BYTES,
) -> ImportedNoteDocument:
    """Convert `.docx`, `.md`, or text-layer `.pdf` bytes into validated note blocks."""
    if len(data) > max_bytes:
        raise NoteDocumentImportError(
            f"Document exceeds the {max_bytes // (1024 * 1024)} MB note import limit",
            code="too_large",
        )
    safe_name = Path(filename or "document").name
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_NOTE_IMPORT_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_NOTE_IMPORT_EXTENSIONS))
        raise NoteDocumentImportError(
            f"Unsupported note import format '{ext or '(none)'}'. Supported: {supported}",
            code="unsupported_format",
        )

    page_count: int | None = None
    if ext in {".md", ".markdown"}:
        markdown = extract_markdown_from_bytes(data)
        source_format = "markdown"
    elif ext == ".docx":
        markdown = extract_docx_markdown(data)
        source_format = "docx"
    else:
        markdown, page_count = extract_text_layer_pdf_markdown(data)
        source_format = "pdf"

    if not markdown.strip():
        raise NoteDocumentImportError(
            f"No editable text could be extracted from '{safe_name}'",
            code="empty_document",
        )

    blocks = import_markdown_blocks(markdown)
    canonical_markdown = blocks_to_markdown(blocks) or markdown
    resolved_title = _derive_import_title(markdown, safe_name, title)
    return ImportedNoteDocument(
        title=resolved_title,
        markdown=canonical_markdown,
        blocks=blocks,
        source_format=source_format,
        source_filename=safe_name,
        page_count=page_count,
    )


def import_document_to_note_page(
    storage: Any,
    *,
    data: bytes,
    filename: str,
    title: str | None = None,
    parent_id: str | None = None,
) -> Any:
    """Parse an uploaded `.docx` / `.md` / text-layer `.pdf` and create an editable note page."""
    imported = parse_document_for_note(data, filename, title=title)
    return storage.create_document(
        title=imported.title,
        content=imported.markdown,
        blocks=imported.blocks,
        parent_id=parent_id,
    )


__all__ = [
    "ImportedNoteDocument",
    "MAX_NOTE_IMPORT_BYTES",
    "NoteDocumentImportError",
    "SUPPORTED_NOTE_IMPORT_EXTENSIONS",
    "extract_docx_markdown",
    "extract_markdown_from_bytes",
    "extract_text_layer_pdf_markdown",
    "import_document_to_note_page",
    "parse_document_for_note",
]
