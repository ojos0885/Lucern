from __future__ import annotations

from pathlib import Path


def test_reading_and_session_stores_are_scoped_per_user(as_user) -> None:
    from deeptutor.reading.store import ReadingStore
    from deeptutor.services.session import get_sqlite_session_store, get_turn_runtime_manager

    with as_user("u_victim"):
        victim_reading_root = ReadingStore().root
        victim_session_db = get_sqlite_session_store().db_path
        victim_runtime_store_db = get_turn_runtime_manager().store.db_path

    with as_user("u_attacker"):
        attacker_reading_root = ReadingStore().root
        attacker_session_db = get_sqlite_session_store().db_path
        attacker_runtime_store_db = get_turn_runtime_manager().store.db_path

    assert victim_reading_root != attacker_reading_root
    assert victim_session_db != attacker_session_db
    assert victim_runtime_store_db != attacker_runtime_store_db
    assert "u_victim" in str(victim_reading_root)
    assert "u_attacker" in str(attacker_reading_root)
