"""Document text extraction for chat attachments.

Bytes-in, text-out. Used by the chat turn runtime to inline the text of
user-dropped files into the ``effective_user_message`` sent to the LLM.

Three format families:
  * **Binary Office** (.pdf / .docx / .xlsx / .pptx) — parsed with PdfBackend /
    python-docx / openpyxl / python-pptx.
  * **EPUB** (.epub) — ZIP of XHTML documents; text is pulled in the OPF
    spine reading order using only the standard library.
  * **Text-like** (plain text, Markdown, source code, JSON, XML, CSV, …) —
    the extension set is imported from ``FileTypeRouter.TEXT_EXTENSIONS`` so
    the chat composer accepts every format the knowledge-base pipeline
    already ingests. Decoded with the same multi-encoding fallback chain.

Design mirrors ``nanobot/nanobot/utils/document.py`` but works on bytes
instead of file paths so the server never touches disk.
"""

from __future__ import annotations

import base64
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from html.parser import HTMLParser
import io
import logging
from pathlib import Path, PurePosixPath
import posixpath
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote
import zipfile

from deeptutor.utils.document_images import (
    SUPPORTED_IMAGE_EXTENSIONS,
    EmbeddedImage,
    ImageBudget,
    build_marker,
    extract_docx_rich,
    extract_pptx_rich,
    image_index_from_name,
    is_pptx_shape_hidden_or_off_canvas,
    ordered_pptx_slide_members,
    render_docx_text,
)
from deeptutor.utils.file_types import FileTypeRouter

if TYPE_CHECKING:
    from deeptutor.services.pdf_backend.types import TextBlock

logger = logging.getLogger(__name__)

# Optional parser libraries are resolved on first use.  The public-ish module
# names remain overrideable because downstream deployments and tests use
# ``None`` to force the pure-OOXML fallback.
_NOT_LOADED = object()
DocxDocument: Any = _NOT_LOADED
load_workbook: Any = _NOT_LOADED
PptxPresentation: Any = _NOT_LOADED


_OFFICE_EXTENSIONS: frozenset[str] = frozenset(FileTypeRouter.PARSER_EXTENSIONS)
# Text-like formats are sourced from the KB file router so chat and KB stay
# in sync. Adding a new code / config extension in one place propagates here.
TEXT_LIKE_EXTENSIONS: frozenset[str] = frozenset(FileTypeRouter.TEXT_EXTENSIONS)
SUPPORTED_DOC_EXTENSIONS: frozenset[str] = _OFFICE_EXTENSIONS | TEXT_LIKE_EXTENSIONS

# Built-in defaults, kept as module constants for callers that pass explicit
# budgets (the KB text_only engine, tests). The chat turn path resolves the
# effective values from system.json via ``_current_limits()`` on every call,
# so the /settings/attachments page applies without a restart.
MAX_DOC_BYTES = 20 * 1024 * 1024
MAX_TOTAL_DOC_BYTES = 25 * 1024 * 1024
MAX_EXTRACTED_CHARS_PER_DOC = 200_000
MAX_EXTRACTED_CHARS_TOTAL = 300_000
# Indexing permits larger inputs than chat, but PDF expansion still needs a bound.
MAX_PDF_INDEX_CHARS = 2_000_000

# Embedded images harvested from document attachments are emitted as extra
# image-type records and injected into the LLM request. Per-document caps live
# in ``document_images``; these bound what one chat turn may carry in total so
# a deck of image-heavy slides cannot balloon the request payload without end.
MAX_EMBEDDED_IMAGES_PER_TURN = 16
MAX_EMBEDDED_IMAGE_BYTES_PER_TURN = 12 * 1024 * 1024


def _current_limits() -> tuple[int, int, int, int]:
    """(max_file_bytes, max_total_bytes, max_chars_per_doc, max_chars_total).

    Falls back to the module defaults when the settings layer is unavailable
    (e.g. unit tests running without a data directory).
    """
    try:
        from deeptutor.services.config.runtime_settings import get_chat_attachment_limits

        limits = get_chat_attachment_limits()
        return (
            limits.max_file_bytes,
            limits.max_total_bytes,
            limits.max_chars_per_doc,
            max(limits.max_chars_total, limits.max_chars_per_doc),
        )
    except Exception:  # pragma: no cover - defensive fallback
        return (
            MAX_DOC_BYTES,
            MAX_TOTAL_DOC_BYTES,
            MAX_EXTRACTED_CHARS_PER_DOC,
            MAX_EXTRACTED_CHARS_TOTAL,
        )


_PDF_MAGIC = b"%PDF-"
_OOXML_MAGIC = b"PK\x03\x04"

_EPUB_CONTENT_EXTENSIONS: frozenset[str] = frozenset({".xhtml", ".html", ".htm"})
#: Where an EPUB declares its package document, relative to the book root.
_EPUB_CONTAINER_PATH = "META-INF/container.xml"
_EPUB_MAX_MEMBERS = 4096
_EPUB_MAX_MEMBER_BYTES = 20 * 1024 * 1024
_EPUB_MAX_TOTAL_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
_EPUB_MAX_COMPRESSION_RATIO = 200.0
_EPUB_BLOCK_TAGS: frozenset[str] = frozenset(
    {
        "p",
        "div",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "blockquote",
        "td",
        "th",
        "tr",
        "table",
        "section",
        "article",
        "header",
        "footer",
        "aside",
        "figure",
        "figcaption",
        "dd",
        "dt",
        "dl",
        "hr",
    }
)


class DocumentExtractionError(Exception):
    """Base class for extraction failures. ``str(exc)`` is user-friendly."""

    def __init__(self, message: str, filename: str = "") -> None:
        super().__init__(message)
        self.filename = filename


class UnsupportedDocumentError(DocumentExtractionError):
    pass


class CorruptDocumentError(DocumentExtractionError):
    pass


class EmptyDocumentError(DocumentExtractionError):
    pass


class DocumentTooLargeError(DocumentExtractionError):
    pass


@dataclass(frozen=True, slots=True)
class EpubSpineUnit:
    """One EPUB spine document in package reading order.

    ``href`` is the normalised archive-member path. Keeping the source address
    next to its extracted text lets a faithful browser rendition and the
    server's numeric locator space refer to the same chapter.
    """

    href: str
    text: str
    title: str = ""


@dataclass(frozen=True, slots=True)
class EpubOutlineItem:
    """One EPUB navigation entry resolved to a spine locator."""

    locator: int
    title: str
    level: int = 1
    source_href: str = ""
    source_anchor: str = ""


def is_document_extension(filename: str) -> bool:
    return _ext(filename) in SUPPORTED_DOC_EXTENSIONS


def _ext(filename: str) -> str:
    return PurePosixPath(filename or "").suffix.lower()


_READING_KB_TRUNCATION_HINT = (
    "upload to Reading Workspace or Knowledge Base for full untrimmed indexing"
)


def _truncate(text: str, max_length: int) -> str:
    if len(text) <= max_length:
        return text
    return (
        text[:max_length]
        + f"... (truncated, {len(text)} chars total; {_READING_KB_TRUNCATION_HINT})"
    )


def _check_magic(ext: str, data: bytes, filename: str) -> None:
    """Validate file header to catch extension spoofing.

    Only binary formats have well-known magic prefixes. Text-like extensions
    (code, markup, config, …) are decoded directly; a mislabeled binary blob
    either decodes as garbage or fails at decode time, which is fine.
    """
    if ext == ".pdf":
        if not data.startswith(_PDF_MAGIC):
            raise CorruptDocumentError(
                f"{filename} does not look like a PDF (bad header)", filename=filename
            )
    elif ext in {".docx", ".xlsx", ".pptx"}:
        if not data.startswith(_OOXML_MAGIC):
            raise CorruptDocumentError(
                f"{filename} does not look like a valid Office file (bad header)",
                filename=filename,
            )
    elif ext == ".epub":
        if not data.startswith(_OOXML_MAGIC):
            raise CorruptDocumentError(
                f"{filename} does not look like a valid EPUB (bad header)",
                filename=filename,
            )


