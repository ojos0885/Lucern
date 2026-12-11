from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
import json,time
import pytest
from deeptutor.services.settings import study_duration as duration,study_duration_policy as policy,billing_report,billing_policy,provider_funds_store as store
from deeptutor.services.llm import study_cost_context as provenance,billing_prices
from deeptutor.services.llm.usage_ledger import record_call,record_call_started

NOW=1794000000.0
REV='e'*64
IDENTITY={'transport_revision':'a'*64,'credential_revision':'b'*64,'provider_id':'connection:test','connection_revision':'c'*64,'channel':'siliconflow'}
CONTEXT={'profile_id':'profile','model_id':'model-id','model':billing_prices.BUILTIN['model'],'route_revision':REV,'identity':IDENTITY,'ref':{'connection_id':'test'}}
PLAN={'profile_id':'profile','model_id':'model-id','capability':'immersive_reading','material_id':'','currency':'CNY','funding_source':'manual_snapshot','tasks_per_hour_min':'2','tasks_per_hour_max':'4'}

def call(call_id,turn,**kw):
    billing={'schema_version':1,'identity':deepcopy(IDENTITY),'price':deepcopy(billing_prices.BUILTIN),'state':'estimated','cost':None}
    return {'call_id':call_id,'model':CONTEXT['model'],'requested_model':CONTEXT['model'],'profile_id':'profile','model_id':'model-id','service_name':'llm',
            'task_kind':'immersive_reading','status':'completed','estimated':False,'prompt_tokens':1000,'completion_tokens':1000,'total_tokens':2000,
            'cache_read_input_tokens':0,'reasoning_tokens':999,'duration_seconds':100,'finished_at':NOW-100,
            'study_context':{'route_revision':REV,'workspace_id':''},'billing':billing,**kw}

@pytest.fixture
def env(tmp_path,monkeypatch):
    ledger=tmp_path/'usage.sqlite3';path=tmp_path/'duration.json'
    monkeypatch.setattr(duration.time,'time',lambda:NOW)
    monkeypatch.setattr(billing_report,'ledger_path',lambda:ledger)
    monkeypatch.setattr(policy,'policy_path',lambda:path)
    monkeypatch.setattr(billing_policy,'policy_path',lambda:tmp_path/'prices.json')
    monkeypatch.setattr(policy,'route_revision',lambda:REV)
    monkeypatch.setattr(duration,'selected_context',lambda *args,**kw:deepcopy(CONTEXT))
    return SimpleNamespace(ledger=ledger,path=path)

def rows(env,specs):
    for i,(turn,overrides) in enumerate(specs):
        record_call(env.ledger,call('call-'+str(i),turn,**overrides),started_at=NOW-500+i,session_id='session',turn_id=turn)
    return billing_report.ledger_rows(NOW-1000,NOW)

def outcomes(groups,statuses=None):
    statuses=statuses or {}
    return {key:{'session_id':key[0],'status':statuses.get(key[1],'completed'),'capability':'immersive_reading','created_at':NOW-600,'finished_at':NOW-90} for key in groups}

def test_complete_task_sample_is_not_one_sample_per_model_call(env):
    data=rows(env,[('turn1',{}),('turn1',{}),('turn2',{}),('turn3',{})])
    groups,legacy=duration.collect_groups(data,CONTEXT,PLAN)
    result,problems=duration.sample_costs(groups,outcomes(groups),CONTEXT,PLAN,NOW)
    assert result['completed_tasks']==3 and not problems and legacy==0
    assert Decimal(result['cost_lower'])==Decimal('.005')
    assert Decimal(result['cost_upper'])==Decimal('.020')
    assert result['confidence']=='preliminary'

def test_failed_tasks_and_failed_calls_are_both_included(env):
    data=rows(env,[('turn1',{'status':'failed'}),('turn1',{}),('turn2',{}),('turn3',{}),('failed-task',{})])
    groups,_=duration.collect_groups(data,CONTEXT,PLAN)
    result,problems=duration.sample_costs(groups,outcomes(groups,{'failed-task':'failed'}),CONTEXT,PLAN,NOW)
    assert not problems and result['completed_tasks']==3 and result['failed_or_cancelled_tasks']==1
    assert result['failed_or_interrupted_calls']==1
    assert Decimal(result['cost_lower'])==Decimal('.005')+Decimal('.005')/3
    assert Decimal(result['cost_upper'])==Decimal('.020')+Decimal('.010')/3

