"""Audit 8, pack 3: transactional sequence, explicit failures and scoped receipts."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3

from fastapi.testclient import TestClient
import pytest

from deeptutor.api import main
from deeptutor.api.routers import sync_engine as router
from deeptutor.services import auth, deterministic_sync as sync, sync_bundle
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.practice.webdav_sync import merge_sync_snapshot
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.sync_crypto import decrypt_sync_pack


@pytest.fixture
def store(tmp_path, monkeypatch):
    path = tmp_path / "chat_history.db"
    SQLiteSessionStore(db_path=path)
    with closing(sqlite3.connect(path)) as db, db:
        initialize_practice(db)
        db.execute(
            """INSERT INTO notebook_entries(id, origin_type, origin_ref, question_id, question,
               correct_answer, created_at, updated_at) VALUES(1,'manual','ref','q','Card','4',100,100)"""
        )
    service = sync.DeterministicSyncStore(db_path=path, blobs_dir=tmp_path / "blobs")
    monkeypatch.setattr(router, "DeterministicSyncStore", lambda: service)
    monkeypatch.setattr(router, "assigned_reading_material_ids", lambda: None)
    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    return service


@pytest.fixture
def client():
    return TestClient(main.app)


def review(rid):
    return {"request_id": rid, "entry_id": 1, "rating": "good", "reviewed_at": 200, "is_cram": True}


def insert(db, rid, seq=0, outcome="{}"):
    db.execute(
        """INSERT INTO practice_review_events
           (request_id, entry_id, rating, answer, reviewed_at, outcome_json, sync_seq)
           VALUES(?,1,'good','',200,?,?)""",
        (rid, outcome, seq),
    )


def page(store, cursor, rid):
    rows, high = store.pull_fsrs_revlog_deltas(since_seq=cursor, limit=1)
    assert [r["request_id"] for r in rows] == [rid]
    assert rows[0]["server_seq"] == high > cursor
    return high


@pytest.mark.parametrize("cram", [False, True])
def test_local_undo_then_insert_and_webdav_and_replay_are_strictly_ordered(store, cram):
    practice = PracticeStore(store.db_path)
    practice.review(1, "a", 0, "good", "", self_report=True, cram_only=cram, now=1700000000)
    first = page(store, 0, "a")
    practice.undo(1, "a", now=1700000010)
    undo = page(store, first, "a")
    practice.undo(1, "a", now=1700000011)
    version = (practice.state(1) or {}).get("version", 0)
    practice.review(1, "b", version, "again", "", self_report=True, cram_only=cram, now=1700000020)
    second = page(store, undo, "b")
    event = {**review("dav"), "sync_key": store.pull_fsrs_revlog_deltas(since_seq=0)[0][0]["sync_key"]}
    merge_sync_snapshot(store.db_path, {"events": [event]})
    dav = page(store, second, "dav")
    merge_sync_snapshot(store.db_path, {"events": [dict(event, undone_at=450)]})
    dav_undo = page(store, dav, "dav")
    with closing(sqlite3.connect(store.db_path)) as db, db:
        db.execute("DELETE FROM practice_review_events WHERE request_id='dav'")
    assert store.replay_fsrs_revlog_idempotent([review("remote")]) == (1, ["remote"])
    remote = page(store, dav_undo, "remote")
    assert store.replay_fsrs_revlog_idempotent([review("remote")]) == (0, ["remote"])
    store.replay_fsrs_revlog_idempotent([dict(review("remote"), undone_at=500)])
    last = page(store, remote, "remote")
    assert store.pull_fsrs_revlog_deltas(since_seq=last) == ([], last)
    assert page(store, page(store, page(store, 0, "a"), "b"), "remote") == last


def test_all_sql_writers_use_one_clock_even_for_imported_sequence_and_rollback(store):
    # Includes writers outside PracticeStore, e.g. SQL bulk import with a foreign sync_seq.
    with closing(sqlite3.connect(store.db_path)) as db:
        insert(db, "abort")
        db.rollback()
        assert not db.execute("SELECT * FROM practice_review_events").fetchall()
        before = db.execute("SELECT high_water FROM practice_review_clock").fetchone()[0]
        with db:
            insert(db, "imported", 9999)
        assert page(store, 0, "imported") == before + 1
        with db:
            db.execute("DELETE FROM practice_review_events")
    def write(i):
        with closing(sqlite3.connect(store.db_path)) as conn, conn:
            insert(conn, f"event-{i}", 9999)

    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(write, range(16)))
    rows, _ = store.pull_fsrs_revlog_deltas(since_seq=before + 1)
    assert [r["server_seq"] for r in rows] == list(range(before + 2, before + 18))


@pytest.mark.parametrize("has_column", [False, True])
def test_upgrade_rescans_tied_legacy_rows_once_without_resetting_new_cursors(tmp_path, has_column):
    path = tmp_path / "old.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE practice_review_events(request_id TEXT PRIMARY KEY,entry_id INTEGER,
                      rating TEXT,answer TEXT,reviewed_at REAL,outcome_json TEXT,undone_at REAL)""")
        db.executemany("INSERT INTO practice_review_events VALUES (?,1,'good','',20,'{}',NULL)", [("a",), ("b",)])
        if has_column:
            db.execute("ALTER TABLE practice_review_events ADD COLUMN sync_seq INTEGER DEFAULT 0")
            db.execute("UPDATE practice_review_events SET sync_seq=2, undone_at=30 WHERE request_id='a'")
    s = sync.DeterministicSyncStore(db_path=path, blobs_dir=tmp_path / "blob")
    after = page(s, 2, "a")
    high = page(s, after, "b")
    assert s.pull_fsrs_revlog_deltas(since_seq=high) == ([], high)
    with closing(sqlite3.connect(path)) as db, db:
        insert(db, "c")
    assert page(s, high, "c") == high + 1


