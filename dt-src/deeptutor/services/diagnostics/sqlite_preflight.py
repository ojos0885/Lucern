"""Pre-startup dual-speed SQLite preflight, Class A/B/C quarantine, 3-tier recovery & A1 summary (ADR-A2 §4)."""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from typing import Any

from deeptutor.runtime.runtime_lock import read_clean_shutdown
from deeptutor.services.file_io import atomic_write_json, file_write_lock
from deeptutor.services.backup.engine import _no_links, _requires_index_backup
from deeptutor.services.diagnostics.cloud_sync_detector import (
    downgrade_cloud_dir_sqlite_to_delete,
    scan_cloud_sync_roots,
)

SQLITE_MAGIC = b"SQLite format 3\x00"

CLASS_C_NAMES = frozenset(
    {
        "workspace-activity.sqlite3",
        "session_handoff.sqlite3",
        "readers.sqlite3",
    }
)

CLASS_B_NAMES = frozenset(
    {
        "page_fts.sqlite3",
        "ai_artifact_cache.sqlite3",
        "paper_api_cache.sqlite3",
        "paper_graph_cache.sqlite3",
        "paper_evidence_matrix.sqlite3",
        "vision_ocr_cache.sqlite3",
        "queries-v1.sqlite3",
        "vector_meta.sqlite3",
        "vector_pools.sqlite3",
        "retirements.sqlite3",
    }
)

CONDITIONAL_FTS_NAMES = frozenset({"reading_fts.sqlite3", "doc_fts.sqlite3"})

# Known maximum supported lucern_store_versions per feature in this release.
SUPPORTED_STORE_VERSIONS: dict[str, int] = {
    "paper_workbench_cache": 1,
    "paper_audit": 2,
    "deterministic_sync": 1,
    "vision_ocr_cache": 1,
    "reading_outcomes": 1,
    "paper_api_cache": 1,
    "paper_graph_cache": 1,
    "paper_evidence_matrix": 1,
    "paper_matrix": 1,
    "paper_matrix_v2": 1,
    "matrix_overrides": 1,
    "lab_snapshots": 1,
    "stem_atlas_cognition": 1,
    "practice_fire_fusion": 1,
    "encoding_ladder": 2,
    "review_taxonomy": 1,
    "practice_attempt_archive": 1,
    "pdf_region_patches": 1,
    "zotero_sync": 1,
    "citation_stance": 1,
    "personal_wiki": 1,
    "reading_orbit": 1,
    "mistake_triage_v1": 1,
    "bilingual_overlay_cache": 1,
    "exam_heatmap": 1,
    "session_director": 1,
    "calc_drill": 1,
    "focus_ledger": 1,
}

_SUMMARY_LOCK = threading.Lock()
_LAST_PREFLIGHT_SUMMARY: dict[str, Any] = {
    "status": "unknown",
    "checked_dbs": 0,
    "corrupt_class_a": 0,
    "rebuilt_class_b": 0,
    "readonly_schema": False,
}
_LAST_CLOUD_SUMMARY: dict[str, Any] = {
    "status": "inactive",
    "detected": False,
    "cloud_root_count": 0,
    "conflict_count": 0,
    "journal_mode": "wal",
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _quote_ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def classify_sqlite_db(path: Path) -> str:
    """Classify a SQLite database as 'A' (sovereign user data), 'B' (reconstructable), or 'C' (transient)."""
    name = path.name.lower()
    if name in CLASS_C_NAMES:
        return "C"
    if name in CLASS_B_NAMES:
        return "B"
    if name in CONDITIONAL_FTS_NAMES:
        try:
            # ADR-A2 §0 Trap #3: FTS DBs with collection docs or independent handwriting are Class A!
            return "A" if _requires_index_backup(path) else "B"
        except Exception:
            # Corrupt/unreadable FTS cannot be proven pure-derived; protect as Class A!
            return "A"
    return "A"


def _discover_databases(home: Path) -> tuple[list[Path], list[Path]]:
    data_root = home / "data"
    roots: list[Path] = [data_root]
    ext_roots: list[Path] = []
    # Also discover external workspaces from workspaces.sqlite3 in ?mode=ro.
    ws_db = data_root / "user" / ".runtime" / "workspaces.sqlite3"
    if ws_db.is_file():
        try:
            with closing(sqlite3.connect(ws_db.resolve().as_uri() + "?mode=ro", uri=True, timeout=3.0)) as conn:
                for (_ws_id, raw_payload) in conn.execute("SELECT id, payload FROM workspaces").fetchall():
                    try:
                        payload = json.loads(raw_payload)
                        raw_root = str(
                            payload.get("path") or payload.get("root_path") or payload.get("root") or ""
                        ).strip()
                        if raw_root:
                            ext_data = Path(raw_root) / ".deeptutor" / "data"
                            if ext_data.is_dir():
                                ext_roots.append(ext_data.resolve())
                    except Exception:
                        continue
        except sqlite3.Error as exc:
            # A damaged registry is itself probed below. Access failures cannot
            # establish whether the workspace scan is complete.
            if _probe_failure(exc)["status"] != "confirmed_corrupt":
                raise

    def scan_error(error: OSError) -> None:
        raise error

    roots.extend(ext_roots)

    dbs: list[Path] = []
    seen: set[Path] = set()
    for root in roots:
        try:
            root.stat()
        except FileNotFoundError:
            if root == data_root:
                continue
            raise
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False, onerror=scan_error):
            dirnames[:] = [
                d
                for d in dirnames
                if d
                not in {
                    ".quarantine",
                    "backup",
                    "backups",
                    "workspaces_archive",
                    "network-gateway",
                    "node_modules",
                    ".git",
                    "__pycache__",
                    ".venv",
                    "parse_cache",
                }
            ]
            for filename in sorted(filenames):
                if Path(filename).suffix.lower() not in {".sqlite3", ".sqlite", ".db"}:
                    continue
                candidate = Path(dirpath) / filename
                if candidate.is_symlink():
                    continue
                candidate = candidate.resolve()
                if candidate in seen:
                    continue
                seen.add(candidate)
                dbs.append(candidate)
    return dbs, ext_roots


