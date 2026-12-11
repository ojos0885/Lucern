from __future__ import annotations

import asyncio
from collections.abc import Callable
import json
from pathlib import Path

import pytest

from deeptutor.knowledge.add_documents import (
    DocumentAdder,
    RawDocumentRemoval,
    add_documents,
    remove_raw_document,
)


def _write_provider_version(kb_dir: Path, provider: str) -> None:
    version_dir = kb_dir / "version-1"
    version_dir.mkdir(parents=True)
    if provider == "pageindex-oss":
        (version_dir / "pageindex_docs.json").write_text(
            json.dumps({"provider": "pageindex-oss", "docs": {"doc.pdf": {"doc_id": "doc-1"}}}),
            encoding="utf-8",
        )
        doc_dir = version_dir / "pageindex" / "docs" / "doc-1"
        doc_dir.mkdir(parents=True)
        for name in ("doc.json", "tree.json", "pages.json"):
            (doc_dir / name).write_text("{}", encoding="utf-8")
    else:
        (version_dir / "docstore.json").write_text("{}", encoding="utf-8")
        (version_dir / "index_store.json").write_text("{}", encoding="utf-8")
    meta = {"provider": provider, "signature": provider, "version": "version-1"}
    (version_dir / "meta.json").write_text(
        json.dumps(meta),
        encoding="utf-8",
    )


def test_document_adder_reads_provider_from_kb_config_when_metadata_missing(
    tmp_path: Path,
) -> None:
    kb_dir = tmp_path / "page-kb"
    (kb_dir / "raw").mkdir(parents=True)
    _write_provider_version(kb_dir, "pageindex-oss")
    (tmp_path / "kb_config.json").write_text(
        json.dumps(
            {"knowledge_bases": {"page-kb": {"path": "page-kb", "rag_provider": "pageindex-oss"}}}
        ),
        encoding="utf-8",
    )

    adder = DocumentAdder(kb_name="page-kb", base_dir=str(tmp_path))

    assert adder.rag_provider == "pageindex-oss"


def test_document_adder_preserves_explicit_bound_provider(tmp_path: Path) -> None:
    kb_dir = tmp_path / "page-kb"
    (kb_dir / "raw").mkdir(parents=True)
    _write_provider_version(kb_dir, "pageindex-oss")

    adder = DocumentAdder(
        kb_name="page-kb",
        base_dir=str(tmp_path),
        rag_provider="pageindex-oss",
    )

    assert adder.rag_provider == "pageindex-oss"


def test_document_adder_allows_empty_kb_to_bootstrap(monkeypatch, tmp_path: Path) -> None:
    from deeptutor.services.embedding.config import EmbeddingConfig

    monkeypatch.setattr(
        "deeptutor.services.embedding.get_embedding_config",
        lambda: EmbeddingConfig(
            model="embed-fixture", api_key="fake", dim=3, base_url="https://embed.test"
        ),
    )
    (tmp_path / "empty-kb").mkdir()

    adder = DocumentAdder(
        kb_name="empty-kb",
        base_dir=str(tmp_path),
        rag_provider="llamaindex",
    )

    assert adder.rag_provider == "native"
    assert adder.raw_dir.is_dir()