def test_confirmed_absence_only_and_real_exclusive_lock(store, tmp_path, monkeypatch):
    path = tmp_path / "not-yet.db"
    assert store.pull_fsrs_revlog_deltas(session_db_path=path, since_seq=7) == ([], 7)
    assert not path.exists()
    with pytest.raises(sync.SyncStreamReadError):
        store.pull_fsrs_revlog_deltas(session_db_path=path, since_seq=7, require_existing=True)
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE other (id INTEGER)")
    assert store.pull_fsrs_revlog_deltas(session_db_path=path, since_seq=7) == ([], 7)
    with pytest.raises(sync.SyncStreamReadError):
        store.pull_fsrs_revlog_deltas(session_db_path=path, since_seq=7, require_existing=True)
    # WAL permits reads during BEGIN EXCLUSIVE. Use a fresh rollback-journal
    # database so the second connection actually observes SQLITE_BUSY.
    path = tmp_path / "exclusive.db"
    with closing(sqlite3.connect(path)) as locked:
        assert locked.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete"
        locked.execute("CREATE TABLE practice_review_events(request_id TEXT PRIMARY KEY)")
        locked.execute("BEGIN EXCLUSIVE")
        monkeypatch.setattr(sync, "connect_sqlite", lambda p, **kw: sqlite3.connect(p, timeout=0.01))
        with pytest.raises(sync.SyncStreamReadError, match="Retry") as error:
            store.pull_fsrs_revlog_deltas(session_db_path=path, since_seq=7)
        assert isinstance(error.value.__cause__, sqlite3.OperationalError)


@pytest.mark.parametrize("page_no", [1, 2])
@pytest.mark.parametrize("fault", ["lock", "bad_json", "io"])
def test_failed_page_never_returns_a_successful_encrypted_pack(store, client, monkeypatch, page_no, fault):
    with closing(sqlite3.connect(store.db_path)) as db, db:
        for index in range(1001):
            bad = fault == "bad_json" and index == (page_no - 1) * 1000
            insert(db, f"e{index}", outcome="{" if bad else "{}")
    opened = 0
    connect = sync.connect_sqlite

    def fail_page(*args, **kwargs):
        nonlocal opened
        if kwargs.get("timeout") == 5.0:
            opened += 1
            if opened == page_no:
                if fault == "lock":
                    raise sqlite3.OperationalError("database is locked")
                if fault == "io":
                    raise OSError("disk I/O error")
        return connect(*args, **kwargs)

    monkeypatch.setattr(sync, "connect_sqlite", fail_page)
    url = "/api/sync/encrypted-pack/export"
    response = client.post(url, json={"passphrase": "test-only"})
    assert response.status_code == 503 and response.headers["Retry-After"] == "1"
    assert "content-disposition" not in response.headers and opened == page_no
    with closing(sqlite3.connect(store.db_path)) as db, db:
        db.execute("UPDATE practice_review_events SET outcome_json='{}',hint_level_used=0")
    response = client.post(url, json={"passphrase": "test-only"})
    assert response.status_code == 200
    rows = decrypt_sync_pack(response.content, "test-only")["fsrs_revlog"]
    assert len(rows) == len({row["server_seq"] for row in rows}) == 1001


