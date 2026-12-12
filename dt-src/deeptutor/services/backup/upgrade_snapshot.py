"""Slim core-state-v2 upgrade snapshot builder (ADR-A2 §3.1).

Captures only Class A SQLite databases (via ``sqlite3.Connection.backup`` + WAL seal +
``PRAGMA quick_check(1)``) and allowlisted mutable config files (raw bytes verbatim,
never decrypting A1 SecretsVault ciphertexts), while zero-copy skipping large PDFs,
videos, parse_cache, sync_blobs, vector pools, and logs.
"""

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
import sys
import time
from typing import Any

from deeptutor.runtime.runtime_lock import is_desktop_runtime_locked
from deeptutor.services.backup.engine import (
    FAMILY_REGISTRY,
    _coverage,
    _is_sqlite_image,
    _no_links,
    _optional_stat,
    _requires_index_backup,
    _write_family_registry,
)

MAX_CONFIG_BYTES = 2 * 1024 * 1024
MIN_FREE_FLOOR_BYTES = 256 * 1024 * 1024
PER_DB_TIMEOUT_S = 15.0
TOTAL_TIMEOUT_S = 90.0

_SKIP_DIR_NAMES = frozenset(
    {
        "parse_cache",
        ".vector-pools",
        "electron-profile",
        "backups",
        "sync_blobs",
        "raw",
        "node_modules",
        ".git",
        "__pycache__",
        ".venv",
        ".quarantine",
    }
)

_SKIP_REL_PREFIXES = (
    "user/runtime",
    "user/logs",
    "user/settings/webdav_backups",
    "user/settings/network-gateway/runtime",
)

# Pure derived / transient SQLite DBs skipped in core-state-v2 (Class B / Class C).
_SKIP_SQLITE_NAMES = frozenset(
    {
        "ai_artifact_cache.sqlite3",
        "paper_api_cache.sqlite3",
        "paper_graph_cache.sqlite3",
        "paper_evidence_matrix.sqlite3",
        "queries-v1.sqlite3",
        "session_handoff.sqlite3",
        "workspace-activity.sqlite3",
        "readers.sqlite3",
        "page_fts.sqlite3",
        "vision_ocr_cache.sqlite3",
        "vector_meta.sqlite3",
        "vector_pools.sqlite3",
        "retirements.sqlite3",
    }
)

_FTS_CONDITIONAL_NAMES = frozenset({"reading_fts.sqlite3", "doc_fts.sqlite3"})
_CONFIG_SUFFIXES = frozenset({".json", ".yaml", ".yml"})


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _discover_external_workspaces(main_data_root: Path, *, audit: list[dict[str, str]] | None = None) -> list[dict[str, str]]:
    """Read-only inspect workspaces.sqlite3 to locate external <root>/.deeptutor/data dirs."""
    found: list[dict[str, str]] = []
    audit = audit if audit is not None else []
    seen: set[Path] = set()
    candidates = [main_data_root / "user" / ".runtime" / "workspaces.sqlite3"]
    users_dir = main_data_root / "users"
    if _optional_stat(users_dir):
        for user_dir in sorted(users_dir.iterdir()):
            if user_dir.is_dir():
                candidates.append(user_dir / "user" / ".runtime" / "workspaces.sqlite3")

    for ws_db in candidates:
        try:
            ws_db.stat()
        except FileNotFoundError:
            continue
        try:
            uri = ws_db.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as conn:
                rows = conn.execute("SELECT id, payload FROM workspaces ORDER BY id").fetchall()
        except sqlite3.Error as exc:
            raise RuntimeError(f"Cannot inspect workspace registry {ws_db}") from exc
        for ws_id, raw_payload in rows:
            record = {"id": str(ws_id), "status": "excluded"}
            audit.append(record)
            try:
                payload = json.loads(raw_payload)
                if not isinstance(payload, dict):
                    raise ValueError("invalid payload")
            except (TypeError, ValueError):
                record["reason"] = "invalid_payload"
                continue
            raw_root = next((val.strip() for key in ("path", "root_path", "root")
                             if isinstance(val := payload.get(key), str) and val.strip()), "")
            if not raw_root or not Path(raw_root).is_absolute():
                record["reason"] = "missing_or_relative_path"
                continue
            ext_data = Path(raw_root) / ".deeptutor" / "data"
            try:
                resolved = _no_links(ext_data).resolve(strict=True)
                if not resolved.is_dir():
                    raise NotADirectoryError(str(resolved))
            except (OSError, RuntimeError, ValueError) as exc:
                record.update(status="inaccessible", reason=type(exc).__name__)
                continue
            if resolved.is_relative_to(main_data_root.resolve()):
                record["reason"] = "main"
                continue
            if resolved in seen:
                record["reason"] = "duplicate"
                continue
            seen.add(resolved)
            ws_key = hashlib.sha256(os.path.normcase(str(resolved)).encode("utf-8")).hexdigest()[:12]
            record.update(status="captured", key=ws_key)
            found.append(
                {
                    "id": str(ws_id or ws_key),
                    "key": ws_key,
                    "data_root": str(resolved),
                }
            )
    return found