@pytest.mark.parametrize('mutation,reason',[
 ({'status':'unconfirmed','cost':None},'sample_cost_unknown'),
 ({'cost':None},'sample_cost_unknown'),
 ({'credential_revision':'f'*64},'multiple_funding_sources'),
 ({'study_context':None},'sample_route_mixed'),
 ({'cost':{'currency':'USD','lower':'.005','upper':'.01'}},'sample_currency_mismatch'),
 ({'price_snapshot':None},'sample_price_changed'),
])
def test_unknown_or_changed_evidence_does_not_produce_trusted_samples(env,mutation,reason):
    data=rows(env,[('turn1',{}),('turn1',{}),('turn2',{}),('turn3',{})]);data[2].update(mutation)
    groups,_=duration.collect_groups(data,CONTEXT,PLAN)
    _,problems=duration.sample_costs(groups,outcomes(groups),CONTEXT,PLAN,NOW)
    assert reason in problems

def test_price_change_and_expiry_invalidate_cohort(env,monkeypatch):
    data=rows(env,[('a',{}),('b',{}),('c',{})]);groups,_=duration.collect_groups(data,CONTEXT,PLAN)
    newer=deepcopy(billing_prices.BUILTIN);newer['price_id']='new-price'
    monkeypatch.setattr(duration,'select_price',lambda *a:(newer,None))
    _,problems=duration.sample_costs(groups,outcomes(groups),CONTEXT,PLAN,NOW)
    assert 'sample_price_changed' in problems
    monkeypatch.setattr(duration,'select_price',lambda *a:(None,'price_expired'))
    assert 'sample_price_changed' in duration.sample_costs(groups,outcomes(groups),CONTEXT,PLAN,NOW)[1]

def test_routing_revision_and_legacy_calls_are_not_backfilled(env):
    data=rows(env,[('a',{}),('b',{'study_context':None}),('c',{'study_context':{'route_revision':'f'*64,'workspace_id':''}})])
    groups,legacy=duration.collect_groups(data,CONTEXT,PLAN)
    assert len(groups)==1 and legacy==1
    result,problems=duration.sample_costs(groups,outcomes(groups),CONTEXT,PLAN,NOW)
    assert result['completed_tasks']==1 and 'samples_insufficient' in problems

@pytest.mark.parametrize('patch,reason',[
 ({'status':'running'},'tasks_in_progress'),({'finished_at':NOW+1},'task_boundary_unconfirmed'),
 ({'created_at':NOW-duration.LOOKBACK-1},'task_boundary_unconfirmed'),({'finished_at':None},'task_boundary_unconfirmed')])
def test_task_completion_and_query_window_must_be_complete(env,patch,reason):
    data=rows(env,[('a',{}),('b',{}),('c',{})]);groups,_=duration.collect_groups(data,CONTEXT,PLAN)
    result=outcomes(groups);result[next(iter(result))].update(patch)
    assert reason in duration.sample_costs(groups,result,CONTEXT,PLAN,NOW)[1]

def funds(snapshot=None,official=None,**kw):
    return {'version':3,'provider_id':IDENTITY['provider_id'],'connection_revision':IDENTITY['connection_revision'],
            'snapshot':snapshot,'official':official,'attempt':None,**kw}

@pytest.mark.parametrize('record,reason',[
 (None,'balance_missing'),
 ({'amount':'10','currency':'CNY','observed_at':NOW-10,'expires_at':NOW+20,'stale':True},'balance_expired'),
 ({'amount':'10','currency':'CNY','observed_at':NOW-86401,'expires_at':NOW+20},'balance_expired'),
 ({'amount':'10','currency':'USD','observed_at':NOW-10,'expires_at':NOW+20},'balance_currency_or_kind_mismatch'),
 ({'amount':'10','currency':'CNY','observed_at':NOW+1,'expires_at':NOW+20},'balance_time_unconfirmed')])
def test_missing_expired_or_mismatched_balance_stays_unknown(monkeypatch,record,reason):
    monkeypatch.setattr(duration,'funds_view',lambda ref:funds(snapshot=record,budget={'amount':'999','currency':'CNY'}))
    assert duration.funding(CONTEXT,'manual_snapshot','CNY',NOW)==(None,reason)

def test_official_key_limits_are_not_account_balances(monkeypatch):
    value={'observed_at':NOW-1,'expires_at':NOW+100,'amounts':[{'kind':'key_limit','currency':'CNY','amount':'10'}]}
    monkeypatch.setattr(duration,'funds_view',lambda ref:funds(official=value))
    assert duration.funding(CONTEXT,'official_balance','CNY',NOW)[1]=='balance_currency_or_kind_mismatch'
    value['amounts'][0]['kind']='account_balance'
    assert duration.funding(CONTEXT,'official_balance','CNY',NOW)[0]['amount']=='10'
    value['provider_available']=False
    assert duration.funding(CONTEXT,'official_balance','CNY',NOW)[1]=='provider_unavailable'

