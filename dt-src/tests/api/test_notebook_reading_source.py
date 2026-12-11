from __future__ import annotations

import asyncio
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import question_notebook, sessions
from deeptutor.services.session import notebook_source as source
from deeptutor.services.session._turn_runtime_shared import _request_snapshot_metadata
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def run(awaitable):
    return asyncio.run(awaitable)


def snapshot(page=7, *, material="material-a", revision=1):
    return {
        "readingMaterialId": material,
        "readingMaterialRevision": revision,
        "readingViewport": {"locator": page},
    }


async def seed_turn(store, session_id, request=None, *, turn_id=None):
    turn = await store.begin_turn(session_id, "deep_question", turn_id=turn_id)
    if request is not None:
        await store.add_message(
            session_id,
            "user",
            "Quiz me on this page",
            metadata={"turn_id": turn["id"], "request_snapshot": request},
        )
    await store.update_turn_status(turn["id"], "completed")
    return turn["id"]


@pytest.fixture
def context(tmp_path, monkeypatch):
    store = SQLiteSessionStore(db_path=tmp_path / "sessions.sqlite3")
    session_id = run(store.create_session(title="Historical source test"))["id"]
    for module in (question_notebook, sessions):
        monkeypatch.setattr(module, "get_sqlite_session_store", lambda: store)
    manifest = SimpleNamespace(
        title="Original textbook", unit_count=30, revision=1, render_mode="pdf"
    )
    reads = []

    async def readable(material_id):
        reads.append(material_id)
        return manifest

    monkeypatch.setattr(source, "_readable_material", readable)
    app = FastAPI()
    app.include_router(question_notebook.router, prefix="/api/question-notebook")
    app.include_router(sessions.router, prefix="/api/sessions")
    with TestClient(app) as client:
        yield store, session_id, client, manifest, reads


def answer(session_id, turn_id, **extra):
    return {
        "session_id": session_id,
        "turn_id": turn_id,
        "question_id": "q1",
        "question": "What is 2 + 2?",
        "correct_answer": "4",
        "user_answer": "5",
        "is_correct": False,
        **extra,
    }


def test_freeform_null_survives_single_and_aggregate_without_becoming_a_mistake(context):
    from deeptutor.services.practice.storage import PracticeStore

    store, sid, client, _, _ = context
    PracticeStore(store.db_path)
    tid = run(seed_turn(store, sid, snapshot()))
    items = [
        answer(sid, tid, question_id="choice", question_type="choice", is_correct=False),
        answer(sid, tid, question_id="short", question_type="short_answer", is_correct=None),
        answer(sid, tid, question_id="written", question_type="written", is_correct=None),
    ]
    entries = []
    for item in items:
        response = client.post("/api/question-notebook/entries/upsert", json=item)
        assert response.status_code == 200
        entries.append(response.json())
    assert [entry["is_correct"] for entry in entries] == [False, None, None]
    assert [entry["result"] for entry in entries] == ["incorrect", "ungraded", "ungraded"]

    response = client.post(
        f"/api/sessions/{sid}/quiz-results", json={"turn_id": tid, "answers": items}
    )
    assert response.status_code == 200
    content = response.json()["content"]
    assert content.count("(Ungraded)") == 2
    assert "Score: 0/1 (0%)" in content and "Ungraded: 2/3; excluded from score" in content
    assert "Score: 0/3" not in content
    for entry in entries[1:]:
        reread = client.get(f"/api/question-notebook/entries/{entry['id']}").json()
        assert reread["is_correct"] is None and reread["result"] == "ungraded"
        assert (reread["material_id"], reread["section_id"]) == ("material-a", "7")
    assert (
        client.get("/api/question-notebook/entries", params={"result": "ungraded"}).json()["total"]
        == 2
    )
    assert (
        client.get("/api/question-notebook/entries", params={"is_correct": "false"}).json()["total"]
        == 1
    )
    with store._connect() as conn:
        rows = conn.execute(
            "SELECT question_id, is_correct, result FROM notebook_entries ORDER BY question_id"
        ).fetchall()
        assert [tuple(row) for row in rows] == [
            ("choice", 0, "incorrect"),
            ("short", None, "ungraded"),
            ("written", None, "ungraded"),
        ]
        mistakes = conn.execute(
            "SELECT entry_id FROM practice_review_state WHERE is_mistake=1"
        ).fetchall()
        assert [row[0] for row in mistakes] == [entries[0]["id"]]