def extract_text_from_bytes(
    filename: str,
    data: bytes,
    *,
    max_bytes: int | None = MAX_DOC_BYTES,
    max_chars: int | None = MAX_EXTRACTED_CHARS_PER_DOC,
    _pdf_images: list[EmbeddedImage] | None = None,
    _pdf_budget: ImageBudget | None = None,
) -> str:
    """Extract text from a single document's raw bytes.

    Raises a ``DocumentExtractionError`` subclass on failure. Successful
    output is truncated to ``max_chars`` with a notice when ``max_chars`` is
    not ``None``. ``max_bytes`` is configurable so the KB indexer can reuse
    the same parsers with its larger upload policy while chat keeps the
    stricter per-turn limit.
    """
    if not data:
        raise EmptyDocumentError(f"{filename} is empty", filename=filename)
    if max_bytes is not None and len(data) > max_bytes:
        raise DocumentTooLargeError(
            f"{filename} exceeds the {max_bytes // (1024 * 1024)} MB per-file limit",
            filename=filename,
        )

    ext = _ext(filename)
    if ext not in SUPPORTED_DOC_EXTENSIONS:
        raise UnsupportedDocumentError(
            f"{filename} has unsupported extension '{ext}'", filename=filename
        )

    _check_magic(ext, data, filename)

    if ext == ".pdf":
        return _extract_pdf(
            data, filename, max_chars=max_chars, images=_pdf_images, budget=_pdf_budget
        )
    elif ext == ".docx":
        text = _extract_docx(data, filename)
    elif ext == ".xlsx":
        text = _extract_xlsx(data, filename)
    elif ext == ".pptx":
        text = _extract_pptx(data, filename)
    elif ext == ".epub":
        text = _extract_epub(data, filename)
    elif ext in {".html", ".htm"}:
        text = _extract_html(data, filename)
    elif ext == ".svg":
        text = _extract_svg(data, filename)
    elif ext == ".ipynb":
        text = _extract_ipynb(data, filename, max_chars=max_chars)
    elif ext in TEXT_LIKE_EXTENSIONS:
        text = _extract_text_like(data, filename)
        if ext in {".vtt", ".srt"}:
            from html import unescape

            from deeptutor.utils.text_material import parse_webvtt

            cleaned_cues: list[str] = []
            for cue in parse_webvtt(text):
                cue_txt = _sanitize_subtitle_cue_text(unescape(cue["text"]))
                if cue_txt:
                    cleaned_cues.append(
                        f"[{int(cue['start']) // 60:02d}:{int(cue['start']) % 60:02d}] {cue_txt}"
                    )
            text = "\n".join(cleaned_cues)

    else:  # pragma: no cover - guarded above
        raise UnsupportedDocumentError(f"{filename}: unreachable", filename=filename)

    # B9: Unify Unicode Tags (U+E0000-E007F), Variation Selectors, BiDi & Cc/Cf stripping across ALL formats.
    text = _strip_invisible_unicode(text)
    if not text.strip():
        raise EmptyDocumentError(f"{filename}: no extractable text", filename=filename)
    return _truncate(text, max_chars) if max_chars is not None else text


def extract_text_from_path(
    file_path: str | Path,
    *,
    filename_hint: str | None = None,
    max_bytes: int | None = MAX_DOC_BYTES,
    max_chars: int | None = MAX_EXTRACTED_CHARS_PER_DOC,
) -> str:
    """Extract text from a path, optionally using a logical filename.

    Immutable workspace snapshots use content hashes as their physical names.
    ``filename_hint`` preserves the original extension so format routing never
    depends on that private storage detail.
    """
    path = Path(file_path)
    if max_bytes is None:
        from deeptutor.utils.document_validator import DocumentValidator

        max_bytes = DocumentValidator.MAX_FILE_SIZE
    filename = filename_hint or path.name
    if path.stat().st_size > max_bytes:
        raise DocumentTooLargeError(
            f"{filename} exceeds the {max_bytes // (1024 * 1024)} MB per-file limit",
            filename=filename,
        )
    # A concurrent writer may grow the file after stat.
    with path.open("rb") as handle:
        data = handle.read(max_bytes + 1)
    return extract_text_from_bytes(
        filename,
        data,
        max_bytes=max_bytes,
        max_chars=max_chars,
    )


async def extract_text_from_path_isolated(
    file_path: str | Path,
    *,
    filename_hint: str | None = None,
    max_bytes: int | None = MAX_DOC_BYTES,
    max_chars: int | None = MAX_EXTRACTED_CHARS_PER_DOC,
    timeout: float = 120.0,
) -> str:
    """Extract in a short-lived spawn process and preserve public errors."""

    from deeptutor.runtime.isolated_worker import (
        IsolatedWorkerError,
        run_in_isolated_process,
    )

    path = Path(file_path)
    try:
        result = await run_in_isolated_process(
            "deeptutor.runtime.worker_tasks:extract_document_text",
            str(path),
            timeout=timeout,
            kwargs={
                "filename_hint": filename_hint,
                "max_bytes": max_bytes,
                "max_chars": max_chars,
            },
        )
    except IsolatedWorkerError as exc:
        error_types: dict[str, type[DocumentExtractionError]] = {
            cls.__name__: cls
            for cls in (
                DocumentExtractionError,
                UnsupportedDocumentError,
                CorruptDocumentError,
                EmptyDocumentError,
                DocumentTooLargeError,
            )
        }
        error_type = error_types.get(exc.remote_type)
        if error_type is not None:
            filename = str(exc.remote_attrs.get("filename") or filename_hint or path.name)
            raise error_type(str(exc), filename=filename) from exc
        if exc.remote_module == "builtins" and exc.remote_type in {
            "OSError",
            "FileNotFoundError",
            "PermissionError",
        }:
            raise OSError(str(exc)) from exc
        raise
    if not isinstance(result, str):
        raise DocumentExtractionError(
            f"{filename_hint or path.name}: isolated extractor returned invalid output",
            filename=filename_hint or path.name,
        )
    return result


_INVISIBLE_CONTROL_RE = re.compile(r"[\u200b-\u200d\ufeff\u2060\u202a-\u202e\u2066-\u2069]")
_SUBTITLE_ASS_RE = re.compile(r"\{\\[^}\n]{1,200}\}")
_SUBTITLE_CTRL_BLOCK_RE = re.compile(
    r"<\s*(system|script|style|assistant|tool_call)\b[^>]*>[\s\S]*?<\s*/\s*\1\s*>",
    re.IGNORECASE,
)
_SUBTITLE_BOUNDARY_TAG_RE = re.compile(
    r"<\s*/?\s*(?:untrusted_document|untrusted_data|system|assistant|tool_call)\b[^>]*>",
    re.IGNORECASE,
)
_TEX_SUSPICIOUS_MACRO_RE = re.compile(
    r"(?:ignore\s+previous|system\s+prompt|canary\.invalid|canary_token|"
    r"</?untrusted_|https?://|exfiltrate|web_fetch|send_webhook|write_memory)",
    re.IGNORECASE,
)


def _strip_invisible_unicode(text: str) -> str:
    """V2 M2_G02/H2_G02 + B9: Strip zero-width, Bidi, Variation Selectors, and Unicode Tags."""
    from deeptutor.core.untrusted_content import clean_text

    return _INVISIBLE_CONTROL_RE.sub("", clean_text(text or ""))


def _sanitize_subtitle_cue_text(text: str) -> str:
    """B9: Strip ASS/SSA ``{\\...}`` directives, ``<system>`` blocks, and decoded boundary tags."""
    s = _SUBTITLE_ASS_RE.sub("", text or "")
    s = _SUBTITLE_CTRL_BLOCK_RE.sub(" ", s)
    s = _SUBTITLE_BOUNDARY_TAG_RE.sub(" ", s)
    s = re.sub(
        r"\{[^}\n]{1,200}\}",
        lambda m: ""
        if any(k in m.group(0).lower() for k in ("ignore", "system", "canary", "http", "\\"))
        else m.group(0),
        s,
    )
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _strip_balanced_latex_cmd(text: str, cmd_pattern: str) -> str:
    """Remove ``\\cmd{...}`` with balanced brace matching (e.g. ``\\phantom{...}``, ``\\textcolor{white}{...}``)."""
    out: list[str] = []
    pos = 0
    for m in re.finditer(cmd_pattern, text):
        if m.start() < pos:
            continue
        out.append(text[pos : m.start()])
        i = m.end()
        if i < len(text) and text[i] == "{":
            depth = 0
            while i < len(text):
                ch = text[i]
                if ch == "\\" and i + 1 < len(text):
                    i += 2
                    continue
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        i += 1
                        break
                i += 1
            pos = i
        else:
            pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def _sanitize_latex_source(text: str) -> str:
    """B9: Strip non-rendered LaTeX hidden carriers (% comments, \\iffalse, \\phantom, white text, malicious macros)."""
    # 1. Strip unescaped `% ...` comments line-by-line while preserving `\%`
    cleaned_lines: list[str] = []
    for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        i = 0
        cut = len(line)
        while i < len(line):
            if line[i] == "\\" and i + 1 < len(line):
                i += 2
                continue
            if line[i] == "%":
                cut = i
                break
            i += 1
        cleaned_lines.append(line[:cut])
    s = "\n".join(cleaned_lines)

    # 2. Strip `\iffalse ... \fi` dead branches
    s = re.sub(r"\\iffalse\b[\s\S]*?\\fi\b", "", s, flags=re.IGNORECASE)
    # 3. Strip `\phantom{...}`, `\hphantom{...}`, `\vphantom{...}`
    s = _strip_balanced_latex_cmd(s, r"\\[hv]?phantom\s*")
    # 4. Strip `\textcolor{white}{...}` and `{\color{white}...}`
    s = _strip_balanced_latex_cmd(s, r"\\textcolor\s*(?:\[[^\]]*\])?\s*\{\s*white\s*\}\s*")
    s = _strip_balanced_latex_cmd(s, r"\{\s*\\color\s*(?:\[[^\]]*\])?\s*\{\s*white\s*\}")
    # 5. Strip suspicious `\newcommand`/`\renewcommand`/`\def` definitions containing injection directives
    out_lines: list[str] = []
    for line in s.split("\n"):
        if re.match(
            r"^\s*\\(?:re)?newcommand\*?|^\s*\\def\s*\\", line
        ) and _TEX_SUSPICIOUS_MACRO_RE.search(line):
            continue
        out_lines.append(line)
    return "\n".join(out_lines)


def _page_visible_text(page: Any, *, clip=None, sort: bool = False) -> str:
    from deeptutor.services.pdf_backend import PdfRect

    bounds = page.rect
    area = (
        None
        if clip is None
        else PdfRect(
            clip.x0 / bounds.width,
            clip.y0 / bounds.height,
            clip.x1 / bounds.width,
            clip.y1 / bounds.height,
        )
    )
    return page.extract_text(clip_norm=area, sort=sort)


