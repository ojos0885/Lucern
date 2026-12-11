from contextlib import closing, contextmanager
import json
import sqlite3

import pytest

from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def usage(tokens):
    return {
        "prompt_tokens": tokens - 2,
        "completion_tokens": 2,
        "total_tokens": tokens,
        "total_calls": 1,
    }


def seed(store, *, legacy_size=0, event_count=0):
    with store._connect() as conn:
        conn.execute(
            "INSERT INTO sessions (id,title,created_at,updated_at) VALUES ('s','s',100,100)"
        )
        legacy = json.dumps([{"type": "delta", "content": "x" * legacy_size}])
        conn.execute(
            "INSERT INTO messages (id,session_id,role,created_at,events_json,metadata_json) VALUES (1,'s','assistant',100,?,'{}')",
            (legacy,),
        )
        conn.execute(
            "INSERT INTO turns (id,session_id,status,created_at,updated_at,assistant_message_id) VALUES ('t','s','completed',100,100,1)"
        )
        conn.executemany(
            "INSERT INTO turn_events (turn_id,seq,type,metadata_json,created_at,timestamp) VALUES ('t',?,'delta',?,100,100)",
            [(i, json.dumps({"model": "synthetic"})) for i in range(event_count)],
        )
        conn.execute(
            "INSERT INTO turn_events (turn_id,seq,type,metadata_json,created_at,timestamp) VALUES ('t',?,'done',?,100,100)",
            (event_count, json.dumps({"usage_summary": usage(7)})),
        )


@pytest.mark.asyncio
async def test_large_legacy_history_without_external_sort_files(tmp_path):
    store = SQLiteSessionStore(tmp_path / "history.sqlite3")
    seed(store, legacy_size=2 * 1024 * 1024, event_count=250)
    original = store._connect

    @contextmanager
    def file_sort_connection():
        with original() as conn:
            conn.execute("PRAGMA temp_store=FILE")
            yield conn

    store._connect = file_sort_connection
    # Only this isolated test process changes SQLite's temporary directory.
    # Retain and restore the original setting even if the query fails.
    temp = tmp_path / "unavailable-sort"
    temp.mkdir()
    with closing(sqlite3.connect(tmp_path / "temp-control.sqlite3")) as control:
        prior = control.execute("PRAGMA temp_store_directory").fetchone()
        control.execute("PRAGMA temp_store_directory = '" + str(temp).replace("'", "''") + "'")
        temp.rmdir()
        try:
            records = await store.usage_records(0, 200)
            assert len(records) == 1
            assert records[0]["summaries"][0]["total_tokens"] == 7
            assert records[0]["turn_id"] == "t"
        finally:
            previous = prior[0] if prior else ""
            control.execute("PRAGMA temp_store_directory = '" + previous.replace("'", "''") + "'")


@pytest.mark.asyncio
async def test_history_boundaries_order_legacy_and_canonical_priority(tmp_path):
    store = SQLiteSessionStore(tmp_path / "history.sqlite3")
    seed(store)
    legacy = json.dumps([{"type": "done", "metadata": {"usage_summary": usage(22)}}])
    with store._connect() as conn:
        conn.execute("UPDATE messages SET events_json=? WHERE id=1", (legacy,))
        conn.execute(
            "INSERT INTO sessions (id,title,created_at,updated_at) VALUES ('imported_x','s',100,100)"
        )
        conn.executemany(
            "INSERT INTO messages (id,session_id,role,created_at,events_json,metadata_json) VALUES (?,?,'assistant',?,?,'{}')",
            [
                (2, "s", 90, legacy),
                (3, "s", 100, legacy),
                (4, "s", 200, legacy),
                (5, "imported_x", 100, legacy),
            ],
        )
    records = await store.usage_records(90, 200)
    assert [r["created_at"] for r in records] == [90, 100, 100]
    assert [r["summaries"][0]["total_tokens"] for r in records] == [22, 7, 22]
    assert [r["turn_id"] for r in records] == [None, "t", None]
    assert all(r["session_id"] == "s" for r in records)


@pytest.mark.asyncio
async def test_history_multi_query_read_is_one_snapshot(tmp_path):
    store = SQLiteSessionStore(tmp_path / "history.sqlite3")
    seed(store)
    original = store._connect
    updates = []
    errors = []

    def concurrent_update(sql):
        if "SELECT type, metadata_json FROM turn_events" not in sql or updates:
            return
        try:
            with closing(sqlite3.connect(store.db_path)) as writer, writer:
                writer.execute(
                    "UPDATE turn_events SET metadata_json=? WHERE type='done'",
                    (json.dumps({"usage_summary": usage(999)}),),
                )
            updates.append(True)
        except Exception as exc:
            errors.append(type(exc).__name__)

    @contextmanager
    def with_writer():
        with original() as conn:
            conn.set_trace_callback(concurrent_update)
            yield conn

    store._connect = with_writer
    first = await store.usage_records(0, 200)
    assert updates == [True] and errors == []
    assert first[0]["summaries"][0]["total_tokens"] == 7
    second = await store.usage_records(0, 200)
    assert second[0]["summaries"][0]["total_tokens"] == 999
