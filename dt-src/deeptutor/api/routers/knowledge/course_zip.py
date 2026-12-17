"""Hardened hierarchical course `.zip` extraction with safe overwrite re-import."""

from __future__ import annotations

from dataclasses import dataclass, field
import errno
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import zipfile

from deeptutor.utils.archive_extractor import ArchiveTooLargeError

DEFAULT_MAX_FILES = 500
DEFAULT_MAX_SINGLE_FILE_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_TOTAL_BYTES = 250 * 1024 * 1024
DEFAULT_MAX_COMPRESSION_RATIO = 100.0
DEFAULT_MAX_DEPTH = 12
_CHUNK_SIZE = 64 * 1024

_BAD_SEGMENT_CHARS = re.compile(r'[\\:*?"<>|\x00-\x1f]')
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
_NESTED_ARCHIVE_EXTS = frozenset({".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar"})


@dataclass(frozen=True)
class CourseZipLimits:
    """Resource and safety ceilings for a course `.zip` archive."""

    max_files: int = DEFAULT_MAX_FILES
    max_single_file_bytes: int = DEFAULT_MAX_SINGLE_FILE_BYTES
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES
    max_compression_ratio: float = DEFAULT_MAX_COMPRESSION_RATIO
    max_depth: int = DEFAULT_MAX_DEPTH


@dataclass
class CourseZipExtractResult:
    """Outcome of extracting a hierarchical course `.zip` archive."""

    extracted: list[Path] = field(default_factory=list)
    overwritten: list[Path] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    blocked_security: list[str] = field(default_factory=list)
    total_bytes: int = 0


def _sanitize_course_rel_path(
    raw_name: str, *, max_depth: int
) -> tuple[str | None, str | None]:
    """Validate and sanitize a ZIP member path while preserving directory hierarchy.

    Returns ``(safe_posix_rel_path, reason_if_rejected)``.
    ``reason_if_rejected`` starts with ``"security:"`` for traversal/absolute attacks.
    """
    if not raw_name or "\x00" in raw_name:
        return None, "security:invalid_path"
    normalized = raw_name.replace("\\", "/")
    if normalized.startswith("/") or _WINDOWS_DRIVE_RE.match(normalized):
        return None, "security:absolute_path"

    raw_segments = normalized.split("/")
    cleaned_segments: list[str] = []
    for raw_seg in raw_segments:
        if raw_seg in ("", "."):
            continue
        if raw_seg == "..":
            return None, "security:zip_slip"
        if raw_seg == "__MACOSX" or raw_seg.startswith("."):
            return None, "hidden_or_metadata"
        safe_seg = _BAD_SEGMENT_CHARS.sub("", raw_seg).strip().rstrip(".")
        if not safe_seg or safe_seg in (".", ".."):
            return None, "security:invalid_segment"
        base_stem = safe_seg.split(".", 1)[0].upper()
        if base_stem in _WINDOWS_RESERVED_NAMES:
            return None, "security:reserved_name"
        cleaned_segments.append(safe_seg[:128])

    if not cleaned_segments:
        return None, "empty_path"
    if len(cleaned_segments) > max_depth:
        return None, "security:max_depth_exceeded"
    return "/".join(cleaned_segments), None


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0xFFFF
    return stat.S_ISLNK(mode)


def _assert_no_symlink_components(target_root: Path, dest_path: Path) -> None:
    """Ensure neither ``dest_path`` nor any ancestor inside ``target_root`` is a symlink."""
    resolved_root = target_root.resolve()
    try:
        rel_parts = dest_path.relative_to(target_root).parts
    except ValueError as exc:
        raise ValueError("Resolved archive destination escaped target directory") from exc

    cursor = target_root
    for part in rel_parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"Refusing to traverse symbolic link component: {part!r}")

    resolved_dest = dest_path.resolve()
    try:
        resolved_dest.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError("Archive entry resolved outside target directory") from exc


