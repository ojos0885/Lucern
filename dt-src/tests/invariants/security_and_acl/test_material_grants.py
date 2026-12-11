from __future__ import annotations

import pytest

from deeptutor.api.routers import study_retests


@pytest.mark.asyncio
async def test_material_grants_scope_questions_and_staging_before_pagination(tmp_path, monkeypatch):
    from contextlib import closing
    import sqlite3

    from fastapi import HTTPException

    from deeptutor.multi_user import learning_access
    from deeptutor.services.practice.closed_loop_engine import (
        batch_decide_staged_cards,
        ensure_closed_loop_tables,
        list_staged_cards,
        undo_auto_enqueued_card,
    )
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    store = SQLiteSessionStore(tmp_path / "bank.db")
    await store.ensure_notebook_session("lesson", "Lesson")
    entries = {}
    for material in ("assigned", "revoked", ""):
        question_id = material or "personal"
        await store.upsert_notebook_entries(
            "lesson",
            [
                {
                    "question_id": question_id,
                    "question": "Sample",
                    "material_id": material,
                }
            ],
        )
        saved = await store.find_notebook_entry("lesson", question_id)
        entries[question_id] = saved["id"]
    with closing(sqlite3.connect(store.db_path)) as conn, conn:
        ensure_closed_loop_tables(conn)
        conn.executemany(
            "INSERT INTO practice_staged_cards "
            "(draft_id, material_id, question, correct_answer, created_at, committed_entry_id) "
            "VALUES (?, ?, 'Sample', 'A', ?, ?)",
            [
                ("allowed", "assigned", 1, None),
                ("removed", "revoked", 2, None),
                ("legacy", "", 3, entries["revoked"]),
            ],
        )
    monkeypatch.setattr(
        learning_access,
        "current_learning_policy",
        lambda: {
            "allowed_surfaces": ["chat", "reading"],
            "reading": {"material_ids": ["assigned"]},
        },
    )
    monkeypatch.setattr(study_retests, "get_sqlite_session_store", lambda: store)
    listing = await store.list_notebook_entries(limit=1)
    assert listing["total"] == 2 and len(listing["items"]) == 1
    assert (await store.question_bank_stats())["total"] == 2
    assert [row["material_id"] for row in await store.list_question_bank_materials()] == [
        "assigned"
    ]
    assert await study_retests._bound_card_material(entries["assigned"], "") == "assigned"
    with pytest.raises(HTTPException) as denied:
        await study_retests._bound_card_material(entries["revoked"], "")
    assert denied.value.status_code == 403
    inbox = list_staged_cards(store.db_path, limit=1)
    assert inbox["pending_count"] == 1 and inbox["items"][0]["draft_id"] == "allowed"
    with pytest.raises(PermissionError):
        await batch_decide_staged_cards(store, ["allowed", "removed"], "discard")
    with pytest.raises(PermissionError):
        undo_auto_enqueued_card(store.db_path, "legacy")
    assert list_staged_cards(store.db_path)["pending_count"] == 1
    await store.decide_staged_card("allowed", "discard")
    assert list_staged_cards(store.db_path)["discarded_count"] == 1
