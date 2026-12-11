"""On-disk inverted lists with cosine centroids and an exact streaming append tail."""

import json
import os
import tempfile
import uuid

import numpy as np

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .vector_slab import IVF_LIMIT, _decode, _encode, _save, _strip, _top
from .vector_slab_maintenance import live_blocks


def _train(pool, conn, count, k):
    generator = np.random.default_rng(20261126)
    # Uniform ordinals avoid aliasing periodic ingestion order (e.g. topic-sharded pages).
    selected = np.sort(generator.choice(count, min(count, k * 10), replace=False))
    sample = np.empty((len(selected), pool.dim), dtype="f4")
    seen = 0
    for ids, raw, _, _, _ in live_blocks(pool, conn, 1024):
        start, end = np.searchsorted(selected, (seen, seen + len(ids)))
        if end > start:
            _decode(raw[selected[start:end] - seen], sample[start:end])
        seen += len(ids)
    centers = np.array(
        sample[generator.choice(len(sample), k, replace=False)], copy=True, order="C"
    )
    for _ in range(10):
        sums = np.zeros_like(centers)
        weights = np.zeros(k, dtype=np.int64)
        for start in range(0, len(sample), 256):
            group = sample[start : start + 256]
            labels = np.argmax(group @ centers.T, axis=1)
            np.add.at(sums, labels, group)
            weights += np.bincount(labels, minlength=k)
        active = weights > 0
        norms = np.linalg.norm(sums[active], axis=1)
        centers[active] = sums[active] / np.maximum(norms[:, None], np.finfo("f4").tiny)
    return centers


def _ivf_dtype(dim):
    return np.dtype([("id", "<i8"), ("v", "i1", (dim,)), ("scale", "<f4")])


def build_ivf(pool):
    token = uuid.uuid4().hex
    listing = pool.directory / f"{token}.ivf_lists.i8s"
    center_file = pool.directory / f"{token}.centroids.f32"
    previous = ""
    with pool._lease(), open_sqlite(pool.db, timeout=600) as conn:
        # Prepare from a consistent snapshot. Appends and page changes can proceed
        # while training, and are reconciled by slot id and the exact query tail.
        conn.execute("BEGIN")
        count = int(pool._get(conn, "live", 0))
        if count <= IVF_LIMIT:
            return 0
        cutoff = conn.execute("SELECT max(slot) FROM chunks").fetchone()[0]
        k = min(1024, int(4 * np.sqrt(count)))
        centers = _train(pool, conn, count, k)
        counts = np.zeros(k, dtype=np.int64)
        with tempfile.TemporaryFile(dir=pool.directory) as assignments:
            work = np.empty((1024, pool.dim), dtype="f4")
            for ids, raw, _, _, _ in live_blocks(pool, conn, 1024):
                features = _decode(raw, work)
                clusters = np.argmax(features @ centers.T, axis=1).astype("<u2")
                assignments.write(memoryview(clusters).cast("B"))
                counts += np.bincount(clusters, minlength=k)
            starts = np.concatenate(([0], np.cumsum(counts)[:-1]))
            positions = starts.copy()
            dtype = _ivf_dtype(pool.dim)
            assignments.seek(0)
            with listing.open("xb") as handle:
                handle.truncate(count * dtype.itemsize)
                for ids, raw, encoding, _, _ in live_blocks(pool, conn, 1024):
                    clusters = np.frombuffer(assignments.read(len(ids) * 2), dtype="<u2")
                    packed = np.empty(len(ids), dtype=dtype)
                    if encoding == "fp16":
                        raw = _encode(_decode(raw, work), "i8s")
                    packed["v"], packed["scale"], packed["id"] = raw["v"], raw["scale"], ids
                    order = np.argsort(clusters, kind="stable")
                    keys = clusters[order]
                    boundaries = np.r_[0, np.flatnonzero(np.diff(keys)) + 1, len(keys)]
                    packed = packed[order]
                    for a, b in zip(boundaries[:-1], boundaries[1:], strict=True):
                        key = keys[a]
                        handle.seek(int(positions[key]) * dtype.itemsize)
                        handle.write(memoryview(packed[a:b]).cast("B"))
                        positions[key] += b - a
                handle.flush()
                os.fsync(handle.fileno())
            _save(center_file, centers)
    # SQLite publishes the new metadata, both immutable files and their common cutoff together.
    published = False
    try:
        with open_sqlite(pool.db, timeout=120) as conn:
            conn.execute("BEGIN IMMEDIATE")
            if int(pool._get(conn, "ivf_cutoff", 0)) < cutoff:
                previous = pool._get(conn, "ivf_id")
                conn.execute("DELETE FROM ivf_toc")
                conn.executemany(
                    "INSERT INTO ivf_toc VALUES(?,?,?)",
                    ((i, int(starts[i]), int(counts[i])) for i in range(k)),
                )
                pool._set(conn, "ivf_id", token)
                pool._set(conn, "ivf_cutoff", cutoff)
                pool._set(conn, "ivf_centers", k)
                published = True
    finally:
        with pool._lease(exclusive=True):
            retire = previous if published else token
            if retire:
                for suffix in (".centroids.f32", ".ivf_lists.i8s"):
                    (pool.directory / (retire + suffix)).unlink(missing_ok=True)
    return count


def query_ivf(pool, conn, ranges, q, limit):
    token = pool._get(conn, "ivf_id")
    k = int(pool._get(conn, "ivf_centers"))
    with (pool.directory / f"{token}.centroids.f32").open("rb") as source:
        centers = np.fromfile(source, dtype="<f4", count=k * pool.dim).reshape(k, pool.dim)
    sims = np.einsum("ij,j->i", centers, q, optimize=False)
    nprobe = min(32, k)
    clusters = np.argpartition(sims, -nprobe)[-nprobe:]
    lows = np.asarray([r[0] for r in ranges], dtype=np.int64)
    highs = lows + np.asarray([r[1] for r in ranges], dtype=np.int64)
    dtype = _ivf_dtype(pool.dim)
    has_deleted = bool(conn.execute("SELECT 1 FROM chunks WHERE is_deleted=1 LIMIT 1").fetchone())
    result = []
    size = 1024
    buf = bytearray(size * dtype.itemsize)
    work = np.empty((size, pool.dim), dtype="f4")
    with (pool.directory / f"{token}.ivf_lists.i8s").open("rb") as handle:
        for key in clusters:
            start, count = conn.execute(
                "SELECT first_row,rows FROM ivf_toc WHERE list_id=?", (int(key),)
            ).fetchone()
            for pos in range(0, count, size):
                raw = _strip(handle, start + pos, min(count - pos, size), dtype, buf)
                ids = raw["id"]
                loc = np.searchsorted(lows, ids, side="right") - 1
                mask = (loc >= 0) & (ids < highs[loc])
                if not mask.any():
                    continue
                # A small tombstone index keeps the common no-deletion path cheap.
                if has_deleted:
                    invalid = [
                        x[0]
                        for x in conn.execute(
                            "SELECT slot FROM chunks WHERE is_deleted=1 AND slot IN (SELECT value FROM json_each(?))",
                            (json.dumps(ids.tolist()),),
                        )
                    ]
                    if invalid:
                        mask &= ~np.isin(ids, invalid)
                vv = work[: len(ids)]
                np.copyto(vv, raw["v"], casting="unsafe")
                scores = np.einsum("ij,j->i", vv, q, optimize=False) * raw["scale"]
                result.extend(_top(scores[mask], ids[mask], limit))
    return sorted(result, key=lambda x: (-x[0], x[1]))[:limit]
