"""Cross-platform multi-signal cloud-sync directory detector and offline WAL->DELETE downgrader (ADR-A2 §5)."""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import closing
import ctypes
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any

SQLITE_MAGIC = b"SQLite format 3\x00"
_FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x00040000
_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000
_DRIVE_REMOTE = 4

_CONFLICT_PATTERNS = ("conflicted copy", "冲突", "-sync-conflict-")


def _dropbox_registered_paths() -> list[Path]:
    candidates: list[Path] = [Path.home() / ".dropbox" / "info.json"]
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidates.append(Path(local_app) / "Dropbox" / "info.json")
    found: list[Path] = []
    for info_file in candidates:
        if not info_file.is_file():
            continue
        try:
            payload = json.loads(info_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        for entry in payload.values():
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                try:
                    found.append(Path(entry["path"]).resolve())
                except OSError:
                    continue
    return found


def _windows_path_signals(path: Path) -> list[tuple[str, str]]:
    if os.name != "nt":
        return []
    signals: list[tuple[str, str]] = []
    raw = str(path)
    if raw.startswith("\\\\") and not raw.startswith("\\\\?\\"):
        signals.append(("network_share", "unc_path"))
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_file_attrs = kernel32.GetFileAttributesW
        get_file_attrs.argtypes = [ctypes.c_wchar_p]
        get_file_attrs.restype = ctypes.c_uint32
        attrs = int(get_file_attrs(raw))
        if attrs != 0xFFFFFFFF and (
            attrs & (_FILE_ATTRIBUTE_RECALL_ON_OPEN | _FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS)
        ):
            signals.append(("onedrive", "win_cloud_placeholder_attr"))
        anchor = path.anchor
        if anchor:
            get_drive_type = kernel32.GetDriveTypeW
            get_drive_type.argtypes = [ctypes.c_wchar_p]
            get_drive_type.restype = ctypes.c_uint32
            drive_type = int(get_drive_type(anchor))
            if drive_type == _DRIVE_REMOTE:
                signals.append(("network_share", "win_drive_remote"))
    except Exception:
        pass
    try:
        # Optional Windows Cloud Filter API probe (cldapi.dll) when installed.
        cldapi = ctypes.WinDLL("cldapi", use_last_error=True)
        cf_get_info = cldapi.CfGetSyncRootInfoByPath
        cf_get_info.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        cf_get_info.restype = ctypes.c_long
        buf = ctypes.create_string_buffer(256)
        returned = ctypes.c_uint32(0)
        # CF_SYNC_ROOT_INFO_BASIC = 0
        hr = int(cf_get_info(raw, 0, buf, len(buf), ctypes.byref(returned)))
        if hr == 0 and returned.value > 0:
            signals.append(("onedrive", "win_cldapi_sync_root"))
    except Exception:
        pass
    return signals


def _posix_remote_fs_signal(path: Path) -> list[tuple[str, str]]:
    if os.name == "nt":
        return []
    signals: list[tuple[str, str]] = []
    if sys.platform.startswith("linux"):
        mounts = Path("/proc/mounts")
        if mounts.is_file():
            try:
                resolved = str(path.resolve())
                best_mount = ""
                best_fs = ""
                for line in mounts.read_text(encoding="utf-8", errors="ignore").splitlines():
                    parts = line.split()
                    if len(parts) < 3:
                        continue
                    mp, fstype = parts[1], parts[2].lower()
                    if resolved == mp or resolved.startswith(mp.rstrip("/") + "/"):
                        if len(mp) > len(best_mount):
                            best_mount = mp
                            best_fs = fstype
                if best_fs in {"smbfs", "cifs", "nfs", "nfs4", "fuse.rclone", "fuse.sshfs"}:
                    signals.append(("network_share", f"fstype:{best_fs}"))
            except OSError:
                pass
    return signals


def _find_conflicted_copies(root: Path, *, limit: int = 20) -> list[str]:
    if not root.is_dir():
        return []
    hits: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in {"node_modules", ".git", "__pycache__", ".venv", "parse_cache"}
        ]
        for filename in filenames:
            lowered = filename.lower()
            if any(pat in lowered for pat in _CONFLICT_PATTERNS):
                rel = (Path(dirpath) / filename).relative_to(root).as_posix()
                hits.append(rel)
                if len(hits) >= limit:
                    return hits
    return hits


