"""Zero-trust tests for Contract 1: store_registry.py 2/3-col fix & sqlite_preflight SUPPORTED_STORE_VERSIONS."""

from __future__ import annotations

import time

import pytest

from deeptutor.services.diagnostics.sqlite_preflight import (
    SUPPORTED_STORE_VERSIONS,
    run_sqlite_preflight,
)
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.storage.store_registry import (
    SQLiteStoreRegistry,
    record_store_version,
)
from deeptutor.services.wiki.schema import ensure_wiki_schema


def test_supported_store_versions_contains_all_v1_1_features() -> None:
    expected = {
        "personal_wiki": 1,
        "reading_orbit": 1,
        "mistake_triage_v1": 1,
        "bilingual_overlay_cache": 1,
    }
    for feature, version in expected.items():
        assert feature in SUPPORTED_STORE_VERSIONS
        assert SUPPORTED_STORE_VERSIONS[feature] >= version


def test_record_store_version_and_wiki_schema_on_2_col_chat_history_db(tmp_path) -> None:
    db_path = tmp_path / "chat_history.db"
    with open_sqlite(db_path) as conn:
        conn.execute(
            "CREATE TABLE lucern_store_versions (feature TEXT PRIMARY KEY, version INTEGER NOT NULL)"
        )
        conn.execute(
            "INSERT INTO lucern_store_versions (feature, version) VALUES (?, ?)",
            ("paper_audit", 2),
        )

    # Now upgrade via ensure_wiki_schema + record_store_version + SQLiteStoreRegistry.initialize
    with open_sqlite(db_path) as conn:
        ensure_wiki_schema(conn)
        record_store_version(conn, "reading_orbit", 1)
        record_store_version(conn, "personal_wiki", 1)

    SQLiteStoreRegistry.reset_all(runtime_home=False)
    SQLiteStoreRegistry.initialize(
        db_path,
        "mistake_triage_v1",
        1,
        lambda: None,
    )

    with open_sqlite(db_path) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(lucern_store_versions)").fetchall()]
        assert cols == ["feature", "version"]
        rows = dict(
            conn.execute("SELECT feature, version FROM lucern_store_versions").fetchall()
        )
        assert rows["paper_audit"] == 2
        assert rows["personal_wiki"] == 1
        assert rows["reading_orbit"] == 1
        assert rows["mistake_triage_v1"] == 1


def test_record_store_version_and_registry_on_legacy_3_col_chat_history_db(tmp_path) -> None:
    """Reproduces and guards against the legacy 3-col lucern_store_versions trap."""
    db_path = tmp_path / "chat_history.db"
    initial_ts = 1700000000.0
    with open_sqlite(db_path) as conn:
        conn.execute(
            """CREATE TABLE lucern_store_versions (
                   feature TEXT PRIMARY KEY,
                   version INTEGER NOT NULL,
                   updated_at REAL NOT NULL
               )"""
        )
        conn.execute(
            "INSERT INTO lucern_store_versions (feature, version, updated_at) VALUES (?, ?, ?)",
            ("stem_atlas_cognition", 1, initial_ts),
        )

    with open_sqlite(db_path) as conn:
        # Must NOT raise sqlite3.OperationalError: table lucern_store_versions has 3 columns but 2 values were supplied
        ensure_wiki_schema(conn)
        record_store_version(conn, "reading_orbit", 1)
        record_store_version(conn, "bilingual_overlay_cache", 1)
        # Re-recording must upsert cleanly and refresh updated_at
        record_store_version(conn, "personal_wiki", 1)

    SQLiteStoreRegistry.reset_all(runtime_home=False)
    SQLiteStoreRegistry.initialize(
        db_path,
        "mistake_triage_v1",
        1,
        lambda: None,
    )

    with open_sqlite(db_path) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(lucern_store_versions)").fetchall()]
        assert cols == ["feature", "version", "updated_at"]
        rows = {
            r[0]: (r[1], r[2])
            for r in conn.execute(
                "SELECT feature, version, updated_at FROM lucern_store_versions"
            ).fetchall()
        }
        assert rows["stem_atlas_cognition"] == (1, initial_ts)
        for feat in ("personal_wiki", "reading_orbit", "bilingual_overlay_cache", "mistake_triage_v1"):
            assert feat in rows
            assert rows[feat][0] == 1
            assert isinstance(rows[feat][1], float)
            assert rows[feat][1] > initial_ts


def test_sqlite_preflight_accepts_all_4_new_store_versions(tmp_path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "chat_history.db"
    with open_sqlite(db_path) as conn:
        conn.execute(
            """CREATE TABLE lucern_store_versions (
                   feature TEXT PRIMARY KEY,
                   version INTEGER NOT NULL,
                   updated_at REAL NOT NULL
               )"""
        )
        now = time.time()
        for feat in (
            "personal_wiki",
            "reading_orbit",
            "mistake_triage_v1",
            "bilingual_overlay_cache",
        ):
            conn.execute(
                "INSERT INTO lucern_store_versions (feature, version, updated_at) VALUES (?, ?, ?)",
                (feat, 1, now),
            )
        ensure_wiki_schema(conn)

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_dir))
    SQLiteStoreRegistry.reset_all(runtime_home=True)

    summary = run_sqlite_preflight(tmp_path)
    assert summary["checked_dbs"] >= 1
    assert summary["safe_mode_required"] is False
    assert summary["newer_schemas"] == []
    assert summary["incidents"] == []
