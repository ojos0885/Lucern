"""Browser probes must prove reachability without changing a pinned route."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from deeptutor.services import browser_connection as browser
from deeptutor.services.network_gateway import NetworkGateway
from deeptutor.services.network_gateway_store import GatewayError


@pytest.fixture
def gateway(tmp_path, monkeypatch):
    settings = tmp_path / "settings"
    value = NetworkGateway(settings / "network-gateway")
    monkeypatch.setattr(browser, "get_runtime_settings_dir", lambda: settings)
    monkeypatch.setattr(browser, "get_network_gateway", lambda: value)
    monkeypatch.setattr(browser, "_system_proxy_url", lambda: None)
    browser.clear_browser_route_cache()
    yield value
    browser.clear_browser_route_cache()


@pytest.mark.anyio
@pytest.mark.parametrize("kind, expected", [
    ("youtube", True), ("proxy_page", False), ("login_redirect", False),
    ("json", False), ("challenge", False), ("http_error", False),
])
async def test_probe_checks_destination_and_youtube_document(monkeypatch, kind, expected):
    def respond(request):
        if kind == "login_redirect" and request.url.host == "www.youtube.com":
            return httpx.Response(302, headers={"location": "https://accounts.google.com/login"})
        body = '<html><head><title>YouTube</title></head><body><ytd-app></ytd-app></body></html>'
        if kind in {"proxy_page", "login_redirect"}:
            body = '<html><title>Login to your network</title><form>Sign in</form></html>'
        if kind == "challenge":
            body = '<html><title>YouTube</title><div class="g-recaptcha">Verify you are human</div></html>'
        return httpx.Response(
            503 if kind == "http_error" else 200,
            headers={"content-type": "application/json" if kind == "json" else "text/html; charset=utf-8"},
            text=body,
        )
    original = httpx.AsyncClient
    monkeypatch.setattr(browser.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(respond), **kw))
    ok, _latency, code = await browser.probe_youtube_route("direct")
    assert ok is expected
    assert (code == "ok") is expected


@pytest.mark.anyio
async def test_probe_has_total_deadline_for_a_stalled_body(monkeypatch):
    class StalledBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"<html>"
            await asyncio.sleep(10)
    original = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=StalledBody(), headers={"content-type": "text/html"}))
    monkeypatch.setattr(browser.httpx, "AsyncClient", lambda **kw: original(transport=transport, **kw))
    ok, _latency, code = await asyncio.wait_for(browser.probe_youtube_route("direct", timeout_seconds=0.03), timeout=0.5)
    assert not ok and code == "timeout"


@pytest.mark.anyio
async def test_pinned_local_proxy_never_falls_back_to_direct(gateway, monkeypatch):
    browser.save_browser_preferences("local_proxy", 7897)
    probe = AsyncMock(return_value=(True, 1, "ok"))
    monkeypatch.setattr(browser, "detect_local_proxy_ports", AsyncMock(return_value=[]))
    monkeypatch.setattr(browser, "probe_youtube_route", probe)
    with pytest.raises(GatewayError, match="local_proxy_unavailable"):
        await browser.resolve_browser_connection(refresh=True)
    probe.assert_not_called()


@pytest.mark.anyio
async def test_repair_without_new_strategy_preserves_pinned_preferences(gateway, monkeypatch):
    browser.save_browser_preferences("local_proxy", 7897)
    before = browser._prefs_path().read_bytes()
    diag = browser.BrowserDiagnosticsResponse(
        overall="healthy", strategy="local_proxy", active_route="local_proxy", active_port=7897,
        gateway_mode="inherit",
    )
    monkeypatch.setattr(browser, "diagnose_browser_connection", AsyncMock(return_value=diag))
    result = await browser.repair_browser_connection()
    assert result.repaired
    assert browser.load_browser_preferences()["strategy"] == "local_proxy"
    assert browser.load_browser_preferences()["local_port"] == 7897
    assert browser._prefs_path().read_bytes() == before


@pytest.mark.anyio
async def test_system_proxy_cache_follows_current_os_route(gateway, monkeypatch):
    browser.save_browser_preferences("system")
    monkeypatch.setattr(browser, "_system_proxy_url", lambda: "http://127.0.0.1:7890")
    first = await browser.resolve_browser_connection()
    monkeypatch.setattr(browser, "_system_proxy_url", lambda: "http://127.0.0.1:7897")
    second = await browser.resolve_browser_connection()
    assert first["proxy_url"] != second["proxy_url"]
    assert second["proxy_url"] == "http://127.0.0.1:7897"


def test_route_cache_separates_gateway_roots_and_settings(gateway, tmp_path):
    other = NetworkGateway(tmp_path / "other")
    prefs = {"strategy": "app_gateway", "local_port": None}
    first = browser._cache_key(gateway, prefs)
    assert first != browser._cache_key(other, prefs)
    gateway.change(revision="0", mode="direct")
    assert first != browser._cache_key(gateway, prefs)


def test_browser_repair_refuses_non_admin_before_mutation(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from deeptutor.api.routers import reading
    from deeptutor.multi_user import context

    monkeypatch.setattr(context, "get_current_user", lambda: SimpleNamespace(is_admin=False))
    monkeypatch.setattr(reading, "assert_learning_material", lambda *args, **kwargs: None)
    mutate = AsyncMock()
    monkeypatch.setattr(browser, "repair_browser_connection", mutate)
    app = FastAPI()
    app.include_router(reading.router, prefix="/api/reading")
    with TestClient(app) as client:
        assert client.post("/api/reading/browser-repair", json={"strategy": "direct"}).status_code == 403
    mutate.assert_not_called()


@pytest.mark.parametrize("route", ["browser-connection", "browser-diagnostics", "browser-repair"])
def test_browser_permissions_return_forbidden_instead_of_server_error(monkeypatch, route):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from deeptutor.api.routers import reading

    def denied(*args, **kwargs):
        raise PermissionError("Reading uploads are disabled")
    monkeypatch.setattr(reading, "assert_learning_material", denied)
    app = FastAPI()
    app.include_router(reading.router, prefix="/api/reading")
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(f"/api/reading/{route}", json={}) if route == "browser-repair" else client.get(f"/api/reading/{route}")
    assert response.status_code == 403


@pytest.fixture
def anyio_backend():
    return "asyncio"