def test_ungraded_only_performance_does_not_claim_zero_score():
    content = sessions._format_quiz_results_message(
        [
            sessions.QuizResultItem(question="Explain the product rule", is_correct=None),
        ]
    )
    assert "(Ungraded)" in content and "Score: pending grading" in content
    assert "Incorrect" not in content and "0%" not in content


@pytest.mark.parametrize("prior", [True, False])
def test_null_reassessment_does_not_create_a_decline_or_new_mistake(context, prior):
    from deeptutor.services.practice.storage import PracticeStore

    store, sid, client, _, _ = context
    PracticeStore(store.db_path)
    tid = run(seed_turn(store, sid, snapshot()))
    payload = answer(sid, tid, question_type="short_answer", is_correct=prior)
    first = client.post("/api/question-notebook/entries/upsert", json=payload).json()
    with store._connect() as conn:
        before = [tuple(row) for row in conn.execute("SELECT * FROM practice_review_state")]
    response = client.post(
        "/api/question-notebook/entries/upsert", json={**payload, "is_correct": None}
    )
    assert response.status_code == 200
    assert response.json()["id"] == first["id"]
    assert response.json()["is_correct"] is None
    assert response.json()["result"] == "ungraded" and response.json()["score_trend"] == "unchanged"
    with store._connect() as conn:
        assert [tuple(row) for row in conn.execute("SELECT * FROM practice_review_state")] == before


def test_null_with_linked_mastery_metadata_cannot_claim_a_graded_result(context):
    store, sid, client, _, _ = context
    tid = run(seed_turn(store, sid, snapshot()))
    payload = answer(
        sid,
        tid,
        is_correct=None,
        result="incorrect",
        mastery_path_id="path",
        knowledge_point_id="kp",
    )
    response = client.post("/api/question-notebook/entries/upsert", json=payload)
    assert response.status_code == 200 and response.json()["result"] == "ungraded"
    reopened = SQLiteSessionStore(store.db_path)
    assert run(reopened.list_assessment_attempts(sid)) == []


def test_store_null_update_preserves_unknown_result(context):
    store, sid, client, _, _ = context
    tid = run(seed_turn(store, sid, snapshot()))
    entry = client.post(
        "/api/question-notebook/entries/upsert", json=answer(sid, tid, is_correct=True)
    ).json()
    assert run(store.update_notebook_entry(entry["id"], {"is_correct": None})) is True
    reread = client.get(f"/api/question-notebook/entries/{entry['id']}").json()
    assert reread["is_correct"] is None and reread["result"] == "ungraded"


@pytest.mark.parametrize(
    ("prior", "updated", "result"),
    [
        (None, True, "correct"),
        (None, False, "incorrect"),
        (True, False, "incorrect"),
        (False, True, "correct"),
        (False, None, "ungraded"),
    ],
)
def test_store_explicit_grade_update_synchronizes_result(context, prior, updated, result):
    store, sid, client, _, _ = context
    tid = run(seed_turn(store, sid, snapshot()))
    entry = client.post(
        "/api/question-notebook/entries/upsert", json=answer(sid, tid, is_correct=prior)
    ).json()
    assert run(store.update_notebook_entry(entry["id"], {"is_correct": updated})) is True
    reread = client.get(f"/api/question-notebook/entries/{entry['id']}").json()
    assert reread["is_correct"] is updated and reread["result"] == result
    with store._connect() as conn:
        row = conn.execute(
            "SELECT is_correct, result FROM notebook_entries WHERE id = ?", (entry["id"],)
        ).fetchone()
        assert row["is_correct"] == (None if updated is None else int(updated))
        assert row["result"] == result


