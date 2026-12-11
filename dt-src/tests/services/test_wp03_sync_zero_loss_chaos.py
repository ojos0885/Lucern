"""WP-03 Zero-Loss Deterministic Sync & WebDAV Chaos Verification Suite."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from deeptutor.api import main as api_main
from deeptutor.services.deterministic_sync import DeterministicSyncStore, MAX_CLIENT_LAMPORT_SKEW
from deeptutor.services.practice import webdav_sync
from deeptutor.services.practice.storage import PracticeStore, initialize_practice

_TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\x0bIDATx\x9cc`\x00"
    b"\x00\x00\x02\x00\x01\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_large_encrypted_sync_pack_exports_all_streams_and_imports_without_500_or_truncation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Export >280 captures, >250 paper_meta + blob;
    import into a brand-new workspace -> 0 HTTP 500, 0 dropped items, blobs restored."""
    src_sync = DeterministicSyncStore(db_path=tmp_path / "src_sync.sqlite3", blobs_dir=tmp_path / "src_blobs")

    blob_meta = src_sync.put_blob(_TINY_PNG)
    sha = blob_meta["sha256"]

    # Seed 280 captures (> MAX_CAPTURE_BATCH=200)
    for start in range(0, 280, 140):
        batch = [
            {
                "id": f"cap-{i:04d}",
                "kind": "photo" if i == 0 else "quick_note",
                "title": f"Capture {i}",
                "content": f"Body {i}",
                "blob_sha256": sha if i == 0 else "",
                "blob_mime": "image/png" if i == 0 else "",
                "material_id": "mat-chaos",
                "updated_at": 1000 + i,
            }
            for i in range(start, start + 140)
        ]
        src_sync.upsert_captures(batch)

    # Seed 250 paper_meta (> old [:200] truncation!)
    pmeta = [
        {"material_id": f"mat-meta-{i:04d}", "verdict": "deep_read", "pass_stage": 2, "citekey": f"ck{i}", "updated_at": 4000 + i}
        for i in range(250)
    ]
    applied_pm, _ = src_sync.upsert_paper_meta_deltas(pmeta)
    assert applied_pm == 250

    monkeypatch.setattr("deeptutor.api.routers.sync_engine.DeterministicSyncStore", lambda: src_sync)
    monkeypatch.setattr("deeptutor.api.routers.sync_engine.assigned_reading_material_ids", lambda: None)
    monkeypatch.setattr("deeptutor.api.routers.sync_engine.assert_learning_material", lambda _m: None)

    client = TestClient(api_main.app)
    exp = client.post("/api/sync/encrypted-pack/export", json={"passphrase": "strong-passphrase-123"})
    assert exp.status_code == 200
    pack_bytes = exp.content

    # Import into completely clean destination stores
    dst_sync = DeterministicSyncStore(db_path=tmp_path / "dst_sync.sqlite3", blobs_dir=tmp_path / "dst_blobs")
    monkeypatch.setattr("deeptutor.api.routers.sync_engine.DeterministicSyncStore", lambda: dst_sync)

    imp = client.post(
        "/api/sync/encrypted-pack/import",
        data={"passphrase": "strong-passphrase-123"},
        files={"file": ("delta.lucern-sync", pack_bytes, "application/octet-stream")},
    )
    assert imp.status_code == 200, imp.text
    body = imp.json()
    assert body["captures_applied"] == 280
    assert body["paper_meta_applied"] == 250
    assert body["blobs_restored"] == 1
    assert dst_sync.get_blob(sha) is not None


def test_paginated_delta_cursors_never_skip_intermediate_records(tmp_path: Path) -> None:
    store = DeterministicSyncStore(db_path=tmp_path / "page.sqlite3", blobs_dir=tmp_path / "blobs")
    store.upsert_captures([{"id": f"c-{i}", "kind": "quick_note", "title": f"T{i}"} for i in range(25)])
    store.upsert_paper_meta_deltas([{"material_id": f"m-{i}", "verdict": "skim"} for i in range(25)])

    # Pull captures in pages of 7
    seen_caps: list[str] = []
    cursor = 0
    while True:
        page, next_cursor = store.list_captures(since_lamport=cursor, include_deleted=True, limit=7)
        if not page:
            break
        seen_caps.extend(c.id for c in page)
        assert next_cursor > cursor
        cursor = next_cursor
    assert len(seen_caps) == 25 and len(set(seen_caps)) == 25

    # Pull paper_meta in pages of 7
    seen_meta: list[str] = []
    m_cursor = 0
    while True:
        page, next_m = store.list_paper_meta_deltas(since_lamport=m_cursor, limit=7)
        if not page:
            break
        seen_meta.extend(m["material_id"] for m in page)
        assert next_m > m_cursor
        m_cursor = next_m
    assert len(seen_meta) == 25 and len(set(seen_meta)) == 25


