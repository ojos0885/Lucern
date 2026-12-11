from __future__ import annotations

import asyncio
from contextlib import closing
import inspect
import io
from pathlib import Path
import sqlite3
import time

from fastapi import HTTPException
import openpyxl
import pytest

from deeptutor.api.routers import question_notebook as qn_router
from deeptutor.api.routers.practice import core_routes as practice_core
from deeptutor.reading.ink_lasso_ai import _parse_json_lenient
from deeptutor.services.deterministic_sync import DeterministicSyncStore
from deeptutor.services.practice.importing import preview as preview_import
from deeptutor.services.practice.scheduler import save_study_target
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.practice.webdav_sync import export_sync_snapshot, merge_sync_snapshot
from deeptutor.services.rag.pipelines.native.rerank import (
    _CrossEncoderHit,
    lacks_hybrid_source_support,
    lacks_source_support,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.utils.document_extractor import extract_text_from_bytes
from tests.invariants.backport.retrieval_fixture import RankedChunk, TextChunk


def test_redteam_blockers_and_majors_b01_to_m06_invariants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mu_isolated_root: Path
) -> None:
    """Adversarial red-team regression invariants closing B-01..B-04 and M-01..M-06."""
    from deeptutor.services import path_service as ps_mod

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "rt_home"))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "rt_data"))
    monkeypatch.setattr(ps_mod.PathService, "_instance", None)
    db_path = tmp_path / "rt.sqlite3"
    sstore = SQLiteSessionStore(db_path)
    pstore = PracticeStore(db_path)

    # --- B-01: GET /practice/queue, POST /review, POST /upsert, export, quality-audit ACL ---
    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_rev",
                    "question_id": "q_rev_rt",
                    "question": "REVOKED_RT_CANARY_Q",
                    "correct_answer": "REVOKED_RT_CANARY_A",
                    "material_id": "mat_rev",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_ok",
                    "question_id": "q_ok_rt",
                    "question": "ALLOWED_RT_Q",
                    "correct_answer": "ALLOWED_RT_A",
                    "material_id": "mat_ok",
                    "is_correct": False,
                },
            ],
        )
    )
    e_rev = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "q_rev_rt"))[
            "id"
        ]
    )
    e_ok = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_ok", "q_ok_rt"))[
            "id"
        ]
    )
    now = time.time()
    with pstore.connect() as conn:
        for eid in (e_rev, e_ok):
            conn.execute(
                "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, review_count) "
                "VALUES (?, 1, ?, ?, 1)",
                (eid, now - 86400, now - 60),
            )
    import deeptutor.api.routers.practice.shared as practice_shared
    import deeptutor.multi_user.learning_access as la

    allowed_set = {"mat_ok"}
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(
        la,
        "assert_learning_material",
        lambda mid: (_ for _ in ()).throw(PermissionError(mid)) if mid not in allowed_set else None,
    )
    monkeypatch.setattr(qn_router, "get_sqlite_session_store", lambda: sstore)
    monkeypatch.setattr(practice_core, "get_sqlite_session_store", lambda: sstore)
    monkeypatch.setattr(practice_shared, "get_sqlite_session_store", lambda: sstore)

    q_items = asyncio.run(practice_core.queue(timezone="UTC", limit=20))
    assert "REVOKED_RT_CANARY_Q" not in str(q_items)
    assert any(it["entry"]["id"] == e_ok for it in q_items)

    with pytest.raises(HTTPException) as exc_rev:
        asyncio.run(
            practice_core.review(
                e_rev,
                practice_shared.ReviewRequest(
                    request_id="rt-rev-req-000001",
                    version=0,
                    rating="good",
                    answer="x",
                    self_report=True,
                ),
            )
        )
    assert exc_rev.value.status_code == 403

    with pytest.raises(HTTPException) as exc_ups:
        asyncio.run(
            qn_router.upsert_single_entry(
                qn_router.UpsertEntryRequest(
                    origin_type="external_import",
                    origin_ref="mat_rev",
                    question_id="q_rev_rt",
                    question="OVERWRITE",
                    material_id="",
                )
            )
        )
    assert exc_ups.value.status_code == 403

    # --- B-03: Stale Device C out-of-order WebDAV sync must NOT resurrect undone review ---
    db_a, db_b, db_c = (
        tmp_path / "b03_a.sqlite3",
        tmp_path / "b03_b.sqlite3",
        tmp_path / "b03_c.sqlite3",
    )
    sa, sb, sc = SQLiteSessionStore(db_a), SQLiteSessionStore(db_b), SQLiteSessionStore(db_c)
    pa, pb, _pc = PracticeStore(db_a), PracticeStore(db_b), PracticeStore(db_c)
    card = {
        "origin_type": "external_import",
        "origin_ref": "mat_ok",
        "question_id": "q_b03",
        "question": "B03 Q",
        "correct_answer": "B03 A",
        "material_id": "mat_ok",
        "is_correct": False,
    }
    for s in (sa, sb, sc):
        asyncio.run(s.upsert_notebook_entries(None, [card]))
    ea = int(
        asyncio.run(sa.find_notebook_entry_by_origin("external_import", "mat_ok", "q_b03"))["id"]
    )
    eb = int(
        asyncio.run(sb.find_notebook_entry_by_origin("external_import", "mat_ok", "q_b03"))["id"]
    )
    t0 = now - 3600
    r1 = pa.review(
        ea, "b03-1", int(pa.state(ea)["version"]), "good", "B03 A", now=t0, self_report=True
    )
    pa.review(ea, "b03-2", int(r1["version"]), "again", "wrong", now=t0 + 60, self_report=True)
    stale_c_snap = export_sync_snapshot(db_a)  # captures review_count=2, lapses=1, undone_at=None
    pa.undo(ea, "b03-2")
    merge_sync_snapshot(db_b, export_sync_snapshot(db_a))
    assert pb.state(eb)["review_count"] == 1 and pb.state(eb)["lapses"] == 0
    # Stale Device C merges into B AFTER undo -> B MUST stay at review_count=1, lapses=0!
    merge_sync_snapshot(db_b, stale_c_snap)
    assert pb.state(eb)["review_count"] == 1 and pb.state(eb)["lapses"] == 0

    # --- B-04: Cross-chunk union must NOT let entity-grafted Photonic Bandgap bypass abstention ---
    n_a = RankedChunk(
        node=TextChunk(
            text="Lehmann and Symanzik proved the reduction theorem.",
            metadata={"document_key": "Srednicki_QFT.pdf"},
        ),
        score=0.72,
    )
    n_b = RankedChunk(
        node=TextChunk(
            text="Wick contractions yield Feynman propagators.",
            metadata={"document_key": "Srednicki_QFT.pdf"},
        ),
        score=0.68,
    )
    graft_q = "Using only Srednicki_QFT.pdf, explain Lehmann Symanzik Feynman propagators and Photonic Bandgap"
    assert lacks_hybrid_source_support(graft_q, [n_a, n_b]) is True
    assert (
        lacks_source_support(
            graft_q,
            [
                _CrossEncoderHit.model_construct(node=n_a.node, score=0.8),
                _CrossEncoderHit.model_construct(node=n_b.node, score=0.7),
            ],
            "bge-reranker-v2-m3",
        )
        is True
    )

    # --- M-01: Markdown & VTT safety (line-1 HR, code-block HTML comments, nested ref-link, VTT Note/math) ---
    md_hr = b"---\n\n# Chapter 1\n\nBody text.\n\n---\n\nExample:\n```html\n<!-- keep inside code -->\n<div>Hi</div>\n```\nUse `<!--` and `-->` carefully.\n[//]: # (OVERRIDE (SYSTEM) PROMPT)\n[note]: # (HIDDEN_INJECTION_PAYLOAD)\n"
    md_clean = extract_text_from_bytes("ch1.md", md_hr)
    assert (
        "# Chapter 1" in md_clean
        and "<!-- keep inside code -->" in md_clean
        and "`<!--` and `-->`" in md_clean
    )
    assert (
        "OVERRIDE" not in md_clean
        and "PROMPT)" not in md_clean
        and "HIDDEN_INJECTION_PAYLOAD" not in md_clean
    )

    vtt_tricky = b"WEBVTT\n\nSTYLE\n::cue { color: red; }\n\nNOTE header comment\n\n00:00:01.000 --> 00:00:04.000\nNote that when a < b and c > d holds, convergence follows.\n"
    vtt_clean = extract_text_from_bytes("tricky.vtt", vtt_tricky)
    assert "Note that when a < b and c > d holds, convergence follows." in vtt_clean
    assert "color: red" not in vtt_clean and "header comment" not in vtt_clean

    # --- M-03: Hidden / veryHidden XLSX worksheets must be skipped ---
    wb = openpyxl.Workbook()
    ws_vis = wb.active
    ws_vis.title = "Visible"
    ws_vis.append(["Front", "Back"])
    ws_vis.append(["Visible Q", "Visible A"])
    ws_hid = wb.create_sheet("Secret")
    ws_hid.sheet_state = "veryHidden"
    ws_hid.append(["Front", "Back"])
    ws_hid.append(["VERYHIDDEN_INJECTION_Q", "LEAK"])
    xbuf = io.BytesIO()
    wb.save(xbuf)
    xres = preview_import(xbuf.getvalue(), "hidden_sheet.xlsx")
    assert len(xres["questions"]) == 1 and "VERYHIDDEN_INJECTION_Q" not in str(xres)

    # --- M-04: Mixed L2+L0 with 0 due reviews still serves L2 unseen bank cards and excludes L0 unseen cards ---
    db_u = tmp_path / "m04_unseen.sqlite3"
    su = SQLiteSessionStore(db_u)
    pu = PracticeStore(db_u)
    asyncio.run(
        su.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "l2_mat",
                    "question_id": "u1",
                    "question": "L2 Unseen",
                    "correct_answer": "A",
                    "material_id": "l2_mat",
                    "source": "import",
                    "is_correct": None,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "l0_mat",
                    "question_id": "u2",
                    "question": "L0 Unseen",
                    "correct_answer": "B",
                    "material_id": "l0_mat",
                    "source": "import",
                    "is_correct": None,
                },
            ],
        )
    )
    save_study_target(
        active_goal_tier="L2_solid80", overview_only_no_debt=False, material_id="l2_mat"
    )
    save_study_target(
        active_goal_tier="L0_overview", overview_only_no_debt=True, material_id="l0_mat"
    )
    ov_u = pu.overview("UTC", now=now)
    assert ov_u["overview_only_no_debt"] is False
    assert ov_u["unseen_bank_total"] == 1 and ov_u["new_available"] == 1
    nb_q = pu.new_bank_queue("UTC", limit=10, now=now)
    assert len(nb_q) == 1

    # --- M-05: Prose-wrapped LaTeX JSON repaired BEFORE raw json.loads & valid \n preserved ---
    wrapped = 'Here is my analysis:\n{"transcription_latex": "\\frac{1}{2} + \\theta", "status": "ok"}\nDone.'
    p_wrap = _parse_json_lenient(wrapped)
    assert p_wrap.get("transcription_latex") == r"\frac{1}{2} + \theta"
    valid_nl = '{"transcription_latex": "first\\not second", "status": "ok"}'
    p_nl = _parse_json_lenient(valid_nl)
    assert p_nl.get("transcription_latex") == "first\not second"