@pytest.mark.parametrize("prior", [None, True, False])
def test_store_bookmark_and_ai_feedback_update_leave_grading_untouched(context, prior):
    store, sid, client, _, _ = context
    tid = run(seed_turn(store, sid, snapshot()))
    entry = client.post(
        "/api/question-notebook/entries/upsert", json=answer(sid, tid, is_correct=prior)
    ).json()
    assert (
        run(
            store.update_notebook_entry(
                entry["id"], {"bookmarked": True, "ai_judgment": "Unstructured feedback"}
            )
        )
        is True
    )
    reread = client.get(f"/api/question-notebook/entries/{entry['id']}").json()
    assert reread["bookmarked"] is True and reread["ai_judgment"] == "Unstructured feedback"
    assert reread["is_correct"] is prior and reread["result"] == entry["result"]


def test_adult_answer_and_aggregate_keep_historical_page(context):
    store, sid, client, _, reads = context
    tid = run(seed_turn(store, sid, snapshot()))
    # A later request is a different page; it cannot change the producing turn.
    run(seed_turn(store, sid, snapshot(21, material="material-later")))
    saved = client.post("/api/question-notebook/entries/upsert", json=answer(sid, tid))
    assert saved.status_code == 200
    assert (saved.json()["material_id"], saved.json()["section_id"]) == ("material-a", "7")
    assert saved.json()["material_title"] == "Original textbook"
    aggregate = client.post(
        f"/api/sessions/{sid}/quiz-results", json={"turn_id": tid, "answers": [answer(sid, tid)]}
    )
    assert aggregate.status_code == 200
    assert aggregate.json()["notebook_count"] == 1
    found = client.get(f"/api/question-notebook/entries/{saved.json()['id']}").json()
    assert (found["material_id"], found["section_id"]) == ("material-a", "7")
    assert reads == ["material-a", "material-a"]


@pytest.mark.parametrize("endpoint", ["single", "aggregate"])
def test_cross_session_turn_rejected_before_any_message_or_entry(context, endpoint):
    store, sid, client, _, reads = context
    other = run(store.create_session())["id"]
    tid = run(seed_turn(store, other, snapshot()))
    if endpoint == "single":
        response = client.post("/api/question-notebook/entries/upsert", json=answer(sid, tid))
    else:
        response = client.post(
            f"/api/sessions/{sid}/quiz-results",
            json={"turn_id": tid, "answers": [answer(sid, tid)]},
        )
    assert response.status_code == 404
    assert reads == []
    assert client.get("/api/question-notebook/entries").json()["total"] == 0
    with store._connect() as conn:
        assert (
            conn.execute("SELECT COUNT(*) FROM messages WHERE session_id=?", (sid,)).fetchone()[0]
            == 0
        )


@pytest.mark.parametrize(
    "fields", [{"material_id": "other"}, {"section_id": "8"}, {"section_id": "7.0"}]
)
def test_explicit_source_conflict_is_not_silently_overwritten(context, fields):
    store, sid, client, _, _ = context
    tid = run(seed_turn(store, sid, snapshot()))
    response = client.post("/api/question-notebook/entries/upsert", json=answer(sid, tid, **fields))
    assert response.status_code == 409
    assert client.get("/api/question-notebook/entries").json()["total"] == 0


@pytest.mark.parametrize(
    "case_snapshot",
    [
        None,
        {"readingMaterialId": "material-a"},
        {
            "readingMaterialId": "material-a",
            "readingReferences": [{"material_id": "material-a", "locators": [7, 8]}],
        },
    ],
)
def test_legacy_missing_or_ambiguous_page_remains_unlinked(context, case_snapshot):
    store, sid, client, _, reads = context
    tid = run(seed_turn(store, sid, case_snapshot))
    response = client.post("/api/question-notebook/entries/upsert", json=answer(sid, tid))
    assert response.status_code == 200
    assert response.json()["material_id"] == response.json()["section_id"] == ""
    assert reads == []


def test_regenerated_turn_without_own_request_does_not_borrow_parent(context):
    store, sid, client, _, reads = context
    run(seed_turn(store, sid, snapshot()))
    regenerated = run(seed_turn(store, sid))
    response = client.post("/api/question-notebook/entries/upsert", json=answer(sid, regenerated))
    assert response.status_code == 200
    assert response.json()["material_id"] == ""
    assert reads == []


