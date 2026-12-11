"""Numbered lookup must obey the same selected-document scope as retrieval."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from deeptutor.services.parsing.cache import source_hash_from_path, write_manifest
from deeptutor.services.rag.pipelines.native import exercise_lookup as exact
from deeptutor.services.rag.pipelines.native.pipeline import LlamaIndexPipeline
from deeptutor.services.rag.source_pages import build_pdf_documents, persist_page_catalog
from tests._pdf_fixtures import PdfFixture


@pytest.fixture
def books(tmp_path, monkeypatch):
    kb = tmp_path / "knowledge_bases" / "kb"
    raw = kb / "raw"
    raw.mkdir(parents=True)
    cache = tmp_path / "parse_cache"
    storage = kb / "index"
    storage.mkdir()
    documents = []
    for name in ["wanted.pdf", "other.pdf"]:
        source = raw / name
        with PdfFixture(subject=name) as pdf:
            for _ in range(7):
                pdf.add_page()
            pdf.save(source)
        blocks = [
            {"type": "text", "text": "第二章 概率", "original_page": 1},
            {"type": "text", "text": "习题", "original_page": 1},
            {"type": "text", "text": f"2-13 {name} 独立的题干", "original_page": 7},
        ]
        digest = source_hash_from_path(source)
        folder = cache / digest[:2] / digest / "fixture"
        folder.mkdir(parents=True)
        (folder / "full_content_list.json").write_text(json.dumps(blocks), encoding="utf8")
        write_manifest(folder, {"source_hash": digest, "signature": "fixture"})
        documents.extend(build_pdf_documents(source, SimpleNamespace(
            blocks=blocks, parser_signature="fixture", engine="fixture", markdown=""
        ), kb))
    persist_page_catalog(documents, storage)
    (storage / "docstore.json").write_text("{}", encoding="utf8")
    observed = []
    parse_for = exact._parse_for
    def parsed(source, cache_root, **kwargs):
        observed.append(source.name)
        return parse_for(source, cache, **kwargs)
    monkeypatch.setattr(exact, "_parse_for", parsed)
    monkeypatch.setattr(LlamaIndexPipeline, "_configure_settings", lambda _: None)
    monkeypatch.setattr(LlamaIndexPipeline, "_current_signature", lambda _: None)
    monkeypatch.setattr(
        "deeptutor.services.rag.pipelines.native.pipeline.resolve_storage_dir_for_read",
        lambda *_: storage,
    )
    def no_text_layer(*a):
        raise AssertionError("No other source may be opened")
    monkeypatch.setattr(exact, "_text_layer_exercises", no_text_layer)
    return kb, observed


@pytest.mark.asyncio
async def test_actual_pipeline_numbered_lookup_obeys_selected_book(books):
    kb, opened = books
    pipeline = LlamaIndexPipeline(str(kb.parent))
    result = await pipeline.search("习题2-13", "kb", document_keys=["wanted.pdf"])
    assert result["retrieval_method"] == "exercise_exact"
    assert {Path(row["source"]).name for row in result["sources"]} == {"wanted.pdf"}
    assert opened == ["wanted.pdf"]
    assert "other.pdf" not in result["content"]


@pytest.mark.parametrize("selected", [[], ["missing.pdf"], ["../outside.pdf"], ["/absolute.pdf"]])
def test_empty_missing_or_unsafe_scope_reads_no_sources(books, selected):
    kb, opened = books
    assert exact.lookup_exercises("习题2-13", kb, kb / "cache", document_keys=selected) is None
    assert opened == []


def test_unscoped_exact_lookup_retains_existing_multibook_behavior(books):
    kb, opened = books
    result = exact.lookup_exercises("习题2-13", kb, kb / "cache")
    assert {Path(row["source"]).name for row in result["sources"]} == {"wanted.pdf", "other.pdf"}
    assert sorted(opened) == ["other.pdf", "wanted.pdf"]


@pytest.mark.asyncio
@pytest.mark.parametrize("documents", [None, ["wanted.pdf"]])
async def test_exact_exercise_respects_physical_pages(books, documents, monkeypatch):
    kb, _ = books
    pipeline = LlamaIndexPipeline(str(kb.parent))
    monkeypatch.setattr(
        "deeptutor.services.rag.pipelines.native.pipeline.storage.retrieve_nodes", lambda *a, **kw: []
    )
    included = await pipeline.search("习题2-13", "kb", document_keys=documents, scope="section", page_from=6, page_to=7)
    assert included["retrieval_method"] == "exercise_exact"
    assert {str(row["page"]) for row in included["sources"]} == {"7"}
    excluded = await pipeline.search("习题2-13", "kb", document_keys=documents, scope="section", page_from=1, page_to=6)
    assert excluded.get("sources", []) == []
    assert "独立的题干" not in excluded.get("content", "")


@pytest.mark.asyncio
async def test_scoped_result_and_click_target_both_use_verified_physical_pages(books, monkeypatch):
    kb, _ = books
    pipeline = LlamaIndexPipeline(str(kb.parent))

    def retrieve(*args, **kwargs):
        assert kwargs["page_window"] == (6, 7)
        hits = []
        for index in (5, 1, None):
            meta = {"document_key": "wanted.pdf", "source_digest": "a" * 64,
                    "page_status": "searchable", "source_schema_version": 1,
                    "page_index": index, "page_label": "7"}
            node = SimpleNamespace(metadata=meta, text="verified text", node_id=str(index))
            hits.append(SimpleNamespace(node=node, score=0.9))
        return hits

    monkeypatch.setattr("deeptutor.services.rag.pipelines.native.pipeline.storage.retrieve_nodes", retrieve)
    result = await pipeline.search("查概念", "kb", page_from="6", page_to="7")
    assert [row["page"] for row in result["sources"]] == [6]
    assert result["sources"][0]["physical_page"] == 6
    assert result["sources"][0]["page_label"] == "7"
    assert "PDF physical page (1-based): 6" in result["content"]


@pytest.mark.asyncio
@pytest.mark.parametrize("lo, hi", [(None, None), (4, 2), (0, 3), (True, 1), (1, "unknown")])
async def test_invalid_page_bounds_do_not_start_retrieval(tmp_path, lo, hi):
    result = await LlamaIndexPipeline(str(tmp_path)).search("概念", "kb", scope="section", page_from=lo, page_to=hi)
    assert result["error_type"] == "invalid_page_scope" and result["sources"] == []
