"""Regression tests for normalizing legacy origin_type/source values on practice & bank endpoints."""

from __future__ import annotations

import asyncio
import sqlite3
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import practice, question_notebook
from deeptutor.core.assessment import (
    ASSESSMENT_SOURCES,
    QUESTION_ORIGIN_TYPES,
    normalize_assessment_source,
    normalize_origin_type,
)
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.fixture
def client_env(tmp_path, monkeypatch):
    store = SQLiteSessionStore(tmp_path / "legacy_practice.db")
    monkeypatch.setattr(question_notebook, "get_sqlite_session_store", lambda: store)
    from deeptutor.api.routers.practice import closed_loop_routes, core_routes

    monkeypatch.setattr(core_routes, "get_sqlite_session_store", lambda: store)
    monkeypatch.setattr(closed_loop_routes, "get_sqlite_session_store", lambda: store)
    app = FastAPI()
    app.include_router(question_notebook.router, prefix="/bank")
    app.include_router(practice.router, prefix="/practice")
    with TestClient(app) as client:
        yield store, PracticeStore(store.db_path), client


def test_normalizer_helpers_cover_legacy_and_canonical_values():
    assert normalize_origin_type("reading") == "document_analysis"
    assert normalize_origin_type("material") == "document_analysis"
    assert normalize_origin_type("sprint") == "external_import"
    assert normalize_origin_type("conversation") == "conversation"
    assert normalize_origin_type("", session_id="s1") == "conversation"
    assert normalize_origin_type("", material_id="m1") == "document_analysis"

    assert normalize_assessment_source("reading") == "immersive_reading"
    assert normalize_assessment_source("video_learning") == "immersive_reading"
    assert normalize_assessment_source("paper") == "immersive_reading"
    assert normalize_assessment_source("chapter_boss_checkpoint") == "mastery_path"
    assert normalize_assessment_source("sprint") == "mastery_path"
    assert normalize_assessment_source("chat_mistake_capture") == "deep_question"
    assert normalize_assessment_source("chat") == "deep_question"
    assert normalize_assessment_source("", origin_type="conversation", material_id="m1") == "deep_question"
    assert normalize_assessment_source("", origin_type="document_analysis") == "immersive_reading"
    assert normalize_assessment_source("", origin_type="external_import") == "import"


def test_legacy_reading_and_sprint_rows_do_not_500_practice_queue_or_daily_session(client_env):
    store, _, client = client_env
    now = time.time()
    with sqlite3.connect(store.db_path) as conn:
        initialize_practice(conn)
        rows = [
            (
                910904,
                "reading",
                "exp_full_walkthrough_v21",
                "exp_q_calc_sympy",
                "【体验题 1 · 符号步骤核查】求导数",
                "reading",
                "e9bc46d0663bf591",
                "new",
            ),
            (
                910905,
                "reading",
                "legacy_secret_mat",
                "exp_q_acl_fallback",
                "Legacy reading row without material_id",
                "reading",
                "",
                "unexpected_trend",
            ),
            (
                910906,
                "sprint",
                "sprint_plan_1",
                "sprint_q_1",
                "Legacy sprint recall card",
                "sprint",
                "",
                "new",
            ),
        ]
        for eid, otype, oref, qid, qtext, src, mid, trend in rows:
            conn.execute(
                """
                INSERT INTO notebook_entries (
                    id, session_id, origin_type, origin_ref, turn_id, question_id,
                    question, question_type, options_json, correct_answer, explanation,
                    difficulty, user_answer, source, material_id, material_title,
                    section_id, section_title, score_trend, assessment_type, result,
                    is_correct, resolved, bookmarked, followup_session_id,
                    created_at, updated_at
                ) VALUES (
                    ?, NULL, ?, ?, '', ?, ?, 'short_answer', '{}', 'ans', 'exp',
                    'medium', '', ?, ?, 'Mat', '', 'Sec', ?, '', 'incorrect',
                    0, 0, 0, '', ?, ?
                )
                """,
                (eid, otype, oref, qid, qtext, src, mid, trend, now - 10, now - 10),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO practice_review_state (
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                    ease, streak, lapses, review_count, last_review_at, version
                ) VALUES (?, 1, ?, ?, 1.0, 2.5, 0, 0, 0, NULL, 0)
                """,
                (eid, now - 10, now - 5),
            )
        conn.commit()

    queue_resp = client.get("/practice/queue?timezone=Asia/Shanghai&limit=20&allow_manual_review_override=true")
    assert queue_resp.status_code == 200, queue_resp.text
    queued = queue_resp.json()
    by_id = {item["entry"]["id"]: item["entry"] for item in queued}
    assert {910904, 910905, 910906}.issubset(by_id.keys())
    assert by_id[910904]["origin_type"] == "document_analysis"
    assert by_id[910904]["source"] == "immersive_reading"
    assert by_id[910904]["material_id"] == "e9bc46d0663bf591"
    # Legacy reading row with empty material_id preserves origin_ref as effective material_id for ACL
    assert by_id[910905]["origin_type"] == "document_analysis"
    assert by_id[910905]["source"] == "immersive_reading"
    assert by_id[910905]["material_id"] == "legacy_secret_mat"
    assert by_id[910905]["score_trend"] == "new"
    assert by_id[910906]["origin_type"] == "external_import"
    assert by_id[910906]["source"] == "mastery_path"

    prep_resp = client.post(
        "/practice/daily-session/prepare",
        json={"timezone": "Asia/Shanghai", "allow_manual_review_override": True},
    )
    assert prep_resp.status_code == 200, prep_resp.text
    prep_body = prep_resp.json()
    assert len(prep_body["questions"]) >= 3
    for q in prep_body["questions"]:
        assert q["entry"]["origin_type"] in QUESTION_ORIGIN_TYPES
        assert q["entry"]["source"] in ASSESSMENT_SOURCES

    bank_resp = client.get("/bank/entries")
    assert bank_resp.status_code == 200, bank_resp.text
    for item in bank_resp.json()["items"]:
        assert item["origin_type"] in QUESTION_ORIGIN_TYPES
        assert item["source"] in ASSESSMENT_SOURCES


def test_upsert_normalizes_legacy_sources_and_keeps_origin_guard(tmp_path):
    store = SQLiteSessionStore(tmp_path / "write_gate.db")

    async def _run():
        await store.ensure_notebook_session("s1", "Session 1")
        await store.upsert_notebook_entries(
            "s1",
            [
                {
                    "question_id": "q_vid",
                    "question": "Video Q",
                    "source": "video_learning",
                    "is_correct": False,
                },
                {
                    "question_id": "q_boss",
                    "question": "Boss Q",
                    "source": "chapter_boss_checkpoint",
                    "is_correct": False,
                },
                {
                    "question_id": "q_chatcap",
                    "question": "Chat capture Q",
                    "source": "chat_mistake_capture",
                    "is_correct": False,
                },
            ],
        )
        e_vid = await store.find_notebook_entry("s1", "q_vid")
        e_boss = await store.find_notebook_entry("s1", "q_boss")
        e_chat = await store.find_notebook_entry("s1", "q_chatcap")
        assert e_vid is not None and e_vid["source"] == "immersive_reading"
        assert e_boss is not None and e_boss["source"] == "mastery_path"
        assert e_chat is not None and e_chat["source"] == "deep_question"

        with pytest.raises(ValueError, match="Unsupported question origin"):
            await store.upsert_notebook_entries(
                None,
                [
                    {
                        "origin_type": "reading",
                        "origin_ref": "bad_ref",
                        "question_id": "q_bad",
                        "question": "Bad origin",
                    }
                ],
            )

    asyncio.run(_run())
