"""Meaningful contract and failure controls; no network/model calls."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
import dt_accept_contracts as c
import dt_accept_v4 as runner

@pytest.fixture
def case():
    return {'case_id':'Q1','family_id':'BOOK-S1-Q1','kind':'real_textbook_question','readiness':'ready_for_review',
        'source':{'title':'Test Book','section':'1.1','problem':'3','physical_page':12,'printed_page':10,'original_text_ascii_transcription':'Find derivative of x^2.'},
        'gold':{'fixed_answer_spec':{'derivative':{'description':'derivative expression','accepted':['2*x']}},'graph_requirement':'not_required_by_original'},
        'human_review':{'status':'PENDING','reviewer_id':None,'reviewed_at':None,'evidence':[]}}

def answer(value='2*x',page=None,extra=''):
    return extra+'\n最终答案：'+json.dumps({'page':page or {'basis':'printed','number':10},'answers':{'derivative':value}})

def events(text,*,status='completed',done=True,extra=None):
    data=[{'type':'session','session_id':'s1','turn_id':'t1'}, {'type':'result','metadata':{'response':text}}]
    if extra:data+=extra
    if done:data.append({'type':'done','metadata':{'status':status}})
    return '\n'.join(json.dumps(d) for d in data)

def run(case,text=None,stdout=None,**overrides):
    return c.make_run(case,run_id='run-1',registry_sha256='f'*64,stdout=stdout if stdout is not None else events(text or answer()),stderr='',exit_code=overrides.pop('exit_code',0),elapsed_s=.1,**overrides)

def test_canonical_pass_never_implies_semantic_or_human_pass(case):
    r=run(case)
    assert r['original_automatic_status']=='PASS' and r['scores']['main_answer']['status']=='PASS'
    assert r['aggregate_status']=='PENDING'
    assert r['scores']['reasoning_and_extra_claims']['status']=='PENDING'
    assert r['scores']['source_grounding']['status']=='PENDING'

def test_wrong_explanation_with_correct_result_cannot_pass(case):
    r=run(case,answer(extra='The derivative of x^2 is 999 everywhere.'))
    assert r['aggregate_status']=='PENDING'
    r['scores']['reasoning_and_extra_claims']=c.score('FAIL','agent','Counterexample x=1 disproves the explanation.')
    assert c.aggregate(r,case)=='FAIL'

def test_equivalent_unlisted_is_pending_mathematics_not_math_failure(case):
    r=run(case,answer('x+x'))
    assert r['original_automatic_status']=='FAIL'
    assert r['scores']['format_contract']['status']=='PASS'
    assert r['scores']['main_answer']['status']=='PENDING'

@pytest.mark.parametrize('value',['2*x+1','12*x','2*x is false',True,None,2])
def test_nonmatching_or_wrong_type_never_fixed_pass(case,value):
    assert c.fixed_check(case,answer(value))['status']!='PASS'

@pytest.mark.parametrize('page',[{'basis':'pdf','number':10},{'basis':'printed','number':12},{'basis':'printed','number':10.5},{'basis':'pdf','number':True},{'basis':'unknown','number':10}])
def test_wrong_page_basis_type_and_number(case,page):
    r=run(case,answer(page=page))
    assert r['aggregate_status']=='FAIL'

def test_correct_physical_page_is_supported(case):
    assert c.fixed_check(case,answer(page={'basis':'pdf','number':12}))['status']=='PASS'

@pytest.mark.parametrize('transform',[lambda s:s+'trailing text',lambda s:s.replace('"answers":','"answers":{},"answers":'),lambda s:s.replace('10','NaN')])
def test_final_json_must_be_unique_complete_strict(case,transform):
    assert c.fixed_check(case,transform(answer()))['format_status']=='FAIL'

def test_tool_text_cannot_substitute_for_published_answer(case):
    stdout=json.dumps({'type':'tool_result','metadata':{'response':answer()}})+'\n'+json.dumps({'type':'done','metadata':{'status':'completed'}})
    assert run(case,stdout=stdout)['execution']['status']=='ERROR'

@pytest.mark.parametrize('kwargs',[{'done':False},{'status':'failed'},{'status':'cancelled'},{'extra':[{'type':'error','content':'provider failed'}]}])
def test_terminal_failure_or_absence_prevents_completion(case,kwargs):
    r=run(case,stdout=events(answer(),**kwargs))
    assert r['aggregate_status']=='ERROR' and r['execution']['status']!='COMPLETED'

def test_conflicting_publications_are_not_silently_replaced(case):
    r=run(case,stdout=events(answer(),extra=[{'type':'result','metadata':{'response':answer('3*x')}}]))
    assert r['execution']['publication_conflict'] and r['execution']['status']=='ERROR'

def test_terminal_usage_preserved_with_separate_trace_ids(case):
    usage={'total_calls':1,'total_tokens':20,'call_details':[{'call_id':'uuid-provider','operation_id':'t1','task_kind':'chat','requested_model':'requested','reported_model':None}]}
    stream=events(answer(),done=False,extra=[{'type':'progress','metadata':{'trace_kind':'call_status','call_id':'trace-review','call_kind':'llm_final_response','call_state':'complete'}},{'type':'done','metadata':{'status':'completed','usage_summary':usage}}])
    r=run(case,stdout=stream)
    assert r['usage_summary']==usage and 'trace-review' in r['trace_call_events']
    assert r['app_ids']['turn_id']==['t1']

def test_first_attempt_and_unfinished_case_remain_in_denominator(case):
    r1=run(case,exit_code=1);r2=run(case,attempt=2,retry_of_run_id=r1['run_id'])
    summary=c.summarize(['Q1','Q2'],[r1,r2])
    assert summary['first_attempt_states']['ERROR']==1 and summary['first_attempt_states']['NOT_RUN']==1
    assert summary['first_attempt_fixed_pass']==0 and summary['retry_attempts']==1

def test_only_explicit_pretool_provider_rejection_retries(case):
    stdout=events('',status='failed',extra=[{'type':'error','content':'429 rate limited'}])
    r=run(case,stdout=stdout,exit_code=1)
    assert runner.retry_allowed(r,'429',stdout)
    assert not runner.retry_allowed({**r,'tool_event_count':1},'429',stdout)
    r['execution']['exit_code']=-1
    assert not runner.retry_allowed(r,'429 timeout',stdout)

def test_rag_lane_does_not_supply_answer_question_or_page(case):
    lookup=c.query_for(case,'rag_exercise_lookup')
    assert case['source']['original_text_ascii_transcription'] not in lookup
    assert '2*x' not in lookup and '物理页码：12' not in lookup
    reading=c.query_for(case,'reading_with_given_physical_locator')
    assert case['source']['original_text_ascii_transcription'] in reading
    assert '2*x' not in reading

def test_exclusive_attempt_artifact_cannot_be_overwritten(tmp_path):
    p=tmp_path/'attempt.json';runner.write_new(p,{'status':'ERROR'})
    with pytest.raises(FileExistsError):runner.write_new(p,{'status':'PASS'})
    assert json.loads(p.read_text())=={'status':'ERROR'}

def test_agent_review_cannot_grant_human_approval_and_stale_hash_rejected(case,tmp_path):
    r=run(case);e=tmp_path/'review.txt';e.write_text('checked')
    review={'run_id':r['run_id'],'registry_sha256':r['registry_sha256'],'answer_sha256':r['answer_sha256'],'reviewer_type':'agent','reviewer_id':'agent1','reviewed_at':'2026-11-03T00:00:00Z','scores':{'main_answer':{'status':'PASS','reason':'checked','evidence':[{'path':str(e),'sha256':c.digest(e.read_bytes())}]}},'content_approval':'APPROVED'}
    with pytest.raises(ValueError):c.apply_review(r,case,review)
    review.pop('content_approval');review['answer_sha256']='0'*64
    with pytest.raises(ValueError):c.apply_review(r,case,review)

def test_revision_keeps_original_automatic_result(case,tmp_path):
    r=run(case,answer('x+x'));e=tmp_path/'review.txt';e.write_text('x+x=2*x')
    review={'run_id':r['run_id'],'registry_sha256':r['registry_sha256'],'answer_sha256':r['answer_sha256'],'reviewer_type':'agent','reviewer_id':'agent1','reviewed_at':'2026-11-03T00:00:00Z','scores':{'main_answer':{'status':'PASS','reason':'Exact algebraic equivalence','evidence':[{'path':str(e),'sha256':c.digest(e.read_bytes())}]}}}
    revised=c.apply_review(r,case,review)
    assert revised['original_automatic_status']=='FAIL' and r['scores']['main_answer']['status']=='PENDING'
    assert revised['scores']['main_answer']['status']=='PASS' and revised['aggregate_status']=='PENDING'

def test_cross_turn_event_mix_is_execution_error(case):
    r=run(case,stdout=events(answer(),extra=[{'type':'progress','session_id':'s2','turn_id':'t2'}]))
    assert r['execution']['identity_conflict'] and r['aggregate_status']=='ERROR'

def test_conflicting_usage_summaries_are_not_silently_overwritten(case):
    r=run(case,stdout=events(answer(),extra=[{'type':'done','metadata':{'status':'completed','usage_summary':{'total_tokens':1}}},{'type':'done','metadata':{'status':'completed','usage_summary':{'total_tokens':2}}}]))
    assert r['execution']['usage_conflict'] and r['aggregate_status']=='ERROR'

def test_offline_review_command_is_append_only_and_binds_registry(case,tmp_path):
    registry={'dataset_id':'test','cases':[case]};path=tmp_path/'registry.json';path.write_text(json.dumps(registry),encoding='utf8')
    r=run(case,answer('x+x'));r['registry_sha256']=c.digest(path.read_bytes())
    raw=tmp_path/'run.json';runner.write_new(raw,r)
    evidence=tmp_path/'math.txt';evidence.write_text('x+x=2*x')
    review={'run_id':r['run_id'],'registry_sha256':r['registry_sha256'],'answer_sha256':r['answer_sha256'],'reviewer_type':'agent','reviewer_id':'a','reviewed_at':'2026-11-03T00:00:00Z','scores':{'main_answer':{'status':'PASS','reason':'algebra checked','evidence':[{'path':str(evidence),'sha256':c.digest(evidence.read_bytes())}]}}}
    review_path=tmp_path/'review.json';runner.write_new(review_path,review);out=tmp_path/'revised.json'
    argv=['--registry',str(path),'--review',str(review_path),'--attempt-record',str(raw),'--review-output',str(out)]
    assert runner.main(argv)==3
    assert json.loads(raw.read_text())['scores']['main_answer']['status']=='PENDING'
    with pytest.raises(FileExistsError):runner.main(argv)

def test_multidocument_dry_run_is_available_without_network(case,tmp_path,monkeypatch,capsys):
    other=copy.deepcopy(case);other['case_id']='Q2';other['source']['title']='Other book'
    path=tmp_path/'registry.json';path.write_text(json.dumps({'dataset_id':'test','cases':[case,other]}),encoding='utf8')
    monkeypatch.setattr(runner,'invoke',lambda *a,**k:pytest.fail('dry-run invoked application'))
    assert runner.main(['--registry',str(path),'--dry-run'])==0
    assert json.loads(capsys.readouterr().out)['scheduled_first_attempts']==2

@pytest.mark.parametrize('equals',[False,True])
def test_existing_entrypoint_dispatches_both_registry_spellings(case,tmp_path,monkeypatch,capsys,equals):
    path=tmp_path/'registry.json';path.write_text(json.dumps({'dataset_id':'test','cases':[case]}),encoding='utf8')
    spec=importlib.util.spec_from_file_location('entry_dispatch',ROOT/'tools/dt-accept.py')
    entry=importlib.util.module_from_spec(spec);spec.loader.exec_module(entry)
    args=['--registry='+str(path)] if equals else ['--registry',str(path)]
    monkeypatch.setattr(sys,'argv',['dt-accept.py',*args,'--dry-run'])
    assert entry.main()==0
    assert json.loads(capsys.readouterr().out)['mode']=='PLAN_NO_CALLS'
