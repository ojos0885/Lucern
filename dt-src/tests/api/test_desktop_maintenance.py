"""Exercise desktop maintenance through the installed HTTP middleware stack."""

import logging
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

_EVENTS = ("host-metrics", "power-event", "memory-pressure")
_INSTANCE = "test-desktop"


@pytest.fixture
def desktop_app(isolated_vault_paths, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_DESKTOP_INSTANCE", _INSTANCE)
    from deeptutor.api.main import app

    return app


async def _post(app, operation, payload, *, instance=_INSTANCE):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://127.0.0.1",
        trust_env=False,
    ) as client:
        return await client.post(
            f"/internal/maintenance/{operation}",
            headers={"X-DeepTutor-Instance": instance},
            json=payload,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "operation", [*_EVENTS, "authorize", "quiesce", "health-summary", "vault-unlock"]
)
@pytest.mark.parametrize("partial", [False, True], ids=["before-body", "partial-body"])
async def test_maintenance_disconnect_is_quiet(
    desktop_app, monkeypatch, caplog, operation, partial
):
    from deeptutor.api import main
    from deeptutor.runtime import power_lifecycle, resource_guard

    # health-summary only reads its optional body after the service is ready.
    monkeypatch.setattr(main, "health_ready", AsyncMock(return_value={"status": "ready"}))
    power_event = AsyncMock()
    guard = Mock()
    access_log = Mock()
    monkeypatch.setattr(main._access_logger, "info", access_log)
    monkeypatch.setattr(power_lifecycle, "handle_power_event", power_event)
    monkeypatch.setattr(resource_guard, "get_resource_guard", guard)

    async def interrupted(scope, receive, send):
        async def read():
            nonlocal partial
            if partial:
                partial = False
                return {"type": "http.request", "body": b'{"level":', "more_body": True}
            return {"type": "http.disconnect"}

        await desktop_app(scope, read, send)

    with caplog.at_level(logging.ERROR):
        response = await _post(interrupted, operation, {"level": "CRITICAL"})
    assert response.status_code == 499
    assert not response.content
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]
    access_log.assert_not_called()
    power_event.assert_not_called()
    guard.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", _EVENTS)
async def test_maintenance_checks_owner_before_body(desktop_app, operation):
    async def unowned(scope, receive, send):
        async def read():
            pytest.fail("The body was read before the instance was authenticated")

        await desktop_app(scope, read, send)

    assert (await _post(unowned, operation, {}, instance="other-desktop")).status_code == 404


@pytest.mark.asyncio
async def test_desktop_events_preserve_success_and_validation(desktop_app, monkeypatch):
    from deeptutor.runtime import power_lifecycle, resource_guard

    guard = resource_guard.ResourceGuard()
    monkeypatch.setattr(resource_guard, "_GUARD", guard)
    monkeypatch.setattr(guard, "_apply_transition_actions", Mock())
    monkeypatch.setattr(power_lifecycle, "_TRAY_BACKGROUND", True)
    monkeypatch.setattr(power_lifecycle, "_notify_llama_supervisor", AsyncMock(return_value=None))

    metrics = await _post(desktop_app, "host-metrics", {"total_private_bytes": 4096})
    assert metrics.status_code == 200 and metrics.json()["tree_private_bytes"] == 4096
    event = await _post(desktop_app, "power-event", {"state": "foreground"})
    assert event.status_code == 200 and event.json()["state"] == "foreground"
    assert not power_lifecycle._TRAY_BACKGROUND
    pressure = await _post(desktop_app, "memory-pressure", {"level": "pressure"})
    assert pressure.status_code == 200 and pressure.json() == {"level": "PRESSURE"}

    assert (await _post(desktop_app, "power-event", {"state": "unknown"})).status_code == 422
    assert (await _post(desktop_app, "memory-pressure", {"level": "invalid"})).status_code == 422
    assert guard.level == "PRESSURE"


@pytest.mark.asyncio
async def test_maintenance_does_not_hide_handler_failures(desktop_app, monkeypatch):
    from deeptutor.runtime import resource_guard

    monkeypatch.setattr(resource_guard, "get_resource_guard", Mock(side_effect=RuntimeError("bug")))
    response = await _post(desktop_app, "host-metrics", {"total_private_bytes": 1024})
    assert response.status_code == 500
    assert response.json()["trace_id"]