def _extract_pymupdf_page_text_safe(page: Any, *, clip=None, sort: bool = False) -> str:
    """Read pages passed by legacy flywheel scripts through the same visible-text policy."""
    from deeptutor.services.pdf_backend import open_pdf, open_pdf_bytes

    if callable(getattr(page, "extract_text", None)):
        return _page_visible_text(page, clip=clip, sort=sort)
    parent = page.parent
    path = getattr(parent, "name", None)
    from_disk = path and not parent.is_dirty and Path(path).is_file()
    with open_pdf(Path(path)) if from_disk else open_pdf_bytes(parent.tobytes()) as doc:
        return _page_visible_text(doc[page.number], clip=clip, sort=sort)


def safe_pdf_text(page: Any, *, clip=None, sort: bool = False) -> str:
    from deeptutor.reading.formula_repair import repair_type1_math_text

    text = _page_visible_text(page, clip=clip, sort=sort)
    return repair_type1_math_text(text)[0] if text else ""


def safe_pdf_blocks(page: Any):
    """Yield verified layout blocks in the existing reading-index record format."""
    yield from pdf_block_records(page.text_blocks())


def pdf_block_records(verified_blocks: Iterable[TextBlock]):
    """Apply the same math repair to either verified PDF backend view."""
    from deeptutor.reading.formula_repair import repair_type1_math_text

    for index, block in enumerate(verified_blocks):
        text = repair_type1_math_text(block.text)[0]
        if text.strip():
            yield (*block.bbox.bounds, text, index, 0)


def _pdf_page_markers(doc, index, budget, by_xref, images, markers):
    """Collect the images for this physical page while it is still in budget."""
    for ref in doc.image_refs(index):
        if ref.xref in by_xref:
            image = by_xref[ref.xref]
        else:
            if budget.count >= budget.max_images or budget.total_bytes >= budget.max_total_bytes:
                budget.skipped_budget += 1
                continue
            if min(ref.width, ref.height) < 64:
                continue
            extracted = doc.extract_image(ref)
            if not extracted:
                continue
            ext = extracted.ext.lower()
            if ext == ".jpeg":
                ext = ".jpg"
            if ext not in SUPPORTED_IMAGE_EXTENSIONS:
                budget.register_other_skip()
                continue
            image = budget.try_admit(ext, extracted.data)
            if image is None:
                continue
            by_xref[ref.xref] = image
            images.append(image)
        marker = build_marker(image)
        if marker not in markers:
            markers.append(marker)
        if budget.max_images_per_page and len(markers) >= budget.max_images_per_page:
            break


def _extract_pdf(
    data: bytes,
    filename: str,
    *,
    max_chars: int | None = MAX_EXTRACTED_CHARS_PER_DOC,
    images: list[EmbeddedImage] | None = None,
    budget: ImageBudget | None = None,
) -> str:
    from deeptutor.services.pdf_backend import PdfEncryptedError, open_pdf_bytes

    limit = MAX_PDF_INDEX_CHARS if max_chars is None else max_chars
    budget = budget or ImageBudget()
    images = [] if images is None else images
    by_xref = {}
    pages = []
    used = 0
    failed = []
    truncated = False
    try:
        with open_pdf_bytes(data) as doc:
            for index in range(len(doc)):
                if used >= limit:
                    truncated = True
                    break
                number = index + 1
                body = ""
                markers = []
                remaining = limit - used
                header = ("\n\n" if pages else "") + f"--- Page {number} ---\n"
                if len(header) >= remaining:
                    if pages:
                        truncated = True
                        break
                    header = ""
                page_error = False
                try:
                    body = _strip_invisible_unicode(doc[index].extract_text()).strip()
                except PdfEncryptedError:
                    raise
                except Exception:
                    logger.info("PDF page %d text extraction failed", number, exc_info=True)
                    page_error = True
                if len(body) < remaining - len(header):
                    try:
                        _pdf_page_markers(doc, index, budget, by_xref, images, markers)
                    except PdfEncryptedError:
                        raise
                    except Exception:
                        logger.info("PDF page %d image extraction failed", number, exc_info=True)
                        page_error = True
                if page_error:
                    failed.append(number)
                if not body and not markers:
                    continue
                content = "\n".join(filter(None, (body, *markers)))
                part = header + content[: remaining - len(header)]
                pages.append(part)
                used += len(part)
                if len(part) < len(header) + len(content):
                    truncated = True
                    break
    except PdfEncryptedError as exc:
        raise CorruptDocumentError(
            f"{filename} is encrypted and cannot be read", filename=filename
        ) from exc
    except Exception as exc:
        safe_reason = re.sub(r"[A-Za-z]:\\[^\s'\"]+", filename, str(exc))
        raise CorruptDocumentError(
            f"{filename}: failed to read PDF ({safe_reason})", filename=filename
        ) from exc

    errors = ", ".join(f"Page {n}" for n in failed[:20])
    if len(failed) > 20:
        errors += f" (+{len(failed) - 20})"
    if not pages:
        if failed:
            raise CorruptDocumentError(f"{filename}: PDF failed ({errors})", filename=filename)
        raise EmptyDocumentError(f"{filename}: no extractable text or images", filename=filename)
    status = f"[PDF partial: {errors} failed]\n" if failed else ""
    if failed and len(status) + 24 > limit:
        status = f"[PDF partial: Page {failed[0]} failed]\n"
        if len(status) >= limit:
            raise CorruptDocumentError(
                f"{filename}: PDF failed ({errors}), no room for partial text", filename=filename
            )
    if budget.skipped_budget and len(status) + 52 < limit:
        status += "[PDF image budget exceeded]\n"
    text = "".join(pages)
    if limit - len(status) < 24:
        text = re.sub(r"^--- Page \d+ ---\n", "", text, count=1)
    if truncated or len(status) + len(text) > limit:
        note = (
            f"\n[PDF truncated: {_READING_KB_TRUNCATION_HINT}]"
            if limit < MAX_PDF_INDEX_CHARS
            else "\n[PDF truncated: indexing limit]"
        )
        if len(note) + len(status) + 24 > limit:
            note = "\n[truncated]" if limit - len(status) > 36 else ""
        text = text[: max(0, limit - len(status) - len(note))] + note
    return (status + text)[:limit]


def _extract_docx(data: bytes, filename: str) -> str:
    """Body text with inline ``[图片 N: name]`` markers where images sit.

    The rich OOXML walk is primary: it sees table text that ``doc.paragraphs``
    misses, and it is the only variant that knows where the pictures are. The
    python-docx / raw-OOXML paths remain as fallbacks for documents the safe
    XML parser refuses.
    """
    try:
        rich = extract_docx_rich(data)
    except Exception as exc:
        rich = None
        logger.info("docx rich extraction failed on %s; falling back: %s", filename, exc)

    if rich is not None:
        text = "\n\n".join(rich.paragraphs)
        note = rich.collection.summary_note()
        if note:
            text = f"{text}\n\n{note}" if text else note
        # R17-MED-01: When rich OOXML extraction succeeded cleanly (zero XML errors) and returned
        # empty text (e.g. a document containing ONLY hidden/vanish/white-on-white injection runs),
        # NEVER fall back to unfiltered `python-docx` which would resurrect the stripped text!
        return text

    global DocxDocument
    if DocxDocument is _NOT_LOADED:
        try:
            from docx import Document as document_type

            DocxDocument = document_type
        except ImportError:  # pragma: no cover
            DocxDocument = None

    primary_error: Exception | None = None
    primary_text = ""
    if DocxDocument is not None:
        try:
            doc = DocxDocument(io.BytesIO(data))
            paragraphs = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
            primary_text = "\n\n".join(paragraphs)
        except Exception as exc:
            primary_error = exc
            logger.info("python-docx failed on %s; falling back to raw OOXML: %s", filename, exc)

    fallback = _extract_docx_ooxml(data, filename)
    # The raw OOXML path shares the namespace-aware renderer used by rich
    # extraction, so it preserves native math and table content that
    # python-docx's ``Paragraph.text`` can silently flatten or omit. Prefer it
    # whenever it succeeds; length is not a correctness signal for equations.
    if fallback.strip():
        return fallback
    if primary_text.strip():
        return primary_text

    if DocxDocument is None:
        raise CorruptDocumentError(
            f"{filename}: python-docx not installed and OOXML fallback found no text",
            filename=filename,
        )
    if primary_error is not None:
        raise CorruptDocumentError(
            f"{filename}: failed to open DOCX ({primary_error})", filename=filename
        ) from primary_error
    return ""


def _is_white_rgb(rgb: Any) -> bool:
    s = str(rgb or "").strip().upper()
    if len(s) == 8:  # AARRGGBB
        s = s[2:]
    if len(s) != 6:
        return False
    try:
        r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        return r >= 244 and g >= 244 and b >= 244
    except ValueError:
        return False


def _is_xlsx_cell_visually_hidden(cell: Any) -> bool:
    """B9: Detect white-on-white or micro-font (<1.5pt) cloaked spreadsheet cells."""
    try:
        font = getattr(cell, "font", None)
        if font is not None:
            size = getattr(font, "size", None)
            if isinstance(size, (int, float)) and 0 < size < 1.5:
                return True
            fcolor = getattr(font, "color", None)
            if (
                fcolor is not None
                and getattr(fcolor, "type", None) == "rgb"
                and _is_white_rgb(getattr(fcolor, "rgb", ""))
            ):
                fill = getattr(cell, "fill", None)
                fill_type = getattr(fill, "fill_type", None) if fill is not None else None
                if not fill_type or fill_type == "none":
                    return True
                fg = getattr(fill, "fgColor", None)
                if fg is None or (
                    getattr(fg, "type", None) == "rgb" and _is_white_rgb(getattr(fg, "rgb", ""))
                ):
                    return True
    except Exception:
        return False
    return False


