from __future__ import annotations

import asyncio
from pathlib import Path
import time

from fastapi import HTTPException
import pytest

from deeptutor.api.routers import question_notebook as qn_router
from deeptutor.api.routers.practice import core_routes as practice_core
from deeptutor.services.deterministic_sync import DeterministicSyncStore
from deeptutor.services.practice.scheduler import save_study_target
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.practice.webdav_sync import export_sync_snapshot, merge_sync_snapshot
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_r24_high01_and_med03_material_revocation_blocks_all_bypass_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "sessions.sqlite3"
    sstore = SQLiteSessionStore(db_path)
    pstore = PracticeStore(db_path)

    async def _seed() -> tuple[int, int]:
        await sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_revoked",
                    "question_id": "q_revoked_1",
                    "question": "SECRET_REVOKED_QUESTION_901",
                    "correct_answer": "SECRET_REVOKED_ANSWER_902",
                    "source": "immersive_reading",
                    "material_id": "mat_revoked",
                    "material_title": "Revoked Book",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_allowed",
                    "question_id": "q_allowed_1",
                    "question": "PUBLIC_ALLOWED_QUESTION_101",
                    "correct_answer": "PUBLIC_ALLOWED_ANSWER_102",
                    "source": "immersive_reading",
                    "material_id": "mat_allowed",
                    "material_title": "Allowed Book",
                    "is_correct": False,
                },
            ],
        )
        e_rev = await sstore.find_notebook_entry_by_origin(
            "external_import", "mat_revoked", "q_revoked_1"
        )
        e_ok = await sstore.find_notebook_entry_by_origin(
            "external_import", "mat_allowed", "q_allowed_1"
        )
        assert e_rev and e_ok
        return int(e_rev["id"]), int(e_ok["id"])

    rev_eid, ok_eid = asyncio.run(_seed())
    now = time.time()
    with pstore.connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, stability, lapses) "
            "VALUES (?, 1, ?, ?, 10.0, 5)",
            (rev_eid, now - 86400, now - 60),
        )
    from deeptutor.services.practice.card_inbox import stage_card_to_inbox

    stage_card_to_inbox(
        db_path,
        question="STAGED_SECRET_REVOKED_Q",
        correct_answer="STAGED_SECRET_REVOKED_A",
        material_id="mat_revoked",
    )
    stage_card_to_inbox(
        db_path,
        question="STAGED_PUBLIC_ALLOWED_Q",
        correct_answer="STAGED_PUBLIC_ALLOWED_A",
        material_id="mat_allowed",
    )

    allowed_set = {"mat_allowed"}

    def _fake_assert_mat(mid: str) -> None:
        if mid not in allowed_set:
            raise PermissionError(f"Revoked material: {mid}")

    import deeptutor.multi_user.learning_access as la

    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(la, "assert_learning_material", _fake_assert_mat)
    monkeypatch.setattr(qn_router, "get_sqlite_session_store", lambda: sstore)
    monkeypatch.setattr(practice_core, "get_sqlite_session_store", lambda: sstore)
    import deeptutor.api.routers.practice.shared as practice_shared

    monkeypatch.setattr(practice_shared, "get_sqlite_session_store", lambda: sstore)

    # 3. staged-cards filters out revoked material
    staged = asyncio.run(practice_core.get_staged_cards(status="pending", limit=20))
    staged_blob = str(staged)
    assert "STAGED_SECRET_REVOKED_Q" not in staged_blob
    assert "STAGED_PUBLIC_ALLOWED_Q" in staged_blob

    # 4. practice/questions/{rev_eid} -> 403, while ok_eid -> 200
    with pytest.raises(HTTPException) as exc4:
        asyncio.run(practice_core.practice_question(rev_eid))
    assert exc4.value.status_code == 403
    ok_q = asyncio.run(practice_core.practice_question(ok_eid))
    assert ok_q["entry"]["id"] == ok_eid

    # 5. question-notebook/entries & entries/{id} enforce ACL
    listed = asyncio.run(
        qn_router.list_entries(
            category_id=None,
            mistakes_only=False,
            uncategorized=False,
            bookmarked=None,
            is_correct=None,
            course_id="",
            source="",
            material_id="",
            section_id="",
            assessment_type="",
            result="",
            mastery_path_id="",
            knowledge_point_id="",
            resolved=None,
            score_trend="",
            search="",
            sort="recent",
            limit=50,
            offset=0,
        )
    )
    assert listed.total == 1
    assert all(it.material_id == "mat_allowed" for it in listed.items)
    assert "SECRET_REVOKED_QUESTION_901" not in str(listed.model_dump())

    with pytest.raises(HTTPException) as exc5:
        asyncio.run(qn_router.get_entry(rev_eid))
    assert exc5.value.status_code == 403


