"""Atomic on-demand curriculum pack manager (Cloudflare R2 primary + GitHub Releases fallback).

Manages the ``DEEPTUTOR_DATA_DIR/user/atlas_packs/`` lifecycle:
- Dual-source catalog fetching (R2 -> GitHub Releases -> local cache -> bundled fallback)
- HTTP ``Range`` resumable downloads (``.staging/*.part``) with automatic R2 -> GitHub failover
- Hard zero-trust verification: app version gate, archive SHA-256, anti-traversal / anti-symlink /
  anti-hardlink / anti-``.py`` extraction, ``pack_manifest.json`` + ``SHA256SUMS`` + XSS scan
- Atomic directory switch with ``.prev`` rollback if hot-mounting fails
- Zero-restart hot-mount & hot-unmount into ``AtlasRegistry`` (preserving ``chat_history.db``
  and all user learning progress / FSRS / error notebook records across uninstall & reinstall)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import tarfile
import threading
import time
from typing import Any, Callable, Literal
import uuid

import httpx
from packaging.version import InvalidVersion, Version

from .bridge_resolver import CANONICAL_TEN_SUBJECTS
from .pack_manifest import (
    PackIntegrityError,
    PackPathError,
    _has_symlink_component,
    _looks_like_python_file,
    load_pack_manifest,
    validate_pack_xss_and_sanitization,
    validate_safe_relative_path,
    verify_pack_sha256sums,
)

logger = logging.getLogger(__name__)

DEFAULT_R2_BASE_URL = "https://packs.lucern.cc"
DEFAULT_GITHUB_BASE_URL = "https://github.com/ojos0885/Lucern/releases/download/atlas-packs-v1.2.8"
CATALOG_TTL_SECONDS = 300.0
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 20_000
DOWNLOAD_CHUNK_BYTES = 32 * 1024

_ATLAS_DIR = Path(__file__).resolve().parent
_BUNDLED_CATALOG_PATH = _ATLAS_DIR / "atlas_catalog.json"
_SAFE_SUBJECT_RE = re.compile(r"^[a-z0-9_]{2,32}$")
_SAFE_VERSION_RE = re.compile(r"^[0-9A-Za-z._+-]{1,40}$")

TaskStatus = Literal[
    "queued",
    "downloading",
    "verifying",
    "extracting",
    "mounting",
    "completed",
    "failed",
    "cancelled",
]


class PackBusyError(RuntimeError):
    """Raised when an install/uninstall collides with an active operation for the same subject."""


class PackNotFoundError(KeyError):
    """Raised when a requested subject_id or task_id does not exist."""


class PackSecurityError(ValueError):
    """Raised when a downloaded pack fails SHA-256, path, symlink, .py, or XSS verification."""


class PackVersionError(ValueError):
    """Raised when the current app version is older than the pack's ``min_app_version``."""


class _TaskCancelledError(RuntimeError):
    """Internal sentinel raised when a download/install task is cancelled."""


@dataclass
class AtlasPackTask:
    task_id: str
    subject_id: str
    target_version: str
    status: TaskStatus = "queued"
    stage_message: str = ""
    downloaded_bytes: int = 0
    total_bytes: int = 0
    progress_pct: float = 0.0
    source_used: str = ""
    error_code: str | None = None
    error_message: str | None = None
    started_at: float = 0.0
    updated_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _current_app_version() -> str:
    try:
        from deeptutor.__version__ import __version__

        return str(__version__)
    except Exception:
        return "1.2.1"


def get_default_packs_root() -> Path:
    """Resolve ``DEEPTUTOR_DATA_DIR/user/atlas_packs`` dynamically."""
    env_data = (os.environ.get("DEEPTUTOR_DATA_DIR") or "").strip()
    if env_data:
        return Path(env_data).resolve() / "user" / "atlas_packs"
    try:
        from deeptutor.services.path_service import get_path_service

        return get_path_service().get_user_root() / "atlas_packs"
    except Exception:
        return Path.cwd() / "data" / "user" / "atlas_packs"


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _dir_size_bytes(path: Path) -> int:
    if not path.is_dir():
        return 0
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path, followlinks=False):
        dp = Path(dirpath)
        for fname in filenames:
            try:
                total += (dp / fname).stat().st_size
            except OSError:
                pass
    return total


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_version_safe(raw: str) -> Version | None:
    clean = str(raw or "").strip().lstrip("vV")
    if not clean:
        return None
    try:
        return Version(clean)
    except InvalidVersion:
        return None


def _is_version_compatible(current_version: str, min_app_version: str) -> bool:
    if not min_app_version:
        return True
    cur = _parse_version_safe(current_version)
    req = _parse_version_safe(min_app_version)
    if cur is None or req is None:
        return True
    return cur >= req


def _is_newer_version(latest: str, installed: str) -> bool:
    if not latest or not installed or latest == installed:
        return False
    v_lat = _parse_version_safe(latest)
    v_inst = _parse_version_safe(installed)
    if v_lat is not None and v_inst is not None:
        return v_lat > v_inst
    return latest != installed


def _load_bundled_catalog() -> dict[str, Any]:
    if _BUNDLED_CATALOG_PATH.is_file():
        try:
            raw = json.loads(_BUNDLED_CATALOG_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("packs"), list):
                return raw
        except (OSError, json.JSONDecodeError):
            pass
    return {
        "schema_version": "lucern.atlas_catalog.v1",
        "status": "ready",
        "version": "1.2.5",
        "min_app_version": "1.2.1",
        "r2_base_url": DEFAULT_R2_BASE_URL,
        "github_base_url": DEFAULT_GITHUB_BASE_URL,
        "packs": [],
    }


def _is_valid_http_url(url: str) -> bool:
    clean = str(url or "").strip().lower()
    return clean.startswith("https://") or clean.startswith("http://")


def _safe_replace_dir(src: Path, dst: Path) -> None:
    """Replace ``dst`` with ``src`` safely on Windows (cleaning stale destination dir & retrying transient locks)."""
    if dst.exists():
        shutil.rmtree(dst, ignore_errors=False)
    last_exc: OSError | None = None
    for attempt in range(5):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_exc = exc
            time.sleep(0.05 * (attempt + 1))
    if last_exc is not None:
        raise last_exc


