from __future__ import annotations

import json
from pathlib import Path

import pytest

from deeptutor.services.rag.index_versioning import EmbeddingSignature


def _signature() -> EmbeddingSignature:
    return EmbeddingSignature(
        binding="openai",
        model="embed-a",
        dimension=1024,
        base_url="https://example.test/v1",
        api_version="",
    )


@pytest.mark.asyncio
async def test_reindex_receipt_excludes_a_file_skipped_by_parsing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.rag.pipelines.native import pipeline as pipeline_module
    from deeptutor.services.rag.pipelines.native import storage as storage_module
    from deeptutor.services.rag.pipelines.native.pipeline import NativeRagPipeline

    raw_dir = tmp_path / "kb" / "raw"
    raw_dir.mkdir(parents=True)
    indexed = raw_dir / "indexed.txt"
    skipped = raw_dir / "skipped.txt"
    indexed.write_text("indexed content", encoding="utf-8")
    skipped.write_text("   ", encoding="utf-8")

    def create_index(documents, storage_dir: Path, *, show_progress: bool) -> None:
        assert len(documents) == 1
        storage_dir.mkdir(parents=True, exist_ok=True)
        (storage_dir / "docstore.json").write_text("{}", encoding="utf-8")
        (storage_dir / "index_store.json").write_text("{}", encoding="utf-8")

    async def verify_embedding(_self) -> None:
        return None

    monkeypatch.setattr(NativeRagPipeline, "_configure_settings", lambda _self: None)
    monkeypatch.setattr(NativeRagPipeline, "_verify_embedding_connectivity", verify_embedding)
    monkeypatch.setattr(pipeline_module, "set_progress_callback", lambda _callback: None)
    monkeypatch.setattr(storage_module, "create_index", create_index)
    monkeypatch.setattr(storage_module, "verify_persisted_index", lambda path: None)
    pipeline = NativeRagPipeline(kb_base_dir=str(tmp_path), signature_provider=_signature)
    receipts: list[list[str]] = []

    assert await pipeline.initialize(
        "kb", [str(indexed), str(skipped)], indexed_file_callback=receipts.append
    )

    assert receipts == [[str(indexed)]]