@pytest.mark.parametrize("stream", ["review", "paper", "capture"])
def test_delta_and_export_do_not_silence_row_decode_failures(store, client, stream):
    store.upsert_captures([{"id": "cap"}])
    store.upsert_paper_meta_deltas([{"material_id": "m"}])
    with closing(sqlite3.connect(store.db_path)) as db, db:
        insert(db, "bad")
        db.execute({
            "review": "UPDATE practice_review_events SET outcome_json='{'",
            "paper": "UPDATE sync_paper_meta SET tags_json='{'",
            "capture": "UPDATE pocket_captures SET locator='oops'",
        }[stream])
    assert client.post("/api/sync/delta", json={"revlog_seq_cursor": 0}).status_code == 503
    assert client.post("/api/sync/encrypted-pack/export", json={"passphrase": "secret"}).status_code == 503


@pytest.mark.parametrize("key", ["batch_id", "idempotency_key"])
def test_lost_reply_preserves_ordered_receipt_across_reopen_and_rejects_key_reuse(store, client, monkeypatch, key):
    body = {key: "lost", "captures": [{"content": "same"}, {"id": "fixed"}, {"id": "  ", "content": "same"}]}
    first = client.post("/api/sync/delta", json=body).json()["captures"]
    ids = first["acked_ids"]
    assert first["retry_safe"] and first["applied"] == 3
    assert ids[1] == "fixed" and len(set(ids)) == 3 and all(i.strip() for i in ids)
    reopened = sync.DeterministicSyncStore(db_path=store.db_path, blobs_dir=store.blobs_dir)
    monkeypatch.setattr(router, "DeterministicSyncStore", lambda: reopened)
    second = client.post("/api/sync/delta", json=body).json()["captures"]
    assert second["applied"] == 0 and second["acked_ids"] == ids
    assert second["lamport_hwm"] == first["lamport_hwm"]
    body["captures"][0]["content"] = "different"
    assert client.post("/api/sync/delta", json=body).status_code == 400
    assert len(reopened.export_all_captures()[0]) == 3


@pytest.mark.parametrize("route", ["captures", "delta"])
def test_stable_id_or_batch_key_vs_intentional_duplicate_text(store, client, route):
    def post(row, **extra):
        payload = {"captures": [row]} if route == "delta" else row
        response = client.post(f"/api/sync/{route}", json={**payload, **extra})
        assert response.status_code == 200, response.text
        data = response.json()
        return data["captures"] if route == "delta" else data

    for row, extra in [({"id": "fixed", "content": "body"}, {}), ({"content": "body"}, {"batch_id": "b"})]:
        a, b = post(row, **extra), post(row, **extra)
        assert a["retry_safe"] and b["applied"] == 0 and a["acked_ids"] == b["acked_ids"]
    a, b = [post({"id": val, "content": "body"}) for val in ("", "  ")]
    assert not a["retry_safe"] and not b["retry_safe"] and a["retry_warning"]
    assert a["acked_ids"] != b["acked_ids"] and len(store.export_all_captures()[0]) == 4


def test_batch_position_survives_chunk_boundary_and_rolls_back_with_data(store):
    scope = dict(user_id="local", workspace_id="", allowed_ids=None)
    items = [{"content": "same"} for _ in range(sync.MAX_CAPTURE_BATCH + 1)]
    payload = {"schema": sync_bundle.SCHEMA, "captures": items, "batch_id": "pack"}
    items[-1]["kind"] = "invalid"
    with pytest.raises(ValueError):
        sync_bundle.merge_bundle(store, payload, **scope)
    assert not store.export_all_captures()[0]
    items[-1].pop("kind")
    a = sync_bundle.merge_bundle(store, payload, **scope)
    b = sync_bundle.merge_bundle(store, payload, **scope)
    assert len(set(a["capture_acked_ids"])) == len(items)
    assert b["capture_acked_ids"] == a["capture_acked_ids"] and not b["captures_applied"]


