"""Disk-backed, ACL-filtered cosine retrieval for one owner's embedding/chunk pool."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import hashlib
import json
import logging
import os
from pathlib import Path
import threading
import uuid
import weakref

from deeptutor.services.storage.sqlite_conn import connect_sqlite, open_sqlite

FP16_LIMIT = 50_000
IVF_LIMIT = 50_000
STRIP_ROWS = 4096
_SLOTS = threading.BoundedSemaphore(2)
_MAX_SCAN_WORKERS = max(1, min(os.cpu_count() or 4, 8))
_SCAN_POOL = ThreadPoolExecutor(max_workers=_MAX_SCAN_WORKERS, thread_name_prefix="slab-tiles")


def active_scan_concurrency() -> int:
    try:
        from deeptutor.runtime.resource_guard import get_resource_guard

        return min(_MAX_SCAN_WORKERS, get_resource_guard().vector_scan_concurrency())
    except Exception:
        return _MAX_SCAN_WORKERS
_PENDING: dict[str, Future] = {}
_PENDING_LOCK = threading.Lock()
_INITIALIZED_SLABS: dict[Path, int] = {}
_INITIALIZED_SLABS_LOCK = threading.Lock()


def invalidate_slab_init_cache(db_path: Path | None = None) -> None:
    """Clear cached write-path DDL initialization state (on DB delete/rebuild)."""
    with _INITIALIZED_SLABS_LOCK:
        if db_path is None:
            _INITIALIZED_SLABS.clear()
        else:
            _INITIALIZED_SLABS.pop(Path(db_path).resolve(), None)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chunks(
 slot INTEGER PRIMARY KEY AUTOINCREMENT,chunk_id TEXT NOT NULL,kb_id TEXT NOT NULL,
 doc_id TEXT NOT NULL,locator INTEGER NOT NULL DEFAULT 0,metadata TEXT NOT NULL DEFAULT '{}',
 is_deleted INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS live_chunk ON chunks(kb_id,doc_id,chunk_id) WHERE is_deleted=0;
CREATE INDEX IF NOT EXISTS page_chunks ON chunks(kb_id,doc_id,locator,slot) WHERE is_deleted=0;
CREATE INDEX IF NOT EXISTS dead_chunks ON chunks(slot) WHERE is_deleted=1;
CREATE TABLE IF NOT EXISTS files(name TEXT PRIMARY KEY,encoding TEXT NOT NULL,rows INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS extents(first_slot INTEGER PRIMARY KEY,rows INTEGER NOT NULL,first_row INTEGER NOT NULL,
 file TEXT NOT NULL REFERENCES files(name),kb_id TEXT NOT NULL,doc_id TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS extent_scope ON extents(kb_id,doc_id,first_slot);
CREATE INDEX IF NOT EXISTS chunk_identity ON chunks(chunk_id) WHERE is_deleted=0;
CREATE TABLE IF NOT EXISTS members(kb_id TEXT NOT NULL,doc_id TEXT NOT NULL,chunk_id TEXT NOT NULL,slot INTEGER NOT NULL,locator INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(kb_id,doc_id,chunk_id));
CREATE INDEX IF NOT EXISTS member_slot ON members(slot);
CREATE TABLE IF NOT EXISTS member_ranges(kb_id TEXT NOT NULL,doc_id TEXT NOT NULL,low INTEGER NOT NULL,high INTEGER NOT NULL,PRIMARY KEY(kb_id,doc_id,low));
CREATE TABLE IF NOT EXISTS properties(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ivf_toc(list_id INTEGER PRIMARY KEY,first_row INTEGER NOT NULL,rows INTEGER NOT NULL);
"""


@dataclass(frozen=True)
class SlabHit:
    chunk_id: str
    doc_id: str
    kb_id: str
    score: float
    locator: int
    metadata: dict


def _dtype(encoding, dim):
    import numpy as np

    if encoding == "fp16":
        return np.dtype([("v", "<f2", (dim,))])
    return np.dtype([("v", "i1", (dim,)), ("scale", "<f4")])


def _encode(vectors, encoding):
    import numpy as np

    if encoding == "fp16":
        return np.ascontiguousarray(vectors, dtype="<f2")
    scale = np.maximum(np.max(np.abs(vectors), axis=1) / 127, np.finfo("f4").tiny)
    out = np.empty(len(vectors), dtype=_dtype("i8s", vectors.shape[1]))
    out["v"] = np.rint(vectors / scale[:, None]).clip(-127, 127)
    out["scale"] = scale
    return out