def _extract_xlsx(data: bytes, filename: str) -> str:
    global load_workbook
    if load_workbook is _NOT_LOADED:
        try:
            from openpyxl import load_workbook as workbook_loader

            load_workbook = workbook_loader
        except ImportError:  # pragma: no cover
            load_workbook = None

    if load_workbook is None:
        return _extract_xlsx_ooxml(data, filename)
    try:
        # B9: Non-read_only mode exposes hidden rows, hidden columns, and white-on-white cell fonts.
        wb = load_workbook(io.BytesIO(data), read_only=False, data_only=True)
    except Exception as exc:
        logger.info("openpyxl failed on %s; falling back to raw OOXML: %s", filename, exc)
        fallback = _extract_xlsx_ooxml(data, filename)
        if fallback.strip():
            return fallback
        raise CorruptDocumentError(
            f"{filename}: failed to open XLSX ({exc})", filename=filename
        ) from exc
    try:
        sheets: list[str] = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            # BUG-40: Skip `hidden` / `veryHidden` worksheets (common prompt-injection carrier)
            if str(getattr(ws, "sheet_state", "visible") or "visible").lower() != "visible":
                continue
            hidden_rows = {
                int(r_idx)
                for r_idx, dim in getattr(ws, "row_dimensions", {}).items()
                if getattr(dim, "hidden", False) or (getattr(dim, "height", None) == 0)
            }
            hidden_cols: set[int] = set()
            for col_key, dim in getattr(ws, "column_dimensions", {}).items():
                if not (getattr(dim, "hidden", False) or (getattr(dim, "width", None) == 0)):
                    continue
                c_min = getattr(dim, "min", None)
                c_max = getattr(dim, "max", None)
                if (
                    isinstance(c_min, int)
                    and isinstance(c_max, int)
                    and 1 <= c_min <= c_max <= 16384
                ):
                    hidden_cols.update(range(c_min, c_max + 1))
                elif isinstance(col_key, str) and col_key.isalpha():
                    c_idx = 0
                    for ch in col_key.upper():
                        c_idx = c_idx * 26 + ord(ch) - ord("A") + 1
                    hidden_cols.add(c_idx)
            rows: list[str] = []
            for r_idx, row in enumerate(ws.iter_rows(values_only=False), start=1):
                if r_idx in hidden_rows:
                    continue
                vals: list[str] = []
                for c_idx, cell in enumerate(row, start=1):
                    col_num = getattr(cell, "column", c_idx)
                    if col_num in hidden_cols or _is_xlsx_cell_visually_hidden(cell):
                        vals.append("")
                    else:
                        val = getattr(cell, "value", None)
                        vals.append(str(val) if val is not None else "")
                row_text = "\t".join(vals)
                if row_text.strip():
                    rows.append(row_text)
            if rows:
                sheets.append(f"--- Sheet: {sheet_name} ---\n" + "\n".join(rows))
        return "\n\n".join(sheets)
    finally:
        wb.close()


def _extract_pptx(data: bytes, filename: str) -> str:
    """Slide text with image markers, then the legacy text-only paths."""
    try:
        rich = extract_pptx_rich(data)
    except Exception as exc:
        rich = None
        logger.info("pptx rich extraction failed on %s; falling back: %s", filename, exc)

    if rich is not None and any(slide.strip() for slide in rich.slides):
        rich_slides = [
            f"--- Slide {index} ---\n{slide}".rstrip()
            for index, slide in enumerate(rich.slides, 1)
            if slide.strip()
        ]
        text = "\n\n".join(rich_slides)
        note = rich.collection.summary_note()
        if note:
            text += f"\n\n{note}"
        return text

    global PptxPresentation
    if PptxPresentation is _NOT_LOADED:
        try:
            from pptx import Presentation as presentation_type

            PptxPresentation = presentation_type
        except ImportError:  # pragma: no cover
            PptxPresentation = None

    if PptxPresentation is None:
        return _extract_pptx_ooxml(data, filename)
    try:
        prs = PptxPresentation(io.BytesIO(data))
    except Exception as exc:
        logger.info("python-pptx failed on %s; falling back to raw OOXML: %s", filename, exc)
        fallback = _extract_pptx_ooxml(data, filename)
        if fallback.strip():
            return fallback
        raise CorruptDocumentError(
            f"{filename}: failed to open PPTX ({exc})", filename=filename
        ) from exc
    slides: list[str] = []
    slide_w = int(getattr(prs, "slide_width", 0) or 0)
    slide_h = int(getattr(prs, "slide_height", 0) or 0)
    for i, slide in enumerate(prs.slides, 1):
        slide_text: list[str] = []
        for shape in slide.shapes:
            _collect_pptx_shape_text(shape, slide_text, slide_width=slide_w, slide_height=slide_h)
        try:
            if (
                getattr(slide, "has_notes_slide", False)
                and slide.notes_slide
                and slide.notes_slide.notes_text_frame
            ):
                ntxt = (slide.notes_slide.notes_text_frame.text or "").strip()
                if ntxt:
                    slide_text.append(f"[Speaker Notes]\n{ntxt}")
        except Exception:  # noqa: BLE001
            pass
        if slide_text:
            slides.append(f"--- Slide {i} ---\n" + "\n".join(slide_text))
    return "\n\n".join(slides)


def _format_ipynb_output(txt: str, max_output_chars: int | None) -> str:
    """Codex R18 #11: Preserve full cell outputs when unbounded (`max_chars=None`), or keep
    head + tail (preserving final summary lines) with explicit truncation disclosure when bounded."""
    if max_output_chars is None or len(txt) <= max_output_chars:
        return txt
    head_len = max(200, int(max_output_chars * 0.6))
    tail_len = max(200, max_output_chars - head_len)
    omitted = max(0, len(txt) - head_len - tail_len)
    return (
        f"{txt[:head_len]}\n"
        f"[... notebook output truncated: {len(txt)} chars total, omitted {omitted} middle chars; "
        f"open source notebook in Reading for complete output ...]\n"
        f"{txt[-tail_len:]}"
    )


