"""The onboarding views and pull stream reflect the local engine's observed state."""

import asyncio
import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from deeptutor.api.routers.settings_domains import common, diagnostics
from deeptutor.services import local_runtime_probe as runtime
from deeptutor.services import ollama_pull
from deeptutor.services.config.model_catalog import ModelCatalogService


def test_apple_unified_memory_and_volume_capacity(monkeypatch):
    monkeypatch.setattr(
        runtime,
        "get_hardware_report",
        lambda root: {
            "system": {"os": "Darwin", "architecture": "arm64"},
            "memory": {"installed_bytes": 24 * runtime.GIB, "total_bytes": 24 * runtime.GIB},
            "gpus": [],
        },
    )
    monkeypatch.setattr(runtime, "model_disk_available", lambda: 3 * runtime.GIB)
    recommendation = runtime.LocalModelAdvisor().first_run()["hardware"]
    assert recommendation["gpu_vram_gb"] == 16.8
    assert recommendation["memory_basis"] == "apple_unified_70pct"
    assert not recommendation["has_discrete_gpu"]
    assert not recommendation["disk_sufficient"]


@pytest.mark.parametrize(
    "reachable,installed,models,state",
    [
        (False, False, [], "not_installed"),
        (False, True, [], "installed_stopped"),
        (True, True, [{"slots": ["embedding"]}], "running_empty"),
        (True, False, [{"slots": ["chat"]}], "running_ready"),
    ],
)
def test_runtime_states(monkeypatch, reachable, installed, models, state):
    monkeypatch.setattr(runtime.shutil, "which", lambda name: name if installed else None)
    assert runtime.LocalModelAdvisor.state({"reachable": reachable, "models": models}) == state


def install_transport(monkeypatch, handler):
    original = httpx.AsyncClient

    def client(**kwargs):
        assert kwargs["trust_env"] is False
        return original(**kwargs, transport=httpx.MockTransport(handler))

    isolated = SimpleNamespace(AsyncClient=client)
    monkeypatch.setattr(
        ollama_pull, "httpx", SimpleNamespace(AsyncClient=client, Timeout=httpx.Timeout)
    )
    monkeypatch.setattr(runtime, "httpx", isolated)


def test_embedding_only_ollama_and_available_lmstudio(monkeypatch):
    def handler(request):
        data = {
            "/api/tags": {"models": [{"name": "study-index"}]},
            "/api/ps": {"models": []},
            "/api/show": {"capabilities": ["embedding"]},
            "/v1/models": {
                "data": [{"id": "vector", "type": "embedding"}, {"id": "tutor", "type": "llm"}]
            },
        }
        return httpx.Response(200, json=data[request.url.path])

    install_transport(monkeypatch, handler)
    monkeypatch.setattr(runtime, "recommend_local_model_for_hardware", lambda: {})
    report = asyncio.run(runtime.probe_local_runtimes(ollama_url="http://localhost:11434/v1"))
    assert report["runtime_state"] == "running_empty"
    assert report["recommended"]["runtime"] == "lmstudio"
    assert report["recommended"]["chat_model"] == "tutor"
    assert not report["recommended"]["verified_16k"]
    view = runtime.LocalModelAdvisor().first_run(probe=True)
    assert view["ready_model"] == "tutor"
    assert view["runtimes"][0]["models"] == ["study-index"]


def admin_app():
    app = FastAPI()
    app.include_router(diagnostics.router, prefix="/api/settings")
    app.dependency_overrides[diagnostics.require_admin] = lambda: None
    return app


@pytest.mark.parametrize(
    "slots,loaded,activate,verified",
    [
        (["completion"], 16384, True, True),
        (["completion"], 4096, True, False),
        (["embedding"], 0, False, False),
    ],
)
def test_pull_post_stream_checks_chat_and_loaded_context(
    tmp_path, monkeypatch, slots, loaded, activate, verified
):
    calls = []
    catalog = ModelCatalogService(tmp_path / "models.json")
    monkeypatch.setattr(common, "get_model_catalog_service", lambda: catalog)
    monkeypatch.setattr(ollama_pull, "model_disk_available", lambda: 20 * runtime.GIB)
    monkeypatch.setattr(
        "deeptutor.services.settings.beta_telemetry.record_beta_event", lambda event: None
    )

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/api/pull":
            return httpx.Response(
                200,
                content=b'{"status":"downloading","completed":3,"total":4}\n{"status":"success"}\n',
            )
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": slots})
        if request.url.path == "/api/chat":
            assert json.loads(request.content)["options"]["num_ctx"] == 16384
            return httpx.Response(200, json={"done": True, "message": {"content": "OK"}})
        assert request.url.path == "/api/ps"
        return httpx.Response(
            200, json={"models": [{"name": "tutor:latest", "context_length": loaded}]}
        )

    install_transport(monkeypatch, handler)
    with TestClient(admin_app(), client=("127.0.0.1", 48291)) as client:
        response = client.post("/api/settings/local-runtimes/pull", json={"model": "tutor"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    records = [
        (event[7:], json.loads(data[6:]))
        for event, data in (part.splitlines() for part in response.text.strip().split("\n\n"))
    ]
    assert [kind for kind, _ in records] == ["progress", "progress", "verifying", "done"]
    assert records[0][1]["completed"] == 3
    result = records[-1][1]
    assert (result["activated"], result["verified_16k"]) == (activate, verified)
    assert ("/api/chat" in calls) == activate
    assert (
        catalog.load()["services"]["llm"]["active_profile_id"] == "wizard-local-ollama"
    ) == activate


def test_disk_reserve_covers_staging_and_two_gib(monkeypatch):
    name = "qwen2.5:7b"
    minimum = 2 * runtime.MODEL_FOOTPRINTS[name] + 2 * runtime.GIB
    monkeypatch.setattr(ollama_pull, "model_disk_available", lambda: minimum - 1)
    with pytest.raises(ValueError, match="disk"):
        ollama_pull.pull_target(name, "http://127.0.0.1:11434")
    monkeypatch.setattr(ollama_pull, "model_disk_available", lambda: minimum)
    assert ollama_pull.pull_target(name, "http://127.0.0.1:11434")[1] == name


def test_pull_checks_disk_and_local_administrator(monkeypatch):
    monkeypatch.setattr(ollama_pull, "model_disk_available", lambda: runtime.GIB)
    with TestClient(admin_app(), client=("127.0.0.1", 48291)) as client:
        assert (
            client.post(
                "/api/settings/local-runtimes/pull", json={"model": "qwen2.5:7b"}
            ).status_code
            == 422
        )
    with TestClient(admin_app(), client=("192.0.2.5", 48291)) as client:
        assert (
            client.post("/api/settings/local-runtimes/pull", json={"model": "tutor"}).status_code
            == 403
        )


@pytest.mark.asyncio
async def test_local_pull_disconnect_closes_transfer_without_binding(monkeypatch):
    closed = []

    async def transfer(origin, model):
        try:
            yield "progress", {"model": model, "status": "starting"}
            pytest.fail("Disconnected request kept consuming the transfer.")
        finally:
            closed.append(True)

    async def disconnected():
        return True

    monkeypatch.setattr(ollama_pull, "pull_and_verify", transfer)
    monkeypatch.setattr(ollama_pull, "model_disk_available", lambda: 10 * runtime.GIB)
    req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"), headers={}, is_disconnected=disconnected
    )
    response = await diagnostics.pull_local_model(
        diagnostics.LocalModelPullPayload(model="tutor"), req
    )
    assert [event async for event in response.body_iterator] == []
    assert closed == [True]