def extract_course_zip_safe(
    zip_path: Path,
    target_dir: Path,
    *,
    allowed_extensions: set[str] | None = None,
    allow_overwrite: bool = False,
    limits: CourseZipLimits | None = None,
) -> CourseZipExtractResult:
    """Safely extract a multi-chapter course `.zip`, preserving directory hierarchy.

    Defends against:
    - Zip Slip (`..`, absolute paths, Windows drive prefixes, resolved root escapes)
    - POSIX symlinks inside the archive and existing on-disk symlinks
    - File-count bombs, single-file size bombs, total uncompressed byte bombs,
      and high compression-ratio zip bombs (both declared and streamed)
    - Nested archives (`.zip`, `.tar`, etc.) and unsupported extensions

    When ``allow_overwrite=False`` (default), colliding with an existing file raises
    ``FileExistsError`` naming the relative path and rolls back all newly extracted files.
    When ``allow_overwrite=True``, existing same-path files are atomically updated with
    full transactional rollback if any error occurs later in the archive.
    """
    cfg = limits or CourseZipLimits()
    normalized_exts = {
        ext.lower() for ext in (allowed_extensions or set()) if ext.lower() not in _NESTED_ARCHIVE_EXTS
    }
    target_dir.mkdir(parents=True, exist_ok=True)
    result = CourseZipExtractResult()

    created_files: list[Path] = []
    created_dirs: list[Path] = []
    backups: list[tuple[Path, Path]] = []
    backup_root: Path | None = None
    seen_targets: set[str] = set()

    def _rollback() -> None:
        # Remove newly created files first.
        for path in reversed(created_files):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        # Restore overwritten files from backups.
        for dest, backup_file in reversed(backups):
            try:
                if backup_file.exists():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(backup_file, dest)
            except OSError:
                pass
        # Clean up empty directories created during this extraction.
        for directory in reversed(created_dirs):
            try:
                if directory.exists() and not any(directory.iterdir()):
                    directory.rmdir()
            except OSError:
                pass
        if backup_root is not None:
            shutil.rmtree(backup_root, ignore_errors=True)

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            max_total_entries = max(cfg.max_files * 10, 5000)
            if len(infos) > max_total_entries:
                raise ArchiveTooLargeError(
                    f"Archive exceeds maximum total entry limit ({len(infos)} > {max_total_entries})."
                )
            file_count = 0
            declared_total = 0

            # Pre-scan archive members for resource bombs before touching the filesystem.
            candidates: list[tuple[zipfile.ZipInfo, str]] = []
            for info in infos:
                if _is_zip_symlink(info):
                    result.blocked_security.append(f"symlink:{info.filename}")
                    result.skipped.append(info.filename)
                    continue
                if info.is_dir():
                    raw_dir = info.filename.rstrip("/\\")
                    if raw_dir:
                        _, reason = _sanitize_course_rel_path(raw_dir, max_depth=cfg.max_depth)
                        if reason and reason.startswith("security:"):
                            result.blocked_security.append(f"{reason}:{info.filename}")
                            result.skipped.append(info.filename)
                    continue

                safe_rel, reason = _sanitize_course_rel_path(
                    info.filename, max_depth=cfg.max_depth
                )
                if safe_rel is None:
                    if reason and reason.startswith("security:"):
                        result.blocked_security.append(f"{reason}:{info.filename}")
                    result.skipped.append(info.filename)
                    continue

                suffix = Path(safe_rel).suffix.lower()
                if suffix in _NESTED_ARCHIVE_EXTS:
                    result.skipped.append(info.filename)
                    continue
                if normalized_exts and suffix not in normalized_exts:
                    result.skipped.append(info.filename)
                    continue

                file_count += 1
                if file_count > cfg.max_files:
                    raise ArchiveTooLargeError(
                        f"Archive exceeds maximum file limit of {cfg.max_files} files."
                    )
                if info.file_size > cfg.max_single_file_bytes:
                    raise ArchiveTooLargeError(
                        f"Archive member '{safe_rel}' exceeds maximum single-file size limit."
                    )
                declared_total += info.file_size
                if declared_total > cfg.max_total_bytes:
                    raise ArchiveTooLargeError(
                        "Archive exceeds maximum total uncompressed size limit."
                    )
                if info.file_size > 1_048_576:
                    if (
                        info.compress_size <= 0
                        or (info.file_size / info.compress_size) > cfg.max_compression_ratio
                    ):
                        raise ArchiveTooLargeError(
                            f"Archive member '{safe_rel}' exceeds safe compression ratio."
                        )

                case_key = safe_rel.lower()
                if case_key in seen_targets:
                    result.skipped.append(info.filename)
                    continue
                seen_targets.add(case_key)
                candidates.append((info, safe_rel))

            # Extract validated members preserving directory hierarchy.
            streamed_total = 0
            for info, safe_rel in candidates:
                dest_path = target_dir / Path(*safe_rel.split("/"))
                # Verify existing ancestor components BEFORE creating any directories,
                # so an existing on-disk symlink can never redirect mkdir outside target_dir.
                _assert_no_symlink_components(target_dir, dest_path)

                # Track directories we create so rollback cleans them up cleanly.
                missing_parents: list[Path] = []
                parent = dest_path.parent
                while parent != target_dir and not parent.exists():
                    missing_parents.append(parent)
                    parent = parent.parent
                for directory in reversed(missing_parents):
                    directory.mkdir(exist_ok=True)
                    created_dirs.append(directory)

                _assert_no_symlink_components(target_dir, dest_path)

                existed = dest_path.exists()
                if existed:
                    if dest_path.is_dir():
                        raise FileExistsError(errno.EEXIST, "Destination is a directory", safe_rel)
                    if not allow_overwrite:
                        raise FileExistsError(errno.EEXIST, "File already exists", safe_rel)
                    if backup_root is None:
                        backup_root = Path(tempfile.mkdtemp(prefix="course_zip_backup_"))
                    backup_file = backup_root / f"bak_{len(backups)}_{dest_path.name}"
                    shutil.copy2(dest_path, backup_file)
                    backups.append((dest_path, backup_file))

                # Stream into a sibling temp file first, then atomically replace dest.
                tmp_dest_fd, tmp_dest_name = tempfile.mkstemp(
                    prefix=".course_zip_", dir=str(dest_path.parent)
                )
                tmp_dest = Path(tmp_dest_name)
                try:
                    written_member = 0
                    with os.fdopen(tmp_dest_fd, "wb") as out_fh, zf.open(info, "r") as in_fh:
                        while True:
                            chunk = in_fh.read(_CHUNK_SIZE)
                            if not chunk:
                                break
                            written_member += len(chunk)
                            streamed_total += len(chunk)
                            if written_member > cfg.max_single_file_bytes:
                                raise ArchiveTooLargeError(
                                    f"Archive member '{safe_rel}' exceeded single-file byte limit during extraction."
                                )
                            if streamed_total > cfg.max_total_bytes:
                                raise ArchiveTooLargeError(
                                    "Archive exceeded total uncompressed byte limit during extraction."
                                )
                            out_fh.write(chunk)
                    os.replace(tmp_dest, dest_path)
                except Exception:
                    tmp_dest.unlink(missing_ok=True)
                    raise

                if existed:
                    result.overwritten.append(dest_path)
                else:
                    created_files.append(dest_path)
                result.extracted.append(dest_path)
                result.total_bytes = streamed_total

        if backup_root is not None:
            shutil.rmtree(backup_root, ignore_errors=True)
        return result
    except Exception:
        _rollback()
        raise


__all__ = [
    "CourseZipExtractResult",
    "CourseZipLimits",
    "DEFAULT_MAX_COMPRESSION_RATIO",
    "DEFAULT_MAX_DEPTH",
    "DEFAULT_MAX_FILES",
    "DEFAULT_MAX_SINGLE_FILE_BYTES",
    "DEFAULT_MAX_TOTAL_BYTES",
    "extract_course_zip_safe",
]