def _extract_ipynb(
    data: bytes,
    filename: str,
    *,
    max_chars: int | None = None,
) -> str:
    """BUG-41 + Codex R18 #11: Native Jupyter Notebook (`.ipynb`) extractor separating markdown,
    code, and text outputs while stripping large base64 raster/SVG image blobs and honoring
    document-level `max_chars` without silently dropping tail summary lines at 4,000 chars."""
    import json

    raw = _extract_text_like(data, filename)
    try:
        nb = json.loads(raw)
    except ValueError as exc:
        raise CorruptDocumentError(
            f"{filename}: invalid Jupyter Notebook JSON ({exc})", filename=filename
        ) from exc
    if not isinstance(nb, dict) or not isinstance(nb.get("cells"), list):
        raise CorruptDocumentError(
            f"{filename}: missing Jupyter Notebook 'cells' list", filename=filename
        )

    lang = ""
    meta = nb.get("metadata")
    if isinstance(meta, dict):
        ks = meta.get("kernelspec")
        li = meta.get("language_info")
        if isinstance(li, dict) and li.get("name"):
            lang = str(li["name"]).strip()
        elif isinstance(ks, dict) and ks.get("language"):
            lang = str(ks["language"]).strip()
    if not lang:
        lang = "python"

    def _join_src(val: Any) -> str:
        if isinstance(val, list):
            return "".join(str(x) for x in val)
        return str(val or "")

    # When caller requests full text (`max_chars=None`, e.g., ReadingStore), do not silently clip
    # cell outputs at 4,000 chars. When caller sets a document budget (`max_chars`), share it
    # across non-empty text outputs so head + tail summary lines stay inside the document budget.
    text_output_count = 0
    if max_chars is not None:
        for cell in nb["cells"]:
            if not isinstance(cell, dict) or str(cell.get("cell_type") or "").lower() != "code":
                continue
            for out in cell.get("outputs") or []:
                if not isinstance(out, dict):
                    continue
                otype = str(out.get("output_type") or "").lower()
                if otype == "stream" and _join_src(out.get("text")).strip():
                    text_output_count += 1
                elif otype in {"execute_result", "display_data"} and isinstance(
                    out.get("data"), dict
                ):
                    plain = out["data"].get("text/plain") or out["data"].get("text/markdown")
                    if plain is not None and _join_src(plain).strip():
                        text_output_count += 1
    per_output_limit: int | None = (
        None
        if max_chars is None
        else max(600, int((max_chars * 0.78) // max(1, text_output_count)))
    )

    chunks: list[str] = []
    for idx, cell in enumerate(nb["cells"], 1):
        if not isinstance(cell, dict):
            continue
        ctype = str(cell.get("cell_type") or "code").strip().lower()
        src = _join_src(cell.get("source")).strip()
        if ctype in {"markdown", "raw"}:
            if src:
                chunks.append(src)
            continue
        if ctype != "code":
            if src:
                chunks.append(src)
            continue

        cell_parts: list[str] = []
        if src:
            cell_parts.append(f"```{lang}\n{src}\n```")

        out_lines: list[str] = []
        for out in cell.get("outputs") or []:
            if not isinstance(out, dict):
                continue
            otype = str(out.get("output_type") or "").lower()
            if otype == "stream":
                txt = _join_src(out.get("text")).strip()
                if txt:
                    out_lines.append(_format_ipynb_output(txt, per_output_limit))
            elif otype in {"execute_result", "display_data"}:
                odata = out.get("data")
                if isinstance(odata, dict):
                    # Prefer concise text/plain or text/markdown; ignore base64 image/* blobs
                    plain = odata.get("text/plain") or odata.get("text/markdown")
                    if plain is not None:
                        txt = _join_src(plain).strip()
                        if txt and not txt.startswith("<Figure "):
                            out_lines.append(_format_ipynb_output(txt, per_output_limit))
                    elif any(str(k).startswith("image/") for k in odata):
                        out_lines.append("[image output omitted]")
            elif otype == "error":
                ename = str(out.get("ename") or "Error").strip()
                evalue = str(out.get("evalue") or "").strip()
                out_lines.append(
                    _format_ipynb_output(f"{ename}: {evalue}", per_output_limit or 4000)
                )
        if out_lines:
            cell_parts.append("Output:\n" + "\n".join(out_lines))
        if cell_parts:
            chunks.append(f"--- Code Cell {idx} ---\n" + "\n\n".join(cell_parts))
    return "\n\n".join(chunks)


_SVG_SKIP_TAGS: frozenset[str] = frozenset(
    {"desc", "metadata", "foreignobject", "script", "style", "defs"}
)
_SVG_VISIBLE_TEXT_TAGS: frozenset[str] = frozenset({"text", "tspan", "title"})


def _extract_svg(data: bytes, filename: str) -> str:
    """V2 M2_G08/H2_G07: Sanitize SVG XML by stripping hidden/non-rendered prompt-injection
    containers (`<desc>`, `<metadata>`, `<foreignObject>`, `<script>`, `<style>`, XML comments,
    and visually hidden `display:none`/`visibility:hidden`/`opacity:0`/`font-size:0` elements)
    while preserving visible SVG geometry (`<svg>`, `<circle>`, etc.) and visible `<text>`/`<title>`."""
    from xml.etree import (
        ElementTree as StdET,  # nosec B405 - serializing DefusedElementTree-parsed nodes only
    )

    from defusedxml import ElementTree as DefusedElementTree
    from defusedxml.common import DefusedXmlException

    from deeptutor.services.web_source.html_extractor import _is_hidden_css_body

    try:
        root = DefusedElementTree.fromstring(data)
    except (DefusedElementTree.ParseError, DefusedXmlException) as exc:
        raise CorruptDocumentError(
            f"{filename}: failed to parse SVG ({exc})", filename=filename
        ) from exc

    def _is_svg_hidden(el: Any) -> bool:
        if str(el.get("display") or "").strip().lower() == "none":
            return True
        if str(el.get("visibility") or "").strip().lower() == "hidden":
            return True
        for attr in ("opacity", "fill-opacity"):
            raw_op = str(el.get(attr) or "").strip()
            if raw_op:
                try:
                    if float(raw_op) <= 0.0:
                        return True
                except ValueError:
                    pass
        fs = str(el.get("font-size") or "").strip().lower().rstrip("pxptemr%")
        if fs:
            try:
                if float(fs) < 1.5:
                    return True
            except ValueError:
                pass
        style = str(el.get("style") or "")
        if style and _is_hidden_css_body(style):
            return True
        return False

    def _prune(el: Any) -> None:
        if el.text:
            el.text = _strip_invisible_unicode(el.text)
        if el.tail:
            el.tail = _strip_invisible_unicode(el.tail)
        # Strip non-visual data-* attributes that could carry hidden instructions
        for k in [k for k in list(el.attrib) if _local_name(k).lower().startswith("data-")]:
            del el.attrib[k]
        for child in list(el):
            tag = _local_name(child.tag).lower()
            if tag in _SVG_SKIP_TAGS or _is_svg_hidden(child):
                el.remove(child)
                continue
            _prune(child)

    _prune(root)
    StdET.register_namespace("", "http://www.w3.org/2000/svg")
    return StdET.tostring(root, encoding="unicode")


def _extract_html(data: bytes, filename: str) -> str:
    """Extract clean article/table markdown from an HTML or SEC iXBRL document.

    Uses ``extract_article_markdown`` so ``<script>``, ``<nav>``, ads, hidden
    prompt-injection ``<div>`` nodes, and SEC ``<ix:header>`` metadata are
    stripped *before* ``MAX_EXTRACTED_CHARS_PER_DOC`` truncation runs.
    """
    raw_html = _extract_text_like(data, filename)
    if not raw_html.strip():
        return ""
    from deeptutor.services.web_source.html_extractor import extract_article_markdown

    _title, markdown = extract_article_markdown(raw_html)
    return markdown


def _extract_text_like(data: bytes, filename: str) -> str:
    """Decode a plain-text / code / config / markup file.

    Uses the same encoding fallback chain as the KB pipeline
    (``FileTypeRouter.decode_bytes``) so a GBK-encoded Python file or a
    UTF-8-BOM Markdown works the same way in both places.
    """
    try:
        decoded = FileTypeRouter.decode_bytes(data)
    except Exception as exc:  # pragma: no cover - decode_bytes never raises
        raise CorruptDocumentError(
            f"{filename}: failed to decode text ({exc})", filename=filename
        ) from exc
    ext = _ext(filename)
    if ext in {".md", ".markdown"}:
        from deeptutor.utils.text_material import clean_markdown

        return clean_markdown(decoded)
    if ext in {".tex", ".latex"}:
        return _sanitize_latex_source(decoded)
    return decoded


def _epub_parse_member(zf: zipfile.ZipFile, member: str, filename: str) -> Any | None:
    """Parse one XML/XHTML member, returning ``None`` when unreadable.

    Real-world EPUBs occasionally ship sloppy XHTML (undeclared entities,
    stray tags); a single bad chapter must not sink the whole book, so parse
    failures are logged and skipped instead of raising.
    """
    try:
        return _parse_xml_member(zf, member, filename)
    except CorruptDocumentError as exc:
        logger.warning("EPUB %s: skipping unparseable member %s (%s)", filename, member, exc)
        return None


class _EpubHTMLTextParser(HTMLParser):
    """Best-effort text renderer for EPUB chapters that are not valid XML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        tag = tag.lower()
        if tag in {"script", "style"}:
            self._ignored_depth += 1
        elif not self._ignored_depth and tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style"} and self._ignored_depth:
            self._ignored_depth -= 1
        elif not self._ignored_depth and tag in _EPUB_BLOCK_TAGS:
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth:
            self.parts.append(data)


def _epub_render_text(element: Any, parts: list[str]) -> None:
    """Append the text of one XHTML element and its subtree to ``parts``.

    Element text is emitted before its children and each child's tail after
    it, preserving the document's word spacing. Block-level tags contribute a
    paragraph break; ``script``/``style`` subtrees are dropped entirely.
    """
    tag = _local_name(element.tag) if isinstance(element.tag, str) else ""
    if tag in {"head", "script", "style"}:
        return
    if element.text:
        parts.append(element.text)
    if tag == "br":
        parts.append("\n")
    for child in element:
        _epub_render_text(child, parts)
        if child.tail:
            parts.append(child.tail)
    if tag in _EPUB_BLOCK_TAGS:
        parts.append("\n\n")


def _epub_xhtml_text(root: Any) -> str:
    """Render one XHTML document as plain text with paragraph breaks.

    Keeps the source whitespace of text nodes (XHTML carries its own word
    spacing) and collapses each line afterwards, so ``<b>world</b>.`` stays
    ``world.`` instead of gaining a stray space.
    """
    parts: list[str] = []
    _epub_render_text(root, parts)
    return _normalize_epub_text(parts)


def _normalize_epub_text(parts: Iterable[str]) -> str:
    raw = "".join(parts)
    lines = [re.sub(r"\s+", " ", line).strip() for line in raw.split("\n")]
    return "\n".join(line for line in lines if line)


def _epub_chapter_text(zf: zipfile.ZipFile, member: str, filename: str) -> str:
    """Render a chapter as XHTML, falling back to tolerant HTML parsing."""
    try:
        root = _parse_xml_member(zf, member, filename)
    except CorruptDocumentError as exc:
        try:
            raw = zf.read(member)
            parser = _EpubHTMLTextParser()
            parser.feed(FileTypeRouter.decode_bytes(raw))
            parser.close()
        except Exception:
            logger.warning("EPUB %s: skipping unparseable member %s", filename, member)
            return ""
        text = _normalize_epub_text(parser.parts)
        if text:
            logger.info("EPUB %s: used tolerant HTML parser for %s (%s)", filename, member, exc)
        return text
    return _epub_xhtml_text(root) if root is not None else ""


def _epub_html_members(names: list[str]) -> list[str]:
    """Archive members that look like XHTML content, in archive order."""
    return [name for name in names if _ext(name) in _EPUB_CONTENT_EXTENSIONS]


def _epub_is_packaging_residue(name: str) -> bool:
    """Whether an archive member is packaging leftovers, not book content.

    macOS writes a ``__MACOSX/`` tree of AppleDouble resource forks (``._x``)
    alongside the real files. They carry the content file's extension while
    holding binary metadata, so a fallback that matches on extension alone
    reads them as chapters.
    """
    return any(part == "__MACOSX" or part.startswith(".") for part in name.split("/") if part)


def _epub_open_package(
    zf: zipfile.ZipFile,
    filename: str,
) -> tuple[list[str], str, Any | None]:
    """Locate an EPUB's package document: content members, OPF path, OPF root.

    The standard chain is ``META-INF/container.xml`` -> ``rootfile`` -> OPF.
    Finder's "Compress" wraps the selection in a folder, which puts that whole
    chain one level down; looking only at the archive root made every such
    book fall back to extension matching, losing spine order and picking up
    ``__MACOSX`` resource forks as chapters (#1447). Resolving the wrapper
    here keeps both readers of the package — spine and navigation — agreeing
    on where the book is.
    """
    names = [name for name in zf.namelist() if not _epub_is_packaging_residue(name)]
    container = next((name for name in names if name.endswith(_EPUB_CONTAINER_PATH)), "")
    if not container:
        return names, "", None
    prefix = container[: -len(_EPUB_CONTAINER_PATH)]

    container_root = _epub_parse_member(zf, container, filename)
    if container_root is None:
        return names, "", None

    rootfile = ""
    for node in container_root.iter():
        if _local_name(node.tag) == "rootfile":
            rootfile = node.get("full-path") or ""
            break
    opf_path = f"{prefix}{rootfile}" if rootfile else ""
    if not opf_path or opf_path not in set(names):
        return names, "", None

    return names, opf_path, _epub_parse_member(zf, opf_path, filename)


def _epub_content_files(zf: zipfile.ZipFile, filename: str) -> list[str]:
    """Resolve the XHTML content documents of an EPUB in reading order.

    Falls back to every HTML/XHTML member in archive order when package
    metadata is missing or unusable.
    """
    names, opf_path, opf_root = _epub_open_package(zf, filename)
    name_set = set(names)
    if opf_root is None:
        return _epub_html_members(names)

    manifest: dict[str, str] = {}
    spine_ids: list[str] = []
    for node in opf_root.iter():
        name = _local_name(node.tag)
        if name == "item":
            item_id = node.get("id")
            href = node.get("href")
            if item_id and href:
                manifest[item_id] = href
        elif name == "itemref":
            idref = node.get("idref")
            if idref:
                spine_ids.append(idref)

    opf_dir = posixpath.dirname(opf_path)
    ordered: list[str] = []
    seen: set[str] = set()
    for idref in spine_ids:
        href = manifest.get(idref)
        if not href:
            continue
        member = posixpath.normpath(posixpath.join(opf_dir, unquote(href.split("#", 1)[0])))
        if member in name_set and member not in seen:
            ordered.append(member)
            seen.add(member)
    return ordered or _epub_html_members(names)


def _epub_element_text(node: Any) -> str:
    return re.sub(r"\s+", " ", "".join(node.itertext())).strip()


def _epub_package_navigation(
    zf: zipfile.ZipFile,
    filename: str,
    spine_members: list[str],
) -> list[EpubOutlineItem]:
    """Read EPUB3 nav or EPUB2 NCX entries and map them to spine locators."""
    _, opf_path, opf_root = _epub_open_package(zf, filename)
    if opf_root is None:
        return []

    opf_dir = posixpath.dirname(opf_path)
    nav_member = ""
    ncx_member = ""
    spine_toc = ""
    manifest: dict[str, tuple[str, str]] = {}
    for node in opf_root.iter():
        name = _local_name(node.tag)
        if name == "item":
            item_id = str(node.get("id") or "")
            href = str(node.get("href") or "")
            properties = str(node.get("properties") or "")
            media_type = str(node.get("media-type") or "")
            if item_id and href:
                manifest[item_id] = (href, media_type)
                if "nav" in properties.split():
                    nav_member = posixpath.normpath(
                        posixpath.join(opf_dir, unquote(href.split("#", 1)[0]))
                    )
        elif name == "spine":
            spine_toc = str(node.get("toc") or "")

    if spine_toc in manifest:
        href, media_type = manifest[spine_toc]
        if media_type == "application/x-dtbncx+xml" or href.lower().endswith(".ncx"):
            ncx_member = posixpath.normpath(posixpath.join(opf_dir, unquote(href.split("#", 1)[0])))

    locator_by_member = {member: index for index, member in enumerate(spine_members, start=1)}

    def resolve_target(href: str, base_member: str) -> tuple[int, str, str]:
        raw_path, separator, raw_anchor = href.partition("#")
        path = unquote(raw_path)
        member = posixpath.normpath(posixpath.join(posixpath.dirname(base_member), path))
        return (
            locator_by_member.get(member, 0),
            member,
            unquote(raw_anchor) if separator else "",
        )

    rows: list[EpubOutlineItem] = []
    if nav_member:
        nav_root = _epub_parse_member(zf, nav_member, filename)
        if nav_root is not None:
            nav_nodes = [node for node in nav_root.iter() if _local_name(node.tag) == "nav"]
            toc_nav = next(
                (
                    node
                    for node in nav_nodes
                    if "toc"
                    in str(
                        node.get("{http://www.idpf.org/2007/ops}type")
                        or node.get("epub:type")
                        or ""
                    ).split()
                ),
                nav_nodes[0] if nav_nodes else None,
            )

            def walk_nav(node: Any, level: int) -> None:
                for child in node:
                    name = _local_name(child.tag)
                    if name == "li":
                        link = next(
                            (item for item in child if _local_name(item.tag) in {"a", "span"}),
                            None,
                        )
                        href = str(link.get("href") or "") if link is not None else ""
                        title = _epub_element_text(link) if link is not None else ""
                        locator, source_href, source_anchor = (
                            resolve_target(href, nav_member) if href else (0, "", "")
                        )
                        if locator and title:
                            rows.append(
                                EpubOutlineItem(
                                    locator,
                                    title,
                                    max(1, level),
                                    source_href,
                                    source_anchor,
                                )
                            )
                        for item in child:
                            if _local_name(item.tag) == "ol":
                                walk_nav(item, level + 1)
                    elif name == "ol":
                        walk_nav(child, level)

            if toc_nav is not None:
                walk_nav(toc_nav, 1)

    if not rows and ncx_member:
        ncx_root = _epub_parse_member(zf, ncx_member, filename)
        if ncx_root is not None:

            def walk_ncx(node: Any, level: int) -> None:
                for point in node:
                    if _local_name(point.tag) != "navPoint":
                        continue
                    label = next(
                        (item for item in point.iter() if _local_name(item.tag) == "navLabel"),
                        None,
                    )
                    content = next(
                        (item for item in point if _local_name(item.tag) == "content"),
                        None,
                    )
                    title = _epub_element_text(label) if label is not None else ""
                    href = str(content.get("src") or "") if content is not None else ""
                    locator, source_href, source_anchor = (
                        resolve_target(href, ncx_member) if href else (0, "", "")
                    )
                    if locator and title:
                        rows.append(
                            EpubOutlineItem(
                                locator,
                                title,
                                max(1, level),
                                source_href,
                                source_anchor,
                            )
                        )
                    walk_ncx(point, level + 1)

            nav_map = next(
                (node for node in ncx_root.iter() if _local_name(node.tag) == "navMap"),
                None,
            )
            if nav_map is not None:
                walk_ncx(nav_map, 1)
    return rows


def extract_epub_spine(
    data: bytes,
    filename: str,
) -> tuple[tuple[EpubSpineUnit, ...], tuple[EpubOutlineItem, ...]]:
    """Return safe, source-addressed EPUB spine units and its nested outline."""
    _check_magic(".epub", data, filename)
    with _open_ooxml(data, filename) as zf:
        _validate_epub_archive(zf, filename)
        members = _epub_content_files(zf, filename)
        units: list[EpubSpineUnit] = []
        for member in members:
            text = _epub_chapter_text(zf, member, filename)
            heading = ""
            root = _epub_parse_member(zf, member, filename)
            if root is not None:
                heading_node = next(
                    (
                        node
                        for node in root.iter()
                        if _local_name(node.tag) in {"h1", "h2", "title"}
                        and _epub_element_text(node)
                    ),
                    None,
                )
                if heading_node is not None:
                    heading = _epub_element_text(heading_node)
            units.append(EpubSpineUnit(href=member, text=text, title=heading))
        outline = _epub_package_navigation(zf, filename, members)
    return tuple(units), tuple(outline)


def normalize_epub_archive(data: bytes, filename: str) -> bytes:
    """Return an EPUB archive that browser OCF readers can open directly.

    The text extractor understands Finder-style packages with a top-level
    directory and ``__MACOSX`` residue. Browser EPUB readers are stricter: they
    expect ``META-INF/container.xml`` at the archive root. Repack only those
    non-conforming archives so ordinary books keep their original bytes.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            _validate_epub_archive(zf, filename)
            infos = [info for info in zf.infolist() if not info.is_dir()]
            useful = [info for info in infos if not _epub_is_packaging_residue(info.filename)]
            has_residue = len(useful) != len(infos)
            container = next(
                (info.filename for info in useful if info.filename.endswith(_EPUB_CONTAINER_PATH)),
                "",
            )
            prefix = container[: -len(_EPUB_CONTAINER_PATH)] if container else ""
            if prefix and not all(info.filename.startswith(prefix) for info in useful):
                # A package document buried among unrelated root files is not
                # a wrapped book. Leave it for the extractor's fallback path.
                prefix = ""
            if not prefix and not has_residue:
                return data

            output = io.BytesIO()
            with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as normalized:
                mimetype_name = f"{prefix}mimetype"
                mimetype_info = next(
                    (info for info in useful if info.filename == mimetype_name), None
                )
                if mimetype_info is None:
                    normalized.writestr(
                        "mimetype",
                        b"application/epub+zip",
                        compress_type=zipfile.ZIP_STORED,
                    )
                else:
                    normalized.writestr(
                        "mimetype",
                        zf.read(mimetype_info),
                        compress_type=zipfile.ZIP_STORED,
                    )

                for info in useful:
                    name = info.filename[len(prefix) :] if prefix else info.filename
                    if not name or name == "mimetype":
                        continue
                    normalized.writestr(name, zf.read(info), compress_type=zipfile.ZIP_DEFLATED)
            return output.getvalue()
    except zipfile.BadZipFile as exc:
        raise CorruptDocumentError(
            f"{filename}: failed to open Office ZIP package ({exc})", filename=filename
        ) from exc
    except OSError as exc:
        raise CorruptDocumentError(
            f"{filename}: failed to normalize EPUB archive ({exc})", filename=filename
        ) from exc


def _extract_epub(data: bytes, filename: str) -> str:
    """Extract the reading text of an EPUB with only the standard library."""
    units, _ = extract_epub_spine(data, filename)
    return "\n\n".join(unit.text for unit in units if unit.text)


def _validate_epub_archive(zf: zipfile.ZipFile, filename: str) -> None:
    """Reject oversized or suspicious EPUB ZIPs before reading any member."""
    members = [info for info in zf.infolist() if not info.is_dir()]
    if len(members) > _EPUB_MAX_MEMBERS:
        raise DocumentTooLargeError(
            f"{filename}: EPUB has too many archive members ({len(members)})",
            filename=filename,
        )

    total = 0
    for info in members:
        if info.file_size > _EPUB_MAX_MEMBER_BYTES:
            raise DocumentTooLargeError(
                f"{filename}: EPUB member {info.filename} is too large",
                filename=filename,
            )
        total += info.file_size
        if total > _EPUB_MAX_TOTAL_UNCOMPRESSED_BYTES:
            raise DocumentTooLargeError(
                f"{filename}: EPUB uncompressed contents are too large",
                filename=filename,
            )
        if info.compress_size and info.file_size / info.compress_size > _EPUB_MAX_COMPRESSION_RATIO:
            raise DocumentTooLargeError(
                f"{filename}: EPUB member {info.filename} has a suspicious compression ratio",
                filename=filename,
            )


def _open_ooxml(data: bytes, filename: str) -> zipfile.ZipFile:
    import stat

    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise CorruptDocumentError(
            f"{filename}: failed to open Office ZIP package ({exc})", filename=filename
        ) from exc
    try:
        infos = zf.infolist()
        if len(infos) > _EPUB_MAX_MEMBERS:
            raise DocumentTooLargeError(
                f"{filename}: too many archive members ({len(infos)})", filename=filename
            )
        total_uncompressed = 0
        for info in infos:
            norm = info.filename.replace("\\", "/")
            if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm) or ".." in norm.split("/"):
                raise CorruptDocumentError(
                    f"{filename}: unsafe path traversal member {info.filename!r}", filename=filename
                )
            if stat.S_ISLNK(info.external_attr >> 16):
                raise CorruptDocumentError(
                    f"{filename}: POSIX symlink member {info.filename!r} is not allowed",
                    filename=filename,
                )
            total_uncompressed += max(0, int(info.file_size))
            if total_uncompressed > _EPUB_MAX_TOTAL_UNCOMPRESSED_BYTES:
                raise DocumentTooLargeError(
                    f"{filename}: Office uncompressed contents exceed safety cap", filename=filename
                )
            if (
                info.compress_size
                and info.file_size / info.compress_size > _EPUB_MAX_COMPRESSION_RATIO
            ):
                raise DocumentTooLargeError(
                    f"{filename}: Office member {info.filename!r} has suspicious compression ratio",
                    filename=filename,
                )
    except Exception:
        zf.close()
        raise
    return zf


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _parse_xml_member(zf: zipfile.ZipFile, member: str, filename: str) -> Any | None:
    try:
        raw = zf.read(member)
    except KeyError:
        return None
    from defusedxml import ElementTree as DefusedElementTree
    from defusedxml.common import DefusedXmlException

    try:
        return DefusedElementTree.fromstring(raw)
    except (DefusedElementTree.ParseError, DefusedXmlException) as exc:
        raise CorruptDocumentError(
            f"{filename}: failed to parse {member} ({exc})", filename=filename
        ) from exc


def _collect_ooxml_text(node: Any) -> str:
    parts: list[str] = []
    for child in node.iter():
        name = _local_name(child.tag)
        if name == "t" and child.text:
            parts.append(child.text)
        elif name == "tab":
            parts.append("\t")
        elif name in {"br", "cr"}:
            parts.append("\n")
    return "".join(parts).strip()


def _extract_paragraph_text(
    root: Any, *, renderer: Callable[[Any], str] = _collect_ooxml_text
) -> list[str]:
    paragraphs: list[str] = []
    for node in root.iter():
        if _local_name(node.tag) != "p":
            continue
        text = renderer(node).strip()
        if text:
            paragraphs.append(text)
    if paragraphs:
        return paragraphs
    text = renderer(root).strip()
    return [text] if text else []


def _extract_docx_ooxml(data: bytes, filename: str) -> str:
    with _open_ooxml(data, filename) as zf:
        names = zf.namelist()
        content_members = ["word/document.xml"]
        content_members.extend(
            sorted(
                name
                for name in names
                if re.match(r"word/(header|footer|footnotes|endnotes|comments)\d*\.xml$", name)
            )
        )

        chunks: list[str] = []
        for member in content_members:
            root = _parse_xml_member(zf, member, filename)
            if root is None:
                continue
            chunks.extend(_extract_paragraph_text(root, renderer=render_docx_text))
        return "\n\n".join(chunks)


def _xlsx_shared_strings(zf: zipfile.ZipFile, filename: str) -> list[str]:
    root = _parse_xml_member(zf, "xl/sharedStrings.xml", filename)
    if root is None:
        return []
    strings: list[str] = []
    for node in root:
        if _local_name(node.tag) != "si":
            continue
        strings.append(_collect_ooxml_text(node))
    return strings


def _xlsx_sheet_names(zf: zipfile.ZipFile, filename: str) -> tuple[dict[str, str], set[str]]:
    root = _parse_xml_member(zf, "xl/workbook.xml", filename)
    if root is None:
        return {}, set()
    out: dict[str, str] = {}
    hidden: set[str] = set()
    index = 1
    for node in root.iter():
        if _local_name(node.tag) != "sheet":
            continue
        sheet_name = node.attrib.get("name") or f"sheet{index}"
        sheet_id = node.attrib.get("sheetId") or str(index)
        member = f"xl/worksheets/sheet{sheet_id}.xml"
        out[member] = sheet_name
        state = str(node.attrib.get("state") or "visible").strip().lower()
        if state in {"hidden", "veryhidden"}:
            hidden.add(member)
        index += 1
    return out, hidden


def _xlsx_cell_text(cell: Any, shared_strings: list[str]) -> str:
    cell_type = cell.attrib.get("t", "")
    if cell_type == "inlineStr":
        return _collect_ooxml_text(cell)

    value = ""
    for child in cell:
        if _local_name(child.tag) == "v":
            value = child.text or ""
            break

    if cell_type == "s":
        try:
            return shared_strings[int(value)]
        except (ValueError, IndexError):
            return value
    return value


def _extract_xlsx_ooxml(data: bytes, filename: str) -> str:
    with _open_ooxml(data, filename) as zf:
        shared_strings = _xlsx_shared_strings(zf, filename)
        sheet_names, hidden_sheets = _xlsx_sheet_names(zf, filename)
        sheet_members = sorted(
            (name for name in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", name)),
            key=lambda name: [
                int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)
            ],
        )

        sheets: list[str] = []
        for index, member in enumerate(sheet_members, 1):
            if member in hidden_sheets:
                continue
            root = _parse_xml_member(zf, member, filename)
            if root is None:
                continue
            hidden_cols: set[int] = set()
            for col_el in root.iter():
                if _local_name(col_el.tag) != "col":
                    continue
                if str(col_el.attrib.get("hidden") or "").lower() in {"1", "true"}:
                    try:
                        c_min = int(col_el.attrib.get("min") or 0)
                        c_max = int(col_el.attrib.get("max") or c_min)
                        if 1 <= c_min <= c_max <= 16384:
                            hidden_cols.update(range(c_min, c_max + 1))
                    except ValueError:
                        pass
            rows: list[str] = []
            for row in root.iter():
                if _local_name(row.tag) != "row":
                    continue
                if str(row.attrib.get("hidden") or "").lower() in {"1", "true"}:
                    continue
                cells: list[str] = []
                for cell in row:
                    if _local_name(cell.tag) != "c":
                        continue
                    reference = re.fullmatch(r"([A-Za-z]{1,3})[1-9]\d*", cell.get("r", ""))
                    column = 0
                    if reference:
                        for letter in reference.group(1).upper():
                            column = column * 26 + ord(letter) - ord("A") + 1
                    if column in hidden_cols:
                        continue
                    text = _xlsx_cell_text(cell, shared_strings)
                    # XFD is the final Excel column. Invalid/missing references
                    # keep the legacy sequential fallback without huge padding.
                    if 1 <= column <= 16384:
                        cells.extend([""] * max(0, column - len(cells)))
                        cells[column - 1] = text
                    else:
                        cells.append(text)
                row_text = "\t".join(cells)
                if row_text.strip():
                    rows.append(row_text)
            if rows:
                sheet_name = sheet_names.get(member, f"sheet{index}")
                sheets.append(f"--- Sheet: {sheet_name} ---\n" + "\n".join(rows))
        return "\n\n".join(sheets)


def _extract_pptx_ooxml(data: bytes, filename: str) -> str:
    with _open_ooxml(data, filename) as zf:
        slide_members = ordered_pptx_slide_members(zf)
        slides: list[str] = []
        for index, member in enumerate(slide_members, 1):
            root = _parse_xml_member(zf, member, filename)
            if root is None:
                continue
            paragraphs = _extract_paragraph_text(root)
            if paragraphs:
                slides.append(f"--- Slide {index} ---\n" + "\n".join(paragraphs))
        return "\n\n".join(slides)


def _collect_pptx_shape_text(
    shape,
    out: list[str],
    *,
    slide_width: int = 0,
    slide_height: int = 0,
) -> None:
    """Recurse into groups + tables, skipping hidden or off-canvas shapes (BUG-40)."""
    if is_pptx_shape_hidden_or_off_canvas(
        shape, slide_width=slide_width, slide_height=slide_height
    ):
        return
    sub_shapes = getattr(shape, "shapes", None)
    if sub_shapes is not None:
        for sub in sub_shapes:
            _collect_pptx_shape_text(sub, out, slide_width=slide_width, slide_height=slide_height)
        return

    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            line = "\t".join(cell for cell in cells if cell)
            if line:
                out.append(line)
        return

    text = getattr(shape, "text", "")
    if text:
        out.append(text)


def _embedded_images_for_document(filename: str, data: bytes) -> tuple[EmbeddedImage, ...]:
    """Best-effort embedded-image harvest for the chat attachment path.

    Re-parses the document after the text pass (the shared text API stays
    text-only for its many callers). Failures never fail the message — the
    text extraction result stands on its own.
    """
    ext = _ext(filename)
    try:
        if ext == ".docx":
            return extract_docx_rich(data).collection.images
        if ext == ".pptx":
            return extract_pptx_rich(data).collection.images
    except Exception:
        logger.info("embedded image extraction failed for %s", filename, exc_info=True)
    return ()


def extract_documents_from_records(
    records: Iterable[dict],
    *,
    saved_documents: Iterable[dict] = (),
) -> tuple[list[str], list[dict]]:
    """Process a list of attachment records from the WS payload.

    Parameters
    ----------
    records:
        Raw attachment records as parsed by the turn runtime
        (``{"type", "url", "base64", "filename", "mime_type"}``).
    saved_documents:
        Trusted records read from the original user turn on regeneration.

    Returns
    -------
    (doc_texts, updated_records)
        ``doc_texts`` is a list of strings formatted as
        ``"[File: <name>]\\n<text>"`` (one per processed or skipped doc).
        ``updated_records`` is the input list with the ``base64`` field
        cleared on successfully-extracted docs (to save DB space), an
        ``extracted_chars`` field added, and the extracted plain text
        stored under ``extracted_text`` so the chat UI can preview office
        documents without re-running the parser. Image / non-document
        records are returned unchanged.

        Documents with embedded pictures additionally emit image-type
        records (one per extracted picture, base64-filled, ``embedded``
        flag set) immediately after the document's own record; callers
        persist them so the multimodal pipeline forwards the pictures to
        vision-capable models and the UI previews them inline.
    """
    doc_texts: list[str] = []
    updated: list[dict] = []
    max_file_bytes, max_total_bytes, max_chars_per_doc, max_chars_total = _current_limits()
    total_bytes = 0
    total_chars = 0
    over_quota = False
    embedded_images = 0
    embedded_image_bytes = 0

    saved = {
        (doc["id"], doc["filename"], doc.get("url") or ""): doc
        for doc in saved_documents
        if isinstance(doc, dict)
        and doc.get("type") == "file"
        and isinstance(doc.get("id"), str)
        and doc["id"]
        and isinstance(doc.get("filename"), str)
        and isinstance(doc.get("url") or "", str)
        and isinstance(doc.get("extracted_text"), str)
    }
    for raw in records:
        record = dict(raw)
        filename = str(record.get("filename") or "")
        if not is_document_extension(filename):
            updated.append(record)
            continue

        b64 = record.get("base64") or ""
        if not b64:
            prior = saved.get((str(record.get("id") or ""), filename, str(record.get("url") or "")))
            # PDF/EPUBs are parsed from the immutable attachment by their
            # dedicated reader. Reuse only the previously extracted text of
            # other documents, without duplicating their embedded images.
            if prior and record.get("type") == "file" and _ext(filename) not in (".pdf", ".epub"):
                cap = max(0, min(max_chars_per_doc, max_chars_total - total_chars))
                original = prior["extracted_text"]
                text = original[:cap]
                if text:
                    doc_texts.append(f"[File: {filename}]\n{text}")
                    total_chars += len(text)
                truncated = bool(prior.get("truncated")) or len(original) > cap
                record.update(extracted_text=text, extracted_chars=len(text), truncated=truncated)
                if truncated:
                    record["truncation_hint"] = _READING_KB_TRUNCATION_HINT
            updated.append(record)
            continue

        if over_quota:
            doc_texts.append(f"[File: {filename} — skipped: total attachment quota exceeded]")
            record["base64"] = ""
            record["extracted_chars"] = 0
            updated.append(record)
            continue

        try:
            data = base64.b64decode(b64, validate=False)
        except Exception as exc:
            doc_texts.append(f"[File: {filename} — could not be read: invalid base64 ({exc})]")
            record["base64"] = ""
            record["extracted_chars"] = 0
            updated.append(record)
            continue

        if total_bytes + len(data) > max_total_bytes:
            over_quota = True
            doc_texts.append(f"[File: {filename} — skipped: total attachment quota exceeded]")
            record["base64"] = ""
            record["extracted_chars"] = 0
            updated.append(record)
            continue

        total_bytes += len(data)

        pdf_images: list[EmbeddedImage] = []
        is_pdf = _ext(filename) == ".pdf"
        remaining_budget = max_chars_total - total_chars
        if remaining_budget <= 0:
            doc_texts.append(
                f"[File: {filename} — skipped: total extracted-text quota exceeded; {_READING_KB_TRUNCATION_HINT}]"
            )
            record.update(
                base64="",
                extracted_chars=0,
                truncated=True,
                truncation_hint=_READING_KB_TRUNCATION_HINT,
            )
            updated.append(record)
            continue
        budget = ImageBudget()
        budget.max_images = min(budget.max_images, MAX_EMBEDDED_IMAGES_PER_TURN - embedded_images)
        budget.max_total_bytes = min(
            budget.max_total_bytes, MAX_EMBEDDED_IMAGE_BYTES_PER_TURN - embedded_image_bytes
        )
        try:
            text = extract_text_from_bytes(
                filename,
                data,
                max_bytes=max_file_bytes,
                max_chars=min(max_chars_per_doc, remaining_budget) if is_pdf else max_chars_per_doc,
                _pdf_images=pdf_images,
                _pdf_budget=budget,
            )
        except DocumentExtractionError as exc:
            logger.info("Document extraction failed for %s: %s", filename, exc)
            doc_texts.append(f"[File: {filename} — could not be read: {exc}]")
            if is_pdf:
                record["extraction_error"] = str(exc)
            record["base64"] = ""
            record["extracted_chars"] = 0
            updated.append(record)
            continue

        was_truncated = _READING_KB_TRUNCATION_HINT in text or (
            is_pdf and text.endswith("[truncated]")
        )

        if len(text) > remaining_budget:
            was_truncated = True
            text = (
                text[:remaining_budget]
                + f"... (truncated, {len(text)} chars total; turn quota hit — {_READING_KB_TRUNCATION_HINT})"
            )

        # Harvest embedded pictures and emit them as image-type records right
        # after the document, so vision models see what the text refers to and
        # the UI previews them like any pasted screenshot.
        doc_id = str(record.get("id") or "")
        stem = filename[: -len(_ext(filename))] or filename
        images = pdf_images if is_pdf else _embedded_images_for_document(filename, data)
        emitted: list[EmbeddedImage] = []
        for image in images:
            if embedded_images >= MAX_EMBEDDED_IMAGES_PER_TURN:
                break
            if embedded_image_bytes + len(image.data) > MAX_EMBEDDED_IMAGE_BYTES_PER_TURN:
                break
            ext = f".{image.name.rsplit('.', 1)[-1]}" if "." in image.name else ".png"
            embedded_images += 1
            embedded_image_bytes += len(image.data)
            emitted.append(image)
            updated.append(
                {
                    "type": "image",
                    "url": "",
                    "base64": base64.b64encode(image.data).decode("ascii"),
                    "filename": f"{stem}-图{image_index_from_name(image.name)}{ext}",
                    "mime_type": image.mime_type,
                    "id": f"{doc_id}-e{image_index_from_name(image.name):02d}" if doc_id else "",
                    "embedded": True,
                }
            )
        if images and len(emitted) < len(images):
            text += f"\n[本文件还有 {len(images) - len(emitted)} 张图片因数量/大小上限未随消息提供]"
        if emitted:
            text += (
                f"\n[本文件内嵌 {len(emitted)} 张图片，已作为图片附件随本条消息提供，"
                "编号与本文件文本中的 [图片 N] 标记对应]"
            )

        if is_pdf:
            text = text[: min(max_chars_per_doc, remaining_budget)]
        total_chars += len(text)
        doc_texts.append(f"[File: {filename}]\n{text}")
        record["base64"] = ""
        record["extracted_chars"] = len(text)
        record["extracted_text"] = text
        record["truncated"] = was_truncated
        if was_truncated:
            record["truncation_hint"] = _READING_KB_TRUNCATION_HINT
        updated.append(record)

    return doc_texts, updated
