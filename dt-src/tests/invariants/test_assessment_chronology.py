"""Attempt IDs are opaque. Equal clock ticks must respect SQLite commit order."""

import asyncio

import pytest

from deeptutor.learning.assessment import AssessmentRecord, record_assessment
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.parametrize("source", ["mastery_path", "book", "immersive_reading"])
def test_equal_timestamps_keep_last_committed_answer_even_after_replay(
    tmp_path, monkeypatch, source
):
    store = SQLiteSessionStore(db_path=tmp_path / "chronology.db")
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: store)
    run = asyncio.run
    run(store.create_session(title="Example", session_id="s"))

    def answer(attempt_id: str, text: str, timestamp: float) -> AssessmentRecord:
        return AssessmentRecord(
            session_id="s",
            turn_id="t",
            question_id="q",
            question="2 + 2 = ?",
            result="correct" if text == "4" else "incorrect",
            is_correct=text == "4",
            assessment_type="quiz",
            source=source,
            user_answer=text,
            attempt_id=attempt_id,
            created_at=timestamp,
        )

    first = answer("z-legacy", "3", 500.0)
    second = answer("a-current", "4", 500.0)
    run(record_assessment(first))
    run(record_assessment(second))
    run(record_assessment(answer("late", "5", 499.0)))
    replay = run(record_assessment(first))
    assert not replay.attempt_recorded and not replay.upserted

    reopened = SQLiteSessionStore(db_path=store.db_path)
    rows = run(reopened.list_assessment_attempts("s", question_id="q"))
    card = run(reopened.find_notebook_entry("s", "q", turn_id="t"))
    assert [row["attempt_id"] for row in rows] == ["late", "z-legacy", "a-current"]
    assert card["user_answer"] == rows[-1]["user_answer"] == "4"
    assert card["result"] == "correct"
