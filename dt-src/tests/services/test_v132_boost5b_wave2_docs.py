"""Lucern v1.3.2 Boost #5B — Wave 2 document import ecosystem, MinerU 3.x, mastery & hardening tests."""

from __future__ import annotations

import base64
from contextlib import contextmanager
import io
import json
from pathlib import Path
import stat
from types import SimpleNamespace
import zipfile

from fastapi import HTTPException, UploadFile
import pytest

from deeptutor.agents._shared.json_output import extract_json_object
from deeptutor.api.routers.knowledge.course_zip import (
    CourseZipLimits,
    extract_course_zip_safe,
)
from deeptutor.api.routers.knowledge.shared import (
    _save_uploaded_files,
    generate_fresh_task_id,
)
from deeptutor.api.utils.task_id_manager import TaskIDManager
from deeptutor.capabilities.mastery.choices import (
    evaluate_choice_selection,
    resolve_option_by_statement,
)
from deeptutor.notes.doc_import import (
    NoteDocumentImportError,
    extract_docx_markdown,
    extract_text_layer_pdf_markdown,
    parse_document_for_note,
)
from deeptutor.notes.doc_store import NoteDocStorage
from deeptutor.runtime.agentic.client import (
    _adapter_finish,
    _openai_tool_call,
    _ProviderOpenAIAdapter,
    _ProviderOpenAIStream,
    _response_fields,
)
from deeptutor.runtime.agentic.labeled_step import run_labeled_step
from deeptutor.runtime.agentic.tool_call_stream import ToolCallAccumulator
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.parsing.engines.mineru import local as mineru_local
from deeptutor.services.parsing.engines.mineru.config import (
    MinerUConfig,
    resolve_mineru_config,
)
from deeptutor.services.parsing.engines.mineru.engine import MinerUParser
from deeptutor.services.parsing.engines.mineru.local_options import resolve_local_options
from deeptutor.services.parsing.types import ParsedDocument
from deeptutor.services.practice.importing import parse_rows
from deeptutor.services.session.attachment_parsing import (
    EpubExtractionError,
    extract_epub_text_from_bytes,
    parse_chat_pdf_attachments,
)
from deeptutor.services.session.quote_attachments import (
    QUOTE_ATTACHMENT_TYPE,
    read_quotes,
    read_structured_quotes,
    structured_quote_block,
)
from deeptutor.services.storage.attachment_store import LocalDiskAttachmentStore
from deeptutor.utils.archive_extractor import ArchiveTooLargeError


# ---------------------------------------------------------------------------
# Helpers for building real binary fixtures (.epub, .docx, .pdf, .zip)
# ---------------------------------------------------------------------------


def _build_epub_bytes(
    *,
    title: str = "Linear Algebra Notes",
    chapters: list[tuple[str, str]] | None = None,
    extra_entries: list[tuple[str | zipfile.ZipInfo, bytes]] | None = None,
    opf_xml_override: bytes | None = None,
) -> bytes:
    chapters = chapters or [
        ("ch1.xhtml", "<html><body><h1>Chapter 1</h1><p>Eigenvalues and vectors.</p></body></html>"),
        ("ch2.xhtml", "<html><body><h2>Chapter 2</h2><ul><li>Orthogonality</li><li>SVD</li></ul></body></html>"),
    ]
    manifest_items = "\n".join(
        f'<item id="c{idx}" href="{href}" media-type="application/xhtml+xml"/>'
        for idx, (href, _) in enumerate(chapters, 1)
    )
    spine_items = "\n".join(f'<itemref idref="c{idx}"/>' for idx in range(1, len(chapters) + 1))
    opf_bytes = opf_xml_override or (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title></metadata>'
        f"<manifest>{manifest_items}</manifest>"
        f"<spine>{spine_items}</spine>"
        "</package>"
    ).encode("utf-8")
    container_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        "<rootfiles>"
        '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
        "</rootfiles></container>"
    ).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", b"application/epub+zip")
        zf.writestr("META-INF/container.xml", container_xml)
        zf.writestr("OEBPS/content.opf", opf_bytes)
        for href, html_body in chapters:
            zf.writestr(f"OEBPS/{href}", html_body.encode("utf-8"))
        for entry_name, entry_data in extra_entries or []:
            zf.writestr(entry_name, entry_data)
    return buf.getvalue()


def _build_docx_bytes(
    document_xml: str,
    *,
    extra_entries: list[tuple[str | zipfile.ZipInfo, bytes]] | None = None,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>',
        )
        zf.writestr("word/document.xml", document_xml.encode("utf-8"))
        for entry_name, entry_data in extra_entries or []:
            zf.writestr(entry_name, entry_data)
    return buf.getvalue()


