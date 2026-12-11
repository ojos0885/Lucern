from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
import json,time
import pytest

from deeptutor.services.llm import billing_prices as prices,billing_identity as identities
from deeptutor.services.settings import billing_policy as policy,billing_report as report,provider_funds_store as store
from deeptutor.services.llm.usage_ledger import record_call,record_call_started

NOW=1794000000.0
IDENTITY={'transport_revision':'a'*64,'credential_revision':'b'*64,'provider_id':'connection:test','connection_revision':'c'*64,'channel':'siliconflow'}
TOKENS={'prompt_tokens':10000,'completion_tokens':2000,'total_tokens':12000,'cache_read_input_tokens':8000,'reasoning_tokens':1000}

@pytest.fixture
def env(tmp_path,monkeypatch):
    target=tmp_path/'policy.json';ledger=tmp_path/'usage.sqlite3'
    monkeypatch.setattr(policy,'policy_path',lambda:target)
    monkeypatch.setattr(report,'ledger_path',lambda:ledger)
    monkeypatch.setattr(policy,'load_source',lambda ref:({}, {},IDENTITY['provider_id'],IDENTITY['connection_revision'],{}))
    return SimpleNamespace(path=target,ledger=ledger)

def frozen():return {'schema_version':1,'identity':deepcopy(IDENTITY),'price':deepcopy(prices.BUILTIN),'state':'pending','cost':None,'reason':None}
def final(call_id='one',**overrides):return {'call_id':call_id,'model':prices.BUILTIN['model'],'requested_model':prices.BUILTIN['model'],'task_kind':'immersive_reading','status':'completed','estimated':False,'billing':frozen(),**TOKENS,**overrides}

def test_cache_and_reasoning_are_not_double_billed_and_range_is_preserved(env):
    value=prices.settle_billing(frozen(),TOKENS,False)
    assert value['cost']['lower']=='0.01016' and value['cost']['upper']=='0.02032'
    assert value['categories']=={'input':2000,'cache_read':8000,'cache_write':0,'output':2000}
    assert value['state']=='estimated' # Reported token counts are not a confirmed currency charge.

@pytest.mark.parametrize('counts,estimated,reason',[
 ({**TOKENS,'cache_read_input_tokens':None},False,'cache_usage_unknown'),
 ({**TOKENS,'cache_read_input_tokens':12000},False,'usage_invalid'),
 ({**TOKENS,'cache_creation_input_tokens':5000},False,'usage_invalid'),
 (TOKENS,True,'usage_estimated'),
])
def test_uncertain_usage_has_no_fabricated_zero(counts,estimated,reason):
    result=prices.settle_billing(frozen(),counts,estimated)
    assert result['state']=='unknown' and result['cost'] is None and result['reason']==reason

def test_free_price_is_real_zero_only_with_reported_usage():
    price=frozen();price['price']['rates']={k:['0','0'] for k in prices.RATE_KEYS}
    result=prices.settle_billing(price,TOKENS,False)
    assert Decimal(result['cost']['lower'])==0

def test_snapshot_is_fixed_during_model_call_and_old_rows_never_repriced(env,monkeypatch):
    frozen_price=prices.begin_billing(IDENTITY,prices.BUILTIN['model'],NOW)
    monkeypatch.setitem(prices.BUILTIN['rates'],'output',['99','99'])
    assert prices.settle_billing(frozen_price,TOKENS,False)['cost']['upper']=='0.02032'
    record_call(env.ledger,final(billing=None),started_at=NOW)
    result=report.report('2026-11','UTC')
    assert result['summary']['unknown_cost_calls']==1 and result['rows'][0]['cost'] is None

def test_final_and_pending_calls_are_disjoint_with_all_failed_and_retry_attempts(env):
    record_call_started(env.ledger,final(),started_at=NOW)
    record_call(env.ledger,final(status='failed'),started_at=NOW)
    record_call(env.ledger,final(status='completed'),started_at=NOW) # Idempotent first final wins.
    record_call(env.ledger,final('retry',status='completed'),started_at=NOW+1)
    record_call_started(env.ledger,final('unresolved'),started_at=NOW+2)
    result=report.report('2026-11','UTC')
    assert result['summary']['total_calls']==3 and result['summary']['pending_calls']==1
    assert result['summary']['total_tokens']==24000
    assert len([r for r in result['rows'] if r['status']=='failed'])==1
    assert result['summary']['currencies'][0]['lower']=='0.02032'