def test_document_adder_rejects_unready_existing_version(tmp_path: Path) -> None:
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    version_dir = kb_dir / "version-1"
    version_dir.mkdir()
    (version_dir / "docstore.json").write_text("{}", encoding="utf-8")
    (version_dir / "meta.json").write_text(
        json.dumps({"provider": "llamaindex", "signature": "sig", "version": "version-1"}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="reindex required"):
        DocumentAdder(kb_name="kb", base_dir=str(tmp_path), rag_provider="llamaindex")


def test_document_adder_rejects_legacy_rag_storage(tmp_path: Path) -> None:
    kb_dir = tmp_path / "kb"
    (kb_dir / "rag_storage").mkdir(parents=True)

    with pytest.raises(ValueError, match="legacy index format"):
        DocumentAdder(kb_name="kb", base_dir=str(tmp_path), rag_provider="llamaindex")


def test_document_adder_allows_empty_llamaindex_kb_to_bootstrap(tmp_path: Path) -> None:
    """Create-then-upload (no files at create time) must not look uninitialized."""
    (tmp_path / "Medicine").mkdir()

    adder = DocumentAdder(
        kb_name="Medicine",
        base_dir=str(tmp_path),
        rag_provider="llamaindex",
    )

    assert adder.rag_provider == "native"
    assert adder.raw_dir.is_dir()


@pytest.mark.parametrize("provider", ["pageindex-oss"])
def test_empty_provider_kb_bootstraps_on_first_upload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    from deeptutor.knowledge.manager import KnowledgeBaseManager

    kb_dir = tmp_path / "empty"
    (kb_dir / "raw").mkdir(parents=True)
    manager = KnowledgeBaseManager(base_dir=str(tmp_path))
    manager.register_knowledge_base("empty")
    manager.config["knowledge_bases"]["empty"]["rag_provider"] = provider
    manager._save_config()
    manager.update_kb_status(name="empty", status="ready")
    assert manager.get_info("empty")["status"] == "ready"

    doc = tmp_path / "lesson.md"
    doc.write_text("Lesson", encoding="utf-8")
    initialized: list[tuple[str, list[str]]] = []

    class FakeRagService:
        def __init__(self, *, kb_base_dir: str) -> None:
            assert kb_base_dir == str(tmp_path)

        async def initialize(
            self,
            *,
            kb_name: str,
            file_paths: list[str],
            indexed_file_callback: Callable[[list[str]], None],
        ) -> bool:
            initialized.append((kb_name, file_paths))
            indexed_file_callback(file_paths)
            return True

        def _resolve_provider(self, _kb_name: str) -> str:
            return provider

    monkeypatch.setattr("deeptutor.knowledge.add_documents.RAGService", FakeRagService)

    assert asyncio.run(add_documents("empty", [str(doc)], base_dir=str(tmp_path))) == 1
    assert initialized == [("empty", [str(doc)])]
    assert KnowledgeBaseManager(base_dir=str(tmp_path)).get_info("empty")["status"] == "ready"


def test_document_adder_unready_index_reports_probe_summary(tmp_path: Path) -> None:
    kb_dir = tmp_path / "kb"
    (kb_dir / "raw").mkdir(parents=True)
    version = kb_dir / "version-1"
    version.mkdir()
    (version / "meta.json").write_text(
        '{"provider": "llamaindex", "signature": "sig", "version": "version-1"}',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="no ready native index") as caught:
        DocumentAdder(kb_name="kb", base_dir=str(tmp_path), rag_provider="llamaindex")

    assert "not initialized" not in str(caught.value)
    assert "docstore.json" in str(caught.value)


def test_document_adder_unwritable_kb_is_not_reported_as_uninitialized(
    tmp_path: Path, monkeypatch
) -> None:
    kb_dir = tmp_path / "Medicine"
    kb_dir.mkdir()
    monkeypatch.setattr(
        "deeptutor.knowledge.add_documents.ensure_data_volume_writable",
        lambda _path: (_ for _ in ()).throw(
            PermissionError(
                "Data directory is not writable by the running process "
                "(euid=1000, egid=1000): /app/data/knowledge_bases/Medicine "
                "is uid=99 gid=100 mode=0755."
            )
        ),
    )

    with pytest.raises(PermissionError, match="not writable") as caught:
        DocumentAdder(kb_name="Medicine", base_dir=str(tmp_path), rag_provider="llamaindex")

    assert "not initialized" not in str(caught.value)


def test_empty_kb_bootstrap_hashes_only_files_confirmed_by_index(
    monkeypatch, tmp_path: Path
) -> None:
    from deeptutor.knowledge import add_documents as add_module

    raw_dir = tmp_path / "kb" / "raw"
    raw_dir.mkdir(parents=True)
    indexed = raw_dir / "indexed.txt"
    skipped = raw_dir / "skipped.txt"
    indexed.write_text("searchable", encoding="utf-8")
    skipped.write_text("", encoding="utf-8")

    class PartialIndexService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def initialize(self, *_args, **kwargs) -> bool:
            kwargs["indexed_file_callback"]([str(indexed)])
            return True

        def _resolve_provider(self, _name: str) -> str:
            return "llamaindex"

    statuses: list[dict] = []
    manager = type(
        "Manager", (), {"update_kb_status": lambda _self, **kwargs: statuses.append(kwargs)}
    )()
    monkeypatch.setattr(add_module, "RAGService", PartialIndexService)

    count = asyncio.run(
        add_module._bootstrap_index_from_files(
            "kb", [str(indexed), str(skipped)], str(tmp_path), manager
        )
    )

    metadata = json.loads((tmp_path / "kb" / "metadata.json").read_text(encoding="utf-8"))
    assert count == 1
    assert set(metadata["file_hashes"]) == {"indexed.txt"}
    assert metadata["last_indexed_count"] == 1
    assert statuses[-1]["progress"]["indexed_count"] == 1


def test_process_new_documents_returns_failures_without_marking_processed(
    monkeypatch, tmp_path: Path
) -> None:
    kb_dir = tmp_path / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    _write_provider_version(kb_dir, "llamaindex")
    doc = raw_dir / "bad.txt"
    doc.write_text("hello", encoding="utf-8")

    class _FailingRagService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def add_documents(self, *_args, **_kwargs) -> bool:
            raise RuntimeError("provider exploded")

    monkeypatch.setattr(
        "deeptutor.knowledge.add_documents.RAGService",
        _FailingRagService,
    )

    adder = DocumentAdder(kb_name="kb", base_dir=str(tmp_path))
    result = asyncio.run(adder.process_new_documents([doc]))

    assert result.processed_files == []
    assert result.failed_count == 1
    assert "provider exploded" in result.failure_summary()
    assert adder.get_ingested_hashes() == {}


def test_upload_keeps_one_task_identity_for_each_file_and_parser_observation(
    monkeypatch, tmp_path: Path
) -> None:
    from deeptutor.knowledge.progress_tracker import ProgressTracker

    kb_dir = tmp_path / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    _write_provider_version(kb_dir, "llamaindex")
    files = [raw_dir / "one.txt", raw_dir / "two.txt"]
    for doc in files:
        doc.write_text("searchable fixture", encoding="utf-8")
    tracker = ProgressTracker("kb", tmp_path)
    tracker.task_id = "accepted-upload-task"
    observed = []
    tracker.set_callback(observed.append)
    calls = []

    class ObservedService:
        def __init__(self, **_kwargs):
            pass

        async def add_documents(self, kb_name, paths, **kwargs):
            calls.append((kb_name, paths, kwargs["task_id"]))
            kwargs["phase_callback"]("parsing")
            kwargs["parsing_progress_callback"](
                {
                    "step": "parser",
                    "file_name": Path(paths[0]).name,
                    "unit": "pages",
                    "current": 2,
                    "total": 3,
                }
            )
            kwargs["phase_callback"]("embedding")
            kwargs["progress_callback"](0, 2)
            kwargs["progress_callback"](1, 2)
            kwargs["progress_callback"](2, 2)
            return True

    monkeypatch.setattr("deeptutor.knowledge.add_documents.RAGService", ObservedService)
    adder = DocumentAdder(kb_name="kb", base_dir=str(tmp_path), progress_tracker=tracker)
    result = asyncio.run(adder.process_new_documents(files))

    assert result.processed_files == files
    assert result.failures == []
    assert calls == [("kb", [str(doc)], tracker.task_id) for doc in files]
    page_events = [event for event in observed if event.get("parser_activity")]
    assert len(page_events) == 2
    assert {event["task_id"] for event in observed} == {tracker.task_id}
    assert {event["file_name"] for event in page_events} == {"one.txt", "two.txt"}
    assert all(event["current"] == 2 and event["total"] == 3 for event in page_events)
    batch_events = [
        event
        for event in observed
        if event.get("message_key") == "Embedding batches: {{current}}/{{total}} complete"
    ]
    assert [(event["current"], event["total"]) for event in batch_events] == [
        (0, 2),
        (1, 2),
        (2, 2),
        (0, 2),
        (1, 2),
        (2, 2),
    ]
    assert all(
        event["phase"] == "embedding" and event["progress_scope"] == "phase"
        for event in batch_events
    )
    parsing_starts = [
        event for event in observed if event.get("message_key") == "Parsing documents"
    ]
    assert len(parsing_starts) == 2
    assert all(
        event["current"] == event["total"] == 0 and not event["progress_known"]
        for event in parsing_starts
    )


def test_remove_raw_document_deletes_file_and_hash_without_index(
    tmp_path: Path,
) -> None:
    # Deliberately NO provider index: an error-state KB may have none, yet its
    # raw files must stay removable (DocumentAdder would refuse to construct).
    kb_dir = tmp_path / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    doc = raw_dir / "big.pdf"
    doc.write_text("x", encoding="utf-8")
    (kb_dir / "metadata.json").write_text(
        json.dumps({"file_hashes": {"big.pdf": "deadbeef"}, "keep": True}),
        encoding="utf-8",
    )

    removal = remove_raw_document(kb_dir, doc)

    assert removal == RawDocumentRemoval(rel_path="big.pdf", was_indexed=True)
    assert not doc.exists()
    metadata = json.loads((kb_dir / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["file_hashes"] == {}
    assert metadata["keep"] is True  # unrelated metadata is preserved


def test_remove_raw_document_reports_unindexed_file(tmp_path: Path) -> None:
    kb_dir = tmp_path / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    doc = raw_dir / "never_indexed.pdf"
    doc.write_text("x", encoding="utf-8")
    # No metadata.json at all — the file failed before any hash was recorded.

    removal = remove_raw_document(kb_dir, doc)

    assert removal.rel_path == "never_indexed.pdf"
    assert removal.was_indexed is False
    assert not doc.exists()


def test_remove_raw_document_uses_relative_key_for_nested_file(
    tmp_path: Path,
) -> None:
    kb_dir = tmp_path / "kb"
    nested = kb_dir / "raw" / "papers" / "2024"
    nested.mkdir(parents=True)
    doc = nested / "a.pdf"
    doc.write_text("x", encoding="utf-8")
    (kb_dir / "metadata.json").write_text(
        json.dumps({"file_hashes": {"papers/2024/a.pdf": "hash", "other.pdf": "keep"}}),
        encoding="utf-8",
    )

    removal = remove_raw_document(kb_dir, doc)

    assert removal.was_indexed is True
    assert removal.rel_path == "papers/2024/a.pdf"
    remaining = json.loads((kb_dir / "metadata.json").read_text(encoding="utf-8"))
    assert remaining["file_hashes"] == {"other.pdf": "keep"}


@pytest.mark.parametrize("storage", ["version-1", "rag_storage"])
def test_empty_bootstrap_does_not_replace_broken_existing_index(tmp_path, storage):
    kb_dir = tmp_path / "kb"
    (kb_dir / storage).mkdir(parents=True)
    with pytest.raises(ValueError, match="reindex|not initialized"):
        DocumentAdder(kb_name="kb", base_dir=str(tmp_path), rag_provider="llamaindex")


def _llamaindex_adder(tmp_path: Path, names: list[str]) -> tuple[DocumentAdder, list[Path]]:
    kb_dir = tmp_path / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    _write_provider_version(kb_dir, "llamaindex")
    files = []
    for name in names:
        path = raw_dir / name
        path.write_text(name, encoding="utf-8")
        files.append(path)
    return DocumentAdder(kb_name="kb", base_dir=str(tmp_path), rag_provider="llamaindex"), files


def test_llamaindex_indexes_a_folder_batch_in_one_publish(monkeypatch, tmp_path: Path) -> None:
    adder, files = _llamaindex_adder(tmp_path, ["a.txt", "b.txt"])
    calls: list[list[str]] = []

    class _BatchService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def add_documents(self, _kb_name, file_paths, **kwargs):
            calls.append(list(file_paths))
            kwargs["indexed_file_callback"](file_paths)
            return True

    monkeypatch.setattr("deeptutor.knowledge.add_documents.RAGService", _BatchService)

    result = asyncio.run(adder.process_new_documents(files))

    assert calls == [[str(path) for path in files]]
    assert result.processed_files == files
    assert result.failures == []
    assert set(adder.get_ingested_hashes()) == {"a.txt", "b.txt"}


def test_llamaindex_batch_reports_files_the_provider_skipped(monkeypatch, tmp_path: Path) -> None:
    adder, files = _llamaindex_adder(tmp_path, ["kept.txt", "skipped.txt"])

    class _PartialService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def add_documents(self, _kb_name, file_paths, **kwargs):
            kwargs["indexed_file_callback"](file_paths[:1])
            return True

    monkeypatch.setattr("deeptutor.knowledge.add_documents.RAGService", _PartialService)

    result = asyncio.run(adder.process_new_documents(files))

    assert result.processed_files == [files[0]]
    assert result.failed_count == 1
    assert "skipped" in result.failure_summary()
    assert set(adder.get_ingested_hashes()) == {"kept.txt"}


def test_llamaindex_batch_failure_retries_one_file_at_a_time(monkeypatch, tmp_path: Path) -> None:
    adder, files = _llamaindex_adder(tmp_path, ["a.txt", "b.txt"])
    calls: list[list[str]] = []

    class _FallbackService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def add_documents(self, _kb_name, file_paths, **_kwargs):
            calls.append(list(file_paths))
            if len(file_paths) > 1:
                raise RuntimeError("batch exploded")
            return True

    monkeypatch.setattr("deeptutor.knowledge.add_documents.RAGService", _FallbackService)

    result = asyncio.run(adder.process_new_documents(files))

    assert calls == [[str(path) for path in files], [str(files[0])], [str(files[1])]]
    assert result.processed_files == files
    assert result.failures == []


def test_llamaindex_batch_permission_error_is_not_retried(monkeypatch, tmp_path: Path) -> None:
    from deeptutor.services.setup.data_volume import DataVolumePermissionError

    adder, files = _llamaindex_adder(tmp_path, ["a.txt", "b.txt"])
    calls: list[int] = []

    class _DeniedService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def add_documents(self, *_args, **_kwargs):
            calls.append(1)
            raise PermissionError("denied")

    monkeypatch.setattr("deeptutor.knowledge.add_documents.RAGService", _DeniedService)

    with pytest.raises(DataVolumePermissionError):
        asyncio.run(adder.process_new_documents(files))
    assert calls == [1]


def test_non_llamaindex_provider_still_indexes_one_file_per_call(
    monkeypatch, tmp_path: Path
) -> None:
    kb_dir = tmp_path / "kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    _write_provider_version(kb_dir, "pageindex-oss")
    files = []
    for name in ("a.txt", "b.txt"):
        path = raw_dir / name
        path.write_text(name, encoding="utf-8")
        files.append(path)
    calls: list[list[str]] = []

    class _PerFileService:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def add_documents(self, _kb_name, file_paths, **_kwargs):
            calls.append(list(file_paths))
            return True

    monkeypatch.setattr("deeptutor.knowledge.add_documents.RAGService", _PerFileService)
    adder = DocumentAdder(kb_name="kb", base_dir=str(tmp_path), rag_provider="pageindex-oss")

    result = asyncio.run(adder.process_new_documents(files))

    assert calls == [[str(files[0])], [str(files[1])]]
    assert result.processed_files == files