class _BoundedStreamReader:
    """Wrap a decompressed stream to enforce an upper byte cap (blocks zstd header/padding bombs)."""

    def __init__(self, inner: Any, max_bytes: int) -> None:
        self._inner = inner
        self._max_bytes = max_bytes
        self._total = 0

    def read(self, size: int = -1) -> bytes:
        data = self._inner.read(size)
        if data:
            self._total += len(data)
            if self._total > self._max_bytes:
                raise PackSecurityError(
                    f"Archive decompressed stream exceeded safety budget ({self._max_bytes} bytes)"
                )
        return data


def _safe_extract_tar_zst(
    archive_path: Path,
    dest_dir: Path,
    *,
    cancel_event: threading.Event | None = None,
) -> None:
    """Safely extract a ``.tar.zst`` archive with zero-trust path, link, bomb, and .py guards."""
    try:
        import zstandard  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Extracting .tar.zst curriculum packs requires 'zstandard'. "
            "Install it with: pip install 'zstandard>=0.22.0'"
        ) from exc

    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest_dir.resolve()
    total_written = 0
    member_count = 0
    seen_files: set[Path] = set()
    # Allow ~16 MB overhead for tar headers/alignment on top of file payload budget
    stream_budget = MAX_ARCHIVE_UNCOMPRESSED_BYTES + 16 * 1024 * 1024

    dctx = zstandard.ZstdDecompressor()
    try:
        with archive_path.open("rb") as raw_fh:
            with dctx.stream_reader(raw_fh) as zstd_reader:
                bounded_reader = _BoundedStreamReader(zstd_reader, stream_budget)
                with tarfile.open(fileobj=bounded_reader, mode="r|") as tar:
                    for member in tar:
                        if cancel_event is not None and cancel_event.is_set():
                            raise _TaskCancelledError("Extraction cancelled by user")
                        member_count += 1
                        if member_count > MAX_ARCHIVE_MEMBERS:
                            raise PackSecurityError(
                                f"Archive exceeds max member limit ({MAX_ARCHIVE_MEMBERS})"
                            )
                        if member.issym() or member.islnk():
                            raise PackSecurityError(
                                f"Symlink/hardlink member is forbidden in curriculum pack: {member.name!r}"
                            )
                        if not (member.isfile() or member.isdir()):
                            raise PackSecurityError(
                                f"Unsupported special tar member type: {member.name!r}"
                            )

                        raw_name = str(member.name or "")
                        if raw_name in {".", "./"}:
                            continue
                        if raw_name.startswith("./"):
                            raw_name = raw_name[2:]
                        if not raw_name:
                            continue

                        try:
                            target = validate_safe_relative_path(
                                raw_name, pack_dir=dest_dir, allow_atlas_escape=False
                            )
                        except PackPathError as exc:
                            raise PackSecurityError(str(exc)) from exc

                        if not target.is_relative_to(dest_resolved):
                            raise PackSecurityError(
                                f"Archive member escapes staging root: {member.name!r}"
                            )
                        rel_parts = list(target.relative_to(dest_resolved).parts)
                        if _has_symlink_component(dest_resolved, rel_parts):
                            raise PackSecurityError(
                                f"Symlink component detected during extraction: {member.name!r}"
                            )

                        if member.isdir():
                            target.mkdir(parents=True, exist_ok=True)
                            continue

                        if target in seen_files:
                            raise PackSecurityError(
                                f"Duplicate archive entry is forbidden: {member.name!r}"
                            )
                        seen_files.add(target)

                        if member.size < 0 or total_written + member.size > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
                            raise PackSecurityError(
                                f"Archive exceeds max uncompressed size limit ({MAX_ARCHIVE_UNCOMPRESSED_BYTES} bytes)"
                            )

                        target.parent.mkdir(parents=True, exist_ok=True)
                        extracted = tar.extractfile(member)
                        if extracted is None:
                            raise PackSecurityError(f"Unreadable tar file member: {member.name!r}")

                        first_chunk = True
                        with target.open("wb") as out_fh:
                            while True:
                                if cancel_event is not None and cancel_event.is_set():
                                    raise _TaskCancelledError("Extraction cancelled by user")
                                chunk = extracted.read(DOWNLOAD_CHUNK_BYTES)
                                if not chunk:
                                    break
                                if first_chunk:
                                    first_chunk = False
                                    head = chunk[:128]
                                    if head.startswith(b"#!") and b"python" in head.lower():
                                        raise PackSecurityError(
                                            f"Executable Python script shebang forbidden: {member.name!r}"
                                        )
                                total_written += len(chunk)
                                if total_written > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
                                    raise PackSecurityError(
                                        "Archive decompressed stream exceeded safety budget"
                                    )
                                out_fh.write(chunk)

                        if _looks_like_python_file(target):
                            raise PackSecurityError(
                                f"Executable Python file forbidden in curriculum pack: {member.name!r}"
                            )
    except _TaskCancelledError:
        raise
    except (tarfile.TarError, OSError, ValueError) as exc:
        if isinstance(exc, PackSecurityError):
            raise
        raise PackSecurityError(f"Invalid or corrupted .tar.zst archive: {exc}") from exc


def validate_extracted_pack(pack_dir: Path, *, expected_subject_id: str) -> Any:
    """Run full fail-closed manifest, SHA256SUMS, and XSS verification on an extracted pack."""
    try:
        manifest = load_pack_manifest(pack_dir)
    except Exception as exc:
        raise PackSecurityError(f"Invalid pack manifest: {exc}") from exc

    subject_ids = [s.subject_id for s in manifest.subjects]
    if expected_subject_id not in subject_ids:
        raise PackSecurityError(
            f"Pack subject mismatch: expected {expected_subject_id!r}, manifest declares {subject_ids!r}"
        )

    sums_report = verify_pack_sha256sums(pack_dir, manifest, strict_all_files=True)
    if not sums_report.get("ok"):
        errs = "; ".join(sums_report.get("errors") or ["SHA256SUMS verification failed"])
        raise PackIntegrityError(f"Pack SHA256SUMS verification failed: {errs}")

    xss_errors = validate_pack_xss_and_sanitization(pack_dir, manifest, scan_all_files=True)
    if xss_errors:
        raise PackSecurityError(f"Pack XSS/sanitization check failed: {'; '.join(xss_errors[:5])}")

    return manifest