FINGERPRINTS_FILENAME = "sqlite_preflight_fingerprints.json"


def _fingerprints_path(home: Path) -> Path:
    return home / "data" / "user" / ".runtime" / FINGERPRINTS_FILENAME


def _load_fingerprints(home: Path) -> dict[str, dict[str, Any]]:
    fp_file = _fingerprints_path(home)
    if not fp_file.is_file():
        return {}
    try:
        data = json.loads(fp_file.read_text(encoding="utf-8"))
        entries = data.get("entries") if isinstance(data, dict) else None
        return dict(entries) if isinstance(entries, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_fingerprints(home: Path, entries: dict[str, dict[str, Any]]) -> None:
    if not home.is_dir():
        return
    fp_file = _fingerprints_path(home)
    try:
        fp_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = fp_file.with_name(f".{fp_file.name}.{os.getpid()}.{time.time_ns()}.tmp")
        payload = {
            "schema": "lucern.preflight_fingerprints.v1",
            "entries": entries,
        }
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        try:
            os.replace(tmp, fp_file)
        finally:
            tmp.unlink(missing_ok=True)
    except OSError:
        pass


def _run_deferred_fts_checks(home: Path, db_paths: list[Path]) -> None:
    for db_path in db_paths:
        try:
            if not db_path.is_file():
                continue
            res = _check_single_db(db_path, deep=False, skip_quick_check=False)
            if not res["healthy"]:
                res = _check_single_db(db_path, deep=True, skip_quick_check=False)
            if res["status"] == "confirmed_corrupt":
                with _SUMMARY_LOCK:
                    _LAST_PREFLIGHT_SUMMARY["status"] = "safe_mode"
                    _LAST_PREFLIGHT_SUMMARY["corrupt_class_a"] = int(
                        _LAST_PREFLIGHT_SUMMARY.get("corrupt_class_a", 0)
                    ) + 1
        except Exception:
            continue


def _probe_failure(exc: Exception) -> dict[str, Any]:
    code = (getattr(exc, "sqlite_errorcode", 0) or 0) & 0xFF
    if code in {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}:
        status = "confirmed_corrupt"
    elif isinstance(exc, (OSError, sqlite3.OperationalError)) or code in {
        sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_IOERR,
    }:
        status = "busy_or_inaccessible"
    else:
        status = "incomplete"
    return {"healthy": False, "status": status, "error": str(exc), "newer_schema": None}


def _check_single_db(db_path: Path, *, deep: bool, skip_quick_check: bool = False) -> dict[str, Any]:
    for delay in (0, 0.05, 0.15):
        if delay:
            time.sleep(delay)
        result = _probe_database(db_path, deep=deep, skip_quick_check=skip_quick_check)
        if result["healthy"]:
            return {**result, "status": "healthy"}
        if result["status"] != "busy_or_inaccessible":
            break
    return result


def _probe_database(db_path: Path, *, deep: bool, skip_quick_check: bool = False) -> dict[str, Any]:
    """Read-only integrity and schema-version inspection (NEVER uses immutable=1 so live WAL is verified!)."""
    try:
        size = db_path.stat().st_size
    except OSError as exc:
        return _probe_failure(exc)
    if size == 0:
        return {"healthy": True, "error": "", "newer_schema": None, "journal_mode": "unknown"}

    try:
        with db_path.open("rb") as fh:
            magic = fh.read(16)
        if len(magic) != len(SQLITE_MAGIC):
            return _probe_failure(OSError("short SQLite header read"))
        if magic != SQLITE_MAGIC:
            return {"healthy": False, "status": "confirmed_corrupt", "error": "invalid_sqlite_header", "newer_schema": None}
    except OSError as exc:
        return _probe_failure(exc)

    uri = db_path.resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as conn:
            conn.execute("PRAGMA query_only=ON")
            if not skip_quick_check:
                pragma = "PRAGMA integrity_check(10)" if deep else "PRAGMA quick_check(1)"
                rows = conn.execute(pragma).fetchall()
                if not rows:
                    return _probe_failure(ValueError("empty integrity result"))
                if any(str(row[0]).lower() != "ok" for row in rows):
                    return {
                        "healthy": False,
                        "status": "confirmed_corrupt",
                        "error": "; ".join(str(r[0]) for r in rows[:3]),
                        "newer_schema": None,
                    }
            # Confirm readable schema/journal_mode even when quick_check is skipped.
            journal_row = conn.execute("PRAGMA journal_mode").fetchone()
            journal_mode = str(journal_row[0]).lower() if journal_row else "unknown"

            # Check lucern_store_versions for newer-than-app schema (ADR-A2 §4.4)
            newer_schema: dict[str, Any] | None = None
            has_versions = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='lucern_store_versions'"
            ).fetchone()
            if has_versions:
                for feature, ver in conn.execute("SELECT feature, version FROM lucern_store_versions").fetchall():
                    supported = SUPPORTED_STORE_VERSIONS.get(str(feature), 1)
                    if int(ver) > supported:
                        newer_schema = {
                            "db": str(db_path),
                            "feature": str(feature),
                            "found_version": int(ver),
                            "supported_version": supported,
                        }
                        break
            return {
                "healthy": True,
                "error": "",
                "newer_schema": newer_schema,
                "journal_mode": journal_mode,
            }
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        return _probe_failure(exc)