def _normalize(vectors, dim):
    import numpy as np

    data = np.asarray(vectors, dtype=np.float32)
    if data.ndim != 2 or data.shape[1] != dim or not np.isfinite(data).all():
        raise ValueError("Embeddings must be finite vectors of the pool dimension")
    norms = np.linalg.norm(data, axis=1)
    if not np.isfinite(norms).all() or np.any(norms <= 0):
        raise ValueError("Embeddings must have a finite nonzero norm")
    return data / norms[:, None]


def _decode(rows, out):
    import numpy as np

    out = out[: len(rows)]
    np.copyto(out, rows["v"], casting="unsafe")
    if "scale" in rows.dtype.names:
        np.multiply(out, rows["scale"][:, None], out=out)
    return out


def _top(scores, slots, limit):
    import numpy as np

    if not len(scores):
        return []
    if len(scores) > limit:
        selected = np.argpartition(scores, -limit)[-limit:]
        cutoff = np.min(scores[selected])
        selected = np.flatnonzero(scores >= cutoff)
    else:
        selected = np.arange(len(scores))
    selected = selected[np.lexsort((slots[selected], -scores[selected]))[:limit]]
    return [(float(scores[i]), int(slots[i])) for i in selected if np.isfinite(scores[i])]


def _strip(handle, start, count, dtype, buffer):
    import numpy as np

    handle.seek(start * dtype.itemsize)
    view = memoryview(buffer).cast("B")[: count * dtype.itemsize]
    if handle.readinto(view) != len(view):
        raise OSError("Incomplete vector slab")
    return np.frombuffer(view, dtype=dtype, count=count)


def _save(path, data):
    import numpy as np

    with path.open("wb") as handle:
        handle.write(memoryview(np.ascontiguousarray(data)).cast("B"))
        handle.flush()
        os.fsync(handle.fileno())


def _runs(ids):
    last = start = None
    for slot in ids:
        if last is not None and slot != last + 1:
            yield start, last
            start = None
        if start is None:
            start = slot
        last = slot
    if last is not None:
        yield start, last


def _member_range(conn, kb, doc, low, high, *, remove=False):
    left, right = (low, high) if remove else (low - 1, high + 1)
    overlaps = conn.execute(
        "SELECT low,high FROM member_ranges WHERE kb_id=? AND doc_id=? AND low<=? AND high>=?",
        (kb, doc, right, left),
    ).fetchall()
    conn.execute(
        "DELETE FROM member_ranges WHERE kb_id=? AND doc_id=? AND low<=? AND high>=?",
        (kb, doc, right, left),
    )
    if remove:
        new = [(a, low - 1) for a, b in overlaps if a < low] + [
            (high + 1, b) for a, b in overlaps if b > high
        ]
    else:
        new = [(min([low] + [a for a, b in overlaps]), max([high] + [b for a, b in overlaps]))]
    conn.executemany("INSERT INTO member_ranges VALUES(?,?,?,?)", ((kb, doc, a, b) for a, b in new))


