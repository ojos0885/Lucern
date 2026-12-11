"""Comprehensive unit & integration tests for Lucern v1.1 X2 Track T1:
- Anki 23.10+ .apkg (anki21b > anki21 > anki2, unicase collation, 3-tier dedup, revlog)
- Asymmetric Cognitive Trust Firewall (scheduler, mastery, analytics, storage, deterministic_sync)
- lucern.sync.v3 CRDT (fsrs_checkpoint_json, >2000 event folding, 4-step semilattice)
- LAN WebDAV SSRF guard & per-profile isolation
- Pocket LAN Companion endpoints (/pocket/api/due, /pocket/api/revlog)
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import time
import zipfile

import httpx
import pytest

from deeptutor.learning.mastery import (
    evaluate_dual_verification,
    verification_attempt_from_event,
)
from deeptutor.multi_user.context import reset_current_user, set_current_user
from deeptutor.multi_user.models import CurrentUser
from deeptutor.multi_user.paths import scope_for_user
from deeptutor.services.deterministic_sync import DeterministicSyncStore
from deeptutor.services.practice.exporter import (
    build_apkg_bytes,
    load_export_rows,
    push_to_anki_connect,
)
from deeptutor.services.practice.importing import MAX_ROWS, preview as preview_import
from deeptutor.services.practice.pocket_server import (
    start_pocket_session,
    stop_pocket_session,
)
from deeptutor.services.practice.scheduler import DAY, schedule
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.practice.sync_identity import entry_sync_key
from deeptutor.services.practice.webdav_sync import (
    MAX_EXPORTED_EVENTS,
    WEBDAV_SCHEMA_VERSION,
    _default_raw_config,
    export_sync_snapshot,
    load_webdav_config_public,
    merge_sync_snapshot,
    pack_snapshot_gzip,
    save_webdav_config,
    unpack_snapshot_gzip,
)
from deeptutor.services.practice.webdav_sync import (
    test_webdav_connection as probe_webdav_connection,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _build_synthetic_apkg(
    notes: list[tuple[int, str, str, str]],
    *,
    revlogs: list[tuple[int, int, int, int, int, int, int, int]] | None = None,
    use_anki21b: bool = False,
    include_unicase: bool = False,
    legacy_stub_in_anki2: bool = False,
) -> bytes:
    """Create a synthetic .apkg SQLite DB with optional zstd anki21b & revlog rows."""
    conn = sqlite3.connect(":memory:")
    conn.create_collation(
        "unicase",
        lambda a, b: ((a or "").lower() > (b or "").lower()) - ((a or "").lower() < (b or "").lower()),
    )
    if include_unicase:
        conn.execute(
            "CREATE TABLE notes (id INTEGER PRIMARY KEY, guid TEXT NOT NULL, mid INTEGER NOT NULL DEFAULT 1, "
            "mod INTEGER NOT NULL DEFAULT 0, usn INTEGER NOT NULL DEFAULT -1, "
            "tags TEXT NOT NULL COLLATE unicase, flds TEXT NOT NULL)"
        )
    else:
        conn.execute(
            "CREATE TABLE notes (id INTEGER PRIMARY KEY, guid TEXT NOT NULL, tags TEXT NOT NULL, flds TEXT NOT NULL)"
        )
    conn.execute(
        "CREATE TABLE cards (id INTEGER PRIMARY KEY, nid INTEGER NOT NULL, did INTEGER NOT NULL DEFAULT 1, "
        "ord INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute(
        "CREATE TABLE revlog (id INTEGER PRIMARY KEY, cid INTEGER NOT NULL, usn INTEGER NOT NULL DEFAULT -1, "
        "ease INTEGER NOT NULL, ivl INTEGER NOT NULL, lastIvl INTEGER NOT NULL, "
        "factor INTEGER NOT NULL, time INTEGER NOT NULL, type INTEGER NOT NULL)"
    )
    for nid, guid, flds, tags in notes:
        if include_unicase:
            conn.execute("INSERT INTO notes(id, guid, tags, flds) VALUES (?, ?, ?, ?)", (nid, guid, tags, flds))
        else:
            conn.execute("INSERT INTO notes(id, guid, tags, flds) VALUES (?, ?, ?, ?)", (nid, guid, tags, flds))
        conn.execute("INSERT INTO cards(id, nid) VALUES (?, ?)", (nid * 10 + 1, nid))
    for rev_ms, cid, ease, ivl, last_ivl, factor, time_ms, rev_type in revlogs or []:
        conn.execute(
            "INSERT INTO revlog(id, cid, ease, ivl, lastIvl, factor, time, type) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (rev_ms, cid, ease, ivl, last_ivl, factor, time_ms, rev_type),
        )
    db_bytes = conn.serialize()
    conn.close()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if use_anki21b:
            import zstandard as zstd

            zf.writestr("collection.anki21b", zstd.ZstdCompressor().compress(db_bytes))
        else:
            zf.writestr("collection.anki21", db_bytes)
        if legacy_stub_in_anki2:
            stub_conn = sqlite3.connect(":memory:")
            stub_conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, guid TEXT, flds TEXT, tags TEXT)")
            stub_conn.execute(
                "INSERT INTO notes VALUES (1, 'stub_guid', 'Please update Anki to view this deck\x1fStub', '')"
            )
            zf.writestr("collection.anki2", stub_conn.serialize())
            stub_conn.close()
        if use_anki21b and legacy_stub_in_anki2:
            stub21 = sqlite3.connect(":memory:")
            stub21.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, guid TEXT, flds TEXT, tags TEXT)")
            stub21.execute(
                "INSERT INTO notes VALUES (1, 'stub21', 'Legacy anki21 stub should lose to anki21b\x1fStub21', '')"
            )
            zf.writestr("collection.anki21", stub21.serialize())
            stub21.close()
    return buf.getvalue()


@pytest.mark.asyncio
async def test_apkg_anki21b_precedence_unicase_and_roundtrip_3tier_dedup(tmp_path: Path) -> None:
    # 1. Probe order: anki21b > anki21 > anki2 + unicase collation
    apkg_zstd = _build_synthetic_apkg(
        [(1, "g_zstd", "Real anki21b Question\x1fReal Answer", " Alpha ")],
        use_anki21b=True,
        include_unicase=True,
        legacy_stub_in_anki2=True,
    )
    prev = preview_import(apkg_zstd, "modern.apkg")
    assert len(prev["questions"]) == 1
    assert prev["questions"][0]["question"] == "Real anki21b Question"
    assert prev["questions"][0]["anki_guid"] == "g_zstd"

    # 2. Export -> re-import 3-tier deduplication + revlog ingestion
    db_path = tmp_path / "anki_roundtrip.sqlite3"
    sstore = SQLiteSessionStore(db_path)
    await sstore.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "document_analysis",
                "origin_ref": "mat_linalg",
                "question_id": "q_eig_1",
                "question": "State the Spectral Theorem for real symmetric matrices.",
                "question_type": "short_answer",
                "correct_answer": "Orthogonally diagonalizable with real eigenvalues.",
                "explanation": "A = Q D Q^T.",
                "is_correct": False,
                "result": "wrong",
                "knowledge_point_id": "linalg.spectral",
            }
        ],
    )
    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        initialize_practice(conn)
        conn.commit()

    rows = load_export_rows(db_path, scope="all")
    assert len(rows) == 1
    skey = rows[0]["sync_key"]
    assert len(skey) == 24

    apkg_bytes = build_apkg_bytes(rows, deck_name="Lucern · LinAlg")
    with zipfile.ZipFile(io.BytesIO(apkg_bytes)) as zf:
        c = sqlite3.connect(":memory:")
        c.deserialize(zf.read("collection.anki2"))
        note_row = c.execute("SELECT guid, tags, flds FROM notes").fetchone()
        c.close()
    assert note_row[0] == "lc_" + skey[:16]
    assert f"lucern::sk_{skey}" in note_row[1]
    assert f'"sync_key":"{skey}"' in note_row[2]

    # Build Anki-side modified deck:
    # - card 1 keeps lucern::sk_ tag + LucernMeta + adds revlog events (valid review, cram type=3, discarded type=4 & ease=0)
    # - card 2 strips lucern::sk_ tag & LucernMeta, keeps only guid="lc_" + skey[:16] (Tier 2 test)
    rev_base_ms = 1_750_000_000_000
    apkg_back = _build_synthetic_apkg(
        [
            (
                101,
                "lc_" + skey[:16],
                "State the Spectral Theorem for real symmetric matrices.\x1fOrthogonally diagonalizable with real eigenvalues.\x1f\x1f"
                + json.dumps({"sync_key": skey}),
                f" linalg.spectral lucern::sk_{skey} ",
            )
        ],
        revlogs=[
            (rev_base_ms + 1000, 1011, 3, 3, 1, 2500, 4200, 1),  # valid review (good)
            (rev_base_ms + 2000, 1011, 4, 5, 3, 2500, 3100, 3),  # cram (type=3)
            (rev_base_ms + 3000, 1011, 3, 10, 5, 2500, 1000, 4),  # manual reschedule (discard!)
            (rev_base_ms + 4000, 1011, 0, 10, 5, 2500, 1000, 1),  # ease=0 (discard!)
        ],
        use_anki21b=True,
    )
    prev_back = preview_import(apkg_back, "back.apkg")
    q_back = prev_back["questions"][0]
    assert q_back["lucern_sync_key"] == skey
    assert f"lucern::sk_{skey}" not in q_back["tags"]
    assert len(q_back["anki_revlog_events"]) == 2
    assert q_back["anki_revlog_events"][0]["is_cram"] is False
    assert q_back["anki_revlog_events"][1]["is_cram"] is True

    tok1 = pstore.stage_import("back.apkg", "bank", prev_back["questions"])
    res1 = pstore.commit_import(tok1)
    assert res1["created"] == 0
    assert res1["duplicates"] == 1
    assert res1["revlog_imported"] == 2

    # Idempotent re-commit of the same revlog must insert 0 duplicate cards & 0 duplicate events
    tok2 = pstore.stage_import("back2.apkg", "bank", prev_back["questions"])
    res2 = pstore.commit_import(tok2)
    assert res2["created"] == 0
    assert res2["duplicates"] == 1
    assert res2["revlog_imported"] == 0

    with pstore.connect() as conn:
        nb_count = conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0]
        assert nb_count == 1
        evs = conn.execute(
            "SELECT request_id, rating, is_cram, outcome_json FROM practice_review_events ORDER BY reviewed_at ASC"
        ).fetchall()
        assert len(evs) == 2
        assert evs[0]["request_id"] == "anki:" + hashlib.sha256(f"{skey}|{rev_base_ms + 1000}|3".encode()).hexdigest()[:20]
        assert evs[0]["is_cram"] == 0
        out0 = json.loads(evs[0]["outcome_json"])
        assert out0["self_report"] is True
        assert out0["trust_tier"] == "L1_flashcard"
        assert out0["grading_tier"] == "self_report"
        assert evs[1]["is_cram"] == 1

    # Tier 2 match: no lucern::sk_ tag, no LucernMeta, slightly modified stem, matched via guid="lc_" + skey[:16]
    apkg_tier2 = _build_synthetic_apkg(
        [(202, "lc_" + skey[:16], "Spectral Theorem (edited in Anki)\x1fOrthogonally diagonalizable.", "")]
    )
    prev_t2 = preview_import(apkg_tier2, "tier2.apkg")
    res_t2 = pstore.commit_import(pstore.stage_import("tier2.apkg", "bank", prev_t2["questions"]))
    assert res_t2["created"] == 0 and res_t2["duplicates"] == 1

    # Decoupled > 500-card deck lookup: card at index 550 with lucern::sk_ & revlog must still match & import revlog
    big_notes = [
        (i, f"ext_{i}", f"External Card #{i}\x1fAnswer #{i}", "") for i in range(1, MAX_ROWS + 51)
    ]
    big_notes.append(
        (
            9999,
            "lc_" + skey[:16],
            "State the Spectral Theorem for real symmetric matrices.\x1fOrthogonally diagonalizable with real eigenvalues.",
            f" lucern::sk_{skey} ",
        )
    )
    apkg_big = _build_synthetic_apkg(
        big_notes,
        revlogs=[(rev_base_ms + 9000, 99991, 1, 0, 1, 2500, 1500, 1)],  # again
    )
    prev_big = preview_import(apkg_big, "big.apkg")
    assert prev_big["truncated"] is True
    res_big = pstore.commit_import(pstore.stage_import("big.apkg", "bank", prev_big["questions"]))
    assert res_big["created"] == MAX_ROWS
    assert res_big["duplicates"] == 1
    assert res_big["revlog_imported"] == 1


def test_push_to_anki_connect_includes_lucern_sync_tag(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[dict] = []

    class _FakeResp:
        def __init__(self, data: bytes) -> None:
            self._data = data

        def read(self) -> bytes:
            return self._data

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeOpener:
        def open(self, req, timeout=4.0):
            payload = json.loads(req.data.decode("utf-8"))
            captured.append(payload)
            if payload["action"] == "addNotes":
                return _FakeResp(json.dumps({"result": [12345], "error": None}).encode("utf-8"))
            return _FakeResp(json.dumps({"result": True, "error": None}).encode("utf-8"))

    monkeypatch.setattr("urllib.request.build_opener", lambda *a, **kw: _FakeOpener())
    res = push_to_anki_connect(
        [
            {
                "id": 1,
                "sync_key": "abc123def456789012345678",
                "question": "Q1",
                "options": {},
                "correct_answer": "A1",
                "explanation": "",
                "citation": "",
                "kc_tag": "math",
            }
        ]
    )
    assert res["added"] == 1
    add_call = [c for c in captured if c["action"] == "addNotes"][0]
    tags = add_call["params"]["notes"][0]["tags"]
    assert "lucern::sk_abc123def456789012345678" in tags


def test_asymmetric_trust_firewall_scheduler_mastery_analytics_and_high_trust_protection(
    tmp_path: Path,
) -> None:
    now = 1_750_100_000.0
    prior_state = {
        "interval_days": 14.0,
        "ease": 2.6,
        "stability": 18.5,
        "difficulty": 4.2,
        "card_state": "review",
        "streak": 5,
        "lapses": 1,
        "review_count": 6,
        "last_review_at": now - 10 * DAY,
        "effective_anchor_at": now - 10 * DAY,
        "last_explicit_stability": 18.5,
        "consecutive_implicit_count": 2,
    }

    # 1. Scheduler: self_report hard -> [1, 2], good/easy -> [3, 4], zero stability/streak/FIRe inflation
    s_hard = schedule(prior_state, "hard", now, self_report=True)
    assert 1.0 <= s_hard["interval_days"] <= 2.0
    assert s_hard["stability"] == 18.5
    assert s_hard["streak"] == 5
    assert s_hard["lapses"] == 1
    assert s_hard["consecutive_implicit_count"] == 2

    s_good = schedule(prior_state, "good", now, self_report=True)
    assert 3.0 <= s_good["interval_days"] <= 4.0
    assert s_good["stability"] == 18.5
    assert s_good["streak"] == 5

    s_easy_cap = schedule(prior_state, "easy", now, self_report=True, days_to_exam=2)
    assert s_easy_cap["interval_days"] == 1.0
    assert s_easy_cap["exam_capped"] is True

    s_again = schedule(prior_state, "again", now, self_report=True)
    assert s_again["lapses"] == 2
    assert s_again["streak"] == 0

    # 2. Mastery: L1_flashcard / self_report never earn independent or unprompted_recall credit
    a1 = verification_attempt_from_event(
        {"outcome": {"correct": True, "self_report": True, "trust_tier": "L1_flashcard"}},
        passed=True,
    )
    a2 = verification_attempt_from_event(
        {"outcome_json": json.dumps({"correct": True, "grading_tier": "self_report"})},
        passed=True,
    )
    assert a1.independent is False and a1.unprompted_recall is False
    assert a2.independent is False and a2.unprompted_recall is False
    decision = evaluate_dual_verification([a1, a2])
    assert decision.eligible_for_promotion is False
    assert decision.independent_pass_count == 0

    # 3. High-trust protection + analytics exclusion
    db_path = tmp_path / "trust_firewall.sqlite3"
    sstore = SQLiteSessionStore(db_path)
    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "ht_test",
                    "question_id": "q_ht_1",
                    "question": "2 + 3 = ?",
                    "question_type": "fill_blank",
                    "correct_answer": "5",
                    "is_correct": False,
                    "result": "wrong",
                }
            ],
        )
    )
    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        initialize_practice(conn)
        eid = int(conn.execute("SELECT id FROM notebook_entries LIMIT 1").fetchone()[0])
        conn.execute(
            "INSERT OR IGNORE INTO practice_review_state(entry_id, first_wrong_at, due_at, version) VALUES (?, ?, ?, 0)",
            (eid, now - 20 * DAY, now - 5 * DAY),
        )
        conn.commit()

    # High-trust closed-book review at T_high = now - 2 * DAY
    t_high = now - 2 * DAY
    out_ht = pstore.review(eid, "ht-1", 0, "good", "5", now=t_high, self_report=False)
    assert out_ht["grading_tier"] == "exact"
    assert out_ht["correct"] is True
    ht_due = out_ht["due_at"]
    ht_stab = out_ht["stability"]

    # External L1 flashcard review with reviewed_at <= T_high (submitted later, so higher rowid!)
    t_old_flashcard = t_high - 100.0
    out_old_fc = pstore.review(
        eid, "fc-old-1", int(out_ht["version"]), "again", "", now=t_old_flashcard, self_report=True
    )
    assert out_old_fc["archived_only"] is True
    assert pstore.evidence(eid)["state"] == "independent"
    assert pstore.evidence_batch([eid])["items"][0]["state"] == "independent"

    with pstore.connect() as conn:
        st_after = conn.execute("SELECT * FROM practice_review_state WHERE entry_id=?", (eid,)).fetchone()
        assert float(st_after["due_at"]) == pytest.approx(ht_due)
        assert float(st_after["stability"]) == pytest.approx(ht_stab)
        assert int(st_after["is_mistake"]) == 1  # untouched
        assert int(st_after["lapses"]) == 0  # again at T <= T_high did NOT mutate lapses!

        # Analytics North Star must exclude L1_flashcard / self_report
        ana = pstore.analytics("UTC", days=30, now=now)
        assert ana["north_star"]["delayed_retention"]["samples"] == 0

    # Also test DeterministicSyncStore._recompute_fsrs_states_unlocked high-trust protection
    sync_store = DeterministicSyncStore(db_path=db_path, blobs_dir=tmp_path / "blobs")
    skey = entry_sync_key({"origin_ref": "ht_test", "question_id": "q_ht_1", "question": "2 + 3 = ?"})
    sync_store.replay_fsrs_revlog_idempotent(
        [
            {
                "request_id": "anki-late-insert-old-ts",
                "sync_key": skey,
                "rating": "again",
                "reviewed_at": t_high - 500.0,
                "outcome_json": json.dumps({"self_report": True, "trust_tier": "L1_flashcard", "source": "anki_apkg"}),
            }
        ],
        session_db_path=db_path,
    )
    with pstore.connect() as conn:
        st_sync = conn.execute("SELECT * FROM practice_review_state WHERE entry_id=?", (eid,)).fetchone()
        assert int(st_sync["lapses"]) == 0
        assert float(st_sync["stability"]) == pytest.approx(ht_stab)


def test_lucern_sync_v3_checkpoint_migration_folding_and_crdt_semilattice(tmp_path: Path) -> None:
    # 1. Schema migration on an older DB without fsrs_checkpoint_json
    old_db = tmp_path / "old_schema.sqlite3"
    with sqlite3.connect(old_db) as conn:
        conn.execute(
            "CREATE TABLE notebook_entries (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, "
            "origin_type TEXT, origin_ref TEXT, turn_id TEXT DEFAULT '', question_id TEXT, "
            "question TEXT, question_type TEXT, options_json TEXT, correct_answer TEXT, "
            "explanation TEXT, difficulty TEXT, user_answer TEXT, source TEXT, material_id TEXT DEFAULT '', "
            "material_title TEXT DEFAULT '', section_id TEXT DEFAULT '', section_title TEXT DEFAULT '', "
            "knowledge_point_id TEXT DEFAULT '', is_correct INTEGER, result TEXT, "
            "created_at REAL, updated_at REAL, resolved INTEGER DEFAULT 0, response_time REAL)"
        )
        conn.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, deleted_at REAL)")
        conn.execute(
            "CREATE TABLE practice_review_state (entry_id INTEGER PRIMARY KEY, is_mistake INTEGER DEFAULT 1, "
            "first_wrong_at REAL NOT NULL, due_at REAL NOT NULL, interval_days REAL DEFAULT 1, "
            "ease REAL DEFAULT 2.5, streak INTEGER DEFAULT 0, lapses INTEGER DEFAULT 0, "
            "review_count INTEGER DEFAULT 0, last_review_at REAL, version INTEGER DEFAULT 0)"
        )
        initialize_practice(conn)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(practice_review_state)").fetchall()}
        assert "fsrs_checkpoint_json" in cols

    # 2. >2,000 events checkpoint folding + roundtrip convergence
    big_db = tmp_path / "big_2005.sqlite3"
    sstore = SQLiteSessionStore(big_db)
    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "ckpt",
                    "question_id": "q_ckpt_1",
                    "question": "Checkpoint card 1",
                    "question_type": "short_answer",
                    "correct_answer": "yes",
                    "is_correct": False,
                    "result": "wrong",
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "ckpt",
                    "question_id": "q_ckpt_2",
                    "question": "Recent card 2",
                    "question_type": "short_answer",
                    "correct_answer": "yes",
                    "is_correct": False,
                    "result": "wrong",
                },
            ],
        )
    )
    pstore = PracticeStore(big_db)
    t0 = 1_700_000_000.0
    with pstore.connect() as conn:
        initialize_practice(conn)
        e1 = int(conn.execute("SELECT id FROM notebook_entries WHERE question_id='q_ckpt_1'").fetchone()[0])
        e2 = int(conn.execute("SELECT id FROM notebook_entries WHERE question_id='q_ckpt_2'").fetchone()[0])
        # Card 1 gets 5 older events; Card 2 gets 2001 newer events so Card 1 is entirely below cutoff!
        for i in range(5):
            conn.execute(
                "INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json) "
                "VALUES (?, ?, 'good', 'yes', ?, ?)",
                (f"c1-{i}", e1, t0 + i * DAY, json.dumps({"correct": True, "grading_tier": "exact"})),
            )
        for j in range(MAX_EXPORTED_EVENTS + 1):
            conn.execute(
                "INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json) "
                "VALUES (?, ?, 'good', 'yes', ?, ?)",
                (f"c2-{j:04d}", e2, t0 + 1000 * DAY + j * 60.0, json.dumps({"correct": True, "grading_tier": "exact"})),
            )
        conn.commit()

    snap_big = export_sync_snapshot(big_db, now=t0 + 2000 * DAY)
    assert snap_big["schema_version"] == WEBDAV_SCHEMA_VERSION == "lucern.sync.v3"
    assert len(snap_big["events"]) == MAX_EXPORTED_EVENTS
    c1_entry = [e for e in snap_big["entries"] if e["question_id"] == "q_ckpt_1"][0]
    assert "fsrs_checkpoint" in c1_entry
    assert c1_entry["fsrs_checkpoint"]["review_count"] == 5

    # Verify unpack accepts v3, v2, v1
    gz_v3, _ = pack_snapshot_gzip(snap_big)
    assert unpack_snapshot_gzip(gz_v3)["schema_version"] == "lucern.sync.v3"
    gz_v2, _ = pack_snapshot_gzip({**snap_big, "schema_version": "lucern.sync.v2"})
    assert unpack_snapshot_gzip(gz_v2)["schema_version"] == "lucern.sync.v2"

    # Merge into empty peer DB: Card 1 has 0 post-checkpoint events, yet checkpoint materializes into practice_review_state!
    peer_db = tmp_path / "peer_ckpt.sqlite3"
    merge_res = merge_sync_snapshot(peer_db, snap_big)
    assert merge_res["updated_states"] == 2
    with PracticeStore(peer_db).connect() as conn:
        pe1 = int(conn.execute("SELECT id FROM notebook_entries WHERE question_id='q_ckpt_1'").fetchone()[0])
        st1 = conn.execute("SELECT * FROM practice_review_state WHERE entry_id=?", (pe1,)).fetchone()
        assert st1 is not None
        assert int(st1["review_count"]) == 5
        assert st1["fsrs_checkpoint_json"] is not None

    # 3. CRDT Semilattice Laws: Commutativity merge(A,B)==merge(B,A), Associativity, Idempotency merge(A,A)==A
    def _make_device(name: str, evs: list[tuple[str, str, float, float | None]]) -> Path:
        p = tmp_path / f"{name}.sqlite3"
        ss = SQLiteSessionStore(p)
        asyncio.run(
            ss.upsert_notebook_entries(
                None,
                [
                    {
                        "origin_type": "external_import",
                        "origin_ref": "crdt",
                        "question_id": "q_crdt_1",
                        "question": "CRDT Law Test",
                        "question_type": "short_answer",
                        "correct_answer": "42",
                        "is_correct": False,
                        "result": "wrong",
                    }
                ],
            )
        )
        ps = PracticeStore(p)
        with ps.connect() as c:
            initialize_practice(c)
            eid = int(c.execute("SELECT id FROM notebook_entries LIMIT 1").fetchone()[0])
            for rid, rating, ts_ev, undone in evs:
                c.execute(
                    "INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json, undone_at) "
                    "VALUES (?, ?, ?, '42', ?, ?, ?)",
                    (rid, eid, rating, ts_ev, json.dumps({"correct": rating != "again", "grading_tier": "exact"}), undone),
                )
            c.commit()
        DeterministicSyncStore(db_path=p, blobs_dir=tmp_path / f"b_{name}").replay_fsrs_revlog_idempotent(
            [], session_db_path=p
        )
        with ps.connect() as c:
            DeterministicSyncStore._recompute_fsrs_states_unlocked(c, {eid}, db_path=p)
            c.commit()
        return p

    ts_tie = 1_750_000_000.0
    db_a = _make_device("dev_a", [("req_b", "good", ts_tie, None), ("req_a", "again", ts_tie, 1750000010.0)])
    db_b = _make_device("dev_b", [("req_a", "again", ts_tie, None), ("req_c", "easy", ts_tie + DAY, None)])
    db_c = _make_device("dev_c", [("req_d", "hard", ts_tie + 2 * DAY, None)])

    snap_a = export_sync_snapshot(db_a, now=ts_tie + 5 * DAY)
    snap_b = export_sync_snapshot(db_b, now=ts_tie + 5 * DAY)
    snap_c = export_sync_snapshot(db_c, now=ts_tie + 5 * DAY)

    def _state_signature(dbp: Path) -> tuple:
        with PracticeStore(dbp).connect() as c:
            st = dict(c.execute("SELECT * FROM practice_review_state LIMIT 1").fetchone())
            st.pop("entry_id", None)
            evs = [
                (r["request_id"], r["undone_at"])
                for r in c.execute("SELECT request_id, undone_at FROM practice_review_events ORDER BY request_id ASC")
            ]
        return (st, evs)

    # Idempotency: merge(A, A) == A
    sig_a_before = _state_signature(db_a)
    res_idem = merge_sync_snapshot(db_a, snap_a)
    assert res_idem["merged_events"] == 0 and res_idem["updated_states"] == 0
    assert _state_signature(db_a) == sig_a_before

    # Commutativity: merge(A, B) == merge(B, A)
    ab_db = _make_device("ab", [("req_b", "good", ts_tie, None), ("req_a", "again", ts_tie, 1750000010.0)])
    ba_db = _make_device("ba", [("req_a", "again", ts_tie, None), ("req_c", "easy", ts_tie + DAY, None)])
    merge_sync_snapshot(ab_db, snap_b)
    merge_sync_snapshot(ba_db, snap_a)
    assert _state_signature(ab_db) == _state_signature(ba_db)

    # Associativity: merge(merge(A, B), C) == merge(A, merge(B, C))
    merge_sync_snapshot(ab_db, snap_c)
    bc_db = _make_device("bc", [("req_a", "again", ts_tie, None), ("req_c", "easy", ts_tie + DAY, None)])
    merge_sync_snapshot(bc_db, snap_c)
    snap_bc = export_sync_snapshot(bc_db, now=ts_tie + 5 * DAY)
    a_bc_db = _make_device("a_bc", [("req_b", "good", ts_tie, None), ("req_a", "again", ts_tie, 1750000010.0)])
    merge_sync_snapshot(a_bc_db, snap_bc)
    assert _state_signature(ab_db) == _state_signature(a_bc_db)


@pytest.mark.asyncio
async def test_lan_webdav_ssrf_guard_and_profile_isolation(tmp_path: Path) -> None:
    cfg_path = tmp_path / "webdav.json"
    backup_dir = tmp_path / "backups"

    # Default allow_lan_webdav=False blocks RFC1918
    with pytest.raises(ValueError):
        save_webdav_config({"base_url": "http://192.168.1.50:5244/dav/"}, config_path=cfg_path)

    # allow_lan_webdav=True permits RFC1918
    pub = save_webdav_config(
        {
            "enabled": True,
            "allow_lan_webdav": True,
            "preset": "alist",
            "base_url": "http://192.168.1.50:5244/dav/",
            "username": "nas",
            "password": "secret",
        },
        config_path=cfg_path,
        backup_dir=backup_dir,
    )
    assert pub["allow_lan_webdav"] is True
    assert pub["schema_version"] == "lucern.sync.v3"
    assert "last_sync_at" in pub

    # Even with allow_lan_webdav=True, ALWAYS block cloud metadata, link-local, loopback, unspecified, tricks
    for forbidden in (
        "http://169.254.169.254/latest/meta-data/",
        "http://[fe80::1]/dav/",
        "http://127.0.0.1:8001/dav/",
        "http://[::1]:8001/dav/",
        "http://[::ffff:127.0.0.1]/dav/",
        "http://localhost:8001/dav/",
        "http://0.0.0.0/dav/",
        "http://2130706433/dav/",
        "http://127.0.0.1.nip.io/dav/",
    ):
        with pytest.raises(ValueError):
            save_webdav_config(
                {"allow_lan_webdav": True, "base_url": forbidden}, config_path=cfg_path
            )

    # Mock transport connection check passes with allow_lan_webdav=True
    transport = httpx.MockTransport(lambda req: httpx.Response(207))
    probe = await probe_webdav_connection(
        override={"allow_lan_webdav": True, "base_url": "http://192.168.1.50:5244/dav/"},
        config_path=cfg_path,
        transport=transport,
    )
    assert probe["ok"] is True

    # Toggling allow_lan_webdav=False rejects existing private base_url
    with pytest.raises(ValueError):
        save_webdav_config({"allow_lan_webdav": False}, config_path=cfg_path)

    # Toggling allow_lan_webdav=False with empty base_url succeeds
    save_webdav_config({"allow_lan_webdav": True, "base_url": ""}, config_path=cfg_path)
    pub_off = save_webdav_config({"allow_lan_webdav": False}, config_path=cfg_path)
    assert pub_off["allow_lan_webdav"] is False

    # Per-profile remote_folder isolation for local family profiles
    token = set_current_user(
        CurrentUser(
            id="fp_abc123def456",
            username="Alex",
            role="admin",
            scope=scope_for_user("fp_abc123def456", is_admin=False),
            is_local_family_profile=True,
        )
    )
    try:
        assert _default_raw_config()["remote_folder"] == "Lucern/fp_abc123def456"
        pub_cfg = load_webdav_config_public(config_path=tmp_path / "nonexistent_webdav.json")
        assert pub_cfg["remote_folder"] == "Lucern/fp_abc123def456"
    finally:
        reset_current_user(token)


@pytest.mark.asyncio
async def test_pocket_lan_due_and_revlog_trust_firewall(tmp_path: Path) -> None:
    db_path = tmp_path / "pocket_x2.sqlite3"
    sstore = SQLiteSessionStore(db_path)
    await sstore.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "pocket_test",
                "question_id": "q_p_1",
                "question": "Define Bayes' rule.",
                "question_type": "short_answer",
                "correct_answer": "P(A|B) = P(B|A)P(A)/P(B)",
                "difficulty": "medium",
                "is_correct": False,
                "result": "wrong",
            }
        ],
    )
    pstore = PracticeStore(db_path)
    now = time.time()
    with pstore.connect() as conn:
        initialize_practice(conn)
        eid = int(conn.execute("SELECT id FROM notebook_entries LIMIT 1").fetchone()[0])
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, interval_days, review_count, version) "
            "VALUES (?, 1, ?, ?, 1.0, 1, 1)",
            (eid, now - 2 * DAY, now - 60),
        )
        conn.commit()

    started = await start_pocket_session(db_path, workspace_id="ws-p", bind_host="127.0.0.1")
    try:
        port = int(started["port"])
        pair_path = "/" + str(started["pair_url"]).split("/", 3)[3]

        async def _http(method: str, path: str, *, cookie: str = "", body: bytes = b""):
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            hdrs = [f"{method} {path} HTTP/1.1", f"Host: 127.0.0.1:{port}"]
            if cookie:
                hdrs.append(f"Cookie: {cookie}")
            if body:
                hdrs.append("Content-Type: application/json")
                hdrs.append(f"Content-Length: {len(body)}")
            writer.write(("\r\n".join(hdrs) + "\r\n\r\n").encode("latin-1") + body)
            await writer.drain()
            raw = await reader.read()
            writer.close()
            await writer.wait_closed()
            head, resp_body = raw.split(b"\r\n\r\n", 1)
            status = int(head.decode("latin-1").split("\r\n")[0].split(" ")[1])
            rh = {
                l.split(":", 1)[0].strip().lower(): l.split(":", 1)[1].strip()
                for l in head.decode("latin-1").split("\r\n")[1:]
                if ":" in l
            }
            return status, rh, resp_body

        # Unauthenticated /pocket/api/due must return 401
        s_unauth, _, _ = await _http("GET", "/pocket/api/due")
        assert s_unauth == 401

        # Pair once
        s_pair, h_pair, _ = await _http("GET", pair_path)
        assert s_pair == 302
        cookie = h_pair["set-cookie"].split(";", 1)[0]

        # GET /pocket/api/due returns <=30 due items with sync_key
        s_due, _, b_due = await _http("GET", "/pocket/api/due", cookie=cookie)
        assert s_due == 200
        due_data = json.loads(b_due)
        assert due_data["count"] == 1
        item = due_data["items"][0]
        assert item["entry_id"] == eid
        assert len(item["sync_key"]) == 24
        assert item["question"] == "Define Bayes' rule."

        # Blocked paths return 404
        s_settings, _, _ = await _http("GET", "/api/settings", cookie=cookie)
        assert s_settings == 404

        # Invalid revlog returns 422
        s_bad, _, _ = await _http(
            "POST",
            "/pocket/api/revlog",
            cookie=cookie,
            body=json.dumps({"rating": "invalid", "request_id": "r1"}).encode("utf-8"),
        )
        assert s_bad == 422

        # Valid revlog: client tries to spoof self_report=False & trust_tier="exact"; server MUST overwrite!
        rev_payload = json.dumps(
            {
                "request_id": "pocket-req-1",
                "sync_key": item["sync_key"],
                "rating": "good",
                "reviewed_at": now,
                "self_report": False,
                "trust_tier": "exact",
                "correct": True,
            }
        ).encode("utf-8")
        s_rev1, _, b_rev1 = await _http("POST", "/pocket/api/revlog", cookie=cookie, body=rev_payload)
        assert s_rev1 == 200
        d_rev1 = json.loads(b_rev1)
        assert d_rev1["ok"] is True
        assert d_rev1["applied"] == 1
        assert d_rev1["acked_ids"] == ["pocket-req-1"]

        # Idempotent replay returns applied == 0 and still acks
        s_rev2, _, b_rev2 = await _http("POST", "/pocket/api/revlog", cookie=cookie, body=rev_payload)
        assert s_rev2 == 200
        d_rev2 = json.loads(b_rev2)
        assert d_rev2["applied"] == 0
        assert d_rev2["acked_ids"] == ["pocket-req-1"]

        with pstore.connect() as conn:
            ev = conn.execute(
                "SELECT outcome_json FROM practice_review_events WHERE request_id='pocket-req-1'"
            ).fetchone()
            out = json.loads(ev["outcome_json"])
            assert out["self_report"] is True
            assert out["trust_tier"] == "L1_flashcard"
            assert out["grading_tier"] == "self_report"
            assert out["review_source"] == "pocket_lan"
    finally:
        await stop_pocket_session(db_path)


def test_regression_consecutive_self_report_never_fabricates_stability_or_difficulty(
    tmp_path: Path,
) -> None:
    """Gate 2 Bug 1 regression: 2+ consecutive self_report=True reviews on an unverified card
    must keep stability=None and difficulty unchanged (both direct schedule() and .apkg commit_import)."""
    now = 1_750_200_000.0
    unverified = {
        "interval_days": 1.0,
        "ease": 2.5,
        "stability": None,
        "difficulty": None,
        "card_state": "new",
        "streak": 0,
        "lapses": 0,
        "review_count": 0,
        "last_review_at": None,
    }
    st1 = schedule(unverified, "good", now, self_report=True)
    assert st1["stability"] is None
    assert st1["difficulty"] is None
    assert st1["review_count"] == 1

    st2 = schedule(st1, "easy", now + 3 * DAY, self_report=True)
    assert st2["stability"] is None
    assert st2["difficulty"] is None
    assert st2["review_count"] == 2

    st3 = schedule(st2, "hard", now + 6 * DAY, self_report=True)
    assert st3["stability"] is None
    assert st3["difficulty"] is None
    assert st3["review_count"] == 3

    # Also verify via .apkg import with 3 consecutive L1 self-report revlog events
    db_path = tmp_path / "unverified_apkg_sr.sqlite3"
    SQLiteSessionStore(db_path)
    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        initialize_practice(conn)
        conn.commit()

    rev_ms = 1_750_200_000_000
    apkg = _build_synthetic_apkg(
        [(1, "unv_1", "Unverified card?\x1fYes", "")],
        revlogs=[
            (rev_ms + 1000, 11, 3, 3, 1, 2500, 2000, 1),
            (rev_ms + 86_401_000, 11, 4, 4, 3, 2500, 2000, 1),
            (rev_ms + 172_801_000, 11, 2, 2, 4, 2500, 2000, 1),
        ],
    )
    prev = preview_import(apkg, "unverified_3x.apkg")
    tok = pstore.stage_import("unverified_3x.apkg", "bank", prev["questions"])
    res = pstore.commit_import(tok)
    assert res["revlog_imported"] == 3
    with pstore.connect() as conn:
        st = conn.execute("SELECT stability, difficulty, review_count FROM practice_review_state").fetchone()
        assert st["stability"] is None
        assert st["difficulty"] is None
        assert int(st["review_count"]) == 3


def test_regression_blocked_l1_event_does_not_overwrite_first_wrong_at(tmp_path: Path) -> None:
    """Gate 2 Bug 2 regression: high-trust exact/sympy event at T must preserve first_wrong_at == T
    when a blocked L1_flashcard event at T - 10 is replayed."""
    db_path = tmp_path / "ht_first_wrong.sqlite3"
    sstore = SQLiteSessionStore(db_path)
    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "ht_fw",
                    "question_id": "q_fw_1",
                    "question": "3 + 4 = ?",
                    "question_type": "fill_blank",
                    "correct_answer": "7",
                    "is_correct": False,
                    "result": "wrong",
                }
            ],
        )
    )
    t_high = 1_750_300_000.0
    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        initialize_practice(conn)
        eid = int(conn.execute("SELECT id FROM notebook_entries LIMIT 1").fetchone()[0])
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, version) "
            "VALUES (?, 0, ?, ?, 0)",
            (eid, t_high, t_high),
        )
        conn.commit()

    pstore.review(eid, "ht-fw-1", 0, "good", "7", now=t_high, self_report=False)
    skey = entry_sync_key({"origin_ref": "ht_fw", "question_id": "q_fw_1", "question": "3 + 4 = ?"})
    sync_store = DeterministicSyncStore(db_path=db_path, blobs_dir=tmp_path / "blobs_fw")
    sync_store.replay_fsrs_revlog_idempotent(
        [
            {
                "request_id": "anki-blocked-old",
                "sync_key": skey,
                "rating": "again",
                "reviewed_at": t_high - 10.0,
                "outcome_json": json.dumps(
                    {"self_report": True, "trust_tier": "L1_flashcard", "source": "anki_apkg"}
                ),
            }
        ],
        session_db_path=db_path,
    )
    with pstore.connect() as conn:
        st = conn.execute("SELECT first_wrong_at, is_mistake FROM practice_review_state WHERE entry_id=?", (eid,)).fetchone()
        assert float(st["first_wrong_at"]) == pytest.approx(t_high)
        assert int(st["is_mistake"]) == 0


def test_regression_checkpoint_is_mistake_and_3way_undone_again_commutativity(tmp_path: Path) -> None:
    """Gate 2 Bug 3 regression:
    (a) >2000 event checkpoint folding preserves is_mistake=True when an again/is_mistake event was folded.
    (b) 3-way CRDT merge (ABC == BCA == CBA) converges identically on is_mistake when an again event is undone."""
    # (a) Checkpoint folding preserves is_mistake=True
    big_db = tmp_path / "ckpt_mistake.sqlite3"
    sstore = SQLiteSessionStore(big_db)
    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "ckpt_m",
                    "question_id": "q_m_1",
                    "question": "Folded mistake card",
                    "question_type": "fill_blank",
                    "correct_answer": "yes",
                    "is_correct": False,
                    "result": "wrong",
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "ckpt_m",
                    "question_id": "q_m_2",
                    "question": "Filler recent card",
                    "question_type": "fill_blank",
                    "correct_answer": "yes",
                    "is_correct": False,
                    "result": "wrong",
                },
            ],
        )
    )
    pstore = PracticeStore(big_db)
    t0 = 1_700_000_000.0
    with pstore.connect() as conn:
        initialize_practice(conn)
        e1 = int(conn.execute("SELECT id FROM notebook_entries WHERE question_id='q_m_1'").fetchone()[0])
        e2 = int(conn.execute("SELECT id FROM notebook_entries WHERE question_id='q_m_2'").fetchone()[0])
        conn.execute(
            "INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json) "
            "VALUES (?, ?, 'again', 'no', ?, ?)",
            ("m1-again", e1, t0, json.dumps({"correct": False, "grading_tier": "exact"})),
        )
        conn.execute(
            "INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json) "
            "VALUES (?, ?, 'good', 'yes', ?, ?)",
            ("m1-good", e1, t0 + 2 * DAY, json.dumps({"correct": True, "grading_tier": "exact"})),
        )
        for j in range(MAX_EXPORTED_EVENTS):
            conn.execute(
                "INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json) "
                "VALUES (?, ?, 'good', 'yes', ?, ?)",
                (f"m2-{j:04d}", e2, t0 + 1000 * DAY + j * 60.0, json.dumps({"correct": True, "grading_tier": "exact"})),
            )
        conn.commit()

    snap = export_sync_snapshot(big_db, now=t0 + 2000 * DAY)
    m1_entry = [e for e in snap["entries"] if e["question_id"] == "q_m_1"][0]
    assert m1_entry["fsrs_checkpoint"]["lapses"] == 1
    assert m1_entry["fsrs_checkpoint"]["is_mistake"] is True

    # (b) 3-way merge order invariance (ABC == BCA == CBA) on is_mistake after `again` undo
    ts_base = 1_750_500_000.0

    def _seed_dev(name: str, evs: list[tuple[str, str, float, float | None]]) -> Path:
        p = tmp_path / f"threeway_{name}.sqlite3"
        ss = SQLiteSessionStore(p)
        asyncio.run(
            ss.upsert_notebook_entries(
                None,
                [
                    {
                        "origin_type": "external_import",
                        "origin_ref": "threeway",
                        "question_id": "q_3w_1",
                        "question": "3-way CRDT card",
                        "question_type": "fill_blank",
                        "correct_answer": "42",
                        "is_correct": None,
                        "result": "ungraded",
                        "created_at": ts_base - DAY,
                        "updated_at": ts_base - DAY,
                    }
                ],
            )
        )
        ps = PracticeStore(p)
        with ps.connect() as c:
            initialize_practice(c)
            eid = int(c.execute("SELECT id FROM notebook_entries LIMIT 1").fetchone()[0])
            for rid, rating, ts_ev, undone in evs:
                c.execute(
                    "INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json, undone_at) "
                    "VALUES (?, ?, ?, '42', ?, ?, ?)",
                    (rid, eid, rating, ts_ev, json.dumps({"correct": rating != "again", "grading_tier": "exact"}), undone),
                )
            DeterministicSyncStore._recompute_fsrs_states_unlocked(c, {eid}, db_path=p)
            c.commit()
        return p

    # A has undone `again`, B has active `again` (not yet undone), C has `good`
    evs_a = [("ev_again", "again", ts_base, ts_base + 5.0)]
    evs_b = [("ev_again", "again", ts_base, None)]
    evs_c = [("ev_good", "good", ts_base + DAY, None)]

    snap_a = export_sync_snapshot(_seed_dev("src_a", evs_a), now=ts_base + 5 * DAY)
    snap_b = export_sync_snapshot(_seed_dev("src_b", evs_b), now=ts_base + 5 * DAY)
    snap_c = export_sync_snapshot(_seed_dev("src_c", evs_c), now=ts_base + 5 * DAY)

    def _run_order(order_name: str, init_evs: list, snaps: list[dict]) -> dict:
        d = _seed_dev(order_name, init_evs)
        for s in snaps:
            merge_sync_snapshot(d, s)
        with PracticeStore(d).connect() as c:
            st = dict(c.execute("SELECT * FROM practice_review_state LIMIT 1").fetchone())
            st.pop("entry_id", None)
        return st

    st_abc = _run_order("abc", evs_a, [snap_b, snap_c])
    st_bca = _run_order("bca", evs_b, [snap_c, snap_a])
    st_cba = _run_order("cba", evs_c, [snap_b, snap_a])
    assert st_abc["is_mistake"] == 0
    assert st_abc == st_bca == st_cba
