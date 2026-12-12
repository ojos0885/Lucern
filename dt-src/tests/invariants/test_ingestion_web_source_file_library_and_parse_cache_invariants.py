"""Audit 9, Track D. Exercise persisted generations, not just returned counters."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from deeptutor.knowledge import add_documents as documents
from deeptutor.knowledge.manager import KnowledgeBaseManager
from deeptutor.multi_user.context import get_current_user
from deeptutor.services.parsing import cache, service, signature
from deeptutor.services.storage.file_library import FileLibraryStore
from deeptutor.services.web_source import crawler, robots, sync
from deeptutor.services.web_source.repository import SQLiteWebSourceSyncRepository
from deeptutor.tools import web_fetch

SITE = "https://docs.example/"


def page(relative, body):
    return crawler.CrawledPage(
        SITE + relative, relative or "Home", body, hashlib.sha256(body.encode()).hexdigest()
    )


def crawl(*pages, **kwargs):
    return crawler.CrawlResult(
        pages=list(pages),
        navigation_links=crawler._infer_navigation(list(pages), SITE),
        navigation_kind="inferred",
        **kwargs,
    )


@pytest.fixture
def library(tmp_path, mu_isolated_root, monkeypatch):
    base = tmp_path / "kbs"
    manager = KnowledgeBaseManager(base_dir=str(base))
    kb = base / "kb"
    (kb / "raw").mkdir(parents=True)
    manager.register_knowledge_base("kb")
    manager.add_web_source("kb", SITE)
    repo = SQLiteWebSourceSyncRepository(tmp_path / "jobs.db")

    def read():
        return manager.get_web_sources("kb")[0]

    async def run(result, **kwargs):
        monkeypatch.setattr(crawler, "crawl_docs_site", AsyncMock(return_value=result))
        return await sync.sync_source("kb", read(), base_dir=str(base), repository=repo, **kwargs)

    def raw():
        return {
            p.relative_to(kb / "raw").as_posix(): p.read_bytes() for p in (kb / "raw").rglob("*.md")
        }

    return SimpleNamespace(
        kb=kb,
        run=run,
        read=read,
        raw=raw,
        repo=repo,
        key=(get_current_user().id, "kb", read()["id"]),
    )


@pytest.fixture
def indexed(library, monkeypatch):
    async def index(*, source_files, **kwargs):
        assert all(
            Path(p).is_file() and not Path(p).is_relative_to(library.kb / "raw")
            for p in source_files
        )
        return len(source_files)

    monkeypatch.setattr(documents, "add_documents", index)
    return library


@pytest.mark.asyncio
async def test_native_receipt_remains_readable_after_candidate_cleanup(library, monkeypatch):
    from deeptutor.services.doc_hub.catalog import DocumentHub
    from deeptutor.services.doc_hub.ingest import ready_documents

    first = page("intro", "# Native\n\nOriginal generation")
    second = page("intro", "# Native\n\nUpdated generation")
    for item in (first, second):
        outcome = await library.run(crawl(item))
        assert outcome.ok, outcome.error
        assert not list(library.kb.glob(".web-*"))
        hub = DocumentHub.for_kb(library.kb)
        doc = item.content_hash[:16]
        assert ready_documents(library.kb) == hub.collection_ids("kb") == {doc}
        assert "generation" in str(hub.extraction(doc).units)
        assert hub.resolve_raw(doc).read_bytes() == item.markdown.encode()
    real_switch = sync._switch

    def fail_after_switch(*args):
        real_switch(*args)
        raise OSError("late failure")

    verified = library.raw()
    with monkeypatch.context() as patch:
        patch.setattr(sync, "_switch", fail_after_switch)
        failed = await library.run(crawl(page("next", "replacement body")))
        assert not failed.ok and "late failure" in failed.error
    assert ready_documents(library.kb) == hub.collection_ids("kb") == {doc}
    assert hub.resolve_raw(doc).read_bytes() == second.markdown.encode()
    assert library.raw() == verified
    assert not list(library.kb.glob(".web-*"))
    removed = await library.run(crawl(outcomes={second.url: "410"}, exhausted=False))
    assert removed.ok and removed.pages_removed == 1
    assert not library.raw() and not ready_documents(library.kb) and not hub.collection_ids("kb")
    assert not (library.kb / ".indexing-run.json").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("cause", ["timeout", "limit", "depth", "robots"])
async def test_partial_traversal_retains_unseen_bytes_hash_and_navigation(indexed, cause):
    lib = indexed
    intro = page("intro", "only known copy")
    assert (await lib.run(crawl(page("", "old home"), intro))).ok
    original = lib.read()
    key = next(k for k, u in original["page_urls"].items() if u == intro.url)
    options = {"limit": {"max_pages": 1}, "depth": {"max_depth": 0}}.get(cause, {})
    result = crawl(page("", "new home"))
    if not options:
        result.outcomes[intro.url] = cause
        result.errors.append(f"{intro.url}: {cause}")
    outcome = await lib.run(result, **options)
    assert outcome.ok and outcome.partial and outcome.error and outcome.warnings
    assert outcome.pages_removed == 0 and outcome.pages_updated == 1
    state = lib.read()
    assert state["last_sync_status"] == "partial" and state["page_count"] == 2
    assert state["page_hashes"][key] == intro.content_hash
    assert lib.raw()[key] == b"only known copy"
    assert any(
        n["file_path"] == key for n in crawler._navigation_nodes(state["navigation"]["nodes"])
    )
    recovered = await lib.run(crawl(page("", "new home"), intro))
    assert recovered.ok and not recovered.partial and recovered.pages_unchanged == 2


@pytest.mark.asyncio
async def test_partial_deletes_only_confirmed_gone(indexed):
    gone, unseen = page("gone", "obsolete"), page("stay", "keep")
    home = page("", "home")
    assert (await indexed.run(crawl(home, gone, unseen))).ok
    outcome = await indexed.run(
        crawl(home, outcomes={gone.url: "410", unseen.url: "timeout"}, exhausted=False)
    )
    assert outcome.ok and outcome.partial and outcome.pages_removed == 1
    assert set(indexed.raw().values()) == {b"keep", b"home"}
    state = indexed.read()
    assert gone.url not in state["page_urls"].values()
    assert gone.url not in str(state["navigation"])


@pytest.mark.asyncio
async def test_url_keys_survive_reverse_order_duplicates_and_casefold(indexed):
    pages = [page(url, "body:" + url) for url in ("", "index", "a", "a/", "A", "B", "b")]
    assert (await indexed.run(crawl(pages[1]))).ok
    original = indexed.read()["page_urls"]
    assert (await indexed.run(crawl(*pages, pages[0]))).ok
    state = indexed.read()
    mapping = state["page_urls"]
    assert original.items() <= mapping.items()
    assert len({k.casefold() for k in mapping}) == len(pages) == len(indexed.raw())
    assert set(mapping) == set(state["saved_hashes"]) == set(state["page_hashes"])
    reverse = await indexed.run(crawl(*reversed(pages)))
    assert reverse.pages_unchanged == len(pages) and indexed.read()["page_urls"] == mapping
    for key, address in mapping.items():
        assert indexed.raw()[key] == ("body:" + address[len(SITE) :]).encode()
    nodes = crawler._navigation_nodes(indexed.read()["navigation"]["nodes"])
    assert {n["file_path"] for n in nodes} == mapping.keys()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fault",
    ["write", "index", "short", "rename", "delete", "manifest", "lost_delete", "lost_manifest"],
)
async def test_generation_failure_restores_raw_and_retries_remote_reversion(
    indexed, monkeypatch, fault
):
    lib = indexed
    original = crawl(page("a", "AAAA"), page("b", "BBBB"))
    assert (await lib.run(original)).ok
    before, state = lib.raw(), lib.read()
    a, b = sorted(before)
    with monkeypatch.context() as patch:
        if fault == "write":
            write = Path.write_bytes

            def fail_write(path, data):
                if data == b"NEW":
                    raise OSError("candidate full")
                return write(path, data)

            patch.setattr(Path, "write_bytes", fail_write)
        elif fault in {"index", "short"}:

            async def fail_index(**kwargs):
                assert lib.raw() == before and lib.read() == state
                if fault == "index":
                    raise RuntimeError("provider unavailable")
                return 0

            patch.setattr(documents, "add_documents", fail_index)
        else:
            replace = os.replace
            stage = fault.removeprefix("lost_")
            trigger = {
                "delete": lib.kb / "raw" / b,
                "rename": lib.kb / "raw" / a,
                "manifest": lib.kb / "metadata.json",
            }[stage]

            def fail_replace(src, dst):
                if (Path(src) if stage == "delete" else Path(dst)) == trigger:
                    patch.setattr(os, "replace", replace)
                    if fault.startswith("lost_"):
                        replace(src, dst)
                    raise OSError("rename interrupted")
                return replace(src, dst)

            patch.setattr(os, "replace", fail_replace)
        outcome = await lib.run(crawl(page("a", "CHANGED"), page("c", "NEW")))
        assert not outcome.ok
    assert lib.raw() == before
    metadata = json.loads((lib.kb / "metadata.json").read_bytes())
    assert metadata["file_hashes"] == state["saved_hashes"]
    assert not list(lib.kb.glob(".web-*"))
    for field in ("page_hashes", "saved_hashes", "page_urls", "navigation"):
        assert lib.read()[field] == state[field]
    # A damaged local copy must be repaired even after the remote rolls back.
    (lib.kb / "raw" / a).write_bytes(b"XXXX")
    restored = await lib.run(original)
    assert restored.ok and restored.pages_updated == 1 and lib.raw() == before


@pytest.mark.asyncio
@pytest.mark.parametrize("race", ["takeover", "cancel", "manual", "late_error", "cancel_new"])
async def test_only_current_owner_can_publish_after_index_await(indexed, monkeypatch, race):
    lib = indexed
    repo = lib.repo
    now = [100]
    monkeypatch.setattr(repo, "_now_ms", lambda: now[0])
    old = repo.claim(repo.ensure_source(lib.key), runner_id="A", lease_until_ms=110)
    assert old
    assert (await lib.run(crawl(page("", "original")))).ok
    reached, resume = asyncio.Event(), asyncio.Event()

    async def slow_index(*, source_files, **kwargs):
        if any(Path(p).read_bytes() == b"old task" for p in source_files):
            reached.set()
            await resume.wait()
            if race == "late_error":
                raise RuntimeError("old task failed")
        return len(source_files)

    monkeypatch.setattr(documents, "add_documents", slow_index)
    late = asyncio.create_task(
        lib.run(crawl(page("", "old task")), lease=None if race == "manual" else old)
    )
    await asyncio.wait_for(reached.wait(), 5)
    if race == "cancel":
        assert repo.request_cancel(lib.key)
    elif race == "manual":
        assert (await lib.run(crawl(page("", "manual winner")))).ok
    else:
        now[0] = 111
        new = repo.claim(old, runner_id="B", lease_until_ms=150)
        assert new and (await lib.run(crawl(page("", "winner")), lease=new)).ok
        if race == "cancel_new":
            assert repo.request_cancel(lib.key)
    before = (lib.raw(), (lib.kb / "metadata.json").read_bytes(), repo.get(lib.key))
    resume.set()
    assert not (await late).ok
    assert before == (lib.raw(), (lib.kb / "metadata.json").read_bytes(), repo.get(lib.key))
    assert not list(lib.kb.glob(".web-*"))


@pytest.mark.asyncio
async def test_lease_expiring_inside_switch_undoes_all_replacements(indexed, monkeypatch):
    lib = indexed
    assert (await lib.run(crawl(page("", "safe")))).ok
    now = [0]
    monkeypatch.setattr(lib.repo, "_now_ms", lambda: now[0])
    lease = lib.repo.claim(lib.repo.ensure_source(lib.key), runner_id="A", lease_until_ms=10)
    original = sync._switch

    def expire(*args):
        original(*args)
        now[0] = 11

    monkeypatch.setattr(sync, "_switch", expire)
    before = lib.read(), lib.raw()
    assert not (await lib.run(crawl(page("", "stale")), lease=lease)).ok
    assert (lib.read(), lib.raw()) == before


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setattr(robots, "DEFAULT_REQUEST_INTERVAL_S", 0)
    monkeypatch.setattr(crawler, "_MAX_RETRIES", 0)
    for module in (crawler, robots):
        monkeypatch.setattr(module, "_is_disallowed_host", lambda host: False)

    async def run(pages, start="", **kwargs):
        requests = []

        def respond(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            requests.append(str(request.url))
            response = pages.get(str(request.url)[len(SITE) :], 404)
            if response == "timeout":
                raise httpx.ReadTimeout("timeout")
            if isinstance(response, tuple):
                return httpx.Response(302, headers={"location": response[0]})
            if isinstance(response, int):
                return httpx.Response(response)
            return httpx.Response(200, text=response)

        result = await crawler.crawl_docs_site(
            SITE + start,
            client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(respond)),
            **kwargs,
        )
        return result, requests

    return run


@pytest.mark.asyncio
async def test_redirect_rebases_links_images_and_limits_parent_and_other_origin(site):
    html = """<html><body><main><h1>Docs</h1>
    <a href="child?q=1#part">Child</a><a href="../bad">Parent</a>
    <a href="escape">External redirect</a><img src="fig.png" alt="diagram">
    </main></body></html>"""
    result, requested = await site(
        {
            "docs": ("/docs/",),
            "docs/": html,
            "docs/child?q=1": "child",
            "docs/escape": ("https://other.example/escape",),
        },
        start="docs",
    )
    assert requested == [SITE + s for s in ("docs", "docs/", "docs/child?q=1", "docs/escape")]
    assert SITE + "docs/fig.png" in result.pages[0].markdown
    assert SITE + "docs/child?q=1#part" in result.pages[0].markdown
    assert result.partial and not result.exhausted and len(result.pages) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["timeout", 410, 404, "depth limit", "page limit"])
async def test_real_frontier_reports_each_missing_url(site, status):
    bounds = {"depth limit": {"max_depth": 0}, "page limit": {"max_pages": 1}}.get(status, {})
    result, _ = await site({"": '<a href="/two">next</a>', "two": status}, **bounds)
    assert not result.exhausted and result.partial and len(result.pages) == 1
    assert result.outcomes[SITE] == "ok"
    assert result.outcomes[SITE + "two"] == ("ReadTimeout" if status == "timeout" else str(status))


@pytest.mark.asyncio
async def test_byte_truncated_response_cannot_replace_complete_body(indexed):
    home = page("", "Complete")
    assert (await indexed.run(crawl(home))).ok
    partial = crawler.CrawledPage(SITE, "Home", "Co", "other", bytes_truncated=True)
    outcome = await indexed.run(crawl(partial))
    assert outcome.partial and outcome.pages_updated == 0
    assert list(indexed.raw().values()) == [b"Complete"]


@pytest.mark.asyncio
async def test_task_cancellation_after_provider_suppression_never_reaches_switch(
    indexed, monkeypatch
):
    lib = indexed
    assert (await lib.run(crawl(page("", "initial")))).ok
    old = lib.read(), lib.raw()

    async def cancelled(**kwargs):
        asyncio.current_task().cancel()
        try:
            await asyncio.sleep(0)
        except asyncio.CancelledError:
            return 1

    monkeypatch.setattr(documents, "add_documents", cancelled)
    with pytest.raises(asyncio.CancelledError):
        await asyncio.create_task(lib.run(crawl(page("", "must not publish"))))
    assert (lib.read(), lib.raw()) == old


@pytest.mark.asyncio
async def test_scheduler_cannot_cancel_replacement_claim(library, monkeypatch):
    from deeptutor.services.web_source import scheduler

    repo = library.repo
    now = [1]
    monkeypatch.setattr(repo, "_now_ms", lambda: now[0])
    monkeypatch.setattr(scheduler, "_now_ms", lambda: now[0])
    worker = scheduler.WebSourceSyncScheduler(
        repository=repo, manager_factory=lambda: SimpleNamespace(base_dir=library.kb.parent)
    )
    worker._sources[library.key] = library.read()
    replacements = []

    async def replace(*, repository, lease, check_cancelled, **kwargs):
        assert repository is repo
        check_cancelled()
        now[0] = lease.lease_until_ms + 1
        replacements.append(repo.claim(lease, runner_id="B", lease_until_ms=now[0] + 1000))
        assert repo.request_cancel(library.key)
        return sync.WebSyncResult(ok=True)

    monkeypatch.setattr(sync, "sync_source", replace)
    await worker._run_job(repo.ensure_source(library.key))
    current = repo.get(library.key)
    assert replacements and current.runner_id == "B" and current.cancel_requested
    assert current.state == "running"


class Chunks:
    def __init__(self, chunks, charset="utf-8"):
        self.chunks = chunks
        self.headers = {"content-type": "text/plain; charset=" + charset}

    async def aiter_bytes(self):
        for chunk in self.chunks:
            yield chunk


@pytest.mark.asyncio
@pytest.mark.parametrize("encoding", ["utf-8", "gbk"])
async def test_raw_byte_boundary_probe_and_incremental_decode(encoding):
    data = "文".encode(encoding)
    chunks = [b"a" + data[:1], data[1:], b""]
    limit = len(data) + 1
    for stream, cap, expected in (
        (chunks, limit, ("a文", False)),
        (chunks + [b"x"], limit, ("a文", True)),
        (chunks, limit - 1, ("a", True)),
        ([b"a" + data + b"x" * 2_000_000], limit, ("a文", True)),
    ):
        assert await web_fetch._read_limited(Chunks(stream, encoding), cap) == expected


@pytest.mark.asyncio
async def test_byte_and_char_flags_and_heading_describe_saved_prefix(site, monkeypatch):
    monkeypatch.setattr(web_fetch, "MAX_RESPONSE_BYTES", 5)
    outcome = await web_fetch.fetch_url_as_markdown(
        SITE,
        client_factory=lambda **kw: httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, content=b"abcdef"))
        ),
        host_validator=lambda host: False,
    )
    assert (
        outcome.ok and outcome.partial and outcome.bytes_truncated and not outcome.chars_truncated
    )
    assert outcome.markdown == "abcde\n…[truncated]"
    assert outcome.saved_hash == hashlib.sha256(outcome.markdown.encode()).hexdigest()
    monkeypatch.setattr(crawler, "DEFAULT_MAX_CHARS", 18)
    first, _ = await site({"": "<main><h1>Start</h1><p>" + "x" * 50 + "</p><h2>Tail</h2></main>"})
    other, _ = await site({"": "<main><h1>Start</h1><p>" + "x" * 50 + "</p><h2>Other</h2></main>"})
    p, q = first.pages[0], other.pages[0]
    assert p.truncated and p.chars_truncated and not p.bytes_truncated and first.partial
    assert p.content_hash != q.content_hash and p.saved_hash == q.saved_hash
    assert p.title == "Start" and [h["text"] for h in p.headings] == ["Start"]
    monkeypatch.setattr(crawler, "MAX_RESPONSE_BYTES", 5)
    limited, _ = await site({"": "abcde文"})
    assert limited.pages[0].bytes_truncated and "�" not in limited.pages[0].markdown


@pytest.mark.asyncio
@pytest.mark.parametrize("damage", [None, b"bad", b"BAD DATA"])
async def test_file_library_reupload_repairs_one_entity_across_stores(tmp_path, damage):
    root, db = tmp_path / "files", tmp_path / "library.db"
    stores = [FileLibraryStore(db, root), FileLibraryStore(db, root)]
    data = b"original"
    first = await stores[0].add_file(data=data, filename="a.md")
    path = root / first["library_path"]
    if damage is None:
        path.unlink()
    else:
        path.write_bytes(damage)
    results = await asyncio.gather(
        *(stores[i % 2].add_file(data=data, filename=f"copy{i}.txt") for i in range(8))
    )
    assert all(result == first for result in results)
    assert list(root.iterdir()) == [path]
    assert path.read_bytes() == data
    assert len(await stores[1].list_files()) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("committed", [False, True])
async def test_library_unknown_commit_rechecks_references_before_cleanup(
    tmp_path, monkeypatch, committed
):
    root = tmp_path / "files"
    store = FileLibraryStore(tmp_path / "library.db", root)
    connect = store._connect

    @contextmanager
    def inject():
        with connect() as conn:

            def fail_commit():
                if committed:
                    conn.commit()
                raise sqlite3.OperationalError("commit interrupted")

            yield SimpleNamespace(execute=conn.execute, commit=fail_commit)

    with monkeypatch.context() as patch:
        patch.setattr(store, "_connect", inject)
        with pytest.raises(sqlite3.OperationalError, match="commit interrupted"):
            await store.add_file(data=b"safe", filename="a.md")
    rows = await store.list_files()
    assert len(rows) == int(committed) == len(list(root.iterdir()))
    if committed:
        assert (root / rows[0]["library_path"]).read_bytes() == b"safe"


class Parser:
    name = "fixture"
    needs_local_models = False

    def __init__(self, structure):
        self.structure = structure
        self.calls = 0

    def supported_formats(self):
        return frozenset({".md"})

    def signature(self, config):
        return signature.ParserSignature.build(self.name, "1", {})

    def resolve_config(self):
        return {}

    def is_ready(self, config):
        return SimpleNamespace(ready=True)

    def parse(self, source_path, workdir, **kwargs):
        self.calls += 1
        (workdir / "doc.md").write_text("usable", encoding="utf-8")
        if self.structure is not None:
            (workdir / "doc_content_list.json").write_bytes(self.structure)


@pytest.mark.parametrize("structure", [b"{", b"{}", b"[]", b'[null,42,{},{"text":""}]', None])
def test_degraded_cache_does_not_certify_broken_structure(tmp_path, monkeypatch, structure):
    parser = Parser(structure)
    monkeypatch.setattr(service, "get_parser", lambda name: parser)
    source = tmp_path / "doc.md"
    source.write_text("source", encoding="utf-8")
    root = tmp_path / "cache"
    for _ in range(2):
        result = service.ParseService(root).parse(source, engine="fixture")
        assert result.markdown == "usable" and result.blocks is None
        manifest = cache.read_manifest(result.workdir)
        assert manifest["content_mode"] == "text_only"
        assert "content_list_sha256" not in manifest
        assert not list(result.workdir.rglob("*_content_list.json"))
        if structure is not None:
            assert manifest["degraded_reason"] == "invalid_content_list"
            assert next(result.workdir.glob("*.invalid-*")).read_bytes() == structure
        digest = cache.source_digest_from_path(source)
        assert cache.lookup_best_ready(digest, cache_roots=[root]) == result.workdir
    assert parser.calls == 1


def test_post_verification_tamper_never_degrades_to_markdown(tmp_path, monkeypatch):
    parser = Parser(b'[{"text":"verified"}]')
    monkeypatch.setattr(service, "get_parser", lambda name: parser)
    source = tmp_path / "doc.md"
    source.write_text("source", encoding="utf-8")
    root = tmp_path / "cache"
    result = service.ParseService(root).parse(source, engine="fixture")
    (result.workdir / "doc_content_list.json").write_bytes(b'[{"text":"tampered"}]')
    with pytest.raises(ValueError, match="Invalid structured"):
        cache.load_ir(result.workdir)
    assert (
        cache.lookup_best_ready(cache.source_digest_from_path(source), cache_roots=[root]) is None
    )
    assert service.ParseService(root).parse(source, engine="fixture").blocks == [
        {"text": "verified"}
    ]
    assert parser.calls == 2
