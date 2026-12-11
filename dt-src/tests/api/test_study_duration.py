from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import study_duration as api
from deeptutor.services.settings import provider_funds_store as store
from deeptutor.services.settings import study_duration as service
from deeptutor.services.settings import study_duration_policy as policy

REV='e'*64
PLAN={'profile_id':'profile','model_id':'model','capability':'immersive_reading','material_id':'','currency':'CNY','funding_source':'manual_snapshot','tasks_per_hour_min':'2','tasks_per_hour_max':'4'}
@pytest.fixture
def env(tmp_path, monkeypatch):
    path = tmp_path / "duration-policy.json"
    actor = SimpleNamespace(is_admin=True, id="test-account")
    monkeypatch.setattr(policy, "policy_path", lambda: path)
    monkeypatch.setattr(policy, "route_revision", lambda: REV)
    monkeypatch.setattr(service, "selected_context", lambda *a: None)
    monkeypatch.setattr(api, "get_current_user", lambda: actor)
    monkeypatch.setattr(
        service, "get_model_catalog_service", lambda: SimpleNamespace(load=lambda: {})
    )
    monkeypatch.setattr(service, "route_revision", lambda *args: REV)
    monkeypatch.setattr(service, "read_billing_policy", lambda: {"version": 0})
    app = FastAPI()
    app.include_router(api.router, prefix="/duration")
    with TestClient(app) as client:
        yield client, actor, path


def test_read_only_no_store_admin_and_missing_evidence(env):
    client, actor, path = env
    response = client.get("/duration")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json()["estimate"] is None and response.json()["account_id"] == "test-account"
    assert set(response.json()["reasons"]) == {"model_unavailable", "samples_insufficient"}
    assert not path.exists()
    actor.is_admin = False
    assert client.get("/duration").status_code == 403


def test_save_retry_conflict_clear_and_secret_rejection(env):
    client,actor,path=env
    payload={'expected_version':0,'request_id':'save-request','expected_context_revision':REV,'plan':PLAN}
    response=client.put('/duration/plan',json=payload)
    assert response.status_code==200 and response.json()==client.put('/duration/plan',json=payload).json()
    assert client.put('/duration/plan',json={**payload,'request_id':'other-request'}).status_code==409
    assert client.put('/duration/plan',json={**payload,'api_key':'forbidden'}).status_code==422
    assert client.put('/duration/plan',json={**payload,'plan':{**PLAN,'tasks_per_hour_min':'0'},'expected_version':1,'request_id':'bad-request'}).status_code==400
    assert client.put('/duration/plan',json={**payload,'plan':None,'expected_version':1,'request_id':'clear-request'}).json()['plan'] is None

def test_forecast_read_failure_is_503_not_zero(env,monkeypatch):
    client,_,_=env
    async def unavailable():raise store.FundsUnavailable('private-path-must-not-leak')
    monkeypatch.setattr(service,'forecast',unavailable)
    response=client.get('/duration')
    assert response.status_code==503 and 'private-path' not in response.text
