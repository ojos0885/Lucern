"""Versioned document IR. Collections contain references to one owner-local content object."""

from __future__ import annotations

from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, fields
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import threading
import uuid

from deeptutor.reading.material_lock import material_lock
from deeptutor.services.storage.sqlite_conn import connect_sqlite

from .models import IRBlock, outline_nodes, page_chunks

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents(doc_id TEXT PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE,
    size INTEGER NOT NULL, filename TEXT NOT NULL, external_path TEXT, active_rev INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS doc_aliases(alias TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES documents);
CREATE TABLE IF NOT EXISTS collection_documents(collection_kind TEXT NOT NULL, collection_id TEXT NOT NULL,
    doc_id TEXT NOT NULL REFERENCES documents, PRIMARY KEY(collection_kind,collection_id,doc_id));
CREATE TABLE IF NOT EXISTS ir_source_meta(doc_id TEXT PRIMARY KEY REFERENCES documents, metadata_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ir_assets(doc_id TEXT NOT NULL REFERENCES documents, locator INTEGER NOT NULL,
    name TEXT NOT NULL, mime TEXT NOT NULL, blob_sha256 TEXT NOT NULL, PRIMARY KEY(doc_id,locator,name));
CREATE TABLE IF NOT EXISTS ir_revisions(doc_id TEXT NOT NULL REFERENCES documents, rev INTEGER NOT NULL, parent_rev INTEGER,
    PRIMARY KEY(doc_id,rev));
CREATE TABLE IF NOT EXISTS ir_extent(doc_id TEXT NOT NULL,rev INTEGER NOT NULL,page_count INTEGER NOT NULL,
    PRIMARY KEY(doc_id,rev));
CREATE TABLE IF NOT EXISTS ir_units(doc_id TEXT NOT NULL, rev INTEGER NOT NULL, locator INTEGER NOT NULL,
    native_safe_text TEXT NOT NULL, canonical_text TEXT NOT NULL, canonical_sha256 TEXT NOT NULL,
    PRIMARY KEY(doc_id,rev,locator));
CREATE INDEX IF NOT EXISTS ir_unit_latest ON ir_units(doc_id,locator,rev DESC);
CREATE TABLE IF NOT EXISTS ir_chunks(doc_id TEXT NOT NULL, rev INTEGER NOT NULL, locator INTEGER NOT NULL,
    chunk_id TEXT NOT NULL, text TEXT NOT NULL, PRIMARY KEY(doc_id,rev,chunk_id));
CREATE INDEX IF NOT EXISTS ir_chunks_page ON ir_chunks(doc_id,rev,locator);
CREATE TABLE IF NOT EXISTS ir_block_frames(doc_id TEXT NOT NULL,rev INTEGER NOT NULL,locator INTEGER NOT NULL,
  byte_offset INTEGER NOT NULL, byte_length INTEGER NOT NULL, PRIMARY KEY(doc_id,rev,locator));
CREATE TABLE IF NOT EXISTS ir_outline(doc_id TEXT NOT NULL,rev INTEGER NOT NULL,node_id TEXT NOT NULL,parent_id TEXT,
    start_page INTEGER NOT NULL,end_page INTEGER NOT NULL,title TEXT NOT NULL,PRIMARY KEY(doc_id,rev,node_id));
CREATE TABLE IF NOT EXISTS pending_page_indexes(doc_id TEXT NOT NULL REFERENCES documents,locator INTEGER NOT NULL,
    PRIMARY KEY(doc_id,locator));
CREATE TABLE IF NOT EXISTS ir_outline_summaries(doc_id TEXT NOT NULL, rev INTEGER NOT NULL, node_id TEXT NOT NULL,
    summary TEXT NOT NULL,PRIMARY KEY(doc_id,rev,node_id));
"""


_READ_CONN_POOL: ContextVar[dict[tuple[Path, int], sqlite3.Connection] | None] = ContextVar(
    "doc_hub_read_conn_pool", default=None
)


_IMAGE_PLACEHOLDER_RE = re.compile(r"\[图片\s*\d+(?::[^\]]*)?\]")


def compute_searchable_text_ratio(units) -> float:
    items = tuple(units)
    if not items:
        return 0.0
    non_empty = sum(1 for u in items if _IMAGE_PLACEHOLDER_RE.sub("", str(u or "")).strip())
    return round(non_empty / len(items), 4)


def can_access_document(doc_id, allowed_doc_ids, *, aliases=()):
    return (
        allowed_doc_ids is None
        or doc_id in allowed_doc_ids
        or any(a in allowed_doc_ids for a in aliases)
    )


class DocumentHub:
    def __init__(self, owner_root: Path):
        self.root = Path(owner_root).resolve() / "doc_hub"
        self.db_path = self.root / "doc_catalog.sqlite3"
        self.reading_dir = self.root.parent / "reading"

    @contextmanager
    def read_session(self):
        """Reuse one read-only SQLite connection per thread across a single retrieval."""
        existing = _READ_CONN_POOL.get()
        if existing is not None:
            yield self
            return
        pool: dict[tuple[Path, int], sqlite3.Connection] = {}
        token = _READ_CONN_POOL.set(pool)
        try:
            yield self
        finally:
            _READ_CONN_POOL.reset(token)
            for conn in pool.values():
                try:
                    conn.close()
                except Exception:
                    pass

    @contextmanager
    def connect(self, *, read_only=False):
        if read_only:
            pool = _READ_CONN_POOL.get()
            if pool is not None:
                key = (self.db_path, threading.get_ident())
                conn = pool.get(key)
                if conn is None:
                    conn = connect_sqlite(
                        self.db_path.as_uri() + "?mode=ro",
                        uri=True,
                        timeout=20.0,
                        row_factory=sqlite3.Row,
                    )
                    pool[key] = conn
                yield conn
                return
            conn = connect_sqlite(
                self.db_path.as_uri() + "?mode=ro", uri=True, timeout=20.0, row_factory=sqlite3.Row
            )
        else:
            self.root.mkdir(parents=True, exist_ok=True)
            conn = connect_sqlite(self.db_path, timeout=20.0, row_factory=sqlite3.Row)
        with closing(conn):
            if not read_only and conn.execute("PRAGMA user_version").fetchone()[0] == 0:
                conn.executescript("BEGIN IMMEDIATE;" + _SCHEMA + "PRAGMA user_version=2;COMMIT;")
            elif not read_only and conn.execute("PRAGMA user_version").fetchone()[0] == 1:
                conn.executescript("""BEGIN IMMEDIATE;
                    CREATE TABLE IF NOT EXISTS ir_extent(doc_id TEXT NOT NULL,rev INTEGER NOT NULL,
                        page_count INTEGER NOT NULL, PRIMARY KEY(doc_id,rev));
                    INSERT OR IGNORE INTO ir_extent SELECT doc_id,1,count(*) FROM ir_units WHERE rev=1 GROUP BY doc_id;
                    PRAGMA user_version=2; COMMIT;""")
            with conn:
                yield conn

    @classmethod
    def for_reading(cls, root: Path):
        from deeptutor.services.path_service import get_path_service

        paths = get_path_service()
        if root.resolve() == paths.get_workspace_feature_dir("reading").resolve():
            hub = cls(paths.get_user_root())
            hub.reading_dir = paths.get_workspace_feature_dir("reading")
            return hub
        return cls(root.parent if root.name == "reading" else root)

    @classmethod
    def for_kb(cls, kb_dir: Path):
        from deeptutor.services.path_service import get_path_service

        paths = get_path_service()
        parent = kb_dir.resolve().parent
        if parent == paths.get_knowledge_bases_root().resolve():
            hub = cls(paths.get_user_root())
            hub.reading_dir = paths.get_workspace_feature_dir("reading")
            return hub
        return cls(parent.parent if parent.name == "knowledge_bases" else parent)

    @staticmethod
    def _resolve(conn, identifier, allowed):
        row = conn.execute(
            "SELECT * FROM documents WHERE doc_id=COALESCE((SELECT doc_id FROM doc_aliases WHERE alias=?),?)",
            (identifier, identifier),
        ).fetchone()
        if row is None:
            raise KeyError(identifier)
        aliases = (
            ()
            if allowed is None
            else (
                r[0]
                for r in conn.execute(
                    "SELECT alias FROM doc_aliases WHERE doc_id=?", (row["doc_id"],)
                )
            )
        )
        if not can_access_document(row["doc_id"], allowed, aliases=aliases):
            raise PermissionError("Document is outside the current grants")
        return row

    @staticmethod
    def _alias(conn, alias, doc):
        if not alias or alias == doc:
            return
        if conn.execute("SELECT 1 FROM documents WHERE doc_id=?", (alias,)).fetchone():
            raise ValueError("Document alias conflicts with an existing identifier")
        conn.execute("INSERT OR IGNORE INTO doc_aliases VALUES (?,?)", (alias, doc))
        if (
            conn.execute("SELECT doc_id FROM doc_aliases WHERE alias=?", (alias,)).fetchone()[0]
            != doc
        ):
            raise ValueError("Document alias is already assigned")

    def active_revision(self, identifier, *, allowed_doc_ids=None):
        with self.connect(read_only=True) as conn:
            return int(self._resolve(conn, identifier, allowed_doc_ids)["active_rev"])

    def attach(self, identifier, collection_kind, collection_id, *, allowed_doc_ids=None):
        if collection_kind not in {"reading", "kb"} or not collection_id:
            raise ValueError("Invalid document collection")
        with self.connect() as conn:
            row = self._resolve(conn, identifier, allowed_doc_ids)
            conn.execute(
                "INSERT OR IGNORE INTO collection_documents VALUES (?,?,?)",
                (collection_kind, collection_id, row["doc_id"]),
            )
            return row["doc_id"]

    def _write_revision(self, conn, doc, rev, pages):
        import zstandard

        directory = self.root / "docs" / doc / f"rev-{rev}"
        directory.mkdir(parents=True, exist_ok=True)
        tmp = directory / ("." + uuid.uuid4().hex + ".part")
        try:
            with tmp.open("xb") as target:
                compressor = zstandard.ZstdCompressor(level=4)
                for locator, native, canonical, blocks in pages:
                    digest = sha256(canonical.encode()).hexdigest()
                    conn.execute(
                        "INSERT INTO ir_units VALUES (?,?,?,?,?,?)",
                        (doc, rev, locator, native, canonical, digest),
                    )
                    conn.executemany(
                        "INSERT INTO ir_chunks VALUES (?,?,?,?,?)",
                        (
                            (doc, rev, locator, id_, text)
                            for id_, text in page_chunks(doc, locator, canonical)
                        ),
                    )
                    position = target.tell()
                    with compressor.stream_writer(target, closefd=False) as encoded:
                        for block in blocks:
                            encoded.write(
                                (
                                    json.dumps(
                                        asdict(block), ensure_ascii=False, separators=(",", ":")
                                    )
                                    + "\n"
                                ).encode()
                            )
                    conn.execute(
                        "INSERT INTO ir_block_frames VALUES(?,?,?,?,?)",
                        (doc, rev, locator, position, target.tell() - position),
                    )
                target.flush()
                os.fsync(target.fileno())
            os.replace(tmp, directory / "blocks.jsonl.zst")
        finally:
            tmp.unlink(missing_ok=True)

    def store_blob(self, source, digest):
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("Invalid content digest")
        path = self.root / "blobs" / digest
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file():
            return path
        tmp = path.with_name("." + uuid.uuid4().hex + ".part")
        try:
            shutil.copyfile(source, tmp)
            import hashlib

            with tmp.open("rb") as verify:
                if hashlib.file_digest(verify, "sha256").hexdigest() != digest:
                    raise ValueError("Source changed while importing")
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
        return path

    def register(
        self,
        source: Path,
        *,
        filename=None,
        extraction=None,
        aliases=(),
        external=False,
        allowed_doc_ids=None,
        native_pages=None,
        extractor=None,
    ):
        source = Path(source)
        with source.open("rb") as stream:
            import hashlib

            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            size = os.fstat(stream.fileno()).st_size
        doc = digest[:16]
        if not can_access_document(doc, allowed_doc_ids, aliases=aliases):
            raise PermissionError("Document is outside the current grants")
        self.root.mkdir(parents=True, exist_ok=True)
        with material_lock(self.root, doc), self.connect() as conn:
            existing = conn.execute("SELECT * FROM documents WHERE doc_id=?", (doc,)).fetchone()
            if existing:
                if existing["sha256"] != digest:
                    raise ValueError("Document identifier collision")
                for alias in aliases:
                    self._alias(conn, alias, doc)
                return doc
            blob = source if external else self.store_blob(source, digest)
            if extraction is None:
                from tempfile import TemporaryDirectory

                from deeptutor.reading.extract import extract_material

                parse = extractor or extract_material
                if external:
                    extraction = parse(source)
                    with source.open("rb") as stream:
                        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                            raise ValueError("External source changed while importing")
                else:
                    # Format detection needs a suffix; parse the verified snapshot.
                    with TemporaryDirectory(dir=self.root) as stage:
                        snapshot = Path(stage) / source.name
                        os.link(blob, snapshot)
                        extraction = parse(snapshot)
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO documents VALUES(?,?,?,?,?,1)",
                (
                    doc,
                    digest,
                    size,
                    filename or source.name,
                    str(source.resolve()) if external else None,
                ),
            )
            metadata = {
                f.name: getattr(extraction, f.name)
                for f in fields(extraction)
                if f.name
                not in {
                    "units",
                    "media",
                    "outline",
                    "unit_refs",
                    "native_units",
                    "structured_blocks",
                }
            }
            metadata["locator_kind"] = extraction.locator_kind
            metadata["outline"] = [element.to_dict() for element in extraction.outline]
            metadata["unit_refs"] = [element.to_dict() for element in extraction.unit_refs]
            metadata["searchable_text_ratio"] = compute_searchable_text_ratio(extraction.units)
            conn.execute(
                "INSERT INTO ir_source_meta VALUES(?,?)",
                (doc, json.dumps(metadata, ensure_ascii=False)),
            )
            assets = self.root / "assets"
            for image in extraction.media:
                key = sha256(image.data).hexdigest()
                assets.mkdir(exist_ok=True)
                asset = assets / key
                if not asset.is_file():
                    tmp = assets / ("." + uuid.uuid4().hex + ".part")
                    try:
                        tmp.write_bytes(image.data)
                        os.replace(tmp, asset)
                    finally:
                        tmp.unlink(missing_ok=True)
                conn.execute(
                    "INSERT OR IGNORE INTO ir_assets VALUES(?,?,?,?,?)",
                    (doc, image.locator, image.name, image.mime_type, key),
                )
            conn.execute("INSERT INTO ir_revisions VALUES(?,1,NULL)", (doc,))
            conn.execute("INSERT INTO ir_extent VALUES(?,1,?)", (doc, len(extraction.units)))
            from collections import defaultdict

            page_blocks = defaultdict(list)
            for block in getattr(extraction, "structured_blocks", ()):
                page_blocks[block.locator].append(block)
            native_pages = native_pages or getattr(extraction, "native_units", None) or None
            if native_pages is not None and len(native_pages) != len(extraction.units):
                raise ValueError("Native and canonical page counts differ")
            self._write_revision(
                conn,
                doc,
                1,
                (
                    (
                        i,
                        native_pages[i - 1] if native_pages is not None else text,
                        text,
                        page_blocks.get(i) or [IRBlock(i, "text", text)],
                    )
                    for i, text in enumerate(extraction.units, 1)
                ),
            )
            conn.executemany(
                "INSERT INTO ir_outline VALUES(?,1,?,?,?,?,?)",
                ((doc, *node) for node in outline_nodes(extraction.outline, len(extraction.units))),
            )
            for alias in aliases:
                self._alias(conn, alias, doc)
            return doc

    @staticmethod
    def _page_count(conn, doc, rev):
        row = conn.execute(
            "SELECT page_count FROM ir_extent WHERE doc_id=? AND rev<=? ORDER BY rev DESC LIMIT 1",
            (doc, rev),
        ).fetchone()
        return row[0]

    def update_transcript(self, identifier, extraction, *, allowed_doc_ids=None):
        """Publish all changed transcript segments together and retain prior reading anchors."""
        with self.connect(read_only=True) as conn:
            doc = self._resolve(conn, identifier, allowed_doc_ids)["doc_id"]
        with material_lock(self.root, doc):
            with self.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                previous = self._resolve(conn, doc, allowed_doc_ids)["active_rev"]
                old_count = self._page_count(conn, doc, previous)
                rows = conn.execute(
                    """SELECT u.* FROM ir_units u WHERE u.doc_id=? AND u.locator<=?
                    AND u.rev=(SELECT max(v.rev) FROM ir_units v WHERE v.doc_id=u.doc_id AND v.locator=u.locator)
                    ORDER BY u.locator""",
                    (doc, old_count),
                )
                known = {row["locator"]: row for row in rows}
                units = extraction.units
                changes = []
                for locator in range(1, max(old_count, len(units)) + 1):
                    text = units[locator - 1] if locator <= len(units) else ""
                    prior = known.get(locator)
                    if (
                        prior is not None
                        and prior["canonical_text"] == text
                        and locator <= len(units)
                    ):
                        continue
                    native = (
                        (prior["native_safe_text"] if prior is not None else text)
                        if locator <= len(units)
                        else ""
                    )
                    changes.append((locator, native, text, [IRBlock(locator, "text", text)]))
                if changes:
                    rev = previous + 1
                    conn.execute("INSERT INTO ir_revisions VALUES(?,?,?)", (doc, rev, previous))
                    conn.execute("INSERT INTO ir_extent VALUES(?,?,?)", (doc, rev, len(units)))
                    self._write_revision(conn, doc, rev, changes)
                    conn.executemany(
                        "INSERT OR IGNORE INTO pending_page_indexes VALUES(?,?)",
                        ((doc, change[0]) for change in changes),
                    )
                    conn.execute("UPDATE documents SET active_rev=? WHERE doc_id=?", (rev, doc))
                    conn.executemany(
                        "INSERT INTO ir_outline VALUES(?,?,?,?,?,?,?)",
                        (
                            (doc, rev, *node)
                            for node in outline_nodes(extraction.outline, len(units))
                        ),
                    )
                metadata = json.loads(
                    conn.execute(
                        "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc,)
                    ).fetchone()[0]
                )
                metadata.update(
                    title=extraction.title,
                    unit=extraction.unit,
                    locator_kind=extraction.locator_kind,
                    outline=[item.to_dict() for item in extraction.outline],
                    unit_refs=[item.to_dict() for item in extraction.unit_refs],
                    searchable_text_ratio=compute_searchable_text_ratio(units),
                )
                conn.execute(
                    "UPDATE ir_source_meta SET metadata_json=? WHERE doc_id=?",
                    (json.dumps(metadata, ensure_ascii=False), doc),
                )
            self._refresh_pages_locked(doc)

    def revise_page(
        self, identifier, locator, canonical_text, *, allowed_doc_ids=None, expected_rev=None
    ):
        with self.connect(read_only=True) as conn:
            doc = self._resolve(conn, identifier, allowed_doc_ids)["doc_id"]
        with material_lock(self.root, doc):
            with self.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                previous = int(self._resolve(conn, doc, allowed_doc_ids)["active_rev"])
                if expected_rev is not None and expected_rev != previous:
                    raise ValueError("Document revision has advanced")
                if not 1 <= locator <= self._page_count(conn, doc, previous):
                    raise KeyError(locator)
                row = conn.execute(
                    """SELECT * FROM ir_units WHERE doc_id=? AND locator=? AND rev<=?
                       ORDER BY rev DESC LIMIT 1""",
                    (doc, locator, previous),
                ).fetchone()
                if row is None:
                    raise KeyError(locator)
                rev = previous
                if row["canonical_text"] != canonical_text:
                    rev += 1
                    conn.execute("INSERT INTO ir_revisions VALUES(?,?,?)", (doc, rev, previous))
                    self._write_revision(
                        conn,
                        doc,
                        rev,
                        [
                            (
                                locator,
                                row["native_safe_text"],
                                canonical_text,
                                [IRBlock(locator, "text", canonical_text)],
                            )
                        ],
                    )
                    conn.execute("UPDATE documents SET active_rev=? WHERE doc_id=?", (rev, doc))
                    # Revisions are sparse: count the last visible text of each locator.
                    visible = conn.execute(
                        """SELECT u.canonical_text FROM ir_units u
                           WHERE u.doc_id=? AND u.locator BETWEEN 1 AND ?
                           AND u.rev=(SELECT MAX(v.rev) FROM ir_units v
                                      WHERE v.doc_id=u.doc_id AND v.locator=u.locator AND v.rev<=?)""",
                        (doc, self._page_count(conn, doc, rev), rev),
                    )
                    ratio = compute_searchable_text_ratio(r[0] for r in visible)
                    meta = json.loads(conn.execute(
                        "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc,)
                    ).fetchone()[0])
                    has_outline = any(
                        str(e.get("title") or "").strip() and not e.get("synthesised")
                        for e in meta.get("outline") or () if isinstance(e, dict)
                    )
                    meta["searchable_text_ratio"] = ratio
                    meta["readiness_state"] = (
                        "full_text_ready" if ratio >= 0.05
                        else "smart_toc_ready" if has_outline else "scan_unindexed"
                    )
                    conn.execute(
                        "UPDATE ir_source_meta SET metadata_json=? WHERE doc_id=?",
                        (json.dumps(meta, ensure_ascii=False), doc),
                    )
                    conn.execute(
                        "INSERT OR IGNORE INTO pending_page_indexes VALUES(?,?)", (doc, locator)
                    )
            self._refresh_pages_locked(doc)
        return rev

    def _refresh_pages_locked(self, doc):
        from deeptutor.services.rag.doc_fts import DocumentFtsIndex

        with self.connect() as conn:
            pages = conn.execute(
                "SELECT locator FROM pending_page_indexes WHERE doc_id=?", (doc,)
            ).fetchall()
            if not pages:
                return
            mounted = conn.execute(
                "SELECT 1 FROM collection_documents WHERE collection_kind='kb' AND doc_id=? LIMIT 1",
                (doc,),
            ).fetchone()
            if mounted:
                index = DocumentFtsIndex(self.reading_dir / "doc_fts.sqlite3")
            for (locator,) in pages:
                if mounted:
                    from deeptutor.services.rag.vector_retrieval import invalidate_native_page

                    revision = conn.execute(
                        "SELECT MAX(rev) FROM ir_units WHERE doc_id=? AND locator=?", (doc, locator)
                    ).fetchone()[0]
                    chunks = conn.execute(
                        "SELECT chunk_id, locator, text FROM ir_chunks WHERE doc_id=? AND locator=? AND rev=?",
                        (doc, locator, revision),
                    )
                    invalidate_native_page(self, doc_id=doc, locator=locator)
                    index.replace_chunk_page(
                        doc_id=doc,
                        locator=locator,
                        revision=str(self.active_revision(doc)),
                        chunks=chunks,
                    )
                conn.execute(
                    "DELETE FROM pending_page_indexes WHERE doc_id=? AND locator=?", (doc, locator)
                )

    def refresh_pending(self, allowed_doc_ids):
        """Complete interrupted local index updates for the authorized documents."""
        if not self.db_path.exists():
            return
        with self.connect(read_only=True) as conn:
            docs = [
                r[0]
                for r in conn.execute("SELECT DISTINCT doc_id FROM pending_page_indexes")
                if allowed_doc_ids is None or r[0] in allowed_doc_ids
            ]
        for doc in docs:
            with material_lock(self.root, doc):
                self._refresh_pages_locked(doc)

    def outline_summary(self, identifier, node_id, *, allowed_doc_ids=None, max_chars=900):
        """Return a locally derived node preview cached for the current document revision."""
        with self.connect() as conn:
            doc = self._resolve(conn, identifier, allowed_doc_ids)
            cached = conn.execute(
                "SELECT summary FROM ir_outline_summaries WHERE doc_id=? AND rev=? AND node_id=?",
                (doc["doc_id"], doc["active_rev"], node_id),
            ).fetchone()
            if cached:
                return cached[0][:max_chars]
            bounds = conn.execute(
                "SELECT start_page,end_page FROM ir_outline WHERE doc_id=? AND node_id=? AND rev<=? ORDER BY rev DESC LIMIT 1",
                (doc["doc_id"], node_id, doc["active_rev"]),
            ).fetchone()
            if not bounds:
                raise KeyError(node_id)
            pages = conn.execute(
                """SELECT substr(u.canonical_text,1,480) FROM ir_units u
                   WHERE u.doc_id=? AND u.locator BETWEEN ? AND ?
                   AND u.rev=(SELECT MAX(v.rev) FROM ir_units v WHERE v.doc_id=u.doc_id
                              AND v.locator=u.locator AND v.rev<=?) ORDER BY locator LIMIT 8""",
                (doc["doc_id"], *bounds, doc["active_rev"]),
            )
            from itertools import islice

            previews = (" ".join(row[0].split()) for row in pages)
            summary = "\n".join(islice((line[:230] for line in previews if line), 4))[:900]
            conn.execute(
                "INSERT OR IGNORE INTO ir_outline_summaries VALUES(?,?,?,?)",
                (doc["doc_id"], doc["active_rev"], node_id, summary),
            )
            return summary[:max_chars]

    def resolve_raw(self, identifier, *, allowed_doc_ids=None):
        with self.connect(read_only=True) as conn:
            row = self._resolve(conn, identifier, allowed_doc_ids)
            return (
                Path(row["external_path"])
                if row["external_path"]
                else self.root / "blobs" / row["sha256"]
            )

    def read_page(self, identifier, locator, *, rev=None, allowed_doc_ids=None):
        with self.connect(read_only=True) as conn:
            doc = self._resolve(conn, identifier, allowed_doc_ids)
            if rev is not None and not 1 <= rev <= doc["active_rev"]:
                raise KeyError(rev)
            if not 1 <= locator <= self._page_count(conn, doc["doc_id"], rev or doc["active_rev"]):
                raise KeyError(locator)
            row = conn.execute(
                "SELECT * FROM ir_units WHERE doc_id=? AND locator=? AND rev<=? ORDER BY rev DESC LIMIT 1",
                (doc["doc_id"], locator, rev or doc["active_rev"]),
            ).fetchone()
            if row is None:
                raise KeyError(locator)
            result = dict(row)
            if not doc["filename"].lower().endswith(".pdf"):
                return result
            labels = conn.execute(
                "SELECT json_type(metadata_json, '$.page_labels'), json_extract(metadata_json, ?), "
                "json_extract(metadata_json, '$.unit') "
                "FROM ir_source_meta WHERE doc_id=?",
                (f"$.page_labels[{locator - 1}]", doc["doc_id"]),
            ).fetchone()
        if labels and labels[2] and labels[2] != "page":
            result.update(locator_kind=labels[2], physical_page=None)
            return result
        result.update(locator_kind="physical_page", physical_page=locator)
        if labels is not None and labels[0] is not None:
            result["page_label"] = labels[1] or ""
        else:
            result["page_label"] = self._legacy_pdf_label(doc, locator)
        return result

    def _legacy_pdf_label(self, doc, locator):
        """Older IRs retain the PDF bytes even when their metadata has no page labels."""
        from hashlib import file_digest

        from deeptutor.reading.extract import pdf_page_label
        from deeptutor.services.pdf_backend import open_pdf

        source = (
            Path(doc["external_path"])
            if doc["external_path"]
            else self.root / "blobs" / doc["sha256"]
        )
        try:
            with source.open("rb") as stream:
                if (
                    doc["external_path"]
                    and file_digest(stream, "sha256").hexdigest() != doc["sha256"]
                ):
                    return ""
                before = os.fstat(stream.fileno())
                with open_pdf(source) as pdf:
                    label = pdf_page_label(pdf[locator - 1]) if locator <= len(pdf) else ""
                after = source.stat()
                return (
                    label
                    if os.path.samestat(before, after) and before.st_mtime_ns == after.st_mtime_ns
                    else ""
                )
        except (OSError, RuntimeError, ValueError, IndexError):
            return ""

    def page_blocks(self, identifier, locator, *, rev=None, allowed_doc_ids=None):
        import zstandard

        with self.connect(read_only=True) as conn:
            doc = self._resolve(conn, identifier, allowed_doc_ids)
            version = rev or doc["active_rev"]
            if not 1 <= version <= doc["active_rev"]:
                raise KeyError(version)
            if not 1 <= locator <= self._page_count(conn, doc["doc_id"], version):
                raise KeyError(locator)
            frame = conn.execute(
                "SELECT * FROM ir_block_frames WHERE doc_id=? AND locator=? AND rev<=? ORDER BY rev DESC LIMIT 1",
                (doc["doc_id"], locator, version),
            ).fetchone()
            if frame is None:
                raise KeyError(locator)
            path = self.root / "docs" / doc["doc_id"] / f"rev-{frame['rev']}" / "blocks.jsonl.zst"
            with path.open("rb") as handle:
                handle.seek(frame["byte_offset"])
                import io

                stream = io.BytesIO(handle.read(frame["byte_length"]))
                with zstandard.ZstdDecompressor().stream_reader(stream) as decoded:
                    return [json.loads(line) for line in io.BufferedReader(decoded) if line.strip()]

    def iter_chunks(self, identifier, *, rev=None, allowed_doc_ids=None):
        with self.connect(read_only=True) as conn:
            doc = self._resolve(conn, identifier, allowed_doc_ids)
            version = rev or doc["active_rev"]
            if not 1 <= version <= doc["active_rev"]:
                raise KeyError(version)
            yield from (
                dict(row)
                for row in conn.execute(
                    """
                WITH active AS (SELECT locator, max(rev) AS rev FROM ir_units
                  WHERE doc_id=? AND rev<=? GROUP BY locator)
                SELECT c.* FROM active a JOIN ir_chunks c ON c.doc_id=? AND c.locator=a.locator AND c.rev=a.rev
                ORDER BY c.locator,c.rowid""",
                    (doc["doc_id"], version, doc["doc_id"]),
                )
            )

    def iter_image_chunks(self, identifier, *, allowed_doc_ids=None):
        """Find images referenced by chunks of the active page revision."""
        from hashlib import sha256

        from deeptutor.utils.document_images import find_markers

        with self.connect(read_only=True) as conn:
            record = self._resolve(conn, identifier, allowed_doc_ids)
            doc, version = record["doc_id"], record["active_rev"]
            rows = conn.execute(
                """SELECT a.name,a.locator,a.mime,a.blob_sha256,c.chunk_id,c.text FROM ir_assets a
                JOIN ir_chunks c ON c.doc_id=a.doc_id AND c.locator=a.locator
                WHERE a.doc_id=? AND instr(c.text,': ' || a.name || ']')>0 AND c.rev=(
                    SELECT max(u.rev) FROM ir_units u WHERE u.doc_id=c.doc_id AND u.locator=c.locator AND u.rev<=?)
                ORDER BY a.locator,a.name,c.rowid""",
                (doc, version),
            )
            for name, locator, mime, digest, source_id, text in rows:
                if not any(label == name for _, label in find_markers(text)):
                    continue
                key = sha256(f"{doc}/{locator}/{digest}/{source_id}".encode()).hexdigest()[:32]
                yield {
                    "chunk_id": key,
                    "locator": locator,
                    "source_chunk_id": source_id,
                    "asset_name": name,
                    "mime": mime,
                    "asset_sha256": digest,
                }

    def extraction(self, identifier, *, allowed_doc_ids=None):
        from deeptutor.reading.extract import Extraction, MediaItem
        from deeptutor.reading.models import OutlineEntry, UnitReference

        with self.connect(read_only=True) as conn:
            row = self._resolve(conn, identifier, allowed_doc_ids)
            doc = row["doc_id"]
            metadata = json.loads(
                conn.execute(
                    "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc,)
                ).fetchone()[0]
            )
            metadata["outline"] = tuple(OutlineEntry.from_dict(i) for i in metadata["outline"])
            metadata["unit_refs"] = tuple(UnitReference.from_dict(i) for i in metadata["unit_refs"])
            for key in (
                "scan_empty_pages",
                "garbled_text_pages",
                "formula_review_pages",
                "page_labels",
            ):
                metadata[key] = tuple(metadata.get(key, ()))
            count = self._page_count(conn, doc, row["active_rev"])
            if metadata.get("toc_source") == "vision_smart_toc":
                metadata["outline"] = tuple(
                    e for e in metadata["outline"]
                    if e.verified_locator(count, metadata["toc_source"], metadata.get("printed_page_offset"))
                )
            metadata["native_units"] = tuple(
                r[0]
                for r in conn.execute(
                    """SELECT native_safe_text FROM ir_units u WHERE doc_id=?
                AND locator<=? AND rev=(SELECT max(v.rev) FROM ir_units v WHERE v.doc_id=u.doc_id AND v.locator=u.locator)
                ORDER BY locator""",
                    (doc, count),
                )
            )
            metadata["units"] = tuple(
                r[0]
                for r in conn.execute(
                    """SELECT u.canonical_text FROM ir_units u
                WHERE doc_id=? AND locator<=? AND rev=(SELECT max(v.rev) FROM ir_units v WHERE v.doc_id=u.doc_id AND v.locator=u.locator)
                ORDER BY locator""",
                    (doc, count),
                )
            )
            metadata["media"] = tuple(
                MediaItem(
                    r["name"],
                    r["mime"],
                    (self.root / "assets" / r["blob_sha256"]).read_bytes(),
                    r["locator"],
                )
                for r in conn.execute(
                    "SELECT * FROM ir_assets WHERE doc_id=? ORDER BY rowid", (doc,)
                )
            )
            allowed_fields = {f.name for f in fields(Extraction)}
            filtered_meta = {k: v for k, v in metadata.items() if k in allowed_fields}
            return Extraction(**filtered_meta)

    def mount_kb(self, doc, kb_id, *, allowed_doc_ids=None):
        from deeptutor.services.rag.doc_fts import DocumentFtsIndex

        doc = self.attach(doc, "kb", kb_id, allowed_doc_ids=allowed_doc_ids)
        with material_lock(self.root, doc):
            revision = self.active_revision(doc, allowed_doc_ids=allowed_doc_ids)
            index = DocumentFtsIndex(self.reading_dir / "doc_fts.sqlite3")
            return index.replace_chunks(
                kb_id=kb_id,
                doc_id=doc,
                revision=str(revision),
                chunks=(
                    (r["chunk_id"], r["locator"], r["text"])
                    for r in self.iter_chunks(doc, allowed_doc_ids=allowed_doc_ids)
                ),
            )

    def purge_if_unreferenced(self, doc_id: str) -> bool:
        """Delete a document's IR rows, blobs, and assets when zero collections reference it.

        Caller must hold ``material_lock(self.root, doc_id)``.
        Returns True when the unreferenced document was purged.
        """
        blob_sha: str | None = None
        asset_shas: list[str] = []
        orphan_blob_sha: str | None = None
        orphan_asset_shas: list[str] = []

        with self.connect() as conn:
            still_referenced = conn.execute(
                "SELECT 1 FROM collection_documents WHERE doc_id=? LIMIT 1",
                (doc_id,),
            ).fetchone()
            if still_referenced is not None:
                return False

            row = conn.execute(
                "SELECT sha256 FROM documents WHERE doc_id=?",
                (doc_id,),
            ).fetchone()
            if row is None:
                return False
            blob_sha = str(row["sha256"] or "").strip() or None
            asset_shas = [
                str(r["blob_sha256"]).strip()
                for r in conn.execute(
                    "SELECT DISTINCT blob_sha256 FROM ir_assets WHERE doc_id=?",
                    (doc_id,),
                ).fetchall()
                if r["blob_sha256"]
            ]

            for table in (
                "ir_outline_summaries",
                "pending_page_indexes",
                "ir_outline",
                "ir_block_frames",
                "ir_chunks",
                "ir_units",
                "ir_extent",
                "ir_revisions",
                "ir_assets",
                "ir_source_meta",
                "doc_aliases",
                "documents",
            ):
                conn.execute(f"DELETE FROM {table} WHERE doc_id=?", (doc_id,))

            if blob_sha:
                blob_used = conn.execute(
                    "SELECT 1 FROM documents WHERE sha256=? LIMIT 1",
                    (blob_sha,),
                ).fetchone()
                if blob_used is None:
                    orphan_blob_sha = blob_sha

            for asset_sha in asset_shas:
                asset_used = conn.execute(
                    "SELECT 1 FROM ir_assets WHERE blob_sha256=? LIMIT 1",
                    (asset_sha,),
                ).fetchone()
                if asset_used is None:
                    orphan_asset_shas.append(asset_sha)

        if orphan_blob_sha:
            (self.root / "blobs" / orphan_blob_sha).unlink(missing_ok=True)
        for asset_sha in orphan_asset_shas:
            (self.root / "assets" / asset_sha).unlink(missing_ok=True)
        doc_dir = self.root / "docs" / doc_id
        if doc_dir.exists():
            shutil.rmtree(doc_dir, ignore_errors=True)
        return True

    def detach_reading(self, material_id: str) -> None:
        """Unlink a reading material reference and purge any newly unreferenced documents."""
        if not self.db_path.is_file():
            return
        with self.connect(read_only=True) as conn:
            doc_ids = [
                str(r[0])
                for r in conn.execute(
                    "SELECT doc_id FROM collection_documents WHERE collection_kind='reading' AND collection_id=?",
                    (material_id,),
                ).fetchall()
            ]
        for doc in doc_ids:
            with material_lock(self.root, doc):
                with self.connect() as conn:
                    conn.execute(
                        "DELETE FROM collection_documents WHERE collection_kind='reading' AND collection_id=? AND doc_id=?",
                        (material_id, doc),
                    )
                self.purge_if_unreferenced(doc)

    def detach_kb(self, identifier, kb_id, *, allowed_doc_ids=None):
        """Unlink a knowledge base; shared references remain valid while orphans are purged."""
        from deeptutor.services.rag.doc_fts import DocumentFtsIndex
        from deeptutor.services.rag.vector_retrieval import detach_native_document

        with self.connect(read_only=True) as conn:
            doc = self._resolve(conn, identifier, allowed_doc_ids)["doc_id"]
        with material_lock(self.root, doc):
            index = DocumentFtsIndex(self.reading_dir / "doc_fts.sqlite3")
            index.detach_document(kb_id=kb_id, doc_id=doc)
            detach_native_document(self, kb_id=kb_id, doc_id=doc)
            with self.connect() as conn:
                conn.execute(
                    "DELETE FROM collection_documents WHERE collection_kind='kb' AND collection_id=? AND doc_id=?",
                    (kb_id, doc),
                )
            self.purge_if_unreferenced(doc)

    def collection_ids(self, kb_id, *, allowed_doc_ids=None):
        if not self.db_path.is_file():
            return set()
        with self.connect(read_only=True) as conn:
            if allowed_doc_ids is None:
                return {
                    r[0]
                    for r in conn.execute(
                        "SELECT doc_id FROM collection_documents WHERE collection_kind='kb' AND collection_id=?",
                        (kb_id,),
                    )
                }
            return {
                r[0]
                for r in conn.execute(
                    """SELECT c.doc_id FROM collection_documents c
                WHERE c.collection_kind='kb' AND c.collection_id=? AND (c.doc_id IN (SELECT value FROM json_each(?)) OR
                EXISTS (SELECT 1 FROM doc_aliases a WHERE a.doc_id=c.doc_id AND a.alias IN (SELECT value FROM json_each(?))))""",
                    (
                        kb_id,
                        json.dumps(sorted(allowed_doc_ids)),
                        json.dumps(sorted(allowed_doc_ids)),
                    ),
                )
            }

    def link_raw(self, identifier, target, *, allowed_doc_ids=None):
        """Create the legacy raw view from the immutable owner blob."""
        source = self.resolve_raw(identifier, allowed_doc_ids=allowed_doc_ids)
        try:
            os.link(source, target)
        except FileExistsError:
            raise
        except OSError:
            # External-volume imports cannot share a native filesystem link.
            with source.open("rb") as reader, Path(target).open("xb") as writer:
                try:
                    shutil.copyfileobj(reader, writer)
                    writer.flush()
                except BaseException:
                    writer.close()
                    Path(target).unlink(missing_ok=True)
                    raise


class FederatedDocuments:
    """An administrator's catalog mounted read-only through explicit document grants."""

    def __init__(self, owner_hub, granted_ids):
        self._hub = owner_hub
        self._grants = frozenset(granted_ids)

    def read_page(self, identifier, locator):
        return self._hub.read_page(identifier, locator, allowed_doc_ids=self._grants)

    def iter_chunks(self, identifier):
        return self._hub.iter_chunks(identifier, allowed_doc_ids=self._grants)