def test_zero_lamport_cannot_clobber_newer_state_and_clock_skew_is_clamped(tmp_path: Path) -> None:
    store = DeterministicSyncStore(db_path=tmp_path / "lww.sqlite3", blobs_dir=tmp_path / "blobs")
    _, app1, hwm1 = store.upsert_captures(
        [{"id": "c1", "kind": "quick_note", "title": "Newer", "lamport_ts": 5, "updated_at": 5000}]
    )
    assert app1 == 1

    # Default lamport_ts=0 with older updated_at MUST NOT overwrite!
    _, app2, _ = store.upsert_captures(
        [{"id": "c1", "kind": "quick_note", "title": "StaleDefaultZero", "lamport_ts": 0, "updated_at": 1000}]
    )
    assert app2 == 0
    caps, _ = store.list_captures()
    assert caps[0].title == "Newer"

    # Huge skewed lamport_ts from malicious/broken client MUST be clamped!
    _, _, hwm_skew = store.upsert_captures(
        [{"id": "c2", "kind": "quick_note", "title": "Skew", "lamport_ts": 999_999_999, "updated_at": 6000}]
    )
    assert hwm_skew <= hwm1 + MAX_CLIENT_LAMPORT_SKEW + 5


def test_fsrs_revlog_resolves_by_sync_key_recomputes_state_and_acks_only_after_commit(tmp_path: Path) -> None:
    def _seed_db(path: Path, first_dummy_count: int) -> int:
        pstore = PracticeStore(path)
        with pstore.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS notebook_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT, origin_type TEXT, origin_ref TEXT, question_id TEXT,
                    question TEXT, question_type TEXT, options_json TEXT, correct_answer TEXT,
                    explanation TEXT, difficulty TEXT, source TEXT, material_id TEXT,
                    material_title TEXT, section_id TEXT, section_title TEXT,
                    knowledge_point_id TEXT, is_correct INTEGER, result TEXT,
                    created_at REAL, updated_at REAL
                )
                """
            )
            initialize_practice(conn)
            for idx in range(first_dummy_count):
                conn.execute(
                    "INSERT INTO notebook_entries (origin_type, origin_ref, question_id, question, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    ("manual", f"dummy-{idx}", f"dq-{idx}", f"Dummy {idx}?", 100.0, 100.0),
                )
            cur = conn.execute(
                "INSERT INTO notebook_entries (origin_type, origin_ref, question_id, question, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                ("curated_pack", "pack-1", "q-bayes", "State Bayes' Theorem.", 200.0, 200.0),
            )
            conn.commit()
            return int(cur.lastrowid)

    db_a = tmp_path / "dev_a.db"
    db_b = tmp_path / "dev_b.db"
    id_on_a = _seed_db(db_a, first_dummy_count=0)
    id_on_b = _seed_db(db_b, first_dummy_count=5)
    assert id_on_a != id_on_b  # Different local SQLite autoincrement IDs!

    sync_a = DeterministicSyncStore(db_path=tmp_path / "sync_a.sqlite3", blobs_dir=tmp_path / "ba")
    sync_b = DeterministicSyncStore(db_path=tmp_path / "sync_b.sqlite3", blobs_dir=tmp_path / "bb")

    # Device A records 2 reviews
    applied_a, acked_a = sync_a.replay_fsrs_revlog_idempotent(
        [
            {"request_id": "rev-1", "entry_id": id_on_a, "rating": "good", "reviewed_at": 1700000100.0},
            {"request_id": "rev-2", "entry_id": id_on_a, "rating": "easy", "reviewed_at": 1700172900.0},
        ],
        session_db_path=db_a,
    )
    assert applied_a == 2 and len(acked_a) == 2

    # Pull from Device A -> carries canonical sync_key & server_seq
    pulled, _ = sync_a.pull_fsrs_revlog_deltas(since_seq=0, session_db_path=db_a)
    assert len(pulled) == 2
    assert pulled[0]["sync_key"]

    # Replay into Device B -> resolves to id_on_b AND updates practice_review_state!
    applied_b, acked_b = sync_b.replay_fsrs_revlog_idempotent(pulled, session_db_path=db_b)
    assert applied_b == 2 and set(acked_b) == {"rev-1", "rev-2"}

    with sqlite3.connect(str(db_b)) as conn:
        conn.row_factory = sqlite3.Row
        st = conn.execute("SELECT * FROM practice_review_state WHERE entry_id = ?", (id_on_b,)).fetchone()
        assert st is not None
        assert int(st["review_count"]) == 2
        assert int(st["streak"]) == 2
        assert float(st["stability"]) > 0.0
        assert float(st["due_at"]) > 1700172900.0


def test_fsrs_revlog_rollback_returns_empty_acked_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "rollback.db"
    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notebook_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT, origin_type TEXT, origin_ref TEXT, question_id TEXT,
                question TEXT, question_type TEXT, options_json TEXT, correct_answer TEXT,
                explanation TEXT, difficulty TEXT, source TEXT, material_id TEXT,
                material_title TEXT, section_id TEXT, section_title TEXT,
                knowledge_point_id TEXT, is_correct INTEGER, result TEXT,
                created_at REAL, updated_at REAL
            )
            """
        )
        initialize_practice(conn)
        cur = conn.execute(
            "INSERT INTO notebook_entries (origin_type, origin_ref, question_id, question, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("manual", "r-1", "q-1", "Rollback test?", 100.0, 100.0),
        )
        entry_id = int(cur.lastrowid)
        conn.commit()

    store = DeterministicSyncStore(db_path=tmp_path / "rb_sync.sqlite3", blobs_dir=tmp_path / "rb_blobs")

    def _boom(*_args, **_kwargs):
        raise RuntimeError("simulated disk failure before commit")

    monkeypatch.setattr(store, "_recompute_fsrs_states_unlocked", _boom)
    applied, acked = store.replay_fsrs_revlog_idempotent(
        [{"request_id": "rev-fail-1", "entry_id": entry_id, "rating": "good", "reviewed_at": 1700000100.0}],
        session_db_path=db_path,
    )
    assert applied == 0
    assert acked == []
    with sqlite3.connect(str(db_path)) as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM practice_review_events").fetchone()[0]
        assert cnt == 0


