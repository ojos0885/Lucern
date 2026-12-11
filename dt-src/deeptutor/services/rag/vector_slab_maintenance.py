"""Stream live rows into a new generation and retire old files after the reader barrier."""

import os
import uuid

import numpy as np

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .vector_slab import FP16_LIMIT, STRIP_ROWS, _dtype, _encode, _strip


def live_blocks(pool, conn, rows=STRIP_ROWS):
    capacity = max(_dtype("fp16", pool.dim).itemsize, _dtype("i8s", pool.dim).itemsize)
    buf = bytearray(rows * capacity)
    for (
        start,
        count,
        offset,
        name,
        encoding,
        kb,
        doc,
    ) in conn.execute("""SELECT e.first_slot,e.rows,e.first_row,e.file,f.encoding,e.kb_id,e.doc_id
            FROM extents e JOIN files f ON f.name=e.file ORDER BY e.first_slot"""):
        dtype = _dtype(encoding, pool.dim)
        with (pool.directory / name).open("rb") as handle:
            for pos in range(0, count, rows):
                n = min(rows, count - pos)
                low = start + pos
                raw = _strip(handle, offset + pos, n, dtype, buf)
                dead = np.fromiter(
                    (
                        r[0] - low
                        for r in conn.execute(
                            "SELECT slot FROM chunks WHERE slot BETWEEN ? AND ? AND is_deleted=1",
                            (low, low + n - 1),
                        )
                    ),
                    dtype=np.int64,
                )
                ids = np.arange(low, low + n, dtype=np.int64)
                if len(dead):
                    use = np.ones(n, dtype=bool)
                    use[dead] = False
                    ids, raw = ids[use], raw[use]
                if len(ids):
                    yield ids, raw, encoding, kb, doc


def compact(pool):
    token = uuid.uuid4().hex
    with pool._lease(), open_sqlite(pool.db, timeout=120) as conn:
        conn.execute("BEGIN IMMEDIATE")
        live = int(pool._get(conn, "live", 0))
        encoding = "fp16" if live <= FP16_LIMIT else "i8s"
        old = [r[0] for r in conn.execute("SELECT name FROM files")]
        if not old:
            return 0
        name = f"vectors-{token}.{encoding}"
        temp = pool.directory / f"{name}.tmp"
        offset = 0
        conn.execute("CREATE TEMP TABLE next_extents AS SELECT * FROM extents WHERE 0")
        try:
            with temp.open("xb") as out:
                for ids, raw, old_encoding, kb, doc in live_blocks(pool, conn):
                    if old_encoding != encoding:
                        work = np.asarray(raw["v"], dtype=np.float32)
                        if old_encoding == "i8s":
                            work *= raw["scale"][:, None]
                        raw = _encode(work, encoding)
                    out.write(memoryview(np.ascontiguousarray(raw)).cast("B"))
                    edges = np.r_[0, np.flatnonzero(np.diff(ids) != 1) + 1, len(ids)]
                    conn.executemany(
                        "INSERT INTO next_extents VALUES(?,?,?,?,?,?)",
                        (
                            (int(ids[a]), int(b - a), int(offset + a), name, kb, doc)
                            for a, b in zip(edges[:-1], edges[1:], strict=True)
                        ),
                    )
                    offset += len(ids)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temp, pool.directory / name)
            conn.execute("DELETE FROM extents")
            conn.execute("DELETE FROM files")
            conn.execute("INSERT INTO files VALUES(?,?,?)", (name, encoding, offset))
            conn.execute("INSERT INTO extents SELECT * FROM next_extents")
            conn.execute("DELETE FROM chunks WHERE is_deleted=1")
        finally:
            temp.unlink(missing_ok=True)
    # Old queries have a WAL snapshot referring to the original immutable files.
    with pool._lease(exclusive=True):
        for path in old:
            (pool.directory / path).unlink(missing_ok=True)
    return offset