@pytest.mark.parametrize("field,value", [("owner_id", "fp_other000"), ("workspace_id", "bio"), ("auth_mode", "authenticated")])
@pytest.mark.parametrize("level", ["batch", "row"])
def test_mismatched_scope_refused_before_any_stream_then_owner_replays_once(store, client, monkeypatch, field, value, level):
    monkeypatch.setattr(router, "current_account_id", lambda: "fp_owner000")
    monkeypatch.setattr(router, "current_workspace_id", lambda: "math")
    actual = {"auth_mode": "local", "owner_id": "fp_owner000", "workspace_id": "math"}
    item = dict(review("pocket:1"), scope=actual)
    payload = {"scope": actual, "captures": [{"id": "note"}], "fsrs_revlog": [item]}
    target = payload if level == "batch" else item
    target["scope"] = {**actual, field: value}
    assert client.post("/api/sync/delta", json=payload).status_code == 403
    assert not store.export_all_captures()[0] and not store.pull_fsrs_revlog_deltas(since_seq=0)[0]
    target["scope"] = actual
    for expected in (1, 0):
        reply = client.post("/api/sync/delta", json=payload).json()["fsrs_and_meta"]
        assert reply["revlog_applied"] == expected and reply["revlog_acked_ids"] == ["pocket:1"]
    assert len(store.pull_fsrs_revlog_deltas(since_seq=0)[0]) == 1


def test_existing_v1_and_concurrent_same_key_only_commit_once(store):
    with closing(sqlite3.connect(store.db_path)) as db, db:
        assert db.execute(
            "SELECT version FROM lucern_store_versions WHERE feature='deterministic_sync'"
        ).fetchone() == (1,)
        db.execute("DROP TABLE IF EXISTS pocket_capture_receipts")
    reopened = sync.DeterministicSyncStore(db_path=store.db_path, blobs_dir=store.blobs_dir)
    packet = {
        "schema": sync_bundle.SCHEMA, "captures": [{"content": "twice"}], "batch_id": "same",
        "fsrs_revlog": [review("once")],
    }

    def deliver(_):
        return sync_bundle.merge_bundle(
            reopened, packet, user_id="local", workspace_id="", allowed_ids=None
        )

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, other = workers.map(deliver, range(2))
    assert first["capture_acked_ids"] == other["capture_acked_ids"]
    assert first["revlog_acked_ids"] == other["revlog_acked_ids"] == ["once"]
    assert first["captures_applied"] + other["captures_applied"] == 1
    assert first["revlog_applied"] + other["revlog_applied"] == 1
    assert len(reopened.export_all_captures()[0]) == 1


def test_real_account_contexts_same_card_key_retries_only_land_in_original_root(tmp_path, monkeypatch):
    import asyncio

    from fastapi import HTTPException

    from deeptutor.multi_user.models import CurrentUser, UserScope
    from deeptutor.multi_user.paths import user_context
    from deeptutor.services.workspace.context import WorkspaceScope, workspace_context

    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    users = [CurrentUser(uid, uid, "user", UserScope("user", uid, tmp_path / uid)) for uid in ("alice", "bob")]
    databases = []
    keys = []
    for user in users:
        with user_context(user):
            service = sync.DeterministicSyncStore()
            assert service.db_path.is_relative_to(user.scope.root)
            SQLiteSessionStore(db_path=service.db_path)
            with closing(sqlite3.connect(service.db_path)) as db, db:
                db.execute(
                    """INSERT INTO notebook_entries(id, origin_type, origin_ref, question_id, question,
                       created_at, updated_at) VALUES(1,'manual','source','q','same card',100,100)"""
                )
                keys.append(service._build_entry_sync_key_maps(db)[0][1])
            databases.append(service.db_path)
    assert keys[0] and keys[0] == keys[1] and databases[0] != databases[1]
    declaration = {"auth_mode": "authenticated", "user_id": "alice", "workspace_id": ""}
    event = dict(review("pocket:offline"), sync_key=keys[0], scope=declaration)
    payload = router.UnifiedDeltaSyncRequest(scope=declaration, fsrs_revlog=[event], revlog_seq_cursor=0)
    with user_context(users[1]):
        with pytest.raises(HTTPException) as denied:
            asyncio.run(router.unified_delta_sync(payload))
        assert denied.value.status_code == 403
        with pytest.raises(PermissionError):
            sync.DeterministicSyncStore().replay_fsrs_revlog_idempotent([event])
    with user_context(users[0]):
        with workspace_context(WorkspaceScope("elsewhere", users[0].scope.root, tmp_path / "other")):
            with pytest.raises(HTTPException) as denied:
                asyncio.run(router.unified_delta_sync(payload))
            assert denied.value.status_code == 403
        for expected in (1, 0):
            response = asyncio.run(router.unified_delta_sync(payload))["fsrs_and_meta"]
            assert response["revlog_applied"] == expected
            assert response["revlog_acked_ids"] == ["pocket:offline"]
    for path, expected in zip(databases, [1, 0], strict=True):
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT count(*) FROM practice_review_events").fetchone()[0] == expected
