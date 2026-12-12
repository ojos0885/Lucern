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
    remaining = sha256(b"keep").hexdigest()[:16]
    metadata_path = kb / "metadata.json"
    metadata = json.loads(metadata_path.read_bytes())
    metadata.update(vector_status={remaining: {"mode": "partial"}}, needs_reindex=True)
    _write(metadata_path, json.dumps(metadata))
    assert (await crawl("keep")).ok
    assert json.loads(metadata_path.read_bytes())["needs_reindex"] is True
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
    assert await ingest.ingest_kb_sources(kb, [other], replace=False)
    assert native_search._published(hub, kb.parent, kb.name) == {doc, _id(other)}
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
@pytest.mark.parametrize("fault", ["source", "write", "history", "vectors", "cancel", "none"])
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
    if fault in {"write", "history"}:
        write = ingest.atomic_write_json

        def fail_receipt(path, value):
            if fault == "history" and path.name == ".doc-ir-confirmed.json":
                if candidate in value["receipt"]["documents"]:
                    write(path, value)
                    raise OSError("lost history write reply")
            if (
                fault == "write"
                and path.name == "doc-ir-index.json"
                and candidate in value["documents"]
            ):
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
    assert ingest._confirmed(kb)["documents"] == [_id(old)]
    assert hub.collection_ids("shared") == {candidate}
    assert hub.extraction(candidate).units


@pytest.fixture
def books(mu_isolated_root, monkeypatch):
    from deeptutor.reading.store import clear_reading_store_cache
    from deeptutor.services.doc_hub import unified_book as service
    from deeptutor.services.path_service import PathService

    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(mu_isolated_root / "data"))
    PathService.reset_instance()
    clear_reading_store_cache()
    base = mu_isolated_root / "data" / "knowledge_bases"
    base.mkdir(parents=True)
    yield SimpleNamespace(
        service=service,
        base=base,
        config=base / "kb_config.json",
        hub=DocumentHub(mu_isolated_root / "data" / "user"),
        source=_write(mu_isolated_root / "book.md", "# Chapter\n\nA searchable textbook."),
    )
    clear_reading_store_cache()
    PathService.reset_instance()


