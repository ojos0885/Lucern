from copy import deepcopy
from types import SimpleNamespace

import pytest

from deeptutor.services.rag.pipelines.native.pipeline import LlamaIndexPipeline
from deeptutor.services.rag.pipelines.native.source_context import (
    format_source_context,
    physical_page,
    visual_asset_matches,
)


def visual():
    meta = {
        "file_name": "book.pdf",
        "file_path": "D:/kb/raw/chapter/book.pdf",
        "content_type": "source_visual",
        "visual_asset_id": "a" * 64,
        "source_document_id": "b" * 64,
        "page": 75,
        "source_locator": "blocks.json#/1359",
    }
    record = {
        "asset_id": "a" * 64,
        "source_document_id": "b" * 64,
        "source_path": "chapter/book.pdf",
        "page_index": 74,
        "page_number": 75,
        "source_locator": "blocks.json#/1359",
    }
    return meta, record


def test_verified_visual_reaches_header_sources_and_learning_reference():
    meta, record = visual()
    raw = "Original image caption and surrounding source context. " * 8
    node = SimpleNamespace(
        node=SimpleNamespace(text=raw, metadata=meta, node_id="image-1"), score=0.5
    )
    before = deepcopy((meta, record, node.node.text))
    result = LlamaIndexPipeline._nodes_to_result(
        None, "explain", [node], visual_records={record["asset_id"]: record}
    )
    source = result["sources"][0]
    assert "PDF physical page (1-based): 75" in result["content"]
    assert source["page"] == source["physical_page"] == 75 and source["page_index"] == 74
    assert source["evidence_text"] == raw and source["content"] == raw[:200]
    assert source["document_key"] == "chapter/book.pdf" and source["source_digest"] == "b" * 64
    assert source["source_schema_version"] == 1
    assert source["source_locator_status"] == "verified_visual_manifest"
    assert (meta, record, node.node.text) == before


@pytest.mark.parametrize(
    "side,change",
    [
        ("meta", {"page": "75"}),
        ("meta", {"page": True}),
        ("meta", {"page": 74}),
        ("meta", {"page_index": True}),
        ("meta", {"page_index": 75}),
        ("meta", {"page_count": 74}),
        ("meta", {"page_count": "100"}),
        ("meta", {"file_name": "other.pdf"}),
        ("meta", {"file_path": "D:/kb/raw/other/book.pdf"}),
        ("meta", {"source_document_id": "c" * 64}),
        ("meta", {"visual_asset_id": "invalid"}),
        ("meta", {"source_locator": "blocks.json#/1"}),
        ("meta", {"document_key": "other/book.pdf"}),
        ("record", {"page_index": None}),
        ("record", {"page_index": True}),
        ("record", {"page_number": 74}),
        ("record", {"page_number": "75"}),
        ("record", {"source_path": "../book.pdf"}),
        ("record", {"source_path": "chapter/book.epub"}),
        ("record", {"source_document_id": "c" * 64}),
        ("record", {"asset_id": "d" * 64}),
    ],
)
def test_conflicting_or_ambiguous_visual_page_is_unknown(side, change):
    meta, record = visual()
    (meta if side == "meta" else record).update(change)
    assert physical_page(meta, visual_record=record) is None
    assert "PDF physical page (1-based): unknown" in format_source_context(
        "text", meta, position=1, visual_record=record
    )


def test_legacy_visual_without_manifest_keeps_text_but_no_claimed_page():
    meta, _ = visual()
    node = SimpleNamespace(
        node=SimpleNamespace(text="Original", metadata=meta, node_id="image-1"), score=0.5
    )
    result = LlamaIndexPipeline._nodes_to_result(None, "q", [node])
    assert "PDF physical page (1-based): unknown" in result["content"]
    assert result["sources"][0]["page"] == ""
    assert result["sources"][0]["physical_page"] is None
    assert result["sources"][0]["evidence_text"] == "Original"
    assert "document_key" not in result["sources"][0]


def test_same_named_books_and_different_images_have_distinct_evidence_ids():
    meta, record = visual()
    first = format_source_context("same", meta, position=1, visual_record=record)
    second = format_source_context(
        "same",
        {**meta, "source_document_id": "c" * 64},
        position=1,
        visual_record={**record, "source_document_id": "c" * 64},
    )
    assert first != second


def test_long_visual_record_reports_raw_evidence_truncation():
    meta, record = visual()
    node = SimpleNamespace(
        node=SimpleNamespace(text="x" * 6100, metadata=meta, node_id="image-1"), score=0.5
    )
    source = LlamaIndexPipeline._nodes_to_result(
        None, "q", [node], visual_records={record["asset_id"]: record}
    )["sources"][0]
    assert len(source["evidence_text"]) == 6000
    assert source["evidence_text_truncated"] and source["evidence_text_characters"] == 6100