def _count_tables(db_path: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    try:
        with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5.0)) as conn:
            tables = [
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            ]
            for tbl in tables:
                try:
                    counts[tbl] = int(conn.execute(f"SELECT COUNT(*) FROM {_quote_ident(tbl)}").fetchone()[0])  # nosec B608
                except sqlite3.Error:
                    counts[tbl] = -1
    except sqlite3.Error:
        pass
    return counts


def _verify_recovered_db(candidate: Path) -> tuple[bool, dict[str, int]]:
    if not candidate.is_file() or candidate.stat().st_size == 0:
        return False, {}
    try:
        with closing(sqlite3.connect(str(candidate), timeout=5.0)) as conn:
            rows = conn.execute("PRAGMA integrity_check").fetchall()
            if rows != [("ok",)]:
                return False, {}
        return True, _count_tables(candidate)
    except sqlite3.Error:
        return False, {}


def _find_sqlite3_cli() -> str | None:
    override = os.environ.get("LUCERN_SQLITE3_CLI", "").strip()
    if override and Path(override).is_file():
        return override
    sibling = Path(sys.executable).parent / ("sqlite3.exe" if os.name == "nt" else "sqlite3")
    if sibling.is_file():
        return str(sibling)
    return shutil.which("sqlite3")


def recover_tier1_sqlite3_cli(quarantined_db: Path, output_db: Path) -> dict[str, Any]:
    """Tier 1 recovery using Public Domain sqlite3 CLI `.recover`."""
    cli = _find_sqlite3_cli()
    if not cli:
        return {"available": False, "ok": False, "path": str(output_db), "table_counts": {}}
    output_db.unlink(missing_ok=True)
    try:
        dump = subprocess.run(
            [cli, str(quarantined_db), ".recover"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
        if not dump.stdout:
            return {"available": True, "ok": False, "path": str(output_db), "table_counts": {}}
        load = subprocess.run(
            [cli, str(output_db)],
            input=dump.stdout,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
        ok, counts = _verify_recovered_db(output_db)
        return {
            "available": True,
            "ok": ok and load.returncode == 0,
            "path": str(output_db),
            "table_counts": counts,
            "total_rows": sum(v for v in counts.values() if v > 0),
        }
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": True, "ok": False, "error": str(exc), "path": str(output_db), "table_counts": {}}


def _salvage_table_by_rowid_bisect(
    src: sqlite3.Connection,
    dst: sqlite3.Connection,
    table_name: str,
) -> int:
    qtable = _quote_ident(table_name)
    cols_info = src.execute(f"PRAGMA table_info({qtable})").fetchall()
    if not cols_info:
        return 0
    col_names = [row[1] for row in cols_info]
    qcols = ", ".join(_quote_ident(c) for c in col_names)
    placeholders = ", ".join("?" for _ in col_names)
    insert_sql = f"INSERT OR IGNORE INTO {qtable} ({qcols}) VALUES ({placeholders})"  # nosec B608

    # Fast path: full table scan succeeds when corruption is outside this table.
    try:
        rows = src.execute(f"SELECT {qcols} FROM {qtable}").fetchall()  # nosec B608
        if rows:
            dst.executemany(insert_sql, rows)
        return len(rows)
    except sqlite3.DatabaseError:
        pass

    # Bisect path: discover [min_rowid, max_rowid] and skip only corrupt B-tree leaf pages.
    try:
        min_row = src.execute(f"SELECT MIN(_rowid_) FROM {qtable}").fetchone()  # nosec B608
        min_id = int(min_row[0]) if min_row and min_row[0] is not None else 1
    except sqlite3.DatabaseError:
        min_id = 1
    try:
        max_row = src.execute(f"SELECT MAX(_rowid_) FROM {qtable}").fetchone()  # nosec B608
        max_id = int(max_row[0]) if max_row and max_row[0] is not None else 0
    except sqlite3.DatabaseError:
        # Probe upper bound exponentially if rightmost leaf page is damaged.
        max_id = min_id
        probe = max(1, min_id)
        for _ in range(24):
            try:
                hit = src.execute(f"SELECT _rowid_ FROM {qtable} WHERE _rowid_ >= ? LIMIT 1", (probe,)).fetchone()  # nosec B608
                if hit is None:
                    break
                max_id = max(max_id, int(hit[0]))
                probe = max(probe * 2, max_id + 1)
            except sqlite3.DatabaseError:
                max_id = max(max_id, probe)
                probe *= 2
                if probe > 10_000_000:
                    break

    if max_id < min_id:
        return 0

    salvaged = 0
    # Use iterative stack to avoid recursion limits on huge tables.
    stack: list[tuple[int, int]] = [(min_id, max_id)]
    max_probes = 8000
    probes = 0
    while stack and probes < max_probes:
        lo, hi = stack.pop()
        probes += 1
        try:
            batch = src.execute(
                f"SELECT {qcols} FROM {qtable} WHERE _rowid_ >= ? AND _rowid_ <= ?",  # nosec B608
                (lo, hi),
            ).fetchall()
            if batch:
                dst.executemany(insert_sql, batch)
                salvaged += len(batch)
        except sqlite3.DatabaseError:
            if lo >= hi:
                continue
            mid = (lo + hi) // 2
            stack.append((mid + 1, hi))
            stack.append((lo, mid))
    return salvaged


def recover_tier2_python(quarantined_db: Path, output_db: Path) -> dict[str, Any]:
    """Tier 2 zero-dependency pure Python recovery: iterdump first, then per-table rowid bisection."""
    output_db.unlink(missing_ok=True)
    # Stage 2A: try standard iterdump()
    try:
        with closing(sqlite3.connect(str(quarantined_db), timeout=5.0)) as src, closing(
            sqlite3.connect(str(output_db), timeout=5.0)
        ) as dst:
            for line in src.iterdump():
                dst.execute(line)
            dst.commit()
        ok, counts = _verify_recovered_db(output_db)
        if ok:
            return {
                "available": True,
                "ok": True,
                "method": "iterdump",
                "path": str(output_db),
                "table_counts": counts,
                "total_rows": sum(v for v in counts.values() if v > 0),
            }
    except sqlite3.Error:
        output_db.unlink(missing_ok=True)

    # Stage 2B: pure Python schema extraction + per-table rowid binary-search bad-page skipper
    try:
        with closing(sqlite3.connect(str(quarantined_db), timeout=5.0)) as src, closing(
            sqlite3.connect(str(output_db), timeout=5.0)
        ) as dst:
            dst.execute("PRAGMA foreign_keys=OFF")
            dst.execute("PRAGMA journal_mode=DELETE").fetchall()
            schema_rows = src.execute(
                "SELECT type, name, tbl_name, sql FROM sqlite_schema "
                "WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
            tables: list[str] = []
            post_ddl: list[str] = []
            for obj_type, name, _tbl_name, sql in schema_rows:
                if obj_type == "table":
                    try:
                        dst.execute(sql)
                        tables.append(str(name))
                    except sqlite3.Error:
                        continue
                else:
                    post_ddl.append(str(sql))
            dst.commit()

            for tbl in tables:
                try:
                    _salvage_table_by_rowid_bisect(src, dst, tbl)
                    dst.commit()
                except sqlite3.Error:
                    dst.rollback()
                    continue

            for ddl in post_ddl:
                try:
                    dst.execute(ddl)
                except sqlite3.Error:
                    continue
            dst.commit()

        ok, counts = _verify_recovered_db(output_db)
        return {
            "available": True,
            "ok": ok,
            "method": "rowid_bisect",
            "path": str(output_db),
            "table_counts": counts,
            "total_rows": sum(v for v in counts.values() if v > 0),
        }
    except sqlite3.Error as exc:
        output_db.unlink(missing_ok=True)
        return {"available": True, "ok": False, "error": str(exc), "path": str(output_db), "table_counts": {}}


def _find_tier3_snapshots(user_root: Path, home: Path, db_path: Path) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    backups_dir = user_root / "backups"
    if backups_dir.is_dir():
        for snap_dir in sorted(backups_dir.glob("before-*"), key=lambda p: p.stat().st_mtime, reverse=True):
            manifest_file = snap_dir / "backup-manifest.json"
            if manifest_file.is_file():
                try:
                    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
                    for entry in manifest.get("entries", []):
                        if entry.get("kind") == "sqlite" and Path(entry.get("relPath", "")).name == db_path.name:
                            cand = snap_dir / entry["relPath"]
                            if cand.is_file():
                                candidates.append({"kind": "core-state-v2", "path": str(cand), "snapshot": snap_dir.name})
                                break
                except (OSError, ValueError):
                    continue
    zip_dir = home / "backups"
    if zip_dir.is_dir():
        for zf in sorted(zip_dir.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)[:3]:
            candidates.append({"kind": "backup-zip", "path": str(zf), "snapshot": zf.name})
    return candidates


def quarantine_and_recover_class_a(
    db_path: Path,
    *,
    home: Path,
    user_root: Path,
    error_detail: str,
) -> dict[str, Any]:
    """Atomically isolate corrupt Class A DB + WAL/SHM into .quarantine/ and run Tier 1/2/3 recovery."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    q_dir = home / "data" / ".quarantine" / f"{ts}-{db_path.name}"
    q_dir.mkdir(parents=True)
    # Persist before the first move. A killed preflight must not make the next
    # boot interpret a missing primary as an empty, healthy installation.
    (q_dir / "pending").touch(exist_ok=False)

    quarantined_db = q_dir / db_path.name
    shutil.move(str(db_path), str(quarantined_db))
    moved_sidecars: list[str] = []
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = db_path.with_name(db_path.name + suffix)
        if sidecar.exists():
            shutil.move(str(sidecar), str(q_dir / sidecar.name))
            moved_sidecars.append(sidecar.name)

    db_sha = _sha256(quarantined_db)
    t1 = recover_tier1_sqlite3_cli(quarantined_db, q_dir / f"recovered-tier1-{db_path.name}")
    t2 = recover_tier2_python(quarantined_db, q_dir / f"recovered-tier2-{db_path.name}")
    t3 = _find_tier3_snapshots(user_root, home, db_path)
    for tier in (t1, t2):
        if tier.get("ok"):
            tier["sha256"] = _sha256(_no_links(Path(tier["path"])))

    incident = {
        "schema": "lucern.quarantine.v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "original_path": str(db_path),
        "quarantined_path": str(quarantined_db),
        "quarantined_sha256": db_sha,
        "sidecars": moved_sidecars,
        "error": error_detail,
        "tier1": t1,
        "tier2": t2,
        "tier3_snapshots": t3,
    }
    atomic_write_json(q_dir / "incident.json", incident)
    atomic_write_json(q_dir / "pending", {"incident_sha256": _sha256(q_dir / "incident.json")})
    return incident


def _require_vacant(original: Path) -> None:
    # Even a lone journal may belong to a newer database. Never probe the live
    # path with SQLite or remove sidecars as part of applying an old incident.
    for suffix in ("", "-wal", "-shm", "-journal"):
        if _no_links(original.with_name(original.name + suffix)).exists():
            raise ValueError("Recovery target or SQLite sidecar already exists. Preserve it.")


def _pending_incident(directory: Path, home: Path, ext_roots=None) -> tuple[dict, Path]:
    pending = _no_links(directory / "pending")
    if _no_links(directory / "applied.json").exists() or not pending.is_file():
        raise ValueError("Recovery incident is already applied or no longer pending.")
    contents = _no_links(directory / "incident.json").read_bytes()
    # Older v1 incidents used an empty sentinel. New ones also bind the exact
    # manifest bytes to the marker written after the candidates were produced.
    marker = pending.read_bytes()
    if marker and json.loads(marker) != {"incident_sha256": hashlib.sha256(contents).hexdigest()}:
        raise ValueError("Recovery incident checksum mismatch.")
    incident = json.loads(contents)
    if not isinstance(incident, dict) or incident.get("schema") != "lucern.quarantine.v1":
        raise ValueError("Invalid recovery incident.")
    raw = Path(incident.get("original_path") or "")
    if not raw.is_absolute() or ".." in raw.parts:
        raise ValueError("Invalid original database path.")
    original = _no_links(raw)
    data = home / "data"
    if original.is_relative_to(data / ".quarantine"):
        raise ValueError("Invalid quarantine destination.")
    if not original.is_relative_to(data):
        if ext_roots is None:
            _, ext_roots = _discover_databases(home)
        if not any(original.is_relative_to(root) for root in ext_roots):
            raise ValueError("Unregistered recovery destination.")
    _require_vacant(original)
    quarantined = _no_links(directory / original.name)
    if (
        str(quarantined) != incident.get("quarantined_path")
        or not quarantined.is_file()
        or _sha256(quarantined) != incident.get("quarantined_sha256")
    ):
        raise ValueError("Unverified quarantined database.")
    for tier in ("tier1", "tier2"):
        record = incident.get(tier) or {}
        if not isinstance(record, dict) or (
            record.get("ok") and (
                _no_links(Path(record.get("path") or "")) != directory / f"recovered-{tier}-{original.name}"
            )
        ):
            raise ValueError("Unverified recovery path.")
    return incident, original


def apply_recovered_database(
    incident_dir: Path, recovered_path: Path, *, home: Path | None = None
) -> dict[str, Any]:
    """Consume a pending incident once. An occupied destination always wins."""
    from tempfile import NamedTemporaryFile

    directory = _no_links(incident_dir)
    home = _no_links(home) if home is not None else directory.parent.parent.parent
    if directory.parent != home / "data" / ".quarantine" or not directory.is_dir():
        raise ValueError("Recovery incident does not belong to this home.")
    # Serialize across incidents as well as threads/processes: two different
    # quarantines can name the same original database.
    with file_write_lock(_no_links(directory.parent / ".apply.lock")):
        incident, original = _pending_incident(directory, home)
        candidate = _no_links(recovered_path)
        for tier in ("tier1", "tier2"):
            record = incident.get(tier) or {}
            if record.get("ok") is True and candidate == directory / f"recovered-{tier}-{original.name}":
                break
        else:
            raise ValueError("Candidate is not a successful recovery for this incident.")
        if not candidate.is_file() or any(
            _no_links(candidate.with_name(candidate.name + suffix)).exists()
            for suffix in ("-wal", "-shm", "-journal")
        ):
            raise ValueError("Expected a standalone recovered database.")
        digest = _sha256(candidate)
        if record.get("sha256", digest) != digest:
            raise ValueError("Recovery candidate checksum mismatch.")
        # Stage on the destination volume. Only this private copy is opened
        # by SQLite. Check what will actually be published, including row counts.
        with NamedTemporaryFile(dir=original.parent, prefix=".apply-", delete=False) as handle:
            tmp = Path(handle.name)
        try:
            shutil.copyfile(candidate, tmp)
            ok, counts = _verify_recovered_db(tmp)
            if not ok or counts != record.get("table_counts") or _sha256(tmp) != digest:
                raise sqlite3.DatabaseError("Recovered database failed verification.")
            with tmp.open("r+b") as handle:
                os.fsync(handle.fileno())
            _require_vacant(original)
            os.replace(tmp, original)
        finally:
            tmp.unlink(missing_ok=True)
        result = {"applied": True, "original_path": str(original), "table_counts": counts}
        # If a crash interrupts either write, the live file or the receipt
        # prevents a subsequent call from overwriting the newly online copy.
        atomic_write_json(directory / "applied.json", {**result, "sha256": digest, "tier": tier})
        (directory / "pending").unlink()
        return result


def run_sqlite_preflight(home: Path, user_root: Path | None = None) -> dict[str, Any]:
    """Execute full pre-startup SQLite preflight, cloud-sync check, and Class A/B/C handling."""
    started = time.monotonic()
    home = Path(home).resolve()
    user_root = Path(user_root).resolve() if user_root is not None else home.parent
    clean_prev = read_clean_shutdown(home)

    blocked: list[dict[str, Any]] = []
    for delay in (0, 0.05, 0.15):
        if delay:
            time.sleep(delay)
        try:
            dbs, ext_roots = _discover_databases(home)
            break
        except (OSError, sqlite3.Error) as exc:
            failure = _probe_failure(exc)
    else:
        blocked.append(failure)
        dbs, ext_roots = [], []
    cloud_scan = scan_cloud_sync_roots([user_root, home, *ext_roots])
    cloud_downgrades: list[dict[str, Any]] = []
    if cloud_scan["detected"]:
        for cloud_path in cloud_scan["paths"]:
            cloud_downgrades.extend(downgrade_cloud_dir_sqlite_to_delete(Path(cloud_path)))

    incidents: list[dict[str, Any]] = []
    quarantine = home / "data" / ".quarantine"
    try:
        candidates = list(_no_links(quarantine).iterdir())
    except FileNotFoundError:
        candidates = []
    for directory in candidates:
        if not directory.is_dir() or directory.is_symlink() or not (directory / "pending").exists():
            continue
        try:
            incident, _ = _pending_incident(directory, home, ext_roots)
            incidents.append(incident)
        except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
            blocked.append({"db": str(directory), "status": "incomplete", "error": str(exc)})
    rebuilt_class_b: list[str] = []
    rebuilt_class_c: list[str] = []
    newer_schemas: list[dict[str, Any]] = []
    deferred_fts_checks: list[Path] = []
    fingerprints = _load_fingerprints(home)
    fingerprints_dirty = False
    checked = 0

    for db_path in dbs:
        checked += 1
        name_lower = db_path.name.lower()
        is_class_b_name = name_lower in CLASS_B_NAMES
        is_conditional_fts = name_lower in CONDITIONAL_FTS_NAMES
        db_class_hint: str | None = None

        if clean_prev:
            if is_class_b_name:
                result = _check_single_db(db_path, deep=False, skip_quick_check=True)
            elif is_conditional_fts:
                db_class_hint = classify_sqlite_db(db_path)
                if db_class_hint == "B":
                    result = _check_single_db(db_path, deep=False, skip_quick_check=True)
                else:
                    try:
                        st = db_path.stat()
                        wal_path = db_path.with_name(db_path.name + "-wal")
                        wal_size = wal_path.stat().st_size if wal_path.is_file() else 0
                    except OSError:
                        st = None
                        wal_size = 1
                    fp = fingerprints.get(str(db_path)) if st is not None else None
                    fp_hit = (
                        st is not None
                        and wal_size == 0
                        and isinstance(fp, dict)
                        and fp.get("mtime_ns") == st.st_mtime_ns
                        and fp.get("size") == st.st_size
                    )
                    if fp_hit:
                        result = _check_single_db(db_path, deep=False, skip_quick_check=True)
                        if result["healthy"]:
                            deferred_fts_checks.append(db_path)
                    else:
                        result = _check_single_db(db_path, deep=False, skip_quick_check=False)
                        if result["healthy"] and st is not None:
                            fingerprints[str(db_path)] = {
                                "mtime_ns": st.st_mtime_ns,
                                "size": st.st_size,
                                "verified_at": time.time(),
                            }
                            fingerprints_dirty = True
            else:
                result = _check_single_db(db_path, deep=False, skip_quick_check=False)
        else:
            result = _check_single_db(db_path, deep=True, skip_quick_check=False)
            if result["healthy"] and is_conditional_fts:
                db_class_hint = classify_sqlite_db(db_path)
                if db_class_hint == "A":
                    try:
                        st = db_path.stat()
                        fingerprints[str(db_path)] = {
                            "mtime_ns": st.st_mtime_ns,
                            "size": st.st_size,
                            "verified_at": time.time(),
                        }
                        fingerprints_dirty = True
                    except OSError:
                        pass

        if result["healthy"]:
            if result["newer_schema"]:
                newer_schemas.append(result["newer_schema"])
            continue
        # Require a positive corruption finding, including on the confirming probe.
        if clean_prev and result.get("status") == "confirmed_corrupt":
            result = _check_single_db(db_path, deep=True, skip_quick_check=False)
            if result["healthy"]:
                if result["newer_schema"]:
                    newer_schemas.append(result["newer_schema"])
                continue

        if result.get("status") != "confirmed_corrupt":
            blocked.append({"db": str(db_path), **result})
            continue
        db_class = db_class_hint or classify_sqlite_db(db_path)
        if db_class == "A":
            incidents.append(
                quarantine_and_recover_class_a(
                    db_path,
                    home=home,
                    user_root=user_root,
                    error_detail=result["error"],
                )
            )
        elif db_class == "B":
            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            q_dir = home / "data" / ".quarantine" / f"class-b-{ts}-{db_path.name}"
            q_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(db_path), str(q_dir / db_path.name))
            for suffix in ("-wal", "-shm", "-journal"):
                sidecar = db_path.with_name(db_path.name + suffix)
                if sidecar.exists():
                    shutil.move(str(sidecar), str(q_dir / sidecar.name))
            rebuilt_class_b.append(str(db_path))
        else:
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm", "-journal"):
                db_path.with_name(db_path.name + suffix).unlink(missing_ok=True)
            rebuilt_class_c.append(str(db_path))

    if fingerprints_dirty:
        _save_fingerprints(home, fingerprints)
    if deferred_fts_checks:
        threading.Thread(
            target=_run_deferred_fts_checks,
            args=(home, list(deferred_fts_checks)),
            name="sqlite-preflight-fts-bg",
            daemon=True,
        ).start()

    elapsed_ms = round((time.monotonic() - started) * 1000, 2)
    readonly_schema = bool(newer_schemas)
    safe_mode_required = bool(incidents)
    status = "confirmed_corrupt" if incidents or rebuilt_class_b or rebuilt_class_c else "healthy"
    if blocked:
        status = "busy_or_inaccessible" if all(
            item.get("status") == "busy_or_inaccessible" for item in blocked
        ) else "incomplete"

    with _SUMMARY_LOCK:
        _LAST_PREFLIGHT_SUMMARY.update(
            {
                "status": status if blocked else ("safe_mode" if safe_mode_required else ("warning" if readonly_schema else "healthy")),
                "checked_dbs": checked,
                "corrupt_class_a": len(incidents),
                "rebuilt_class_b": len(rebuilt_class_b),
                "readonly_schema": readonly_schema,
            }
        )
        _LAST_CLOUD_SUMMARY.update(
            {
                "status": "warning" if cloud_scan["detected"] else "inactive",
                "detected": bool(cloud_scan["detected"]),
                "cloud_root_count": len(cloud_scan["paths"]),
                "conflict_count": sum(len(f.get("conflicted_copies", [])) for f in cloud_scan["findings"]),
                "journal_mode": "delete" if cloud_scan["detected"] else "wal",
            }
        )

    return {
        "schema": "lucern.preflight.v1",
        "status": status,
        "complete": not blocked,
        "blocked": blocked,
        "elapsed_ms": elapsed_ms,
        "clean_previous_shutdown": clean_prev,
        "checked_dbs": checked,
        "safe_mode_required": safe_mode_required,
        "readonly_schema": readonly_schema,
        "newer_schemas": newer_schemas,
        "incidents": incidents,
        "rebuilt_class_b": rebuilt_class_b,
        "rebuilt_class_c": rebuilt_class_c,
        "deferred_fts_checks": [str(p) for p in deferred_fts_checks],
        "cloud_sync_detected": cloud_scan["detected"],
        "cloud_sync_paths": cloud_scan["paths"],
        "cloud_sync_findings": cloud_scan["findings"],
        "cloud_downgrades": cloud_downgrades,
    }


def _preflight_diagnostics_summary() -> dict[str, Any]:
    with _SUMMARY_LOCK:
        return dict(_LAST_PREFLIGHT_SUMMARY)


def _cloud_diagnostics_summary() -> dict[str, Any]:
    with _SUMMARY_LOCK:
        return dict(_LAST_CLOUD_SUMMARY)


def register_preflight_diagnostics_providers() -> None:
    try:
        from deeptutor.services.diagnostics.bundle import register_diagnostics_provider

        for name, fn in (
            ("sqlite_preflight_summary", _preflight_diagnostics_summary),
            ("cloud_drive_warning", _cloud_diagnostics_summary),
        ):
            try:
                register_diagnostics_provider(name, fn)
            except ValueError:
                pass
    except Exception:
        pass


register_preflight_diagnostics_providers()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lucern pre-startup SQLite preflight and recovery CLI.")
    parser.add_argument("--home", required=True)
    parser.add_argument("--user-root", default=None)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--apply-recovery", nargs=2, metavar=("INCIDENT_DIR", "RECOVERED_DB"), default=None)
    args = parser.parse_args(argv)
    if args.apply_recovery:
        try:
            res = apply_recovered_database(
                Path(args.apply_recovery[0]), Path(args.apply_recovery[1]), home=Path(args.home)
            )
        except (ValueError, TypeError, OSError, sqlite3.Error) as exc:
            print(json.dumps({"applied": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 1
    else:
        res = run_sqlite_preflight(Path(args.home), Path(args.user_root) if args.user_root else None)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
