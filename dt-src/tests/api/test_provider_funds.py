from copy import deepcopy
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import provider_funds as api
from deeptutor.services.settings import provider_funds as service
from deeptutor.services.settings import provider_funds_usage as usage


@pytest.fixture
def env(tmp_path, monkeypatch):
    source={"id":"profile-one","binding":"deepseek","base_url":"https://api.deepseek.com/v1","api_key":"never-expose-this-key","models":[]}
    monkeypatch.setattr(service,"get_model_catalog_service",lambda:SimpleNamespace(load=lambda:{"services":{"llm":{"profiles":[deepcopy(source)]}}}))
    monkeypatch.setattr(service,"store_path",lambda:tmp_path/'funds.json')
    monkeypatch.setattr(usage,"ledger_path",lambda:tmp_path/'usage.sqlite3')
    actor=SimpleNamespace(is_admin=True)
    monkeypatch.setattr(api,"get_current_user",lambda:actor)
    app=FastAPI();app.include_router(api.router,prefix='/api/settings/provider-funds')
    return TestClient(app),actor,tmp_path


def test_private_funds_require_admin_even_for_reading(env):
    client,actor,path=env;actor.is_admin=False
    response=client.get('/api/settings/provider-funds',params={'service':'llm','profile_id':'profile-one'})
    assert response.status_code==403 and not (path/'funds.json').exists()


def test_read_no_store_and_no_secret(env):
    client,_,path=env
    response=client.get('/api/settings/provider-funds',params={'service':'llm','profile_id':'profile-one'})
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    assert response.json()['official'] is None and 'never-expose' not in response.text
    assert not (path/'funds.json').exists()


@pytest.mark.parametrize('params',[{}, {'service':'bad','profile_id':'one'}, {'connection_id':'one','service':'llm','profile_id':'one'}, {'service':'llm','profile_id':'../secret'}])
def test_reference_must_match_one_saved_identity(env,params):
    client,*_=env
    assert client.get('/api/settings/provider-funds',params=params).status_code==400


def test_save_confirm_reload_clear_and_conflict(env):
    client,_,_=env
    root='/api/settings/provider-funds';params={'service':'llm','profile_id':'profile-one'}
    state=client.get(root,params=params).json()
    import time
    stamp=time.time()
    payload={'ref':params,'connection_revision':state['connection_revision'],'expected_version':0,'kind':'snapshot','record':{'amount':'0.00','currency':'CNY','observed_at':stamp-1,'expires_at':stamp+86400},'request_id':'request-first'}
    first=client.put(root+'/manual',json=payload);assert first.status_code==200
    assert first.json()['snapshot']['amount']=='0.00'
    replay=client.put(root+'/manual',json=payload)
    assert replay.status_code==200 and replay.json()['version']==first.json()['version']
    conflict=client.put(root+'/manual',json={**payload,'request_id':'request-stale','record':{**payload['record'],'amount':'99'}})
    assert conflict.status_code==409
    assert client.get(root,params=params).json()['snapshot']['amount']=='0.00'
    clear=client.put(root+'/manual',json={**payload,'expected_version':1,'record':None,'request_id':'request-clear'})
    assert clear.status_code==200 and clear.json()['snapshot'] is None


@pytest.mark.parametrize('bad', ['-1', 'NaN', 'Infinity', '1000000000001'])
def test_invalid_amounts_never_persist(env,bad):
    client,_,path=env;root='/api/settings/provider-funds';ref={'service':'llm','profile_id':'profile-one'}
    state=client.get(root,params=ref).json()
    payload={'ref':ref,'connection_revision':state['connection_revision'],'expected_version':0,'kind':'budget','request_id':'request-invalid','record':{'amount':bad,'currency':'CNY','observed_at':1793920000,'expires_at':1794920000}}
    assert client.put(root+'/manual',json=payload).status_code in (400,422)
    assert not (path/'funds.json').exists()


def test_api_rejects_payload_credentials_and_recovers_corrupt_state_without_replacing_it(env):
    client,_,path=env;root='/api/settings/provider-funds';ref={'service':'llm','profile_id':'profile-one'}
    state=client.get(root,params=ref).json()
    assert client.post(root+'/refresh',json={'ref':ref,'connection_revision':state['connection_revision'],'api_key':'injected'}).status_code==422
    (path/'funds.json').write_text('{corrupt')
    assert client.get(root,params=ref).status_code==503
    assert (path/'funds.json').read_text()=='{corrupt'