def _summaries(books, name):
    meta = json.loads((books.base / name / "metadata.json").read_bytes())
    entry = json.loads(books.config.read_bytes())["knowledge_bases"][name]
    return meta, entry


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [0, 1, 64, 65, 129])
async def test_vector_progress_matches_committed_chunks_and_resumes(books, monkeypatch, count):
    from deeptutor.services.doc_hub.models import CHUNK_POLICY
    from deeptutor.services.rag import vector_retrieval as vectors
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    calls = []

    async def embed(texts, **kwargs):
        calls.append(len(texts))
        if len(calls) == 2:
            raise TimeoutError("second batch timed out")
        return [[1.0, 0.0] for _ in texts]

    def chunks(self, doc_id, **kwargs):
        return iter(
            {"chunk_id": f"{doc_id}-{i}", "locator": 1, "text": f"Chapter {i}"}
            for i in range(count)
        )

    monkeypatch.setattr(DocumentHub, "iter_chunks", chunks)
    monkeypatch.setattr(vectors, "_binding", lambda *a, **kw: ("signature", SimpleNamespace(dim=2)))
    monkeypatch.setattr(
        "deeptutor.services.embedding.client.get_embedding_client",
        lambda cfg: SimpleNamespace(embed=embed, supports_multimodal_contents=lambda: False),
    )
    name = "vectors"
    book = await books.service.unified_book_ingest(books.source, kb_name=name)
    assert book.doc_id in ingest.ready_documents(books.base / name)
    assert "searchable" in str(books.hub.extraction(book.doc_id).units)
    for record in _summaries(books, name):
        state = record["vector_status"][book.doc_id]
        assert state["mode"] == ("partial" if count > 64 else "vector" if count else "no_text")
        assert record["needs_reindex"] is (count > 64)
        assert state["expected_chunks"] == count
        assert state["confirmed_chunks"] == min(64, count)
        assert bool(state["last_error"]) is (count > 64)
    if not count:
        assert not calls
        return
    pool = vectors._pool(books.hub, "signature", CHUNK_POLICY, "text", 2)
    with open_sqlite(pool.db) as db:
        assert db.execute("SELECT count(*) FROM members").fetchone()[0] == min(count, 64)
    if count > 64:
        calls_before = calls.copy()
        again = await books.service.unified_book_ingest(books.source, kb_name=name)
        assert again.doc_id == book.doc_id
        assert calls == calls_before + ([1] if count == 65 else [64, 1])
        for record in _summaries(books, name):
            state = record["vector_status"][book.doc_id]
            assert state["signature"] == "signature"
            assert state["confirmed_chunks"] == count
            assert not state["last_error"] and not record["needs_reindex"]
    with open_sqlite(pool.db) as db:
        assert db.execute("SELECT count(*) FROM members").fetchone()[0] == count
        assert db.execute("SELECT count(*) FROM chunks").fetchone()[0] == count


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["mount", "receipt"])
async def test_copy_only_retry_recovers_same_target_and_preserves_other_files(
    books, monkeypatch, failure
):
    import os

    doc_id = _id(books.source)
    directory = books.base / "Target"
    link = os.link

    def cross_volume(src, dest, *args, **kwargs):
        if Path(dest).parent.name == "raw":
            raise OSError("no hard links")
        return link(src, dest, *args, **kwargs)

    monkeypatch.setattr(os, "link", cross_volume)
    with monkeypatch.context() as patch:
        if failure == "mount":
            mount = DocumentHub.mount_kb

            def fail_after_mount(*args, **kwargs):
                mount(*args, **kwargs)
                raise OSError("after mount")

            patch.setattr(DocumentHub, "mount_kb", fail_after_mount)
        else:
            patch.setattr(
                ingest, "_commit_receipt", Mock(side_effect=OSError("during publication"))
            )
        with pytest.raises(OSError):
            await books.service.unified_book_ingest(books.source, title="Target")
    assert books.hub.collection_ids("Target") == {doc_id}
    assert not ingest.ready_documents(directory)
    assert not (directory / "metadata.json").exists()
    pending = list((books.hub.root / "pending-book-imports").glob("*.json"))
    assert len(pending) == 1 and json.loads(pending[0].read_bytes())["target"] == "Target"
    copied = directory / "raw" / "book.md"
    assert copied.read_bytes() == books.source.read_bytes()
    assert not copied.samefile(books.hub.resolve_raw(doc_id))
    record = json.loads(pending[0].read_bytes())
    _write(pending[0], json.dumps({**record, "sha256": "0" * 64}))
    with pytest.raises(ValueError, match="identity"):
        await books.service.unified_book_ingest(books.source, title="Target")
    _write(pending[0], json.dumps(record))
    for _ in range(2):
        result = await books.service.unified_book_ingest(books.source, title="Target")
        assert result.kb_id == "account:kb:Target"
    assert not pending[0].exists() and not list(books.base.glob("Target-*"))
    assert list(copied.parent.iterdir()) == [copied]
    assert ingest.ready_documents(directory) == {doc_id}
    for record in _summaries(books, "Target"):
        assert not record["needs_reindex"] and record["vector_status"][doc_id]["mode"] == "lexical"

    different = _write(books.source.parent / "other.md", "A different book.")
    for _ in range(2):
        await books.service.unified_book_ingest(different, filename="book.md", kb_name="Target")
    other = copied.with_name(f"book-{_id(different)}.md")
    assert copied.read_bytes() == books.source.read_bytes()
    assert other.read_bytes() == different.read_bytes()
    assert set(copied.parent.iterdir()) == {copied, other}
    _write(other, "conflicting bytes")
    with pytest.raises(ValueError, match="conflicting"):
        await books.service.unified_book_ingest(different, filename="book.md", kb_name="Target")
    assert other.read_bytes() == b"conflicting bytes"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_meta,bad_entry",
    [
        ("{", {}),
        ("[]", {}),
        ('{"file_hashes": []}', {}),
        ('{"rag_provider":"lightrag"}', {}),
        ('{"type":"linked"}', {}),
        ("{}", {"rag_provider": "unknown"}),
        ("{}", {"type": "obsidian"}),
    ],
)
async def test_existing_library_refused_before_any_attachment(books, bad_meta, bad_entry):
    directory = books.base / "legacy"
    meta = _write(directory / "metadata.json", bad_meta)
    _write(books.config, json.dumps({"knowledge_bases": {"legacy": bad_entry}}))
    original = books.config.read_bytes()
    with pytest.raises(ValueError):
        await books.service.unified_book_ingest(books.source, kb_name="legacy")
    assert meta.read_bytes() == bad_meta.encode() and books.config.read_bytes() == original
    assert not (directory / "raw").exists() and not books.hub.db_path.exists()


