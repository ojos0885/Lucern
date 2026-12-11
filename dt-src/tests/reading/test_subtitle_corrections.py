from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import reading
from deeptutor.reading import ReadingStore
from deeptutor.reading.media_jobs import MediaJobService
from deeptutor.reading.models import UnitReference


@pytest.fixture
def lesson(tmp_path, monkeypatch):
    store = ReadingStore(tmp_path / "reading")
    mid = "a" * 32
    store.ingest_units(
        mid,
        filename="lecture",
        units=["original first", "original second"],
        unit="segment",
        extractor="youtube-captions",
        render_mode="video",
        source_type="youtube",
        source_url="https://www.youtube.com/watch?v=JGeTcRfKgBo",
        unit_refs=[UnitReference(1, "#t=2.000"), UnitReference(2, "#t=15.000")],
    )
    monkeypatch.setattr(reading, "_store", lambda: store)
    app = FastAPI()
    app.include_router(reading.router, prefix="/api/reading")
    with TestClient(app) as client:
        yield client, store, mid, f"/api/reading/materials/{mid}/timed-subtitles"


def test_platform_correction_preserves_history_and_source(lesson):
    client, store, mid, path = lesson
    first = client.get(path + "/1").json()
    assert (first["start_seconds"], first["end_seconds"], first["source"]) == (
        2,
        15,
        "youtube_captions",
    )
    draft = {"base_revision": 1, "text": "conditional probability"}
    saved = client.patch(path + "/1", json=draft)
    assert saved.status_code == 200, saved.text
    current = saved.json()
    assert current["revision"] == 2 and current["previous_revision"] == 1
    assert (
        current["previous_text"] == "original first"
        and current["previous_source"] == "youtube_captions"
    )
    assert current["source"] == "user_edit" and datetime.fromisoformat(current["edited_at"]).tzinfo
    assert client.get(path + "/1", params={"revision": 1}).json() == first
    assert client.get(path + "/1").json() == current
    assert client.get(path + "/2").json()["source"] == "youtube_captions"
    stale = client.patch(path + "/1", json=draft)
    assert stale.status_code == 409 and stale.json()["detail"] == {
        "code": "subtitle_revision_changed",
        "current_revision": 2,
        "locator": 1,
    }
    again = client.patch(path + "/1", json={"base_revision": 2, "text": current["text"]})
    assert again.json() == current
    newer = client.patch(
        path + "/1", json={"base_revision": 2, "text": "a second correction"}
    ).json()
    assert (
        newer["previous_source"] == "user_edit" and newer["transcript_source"] == "youtube_captions"
    )
    assert client.get(path + "/1", params={"revision": 2}).json() == current
    assert (
        store.unit_text(mid, 1) == "a second correction"
        and store.revision_unit_text(mid, 1, 1) == "original first"
    )


def test_whisper_timing_and_following_import(lesson):
    client, store, mid, path = lesson
    service = MediaJobService(store)
    service.apply(
        mid,
        [
            {"start": 4.2, "end": 8.5, "text": "概率为百分之无"},
            {"start": 11.0, "end": 14.6, "text": "下一句"},
        ],
        1,
        "local-whisper",
        language="zh",
    )
    saved = client.patch(path + "/1", json={"base_revision": 2, "text": "概率为百分之五"}).json()
    assert (saved["previous_source"], saved["start_seconds"], saved["end_seconds"]) == (
        "local_whisper",
        4.2,
        8.5,
    )
    assert client.get(path + "/2").json()["end_seconds"] == 14.6
    from deeptutor.reading.subtitle_timing import read_transcript_timing

    track = read_transcript_timing(store, mid, store.manifest(mid))
    assert track["language"] == "zh" and track["segments"][0]["text"] == "概率为百分之五"
    assert track["segments"][0]["raw_text"] == "概率为百分之无"
    response = client.put(
        path, json={"base_revision": 3, "text": "WEBVTT\n\n00:15.000 --> 00:17.000\nNew track"}
    )
    assert response.status_code == 200
    assert client.get(path + "/1").json()["source"] == "imported_captions"
    assert client.get(path + "/1", params={"revision": 3}).json() == saved


