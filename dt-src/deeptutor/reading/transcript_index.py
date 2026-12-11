"""A disposable, revision-bound index for the timed transcript HTTP view."""

from __future__ import annotations

from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel
from pydantic_core import from_json, to_json

from deeptutor.reading.models import MaterialManifest, ReadingError, UnitReference
from deeptutor.services.file_io import atomic_write_text

MAX_TRANSCRIPT_BYTES = 2 * 1024 * 1024
_MAX_CACHED_FILE_BYTES = 4 * 1024 * 1024


def _versioned_reader(read):
    # Each reader retains at most two small files. Atomic replacement, edits
    # within a revision and separate account roots all select a different key.
    @lru_cache(maxsize=2)
    def cached(path, stamp, args):
        return read(path, *args)

    def load(path, *args):
        path = path.absolute()
        try:
            stat = path.stat()
        except OSError:
            return read(path, *args)
        if stat.st_size > _MAX_CACHED_FILE_BYTES:
            return read(path, *args)
        stamp = (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        return cached(path, stamp, args)

    return load


class TranscriptCue(BaseModel):
    locator: int
    text: str
    title: str
    source_href: str


class TranscriptPage(BaseModel):
    material_id: str
    revision: int
    unit_count: int
    first_locator: int
    next_locator: int | None
    segments: list[TranscriptCue]


def _path(directory: Path, revision: int) -> Path:
    return directory / f"transcript-index-v1-{revision}.json"


def _segments(references: Iterable[UnitReference], units: Iterable[str], first: int) -> list[dict]:
    refs = {ref.locator: ref for ref in references}
    remaining = MAX_TRANSCRIPT_BYTES
    segments = []
    for locator, text in enumerate(units, first):
        remaining -= len(text.encode("utf-8"))
        if remaining < 0:
            break
        ref = refs.get(locator)
        segments.append(
            {
                "locator": locator,
                "text": text,
                "title": ref.title if ref else "",
                "source_href": ref.source_href if ref else "",
            }
        )
    return segments


def build_index(
    manifest: MaterialManifest, references: Iterable[UnitReference], units: Iterable[str]
) -> dict:
    segments = _segments(references, units, 1)
    return {
        "revision": manifest.revision,
        "unit_count": manifest.unit_count,
        "truncated": len(segments) < manifest.unit_count,
        "segments": segments,
    }


def save_index(directory: Path, index: dict) -> None:
    try:
        atomic_write_text(_path(directory, index["revision"]), to_json(index).decode("utf-8"))
    except OSError:
        # The unit files are authoritative. A read-only or full volume can
        # still serve the selected transcript without this derived file.
        pass


@_versioned_reader
def _load_index(path: Path, revision: int, unit_count: int) -> dict | None:
    try:
        data = from_json(path.read_bytes())
    except (OSError, ValueError):
        return None
    if (
        not isinstance(data, dict)
        or set(data) != {"revision", "unit_count", "truncated", "segments"}
        or data.get("revision") != revision
        or data.get("unit_count") != unit_count
    ):
        return None
    rows = data.get("segments")
    if (
        not isinstance(rows, list)
        or len(rows) > unit_count
        or data.get("truncated") is not (len(rows) < unit_count)
    ):
        return None
    for locator, row in enumerate(rows, 1):
        if (
            not isinstance(row, dict)
            or len(row) != 4
            or row.get("locator") != locator
            or not all(
                isinstance(row.get(field), str) for field in ("text", "title", "source_href")
            )
        ):
            return None
    return data


@_versioned_reader
def _reference_map(path: Path) -> dict[int, UnitReference]:
    from deeptutor.reading.store import _read_json

    rows = _read_json(path)
    if not isinstance(rows, list):
        return {}
    refs = (UnitReference.from_dict(row) for row in rows if isinstance(row, dict))
    return {ref.locator: ref for ref in refs}


def cue_references(directory, locators, unit_count):
    from deeptutor.reading.store import UNIT_REFS_NAME

    refs = _reference_map(directory / UNIT_REFS_NAME)
    return [refs[i] for i in locators if 1 <= i <= unit_count and i in refs]


def _media_manifest(store, material_id):
    manifest = store.manifest(material_id)
    if manifest.render_mode not in {"video", "audio"}:
        raise ReadingError("this material has no timed transcript")
    return manifest


def _read_units(store, directory, manifest, first, last):
    for locator in range(first, last + 1):
        yield store._unit_file(directory, locator, manifest=manifest).read_text(encoding="utf-8")


def read_transcript(store, material_id: str) -> tuple[dict, str]:
    # Use the per-content lease for both aliases and the original. A concurrent
    # caption correction cannot mix an older text row with a newer time.
    with store._locked(material_id):
        manifest = _media_manifest(store, material_id)
        directory = store._dir(material_id)
        index = _load_index(
            _path(directory, manifest.revision), manifest.revision, manifest.unit_count
        )
        hit = index is not None
        if index is None:
            refs = store.unit_references(material_id)
            units = _read_units(store, directory, manifest, 1, manifest.unit_count)
            index = build_index(manifest, refs, units)
            save_index(directory, index)
        result = {"material_id": material_id, **index}
        if hit:
            result["segments"] = [dict(row) for row in index["segments"]]
        return result, "hit" if hit else "rebuilt"


def read_transcript_page(store, material_id: str, revision: int, first: int, limit: int) -> dict:
    from .video_study import check_revision

    with store._locked(material_id):
        manifest = _media_manifest(store, material_id)
        check_revision(manifest, revision)
        if not 1 <= first <= manifest.unit_count:
            raise ReadingError("The first subtitle is outside this transcript")
        last = min(first + limit - 1, manifest.unit_count)
        directory = store._dir(material_id)
        index = _load_index(_path(directory, revision), revision, manifest.unit_count)
        if index is not None and last <= len(index["segments"]):
            rows = [dict(row) for row in index["segments"][first - 1 : last]]
        else:
            # Opening an older video must not require packing all earlier cues.
            refs = cue_references(directory, range(first, last + 1), manifest.unit_count)
            rows = _segments(refs, _read_units(store, directory, manifest, first, last), first)
        if not rows:
            raise ReadingError("This subtitle exceeds the maximum response size")
        next_locator = rows[-1]["locator"] + 1
        return {
            "material_id": material_id,
            "revision": revision,
            "unit_count": manifest.unit_count,
            "first_locator": first,
            "next_locator": next_locator if next_locator <= manifest.unit_count else None,
            "segments": rows,
        }