@pytest.mark.asyncio
async def test_same_library_interleaving_preserves_provider_hashes_and_pending_vectors(
    books, monkeypatch
):
    name = "library"
    directory = books.base / name
    _write(
        directory / "metadata.json",
        json.dumps(
            {
                "rag_provider": "llamaindex",
                "file_hashes": {"retained": "old"},
                "retained": 42,
                "description": "my library",
            }
        ),
    )
    _write(
        books.config,
        json.dumps(
            {
                "defaults": {"search_mode": "hybrid"},
                "knowledge_bases": {
                    name: {"path": name, "rag_provider": "llamaindex", "custom": "yes"}
                },
            }
        ),
    )
    other = _write(books.source.parent / "second.md", "# Other\n\nOther readable text")
    barrier = threading.Barrier(2)
    commit = books.service._commit_library

    def interleaved(*args, **kwargs):
        barrier.wait(timeout=15)
        return commit(*args, **kwargs)

    async def index(hub, *, doc_id, **kwargs):
        if doc_id == _id(other):
            raise TimeoutError("timeout")
        return dict(mode="lexical", embedded=0, reused=0)

    monkeypatch.setattr(books.service, "_commit_library", interleaved)
    monkeypatch.setattr(books.service, "index_native_vectors", index)
    await asyncio.gather(
        *(
            books.service.unified_book_ingest(source, kb_name=name)
            for source in (books.source, other)
        )
    )
    receipt = ingest.read_publication(directory)
    meta, entry = _summaries(books, name)
    assert receipt.documents == {_id(books.source), _id(other)}
    assert receipt.payload["path_documents"] == {p.name: _id(p) for p in (books.source, other)}
    assert meta["file_hashes"] == {
        "retained": "old",
        **{p.name: sha256(p.read_bytes()).hexdigest() for p in (books.source, other)},
    }
    assert (
        meta["retained"] == 42 and meta["description"] == "my library" and entry["custom"] == "yes"
    )
    for record in (meta, entry):
        assert record["rag_provider"] == "llamaindex"
        assert record["needs_reindex"] and record["vector_status"][_id(other)]["mode"] == "partial"
        assert record["outline_count"] == receipt.payload["outline_count"]


@pytest.mark.parametrize("reverse", [False, True])
def test_mixed_books_aggregate_in_both_orders_and_after_toc_refresh(books, reverse):
    from deeptutor.reading.extract import Extraction
    from deeptutor.reading.models import OutlineEntry

    directory = books.base / "mixed"
    ingest.begin_publication(directory)
    for page in reversed([0, 1]) if reverse else [0, 1]:
        file = _write(directory / "raw" / f"{page}.pdf", f"file-{page}")
        extraction = Extraction(
            units=("Text" if page else "",),
            unit="page",
            extractor="fixture",
            outline=(OutlineEntry(locator=1, title=f"Chapter {page}", level=1),),
        )
        doc = books.hub.register(file, extraction=extraction)
        books.hub.mount_kb(doc, directory.name)
        book = books.service._Book(
            doc,
            sha256(file.read_bytes()).hexdigest(),
            file.name,
            "title",
            "",
            {"mode": "lexical" if page else "no_text"},
        )
        books.service._commit_library(directory, hub=books.hub, book=book)
    books.service._commit_library(directory, hub=books.hub)
    for record in (*_summaries(books, "mixed"), ingest.read_publication(directory).payload):
        assert record["searchable_text_ratio"] == 0.5
        assert record["outline_count"] == 2
        assert record["readiness_state"] == "full_text_ready"
        assert "printed_page_offset" not in record