def _should_skip_rel(rel_posix: str) -> bool:
    parts = rel_posix.split("/")
    if any(part in _SKIP_DIR_NAMES for part in parts[:-1]):
        return True
    if any(part.startswith("version-") for part in parts[:-1]):
        return True
    if rel_posix.endswith(".lock"):
        return True
    lowered = rel_posix.lower()
    for prefix in _SKIP_REL_PREFIXES:
        if lowered == prefix or lowered.startswith(prefix + "/"):
            return True
        if f"/{prefix}/" in lowered or lowered.endswith(f"/{prefix}"):
            return True
    return False


def _is_allowlisted_config(rel_posix: str) -> bool:
    lowered = rel_posix.lower()
    if lowered.endswith(".lock"):
        return False
    if "network-gateway/runtime/" in lowered or "webdav_backups/" in lowered:
        return False
    if "/.deeptutor/data/" in lowered:
        lowered = lowered.rsplit("/.deeptutor/data/", 1)[-1]
    exact = {
        FAMILY_REGISTRY,
        "system/auth/users.json",
        "user/auth_users.json",
        "user/routing_policy.json",
        "user/.runtime/knowledge-move-aliases.json",
        "knowledge_bases/kb_config.json",
    }
    if lowered in exact:
        return True
    parts = lowered.split("/")
    if len(parts) >= 3 and parts[0] == "user" and parts[1] == "settings":
        return Path(rel_posix).suffix.lower() in _CONFIG_SUFFIXES
    if len(parts) >= 5 and parts[0] == "users" and parts[2] == "user" and parts[3] == "settings":
        return Path(rel_posix).suffix.lower() in _CONFIG_SUFFIXES
    if len(parts) == 4 and parts[0] == "users" and parts[2] == "knowledge_bases" and parts[3] == "kb_config.json":
        return True
    return False


