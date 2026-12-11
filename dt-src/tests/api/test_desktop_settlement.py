from types import SimpleNamespace

import pytest
from starlette.requests import Request

from deeptutor.api.main import desktop_home_ready, desktop_settlement
from deeptutor.app.container import RuntimeRegistry


@pytest.mark.asyncio
async def test_desktop_can_observe_only_its_own_post_answer_work(monkeypatch):
    registry = RuntimeRegistry(None, "desktop")
    execution = SimpleNamespace(settling_usage=False)
    registry._runtimes["account"] = SimpleNamespace(_executions={"turn": execution})
    app = SimpleNamespace(state=SimpleNamespace(application_container=SimpleNamespace(runtime_registry=registry)))

    def request(instance):
        return Request({
            "type": "http", "app": app, "client": ("127.0.0.1", 12345),
            "headers": [(b"x-deeptutor-instance", instance)],
        })

    monkeypatch.setenv("DEEPTUTOR_DESKTOP_INSTANCE", "current")
    assert (await desktop_settlement(request(b"previous"))).status_code == 404
    assert (await desktop_settlement(request(b"current"))).status_code == 204
    execution.settling_usage = True
    assert (await desktop_settlement(request(b"current"))).status_code == 202
    registry._runtimes["account"]._executions.clear()
    assert (await desktop_settlement(request(b"current"))).status_code == 204

@pytest.mark.asyncio
async def test_only_own_window_can_start_pending_retrieval_once(monkeypatch):
    from deeptutor.api import warmup

    starts = []
    monkeypatch.setattr(warmup, "start_background", lambda: starts.append(True))
    monkeypatch.setenv("DEEPTUTOR_DESKTOP_INSTANCE", "current")
    app = SimpleNamespace(state=SimpleNamespace(desktop_warmup_pending=True))

    def request(instance):
        return Request({"type": "http", "app": app, "client": ("127.0.0.1", 12345),
                        "headers": [(b"x-deeptutor-instance", instance)]})

    assert (await desktop_home_ready(request(b"previous"))).status_code == 404
    assert starts == []
    assert (await desktop_home_ready(request(b"current"))).status_code == 204
    assert (await desktop_home_ready(request(b"current"))).status_code == 204
    assert starts == [True]
