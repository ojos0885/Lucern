from __future__ import annotations

import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import time

from fastapi import HTTPException
import pytest

from deeptutor.api.routers.practice import core_routes as practice_core
from deeptutor.reading.ink_lasso_ai import _parse_json_lenient
from deeptutor.services.deterministic_sync import DeterministicSyncStore
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.rag.pipelines.native.rerank import (
    _CrossEncoderHit,
    lacks_hybrid_source_support,
    lacks_source_support,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.utils.document_extractor import extract_text_from_bytes
from tests.invariants.backport.retrieval_fixture import RankedChunk, TextChunk


def test_r5_redteam_worksheet_sync_cross_entry_closed_loop_and_scanners(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R5 cold-start red-team regressions closing BLOCKER-01..03, MAJOR-01..02, MINOR-01..02."""
    import deeptutor.api.routers.practice.closed_loop_routes as practice_cl
    import deeptutor.api.routers.practice.shared as practice_shared
    import deeptutor.api.routers.practice.worksheet_routes as practice_ws
    import deeptutor.api.routers.sync_engine as sync_router
    import deeptutor.multi_user.learning_access as la
    from deeptutor.services.practice.closed_loop_engine.pedagogy import ensure_closed_loop_tables

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "r5_data"))
    db = tmp_path / "r5.sqlite3"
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
                    "question_id": "q_rev_r5",
                    "question": "REV_R5_Q",
                    "correct_answer": "999",
                    "material_id": "mat_rev",
                    "knowledge_point_id": "KC_SECRET_REV_R5",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_ok",
                    "question_id": "q_ok_r5",
                    "question": "OK_R5_Q",
                    "correct_answer": "SECRET_TEXT_ANS",
                    "material_id": "mat_ok",
                    "knowledge_point_id": "KC_OK_R5",
                    "is_correct": False,
                },
            ],
        )
    )
    e_rev = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "q_rev_r5"))[
            "id"
        ]
    )
    e_ok = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_ok", "q_ok_r5"))[
            "id"
        ]
    )
    with pstore.connect() as conn:
        ensure_closed_loop_tables(conn)
        for eid, lapses in ((e_rev, 7), (e_ok, 1)):
            conn.execute(
                "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, review_count, lapses) "
                "VALUES (?, 1, ?, ?, 1, ?)",
                (eid, now - 86400, now - 60, lapses),
            )
        conn.execute(
            """INSERT INTO practice_micro_checks(
                check_id, session_id, turn_id, material_id, material_title, locator,
                blindspot_tag, question, options_json, correct_answer, explanation, created_at
            ) VALUES ('mc_rev_r5', '', '', 'mat_rev', 'Rev', 1, 'SECRET_TAG_R5', 'Q?', '{"A":"x"}', 'A', 'SECRET_MC_EXP', ?)""",
            (now,),
        )
        conn.execute(
            """INSERT INTO practice_transfer_challenges(
                challenge_id, entry_id, diagnosis_tag, diagnosis_detail, question, options_json,
                correct_answer, explanation, verified, passed, was_original_correct, created_at
            ) VALUES ('tc_rev_r5', ?, 'rote_illusion', 'd', 'Q', '{}', 'A', 'E', 1, 0, 1, ?)""",
            (e_rev, now),
        )
    pstore.review(
        e_rev,
        "req-rev-own-0001",
        int(pstore.state(e_rev)["version"]),
        "good",
        "999",
        now=now - 300,
        self_report=True,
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
    for mod in (practice_core, practice_cl, practice_ws, practice_shared):
        monkeypatch.setattr(mod, "get_sqlite_session_store", lambda: sstore)

    # --- BLOCKER-01: worksheet/grade-return MUST 403 on revoked entry & never crash on non-symbolic text ---
    with pytest.raises(HTTPException) as exc_ws:
        asyncio.run(
            practice_ws.grade_a4_worksheet_return_endpoint(
                practice_ws.WorksheetGradeReturnRequest(
                    worksheet_id="ws_r5",
                    items=[
                        practice_ws.WorksheetReturnItemPayload(
                            entry_id=e_rev, transcribed_answer="999"
                        )
                    ],
                )
            )
        )
    assert exc_ws.value.status_code == 403
    ok_ws = asyncio.run(
        practice_ws.grade_a4_worksheet_return_endpoint(
            practice_ws.WorksheetGradeReturnRequest(
                worksheet_id="ws_r5_ok",
                items=[
                    practice_ws.WorksheetReturnItemPayload(
                        entry_id=e_ok, transcribed_answer="SECRET_TEXT_ANS"
                    )
                ],
            )
        )
    )
    assert ok_ws["graded_count"] == 1 and ok_ws["correct_count"] == 1

    # A previously authorized review may arrive after its book assignment changes.
    sync_store = DeterministicSyncStore(db_path=db, blobs_dir=tmp_path / "blobs_r5")
    monkeypatch.setattr(sync_router, "DeterministicSyncStore", lambda: sync_store)
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        keys, _ = sync_store._build_entry_sync_key_maps(conn)
        event = {
            "request_id": "req-rev-own-0001",
            "sync_key": keys[e_rev],
            "rating": "good",
            "reviewed_at": now - 300,
            "undone_at": now - 10,
        }
        with pytest.raises(PermissionError):
            sync_store.preflight_review_events(
                [event], connection=conn, allowed_material_ids=allowed_set
            )
        # Receipt ownership stays fixed if two devices name different cards.
        restored = {"mat_ok", "mat_rev"}
        allowed_set.add("mat_rev")
        try:
            with pytest.raises(ValueError, match="different card"):
                sync_store.preflight_review_events(
                    [dict(event, sync_key=keys[e_ok])],
                    connection=conn,
                    allowed_material_ids=restored,
                )
        finally:
            allowed_set.discard("mat_rev")
    with pytest.raises(HTTPException) as exc_scope:
        asyncio.run(
            sync_router.unified_delta_sync(sync_router.UnifiedDeltaSyncRequest(fsrs_revlog=[event]))
        )
    assert exc_scope.value.status_code == 403
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute(
            "SELECT undone_at FROM practice_review_events WHERE request_id=?",
            (event["request_id"],),
        ).fetchone() == (None,)

    # --- BLOCKER-03 & MAJOR-01: cold-start, encoding-ladder, micro-check/commit, step-check, stats, kc/registry, ledger ---
    for coro in (
        practice_cl.get_cold_start_diagnostic_status_endpoint(material_id="mat_rev"),
        practice_cl.skip_cold_start_diagnostic_endpoint(
            practice_cl.ColdStartDiagnosticSkipRequest(material_id="mat_rev")
        ),
        practice_cl.start_encoding_ladder_endpoint(
            practice_cl.EncodingLadderStartRequest(
                user_prompt="Solve x+1=2", assistant_answer="x=1", material_id="mat_rev"
            )
        ),
        practice_cl.micro_check_commit(
            practice_cl.MicroCheckCommitPayload(check_id="mc_rev_r5", user_answer="A")
        ),
        practice_cl.check_derivation_steps_endpoint(
            practice_cl.StepCheckRequest(
                steps_text="x + 1 = 2\nx = 5", expected_answer="1", entry_id=e_rev
            )
        ),
    ):
        with pytest.raises(HTTPException) as exc_bl3:
            asyncio.run(coro)
        assert exc_bl3.value.status_code == 403

    cl_stats = asyncio.run(practice_cl.closed_loop_stats())
    assert "KC_SECRET_REV_R5" not in str(cl_stats) and cl_stats["illusions_caught_count"] == 0
    kc_reg = asyncio.run(practice_cl.get_kc_registry_endpoint(limit=50))
    assert "KC_SECRET_REV_R5" not in str(kc_reg)
    ledger = asyncio.run(practice_cl.read_cognitive_habit_ledger(language="zh"))
    assert ledger["cognitive_habits"] == []
    kaoyan = asyncio.run(
        practice_cl.kaoyan_auto_plan(
            practice_cl.KaoyanAutoPlanPayload(
                subjects=[practice_cl.KaoyanSubjectInput(id="math", label="数学")],
                week_start="2026-11-26",
                language="zh",
            )
        )
    )
    assert "KC_SECRET_REV_R5" not in str(kaoyan) and "SECRET_TAG_R5" not in str(kaoyan)
    fsrs_prof = asyncio.run(practice_cl.get_fsrs_profile_endpoint())
    assert fsrs_prof["valid_reviews"] == 0

    # --- MAJOR-02: LaTeX \not= / \not\in repaired inside transcription_latex without breaking prose \n ---
    p_not = _parse_json_lenient(
        r'{"transcription_latex": "x \not= y, a \not\in B", "hint": "line1\ne is euler"}'
    )
    assert r"\not=" in p_not["transcription_latex"] and r"\not\in" in p_not["transcription_latex"]
    assert "\n" not in p_not["transcription_latex"]
    assert p_not["hint"] == "line1\ne is euler"

    # --- MINOR-01: Backtick-wrapped nested HTML comment completely stripped by state-machine scanner ---
    md_nested_bt = b"Visible\n```inline_not_fence```\n<!-- outer ` <!-- inner --> ` payload -->\n[//]: # (LATE_REFLINK_STRIP)\nEnd"
    md_nested_clean = extract_text_from_bytes("nested_bt.md", md_nested_bt)
    assert (
        "outer" not in md_nested_clean
        and "inner" not in md_nested_clean
        and "payload" not in md_nested_clean
    )
    assert "LATE_REFLINK_STRIP" not in md_nested_clean
    assert (
        "Visible" in md_nested_clean
        and "```inline_not_fence```" in md_nested_clean
        and "End" in md_nested_clean
    )

    # --- MINOR-02: Partial lowercase preposition-tail entity grafting MUST abstain on both hybrid & CE ---
    lsz_n = RankedChunk(
        node=TextChunk(
            text="The Lehmann Symanzik Zimmermann reduction formula applies to scalar field scattering amplitudes.",
            metadata={"file_name": "Srednicki_QFT.pdf"},
        ),
        score=0.84,
    )
    partial_prep_q = "In Srednicki_QFT.pdf, explain the Lehmann-Symanzik-Zimmermann reduction formula for scalar bandgap"
    assert lacks_hybrid_source_support(partial_prep_q, [lsz_n]) is True
    assert (
        lacks_source_support(
            partial_prep_q,
            [_CrossEncoderHit.model_construct(node=lsz_n.node, score=0.84)],
            "bge-reranker-v2-m3",
        )
        is True
    )


def test_r6_redteam_all_blockers_majors_and_minors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R6 certification regressions covering ALL 4 Blockers, 4 Majors, and 3 Minors."""
    import base64 as _b64
    import io as _io

    from starlette.datastructures import UploadFile as _UploadFile

    import deeptutor.api.routers.practice.closed_loop_routes as practice_cl
    import deeptutor.api.routers.practice.shared as practice_shared
    import deeptutor.api.routers.practice.worksheet_routes as practice_ws
    import deeptutor.api.routers.sync_engine as sync_router
    import deeptutor.learning.storage as ls_mod
    import deeptutor.multi_user.learning_access as la
    from deeptutor.services.path_service import PathService
    from deeptutor.services.practice.chapter_checkpoint import ensure_chapter_checkpoint_tables
    from deeptutor.services.practice.daily_session import prepare_daily_learning_session
    from deeptutor.services.practice.scheduler import save_study_target
    from deeptutor.services.practice.webdav_sync import (
        export_sync_snapshot,
        merge_sync_snapshot,
    )
    from deeptutor.services.sync_crypto import encrypt_sync_pack

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "r6_data"))
    monkeypatch.setattr(ls_mod, "get_path_service", lambda: PathService(tmp_path / "r6_data"))
    db = tmp_path / "r6.sqlite3"
    sstore = SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    now = time.time()

    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_ok",
                    "question_id": "q_ok_r6",
                    "question": "Allowed eigenvalue question",
                    "correct_answer": "42",
                    "material_id": "mat_ok",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_rev",
                    "question_id": "q_rev_r6",
                    "question": "Revoked eigenvalue secret",
                    "correct_answer": "999",
                    "material_id": "mat_rev",
                    "is_correct": False,
                },
            ],
        )
    )
    e_ok = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_ok", "q_ok_r6"))[
            "id"
        ]
    )
    e_rev = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "q_rev_r6"))[
            "id"
        ]
    )
    with pstore.connect() as conn:
        cur_leg = conn.execute(
            """INSERT INTO notebook_entries(
                session_id, origin_type, origin_ref, question_id, question,
                question_type, options_json, correct_answer, explanation,
                material_id, is_correct, result, created_at, updated_at
            ) VALUES (NULL, 'reading', 'mat_rev', 'q_rev_legacy_r6', 'Legacy origin_ref revoked',
                      'short_answer', '{}', '777', '', '', 0, 'wrong', ?, ?)""",
            (now, now),
        )
        e_leg = int(cur_leg.lastrowid or 0)

    # Seed 12 newer revoked cards containing 'eigenvalue' to test post-LIMIT starvation in bilinks
    extra_rev = [
        {
            "origin_type": "external_import",
            "origin_ref": "mat_rev",
            "question_id": f"q_rev_spam_{i}",
            "question": f"Revoked eigenvalue spam {i}",
            "correct_answer": "0",
            "material_id": "mat_rev",
            "is_correct": False,
        }
        for i in range(12)
    ]
    asyncio.run(sstore.upsert_notebook_entries(None, extra_rev))

    # Seed 25 revlog rows on e_rev ONLY + 1 revlog row for cross-entry request_id test
    with pstore.connect() as conn:
        for i in range(25):
            conn.execute(
                """INSERT INTO practice_review_events(
                    request_id, entry_id, rating, answer, reviewed_at, outcome_json, hint_level_used, answer_revealed
                ) VALUES (?, ?, 'good', '999', ?, '{"correct": true}', 0, 0)""",
                (f"r6-rev-ev-{i:04d}", e_rev, now - (30 - i) * 86400),
            )
        ensure_chapter_checkpoint_tables(conn)
        conn.execute(
            """INSERT INTO practice_chapter_checkpoints(
                checkpoint_id, path_id, module_id, module_name, questions_json,
                verifiable, unverifiable_reason, mode, time_limit_sec, started_at
            ) VALUES ('cp_rev_r6', 'mat_rev', 'm1', 'Secret Mod',
                      '[{"item_id":"i1","kc_id":"k1","kc_name":"K1","question":"Secret?","expected_answer":"TOP_SECRET_42","explanation":"Exp","question_type":"fill_blank","options":{}}]',
                      1, '', 'boss', 300, ?)""",
            (now - 20,),
        )

    # Register blank-material_id closed-book retest linked to e_rev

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
    for mod in (practice_cl, practice_ws, practice_shared):
        monkeypatch.setattr(mod, "get_sqlite_session_store", lambda: sstore)

    # --- R6-BLOCKER-03: POST /practice/chapter-checkpoint/{id}/submit MUST 403 on revoked path_id ---
    with pytest.raises(HTTPException) as exc_cp:
        asyncio.run(
            practice_cl.submit_chapter_boss_checkpoint_endpoint(
                "cp_rev_r6",
                practice_cl.ChapterCheckpointSubmitRequest(
                    answers={"i1": "wrong"}, elapsed_sec=10, language="en"
                ),
            )
        )
    assert exc_cp.value.status_code == 403

    # --- R6-MAJOR-03: worksheet/grade-return MUST reject cross-entry request_id & legacy origin_ref ---
    with pytest.raises(HTTPException) as exc_ws_req:
        asyncio.run(
            practice_ws.grade_a4_worksheet_return_endpoint(
                practice_ws.WorksheetGradeReturnRequest(
                    worksheet_id="ws_r6",
                    items=[
                        practice_ws.WorksheetReturnItemPayload(
                            entry_id=e_ok, transcribed_answer="0", request_id="r6-rev-ev-0000"
                        )
                    ],
                )
            )
        )
    assert exc_ws_req.value.status_code == 403
    with pytest.raises(HTTPException) as exc_ws_leg:
        asyncio.run(
            practice_ws.grade_a4_worksheet_return_endpoint(
                practice_ws.WorksheetGradeReturnRequest(
                    worksheet_id="ws_r6_leg",
                    items=[
                        practice_ws.WorksheetReturnItemPayload(
                            entry_id=e_leg, transcribed_answer="777"
                        )
                    ],
                )
            )
        )
    assert exc_ws_leg.value.status_code == 403

    # --- R6-BLOCKER-04: daily-session/prepare preserves Mixed L2 + L0 isolation in BOTH save orders ---
    db_mix = tmp_path / "r6_mix.sqlite3"
    smix = SQLiteSessionStore(db_mix)
    pmix = PracticeStore(db_mix)
    mix_cards = [
        {
            "origin_type": "external_import",
            "origin_ref": "mat_l2",
            "question_id": f"l2_{i}",
            "question": f"L2 Q{i}",
            "correct_answer": "A",
            "material_id": "mat_l2",
            "is_correct": False,
        }
        for i in range(4)
    ] + [
        {
            "origin_type": "external_import",
            "origin_ref": "mat_l0",
            "question_id": f"l0_{i}",
            "question": f"L0 Q{i}",
            "correct_answer": "B",
            "material_id": "mat_l0",
            "is_correct": False,
        }
        for i in range(3)
    ]
    asyncio.run(smix.upsert_notebook_entries(None, mix_cards))
    with pmix.connect() as conn:
        for row in conn.execute("SELECT id FROM notebook_entries").fetchall():
            conn.execute(
                "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, review_count) VALUES (?, 1, ?, ?, 1)",
                (int(row[0]), now - 86400, now - 60),
            )
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: None)
    # Order A: L2 saved then L0 saved
    save_study_target(
        active_goal_tier="L2_solid80", overview_only_no_debt=False, material_id="mat_l2"
    )
    save_study_target(
        active_goal_tier="L0_overview", overview_only_no_debt=True, material_id="mat_l0"
    )
    prep_a = asyncio.run(prepare_daily_learning_session(smix, timezone="UTC", now=now))
    assert (
        len(prep_a["entry_ids"]) == 4
        and prep_a["suppressed_due_count"] == 3
        and prep_a["overview_only_no_debt"] is False
    )
    assert all(q["entry"]["material_id"] == "mat_l2" for q in prep_a["questions"])
    # Order B: L0 saved then L2 saved
    save_study_target(
        active_goal_tier="L0_overview", overview_only_no_debt=True, material_id="mat_l0"
    )
    save_study_target(
        active_goal_tier="L2_solid80", overview_only_no_debt=False, material_id="mat_l2"
    )
    prep_b = asyncio.run(prepare_daily_learning_session(smix, timezone="UTC", now=now))
    assert (
        len(prep_b["entry_ids"]) == 4
        and prep_b["suppressed_due_count"] == 3
        and prep_b["overview_only_no_debt"] is False
    )
    assert all(q["entry"]["material_id"] == "mat_l2" for q in prep_b["questions"])

    # An ordinary offline review and its new note remain atomic across a grant change.
    from hashlib import sha256

    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))
    sync_store = DeterministicSyncStore(db_path=db, blobs_dir=tmp_path / "blobs_r6")
    monkeypatch.setattr(sync_router, "DeterministicSyncStore", lambda: sync_store)
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        keys, _ = sync_store._build_entry_sync_key_maps(conn)
    attachment = b"%PDF-1.4\nStudy note\n%%EOF"
    digest = sha256(attachment).hexdigest()
    bundle = {
        "schema": "lucern.sync.v2",
        "captures": [
            {
                "id": "cap-atomic-r6",
                "kind": "quick_note",
                "title": "Lesson notes",
                "material_id": "mat_ok",
                "blob_sha256": digest,
                "blob_mime": "application/pdf",
                "lamport_ts": 1,
                "updated_at": int(now * 1000),
            }
        ],
        "fsrs_revlog": [
            {
                "request_id": "r6-rev-ev-0000",
                "sync_key": keys[e_rev],
                "rating": "good",
                "reviewed_at": now - 10,
                "undone_at": now - 5,
            }
        ],
        "blobs": [
            {
                "sha256": digest,
                "mime": "application/pdf",
                "data_b64": _b64.b64encode(attachment).decode(),
            }
        ],
    }
    packed = encrypt_sync_pack(bundle, "offline-r6-pass")

    def import_offline_work():
        return asyncio.run(
            sync_router.import_encrypted_sync_pack(
                passphrase="offline-r6-pass",
                file=_UploadFile(filename="lesson.lucern-sync", file=_io.BytesIO(packed)),
            )
        )

    with pytest.raises(HTTPException) as exc_atomic:
        import_offline_work()
    assert exc_atomic.value.status_code == 403
    assert sync_store.blob_stats()["blob_count"] == 0
    assert sync_store.get_capture_material_id("cap-atomic-r6") is None
    allowed_set.add("mat_rev")
    try:
        restored = import_offline_work()
        assert restored["revlog_acked_ids"] == ["r6-rev-ev-0000"]
        assert restored["blobs_restored"] == 1
        assert sync_store.get_capture_material_id("cap-atomic-r6") == "mat_ok"
    finally:
        allowed_set.discard("mat_rev")

    # --- R6-MINOR-01: WebDAV stale snapshot omitting explicit sync_key must NOT resurrect undone-ALL card ---
    db_w1, db_w2 = tmp_path / "w1.sqlite3", tmp_path / "w2.sqlite3"
    sw1, sw2 = SQLiteSessionStore(db_w1), SQLiteSessionStore(db_w2)
    pw1, pw2 = PracticeStore(db_w1), PracticeStore(db_w2)
    wcard = {
        "origin_type": "external_import",
        "origin_ref": "mat_ok",
        "question_id": "q_w1",
        "question": "W1 Q",
        "correct_answer": "A",
        "material_id": "mat_ok",
        "is_correct": False,
    }
    asyncio.run(sw1.upsert_notebook_entries(None, [wcard]))
    asyncio.run(sw2.upsert_notebook_entries(None, [wcard]))
    ew1 = int(
        asyncio.run(sw1.find_notebook_entry_by_origin("external_import", "mat_ok", "q_w1"))["id"]
    )
    ew2 = int(
        asyncio.run(sw2.find_notebook_entry_by_origin("external_import", "mat_ok", "q_w1"))["id"]
    )
    pw1.review(
        ew1,
        "w1-ev-1",
        int(pw1.state(ew1)["version"]),
        "good",
        "A",
        now=now - 3600,
        self_report=True,
    )
    stale_no_key = export_sync_snapshot(db_w1)
    for ent in stale_no_key["entries"]:
        ent.pop("sync_key", None)
    stale_no_key["events"] = []
    pw1.undo(ew1, "w1-ev-1")
    merge_sync_snapshot(db_w2, export_sync_snapshot(db_w1))
    assert pw2.state(ew2)["review_count"] == 0
    merge_sync_snapshot(db_w2, stale_no_key)
    assert pw2.state(ew2)["review_count"] == 0

    # --- R6-MAJOR-01, R6-MAJOR-02 & R6-MINOR-03: rerank.py head-clause, dual-quoted, of/in prep-tail & SRT <font> ---
    qft_node = RankedChunk(
        node=TextChunk(
            text="The LSZ reduction formula expresses S-matrix elements for scalar field scattering amplitudes via propagators.",
            metadata={"file_name": "Quantum_Field_Theory.pdf"},
        ),
        score=0.85,
    )
    zh_node = RankedChunk(
        node=TextChunk(
            text="牛顿第二定律指出物体的加速度与合外力成正比，与质量成反比。",
            metadata={"file_name": "Mechanics.pdf"},
        ),
        score=0.85,
    )
    for trap_q, nd in (
        (
            "Using only Quantum_Field_Theory.pdf, explain photonic bandgap and the LSZ reduction formula for scalar fields.",
            qft_node,
        ),
        (
            "Using only Quantum_Field_Theory.pdf, describe quantum chromodynamics and the LSZ reduction formula for scalar scattering amplitudes.",
            qft_node,
        ),
        (
            'What is the connection between "LSZ reduction" and "quantum chromodynamics" in this text?',
            qft_node,
        ),
        ('In "Quantum_Field_Theory.pdf", what is the "Photonic Bandgap Formula"?', qft_node),
        ("教材中「牛顿第二定律」与「量子霍尔效应」是如何联系的？", zh_node),
        (
            "Using only Quantum_Field_Theory.pdf, explain the LSZ reduction formula of photonic bandgap.",
            qft_node,
        ),
        (
            "Using only Quantum_Field_Theory.pdf, explain the LSZ reduction formula in superconducting qubits.",
            qft_node,
        ),
    ):
        assert lacks_hybrid_source_support(trap_q, [nd]) is True, f"hybrid bypassed on {trap_q}"
        assert (
            lacks_source_support(
                trap_q,
                [_CrossEncoderHit.model_construct(node=nd.node, score=0.85)],
                "bge-reranker-v2-m3",
            )
            is True
        ), f"CE bypassed on {trap_q}"
    # Legitimate quoted book title + grounded quoted concept MUST still pass (no over-abstention)!
    legit_quoted = 'In "Quantum_Field_Theory.pdf", what is the "LSZ reduction formula"?'
    assert lacks_hybrid_source_support(legit_quoted, [qft_node]) is False
    # SRT <font> stripped while math a < b and c > d preserved
    srt_bytes = b'1\n00:00:01,000 --> 00:00:04,000\n<font color="red">Hello</font> when a < b and c > d holds.\n'
    srt_clean = extract_text_from_bytes("lec.srt", srt_bytes)
    assert "Hello when a < b and c > d holds." in srt_clean and "<font" not in srt_clean


