from __future__ import annotations

import asyncio
import logging
from pathlib import Path
import threading
import time
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import reading_extensions
from deeptutor.learning.storage import LearningStore
from deeptutor.reading import ReadingStore
from deeptutor.reading.extensions import (
    ReadingAction,
    ReadingExtensionManifest,
    ReadingExtensionRegistry,
    ReadingExtensionResult,
)
from deeptutor.reading.models import ReadingPosition
from deeptutor.services.path_service import PathService


@pytest.fixture
def material(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()
    source = tmp_path / "source.txt"
    source.write_text("Visible passage with a verified phrase.", encoding="utf-8")
    manifest = ReadingStore().ingest(source)
    yield manifest
    PathService.reset_instance()


def _client(monkeypatch, extension) -> TestClient:
    registry = ReadingExtensionRegistry([extension])
    monkeypatch.setattr(
        reading_extensions,
        "get_reading_extension_registry",
        lambda: registry,
    )
    app = FastAPI()
    app.include_router(reading_extensions.router, prefix="/api/reading")
    return TestClient(app)


def _extension(run_action, *, requires=(), result_types=("card",)):
    return SimpleNamespace(
        manifest=ReadingExtensionManifest(
            id="sample",
            version="1.0.0",
            name="Sample",
            actions=[
                ReadingAction(
                    id="open",
                    label="Open",
                    requires=list(requires),
                )
            ],
            result_types=list(result_types),
        ),
        run_action=run_action,
    )


def test_action_receives_only_server_verified_visible_text(material, monkeypatch):
    captured = {}

    def run(_action, context):
        captured.update(context.model_dump())
        return ReadingExtensionResult(type="card", payload={"body": "ok"})

    client = _client(monkeypatch, _extension(run))
    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1, "selection": "forged text", "locale": "en"},
    )
    assert response.status_code == 200, response.text
    assert captured["selection"] == ""
    assert captured["visible_text"] == "Visible passage with a verified phrase."
    records = LearningStore().list_reading_records()
    assert len(records.activities) == 1
    assert records.activities[0].material_id == material.material_id
    assert records.activities[0].extension_id == "sample"
    assert records.activities[0].action == "open"
    assert records.activities[0].locator == 1
    assert records.activities[0].result_type == "card"
    assert "visible_text" not in records.activities[0].model_dump()


def test_action_succeeds_when_activity_store_fails(material, monkeypatch):
    def fail_activity(*_args, **_kwargs):
        raise OSError("activity database unavailable")

    monkeypatch.setattr(reading_extensions, "_record_reading_activity", fail_activity)
    client = _client(
        monkeypatch,
        _extension(lambda *_: ReadingExtensionResult(type="card", payload={"body": "ok"})),
    )

    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )
    assert response.status_code == 200
    assert response.json()["payload"]["body"] == "ok"


def test_source_anchor_is_loaded_from_server_position(material, monkeypatch):
    ReadingStore().save_position(
        material.material_id,
        ReadingPosition(locator=1, source_anchor="server-anchor"),
    )
    captured = {}

    def run(_action, context):
        captured.update(context.model_dump())
        return ReadingExtensionResult(type="card")

    client = _client(monkeypatch, _extension(run))
    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1, "source_anchor": "forged-anchor"},
    )

    assert response.status_code == 200, response.text
    assert captured["source_anchor"] == "server-anchor"


def test_selection_requirement_rejects_unverified_text(material, monkeypatch):
    client = _client(
        monkeypatch,
        _extension(lambda *_: pytest.fail("must not run"), requires=("selection",)),
    )
    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1, "selection": "not in the material"},
    )
    assert response.status_code == 400


def test_selection_matches_across_line_breaks_the_text_layer_dropped(monkeypatch, tmp_path):
    # Margin line numbers: extracted onto their own lines, but the browser's
    # selection glues each one to the word before it.
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()
    source = tmp_path / "paper.txt"
    source.write_text(
        "applications for Large Language\n1\nModels (LLMs). However, current LLMs rely on "
        "static pre-training knowledge\n2\nand lack adaptation.",
        encoding="utf-8",
    )
    manifest = ReadingStore().ingest(source)
    captured = {}

    def run(_action, context):
        captured.update(context.model_dump())
        return ReadingExtensionResult(type="card", payload={"body": "ok"})

    client = _client(monkeypatch, _extension(run, requires=("selection",)))
    try:
        response = client.post(
            f"/api/reading/materials/{manifest.material_id}/extensions/sample/actions/open",
            json={
                "locator": 1,
                "selection": "Large Language1 Models (LLMs). However, current LLMs rely on "
                "static pre-training knowledge2 and lack",
            },
        )
    finally:
        PathService.reset_instance()
    assert response.status_code == 200, response.text
    assert captured["selection"] == (
        "Large Language 1 Models (LLMs). However, current LLMs rely on "
        "static pre-training knowledge 2 and lack"
    )