def test_replayed_request_uses_its_exact_turn_snapshot(context):
    store, sid, client, _, _ = context
    original = run(seed_turn(store, sid, snapshot()))
    replay = run(seed_turn(store, sid, snapshot(9)))
    assert original != replay
    response = client.post("/api/question-notebook/entries/upsert", json=answer(sid, replay))
    assert response.status_code == 200
    assert response.json()["section_id"] == "9"


def test_ambiguous_duplicate_user_rows_do_not_claim_source(context):
    store, sid, client, _, reads = context
    tid = run(seed_turn(store, sid, snapshot()))
    run(
        store.add_message(
            sid, "user", "duplicate", metadata={"turn_id": tid, "request_snapshot": snapshot(9)}
        )
    )
    response = client.post("/api/question-notebook/entries/upsert", json=answer(sid, tid))
    assert response.status_code == 200
    assert response.json()["material_id"] == ""
    assert reads == []


@pytest.mark.parametrize("change", ["revision", "unit_count"])
def test_changed_revision_or_missing_page_is_rejected(context, change):
    store, sid, client, manifest, _ = context
    tid = run(seed_turn(store, sid, snapshot()))
    setattr(manifest, change, 2)
    response = client.post("/api/question-notebook/entries/upsert", json=answer(sid, tid))
    assert response.status_code == 409
    assert client.get("/api/question-notebook/entries").json()["total"] == 0


def test_store_partial_update_preserves_source_and_rejects_retargeting(context):
    store, sid, _, _, _ = context
    item = answer(
        sid,
        "legacy",
        material_id="material-a",
        material_title="Book",
        section_id="7",
        section_title="PDF page 7",
    )
    run(store.upsert_notebook_entries(sid, [item]))
    run(store.upsert_notebook_entries(sid, [answer(sid, "legacy", is_correct=True)]))
    entry = run(store.find_notebook_entry(sid, "q1", "legacy"))
    assert (entry["material_id"], entry["section_id"], entry["material_title"]) == (
        "material-a",
        "7",
        "Book",
    )
    with pytest.raises(ValueError, match="Conflicting material"):
        run(store.upsert_notebook_entries(sid, [{**item, "material_id": "other"}]))
    with pytest.raises(ValueError, match="Conflicting page"):
        run(store.upsert_notebook_entries(sid, [{**item, "section_id": "8"}]))


def test_page_quiz_snapshot_records_locator_without_copying_text():
    saved = _request_snapshot_metadata(
        payload={
            "reading_material_id": "a" * 16,
            "reading_material_revision": 3,
            "reading_viewport": {"locator": 7, "selection": ""},
        },
        content="Quiz me on this page",
        capability="deep_question",
        config={},
        attachments=[],
        notebook_references=[],
        history_references=[],
        partner_group_references=[],
        question_notebook_references=[],
        book_references=[],
        persona="",
        memory_references=[],
        llm_selection=None,
    )["request_snapshot"]
    assert saved["readingViewport"] == {"locator": 7}
    assert saved["readingMaterialRevision"] == 3
    assert "readingSelection" not in saved


@pytest.mark.parametrize("locator", [True, 0, -1, "7", 7.5])
def test_untrusted_snapshot_locator_is_not_coerced(locator):
    assert source.reading_source(snapshot(locator)) is None


def test_legacy_unique_reference_is_usable_but_multiple_pages_are_not():
    reference = {"material_id": "material-a", "locators": [7], "revision": 1}
    assert source.reading_source({"readingReferences": [reference]}) == ("material-a", 7, 1)
    assert (
        source.reading_source({"readingReferences": [reference, {**reference, "locators": [8]}]})
        is None
    )


def test_readable_material_checks_policy_before_loading(monkeypatch):
    from deeptutor.multi_user import learning_access
    from deeptutor.reading import store as reading_store

    def denied(_):
        raise PermissionError("not assigned")

    monkeypatch.setattr(learning_access, "assert_learning_material", denied)
    monkeypatch.setattr(
        reading_store, "ReadingStore", lambda: pytest.fail("must not load denied material")
    )
    with pytest.raises(source.NotebookSourceError) as caught:
        run(source._readable_material("other-user-material"))
    assert caught.value.status_code == 403