def test_concurrent_drafts_permission_and_invalid_inputs(lesson, monkeypatch):
    client, store, mid, path = lesson
    with ThreadPoolExecutor(2) as workers:
        results = list(
            workers.map(
                lambda n: client.patch(
                    path + f"/{n}", json={"base_revision": 1, "text": "corrected"}
                ),
                [1, 2],
            )
        )
    assert sorted(r.status_code for r in results) == [200, 409]
    assert client.patch(path + "/1", json={"base_revision": 2, "text": "  "}).status_code == 400
    assert (
        client.patch(
            path + "/1", json={"base_revision": 2, "text": "a", "edited_at": "yesterday"}
        ).status_code
        == 422
    )
    assert client.get(path + "/9").status_code == 404

    def reject(mid):
        raise PermissionError("Assigned material is read-only")

    monkeypatch.setattr(reading, "assert_learning_material_mutation", reject)
    assert client.patch(path + "/1", json={"base_revision": 2, "text": "new"}).status_code == 403
    assert store.manifest(mid).revision == 2


def test_alias_and_legacy_timing_share_a_revision(lesson, monkeypatch):
    from deeptutor.reading.catalog_store import ReadingCatalogStore

    client, store, mid, path = lesson
    alias = "b" * 32
    catalog = ReadingCatalogStore(store.root)
    for identity in (mid, alias):
        catalog.upsert_material(
            content_id=mid,
            material_id=identity,
            filename="clip",
            title="clip",
            source_kind="youtube",
            render_mode="video",
            status="ready",
        )
    service = MediaJobService(store)
    service.apply(
        mid,
        [
            {"start": 2.125, "end": 3.75, "text": "a term"},
            {"start": 6.5, "end": 7.25, "text": "second cue"},
        ],
        1,
        "local-whisper",
        language="en",
    )
    (store._dir(mid) / "subtitle-review.json").unlink()  # Pre-V10 recording.
    alias_path = f"/api/reading/materials/{alias}/timed-subtitles/1"
    assert client.get(alias_path).json()["end_seconds"] == 3.75
    with monkeypatch.context() as patch:
        patch.setattr(
            MediaJobService,
            "_current",
            lambda self, value: {"state": "transcribing"} if value == mid else None,
        )
        blocked = client.patch(alias_path, json={"base_revision": 2, "text": "A corrected term"})
        assert (
            blocked.status_code == 409
            and blocked.json()["detail"]["code"] == "transcription_in_progress"
        )
    corrected = client.patch(alias_path, json={"base_revision": 2, "text": "A corrected term"})
    assert corrected.status_code == 200
    for identity in (mid, alias):
        detail = client.get(f"/api/reading/materials/{identity}/timed-subtitles/1").json()
        assert (detail["start_seconds"], detail["end_seconds"], detail["source"]) == (
            2.125,
            3.75,
            "user_edit",
        )
        assert (
            detail["transcript_source"] == "local_whisper" and detail["previous_text"] == "a term"
        )
    assert client.get(alias_path, params={"revision": 2}).json()["end_seconds"] == 3.75


@pytest.mark.asyncio
async def test_platform_refresh_preserves_correction_and_true_cue_times(tmp_path):
    from deeptutor.reading.catalog_store import ReadingCatalogStore
    from deeptutor.reading.ingestion import ReadingIngestionService, TranscriptSegment
    from deeptutor.reading.subtitle_corrections import correct_cue, read_cue

    store = ReadingStore(tmp_path)
    catalog = ReadingCatalogStore(tmp_path)

    async def load(url, languages):
        return (
            "MIT",
            "",
            [TranscriptSegment(1.125, 3.75, "one"), TranscriptSegment(5.875, 7.5, "two")],
        )

    service = ReadingIngestionService(store, catalog, youtube_loader=load)
    queued = service.queue_url("https://www.youtube.com/watch?v=JGeTcRfKgBo")
    await service.process_url(queued.material_id)
    saved = correct_cue(store, queued.material_id, 1, 1, "reviewed")
    assert (saved.start_seconds, saved.end_seconds, saved.end_source) == (1.125, 3.75, "caption")
    await service.process_url(queued.material_id)
    assert read_cue(store, queued.material_id, 1) == saved
    assert store.revision_unit_text(queued.material_id, 1, 1) == "one"


def test_busy_writer_keeps_a_structured_conflict(lesson, monkeypatch):
    from deeptutor.reading.models import ReadingUpgradeConflict

    client, store, mid, path = lesson

    def busy(_):
        raise ReadingUpgradeConflict("Writer lease deadline")

    monkeypatch.setattr(store, "_locked", busy)
    response = client.patch(path + "/1", json={"base_revision": 1, "text": "pending draft"})
    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "material_busy",
        "current_revision": None,
        "locator": 1,
    }
