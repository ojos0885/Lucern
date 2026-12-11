from __future__ import annotations

import json

import pytest

from deeptutor.services import browser_connection
from deeptutor.services.network_gateway import NetworkGateway
from deeptutor.services.network_gateway_store import GatewayError


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    settings_dir = tmp_path / "settings"
    settings_dir.mkdir(parents=True, exist_ok=True)
    gateway = NetworkGateway(settings_dir / "network-gateway")
    monkeypatch.setattr(browser_connection, "get_runtime_settings_dir", lambda: settings_dir)
    monkeypatch.setattr(browser_connection, "get_network_gateway", lambda: gateway)
    browser_connection.clear_browser_route_cache()
    yield gateway
    browser_connection.clear_browser_route_cache()


@pytest.mark.anyio
async def test_auto_mode_falls_back_to_direct_when_local_proxy_fails(isolated_env, monkeypatch):
    isolated_env.change(revision="0", mode="local_proxy", local_proxy_url="http://127.0.0.1:8181")
    monkeypatch.setattr(browser_connection, "_system_proxy_url", lambda: None)

    async def fake_ports(*_args, **_kwargs):
        return [7897]

    async def fake_probe(mode, proxy_url=None, **_kwargs):
        if mode == "direct":
            return True, 180, "ok"
        if proxy_url == "http://127.0.0.1:7897":
            return True, 260, "ok"
        return False, 4000, "timeout"

    monkeypatch.setattr(browser_connection, "detect_local_proxy_ports", fake_ports)
    monkeypatch.setattr(browser_connection, "probe_youtube_route", fake_probe)

    resolved = await browser_connection.resolve_browser_connection(refresh=True)
    assert resolved["mode"] == "direct"
    assert resolved["active_route"] == "direct"
    assert resolved["fallback_active"] is True

    diag = await browser_connection.diagnose_browser_connection(refresh=False)
    assert diag.overall == "degraded"
    assert diag.fallback_active is True
    assert diag.active_route == "direct"
    assert diag.local_proxy_ports == [7897]
    # Ensure no secret or proxy_url leaks in diagnostics
    serialized = json.dumps(diag.model_dump())
    assert "deeptutor:" not in serialized


@pytest.mark.anyio
async def test_auto_mode_adopts_local_proxy_when_direct_fails(isolated_env, monkeypatch):
    monkeypatch.setattr(browser_connection, "_system_proxy_url", lambda: None)

    async def fake_ports(*_args, **_kwargs):
        return [7897]

    async def fake_probe(mode, proxy_url=None, **_kwargs):
        if proxy_url == "http://127.0.0.1:7897":
            return True, 210, "ok"
        return False, 3500, "timeout"

    monkeypatch.setattr(browser_connection, "detect_local_proxy_ports", fake_ports)
    monkeypatch.setattr(browser_connection, "probe_youtube_route", fake_probe)

    repaired = await browser_connection.repair_browser_connection()
    assert repaired.repaired is True
    assert "adopted_local_proxy" in repaired.actions_taken
    assert repaired.diagnostics.active_route == "local_proxy"
    assert repaired.diagnostics.active_port == 7897


@pytest.mark.anyio
async def test_pinned_local_proxy_strategy_persists_and_resolves(isolated_env, monkeypatch):
    async def fake_ports(*_args, **_kwargs):
        return [7890]

    async def fake_probe(mode, proxy_url=None, **_kwargs):
        return (proxy_url == "http://127.0.0.1:7890"), 120, "ok"

    monkeypatch.setattr(browser_connection, "detect_local_proxy_ports", fake_ports)
    monkeypatch.setattr(browser_connection, "probe_youtube_route", fake_probe)

    repaired = await browser_connection.repair_browser_connection(strategy="local_proxy", local_port=7890)
    assert repaired.repaired is True
    assert repaired.diagnostics.overall == "healthy"
    assert repaired.diagnostics.strategy == "local_proxy"

    resolved = await browser_connection.resolve_browser_connection(refresh=False)
    assert resolved["mode"] == "proxy"
    assert resolved["proxy_url"] == "http://127.0.0.1:7890"


@pytest.mark.anyio
async def test_pinned_app_gateway_requires_replacing_a_retired_managed_route(isolated_env):
    isolated_env.store.root.mkdir()
    (isolated_env.store.root / "gateway.json").write_text('{"mode":"managed"}', "utf-8")
    browser_connection.save_browser_preferences("app_gateway")
    with pytest.raises(GatewayError, match="invalid_local_proxy_url"):
        await browser_connection.resolve_browser_connection(refresh=True)


@pytest.mark.anyio
async def test_auto_mode_recovers_from_retired_managed_gateway_via_direct_tunnel(
    isolated_env, monkeypatch
):
    isolated_env.store.root.mkdir()
    (isolated_env.store.root / "gateway.json").write_text('{"mode":"managed"}', "utf-8")
    monkeypatch.setattr(browser_connection, "_system_proxy_url", lambda: None)

    async def fake_probe(mode, proxy_url=None, **_kwargs):
        if mode == "direct":
            return True, 140, "ok"
        return False, 2000, "timeout"

    monkeypatch.setattr(browser_connection, "probe_youtube_route", fake_probe)

    resolved = await browser_connection.resolve_browser_connection(
        refresh=True, target_url="https://youtu.be/Nx0IRBaXbz4?t=828"
    )
    assert resolved["mode"] == "direct"
    assert resolved["active_route"] == "direct"
    assert resolved["fallback_active"] is True

    repaired = await browser_connection.repair_browser_connection(
        target_url="https://youtu.be/Nx0IRBaXbz4?t=828"
    )
    assert repaired.repaired is True
    assert repaired.diagnostics.overall == "degraded"
    assert repaired.diagnostics.error_code is None
    assert "switched_to_direct_tunnel" in repaired.actions_taken
