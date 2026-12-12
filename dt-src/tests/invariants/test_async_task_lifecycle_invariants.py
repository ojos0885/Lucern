"""Audit 6 package 2. Observable asynchronous state must have a live owner."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
from pathlib import Path
import threading
from types import SimpleNamespace

from fastapi import FastAPI
import httpx
import pytest

from deeptutor.reading import media_jobs
from deeptutor.reading.models import MaterialNotFound, ReadingError, ReadingUpgradeConflict
from deeptutor.reading.store import ReadingStore
from deeptutor.services.voice import local_packs as packs
from deeptutor.video_learning.workbench import transcript_store as transcripts


@pytest.fixture
def pack(monkeypatch, tmp_path):
    monkeypatch.setenv("LUCERN_VOICE_PACK_CACHE_DIR", str(tmp_path))
    for name in ("_RUNTIME_STATES", "_ACTIVE_TASKS", "_CANCEL_EVENTS"):
        monkeypatch.setattr(packs, name, {})
    monkeypatch.setattr(packs, "require_media_online", lambda: None)
    monkeypatch.setattr(packs, "_required_disk_bytes", lambda _: 0)
    return packs.DEFAULT_VOICE_PACK_ID


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["voice/local-packs", "local-packs"])
async def test_real_install_routes_share_one_app_loop_task(pack, monkeypatch, first):
    from deeptutor.api.routers import local_packs, voice

    app = FastAPI()
    app.include_router(voice.router, prefix="/api/voice")
    app.include_router(local_packs.router, prefix="/api/local-packs")
    started = asyncio.Event()

    async def download(**kwargs):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(packs, "_download_single_file", download)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        original = None
        for prefix in (first, "local-packs", "voice/local-packs"):
            response = await client.post(f"/api/{prefix}/{pack}/install")
            assert response.status_code == 200
            assert response.json()["runtime_state"]["status"] == "downloading"
            owner = packs._ACTIVE_TASKS[pack]
            assert owner.get_loop() is asyncio.get_running_loop() and not owner.done()
            if not started.is_set():
                await asyncio.wait_for(started.wait(), 3)
            if original is None:
                original = owner
            assert owner is original
        cancelled = await client.post(f"/api/{first}/{pack}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["runtime_state"]["status"] != "downloading"
    assert not packs._ACTIVE_TASKS and not packs._CANCEL_EVENTS


@pytest.mark.asyncio
async def test_pack_schedule_rejection_cancel_before_entry_and_stale_cleanup(pack, monkeypatch):
    loop = asyncio.get_running_loop()
    create = loop.create_task

    with monkeypatch.context() as fault:
        def reject(coro):
            raise RuntimeError("schedule rejected")

        fault.setattr(loop, "create_task", reject)
        with pytest.raises(RuntimeError, match="schedule rejected"):
            await packs.start_local_voice_pack_install(pack)
    assert not packs._ACTIVE_TASKS and not packs._CANCEL_EVENTS
    assert packs.get_pack_status(pack)["runtime_state"]["status"] == "not_installed"

    with monkeypatch.context() as fault:
        def cancel_before_entry(coro):
            task = create(coro)
            task.cancel()
            return task

        fault.setattr(loop, "create_task", cancel_before_entry)
        await packs.start_local_voice_pack_install(pack)
    await asyncio.sleep(0)
    assert packs.get_pack_status(pack)["runtime_state"]["status"] != "downloading"
    assert not packs._ACTIVE_TASKS and not packs._CANCEL_EVENTS
    packs._set_runtime_state(pack, status="downloading")
    packs._CANCEL_EVENTS[pack] = asyncio.Event()
    assert packs.get_pack_status(pack)["runtime_state"]["status"] != "downloading"
    assert not packs._CANCEL_EVENTS


@pytest.mark.asyncio
async def test_pack_denied_directory_can_retry_and_old_callback_cannot_drop_retry(pack, monkeypatch):
    directory = packs.pack_install_dir(pack)
    mkdir = Path.mkdir
    tasks = []
    run = packs._run_install

    async def observe(*args):
        tasks.append(asyncio.current_task())
        await run(*args)

    monkeypatch.setattr(packs, "_run_install", observe)
    with monkeypatch.context() as fault:
        def deny(path, *args, **kwargs):
            if path == directory:
                raise PermissionError("no access")
            return mkdir(path, *args, **kwargs)

        fault.setattr(Path, "mkdir", deny)
        await packs.start_local_voice_pack_install(pack)
        await tasks[0]
    assert not packs._ACTIVE_TASKS and not packs._CANCEL_EVENTS
    assert packs.get_pack_status(pack)["runtime_state"]["error_code"]

    async def hang(**kwargs):
        await asyncio.Event().wait()

    monkeypatch.setattr(packs, "_download_single_file", hang)
    await packs.start_local_voice_pack_install(pack)
    packs._install_done(pack, tasks[0])
    assert packs._ACTIVE_TASKS[pack] is tasks[1]
    await packs.cancel_local_voice_pack_install(pack)
    assert not packs._ACTIVE_TASKS and not packs._CANCEL_EVENTS


@pytest.mark.asyncio
async def test_cancel_does_not_release_slot_during_blocking_write(pack, monkeypatch):
    entered = threading.Event()
    release = threading.Event()

    def blocking_write():
        entered.set()
        assert release.wait(timeout=5)

    async def download(**kwargs):
        await packs._install_io(blocking_write)
        return 10

    monkeypatch.setattr(packs, "_download_single_file", download)
    await packs.start_local_voice_pack_install(pack)
    assert await asyncio.to_thread(entered.wait, 3)
    owner = packs._ACTIVE_TASKS[pack]
    owner.cancel()
    try:
        await packs.start_local_voice_pack_install(pack)
        assert packs._ACTIVE_TASKS[pack] is owner and not owner.done()
    finally:
        release.set()
        await owner
    assert not packs._ACTIVE_TASKS and not packs._CANCEL_EVENTS


MID = "c" * 16


@pytest.fixture
def jobs(tmp_path):
    store = ReadingStore(tmp_path / "reading")
    store.ingest_units(
        MID, filename="lesson.opus", units=["pending"], unit="segment",
        render_mode="audio", extractor="media-pending", raw_data=b"OggS",
    )
    return media_jobs.MediaJobService(store, cache=tmp_path / "cache")


def send(jobs, index=0, *, total=1, final=False, key="batch", **options):
    return jobs.append_audio_chunk(
        MID, chunk_index=index, pcm16_bytes=bytes([index + 1, 0]) * 100,
        total_chunks=total, finalize=final, upload_id=key, **options,
    )


def remaining(jobs):
    return list(jobs.directory(MID).glob("audio_chunks/*/*.pcm"))


@pytest.mark.parametrize("cause", ["asr_pack_not_installed", "onnxruntime_not_installed",
                                   "asr_worker_start_failed"])
def test_no_worker_is_a_terminal_actionable_error(jobs, monkeypatch, cause):
    def spawn(*args):
        if cause == "asr_worker_start_failed":
            raise OSError("spawn failed")
        return None

    monkeypatch.setattr(media_jobs, "_spawn_asr_worker", spawn)
    spec = media_jobs.importlib.util.find_spec
    monkeypatch.setattr(
        media_jobs.importlib.util, "find_spec",
        lambda name, *a: (None if cause.startswith("onnx") else object())
        if name == "onnxruntime" else spec(name, *a),
    )
    ack = send(jobs, final=True)
    assert ack["status"] == "failed" and ack["error"] == cause
    assert jobs.status(MID)["job"]["error"] == cause
    assert send(jobs, final=True) == ack
    assert not remaining(jobs)


@pytest.mark.asyncio
async def test_real_chunk_route_preserves_batch_cancel_and_failed_start(jobs, monkeypatch):
    from deeptutor.api.routers import reading

    monkeypatch.setattr(reading, "_store", lambda: jobs.store)
    monkeypatch.setattr(reading, "assert_learning_material_mutation", lambda _: None)
    monkeypatch.setattr(media_jobs, "default_cache", lambda: jobs.cache)
    monkeypatch.setattr(media_jobs, "_spawn_asr_worker", lambda *_: None)
    spec = media_jobs.importlib.util.find_spec
    monkeypatch.setattr(media_jobs.importlib.util, "find_spec",
                        lambda name, *a: None if name == "onnxruntime" else spec(name, *a))
    app = FastAPI()
    app.include_router(reading.router)
    url = f"/materials/{MID}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        async def post(batch, index=0, final=False):
            response = await client.post(
                url + "/audio-chunks",
                data={"upload_id": batch, "chunk_index": str(index), "total_chunks": str(index + 1),
                      "estimated_total": str(not final).lower(), "finalize": str(final).lower()},
                files={"audio_chunk": ("lecture.pcm", b"\x01\x00" * 100)},
            )
            assert response.status_code == 200, response.text
            return response.json()

        first = await post("first")
        assert first["status"] == "receiving" and jobs._read(MID)["upload_id"] == "first"
        response = await client.post(url + "/local-transcription/" + first["job_id"] + "/cancel")
        assert response.json()["job"]["state"] == "cancelled" and not remaining(jobs)
        next_job = await post("next")
        final = await post("next", index=1, final=True)
        assert final["job_id"] == next_job["job_id"] != first["job_id"]
        assert final["received_chunks"] == 2
        assert final["status"] == "failed" and final["error"] == "onnxruntime_not_installed"
        assert await post("next", index=1, final=True) == final
        assert not remaining(jobs)


def test_stale_receiving_and_legacy_pidless_jobs_are_reaped(jobs, monkeypatch):
    send(jobs, key="abandoned")
    with pytest.raises(ReadingUpgradeConflict):
        jobs.start(MID, base_revision=1, language="auto", launch=False)
    monkeypatch.setattr(media_jobs, "_RECEIVING_TIMEOUT", 0)
    assert jobs.status(MID)["job"]["state"] == "interrupted" and not remaining(jobs)
    monkeypatch.setattr(media_jobs, "_RECEIVING_TIMEOUT", 1800)
    send(jobs, key="old")
    jobs._write(MID, {**jobs._read(MID), "state": "queued", "warnings": ["asr_pack_not_installed"]})
    failed = jobs.status(MID)["job"]
    assert (failed["state"], failed["error"]) == ("failed", "asr_pack_not_installed")
    assert not remaining(jobs)


@pytest.mark.parametrize("final", [False, True])
@pytest.mark.parametrize("lost_parent", [False, True])
def test_receiving_and_transcribing_release_only_their_own_upload(
    jobs, monkeypatch, final, lost_parent
):
    monkeypatch.setattr(media_jobs, "_spawn_asr_worker", lambda *_: SimpleNamespace(pid=os.getpid()))
    job_id = send(jobs, final=final)["job_id"]
    assert remaining(jobs)
    if lost_parent:
        jobs._write(MID, {**jobs._read(MID), "parent_pid": -1})
        assert jobs.status(MID)["job"]["state"] == "interrupted"
    else:
        assert jobs.cancel(MID, job_id=job_id)["job"]["state"] == "cancelled"
    assert not remaining(jobs)
    new = send(jobs, key="new")
    with pytest.raises(ReadingUpgradeConflict):
        jobs.cancel(MID, job_id=job_id)
    assert jobs.status(MID)["job"]["id"] == new["job_id"]


def test_missing_chunks_invalid_metadata_and_duplicate_finalization(jobs, monkeypatch):
    launches = []

    def spawn(root, material, row):
        launches.append(row["id"])
        return SimpleNamespace(pid=os.getpid())

    monkeypatch.setattr(media_jobs, "_spawn_asr_worker", spawn)
    with pytest.raises(ReadingError, match="Incomplete"):
        send(jobs, 2, total=3, final=True)
    with pytest.raises(ReadingError):
        send(jobs, 3, total=3)
    with pytest.raises(ReadingError):
        send(jobs, 1, total=2)
    for fields in ({"language": "en"}, {"sample_rate": 8000}, {"channels": 2}):
        with pytest.raises(ReadingError):
            send(jobs, 0, total=3, **fields)
    with pytest.raises(ReadingUpgradeConflict):
        send(jobs, 0, total=3, key="other")
    send(jobs, 1, total=3)
    with pytest.raises(ReadingError, match="Incomplete"):
        send(jobs, 2, total=3, final=True)
    assert launches == []
    send(jobs, 0, total=3)
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: send(jobs, 2, total=3, final=True), range(2))
    assert a == b and a["status"] == "queued"
    assert launches == [a["job_id"]]
    jobs.progress(MID, jobs._read(MID)["run_nonce"], "completed")
    assert not remaining(jobs)
    # A stale final retry cannot replace a later receiving job.
    new = send(jobs, key="next", estimated_total=True)
    assert send(jobs, 2, total=3, final=True)["job_id"] == a["job_id"]
    assert jobs.status(MID)["job"]["id"] == new["job_id"]
    assert len(remaining(jobs)) == 1


@pytest.mark.asyncio
async def test_checkpoint_binds_content_language_model_hotwords_and_window(tmp_path, monkeypatch):
    from deeptutor.reading import asr_onnx_worker as worker

    chunks = tmp_path / "audio"
    chunks.mkdir()
    pcm = chunks / "chunk_000000.pcm"
    pcm.write_bytes(b"ab" * 32000)

    class Backend:
        def detect_speech_spans(self, samples, **kwargs):
            return [(0, len(samples) / 16000)]

        def transcribe_span(self, samples, **kwargs):
            return {"text": "current " + kwargs["language"]}

    async def transcribe(language="zh", model="v1", words=()):
        return await worker.transcribe_audio_streaming(
            chunks_dir=chunks, checkpoint_path=tmp_path / "checkpoint.jsonl", mode="l3",
            backend=Backend(), language=language, model_revision=model, hotwords=words,
        )

    assert (await transcribe())["processed_windows"] == 1
    assert (await transcribe())["reused_windows"] == 1
    en = await transcribe("en")
    assert en["reused_windows"] == 0 and en["cues"][0]["raw_text"] == "current en"
    assert (await transcribe("en", "v2"))["reused_windows"] == 0
    assert (await transcribe("en", "v2", ["hotword"]))["reused_windows"] == 0
    pcm.write_bytes(b"cd" * 32000)
    assert (await transcribe("en", "v2", ["hotword"]))["reused_windows"] == 0
    monkeypatch.setattr(worker, "WINDOW_SECONDS", 1)
    assert (await transcribe("en", "v2", ["hotword"]))["processed_windows"] == 2
    pcm.write_bytes(b"cd" * 8000)
    short = await transcribe("en", "v2", ["hotword"])
    assert short["reused_windows"] == 0 and short["cues"][-1]["end"] <= 0.5


def test_two_connections_take_write_lease_before_tail_read_and_replay_once(tmp_path, monkeypatch):
    path = tmp_path / "captions.sqlite3"
    original = transcripts.open_sqlite
    connected = threading.Barrier(2, timeout=10)
    states = []

    @contextmanager
    def synchronized(*args, **kwargs):
        with original(*args, **kwargs) as connection:
            connected.wait()

            def record(sql):
                if "SELECT seq, start_ms" in sql:
                    states.append(connection.in_transaction)

            connection.set_trace_callback(record)
            yield connection

    def append(start):
        return transcripts.append_transcript_cues(
            path, MID, [{"start": start, "text": f"lecture {start}"}], stitch=False
        )

    with monkeypatch.context() as patch:
        patch.setattr(transcripts, "open_sqlite", synchronized)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(append, [30, 0]))
    assert states == [True, True]
    assert sum(r["inserted_count"] for r in results) == 2
    for t in range(40, 50):
        append(t)
    assert append(0)["inserted_count"] == 0
    rows = transcripts.list_transcript_cues(path, MID)["cues"]
    assert [row["start_ms"] for row in rows[:2]] == [0, 30000]
    assert len(rows) == 12


def test_delete_removes_cues_and_rejects_late_asr(jobs, monkeypatch):
    from deeptutor.api.routers import reading
    from deeptutor.reading.catalog_store import ReadingCatalogStore

    store = jobs.store
    monkeypatch.setattr(reading, "_store", lambda: store)
    monkeypatch.setattr(reading, "_catalog", lambda: ReadingCatalogStore(store.root))
    monkeypatch.setattr(reading, "assert_learning_material_mutation", lambda *a, **k: None)
    parent = transcripts.transcript_parent(store, MID)
    cues = [{"text": "test", "start": 1}]
    transcripts.append_material_cues(store, MID, cues, parent=parent, chunk_key="stable")
    replay = transcripts.append_material_cues(
        store, MID, [{"text": "different decoding", "start": 1}], parent=parent, chunk_key="stable"
    )
    assert replay["inserted_count"] == 0 and replay["total_count"] == 1
    assert reading.delete_material(MID)["deleted"]
    with pytest.raises(MaterialNotFound):
        transcripts.append_material_cues(store, MID, cues, parent=parent)
    assert transcripts.list_transcript_cues(store.root / transcripts.TRANSCRIPTS_DB_FILENAME, MID)["total_count"] == 0


def test_deleted_original_cannot_write_via_remaining_shared_manifest(jobs, monkeypatch):
    from deeptutor.api.routers import reading
    from deeptutor.reading.catalog_store import ReadingCatalogStore

    store = jobs.store
    catalog = ReadingCatalogStore(store.root)
    sibling = "e" * 16
    for mid in (MID, sibling):
        catalog.upsert_material(
            content_id=MID, material_id=mid, title=mid, filename="lesson.opus",
            source_kind="audio", render_mode="audio", status="ready",
        )
        transcripts.append_material_cues(store, mid, [{"text": "first", "start": 0}])
    monkeypatch.setattr(reading, "_store", lambda: store)
    monkeypatch.setattr(reading, "_catalog", lambda: catalog)
    monkeypatch.setattr(reading, "assert_learning_material_mutation", lambda *a, **k: None)
    assert reading.delete_material(MID)["deleted"]
    with pytest.raises(MaterialNotFound):
        transcripts.append_material_cues(store, MID, [{"text": "late", "start": 3}])
    path = store.root / transcripts.TRANSCRIPTS_DB_FILENAME
    assert transcripts.list_transcript_cues(path, MID)["total_count"] == 0
    assert transcripts.list_transcript_cues(path, sibling)["total_count"] == 1


@pytest.mark.asyncio
async def test_wav_route_cannot_append_after_delete_during_inference(jobs, monkeypatch):
    from deeptutor.api.routers import reading
    from deeptutor.reading.catalog_store import ReadingCatalogStore
    from deeptutor.video_learning.workbench import asr_router

    store = jobs.store
    monkeypatch.setattr(reading, "_store", lambda: store)
    monkeypatch.setattr(reading, "_catalog", lambda: ReadingCatalogStore(store.root))
    monkeypatch.setattr(reading, "_ingestion", lambda: SimpleNamespace(reading_store=store))
    monkeypatch.setattr(reading, "assert_learning_material", lambda *a, **k: None)
    monkeypatch.setattr(reading, "assert_learning_material_mutation", lambda *a, **k: None)
    started, resume = asyncio.Event(), asyncio.Event()

    async def infer(*args, **kwargs):
        started.set()
        await resume.wait()
        return {"ok": True, "segments": [{"text": "late", "start": 1}]}

    monkeypatch.setattr(asr_router, "transcribe_wav_bytes", infer)
    app = FastAPI()
    app.include_router(reading.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        request = asyncio.create_task(client.post(
            "/browser-sidecar/transcribe-wav", data={"material_id": MID},
            files={"file": ("lecture.wav", b"RIFF", "audio/wav")},
        ))
        try:
            await asyncio.wait_for(started.wait(), 3)
            response = await client.delete(f"/materials/{MID}")
            assert response.status_code == 200
        finally:
            resume.set()
        assert (await request).status_code == 404
    assert not (store.root / transcripts.TRANSCRIPTS_DB_FILENAME).exists()