@pytest.mark.asyncio
async def test_actual_search_reads_only_selected_kb_manifest_off_event_loop(tmp_path, monkeypatch):
    import logging
    import threading

    import deeptutor.services.rag.pipelines.native.pipeline as module

    kb = tmp_path / "selected"
    kb.mkdir()
    (kb / "docstore.json").write_text("{}")
    meta, record = visual()
    node = SimpleNamespace(
        node=SimpleNamespace(text="Original context", metadata=meta, node_id="image-1"), score=0.5
    )
    pipeline = object.__new__(LlamaIndexPipeline)
    pipeline.kb_base_dir = str(tmp_path)
    pipeline.logger = logging.getLogger(__name__)
    monkeypatch.setattr(pipeline, "_configure_settings", lambda: None)
    monkeypatch.setattr(pipeline, "_current_signature", lambda: None)
    monkeypatch.setattr(pipeline, "_embedding_mismatch_warning", lambda _: "")
    monkeypatch.setattr(module, "resolve_storage_dir_for_read", lambda *args: kb)
    monkeypatch.setattr(module.storage, "retrieve_nodes", lambda *args, **kwargs: [node])
    main_thread = threading.get_ident()
    seen = []

    class Store:
        def __init__(self, directory):
            assert directory == kb

        def records(self):
            assert threading.get_ident() != main_thread
            seen.append(True)
            return {record["asset_id"]: record}

    monkeypatch.setattr(module, "VisualAssetStore", Store)
    result = await pipeline.search("explain image", "selected")
    assert seen == [True] and result["sources"][0]["page"] == 75
    assert "PDF physical page (1-based): 75" in result["content"]


@pytest.mark.parametrize(
    "change",
    [
        {"source_locator_status": "unverified"},
        {"source_document_id": "c" * 64},
        {"document_key": "another/book.pdf"},
        {"page_index": 99},
        {"source_locator": "blocks.json#/999"},
    ],
)
def test_model_image_is_not_bound_to_conflicting_source(tmp_path, monkeypatch, change):
    from deeptutor.multi_user import knowledge_access
    from deeptutor.services.rag import source_visuals, visual_assets
    from deeptutor.tools.builtin import _rag_visual_model_message

    _, record = visual()
    record["mime_type"] = "image/png"
    source = {
        "visual_asset_id": record["asset_id"],
        "source_document_id": record["source_document_id"],
        "document_key": record["source_path"],
        "page_index": record["page_index"],
        "source_locator": record["source_locator"],
        "source_locator_status": "verified_visual_manifest",
    }
    monkeypatch.setattr(
        knowledge_access, "resolve_for_rag", lambda _: SimpleNamespace(base_dir=tmp_path, name="kb")
    )
    monkeypatch.setattr(visual_assets.VisualAssetStore, "read", lambda self, _: (record, b"pixels"))
    monkeypatch.setattr(source_visuals, "source_state", lambda *_: "current")
    assert _rag_visual_model_message("kb", [source]) is not None
    assert _rag_visual_model_message("kb", [{**source, **change}]) is None


@pytest.mark.parametrize("suffix", ["pdf", "epub"])
def test_asset_provenance_does_not_imply_pdf_page(suffix):
    meta, record = visual()
    key = f"chapter/book.{suffix}"
    meta.update(
        file_name=f"book.{suffix}",
        file_path=f"D:/kb/raw/{key}",
        page=None,
        source_locator="markdown:40",
    )
    record.update(source_path=key, page_index=None, page_number=None, source_locator="markdown:40")
    assert visual_asset_matches(meta, record)
    assert physical_page(meta, visual_record=record) is None
    for field, value in [
        ("source_document_id", "c" * 64),
        ("visual_asset_id", "d" * 64),
        ("source_locator", "markdown:41"),
        ("file_path", f"D:/kb/raw/other/book.{suffix}"),
        ("document_key", "other.epub"),
        ("source_digest", "c" * 64),
    ]:
        assert not visual_asset_matches({**meta, field: value}, record)
    for key in [
        "../book.epub",
        "/book.epub",
        "C:/book.epub",
        "chapter//book.epub",
        "chapter/./book.epub",
    ]:
        assert not visual_asset_matches(meta, {**record, "source_path": key})
    assert not visual_asset_matches(meta, None)


@pytest.mark.parametrize(
    "change",
    [
        {"source_locator_status": "unverified"},
        {"source_document_id": "c" * 64},
        {"visual_source_path": "another/book.epub"},
        {"source_locator": "markdown:999"},
    ],
)
def test_unpaginated_model_image_rechecks_manifest(tmp_path, monkeypatch, change):
    from deeptutor.multi_user import knowledge_access
    from deeptutor.services.rag import source_visuals, visual_assets
    from deeptutor.tools.builtin import _rag_visual_model_message

    meta, record = visual()
    meta.update(
        file_name="book.epub",
        file_path="D:/kb/raw/chapter/book.epub",
        page=None,
        source_locator="markdown:40",
    )
    record.update(
        source_path="chapter/book.epub",
        page_index=None,
        page_number=None,
        source_locator="markdown:40",
        mime_type="image/png",
    )
    node = SimpleNamespace(
        node=SimpleNamespace(text="caption", metadata=meta, node_id="image"), score=0.5
    )
    source = LlamaIndexPipeline._nodes_to_result(
        None, "q", [node], visual_records={record["asset_id"]: record}
    )["sources"][0]
    assert source["source_locator_status"] == "verified_visual_asset"
    monkeypatch.setattr(
        knowledge_access, "resolve_for_rag", lambda _: SimpleNamespace(base_dir=tmp_path, name="kb")
    )
    monkeypatch.setattr(visual_assets.VisualAssetStore, "read", lambda self, _: (record, b"pixels"))
    monkeypatch.setattr(source_visuals, "source_state", lambda *_: "current")
    assert _rag_visual_model_message("kb", [source]) is not None
    assert _rag_visual_model_message("kb", [{**source, **change}]) is None
