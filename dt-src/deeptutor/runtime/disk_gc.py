"""Full-lifecycle backend disk GC and SQLite freelist compaction (ADR-A2 §3.2 & §3.3)."""

from __future__ import annotations

from contextlib import closing
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import time
from typing import Any

from deeptutor.services.storage.sqlite_conn import connect_sqlite

logger = logging.getLogger(__name__)

DAY_S = 24 * 3600
MB = 1024 * 1024
GB = 1024 * 1024 * 1024

PARSE_CACHE_SOFT_BYTES = 2 * GB
PARSE_CACHE_LOW_DISK_BYTES = 512 * MB
AI_CACHE_SOFT_BYTES = 512 * MB
PAPER_API_CACHE_SOFT_BYTES = 64 * MB
KEYFRAMES_CACHE_SOFT_BYTES = 512 * MB
KEYFRAMES_CACHE_LOW_DISK_BYTES = 128 * MB


def _dir_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    for root, _dirs, files in os.walk(path, followlinks=False):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                continue
    return total


def _is_entry_locked(entry_dir: Path) -> bool:
    """Skip parse_cache entries with an active non-blocking lock file."""
    for lock_name in (".lock", "entry.lock"):
        lock_file = entry_dir / lock_name
        if not lock_file.is_file():
            continue
        fd = -1
        try:
            fd = os.open(str(lock_file), os.O_RDWR)
            if os.name == "nt":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            return True
        finally:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
    return False


def gc_parse_cache(
    data_root: Path,
    *,
    now: float | None = None,
    quota_bytes: int = PARSE_CACHE_SOFT_BYTES,
) -> dict[str, Any]:
    now_ts = time.time() if now is None else float(now)
    cache_root = Path(data_root) / "parse_cache"
    removed_failed = 0
    removed_segments = 0
    evicted_lru = 0
    freed_bytes = 0
    if not cache_root.is_dir():
        return {
            "removed_failed": 0,
            "removed_segments": 0,
            "evicted_lru": 0,
            "freed_bytes": 0,
        }

    # 1. Remove stale .failed-* (> 24h) and orphan .mineru-segments (> 48h)
    for root, dirs, _files in os.walk(cache_root, followlinks=False):
        current = Path(root)
        keep_dirs: list[str] = []
        for name in sorted(dirs):
            target = current / name
            if target.is_symlink():
                continue
            try:
                mtime = target.stat().st_mtime
            except OSError:
                continue
            if ".failed-" in name and (now_ts - mtime) >= DAY_S:
                size = _dir_size(target)
                shutil.rmtree(target, ignore_errors=True)
                removed_failed += 1
                freed_bytes += size
                continue
            if name == ".mineru-segments" and (now_ts - mtime) >= 2 * DAY_S:
                size = _dir_size(target)
                shutil.rmtree(target, ignore_errors=True)
                removed_segments += 1
                freed_bytes += size
                continue
            keep_dirs.append(name)
        dirs[:] = keep_dirs

    # 2. Enforce soft LRU quota across top-level cache entries
    entries: list[tuple[float, int, Path]] = []
    total_bytes = 0
    for child in sorted(cache_root.iterdir()):
        if child.is_symlink() or not child.is_dir():
            continue
        size = _dir_size(child)
        total_bytes += size
        try:
            mtime = child.stat().st_mtime
        except OSError:
            mtime = 0.0
        entries.append((mtime, size, child))

    if total_bytes > quota_bytes:
        entries.sort(key=lambda item: item[0])  # oldest first
        for _mtime, size, target in entries:
            if total_bytes <= quota_bytes:
                break
            if _is_entry_locked(target):
                continue
            shutil.rmtree(target, ignore_errors=True)
            total_bytes -= size
            freed_bytes += size
            evicted_lru += 1

    return {
        "removed_failed": removed_failed,
        "removed_segments": removed_segments,
        "evicted_lru": evicted_lru,
        "freed_bytes": freed_bytes,
        "remaining_bytes": max(0, total_bytes),
    }


def gc_sqlite_incremental_vacuum(db_path: Path, *, pages: int = 512) -> dict[str, Any]:
    """Compact free pages on an owned connection, then checkpoint and optimize."""
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": True}
    before_bytes = db_path.stat().st_size
    reclaimed_pages = 0
    with closing(connect_sqlite(db_path, timeout=5.0)) as conn:
        auto_vac = int(conn.execute("PRAGMA auto_vacuum").fetchone()[0])
        freelist = int(conn.execute("PRAGMA freelist_count").fetchone()[0])
        if auto_vac == 2 and freelist > 0:
            # Some sqlite3 builds stop a column-less PRAGMA after the first
            # page even with fetchall(). executescript steps it through SQLITE_DONE.
            conn.executescript(f"PRAGMA incremental_vacuum({int(pages)});")
            after_freelist = int(conn.execute("PRAGMA freelist_count").fetchone()[0])
            reclaimed_pages = max(0, freelist - after_freelist)
        try:
            conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchall()
        except sqlite3.Error:
            pass
        try:
            conn.execute("PRAGMA optimize").fetchall()
        except sqlite3.Error:
            pass
    after_bytes = db_path.stat().st_size
    return {
        "before_bytes": before_bytes,
        "after_bytes": after_bytes,
        "reclaimed_pages": reclaimed_pages,
    }