def test_oversized_unit_returns_protocol_error(material, monkeypatch):
    unit_path = ReadingStore().root / material.material_id / "units" / "0001.txt"
    unit_path.write_text("x" * 60_001, encoding="utf-8")
    client = _client(
        monkeypatch,
        _extension(lambda *_: pytest.fail("must not run")),
    )

    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )

    assert response.status_code == 422
    assert "too large" in response.json()["detail"]


@pytest.mark.parametrize(
    "run_action",
    [
        lambda *_: (_ for _ in ()).throw(RuntimeError("broken plugin")),
        lambda *_: ReadingExtensionResult(type="feedback"),
    ],
)
def test_extension_failures_are_isolated(material, monkeypatch, run_action):
    client = _client(monkeypatch, _extension(run_action))
    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["recoverable"] is True
    assert LearningStore().list_reading_records().activities == []


def test_hanging_extension_action_times_out(material, monkeypatch):
    async def run(*_args):
        await asyncio.sleep(1)

    monkeypatch.setattr(reading_extensions, "ACTION_TIMEOUT_S", 0.01)
    client = _client(monkeypatch, _extension(run))

    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )

    assert response.status_code == 503
    assert response.json()["detail"]["recoverable"] is True


def test_timed_out_sync_extension_opens_circuit_without_queueing(material, monkeypatch):
    release = threading.Event()
    calls = 0

    def run(*_args):
        nonlocal calls
        calls += 1
        release.wait(timeout=1)
        return ReadingExtensionResult(type="card")

    monkeypatch.setattr(reading_extensions, "ACTION_TIMEOUT_S", 0.01)
    client = _client(monkeypatch, _extension(run))

    try:
        first = client.post(
            f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
            json={"locator": 1},
        )
        second = client.post(
            f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
            json={"locator": 1},
        )

        assert first.status_code == 503
        assert second.status_code == 503
        assert calls == 1
    finally:
        release.set()


@pytest.mark.parametrize("use_uvloop", [False, True])
def test_async_reading_action_runs_on_its_event_loop(material, monkeypatch, use_uvloop):
    """Vocabulary/translation actions must work under Uvicorn's uvloop (#1448)."""
    if use_uvloop:
        pytest.importorskip("uvloop")

    async def run(*_args):
        asyncio.get_running_loop()
        return ReadingExtensionResult(type="card", payload={"body": "translated"})

    registry = ReadingExtensionRegistry([_extension(run)])
    monkeypatch.setattr(reading_extensions, "get_reading_extension_registry", lambda: registry)
    app = FastAPI()
    app.include_router(reading_extensions.router, prefix="/api/reading")
    with TestClient(app, backend_options={"use_uvloop": use_uvloop}) as client:
        response = client.post(
            f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
            json={"locator": 1},
        )
    assert response.status_code == 200
    assert response.json()["payload"]["body"] == "translated"


@pytest.mark.parametrize("sync_wrapper", [False, True])
def test_async_reading_action_can_be_retried_after_timeout(material, monkeypatch, sync_wrapper):
    calls = 0
    cancelled = False

    async def run(*_args):
        nonlocal calls, cancelled
        calls += 1
        if calls == 1:
            try:
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                cancelled = True
                raise
        return ReadingExtensionResult(type="card")

    handler = (lambda *args: run(*args)) if sync_wrapper else run
    # On Windows 3.12 a 10 ms timer can fire before even the first worker
    # callback (one monotonic tick is 15.625 ms). Exercise cancellation of
    # the returned coroutine, not the separate busy-worker rejection path.
    tick = time.get_clock_info("monotonic").resolution
    deadline = max(0.01, 4 * tick) if sync_wrapper else 0.01
    assert deadline < 0.1
    monkeypatch.setattr(reading_extensions, "ACTION_TIMEOUT_S", deadline)
    client = _client(monkeypatch, _extension(handler))
    url = f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open"
    assert client.post(url, json={"locator": 1}).status_code == 503
    assert calls == 1 and cancelled
    assert client.post(url, json={"locator": 1}).status_code == 200
    assert calls == 2