def test_missing_workspace_material_is_not_loaded_from_elsewhere(tmp_path, monkeypatch):
    from deeptutor.multi_user import learning_access
    from deeptutor.reading import store as reading_store

    workspace_store = reading_store.ReadingStore(root=tmp_path / "empty-workspace")
    monkeypatch.setattr(learning_access, "assert_learning_material", lambda _: None)
    monkeypatch.setattr(reading_store, "ReadingStore", lambda: workspace_store)
    with pytest.raises(source.NotebookSourceError) as caught:
        run(source._readable_material("a" * 16))
    assert caught.value.status_code == 404


@pytest.mark.parametrize("association", ["message", "events", "entry"])
def test_legacy_imported_turn_without_durable_row_can_update(context, association):
    store, sid, client, _, reads = context
    tid = "old-imported-turn"
    if association == "message":
        run(store.add_message(sid, "user", "Legacy quiz", metadata={"turn_id": tid}))
    elif association == "events":
        run(
            store.add_message(
                sid, "assistant", "Legacy quiz", events=[{"turn_id": tid, "type": "result"}]
            )
        )
    else:
        run(store.upsert_notebook_entries(sid, [answer(sid, tid)]))
    assert run(store.get_turn(tid)) is None
    response = client.post(
        "/api/question-notebook/entries/upsert",
        json=answer(sid, tid, user_answer="4", is_correct=True),
    )
    assert response.status_code == 200
    assert response.json()["is_correct"] is True
    assert response.json()["material_id"] == ""
    assert reads == []


def test_unknown_turn_without_any_association_is_rejected(context):
    _, sid, client, _, reads = context
    response = client.post(
        "/api/question-notebook/entries/upsert", json=answer(sid, "fabricated-turn")
    )
    assert response.status_code == 404
    assert reads == []


def test_legacy_existing_material_is_preserved_without_new_claim(context):
    store, sid, client, _, reads = context
    item = answer(sid, "imported", material_id="legacy-material", section_id="7")
    run(store.upsert_notebook_entries(sid, [item]))
    response = client.post(
        "/api/question-notebook/entries/upsert", json={**item, "user_answer": "4"}
    )
    assert response.status_code == 200
    assert response.json()["material_id"] == "legacy-material"
    assert reads == []


def test_existing_conflict_rejects_whole_aggregate_before_writes(context):
    store, sid, client, _, _ = context
    tid = run(seed_turn(store, sid, snapshot()))
    run(
        store.upsert_notebook_entries(
            sid, [answer(sid, tid, material_id="different-material", section_id="9")]
        )
    )
    before = run(store.get_session(sid))
    response = client.post(
        f"/api/sessions/{sid}/quiz-results",
        json={"turn_id": tid, "answers": [answer(sid, tid, question_id="new-q"), answer(sid, tid)]},
    )
    assert response.status_code == 409
    assert run(store.find_notebook_entry(sid, "new-q", tid)) is None
    assert run(store.get_session(sid)) == before


@pytest.mark.parametrize(
    "extra",
    [
        {"config": {"topic": "Another subject"}},
        {"knowledgeBases": ["other-kb"]},
        {"bookReferences": [{"book_id": "other-book"}]},
        {"questionNotebookReferences": [{"entry_id": 1}]},
        {"readingReferences": [{"material_id": "material-a", "revision": 1, "locators": [7, 8]}]},
    ],
)
def test_other_explicit_quiz_source_prevents_incidental_page_binding(context, extra):
    store, sid, client, _, reads = context
    tid = run(seed_turn(store, sid, {**snapshot(), **extra}))
    response = client.post("/api/question-notebook/entries/upsert", json=answer(sid, tid))
    assert response.status_code == 200
    assert response.json()["material_id"] == ""
    assert reads == []