def gc_ai_artifact_cache(
    data_root: Path,
    *,
    now: float | None = None,
    max_bytes: int = AI_CACHE_SOFT_BYTES,
    max_age_days: int = 180,
) -> dict[str, Any]:
    now_ts = time.time() if now is None else float(now)
    db_path = Path(data_root) / "user" / "workspace" / "reading" / "ai_artifact_cache.sqlite3"
    if not db_path.is_file():
        return {"deleted_rows": 0}
    deleted = 0
    cutoff = now_ts - max_age_days * DAY_S
    with closing(connect_sqlite(db_path, timeout=5.0)) as conn, conn:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        for table in (
            "page_bilingual_cache",
            "paper_five_c_cache",
            "matrix_paper_rows_v2",
            "citation_stance_edges",
        ):
            if table not in tables:
                continue
            cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            ts_col = (
                "last_accessed_at"
                if "last_accessed_at" in cols
                else (
                    "updated_at"
                    if "updated_at" in cols
                    else ("created_at" if "created_at" in cols else None)
                )
            )
            if ts_col:
                cur = conn.execute(f"DELETE FROM {table} WHERE {ts_col} < ?", (cutoff,))  # nosec B608
                deleted += max(0, cur.rowcount)
        if db_path.stat().st_size > max_bytes:
            for lru_table in (
                "page_bilingual_cache",
                "matrix_paper_rows_v2",
                "citation_stance_edges",
            ):
                if lru_table not in tables or db_path.stat().st_size <= max_bytes:
                    continue
                cols = {
                    row[1] for row in conn.execute(f"PRAGMA table_info({lru_table})").fetchall()
                }
                order_col = (
                    "last_accessed_at"
                    if "last_accessed_at" in cols
                    else (
                        "updated_at"
                        if "updated_at" in cols
                        else ("created_at" if "created_at" in cols else "rowid")
                    )
                )
                evict_limit = 200
                if lru_table == "matrix_paper_rows_v2":
                    total_rows = int(
                        conn.execute("SELECT COUNT(*) FROM matrix_paper_rows_v2").fetchone()[0]
                    )
                    if total_rows <= 0:
                        continue
                    evict_limit = max(1, min(200, total_rows // 2 if total_rows >= 2 else 1))
                cur = conn.execute(
                    f"DELETE FROM {lru_table} WHERE rowid IN ("
                    f"SELECT rowid FROM {lru_table} ORDER BY {order_col} ASC LIMIT {int(evict_limit)})"  # nosec B608
                )
                deleted += max(0, cur.rowcount)
    vac = gc_sqlite_incremental_vacuum(db_path, pages=512)
    return {"deleted_rows": deleted, **vac}


def gc_paper_api_cache(data_root: Path, *, now: float | None = None) -> dict[str, Any]:
    now_ts = time.time() if now is None else float(now)
    db_path = Path(data_root) / "user" / ".runtime" / "caches" / "paper_api_cache.sqlite3"
    if not db_path.is_file():
        return {"deleted_rows": 0}
    deleted = 0
    with closing(connect_sqlite(db_path, timeout=5.0)) as conn, conn:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_api_cache'"
        ).fetchone()
        if has_table:
            cur = conn.execute("DELETE FROM paper_api_cache WHERE expires_at < ?", (now_ts,))
            deleted += max(0, cur.rowcount)
            if db_path.stat().st_size > PAPER_API_CACHE_SOFT_BYTES:
                cur = conn.execute(
                    "DELETE FROM paper_api_cache WHERE rowid IN ("
                    "SELECT rowid FROM paper_api_cache ORDER BY fetched_at ASC LIMIT 200)"
                )
                deleted += max(0, cur.rowcount)
    vac = gc_sqlite_incremental_vacuum(db_path, pages=512)
    return {"deleted_rows": deleted, **vac}


def gc_sync_blobs(
    data_root: Path, *, now: float | None = None, grace_days: int = 7
) -> dict[str, Any]:
    """Mark-and-Sweep orphan sync_blobs older than 7 days when unreferenced by pocket_captures."""
    now_ts = time.time() if now is None else float(now)
    blobs_dir = Path(data_root) / "user" / "sync_blobs"
    if not blobs_dir.is_dir():
        return {"removed": 0, "freed_bytes": 0}
    # Respect active sync/backup locks
    if (Path(data_root) / "user" / ".runtime" / "sync.lock").exists():
        return {"removed": 0, "freed_bytes": 0, "skipped": "sync_active"}
    referenced: set[str] = set()
    sync_db = Path(data_root) / "user" / "deterministic_sync.sqlite3"
    if sync_db.is_file():
        try:
            with closing(
                connect_sqlite(sync_db.resolve().as_uri() + "?mode=ro", uri=True, timeout=5.0)
            ) as conn:
                if conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='pocket_captures'"
                ).fetchone():
                    for (digest,) in conn.execute(
                        "SELECT DISTINCT blob_sha256 FROM pocket_captures WHERE blob_sha256 != ''"
                    ).fetchall():
                        referenced.add(str(digest).lower())
        except sqlite3.Error:
            return {"removed": 0, "freed_bytes": 0, "skipped": "db_unreadable"}

    removed = 0
    freed = 0
    cutoff = now_ts - grace_days * DAY_S
    for item in blobs_dir.rglob("*"):
        if not item.is_file() or item.is_symlink():
            continue
        stem = item.stem.lower()
        if stem in referenced:
            continue
        try:
            st = item.stat()
        except OSError:
            continue
        if st.st_mtime < cutoff:
            try:
                item.unlink()
                removed += 1
                freed += st.st_size
            except OSError:
                continue
    return {"removed": removed, "freed_bytes": freed}