def test_r24_med01_mixed_l2_and_l0_preserves_active_exam_due_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "mixed.sqlite3"
    sstore = SQLiteSessionStore(db_path)
    pstore = PracticeStore(db_path)
    now = time.time()

    async def _seed() -> None:
        items = []
        for i in range(12):
            items.append(
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_exam_l2",
                    "question_id": f"exam_q_{i}",
                    "question": f"Exam calculus card {i}",
                    "correct_answer": f"ans_{i}",
                    "material_id": "mat_exam_l2",
                    "is_correct": False,
                }
            )
        for i in range(10):
            items.append(
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_casual_l0",
                    "question_id": f"casual_q_{i}",
                    "question": f"Casual reading card {i}",
                    "correct_answer": f"cans_{i}",
                    "material_id": "mat_casual_l0",
                    "is_correct": False,
                }
            )
        await sstore.upsert_notebook_entries(None, items)

    asyncio.run(_seed())
    with pstore.connect() as conn:
        for (eid,) in conn.execute("SELECT id FROM notebook_entries").fetchall():
            conn.execute(
                "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, review_count) "
                "VALUES (?, 1, ?, ?, 1)",
                (eid, now - 172800, now - 86400),
            )

    # First L2 on exam book, then L0 on casual book (previously zeroed global due!)
    save_study_target(
        active_goal_tier="L2_solid80", overview_only_no_debt=False, material_id="mat_exam_l2"
    )
    save_study_target(
        active_goal_tier="L0_overview", overview_only_no_debt=True, material_id="mat_casual_l0"
    )

    ov = pstore.overview("UTC", now=now)
    q_ids = pstore.queue("UTC", limit=50, now=now, due_only=True)

    assert ov["due"] == 12
    assert ov["suppressed_due_count"] == 10
    assert ov["overview_only_no_debt"] is False
    assert len(q_ids) == 12


def test_r24_med02_webdav_undo_propagates_without_resurrection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    db_a = tmp_path / "dev_a.sqlite3"
    db_b = tmp_path / "dev_b.sqlite3"
    sa, sb = SQLiteSessionStore(db_a), SQLiteSessionStore(db_b)
    pa, pb = PracticeStore(db_a), PracticeStore(db_b)

    item = {
        "origin_type": "external_import",
        "origin_ref": "mat_sync",
        "question_id": "q_wd_1",
        "question": "State Stokes theorem.",
        "correct_answer": "int_M d omega = int_dM omega",
        "material_id": "mat_sync",
        "is_correct": False,
    }
    asyncio.run(sa.upsert_notebook_entries(None, [item]))
    asyncio.run(sb.upsert_notebook_entries(None, [item]))
    eid_a = int(
        asyncio.run(sa.find_notebook_entry_by_origin("external_import", "mat_sync", "q_wd_1"))["id"]
    )
    eid_b = int(
        asyncio.run(sb.find_notebook_entry_by_origin("external_import", "mat_sync", "q_wd_1"))["id"]
    )

    t0 = time.time() - 3600
    v0 = int(pa.state(eid_a)["version"])
    r1 = pa.review(
        eid_a,
        "wd-undo-req-00000001",
        v0,
        "good",
        "int_M d omega = int_dM omega",
        now=t0,
        self_report=True,
    )
    pa.review(
        eid_a,
        "wd-undo-req-00000002",
        int(r1["version"]),
        "again",
        "wrong",
        now=t0 + 60,
        self_report=True,
    )

    # First sync BEFORE undo -> Device B sees lapses=1, review_count=2
    snap_before = export_sync_snapshot(db_a)
    merge_sync_snapshot(db_b, snap_before)
    st_b_before = pb.state(eid_b)
    assert st_b_before["lapses"] == 1 and st_b_before["review_count"] == 2

    # Undo on Device A -> Device A back to lapses=0, review_count=1
    pa.undo(eid_a, "wd-undo-req-00000002")
    st_a_after = pa.state(eid_a)
    assert st_a_after["lapses"] == 0 and st_a_after["review_count"] == 1

    # Export & merge to Device B -> monotone undone_at must heal Device B back to lapses=0, review_count=1
    snap_after = export_sync_snapshot(db_a)
    ev2 = next(e for e in snap_after["events"] if e["request_id"] == "wd-undo-req-00000002")
    assert ev2["undone_at"] is not None
    merge_sync_snapshot(db_b, snap_after)
    st_b_after = pb.state(eid_b)
    assert st_b_after["lapses"] == 0 and st_b_after["review_count"] == 1

    # Also verify fresh Device C never resurrects the undone event
    db_c = tmp_path / "dev_c.sqlite3"
    SQLiteSessionStore(db_c)
    pc = PracticeStore(db_c)
    merge_sync_snapshot(db_c, snap_after)
    with pc.connect() as conn:
        row = conn.execute(
            "SELECT lapses, review_count FROM practice_review_state LIMIT 1"
        ).fetchone()
    assert row is not None and int(row["lapses"]) == 0 and int(row["review_count"]) == 1


def test_r24_low01_revlog_pull_does_not_stall_behind_many_revoked_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    db = tmp_path / "stall.sqlite3"
    sstore = SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_rev",
                    "question_id": "qr",
                    "question": "Revoked Q",
                    "correct_answer": "A",
                    "material_id": "mat_rev",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_ok",
                    "question_id": "qo",
                    "question": "Allowed Q",
                    "correct_answer": "B",
                    "material_id": "mat_ok",
                    "is_correct": False,
                },
            ],
        )
    )
    e_rev = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "qr"))["id"]
    )
    e_ok = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_ok", "qo"))["id"]
    )
    base = time.time() - 5000
    for i in range(15):
        vr = int(pstore.state(e_rev)["version"])
        pstore.review(
            e_rev, f"rev-ev-{i:010d}", vr, "good", "A", now=base + i * 10, self_report=True
        )
    vo = int(pstore.state(e_ok)["version"])
    pstore.review(e_ok, "ok-ev-0000000001", vo, "good", "B", now=base + 300, self_report=True)

    sync_store = DeterministicSyncStore(
        db_path=tmp_path / "sync.sqlite3", blobs_dir=tmp_path / "blobs"
    )
    deltas, _hwm = sync_store.pull_fsrs_revlog_deltas(
        since_seq=0,
        limit=2,
        session_db_path=db,
        allowed_material_ids={"mat_ok"},
    )
    assert len(deltas) == 1
    assert deltas[0]["request_id"] == "ok-ev-0000000001"
