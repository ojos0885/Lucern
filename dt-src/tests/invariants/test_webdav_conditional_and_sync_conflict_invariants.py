"""Audit #8 pack 4. Conditional WebDAV, scoped rounds and causal merge invariants."""
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx
import pytest

from deeptutor.api import main
from deeptutor.api.routers import sync_engine
from deeptutor.api.routers.practice import ecosystem_routes
from deeptutor.services import deterministic_sync, sync_bundle
from deeptutor.services.practice import webdav_sync as dav
from deeptutor.services.practice.sync_identity import AmbiguousCard, legacy_sync_key
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.workspace.context import WorkspaceScope, workspace_context


pytestmark = pytest.mark.usefixtures("unlocked_test_vault")
BASE = "/api/question-notebook/practice/sync/webdav"


@pytest.fixture
def settings(tmp_path, monkeypatch):
    # Network-independent WebDAV server. Existing LAN/SSRF tests exercise the URL validator.
    monkeypatch.setattr(dav, "_validate_webdav_url", lambda url, **kw: url.rstrip("/") + "/")
    monkeypatch.setattr(dav, "get_path_service", lambda: SimpleNamespace(get_settings_dir=lambda: tmp_path))
    dav.save_webdav_config({"enabled": True, "base_url": "https://dav.example.org/"})
    return tmp_path / "chat.db"


def card(turn="one", origin="external_import"):
    return dict(origin_type=origin, origin_ref="same", turn_id=turn, question_id="q",
                question="a" * 190 + turn, explanation="keep", updated_at=10, created_at=5)


def seed(db, *entries):
    dav.merge_sync_snapshot(db, {"entries": list(entries or [card()])})
    return dav.export_sync_snapshot(db)


def remote(snapshot, tag='"strong"'):
    return httpx.Response(200, content=dav.pack_snapshot_gzip(snapshot)[0],
                          headers={"ETag": tag} if tag is not None else {})


def receipt(result):
    return {name: result[name] for name in ("generation", "round_id")}


def make_store(path):
    return deterministic_sync.DeterministicSyncStore(db_path=path, blobs_dir=path.parent / "blobs")


def merge(store, **items):
    return sync_bundle.merge_bundle(store, {"schema": sync_bundle.SCHEMA, **items},
                                    allowed_ids=None, user_id="local", workspace_id="")


@pytest.mark.asyncio
async def test_two_creators_only_one_conditional_put_wins(settings, tmp_path):
    calls = []
    devices = []
    for name in ("one", "two"):
        cfg = tmp_path / f"{name}.json"
        db = tmp_path / f"{name}.db"
        seed(db, card(name))
        dav.save_webdav_config({"enabled": True}, config_path=cfg)
        with pytest.raises(dav.RemoteSnapshotMissing) as missing:
            await dav.pull_webdav_snapshot(db, config_path=cfg, transport=httpx.MockTransport(
                lambda req: httpx.Response(404)))
        assert missing.value.detail["code"] == "webdav_snapshot_missing"
        devices.append((cfg, db, receipt(missing.value.detail)))
    stored = None

    def handle(req):
        nonlocal stored
        if req.method == "MKCOL":
            return httpx.Response(405)
        if req.method == "GET":
            return httpx.Response(200, content=stored, headers={"ETag": '"first"'})
        assert req.method == "PUT"
        calls.append((req.headers.get("If-None-Match"), req.headers.get("If-Match")))
        if stored and calls[-1][0]:
            return httpx.Response(412)
        stored = req.content
        return httpx.Response(201, headers={"ETag": '"first"'})

    for cfg, db, token in devices:
        result = await dav.push_webdav_snapshot(db, config_path=cfg, **token, transport=httpx.MockTransport(handle))
        assert result["round_complete"] is True
    assert calls == [("*", None), ("*", None), (None, '"first"')]
    assert {c["turn_id"] for c in dav.unpack_snapshot_gzip(stored)["entries"]} == {"one", "two"}


