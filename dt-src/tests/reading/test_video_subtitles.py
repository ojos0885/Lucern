import asyncio
from dataclasses import replace
import time
from unittest.mock import AsyncMock

import pytest

from deeptutor.reading import video_subtitles as captions
from deeptutor.reading.catalog_models import MaterialRecord, SourceKind
from deeptutor.reading.media_jobs import MediaJobService
from deeptutor.reading.models import ReadingError, ReadingUpgradeConflict, UnitReference
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.subtitle_models import ChineseSubtitleTrack
from deeptutor.services.file_io import atomic_write_json


@pytest.fixture
def lesson(tmp_path, monkeypatch):
    store = ReadingStore(tmp_path / "reading")
    mid = "abc123abc123abcd"
    url = "https://youtu.be/JGeTcRfKgBo"
    store.ingest_units(
        mid,
        filename="lesson.url",
        units=[f"English line {i}" for i in range(1, 10)],
        unit="segment",
        extractor="youtube-captions",
        render_mode="video",
        source_type="youtube",
        source_url=url,
        unit_refs=[UnitReference(i, f"#t={(i - 1) * 2}.500") for i in range(1, 10)],
    )
    record = MaterialRecord(
        mid,
        mid,
        "lesson.url",
        "Lesson",
        SourceKind.YOUTUBE,
        source_url=url,
        render_mode="video",
        duration_seconds=20,
    )
    monkeypatch.setattr(
        captions, "_provider", AsyncMock(return_value=([], "none", None, "unavailable"))
    )
    return store, record


def cache_path(lesson, rev=1):
    store, rec = lesson
    return MediaJobService(store).directory(rec.material_id) / f"subtitle-zh-{rev}.json"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["native_zh", "platform_translation"])
async def test_platform_provenance_and_parallel_free_lookup(lesson, monkeypatch, kind):
    paid = AsyncMock()
    fetch = AsyncMock(
        return_value=([{"start": 0, "end": 10, "text": "中文"}], kind, "zh-CN", "ready")
    )
    monkeypatch.setattr(captions, "_provider", fetch)
    monkeypatch.setattr(captions, "_translate", paid)
    results = await asyncio.gather(
        *(captions.chinese_subtitles(*lesson, 1, n, True) for n in [1, 2, 3])
    )
    for result in results:
        track = ChineseSubtitleTrack.model_validate(result)
        assert (track.status, track.display_source, track.provider_status) == (
            "ready",
            kind,
            "ready",
        )
        assert track.batch.operation_id is None
    gap = await captions.chinese_subtitles(*lesson, 1, 9)
    assert gap["display_source"] == "none" and gap["status"] == "translation_available"
    fetch.assert_awaited_once()
    paid.assert_not_awaited()


@pytest.mark.asyncio
async def test_paid_batch_survives_navigation_and_replays_from_disk(lesson, monkeypatch):
    entered, finish = asyncio.Event(), asyncio.Event()
    calls = []

    async def translate(originals, mid, revision, first, receipt):
        calls.append((list(originals), mid, revision, first, receipt["operation_id"]))
        entered.set()
        await finish.wait()
        return {n: f"第{n}条" for n in originals}

    monkeypatch.setattr(captions, "_translate", translate)
    original = asyncio.create_task(captions.chinese_subtitles(*lesson, 1, 2, True))
    await asyncio.wait_for(entered.wait(), 3)
    original.cancel()
    with pytest.raises(asyncio.CancelledError):
        await original
    repeat = asyncio.create_task(captions.chinese_subtitles(*lesson, 1, 5, True))
    finish.set()
    row = await repeat
    assert row["batch"] == {
        "first_locator": 1,
        "last_locator": 6,
        "start_seconds": 0.5,
        "end_seconds": 12.5,
        "operation_id": calls[0][4],
        "status": "ready",
    }
    store, record = lesson
    reopened = ReadingStore(store.root)
    assert (await captions.chinese_subtitles(reopened, record, 1, 4, True))["batch"] == row["batch"]
    assert len(calls) == 1 and calls[0][0] == list("123456")
    end = await captions.chinese_subtitles(reopened, record, 1, 9, True)
    assert len(calls) == 2 and calls[1][0] == list("789")
    assert end["batch"]["start_seconds"] == 12.5 and end["batch"]["end_seconds"] == 20


@pytest.mark.asyncio
async def test_failure_and_dead_owner_require_explicit_retry(lesson, monkeypatch):
    broken = AsyncMock(side_effect=TimeoutError())
    monkeypatch.setattr(captions, "_translate", broken)
    failed = await captions.chinese_subtitles(*lesson, 1, 2, True)
    repeat = await captions.chinese_subtitles(*lesson, 1, 1, True)
    assert failed["status"] == repeat["status"] == "retry_required"
    assert repeat["batch"]["operation_id"] == failed["batch"]["operation_id"]
    broken.assert_awaited_once()
    file = cache_path(lesson)
    saved = captions._json(file)
    saved["batches"]["1"].update(state="running", pid=-23, created=0)
    atomic_write_json(file, saved)
    assert (await captions.chinese_subtitles(*lesson, 1, 4, True))["status"] == "retry_required"
    fixed = AsyncMock(return_value={str(i): "字幕" for i in range(1, 7)})
    monkeypatch.setattr(captions, "_translate", fixed)
    row = await captions.chinese_subtitles(*lesson, 1, 5, True, retry=True)
    assert (
        row["status"] == "ready" and row["batch"]["operation_id"] != failed["batch"]["operation_id"]
    )
    fixed.assert_awaited_once()