def gc_staging_and_backups(home: Path, *, now: float | None = None) -> dict[str, Any]:
    now_ts = time.time() if now is None else float(now)
    home = Path(home)
    removed_stage = 0
    removed_pre_restore = 0
    removed_runtime = 0

    stage_root = home / ".backup-stage"
    if stage_root.is_dir():
        for child in sorted(stage_root.iterdir()):
            try:
                if now_ts - child.stat().st_mtime >= 6 * 3600:
                    shutil.rmtree(child, ignore_errors=True)
                    removed_stage += 1
            except OSError:
                continue

    backups_root = home / "backups"
    if backups_root.is_dir():
        pre_restores = sorted(
            [p for p in backups_root.iterdir() if p.is_dir() and p.name.startswith("pre-restore-")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for idx, path in enumerate(pre_restores):
            try:
                if idx >= 1 or (now_ts - path.stat().st_mtime) >= 14 * DAY_S:
                    shutil.rmtree(path, ignore_errors=True)
                    removed_pre_restore += 1
            except OSError:
                continue

    runtime_dir = home / "data" / "user" / "runtime"
    if runtime_dir.is_dir():
        for child in sorted(runtime_dir.iterdir()):
            try:
                if (now_ts - child.stat().st_mtime) >= 7 * DAY_S:
                    if child.is_dir():
                        shutil.rmtree(child, ignore_errors=True)
                    else:
                        child.unlink(missing_ok=True)
                    removed_runtime += 1
            except OSError:
                continue

    return {
        "removed_stage": removed_stage,
        "removed_pre_restore": removed_pre_restore,
        "removed_runtime": removed_runtime,
    }


def gc_video_keyframes_cache(
    data_root: Path,
    *,
    now: float | None = None,
    quota_bytes: int = KEYFRAMES_CACHE_SOFT_BYTES,
    max_age_days: int = 90,
) -> dict[str, Any]:
    """V2-P2 §4.1 & D-VID-3: Evict stale/over-quota auto-board frames while strictly preserving
    pinned, archived, card-linked, and user-captured frames."""
    import json

    from deeptutor.services.file_io import atomic_write_json

    now_ts = time.time() if now is None else float(now)
    cutoff = now_ts - max_age_days * DAY_S
    roots = [
        Path(data_root) / "user" / "workspace" / "reading",
        Path(data_root) / "reading",
    ]
    seen_kf_dirs: set[Path] = set()
    kf_dirs: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            kf = child / "keyframes"
            if kf.is_dir() and not kf.is_symlink():
                res = kf.resolve()
                if res not in seen_kf_dirs:
                    seen_kf_dirs.add(res)
                    kf_dirs.append(kf)

    evicted_ttl = 0
    evicted_lru = 0
    freed_bytes = 0
    # Collect evictable auto-board frames across all lecture materials
    evictable: list[tuple[float, int, Path, str]] = []  # (mtime, size, kf_dir, frame_id)
    total_auto_bytes = 0

    def _frame_files(kf_dir: Path, row: dict[str, Any]) -> list[Path]:
        files: list[Path] = []
        for k in ("filename", "full_filename"):
            name = str(row.get(k) or "").strip()
            if name:
                p = kf_dir / name
                if p.is_file() and p not in files:
                    files.append(p)
        return files

    def _is_protected(row: dict[str, Any]) -> bool:
        return bool(
            row.get("pinned")
            or row.get("archived")
            or row.get("card_linked")
            or str(row.get("kind") or "") != "auto_board"
        )

    dir_payloads: dict[Path, dict[str, Any]] = {}
    dirty_dirs: set[Path] = set()

    for kf_dir in kf_dirs:
        idx_path = kf_dir / "keyframes.json"
        if not idx_path.is_file():
            continue
        try:
            payload = json.loads(idx_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        items = list(payload.get("items") or [])
        kept: list[dict[str, Any]] = []
        for row in items:
            if not isinstance(row, dict):
                continue
            files = _frame_files(kf_dir, row)
            size = sum(p.stat().st_size for p in files if p.is_file())
            if _is_protected(row):
                kept.append(row)
                continue
            created = float(row.get("created_at") or 0.0)
            if created <= 0 and files:
                try:
                    created = max(p.stat().st_mtime for p in files)
                except OSError:
                    created = now_ts
            if created < cutoff:
                for p in files:
                    p.unlink(missing_ok=True)
                freed_bytes += size
                evicted_ttl += 1
                dirty_dirs.add(kf_dir)
                continue
            kept.append(row)
            total_auto_bytes += size
            evictable.append((created, size, kf_dir, str(row.get("id") or "")))
        payload["items"] = kept
        dir_payloads[kf_dir] = payload

    if total_auto_bytes > quota_bytes:
        evictable.sort(key=lambda entry: entry[0])  # oldest first
        to_remove: dict[Path, set[str]] = {}
        for _ts, size, kf_dir, frame_id in evictable:
            if total_auto_bytes <= quota_bytes:
                break
            to_remove.setdefault(kf_dir, set()).add(frame_id)
            total_auto_bytes -= size
            freed_bytes += size
            evicted_lru += 1
            dirty_dirs.add(kf_dir)
        for kf_dir, dead_ids in to_remove.items():
            payload = dir_payloads[kf_dir]
            survivors: list[dict[str, Any]] = []
            for row in payload.get("items") or []:
                if str(row.get("id") or "") in dead_ids:
                    for p in _frame_files(kf_dir, row):
                        p.unlink(missing_ok=True)
                else:
                    survivors.append(row)
            payload["items"] = survivors

    for kf_dir in dirty_dirs:
        payload = dir_payloads.get(kf_dir)
        if payload is not None:
            payload["updated_at"] = now_ts
            atomic_write_json(kf_dir / "keyframes.json", payload)

    return {
        "evicted_ttl": evicted_ttl,
        "evicted_lru": evicted_lru,
        "freed_bytes": freed_bytes,
        "remaining_auto_bytes": max(0, total_auto_bytes),
    }


def run_backend_disk_gc(
    home: Path,
    *,
    low_disk: bool = False,
    now: float | None = None,
    parse_cache_quota_bytes: int | None = None,
) -> dict[str, Any]:
    home = Path(home)
    data_root = home / "data"
    quota = (
        parse_cache_quota_bytes
        if parse_cache_quota_bytes is not None
        else (PARSE_CACHE_LOW_DISK_BYTES if low_disk else PARSE_CACHE_SOFT_BYTES)
    )
    kf_quota = KEYFRAMES_CACHE_LOW_DISK_BYTES if low_disk else KEYFRAMES_CACHE_SOFT_BYTES
    results = {
        "parse_cache": gc_parse_cache(data_root, now=now, quota_bytes=quota),
        "ai_artifact_cache": gc_ai_artifact_cache(data_root, now=now),
        "paper_api_cache": gc_paper_api_cache(data_root, now=now),
        "video_keyframes": gc_video_keyframes_cache(data_root, now=now, quota_bytes=kf_quota),
        "sync_blobs": gc_sync_blobs(data_root, now=now),
        "staging": gc_staging_and_backups(home, now=now),
        "vacuumed_dbs": 0,
    }
    if data_root.is_dir():
        for db_path in data_root.rglob("*"):
            if not db_path.is_file() or db_path.suffix.lower() not in {
                ".sqlite3",
                ".sqlite",
                ".db",
            }:
                continue
            if any(part in {"parse_cache", ".quarantine", "backups"} for part in db_path.parts):
                continue
            try:
                info = gc_sqlite_incremental_vacuum(db_path, pages=512)
                if info.get("reclaimed_pages", 0) > 0:
                    results["vacuumed_dbs"] += 1
            except sqlite3.Error:
                continue
    return results
