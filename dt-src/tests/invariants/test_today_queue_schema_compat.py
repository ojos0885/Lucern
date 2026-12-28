"""Review queries must also be valid in a freshly created or pre-migration database."""

from __future__ import annotations

import sqlite3

import pytest

from deeptutor.services.practice.closed_loop_engine.pedagogy import ensure_closed_loop_tables
from deeptutor.services.practice.learner_model import exclude_paper_fsrs_entry_sql


def test_new_staged_table_includes_review_fields_before_follow_up_migrations() -> None:
    class InspectCreation(sqlite3.Connection):
        observed = False

        def executescript(self, sql_script: str, /) -> sqlite3.Cursor:
            cursor = super().executescript(sql_script)
            if "CREATE TABLE IF NOT EXISTS practice_staged_cards" in sql_script:
                self.observed = True
                names = {row[1] for row in self.execute("PRAGMA table_info(practice_staged_cards)")}
                assert {"source_kind", "committed_entry_id"} <= names
            if "CREATE TABLE IF NOT EXISTS practice_transfer_challenges" in sql_script:
                defaults = {
                    row[1]: row[4]
                    for row in self.execute("PRAGMA table_info(practice_transfer_challenges)")
                    if row[3]
                }
                assert (
                    defaults.items()
                    >= {
                        "question_mode": "'choice'",
                        "expected_answer": "''",
                        "key_concepts_json": "'[]'",
                        "prompt_hint": "''",
                    }.items()
                )
            return cursor

    db = InspectCreation(":memory:")
    try:
        ensure_closed_loop_tables(db)
        assert db.observed
    finally:
        db.close()


@pytest.mark.parametrize("state", ["absent", "initial", "no_link", "current"])
def test_paper_filter_respects_available_columns_without_writing_to_database(state: str) -> None:
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(
            """
            CREATE TABLE notebook_entries(id INTEGER, question TEXT, knowledge_point_id TEXT,
                                          origin_ref TEXT, suppress_fsrs INTEGER);
            INSERT INTO notebook_entries VALUES
              (1, 'Solve the limit', 'u_calc', '', 0),
              (2, 'Paper notes', 'paper:example', '', 0),
              (3, 'Digest', '', 'paper_closed_loop', 0),
              (4, 'Suppressed', '', '', 1),
              (5, 'Another card', 'math', '', 0);
            """
        )
        if state == "initial":
            db.execute("CREATE TABLE practice_staged_cards(committed_entry_id INTEGER)")
        elif state == "no_link":
            db.execute("CREATE TABLE practice_staged_cards(source_kind TEXT)")
        elif state == "current":
            db.execute(
                "CREATE TABLE practice_staged_cards(committed_entry_id INTEGER, source_kind TEXT)"
            )
            db.execute("INSERT INTO practice_staged_cards VALUES (1, 'reading'), (5, 'paper')")
        db.execute("PRAGMA query_only = ON")
        sql = exclude_paper_fsrs_entry_sql(db, alias="entry")
        ids = [
            row[0]
            for row in db.execute(f"SELECT id FROM notebook_entries entry WHERE {sql} ORDER BY id")
        ]
        assert ids == ([1] if state == "current" else [1, 5])
    finally:
        db.close()
