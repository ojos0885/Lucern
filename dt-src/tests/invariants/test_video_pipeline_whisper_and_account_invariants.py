"""Track B persistence, degraded paths and lifecycle tests with local-only transports."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import queue
import sys
import threading
import time
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import reading, video_learning
from deeptutor.api.routers import reading_browser_sidecar_routes as routes
from deeptutor.multi_user import paths
from deeptutor.reading import ReadingCatalogStore, ReadingStore
from deeptutor.reading.ingestion import ReadingIngestionService
from deeptutor.services import session
from deeptutor.video_learning import canonical_url as checkpoints
from deeptutor.video_learning import invidious_account as account
from deeptutor.video_learning import invidious_account_storage as storage
from deeptutor.video_learning import lecture_workbench as state
from deeptutor.video_learning import sidecar_rag as rag
from deeptutor.video_learning.workbench import asr_router as asr
from deeptutor.video_learning.workbench import digest_engine as digest
from deeptutor.video_learning.workbench import transcript_store as tx

OPEN = "/browser-sidecar/open"
SAVE = "/browser-sidecar/save-to-library"
STATE = "/browser-sidecar/state"
BV = "https://www.bilibili.com/video/BV12U4y1V7xH/"


@pytest.fixture()
def system(tmp_path, monkeypatch):
    root = tmp_path / "reading"
    store = ReadingStore(root)
    catalog = ReadingCatalogStore(root)
    service = ReadingIngestionService(reading_store=store, catalog=catalog)
    db = tmp_path / "state.sqlite3"
    monkeypatch.setattr(reading, "_store", lambda: store)
    monkeypatch.setattr(reading, "_ingestion", lambda: service)
    monkeypatch.setattr(reading, "assert_learning_material", lambda *a, **kw: None)
    monkeypatch.setattr(routes, "assert_learning_surface", lambda *a: None)
    monkeypatch.setattr(session, "get_sqlite_session_store", lambda: SimpleNamespace(db_path=db))
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app), store, catalog, db


def binding(client):
    info = client.post(OPEN, json={"url": BV}).json()
    return {key: info[key] for key in ("workspace_id", "material_id")}


def notes(count):
    return [{"id": str(i), "seconds": i, "text": f"note-{i:03d}"} for i in range(count)]


@pytest.mark.parametrize(
    "field,limit", [("notes", 150), ("messages", 100), ("raw_transcript", 150000)]
)
def test_quota_roundtrip_and_rejection_preserve_previous(system, field, limit):
    client, _, _, db = system
    key = binding(client)
    for size in (limit - 1, limit, limit + 1):
        value = {
            "notes": lambda: notes(size),
            "messages": lambda: [
                {"id": str(i), "role": "user", "content": str(i)} for i in range(size)
            ],
            "raw_transcript": lambda: "文" * size,
        }[field]()
        response = client.put(STATE, json={**key, field: value})
        if size <= limit:
            assert response.status_code == 200
            expected = value
        else:
            assert response.status_code == 422
            with pytest.raises(state.SidecarQuotaError):
                state.save_lecture_sidecar_state(db, **key, state={field: value})
        assert client.get(STATE, params=key).json()[field] == expected


@pytest.mark.parametrize("field", ["notes", "messages"])
def test_inline_frames_are_kept_or_explicitly_refused(system, field):
    client, _, _, _ = system
    key = binding(client)
    item = notes(1)[0] if field == "notes" else {"id": "1", "role": "user", "content": "m"}
    frame = "data:image/jpeg;base64,".ljust(260000, "a")
    for extra, status in [("", 200), ("x", 413)]:
        response = client.put(STATE, json={**key, field: [{**item, "frameUrl": frame + extra}]})
        assert response.status_code == status
        assert client.get(STATE, params=key).json()[field][0]["frameUrl"] == frame
    assert (
        state._decode_sidecar(json.dumps({"notes": [{"frameUrl": frame + "x"}]}))["notes"][0][
            "frameUrl"
        ]
        == frame + "x"
    )


@pytest.mark.parametrize("count", [1500, 1501, 2000, 2600])
def test_frozen_material_covers_last_cue_and_all_notes(system, count):
    client, store, _, _ = system
    key = binding(client)
    material = key["material_id"]
    rows = [{"start": i, "end": i + 1, "text": f"sentence {i:05d}"} for i in range(count)]
    db = store.root / tx.TRANSCRIPTS_DB_FILENAME
    tx.append_transcript_cues(db, material, rows, stitch=False)
    tx.append_transcript_cues(db, "other", [{"start": 2, "text": "not in this material"}])
    path = f"/materials/{material}/transcript/cues"
    page = client.get(path, params={"limit": 2000}).json()
    assert page["total_count"] == count
    if count > 2000:
        page = client.get(path, params={"offset": 2000, "limit": 2000}).json()
    assert page["cues"][-1]["text"] == rows[-1]["text"]
    saved = client.put(STATE, json={**key, "notes": notes(61)}).json()
    common = {
        "workspace_id": key["workspace_id"],
        "include_saved": True,
        "expected_updated_at": saved["updated_at"],
        "segments": rows[-1:],
        "blackboard_notes": [{"timestamp_seconds": 60, "text": "note-060"}],
    }
    request = {**common, "material_id": material, "enhance_with_llm": False}
    response = client.post("/browser-sidecar/digest", json=request)
    assert response.status_code == 200, response.text[:300]
    data = response.json()
    assert data["segment_count"] == count
    assert data["segments"][-1]["start"] == count - 1
    assert data["duration_seconds"] == count
    response = client.post(SAVE, json={**common, "source_material_id": material, "source_url": BV})
    assert response.status_code == 200, response.text[:300]
    guide = response.json()["material_id"]
    text = "\n".join(
        store.unit_text(guide, i) for i in range(1, store.manifest(guide).unit_count + 1)
    )
    assert rows[-1]["text"] in text and state.format_clock(count - 1) in text
    assert text.count("note-060") == 1 and "note-000" in text and "not in this material" not in text
    assert (
        client.post(
            "/browser-sidecar/digest", json={**request, "workspace_id": "other"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/browser-sidecar/digest", json={**request, "expected_updated_at": 0}
        ).status_code
        == 409
    )


def test_checkpoint_ties_and_confirmed_rewind(tmp_path, monkeypatch):
    db = tmp_path / "checkpoints.db"
    monkeypatch.setattr(checkpoints, "time", SimpleNamespace(time=lambda: 10.0))

    def update(i, seconds, verified=False):
        return checkpoints.upsert_lecture_checkpoint(
            db,
            provider="bilibili",
            canonical_url=f"{BV}?p={i}",
            current_seconds=seconds,
            position_verified=verified,
            title=f"chapter-{seconds}",
        )

    for i in range(1, 9):
        update(i, 125)
    rows = checkpoints.list_lecture_checkpoints(db)
    assert [row["episode"] for row in rows] == [8, 7, 6, 5, 4, 3]
    assert update(4, 0)["current_seconds"] == 125
    assert checkpoints.list_lecture_checkpoints(db)[0]["episode"] == 4
    assert update(4, 0, True)["current_seconds"] == 0
    assert checkpoints.list_lecture_checkpoints(db)[0]["current_seconds"] == 0


BASE = "https://invidious.example.test"
OWNER = "u_ada"


def account_record(name="first"):
    return {
        "version": 1,
        "api_base_url": BASE,
        "scopes": list(account.ACCOUNT_SCOPES),
        "connected_at": "2026-12-12",
        "token": {"session": name, "signature": "fixture"},
    }


@pytest.fixture
def private_account(unlocked_test_vault, tmp_path, monkeypatch):
    for key in ("SYSTEM_ROOT", "ADMIN_WORKSPACE_ROOT", "USERS_ROOT"):
        monkeypatch.setattr(paths, key, tmp_path / key)
    monkeypatch.setattr(video_learning, "current_owner_id", lambda: OWNER)
    monkeypatch.setattr(
        account, "load_video_learning_settings", lambda: {"invidious": {"api_base_url": BASE}}
    )
    app = FastAPI()
    app.include_router(video_learning.router)
    return TestClient(app), storage.account_path(OWNER)


@pytest.mark.parametrize("fault", ["locked", "permission", "malformed", "broken_token"])
def test_unreadable_never_removes_record(private_account, monkeypatch, fault):
    client, path = private_account
    record = account_record()
    if fault == "broken_token":
        record["token"].pop("signature")
    storage.write_account(OWNER, record)
    if fault == "malformed":
        storage.write_protected_text(path, "{", aad_scope="invidious")
    if fault in {"locked", "permission"}:

        def blocked(*args, **kwargs):
            raise (storage.SecretUnavailable if fault == "locked" else PermissionError)(
                "private detail"
            )

        monkeypatch.setattr(storage, "read_protected_text", blocked)
    before = path.read_bytes()
    monkeypatch.setattr(account, "_revoke_token", lambda **kw: pytest.fail("unexpected revoke"))
    for response in (
        client.get("/invidious/account/status"),
        client.post("/invidious/account/disconnect"),
    ):
        assert response.status_code == 503
        assert response.json()["detail"]["retryable"] and "private detail" not in response.text
    assert path.read_bytes() == before


def test_missing_expired_and_reconnect_during_revoke(private_account, monkeypatch):
    client, path = private_account
    endpoint = "/invidious/account/disconnect"
    assert client.post(endpoint).json() == {"connected": False}
    record = account_record()
    record["token"]["expire"] = 1
    storage.write_account(OWNER, record)
    monkeypatch.setattr(account, "_revoke_token", lambda **kw: pytest.fail("unexpected revoke"))
    assert client.post(endpoint).json() == {"connected": False}
    assert not path.exists()
    storage.write_account(OWNER, account_record())

    async def revoke(**kwargs):
        assert kwargs["token"]["session"] == "first"
        storage.write_account(OWNER, account_record("replacement"))

    monkeypatch.setattr(account, "_revoke_token", revoke)
    assert client.post(endpoint).status_code == 503
    assert storage.read_account(OWNER)["token"]["session"] == "replacement"
    assert client.get("/invidious/account/status").json()["connected"]


class PipeWorker:
    """No OS child or model. Only termination unblocks a silent output pipe."""

    def __init__(self, scenario):
        self.scenario = scenario
        self.pid = 42
        self.stdin = self.stdout = self
        self.output = queue.Queue()
        self.called = threading.Event()
        self.stopped = threading.Event()
        self.wav = None
        if scenario != "silent":
            self.output.put(json.dumps({"ready": scenario != "bad_ready", "pid": self.pid}))

    def poll(self):
        return 0 if self.stopped.is_set() else None

    def readline(self):
        return self.output.get(timeout=4)

    def write(self, line):
        payload = json.loads(line)
        self.wav = Path(payload["wav_path"])
        assert self.wav.exists()
        self.called.set()
        if self.scenario != "hang":
            self.output.put(
                json.dumps(
                    {
                        "ok": True,
                        "id": "wrong" if self.scenario == "mismatch" else payload["id"],
                        "segments": [{"text": "done"}],
                    }
                )
            )

    def flush(self):
        pass

    def terminate(self):
        self.stopped.set()
        self.output.put("")

    def wait(self, timeout):
        assert self.stopped.wait(timeout)


def worker_pair(monkeypatch, fault, *, request_timeout=0.12):
    first, next_worker = PipeWorker(fault), PipeWorker("valid")
    workers = iter([first, next_worker])
    monkeypatch.setattr(asr.subprocess, "Popen", lambda *a, **kw: next(workers))
    supervisor = asr.WhisperSidecarSupervisor(
        idle_timeout_s=0.08,
        ready_timeout_s=0.15,
        request_timeout_s=request_timeout,
    )
    monkeypatch.setattr(supervisor, "_register_guard", lambda: None)
    return supervisor, first, next_worker


@pytest.mark.parametrize("scenario", ["silent", "bad_ready", "hang", "mismatch"])
def test_worker_deadline_identity_restart_and_idle(monkeypatch, scenario):
    sup, failed, healthy = worker_pair(monkeypatch, scenario)
    with pytest.raises(TimeoutError if scenario in {"silent", "hang"} else RuntimeError):
        sup.transcribe_pcm_wav_sync(b"test")
    assert failed.stopped.is_set() and (not failed.wav or not failed.wav.exists())
    assert sup.transcribe_pcm_wav_sync(b"test") == [{"text": "done"}]
    assert not healthy.wav.exists()
    assert healthy.stopped.wait(2) and not sup.is_running()


def test_shutdown_interrupts_blocked_request_and_old_pump(monkeypatch):
    sup, old, fresh = worker_pair(monkeypatch, "hang", request_timeout=30)
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = pool.submit(sup.transcribe_pcm_wav_sync, b"test")
        assert old.called.wait(2)
        assert pool.submit(sup.shutdown).result(timeout=1)
        with pytest.raises(RuntimeError):
            pending.result(timeout=1)
    assert not old.wav.exists()
    old.output.put(json.dumps({"ok": True, "segments": [{"text": "late"}]}))
    assert sup.transcribe_pcm_wav_sync(b"retry")[0]["text"] == "done"
    assert sup.shutdown() and fresh.stopped.is_set()


@pytest.mark.parametrize("scenario", ["hang", "valid"])
def test_wav_has_one_cleanup_owner_and_survives_a_transient_lock(monkeypatch, scenario):
    sup, worker, _ = worker_pair(monkeypatch, scenario, request_timeout=30)
    unlink = Path.unlink
    attempts = []

    def busy(path, *args, **kwargs):
        if path == worker.wav:
            attempts.append(threading.get_ident())
            if len(attempts) <= 2:
                # A real reader blocks deletion on Windows. Model it on POSIX.
                if sys.platform == "win32":
                    with path.open("rb"):
                        return unlink(path, *args, **kwargs)
                raise PermissionError("temporary read lock")
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", busy)
    try:
        if scenario == "hang":
            with ThreadPoolExecutor(max_workers=2) as pool:
                pending = pool.submit(sup.transcribe_pcm_wav_sync, b"test")
                assert worker.called.wait(2)
                assert pool.submit(sup.shutdown).result(timeout=1)
                with pytest.raises(RuntimeError):
                    pending.result(timeout=1)
        else:
            assert sup.transcribe_pcm_wav_sync(b"test") == [{"text": "done"}]
        assert not worker.wav.exists()
        assert len(attempts) == 3 and len(set(attempts)) == 1
    finally:
        sup.shutdown()
        if worker.wav:
            unlink(worker.wav, missing_ok=True)


@pytest.mark.parametrize(("failure", "limit"), [(OSError, 1), (PermissionError, 4)])
def test_failed_wav_cleanup_preserves_worker_error_without_logging_private_path(
    monkeypatch,
    caplog,
    failure,
    limit,
):
    sup, worker, _ = worker_pair(monkeypatch, "mismatch")
    unlink = Path.unlink
    attempts = []

    def denied(path, *args, **kwargs):
        if path == worker.wav:
            attempts.append(path)
            raise failure(f"cannot remove {path}")
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", denied)
    try:
        with pytest.raises(RuntimeError, match="response ID mismatch"):
            sup.transcribe_pcm_wav_sync(b"test")
        assert attempts == [worker.wav] * limit
        assert "temporary Whisper audio" in caplog.text
        assert worker.wav.name not in caplog.text
    finally:
        sup.shutdown()
        if worker.wav:
            unlink(worker.wav, missing_ok=True)


@pytest.mark.parametrize(
    "kind",
    [
        "bad_clock",
        "infinite",
        "unknown",
        "cycle",
        "empty",
        "same",
        "bad_chapter",
        "timeout",
        "valid",
    ],
)
def test_digest_trials_do_not_mutate_the_fallback(kind, monkeypatch):
    from deeptutor.services import llm

    kwargs = {
        "title": "lecture",
        "provider": "bilibili",
        "segments": [{"start": 10, "text": "topic"}],
    }
    baseline = asyncio.run(digest.build_lecture_digest_v2(**kwargs, enhance_with_llm=False))

    async def complete(*args, **kwargs):
        if kind == "timeout":
            raise TimeoutError()
        if kind == "empty":
            return "{}"
        if kind == "same":
            return json.dumps({"executive_summary": baseline["executive_summary"]})
        if kind == "bad_chapter":
            return json.dumps(
                {"chapters": [{"index": 1, "title": "mutated", "start_seconds": "01:30"}]}
            )
        nodes = [{"id": k, "label": k, "timestamp_seconds": 1} for k in ("one", "two")]
        edges = [{"source": "one", "target": "two"}]
        if kind == "cycle":
            edges.append({"source": "two", "target": "one"})
        if kind == "unknown":
            edges[0]["target"] = "missing"
        if kind in {"bad_clock", "infinite"}:
            nodes[0]["timestamp_seconds"] = "01:30" if kind == "bad_clock" else float("inf")
        return json.dumps(
            {
                "executive_summary": "proposed",
                "chapters": [{"index": 1, "title": "proposed"}],
                "concept_graph": {"nodes": nodes, "edges": edges},
            }
        )

    monkeypatch.setattr(llm, "complete", complete)
    result = asyncio.run(digest.build_lecture_digest_v2(**kwargs))
    if kind == "valid":
        assert result["llm_enhanced"] and result["executive_summary"] == "proposed"
    else:
        assert result == baseline


def test_retrieval_timeout_retains_capacity_until_threads_exit(monkeypatch):
    release = threading.Event()
    started = []

    def slow(**kwargs):
        started.append(1)
        release.wait(3)
        return {"stats": {}, "citations": [], "context_block": ""}

    monkeypatch.setattr(rag, "_sync_assemble_four_layer_context", slow)

    async def request(mode="workspace"):
        return await rag.assemble_sidecar_rag_context(
            question="topic", rag_mode=mode, timeout_seconds=0.08
        )

    try:
        for _ in range(rag._RETRIEVAL_LIMIT):
            stats = asyncio.run(request())["stats"]
            assert stats["timed_out"]
            assert (
                "timed out" in routes._retrieval_progress("workspace", stats, [], False)["detail"]
            )
        assert asyncio.run(request())["stats"]["degraded"] == "busy"
        assert asyncio.run(request("off"))["stats"]["degraded"] == "off"
        assert len(started) == rag._RETRIEVAL_LIMIT
    finally:
        release.set()
    for _ in range(100):
        stats = asyncio.run(request())["stats"]
        if not stats.get("degraded"):
            break
        time.sleep(0.01)
    assert routes._retrieval_progress("workspace", stats, [], False) == {
        "status": "done",
        "detail": "No matching sources",
    }
    assert routes._retrieval_progress("off", {}, [], False)["status"] == "skipped"
