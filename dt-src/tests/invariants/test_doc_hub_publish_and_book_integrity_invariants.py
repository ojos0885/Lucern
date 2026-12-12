"""Audit 9. Native publication, source identities and unified book recovery."""

import asyncio
from hashlib import sha256
import json
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from deeptutor.knowledge.indexing_run import IndexingRun, load_run
from deeptutor.services.doc_hub import ingest
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.rag import native_search
from deeptutor.services.rag.index_probe import inspect_provider_index


def _write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body.encode())
    return path


def _id(path):
    return sha256(path.read_bytes()).hexdigest()[:16]


@pytest.fixture
def kb(tmp_path, mu_isolated_root):
    base = tmp_path / "knowledge_bases" / "library"
    (base / "raw").mkdir(parents=True)
    return base


@pytest.mark.asyncio
async def test_original_web_path_changes_to_new_and_already_indexed_content(kb):
    from deeptutor.knowledge.add_documents import DocumentAdder

    raw = kb / "raw"
    path = _write(raw / "_web/source/a.md", "Alpha abandoned generation")
    alias = _write(raw / "shared.md", path.read_text())
    other = _write(raw / "third.md", "Gamma canonical generation")
    a, c = _id(path), _id(other)
    assert await ingest.ingest_kb_sources(kb, [path, alias, other], replace=True)
    hub = DocumentHub.for_kb(kb)
    _write(path, "Beta intermediate generation")
    b = _id(path)
    assert await ingest.ingest_kb_sources(kb, [path], replace=False)
    assert ingest.ready_documents(kb) == {a, b, c}
    _write(path, other.read_text())
    adder = object.__new__(DocumentAdder)
    adder.kb_name, adder.raw_dir = kb.name, raw
    adder.get_ingested_hashes = lambda: {"third.md": adder._get_file_hash(other)}
    assert adder.add_documents([str(path)]) == [path]
    assert await ingest.ingest_kb_sources(kb, [path], replace=False)
    assert native_search._published(hub, kb.parent, kb.name) == {a, c}
    _write(alias, other.read_text())
    assert await ingest.ingest_kb_sources(kb, [alias], replace=False)
    assert native_search._published(hub, kb.parent, kb.name) == {c}
    result = await native_search.search_registered(
        kb.parent, kb.name, "Gamma canonical", "native", {"lexical_only": True}
    )
    assert result["sources"] and "Gamma" in str(result["sources"])
    assert "abandoned" not in str(result["sources"]) and "intermediate" not in str(
        result["sources"]
    )
    assert ingest.read_publication(kb).payload["path_documents"] == {
        "_web/source/a.md": c,
        "shared.md": c,
        "third.md": c,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["partial", "missing_callback", "wrong_callback"])