def test_only_remote_absence_is_creation_signal(settings, monkeypatch):
    monkeypatch.setattr(ecosystem_routes, "get_sqlite_session_store", lambda: SimpleNamespace(db_path=settings))
    client = TestClient(main.app)

    async def missing_local(*args, **kwargs):
        raise FileNotFoundError("local file not found")

    async def missing_remote(*args, **kwargs):
        raise dav.RemoteSnapshotMissing("g", "r")

    monkeypatch.setattr(dav, "pull_webdav_snapshot", missing_local)
    response = client.post(BASE + "/pull")
    assert response.status_code == 503 and "webdav_snapshot_missing" not in response.text
    monkeypatch.setattr(dav, "pull_webdav_snapshot", missing_remote)
    response = client.post(BASE + "/pull")
    assert response.status_code == 404
    assert response.json()["detail"] == {"code": "webdav_snapshot_missing", "generation": "g", "round_id": "r"}


@pytest.mark.parametrize("tag", [None, 'W/"weak"', "*", '"a", "b"', "unquoted"])
@pytest.mark.parametrize("retry", [False, True])
@pytest.mark.asyncio
async def test_no_strong_tag_no_overwrite(settings, tag, retry):
    snapshot = seed(settings)
    puts = []

    def handler(req):
        if req.method == "GET":
            return remote(snapshot, tag)
        assert req.method == "PUT"
        puts.append(req.headers["If-Match"])
        return httpx.Response(412)

    first = await dav.pull_webdav_snapshot(settings, transport=httpx.MockTransport(
        lambda req: remote(snapshot, '"initial"' if retry else tag)))
    with pytest.raises(dav.WebDavConflict, match="strong ETag"):
        await dav.push_webdav_snapshot(settings, **receipt(first), transport=httpx.MockTransport(handler))
    assert puts == (['"initial"'] if retry else [])
    public = dav.load_webdav_config_public()
    assert public["last_pull_at"] and public["last_sync_at"] is None and public["last_round_status"] == "failed"


@pytest.mark.asyncio
async def test_empty_overwrite_requires_explicit_confirmation(settings, tmp_path):
    snapshot = seed(tmp_path / "other.db")
    requests = []

    def handler(req):
        requests.append(req.method)
        if req.method == "GET":
            return remote(snapshot)
        assert req.headers["If-Match"] == '"strong"'
        return httpx.Response(204)

    with pytest.raises(dav.WebDavConflict, match="Empty replacement"):
        await dav.push_webdav_snapshot(settings, transport=httpx.MockTransport(handler))
    assert requests == ["GET"]
    await dav.push_webdav_snapshot(settings, confirm_empty=True, transport=httpx.MockTransport(handler))
    assert requests == ["GET", "GET", "PUT"]
    assert dav.load_webdav_config_public()["last_sync_at"] is None


@pytest.mark.parametrize("conflict", [False, True])
@pytest.mark.asyncio
async def test_failure_to_protect_local_db_stops_before_merge_and_retry(settings, tmp_path, monkeypatch, conflict):
    local = seed(settings, card("local"))
    changed = seed(tmp_path / "peer.db", card("peer"))
    calls = []
    if conflict:
        first = await dav.pull_webdav_snapshot(settings, transport=httpx.MockTransport(lambda req: remote(local)))

    def read_only(*args, **kwargs):
        raise PermissionError("read-only backup directory")

    def handler(req):
        calls.append(req.method)
        return remote(changed, '"changed"') if req.method == "GET" else httpx.Response(412)

    monkeypatch.setattr(dav, "create_rolling_backup", read_only)
    with pytest.raises(dav.BackupUnavailable):
        if conflict:
            await dav.push_webdav_snapshot(settings, **receipt(first), transport=httpx.MockTransport(handler))
        else:
            await dav.pull_webdav_snapshot(settings, transport=httpx.MockTransport(handler))
    assert calls == (["PUT", "GET"] if conflict else ["GET"])
    assert dav.export_sync_snapshot(settings)["entries"] == local["entries"]