class AtlasPackManager:
    """Thread-safe atomic manager for on-demand Lucern STEM curriculum packs."""

    def __init__(
        self,
        *,
        packs_root: Path | None = None,
        r2_base_url: str | None = None,
        github_base_url: str | None = None,
        app_version: str | None = None,
        registry_getter: Callable[[], Any] | None = None,
        http_timeout: float = 30.0,
        offline_only: bool = False,
        builtin_atlas_dir: Path | None = None,
    ) -> None:
        self._packs_root_override = Path(packs_root).resolve() if packs_root is not None else None
        self._r2_base_url = (
            r2_base_url
            or os.environ.get("LUCERN_ATLAS_R2_BASE_URL")
            or DEFAULT_R2_BASE_URL
        ).rstrip("/")
        self._github_base_url = (
            github_base_url
            or os.environ.get("LUCERN_ATLAS_GH_BASE_URL")
            or DEFAULT_GITHUB_BASE_URL
        ).rstrip("/")
        self._official_sources = (
            self._r2_base_url == DEFAULT_R2_BASE_URL
            and self._github_base_url == DEFAULT_GITHUB_BASE_URL
        )
        self._app_version_override = app_version
        self._registry_getter = registry_getter
        self._http_timeout = float(http_timeout)
        self._offline_only = offline_only
        self._builtin_atlas_dir = (
            Path(builtin_atlas_dir).resolve() if builtin_atlas_dir is not None else _ATLAS_DIR
        )

        self._state_lock = threading.RLock()
        self._index_lock = threading.Lock()
        self._catalog_network_lock = threading.Lock()
        self._catalog_check: tuple[Path, float] | None = None
        self._subject_locks: dict[str, threading.Lock] = {}
        self._tasks: dict[str, AtlasPackTask] = {}
        self._active_task_by_subject: dict[str, str] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._worker_threads: dict[str, threading.Thread] = {}

    @property
    def packs_root(self) -> Path:
        if self._packs_root_override is not None:
            return self._packs_root_override
        return get_default_packs_root()

    @property
    def catalog_cache_path(self) -> Path:
        return self.packs_root / "catalog_cache.json"

    @property
    def installed_index_path(self) -> Path:
        return self.packs_root / "installed.json"

    @property
    def staging_dir(self) -> Path:
        return self.packs_root / ".staging"

    @property
    def installed_packs_dir(self) -> Path:
        return self.packs_root / "packs"

    @property
    def app_version(self) -> str:
        return self._app_version_override or _current_app_version()

    def _get_registry(self) -> Any:
        if self._registry_getter is not None:
            return self._registry_getter()
        from .loader import get_atlas_registry

        return get_atlas_registry()

    def _subject_lock(self, subject_id: str) -> threading.Lock:
        with self._state_lock:
            lock = self._subject_locks.get(subject_id)
            if lock is None:
                lock = threading.Lock()
                self._subject_locks[subject_id] = lock
            return lock

    @staticmethod
    def _validate_subject_id(subject_id: str) -> str:
        clean = str(subject_id or "").strip()
        if not clean or not _SAFE_SUBJECT_RE.fullmatch(clean):
            raise PackNotFoundError(f"Invalid subject_id: {subject_id!r}")
        return clean

    def read_installed_index(self) -> dict[str, dict[str, Any]]:
        path = self.installed_index_path
        if not path.is_file():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(raw, dict):
            return {}
        packs = raw.get("packs")
        if isinstance(packs, dict):
            return {
                str(k): dict(v)
                for k, v in packs.items()
                if isinstance(v, dict) and _SAFE_SUBJECT_RE.fullmatch(str(k))
            }
        # Support flat {subject_id: {...}} format too
        return {
            str(k): dict(v)
            for k, v in raw.items()
            if isinstance(v, dict) and _SAFE_SUBJECT_RE.fullmatch(str(k))
        }

    def _write_installed_index(self, packs_map: dict[str, dict[str, Any]]) -> None:
        payload = {
            "schema_version": 1,
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "packs": packs_map,
        }
        _atomic_write_json(self.installed_index_path, payload)

    def _resolve_active_dir(self, subject_id: str, rec: dict[str, Any] | None) -> Path | None:
        if not rec:
            return None
        active_raw = str(rec.get("active_dir") or "").strip()
        if active_raw:
            cand = Path(active_raw)
            if cand.is_dir():
                return cand
        ver = str(rec.get("version") or "").strip()
        if ver and _SAFE_VERSION_RE.fullmatch(ver):
            fallback = self.installed_packs_dir / subject_id / ver
            if fallback.is_dir():
                return fallback
        return None

    def _has_builtin_subject(self, subject_id: str) -> bool:
        return (self._builtin_atlas_dir / "subjects" / subject_id / "curriculum_plan.json").is_file()

    def _read_catalog_cache(self) -> dict[str, Any] | None:
        if not self.catalog_cache_path.is_file():
            return None
        try:
            raw = json.loads(self.catalog_cache_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("catalog"), dict):
                return raw
        except (OSError, json.JSONDecodeError):
            pass
        return None

    def _fetch_remote_catalog(
        self,
        *,
        cached_etag: str | None = None,
    ) -> tuple[dict[str, Any] | None, str | None, str]:
        """Try R2 primary catalog URL, then GitHub Releases fallback."""
        sources = [
            ("r2", f"{self._r2_base_url}/atlas_catalog.json"),
            ("github", f"{self._github_base_url}/atlas_catalog.json"),
        ]
        headers: dict[str, str] = {"Accept": "application/json"}
        if cached_etag:
            headers["If-None-Match"] = cached_etag

        with httpx.Client(timeout=min(self._http_timeout, 10.0), follow_redirects=True) as client:
            for src_name, url in sources:
                try:
                    req_headers = headers if src_name == "r2" else {"Accept": "application/json"}
                    resp = client.get(url, headers=req_headers)
                    if resp.status_code == 304 and src_name == "r2":
                        return None, cached_etag, "cache_not_modified"
                    if resp.status_code == 200:
                        data = resp.json()
                        if isinstance(data, dict) and isinstance(data.get("packs"), list) and data["packs"]:
                            return data, resp.headers.get("ETag"), src_name
                except (httpx.HTTPError, ValueError, OSError) as exc:
                    logger.debug("Catalog fetch failed from %s (%s): %s", src_name, url, exc)
                    continue
        return None, None, "fallback"

    def _check_catalog_in_background(self) -> None:
        """Check once per cache interval, even when offline or the CDN lags."""
        from contextvars import copy_context

        path = self.catalog_cache_path
        now = time.monotonic()
        with self._state_lock:
            prior = self._catalog_check
            if prior and prior[0] == path and now < prior[1]:
                return
            self._catalog_check = (path, now + CATALOG_TTL_SECONDS)

        def refresh() -> None:
            try:
                with self._catalog_network_lock:
                    if self.catalog_cache_path == path:
                        self._read_catalog(force_refresh=False, local_first=False)
            except Exception:
                logger.debug("Background catalog refresh unavailable", exc_info=True)

        worker = threading.Thread(
            target=copy_context().run, args=(refresh,), name="atlas-catalog-refresh", daemon=True
        )
        try:
            worker.start()
        except RuntimeError:
            logger.debug("Catalog worker unavailable", exc_info=True)

    def get_raw_catalog(self, *, force_refresh: bool = False) -> tuple[dict[str, Any], str]:
        """Read a refreshed catalog, including explicit user refreshes and private mirrors."""
        with self._catalog_network_lock:
            return self._read_catalog(force_refresh=force_refresh, local_first=False)

    def _catalog_for_course(self, *, force_refresh: bool) -> tuple[dict[str, Any], str]:
        if force_refresh or not self._official_sources:
            return self.get_raw_catalog(force_refresh=force_refresh)
        return self._read_catalog(force_refresh=False, local_first=True)

    def _read_catalog(
        self, *, force_refresh: bool, local_first: bool
    ) -> tuple[dict[str, Any], str]:
        # A fresh TTL or an HTTP 304 must not hide a curriculum update
        # bundled with a newer desktop client. Custom catalogs keep their
        # independent versioning (local deployments and offline mirrors).
        bundled = _load_bundled_catalog() if self._official_sources else {}
        floor = _parse_version_safe(bundled.get("version")) if bundled.get("packs") else None

        def acceptable(data: dict[str, Any]) -> bool:
            if floor is None:
                return True
            version = _parse_version_safe(data.get("version"))
            if version is None or version < floor:
                return False
            if version == floor:
                # A release's filenames, bytes and URLs are immutable.
                return data.get("packs") == bundled.get("packs")
            return _is_version_compatible(self.app_version, data.get("min_app_version", ""))

        cached = self._read_catalog_cache()
        if cached and not acceptable(cached["catalog"]):
            cached = None
        now = time.time()
        if (
            not force_refresh
            and cached is not None
            and (now - float(cached.get("fetched_at") or 0.0)) < CATALOG_TTL_SECONDS
            and (cached["catalog"].get("packs") or [])
        ):
            return cached["catalog"], "cache"

        if local_first and floor is not None:
            # The released desktop carries a complete, pinned catalog. Listing
            # installed courses and selecting a download must not await both CDNs.
            if not self._offline_only:
                self._check_catalog_in_background()
            if cached and cached["catalog"].get("packs"):
                return cached["catalog"], "stale_cache"
            return bundled, "bundled"

        if not self._offline_only:
            etag = str(cached.get("etag") or "") if cached else None
            remote, new_etag, source = self._fetch_remote_catalog(cached_etag=etag or None)
            if source == "cache_not_modified" and cached is not None:
                _atomic_write_json(
                    self.catalog_cache_path,
                    {
                        "fetched_at": now,
                        "etag": new_etag or etag or "",
                        "source": cached.get("source", "r2"),
                        "catalog": cached["catalog"],
                    },
                )
                return cached["catalog"], "r2_not_modified"
            if (
                remote is not None
                and acceptable(remote)
                and not (
                    self._official_sources
                    and cached
                    and _is_newer_version(cached["catalog"].get("version"), remote.get("version"))
                )
            ):
                _atomic_write_json(
                    self.catalog_cache_path,
                    {
                        "fetched_at": now,
                        "etag": new_etag or "",
                        "source": source,
                        "catalog": remote,
                    },
                )
                return remote, source

        if cached is not None and (cached["catalog"].get("packs") or []):
            return cached["catalog"], "stale_cache"

        return bundled or _load_bundled_catalog(), "bundled"

    def get_catalog_view(self, *, force_refresh: bool = False) -> dict[str, Any]:
        """Return full catalog merged with live installation state, disk usage, and active tasks."""
        raw_catalog, catalog_source = self._catalog_for_course(force_refresh=force_refresh)
        installed_map = self.read_installed_index()
        # Only a built-in course needs a live registry check. In a slim
        # desktop build, listing a course must not import/mount every pack.
        # Opening a course still validates and mounts through AtlasRegistry.
        registry = None

        items: list[dict[str, Any]] = []
        missing_restored_subjects: list[str] = []
        total_installed_bytes = 0
        installed_count = 0
        update_available_count = 0

        for entry in raw_catalog.get("packs") or []:
            if not isinstance(entry, dict):
                continue
            sid = str(entry.get("subject_id") or "").strip()
            if not sid:
                continue
            latest_ver = str(entry.get("version") or raw_catalog.get("version") or "1.2.5")
            min_app_ver = str(entry.get("min_app_version") or raw_catalog.get("min_app_version") or "1.2.1")

            inst_rec = installed_map.get(sid)
            active_dir = self._resolve_active_dir(sid, inst_rec)
            has_pack_on_disk = bool(active_dir and active_dir.is_dir())
            builtin_mounted = False
            if not has_pack_on_disk and self._has_builtin_subject(sid):
                if registry is None:
                    registry = self._get_registry()
                builtin_mounted = registry.is_subject_installed(sid)

            if has_pack_on_disk and inst_rec is not None:
                installed_source = "pack"
                installed_flag = True
                installed_version: str | None = str(inst_rec.get("version") or latest_ver)
                local_size = int(inst_rec.get("local_size_bytes") or 0) or _dir_size_bytes(active_dir)
                total_installed_bytes += local_size
                update_avail = _is_newer_version(latest_ver, installed_version)
            elif builtin_mounted:
                installed_source = "builtin"
                installed_flag = True
                installed_version = latest_ver
                local_size = 0
                update_avail = False
            else:
                installed_source = "none"
                installed_flag = False
                installed_version = None
                local_size = 0
                update_avail = False
                if inst_rec is not None and not has_pack_on_disk:
                    missing_restored_subjects.append(sid)

            if installed_flag:
                installed_count += 1
            if update_avail:
                update_available_count += 1

            active_task = self.get_active_task_for_subject(sid)
            items.append(
                {
                    "subject_id": sid,
                    "pack_id": str(entry.get("pack_id") or f"lucern-pack-{sid}"),
                    "name_zh": str(entry.get("name_zh") or sid),
                    "name_en": str(entry.get("name_en") or sid),
                    "grade_band": str(entry.get("grade_band") or "high_school"),
                    "discipline_family": str(entry.get("discipline_family") or "math"),
                    "version": latest_ver,
                    "min_app_version": min_app_ver,
                    "compatible": _is_version_compatible(self.app_version, min_app_ver),
                    "size_bytes": int(entry.get("size_bytes") or 0),
                    "uncompressed_bytes": int(entry.get("uncompressed_bytes") or 0),
                    "sha256": str(entry.get("sha256") or ""),
                    "r2_url": str(entry.get("r2_url") or ""),
                    "github_url": str(entry.get("github_url") or ""),
                    "kc_count": int(entry.get("kc_count") or 0),
                    "unit_count": int(entry.get("unit_count") or 0),
                    "edition_count": int(entry.get("edition_count") or 0),
                    "installed": installed_flag,
                    "installed_source": installed_source,
                    "installed_version": installed_version,
                    "update_available": update_avail,
                    "local_size_bytes": local_size,
                    "active_task": active_task.to_dict() if active_task is not None else None,
                }
            )

        return {
            "schema_version": "lucern.atlas_catalog.v1",
            "catalog_source": catalog_source,
            "app_version": self.app_version,
            "installed_count": installed_count,
            "total_count": len(items),
            "update_available_count": update_available_count,
            "total_installed_bytes": total_installed_bytes,
            "missing_restored_subjects": missing_restored_subjects,
            "packs": items,
        }

    def get_catalog_entry(self, subject_id: str, *, force_refresh: bool = False) -> dict[str, Any]:
        sid = self._validate_subject_id(subject_id)
        raw_catalog, _ = self._catalog_for_course(force_refresh=force_refresh)
        for entry in raw_catalog.get("packs") or []:
            if isinstance(entry, dict) and str(entry.get("subject_id") or "").strip() == sid:
                return dict(entry)
        raise PackNotFoundError(f"Unknown curriculum pack subject_id: {sid!r}")

    def get_task(self, task_id: str) -> AtlasPackTask | None:
        with self._state_lock:
            task = self._tasks.get(str(task_id or "").strip())
            if task is None:
                return None
            return AtlasPackTask(**task.to_dict())

    def get_active_task_for_subject(self, subject_id: str) -> AtlasPackTask | None:
        with self._state_lock:
            tid = self._active_task_by_subject.get(subject_id)
            if not tid:
                return None
            task = self._tasks.get(tid)
            if task is None or task.status in {"completed", "failed", "cancelled"}:
                return None
            return AtlasPackTask(**task.to_dict())

    def _update_task(self, task_id: str, **updates: Any) -> None:
        with self._state_lock:
            task = self._tasks.get(task_id)
            if task is None:
                return
            for k, v in updates.items():
                if hasattr(task, k):
                    setattr(task, k, v)
            task.updated_at = time.time()

    def _download_archive_resumable(
        self,
        *,
        sources: list[tuple[str, str]],
        part_path: Path,
        expected_size: int,
        expected_sha: str,
        task_id: str,
        cancel_event: threading.Event,
    ) -> str:
        """Download archive into ``part_path`` with HTTP ``Range`` resume, SHA-256 verification, and R2 -> GitHub failover."""
        part_path.parent.mkdir(parents=True, exist_ok=True)
        last_error: Exception | None = None
        last_integrity_error: PackIntegrityError | None = None
        max_download_bytes = (
            expected_size if expected_size > 0 else MAX_ARCHIVE_UNCOMPRESSED_BYTES
        )

        for source_name, url in sources:
            if not url or not _is_valid_http_url(url):
                continue
            for attempt in range(2):
                if cancel_event.is_set():
                    raise _TaskCancelledError("Download cancelled by user")

                offset = part_path.stat().st_size if part_path.is_file() else 0
                if expected_size > 0 and offset == expected_size:
                    actual_sha = _sha256_file(part_path).lower()
                    if actual_sha == expected_sha:
                        self._update_task(
                            task_id,
                            downloaded_bytes=offset,
                            total_bytes=expected_size,
                            progress_pct=100.0,
                            source_used=source_name,
                        )
                        return source_name
                    # Stale/corrupted .part of matching size -> discard and re-download cleanly
                    part_path.unlink(missing_ok=True)
                    offset = 0
                if expected_size > 0 and offset > expected_size:
                    part_path.unlink(missing_ok=True)
                    offset = 0

                headers: dict[str, str] = {}
                if offset > 0:
                    headers["Range"] = f"bytes={offset}-"

                self._update_task(
                    task_id,
                    status="downloading",
                    source_used=source_name,
                    downloaded_bytes=offset,
                    total_bytes=expected_size,
                    progress_pct=round((offset / expected_size) * 100.0, 1) if expected_size > 0 else 0.0,
                    stage_message=f"Connecting to {source_name}",
                )

                try:
                    with httpx.Client(timeout=self._http_timeout, follow_redirects=True) as client:
                        with client.stream("GET", url, headers=headers) as resp:
                            if resp.status_code == 416:
                                part_path.unlink(missing_ok=True)
                                offset = 0
                                continue

                            if resp.status_code == 206:
                                cr = resp.headers.get("Content-Range", "")
                                if offset > 0 and not cr.startswith(f"bytes {offset}-"):
                                    raise httpx.HTTPStatusError(
                                        f"Unexpected Content-Range {cr!r} for offset {offset}",
                                        request=resp.request,
                                        response=resp,
                                    )
                                open_mode = "ab"
                                content_len = int(resp.headers.get("Content-Length") or 0)
                                total_size = expected_size or (offset + content_len)
                            elif resp.status_code == 200:
                                open_mode = "wb"
                                offset = 0
                                total_size = expected_size or int(resp.headers.get("Content-Length") or 0)
                            else:
                                raise httpx.HTTPStatusError(
                                    f"HTTP {resp.status_code} from {source_name}",
                                    request=resp.request,
                                    response=resp,
                                )

                            self._update_task(
                                task_id,
                                status="downloading",
                                source_used=source_name,
                                downloaded_bytes=offset,
                                total_bytes=total_size,
                                progress_pct=round((offset / total_size) * 100.0, 1) if total_size > 0 else 0.0,
                                stage_message=f"Downloading from {source_name}",
                            )

                            downloaded = offset
                            with part_path.open(open_mode) as out_fh:
                                for chunk in resp.iter_bytes(chunk_size=DOWNLOAD_CHUNK_BYTES):
                                    if cancel_event.is_set():
                                        raise _TaskCancelledError("Download cancelled by user")
                                    if not chunk:
                                        continue
                                    downloaded += len(chunk)
                                    if downloaded > max_download_bytes:
                                        raise PackSecurityError(
                                            f"Download from {source_name} exceeded allowed archive size ({max_download_bytes} bytes)"
                                        )
                                    out_fh.write(chunk)
                                    pct = (
                                        min(99.5, max(1.0, round((downloaded / total_size) * 100.0, 1)))
                                        if total_size > 0
                                        else 0.0
                                    )
                                    self._update_task(
                                        task_id,
                                        downloaded_bytes=downloaded,
                                        total_bytes=total_size,
                                        progress_pct=pct,
                                        source_used=source_name,
                                    )

                            if expected_size > 0 and part_path.stat().st_size < expected_size:
                                raise httpx.RemoteProtocolError(
                                    f"Truncated stream from {source_name}: got {part_path.stat().st_size}/{expected_size}"
                                )

                            self._update_task(
                                task_id,
                                status="verifying",
                                downloaded_bytes=part_path.stat().st_size,
                                total_bytes=total_size or part_path.stat().st_size,
                                progress_pct=100.0,
                                source_used=source_name,
                                stage_message="Verifying archive SHA-256",
                            )
                            actual_sha = _sha256_file(part_path).lower()
                            if actual_sha != expected_sha:
                                part_path.unlink(missing_ok=True)
                                last_integrity_error = PackIntegrityError(
                                    f"Archive SHA-256 mismatch from {source_name}: expected {expected_sha}, got {actual_sha}"
                                )
                                logger.warning("%s", last_integrity_error)
                                # If resumed from an earlier partial file, retry once clean on this source;
                                # otherwise fail over to the next source (e.g. R2 -> GitHub Releases).
                                if offset > 0 and attempt == 0:
                                    continue
                                break
                            return source_name
                except (_TaskCancelledError, PackSecurityError):
                    part_path.unlink(missing_ok=True)
                    raise
                except (httpx.HTTPError, OSError) as exc:
                    last_error = exc
                    logger.warning(
                        "Atlas pack download attempt %d failed from %s (%s): %s",
                        attempt + 1,
                        source_name,
                        url,
                        exc,
                    )
                    if attempt == 0 and part_path.is_file() and part_path.stat().st_size > 0:
                        # Retry once on the same source with Range resume before failing over
                        continue
                    break

        if last_integrity_error is not None:
            raise last_integrity_error
        raise RuntimeError(f"All download sources failed: {last_error}")

    def _install_sync_core(
        self,
        *,
        subject_id: str,
        entry: dict[str, Any],
        task_id: str,
        cancel_event: threading.Event,
    ) -> dict[str, Any]:
        version = str(entry.get("version") or "1.2.5").strip()
        if not _SAFE_VERSION_RE.fullmatch(version):
            raise PackSecurityError(f"Unsafe pack version string: {version!r}")

        min_app_version = str(entry.get("min_app_version") or "").strip()
        if not _is_version_compatible(self.app_version, min_app_version):
            raise PackVersionError(
                f"Pack {subject_id}@{version} requires Lucern >= {min_app_version} (current: {self.app_version})"
            )

        expected_sha = str(entry.get("sha256") or "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
            raise PackSecurityError(f"Catalog entry for {subject_id} has invalid sha256: {expected_sha!r}")

        expected_size = int(entry.get("size_bytes") or 0)
        filename = str(entry.get("filename") or f"lucern-pack-{subject_id}-{version}.tar.zst")
        if "/" in filename or "\\" in filename or ".." in filename:
            raise PackSecurityError(f"Unsafe catalog filename: {filename!r}")

        part_path = self.staging_dir / f"{filename}.{expected_sha[:12]}.part"
        extract_dir = self.staging_dir / f"extract-{subject_id}-{uuid.uuid4().hex}"

        lock = self._subject_lock(subject_id)
        with lock:
            try:
                primary = str(entry.get("r2_url") or "").strip()
                sources = [("r2", primary)]
                # The release mirror carries the pinned files even while the
                # dedicated pack CDN still serves the previous catalog.
                if (
                    self._official_sources
                    and primary == f"{DEFAULT_R2_BASE_URL}/packs/{version}/{filename}"
                ):
                    sources.append(("r2", f"https://releases.lucern.cc/packs/{version}/{filename}"))
                sources.append(("github", str(entry.get("github_url") or "").strip()))
                source_used = self._download_archive_resumable(
                    sources=sources,
                    part_path=part_path,
                    expected_size=expected_size,
                    expected_sha=expected_sha,
                    task_id=task_id,
                    cancel_event=cancel_event,
                )

                if cancel_event.is_set():
                    raise _TaskCancelledError("Install cancelled before extraction")

                self._update_task(
                    task_id,
                    status="extracting",
                    stage_message="Extracting and scanning curriculum pack",
                )
                try:
                    _safe_extract_tar_zst(part_path, extract_dir, cancel_event=cancel_event)
                    if cancel_event.is_set():
                        raise _TaskCancelledError("Install cancelled during extraction")
                    validate_extracted_pack(extract_dir, expected_subject_id=subject_id)
                except (PackSecurityError, PackIntegrityError):
                    part_path.unlink(missing_ok=True)
                    raise

                # Atomically cross the point-of-no-return into "mounting" under _state_lock
                # so cancel_task() can never disagree with an in-progress atomic commit.
                with self._state_lock:
                    task_obj = self._tasks.get(task_id)
                    if cancel_event.is_set() or (task_obj is not None and task_obj.status == "cancelled"):
                        raise _TaskCancelledError("Install cancelled before atomic mount")
                    if task_obj is not None:
                        task_obj.status = "mounting"
                        task_obj.stage_message = "Activating and hot-mounting pack"
                        task_obj.updated_at = time.time()

                subj_root = self.installed_packs_dir / subject_id
                subj_root.mkdir(parents=True, exist_ok=True)
                target_dir = subj_root / version
                prev_dir = subj_root / ".prev"

                with self._index_lock:
                    prev_record = self.read_installed_index().get(subject_id)
                prev_active_path = self._resolve_active_dir(subject_id, prev_record)

                if prev_dir.exists():
                    shutil.rmtree(prev_dir, ignore_errors=False)

                moved_prev_from: Path | None = None
                if prev_active_path is not None and prev_active_path.exists():
                    _safe_replace_dir(prev_active_path, prev_dir)
                    moved_prev_from = prev_active_path
                elif target_dir.exists():
                    _safe_replace_dir(target_dir, prev_dir)
                    moved_prev_from = target_dir

                registry = self._get_registry()
                try:
                    _safe_replace_dir(extract_dir, target_dir)
                    registry.mount_pack(target_dir, eager=False)
                    # Verify the subject curriculum plan loads cleanly before committing
                    subj_spec = registry.get_subject_or_none(subject_id)
                    if subj_spec is None:
                        raise RuntimeError(f"Hot-mount failed: subject {subject_id!r} not visible in registry")
                    # Force-load units to prove curriculum_plan.json & units are valid
                    kcs = registry.iter_subject_kcs(subject_id)
                    if not kcs:
                        raise RuntimeError(f"Hot-mount failed: subject {subject_id!r} loaded 0 KCs")
                except Exception as mount_exc:
                    # Rollback atomically to .prev so existing installed version is 100% intact
                    if target_dir.exists():
                        shutil.rmtree(target_dir, ignore_errors=True)
                    if moved_prev_from is not None and prev_dir.exists():
                        moved_prev_from.parent.mkdir(parents=True, exist_ok=True)
                        _safe_replace_dir(prev_dir, moved_prev_from)
                        try:
                            registry.mount_pack(moved_prev_from, eager=False)
                        except Exception:
                            logger.exception("Rollback remount failed for %s", subject_id)
                    else:
                        try:
                            registry.unmount_pack(subject_id)
                        except Exception:
                            pass
                    raise RuntimeError(f"mount_failed: {mount_exc}") from mount_exc

                local_bytes = _dir_size_bytes(target_dir)
                new_record = {
                    "subject_id": subject_id,
                    "version": version,
                    "sha256": expected_sha,
                    "active_dir": str(target_dir.resolve()),
                    "installed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "size_bytes": expected_size,
                    "local_size_bytes": local_bytes,
                    "source_used": source_used,
                }
                # Serialize read-modify-write of installed.json across concurrent multi-subject installs
                with self._index_lock:
                    installed_map = self.read_installed_index()
                    installed_map[subject_id] = new_record
                    self._write_installed_index(installed_map)

                if prev_dir.exists():
                    shutil.rmtree(prev_dir, ignore_errors=True)
                part_path.unlink(missing_ok=True)

                self._update_task(
                    task_id,
                    status="completed",
                    progress_pct=100.0,
                    stage_message="Installed and hot-mounted",
                )
                return new_record
            finally:
                if extract_dir.exists():
                    shutil.rmtree(extract_dir, ignore_errors=True)

    def start_install(
        self,
        subject_id: str,
        *,
        force_refresh_catalog: bool = False,
        catalog_entry_override: dict[str, Any] | None = None,
    ) -> AtlasPackTask:
        """Start an asynchronous install/update task (idempotent if already active)."""
        sid = self._validate_subject_id(subject_id)
        entry = (
            dict(catalog_entry_override)
            if catalog_entry_override is not None
            else self.get_catalog_entry(sid, force_refresh=force_refresh_catalog)
        )
        version = str(entry.get("version") or "1.2.5").strip()
        min_app_version = str(entry.get("min_app_version") or "").strip()
        if not _is_version_compatible(self.app_version, min_app_version):
            raise PackVersionError(
                f"Pack {sid}@{version} requires Lucern >= {min_app_version} (current: {self.app_version})"
            )

        with self._state_lock:
            existing = self.get_active_task_for_subject(sid)
            if existing is not None:
                return existing
            # If a previously cancelled worker thread is still winding down, refuse concurrent spawn
            prev_tid = self._active_task_by_subject.get(sid)
            prev_thread = self._worker_threads.get(prev_tid) if prev_tid else None
            if prev_thread is not None and prev_thread.is_alive():
                raise PackBusyError(f"Previous installation task for {sid!r} is still shutting down")

            now = time.time()
            task_id = f"ap_{sid}_{uuid.uuid4().hex[:12]}"
            task = AtlasPackTask(
                task_id=task_id,
                subject_id=sid,
                target_version=version,
                status="queued",
                stage_message="Queued for download",
                total_bytes=int(entry.get("size_bytes") or 0),
                started_at=now,
                updated_at=now,
            )
            cancel_event = threading.Event()
            self._tasks[task_id] = task
            self._active_task_by_subject[sid] = task_id
            self._cancel_events[task_id] = cancel_event

            def _worker() -> None:
                try:
                    self._install_sync_core(
                        subject_id=sid,
                        entry=entry,
                        task_id=task_id,
                        cancel_event=cancel_event,
                    )
                except _TaskCancelledError:
                    self._update_task(
                        task_id,
                        status="cancelled",
                        error_code="cancelled",
                        error_message="Installation cancelled",
                        stage_message="Cancelled",
                    )
                except PackVersionError as exc:
                    self._update_task(
                        task_id,
                        status="failed",
                        error_code="app_version_too_old",
                        error_message=str(exc),
                        stage_message="App update required",
                    )
                except PackIntegrityError as exc:
                    self._update_task(
                        task_id,
                        status="failed",
                        error_code="checksum_mismatch",
                        error_message=str(exc),
                        stage_message="Checksum verification failed",
                    )
                except PackSecurityError as exc:
                    self._update_task(
                        task_id,
                        status="failed",
                        error_code="security_rejected",
                        error_message=str(exc),
                        stage_message="Pack rejected by security checks",
                    )
                except Exception as exc:
                    msg = str(exc)
                    code = "mount_failed" if "mount_failed" in msg else "download_failed"
                    self._update_task(
                        task_id,
                        status="failed",
                        error_code=code,
                        error_message=msg,
                        stage_message="Installation failed",
                    )
                finally:
                    with self._state_lock:
                        if self._active_task_by_subject.get(sid) == task_id:
                            self._active_task_by_subject.pop(sid, None)
                        self._worker_threads.pop(task_id, None)
                        self._cancel_events.pop(task_id, None)
                        # Bound historical task memory while keeping active tasks intact
                        if len(self._tasks) > 256:
                            terminal_ids = [
                                tid
                                for tid, t_item in sorted(
                                    self._tasks.items(), key=lambda kv: kv[1].updated_at
                                )
                                if t_item.status in {"completed", "failed", "cancelled"}
                                and tid != task_id
                            ]
                            for old_tid in terminal_ids[: len(self._tasks) - 256]:
                                self._tasks.pop(old_tid, None)

            t = threading.Thread(target=_worker, name=f"atlas-pack-{sid}", daemon=True)
            self._worker_threads[task_id] = t
            t.start()
            return AtlasPackTask(**task.to_dict())

    def install_blocking(
        self,
        subject_id: str,
        *,
        force_refresh_catalog: bool = False,
        catalog_entry_override: dict[str, Any] | None = None,
        timeout: float = 120.0,
    ) -> AtlasPackTask:
        """Convenience synchronous install helper (used by CLI & integration tests)."""
        task = self.start_install(
            subject_id,
            force_refresh_catalog=force_refresh_catalog,
            catalog_entry_override=catalog_entry_override,
        )
        deadline = time.time() + timeout
        while time.time() < deadline:
            cur = self.get_task(task.task_id)
            if cur is None or cur.status in {"completed", "failed", "cancelled"}:
                return cur or task
            time.sleep(0.02)
        raise TimeoutError(f"Timed out waiting for pack install {task.task_id}")

    def cancel_task(self, task_id: str) -> AtlasPackTask:
        tid = str(task_id or "").strip()
        with self._state_lock:
            task = self._tasks.get(tid)
            if task is None:
                raise PackNotFoundError(f"Unknown atlas pack task: {tid!r}")
            ev = self._cancel_events.get(tid)
            if ev is not None:
                ev.set()
            if task.status in {"queued", "downloading", "verifying", "extracting"}:
                task.status = "cancelled"
                task.error_code = "cancelled"
                task.error_message = "Installation cancelled"
                task.updated_at = time.time()
            return AtlasPackTask(**task.to_dict())

    def uninstall(self, subject_id: str) -> dict[str, Any]:
        """Hot-unmount and delete static pack files while strictly preserving user DB/learning progress."""
        sid = self._validate_subject_id(subject_id)
        with self._state_lock:
            active_tid = self._active_task_by_subject.get(sid)
            active_worker = self._worker_threads.get(active_tid) if active_tid else None
            if self.get_active_task_for_subject(sid) is not None or (
                active_worker is not None and active_worker.is_alive()
            ):
                raise PackBusyError(f"Cannot uninstall {sid!r} while an installation is in progress")

        lock = self._subject_lock(sid)
        if not lock.acquire(blocking=False):
            raise PackBusyError(f"Cannot uninstall {sid!r} while another operation holds its lock")
        try:
            subj_root = self.installed_packs_dir / sid
            freed_bytes = _dir_size_bytes(subj_root) if subj_root.is_dir() else 0

            registry = self._get_registry()
            unmounted = bool(registry.unmount_pack(sid))

            removed_disk = False
            if subj_root.exists():
                shutil.rmtree(subj_root)
                removed_disk = True

            with self._index_lock:
                installed_map = self.read_installed_index()
                removed_index = installed_map.pop(sid, None) is not None
                if removed_index:
                    self._write_installed_index(installed_map)

            return {
                "subject_id": sid,
                "uninstalled": unmounted or removed_disk or removed_index,
                "freed_bytes": freed_bytes,
                "learning_progress_preserved": True,
            }
        finally:
            lock.release()

    def mount_all_installed(self, registry: Any | None = None) -> list[str]:
        """Scan ``installed.json`` and hot-mount all valid packs on startup (fail-safe)."""
        reg = registry if registry is not None else self._get_registry()
        installed_map = self.read_installed_index()
        mounted: list[str] = []
        for sid, rec in sorted(installed_map.items()):
            active_dir = self._resolve_active_dir(sid, rec)
            if active_dir is None:
                logger.warning("Installed atlas pack directory missing for %s", sid)
                continue
            try:
                reg.mount_pack(active_dir, eager=False)
                mounted.append(sid)
            except Exception as exc:
                logger.warning("Failed to auto-mount installed atlas pack %s: %s", sid, exc)
        return mounted


_MANAGER_LOCK = threading.Lock()
_DEFAULT_MANAGER: AtlasPackManager | None = None


def get_atlas_pack_manager() -> AtlasPackManager:
    global _DEFAULT_MANAGER
    if _DEFAULT_MANAGER is not None:
        return _DEFAULT_MANAGER
    with _MANAGER_LOCK:
        if _DEFAULT_MANAGER is None:
            _DEFAULT_MANAGER = AtlasPackManager()
        return _DEFAULT_MANAGER


def reset_atlas_pack_manager() -> None:
    global _DEFAULT_MANAGER
    with _MANAGER_LOCK:
        _DEFAULT_MANAGER = None


def mount_installed_packs(*, registry: Any | None = None, packs_root: Path | None = None) -> list[str]:
    """Mount all packs listed in ``user/atlas_packs/installed.json`` into ``registry``."""
    mgr = AtlasPackManager(packs_root=packs_root) if packs_root is not None else get_atlas_pack_manager()
    return mgr.mount_all_installed(registry=registry)


__all__ = [
    "AtlasPackManager",
    "AtlasPackTask",
    "CANONICAL_TEN_SUBJECTS",
    "DEFAULT_GITHUB_BASE_URL",
    "DEFAULT_R2_BASE_URL",
    "PackBusyError",
    "PackNotFoundError",
    "PackSecurityError",
    "PackVersionError",
    "get_atlas_pack_manager",
    "get_default_packs_root",
    "mount_installed_packs",
    "reset_atlas_pack_manager",
    "validate_extracted_pack",
]