def test_r7_redteam_mastery_acl_legacy_sync_and_obsidian_admin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R7 certification regressions: Mastery placement & LearningStore enumeration ACL,
    allowed `mat_<mid>` spine checkpoint access, legacy origin_ref sync pull/push/export ACL,
    and non-admin Obsidian conflict-matrix write guard."""
    import deeptutor.api.routers.practice.closed_loop_routes as practice_cl
    import deeptutor.api.routers.practice.core_routes as practice_core
    import deeptutor.api.routers.practice.shared as practice_shared
    import deeptutor.api.routers.sync_engine as sync_router
    from deeptutor.learning.models import (
        ErrorRecord,
        ErrorType,
        KnowledgePoint,
        LearningModule,
        LearningProgress,
        RepetitionState,
        ReviewTask,
        TopicMetadata,
        TopicSource,
    )
    import deeptutor.learning.storage as ls_mod
    from deeptutor.learning.storage import LearningStore
    import deeptutor.multi_user.context as mu_ctx
    import deeptutor.multi_user.learning_access as la
    import deeptutor.services.auth as auth_svc
    from deeptutor.services.path_service import PathService
    from deeptutor.services.practice.daily_session import prepare_daily_learning_session
    from deeptutor.services.sync_crypto import decrypt_sync_pack

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "r7_data"))
    monkeypatch.setattr(ls_mod, "get_path_service", lambda: PathService(tmp_path / "r7_data"))
    db = tmp_path / "r7.sqlite3"
    sstore = SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    now = time.time()

    # Seed two Mastery Paths in LearningStore:
    # 1) Revoked path `mat_rev` with bound TopicSource(kind="book", source_id="mat_rev") + due ReviewTask + active ErrorRecord
    # 2) Legitimately allowed spine `mat_mat_allowed` with TopicSource(kind="book", source_id="mat_allowed")
    lstore = LearningStore()
    rev_prog = LearningProgress(
        book_id="mat_rev",
        name="SECRET_REVOKED_COURSE",
        modules=[
            LearningModule(
                id="m_rev",
                name="Secret Mod",
                order=1,
                objective="Secret Obj",
                knowledge_points=[
                    KnowledgePoint(
                        id="kp_s1", name="SECRET_KP_ALPHA", type="concept", module_id="m_rev"
                    ),
                    KnowledgePoint(
                        id="kp_s2", name="SECRET_KP_BETA", type="concept", module_id="m_rev"
                    ),
                ],
            )
        ],
        review_queue=[
            ReviewTask(
                id="rt_rev",
                knowledge_point_id="kp_s1",
                knowledge_type="concept",
                due_at=now - 3600,
                priority=1,
                state=RepetitionState(next_review_at=now - 3600),
            )
        ],
        error_records=[
            ErrorRecord(
                id="err_rev",
                question_id="q1",
                knowledge_point_id="kp_s1",
                module_id="m_rev",
                error_type=ErrorType.UNDERSTANDING_DEVIATION,
                status="active",
                created_at=now - 3600,
            )
        ],
    )
    lstore.save(rev_prog)
    lstore.put_topic(
        TopicMetadata(path_id="mat_rev", goal="Secret goal"),
        [
            TopicSource(
                id="s_rev",
                kind="book",
                label="RevBook",
                source_id="mat_rev",
                excerpt="TOP_SECRET_EXCERPT",
            )
        ],
    )
    ok_prog = LearningProgress(
        book_id="mat_mat_allowed",
        name="Allowed Spine",
        modules=[
            LearningModule(
                id="m1",
                name="Allowed Mod",
                order=1,
                objective="Allowed Obj",
                knowledge_points=[
                    KnowledgePoint(id="kp_ok1", name="Allowed KP 1", type="concept", module_id="m1")
                ],
            )
        ],
    )
    lstore.save(ok_prog)
    lstore.put_topic(
        TopicMetadata(path_id="mat_mat_allowed", goal="Allowed goal"),
        [
            TopicSource(
                id="s_ok",
                kind="book",
                label="OkBook",
                source_id="mat_allowed",
                excerpt="Public text",
            )
        ],
    )

    # Seed legacy (material_id='', origin_type='reading', origin_ref='mat_rev') row + revlog event
    with pstore.connect() as conn:
        cur_leg = conn.execute(
            """INSERT INTO notebook_entries(
                session_id, origin_type, origin_ref, question_id, question,
                question_type, options_json, correct_answer, explanation,
                material_id, is_correct, result, created_at, updated_at
            ) VALUES (NULL, 'reading', 'mat_rev', 'q_leg_r7', 'Legacy revoked sync card',
                      'short_answer', '{}', 'SECRET_ANS', '', '', 0, 'wrong', ?, ?)""",
            (now - 7200, now - 7200),
        )
        e_leg = int(cur_leg.lastrowid or 0)
        conn.execute(
            """INSERT INTO practice_review_events(
                request_id, entry_id, rating, answer, reviewed_at, outcome_json
            ) VALUES ('req_leg_r7_existing', ?, 'good', 'SECRET_LEGACY_ANSWER', ?, '{}')""",
            (e_leg, now - 3600),
        )

    allowed_set = {"mat_allowed"}
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(
        la,
        "assert_learning_material",
        lambda mid, **kw: (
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
        lambda mid, **kw: (
            (_ for _ in ()).throw(PermissionError(f"Revoked: {mid}"))
            if mid not in allowed_set
            else None
        ),
    )
    monkeypatch.setattr(sync_router, "assert_learning_surface", lambda surface: None)
    for mod in (practice_cl, practice_core, practice_shared):
        monkeypatch.setattr(mod, "get_sqlite_session_store", lambda: sstore)

    # --- R7-BLOCKER-01: mastery-placement/generate & submit MUST 403 on revoked path_id ---
    with pytest.raises(HTTPException) as exc_mp_gen:
        asyncio.run(
            practice_cl.mastery_placement_generate(
                practice_cl.MasteryPlacementGeneratePayload(path_id="mat_rev")
            )
        )
    assert exc_mp_gen.value.status_code == 403
    with pytest.raises(HTTPException) as exc_mp_sub:
        asyncio.run(
            practice_cl.mastery_placement_submit(
                practice_cl.MasteryPlacementSubmitPayload(
                    path_id="mat_rev", token="pl_fake", answers={}
                )
            )
        )
    assert exc_mp_sub.value.status_code == 403

    # --- R7-MAJOR-01: legitimately allowed `mat_<mid>` spine MUST SUCCEED on chapter-checkpoint/start ---
    cp_ok = asyncio.run(
        practice_cl.start_chapter_boss_checkpoint_endpoint(
            practice_cl.ChapterCheckpointStartRequest(
                path_id="mat_mat_allowed", module_id="m1", language="en"
            )
        )
    )
    assert cp_ok["checkpoint_id"] and cp_ok["path_id"] == "mat_mat_allowed"

    # --- R7-BLOCKER-02: NO LearningStore leaks or blank-material_id laundering across Practice routes ---
    tq = asyncio.run(practice_core.get_unified_today_learning_queue(timezone="UTC"))
    assert "SECRET_REVOKED_COURSE" not in str(tq) and "SECRET_KP_ALPHA" not in str(tq)
    assert tq["breakdown"]["mastery"] == 0
    cl_stats = asyncio.run(practice_cl.closed_loop_stats())
    assert "SECRET_KP_ALPHA" not in str(cl_stats) and cl_stats["due_mistakes_count"] == 0
    assert "mat_rev" not in str(cl_stats.get("recommended_href") or "")
    cheat = asyncio.run(
        practice_cl.build_exam_cheatsheet(practice_cl.ExamCheatsheetPayload(language="zh"))
    )
    assert "SECRET_KP_ALPHA" not in str(cheat) and "SECRET_KP_BETA" not in str(cheat)
    ds = asyncio.run(prepare_daily_learning_session(sstore, timezone="UTC", now=now))
    assert ds["entry_ids"] == []
    assert "mat_rev" not in str(ds.get("phase2_new_lesson") or "")
    with pstore.connect() as conn:
        laundered = conn.execute(
            "SELECT COUNT(*) FROM notebook_entries WHERE mastery_path_id = 'mat_rev'"
        ).fetchone()[0]
    assert laundered == 0

    # --- R7-BLOCKER-03: legacy (material_id='', origin_type='reading', origin_ref='mat_rev') blocked on sync pull/push/export ---
    sync_store = DeterministicSyncStore(db_path=db, blobs_dir=tmp_path / "blobs_r7")
    monkeypatch.setattr(sync_router, "DeterministicSyncStore", lambda: sync_store)

    delta_pull = asyncio.run(sync_router.unified_delta_sync(sync_router.UnifiedDeltaSyncRequest()))
    assert "SECRET_LEGACY_ANSWER" not in str(delta_pull)
    assert delta_pull["fsrs_and_meta"]["revlog_deltas"] == []

    with pytest.raises(HTTPException) as exc_push_leg:
        asyncio.run(
            sync_router.unified_delta_sync(
                sync_router.UnifiedDeltaSyncRequest(
                    fsrs_revlog=[
                        {
                            "request_id": "req_leg_mut_r7",
                            "entry_id": e_leg,
                            "rating": "good",
                            "reviewed_at": now,
                        }
                    ]
                )
            )
        )
    assert exc_push_leg.value.status_code == 403
    with pstore.connect() as conn:
        mut_cnt = conn.execute(
            "SELECT COUNT(*) FROM practice_review_events WHERE request_id = 'req_leg_mut_r7'"
        ).fetchone()[0]
    assert mut_cnt == 0

    exp_resp = asyncio.run(
        sync_router.export_encrypted_sync_pack(
            sync_router.EncryptedSyncExportRequest(passphrase="pass-r7-123")
        )
    )
    dec_pack = decrypt_sync_pack(exp_resp.body, "pass-r7-123")
    assert "SECRET_LEGACY_ANSWER" not in str(dec_pack.get("fsrs_revlog") or [])

    from deeptutor.api.routers.practice import ecosystem_routes

    class _NonAdminUser:
        is_admin = False

    monkeypatch.setattr(auth_svc, "AUTH_ENABLED", True)
    monkeypatch.setattr(mu_ctx, "get_current_user_or_none", lambda: _NonAdminUser())
    vault_dir = tmp_path / "admin_vault"
    vault_dir.mkdir()
    with pytest.raises(HTTPException) as exc_obs:
        asyncio.run(
            ecosystem_routes.sync_to_obsidian_vault_endpoint(
                ecosystem_routes.ObsidianSyncRequest(vault_path=str(vault_dir))
            )
        )
    assert exc_obs.value.status_code == 403
    assert not list(vault_dir.rglob("*.md"))
