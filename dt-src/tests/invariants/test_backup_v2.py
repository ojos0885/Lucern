import argparse
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import pytest

from deeptutor.reading.fts_index import ReadingFtsIndex
from deeptutor.services.backup import engine
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry, read_database


def test_live_wal_and_private_files_round_trip(tmp_path):
    home = tmp_path / "actual home"
    live = home / "data"
    book = live / "user/workspace/notebook/notes.json"
    book.parent.mkdir(parents=True)
    book.write_text('{"body":"first state"}')
    db = live / "user/chat_history.db"
    with sqlite3.connect(db) as current:
        current.execute("PRAGMA journal_mode=WAL")
        current.execute("CREATE TABLE answers(id INTEGER PRIMARY KEY, answer TEXT)")
        current.execute("INSERT INTO answers VALUES (1,'original')")
        current.commit()
        snapshot = home / "snapshot"
        snapshot.mkdir()
        engine.freeze_snapshot(live, snapshot, "full", lambda: None)
        current.execute("UPDATE answers SET answer='later'")
        current.commit()
    book.write_text('{"body":"later"}')
    assert (
        engine.cmd_export(
            SimpleNamespace(
                home=str(home), snapshot=str(snapshot), out=None, profile="full", no_secrets=True
            )
        )
        == 0
    )
    archive = next((home / "backups").glob("*.zip"))
    assert engine.cmd_verify(SimpleNamespace(home=str(home), zip=str(archive))) == 0
    with ZipFile(archive) as package:
        desc = json.loads(package.read("manifest.json"))
        assert desc["tool"] == "lucern-backup-v2" and desc["profile"] == "full"
        assert "user/chat_history.db" in desc["db_schema_versions"]
        assert (
            json.loads(package.read("data/user/workspace/notebook/notes.json"))["body"]
            == "first state"
        )
    dest = home / ("data.restore-stage-" + str(uuid4()))
    assert (
        engine.cmd_prepare_restore(
            SimpleNamespace(home=str(home), zip=str(archive), stage=str(dest))
        )
        == 0
    )
    with read_database(dest / "user/chat_history.db", offline=True) as restored:
        assert restored.execute("select answer from answers").fetchone() == ("original",)
    assert json.loads(book.read_text())["body"] == "later"
    with read_database(db) as current:
        assert current.execute("select answer from answers").fetchone() == ("later",)


def test_schema_migration_conflict_rolls_back_and_preserves_original(tmp_path):
    old, new = tmp_path / "old.db", tmp_path / "new.db"

    def schema(p):
        with sqlite3.connect(p) as db:
            db.execute("CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, body TEXT)")

    for p in (old, new):
        schema(p)
    with sqlite3.connect(old) as db:
        db.executemany("INSERT INTO items VALUES (?,?)", [(1, "one"), (2, "two")])
    with sqlite3.connect(new) as db:
        db.execute("INSERT INTO items VALUES (2,'other')")
    with pytest.raises(ValueError, match="Conflicting"):
        SQLiteStoreRegistry.initialize(
            new, "moved", 1, lambda: schema(new), legacy=old, tables=("items",)
        )
    with read_database(new) as db:
        assert db.execute("SELECT * FROM items").fetchall() == [(2, "other")]
    with sqlite3.connect(new) as db:
        db.execute("DELETE FROM items")
    SQLiteStoreRegistry.initialize(
        new, "moved", 1, lambda: schema(new), legacy=old, tables=("items",)
    )
    SQLiteStoreRegistry.reset_all()
    SQLiteStoreRegistry.initialize(
        new, "moved", 1, lambda: pytest.fail("schema ran twice"), legacy=old, tables=("items",)
    )
    with read_database(new) as db:
        assert db.execute("SELECT * FROM items ORDER BY id").fetchall() == [(1, "one"), (2, "two")]


def test_annotation_reconstruction_preserves_distinct_source_kinds(tmp_path):
    fts = ReadingFtsIndex(db_path=tmp_path / "reading_fts.sqlite3")
    fts.upsert_annotation_entry(entry_id="ann:old", material_id="m", locator=2, text="old note")
    fts.upsert_annotation_entry(
        entry_id="ink:independent",
        material_id="m",
        locator=2,
        text="handwriting",
        source_kind="handwritten_derivation",
    )
    store = SimpleNamespace(
        root=tmp_path,
        list_materials=lambda: [SimpleNamespace(material_id="m")],
        annotations=lambda _: [
            SimpleNamespace(annotation_id="new", note="algebra", quote="q", locator=3)
        ],
    )
    assert fts.sync_annotations_from_reading_store(store) == 1
    assert fts.sync_annotations_from_reading_store(store) == 1
    with read_database(fts.db_path) as db:
        for table in ("annotations_fts", "reading_annotations_meta"):
            assert db.execute(f"SELECT entry_id FROM {table} ORDER BY entry_id").fetchall() == [
                ("ann:new",),
                ("ink:independent",),
            ]
