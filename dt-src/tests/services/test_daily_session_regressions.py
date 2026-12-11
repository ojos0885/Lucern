from __future__ import annotations

import sqlite3
import time
from unittest.mock import AsyncMock

import pytest

from deeptutor.learning import storage as learning_storage
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    RepetitionState,
    ReviewTask,
    TopicMetadata,
    TopicSource,
    TopicSourceKind,
)
from deeptutor.services.practice import daily_session
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.fixture
def session_stores(tmp_path, monkeypatch):
    path_store = learning_storage.LearningStore(root=tmp_path / "mastery")
    monkeypatch.setattr(learning_storage, "LearningStore", lambda: path_store)
    return SQLiteSessionStore(db_path=tmp_path / "session.db"), path_store


def _due_path(path_store, moment, *, source_excerpt="", path_id="linear_algebra"):
    kp_id = "kp_determinant"
    path_store.save(LearningProgress(
        book_id=path_id,
        name="Linear algebra",
        modules=[LearningModule(
            id="module",
            name="Determinants",
            order=1,
            knowledge_points=[KnowledgePoint(
                id=kp_id, name="Determinant", type=KnowledgeType.CONCEPT, module_id="module",
            )],
        )],
        review_queue=[ReviewTask(
            id="det_review", knowledge_point_id=kp_id, knowledge_type=KnowledgeType.CONCEPT,
            state=RepetitionState(next_review_at=moment - 60), due_at=moment - 60,
            priority=1,
        )],
    ))
    if source_excerpt:
        path_store.put_topic(
            TopicMetadata(path_id=path_id),
            [TopicSource(id="source", kind=TopicSourceKind.GOAL, label="Saved source", excerpt=source_excerpt)],
        )


async def _card(store, session_id, kc_id):
    await store.ensure_notebook_session(session_id, session_id)
    await store.upsert_notebook_entries(session_id, [{
        "question_id": "q1",
        "question": f"Question for {session_id}",
        "correct_answer": "0",
        "question_type": "fill_blank",
        "knowledge_point_id": kc_id,
        "is_correct": None,
    }])
    return (await store.find_notebook_entry(session_id, "q1"))["id"]


def test_daily_new_lesson_prefers_recent_active_paths_past_alphabetical_limit(session_stores):
    _, path_store = session_stores
    moment = time.time()
    for idx in range(31):
        _due_path(path_store, moment, path_id=f"older_{idx:02d}")
    _due_path(path_store, moment, path_id="recent_course")
    _due_path(path_store, moment, path_id="archived_course")
    path_store.put_topic(TopicMetadata(path_id="archived_course", status="archived"), [])

    next_lesson = daily_session.find_next_phase2_lesson()

    assert next_lesson is not None
    assert next_lesson["path_id"] == "recent_course"


@pytest.mark.anyio
async def test_preparing_daily_review_leaves_an_existing_schedule_unchanged(session_stores):
    store, path_store = session_stores
    moment = time.time() + 1
    _due_path(path_store, moment)
    entry_id = await _card(store, "active_session", "kp_determinant")
    deleted_entry_id = await _card(store, "deleted_session", "kp_determinant")
    assert await store.soft_delete_session("deleted_session")
    next_due = moment + 86400
    with sqlite3.connect(store.db_path) as conn:
        conn.execute(
            "INSERT INTO practice_review_state(entry_id, first_wrong_at, due_at, review_count, last_review_at) VALUES (?, ?, ?, 1, ?)",
            (entry_id, moment - 60, next_due, moment - 30),
        )
        conn.execute(
            "INSERT INTO practice_review_state(entry_id, first_wrong_at, due_at, review_count, last_review_at) VALUES (?, ?, ?, 1, ?)",
            (deleted_entry_id, moment - 120, next_due, moment - 90),
        )

    prepared = await daily_session.prepare_daily_learning_session(store, now=moment, limit=1)

    assert prepared["entry_ids"] == [entry_id]
    assert PracticeStore(store.db_path).state(entry_id)["due_at"] == next_due