def test_known_spending_is_subtracted_once_with_opposite_bounds(env):
    data=rows(env,[('a',{}),('b',{})]);balance={'amount':'1','currency':'CNY','observed_at':NOW-600}
    value,problems=duration.remaining_funds(balance,data,IDENTITY)
    assert not problems and Decimal(value['lower'])==Decimal('0.980') and Decimal(value['upper'])==Decimal('0.990')
    assert value['priced_calls_since_observation']==2
    # The second call through an alias of the same key must still count.
    data[0]['provider_id']='connection:alias'
    assert duration.remaining_funds(balance,data,IDENTITY)[0]==value

@pytest.mark.parametrize('patch,reason',[
 ({'cost':None},'spending_since_balance_unknown'),({'credential_revision':None},'spending_since_balance_unknown'),
 ({'cost':{'currency':'USD','lower':'1','upper':'1'}},'spending_currency_mismatch')])
def test_unknown_post_observation_spending_blocks_remaining_funds(env,patch,reason):
    data=rows(env,[('a',{})]);data[0].update(patch)
    assert reason in duration.remaining_funds({'amount':'10','currency':'CNY','observed_at':NOW-600},data,IDENTITY)[1]

def test_calls_crossing_balance_observation_need_new_observation(env):
    data=rows(env,[('a',{})])
    assert 'balance_overlaps_call' in duration.remaining_funds({'amount':'10','currency':'CNY','observed_at':NOW-200},data,IDENTITY)[1]
    assert not duration.remaining_funds({'amount':'10','currency':'CNY','observed_at':NOW-50},data,IDENTITY)[1]

def test_duration_uses_explicit_pace_and_outward_rounding_not_latency():
    value,reason=duration.calculate_interval({'lower':'10','upper':'20'},{'cost_lower':'0.3','cost_upper':'0.7'},PLAN)
    assert not reason and value['hours_lower']=='3.57' and value['hours_upper']=='33.34'
    assert duration.calculate_interval({'lower':'0','upper':'0'},{'cost_lower':'1','cost_upper':'2'},PLAN)[0]['hours_upper']=='0.00'
    assert duration.calculate_interval({'lower':'10','upper':'20'},{'cost_lower':'0','cost_upper':'0'},PLAN)==(None,'zero_cost_sample')

def test_plan_save_conflict_idempotency_clear_and_corruption(env,monkeypatch):
    initial=policy.save_policy(0,'first-request',REV,PLAN)
    assert initial==policy.save_policy(0,'first-request',REV,PLAN)
    assert initial['plan']['tasks_per_hour_min']=='2'
    with pytest.raises(store.FundsConflict):policy.save_policy(0,'other-request',REV,PLAN)
    monkeypatch.setattr(policy,'route_revision',lambda:'f'*64)
    with pytest.raises(store.FundsConflict):policy.save_policy(1,'changed-route',REV,PLAN)
    monkeypatch.setattr(policy,'route_revision',lambda:REV)
    assert policy.save_policy(1,'clear-request',REV,None)['plan'] is None
    env.path.write_text('{broken')
    with pytest.raises(store.FundsUnavailable):policy.read_policy()
    assert env.path.read_text()=='{broken'

@pytest.mark.parametrize('values',[('0','2'),('3','2'),('1','121'),('NaN','2'),('0.0001','2')])
def test_invalid_pace_cannot_be_saved(env,values):
    with pytest.raises(ValueError):policy.save_policy(0,'invalid-request',REV,{**PLAN,'tasks_per_hour_min':values[0],'tasks_per_hour_max':values[1]})

def test_provenance_is_opaque_and_durable_in_pending_and_completed_calls(env):
    secret={'api_key':'not-a-real-key','base_url':'https://example.invalid'}
    digest=provenance.route_revision(secret)
    assert len(digest)==64 and 'api_key' not in digest
    assert provenance.safe_context({'route_revision':digest,'workspace_id':'','api_key':'secret'})=={'route_revision':digest,'workspace_id':''}
    row=call('pending','turn')
    record_call_started(env.ledger,row,started_at=NOW-500,session_id='session',turn_id='turn')
    value=billing_report.ledger_rows(NOW-1000,NOW)[0]
    assert value['status']=='unconfirmed' and value['study_context']['route_revision']==REV
    record_call(env.ledger,row,started_at=NOW-500,session_id='session',turn_id='turn')
    value=billing_report.ledger_rows(NOW-1000,NOW)[0]
    assert value['finished_at']==NOW-100 and value['study_context']['route_revision']==REV