def _build_minimal_pdf_bytes(*, text: str | None) -> bytes:
    """Create a real, spec-valid PDF 1.4 file with or without a text layer."""
    objects: list[bytes] = []
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n")
    if text:
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_data = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET\n".encode("latin-1")
        objects.append(
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>\nendobj\n"
        )
        objects.append(
            f"4 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("latin-1")
            + stream_data
            + b"endstream\nendobj\n"
        )
        objects.append(
            b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
        )
    else:
        objects.append(
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\nendobj\n"
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("latin-1"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return bytes(out)


def _symlink_zipinfo(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.create_system = 3  # Unix
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    return info


class _TmpNotePathService:
    def __init__(self, root: Path) -> None:
        self._root = root

    def get_co_writer_docs_dir(self) -> Path:
        return self._root / "documents"

    def get_co_writer_doc_root(self, doc_id: str) -> Path:
        return self._root / "documents" / f"doc_{doc_id}"

    def get_co_writer_doc_manifest(self, doc_id: str) -> Path:
        return self.get_co_writer_doc_root(doc_id) / "manifest.json"


# ---------------------------------------------------------------------------
# 1. Chat EPUB attachment extraction + security + same-name PDF order (#3640)
# ---------------------------------------------------------------------------


def test_epub_extraction_preserves_spine_order_and_title() -> None:
    raw = _build_epub_bytes(
        title="Calculus Essentials",
        chapters=[
            ("sec_b.xhtml", "<html><body><h1>Part One</h1><p>Limits and continuity.</p></body></html>"),
            ("sec_a.xhtml", "<html><body><h2>Part Two</h2><p>Derivatives and chain rule.</p></body></html>"),
        ],
    )
    text = extract_epub_text_from_bytes(raw)
    assert "# Calculus Essentials" in text
    assert text.index("Part One") < text.index("Part Two")
    assert "Derivatives and chain rule." in text


def test_epub_rejects_zip_slip_xxe_symlink_and_bomb() -> None:
    # Zip Slip
    zip_slip = _build_epub_bytes(extra_entries=[(zipfile.ZipInfo("../../etc/passwd"), b"root")])
    with pytest.raises(EpubExtractionError, match="traversal"):
        extract_epub_text_from_bytes(zip_slip)

    # XXE / DTD entity injection in OPF
    xxe_opf = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE package [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        b'<package><metadata><dc:title>&xxe;</dc:title></metadata></package>'
    )
    xxe_epub = _build_epub_bytes(opf_xml_override=xxe_opf)
    with pytest.raises(EpubExtractionError, match="DTD|ENTITY"):
        extract_epub_text_from_bytes(xxe_epub)

    # POSIX symlink inside EPUB
    symlink_epub = _build_epub_bytes(extra_entries=[(_symlink_zipinfo("OEBPS/link.xhtml"), b"/etc/hosts")])
    with pytest.raises(EpubExtractionError, match="symbolic link"):
        extract_epub_text_from_bytes(symlink_epub)

    # Zip bomb (total uncompressed cap exceeded)
    bomb = _build_epub_bytes(
        chapters=[("huge.xhtml", "<html><body><p>" + ("A" * 50_000) + "</p></body></html>")]
    )
    with pytest.raises(EpubExtractionError, match="size limit|extraction limit"):
        extract_epub_text_from_bytes(bomb, max_total_bytes=4096)


@pytest.mark.asyncio
async def test_chat_epub_and_same_name_pdf_preserve_exact_upload_order(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    store = LocalDiskAttachmentStore(root=tmp_path / "attachments")
    await store.put(session_id="s1", attachment_id="pdf-1", filename="notes.pdf", data=b"FIRST_PDF")
    await store.put(session_id="s1", attachment_id="pdf-2", filename="notes.pdf", data=b"SECOND_PDF")
    epub_bytes = _build_epub_bytes(
        title="Discrete Math",
        chapters=[("c1.xhtml", "<html><body><p>Graph theory basics.</p></body></html>")],
    )
    await store.put(session_id="s1", attachment_id="epub-1", filename="book.epub", data=epub_bytes)

    class _OrderedParser:
        def parse(self, path: Path, **_: object) -> ParsedDocument:
            raw = path.read_bytes()
            if raw == b"FIRST_PDF":
                return ParsedDocument(markdown="Parsed First Copy")
            return ParsedDocument(markdown="Parsed Second Copy")

    monkeypatch.setattr("deeptutor.services.parsing.get_parse_service", lambda: _OrderedParser())

    records, contexts = await parse_chat_pdf_attachments(
        [
            {"id": "pdf-1", "filename": "notes.pdf", "extracted_text": "raw-1", "extracted_chars": 5},
            {"id": "epub-1", "filename": "book.epub", "extracted_text": "", "extracted_chars": 0},
            {"id": "pdf-2", "filename": "notes.pdf", "extracted_text": "raw-2", "extracted_chars": 5},
        ],
        attachment_store=store,
        session_id="s1",
        document_texts=[
            "[File: notes.pdf]\nraw-1",
            "[File: book.epub - could not be read: unsupported]",
            "[File: notes.pdf]\nraw-2",
        ],
    )

    assert records[0]["extracted_text"] == "Parsed First Copy"
    assert "Graph theory basics." in records[1]["extracted_text"]
    assert records[2]["extracted_text"] == "Parsed Second Copy"

    assert contexts[0] == "[File: notes.pdf]\nParsed First Copy"
    assert contexts[1].startswith("[File: book.epub]\n")
    assert "Graph theory basics." in contexts[1]
    assert contexts[2] == "[File: notes.pdf]\nParsed Second Copy"


# ---------------------------------------------------------------------------
# 2. Notes import (.docx / .md / text-layer .pdf) -> editable block page
# ---------------------------------------------------------------------------


def test_notes_import_docx_md_and_text_layer_pdf_to_editable_pages(tmp_path: Path) -> None:
    storage = NoteDocStorage(_TmpNotePathService(tmp_path))

    # Real DOCX with Heading1, bold run, list item, and table
    docx_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
      <w:body>
        <w:p>
          <w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
          <w:r><w:t>Thermodynamics Summary</w:t></w:r>
        </w:p>
        <w:p>
          <w:r><w:rPr><w:b/></w:rPr><w:t>First Law:</w:t></w:r>
          <w:r><w:t> Energy is conserved.</w:t></w:r>
        </w:p>
        <w:p>
          <w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>
          <w:r><w:t>Isothermal process keeps T constant</w:t></w:r>
        </w:p>
        <w:tbl>
          <w:tr>
            <w:tc><w:p><w:r><w:t>Symbol</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>Meaning</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>Q</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>Heat</w:t></w:r></w:p></w:tc>
          </w:tr>
        </w:tbl>
      </w:body>
    </w:document>"""
    docx_bytes = _build_docx_bytes(docx_xml)
    doc_from_docx = storage.import_document(data=docx_bytes, filename="thermo.docx")
    assert doc_from_docx.title == "Thermodynamics Summary"
    assert doc_from_docx.blocks and len(doc_from_docx.blocks) >= 3
    assert "**First Law:**" in doc_from_docx.content
    assert "Isothermal process keeps T constant" in doc_from_docx.content

    # Markdown import
    md_bytes = "# Quantum Mechanics\n\n- Wavefunction $\\psi(x)$\n- Observables are Hermitian\n".encode("utf-8")
    doc_from_md = storage.import_document(data=md_bytes, filename="qm.md")
    assert doc_from_md.title == "Quantum Mechanics"
    assert doc_from_md.blocks and any(b["type"] == "bulletListItem" for b in doc_from_md.blocks)

    # Text-layer PDF import
    pdf_bytes = _build_minimal_pdf_bytes(text="Maxwell equations unify electricity and magnetism.")
    doc_from_pdf = storage.import_document(data=pdf_bytes, filename="maxwell.pdf")
    assert doc_from_pdf.title == "maxwell"
    assert "Maxwell equations unify electricity and magnetism." in doc_from_pdf.content
    assert doc_from_pdf.blocks

    # Scan-only PDF (no text layer) fails cleanly with actionable error
    scan_pdf_bytes = _build_minimal_pdf_bytes(text=None)
    with pytest.raises(NoteDocumentImportError) as scan_err:
        extract_text_layer_pdf_markdown(scan_pdf_bytes)
    assert scan_err.value.code == "empty_text_layer"

    # Malicious DOCX with XXE is rejected
    xxe_docx = _build_docx_bytes(
        '<!DOCTYPE w:document [<!ENTITY boom SYSTEM "file:///etc/passwd">]><w:document/>'
    )
    with pytest.raises(NoteDocumentImportError) as xxe_err:
        extract_docx_markdown(xxe_docx)
    assert xxe_err.value.code == "security_violation"

    # Malicious DOCX with Zip Slip is rejected
    slip_docx = _build_docx_bytes(
        docx_xml, extra_entries=[(zipfile.ZipInfo("../evil.xml"), b"bad")]
    )
    with pytest.raises(NoteDocumentImportError) as slip_err:
        parse_document_for_note(slip_docx, "evil.docx")
    assert slip_err.value.code == "security_violation"


# ---------------------------------------------------------------------------
# 3. Knowledge course .zip hierarchy preservation + security + safe re-import
# ---------------------------------------------------------------------------


def test_course_zip_preserves_hierarchy_blocks_attacks_and_reimports_safely(tmp_path: Path) -> None:
    allowed = {".md", ".txt", ".pdf", ".zip"}
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Course101/Chapter01/01-intro.md", b"# Intro v1")
        zf.writestr("Course101/Chapter01/slides/deck.txt", b"Slide deck v1")
        zf.writestr("Course101/Chapter02/02-proofs.md", b"# Proofs v1")
        zf.writestr(zipfile.ZipInfo("../../escape.md"), b"pwned")
        zf.writestr(_symlink_zipinfo("Course101/Chapter01/symlink.md"), b"/etc/passwd")
        zf.writestr("__MACOSX/._01-intro.md", b"junk")
    buf.seek(0)

    names, _ = _save_uploaded_files(
        [UploadFile(filename="course.zip", file=buf)],
        raw_dir,
        allowed_extensions=allowed,
    )
    assert sorted(names) == [
        "Course101/Chapter01/01-intro.md",
        "Course101/Chapter01/slides/deck.txt",
        "Course101/Chapter02/02-proofs.md",
    ]
    assert (raw_dir / "Course101" / "Chapter01" / "slides" / "deck.txt").read_bytes() == b"Slide deck v1"
    assert not (tmp_path / "escape.md").exists()
    assert not (raw_dir / "Course101" / "Chapter01" / "symlink.md").exists()

    # Re-importing same paths with default replace_existing=False rejects without modifying originals
    buf_v2_fail = io.BytesIO()
    with zipfile.ZipFile(buf_v2_fail, "w") as zf:
        zf.writestr("Course101/Chapter01/01-intro.md", b"# Intro v2")
        zf.writestr("Course101/Chapter03/03-new.md", b"# New")
    buf_v2_fail.seek(0)
    with pytest.raises(HTTPException) as conflict:
        _save_uploaded_files(
            [UploadFile(filename="course.zip", file=buf_v2_fail)],
            raw_dir,
            allowed_extensions=allowed,
            replace_existing=False,
        )
    assert conflict.value.status_code == 400
    assert (raw_dir / "Course101" / "Chapter01" / "01-intro.md").read_bytes() == b"# Intro v1"
    assert not (raw_dir / "Course101" / "Chapter03" / "03-new.md").exists()

    # Safe re-import with replace_existing=True updates existing files and preserves hierarchy
    buf_v2_ok = io.BytesIO()
    with zipfile.ZipFile(buf_v2_ok, "w") as zf:
        zf.writestr("Course101/Chapter01/01-intro.md", b"# Intro v2")
        zf.writestr("Course101/Chapter03/03-new.md", b"# New Chapter")
    buf_v2_ok.seek(0)
    updated_names, _ = _save_uploaded_files(
        [UploadFile(filename="course.zip", file=buf_v2_ok)],
        raw_dir,
        allowed_extensions=allowed,
        replace_existing=True,
    )
    assert sorted(updated_names) == [
        "Course101/Chapter01/01-intro.md",
        "Course101/Chapter03/03-new.md",
    ]
    assert (raw_dir / "Course101" / "Chapter01" / "01-intro.md").read_bytes() == b"# Intro v2"
    assert (raw_dir / "Course101" / "Chapter03" / "03-new.md").read_bytes() == b"# New Chapter"
    assert (raw_dir / "Course101" / "Chapter02" / "02-proofs.md").read_bytes() == b"# Proofs v1"

    # File-count ceiling and total-byte ceiling enforcement
    limit_zip = tmp_path / "too_many.zip"
    with zipfile.ZipFile(limit_zip, "w") as zf:
        for i in range(5):
            zf.writestr(f"ch/f{i}.md", b"hello world")
    with pytest.raises(ArchiveTooLargeError, match="maximum file limit"):
        extract_course_zip_safe(
            limit_zip,
            raw_dir,
            allowed_extensions={".md"},
            allow_overwrite=True,
            limits=CourseZipLimits(max_files=3),
        )
    with pytest.raises(ArchiveTooLargeError, match="total uncompressed"):
        extract_course_zip_safe(
            limit_zip,
            raw_dir,
            allowed_extensions={".md"},
            allow_overwrite=True,
            limits=CourseZipLimits(max_total_bytes=16),
        )


# ---------------------------------------------------------------------------
# 4. MinerU 3.x local CLI parameter passthrough & signature parity
# ---------------------------------------------------------------------------


def test_mineru_local_options_bool_coercion_aliases_and_cli_passthrough(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DEEPTUTOR_MINERU_BACKEND", raising=False)
    monkeypatch.setattr(
        "deeptutor.services.parsing.engines.mineru.config.load_mineru_settings",
        lambda: {
            "mode": "local",
            "model_version": "",
            "language": "zh-CN",
            "enable_formula": "false",
            "enable_table": "0",
            "is_ocr": "true",
        },
    )
    cfg = resolve_mineru_config()
    assert cfg.enable_formula is False
    assert cfg.enable_table is False
    assert cfg.is_ocr is True

    opts = resolve_local_options(cfg)
    assert opts.cli_args() == [
        "--backend",
        "pipeline",
        "--method",
        "ocr",
        "--lang",
        "ch",
        "--formula",
        "false",
        "--table",
        "false",
    ]
    assert resolve_local_options(MinerUConfig(language="ko")).language == "korean"
    assert resolve_local_options(MinerUConfig(language="ar")).language == "arabic"

    # Signature captures formula / table / OCR / language accurately
    parser = MinerUParser()
    sig_off = parser.signature(MinerUConfig(enable_formula=False, enable_table=False, is_ocr=True))
    sig_on = parser.signature(MinerUConfig(enable_formula=True, enable_table=True, is_ocr=False))
    assert sig_off.hash() != sig_on.hash()

    # Forwarded through parse_pdf_with_mineru wrapper without dropping options
    sample_pdf = tmp_path / "doc.pdf"
    sample_pdf.write_bytes(b"%PDF-1.4")
    captured: list[list[str]] = []

    @contextmanager
    def _fake_cli(cmd, log_path, env):
        captured.append(cmd)
        out_dir = Path(cmd[cmd.index("-o") + 1]) / "doc"
        out_dir.mkdir(parents=True)
        (out_dir / "doc.md").write_text("# ok", encoding="utf-8")
        log_path.write_text("done", encoding="utf-8")
        yield SimpleNamespace(poll=lambda: 0)

    monkeypatch.setattr(mineru_local, "cli_process", _fake_cli)
    ok = mineru_local.parse_pdf_with_mineru(
        str(sample_pdf), str(tmp_path / "out"), cli_command="mineru", config=cfg
    )
    assert ok is True
    assert captured and captured[0][5:] == opts.cli_args()

    # Windows magic-pdf.exe non-PDF input is classified as LEGACY_CLI_INPUT
    img = tmp_path / "scan.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")
    res = mineru_local.parse_document_with_mineru_result(
        str(img), str(tmp_path / "out2"), cli_command="magic-pdf.exe"
    )
    assert not res.ok
    assert res.reason is mineru_local.LocalParseReason.LEGACY_CLI_INPUT


# ---------------------------------------------------------------------------
# 5. Structured quote attachments (chat quote-reply)
# ---------------------------------------------------------------------------


def test_structured_quote_reply_provenance_preserved() -> None:
    payload = base64.b64encode("Newton's second law: $F = ma$".encode("utf-8")).decode("ascii")
    records = [
        {
            "type": QUOTE_ATTACHMENT_TYPE,
            "filename": "quote-reply-assistant-42.md",
            "base64": payload,
            "mime_type": "text/markdown",
        }
    ]
    structured = read_structured_quotes(records)
    assert len(structured) == 1
    assert structured[0].source_message_id == "42"
    assert structured[0].source_role == "assistant"
    assert records[0]["quote_meta"] == {"source_message_id": "42", "source_role": "assistant"}
    rendered = structured_quote_block(structured)
    assert "[Reply to assistant message: 42]" in rendered
    assert "> Newton's second law: $F = ma$" in rendered
    assert read_quotes(records) == ["Newton's second law: $F = ma$"]


# ---------------------------------------------------------------------------
# 6. Mastery objective choice grading by statement + semantic fallback
# ---------------------------------------------------------------------------


def test_mastery_choice_grading_checks_selected_statement_and_falls_back_safely() -> None:
    options = {
        "A": "Velocity is a scalar quantity",
        "B": "Acceleration is the time derivative of velocity",
        "C": "Force equals mass divided by acceleration",
    }

    # Exact statement text with trailing punctuation resolves cleanly
    assert resolve_option_by_statement("**Acceleration is the time derivative of velocity.**", options) == "B"

    # Letter + matching statement -> correct
    ok_eval = evaluate_choice_selection("B. Acceleration is the time derivative of velocity.", "B", options)
    assert ok_eval.is_correct is True
    assert ok_eval.requires_semantic_judge is False
    assert ok_eval.selected_label == "B"

    # Mismatched letter paired with another option's statement -> graded by actual selected statement
    conflict_eval = evaluate_choice_selection("A: Acceleration is the time derivative of velocity", "B", options)
    assert conflict_eval.statement_conflict is True
    assert conflict_eval.selected_label == "B"
    assert conflict_eval.is_correct is True

    wrong_statement_eval = evaluate_choice_selection("B: Velocity is a scalar quantity", "B", options)
    assert wrong_statement_eval.statement_conflict is True
    assert wrong_statement_eval.selected_label == "A"
    assert wrong_statement_eval.is_correct is False

    # Reference answer has NO explicit option letter (paraphrased prose) ->
    # must fall back to semantic/AI judge carrying the actual selected statement text!
    semantic_eval = evaluate_choice_selection(
        "B",
        "Rate of change of velocity with respect to time",
        options,
    )
    assert semantic_eval.expected_label == ""
    assert semantic_eval.requires_semantic_judge is True
    assert semantic_eval.is_correct is None
    assert "Acceleration is the time derivative of velocity" in semantic_eval.answer_for_grading


# ---------------------------------------------------------------------------
# 7. #3608 Truncated tool calls retain original provider finish_reason
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_truncated_tool_call_preserves_original_finish_reason_non_stream_and_stream() -> None:
    truncated_call = SimpleNamespace(
        id="tc_1",
        name="search_kb",
        arguments={},
        raw_arguments='{"query": "eigenvalues',
        arguments_complete=False,
    )
    truncated_response = SimpleNamespace(
        content="",
        tool_calls=[truncated_call],
        finish_reason="max_tokens",
        reasoning_content="",
        thinking_blocks=[],
        provider_specific_fields={},
        usage={"prompt_tokens": 10, "completion_tokens": 128},
        reported_model="claude-sonnet",
    )

    assert _adapter_finish(truncated_response) == "max_tokens"
    fields = _response_fields(truncated_response)
    assert fields["raw_finish_reason"] == "max_tokens"
    assert fields["incomplete_tool_arguments"] is True

    wire_tc = _openai_tool_call(truncated_call, index=0)
    assert wire_tc.function.arguments == '{"query": "eigenvalues'

    # Non-streaming adapter preserves max_tokens and raw truncated arguments
    class _FakeProvider:
        async def chat(self, **_kwargs):
            return truncated_response

        async def chat_stream(self, **_kwargs):
            return truncated_response

    adapter = _ProviderOpenAIAdapter(_FakeProvider())
    non_stream = await adapter.chat.completions.create(model="m", messages=[{"role": "user", "content": "hi"}])
    assert non_stream.choices[0].finish_reason == "max_tokens"
    assert non_stream.choices[0].provider_specific_fields["raw_finish_reason"] == "max_tokens"
    assert non_stream.choices[0].message.tool_calls[0].function.arguments == '{"query": "eigenvalues'

    # Streaming adapter + run_labeled_step preserve length/max_tokens even if a trailing stop arrives
    class _TrailingStopClient:
        def __init__(self) -> None:
            self.chat = SimpleNamespace(completions=self)

        async def create(self, **_kwargs):
            async def _gen():
                yield SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            delta=SimpleNamespace(
                                content="``TOOL``",
                                tool_calls=[
                                    SimpleNamespace(
                                        index=0,
                                        id="call_trunc",
                                        function=SimpleNamespace(
                                            name="search_kb",
                                            arguments='{"query": "cut off',
                                        ),
                                    )
                                ],
                            ),
                            finish_reason="length",
                            provider_specific_fields={"raw_finish_reason": "max_tokens"},
                        )
                    ],
                    usage=None,
                )
                # Trailing gateway trailer sends finish_reason="stop" — must NOT overwrite truncation!
                yield SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            delta=SimpleNamespace(content="", tool_calls=None),
                            finish_reason="stop",
                            provider_specific_fields={},
                        )
                    ],
                    usage={"prompt_tokens": 10, "completion_tokens": 100},
                )

            return _gen()

    step = await run_labeled_step(
        client=_TrailingStopClient(),
        model="m",
        messages=[{"role": "user", "content": "hi"}],
        completion_kwargs={},
        tool_schemas=[{"type": "function", "function": {"name": "search_kb"}}],
        allowed_labels=("TOOL", "FINISH"),
        final_labels=frozenset({"FINISH"}),
        tool_label="TOOL",
        stream=StreamBus(),
        source="test",
        stage="test",
        iter_meta={},
    )
    assert step.finish_reason == "length"
    assert step.raw_finish_reason == "max_tokens"
    assert step.incomplete_tool_arguments is True

    # Accumulator itself preserves truncation across trailers
    acc = ToolCallAccumulator()
    acc.observe_finish_reason("length", raw_finish_reason="max_tokens")
    acc.observe_finish_reason("stop")
    assert acc.finish_reason == "length"
    assert acc.raw_finish_reason == "max_tokens"
    assert acc.is_truncated is True


# ---------------------------------------------------------------------------
# 8. #3638 extract_json_object skips prose/LaTeX prefixes containing braces
# ---------------------------------------------------------------------------


def test_extract_json_object_skips_latex_and_prose_braces_before_payload() -> None:
    sample_cn = '根据集合 {a, b} 与公式 \\frac{1}{2}，结果如下：{"score": 90, "passed": true}'
    assert extract_json_object(sample_cn) == {"score": 90, "passed": True}

    unclosed_brace_prefix = 'Note: set { "broken prose without closing quote... Final: {"ok": 1, "items": [1, 2]}'
    assert extract_json_object(unclosed_brace_prefix) == {"ok": 1, "items": [1, 2]}

    leading_array_prefix = 'Candidate scores [10, 20, 30, 40, 50, 60] -> verdict {"verdict": "correct"}'
    assert extract_json_object(leading_array_prefix) == {"verdict": "correct"}

    # Still refuses to fall back to JSON inside <think>
    with pytest.raises(json.JSONDecodeError):
        extract_json_object('<think>{"draft": 1}</think>Set {a, b} only, no JSON here')


# ---------------------------------------------------------------------------
# 9. #3548 Practice CSV quoting + #3393 Reused finished task key rotation
# ---------------------------------------------------------------------------


def test_practice_csv_import_handles_commas_quotes_and_embedded_newlines() -> None:
    csv_payload = (
        'question,question_type,correct_answer,explanation\r\n'
        '"What is ""Newton\'s 2nd Law"", and what are its units?\nExplain briefly.",short_answer,'
        '"F = m * a, measured in Newtons (N)","Force equals mass times acceleration; see Ch. 2, Sec. 1."\r\n'
        '"Compare A, B, and C",short_answer,"A > B > C","Simple, clear, concise"\r\n'
    ).encode("utf-8")
    parsed = parse_rows(csv_payload, "physics_bank.csv")
    assert len(parsed) == 2
    _, first = parsed[0]
    assert 'Newton\'s 2nd Law' in first["question"]
    assert '"Newton\'s 2nd Law"' in first["question"]
    assert "\nExplain briefly." in first["question"]
    assert first["correct_answer"] == "F = m * a, measured in Newtons (N)"
    assert first["explanation"] == "Force equals mass times acceleration; see Ch. 2, Sec. 1."


def test_reusing_finished_task_key_issues_fresh_task_id_without_crosstalk() -> None:
    manager = TaskIDManager()
    manager._task_ids = {}
    manager._task_metadata = {}

    first_id = generate_fresh_task_id("kb_upload", "course-kb", task_manager=manager)
    # While active ("running"), the same key stays idempotent
    same_running_id = generate_fresh_task_id("kb_upload", "course-kb", task_manager=manager)
    assert same_running_id == first_id

    # Once completed/error/cancelled, reusing the same task key MUST issue a brand-new task ID
    for terminal_status in ("completed", "error", "cancelled"):
        prev_id = manager.get_task_id("course-kb")
        assert prev_id is not None
        manager.update_task_status(prev_id, terminal_status)
        next_id = generate_fresh_task_id("kb_upload", "course-kb", task_manager=manager)
        assert next_id != prev_id
        assert manager.get_task_metadata(next_id)["status"] == "running"
        # Old task metadata stays intact for audit/history
        assert manager.get_task_metadata(prev_id)["status"] == terminal_status


# ---------------------------------------------------------------------------
# 10. Additional adversarial edge cases (rollback, streaming truncation, CSV security)
# ---------------------------------------------------------------------------


def test_course_zip_overwrite_rolls_back_on_mid_archive_failure(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    chapter_dir = raw_dir / "Course101" / "Chapter01"
    chapter_dir.mkdir(parents=True)
    existing = chapter_dir / "01-intro.md"
    existing.write_bytes(b"ORIGINAL_V1")

    # First member overwrites existing file; second member triggers a bad CRC mid-stream.
    bad_zip = tmp_path / "corrupt_reimport.zip"
    with zipfile.ZipFile(bad_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Course101/Chapter01/01-intro.md", b"OVERWRITTEN_V2")
        zf.writestr("Course101/Chapter02/02-new.md", b"NEW_CHAPTER_CONTENT")

    # Corrupt a byte inside the second entry's compressed payload to trigger BadZipFile mid-extraction
    data = bytearray(bad_zip.read_bytes())
    second_sig = data.rfind(b"PK\x03\x04")
    assert second_sig > 0
    payload_pos = second_sig + 30 + len("Course101/Chapter02/02-new.md")
    data[payload_pos] ^= 0xFF
    bad_zip.write_bytes(bytes(data))

    with pytest.raises((zipfile.BadZipFile, Exception)):
        extract_course_zip_safe(
            bad_zip,
            raw_dir,
            allowed_extensions={".md"},
            allow_overwrite=True,
        )

    # Transactional rollback: original file restored verbatim, new file & dir removed!
    assert existing.read_bytes() == b"ORIGINAL_V1"
    assert not (raw_dir / "Course101" / "Chapter02" / "02-new.md").exists()


@pytest.mark.asyncio
async def test_provider_openai_stream_preserves_truncated_tool_call_finish_reason() -> None:
    truncated_call = SimpleNamespace(
        id="tc_stream_1",
        name="run_code",
        arguments={},
        raw_arguments='{"code": "print(1',
        arguments_complete=False,
    )
    truncated_response = SimpleNamespace(
        content="``TOOL``",
        tool_calls=[truncated_call],
        finish_reason="max_tokens",
        reasoning_content="",
        thinking_blocks=[],
        provider_specific_fields={},
        usage={"prompt_tokens": 5, "completion_tokens": 64},
        reported_model="claude-3-7-sonnet",
    )

    class _StreamingProvider:
        async def chat_stream(self, **_kwargs):
            return truncated_response

    stream_obj = _ProviderOpenAIStream(
        provider=_StreamingProvider(),
        messages=[{"role": "user", "content": "run"}],
        tools=[{"type": "function", "function": {"name": "run_code"}}],
        model="claude-3-7-sonnet",
        max_tokens=64,
        temperature=0.0,
        reasoning_effort=None,
        tool_choice="auto",
        extra_kwargs={},
    )
    chunks = [chunk async for chunk in stream_obj]
    terminal = [c for c in chunks if c.choices[0].finish_reason]
    assert len(terminal) == 1
    assert terminal[0].choices[0].finish_reason == "max_tokens"
    assert terminal[0].choices[0].provider_specific_fields["raw_finish_reason"] == "max_tokens"
    assert terminal[0].choices[0].provider_specific_fields["incomplete_tool_arguments"] is True
    tool_chunks = [c for c in chunks if c.choices[0].delta.tool_calls]
    assert tool_chunks[0].choices[0].delta.tool_calls[0].function.arguments == '{"code": "print(1'


def test_practice_csv_semicolon_and_formula_injection_guard() -> None:
    semi_csv = (
        'question;correct_answer;explanation\n'
        '"What is ""a;b""?";"x, y";"Notes with ; and ""quotes"""\n'
    ).encode("utf-8")
    parsed = parse_rows(semi_csv, "eu_questions.csv")
    assert len(parsed) == 1
    assert parsed[0][1]["question"] == 'What is "a;b"?'
    assert parsed[0][1]["correct_answer"] == "x, y"

    # Dangerous formula injection inside quoted cell must still be blocked
    evil_csv = b'question,correct_answer\n"=CMD|\' /C calc\'!A0",42\n'
    with pytest.raises(ValueError, match="formula"):
        parse_rows(evil_csv, "evil.csv")


def test_note_import_rejects_unsupported_and_empty_inputs() -> None:
    with pytest.raises(NoteDocumentImportError) as unsupported:
        parse_document_for_note(b"hello", "slides.pptx")
    assert unsupported.value.code == "unsupported_format"

    with pytest.raises(NoteDocumentImportError) as empty_md:
        parse_document_for_note(b"   \n\t  ", "blank.md")
    assert empty_md.value.code == "empty_document"


def test_attachment_em_dash_slot_replacement_and_utf16_xxe_guards() -> None:
    from deeptutor.services.session.attachment_parsing import (
        _replace_context,
        _safe_parse_xml as parse_epub_xml,
    )
    from deeptutor.notes.doc_import import _safe_parse_xml as parse_docx_xml

    # Em-dash slots produced by document_extractor.py must be replaced in place without losing order (#3640).
    contexts = [
        "[File: report.pdf \u2014 could not be read: scanned image PDF]",
        "[File: report.pdf]\nNative text page 2",
    ]
    claimed: set[int] = set()
    _replace_context(
        contexts,
        "report.pdf",
        "OCR page 1",
        "",
        claimed_indices=claimed,
        previous_text="",
    )
    _replace_context(
        contexts,
        "report.pdf",
        "Parsed page 2",
        "",
        claimed_indices=claimed,
        previous_text="Native text page 2",
    )
    assert contexts == [
        "[File: report.pdf]\nOCR page 1",
        "[File: report.pdf]\nParsed page 2",
    ]

    # UTF-16 encoded XML DTD/ENTITY must be rejected by Expat handlers in both EPUB & DOCX parsers.
    utf16_xxe = (
        '<?xml version="1.0" encoding="utf-16"?>'
        '<!DOCTYPE root [<!ENTITY boom "expanded">]>'
        "<root>&boom;</root>"
    ).encode("utf-16")
    with pytest.raises(EpubExtractionError, match="DTD|ENTITY"):
        parse_epub_xml(utf16_xxe)
    with pytest.raises(NoteDocumentImportError) as docx_xxe:
        parse_docx_xml(utf16_xxe)
    assert docx_xxe.value.code == "security_violation"


@pytest.mark.asyncio
async def test_epub_security_violation_does_not_fallback_to_prior_text(tmp_path: Path) -> None:
    store = LocalDiskAttachmentStore(tmp_path / "attachments")
    evil_buf = io.BytesIO()
    with zipfile.ZipFile(evil_buf, "w") as zf:
        zf.writestr("../../escape.txt", "evil")
        zf.writestr("ch1.xhtml", "<html><body>Hi</body></html>")
    await store.put(
        session_id="sess-sec",
        attachment_id="ep-sec",
        filename="evil.epub",
        data=evil_buf.getvalue(),
        mime_type="application/epub+zip",
    )
    records = [
        {
            "id": "ep-sec",
            "filename": "evil.epub",
            "extracted_text": "stale prior text",
            "extracted_chars": 16,
        }
    ]
    updated, contexts = await parse_chat_pdf_attachments(
        records,
        attachment_store=store,
        session_id="sess-sec",
        document_texts=["[File: evil.epub]\nstale prior text"],
    )
    assert updated[0]["extracted_text"] == ""
    assert "extraction_error" in updated[0]
    assert "could not be read" in contexts[0]


def test_quote_reply_provenance_flows_through_live_read_quotes_and_with_quotes() -> None:
    from deeptutor.services.session.quote_attachments import quote_block, with_quotes

    records = [
        {
            "type": "quote",
            "filename": "quote-reply-assistant-msg99.md",
            "base64": base64.b64encode("Conservation of momentum".encode("utf-8")).decode("ascii"),
        },
        {
            "type": "quote",
            "filename": "quote.md",
            "base64": base64.b64encode("Plain clip".encode("utf-8")).decode("ascii"),
        },
    ]
    quotes = read_quotes(records)
    assert quotes == ["Conservation of momentum", "Plain clip"]
    rendered_block = quote_block(quotes)
    assert "[Reply to assistant message: msg99]" in rendered_block
    assert "> Conservation of momentum" in rendered_block
    assert "[Reply to" not in quote_block([quotes[1]])
    combined = with_quotes("Why does this hold?", quotes)
    assert combined.endswith("Why does this hold?")
    assert "[Reply to assistant message: msg99]" in combined


def test_note_import_encrypted_pdf_and_docx_sdt_table_br() -> None:
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("top-secret")
    enc_buf = io.BytesIO()
    writer.write(enc_buf)
    with pytest.raises(NoteDocumentImportError) as exc:
        parse_document_for_note(enc_buf.getvalue(), "locked.pdf")
    assert exc.value.code == "invalid_archive"

    # DOCX with <w:sdt>/<w:sdtContent> and multi-line table cell (<w:br/>)
    sdt_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        "<w:sdt><w:sdtContent>"
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>SDT Title</w:t></w:r></w:p>'
        "</w:sdtContent></w:sdt>"
        "<w:tbl>"
        "<w:tr><w:tc><w:p><w:r><w:t>Col</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>Line 1</w:t><w:br/><w:t>Line 2</w:t></w:r></w:p></w:tc></w:tr>"
        "</w:tbl>"
        "</w:body></w:document>"
    )
    docx_buf = io.BytesIO()
    with zipfile.ZipFile(docx_buf, "w") as zf:
        zf.writestr("word/document.xml", sdt_xml)
    imported = parse_document_for_note(docx_buf.getvalue(), "sdt.docx")
    assert imported.title == "SDT Title"
    assert "Line 1<br>Line 2" in imported.markdown


def test_course_zip_reserved_names_and_task_id_cleanup_safety(tmp_path: Path) -> None:
    bad_zip = tmp_path / "reserved.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("Chapter1/CON.md", "reserved windows name")
        zf.writestr("Chapter1/valid.md", "ok")
    res = extract_course_zip_safe(bad_zip, tmp_path / "out", allowed_extensions={".md"})
    assert [p.name for p in res.extracted] == ["valid.md"]
    assert any("reserved_name" in item for item in res.blocked_security)

    # #3393: Evicting an old completed task must NOT clobber the active rotated task for the same key.
    mgr = TaskIDManager()
    mgr._task_ids = {}
    mgr._task_metadata = {}
    first = generate_fresh_task_id("kb_upload", "kb_rotated", task_manager=mgr)
    mgr.update_task_status(first, "completed")
    second = generate_fresh_task_id("kb_upload", "kb_rotated", task_manager=mgr)
    assert second != first
    mgr._task_metadata[first]["finished_at"] = "2020-01-01T00:00:00"
    mgr.cleanup_old_tasks()
    assert mgr.get_task_id("kb_rotated") == second


def test_mineru_empty_string_bool_preserves_defaults() -> None:
    cfg = MinerUConfig(enable_formula="", enable_table="", is_ocr="")
    assert cfg.enable_formula is True
    assert cfg.enable_table is True
    assert cfg.is_ocr is False


@pytest.mark.asyncio
async def test_mastery_grade_tool_end_to_end_statement_conflict_and_letterless_semantic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from deeptutor.capabilities.mastery.tools import MasteryGradeTool
    from deeptutor.learning import semantic_assessment as semantic
    from deeptutor.learning.models import (
        KnowledgePoint,
        LearningModule,
        PendingOption,
        PendingQuestion,
    )
    from deeptutor.learning.service import LearningService
    from deeptutor.learning.storage import LearningStore

    store = LearningStore(tmp_path / "learning")
    service = LearningService(store)
    service.replace_modules_for_path(
        "path-1",
        [
            LearningModule(
                id="m1",
                name="Mechanics",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp1", name="Newton Laws", type="concept", module_id="m1"
                    )
                ],
            )
        ],
        name="Physics",
    )
    monkeypatch.setattr("deeptutor.capabilities.mastery.tools._new_service", lambda: service)
    monkeypatch.setattr(
        "deeptutor.capabilities.mastery.tools._sync_mastery_attempt_to_question_bank",
        lambda **_kw: asyncio.sleep(0),
    )

    options = [
        PendingOption(label="A", body="Velocity is constant"),
        PendingOption(label="B", body="Acceleration is zero"),
        PendingOption(label="C", body="Net force causes acceleration"),
    ]

    # Case 1: Parenthesized prefix conflict "(C) Velocity is constant" vs expected "C" must grade INCORRECT!
    q1 = PendingQuestion(
        question_id="q-conflict",
        knowledge_point_id="kp1",
        module_id="m1",
        prompt="Which statement describes Newton's second law?",
        question_type="choice",
        options=options,
        expected_answer="C",
        explanation="F = ma means net force causes acceleration.",
    )
    service.register_question("path-1", q1, session_id="s1", turn_id="t1")
    tool = MasteryGradeTool()
    res1 = await tool.execute(
        question_id="q-conflict",
        answer="(C) Velocity is constant",
        _mastery_path_id="path-1",
        _session_id="s1",
        _turn_id="t1",
        _learner_message="(C) Velocity is constant",
    )
    assert res1.success is True
    assert json.loads(res1.content)["is_correct"] is False

    # Case 2: Letterless paraphrased expected_answer -> semantic judge receives "C: Net force causes acceleration"!
    q2 = PendingQuestion(
        question_id="q-semantic",
        knowledge_point_id="kp1",
        module_id="m1",
        prompt="Which statement matches F = ma?",
        question_type="choice",
        options=options,
        expected_answer="A resultant force accelerates mass",
        explanation="Net force produces acceleration.",
    )
    service.register_question("path-1", q2, session_id="s1", turn_id="t2")
    captured_items: list[dict] = []

    async def fake_judge(_config, items):
        captured_items.extend(items)
        return {
            item["question_id"]: semantic.Verdict(
                result="correct", confidence=0.95, feedback="Matches selected statement."
            )
            for item in items
        }

    monkeypatch.setattr(semantic, "judge_answers", fake_judge)
    res2 = await tool.execute(
        question_id="q-semantic",
        answer="C",
        _mastery_path_id="path-1",
        _session_id="s1",
        _turn_id="t2",
        _learner_message="C",
    )
    assert res2.success is True
    assert json.loads(res2.content)["is_correct"] is True
    assert len(captured_items) == 1
    assert captured_items[0]["answer"] == "C: Net force causes acceleration"