def detect_cloud_sync_path(target: Path) -> dict[str, Any] | None:
    """Inspect a path using env vars, segments, ancestor markers, and OS attributes."""
    try:
        resolved = Path(target).resolve()
    except OSError:
        resolved = Path(target)
    signals: list[tuple[str, str]] = []

    # 1. OneDrive environment variable prefixes
    for env_key in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
        raw = os.environ.get(env_key, "").strip()
        if not raw:
            continue
        try:
            env_path = Path(raw).resolve()
            if resolved == env_path or resolved.is_relative_to(env_path):
                signals.append(("onedrive", f"env:{env_key}"))
        except (OSError, ValueError):
            continue

    # 2. Dropbox registered info.json roots
    for db_root in _dropbox_registered_paths():
        try:
            if resolved == db_root or resolved.is_relative_to(db_root):
                signals.append(("dropbox", "dropbox_info_json"))
        except ValueError:
            continue

    # 3. Path segments (cross-platform)
    parts_lower = [part.lower() for part in resolved.parts]
    joined_posix = resolved.as_posix().lower()
    if "mobile documents/com~apple~clouddocs" in joined_posix or "library/cloudstorage/iclouddrive" in joined_posix:
        signals.append(("icloud", "icloud_path"))
    if "library/cloudstorage/onedrive-" in joined_posix:
        signals.append(("onedrive", "macos_cloudstorage_onedrive"))
    if "library/cloudstorage/googledrive-" in joined_posix:
        signals.append(("google_drive", "macos_cloudstorage_gdrive"))

    for part in parts_lower:
        if part == "onedrive" or part.startswith("onedrive - "):
            signals.append(("onedrive", "path_segment"))
        elif part == "iclouddrive":
            signals.append(("icloud", "path_segment"))
        elif part == "dropbox":
            signals.append(("dropbox", "path_segment"))
        elif part in {"google drive", "googledrive"}:
            signals.append(("google_drive", "path_segment"))
        elif part in {"nutstore", "坚果云"}:
            signals.append(("nutstore", "path_segment"))
        elif part in {"baidunetdisk", "百度网盘"}:
            signals.append(("baidunetdisk", "path_segment"))

    # 4. Ancestor filesystem markers
    ancestors = [resolved, *resolved.parents]
    marker_map = (
        (".stfolder", "syncthing"),
        (".stignore", "syncthing"),
        (".dropbox", "dropbox"),
        (".dropbox.attr", "dropbox"),
        (".nutstore", "nutstore"),
    )
    for anc in ancestors:
        if not anc.is_dir():
            continue
        for marker, provider in marker_map:
            if (anc / marker).exists():
                signals.append((provider, f"marker:{marker}"))
        try:
            # Check for .icloud or .gdoc placeholders directly in target dir
            if anc == resolved:
                for child in anc.iterdir():
                    name_low = child.name.lower()
                    if name_low.endswith(".icloud"):
                        signals.append(("icloud", "placeholder:.icloud"))
                        break
                    if name_low.endswith(".gdoc"):
                        signals.append(("google_drive", "placeholder:.gdoc"))
                        break
        except OSError:
            pass

    # 5. OS-specific cloud/remote mount attributes
    signals.extend(_windows_path_signals(resolved))
    signals.extend(_posix_remote_fs_signal(resolved))

    if not signals:
        return None
    providers = sorted({provider for provider, _ in signals})
    reasons = sorted({reason for _, reason in signals})
    conflicts = _find_conflicted_copies(resolved) if resolved.is_dir() else []
    return {
        "path": str(resolved),
        "providers": providers,
        "signals": reasons,
        "conflicted_copies": conflicts,
    }


def scan_cloud_sync_roots(roots: Iterable[Path]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    seen: set[str] = set()
    for root in roots:
        if root is None:
            continue
        hit = detect_cloud_sync_path(Path(root))
        if hit and hit["path"] not in seen:
            seen.add(hit["path"])
            findings.append(hit)
    return {
        "detected": bool(findings),
        "paths": [item["path"] for item in findings],
        "findings": findings,
    }


def downgrade_cloud_dir_sqlite_to_delete(root: Path) -> list[dict[str, Any]]:
    """Offline single-connection WAL->DELETE + synchronous=FULL downgrade for cloud-synced SQLite DBs."""
    root = Path(root)
    results: list[dict[str, Any]] = []
    if not root.is_dir():
        return results
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in {"node_modules", ".git", "__pycache__", ".venv", ".quarantine", "backups"}
        ]
        for filename in sorted(filenames):
            if Path(filename).suffix.lower() not in {".sqlite3", ".sqlite", ".db"}:
                continue
            db_path = Path(dirpath) / filename
            if db_path.is_symlink():
                continue
            try:
                with db_path.open("rb") as fh:
                    if fh.read(16) != SQLITE_MAGIC:
                        continue
            except OSError:
                continue
            status = "ok"
            journal_mode = "unknown"
            error_msg = ""
            try:
                with closing(sqlite3.connect(str(db_path), timeout=15.0)) as conn:
                    conn.execute("PRAGMA busy_timeout=15000")
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
                    row = conn.execute("PRAGMA journal_mode=DELETE").fetchone()
                    journal_mode = str(row[0]).lower() if row else "delete"
                    conn.execute("PRAGMA synchronous=FULL")
            except sqlite3.Error as exc:
                status = "error"
                error_msg = str(exc)
            results.append(
                {
                    "db": str(db_path),
                    "status": status,
                    "journal_mode": journal_mode,
                    "error": error_msg,
                }
            )
    return results