def test_reading_action_logs_the_cause_of_unavailability(material, monkeypatch, caplog):
    def run(*_args):
        raise RuntimeError("provider unavailable")

    # Other suites configure the root logger and its handlers. Capture at the
    # source so the assertion is independent of the application's log sinks.
    captured = logging.Logger(reading_extensions.logger.name, level=logging.ERROR)
    captured.addHandler(caplog.handler)
    monkeypatch.setattr(reading_extensions, "logger", captured)
    client = _client(monkeypatch, _extension(run))
    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )
    assert response.status_code == 503
    assert "provider unavailable" not in response.text
    assert any(
        record.exc_info
        and str(record.exc_info[1]) == "provider unavailable"
        and "action open failed" in record.getMessage()
        for record in caplog.records
    )


def test_sync_reading_failure_does_not_disable_retry(material, monkeypatch):
    calls = 0

    def run(*_args):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("temporary provider failure")
        return ReadingExtensionResult(type="card")

    client = _client(monkeypatch, _extension(run))
    url = f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open"
    assert client.post(url, json={"locator": 1}).status_code == 503
    assert client.post(url, json={"locator": 1}).status_code == 200


def test_language_model_errors_are_reported_distinctly(material, monkeypatch):
    from deeptutor.services.llm.exceptions import LLMAuthenticationError

    def run(*_args):
        raise LLMAuthenticationError("Invalid API key")

    client = _client(monkeypatch, _extension(run))
    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["recoverable"] is True
    assert "language model" in detail["message"].lower()


def test_timed_out_async_extension_can_retry(material, monkeypatch):
    calls = 0

    async def run(*_args):
        nonlocal calls
        calls += 1
        if calls == 1:
            await asyncio.sleep(1)
        return ReadingExtensionResult(type="card")

    monkeypatch.setattr(reading_extensions, "ACTION_TIMEOUT_S", 0.01)
    client = _client(monkeypatch, _extension(run))

    first = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )
    second = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )

    assert first.status_code == 503
    assert first.json()["detail"]["reason"] == "timed_out"
    assert second.status_code == 200
    assert calls == 2


def test_async_extension_ignores_stale_circuit(material, monkeypatch):
    async def run(*_args):
        return ReadingExtensionResult(type="card", payload={"body": "ok"})

    extension = _extension(run)
    registry = ReadingExtensionRegistry([extension])
    registry.mark_timed_out("sample")
    monkeypatch.setattr(
        reading_extensions,
        "get_reading_extension_registry",
        lambda: registry,
    )
    app = FastAPI()
    app.include_router(reading_extensions.router, prefix="/api/reading")
    client = TestClient(app)

    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )

    assert response.status_code == 200, response.text
    assert response.json()["type"] == "card"


def test_plugin_exception_is_recoverable_without_exposing_raw_reason(material, monkeypatch):
    client = _client(
        monkeypatch,
        _extension(lambda *_: (_ for _ in ()).throw(RuntimeError("broken plugin"))),
    )
    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["reason"] == "action_failed"
    assert "broken plugin" not in response.text
    assert response.json()["detail"]["usage_receipt"]["status"] == "failed"


