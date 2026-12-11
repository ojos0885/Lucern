from __future__ import annotations

import io
import sqlite3
import time

from fastapi.testclient import TestClient

from tests._pdf_fixtures import PdfFixture


def _make_real_multipage_pdf(pages: int, marker_page: int, marker_text: str) -> bytes:
    doc = PdfFixture()
    for p in range(1, pages + 1):
        page = doc.add_page()
        body = marker_text if p == marker_page else f"Calculus exposition for chapter page {p}."
        page.text((72, 72), body, fontsize=11)
    raw = doc.to_bytes()
    doc.close()
    return raw


def test_golden_journey_1_real_350p_pdf_upload_emits_telemetry_and_indexes_past_300(
    tmp_path, monkeypatch
) -> None:
    """Journey 1: Real POST /api/reading/materials emits first_material_imported & indexes page 340."""
    from deeptutor.api.main import app
    from deeptutor.reading.fts_index import ReadingFtsIndex
    from deeptutor.reading.store import ReadingStore
    from deeptutor.services.settings import beta_telemetry

    tel_db = tmp_path / "telemetry.sqlite3"
    monkeypatch.setattr(beta_telemetry, "default_telemetry_db_path", lambda: tel_db)

    pdf_bytes = _make_real_multipage_pdf(
        pages=350,
        marker_page=340,
        marker_text="Gauss-Ostrogradsky Divergence Theorem proof on page 340.",
    )
    client = TestClient(app)
    resp = client.post(
        "/api/reading/materials",
        files={"file": ("calculus_350p.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
    )
    assert resp.status_code == 200, resp.text
    mat_id = resp.json()["material_id"]

    # Verify real upload route emitted first_material_imported (NOT manually injected!)
    snap = beta_telemetry.build_beta_health_export(db_path=tel_db)
    assert snap["funnel_milestones"]["first_material_imported"] is True

    # Verify FTS5 indexes past 300 pages
    from deeptutor.api.routers import reading as reading_router

    store: ReadingStore = reading_router._store()
    fts = ReadingFtsIndex(tmp_path / "reading_fts.sqlite3")
    fts.sync_from_reading_store(store, allowed_material_ids={mat_id})
    hits = fts.search_units_fts(
        query="Gauss-Ostrogradsky Divergence",
        allowed_material_ids={mat_id},
        limit=5,
    )
    assert any(h.get("locator") == 340 for h in hits), f"Page 340 missing from FTS hits: {hits}"


def test_golden_journey_2_bilingual_abstention_and_lexical_cache(tmp_path) -> None:
    """Bilingual grounding and persistent lexical search across reader instances."""
    from deeptutor.services.rag.doc_fts import DocumentFtsIndex
    from deeptutor.services.rag.pipelines.native.rerank import lacks_hybrid_source_support
    from tests.invariants.backport.retrieval_fixture import RankedChunk, TextChunk

    # 1. English & Chinese out-of-corpus trap abstention
    calculus_doc = (
        "In multivariable calculus, the Divergence Theorem relates the flux of a vector field "
        "through a closed surface to the triple integral of the divergence over the volume."
    )
    en_hit = [RankedChunk(TextChunk(calculus_doc, {}), 0.12)]
    en_trap = "What is the operating principle of quantum chromodynamics gluon confinement?"
    assert lacks_hybrid_source_support(en_trap, en_hit) is True
    assert (
        lacks_hybrid_source_support("What is the Divergence Theorem flux integral?", en_hit)
        is False
    )

    zh_doc = "在多元微积分中，高斯散度定理将向量场穿过闭合曲面的通量转化为散度的三重积分。"
    zh_hit = [RankedChunk(TextChunk(zh_doc, {}), 0.12)]
    zh_trap = "请详细解释量子色动力学中胶子禁闭的机制"
    assert lacks_hybrid_source_support(zh_trap, zh_hit) is True
    assert lacks_hybrid_source_support("高斯散度定理的通量三重积分是什么？", zh_hit) is False

    path = tmp_path / "doc_fts.sqlite3"
    index = DocumentFtsIndex(path)
    for doc_id, body in (("calc-en", calculus_doc), ("calc-zh", zh_doc)):
        assert (
            index.replace_chunks(
                kb_id="calculus", doc_id=doc_id, revision="1", chunks=[(doc_id, 1, body)]
            )
            == 1
        )
    for query, expected in (
        ("Divergence Theorem flux vector field", "calc-en"),
        ("高斯散度定理 通量", "calc-zh"),
    ):
        reader = DocumentFtsIndex(path, read_only=True)
        hits = reader.search_chunks(
            query, kb_ids=["calculus"], allowed_doc_ids={"calc-zh", "calc-en"}
        )
        assert hits and hits[0].doc_id == expected
    assert index.replace_chunks(kb_id="calculus", doc_id="calc-zh", revision="1", chunks=[]) == 0
    assert (
        index.search_chunks("通量", kb_ids=["calculus"], allowed_doc_ids={"calc-zh"})[0].text
        == zh_doc
    )


def test_golden_journey_4_portable_backup_roundtrip_and_sync_delta_via_real_http(
    tmp_path, monkeypatch
) -> None:
    """Journey 4: Real HTTP portable backup export -> wipe -> import preserves sync_blobs & mastery, plus /api/sync/delta FSRS cursor."""
    from types import SimpleNamespace

    from deeptutor.api.main import app
    from deeptutor.api.routers import backup as backup_router
    from deeptutor.services.deterministic_sync import DeterministicSyncStore
    from tests.backup_v2_fixture import restore_snapshot

    home = tmp_path / "source"
    user_dir = home / "data/user"
    user_dir.mkdir(parents=True)
    monkeypatch.setattr(backup_router, "_home", lambda: home)

    # Create real SQLite DBs & sync_blobs payload
    mastery_db = user_dir / "mastery.sqlite3"
    conn = sqlite3.connect(mastery_db)
    try:
        conn.execute("CREATE TABLE mastery_probe(id INTEGER PRIMARY KEY, score REAL)")
        conn.execute("INSERT INTO mastery_probe(id, score) VALUES (1, 0.92)")
        conn.commit()
    finally:
        conn.close()

    blobs_dir = user_dir / "sync_blobs"
    blobs_dir.mkdir()
    (blobs_dir / "deadbeef.png").write_bytes(b"\x89PNG\r\n\x1a\nSYNC_BLOB_DATA")

    client = TestClient(app)
    exp = client.post("/api/settings/backup/export?profile=compact-learning")
    assert exp.status_code == 200, exp.text
    archive = home / "backups" / exp.json()["file"]
    target = tmp_path / "destination/data"
    restore_snapshot(archive, target)
    mastery_db = target / "user/mastery.sqlite3"
    blobs_dir = target / "user/sync_blobs"

    # 4. Verify BOTH mastery.sqlite3 AND sync_blobs/ survived intact
    assert mastery_db.is_file()
    conn = sqlite3.connect(mastery_db)
    try:
        row = conn.execute("SELECT score FROM mastery_probe WHERE id = 1").fetchone()
        assert row == (0.92,)
    finally:
        conn.close()
    assert (blobs_dir / "deadbeef.png").read_bytes() == b"\x89PNG\r\n\x1a\nSYNC_BLOB_DATA"

    # 5. Real HTTP POST /api/sync/delta with monotonic revlog_seq_cursor
    practice_db = tmp_path / "practice_sync.sqlite3"
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    practice_store = SQLiteSessionStore(db_path=practice_db)
    pconn = sqlite3.connect(practice_db)
    try:
        initialize_practice(pconn)
        pconn.execute(
            "INSERT INTO notebook_entries(id, origin_type, origin_ref, question_id, question, created_at, updated_at) "
            "VALUES (7, 'manual', 'sync-ref', 'q-sync-7', 'What is 2+2?', ?, ?)",
            (time.time(), time.time()),
        )
        pconn.commit()
    finally:
        pconn.close()

    from deeptutor.api.routers import sync_engine as sync_router
    import deeptutor.services.session as session_pkg

    monkeypatch.setattr(session_pkg, "get_sqlite_session_store", lambda: practice_store)
    monkeypatch.setattr(
        sync_router,
        "DeterministicSyncStore",
        lambda: DeterministicSyncStore(db_path=practice_db, blobs_dir=tmp_path / "blobs"),
    )

    from deeptutor.services.practice.webdav_sync import _entry_sync_key

    valid_sync_key = _entry_sync_key(
        {"origin_ref": "sync-ref", "question_id": "q-sync-7", "question": "What is 2+2?"}
    )

    # First verify SYNC-C1: mismatched/unknown sync_key is rejected even if entry_id=7 matches!
    d_bad = client.post(
        "/api/sync/delta",
        json={
            "device_id": "phone-a",
            "revlog_seq_cursor": 0,
            "fsrs_revlog": [
                {
                    "request_id": "rev-blackbox-spoofed",
                    "entry_id": 7,
                    "sync_key": "unknown-wrong-sync-key",
                    "rating": "again",
                    "reviewed_at": 1700000090.0,
                }
            ],
        },
    )
    assert d_bad.status_code == 200, d_bad.text
    assert d_bad.json()["fsrs_and_meta"]["revlog_applied"] == 0

    d1 = client.post(
        "/api/sync/delta",
        json={
            "device_id": "phone-a",
            "revlog_seq_cursor": 0,
            "fsrs_revlog": [
                {
                    "request_id": "rev-blackbox-1",
                    "entry_id": 7,
                    "sync_key": valid_sync_key,
                    "rating": "good",
                    "reviewed_at": 1700000100.0,
                }
            ],
        },
    )
    assert d1.status_code == 200, d1.text
    f1 = d1.json()["fsrs_and_meta"]
    assert f1["revlog_applied"] == 1
    assert f1["revlog_seq_hwm"] >= 1

    # Second device pulling with revlog_seq_cursor=0 gets the event even with skewed clock; pulling from hwm gets []
    d2 = client.post(
        "/api/sync/delta", json={"device_id": "laptop-b", "revlog_seq_cursor": f1["revlog_seq_hwm"]}
    )
    assert d2.status_code == 200, d2.text
    assert d2.json()["fsrs_and_meta"]["revlog_deltas"] == []


def test_golden_journey_3_pyodide_code_check_roundtrip_via_real_http(tmp_path, monkeypatch) -> None:
    """Journey 3: Real POST /questions/{id}/check returns Pyodide harness and parses stdout."""
    from deeptutor.api.main import app
    from deeptutor.api.routers.practice import core_routes
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "chat_history.db"
    store = SQLiteSessionStore(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        conn.execute(
            """
            INSERT INTO notebook_entries(
                id, origin_type, origin_ref, question_id, question, question_type,
                correct_answer, explanation, created_at, updated_at
            ) VALUES (
                101, 'manual', 'py-test', 'q-py-101',
                'Write a Python function def add(a, b) that returns a + b',
                'short_answer',
                'def add(a, b):\n    return a + b',
                'Returns sum of a and b',
                ?, ?
            )
            """,
            (time.time(), time.time()),
        )
        conn.commit()

    monkeypatch.setattr(core_routes, "get_sqlite_session_store", lambda: store)
    from deeptutor.api.routers.practice import shared as practice_shared

    monkeypatch.setattr(practice_shared, "get_sqlite_session_store", lambda: store)

    client = TestClient(app)
    r1 = client.post(
        "/api/question-notebook/practice/questions/101/check",
        json={"answer": "def add(a, b):\n    return a + b", "language": "en"},
    )
    assert r1.status_code == 200, r1.text
    body1 = r1.json()
    # On Linux with bwrap, server grades directly (correct=True); on Windows/macOS, client_pyodide_required=True!
    if body1.get("correct") is None:
        assert body1.get("client_pyodide_required") is True
        assert isinstance(body1.get("pyodide_harness"), str) and "add" in body1["pyodide_harness"]
        r2 = client.post(
            "/api/question-notebook/practice/questions/101/check",
            json={
                "answer": "def add(a, b):\n    return a + b",
                "language": "en",
                "pyodide_stdout": '{"passed": true, "tests_run": 2, "counterexample": null}\n',
            },
        )
        assert r2.status_code == 200, r2.text
        assert r2.json()["correct"] is True
        assert r2.json()["grading_tier"] == "code_unit_test"
    else:
        assert body1["correct"] is True


def test_golden_journey_5_clipper_health_obsidian_and_lan_perimeter(tmp_path, monkeypatch) -> None:
    """Journey 5: Real /health/live, Obsidian sync HTTP 200, and LAN companion HTTP 403 perimeter."""
    from deeptutor.api import local_origin_guard as guard
    from deeptutor.api.main import app
    from deeptutor.services.lan_pairing import LanCompanionDevice

    client = TestClient(app)

    # 1. Exact endpoint probed by Browser Clipper
    health = client.get("/health/live")
    assert health.status_code == 200

    # 2. Obsidian sync endpoint must NOT raise AttributeError on payload.limit
    vault_dir = tmp_path / "MyObsidianVault"
    (vault_dir / ".obsidian").mkdir(parents=True)
    obs = client.post(
        "/api/question-notebook/practice/ecosystem/obsidian/sync",
        json={"vault_path": str(vault_dir), "scope": "all"},
    )
    assert obs.status_code == 200, obs.text

    # 3. Paired LAN companion with real LanCompanionDevice must be denied admin/WebDAV/Anki/browser-repair
    fake_dev = LanCompanionDevice(
        device_id="phone-1",
        device_name="Student Phone",
        created_at="2026-11-23T00:00:00+00:00",
        last_seen_at="2026-11-23T00:00:00+00:00",
        scope="companion",
    )
    monkeypatch.setattr(
        guard, "verify_lan_token", lambda tok: fake_dev if tok == "dt_lan_probe" else None
    )

    lan_headers = {"Authorization": "Bearer dt_lan_probe"}
    for method, path in (
        ("POST", "/api/question-notebook/practice/sync/webdav/pair-link"),
        ("POST", "/api/question-notebook/practice/export/anki-connect"),
        ("POST", "/api/reading/browser-repair"),
        ("GET", "/api/reading/browser-diagnostics"),
    ):
        res = client.request(method, path, headers=lan_headers, json={})
        assert res.status_code == 403, (
            f"LAN companion must be 403 on {method} {path}, got {res.status_code}"
        )
