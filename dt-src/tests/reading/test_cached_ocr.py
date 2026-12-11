from copy import deepcopy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from deeptutor.reading import cached_ocr as subject
from tests._pdf_fixtures import PdfFixture


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf8")


@pytest.fixture
def indexed(tmp_path, monkeypatch):
    from deeptutor.multi_user import knowledge_access
    from deeptutor.services.rag import index_versioning

    source = tmp_path / "upload.pdf"
    source.write_bytes(b"identical original bytes; PDF decoding belongs to extract.py")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    base = tmp_path / "account/knowledge_bases"
    kb = base / "book"
    raw = kb / "raw/chapter/book.pdf"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(source.read_bytes())
    storage = kb / "version-1"
    signature = "a" * 16
    rows = [
        {
            "document_key": "chapter/book.pdf",
            "source_digest": digest,
            "source_schema_version": 1,
            "page_index": i,
            "page_count": 2,
            "parser_signature": signature,
            "page_status": "searchable",
        }
        for i in range(2)
    ]
    catalog = storage / "source_pages.json"
    write(catalog, {"schema_version": 1, "pages": rows})
    work = base.parent / "parse_cache" / digest[:2] / digest[:16] / signature
    manifest = work / "manifest.json"
    write(manifest, {"source_hash": digest[:16], "signature": signature, "created_at": "completed"})
    content = work / "auto/book_content_list.json"
    write(
        content,
        [
            {"page_idx": 0, "text": "Page one: original OCR $p(1-p)$."},
            {"page_idx": 1, "text": "Page two: separate physical source."},
        ],
    )
    (content.parent / "book.md").write_text("not used as unlocated fallback", encoding="utf8")
    resource = SimpleNamespace(base_dir=base, name="book")
    monkeypatch.setattr(
        knowledge_access, "list_visible_knowledge_bases", lambda: [{"id": "account:kb:book"}]
    )
    monkeypatch.setattr(knowledge_access, "resolve_kb", lambda ref, require_write=False: resource)
    monkeypatch.setattr(
        knowledge_access,
        "resolve_kb_document_path",
        lambda ref, key: raw if key == "chapter/book.pdf" else None,
    )
    monkeypatch.setattr(
        index_versioning, "resolve_storage_dir_for_read", lambda kb_dir, signature: storage
    )
    return SimpleNamespace(**locals())


def test_cached_ocr_is_read_only_page_bound_and_never_rewrites_math(indexed):
    before = {p: p.read_bytes() for p in indexed.tmp_path.rglob("*") if p.is_file()}
    result = subject.cached_pdf_pages(indexed.source, page_count=2)
    assert result.pages == (
        "Page one: original OCR $p(1-p)$.",
        "Page two: separate physical source.",
    )
    assert result.source_digest == indexed.digest and result.document_key == "chapter/book.pdf"
    assert {p: p.read_bytes() for p in indexed.tmp_path.rglob("*") if p.is_file()} == before


def test_structured_only_nested_parse_cache_keeps_page_mapping(indexed):
    (indexed.content.parent / "book.md").unlink()
    nested = indexed.work / "original_name" / "auto" / indexed.content.name
    nested.parent.mkdir(parents=True)
    indexed.content.rename(nested)
    result = subject.cached_pdf_pages(indexed.source, page_count=2)
    assert result and result.pages[1] == "Page two: separate physical source."
    write(indexed.work / "auto" / "second_content_list.json", [{"page_idx": 0, "text": "other"}])
    assert subject.cached_pdf_pages(indexed.source, page_count=2) is None


def test_indexed_outline_uses_printed_headings_and_scopes_repeated_sections():
    from deeptutor.reading.headings import derive_indexed_outline

    def row(page, title, **fields):
        return {"page_idx": page - 1, "text": title, "type": "text", "text_level": 2, **fields}

    blocks = [row(1, f"第{i}章 内容{i}") for i in range(1, 4)]  # contents page
    blocks += [row(2, "第一章 基础"), row(3, "§1 引言"), row(3, "§2 页眉", type="header"),
               row(4, "§2 正文提到", text_level=0), row(5, "第二章 进阶"), row(6, "§1 引言"),
               row(7, "§2 不可检索"), row(8, "第三章 应用"), row(9, "§1 展开"),
               row(10, "第一章"), row(10, "§3 目录……99")]
    assert [(r.locator, r.title) for r in derive_indexed_outline(blocks, set(range(10)) - {6})] == [
        (2, "第一章 基础"), (3, "§1 引言"), (5, "第二章 进阶"), (6, "§1 引言"),
        (8, "第三章 应用"), (9, "§1 展开")]
    assert not derive_indexed_outline(blocks, {0, 1, 2})


