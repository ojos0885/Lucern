from types import SimpleNamespace

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import settings
from deeptutor.api.routers.settings_domains import common as settings_common
from deeptutor.services import network_gateway


@pytest.fixture
def client(tmp_path, monkeypatch):
    gateway = network_gateway.NetworkGateway(tmp_path / "settings")
    monkeypatch.setattr(network_gateway, "get_network_gateway", lambda: gateway)
    monkeypatch.setattr(settings_common, "_require_settings_admin", lambda: None)
    monkeypatch.setattr(
        settings_common,
        "get_model_catalog_service",
        lambda: SimpleNamespace(load=lambda: {"services": {"llm": {}}}),
    )
    app = FastAPI()
    app.include_router(settings.router, prefix='/api/settings')
    yield TestClient(app), gateway


def test_first_visit_does_not_install_and_skip_is_persistent(client):
    http, gateway = client
    status = http.get('/api/settings/network/gateway').json()
    assert status['needs_setup'] is True and not gateway.store.path.exists()
    response = http.put('/api/settings/network/gateway', json={'revision': status['revision'], 'mode': 'inherit', 'onboarding': 'skipped'})
    assert response.status_code == 200
    assert http.get('/api/settings/network/gateway').json()['needs_setup'] is False


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "", None),
        ("PUT", "", {"revision": "0", "mode": "direct"}),
    ],
)
def test_settings_admin_required_before_any_operation(client, monkeypatch, method, path, body):
    http, gateway = client
    def deny():
        raise HTTPException(403, 'admin_required')
    monkeypatch.setattr(settings_common, "_require_settings_admin", deny)
    response = http.request(method, '/api/settings/network/gateway' + path, json=body)
    assert response.status_code == 403 and not gateway.store.path.exists()


def test_stale_change_does_not_overwrite_current_route(client):
    http, gateway = client
    gateway.change(revision='0', mode='direct')
    response = http.put('/api/settings/network/gateway', json={'revision': '0', 'mode': 'inherit'})
    assert response.status_code == 409 and gateway.config()['mode'] == 'direct'


@pytest.mark.parametrize(
    "suffix",
    ["component", "component/offline", "component/cancel", "profile", "profile/refresh", "test"],
)
def test_retired_network_management_has_no_route(client, suffix):
    http, _gateway = client
    assert http.post(f"/api/settings/network/gateway/{suffix}").status_code == 404
