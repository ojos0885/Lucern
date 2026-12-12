"""Verified administrator reading copies, published under the learner grant lock."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile

from deeptutor.services.file_io import atomic_write_text

from .grants import load_grant

ASSIGNMENT = ".lucern-assignment.json"
# Copy content only. Annotations, reading positions and bookmarks are per user.
_CONTENT = {
    "manifest.json",
    "outline.json",
    "unit_refs.json",
    "units",
    "raw",
    "render",
    "assets",
    "media",
    "media.json",
    ".page-revisions",
}


def has_assignment(directory: Path) -> bool:
    """Unreadable or broken provenance is never evidence of personal ownership."""
    try:
        (directory / ASSIGNMENT).lstat()
    except FileNotFoundError:
        return False
    return True


def _check_path(path: Path) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("Linked reading material paths cannot be assigned")


def _raise(error: OSError) -> None:
    raise error


def _digest(directory: Path, material_id: str) -> str:
    """Read fresh bytes, independent of manifest caches and mutable reader state."""
    from deeptutor.reading.models import MaterialManifest, ReadingError
    from deeptutor.reading.store import ReadingStore

    _check_path(directory)
    hashes: dict[str, object] = {}
    try:
        for base, dirs, files in os.walk(directory, onerror=_raise):
            folder = Path(base)
            if folder == directory:
                dirs[:] = [name for name in dirs if name in _CONTENT]
                files = [name for name in files if name in _CONTENT]
            for name in dirs + files:
                _check_path(folder / name)
            for name in files:
                path = folder / name
                if path.name in {"manifest.json", "media.json"} and folder == directory:
                    continue  # Hash their stable fields below.
                with path.open("rb") as stream:
                    hashes[path.relative_to(directory).as_posix()] = hashlib.file_digest(
                        stream, "sha256"
                    ).hexdigest()
        data = json.loads((directory / "manifest.json").read_bytes())
        if not isinstance(data, dict) or data.get("material_id") != material_id:
            raise ValueError("Invalid reading manifest identity")
        manifest = MaterialManifest.from_dict(data)
        if manifest.unit_count < 1 or manifest.unit_count > len(hashes):
            raise ValueError("Invalid unit count")
        for index in range(1, manifest.unit_count + 1):
            unit = ReadingStore._unit_file(directory, index, manifest=manifest)
            if unit.relative_to(directory).as_posix() not in hashes:
                raise ValueError("Missing reading unit")
        for name in ("outline.json", "unit_refs.json"):
            if not isinstance(json.loads((directory / name).read_bytes()), (dict, list)):
                raise ValueError("Invalid reading index")
        local_media = (
            manifest.render_mode in {"audio", "video"} and manifest.source_type == "upload"
        )
        if local_media or manifest.render_mode in {"pdf", "epub"}:
            raw = ReadingStore._find_raw(directory)
            if not raw or not raw.stat().st_size:
                raise ValueError("Missing raw document")
        if manifest.media_count:
            media = json.loads((directory / "media.json").read_bytes())
            if not isinstance(media, list) or len(media) != manifest.media_count:
                raise ValueError("Invalid media index")
            for row in media:
                if not isinstance(row, dict) or f"media/{row['name']}" not in hashes:
                    raise ValueError("Missing embedded media")
                row.pop("caption", None)  # Generated independently after ingestion.
            hashes["media.json"] = media
    except (
        FileNotFoundError,
        NotADirectoryError,
        KeyError,
        TypeError,
        ValueError,
        ReadingError,
    ) as exc:
        raise ValueError(f"Missing or damaged reading material: {material_id}") from exc

    # Titles, classification and timestamps can change locally.
    hashes["manifest.json"] = [
        material_id,
        manifest.unit_count,
        manifest.unit,
        manifest.source_hash,
        manifest.source_type,
        manifest.content_format,
        manifest.render_mode,
        manifest.text_revision,
        manifest.page_repair_id,
    ]
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def _verify_existing(target: Path, origin: dict[str, str]) -> bool:
    if _digest(target, origin["source_id"]) != origin["sha256"]:
        raise ValueError(f"Different content for assigned material: {target.name}")
    marker = target / ASSIGNMENT
    _check_path(marker)
    try:
        recorded = json.loads(marker.read_bytes())
    except FileNotFoundError:
        return False  # Legacy copy. Add provenance without replacing learner state.
    if recorded != origin:
        raise ValueError(f"Conflicting material origin: {target.name}")
    return True


@contextmanager
def publish_materials(
    user_id: str, material_ids: set[str], source_root: Path, target_root: Path
) -> Iterator[None]:
    """Stage the whole batch first. Hold content leases through grant commit."""
    from deeptutor.reading.material_lock import material_lock
    from deeptutor.reading.models import ReadingError
    from deeptutor.reading.store import ReadingStore

    target_root.mkdir(parents=True, exist_ok=True)
    target_store = ReadingStore(target_root)
    pending: list[tuple[Path, Path | None, dict[str, str]]] = []
    created: list[tuple[Path, os.stat_result]] = []
    with (
        ExitStack() as locks,
        tempfile.TemporaryDirectory(dir=target_root, prefix=".assign-") as tmp,
    ):
        for mid in sorted(material_ids):
            try:
                if ReadingStore._validate_id(mid) != mid or mid.startswith("rm_"):
                    raise ValueError("Expected a canonical administrator content ID")
            except ReadingError as exc:
                raise ValueError(f"Unknown admin reading material: {mid}") from exc
            locks.enter_context(material_lock(source_root, mid))
            locks.enter_context(material_lock(target_root, mid))
            if target_store._content_id(mid) != mid:
                raise ValueError(f"Conflicting learner material ID: {mid}")
            source, target = source_root / mid, target_root / mid
            origin = {"source_id": mid, "sha256": _digest(source, mid)}
            _check_path(target)
            if target.exists():
                if not _verify_existing(target, origin):
                    pending.append((target, None, origin))
                continue
            stage = Path(tmp) / mid
            shutil.copytree(
                source,
                stage,
                symlinks=True,
                ignore=lambda base, names: set(names) - _CONTENT if Path(base) == source else set(),
            )
            if _digest(stage, mid) != origin["sha256"]:
                raise ValueError(f"Reading material changed while copying: {mid}")
            pending.append((target, stage, origin))

        try:
            for target, stage, origin in pending:
                marker = (stage or target) / ASSIGNMENT
                atomic_write_text(marker, json.dumps(origin, sort_keys=True))
                if stage is None:
                    created.append((marker, marker.stat()))
                else:
                    # Record the identity before rename in case the filesystem
                    # reports an error after publishing the directory.
                    created.append((target, stage.stat()))
                    stage.rename(target)
            yield
        except BaseException:
            if created:
                # A failed write can report an error after replacing the grant.
                # Do not remove a repair already referenced by an older grant either.
                policy = load_grant(user_id).get("learning_policy") or {}
                adopted = set((policy.get("reading") or {}).get("material_ids") or [])
                for path, identity in reversed(created):
                    mid = path.parent.name if path.name == ASSIGNMENT else path.name
                    if mid in adopted:
                        continue
                    try:
                        current = path.lstat()
                    except FileNotFoundError:
                        continue
                    if not os.path.samestat(identity, current):
                        continue
                    if path.name == ASSIGNMENT:
                        path.unlink()
                    else:
                        shutil.rmtree(path)
            raise
