"""The application route follows the saved device preference."""

import json
import os

import pytest

from deeptutor.services.network_gateway import NetworkGateway, application_http_options
from deeptutor.services.network_gateway_store import GatewayError


@pytest.fixture
def gateway(tmp_path):
    return NetworkGateway(tmp_path / "settings")


def test_ddgs_direct_clears_environment_proxy_on_each_owned_engine(monkeypatch):
    from deeptutor.services.search.providers.duckduckgo import _search_client

    monkeypatch.setenv("DDGS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    direct = _search_client(None, 2, direct=True)
    inherited = _search_client(None, 2)
    engines = direct._get_engines("text", "duckduckgo")
    assert engines and all(e.http_client.client.proxy is None for e in engines)
    assert direct._proxy is None and inherited._proxy == "http://127.0.0.1:9"
    assert os.environ["ALL_PROXY"] == "http://127.0.0.1:9"


def test_stale_save_does_not_overwrite(gateway):
    first = gateway.change(revision="0", mode="inherit")
    before = gateway.store.path.read_bytes()
    with pytest.raises(GatewayError, match="settings_changed"):
        gateway.change(revision="0", mode="direct")
    assert gateway.store.path.read_bytes() == before
    assert gateway.config()["revision"] == first["revision"]


def test_skipping_survives_reload_without_download(gateway):
    gateway.change(revision="0", mode="direct", onboarding="skipped")
    another = NetworkGateway(gateway.store.root)
    assert another.config()["onboarding"] == "skipped"
    assert another.route() == {"mode": "direct"}


def test_explicit_model_routes_and_local_models_do_not_use_managed_default(monkeypatch, gateway):
    from deeptutor.services import network_gateway
    from deeptutor.services.model_network import model_route

    gateway.store.root.mkdir()
    old = gateway.store.root / "gateway.json"
    old.write_text(
        json.dumps({"mode": "managed", "revision": "legacy", "protected": "archived"}), "utf-8"
    )
    original = old.read_bytes()
    monkeypatch.setattr(network_gateway, "get_network_gateway", lambda: gateway)
    assert model_route("http://127.0.0.1:8000") == {"mode": "direct"}
    assert model_route("https://provider.example", {"mode": "direct"}) == {"mode": "direct"}
    with pytest.raises(GatewayError):
        model_route("https://provider.example")
    assert application_http_options("http://localhost:3000") == {"trust_env": False}
    assert "archived" not in json.dumps(gateway.status())
    gateway.change(
        revision="legacy", mode="smart_domestic_direct", local_proxy_url="http://127.0.0.1:7890"
    )
    assert old.read_bytes() == original
    assert model_route("https://api.deepseek.com") == {"mode": "direct"}
    assert model_route("https://provider.example") == {
        "mode": "proxy",
        "proxy_url": "http://127.0.0.1:7890",
    }


def test_direct_requests_disable_environment_proxy(monkeypatch, gateway):
    from deeptutor.services import network_gateway
    from deeptutor.services.search.base import BaseSearchProvider

    class Provider(BaseSearchProvider):
        requires_api_key = False
        def search(self, query, **kwargs):
            return None

    monkeypatch.setattr(network_gateway, "get_network_gateway", lambda: gateway)
    gateway.change(revision="0", mode="direct")
    provider = Provider(api_key="test")
    assert provider.network_options("https://example.com") == {"proxies": {"http": "", "https": ""}}
    assert application_http_options("https://example.com") == {"trust_env": False, "proxy": None}
