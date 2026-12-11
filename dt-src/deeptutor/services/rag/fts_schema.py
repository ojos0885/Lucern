"""Publish the workspace FTS database and migrate historical source and learner rows."""

from __future__ import annotations

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile

from deeptutor.services.rag.fts_chunks import CHUNK_SCHEMA
from deeptutor.services.rag.fts_tokens import encode_fts_tokens

FTS_DB_FILENAME = "doc_fts.sqlite3"
LEGACY_FTS_FILENAME = "reading_fts.sqlite3"


def database_path(path: Path, *, read_only: bool = False) -> Path:
    if path.name not in {FTS_DB_FILENAME, LEGACY_FTS_FILENAME}:
        return path
    canonical = path.with_name(FTS_DB_FILENAME)
    legacy = path.with_name(LEGACY_FTS_FILENAME)
    if canonical.exists() or not legacy.exists():
        return canonical
    if read_only:
        return legacy
    # SQLite's backup API includes committed WAL pages and never opens the old DB for writes.
    # Publish a complete copy without replacing an index initialized by another process.
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".doc-fts-", suffix=".sqlite3")
    os.close(fd)
    staging = Path(name)
    try:
        with (
            closing(sqlite3.connect(legacy.resolve().as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(staging)) as dest,
        ):
            src.backup(dest)
            dest.row_factory = sqlite3.Row
            initialize(dest)
        try:
            os.link(staging, canonical)
        except FileExistsError:
            pass
    finally:
        staging.unlink(missing_ok=True)
    return canonical


def initialize(con: sqlite3.Connection) -> None:
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='doc_fts_format_v4'").fetchone():
        return
    with con:
        con.executescript(
            """BEGIN IMMEDIATE;
            CREATE TABLE IF NOT EXISTS fts_indexed_materials(material_id TEXT PRIMARY KEY,title TEXT NOT NULL DEFAULT '',
              revision TEXT NOT NULL DEFAULT '',unit_count INTEGER NOT NULL DEFAULT 0,indexed_at INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS reading_annotations_meta(entry_id TEXT PRIMARY KEY, material_id TEXT NOT NULL DEFAULT '',
              locator INTEGER NOT NULL DEFAULT 0, source_kind TEXT NOT NULL DEFAULT 'annotation',quote TEXT NOT NULL DEFAULT '',
              text TEXT NOT NULL DEFAULT '',updated_at INTEGER NOT NULL);
            CREATE VIRTUAL TABLE IF NOT EXISTS doc_units_fts USING fts5(material_id UNINDEXED,material_title UNINDEXED,
              locator UNINDEXED,body UNINDEXED,search_tokens,tokenize="unicode61 remove_diacritics 0 tokenchars '_'");
            CREATE VIRTUAL TABLE IF NOT EXISTS doc_units_vocab USING fts5vocab(doc_units_fts,'row');
            CREATE VIRTUAL TABLE IF NOT EXISTS annotations_fts USING fts5(entry_id UNINDEXED,material_id UNINDEXED,
              locator UNINDEXED,source_kind UNINDEXED,body UNINDEXED,search_tokens,tokenize="unicode61 remove_diacritics 0 tokenchars '_'");
            """
            + CHUNK_SCHEMA
        )
        # Another writer may have completed migration while this connection was waiting.
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='doc_fts_format_v4'").fetchone():
            return
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='reading_units_fts'").fetchone():
            rows = con.execute(
                "SELECT material_id,material_title,locator,body FROM reading_units_fts"
            )
            con.executemany(
                "INSERT INTO doc_units_fts VALUES(?,?,?,?,?)",
                (
                    (doc, title, page, body, " ".join(encode_fts_tokens(f"{title}\n{body}")))
                    for doc, title, page, body in rows
                ),
            )
            con.execute("DROP TABLE IF EXISTS reading_units_vocab")
            con.execute("DROP TABLE reading_units_fts")
        if con.execute(
            "SELECT 1 FROM sqlite_master WHERE name='reading_annotations_fts'"
        ).fetchone():
            con.execute("""INSERT OR IGNORE INTO reading_annotations_meta(entry_id,material_id,locator,source_kind,quote,text,updated_at)
                SELECT entry_id,material_id,locator,source_kind,'',body,0 FROM reading_annotations_fts
                WHERE entry_id IS NOT NULL AND body IS NOT NULL""")
        rows = con.execute(
            "SELECT entry_id,material_id,locator,source_kind,quote,text FROM reading_annotations_meta"
        )
        for entry, doc, page, kind, quote, text in rows:
            body = f"{quote}\n{text}".strip()
            if body:
                con.execute(
                    "INSERT INTO annotations_fts VALUES(?,?,?,?,?,?)",
                    (entry, doc, page, kind, body, " ".join(encode_fts_tokens(body))),
                )
        con.execute("DROP TABLE IF EXISTS reading_annotations_fts")
        con.execute("CREATE TABLE doc_fts_format_v4(version INTEGER PRIMARY KEY)")