async def test_web_delete_requires_complete_verified_rebuild(kb, monkeypatch, fault):
    from deeptutor.knowledge.manager import KnowledgeBaseManager
    from deeptutor.services.rag.service import RAGService
    from deeptutor.services.web_source import crawler, sync
    from deeptutor.services.web_source.repository import SQLiteWebSourceSyncRepository

    site = "https://docs.example/"
    manager = KnowledgeBaseManager(base_dir=str(kb.parent))
    manager.register_knowledge_base(kb.name)
    manager.add_web_source(kb.name, site)
    repo = SQLiteWebSourceSyncRepository(kb.parent / "jobs.sqlite")

    def source():
        return manager.get_web_sources(kb.name)[0]

    async def crawl(*names):
        pages = [crawler.CrawledPage(site + n, n, n, sha256(n.encode()).hexdigest()) for n in names]
        mock = AsyncMock(return_value=crawler.CrawlResult(pages=pages))
        monkeypatch.setattr(crawler, "crawl_docs_site", mock)
        return await sync.sync_source(kb.name, source(), base_dir=str(kb.parent), repository=repo)

    assert (await crawl("keep", "deleted")).ok
    old = ingest.read_publication(kb)
    old_state = source()
    old_files = {p: p.read_bytes() for p in (kb / "raw").rglob("*.md")}
    failed_file = kb / "raw" / "empty.txt"
    with monkeypatch.context() as patch:
        if fault == "partial":
            failed_file.write_bytes(b"")
        else:
            real = RAGService.initialize

            async def incomplete(self, **kwargs):
                callback = kwargs.pop("indexed_file_callback")
                ok = await real(self, **kwargs)
                if fault == "wrong_callback":
                    callback([str(kb / "raw" / "deleted.md")])
                return ok

            patch.setattr(RAGService, "initialize", incomplete)
        result = await crawl("keep")
    assert result.partial and not result.ok and result.pages_removed == 0
    state = source()
    assert state["last_sync_status"] == "partial"
    assert state["page_hashes"] == old_state["page_hashes"]
    assert state["pending_index"]["removed"] and state["pending_index"]["missing"]
    if fault == "partial":
        assert len(state["pending_index"]["confirmed"]) == 1
        assert state["pending_index"]["missing"] == ["empty.txt"]
    assert ingest.read_publication(kb) == old
    assert all(p.read_bytes() == body for p, body in old_files.items())
    failed_file.unlink(missing_ok=True)
    assert (await crawl("keep")).ok
    assert "pending_index" not in source()
    assert source()["page_documents"] == ingest.read_publication(kb).payload["path_documents"]
    assert ingest.ready_documents(kb) == {sha256(b"keep").hexdigest()[:16]}
    assert not list(kb.glob(".web-*"))


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", ["{", "[]", "bad_id", "unreadable", "missing"])
async def test_receipt_damage_never_resets_verified_scope(kb, monkeypatch, invalid):
    from deeptutor.services.doc_hub import unified_book

    receipt = kb / "doc-ir-index.json"
    assert ingest.read_publication(kb).state == "missing"
    ingest.begin_publication(kb)
    assert ingest.read_publication(kb).state == "pending"
    file = _write(kb / "raw" / "one.md", "Verified publication")
    await ingest.ingest_kb_sources(kb, [file], replace=True)
    doc = _id(file)
    hub = DocumentHub.for_kb(kb)
    other = _write(kb / "raw" / "other.md", "No receipt yet")
    hub.mount_kb(hub.register(other), kb.name)
    history = kb / ".doc-ir-confirmed.json"
    verified = history.read_bytes()
    if invalid == "bad_id":
        invalid = json.dumps(dict(schema="lucern.doc-ir.v1", ready=True, documents=["bad"]))
    if invalid == "missing":
        receipt.unlink()
    elif invalid == "unreadable":
        original = Path.read_text

        def blocked(path, *args, **kwargs):
            if path == receipt:
                raise PermissionError("temporarily unavailable")
            return original(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", blocked)
    else:
        _write(receipt, invalid)
    assert ingest.read_publication(kb).state == "damaged"
    assert unified_book._ready_documents(kb) == {doc}
    assert native_search._published(hub, kb.parent, kb.name) == {doc}
    assert inspect_provider_index("native", receipt).doc_count == 1
    before = receipt.read_bytes() if receipt.exists() else None
    with pytest.raises(ValueError, match="publication"):
        ingest._publish(kb, {_id(other)}, replace=False)
    assert history.read_bytes() == verified
    assert (receipt.read_bytes() if receipt.exists() else None) == before
    if invalid == "unreadable":
        monkeypatch.setattr(Path, "read_text", original)
    else:
        assert ingest.restore_confirmed_publication(kb) == {doc}
    assert ingest.read_publication(kb).state == "ready"
    _write(receipt, "{")
    record = json.loads(verified)
    record["receipt"]["documents"].append(_id(other))
    _write(history, json.dumps(record))
    assert native_search._published(hub, kb.parent, kb.name) == set()
    with pytest.raises(ValueError, match="No confirmed"):
        ingest.restore_confirmed_publication(kb)


@pytest.mark.parametrize(
    ("markdown", "block", "expected"),
    [
        ("", "Unique structured text", "Unique structured text"),
        ("", None, None),
        ("   ", "   ", None),
        ("# Section\n\nBody\n\n## Next\n\nMore", "ignored", "Body"),
    ],
)
def test_non_pdf_cold_and_cached_sections_match(tmp_path, markdown, block, expected):
    source = _write(tmp_path / "book.docx", "source")
    cache = tmp_path / "entry"
    blocks = [{"type": "header", "text": "furniture"}, {"type": "footer", "text": "page"}]
    if block is not None:
        blocks.append({"type": "text", "text": block})
    _write(cache / "book.md", markdown)
    _write(cache / "book_content_list.json", json.dumps(blocks))
    parser = Mock()
    parser.parse.return_value = SimpleNamespace(
        markdown=markdown, blocks=blocks, engine="mineru", source_hash=_id(source)
    )

    def cold():
        return ingest._configured_extraction(parser, source, source, "mineru")

    def hot():
        return ingest._cached_extraction_from_dir(source, source, cache)

    if expected is None:
        for extract in (cold, hot):
            with pytest.raises(ValueError, match="no readable text"):
                extract()
    else:
        assert cold() == hot()
        units = " ".join(hot().units)
        assert expected in units and "furniture" not in units and "ignored" not in units
    parser.parse.side_effect = ValueError("unsupported format")
    with pytest.raises(ValueError, match="unsupported format"):
        cold()


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["source", "write", "vectors", "cancel", "none"])
async def test_final_progress_requires_verified_publication(kb, monkeypatch, fault):
    from deeptutor.services.rag import vector_retrieval

    old = _write(kb / "raw" / "old.txt", "Original version")
    await ingest.ingest_kb_sources(kb, [old], replace=True)
    new = _write(kb / "raw" / "new.txt", "Replacement text")
    candidate = _id(new)
    hub = DocumentHub.for_kb(kb)
    hub.mount_kb(hub.register(new), "shared")
    started, release = threading.Event(), threading.Event()
    saved_mount = DocumentHub.mount_kb

    def mount(self, *args, **kwargs):
        result = saved_mount(self, *args, **kwargs)
        if fault == "source":
            _write(new, "edited in flight")
        elif fault == "cancel":
            started.set()
            assert release.wait(10)
        return result

    monkeypatch.setattr(DocumentHub, "mount_kb", mount)
    if fault == "write":
        write = ingest.atomic_write_json

        def fail_receipt(path, value):
            if path.name == "doc-ir-index.json" and candidate in value["documents"]:
                raise OSError("injected receipt failure")
            return write(path, value)

        monkeypatch.setattr(ingest, "atomic_write_json", fail_receipt)
    if fault == "vectors":
        monkeypatch.setattr(
            vector_retrieval, "index_native_vectors", AsyncMock(side_effect=TimeoutError())
        )

    progress, completions, indexed = [], [], []

    def report(state):
        if state.get("documents", {}).get(new.name, {}).get("status") == "completed":
            completions.append(ingest.ready_documents(kb))

    async def run_job():
        async with IndexingRun(kb, [str(new)], reporter=report) as run:
            await ingest.ingest_kb_sources(
                kb,
                [new],
                replace=True,
                run=run,
                indexed_file_callback=indexed.extend,
                progress_callback=lambda *args: progress.append(ingest.ready_documents(kb)),
            )
            run.finish("completed", version=run.data["usable_version"])

    if fault == "none":
        await run_job()
        assert completions and all(docs == {candidate} for docs in completions)
        assert progress == [{candidate}] and indexed == [str(new)]
        return
    if fault == "cancel":
        task = asyncio.create_task(run_job())
        try:
            assert await asyncio.to_thread(started.wait, 10)
            task.cancel()
            await asyncio.sleep(0)
            assert not task.done()
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert load_run(kb)["state"] == "cancelled"
    else:
        with pytest.raises((OSError, RuntimeError)):
            await run_job()
    assert not progress and not completions and not indexed
    assert load_run(kb)["documents"][new.name]["status"] != "completed"
    assert hub.collection_ids(kb.name) == ingest.ready_documents(kb) == {_id(old)}
    assert hub.collection_ids("shared") == {candidate}
    assert hub.extraction(candidate).units