def test_webdav_push_handles_412_etag_conflict_by_merging_before_retry(tmp_path: Path) -> None:
    db_path = tmp_path / "practice.db"
    cfg_path = tmp_path / "webdav.json"
    webdav_sync.save_webdav_config(
        {
            "enabled": True,
            "base_url": "https://dav.jianguoyun.com/dav/",
            "remote_folder": "Lucern",
            "username": "u@example.com",
            "password": "secret-app-password",
        },
        config_path=cfg_path,
    )
    # Seed initial last_etag so PUT sends If-Match
    raw_cfg = webdav_sync.load_webdav_config_raw(config_path=cfg_path)
    raw_cfg["last_etag"] = '"etag-v1"'
    webdav_sync._save_raw_config(raw_cfg, config_path=cfg_path)

    remote_snap = webdav_sync.export_sync_snapshot(db_path)
    remote_gz, _ = webdav_sync.pack_snapshot_gzip(remote_snap)
    calls: list[tuple[str, str]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.headers.get("If-Match", "")))
        if request.method == "MKCOL":
            return httpx.Response(201)
        if request.method == "PUT" and request.headers.get("If-Match") == '"etag-v1"':
            return httpx.Response(412)
        if request.method == "GET":
            return httpx.Response(200, content=remote_gz, headers={"ETag": '"etag-v2"'})
        if request.method == "PUT" and request.headers.get("If-Match") == '"etag-v2"':
            return httpx.Response(204, headers={"ETag": '"etag-v3"'})
        return httpx.Response(500)

    transport = httpx.MockTransport(_handler)
    res = asyncio.run(
        webdav_sync.push_webdav_snapshot(db_path, config_path=cfg_path, transport=transport)
    )
    assert res["ok"] is True
    assert ("PUT", '"etag-v1"') in calls
    assert ("GET", "") in calls
    assert ("PUT", '"etag-v2"') in calls
    assert webdav_sync.load_webdav_config_raw(config_path=cfg_path)["last_etag"] == '"etag-v3"'
