"""Local zero-data-loss 7-snapshot Rolling Time Machine backed by SQLite online backup.

Uses ``sqlite3.Connection.backup()`` for non-blocking hot snapshots (zero write-lock
table freezes), maintains a rolling vault of the latest 7 verified snapshots with
timestamps and per-table record counts, verifies SHA-256 + ``PRAGMA integrity_check``
before any rollback, and ALWAYS captures an emergency ``pre-restore`` snapshot of the
active database before restoring (preventing secondary data loss even when recovering
from a corrupted live database).
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from typing import Any
import uuid

DEFAULT_MAX_SNAPSHOTS = 7
DEFAULT_MAX_EMERGENCY_SNAPSHOTS = 5
DEFAULT_LOCK_TIMEOUT_SECONDS = 5.0
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SQLITE_MAGIC = b"SQLite format 3\x00"


class TimeMachineError(RuntimeError):
    """Base error raised by the Rolling Time Machine."""


class SnapshotNotFoundError(TimeMachineError):
    """Raised when a requested snapshot ID does not exist."""


class SnapshotIntegrityError(TimeMachineError):
    """Raised when a snapshot fails SHA-256 or SQLite integrity verification."""


@dataclass(frozen=True, slots=True)
class SnapshotRecord:
    snapshot_id: str
    filename: str
    path: Path
    created_at: float
    created_at_ns: int
    created_at_iso: str
    size_bytes: int
    sha256: str
    trigger: str
    is_emergency: bool
    record_counts: dict[str, int] = field(default_factory=dict)
    total_records: int = 0
    integrity_ok: bool = True
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "filename": self.filename,
            "path": str(self.path),
            "created_at": self.created_at,
            "created_at_ns": self.created_at_ns,
            "created_at_iso": self.created_at_iso,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "trigger": self.trigger,
            "is_emergency": self.is_emergency,
            "record_counts": dict(self.record_counts),
            "total_records": self.total_records,
            "integrity_ok": self.integrity_ok,
            "note": self.note,
        }

    @classmethod
    def from_meta(cls, meta: dict[str, Any], snapshot_path: Path) -> SnapshotRecord:
        counts_raw = meta.get("record_counts") or {}
        counts = {str(k): int(v) for k, v in counts_raw.items()}
        created_at = float(meta.get("created_at", 0.0))
        created_at_ns = int(meta.get("created_at_ns", int(created_at * 1_000_000_000)))
        created_iso = str(
            meta.get("created_at_iso")
            or datetime.fromtimestamp(created_at, tz=timezone.utc).isoformat()
        )
        return cls(
            snapshot_id=str(meta["snapshot_id"]),
            filename=str(meta.get("filename") or snapshot_path.name),
            path=snapshot_path,
            created_at=created_at,
            created_at_ns=created_at_ns,
            created_at_iso=created_iso,
            size_bytes=int(meta.get("size_bytes", snapshot_path.stat().st_size if snapshot_path.exists() else 0)),
            sha256=str(meta.get("sha256") or ""),
            trigger=str(meta.get("trigger") or "auto"),
            is_emergency=bool(meta.get("is_emergency", False)),
            record_counts=counts,
            total_records=int(meta.get("total_records", sum(counts.values()))),
            integrity_ok=bool(meta.get("integrity_ok", True)),
            note=str(meta.get("note") or ""),
        )


@dataclass(frozen=True, slots=True)
class SnapshotVerification:
    ok: bool
    snapshot_id: str
    sha256_ok: bool
    integrity_ok: bool
    problems: tuple[str, ...] = ()
    record_counts: dict[str, int] = field(default_factory=dict)
    total_records: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "snapshot_id": self.snapshot_id,
            "sha256_ok": self.sha256_ok,
            "integrity_ok": self.integrity_ok,
            "problems": list(self.problems),
            "record_counts": dict(self.record_counts),
            "total_records": self.total_records,
        }


@dataclass(frozen=True, slots=True)
class RestoreReport:
    ok: bool
    restored_from: SnapshotRecord
    pre_restore_snapshot: SnapshotRecord | None
    integrity_ok: bool
    record_counts: dict[str, int]
    total_records: int
    dry_run: bool = False
    recovered_from_corrupt_live_db: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "restored_from": self.restored_from.to_dict(),
            "pre_restore_snapshot": self.pre_restore_snapshot.to_dict() if self.pre_restore_snapshot else None,
            "integrity_ok": self.integrity_ok,
            "record_counts": dict(self.record_counts),
            "total_records": self.total_records,
            "dry_run": self.dry_run,
            "recovered_from_corrupt_live_db": self.recovered_from_corrupt_live_db,
        }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _looks_like_sqlite_file(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size < len(_SQLITE_MAGIC):
            return False
        with path.open("rb") as fh:
            return fh.read(len(_SQLITE_MAGIC)) == _SQLITE_MAGIC
    except OSError:
        return False


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _is_sqlite_lock_error(exc: sqlite3.Error) -> bool:
    msg = str(exc).lower()
    return "locked" in msg or "busy" in msg


def _inspect_sqlite_db(
    db_path: Path,
    *,
    read_only: bool = True,
    timeout: float = DEFAULT_LOCK_TIMEOUT_SECONDS,
    raise_on_lock: bool = False,
) -> tuple[bool, list[str], dict[str, int]]:
    """Run ``PRAGMA integrity_check`` and collect per-table row counts."""
    if not _looks_like_sqlite_file(db_path):
        return False, ["File is not a valid SQLite 3 database header"], {}
    bounded_timeout = max(0.05, float(timeout))
    problems: list[str] = []
    counts: dict[str, int] = {}
    try:
        if read_only:
            uri = db_path.resolve().as_uri() + "?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=bounded_timeout)
        else:
            conn = sqlite3.connect(str(db_path), timeout=bounded_timeout)
        with closing(conn):
            conn.execute(f"PRAGMA busy_timeout={max(50, int(bounded_timeout * 1000))}")
            rows = conn.execute("PRAGMA integrity_check").fetchall()
            if not rows or [str(r[0]).lower() for r in rows] != ["ok"]:
                problems.append(f"SQLite integrity_check failed: {[r[0] for r in rows][:5]}")
                return False, problems, {}
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
            for (table_name,) in tables:
                tname = str(table_name)
                try:
                    cnt = conn.execute(f"SELECT COUNT(*) FROM {_quote_ident(tname)}").fetchone()[0]
                    counts[tname] = int(cnt)
                except sqlite3.Error as exc:
                    if raise_on_lock and _is_sqlite_lock_error(exc):
                        raise TimeMachineError(
                            f"SQLite inspection timed out after {bounded_timeout:.2f}s waiting for database lock: {exc}"
                        ) from exc
                    problems.append(f"Failed counting rows in table {tname!r}: {exc}")
    except sqlite3.Error as exc:
        if raise_on_lock and _is_sqlite_lock_error(exc):
            raise TimeMachineError(
                f"SQLite inspection timed out after {bounded_timeout:.2f}s waiting for database lock: {exc}"
            ) from exc
        problems.append(f"SQLite open/check failed: {exc}")
        return False, problems, {}
    return len(problems) == 0, problems, counts


def _sqlite_online_backup(
    src_path: Path,
    dst_path: Path,
    *,
    pages: int = 256,
    sleep: float = 0.005,
    timeout: float = DEFAULT_LOCK_TIMEOUT_SECONDS,
    seal_delete_journal: bool = True,
    read_only_src: bool = False,
) -> None:
    """Perform a non-blocking hot copy using ``sqlite3.Connection.backup()`` with a bounded lock deadline."""
    if not src_path.is_file():
        raise TimeMachineError(f"Source SQLite database does not exist: {src_path}")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    bounded_timeout = max(0.05, float(timeout))
    deadline = time.monotonic() + bounded_timeout

    def _progress(_status: int, _remaining: int, _total: int) -> None:
        if time.monotonic() > deadline:
            raise TimeMachineError(
                f"SQLite backup timed out after {bounded_timeout:.2f}s waiting for database lock"
            )

    try:
        src_conn = (
            sqlite3.connect(src_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=bounded_timeout)
            if read_only_src
            else sqlite3.connect(str(src_path), timeout=bounded_timeout)
        )
        with closing(src_conn):
            with closing(sqlite3.connect(str(dst_path), timeout=bounded_timeout)) as dst_conn:
                src_conn.backup(dst_conn, pages=pages, progress=_progress, sleep=sleep)
                dst_conn.commit()
                if seal_delete_journal:
                    try:
                        dst_conn.execute("PRAGMA journal_mode=DELETE")
                    except sqlite3.Error:
                        pass
                else:
                    try:
                        dst_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    except sqlite3.Error:
                        pass
    except TimeMachineError:
        raise
    except sqlite3.Error as exc:
        if _is_sqlite_lock_error(exc):
            raise TimeMachineError(
                f"SQLite backup timed out after {bounded_timeout:.2f}s waiting for database lock: {exc}"
            ) from exc
        raise TimeMachineError(f"SQLite online backup failed: {exc}") from exc

    if seal_delete_journal:
        # Clean any transient sidecar files on destination snapshot so snapshot is self-contained.
        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{dst_path}{suffix}")
            if sidecar.exists():
                sidecar.unlink(missing_ok=True)


class RollingTimeMachine:
    """Zero-lock local SQLite snapshot vault with 7-slot rolling retention & safe rollback."""

    def __init__(
        self,
        db_path: str | Path,
        vault_dir: str | Path,
        *,
        max_snapshots: int = DEFAULT_MAX_SNAPSHOTS,
        max_emergency_snapshots: int = DEFAULT_MAX_EMERGENCY_SNAPSHOTS,
        lock_timeout: float = DEFAULT_LOCK_TIMEOUT_SECONDS,
    ) -> None:
        if max_snapshots < 1:
            raise ValueError("max_snapshots must be >= 1")
        if max_emergency_snapshots < 1:
            raise ValueError("max_emergency_snapshots must be >= 1")
        if lock_timeout <= 0:
            raise ValueError("lock_timeout must be > 0")
        self.db_path = Path(db_path).resolve()
        self.vault_dir = Path(vault_dir).resolve()
        self.emergency_dir = self.vault_dir / "emergency"
        self.max_snapshots = int(max_snapshots)
        self.max_emergency_snapshots = int(max_emergency_snapshots)
        self.lock_timeout = float(lock_timeout)
        self._lock = threading.RLock()
        self._seq = 0
        self._last_ns = 0
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        self.emergency_dir.mkdir(parents=True, exist_ok=True)

    def _next_snapshot_id(self, prefix: str) -> tuple[str, float, int, str]:
        now_ns = max(time.time_ns(), self._last_ns + 1)
        self._last_ns = now_ns
        now_s = now_ns / 1_000_000_000.0
        self._seq += 1
        dt = datetime.fromtimestamp(now_s, tz=timezone.utc)
        stamp = dt.strftime("%Y%m%dT%H%M%SZ")
        sid = f"{prefix}-{stamp}-{self._seq:06d}-{uuid.uuid4().hex[:6]}"
        return sid, now_s, now_ns, dt.isoformat()

    def _meta_path_for(self, snapshot_path: Path) -> Path:
        return snapshot_path.with_suffix(snapshot_path.suffix + ".meta.json")

    def _safe_resolve_snapshot(self, snapshot_id: str) -> tuple[Path, Path]:
        clean = str(snapshot_id or "").strip()
        if not clean or not _SAFE_ID_RE.fullmatch(clean) or ".." in clean:
            raise SnapshotIntegrityError(f"Invalid snapshot_id: {snapshot_id!r}")
        for base_dir in (self.vault_dir, self.emergency_dir):
            resolved_base = base_dir.resolve()
            for ext in (".sqlite3", ".db.bak"):
                raw_candidate = base_dir / f"{clean}{ext}"
                if raw_candidate.is_symlink():
                    continue
                candidate = raw_candidate.resolve()
                if candidate.parent != resolved_base or not candidate.is_file():
                    continue
                raw_meta = self._meta_path_for(raw_candidate)
                if raw_meta.is_symlink():
                    continue
                meta_resolved = raw_meta.resolve()
                if meta_resolved.parent != resolved_base:
                    continue
                return candidate, meta_resolved
        raise SnapshotNotFoundError(f"Snapshot {clean!r} not found in vault")

    def _read_records_in_dir(self, directory: Path, *, is_emergency: bool) -> list[SnapshotRecord]:
        if not directory.is_dir():
            return []
        records: list[SnapshotRecord] = []
        resolved_dir = directory.resolve()
        for meta_file in directory.glob("*.meta.json"):
            if meta_file.is_symlink():
                continue
            try:
                raw = json.loads(meta_file.read_text(encoding="utf-8"))
                snap_name = str(raw.get("filename") or "")
                raw_snap = directory / snap_name
                if raw_snap.is_symlink():
                    continue
                snap_path = raw_snap.resolve()
                if snap_path.parent != resolved_dir or not snap_path.is_file():
                    continue
                raw["is_emergency"] = is_emergency
                records.append(SnapshotRecord.from_meta(raw, snap_path))
            except (OSError, ValueError, KeyError, TypeError):
                continue
        records.sort(key=lambda r: (r.created_at_ns, r.snapshot_id), reverse=True)
        return records

    def _prune_dir(self, directory: Path, *, keep: int, is_emergency: bool, protected_ids: set[str] | None = None) -> list[str]:
        protected = protected_ids or set()
        records = self._read_records_in_dir(directory, is_emergency=is_emergency)
        pruned: list[str] = []
        kept_count = 0
        for rec in records:
            if rec.snapshot_id in protected:
                kept_count += 1
                continue
            if kept_count < keep:
                kept_count += 1
                continue
            meta_path = self._meta_path_for(rec.path)
            rec.path.unlink(missing_ok=True)
            meta_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                Path(f"{rec.path}{suffix}").unlink(missing_ok=True)
            pruned.append(rec.snapshot_id)
        return pruned

    def _write_index(self) -> None:
        regular = self._read_records_in_dir(self.vault_dir, is_emergency=False)
        emergency = self._read_records_in_dir(self.emergency_dir, is_emergency=True)
        payload = {
            "schema_version": "rolling_time_machine_v1",
            "db_name": self.db_path.name,
            "max_snapshots": self.max_snapshots,
            "updated_at": time.time(),
            "snapshots": [r.to_dict() for r in regular],
            "emergency_snapshots": [r.to_dict() for r in emergency],
        }
        _atomic_write_json(self.vault_dir / "index.json", payload)

    def create_snapshot(
        self,
        *,
        trigger: str = "auto",
        note: str = "",
        protected_ids: set[str] | None = None,
        lock_timeout: float | None = None,
    ) -> SnapshotRecord:
        """Create a verified hot snapshot via ``sqlite3.Connection.backup()`` and enforce 7-slot rolling retention."""
        with self._lock:
            if not self.db_path.is_file():
                raise TimeMachineError(f"Source database does not exist: {self.db_path}")

            is_emergency = trigger.startswith("pre-restore")
            target_dir = self.emergency_dir if is_emergency else self.vault_dir
            prefix = "pre-restore" if is_emergency else "snap"
            sid, created_at, created_at_ns, created_iso = self._next_snapshot_id(prefix)
            final_path = target_dir / f"{sid}.sqlite3"
            tmp_path = target_dir / f".{sid}.{uuid.uuid4().hex[:6]}.tmp"
            effective_timeout = self.lock_timeout if lock_timeout is None else float(lock_timeout)

            try:
                _sqlite_online_backup(self.db_path, tmp_path, timeout=effective_timeout)
                integrity_ok, problems, counts = _inspect_sqlite_db(tmp_path, read_only=True)
                if not integrity_ok:
                    raise SnapshotIntegrityError(
                        f"Newly captured snapshot failed integrity check: {'; '.join(problems)}"
                    )
                digest = _sha256_file(tmp_path)
                size_bytes = tmp_path.stat().st_size
                os.replace(tmp_path, final_path)
            finally:
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)

            record = SnapshotRecord(
                snapshot_id=sid,
                filename=final_path.name,
                path=final_path,
                created_at=created_at,
                created_at_ns=created_at_ns,
                created_at_iso=created_iso,
                size_bytes=size_bytes,
                sha256=digest,
                trigger=trigger,
                is_emergency=is_emergency,
                record_counts=counts,
                total_records=sum(counts.values()),
                integrity_ok=True,
                note=str(note or ""),
            )
            _atomic_write_json(self._meta_path_for(final_path), record.to_dict())

            if is_emergency:
                self._prune_dir(
                    self.emergency_dir,
                    keep=self.max_emergency_snapshots,
                    is_emergency=True,
                    protected_ids=protected_ids,
                )
            else:
                self._prune_dir(
                    self.vault_dir,
                    keep=self.max_snapshots,
                    is_emergency=False,
                    protected_ids=protected_ids,
                )
            self._write_index()
            return record

    def _capture_corrupt_live_forensic_backup(
        self,
        note: str = "",
        *,
        protected_ids: set[str] | None = None,
    ) -> SnapshotRecord | None:
        """If the live DB is unreadable/corrupt, preserve its raw bytes before restoring."""
        if not self.db_path.is_file():
            return None
        sid, created_at, created_at_ns, created_iso = self._next_snapshot_id("pre-restore-corrupt")
        final_path = self.emergency_dir / f"{sid}.db.bak"
        tmp_path = self.emergency_dir / f".{sid}.tmp"
        try:
            shutil.copy2(self.db_path, tmp_path)
            digest = _sha256_file(tmp_path)
            size_bytes = tmp_path.stat().st_size
            os.replace(tmp_path, final_path)
            # Preserve any WAL/SHM sidecars forensically before rollback removes them.
            for suffix in ("-wal", "-shm"):
                src_sidecar = Path(f"{self.db_path}{suffix}")
                if src_sidecar.is_file():
                    try:
                        shutil.copy2(src_sidecar, Path(f"{final_path}{suffix}"))
                    except OSError:
                        pass
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

        record = SnapshotRecord(
            snapshot_id=sid,
            filename=final_path.name,
            path=final_path,
            created_at=created_at,
            created_at_ns=created_at_ns,
            created_at_iso=created_iso,
            size_bytes=size_bytes,
            sha256=digest,
            trigger="pre-restore-corrupt",
            is_emergency=True,
            record_counts={},
            total_records=0,
            integrity_ok=False,
            note=note or "Forensic raw backup of corrupted live DB before rollback",
        )
        _atomic_write_json(self._meta_path_for(final_path), record.to_dict())
        self._prune_dir(
            self.emergency_dir,
            keep=self.max_emergency_snapshots,
            is_emergency=True,
            protected_ids=protected_ids,
        )
        self._write_index()
        return record

    def list_snapshots(self, *, include_emergency: bool = False) -> list[SnapshotRecord]:
        """Return snapshots newest-first (regular rolling vault capped at ``max_snapshots``)."""
        with self._lock:
            regular = self._read_records_in_dir(self.vault_dir, is_emergency=False)
            if not include_emergency:
                return regular
            emergency = self._read_records_in_dir(self.emergency_dir, is_emergency=True)
            combined = regular + emergency
            combined.sort(key=lambda r: (r.created_at_ns, r.snapshot_id), reverse=True)
            return combined

    def list_emergency_snapshots(self) -> list[SnapshotRecord]:
        with self._lock:
            return self._read_records_in_dir(self.emergency_dir, is_emergency=True)

    def verify_snapshot(self, snapshot_id: str) -> SnapshotVerification:
        """Verify SHA-256 digest and SQLite ``PRAGMA integrity_check`` for a snapshot."""
        with self._lock:
            snap_path, meta_path = self._safe_resolve_snapshot(snapshot_id)
            problems: list[str] = []
            expected_sha = ""
            if meta_path.is_file():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    expected_sha = str(meta.get("sha256") or "")
                except (OSError, ValueError) as exc:
                    problems.append(f"Corrupt metadata file: {exc}")
            else:
                problems.append("Missing snapshot metadata sidecar")

            actual_sha = _sha256_file(snap_path)
            sha_ok = bool(expected_sha) and actual_sha == expected_sha
            if not sha_ok:
                problems.append(
                    f"SHA-256 mismatch: expected {expected_sha or '<missing>'}, got {actual_sha}"
                )

            integrity_ok, sqlite_problems, counts = _inspect_sqlite_db(snap_path, read_only=True)
            problems.extend(sqlite_problems)
            return SnapshotVerification(
                ok=sha_ok and integrity_ok and len(problems) == 0,
                snapshot_id=snapshot_id,
                sha256_ok=sha_ok,
                integrity_ok=integrity_ok,
                problems=tuple(problems),
                record_counts=counts,
                total_records=sum(counts.values()),
            )

    def restore_snapshot(
        self,
        snapshot_id: str,
        *,
        dry_run: bool = False,
        lock_timeout: float | None = None,
    ) -> RestoreReport:
        """Verify snapshot integrity, capture ``pre-restore`` emergency backup, then safely roll back."""
        with self._lock:
            effective_timeout = self.lock_timeout if lock_timeout is None else float(lock_timeout)
            verification = self.verify_snapshot(snapshot_id)
            if not verification.ok:
                raise SnapshotIntegrityError(
                    f"Refusing to restore snapshot {snapshot_id!r}: {'; '.join(verification.problems)}"
                )

            snap_path, meta_path = self._safe_resolve_snapshot(snapshot_id)
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            target_record = SnapshotRecord.from_meta(meta, snap_path)

            if dry_run:
                with tempfile.TemporaryDirectory(prefix="lucern-tm-drill-") as tmpdir:
                    drill_db = Path(tmpdir) / self.db_path.name
                    _sqlite_online_backup(
                        snap_path,
                        drill_db,
                        timeout=effective_timeout,
                        read_only_src=True,
                    )
                    ok, problems, counts = _inspect_sqlite_db(
                        drill_db,
                        read_only=True,
                        timeout=effective_timeout,
                    )
                    if not ok:
                        raise SnapshotIntegrityError(
                            f"Restore drill failed integrity check: {'; '.join(problems)}"
                        )
                    return RestoreReport(
                        ok=True,
                        restored_from=target_record,
                        pre_restore_snapshot=None,
                        integrity_ok=True,
                        record_counts=counts,
                        total_records=sum(counts.values()),
                        dry_run=True,
                        recovered_from_corrupt_live_db=False,
                    )

            # Step 1: Always protect current live DB with a pre-restore emergency snapshot.
            recovered_from_corrupt = False
            pre_restore_snap: SnapshotRecord | None = None
            if self.db_path.is_file():
                live_ok, _live_problems, _live_counts = _inspect_sqlite_db(
                    self.db_path,
                    read_only=True,
                    timeout=effective_timeout,
                    raise_on_lock=True,
                )
                if live_ok:
                    pre_restore_snap = self.create_snapshot(
                        trigger="pre-restore",
                        note=f"Automatic emergency backup before restoring {snapshot_id}",
                        protected_ids={snapshot_id},
                        lock_timeout=effective_timeout,
                    )
                else:
                    recovered_from_corrupt = True
                    pre_restore_snap = self._capture_corrupt_live_forensic_backup(
                        note=f"Forensic backup of corrupted live DB before restoring {snapshot_id}",
                        protected_ids={snapshot_id},
                    )

            # Step 2: Restore verified snapshot cleanly with bounded lock timeout.
            if recovered_from_corrupt or not self.db_path.is_file():
                tmp_restore = self.db_path.with_name(f".{self.db_path.name}.restore-{uuid.uuid4().hex[:6]}.tmp")
                try:
                    _sqlite_online_backup(
                        snap_path,
                        tmp_restore,
                        timeout=effective_timeout,
                        read_only_src=True,
                    )
                    for suffix in ("-wal", "-shm"):
                        sidecar = Path(f"{self.db_path}{suffix}")
                        if sidecar.exists():
                            sidecar.unlink(missing_ok=True)
                    try:
                        os.replace(tmp_restore, self.db_path)
                    except OSError as exc:
                        raise TimeMachineError(
                            f"Failed replacing corrupted database file {self.db_path}: {exc}"
                        ) from exc
                finally:
                    if tmp_restore.exists():
                        tmp_restore.unlink(missing_ok=True)
            else:
                # Online hot restore via SQLite backup API directly into active DB with hard deadline.
                _sqlite_online_backup(
                    snap_path,
                    self.db_path,
                    timeout=effective_timeout,
                    seal_delete_journal=False,
                    read_only_src=True,
                )

            # Step 3: Post-restore integrity verification.
            post_ok, post_problems, post_counts = _inspect_sqlite_db(
                self.db_path,
                read_only=True,
                timeout=effective_timeout,
            )
            if not post_ok:
                raise SnapshotIntegrityError(
                    f"Post-restore verification failed: {'; '.join(post_problems)}"
                )

            return RestoreReport(
                ok=True,
                restored_from=target_record,
                pre_restore_snapshot=pre_restore_snap,
                integrity_ok=True,
                record_counts=post_counts,
                total_records=sum(post_counts.values()),
                dry_run=False,
                recovered_from_corrupt_live_db=recovered_from_corrupt,
            )

    def auto_snapshot_if_stale(self, *, min_interval_seconds: float = 3600.0, note: str = "") -> SnapshotRecord | None:
        """Create a scheduled snapshot if none exists or the latest snapshot is older than ``min_interval_seconds``."""
        with self._lock:
            existing = self.list_snapshots()
            if existing and (time.time() - existing[0].created_at) < min_interval_seconds:
                return None
            return self.create_snapshot(trigger="auto", note=note)

    def get_status(self) -> dict[str, Any]:
        """Return UI-friendly Time Machine status summary."""
        with self._lock:
            regular = self.list_snapshots(include_emergency=False)
            emergency = self.list_emergency_snapshots()
            latest = regular[0] if regular else None
            return {
                "enabled": True,
                "max_snapshots": self.max_snapshots,
                "snapshot_count": len(regular),
                "emergency_count": len(emergency),
                "last_protected_at": latest.created_at if latest else None,
                "last_protected_at_iso": latest.created_at_iso if latest else None,
                "latest_record_counts": dict(latest.record_counts) if latest else {},
                "latest_total_records": latest.total_records if latest else 0,
                "snapshots": [item.to_dict() for item in regular],
                "emergency_snapshots": [item.to_dict() for item in emergency],
            }


__all__ = [
    "DEFAULT_LOCK_TIMEOUT_SECONDS",
    "DEFAULT_MAX_EMERGENCY_SNAPSHOTS",
    "DEFAULT_MAX_SNAPSHOTS",
    "RestoreReport",
    "RollingTimeMachine",
    "SnapshotIntegrityError",
    "SnapshotNotFoundError",
    "SnapshotRecord",
    "SnapshotVerification",
    "TimeMachineError",
]