@pytest.mark.parametrize("kind", ["book", "mastery_path", "partner_chat"])
def test_nonreading_source_is_not_relabelled_as_open_reading_page(context, kind):
    store, sid, client, manifest, reads = context
    tid = run(seed_turn(store, sid, snapshot()))
    manifest.revision = 99  # An unrelated open book must not gate this write.
    response = client.post(
        "/api/question-notebook/entries/upsert",
        json=answer(
            sid, tid, source=kind, material_id="existing-kind-specific-id", section_id="section-a"
        ),
    )
    assert response.status_code == 200
    assert response.json()["source"] == kind
    assert response.json()["material_id"] == "existing-kind-specific-id"
    assert reads == []


def test_legacy_malformed_event_elements_are_not_ownership_evidence(context):
    store, sid, client, _, _ = context
    run(store.add_message(sid, "assistant", "Legacy text", events=["not-json", 7, None, True]))
    response = client.post(
        "/api/question-notebook/entries/upsert", json=answer(sid, "unknown-turn")
    )
    assert response.status_code == 404


@pytest.mark.parametrize("revision", [True, 0, -1, "1", 1.5])
def test_untrusted_snapshot_revision_is_not_coerced(revision):
    assert source.reading_source(snapshot(revision=revision)) is None


def test_viewport_inherits_explicit_matching_reference_revision():
    request = {
        "readingMaterialId": "material-a",
        "readingViewport": {"locator": 7},
        "readingReferences": [{"material_id": "material-a", "locators": [7], "revision": 2}],
    }
    assert source.reading_source(request) == ("material-a", 7, 2)
    request["readingReferences"][0]["revision"] = True
    assert source.reading_source(request) is None


def test_mixed_material_references_do_not_drop_other_material():
    request = {
        "readingMaterialId": "material-a",
        "readingReferences": [
            {"material_id": "material-a", "locators": [7], "revision": 1},
            {"material_id": "material-b", "locators": [8], "revision": 1},
        ],
    }
    assert source.reading_source(request) is None


def test_aggregate_preserves_existing_nonreading_source_enum(context):
    store, sid, client, manifest, reads = context
    tid = run(seed_turn(store, sid, snapshot()))
    run(
        store.upsert_notebook_entries(
            sid,
            [
                answer(
                    sid, tid, source="book", material_id="book-specific-id", section_id="chapter-1"
                )
            ],
        )
    )
    manifest.revision = 99
    response = client.post(
        f"/api/sessions/{sid}/quiz-results", json={"turn_id": tid, "answers": [answer(sid, tid)]}
    )
    assert response.status_code == 200
    found = run(store.find_notebook_entry(sid, "q1", tid))
    assert (found["source"], found["material_id"], found["section_id"]) == (
        "book",
        "book-specific-id",
        "chapter-1",
    )
    assert reads == []


def test_single_answer_omitted_source_preserves_existing_source_enum(context):
    store, sid, client, manifest, reads = context
    tid = run(seed_turn(store, sid, snapshot()))
    run(
        store.upsert_notebook_entries(
            sid,
            [
                answer(
                    sid, tid, source="book", material_id="book-specific-id", section_id="chapter-1"
                )
            ],
        )
    )
    manifest.revision = 99
    response = client.post("/api/question-notebook/entries/upsert", json=answer(sid, tid))
    assert response.status_code == 200
    found = run(store.find_notebook_entry(sid, "q1", tid))
    assert (found["source"], found["material_id"], found["section_id"]) == (
        "book",
        "book-specific-id",
        "chapter-1",
    )
    assert reads == []


def test_single_reading_answer_does_not_default_away_original_reading_source(context):
    store, sid, client, _, _ = context
    tid = run(seed_turn(store, sid, snapshot()))
    run(
        store.upsert_notebook_entries(
            sid,
            [
                answer(
                    sid, tid, source="immersive_reading", material_id="material-a", section_id="7"
                )
            ],
        )
    )
    response = client.post("/api/question-notebook/entries/upsert", json=answer(sid, tid))
    assert response.status_code == 200
    assert response.json()["source"] == "immersive_reading"
    assert response.json()["section_id"] == "7"