@pytest.mark.asyncio
async def test_incremental_add_migrates_matching_legacy_index_to_flat_version(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.services.rag.pipelines.native import storage as storage_module
    from deeptutor.services.rag.pipelines.native.pipeline import NativeRagPipeline

    sig = _signature()
    kb_dir = tmp_path / "kb"
    raw_file = kb_dir / "raw" / "new.txt"
    raw_file.parent.mkdir(parents=True)
    raw_file.write_text("new content", encoding="utf-8")

    legacy_version_dir = kb_dir / "index_versions" / sig.hash()
    legacy_storage_dir = legacy_version_dir / "llamaindex_storage"
    legacy_storage_dir.mkdir(parents=True)
    (legacy_storage_dir / "docstore.json").write_text("{}", encoding="utf-8")
    (legacy_version_dir / "meta.json").write_text(
        json.dumps({"signature": sig.hash(), "version": sig.hash()}),
        encoding="utf-8",
    )

    captured: dict[str, str] = {}

    class _FakeStorageContext:
        def persist(self, persist_dir: str) -> None:
            captured["persist_dir"] = persist_dir
            target = Path(persist_dir)
            target.mkdir(parents=True, exist_ok=True)
            (target / "docstore.json").write_text("{}", encoding="utf-8")

    class _FakeIndex:
        def __init__(self) -> None:
            self.storage_context = _FakeStorageContext()
            self.inserted = []

        def insert(self, document) -> None:
            self.inserted.append(document)

    def _fake_load_index(storage_dir) -> _FakeIndex:
        captured["load_dir"] = str(storage_dir)
        return _FakeIndex()

    async def _verify_embedding_connectivity(self) -> None:
        return None

    monkeypatch.setattr(
        NativeRagPipeline,
        "_configure_settings",
        lambda self: None,
    )
    monkeypatch.setattr(
        NativeRagPipeline,
        "_verify_embedding_connectivity",
        _verify_embedding_connectivity,
    )
    monkeypatch.setattr(storage_module, "load_index", _fake_load_index)
    monkeypatch.setattr(storage_module, "verify_persisted_index", lambda path: None)

    pipeline = NativeRagPipeline(
        kb_base_dir=str(tmp_path),
        signature_provider=lambda: sig,
    )

    assert await pipeline.add_documents("kb", [str(raw_file)]) is True

    flat_storage_dir = kb_dir / "version-1"
    assert captured["load_dir"] == str(legacy_storage_dir)
    assert captured["persist_dir"] == str(flat_storage_dir)
    assert (flat_storage_dir / "docstore.json").exists()
    assert json.loads((flat_storage_dir / "meta.json").read_text())["signature"] == sig.hash()


def test_hybrid_retriever_uses_official_query_fusion_when_bm25_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.rag.pipelines.native import retrievers as retriever_module
    from deeptutor.services.rag.pipelines.native.config import RetrievalConfig

    captured: dict[str, object] = {}

    class _FakeVectorRetriever:
        def __init__(self, top_k: int) -> None:
            self.top_k = top_k

    class _FakeIndex:
        def as_retriever(self, similarity_top_k: int):
            captured["vector_top_k"] = similarity_top_k
            return _FakeVectorRetriever(similarity_top_k)

    class _FakeBM25:
        @classmethod
        def from_defaults(cls, index, similarity_top_k: int):
            captured["bm25_top_k"] = similarity_top_k
            return cls()

    class _FakeFusion:
        def __init__(self, retrievers, **kwargs):
            captured["retrievers"] = retrievers
            captured["kwargs"] = kwargs

    monkeypatch.setattr(
        retriever_module,
        "build_bm25_retriever",
        lambda index, storage_dir, top_k: _FakeBM25.from_defaults(index, top_k),
    )
    monkeypatch.setattr(retriever_module, "QueryFusionRetriever", _FakeFusion)

    retriever = retriever_module.build_retriever(
        _FakeIndex(),
        tmp_path,
        top_k=4,
        config=RetrievalConfig(profile="hybrid"),
    )

    assert isinstance(retriever, _FakeFusion)
    assert captured["vector_top_k"] == 8
    assert captured["bm25_top_k"] == 8
    assert captured["kwargs"]["similarity_top_k"] == 4
    assert captured["kwargs"]["num_queries"] == 1


def test_hybrid_retriever_falls_back_to_vector_when_bm25_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.rag.pipelines.native import retrievers as retriever_module
    from deeptutor.services.rag.pipelines.native.config import RetrievalConfig

    calls: list[int] = []

    class _FakeIndex:
        def as_retriever(self, similarity_top_k: int):
            calls.append(similarity_top_k)
            return {"top_k": similarity_top_k}

    monkeypatch.setattr(retriever_module, "_import_bm25_retriever", lambda: None)

    retriever = retriever_module.build_retriever(
        _FakeIndex(),
        tmp_path,
        top_k=4,
        config=RetrievalConfig(profile="hybrid"),
    )

    assert retriever == {"top_k": 4}
    assert calls == [4]


def test_bm25_retriever_overrides_persisted_top_k(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from deeptutor.services.rag.chunk_types import TextNode

    from deeptutor.services.rag.pipelines.native import retrievers as retriever_module
    from deeptutor.services.rag.pipelines.native.retrievers import clear_lexical_cache

    nodes = {str(i): TextNode(id_=str(i), text=f"概率分布 sample {i}") for i in range(10)}
    index = SimpleNamespace(docstore=SimpleNamespace(docs=nodes))
    (tmp_path / "docstore.json").write_text("frozen source nodes", encoding="utf8")
    first = retriever_module.build_bm25_retriever(index, tmp_path, top_k=9)
    clear_lexical_cache()
    second = retriever_module.build_bm25_retriever(index, tmp_path, top_k=6)
    assert first.similarity_top_k == 9
    assert second.similarity_top_k == 6
    assert len(second.retrieve("概率分布")) == 6


def test_bm25_persistence_retains_legacy_sidecar_on_rebuild_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.rag.pipelines.native import retrievers as retriever_module

    persist_dir = tmp_path / retriever_module.BM25_PERSIST_DIRNAME
    persist_dir.mkdir()
    original = persist_dir / "old.json"
    original.write_text("retained", encoding="utf-8")

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic build failure")

    monkeypatch.setattr(retriever_module, "lexical_retriever", fail)
    assert retriever_module.persist_bm25_retriever(object(), tmp_path, top_k=6) is False
    assert original.read_text(encoding="utf8") == "retained"


def test_retrieval_config_reads_profile_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from deeptutor.services.rag.pipelines.native import config as config_module

    monkeypatch.setenv("DEEPTUTOR_RAG_RETRIEVAL_PROFILE", " vector ")

    config = config_module.retrieval_config_from_env()

    assert config.profile == config_module.VECTOR_PROFILE


# ── #1792: the configured retrieval profile must not silently differ from
# the effective one when the BM25 package is missing (Python 3.14 installs).


def test_bm25_available_reflects_the_import_check(monkeypatch: pytest.MonkeyPatch) -> None:
    from deeptutor.services.rag.pipelines.native import retrievers as retriever_module

    monkeypatch.setattr(retriever_module, "_import_bm25_retriever", lambda: object)
    assert retriever_module.bm25_available() is True

    monkeypatch.setattr(retriever_module, "_import_bm25_retriever", lambda: None)
    assert retriever_module.bm25_available() is False


def test_effective_profile_degrades_hybrid_to_vector_without_bm25(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.services.rag.pipelines.native import retrievers as retriever_module

    monkeypatch.setattr(retriever_module, "_import_bm25_retriever", lambda: None)
    assert retriever_module.effective_retrieval_profile("hybrid") == "vector"
    # Non-hybrid profiles are unaffected by BM25 availability.
    assert retriever_module.effective_retrieval_profile("vector") == "vector"

    monkeypatch.setattr(retriever_module, "_import_bm25_retriever", lambda: object)
    assert retriever_module.effective_retrieval_profile("hybrid") == "hybrid"


def test_hybrid_fallback_to_vector_warns_instead_of_staying_silent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    from deeptutor.services.rag.pipelines.native import retrievers as retriever_module
    from deeptutor.services.rag.pipelines.native.config import RetrievalConfig

    class _FakeIndex:
        def as_retriever(self, similarity_top_k: int):
            return {"top_k": similarity_top_k}

    monkeypatch.setattr(retriever_module, "_import_bm25_retriever", lambda: None)

    with caplog.at_level(logging.WARNING, logger=retriever_module.__name__):
        retriever_module.build_retriever(
            _FakeIndex(),
            tmp_path,
            top_k=4,
            config=RetrievalConfig(profile="hybrid"),
        )

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("vector-only" in r.getMessage() for r in warnings)


def test_progress_disabled_when_stdout_is_not_a_tty(monkeypatch) -> None:
    """tqdm progress bars must be suppressed in headless/server contexts.

    When DeepTutor runs as a server, stdout is a pipe whose read end can
    close mid-indexing; a tqdm write then raises BrokenPipeError and kills
    document indexing. ``should_show_progress`` must return False for a
    non-interactive stream so no tqdm bar is ever created.
    """
    from deeptutor.services.rag.pipelines.native.config import should_show_progress

    class _NonTtyStream:
        def isatty(self) -> bool:
            return False

    monkeypatch.setattr("sys.stdout", _NonTtyStream())
    assert should_show_progress() is False

    class _TtyStream:
        def isatty(self) -> bool:
            return True

    monkeypatch.setattr("sys.stdout", _TtyStream())
    assert should_show_progress() is True
