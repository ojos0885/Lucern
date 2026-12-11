"""YouTube identities and collections survive retries, legacy links and independent accounts."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import sqlite3
from threading import Barrier

import pytest

from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.ingestion import url_material_id


VIDEO = "JGeTcRfKgBo"
BASE_URL = f"https://youtu.be/{VIDEO}"


def test_aliases_and_simultaneous_first_imports(tmp_path):
    variants = [BASE_URL, BASE_URL+"?t=1m4s", f"https://www.youtube.com/watch?v={VIDEO}&t=4",
                f"https://m.youtube.com/shorts/{VIDEO}", f"https://youtube.com/live/{VIDEO}",
                f"https://youtube.com/embed/{VIDEO}?start=11"]
    stable = url_material_id(BASE_URL)
    assert {url_material_id(url) for url in variants} == {stable}
    gate = Barrier(len(variants))
    def open_link(url):
        gate.wait()
        db = ReadingCatalogStore(tmp_path)
        material, collection, resumed = db.open_video_collection(VIDEO, url_material_id(url), "MIT")
        return material.material_id, collection.workspace_id, resumed, db.claim_queued_url(material.material_id)
    with ThreadPoolExecutor(max_workers=len(variants)) as pool:
        results = list(pool.map(open_link, variants))
    assert len({row[:2] for row in results}) == 1
    assert sum(not row[2] for row in results) == 1
    assert sum(row[3] for row in results) == 1


def test_v3_aliases_keep_ids_and_resume_last_studied_collection(tmp_path):
    db = ReadingCatalogStore(tmp_path)
    old_id = hashlib.sha256((BASE_URL+"?t=64").encode()).hexdigest()[:16]
    db.upsert_material(material_id=old_id, content_id=old_id, source_kind="youtube", source_url=BASE_URL+"?t=64",
                       filename="lecture.vtt", title="Original", render_mode="video", status="ready")
    first = db.create_workspace("教材复习", [old_id])
    stable = url_material_id(BASE_URL)
    db.upsert_material(material_id=stable, content_id=stable, source_kind="youtube", source_url=BASE_URL,
                       filename="lecture.vtt", title="Later", render_mode="video", status="ready")
    second = db.create_workspace("随堂笔记", [stable])
    db.attach_session(first.workspace_id, "saved-lesson", active_material_id=old_id)
    # Recreate the on-disk v3 schema, including pre-existing references and timestamped material ids.
    with sqlite3.connect(db.db_path) as con:
        con.execute("DROP INDEX idx_reading_youtube_id")
        con.execute("DROP INDEX idx_reading_tab_material")
        con.execute("ALTER TABLE reading_materials DROP COLUMN youtube_id")
        con.execute("ALTER TABLE reading_workspace_materials DROP COLUMN last_studied_at")
        con.execute("UPDATE reading_schema SET version=3")
    db = ReadingCatalogStore(tmp_path)
    assert db.get_workspace(first.workspace_id).tabs[0].material.material_id == old_id
    assert db.get_workspace(second.workspace_id).tabs[0].material.material_id == stable
    db.note_video_visit(first.workspace_id, old_id)
    material, group, resumed = db.open_video_collection(VIDEO, stable, "MIT")
    assert (group.workspace_id, material.material_id, resumed) == (first.workspace_id, old_id, True)
    assert db.list_sessions(group.workspace_id)[0].session_id == "saved-lesson"
    separate = db.open_video_collection(VIDEO, stable, "另建", new_collection=True)[1]
    assert separate.workspace_id not in {first.workspace_id, second.workspace_id}
    assert len(db.list_workspaces()) == 3 and len(db.list_materials()) == 2
    permitted, group, resumed = db.open_video_collection(VIDEO, stable, "", allowed_ids={stable})
    assert permitted.material_id == stable and group.workspace_id == second.workspace_id and resumed
    with pytest.raises(PermissionError):
        db.open_video_collection(VIDEO, stable, "", allowed_ids=set())
    other = ReadingCatalogStore(tmp_path/"unrelated-owner")
    assert not other.open_video_collection(VIDEO, stable, "MIT")[2]


@pytest.mark.parametrize("missing_time_column", [False, True])
def test_migration_recovers_catalog_with_v4_fields_and_v3_marker(tmp_path, missing_time_column):
    store = ReadingCatalogStore(tmp_path)
    material, group, _ = store.open_video_collection(VIDEO, url_material_id(BASE_URL), "MIT")
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("UPDATE reading_schema SET version=3")
        conn.execute("UPDATE reading_materials SET youtube_id=''")
        if missing_time_column:
            conn.execute("ALTER TABLE reading_workspace_materials DROP COLUMN last_studied_at")
        else:
            conn.execute("UPDATE reading_workspace_materials SET last_studied_at=12345")

    reopened = ReadingCatalogStore(tmp_path)
    assert reopened.get_workspace(group.workspace_id).tabs[0].material.material_id == material.material_id
    with sqlite3.connect(reopened.db_path) as conn:
        assert conn.execute("SELECT version FROM reading_schema").fetchone() == (4,)
        assert conn.execute("SELECT youtube_id FROM reading_materials").fetchone() == (VIDEO,)
        assert conn.execute("SELECT last_studied_at FROM reading_workspace_materials").fetchone() == (
            0 if missing_time_column else 12345,
        )


@pytest.mark.parametrize("shape", ["missing_columns", "unfilled_id", "unique_index", "implicit_unique", "table_unique"])
def test_partial_v4_upgrade_preserves_collection_and_resume_ids(tmp_path, shape):
    store = ReadingCatalogStore(tmp_path)
    material, group, _ = store.open_video_collection(VIDEO, url_material_id(BASE_URL), "MIT")
    store.attach_session(group.workspace_id, "prior-session", active_material_id=material.material_id)
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("UPDATE reading_workspace_materials SET last_studied_at=64")
        if shape == "missing_columns":
            conn.execute("DROP INDEX idx_reading_youtube_id")
            conn.execute("ALTER TABLE reading_materials DROP COLUMN youtube_id")
            conn.execute("ALTER TABLE reading_materials DROP COLUMN duration_seconds")
            conn.execute("ALTER TABLE reading_workspaces DROP COLUMN color")
        elif shape == "unfilled_id":
            conn.execute("UPDATE reading_materials SET youtube_id = ?", (str(),))
        elif shape == "unique_index":
            conn.execute("CREATE UNIQUE INDEX legacy_content_only ON reading_materials(content_id)")
            conn.execute("ALTER TABLE reading_materials ADD COLUMN future_note TEXT DEFAULT ''")
            conn.execute("UPDATE reading_materials SET future_note='retained'")
        else:
            # An inline UNIQUE has a SQLite-owned index and requires rebuilding the table.
            sql = conn.execute("SELECT sql FROM sqlite_schema WHERE name='reading_materials'").fetchone()[0]
            definition = sql.replace("reading_materials", "old_shape", 1)
            if shape == "table_unique":
                position = definition.rindex(")")
                definition = definition[:position] + ", UNIQUE(content_id)" + definition[position:]
            else:
                definition = definition.replace("content_id TEXT NOT NULL", "content_id TEXT NOT NULL UNIQUE", 1)
            conn.execute(definition)
            conn.execute("INSERT INTO old_shape SELECT * FROM reading_materials")
            conn.execute("DROP TABLE reading_materials")
            conn.execute("ALTER TABLE old_shape RENAME TO reading_materials")

    barrier = Barrier(6)

    def reopen(_):
        barrier.wait()
        current = ReadingCatalogStore(tmp_path)
        with sqlite3.connect(current.db_path) as conn:
            assert conn.execute("SELECT last_studied_at FROM reading_workspace_materials").fetchone() == (64,)
        barrier.wait(timeout=15)
        item, collection, reused = current.open_video_collection(VIDEO, url_material_id(BASE_URL), "MIT")
        return item.material_id, collection.workspace_id, reused

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(reopen, range(6))) == [(material.material_id, group.workspace_id, True)] * 6
    assert store.list_sessions(group.workspace_id)[0].session_id == "prior-session"
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT version FROM reading_schema").fetchone() == (4,)
        assert conn.execute("SELECT youtube_id FROM reading_materials").fetchone() == (VIDEO,)
        assert conn.execute("SELECT last_studied_at FROM reading_workspace_materials").fetchone()[0] > 64
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        if shape == "unique_index":
            assert conn.execute("SELECT future_note FROM reading_materials").fetchone() == ("retained",)


def test_failed_catalog_migration_keeps_original_tables_and_marker(tmp_path):
    from deeptutor.reading.models import ReadingError

    original = ReadingCatalogStore(tmp_path)
    material, group, _ = original.open_video_collection(VIDEO, url_material_id(BASE_URL), "MIT")
    with sqlite3.connect(original.db_path) as conn:
        conn.execute("UPDATE reading_schema SET version = 3")
        conn.execute("ALTER TABLE reading_workspaces DROP COLUMN color")
        conn.execute("UPDATE reading_workspaces SET active_material_id = 'missing'")
        conn.execute("CREATE UNIQUE INDEX older_unique ON reading_materials(content_id)")
    with pytest.raises(ReadingError, match="invalid material references"):
        ReadingCatalogStore(tmp_path)
    with sqlite3.connect(original.db_path) as conn:
        assert conn.execute("SELECT version FROM reading_schema").fetchone() == (3,)
        assert "color" not in {row[1] for row in conn.execute("PRAGMA table_info(reading_workspaces)")}
        assert "older_unique" in {row[1] for row in conn.execute("PRAGMA index_list(reading_materials)")}
        conn.execute("UPDATE reading_workspaces SET active_material_id = ?", (material.material_id,))
    reopened = ReadingCatalogStore(tmp_path)
    assert reopened.get_workspace(group.workspace_id).active_material_id == material.material_id