@pytest.mark.asyncio
async def test_scope_and_target_boundaries_include_rollback_and_generation(settings, tmp_path, monkeypatch):
    from deeptutor.multi_user.paths import get_account_path_service
    from deeptutor.services import workspace

    root = get_account_path_service().workspace_root
    a = WorkspaceScope("A", root, tmp_path / "a")
    b = WorkspaceScope("B", root, tmp_path / "b")
    bindings = {s.workspace_id: SimpleNamespace(root=s.content_root) for s in (a, b)}
    monkeypatch.setattr(workspace, "get_content_workspace_service",
                        lambda: SimpleNamespace(binding_by_id=bindings.__getitem__))
    with workspace_context(a):
        cfg = dav.save_webdav_config({"enabled": True})
        path, backups = dav.default_webdav_config_path(), dav.default_webdav_backup_dir()
        obj = dav._resolve_target_urls(dav.load_webdav_config_raw())[1]
        snap = seed(settings)
        pull = await dav.pull_webdav_snapshot(settings, transport=httpx.MockTransport(lambda req: remote(snap)))
        filename = pull["backup"]["filename"]
    with workspace_context(b):
        assert dav.default_webdav_config_path() != path and dav.default_webdav_backup_dir() != backups
        assert dav._resolve_target_urls(dav.load_webdav_config_raw())[1] != obj
        assert not dav.load_webdav_config_public()["enabled"] and not dav.list_rolling_backups()
        with pytest.raises(FileNotFoundError):
            dav.rollback_from_backup(tmp_path / "b.db", filename)
        with pytest.raises(dav.WebDavConflict, match="another account"):
            dav.rollback_from_backup(tmp_path / "b.db", filename, backup_dir=backups)
        with pytest.raises(dav.WebDavConflict):
            await dav.pull_webdav_snapshot(tmp_path / "b.db", transport=httpx.MockTransport(lambda req: remote(snap)))
        assert not (tmp_path / "b.db").exists()
    with workspace_context(a):
        updated = dav.save_webdav_config({"remote_folder": "other"})
        assert updated["generation"] != cfg["generation"]
        assert updated["last_pull_at"] is None and not dav.load_webdav_config_raw()["last_etag"]
        with pytest.raises(dav.WebDavConflict):
            await dav.push_webdav_snapshot(settings, **receipt(pull),
                                           transport=httpx.MockTransport(lambda req: pytest.fail("unexpected send")))
    assert dav.default_webdav_config_path() != path


@pytest.mark.asyncio
async def test_target_change_during_get_and_legacy_scope_stop_before_merge(settings, tmp_path):
    snap = seed(tmp_path / "peer.db")

    def change(req):
        dav.save_webdav_config({"remote_folder": "new"})
        return remote(snap)

    with pytest.raises(dav.WebDavConflict, match="changed"):
        await dav.pull_webdav_snapshot(settings, transport=httpx.MockTransport(change))
    assert not settings.exists() and dav.load_webdav_config_public()["last_status"] == ""
    del snap["scope"]
    with pytest.raises(dav.WebDavConflict, match="Unscoped legacy"):
        await dav.pull_webdav_snapshot(settings, transport=httpx.MockTransport(lambda req: remote(snap)))
    assert not settings.exists()


@pytest.mark.asyncio
async def test_full_round_requires_both_proofs_and_failure_survives_reload(settings):
    snap = seed(settings)

    async def run(code):
        result = await dav.pull_webdav_snapshot(settings, transport=httpx.MockTransport(lambda req: remote(snap)))
        return await dav.push_webdav_snapshot(settings, **receipt(result),
                                               transport=httpx.MockTransport(lambda req: httpx.Response(code)))

    good = await run(204)
    assert good["round_complete"] and dav.load_webdav_config_public()["last_sync_at"] == good["pushed_at"]
    with pytest.raises(RuntimeError, match="502"):
        await run(502)
    cfg = dav.load_webdav_config_public()
    assert cfg["last_sync_at"] == cfg["last_push_at"] == good["pushed_at"]
    assert cfg["last_pull_at"] >= good["pushed_at"]
    assert cfg["last_status"] == "push_failed" and cfg["last_round_status"] == "failed"


