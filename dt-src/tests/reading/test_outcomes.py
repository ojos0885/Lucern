import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.reading.models import ReadingError, ReadingUpgradeConflict
from deeptutor.reading.outcomes import (
    OutcomeStore,
    cancel_comparison,
    comparison_markdown,
    export_markdown,
    run_comparison,
    source_snapshot,
    validated_comparison,
)
from tests._pdf_fixtures import page_annotations, read_pdf
from tests.reading.test_page_snapshots import make_book


@pytest.fixture
def fixture(tmp_path):
    reading, mid = make_book(tmp_path)
    sources = [
        source_snapshot(reading, dict(material_id=mid, locator=page, revision=1)) for page in [1, 3]
    ]
    return OutcomeStore(reading), sources


def payload(sources):
    return dict(
        title="正态分布",
        body="设 $X\\sim N(0,1)$，则 $P(X<0)=1/2$。",
        kind="card",
        prompt="什么条件下概率等于一半？",
        sources=sources,
        origin={},
        template="reviewed-output-v1",
        confirmed=True,
    )


def response(sources):
    return json.dumps(
        {
            "points": [
                {
                    "aspect": "Conditions",
                    "a": {"explanation": "First", "quote": "First unique fact."},
                    "b": {"explanation": "Last", "quote": "Last unique fact."},
                }
            ],
            "gaps": "These are two pages of the same book, not two independent textbooks.",
        }
    )


def test_concurrent_saves_dedupe_and_restore_keeps_versions(fixture):
    store, sources = fixture
    with ThreadPoolExecutor(max_workers=8) as pool:
        saved = list(pool.map(lambda _: store.save(payload(sources)), range(16)))
    assert len({row["id"] for row in saved}) == 1
    first = saved[0]
    second = store.edit(
        first["id"], 1, title="Conditional", body="Corrected content", prompt="Recall"
    )
    with pytest.raises(ReadingUpgradeConflict):
        store.edit(first["id"], 1, title="Stale", body="Must not overwrite", prompt="Recall")
    restored = store.restore(first["id"], 1)
    assert restored["id"] != first["id"] and restored["body"] == first["body"]
    assert store.get(first["id"]) == second
    assert store.restore(first["id"], 1)["id"] == restored["id"]
    assert [row["revision"] for row in store.versions(first["id"])] == [2, 1]
    text = export_markdown(restored)
    assert "正态分布" in text and "$X\\sim N(0,1)$" in text and sources[0]["text_sha256"] in text


def test_source_snapshot_never_silently_truncates_or_uses_wrong_revision(fixture, monkeypatch):
    store, sources = fixture
    source = sources[0]
    with pytest.raises(ReadingUpgradeConflict):
        source_snapshot(store.reading, {**source, "revision": 2})
    with pytest.raises(ReadingError):
        source_snapshot(store.reading, {**source, "locator": 2})
    monkeypatch.setattr(store.reading, "revision_unit_text", lambda *args: "x" * 16001)
    with pytest.raises(ReadingError):
        source_snapshot(store.reading, source)


def test_comparison_dedupe_retry_and_new_revision_invalidate(fixture):
    store, sources = fixture
    job, created = store.create_job("topic", sources, "zh", "model")
    assert created
    assert store.create_job("topic", sources, "zh", "model")[0]["id"] == job["id"]
    with pytest.raises(ReadingError):
        store.create_job("another topic", sources, "zh", "model")
    store.update_job(job["id"], state="failed")
    retry, created = store.create_job("topic", sources, "zh", "model", job["id"])
    assert created and retry["operation_id"] != job["operation_id"]
    assert store.create_job("topic", sources, "zh", "model", job["id"])[0]["id"] == retry["id"]
    store.update_job(retry["id"], state="completed")
    revised = [{**sources[0], "revision": 2}, sources[1]]
    assert store.create_job("topic", revised, "zh", "model")[0]["id"] != job["id"]


def test_bad_quote_refused_and_missing_source_is_not_invented(fixture):
    _, sources = fixture
    valid = validated_comparison(response(sources), sources)
    valid["points"][0]["a"]["quote"] = "Made up fact."
    with pytest.raises(ReadingError):
        validated_comparison(json.dumps(valid), sources)
    valid["points"][0]["a"]["quote"] = None
    valid["points"][0]["a"]["explanation"] = "An unsupported assertion."
    result = validated_comparison(json.dumps(valid), sources)
    assert "unsupported assertion" not in result["points"][0]["a"]["explanation"]


@pytest.mark.asyncio
async def test_model_called_once_no_retry_and_receipt_retained(fixture, monkeypatch):
    store, sources = fixture
    calls = []

    async def complete(**kwargs):
        calls.append(kwargs)
        return response(sources)

    monkeypatch.setattr("deeptutor.services.llm.complete", complete)
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(provider_name="test", model="test", reasoning_effort=None),
    )
    job, _ = store.create_job("topic", sources, "zh", "model")
    await run_comparison(store, job)
    await run_comparison(store, job)
    result = store.job(job["id"])
    assert result["state"] == "completed" and len(calls) == 1 and calls[0]["max_retries"] == 0
    assert result["usage_receipt"]["operation_id"] == job["operation_id"]
    assert "First unique fact." in comparison_markdown(result)
    assert store.list() == []  # Confirmation is a separate action.


@pytest.mark.asyncio
async def test_invalid_response_no_automatic_retry(fixture, monkeypatch):
    store, sources = fixture
    calls = []

    async def bad(**kwargs):
        calls.append(True)
        return '{"points":[]}'

    monkeypatch.setattr("deeptutor.services.llm.complete", bad)
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(provider_name="test", model="test", reasoning_effort=None),
    )
    job, _ = store.create_job("topic", sources, "zh", "model")
    await run_comparison(store, job)
    assert len(calls) == 1 and store.job(job["id"])["state"] == "failed" and store.list() == []