@pytest.mark.anyio
async def test_full_daily_session_does_not_generate_extra_cards(session_stores, monkeypatch):
    store, path_store = session_stores
    moment = time.time() + 1
    _due_path(path_store, moment)
    entry_id = await _card(store, "active_session", "some_other_concept")
    generator = AsyncMock(return_value={
        "question": "When is a matrix singular?", "correct_answer": "Zero determinant", "explanation": "Definition.",
    })
    monkeypatch.setattr(daily_session, "_synthesize_grounded_card_for_kc", generator)

    prepared = await daily_session.prepare_daily_learning_session(store, now=moment, limit=1)

    assert prepared["entry_ids"] == [entry_id]
    generator.assert_not_awaited()
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0] == 1


@pytest.mark.anyio
async def test_new_daily_cards_use_saved_sources_and_stay_ungraded(session_stores, monkeypatch):
    store, path_store = session_stores
    moment = time.time() + 1
    excerpt = "A square matrix is singular exactly when its determinant is zero."
    _due_path(path_store, moment, source_excerpt=excerpt)
    generator = AsyncMock(return_value={
        "question": "What is the determinant of a singular matrix?", "correct_answer": "0", "explanation": excerpt,
    })
    monkeypatch.setattr(daily_session, "_synthesize_grounded_card_for_kc", generator)

    prepared = await daily_session.prepare_daily_learning_session(store, now=moment, limit=1)

    assert generator.await_args.kwargs["source_excerpt"] == excerpt
    assert len(prepared["questions"]) == 1
    row = prepared["questions"][0]
    assert row["entry"]["result"] == "ungraded"
    assert row["entry"]["mastery_path_id"] == "linear_algebra"
    assert row["state"]["is_mistake"] == 0


@pytest.mark.anyio
async def test_daily_session_keeps_new_lesson_when_no_reviews_are_due(session_stores):
    store, path_store = session_stores
    moment = time.time()
    _due_path(path_store, moment + 86400)

    prepared = await daily_session.prepare_daily_learning_session(store, now=moment)

    assert prepared["questions"] == []
    assert prepared["phase2_new_lesson"]["href"] == "/learning/mastery/linear_algebra?dt_workspace="


def test_daily_completion_stays_with_the_owning_mastery_path(session_stores):
    store, path_store = session_stores
    moment = time.time()
    _due_path(path_store, moment)
    _due_path(path_store, moment, path_id="applications")
    original = path_store.load("applications").model_dump()
    from deeptutor.services.cognition.identity import scope_keys
    from deeptutor.services.cognition.objectives import register_objectives
    from deeptutor.services.cognition.outbox import drain_cognitive_outbox
    from deeptutor.services.cognition.store import append_cognitive_evidence

    user, workspace = scope_keys(None, None)
    with store._connect() as conn:
        register_objectives(
            conn,
            user_id=user,
            workspace_id=workspace,
            path_id="linear_algebra",
            modules=path_store.load("linear_algebra").modules,
        )
        kc = conn.execute(
            "SELECT kc_id FROM kc_objective_links WHERE path_id='linear_algebra' AND objective_id='kp_determinant'"
        ).fetchone()[0]
        append_cognitive_evidence(
            conn,
            user_id=user,
            workspace_id=workspace,
            event={
                "event_id": "daily-completion",
                "kc_id": kc,
                "source_brain": "practice",
                "event_kind": "fsrs_review",
                "observed_at": moment,
                "is_correct": 1,
            },
        )
    assert (
        drain_cognitive_outbox(
            store.db_path, user_id=user, workspace_id=workspace, store=path_store
        )
        == 1
    )
    assert (
        path_store.load("linear_algebra").repetition_states["kp_determinant"].next_review_at
        > moment
    )
    assert path_store.load("applications").model_dump() == original
