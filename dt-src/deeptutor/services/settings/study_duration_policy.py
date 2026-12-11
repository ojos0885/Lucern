"""Explicit learning-pace assumptions, separate from balances and budget reminders."""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json,math,time
from deeptutor.multi_user.paths import get_owner_path_service
from deeptutor.services.llm.attribution import safe_identifier
from deeptutor.services.llm.billing_prices import CURRENCIES,decimal_amount
from deeptutor.services.llm.study_cost_context import route_revision
from .provider_funds_store import read_store,update_store,FundsConflict,FundsUnavailable

CAPABILITIES = ('immersive_reading', 'chat', 'deep_solve')
FIELDS = ('profile_id','model_id','capability','material_id','currency','funding_source','tasks_per_hour_min','tasks_per_hour_max')

def policy_path():
    return get_owner_path_service().get_user_root()/'study-duration-policy.json'

def validate_plan(plan):
    if not isinstance(plan,dict) or any(k not in plan for k in FIELDS):raise ValueError('invalid_plan')
    if any(safe_identifier(plan[k]) is None for k in ['profile_id','model_id']):raise ValueError('invalid_model')
    if plan['material_id'] and safe_identifier(plan['material_id']) is None:raise ValueError('invalid_material')
    if plan['capability'] not in CAPABILITIES or plan['currency'] not in CURRENCIES or plan['funding_source'] not in ['official_balance','manual_snapshot']:raise ValueError('invalid_plan')
    low,high=[Decimal(decimal_amount(plan[k])) for k in ['tasks_per_hour_min','tasks_per_hour_max']]
    if not Decimal('0.1') <= low <= high <= 120:raise ValueError('invalid_pace')

def unpack(value):
    data=value['entries']
    if not data:return {'version':0,'plan':None,'receipts':[]}
    if type(data.get('version')) is not int or data['version']<0 or not isinstance(data.get('receipts'),list):raise FundsUnavailable('duration_policy_invalid')
    if data.get('plan') is not None:
        try:
            validate_plan(data['plan'])
            from deeptutor.services.llm.study_cost_context import safe_context
            if not safe_context({'route_revision':data['plan']['route_revision'],'workspace_id':''}):raise ValueError('revision')
            if type(data['plan']['confirmed_at']) not in (int,float) or not math.isfinite(data['plan']['confirmed_at']):raise ValueError('confirmed_at')
        except (ValueError,KeyError,TypeError):raise FundsUnavailable('duration_policy_invalid') from None
    return data

def read_policy():
    value=deepcopy(unpack(read_store(policy_path())))
    return {k:value[k] for k in ['version','plan']}

def save_policy(expected_version,request_id,expected_context_revision,plan):
    from .study_duration import selected_context
    now=time.time()
    payload=None
    if plan is not None:
        validate_plan(plan)
        selected_context(plan['profile_id'],plan['model_id'])
        payload={k:deepcopy(plan[k]) for k in FIELDS}
        payload.update(route_revision=expected_context_revision,confirmed_at=now)
    signature=sha256(json.dumps({'plan':plan,'revision':expected_context_revision},sort_keys=True).encode()).hexdigest()
    def mutate(value):
        entry=unpack(value)
        if route_revision()!=expected_context_revision:raise FundsConflict('duration_route_changed')
        for receipt in entry['receipts']:
            if receipt['request_id']==request_id:
                if receipt['signature']!=signature:raise FundsConflict('request_changed')
                return
        if entry['version']!=expected_version:raise FundsConflict('duration_plan_changed')
        entry['plan']=payload;entry['version']+=1
        entry['receipts']=[*entry['receipts'][-19:],{'request_id':request_id,'signature':signature}]
        value['entries']=entry
    update_store(policy_path(),mutate)
    result=read_policy()
    if route_revision()!=expected_context_revision:raise FundsConflict('duration_route_changed')
    if (payload is None and result['plan'] is not None) or (payload is not None and (result['plan'] is None or any(result['plan'].get(k)!=payload[k] for k in [*FIELDS,'route_revision']))):raise FundsConflict('duration_plan_changed')
    return result