def _scan_scope(
    data_root: Path,
    *,
    scope: str,
    prefix: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
    sqlite_items: list[dict[str, Any]] = []
    config_items: list[dict[str, Any]] = []
    rebuild_fts = False
    _no_links(data_root)
    if _optional_stat(data_root) is None:
        if scope != "main":
            raise OSError(f"External workspace became inaccessible during snapshot: {data_root}")
        return sqlite_items, config_items, rebuild_fts

    def scan_error(error: OSError) -> None:
        raise error

    for dirpath, dirnames, filenames in os.walk(data_root, followlinks=False, onerror=scan_error):
        current = Path(dirpath)
        rel_dir = current.relative_to(data_root).as_posix()
        # Prune heavy/skipped directories in-place so 15GB media folders are never traversed.
        pruned: list[str] = []
        for name in sorted(dirnames):
            candidate = current / name
            rel_child = f"{rel_dir}/{name}" if rel_dir != "." else name
            if name in _SKIP_DIR_NAMES or name.startswith("version-") or _should_skip_rel(rel_child + "/x"):
                continue
            _no_links(candidate)
            pruned.append(name)
        dirnames[:] = pruned

        for filename in sorted(filenames):
            file_path = current / filename
            rel_posix = file_path.relative_to(data_root).as_posix()
            if _should_skip_rel(rel_posix):
                continue
            lower_name = filename.lower()
            if lower_name.endswith(("-wal", "-shm", "-journal")):
                continue
            if _is_allowlisted_config(rel_posix):
                size = _no_links(file_path).stat().st_size
                if rel_posix == FAMILY_REGISTRY and size > MAX_CONFIG_BYTES:
                    raise ValueError("Oversized family profile registry.")
                if size <= MAX_CONFIG_BYTES:
                    config_items.append(
                        {
                            "kind": "config",
                            "scope": scope,
                            "source": file_path,
                            "rel_path": f"{prefix}/{rel_posix}",
                            "data_rel_path": rel_posix,
                            "size": size,
                        }
                    )
                continue
            if lower_name in _SKIP_SQLITE_NAMES:
                continue
            if Path(filename).suffix.lower() in {".sqlite3", ".sqlite", ".db"} and _is_sqlite_image(_no_links(file_path), rel_posix):
                if lower_name in _FTS_CONDITIONAL_NAMES:
                    try:
                        needs_backup = _requires_index_backup(file_path)
                    except sqlite3.Error:
                        # Conservative Class A promotion if unreadable/corrupt FTS cannot be proven derived.
                        needs_backup = True
                    if not needs_backup:
                        rebuild_fts = True
                        continue
                sqlite_items.append(
                    {
                        "kind": "sqlite",
                        "scope": scope,
                        "source": file_path,
                        "rel_path": f"{prefix}/{rel_posix}",
                        "data_rel_path": rel_posix,
                        "size": file_path.stat().st_size,
                    }
                )
    return sqlite_items, config_items, rebuild_fts


def _backup_sqlite_database(source: Path, dest: Path, *, deadline: float) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    db_deadline = min(deadline, time.monotonic() + PER_DB_TIMEOUT_S)
    src = sqlite3.connect(str(source), timeout=5.0)
    try:
        # Flush WAL into main DB if possible while checking for active busy writers.
        try:
            busy, frames, written = src.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            if busy != 0:
                raise RuntimeError(f"checkpoint busy ({written}/{frames} frames)")
        except sqlite3.OperationalError as exc:
            if "database is locked" in str(exc).lower() or "busy" in str(exc).lower():
                raise RuntimeError(f"checkpoint busy: {exc}") from exc
            raise

        dst = sqlite3.connect(str(dest), timeout=5.0)
        try:
            def _progress(_status: int, _remaining: int, _total: int) -> None:
                if time.monotonic() > db_deadline:
                    raise TimeoutError(f"SQLite backup timed out for {source.name}")

            src.backup(dst, pages=256, progress=_progress)
            dst.execute("PRAGMA journal_mode=DELETE").fetchone()
            check = dst.execute("PRAGMA quick_check(1)").fetchone()
            if not check or str(check[0]).lower() != "ok":
                raise sqlite3.DatabaseError(f"quick_check failed for snapshot {source.name}: {check}")
        finally:
            dst.close()
    finally:
        src.close()


def create_core_state_v2_snapshot(
    *,
    runtime_home: Path,
    user_root: Path,
    runtime_id: str,
    now_ms: int | None = None,
    min_free_bytes: int = MIN_FREE_FLOOR_BYTES,
) -> dict[str, Any]:
    runtime_home = _no_links(Path(runtime_home)).resolve()
    user_root = _no_links(Path(user_root)).resolve()
    main_data_root = runtime_home / "data"
    if is_desktop_runtime_locked(runtime_home):
        raise RuntimeError("Cannot create upgrade snapshot while another Lucern desktop instance holds desktop-runtime.lock")

    ts = int(now_ms if now_ms is not None else time.time() * 1000)
    backups_dir = user_root / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    if not runtime_id or any(c in runtime_id for c in "/\\:"):
        raise ValueError("Invalid snapshot runtime ID.")
    snapshot_id = f"before-{runtime_id}-{ts}"
    staging = backups_dir / f".staging-{snapshot_id}"
    final_dir = backups_dir / snapshot_id
    if _optional_stat(final_dir) is not None:
        raise FileExistsError(final_dir)

    sqlite_items, config_items, rebuild_fts = _scan_scope(main_data_root, scope="main", prefix="data")
    workspace_audit: list[dict[str, str]] = []
    external_workspaces = _discover_external_workspaces(main_data_root, audit=workspace_audit)
    for ws in external_workspaces:
        ws_root = Path(ws["data_root"])
        ws_sql, ws_cfg, ws_rebuild = _scan_scope(
            ws_root,
            scope=f"external:{ws['key']}",
            prefix=f"external/{ws['key']}/data",
        )
        sqlite_items.extend(ws_sql)
        config_items.extend(ws_cfg)
        rebuild_fts = rebuild_fts or ws_rebuild

    # Prefer the main-tree entry. A catalog alias or hard link must not cause
    # another checkpoint, space reservation or second swap for the same file.
    paths, identities = set(), set()

    def first_capture(item):
        source = _no_links(item["source"]).resolve(strict=True)
        info = source.stat()
        identity = (info.st_dev, info.st_ino)
        if source in paths or (info.st_ino and identity in identities):
            return False
        paths.add(source)
        identities.add(identity)
        return True

    sqlite_items = [item for item in sqlite_items if first_capture(item)]
    config_items = [item for item in config_items if first_capture(item)]
    estimated_bytes = sum(item["size"] for item in sqlite_items) + sum(item["size"] for item in config_items)
    free_bytes = shutil.disk_usage(backups_dir).free
    required_free = max(int(min_free_bytes), 2 * estimated_bytes)
    if free_bytes < required_free:
        raise RuntimeError(
            f"Insufficient free disk space for core-state-v2 snapshot: free={free_bytes}, required={required_free}"
        )

    deadline = time.monotonic() + TOTAL_TIMEOUT_S
    staging.mkdir()
    entries: list[dict[str, Any]] = []
    errors: list[str] = []
    checkpointed = 0

    try:
        for item in sqlite_items:
            if time.monotonic() > deadline:
                raise TimeoutError("core-state-v2 total snapshot budget exceeded (90s)")
            target = staging / item["rel_path"]
            try:
                _backup_sqlite_database(item["source"], target, deadline=deadline)
            except Exception as exc:
                errors.append(f"{item['source']}: {exc}")
                raise
            checkpointed += 1
            entries.append(
                {
                    "kind": "sqlite",
                    "scope": item["scope"],
                    "relPath": item["rel_path"],
                    "dataRelPath": item["data_rel_path"],
                    "targetPath": str(item["source"]) if item["scope"] != "main" else None,
                    "size": target.stat().st_size,
                    "sha256": _sha256_file(target),
                }
            )

        for item in config_items:
            if time.monotonic() > deadline:
                raise TimeoutError("core-state-v2 total snapshot budget exceeded (90s)")
            target = staging / item["rel_path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            if item["data_rel_path"] == FAMILY_REGISTRY:
                _write_family_registry(item["source"], target)
            else:
                shutil.copyfile(item["source"], target)
            entries.append(
                {
                    "kind": "config",
                    "scope": item["scope"],
                    "relPath": item["rel_path"],
                    "dataRelPath": item["data_rel_path"],
                    "targetPath": str(item["source"]) if item["scope"] != "main" else None,
                    "size": target.stat().st_size,
                    "sha256": _sha256_file(target),
                }
            )

        coverage = _coverage(staging / "data", main_data_root, exporting=True)
        manifest = {
            **coverage,
            "snapshotId": snapshot_id,
            "formatVersion": 2,
            "kind": "core-state-v2",
            "runtimeId": runtime_id,
            "createdAt": datetime.now(timezone.utc).isoformat(),
            "rebuild_fts_on_rollback": rebuild_fts,
            "external_workspaces": external_workspaces,
            "workspace_discovery": workspace_audit,
            "entries": entries,
        }
        (staging / "backup-manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        manifest_hash = _sha256_file(staging / "backup-manifest.json")
        staging.rename(final_dir)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    return {
        **coverage,
        "backup": str(final_dir),
        "snapshotId": snapshot_id,
        "manifestSha256": manifest_hash,
        "kind": "core-state-v2",
        "formatVersion": 2,
        "checkpoint": {
            "checked": len(sqlite_items),
            "checkpointed": checkpointed,
            "errors": errors,
        },
        "configCount": len(config_items),
        "totalBytes": sum(entry["size"] for entry in entries),
        "rebuildFtsOnRollback": rebuild_fts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create a slim core-state-v2 Lucern upgrade snapshot.")
    parser.add_argument("--home", required=True, help="Runtime workspace home (containing data/)")
    parser.add_argument("--user-root", required=True, help="Desktop userRoot (containing backups/)")
    parser.add_argument("--runtime-id", required=True, help="Target runtime ID")
    parser.add_argument("--now", type=int, default=None, help="Timestamp override in ms")
    parser.add_argument("--min-free-bytes", type=int, default=MIN_FREE_FLOOR_BYTES)
    args = parser.parse_args(argv)
    result = create_core_state_v2_snapshot(
        runtime_home=Path(args.home),
        user_root=Path(args.user_root),
        runtime_id=args.runtime_id,
        now_ms=args.now,
        min_free_bytes=args.min_free_bytes,
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
