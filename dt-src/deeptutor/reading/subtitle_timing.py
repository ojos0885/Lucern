"""Time extents shared by video translation and saved learning clips."""

import json
import math
import re

from deeptutor.reading.transcript_index import cue_references


def read_timing_json(path):
    try:
        data = json.loads(path.read_bytes())
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def transcript_source(manifest):
    engine = manifest.extractor
    if engine.endswith("local-whisper"):
        return "local_whisper"
    if engine.endswith("imported-captions"):
        return "imported_captions"
    if engine in {"youtube-no-captions", "media-pending", "media-no-transcript"}:
        return "unavailable"
    return "youtube_captions" if engine == "youtube-captions" else "material"


def read_transcript_timing(store, material_id, manifest, *, directory=None):
    directory = directory or store._dir(material_id)
    review = read_timing_json(directory / "subtitle-review.json")
    if review.get("revision") == manifest.revision and "timing" in review:
        return review["timing"]
    if transcript_source(manifest) == "youtube_captions":
        return {}
    # Older local transcription and subtitle imports saved the track per material.
    filename = f"transcript-{manifest.revision}.json"
    folder = store.root / ".video-jobs"
    timing = read_timing_json(folder / store._validate_id(material_id) / filename)
    if timing or not (store.root / "_catalog.sqlite3").is_file():
        return timing
    from .catalog_store import ReadingCatalogStore

    catalog = ReadingCatalogStore(store.root)
    for alias in catalog.material_ids_for_content(manifest.source_hash):
        candidate = read_timing_json(folder / store._validate_id(alias) / filename)
        if (candidate.get("revision") == manifest.revision
                and candidate.get("source_hash") == manifest.source_hash):
            return candidate
    return {}


def cue_seconds(ref):
    match = re.fullmatch(r"#t=(\d+(?:\.\d+)?)", ref.source_href or "")
    if match:
        value = float(match[1])
        if math.isfinite(value):
            return value
    return None


def transcript_range(store, material, manifest, first, last, locator, folder):
    requested = cue_references(
        store._dir(material.material_id), (first, last + 1, locator), manifest.unit_count
    )
    refs = {ref.locator: ref for ref in requested}

    def instant(index):
        return cue_seconds(refs[index]) if index in refs else None

    start = instant(first)
    end = instant(last + 1)
    source = "next_cue" if end is not None else "unknown"
    timing = {}
    if transcript_source(manifest) in {"local_whisper", "imported_captions", "youtube_captions"}:
        timing = read_transcript_timing(store, material.material_id, manifest)
        segments = timing.get("segments", [])
        if last <= len(segments):
            saved = segments[last - 1].get("end")
            if isinstance(saved, (float, int)) and math.isfinite(saved):
                end, source = saved, "caption"
    if end is None and last == manifest.unit_count and material.duration_seconds > 0:
        end, source = float(material.duration_seconds), "duration"
    if start is not None and end is not None and end <= start:
        end, source = None, "unknown"
    return (
        {
            "first_locator": first,
            "last_locator": last,
            "start_seconds": start,
            "end_seconds": end,
            "end_source": source,
        },
        instant(locator),
        timing,
    )