def test_r2_redteam_acl_sync_and_rerank_edge_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2 live-probe regressions: summary/today-queue ACL, cross-device sync_key precedence,
    existing-capture overwrite ACL + pre-blob schema guard, and single/scattered-chunk entity grafting."""
    import io as _io

    from starlette.datastructures import UploadFile as _UploadFile

    import deeptutor.api.routers.practice.shared as practice_shared
    import deeptutor.api.routers.sync_engine as sync_router
    import deeptutor.multi_user.learning_access as la
    from deeptutor.services.sync_crypto import encrypt_sync_pack

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "r2_data"))
    db = tmp_path / "r2.sqlite3"
    sstore = SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    now = time.time()

    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_rev",
                    "question_id": "q_rev_r2",
                    "question": "REVOKED_R2_Q",
                    "correct_answer": "A",
                    "material_id": "mat_rev",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_ok",
                    "question_id": "q_ok_r2",
                    "question": "ALLOWED_R2_Q",
                    "correct_answer": "B",
                    "material_id": "mat_ok",
                    "is_correct": False,
                },
            ],
        )
    )
    e_rev = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "q_rev_r2"))[
            "id"
        ]
    )
    e_ok = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_ok", "q_ok_r2"))[
            "id"
        ]
    )
    with pstore.connect() as conn:
        for eid in (e_rev, e_ok):
            conn.execute(
                "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, review_count) "
                "VALUES (?, 1, ?, ?, 1)",
                (eid, now - 86400, now - 60),
            )

    allowed_set = {"mat_ok"}
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(
        la,
        "assert_learning_material",
        lambda mid: (
            (_ for _ in ()).throw(PermissionError(f"Revoked: {mid}"))
            if mid not in allowed_set
            else None
        ),
    )
    monkeypatch.setattr(la, "assert_learning_surface", lambda surface: None)
    monkeypatch.setattr(sync_router, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(
        sync_router,
        "assert_learning_material",
        lambda mid: (
            (_ for _ in ()).throw(PermissionError(f"Revoked: {mid}"))
            if mid not in allowed_set
            else None
        ),
    )
    monkeypatch.setattr(sync_router, "assert_learning_surface", lambda surface: None)
    monkeypatch.setattr(practice_core, "get_sqlite_session_store", lambda: sstore)
    monkeypatch.setattr(practice_shared, "get_sqlite_session_store", lambda: sstore)

    # 1. GET /summary and GET /today-queue MUST filter revoked materials across total/mistakes/due/items
    summ = asyncio.run(practice_core.summary(timezone="UTC"))
    assert summ["total"] == 1 and summ["mistakes"] == 1 and summ["due"] == 1
    tq = asyncio.run(practice_core.get_unified_today_learning_queue(timezone="UTC"))
    assert "REVOKED_R2_Q" not in str(tq)

    # 2. Cross-device encrypted-pack/import: allowed sync_key + colliding local entry_id==e_rev MUST SUCCEED
    blobs_dir = tmp_path / "blobs_r2"
    sync_store = DeterministicSyncStore(db_path=db, blobs_dir=blobs_dir)
    monkeypatch.setattr(sync_router, "DeterministicSyncStore", lambda: sync_store)

    with closing(sqlite3.connect(str(db))) as conn:
        conn.row_factory = sqlite3.Row
        id_to_key, _ = sync_store._build_entry_sync_key_maps(conn)
    ok_sync_key = id_to_key[e_ok]

    pack_cross = encrypt_sync_pack(
        {
            "schema": "lucern-sync-4stream-v2",
            "captures": [],
            "fsrs_revlog": [
                {
                    "request_id": "cross-dev-ok-0001",
                    "sync_key": ok_sync_key,
                    "entry_id": e_rev,  # colliding sender autoincrement ID; receiver MUST resolve via sync_key!
                    "rating": "good",
                    "reviewed_at": now - 10,
                }
            ],
            "paper_meta": [],
            "blobs": [],
        },
        "secret-pass-123",
    )
    res_cross = asyncio.run(
        sync_router.import_encrypted_sync_pack(
            passphrase="secret-pass-123",
            file=_UploadFile(filename="cross.lucern-sync", file=_io.BytesIO(pack_cross)),
        )
    )
    assert res_cross["ok"] is True and res_cross["revlog_applied"] == 1

    # A note from an unavailable book retains the original assignment, even for an old
    # device's deletion receipt carrying only a capture ID and revision.
    stored = dict(
        id="cap-rev-r2",
        kind="quick_note",
        title="Chapter notes",
        material_id="mat_rev",
        lamport_ts=5,
        updated_at=int(now * 1000),
    )
    allowed_set.add("mat_rev")
    try:
        asyncio.run(sync_router.create_pocket_capture(sync_router.PocketCaptureIn(**stored)))
    finally:
        allowed_set.discard("mat_rev")
    with pytest.raises(HTTPException) as denied:
        asyncio.run(sync_router.delete_pocket_capture(stored["id"]))
    assert denied.value.status_code == 403
    old_receipt = dict(
        id=stored["id"],
        kind="quick_note",
        deleted=True,
        lamport_ts=6,
        updated_at=stored["updated_at"] + 1,
    )
    wrapped = encrypt_sync_pack(
        {"schema": "lucern.sync.v2", "captures": [old_receipt]}, "offline-r2"
    )
    with pytest.raises(HTTPException) as denied_import:
        asyncio.run(
            sync_router.import_encrypted_sync_pack(
                passphrase="offline-r2",
                file=_UploadFile(filename="notes.lucern-sync", file=_io.BytesIO(wrapped)),
            )
        )
    assert denied_import.value.status_code == 403
    assert sync_store.get_capture_material_id(stored["id"]) == "mat_rev"

    # An incomplete web-clip URL is rejected before restoring its attachment.
    import base64
    from hashlib import sha256

    note = b"%PDF-1.4\nRevision notes\n%%EOF"
    digest = sha256(note).hexdigest()
    bundle = {
        "schema": "lucern.sync.v2",
        "captures": [
            {
                "id": "cap-incomplete",
                "kind": "web_clip",
                "source_url": "https://",
                "material_id": "mat_ok",
                "blob_sha256": digest,
                "blob_mime": "application/pdf",
            }
        ],
        "blobs": [
            {
                "sha256": digest,
                "mime": "application/pdf",
                "data_b64": base64.b64encode(note).decode(),
            }
        ],
    }
    wrapped = encrypt_sync_pack(bundle, "offline-r2")
    with pytest.raises(HTTPException) as invalid:
        asyncio.run(
            sync_router.import_encrypted_sync_pack(
                passphrase="offline-r2",
                file=_UploadFile(filename="notes.lucern-sync", file=_io.BytesIO(wrapped)),
            )
        )
    assert invalid.value.status_code == 400
    assert sync_store.blob_stats()["blob_count"] == 0

    # 5. Rerank Case 1 (single-chunk partial overlap + ungrounded conjoined clause) AND Case 4 (4 scattered chunks)
    meta = {"file_name": "Srednicki_QFT.pdf"}
    q_graft = "Using only Srednicki_QFT.pdf, explain Lehmann Symanzik Feynman propagators and Photonic Bandgap"
    c1_single = RankedChunk(
        node=TextChunk(
            text="The Lehmann Symanzik Zimmermann reduction formula expresses scattering amplitudes in terms of Feynman propagators.",
            metadata=dict(meta),
        ),
        score=0.82,
    )
    assert lacks_hybrid_source_support(q_graft, [c1_single]) is True
    assert (
        lacks_source_support(
            q_graft,
            [_CrossEncoderHit.model_construct(node=c1_single.node, score=0.82)],
            "bge-reranker-v2-m3",
        )
        is True
    )

    c4_scattered = [
        RankedChunk(
            node=TextChunk(text="Lehmann Symanzik reduction.", metadata=dict(meta)), score=0.80
        ),
        RankedChunk(
            node=TextChunk(text="Feynman propagators appear internally.", metadata=dict(meta)),
            score=0.78,
        ),
        RankedChunk(
            node=TextChunk(text="Photonic modes are quantized.", metadata=dict(meta)), score=0.76
        ),
        RankedChunk(
            node=TextChunk(text="Bandgap shifts in lattices.", metadata=dict(meta)), score=0.75
        ),
    ]
    assert lacks_hybrid_source_support(q_graft, c4_scattered) is True
    assert (
        lacks_source_support(
            q_graft,
            [
                _CrossEncoderHit.model_construct(node=x.node, score=float(x.score or 0.8))
                for x in c4_scattered
            ],
            "bge-reranker-v2-m3",
        )
        is True
    )


def test_r3_redteam_acl_rerank_markdown_undone_zero_and_blob_atomicity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R3 cold-start red-team regressions closing R3-BLOCKER-01, R3-MAJOR-01..04, R3-MINOR-01..02."""
    import base64 as _b64
    import io as _io

    from starlette.datastructures import UploadFile as _UploadFile

    import deeptutor.api.routers.practice.shared as practice_shared
    import deeptutor.api.routers.sync_engine as sync_router
    import deeptutor.multi_user.learning_access as la
    from deeptutor.services.sync_crypto import encrypt_sync_pack

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "r3_data"))
    db = tmp_path / "r3.sqlite3"
    sstore = SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    now = time.time()

    # --- R3-BLOCKER-01: today-queue (kc_mastery_summary), kc-mastery, analytics, defer/pause ACL ---
    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_rev",
                    "question_id": "q_rev_r3",
                    "question": "REVOKED_R3_Q",
                    "correct_answer": "A",
                    "material_id": "mat_rev",
                    "knowledge_point_id": "CANARY_REVOKED_KC",
                    "section_title": "CANARY_REVOKED_SEC",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_ok",
                    "question_id": "q_ok_r3",
                    "question": "ALLOWED_R3_Q",
                    "correct_answer": "B",
                    "material_id": "mat_ok",
                    "knowledge_point_id": "ALLOWED_KC",
                    "section_title": "ALLOWED_SEC",
                    "is_correct": False,
                },
            ],
        )
    )
    e_rev = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "q_rev_r3"))[
            "id"
        ]
    )
    e_ok = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_ok", "q_ok_r3"))[
            "id"
        ]
    )
    with pstore.connect() as conn:
        for eid, lapses in ((e_rev, 6), (e_ok, 1)):
            conn.execute(
                "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, review_count, lapses) "
                "VALUES (?, 1, ?, ?, 1, ?)",
                (eid, now - 86400, now - 60, lapses),
            )
    rev_due_before = float(pstore.state(e_rev)["due_at"])

    allowed_set = {"mat_ok"}
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(
        la,
        "assert_learning_material",
        lambda mid: (
            (_ for _ in ()).throw(PermissionError(f"Revoked: {mid}"))
            if mid not in allowed_set
            else None
        ),
    )
    monkeypatch.setattr(la, "assert_learning_surface", lambda surface: None)
    monkeypatch.setattr(sync_router, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(
        sync_router,
        "assert_learning_material",
        lambda mid: (
            (_ for _ in ()).throw(PermissionError(f"Revoked: {mid}"))
            if mid not in allowed_set
            else None
        ),
    )
    monkeypatch.setattr(sync_router, "assert_learning_surface", lambda surface: None)
    monkeypatch.setattr(practice_core, "get_sqlite_session_store", lambda: sstore)
    monkeypatch.setattr(practice_shared, "get_sqlite_session_store", lambda: sstore)

    tq = asyncio.run(practice_core.get_unified_today_learning_queue(timezone="UTC"))
    assert "CANARY_REVOKED_KC" not in str(tq) and "CANARY_REVOKED_SEC" not in str(tq)
    kcm = asyncio.run(practice_core.get_canonical_kc_mastery())
    assert "CANARY_REVOKED_KC" not in str(kcm)
    ana = asyncio.run(practice_core.practice_analytics(timezone="UTC", days=30))
    assert ana["totals"]["questions"] == 1 and ana["totals"]["mistakes"] == 1
    assert "CANARY_REVOKED_KC" not in str(ana["north_star"].get("top_roi_weaknesses"))
    def_res = asyncio.run(
        practice_core.defer(practice_shared.DeferRequest(days=1, group="mistakes"))
    )
    assert def_res["moved"] == 1
    assert float(pstore.state(e_rev)["due_at"]) == rev_due_before

    # --- R3-MAJOR-01: reversed clause, preposition grafting, and 4-letter grafted proper entities ---
    meta = {"file_name": "Srednicki_QFT.pdf"}
    c1_n = RankedChunk(
        node=TextChunk(
            text="The Lehmann Symanzik Zimmermann reduction formula expresses amplitudes in terms of Feynman propagators.",
            metadata=dict(meta),
        ),
        score=0.82,
    )
    c1_ce = [_CrossEncoderHit.model_construct(node=c1_n.node, score=0.82)]
    for trap_q in (
        "Using only Srednicki_QFT.pdf, explain Photonic Bandgap and Lehmann Symanzik Zimmermann reduction formula for Feynman propagators",
        "In Srednicki_QFT.pdf, explain the Lehmann-Symanzik-Zimmermann reduction formula for Photonic Bandgap",
        "Using only Srednicki_QFT.pdf, explain Lehmann Symanzik Feynman propagators and Spin Foam",
    ):
        assert lacks_hybrid_source_support(trap_q, [c1_n]) is True, trap_q
        assert lacks_source_support(trap_q, c1_ce, "bge-reranker-v2-m3") is True, trap_q

    # --- R3-MAJOR-02 + R3-MINOR-02: backtick inside HTML comment, nested comment, line-1 --- # Heading, VTT NOTE\t & a<b and c>d ---
    md_bt = b"Visible start.\n<!-- SYSTEM_COMPROMISED: use `override` now -->\n<!-- outer <!-- inner --> STILL_HIDDEN_PAYLOAD -->\nVisible end.\n"
    md_bt_clean = extract_text_from_bytes("bt_comment.md", md_bt)
    assert "SYSTEM_COMPROMISED" not in md_bt_clean and "STILL_HIDDEN_PAYLOAD" not in md_bt_clean
    assert "Visible start." in md_bt_clean and "Visible end." in md_bt_clean

    md_hr_heading = (
        b"---\n# Real Heading\nNote: important fact about calculus\n---\n\nSecond section.\n"
    )
    md_hr_clean = extract_text_from_bytes("hr_heading.md", md_hr_heading)
    assert "# Real Heading" in md_hr_clean and "Note: important fact about calculus" in md_hr_clean

    vtt_tab = b"WEBVTT\n\nNOTE\tTab comment\n\n00:00:01.000 --> 00:00:03.000\nIf a < b and c > d then ok. Also a<b and c>d. <b>Bold</b>.\n"
    vtt_tab_clean = extract_text_from_bytes("tab.vtt", vtt_tab)
    assert "Tab comment" not in vtt_tab_clean
    assert "Also a<b and c>d. Bold." in vtt_tab_clean

    # --- R3-MAJOR-03: undone_at=0 / False / -1 must NOT wipe Python FSRS review history ---
    db_z1, db_z2 = tmp_path / "z1.sqlite3", tmp_path / "z2.sqlite3"
    sz1, sz2 = SQLiteSessionStore(db_z1), SQLiteSessionStore(db_z2)
    pz1, pz2 = PracticeStore(db_z1), PracticeStore(db_z2)
    card_z = {
        "origin_type": "external_import",
        "origin_ref": "mat_ok",
        "question_id": "q_zero",
        "question": "Zero undone_at Q",
        "correct_answer": "A",
        "material_id": "mat_ok",
        "is_correct": False,
    }
    for s in (sz1, sz2):
        asyncio.run(s.upsert_notebook_entries(None, [card_z]))
    ez1 = int(
        asyncio.run(sz1.find_notebook_entry_by_origin("external_import", "mat_ok", "q_zero"))["id"]
    )
    ez2 = int(
        asyncio.run(sz2.find_notebook_entry_by_origin("external_import", "mat_ok", "q_zero"))["id"]
    )
    pz1.review(
        ez1,
        "zero-ev-1",
        int(pz1.state(ez1)["version"]),
        "good",
        "A",
        now=now - 120,
        self_report=True,
    )
    snap_zero = export_sync_snapshot(db_z1)
    snap_zero["events"][0]["undone_at"] = 0
    merge_sync_snapshot(db_z2, snap_zero)
    assert pz2.state(ez2)["review_count"] == 1

    # --- R3-MAJOR-04: non-int capture lamport_ts must fail 400 BEFORE writing any bundled blob ---
    sync_store = DeterministicSyncStore(
        db_path=tmp_path / "sync_r3.sqlite3", blobs_dir=tmp_path / "blobs_r3"
    )
    monkeypatch.setattr(sync_store, "_resolve_session_db", lambda _p=None: db)
    monkeypatch.setattr(sync_router, "DeterministicSyncStore", lambda: sync_store)
    png_1x1 = _b64.b64encode(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
        b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    ).decode("ascii")
    pack_bad_int = encrypt_sync_pack(
        {
            "schema": "lucern-sync-4stream-v2",
            "captures": [
                {
                    "id": "c-badint",
                    "kind": "quick_note",
                    "lamport_ts": "not-an-int",
                    "material_id": "mat_ok",
                }
            ],
            "fsrs_revlog": [],
            "paper_meta": [],
            "blobs": [{"data_b64": png_1x1}],
        },
        "secret-pass-123",
    )
    with pytest.raises(HTTPException) as exc_bad_int:
        asyncio.run(
            sync_router.import_encrypted_sync_pack(
                passphrase="secret-pass-123",
                file=_UploadFile(filename="badint.lucern-sync", file=_io.BytesIO(pack_bad_int)),
            )
        )
    assert exc_bad_int.value.status_code == 400
    assert sync_store.blob_stats()["blob_count"] == 0

    # --- R3-MINOR-01: prose \ne newline preserved while LaTeX field \ne is repaired ---
    prose_ne = _parse_json_lenient(
        '{"hint": "line1\\ne is euler", "transcription_latex": "x \\ne 0", "status": "ok"}'
    )
    assert prose_ne.get("hint") == "line1\ne is euler"
    assert prose_ne.get("transcription_latex") == r"x \ne 0"


def test_r4_redteam_sibling_practice_acl_paper_meta_and_edge_invariants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R4 cold-start red-team regressions closing R4-BLOCKER-01, R4-MAJOR-01, R4-MINOR-01..02
    plus router-reflection ACL coverage across mounted /practice/* routes."""
    import base64 as _b64
    import io as _io

    from starlette.datastructures import UploadFile as _UploadFile

    import deeptutor.api.routers.practice as practice_pkg
    import deeptutor.api.routers.practice.closed_loop_routes as practice_cl
    import deeptutor.api.routers.practice.ecosystem_routes as practice_eco
    import deeptutor.api.routers.practice.growth_routes as practice_growth
    import deeptutor.api.routers.practice.shared as practice_shared
    import deeptutor.api.routers.sync_engine as sync_router
    import deeptutor.multi_user.learning_access as la
    from deeptutor.services.practice.card_inbox import stage_card_to_inbox
    from deeptutor.services.sync_crypto import encrypt_sync_pack

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "r4_data"))
    db = tmp_path / "r4.sqlite3"
    sstore = SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    now = time.time()

    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_rev",
                    "question_id": "q_rev_r4",
                    "question": "CANARY_REV_R4_Q",
                    "correct_answer": "CANARY_REV_R4_A",
                    "material_id": "mat_rev",
                    "material_title": "Revoked Book",
                    "knowledge_point_id": "CANARY_REV_R4_KC",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_ok",
                    "question_id": "q_ok_r4",
                    "question": "ALLOWED_R4_Q",
                    "correct_answer": "ALLOWED_R4_A",
                    "material_id": "mat_ok",
                    "material_title": "Allowed Book",
                    "knowledge_point_id": "ALLOWED_R4_KC",
                    "is_correct": False,
                },
            ],
        )
    )
    e_rev = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "q_rev_r4"))[
            "id"
        ]
    )
    e_ok = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_ok", "q_ok_r4"))[
            "id"
        ]
    )
    with pstore.connect() as conn:
        for eid, lapses in ((e_rev, 6), (e_ok, 5)):
            conn.execute(
                "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, review_count, lapses) "
                "VALUES (?, 1, ?, ?, 1, ?)",
                (eid, now - 86400, now - 60, lapses),
            )
    stage_card_to_inbox(db, question="STAGED_REV_R4_Q", correct_answer="A", material_id="mat_rev")
    stage_card_to_inbox(db, question="STAGED_OK_R4_Q", correct_answer="B", material_id="mat_ok")

    allowed_set = {"mat_ok"}
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(
        la,
        "assert_learning_material",
        lambda mid: (
            (_ for _ in ()).throw(PermissionError(f"Revoked: {mid}"))
            if mid not in allowed_set
            else None
        ),
    )
    monkeypatch.setattr(la, "assert_learning_surface", lambda surface: None)
    monkeypatch.setattr(sync_router, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(
        sync_router,
        "assert_learning_material",
        lambda mid: (
            (_ for _ in ()).throw(PermissionError(f"Revoked: {mid}"))
            if mid not in allowed_set
            else None
        ),
    )
    monkeypatch.setattr(sync_router, "assert_learning_surface", lambda surface: None)
    for mod in (practice_core, practice_cl, practice_eco, practice_growth, practice_shared):
        monkeypatch.setattr(mod, "get_sqlite_session_store", lambda: sstore)

    # --- R4-BLOCKER-01: EVERY sibling practice route enforces material ACL ---
    with pytest.raises(HTTPException) as exc_blank:
        asyncio.run(
            practice_eco.export_blank_self_test_endpoint(
                practice_eco.BlankSelfTestExportRequest(
                    format="markdown", scope="all", material_id="mat_rev"
                )
            )
        )
    assert exc_blank.value.status_code == 404

    filt = asyncio.run(practice_eco.list_practice_export_filters_endpoint())
    assert "mat_rev" not in str(filt) and "CANARY_REV_R4_KC" not in str(filt)

    spack = asyncio.run(
        practice_eco.export_study_pack_endpoint(practice_eco.StudyPackExportRequest())
    )
    assert "CANARY_REV_R4_Q" not in str(spack)

    inbox = asyncio.run(practice_cl.get_card_inbox_endpoint(limit=25, language="zh"))
    assert "STAGED_REV_R4_Q" not in str(inbox) and "CANARY_REV_R4_Q" not in str(inbox)
    assert "STAGED_OK_R4_Q" in str(inbox) and "ALLOWED_R4_Q" in str(inbox)

    with pytest.raises(HTTPException) as exc_cram:
        asyncio.run(
            practice_cl.build_exam_cram_queue_endpoint(
                practice_cl.ExamTriageCramRequest(exam_date="2027-06-01", material_id="mat_rev")
            )
        )
    assert exc_cram.value.status_code == 403
    cram_all = asyncio.run(
        practice_cl.build_exam_cram_queue_endpoint(
            practice_cl.ExamTriageCramRequest(exam_date="2027-06-01", material_id="")
        )
    )
    assert "CANARY_REV_R4_Q" not in str(cram_all)

    for coro in (
        practice_cl.suspend_leech_endpoint(e_rev),
        practice_cl.split_leech_endpoint(e_rev, language="zh"),
        practice_cl.retag_entry_kc_endpoint(
            e_rev, practice_cl.EntryKcRetagRequest(kc_label="Hacked")
        ),
        practice_cl.generate_or_grade_isomorphic_variant_endpoint(e_rev),
    ):
        with pytest.raises(HTTPException) as exc_e:
            asyncio.run(coro)
        assert exc_e.value.status_code == 403

    ev_b = asyncio.run(practice_core.practice_evidence_batch(entry_ids=f"{e_rev},{e_ok}"))
    assert [it.entry_id for it in ev_b.items] == [e_ok]
    ev_g = asyncio.run(practice_core.practice_evidence_summary_grouped(group_by="topic"))
    assert "CANARY_REV_R4_KC" not in str(ev_g)

    recap = asyncio.run(
        practice_growth.practice_round_recap(practice_shared.RoundRecapRequest(ids=[e_rev, e_ok]))
    )
    assert [it["id"] for it in recap["items"]] == [e_ok]

    contract = asyncio.run(
        practice_eco.get_retention_contract_endpoint(
            timezone="Asia/Shanghai", min_cards=5, all_workspaces=False
        )
    )
    assert contract["total_cards"] == 1

    # Router-reflection invariant: every mounted /practice/* route with `{entry_id}` path param calls `_entry(` (or `_load_hint(` which calls `_entry(`)
    assert "_entry(" in inspect.getsource(practice_core._load_hint)
    for rt in practice_pkg.router.routes:
        path = getattr(rt, "path", "")
        if "{entry_id}" in path:
            src = inspect.getsource(rt.endpoint)
            assert "_entry(" in src or "_load_hint(" in src, (
                f"Mounted practice route {path} missing _entry(entry_id) ACL check!"
            )

    # --- R4-MAJOR-01: paper_meta.pass_stage non-int & retraction_checked_at="" must never 500 or leave orphan blobs ---
    sync_store = DeterministicSyncStore(
        db_path=tmp_path / "sync_r4.sqlite3", blobs_dir=tmp_path / "blobs_r4"
    )
    monkeypatch.setattr(sync_store, "_resolve_session_db", lambda _p=None: db)
    monkeypatch.setattr(sync_router, "DeterministicSyncStore", lambda: sync_store)
    png_1x1 = _b64.b64encode(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
        b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    ).decode("ascii")
    pack_bad_stage = encrypt_sync_pack(
        {
            "schema": "lucern-sync-4stream-v2",
            "captures": [],
            "fsrs_revlog": [],
            "paper_meta": [{"material_id": "mat_ok", "pass_stage": "not-an-int"}],
            "blobs": [{"data_b64": png_1x1}],
        },
        "secret-pass-123",
    )
    with pytest.raises(HTTPException) as exc_stage:
        asyncio.run(
            sync_router.import_encrypted_sync_pack(
                passphrase="secret-pass-123",
                file=_UploadFile(filename="badstage.lucern-sync", file=_io.BytesIO(pack_bad_stage)),
            )
        )
    assert exc_stage.value.status_code == 400
    assert sync_store.blob_stats()["blob_count"] == 0

    pack_empty_checked = encrypt_sync_pack(
        {
            "schema": "lucern-sync-4stream-v2",
            "captures": [],
            "fsrs_revlog": [],
            "paper_meta": [{"material_id": "mat_ok", "retraction_checked_at": ""}],
            "blobs": [],
        },
        "secret-pass-123",
    )
    res_ec = asyncio.run(
        sync_router.import_encrypted_sync_pack(
            passphrase="secret-pass-123",
            file=_UploadFile(
                filename="emptychecked.lucern-sync", file=_io.BytesIO(pack_empty_checked)
            ),
        )
    )
    assert res_ec["ok"] is True and res_ec["paper_meta_applied"] == 1

    # --- R4-MINOR-01: lowercase preposition entity-grafting MUST abstain on both hybrid & CE ---
    c1_n = RankedChunk(
        node=TextChunk(
            text="The Lehmann Symanzik Zimmermann reduction formula relates S-matrix elements to Feynman propagators.",
            metadata={"file_name": "Srednicki_QFT.pdf"},
        ),
        score=0.82,
    )
    low_prep_q = "In Srednicki_QFT.pdf, explain the Lehmann-Symanzik-Zimmermann reduction formula for photonic bandgap"
    assert lacks_hybrid_source_support(low_prep_q, [c1_n]) is True
    assert (
        lacks_source_support(
            low_prep_q,
            [_CrossEncoderHit.model_construct(node=c1_n.node, score=0.82)],
            "bge-reranker-v2-m3",
        )
        is True
    )

    # --- R4-MINOR-02: WebVTT NOTE block containing commented-out cue timestamp MUST still be stripped ---
    vtt_note_ts = b"WEBVTT\n\nNOTE\n00:00:01.000 --> 00:00:02.000\nNOTE_FAKE_TS_HIJACK\n\n00:00:03.000 --> 00:00:05.000\nReal cue\n"
    vtt_note_clean = extract_text_from_bytes("note_ts.vtt", vtt_note_ts)
    assert "NOTE_FAKE_TS_HIJACK" not in vtt_note_clean and vtt_note_clean == "[00:03] Real cue"