@pytest.mark.asyncio
async def test_cancel_and_late_result_never_resurrect_deleted_learning(fixture):
    store, sources = fixture
    job, _ = store.create_job("topic", sources, "zh", "model")
    await cancel_comparison(store, job["id"])
    store.update_job(job["id"], state="completed", result={"must": "not apply"})
    assert store.job(job["id"])["state"] == "cancelled"
    assert "result" not in store.job(job["id"])
    with store.connect(write=True) as db:
        db.execute("DELETE FROM comparison_jobs")
    assert store.update_job(job["id"], state="completed") is None


def test_restarted_process_is_interrupted_without_auto_model_call(fixture):
    store, sources = fixture
    job, _ = store.create_job("topic", sources, "zh", "model")
    store.update_job(job["id"], process_started_at=0)
    assert OutcomeStore(store.reading).job(job["id"])["state"] == "interrupted"


@pytest.fixture
def client(fixture, monkeypatch):
    from deeptutor.api.routers import reading_outcomes as api

    store, _ = fixture
    monkeypatch.setattr(api, "_store", lambda: store)
    monkeypatch.setattr(api, "assert_learning_material", lambda identity: None)
    monkeypatch.setattr(api, "allowed_reading_extensions", lambda: None)
    app = FastAPI()
    app.include_router(api.router)
    return TestClient(app)


def test_api_confirmation_cas_and_revoked_source(client, fixture, monkeypatch):
    from deeptutor.api.routers import reading_outcomes as api

    _, sources = fixture
    data = payload(sources)
    data["sources"] = [{k: s[k] for k in ("material_id", "locator", "revision")} for s in sources]
    assert client.post("/outcomes", json={**data, "confirmed": False}).status_code == 422
    saved = client.post("/outcomes", json=data)
    assert saved.status_code == 200, saved.text
    identity = saved.json()["id"]
    assert (
        client.put(
            f"/outcomes/{identity}", json=dict(revision=5, title="x", body="x", prompt="x")
        ).status_code
        == 409
    )

    def denied(identity):
        raise PermissionError("Not assigned")

    monkeypatch.setattr(api, "assert_learning_material", denied)
    assert client.get("/outcomes").json() == []
    assert client.get(f"/outcomes/{identity}").status_code == 403
    assert client.get(f"/outcomes/{identity}/export").status_code == 403
    assert client.post(f"/outcomes/{identity}/restore/1").status_code == 403


def test_model_permission_before_any_provider_config(client, fixture, monkeypatch):
    from deeptutor.api.routers import reading_outcomes as api

    _, sources = fixture
    monkeypatch.setattr(api, "allowed_reading_extensions", lambda: set())
    assert (
        client.post("/outcomes/comparisons", json=dict(topic="topic", sources=sources)).status_code
        == 403
    )


def test_real_numeric_message_id_round_trips_through_answer_save(client, monkeypatch, tmp_path):
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    sessions = SQLiteSessionStore(tmp_path / "sessions" / "chat.sqlite")
    monkeypatch.setattr(
        "deeptutor.services.session.sqlite_store.get_sqlite_session_store", lambda: sessions
    )
    session = asyncio.run(sessions.create_session(title="Existing explanation"))
    session_id = session["id"]
    body = "A complete explanation."
    message_id = asyncio.run(sessions.add_message(session_id, "assistant", body))
    assert isinstance(message_id, int)
    draft = client.get(f"/outcomes/from-session/{session_id}").json()
    assert draft["message_id"] == str(message_id)
    note = {**draft, "confirmed": True, "kind": "note"}
    saved = client.post("/outcomes", json=note)
    assert saved.status_code == 200, saved.text
    assert saved.json()["body"] == body
    assert saved.json()["origin"] == {"session_id": session_id, "message_id": str(message_id)}
    assert "fsrs_synced" not in saved.json()
    assert client.get(f"/outcomes/{saved.json()['id']}").json()["body"] == body
    asyncio.run(sessions.add_message(session_id, "assistant", "Updated explanation."))
    assert client.post("/outcomes", json=note).status_code == 409


def test_scoped_store_does_not_read_other_workspace(fixture, tmp_path):
    from deeptutor.reading import ReadingStore

    store, sources = fixture
    saved = store.save(payload(sources))
    other = OutcomeStore(ReadingStore(tmp_path / "other"))
    assert other.list() == []
    with pytest.raises(ReadingError):
        other.get(saved["id"])


def test_unresolved_pdf_annotation_becomes_a_note_not_a_false_highlight(fixture, monkeypatch):
    from deeptutor.reading import export_material
    from deeptutor.reading.models import Annotation, Rect

    store, sources = fixture
    mark = Annotation(annotation_id="unresolved", locator=1, kind="highlight",
                      quote="Old source quote", note="Keep my explanation",
                      rects=(Rect(.1, .1, .8, .2),), material_revision=1,
                      resolution="unresolved")
    monkeypatch.setattr(store.reading, "annotations", lambda material: [mark])
    exported = export_material(store.reading, sources[0]["material_id"], fmt="pdf")
    with read_pdf(exported.data) as doc:
        annotations = page_annotations(doc.pages[0])
        assert len(annotations) == 1 and annotations[0]["/Subtype"] == "/Text"
        assert "needs review" in annotations[0]["/Contents"]
        assert "Old source quote" in annotations[0]["/Contents"]
