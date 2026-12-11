"""Versioned price observations and optional monthly budget notifications."""
from copy import deepcopy
from hashlib import sha256
import json,time
from uuid import uuid4
from zoneinfo import ZoneInfo
from decimal import Decimal

from deeptutor.multi_user.paths import get_owner_path_service
from deeptutor.services.llm.billing_prices import CURRENCIES,decimal_amount,safe_price
from .provider_funds_store import read_store,update_store,FundsConflict,FundsUnavailable
from .provider_funds import load_source


def policy_path():return get_owner_path_service().get_user_root()/'billing-policy.json'


def unpack(value):
    entries=value['entries']
    if not entries:return {'version':0,'prices':[],'budget':None,'receipts':[]}
    if type(entries.get('version')) is not int or entries['version']<0 or not isinstance(entries.get('prices'),list) or len(entries['prices'])>200 or not isinstance(entries.get('receipts'),list):raise FundsUnavailable('billing_policy_invalid')
    if any(safe_price(p) is None for p in entries['prices']):raise FundsUnavailable('billing_policy_invalid')
    if entries.get('budget') is not None:
        try:validate_budget(entries['budget'])
        except (ValueError,KeyError,TypeError):raise FundsUnavailable('billing_policy_invalid') from None
    return entries


def read_policy():return deepcopy(unpack(read_store(policy_path())))


def validate_budget(value):
    if type(value.get("hard_stop", False)) is not bool:
        raise ValueError("invalid_budget")
    if (
        value["currency"] not in CURRENCIES
        or not 10 <= value["threshold_percent"] <= 100
        or type(value["threshold_percent"]) is not int
    ):
        raise ValueError("invalid_budget")
    if Decimal(decimal_amount(value["amount"])) == 0:
        raise ValueError("invalid_budget")
    if not isinstance(value["timezone"], str) or len(value["timezone"]) > 80:
        raise ValueError("invalid_timezone")
    ZoneInfo(value["timezone"])


def save_policy(expected_version,request_id,kind,record):
    now=time.time();payload=deepcopy(record)
    if kind=='price':
        ref=payload.pop('ref');expected=payload.pop('connection_revision')
        _,_,identity,revision,_=load_source(ref)
        if expected!=revision:raise FundsConflict('provider_changed')
        payload.update(schema_version=1,price_id=uuid4().hex,provider_id=identity,connection_revision=revision,source='user_price',channel='user',unit_tokens=1000000,valid_from=now,range_reason=None)
        payload=safe_price(payload)
        if not payload or payload['observed_at']>now+60 or payload['observed_at']<946684800 or payload['expires_at']<=now or payload['expires_at']>now+366*5*86400:raise ValueError('invalid_price')
    elif kind=='budget':
        if payload is not None:
            validate_budget(payload)
            payload = {
                k: payload[k]
                for k in ["amount", "currency", "threshold_percent", "timezone", "hard_stop"]
                if k in payload
            }
    else:
        raise ValueError("invalid_policy_kind")
    signature = sha256(
        json.dumps({"kind": kind, "record": record}, sort_keys=True).encode()
    ).hexdigest()

    def mutate(value):
        entry=unpack(value)
        for old in entry['receipts']:
            if old['request_id']==request_id:
                if old['signature']!=signature:raise FundsConflict('request_changed')
                return
        if entry['version']!=expected_version:raise FundsConflict('billing_policy_changed')
        if kind=='price':
            if load_source(ref)[3]!=expected:raise FundsConflict('provider_changed')
            if len(entry['prices'])>=200:raise FundsUnavailable('price_history_full')
            entry['prices'].append(payload)
        else:entry['budget']=payload
        entry['version']+=1
        entry['receipts']=[*entry['receipts'][-19:],{'request_id':request_id,'signature':signature}]
        value['entries']=entry
    update_store(policy_path(),mutate)
    result=read_policy()
    if kind=='price' and load_source(ref)[3]!=expected:raise FundsConflict('provider_changed')
    if kind=='budget' and result['budget']!=payload:raise FundsConflict('budget_changed_after_save')
    return result