@pytest.mark.parametrize(
    "change",
    [
        {"source_digest": "b" * 64},
        {"source_schema_version": True},
        {"source_schema_version": 0},
        {"page_count": True},
        {"page_count": 3},
        {"page_index": True},
        {"page_index": "1"},
        {"page_index": 0},
        {"page_index": 2},
        {"parser_signature": "../outside"},
        {"document_key": "../book.pdf"},
        {"document_key": "C:/book.pdf"},
        {"page_status": "printed"},
    ],
)
def test_invalid_catalog_never_attaches_text_to_a_guessed_page(indexed, change):
    rows = deepcopy(indexed.rows)
    rows[1].update(change)
    write(indexed.catalog, {"schema_version": 1, "pages": rows})
    assert subject.cached_pdf_pages(indexed.source, page_count=2) is None


@pytest.mark.parametrize(
    "change",
    [
        {"source_hash": "c" * 16},
        {"signature": "d" * 16},
        {"created_at": ""},
        {"source_digest": "e" * 64},
    ],
)
def test_wrong_or_incomplete_cache_is_not_reused(indexed, change):
    value = json.loads(indexed.manifest.read_bytes())
    value.update(change)
    write(indexed.manifest, value)
    assert subject.cached_pdf_pages(indexed.source, page_count=2) is None


def test_same_filename_changed_bytes_and_revoked_access_are_rejected(indexed, monkeypatch):
    from deeptutor.multi_user import knowledge_access

    indexed.raw.write_bytes(b"changed original")
    assert subject.cached_pdf_pages(indexed.source, page_count=2) is None
    indexed.raw.write_bytes(indexed.source.read_bytes())

    def revoked(*args, **kwargs):
        raise HTTPException(status_code=403)

    monkeypatch.setattr(knowledge_access, "resolve_kb", revoked)
    assert subject.cached_pdf_pages(indexed.source, page_count=2) is None


def test_explicit_empty_workspace_selection_does_not_search_other_accounts(indexed, monkeypatch):
    from deeptutor.multi_user import knowledge_access

    monkeypatch.setattr(knowledge_access, "list_visible_knowledge_bases", lambda: [])

    def forbidden(*args, **kwargs):
        pytest.fail("No resource may be resolved when the selection is empty")

    monkeypatch.setattr(knowledge_access, "resolve_kb", forbidden)
    assert subject.cached_pdf_pages(indexed.source, page_count=2) is None


@pytest.mark.parametrize(
    "block",
    [
        {"page_idx": True, "text": "bad"},
        {"page_idx": -1, "text": "bad"},
        {"page_idx": 2, "text": "bad"},
        {"page_idx": "1", "text": "bad"},
        {"page_idx": 0, "page_index": 1, "text": "bad"},
    ],
)
def test_ambiguous_parser_page_convention_falls_back(indexed, block):
    write(indexed.content, [block])
    assert subject.cached_pdf_pages(indexed.source, page_count=2) is None


def test_unlocated_fragment_never_fills_a_missing_page(indexed):
    write(
        indexed.content,
        [{"text": "unlocated formula"}, {"page_idx": 1, "text": "located second page"}],
    )
    assert subject.cached_pdf_pages(indexed.source, page_count=2).pages == (
        "",
        "located second page",
    )


def test_page_lists_tables_and_footnotes_match_index_without_page_furniture(indexed):
    write(indexed.content, [
        {"page_idx": 0, "type": "header", "text": "Running header"},
        {"page_idx": 0, "type": "list", "list_items": ["[1] First", ["[2] Second"]]},
        {"page_idx": 0, "type": "table", "table_body": "x²", "table_footnote": ["sample footnote"]},
        {"page_idx": 0, "type": "page_number", "text": "7"},
        {"page_idx": 1, "type": "footer", "text": "Footer"},
    ])
    assert subject.cached_pdf_pages(indexed.source, page_count=2).pages == (
        "[1] First\n[2] Second\n\nx²\nsample footnote", ""
    )


def test_changed_bytes_of_verified_cache_are_never_read(indexed):
    stamp = json.loads(indexed.manifest.read_bytes())
    stamp.update(source_digest=indexed.digest, content_list_sha256=hashlib.sha256(indexed.content.read_bytes()).hexdigest())
    write(indexed.manifest, stamp)
    assert subject.cached_pdf_pages(indexed.source, page_count=2)
    write(indexed.content, [{"page_idx": 0, "text": "Moved from another page"}])
    assert subject.cached_pdf_pages(indexed.source, page_count=2) is None