class VectorSlab:
    def __init__(self, root, *, embed_sig_hash, chunk_policy_hash, modality="text", dim, read_only: bool = False):
        if (
            not embed_sig_hash
            or not chunk_policy_hash
            or modality not in {"text", "image"}
            or not 1 <= dim <= 65536
        ):
            raise ValueError(
                "A pool requires embedding and chunk signatures, modality and dimension"
            )
        digest = hashlib.sha256(
            json.dumps([str(embed_sig_hash), str(chunk_policy_hash)]).encode()
        ).hexdigest()
        self.directory = Path(root) / digest / f"{modality}-{dim}"
        self.dim = dim
        self.read_only = bool(read_only)
        self._bulk = threading.local()
        self._writer = None
        self._writer_lock = threading.Lock()
        self.db = self.directory / "vector_meta.sqlite3"
        self.gate = self.directory / "readers.sqlite3"
        if self.read_only:
            # Patch #19: Unconditionally skip DDL on explicit read-only (?mode=ro) paths.
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        resolved_db = self.db.resolve()
        if self.db.is_file() and self.gate.is_file():
            try:
                st_ino = self.db.stat().st_ino
            except OSError:
                st_ino = 0
            with _INITIALIZED_SLABS_LOCK:
                if st_ino and _INITIALIZED_SLABS.get(resolved_db) == st_ino:
                    return
        else:
            with _INITIALIZED_SLABS_LOCK:
                _INITIALIZED_SLABS.pop(resolved_db, None)
        with open_sqlite(self.db) as conn:
            conn.executescript(_SCHEMA)
            conn.execute("BEGIN IMMEDIATE")
            if "locator" not in {row[1] for row in conn.execute("PRAGMA table_info(members)")}:
                conn.execute("ALTER TABLE members ADD COLUMN locator INTEGER NOT NULL DEFAULT 0")
                conn.execute(
                    "UPDATE members SET locator=(SELECT locator FROM chunks WHERE chunks.slot=members.slot)"
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS member_pages ON members(doc_id,locator,kb_id,slot)"
            )
            conn.execute("CREATE INDEX IF NOT EXISTS member_kb_slot ON members(kb_id,doc_id,slot)")
        # Rollback-journal SHARED locks allow concurrent readers; EXCLUSIVE gates file
        # retirement against readers in *every* desktop process on NTFS.
        with open_sqlite(self.gate, wal=False) as guard:
            guard.execute("CREATE TABLE IF NOT EXISTS generation(singleton INTEGER PRIMARY KEY)")
        try:
            st_ino = self.db.stat().st_ino
        except OSError:
            st_ino = 0
        if st_ino:
            with _INITIALIZED_SLABS_LOCK:
                _INITIALIZED_SLABS[resolved_db] = st_ino

    @contextmanager
    def _open_read(self):
        if self.read_only:
            with open_sqlite(self.db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
                yield conn
        else:
            with open_sqlite(self.db) as conn:
                yield conn

    def close(self):
        """Release the writer handle; a later append opens another one."""
        with self._writer_lock:
            if self._writer is not None:
                self._writer.close()
                self._writer = None

    @contextmanager
    def _write(self):
        # Keep the WAL open for the lifetime of this session. Closing it after each
        # page forces checkpoint and journal cleanup on the interactive write path.
        with self._writer_lock:
            if self._writer is None:
                self._writer = connect_sqlite(self.db, check_same_thread=False, timeout=90)
                self._writer.execute("PRAGMA cache_size=-256")
                weakref.finalize(self, self._writer.close)
            with self._writer:
                yield self._writer

    @contextmanager
    def _lease(self, exclusive=False):
        if not exclusive and self.read_only:
            if not self.gate.is_file():
                yield
                return
            with open_sqlite(self.gate.resolve().as_uri() + "?mode=ro", uri=True, wal=False, timeout=90) as guard:
                guard.execute("BEGIN")
                guard.execute("SELECT COUNT(*) FROM generation").fetchone()
                yield
            return
        with open_sqlite(self.gate, wal=False, timeout=90) as guard:
            guard.execute("BEGIN EXCLUSIVE" if exclusive else "BEGIN")
            guard.execute("SELECT COUNT(*) FROM generation").fetchone()
            yield

    @staticmethod
    def _set(conn, key, value):
        conn.execute(
            "INSERT INTO properties(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    @staticmethod
    def _get(conn, key, default=""):
        row = conn.execute("SELECT value FROM properties WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def _file(self, conn, encoding):
        row = conn.execute(
            "SELECT name,rows FROM files WHERE encoding=? ORDER BY rowid DESC LIMIT 1", (encoding,)
        ).fetchone()
        if row:
            return row
        name = f"vectors-{uuid.uuid4().hex}.{encoding}"
        conn.execute("INSERT INTO files VALUES(?,?,0)", (name, encoding))
        return name, 0

    def existing_chunk_ids(self, chunk_ids):
        with open_sqlite(self.db) as conn:
            return {
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT chunk_id FROM chunks WHERE is_deleted=0 AND chunk_id IN (SELECT value FROM json_each(?))",
                    (json.dumps(list(chunk_ids)),),
                )
            }

    def confirmed_count(self, *, kb_id, doc_id, chunk_ids):
        """Count only committed live keys attached in this signature partition."""
        with open_sqlite(self.db) as conn:
            return conn.execute(
                """SELECT count(*) FROM members m JOIN chunks c ON c.slot=m.slot
                   WHERE m.kb_id=? AND m.doc_id=? AND c.is_deleted=0 AND c.chunk_id=m.chunk_id
                   AND m.chunk_id IN (SELECT value FROM json_each(?))""",
                (kb_id, doc_id, json.dumps(list(chunk_ids))),
            ).fetchone()[0]

    def attach_existing(self, *, kb_id, doc_id, chunk_ids):
        """Reuse an immutable chunk in this owner/signature partition; return missing ids."""
        if not kb_id or not doc_id:
            raise ValueError("A document scope is required")
        ids = list(chunk_ids)
        if not ids:
            return []
        with open_sqlite(self.db) as conn:
            conn.execute("BEGIN IMMEDIATE")
            matches = {
                cid: (slot, locator)
                for cid, slot, locator in conn.execute(
                    "SELECT chunk_id,MIN(slot),locator FROM chunks WHERE is_deleted=0 AND chunk_id IN (SELECT value FROM json_each(?)) GROUP BY chunk_id",
                    (json.dumps(ids),),
                )
            }
            added = conn.executemany(
                "INSERT OR IGNORE INTO members VALUES(?,?,?,?,?)",
                ((kb_id, doc_id, cid, slot, loc) for cid, (slot, loc) in matches.items()),
            ).rowcount
            if added:
                for lo, hi in _runs(sorted({slot for slot, _ in matches.values()})):
                    _member_range(conn, kb_id, doc_id, lo, hi)
                self._set(conn, "linked", 1)
        return [cid for cid in ids if cid not in matches]

    def _detach(self, conn, kb, doc, *, ids=None, locator=None):
        conn.execute("CREATE TEMP TABLE IF NOT EXISTS removed_references(slot INTEGER PRIMARY KEY)")
        conn.execute("DELETE FROM removed_references")
        if ids is not None:
            conn.execute(
                "INSERT INTO removed_references SELECT slot FROM members WHERE kb_id=? AND doc_id=? AND chunk_id IN (SELECT value FROM json_each(?))",
                (kb, doc, json.dumps(ids)),
            )
        elif locator is not None:
            conn.execute(
                "INSERT INTO removed_references SELECT slot FROM members WHERE kb_id=? AND doc_id=? AND locator=?",
                (kb, doc, locator),
            )
        else:
            conn.execute(
                "INSERT INTO removed_references SELECT slot FROM members WHERE kb_id=? AND doc_id=?",
                (kb, doc),
            )
        for lo, hi in _runs(
            x[0] for x in conn.execute("SELECT slot FROM removed_references ORDER BY slot")
        ):
            _member_range(conn, kb, doc, lo, hi, remove=True)
        conn.execute(
            "DELETE FROM members WHERE kb_id=? AND doc_id=? AND slot IN (SELECT slot FROM removed_references)",
            (kb, doc),
        )
        return conn.execute("""UPDATE chunks SET is_deleted=1 WHERE is_deleted=0 AND slot IN (SELECT slot FROM removed_references)
                AND NOT EXISTS(SELECT 1 FROM members WHERE members.slot=chunks.slot)""").rowcount

    def append(self, *, kb_id, doc_id, chunk_ids, vectors, metadata=None, replace_locator=None):
        """Append/upsert an atomic document batch. An empty page replacement tombstones that page."""
        if (
            not kb_id
            or not doc_id
            or len(chunk_ids) != len(vectors)
            or len(set(chunk_ids)) != len(chunk_ids)
        ):
            raise ValueError(
                "A batch needs one distinct chunk id for every vector and a document scope"
            )
        if metadata is not None and len(metadata) != len(chunk_ids):
            raise ValueError("The metadata count must match the vector count")
        if not all(isinstance(x, str) and x for x in chunk_ids):
            raise ValueError("Missing chunk identity")
        with self._write() as conn:
            conn.execute("BEGIN IMMEDIATE")
            removed = 0
            if replace_locator is not None:
                removed = self._detach(conn, kb_id, doc_id, locator=int(replace_locator))
            if chunk_ids:
                removed += self._detach(conn, kb_id, doc_id, ids=chunk_ids)
            live = int(self._get(conn, "live", 0)) + len(chunk_ids) - removed
            self._set(conn, "live", live)
            before = int(self._get(conn, "appended", 0))
            encoding = "fp16" if before + len(chunk_ids) <= FP16_LIMIT else "i8s"
            if chunk_ids:
                name, first_row = self._file(conn, encoding)
                target = self.directory / name
                dtype = _dtype(encoding, self.dim)
                with target.open("r+b" if target.exists() else "w+b") as handle:
                    handle.seek(first_row * dtype.itemsize)
                    for pos in range(0, len(chunk_ids), 512):
                        encoded = _encode(_normalize(vectors[pos : pos + 512], self.dim), encoding)
                        handle.write(memoryview(encoded).cast("B"))
                    handle.truncate()
                    handle.flush()
                    os.fsync(handle.fileno())
                conn.executemany(
                    "INSERT INTO chunks(chunk_id,kb_id,doc_id,locator,metadata) VALUES(?,?,?,?,?)",
                    (
                        (
                            cid,
                            kb_id,
                            doc_id,
                            int((m or {}).get("locator", 0)),
                            json.dumps(m, ensure_ascii=False) if m else "{}",
                        )
                        for cid, m in zip(
                            chunk_ids,
                            metadata if metadata is not None else (None for _ in chunk_ids),
                            strict=True,
                        )
                    ),
                )
                last = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                _member_range(conn, kb_id, doc_id, last - len(chunk_ids) + 1, last)
                conn.executemany(
                    "INSERT INTO members VALUES(?,?,?,?,?)",
                    (
                        (
                            kb_id,
                            doc_id,
                            cid,
                            last - len(chunk_ids) + i + 1,
                            int((metadata[i] or {}).get("locator", 0))
                            if metadata is not None
                            else 0,
                        )
                        for i, cid in enumerate(chunk_ids)
                    ),
                )
                conn.execute(
                    "INSERT INTO extents VALUES(?,?,?,?,?,?)",
                    (last - len(chunk_ids) + 1, len(chunk_ids), first_row, name, kb_id, doc_id),
                )
                conn.execute("UPDATE files SET rows=rows+? WHERE name=?", (len(chunk_ids), name))
                self._set(conn, "appended", before + len(chunk_ids))
            maintenance = self._maintenance_needed(conn)
        self._schedule_if_needed(needed=maintenance)

    def invalidate_page(self, *, doc_id, locator):
        """Detach one logical page from all mounts in this partition, in a single transaction."""
        with open_sqlite(self.db) as conn:
            conn.execute("BEGIN IMMEDIATE")
            mounts = conn.execute(
                "SELECT DISTINCT kb_id FROM members WHERE doc_id=? AND locator=?", (doc_id, locator)
            ).fetchall()
            removed = sum(self._detach(conn, kb, doc_id, locator=locator) for (kb,) in mounts)
            if removed:
                self._set(conn, "live", int(self._get(conn, "live", 0)) - removed)
        if removed:
            self._schedule_if_needed()
        return removed

    def has_members(self, *, kb_id, allowed_doc_ids, page_window=None):
        if self.read_only and not self.db.is_file():
            return False
        with self._open_read() as conn:
            bounds = page_window or (None, None)
            return bool(
                conn.execute(
                    """SELECT 1 FROM members WHERE kb_id=? AND doc_id IN (SELECT value FROM json_each(?))
                AND (? IS NULL OR locator BETWEEN ? AND ?) LIMIT 1""",
                    (kb_id, json.dumps(sorted(allowed_doc_ids)), bounds[0], *bounds),
                ).fetchone()
            )

    def present_members(self, *, kb_id, allowed_doc_ids, page_window=None) -> set[str]:
        """Return the subset of ``allowed_doc_ids`` present in this pool in a single SQL query."""
        if not allowed_doc_ids or (self.read_only and not self.db.is_file()):
            return set()
        with self._open_read() as conn:
            bounds = page_window or (None, None)
            rows = conn.execute(
                """SELECT DISTINCT doc_id FROM members WHERE kb_id=? AND doc_id IN (SELECT value FROM json_each(?))
                AND (? IS NULL OR locator BETWEEN ? AND ?)""",
                (kb_id, json.dumps(sorted(allowed_doc_ids)), bounds[0], *bounds),
            ).fetchall()
            return {str(row[0]) for row in rows}

    def delete_document(self, *, kb_id, doc_id):
        with open_sqlite(self.db) as conn:
            conn.execute("BEGIN IMMEDIATE")
            n = self._detach(conn, kb_id, doc_id)
            self._set(conn, "live", int(self._get(conn, "live", 0)) - n)
        if n:
            self._schedule_if_needed()
        return n

    @contextmanager
    def bulk_ingest(self):
        """Defer conversions during an import, then make the final generations searchable."""
        outer = getattr(self._bulk, "active", False)
        self._bulk.active = True
        try:
            yield self
        finally:
            self._bulk.active = outer
            if not outer:
                self._schedule_if_needed(wait=True)

    def _maintenance_needed(self, conn):
        total = conn.execute("SELECT COALESCE(SUM(rows),0) FROM files").fetchone()[0]
        highest = int(self._get(conn, "appended", 0))
        # Per-statement triggers keep fast single-page corrections O(changed rows).
        live = int(self._get(conn, "live", total))
        cutoff = int(self._get(conn, "ivf_cutoff", 0))
        small = bool(conn.execute("SELECT 1 FROM files WHERE encoding='fp16'").fetchone())
        needs_compact = total and (live / total < 0.6 or (live > FP16_LIMIT and small))
        needs_ivf = live > IVF_LIMIT and (not cutoff or highest > cutoff * 1.25)
        return needs_compact, needs_ivf

    def _schedule_if_needed(self, *, wait=False, needed=None):
        if getattr(self._bulk, "active", False):
            return
        if needed is None:
            with open_sqlite(self.db) as conn:
                needed = self._maintenance_needed(conn)
        needs_compact, needs_ivf = needed
        if not (needs_compact or needs_ivf):
            return
        key = str(self.db)
        with _PENDING_LOCK:
            current = _PENDING.get(key)
            if current is None:
                future = _PENDING[key] = Future()
        if current is not None:
            if wait:
                current.result()
                self._schedule_if_needed(wait=True)
            return

        def maintain():
            try:
                if needs_compact:
                    self.compact()
                if needs_ivf:
                    self.build_ivf()
            except Exception as exc:
                error = exc
                logging.getLogger(__name__).exception("Vector slab maintenance failed")
            else:
                error = None
            with _PENDING_LOCK:
                _PENDING.pop(key)
                if error is None:
                    future.set_result(None)
                else:
                    future.set_exception(error)

        if wait:
            maintain()
            future.result()
        else:
            threading.Thread(target=maintain, daemon=True, name="vector-slab-maintenance").start()

    def _scope(self, conn, kb_ids, allowed_doc_ids, page_window=None, excluded_pages=None):
        if not kb_ids or (allowed_doc_ids is not None and not allowed_doc_ids):
            return []
        kbs = json.dumps(sorted(set(kb_ids)))
        docs = None if allowed_doc_ids is None else json.dumps(sorted(set(allowed_doc_ids)))
        if page_window is not None or excluded_pages:
            low, high = page_window or (None, None)
            excluded = json.dumps(list(excluded_pages or []))
            selected = conn.execute(
                """SELECT DISTINCT m.slot FROM members m JOIN chunks c ON c.slot=m.slot
                WHERE c.is_deleted=0 AND m.kb_id IN (SELECT value FROM json_each(?))
                AND (? IS NULL OR m.doc_id IN (SELECT value FROM json_each(?))) AND (? IS NULL OR c.locator BETWEEN ? AND ?)
                AND NOT EXISTS (SELECT 1 FROM json_each(?) x WHERE json_extract(x.value,'$[0]')=m.doc_id AND json_extract(x.value,'$[1]')=c.locator) ORDER BY m.slot""",
                (kbs, docs, docs, low, low, high, excluded),
            )
            visible = list(_runs(row[0] for row in selected))
        else:
            visible = []
            for low, high in conn.execute(
                """SELECT low,high FROM member_ranges WHERE kb_id IN (SELECT value FROM json_each(?))
                  AND (? IS NULL OR doc_id IN (SELECT value FROM json_each(?))) ORDER BY low,high""",
                (kbs, docs, docs),
            ):
                if visible and low <= visible[-1][1] + 1:
                    visible[-1] = (visible[-1][0], max(visible[-1][1], high))
                else:
                    visible.append((low, high))
        if not visible:
            return []
        physical = iter(
            conn.execute(
                "SELECT e.first_slot,e.rows,e.first_row,e.file,f.encoding FROM extents e JOIN files f ON f.name=e.file WHERE e.first_slot<=? AND e.first_slot+e.rows>? ORDER BY first_slot",
                (visible[-1][1], visible[0][0]),
            )
        )
        extent = next(physical, None)
        out = []
        for low, high in visible:
            while extent and extent[0] + extent[1] <= low:
                extent = next(physical, None)
            while extent and extent[0] <= high:
                initial, n, offset, name, encoding = extent
                start = max(initial, low)
                end = min(initial + n - 1, high)
                if end >= start:
                    out.append((start, end - start + 1, offset + start - initial, name, encoding))
                if initial + n - 1 > high:
                    break
                extent = next(physical, None)
        return out

    def _scan(self, conn, ranges, q, limit, cutoff=0):
        import numpy as np

        result = []
        if not any(start + count - 1 > cutoff for start, count, *_ in ranges):
            return []
        work = []
        for start, count, offset, name, encoding in ranges:
            skip = max(0, cutoff - start + 1)
            if skip >= count:
                continue
            dead = np.fromiter(
                (
                    r[0]
                    for r in conn.execute(
                        "SELECT slot FROM chunks WHERE is_deleted=1 AND slot BETWEEN ? AND ?",
                        (start + skip, start + count - 1),
                    )
                ),
                dtype="int64",
            )
            for pos in range(skip, count, STRIP_ROWS):
                n = min(STRIP_ROWS, count - pos)
                work.append((start + pos, n, offset + pos, name, encoding, dead))
        # Read independent 4096-row stripes concurrently. Each request owns one of
        # two slots and shares at most 12 MiB of reusable NumPy buffers across workers.
        workers = min(6, len(work)) if sum(task[1] for task in work) > 16384 else 1

        def scan(tasks):
            part = []
            width = max(
                1,
                min(
                    STRIP_ROWS,
                    2
                    * 1024
                    * 1024
                    // max(_dtype("fp16", self.dim).itemsize, _dtype("i8s", self.dim).itemsize),
                ),
            )
            buffer = bytearray(
                width * max(_dtype("fp16", self.dim).itemsize, _dtype("i8s", self.dim).itemsize)
            )
            with ExitStack() as stack:
                handles = {}
                for start, n, offset, name, encoding, dead in tasks:
                    if name not in handles:
                        handles[name] = stack.enter_context((self.directory / name).open("rb"))
                    handle = handles[name]
                    dtype = _dtype(encoding, self.dim)
                    scores = np.empty(n, dtype="f4")
                    for pos in range(0, n, width):
                        count = min(width, n - pos)
                        raw = _strip(handle, offset + pos, count, dtype, buffer)
                        dest = scores[pos : pos + count]
                        np.einsum(
                            "ij,j->i", raw["v"], q, dtype=np.float32, casting="unsafe", out=dest
                        )
                        if encoding == "i8s":
                            dest *= raw["scale"]
                    if len(dead):
                        rejected = dead[(dead >= start) & (dead < start + n)] - start
                        scores[rejected] = -np.inf
                    part.extend(_top(scores, np.arange(start, start + n), limit))
            return part

        groups = [work[i::workers] for i in range(workers)]
        for part in _SCAN_POOL.map(scan, groups) if workers > 1 else map(scan, groups):
            result.extend(part)
        return sorted(result, key=lambda x: (-x[0], x[1]))[:limit]

    def search(
        self,
        query,
        *,
        kb_ids,
        allowed_doc_ids=None,
        top_k=10,
        page_window=None,
        excluded_pages=None,
    ):
        if top_k <= 0 or not kb_ids or allowed_doc_ids is not None and not allowed_doc_ids:
            return []
        if self.read_only and not self.db.is_file():
            return []
        q = _normalize([query], self.dim)[0]
        with _SLOTS, self._lease(), self._open_read() as conn:
            conn.execute("BEGIN")
            ranges = self._scope(conn, kb_ids, allowed_doc_ids, page_window, excluded_pages)
            if not ranges:
                return []
            cutoff = int(self._get(conn, "ivf_cutoff", 0))
            hits = []
            if cutoff and sum(r[1] for r in ranges) > IVF_LIMIT:
                from .vector_slab_ivf import query_ivf

                hits = query_ivf(self, conn, ranges, q, top_k)
            else:
                cutoff = 0
            hits += self._scan(conn, ranges, q, top_k, cutoff)
            hits = sorted(hits, key=lambda x: (-x[0], x[1]))[:top_k]
            records = dict(
                (r[0], r[1:])
                for r in conn.execute(
                    "SELECT slot,chunk_id,doc_id,kb_id,locator,metadata FROM chunks WHERE is_deleted=0 AND slot IN (SELECT value FROM json_each(?))",
                    (json.dumps([slot for _, slot in hits]),),
                )
            )
            if self._get(conn, "linked"):
                visible = conn.execute(
                    """SELECT m.slot,m.doc_id,m.kb_id FROM members m WHERE m.kb_id IN (SELECT value FROM json_each(?))
                    AND (? IS NULL OR m.doc_id IN (SELECT value FROM json_each(?))) AND m.slot IN (SELECT value FROM json_each(?)) ORDER BY m.kb_id,m.doc_id""",
                    (
                        json.dumps(sorted(kb_ids)),
                        None if allowed_doc_ids is None else 1,
                        json.dumps(sorted(allowed_doc_ids or [])),
                        json.dumps(list(records)),
                    ),
                )
                for slot, doc, kb in visible:
                    old = records[slot]
                    records[slot] = (old[0], doc, kb, *old[3:])
            return [
                SlabHit(*records[slot][:3], score, records[slot][3], json.loads(records[slot][4]))
                for score, slot in hits
                if slot in records
            ]

    def page_metadata(self, *, kb_id, doc_id, locator):
        with open_sqlite(self.db) as conn:
            return [
                json.loads(r[0])
                for r in conn.execute(
                    """SELECT c.metadata FROM chunks c JOIN members m ON m.slot=c.slot
               WHERE m.kb_id=? AND m.doc_id=? AND m.locator=? AND c.is_deleted=0 ORDER BY m.slot""",
                    (kb_id, doc_id, locator),
                )
            ]

    def metadata_for_chunks(self, *, kb_ids, allowed_doc_ids, chunk_ids):
        if self.read_only and not self.db.is_file():
            return {}
        with self._open_read() as conn:
            return {
                cid: json.loads(meta)
                for cid, meta in conn.execute(
                    """SELECT m.chunk_id,c.metadata FROM members m
                JOIN chunks c ON c.slot=m.slot WHERE c.is_deleted=0
                AND m.kb_id IN (SELECT value FROM json_each(?)) AND m.doc_id IN (SELECT value FROM json_each(?))
                AND m.chunk_id IN (SELECT value FROM json_each(?))""",
                    (
                        json.dumps(sorted(kb_ids)),
                        json.dumps(sorted(allowed_doc_ids)),
                        json.dumps(chunk_ids),
                    ),
                )
            }

    def verify_record(self, *, kb_id, doc_id):
        import numpy as np

        with self._lease(), open_sqlite(self.db) as conn:
            row = conn.execute(
                """SELECT m.slot FROM members m JOIN chunks c ON m.slot=c.slot
               WHERE m.kb_id=? AND m.doc_id=? AND c.is_deleted=0 LIMIT 1""",
                (kb_id, doc_id),
            ).fetchone()
            if not row:
                return False
            slot = row[0]
            start, rows, offset, name, encoding = conn.execute(
                """SELECT e.first_slot,e.rows,e.first_row,e.file,f.encoding FROM extents e
               JOIN files f ON e.file=f.name WHERE e.first_slot<=? ORDER BY e.first_slot DESC LIMIT 1""",
                (slot,),
            ).fetchone()
            if slot >= start + rows:
                return False
            dtype = _dtype(encoding, self.dim)
            with (self.directory / name).open("rb") as h:
                sample = _strip(h, offset + slot - start, 1, dtype, bytearray(dtype.itemsize))
                decoded = _decode(sample, np.empty((1, self.dim), dtype="f4"))
                return bool(np.isfinite(decoded).all() and np.linalg.norm(decoded) > 0)

    def compact(self):
        from .vector_slab_maintenance import compact

        return compact(self)

    def build_ivf(self):
        from .vector_slab_ivf import build_ivf

        return build_ivf(self)
