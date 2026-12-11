"""Native publication, immutable local PageIndex reads and factory dispatch."""

import asyncio
import json

import pytest

from deeptutor.services.rag.factory import get_pipeline, normalize_provider_name
from deeptutor.services.rag.pipelines.pageindex.pipeline import PageIndexPipeline


def test_native_publish_and_historical_read(tmp_path, monkeypatch):
    from deeptutor.services.rag.pipelines.pageindex import storage

    kb = tmp_path / "knowledge_bases" / "kb"
    (kb / "raw").mkdir(parents=True)
    raw = kb / "raw" / "lesson.md"
    raw.write_text(
        "# Course\nThe chemical potential is a partial molar free energy.", encoding="utf8"
    )
    from deeptutor.knowledge.manager import KnowledgeBaseManager
    from deeptutor.multi_user import knowledge_access

    manager = KnowledgeBaseManager(base_dir=kb.parent)
    manager.register_knowledge_base(kb.name)
    monkeypatch.setattr(knowledge_access, "current_kb_manager", lambda: manager)
    monkeypatch.setattr(knowledge_access, "current_kb_base_dir", lambda: kb.parent)
    pipeline = PageIndexPipeline(kb.parent)
    assert asyncio.run(pipeline.initialize(kb.name, [raw]))
    receipt = json.loads((kb / "doc-ir-index.json").read_text())
    assert receipt["ready"] and len(receipt["documents"]) == 1
    bad = kb / "raw" / "malformed.binary"
    bad.write_bytes(b"test")
    assert not asyncio.run(pipeline.add_documents(kb.name, [bad]))
    assert json.loads((kb / "doc-ir-index.json").read_text()) == receipt
    old = kb.parent / "archived" / "version-1"
    old.mkdir(parents=True)
    storage.write_meta(old, provider="pageindex-oss")
    storage.write_manifest(
        old, {"provider": "pageindex-oss", "docs": {"archive.pdf": {"doc_id": "p-1"}}}
    )
    manifest = (old / "pageindex_docs.json").read_bytes()
    assert pipeline.document_map("archived") == {"archive.pdf": "p-1"}
    added = old.parent / "raw" / "added.md"
    added.parent.mkdir()
    added.write_text("A new chapter on geometry.", encoding="utf8")
    with pytest.raises(ValueError, match="Rebuild with all source files"):
        asyncio.run(pipeline.add_documents("archived", [str(added)]))
    assert not (old.parent / "doc-ir-index.json").exists()
    assert (old / "pageindex_docs.json").read_bytes() == manifest


def test_factory_dispatches_by_provider(tmp_path, monkeypatch) -> None:
    # Constructing a real NativeRagPipeline resolves the active embedding model
    # from the catalog; CI has none, so stub the settings hook (the same way the
    # native pipeline tests do) — this test only asserts factory routing.
    from deeptutor.services.rag.pipelines.native.pipeline import NativeRagPipeline

    monkeypatch.setattr(NativeRagPipeline, "_configure_settings", lambda self: None)

    # Retired cloud 'pageindex' falls back smoothly to llamaindex.
    assert (
        type(get_pipeline("pageindex", kb_base_dir=str(tmp_path))).__name__ == "NativeRagPipeline"
    )
    oss = get_pipeline("pageindex-oss", kb_base_dir=str(tmp_path))
    assert type(oss).__name__ == "PageIndexPipeline"
    assert oss.provider == "pageindex-oss"
    assert (
        type(get_pipeline("llamaindex", kb_base_dir=str(tmp_path))).__name__ == "NativeRagPipeline"
    )
    # Legacy / unknown providers fall back to the default engine.
    assert (
        type(get_pipeline("raganything", kb_base_dir=str(tmp_path))).__name__
        == "NativeRagPipeline"
    )
    assert normalize_provider_name("raganything") == "llamaindex"


def test_ragservice_resolves_provider_from_metadata(tmp_path) -> None:
    from deeptutor.services.rag.service import RAGService

    kb = tmp_path / "kbx"
    kb.mkdir()
    (kb / "metadata.json").write_text(json.dumps({"rag_provider": "pageindex-oss"}), encoding="utf-8")

    svc = RAGService(kb_base_dir=str(tmp_path))
    assert svc._resolve_provider("kbx") == "pageindex-oss"
    # Unknown KB → default.
    assert svc._resolve_provider("nope") == "llamaindex"
    # Explicit override wins over metadata.
    svc_override = RAGService(kb_base_dir=str(tmp_path), provider="llamaindex")
    assert svc_override._resolve_provider("kbx") == "llamaindex"


def test_ragservice_guard_prevents_pageindex_pipeline(tmp_path, monkeypatch) -> None:
    from deeptutor.services.rag.service import RAGService

    service = RAGService(kb_base_dir=str(tmp_path), provider="pageindex-oss")
    monkeypatch.setattr(
        service,
        "_get_pipeline",
        lambda *_args, **_kwargs: pytest.fail("PageIndex reached a traditional RAG pipeline"),
    )

    result = asyncio.run(service.search(query="ground this", kb_name="page-kb"))

    assert result["error_type"] == "reasoning_as_retrieval_required"