def test_entity_is_persistent_from_creation_distinguishes_turn_and_source(tmp_path):
    db = tmp_path / "local.db"
    SQLiteSessionStore(db_path=db)
    with closing(sqlite3.connect(db)) as conn, conn:
        for origin, turn in [("conversation", "a"), ("conversation", "b"), ("external_import", "a")]:
            conn.execute("""INSERT INTO notebook_entries(origin_type, origin_ref, turn_id, question_id,
                question, created_at, updated_at) VALUES(?, 'same', ?, 'q', 'same text', 1, 1)""", (origin, turn))
        ids = dict(conn.execute("SELECT id,sync_entity_id FROM notebook_entries"))
        assert len(set(ids.values())) == 3 and all(ids.values())
    first = dav.export_sync_snapshot(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE notebook_entries SET question='changed',updated_at=3")
    second = dav.export_sync_snapshot(db)
    assert [c["entity_id"] for c in first["entries"]] == [c["sync_key"] for c in second["entries"]]
    peer = tmp_path / "peer.db"
    assert dav.merge_sync_snapshot(peer, second)["inserted_cards"] == 3
    assert dav.merge_sync_snapshot(peer, second)["inserted_cards"] == 0
    with closing(sqlite3.connect(db)) as conn:
        actual, _ = make_store(db)._build_entry_sync_key_maps(conn)
    assert {c["sync_key"] for c in dav.export_sync_snapshot(peer)["entries"]} == set(actual.values())
    # Edited text must not turn an originally ambiguous legacy key into a guessed match.
    old = legacy_sync_key(first["entries"][0])
    with pytest.raises(AmbiguousCard):
        dav.merge_sync_snapshot(db, {"deleted_sync_keys": {old: 100}})


def test_legacy_collision_holds_reviews_cards_and_tombstones_atomically(tmp_path, monkeypatch):
    db = tmp_path / "ambiguous.db"
    snapshot = seed(db, card("one"), card("two"))
    store = make_store(db)
    key = legacy_sync_key(card("one"))
    assert legacy_sync_key(card("two")) == key
    deletion = {"sync_key": key, "deleted_at": 999}
    review = {"request_id": "pending", "rating": "again", "sync_key": key, "entry_id": 1}
    with pytest.raises(AmbiguousCard):
        store.replay_fsrs_revlog_idempotent([review])
    pending = merge(store, deleted_sync_keys=[deletion], captures=[{"id": "no-write"}])
    assert not pending["ok"] and pending["suspended"] and not pending["capture_acked_ids"]
    monkeypatch.setattr(sync_engine, "DeterministicSyncStore", lambda: store)
    wire = TestClient(main.app).post("/api/sync/delta", json={
        "fsrs_revlog": [review], "captures": [{"id": "held"}]
    }).json()
    assert wire["captures"]["suspended"] and not wire["captures"]["acked_ids"]
    assert wire["captures"]["conflicts"][0]["reason"] == "ambiguous_sync_key"
    assert not wire["fsrs_and_meta"]["revlog_acked_ids"]
    for payload in ({"deleted_sync_keys": [deletion]}, {"events": [review]},
                    {"entries": [dict(card(), sync_key=key, explanation="overwrite", updated_at=500)]}):
        with pytest.raises(AmbiguousCard):
            dav.merge_sync_snapshot(db, payload)
    after = dav.export_sync_snapshot(db)
    assert not after["deleted_sync_keys"] and not after["events"] and not store.list_captures()[0]
    assert after["entries"] == snapshot["entries"]
    one = snapshot["entries"][0]
    merge(store, deleted_sync_keys=[dict(deletion, sync_key=one["sync_key"])])
    assert [c["turn_id"] for c in dav.export_sync_snapshot(db)["entries"]] == ["two"]


def test_card_deletion_before_creation_rejects_fast_clock_and_accepts_exact_restore(tmp_path):
    store = make_store(tmp_path / "del.db")
    entry = seed(tmp_path / "source.db")["entries"][0]
    deletion = {"sync_key": entry["sync_key"], "deleted_at": 123.0}
    merge(store, deleted_sync_keys=[deletion])
    entry.update(updated_at=99999)
    for token in (None, 122.0):
        outcome = merge(store, cards=[dict(entry, restore_of=token)])
        assert outcome["conflicts"][0]["reason"] == "deleted"
        assert not dav.export_sync_snapshot(store.db_path)["entries"]
    merge(store, cards=[dict(entry, restore_of=123.0)])
    merge(store, deleted_sync_keys=[deletion])
    result = dav.export_sync_snapshot(store.db_path)
    assert len(result["entries"]) == 1 and not result["deleted_sync_keys"]


@pytest.mark.parametrize("logical,stamp", [(7, 500), (0, 0)])
def test_equal_capture_versions_converge_in_both_orders_and_keep_loser(tmp_path, logical, stamp):
    a = {"id": "note", "lamport_ts": logical, "updated_at": stamp, "content": "A", "device_id": "a"}
    b = dict(a, content="B", device_id="b")
    states, conflicts = [], []
    for first, last in ((a, b), (b, a)):
        store = make_store(tmp_path / (first["content"] + ".db"))
        merge(store, captures=[{"id": "high", "lamport_ts": 900}])
        merge(store, captures=[first])
        result = merge(store, captures=[last], batch_id="reply")
        assert result["capture_acked_ids"] == ["note"]
        assert result["item_results"][0]["status"] in {"conflict_won", "conflict_lost"}
        assert result["conflicts"][0]["reason"] == "equal_version"
        assert merge(store, captures=[last], batch_id="reply")["conflicts"] == result["conflicts"]
        before = store.list_captures(since_lamport=900)
        assert not merge(store, captures=[first, last])["captures_applied"]
        assert before == store.list_captures(since_lamport=900)
        states.append(before[0][0].to_wire())
        with closing(sqlite3.connect(store.db_path)) as conn:
            rows = conn.execute("SELECT losing_json FROM sync_conflicts").fetchall()
            assert len(rows) == 1 and json.loads(rows[0][0])["content"] != states[-1]["content"]
        conflicts.append(result["conflicts"])
    assert states[0] == states[1] and conflicts[0] == conflicts[1]


def test_capture_delete_first_causal_restore_and_legacy_ack_http(tmp_path, monkeypatch):
    store = make_store(tmp_path / "capture.db")
    monkeypatch.setattr(sync_engine, "DeterministicSyncStore", lambda: store)
    client = TestClient(main.app)
    assert client.delete("/api/sync/captures/not-here").json()["deleted"]
    tomb = store.list_captures(since_lamport=0)[0][0].to_wire()
    assert tomb["deleted"] and tomb["delete_version"]
    edit = {"id": "not-here", "content": "offline", "lamport_ts": 90000, "updated_at": 10**14}
    for proof in (None, "0" * 64):
        reply = client.post("/api/sync/delta", json={"captures": [dict(edit, restore_of=proof)]})
        outcome = reply.json()["captures"]
        assert outcome["applied"] == 0 and outcome["acked_ids"] == ["not-here"]
        assert outcome["item_results"][0]["status"] == "blocked_by_delete"
        assert outcome["conflicts"] and not store.list_captures()[0]
    reply = client.post("/api/sync/captures", json=dict(edit, restore_of=tomb["delete_version"]))
    assert reply.json()["item_results"][0]["status"] == "restored"
    assert not merge(store, captures=[tomb])["captures_applied"]
    assert store.list_captures()[0][0].content == "offline"
    merge(store, captures=[{"id": "first", "deleted": True, "updated_at": 20, "lamport_ts": 3}])
    assert merge(store, captures=[dict(edit, id="first")])["conflicts"]


def test_same_paper_revision_keeps_the_same_winner_and_conflict_on_replay(tmp_path):
    a = {"material_id": "doc", "lamport_ts": 14, "updated_at": 37, "verdict": "read"}
    b = dict(a, verdict="skip", is_retracted=True, retraction_notice="withdrawn")
    outputs = []
    for first, last in ((a, b), (b, a)):
        store = make_store(tmp_path / (first["verdict"] + ".db"))
        merge(store, paper_meta=[first])
        report = merge(store, paper_meta=[last])
        assert report["paper_meta_results"][0]["status"].startswith("conflict_")
        rows, cursor = store.list_paper_meta_deltas()
        assert rows[0]["is_retracted"]
        outputs.append((rows, report["conflicts"]))
        merge(store, paper_meta=[a, b])
        assert store.list_paper_meta_deltas(since_lamport=cursor) == ([], cursor)
    assert outputs[0] == outputs[1]


def test_http_conflict_details_persist_across_batch_replay(tmp_path, monkeypatch):
    store = make_store(tmp_path / "conflict.db")
    monkeypatch.setattr(sync_engine, "DeterministicSyncStore", lambda: store)
    client = TestClient(main.app)
    item = dict(id="n", content="A", updated_at=10, lamport_ts=5)
    client.post("/api/sync/delta", json={"captures": [item]}).raise_for_status()
    other = {"batch_id": "lost-ack", "captures": [dict(item, content="B")]}
    first, second = [client.post("/api/sync/delta", json=other).json()["captures"] for _ in range(2)]
    assert first["conflicts"] and first["conflicts"] == second["conflicts"]
    assert first["item_results"] == second["item_results"]
    assert first["acked_ids"] == second["acked_ids"] == ["n"] and not second["applied"]


@pytest.mark.asyncio
async def test_bound_round_cannot_be_reused_or_cross_database(settings, tmp_path):
    snap = seed(settings)
    pulled = await dav.pull_webdav_snapshot(settings, transport=httpx.MockTransport(lambda r: remote(snap)))
    sent = []

    def send(req):
        sent.append(req.headers["If-Match"])
        return httpx.Response(204)

    options = dict(transport=httpx.MockTransport(send), **receipt(pulled))
    with pytest.raises(dav.WebDavConflict):
        await dav.push_webdav_snapshot(tmp_path / "other.db", **options)
    await dav.push_webdav_snapshot(settings, **options)
    with pytest.raises(dav.WebDavConflict):
        await dav.push_webdav_snapshot(settings, **options)
    assert sent == ['"strong"']


def test_fastapi_passes_the_binding_and_rejects_used_receipts(settings, monkeypatch):
    snapshot = seed(settings)
    calls = []

    def serve(req):
        calls.append(req.method)
        if req.method == "GET":
            return remote(snapshot, '"v1"')
        assert req.headers["If-Match"] == '"v1"'
        return httpx.Response(204, headers={"ETag": '"v2"'})

    monkeypatch.setattr(ecosystem_routes, "get_sqlite_session_store", lambda: SimpleNamespace(db_path=settings))
    monkeypatch.setattr(dav, "_webdav_http_client",
                        lambda *a, **kw: httpx.AsyncClient(transport=httpx.MockTransport(serve)))
    client = TestClient(main.app)
    cfg = client.get(BASE + "/config").json()
    headers = {"X-Lucern-WebDAV-Generation": cfg["generation"]}
    pulled = client.post(BASE + "/pull", headers=headers).json()
    assert pulled["ok"] and pulled["generation"] == cfg["generation"]
    partial = client.get(BASE + "/config").json()
    assert partial["last_round_status"] == "incomplete" and partial["last_sync_at"] is None
    headers["X-Lucern-WebDAV-Round"] = pulled["round_id"]
    done = client.post(BASE + "/push", headers=headers).json()
    assert done["ok"] and done["round_complete"] and done["generation"] == cfg["generation"]
    assert client.post(BASE + "/push", headers=headers).status_code == 409
    status = client.get(BASE + "/config").json()
    assert status["last_round_status"] == "complete" and status["last_sync_at"] == done["pushed_at"]
    assert calls == ["GET", "PUT"]