@pytest.mark.asyncio
@pytest.mark.parametrize('changed_price_version',[False,True])
async def test_full_forecast_requires_consistent_sources_through_the_read(env,monkeypatch,changed_price_version):
    data=rows(env,[('a',{}),('b',{}),('c',{})]);groups,_=duration.collect_groups(data,CONTEXT,PLAN)
    saved={'version':0,'plan':{**PLAN,'route_revision':REV,'confirmed_at':NOW-100}}
    result={'generated_at':NOW,'valid_until':NOW+60,'context_revision':REV,'policy':saved,'price_policy_version':0,
            'balance':{'source_version':0},'remaining_funds':{'lower':'1','upper':'1'},'reasons':[],'status':'insufficient_data','estimate':None}
    monkeypatch.setattr(duration,'load_inputs',lambda:(deepcopy(result),deepcopy(CONTEXT),deepcopy(PLAN),data,groups))
    async def resolved(value):return outcomes(value)
    monkeypatch.setattr(duration,'task_outcomes',resolved)
    monkeypatch.setattr(duration,'route_revision',lambda:REV)
    monkeypatch.setattr(duration,'read_policy',lambda:saved)
    monkeypatch.setattr(duration,'read_billing_policy',lambda:{'version':1 if changed_price_version else 0})
    monkeypatch.setattr(store,'store_path',lambda:env.path.parent/'empty-funds.json')
    value=await duration.forecast()
    if changed_price_version:
        assert value['estimate'] is None and value['reasons']==['evidence_changed']
    else:
        assert value['status']=='ready' and value['estimate']['hours_lower']=='25.00' and value['estimate']['hours_upper']=='100.00'

@pytest.mark.parametrize('saved',[None,{**PLAN,'route_revision':REV,'confirmed_at':NOW-duration.LOOKBACK-10}])
def test_reference_pace_requires_no_saved_plan_or_reconfirmation(env,monkeypatch,saved):
    from deeptutor.services.llm import config as config_module
    monkeypatch.setattr(duration.time,'time',lambda:NOW)
    monkeypatch.setattr(duration,'get_model_catalog_service',lambda:SimpleNamespace(load=lambda:{}))
    monkeypatch.setattr(duration,'route_revision',lambda *a:REV)
    monkeypatch.setattr(config_module,'get_llm_config',lambda:SimpleNamespace(profile_id='profile',model_id='model-id'))
    monkeypatch.setattr(duration,'read_policy',lambda:{'version':0,'plan':deepcopy(saved)})
    monkeypatch.setattr(duration,'select_price',lambda *a:({'currency':'CNY','expires_at':NOW+100},None))
    monkeypatch.setattr(duration,'funding',lambda c,k,cur,n:({'amount':'10','currency':cur,'observed_at':NOW-10,'expires_at':NOW+100,'source_version':0,'source':k},None))
    monkeypatch.setattr(duration,'ledger_rows',lambda *a:[])
    result,context,plan,_,_=duration.load_inputs()
    assert not result['reasons']
    assert result['pace_assumption']=={'source':'preset','tasks_per_hour_min':'5','tasks_per_hour_max':'10'}
    assert plan['tasks_per_hour_min']=='5' and plan['tasks_per_hour_max']=='10'
    assert result['policy']['plan']==saved
    assert not env.path.exists(), 'Reading an estimate must not write settings'
    estimate,reason=duration.calculate_interval({'lower':'10','upper':'20'},{'cost_lower':'0.3','cost_upper':'0.7'},plan)
    assert reason is None and estimate['hours_lower']=='1.42' and estimate['hours_upper']=='13.34'

def test_automatic_currency_and_manual_source_remain_explicit(env,monkeypatch):
    from deeptutor.services.llm import config as config_module
    monkeypatch.setattr(duration.time,'time',lambda:NOW)
    monkeypatch.setattr(duration,'get_model_catalog_service',lambda:SimpleNamespace(load=lambda:{}))
    monkeypatch.setattr(duration,'route_revision',lambda *a:REV)
    monkeypatch.setattr(config_module,'get_llm_config',lambda:SimpleNamespace(profile_id='profile',model_id='model-id'))
    monkeypatch.setattr(duration,'select_price',lambda *a:({'currency':'USD','expires_at':NOW+100},None))
    monkeypatch.setattr(duration,'ledger_rows',lambda *a:[])
    def observe(c,kind,currency,now):
        assert currency=='USD'
        if kind=='official_balance':return None,'balance_missing'
        return {'amount':'10','currency':'USD','observed_at':NOW-10,'expires_at':NOW+100,'source_version':0,'source':'manual_snapshot'},None
    monkeypatch.setattr(duration,'funding',observe)
    result,_,plan,_,_=duration.load_inputs()
    assert not result['reasons'] and result['balance']['source']=='manual_snapshot'
    assert plan['currency']=='USD' and plan['funding_source']=='manual_snapshot'
    monkeypatch.setattr(duration,'funding',lambda *a:(None,'provider_unavailable'))
    result,*_=duration.load_inputs()
    assert result['reasons']==['provider_unavailable'] and result['balance'] is None