def test_currency_totals_and_material_filter_remain_separate(env):
    first=final(source_reference={'material_id':'book-a','workspace_id':'workspace-one'})
    second=final('two',source_reference={'material_id':'book-b'});second['billing']['price']['currency']='USD'
    record_call(env.ledger,first,started_at=NOW,session_id='session-a')
    record_call(env.ledger,second,started_at=NOW,session_id='session-b')
    result=report.report('2026-11','UTC','material_id')
    assert {v['currency'] for v in result['summary']['currencies']}=={'CNY','USD'}
    assert len(result['groups'])==2
    assert report.report('2026-11','UTC',filters={'material_id':'book-a'})['summary']['total_calls']==1
    assert len(report.report('2026-11','UTC',limit=1)['rows'])==1
    assert len(report.report('2026-11','UTC',limit=1,export=True)['rows'])==2

def test_policy_conflict_lost_ack_and_budget_zero_invalid(env):
    budget={'amount':'10','currency':'CNY','threshold_percent':80,'timezone':'UTC'}
    first=policy.save_policy(0,'same-request','budget',budget)
    assert first==policy.save_policy(0,'same-request','budget',budget)
    with pytest.raises(store.FundsConflict):policy.save_policy(0,'new-request','budget',budget)
    with pytest.raises(ValueError):policy.save_policy(1,'zero-request','budget',{**budget,'amount':'0.0'})
    env.path.write_text('{broken')
    with pytest.raises(store.FundsUnavailable):policy.save_policy(1,'bad-request','budget',budget)
    assert env.path.read_text()=='{broken'

def test_budget_uses_unknown_coverage_and_separate_threshold_states(env,monkeypatch):
    budget={'amount':'0.015','currency':'CNY','threshold_percent':80,'timezone':'UTC'}
    policy.save_policy(0,'budget-one','budget',budget)
    monkeypatch.setattr(report,'month_bounds',lambda *args:(NOW-1,NOW+100))
    record_call(env.ledger,final(),started_at=NOW)
    value=report.budget_status()
    assert value['status']=='possibly_exceeded' and value['automatic_stop'] is False
    policy.save_policy(1,'budget-two','budget',{**budget,'amount':'100'})
    record_call(env.ledger,final('legacy',billing=None),started_at=NOW+1)
    assert report.budget_status()['status']=='incomplete'

def test_timezone_month_edges_and_empty_ledger_do_not_create_files(env):
    a,b=report.month_bounds('2026-11','America/Halifax')
    assert b-a==30*86400+3600 # DST fallback.
    assert report.report('2026-11','UTC')['summary']['total_calls']==0
    assert not env.ledger.exists() and not env.path.exists()


def test_expired_reference_is_labelled_and_unknown_transport_stays_unpriced(env):
    assert (
        prices.begin_billing(IDENTITY, prices.BUILTIN["model"], prices.BUILTIN["expires_at"])[
            "price"
        ]["range_reason"]
        == "stale_reference"
    )
    assert prices.begin_billing(None, prices.BUILTIN["model"], NOW)["price"] is None


def test_transport_never_contains_secrets_or_accepts_custom_host_as_official():
    config=SimpleNamespace(model='model',api_key='secret-example',base_url='https://api.siliconflow.cn.evil.test/v1',binding='siliconflow')
    value=identities.transport_identity(config)
    assert value['channel']=='unknown' and 'secret-example' not in json.dumps(value)
    config.base_url='https://api.siliconflow.cn/v1';config.api_key=['one','two']
    assert identities.transport_identity(config)['credential_revision'] is None

def test_manual_price_follows_model_and_provider_after_credential_rotation(env):
    now = time.time()
    payload = {
        "ref": {"connection_id": "test"},
        "connection_revision": "c" * 64,
        "model": "test-model",
        "currency": "USD",
        "source_url": "https://example.test/prices",
        "observed_at": now,
        "expires_at": now + 86400,
        "rates": {k: ["1", "1"] for k in prices.RATE_KEYS},
    }
    policy.save_policy(0, "price-one", "price", payload)
    assert prices.select_price(IDENTITY, "test-model", now - 60)[0] is None
    assert prices.select_price(IDENTITY, "test-model", time.time())[0]["source"] == "user_price"
    assert (
        prices.select_price(
            {**IDENTITY, "connection_revision": "d" * 64}, "test-model", time.time()
        )[0]["source"]
        == "user_price"
    )
    assert (
        prices.select_price({**IDENTITY, "provider_id": "other"}, "test-model", time.time())[0]
        is None
    )