def test_extract_json_object_unclosed_think_embedded_fence_and_latex_shadow() -> None:
    with pytest.raises(json.JSONDecodeError):
        extract_json_object('<think>Draft {"fake": 1}')

    embedded = '根据集合 {a, b}，结果如下：\n' + json.dumps(
        {"example": "```json\n{}\n```", "score": 95}
    )
    assert extract_json_object(embedded) == {"example": "```json\n{}\n```", "score": 95}

    shadow = (
        '根据集合 {a, b}，小例子 {"ok": true}，最终输出：'
        '{"expr": "\\alpha + \\beta", "score": 98}'
    ).replace("\\\\alpha", "\\alpha").replace("\\\\beta", "\\beta")
    parsed = extract_json_object(shadow)
    assert parsed["score"] == 98
    assert "alpha" in parsed["expr"]


def test_practice_csv_skipinitialspace_and_leading_blank_lines() -> None:
    spaced_csv = b'\n\nstem, options, answer\n"Q1", "A, B", "A"\n'
    rows = parse_rows(spaced_csv, "spaced.csv")
    assert len(rows) == 1
    assert rows[0][1] == {"stem": "Q1", "options": "A, B", "answer": "A"}


@pytest.mark.asyncio
async def test_labeled_step_preserves_json_repair_on_complete_tool_calls_finish() -> None:
    from deeptutor.runtime.agentic.labeled_step import run_labeled_step
    from deeptutor.runtime.stream_bus import StreamBus

    async def _fake_stream():
        yield SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason=None,
                    provider_specific_fields={},
                    delta=SimpleNamespace(
                        content="TOOL",
                        reasoning_content=None,
                        tool_calls=[
                            SimpleNamespace(
                                index=0,
                                id="call_ok",
                                function=SimpleNamespace(
                                    name="read_source",
                                    arguments='{"source_id": "doc-1",}',
                                ),
                            )
                        ],
                    ),
                )
            ],
            usage=None,
        )
        yield SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="tool_calls",
                    provider_specific_fields={},
                    delta=SimpleNamespace(content="", reasoning_content=None, tool_calls=None),
                )
            ],
            usage=None,
        )

    class _FakeClient:
        class chat:
            class completions:
                @staticmethod
                async def create(**_kwargs):
                    return _fake_stream()

    step = await run_labeled_step(
        client=_FakeClient(),
        model="gpt-test",
        messages=[{"role": "user", "content": "hi"}],
        completion_kwargs={},
        binding="openai",
        tool_schemas=[{"type": "function", "function": {"name": "read_source"}}],
        allowed_labels=("TOOL", "FINAL"),
        final_labels=frozenset({"FINAL"}),
        tool_label="TOOL",
        iter_meta={},
        stream=StreamBus(),
        source="test",
        stage="work",
    )
    assert step.finish_reason == "tool_calls"
    # Complete non-truncated tool_calls finish allows dispatch_tool_calls to repair minor JSON quirks.
    assert step.incomplete_tool_arguments is False


