from fastapi import FastAPI
from fastapi.testclient import TestClient
from types import SimpleNamespace
import pytest
from deeptutor.api.routers import billing
from deeptutor.services.settings import billing_policy,billing_report

@pytest.fixture
def env(tmp_path,monkeypatch):
    path=tmp_path/'billing-policy.json'
    monkeypatch.setattr(billing_policy,'policy_path',lambda:path)
    monkeypatch.setattr(billing_report,'ledger_path',lambda:tmp_path/'usage.sqlite3')
    actor=SimpleNamespace(is_admin=True)
    monkeypatch.setattr(billing,'get_current_user',lambda:actor)
    app=FastAPI();app.include_router(billing.router,prefix='/billing')
    with TestClient(app) as client:yield client,actor,path

def test_read_only_empty_report_auth_and_invalid_period(env):
    client,actor,path=env
    response=client.get('/billing',params={'month':'2026-11'})
    assert response.status_code==200 and response.json()['summary']['total_calls']==0
    assert response.headers['cache-control']=='no-store' and not path.exists()
    assert client.get('/billing',params={'month':'2026-13'}).status_code==400
    actor.is_admin=False
    assert client.get('/billing/policy').status_code==403

def test_budget_save_confirmation_retry_and_corruption(env):
    client,actor,path=env
    payload={'expected_version':0,'request_id':'budget-one','record':{'amount':'50','currency':'CNY','threshold_percent':80,'timezone':'UTC'}}
    first=client.put('/billing/budget',json=payload)
    assert first.status_code==200 and first.json()==client.put('/billing/budget',json=payload).json()
    assert client.get('/billing/budget-status').json()['status']=='below_threshold_estimate'
    assert client.put('/billing/budget',json={**payload,'request_id':'budget-two'}).status_code==409
    assert client.put('/billing/budget',json={**payload,'api_key':'not-allowed'}).status_code==422
    path.write_text('{broken')
    assert client.get('/billing/policy').status_code==503 and path.read_text()=='{broken'