@pytest.mark.asyncio
async def test_second_vector_batch_failure_retires_only_unpublished_members(kb, monkeypatch):
    from deeptutor.services.doc_hub.models import CHUNK_POLICY
    from deeptutor.services.rag import vector_retrieval as vectors

    old = _write(kb / "raw/old.md", "Published old page")
    await ingest.ingest_kb_sources(kb, [old], replace=True)
    source = _write(kb / "raw/book.md", "Incoming textbook")
    hub = DocumentHub.for_kb(kb)
    doc = hub.register(source)
    hub.mount_kb(doc, "another")
    calls = []
    keys = [f"{doc}-{i}" for i in range(65)]

    async def embed(texts, **kwargs):
        calls.append(len(texts))
        if len(calls) == 2:
            raise TimeoutError("second batch")
        return [[1, 0] for _ in texts]

    def chunks(self, identifier, **kwargs):
        assert doc == identifier
        return iter({"chunk_id": k, "locator": 1, "text": k} for k in keys)

    monkeypatch.setattr(DocumentHub, "iter_chunks", chunks)
    monkeypatch.setattr(vectors, "_binding", lambda *a, **kw: ("sig", SimpleNamespace(dim=2)))
    monkeypatch.setattr(
        "deeptutor.services.embedding.client.get_embedding_client",
        lambda cfg: SimpleNamespace(embed=embed, supports_multimodal_contents=lambda: False),
    )

    async def publish():
        async with IndexingRun(kb, [str(source)]) as run:
            await ingest.ingest_kb_sources(kb, [source], replace=True, run=run)
            run.finish("completed", version=run.data["usable_version"])

    with pytest.raises(RuntimeError, match="second batch"):
        await publish()
    journal = load_run(kb)
    assert journal["state"] == "failed"
    item = journal["documents"][source.name]
    assert item["status"] == "failed" and item["introduced"] is True
    assert item["confirmed_chunks"] == 64
    assert hub.collection_ids("another") == {doc}
    assert hub.collection_ids(kb.name) == ingest.ready_documents(kb) == {_id(old)}
    pool = vectors._pool(hub, "sig", CHUNK_POLICY, "text", 2)
    assert pool.confirmed_count(kb_id=kb.name, doc_id=doc, chunk_ids=keys) == 0
    await publish()
    assert load_run(kb)["state"] == "completed"
    assert ingest.ready_documents(kb) == {doc}
    assert pool.confirmed_count(kb_id=kb.name, doc_id=doc, chunk_ids=keys) == 65


@pytest.mark.asyncio
async def test_existing_library_read_failure_and_commit_compensation(books, monkeypatch):
    directory = books.base / "library"
    first = await books.service.unified_book_ingest(books.source, kb_name=directory.name)
    other = _write(books.source.parent / "later.md", "An unrelated second document")
    before = _summaries(books, directory.name)
    metadata = directory / "metadata.json"
    read_text = Path.read_text

    def deny(path, *args, **kwargs):
        if path == metadata:
            raise PermissionError("denied")
        return read_text(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", deny)
        with pytest.raises(ValueError, match="metadata.json"):
            await books.service.unified_book_ingest(other, kb_name=directory.name)
    assert books.hub.collection_ids(directory.name) == {first.doc_id}
    with monkeypatch.context() as patch:
        patch.setattr(ingest, "_commit_receipt", Mock(side_effect=OSError("late failure")))
        with pytest.raises(OSError, match="late failure"):
            await books.service.unified_book_ingest(other, kb_name=directory.name)
    assert _summaries(books, directory.name) == before
    assert native_search._published(books.hub, books.base, directory.name) == {first.doc_id}
    retry = await books.service.unified_book_ingest(other, kb_name=directory.name)
    assert ingest.ready_documents(directory) == {first.doc_id, retry.doc_id}