@pytest.mark.asyncio
async def test_mastery_grade_group_choice_leaves_statement_verification_and_semantic_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from deeptutor.capabilities.mastery.tools import MasteryGradeTool
    from deeptutor.learning import semantic_assessment as semantic
    from deeptutor.learning.models import (
        KnowledgePoint,
        LearningModule,
        PendingOption,
        PendingQuestion,
    )
    from deeptutor.learning.service import LearningService
    from deeptutor.learning.storage import LearningStore

    store = LearningStore(tmp_path / "learning_group")
    service = LearningService(store)
    service.replace_modules_for_path(
        "path-g",
        [
            LearningModule(
                id="m1",
                name="Mechanics",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp1", name="Newton Second Law", type="memory", module_id="m1"
                    ),
                    KnowledgePoint(
                        id="kp2", name="Force Concept", type="memory", module_id="m1"
                    ),
                    KnowledgePoint(
                        id="kp3", name="Work Units", type="memory", module_id="m1"
                    ),
                ],
            )
        ],
        name="Physics Group",
    )
    monkeypatch.setattr("deeptutor.capabilities.mastery.tools._new_service", lambda: service)
    monkeypatch.setattr(
        "deeptutor.capabilities.mastery.tools._sync_mastery_attempt_to_question_bank",
        lambda **_kw: asyncio.sleep(0),
    )

    options = [
        PendingOption(label="A", body="Velocity is constant"),
        PendingOption(label="B", body="Acceleration is zero"),
        PendingOption(label="C", body="Net force causes acceleration"),
    ]
    group_q = PendingQuestion(
        question_id="grp-1",
        knowledge_point_id="kp1",
        module_id="m1",
        prompt="Mechanics group check",
        question_type="group",
        expected_answer="",
        questions=[
            PendingQuestion(
                question_id="gq-conflict",
                knowledge_point_id="kp1",
                module_id="m1",
                prompt="Which statement matches F = ma?",
                question_type="choice",
                options=options,
                expected_answer="C",
                explanation="Net force produces acceleration.",
            ),
            PendingQuestion(
                question_id="gq-letterless",
                knowledge_point_id="kp2",
                module_id="m1",
                prompt="Pick the statement describing net force.",
                question_type="choice",
                options=options,
                expected_answer="A resultant force accelerates mass",
                explanation="Resultant force accelerates mass.",
            ),
            PendingQuestion(
                question_id="gq-short",
                knowledge_point_id="kp3",
                module_id="m1",
                prompt="SI unit of work?",
                question_type="short",
                expected_answer="Joule",
                explanation="Work is measured in Joules.",
            ),
        ],
    )
    service.register_question("path-g", group_q, session_id="s1", turn_id="t1")

    captured_items: list[dict] = []

    async def fake_judge(_config, items):
        captured_items.extend(items)
        return {
            item["question_id"]: semantic.Verdict(
                result="correct", confidence=0.95, feedback="Matches selected statement."
            )
            for item in items
        }

    monkeypatch.setattr(semantic, "judge_answers", fake_judge)
    tool = MasteryGradeTool()

    # Step 1: Partial grading — choice leaf with statement conflict "(C) Velocity is constant"
    # must grade INCORRECT via option_statement_match without calling the semantic judge!
    partial = await tool.execute(
        question_id="grp-1",
        answers={"gq-conflict": "(C) Velocity is constant"},
        _mastery_path_id="path-g",
        _session_id="s1",
        _turn_id="t1",
        _learner_message="(C) Velocity is constant",
    )
    assert partial.success is True
    partial_data = json.loads(partial.content)
    assert partial_data["complete"] is False
    assert partial_data["remaining_question_ids"] == ["gq-letterless", "gq-short"]
    assert captured_items == []
    conflict_row = partial_data["result"]["results"][0]
    assert conflict_row["question_id"] == "gq-conflict"
    assert conflict_row["is_correct"] is False
    assert conflict_row["grading_method"] == "option_statement_match"

    # Step 2: Complete remaining leaves — bare "C" on letterless reference answer must send
    # "C: Net force causes acceleration" to the semantic judge, while "Joule" grades exact.
    finished = await tool.execute(
        question_id="grp-1",
        answers={"gq-letterless": "C", "gq-short": "Joule"},
        _mastery_path_id="path-g",
        _session_id="s1",
        _turn_id="t2",
        _learner_message="C and Joule",
    )
    assert finished.success is True
    finished_data = json.loads(finished.content)
    assert finished_data["complete"] is True
    assert finished_data["remaining_question_ids"] == []
    assert finished_data["is_correct"] is False  # 1 wrong + 2 right
    by_id = {row["question_id"]: row for row in finished_data["result"]["results"]}
    assert by_id["gq-conflict"]["is_correct"] is False
    assert by_id["gq-letterless"]["is_correct"] is True
    assert by_id["gq-short"]["is_correct"] is True
    assert len(captured_items) == 1
    assert captured_items[0]["question_id"] == "gq-letterless"
    assert captured_items[0]["answer"] == "C: Net force causes acceleration"

    # Step 3: Idempotent replay of completed group does not re-invoke semantic judge
    captured_items.clear()
    replayed = await tool.execute(
        question_id="grp-1",
        answers={"gq-conflict": "(C) Velocity is constant", "gq-letterless": "C", "gq-short": "Joule"},
        _mastery_path_id="path-g",
        _session_id="s1",
        _turn_id="t3",
    )
    assert replayed.success is True
    assert json.loads(replayed.content)["replayed"] is True
    assert captured_items == []

    # Step 4: Second group — statement with trailing punctuation grades deterministically,
    # and label + custom contradicting prose routes to semantic judge with full prose.
    group_q2 = PendingQuestion(
        question_id="grp-2",
        knowledge_point_id="kp1",
        module_id="m1",
        prompt="Second mechanics group",
        question_type="group",
        expected_answer="",
        questions=[
            PendingQuestion(
                question_id="gq2-punct",
                knowledge_point_id="kp1",
                module_id="m1",
                prompt="Statement with punctuation",
                question_type="choice",
                options=options,
                expected_answer="C",
                explanation="Net force produces acceleration.",
            ),
            PendingQuestion(
                question_id="gq2-custom",
                knowledge_point_id="kp2",
                module_id="m1",
                prompt="Custom prose conflict",
                question_type="choice",
                options=options,
                expected_answer="C",
                explanation="Net force produces acceleration.",
            ),
        ],
    )
    service.register_question("path-g", group_q2, session_id="s1", turn_id="t4")

    async def fake_judge_reject(_config, items):
        captured_items.extend(items)
        return {
            item["question_id"]: semantic.Verdict(
                result="incorrect",
                confidence=0.95,
                feedback="Stated formula contradicts F=ma.",
            )
            for item in items
        }

    monkeypatch.setattr(semantic, "judge_answers", fake_judge_reject)
    res_grp2 = await tool.execute(
        question_id="grp-2",
        answers={
            "gq2-punct": "**Net force causes acceleration**.",
            "gq2-custom": "C: Force equals mass times velocity",
        },
        _mastery_path_id="path-g",
        _session_id="s1",
        _turn_id="t4",
        _learner_message="**Net force causes acceleration**. C: Force equals mass times velocity",
    )
    assert res_grp2.success is True
    grp2_rows = {row["question_id"]: row for row in json.loads(res_grp2.content)["result"]["results"]}
    assert grp2_rows["gq2-punct"]["is_correct"] is True
    assert grp2_rows["gq2-punct"]["grading_method"] == "option_statement_match"
    assert grp2_rows["gq2-custom"]["is_correct"] is False
    # Only gq2-custom needed the semantic judge, receiving the conflicting prose!
    assert len(captured_items) == 1
    assert captured_items[0]["question_id"] == "gq2-custom"
    assert captured_items[0]["answer"] == "C: Force equals mass times velocity"

    # Step 5: Idempotent replay of grp-2 (including statement-text leaf) succeeds without re-judging,
    # while an altered answer on the graded group is still rejected.
    captured_items.clear()
    replayed_grp2 = await tool.execute(
        question_id="grp-2",
        answers={
            "gq2-punct": "**Net force causes acceleration**.",
            "gq2-custom": "C: Force equals mass times velocity",
        },
        _mastery_path_id="path-g",
        _session_id="s1",
        _turn_id="t5",
    )
    assert replayed_grp2.success is True
    assert json.loads(replayed_grp2.content)["replayed"] is True
    assert captured_items == []

    altered_grp2 = await tool.execute(
        question_id="grp-2",
        answers={"gq2-punct": "A"},
        _mastery_path_id="path-g",
        _session_id="s1",
        _turn_id="t6",
    )
    assert altered_grp2.success is False
    assert "different committed answer" in altered_grp2.content.lower()