def test_m1_sync_worker_copies_context_and_receipt_matches_durable_attempts(
    material, monkeypatch, tmp_path
):
    from contextlib import closing
    from contextvars import ContextVar
    import json
    import sqlite3

    from deeptutor.services.llm.metrics import CallMeasurement

    marker = ContextVar("m1_test_request_marker", default="missing")
    ledger = tmp_path / "usage.sqlite3"
    monkeypatch.setattr("deeptutor.services.llm.usage_ledger.ledger_path", lambda: ledger)

    def run(_action, _context):
        assert marker.get() == "account-A"
        CallMeasurement(model="requested-a", provider="provider-a").finish(status="failed")
        CallMeasurement(model="requested-b", provider="provider-b").finish(
            SimpleNamespace(
                model="reported-b",
                usage={"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
            )
        )
        return ReadingExtensionResult(type="card")

    client = _client(monkeypatch, _extension(run))

    @client.app.middleware("http")
    async def account_marker(request, call_next):
        token = marker.set("account-A")
        try:
            return await call_next(request)
        finally:
            marker.reset(token)

    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )
    assert response.status_code == 200, response.text
    receipt = response.json()["usage_receipt"]
    assert receipt["status"] == "completed" and receipt["total_calls"] == 2
    assert receipt["requested_model"] is None  # distinct actual requests, no invented winner
    assert [x["status"] for x in receipt["call_details"]] == ["failed", "completed"]
    assert receipt["call_details"][1]["reported_model"] == "reported-b"
    with closing(sqlite3.connect(ledger)) as conn:
        rows = conn.execute(
            "SELECT session_id, turn_id, usage_json FROM llm_calls ORDER BY started_at"
        ).fetchall()
    assert len(rows) == 2 and all(not session and not turn for session, turn, _ in rows)
    assert {json.loads(raw)["call_id"] for _, _, raw in rows} == {
        x["call_id"] for x in receipt["call_details"]
    }
    for _, _, raw in rows:
        record = json.loads(raw)
        assert record["operation_id"] == receipt["operation_id"]
        assert record["source_reference"] == {
            "material_id": material.material_id,
            "locator": 1,
            "revision": material.revision,
        }
        assert "Visible passage" not in raw
    assert marker.get() == "missing"


def test_m1_failed_provider_attempt_has_receipt_without_raw_error(material, monkeypatch, tmp_path):
    from deeptutor.services.llm.exceptions import LLMError
    from deeptutor.services.llm.metrics import CallMeasurement

    monkeypatch.setattr(
        "deeptutor.services.llm.usage_ledger.ledger_path", lambda: tmp_path / "usage.sqlite3"
    )

    async def run(*_args):
        CallMeasurement(model="failed-model", provider="provider").finish(status="failed")
        raise LLMError("secret-like test value: sk-FAKEONLY https://example.invalid/private")

    client = _client(monkeypatch, _extension(run))
    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1},
    )
    assert response.status_code == 503
    receipt = response.json()["detail"]["usage_receipt"]
    assert receipt["status"] == "failed" and receipt["total_calls"] == 1
    assert receipt["call_details"][0]["status"] == "failed"
    assert "sk-FAKEONLY" not in response.text and "example.invalid" not in response.text


def test_m1_timeout_keeps_interrupted_attempt_and_next_request_gets_new_operation(
    material, monkeypatch, tmp_path
):
    from deeptutor.services.llm.metrics import CallMeasurement

    monkeypatch.setattr(
        "deeptutor.services.llm.usage_ledger.ledger_path", lambda: tmp_path / "usage.sqlite3"
    )
    calls = 0

    async def run(*_args):
        nonlocal calls
        calls += 1
        meter = CallMeasurement(model="bounded-model", provider="provider")
        if calls == 1:
            try:
                await asyncio.sleep(10)
            finally:
                meter.finish(status="interrupted")
        meter.finish()
        return ReadingExtensionResult(type="card")

    monkeypatch.setattr(reading_extensions, "ACTION_TIMEOUT_S", 0.02)
    client = _client(monkeypatch, _extension(run))
    url = f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open"
    first = client.post(url, json={"locator": 1})
    second = client.post(url, json={"locator": 1})
    assert first.status_code == 503 and second.status_code == 200
    failed = first.json()["detail"]["usage_receipt"]
    passed = second.json()["usage_receipt"]
    assert failed["status"] == "failed" and failed["call_details"][0]["status"] == "interrupted"
    assert passed["status"] == "completed" and passed["total_calls"] == 1
    assert failed["operation_id"] != passed["operation_id"]


def test_m1_foreign_session_is_rejected_before_provider_call(material, monkeypatch):
    async def absent(_session_id):
        return None

    monkeypatch.setattr(
        "deeptutor.services.session.get_sqlite_session_store",
        lambda: SimpleNamespace(get_session=absent),
    )

    def run(*_args):
        raise AssertionError("Unauthorized session must not invoke extension")

    client = _client(monkeypatch, _extension(run))
    response = client.post(
        f"/api/reading/materials/{material.material_id}/extensions/sample/actions/open",
        json={"locator": 1, "session_id": "unavailable-session"},
    )
    assert response.status_code == 404
