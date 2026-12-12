"""Local-only regression cases for import/export fidelity and KB publication fences."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zipfile import ZipFile

from fastapi import HTTPException, UploadFile
import pytest

from deeptutor.api.contracts.responses.practice import (
    ImportPreviewResponse,
    SyncToObsidianVaultEndpointResponse,
)
from deeptutor.api.routers import imports
from deeptutor.api.routers.knowledge import files
from deeptutor.api.routers.practice import growth_routes
from deeptutor.knowledge import lifecycle
from deeptutor.knowledge.indexing_run import IndexingRun, request_cancel
from deeptutor.knowledge.manager import KnowledgeBaseManager
from deeptutor.knowledge.progress_tracker import ProgressTracker
from deeptutor.multi_user.paths import local_admin_user
from deeptutor.services.github_source import sync
from deeptutor.services.github_source.sync_service import GitHubSourceSyncService
from deeptutor.services.notebook.service import NotebookManager, RecordType
from deeptutor.services.practice import ecosystem_sync as obsidian
from deeptutor.services.practice.importing import preview
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.practice.sync_identity import entry_sync_key
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _deck(size, keys=None, reviews=()):
    buf = BytesIO()
    db = sqlite3.connect(":memory:")
    try:
        db.executescript("""
            CREATE TABLE notes(id INTEGER PRIMARY KEY, guid TEXT, flds TEXT, tags TEXT);
            CREATE TABLE cards(id INTEGER PRIMARY KEY, nid INTEGER);
            CREATE TABLE revlog(id INTEGER PRIMARY KEY, cid INTEGER, ease INTEGER,
                                ivl INTEGER, lastIvl INTEGER, factor INTEGER, time INTEGER, type INTEGER);
        """)
        for i in range(1, size + 1):
            tag = f"lucern::sk_{keys[i]}" if keys and i in keys else ""
            db.execute("INSERT INTO notes VALUES(?,?,?,?)", (i, f"g{i}", f"Q{i}\x1fA{i}", tag))
            db.execute("INSERT INTO cards VALUES(?,?)", (i, i))
        db.executemany("INSERT INTO revlog VALUES(?,?,3,1,1,2500,500,1)", reviews)
        with ZipFile(buf, "w") as archive:
            archive.writestr("collection.anki2", db.serialize())
    finally:
        db.close()
    return buf.getvalue()


@pytest.fixture
def practice(tmp_path, monkeypatch):
    store = SQLiteSessionStore(tmp_path / "practice.db")
    monkeypatch.setattr(growth_routes, "get_sqlite_session_store", lambda: store)
    bank = PracticeStore(store.db_path)
    with bank.connect() as conn:
        initialize_practice(conn)
    return bank


async def _preview_response(data):
    response = await growth_routes.import_preview(
        UploadFile(file=BytesIO(data), filename="deck.apkg"), "bank", "",
    )
    return ImportPreviewResponse.model_validate(response).model_dump(exclude_unset=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [499, 500, 501, 503])
async def test_apkg_source_count_survives_the_wire_model(practice, size):
    data = _deck(size)
    parsed = preview(data, "deck.apkg")
    response = await _preview_response(data)
    assert response["token"] and response["total"] == size
    assert response["valid"] == len(parsed["questions"]) == min(size, 500)
    for result in (parsed, response):
        assert result["source_total"] == size
        assert result["truncated"] is (size > 500)
        assert result["omitted_count"] == max(0, size - 500)
        assert result["match_only_count"] == 0
        assert bool(result["warnings"]) is (size > 500)
    assert parsed["warnings"] == response["warnings"]


@pytest.mark.asyncio
async def test_local_matches_at_both_ends_do_not_spend_new_slots(practice):
    seed = preview(_deck(1), "seed.apkg")["questions"][0]
    practice.commit_import(practice.stage_import("seed", "bank", [seed]))
    key = entry_sync_key({**seed, "origin_ref": "practice-import"})
    data = _deck(503, {1: key, 503: key}, [(1730000000000, 503)])
    result = await _preview_response(data)
    assert result["valid"] == 502
    assert result["match_only_count"] == 2
    assert result["omitted_count"] == 1 and result["warnings"]
    saved = practice.commit_import(result["token"])
    assert (saved["created"], saved["duplicates"], saved["revlog_imported"]) == (500, 2, 1)
    assert practice.commit_import(result["token"]) == saved


@pytest.mark.asyncio
async def test_large_review_history_cannot_starve_another_note(practice):
    data = _deck(2, reviews=[(i, 1) for i in range(1, 5002)] + [(6000, 2)])
    result = await _preview_response(data)
    assert result["revlog_cards_detected"] == 2
    assert result["revlog_omitted_count"] == 1 and result["omitted_count"] == 0
    assert result["truncated"] and any("5000" in w for w in result["warnings"])
    first, second = result["samples"]
    assert len(first["anki_revlog_events"]) == 5000
    assert first["anki_revlog_events"][0]["rev_ms"] == 2
    assert second["anki_revlog_events"][0]["rev_ms"] == 6000


def test_obsidian_owners_short_slug_foreign_note_and_material_limit(tmp_path, monkeypatch):
    rows = [{"kc_tag": k, "question": "question " + k} for k in ("a/b", "a:b")]
    monkeypatch.setattr(obsidian, "load_export_rows", lambda *a, **kw: rows)
    mats = [SimpleNamespace(material_id=f"id{i}", title="Shared") for i in range(51)]
    store = SimpleNamespace(
        list_materials=lambda: mats + [mats[0]],
        annotations=lambda mid: [SimpleNamespace(locator=3, note="note " + mid)],
    )

    def export(mid=""):
        value = obsidian.sync_to_obsidian_vault(
            tmp_path / "test.db", vault_path=str(tmp_path), reading_store=store,
            material_id=mid, catalog=object(),
        )
        return SyncToObsidianVaultEndpointResponse.model_validate(value).model_dump()

    first = export()
    assert first["files_count"] == len(set(first["written_files"])) == 52
    assert {reason["reason"] for reason in first["skipped"]} == {"material_limit", "duplicate_material"}
    initial = {name: (tmp_path / name).read_bytes() for name in first["written_files"]}
    assert export()["written_files"] == list(initial)
    assert all((tmp_path / name).read_bytes() == value for name, value in initial.items())
    for key in ("a/b", "a:b"):
        assert sum(("question " + key).encode() in value for value in initial.values()) == 1
    for i in (0, 1):
        assert sum(f"note id{i}\n".encode() in value for value in initial.values()) == 1
    foreign = tmp_path / first["written_files"][0]
    foreign.write_text(f"---\nsource: Other\n---\n{obsidian.TARN_FENCE_START}\nkeep\n"
                       f"{obsidian.TARN_FENCE_END}\n", encoding="utf-8")
    before = foreign.read_bytes()
    again = export()
    assert again["warnings"] and again["files_count"] == 52
    assert first["written_files"][0] not in again["written_files"]
    assert export()["written_files"] == again["written_files"]
    assert foreign.read_bytes() == before
    rows.clear()
    only = export("id50")
    assert only["materials_count"] == only["files_count"] == 1
    assert "note id50" in (tmp_path / only["written_files"][0]).read_text(encoding="utf-8")


def test_notebook_keeps_markdown_questions_and_only_public_citation_fields(tmp_path):
    store = NotebookManager(base_dir=str(tmp_path))
    notebook_id = store.create_notebook("Mechanics")["id"]
    question = "Find $a$.\n\n$$F = ma$$"
    for query, output in ((question, "Divide by mass."), ("Only $x^2$", ""), ("Same", "Same")):
        store.add_record(
            notebook_ids=[notebook_id], title="Card", record_type=RecordType.CHAT,
            user_query=query, output=output, summary="",
            metadata={"source_title": "Physics", "page": 9, "internal_path": "NEVER_EXPORT"},
        )
    markdown = store.export_markdown(notebook_id)
    assert question in markdown and "Only $x^2$" in markdown
    assert markdown.count("Same") == 1 and markdown.index(question) < markdown.index("Divide")
    assert "Physics" in markdown and "p. 9" in markdown and "NEVER_EXPORT" not in markdown


def _chat(count, name="history"):
    return {
        "external_id": name, "created_at": 1, "updated_at": 2,
        "messages": [{"role": "user", "content": str(i)} for i in range(count)]
        + [{"role": "assistant", "content": "  \n"}],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [9999, 10000, 10001])
async def test_history_checks_nonempty_rows_before_any_write(tmp_path, monkeypatch, count):
    store = SQLiteSessionStore(tmp_path / "history.db")
    monkeypatch.setattr(imports, "get_sqlite_session_store", lambda: store)

    async def upload(*sessions):
        payload = imports.ChatHistoryImportRequest(source="codex", sessions=list(sessions))
        return await imports.import_chat_history(payload)

    sid = imports.make_imported_session_id("codex", "history")
    if count <= 10000:
        assert (await upload(_chat(count)))["imported"] == 1
        messages = await store.get_messages(sid)
        assert len(messages) == count and messages[-1]["content"] == str(count - 1)
    else:
        await upload(_chat(2))
        await store.add_message(sid, "assistant", "local edit")
        with pytest.raises(HTTPException) as rejected:
            await upload(_chat(1, "first"), _chat(count))
        assert rejected.value.status_code == 413
        assert rejected.value.detail["actual"] == count and rejected.value.detail["limit"] == 10000
        assert await store.get_session(imports.make_imported_session_id("codex", "first")) is None
        assert (await store.get_messages(sid))[-1]["content"] == "local edit"


@pytest.fixture
def kb(tmp_path):
    manager = KnowledgeBaseManager(base_dir=str(tmp_path))
    directory = tmp_path / "kb"
    (directory / "raw").mkdir(parents=True)
    manager.register_knowledge_base("kb")
    return manager, directory


def test_delete_invalidates_before_drain_and_same_name_never_admits_old_work(kb):
    manager, directory = kb
    delayed = IndexingRun(directory, [], task_id="late")
    tracker = ProgressTracker("kb", directory.parent)
    tracker.task_id = "first"
    epoch = lifecycle.generation(directory)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with IndexingRun(directory, [], task_id="first") as run:
            run.phase("parsing")
            before = run.path.read_bytes()
            deleting = pool.submit(manager.delete_knowledge_base, "kb", confirm=True)
            deadline = time.monotonic() + 3
            while lifecycle.generation(directory) == epoch and time.monotonic() < deadline:
                time.sleep(0.005)
            assert lifecycle.generation(directory) != epoch
            assert not deleting.done() and directory.is_dir()
            with pytest.raises(lifecycle.IndexingCancelled):
                run.phase("publishing")
            run.finish("completed")
            assert run.path.read_bytes() == before
            assert not request_cancel(directory, "first")
            assert not tracker._save_progress({"status": "running"})
        assert deleting.result(timeout=5)
    assert not directory.exists()
    run.finish("failed")
    with pytest.raises(lifecycle.IndexingCancelled):
        run.phase("completed")
    assert not tracker._save_progress({"status": "failed"})
    assert not directory.exists()
    (directory / "raw").mkdir(parents=True)
    manager.register_knowledge_base("kb")
    with pytest.raises(lifecycle.IndexingCancelled):
        with delayed:
            pytest.fail("stale worker acquired the replacement library")
    with IndexingRun(directory, [], task_id="first") as replacement:
        initial = replacement.path.read_bytes()
        run.finish("failed")
        assert not tracker._save_progress({"status": "running"})
        assert replacement.path.read_bytes() == initial
        replacement.finish("completed")


@pytest.mark.parametrize("lost", ["missing", "different_owner"])
def test_journal_must_exist_and_belong_to_this_exact_run(kb, lost):
    _, directory = kb
    with IndexingRun(directory, [], task_id="same") as run:
        if lost == "missing":
            run.path.unlink()
        else:
            run.path.write_text(json.dumps({**run.data, "owner": "different"}), encoding="utf-8")
        before = run.path.read_bytes() if run.path.exists() else None
        with pytest.raises(lifecycle.IndexingCancelled):
            run.phase("embedding")
        with pytest.raises(lifecycle.IndexingCancelled):
            run.document(directory / "raw" / "file.md", "parsed")
        with pytest.raises(lifecycle.IndexingCancelled):
            run.set_candidate_storage(directory / "candidate")
        run.finish("completed")
    assert (run.path.read_bytes() if run.path.exists() else None) == before


def test_busy_delete_returns_retryable_conflict_until_holder_exits(kb, monkeypatch):
    manager, directory = kb
    monkeypatch.setattr(lifecycle, "DELETE_TIMEOUT", 0.02)
    monkeypatch.setattr(files, "_writable_kb", lambda name: (manager, name, directory))
    with IndexingRun(directory, []) as run:
        with pytest.raises(HTTPException) as busy:
            files._delete_kb("kb")
        assert busy.value.status_code == 409 and busy.value.detail["code"] == "kb_busy"
        assert directory.exists()
        with pytest.raises(lifecycle.IndexingCancelled):
            run.check()
    assert files._delete_kb("kb")["message"]
    assert not directory.exists()


@pytest.fixture
def mirror(kb):
    manager, directory = kb
    source = manager.add_github_source("kb", "owner/repo")
    manager.update_github_source_state("kb", source["id"], last_synced_sha="old")
    for name in ("one.md", "two.md", "local.md"):
        (directory / "raw" / name).write_bytes(b"old")
    (directory / "usable-index").write_bytes(b"old-index")
    return manager, directory, manager.get_github_sources("kb")[0]


def _snapshot(directory):
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in (directory / "raw").rglob("*") if path.is_file()
    } | {"usable-index": (directory / "usable-index").read_bytes()}


class _Remote:
    def __init__(self, transfer):
        self.transfer = transfer
        self.calls = []

    async def get_latest_commit_sha(self, repo, branch):
        assert branch == "main"
        self.calls.append("probe")
        return "new"

    async def compare_commits(self, repo, old, new):
        assert (old, new) == ("old", "new")
        digest = hashlib.sha1(b"blob 3\0new", usedforsecurity=False).hexdigest()
        return [SimpleNamespace(path=name, status="modified", sha=digest)
                for name in ("one.md", "two.md")]

    async def download_file(self, repo, path, ref):
        assert ref == "new"
        self.calls.append(path)
        return await self.transfer(path)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["timeout", "remove", "recreate", "corrupt", "delete_kb"])
async def test_staged_transfer_failure_or_removal_cannot_publish(mirror, monkeypatch, failure):
    manager, directory, source = mirror
    before = _snapshot(directory)
    index = AsyncMock()
    monkeypatch.setattr(sync, "_index_files", index)

    async def transfer(path):
        assert _snapshot(directory) == before
        if path == "two.md":
            if failure == "timeout":
                raise TimeoutError("transfer timeout")
            if failure == "corrupt":
                return b"bad"
            if failure == "delete_kb":
                manager.delete_knowledge_base("kb", confirm=True)
            else:
                manager.remove_github_source("kb", source["id"])
                if failure == "recreate":
                    replacement = manager.add_github_source("kb", "owner/repo")
                    assert replacement["id"] == source["id"]
                    assert replacement["config_version"] != source["config_version"]
        return b"new"

    client = _Remote(transfer)
    result = await sync.sync_source("kb", source, base_dir=directory.parent, client=client)
    assert not result.ok and result.error
    assert client.calls == ["probe", "one.md", "two.md"]
    index.assert_not_called()
    assert not list(directory.parent.glob(".github-sync-*"))
    if failure == "delete_kb":
        assert not directory.exists()
        return
    assert _snapshot(directory) == before
    current = manager.get_github_sources("kb")
    if failure == "remove":
        assert not current
    elif failure == "recreate":
        assert current[0]["last_sync_status"] == "pending" and not current[0]["last_synced_sha"]
    else:
        assert current[0]["last_synced_sha"] == "old"
        assert current[0]["last_sync_status"] == "error"


@pytest.mark.asyncio
async def test_manual_and_periodic_sync_share_lease_and_publish_only_once(mirror, monkeypatch):
    manager, directory, source = mirror
    started, competing, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    published = []

    async def transfer(path):
        if path == "one.md":
            started.set()
            await release.wait()
        return b"new"

    async def index(name, paths, base_dir):
        assert sorted(Path(p).name for p in paths) == ["one.md", "two.md"]
        assert all(Path(p).read_bytes() == b"new" for p in paths)
        # Nested index operations reuse the same KB lease through to_thread.
        async with IndexingRun(directory, paths, task_id="publish") as run:
            run.phase("publishing")
            run.finish("completed")
        published.append(name)
        return 2

    client = _Remote(transfer)
    monkeypatch.setattr(sync, "_index_files", index)
    real_sync = sync.sync_source

    async def scheduled(**kwargs):
        competing.set()
        return await real_sync(**kwargs)

    monkeypatch.setattr(sync, "sync_source", scheduled)
    service = GitHubSourceSyncService(
        base_dir=str(directory.parent), owner=local_admin_user(), client=client,
    )
    manual = asyncio.create_task(real_sync("kb", source, base_dir=directory.parent, client=client))
    await asyncio.wait_for(started.wait(), 3)
    automatic = asyncio.create_task(service._sync_one_cycle())
    try:
        await asyncio.wait_for(competing.wait(), 3)
        assert client.calls == ["probe", "one.md"]
        assert not automatic.done()
    finally:
        release.set()
        result, _ = await asyncio.wait_for(asyncio.gather(manual, automatic), 5)
    assert result.ok and result.files_updated == 2
    assert published == ["kb"] and client.calls == ["probe", "one.md", "two.md"]
    assert manager.get_github_sources("kb")[0]["last_synced_sha"] == "new"
    assert (directory / "raw" / "local.md").read_bytes() == b"old"
    assert not list(directory.parent.glob(".github-sync-*"))


@pytest.mark.asyncio
async def test_queued_worker_never_runs_against_recreated_directory(kb, monkeypatch):
    from unittest.mock import Mock

    from deeptutor.api.routers.knowledge import tasks

    manager, directory = kb
    worker = AsyncMock()
    terminal = Mock()
    monkeypatch.setattr(tasks.TaskIDManager, "get_instance", lambda: terminal)
    monkeypatch.setattr(tasks, "get_task_stream_manager", lambda: terminal)
    dispatch = tasks.guard_index_job(worker, directory, "queued")
    manager.delete_knowledge_base("kb", confirm=True)
    (directory / "raw").mkdir(parents=True)
    manager.register_knowledge_base("kb")
    await dispatch()
    worker.assert_not_called()
    terminal.emit_failed.assert_called_once()
    assert not (directory / ".indexing-run.json").exists()


def test_cleanup_error_surfaces_as_503_then_allows_retry(kb, monkeypatch):
    manager, directory = kb
    monkeypatch.setattr(files, "_writable_kb", lambda name: (manager, name, directory))

    def blocked(*args):
        raise PermissionError("file in use")

    with monkeypatch.context() as patch:
        patch.setattr(manager, "_remove_drained_kb", blocked)
        with pytest.raises(HTTPException) as partial:
            files._delete_kb("kb")
    assert partial.value.status_code == 503
    assert partial.value.detail["code"] == "kb_cleanup_incomplete"
    assert directory.is_dir()
    assert files._delete_kb("kb")["message"]
    assert not directory.exists()


@pytest.mark.asyncio
async def test_full_tree_is_commit_pinned_and_missing_hash_blocks_publish(kb, monkeypatch):
    manager, directory = kb
    source = manager.add_github_source("kb", "owner/repo")
    index = AsyncMock()
    monkeypatch.setattr(sync, "_index_files", index)
    remote = SimpleNamespace(
        get_latest_commit_sha=AsyncMock(return_value="commit"),
        get_tree=AsyncMock(return_value=[SimpleNamespace(path="note.md", sha="")]),
        download_file=AsyncMock(return_value=b"short"),
    )
    result = await sync.sync_source("kb", source, base_dir=directory.parent, client=remote)
    assert not result.ok and "blob" in result.error
    assert remote.get_tree.await_args.args[1] == "commit"
    assert remote.download_file.await_args.args[-1] == "commit"
    assert not list((directory / "raw").iterdir())
    assert not list(directory.parent.glob(".github-sync-*"))
    index.assert_not_called()