@pytest.mark.asyncio
async def test_mastery_card_committed_statement_and_chem_bold_choice_hardening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from deeptutor.capabilities.mastery.tools import MasteryGradeTool
    from deeptutor.learning.models import (
        KnowledgePoint,
        LearningModule,
        PendingOption,
        PendingQuestion,
    )
    from deeptutor.learning.service import LearningService
    from deeptutor.learning.storage import LearningStore

    # 1. Chemistry subject_id enforces case sensitivity even when options don't collide on case,
    #    and Markdown-bold mismatched letters (**A**: ...) still detect statement conflict.
    chem_ev = evaluate_choice_selection(
        "A: co",
        "A",
        {"A": "CO", "B": "H2O"},
        subject_id="h_chem",
    )
    assert chem_ev.statement_conflict is True
    assert chem_ev.is_correct is None
    assert chem_ev.requires_semantic_judge is True

    bold_conflict = evaluate_choice_selection(
        "**A**: Net force causes acceleration",
        "C",
        {"A": "Velocity is constant", "B": "Friction is zero", "C": "Net force causes acceleration"},
    )
    assert bold_conflict.statement_conflict is True
    assert bold_conflict.selected_label == "C"
    assert bold_conflict.is_correct is True

    # 2. Card-committed statement answer (Markdown + punctuation) grades without requiring re-supply.
    store = LearningStore(tmp_path / "learning_card_stmt")
    service = LearningService(store)
    service.replace_modules_for_path(
        "path-card",
        [
            LearningModule(
                id="m1",
                name="Mechanics",
                order=1,
                knowledge_points=[
                    KnowledgePoint(id="kp1", name="N2", type="memory", module_id="m1")
                ],
            )
        ],
        name="Physics",
    )
    monkeypatch.setattr("deeptutor.capabilities.mastery.tools._new_service", lambda: service)
    monkeypatch.setattr(
        "deeptutor.capabilities.mastery.tools._sync_mastery_attempt_to_question_bank",
        lambda **_kw: asyncio.sleep(0),
    )

    opts = [
        PendingOption(label="A", body="Velocity is constant"),
        PendingOption(label="B", body="Friction is zero"),
        PendingOption(label="C", body="Net force causes acceleration"),
    ]
    q1 = PendingQuestion(
        question_id="q-card-stmt",
        knowledge_point_id="kp1",
        module_id="m1",
        prompt="Which statement describes F = ma?",
        question_type="choice",
        options=opts,
        expected_answer="C",
        explanation="Net force causes acceleration.",
    )
    service.register_question("path-card", q1, session_id="s1", turn_id="t1")
    service.record_question_answer(
        "path-card",
        "**Net force causes acceleration**.",
        interaction_id="q-card-stmt",
        session_id="s1",
        turn_id="t1",
    )
    tool = MasteryGradeTool()
    res = await tool.execute(
        question_id="q-card-stmt",
        _mastery_path_id="path-card",
        _session_id="s1",
        _turn_id="t2",
    )
    assert res.success is True
    res_data = json.loads(res.content)
    assert res_data["is_correct"] is True
    assert res_data["result"]["learner_answer"] == "**Net force causes acceleration**."

    # 3. #1004 recovery still works when card commit was an unreadable clarifying question.
    q2 = PendingQuestion(
        question_id="q-card-clarify",
        knowledge_point_id="kp1",
        module_id="m1",
        prompt="Which statement describes F = ma?",
        question_type="choice",
        options=opts,
        expected_answer="C",
        explanation="Net force causes acceleration.",
    )
    service.register_question("path-card", q2, session_id="s1", turn_id="t3")
    service.record_question_answer(
        "path-card",
        "Wait, what does net force mean?",
        interaction_id="q-card-clarify",
        session_id="s1",
        turn_id="t3",
    )
    recovered = await tool.execute(
        question_id="q-card-clarify",
        answer="C",
        _mastery_path_id="path-card",
        _session_id="s1",
        _turn_id="t4",
    )
    assert recovered.success is True
    assert json.loads(recovered.content)["is_correct"] is True


def test_json_output_attributed_think_and_epub_utf16_bomless_hardening() -> None:
    # Attributed leading <think mode="deep">...</think> must not be misread as unclosed.
    assert extract_json_object('<think mode="deep">draft {"a": 1}</think>{"score": 90}') == {
        "score": 90
    }

    # BOM-less UTF-16LE EPUB chapter: valid text decodes cleanly; <!ENTITY is blocked.
    valid_utf16le = "<html><body><p>Gauss divergence theorem.</p></body></html>".encode("utf-16-le")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", b"application/epub+zip")
        zf.writestr("OEBPS/ch1.xhtml", valid_utf16le)
    assert "Gauss divergence theorem." in extract_epub_text_from_bytes(buf.getvalue())

    xxe_utf16le = (
        '<!DOCTYPE html [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        "<html><body><p>&xxe;</p></body></html>"
    ).encode("utf-16-le")
    buf_xxe = io.BytesIO()
    with zipfile.ZipFile(buf_xxe, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", b"application/epub+zip")
        zf.writestr("OEBPS/ch1.xhtml", xxe_utf16le)
    with pytest.raises(EpubExtractionError, match="ENTITY"):
        extract_epub_text_from_bytes(buf_xxe.getvalue())