def test_empty_located_image_block_preserves_indexed_paragraph_separators(indexed):
    write(
        indexed.content,
        [
            {"page_idx": 0, "text": "Before"},
            {"page_idx": 0, "type": "image"},
            {"page_idx": 0, "text": "After"},
        ],
    )
    assert subject.cached_pdf_pages(indexed.source, page_count=2).pages == (
        "Before\n\n\n\nAfter",
        "",
    )


def test_catalog_unsearchable_status_is_authoritative(indexed):
    rows = deepcopy(indexed.rows)
    rows[0]["page_status"] = "needs_ocr"
    write(indexed.catalog, {"schema_version": 1, "pages": rows})
    assert subject.cached_pdf_pages(indexed.source, page_count=2).pages[0] == ""


def test_multiple_different_snapshots_fail_closed(indexed, monkeypatch):
    from deeptutor.multi_user import knowledge_access

    monkeypatch.setattr(
        knowledge_access, "list_visible_knowledge_bases", lambda: [{"id": "a"}, {"id": "b"}]
    )
    monkeypatch.setattr(
        subject,
        "_from_resource",
        lambda r, ref, digest, count: [
            subject.CachedPages((ref, "page"), digest, "a" * 16, ref, "book.pdf")
        ],
    )
    assert subject.cached_pdf_pages(indexed.source, page_count=2) is None


def test_malformed_or_oversized_cache_is_not_an_ingestion_failure(indexed, monkeypatch):
    indexed.content.write_text("{bad JSON", encoding="utf8")
    assert subject.cached_pdf_pages(indexed.source, page_count=2) is None
    write(indexed.content, [{"page_idx": 0, "text": "x" * 50}])
    monkeypatch.setattr(subject, "MAX_BLOCKS_BYTES", 20)
    assert subject.cached_pdf_pages(indexed.source, page_count=2) is None


def test_pdf_ingestion_preserves_native_text_and_fills_only_blank_pages(tmp_path, monkeypatch):
    from deeptutor.reading import extract

    source = tmp_path / "mixed.pdf"
    with PdfFixture() as pdf:
        pdf.add_page().text((72, 72), "Native text must remain unchanged.")
        pdf.add_page()
        pdf.save(source)
    result = subject.CachedPages(
        ("Wrong OCR of native page", "OCR of scanned second page $x^2$"),
        "a" * 64,
        "b" * 16,
        "kb",
        "book.pdf",
    )
    monkeypatch.setattr(subject, "cached_pdf_pages", lambda path, page_count: result)
    monkeypatch.setattr(extract, "_pdf_pages_with_image_markers", lambda units, source: (units, ()))
    actual = extract.extract_material(source)
    assert actual.units == (
        "Native text must remain unchanged.\n",
        "OCR of scanned second page $x^2$",
    )
    assert (
        actual.unit == "page"
        and actual.render_mode == "pdf"
        and actual.extractor == "pdfbackend+indexed_ocr"
    )


def test_fully_textual_pdf_never_looks_up_other_sources(tmp_path, monkeypatch):
    from deeptutor.reading import extract

    source = tmp_path / "native.pdf"
    with PdfFixture() as pdf:
        pdf.add_page().text((72, 72), "Native text only.")
        pdf.save(source)

    def forbidden(*args, **kwargs):
        pytest.fail("Native PDF must not need a KB/cache lookup")

    monkeypatch.setattr(subject, "cached_pdf_pages", forbidden)
    monkeypatch.setattr(extract, "_pdf_pages_with_image_markers", lambda units, source: (units, ()))
    assert extract.extract_material(source).extractor == "pdfbackend"


@pytest.mark.parametrize("with_headings", [True, False])
def test_existing_ocr_book_restores_once_without_replacing_reading_data(tmp_path, monkeypatch, with_headings):
    from deeptutor.reading import ReadingStore
    from deeptutor.reading.models import OutlineEntry

    source = tmp_path / "scan.pdf"
    with PdfFixture() as pdf:
        pdf.add_page()
        pdf.save(source)
    headings = (OutlineEntry(1, "Chapter 1"),) if with_headings else ()
    snapshot = subject.CachedPages(("A verified page.",), "a" * 64, "b" * 16, "kb", "scan.pdf", headings)
    reads = []
    def read_snapshot(path, *, page_count):
        reads.append(path)
        return snapshot

    monkeypatch.setattr(subject, "cached_pdf_pages", read_snapshot)
    store = ReadingStore(root=tmp_path / "store")
    manifest = store.ingest(source)
    assert store.outline(manifest.material_id) == list(headings)
    assert len(reads) == 1
    folder = store.root / manifest.material_id
    write(folder / "outline.json", [])
    protected = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file() and p.name != "outline.json"}
    for _ in range(2):
        assert store.outline(manifest.material_id) == list(headings)
    assert len(reads) == 2
    assert all(p.read_bytes() == before for p, before in protected.items())