@pytest.mark.asyncio
async def test_old_translation_cannot_overwrite_subtitle_correction(lesson, monkeypatch):
    store, record = lesson
    entered, resume = asyncio.Event(), asyncio.Event()

    async def translation(originals, *args):
        entered.set()
        await resume.wait()
        return {k: "旧内容" for k in originals}

    monkeypatch.setattr(captions, "_translate", translation)
    pending = asyncio.create_task(captions.chinese_subtitles(store, record, 1, 1, True))
    await asyncio.wait_for(entered.wait(), 3)
    MediaJobService(store).import_captions(
        record.material_id,
        base_revision=1,
        text="WEBVTT\n\n00:01.000 --> 00:03.500\nCorrected English",
    )
    resume.set()
    with pytest.raises(ReadingUpgradeConflict):
        await pending
    current = await captions.chinese_subtitles(store, record, 2, 1)
    assert current["translations"] == {} and current["transcript_source"] == "imported_captions"
    assert current["batch"]["end_seconds"] == 3.5
    assert store.revision_unit_text(record.material_id, 1, 1) == "English line 1"


@pytest.mark.asyncio
async def test_legacy_cache_reuses_paid_text_without_inventing_a_source(lesson, monkeypatch):
    paid = AsyncMock()
    monkeypatch.setattr(captions, "_translate", paid)
    atomic_write_json(
        cache_path(lesson),
        {
            "provider": [{"start": 0, "end": 1, "text": "原有字幕"}],
            "provider_checked": time.time(),
            "translations": {"4": "原有翻译"},
        },
    )
    one = await captions.chinese_subtitles(*lesson, 1, 1, True)
    four = await captions.chinese_subtitles(*lesson, 1, 4, True)
    assert one["display_source"] == "legacy_provider"
    assert four["display_source"] == "model_translation" and four["translations"]["4"] == "原有翻译"
    assert four["batch"]["operation_id"] is None
    paid.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_speech_placeholder_and_detected_chinese_asr(lesson, monkeypatch):
    store, video = lesson
    rec = replace(video, source_kind=SourceKind.AUDIO, render_mode="audio", source_url="")
    store.ingest_units(
        rec.material_id,
        filename="spoken.wav",
        units=["No transcript"],
        unit="segment",
        extractor="media-pending",
        render_mode="audio",
        raw_data=b"test audio",
    )
    rev = store.manifest(rec.material_id).revision
    paid = AsyncMock()
    monkeypatch.setattr(captions, "_translate", paid)
    missing = await captions.chinese_subtitles(store, rec, rev, 1, True)
    assert (
        missing["status"] == "transcription_required"
        and missing["provider_status"] == "not_applicable"
    )
    saved = MediaJobService(store).apply(
        rec.material_id,
        [{"start": 0.2, "end": 1.8, "text": "条件概率"}],
        rev,
        "local-whisper",
        language="zh",
    )
    track = await captions.chinese_subtitles(store, rec, saved["revision"], 1, True)
    assert track["display_source"] == "local_whisper" and track["track_language"] == "zh"
    assert track["cues"][0]["end"] == track["batch"]["end_seconds"] == 1.8
    file = cache_path(lesson, saved["revision"]).with_name(f"transcript-{saved['revision']}.json")
    # Simulate a legacy install that only has the job receipt on disk.
    (store._dir(rec.material_id) / "subtitle-review.json").unlink()
    snapshot = captions._json(file)
    snapshot.pop("language")
    atomic_write_json(file, snapshot)
    atomic_write_json(
        file.with_name("job.json"),
        {"state": "completed", "applied_revision": saved["revision"], "language": "zh"},
    )
    assert (await captions.chinese_subtitles(store, rec, saved["revision"], 1))[
        "display_source"
    ] == "local_whisper"
    atomic_write_json(
        file.with_name("job.json"),
        {"state": "completed", "applied_revision": rev, "language": "zh"},
    )
    assert (await captions.chinese_subtitles(store, rec, saved["revision"], 1))[
        "display_source"
    ] == "none"
    paid.assert_not_awaited()
    captions._provider.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("locator", [0, 10])
async def test_invalid_translation_locator_never_contacts_provider(lesson, locator):
    with pytest.raises(ReadingError, match="invalid_subtitle_locator"):
        await captions.chinese_subtitles(*lesson, 1, locator, True)
    captions._provider.assert_not_awaited()
