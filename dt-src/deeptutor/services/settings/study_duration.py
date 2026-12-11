"""Conditional, empirical study-time ranges. Never use model latency as study time."""
import asyncio,math,time
from collections import defaultdict
from decimal import Decimal,InvalidOperation,ROUND_FLOOR,ROUND_CEILING
from deeptutor.services.config.model_catalog import get_model_catalog_service
from deeptutor.services.model_selection.runtime import resolve_llm_config_for_selection
from deeptutor.services.llm.billing_identity import transport_identity
from deeptutor.services.llm.billing_prices import select_price,decimal_amount
from deeptutor.services.llm.study_cost_context import route_revision
from deeptutor.services.llm.exceptions import LLMConfigError
from .billing_report import ledger_rows
from .provider_funds import view as funds_view
from .provider_funds_store import FundsUnavailable
from .study_duration_policy import read_policy,CAPABILITIES
from .billing_policy import read_policy as read_billing_policy

MIN_SAMPLES=3
LOOKBACK=30*86400
MAX_TASKS=200
MANUAL_MAX_AGE=86400
REFERENCE_PACE={'tasks_per_hour_min':'5','tasks_per_hour_max':'10'}

def selected_context(profile_id,model_id,catalog=None):
    catalog=catalog if catalog is not None else get_model_catalog_service().load()
    try:
        profile=next(p for p in catalog['services']['llm']['profiles'] if p['id']==profile_id)
        model=next(m for m in profile['models'] if m['id']==model_id)
    except (KeyError,StopIteration,TypeError):raise ValueError('model_unavailable') from None
    try:config=resolve_llm_config_for_selection({'profile_id':profile_id,'model_id':model_id})
    except LLMConfigError:raise ValueError('model_unavailable') from None
    identity=transport_identity(config)
    ref=model.get('provider_ref') or profile.get('provider_ref') or ({'connection_id':profile['connection_id']} if profile.get('connection_id') else {'service':'llm','profile_id':profile_id})
    return {'profile_id':profile_id,'model_id':model_id,'model':config.model,'name':str(model.get('name') or config.model)[:160],
            'identity':identity,'ref':ref,'route_revision':route_revision(catalog)}

def targets(catalog):
    return [{'profile_id':p['id'],'model_id':m['id'],'name':str(m.get('name') or m['model'])[:160],
             'profile_name':str(p.get('name') or p['id'])[:160],'model':m['model']}
            for p in catalog.get('services',{}).get('llm',{}).get('profiles',[]) for m in p.get('models',[])]

def _number(value):
    return value if type(value) in (int,float) and math.isfinite(value) else None

def funding(context,kind,currency,now):
    value=funds_view(context['ref'])
    identity=context['identity']
    if value['connection_revision']!=identity.get('connection_revision') or value['provider_id']!=identity.get('provider_id'):
        return None,'provider_identity_unknown'
    official=value.get('official')
    if (official and not official.get('stale') and official.get('provider_available') is False) or (value.get('attempt') or {}).get('authentication')=='rejected':
        return None,'provider_unavailable'
    if kind=='official_balance':
        if not official:return None,'balance_missing'
        if official.get('stale'):return None,'balance_expired'
        amounts=[r for r in official.get('amounts',[]) if r.get('kind')=='account_balance' and r.get('currency')==currency]
        if not amounts:return None,'balance_currency_or_kind_mismatch'
        if len(amounts)!=1:raise FundsUnavailable('ambiguous_balance')
        record={**official,'amount':amounts[0]['amount'],'currency':currency,'source':'official_balance'}
    else:
        record=value.get('snapshot')
        if record is None:return None,'balance_missing'
        if record.get('stale'):return None,'balance_expired'
        if record.get('currency')!=currency:return None,'balance_currency_or_kind_mismatch'
        record={**record,'source':'manual_snapshot'}
    try:
        amount=Decimal(str(record['amount']))
        observed,expires=record['observed_at'],record['expires_at']
        if not amount.is_finite() or abs(amount)>Decimal('1000000000000') or _number(observed) is None or _number(expires) is None:raise ValueError('balance')
    except (KeyError,ValueError,TypeError,InvalidOperation):raise FundsUnavailable('invalid_balance') from None
    if observed>now:return None,'balance_time_unconfirmed'
    if expires<=now or now-observed>MANUAL_MAX_AGE:return None,'balance_expired'
    return {'source':record['source'],'amount':str(max(Decimal(0),amount)),'currency':currency,'observed_at':observed,'source_version':value['version'],
            'expires_at':min(expires,observed+MANUAL_MAX_AGE)},None

def remaining_funds(balance,rows,identity):
    low=high=Decimal(0);count=0;problems=[];observed=balance['observed_at']
    for row in rows:
        # Same key through another saved connection is the same funding source.
        credential=row.get('credential_revision')
        if credential and credential!=identity['credential_revision']:continue
        started=row['started_at'];finished=_number(row.get('finished_at'))
        if finished is None:
            duration=_number(row.get('duration_seconds'))
            if duration is not None and duration>=0:finished=started+duration
        if started<observed:
            if row['status']=='unconfirmed' or finished is None or finished>observed:
                problems.append('balance_overlaps_call')
            continue
        if not credential or row['cost'] is None or row['status']=='unconfirmed':
            problems.append('spending_since_balance_unknown');continue
        if row['cost']['currency']!=balance['currency']:
            problems.append('spending_currency_mismatch');continue
        low+=Decimal(row['cost']['lower']);high+=Decimal(row['cost']['upper']);count+=1
    amount=Decimal(balance['amount'])
    return {'lower':str(max(Decimal(0),amount-high)),'upper':str(max(Decimal(0),amount-low)),
            'spending_lower':str(low),'spending_upper':str(high),'priced_calls_since_observation':count},sorted(set(problems))

def collect_groups(rows,context,plan):
    grouped=defaultdict(list);legacy=0
    for row in rows:
        if row.get('session_id') and row.get('turn_id'):grouped[(row['session_id'],row['turn_id'])].append(row)
        if row.get('profile_id')==context['profile_id'] and row.get('model_id')==context['model_id'] and not row.get('study_context'):legacy+=1
    result={}
    for key,calls in grouped.items():
        seeds=[r for r in calls if r.get('profile_id')==context['profile_id'] and r.get('model_id')==context['model_id'] and (r.get('study_context') or {}).get('route_revision')==context['route_revision']]
        if not seeds:continue
        if plan.get('material_id') and not any(r.get('material_id')==plan['material_id'] for r in seeds):continue
        workspaces={r['study_context']['workspace_id'] for r in seeds}
        if len(workspaces)!=1:continue
        result[(*key,next(iter(workspaces)))]=calls
    return result,legacy

async def task_outcomes(groups):
    from deeptutor.services.workspace.context import workspace_context
    from deeptutor.services.session import get_session_store
    result={};scopes=defaultdict(list)
    for key in groups:scopes[key[2]].append(key)
    for workspace,keys in scopes.items():
        try:
            with workspace_context(workspace):
                store=get_session_store()
                for start in range(0,len(keys),20):
                    batch=keys[start:start+20]
                    turns=await asyncio.gather(*(store.get_turn(k[1]) for k in batch),return_exceptions=True)
                    for key,turn in zip(batch,turns):
                        result[key]=turn if isinstance(turn,dict) and turn.get('session_id')==key[0] else None
        except Exception:
            for key in keys:result[key]=None
    return result

def sample_costs(groups,outcomes,context,plan,now):
    costs=[];failed_low=failed_high=Decimal(0);failed_tasks=failed_calls=0;problems=[];excluded=0
    current_prices={}
    identity=context['identity']
    for key,calls in groups.items():
        outcome=outcomes.get(key)
        if not outcome:problems.append('task_completion_unconfirmed');continue
        if outcome.get('capability')!=plan['capability']:excluded+=1;continue
        if outcome.get('status') not in ['completed','failed','cancelled']:
            problems.append('tasks_in_progress');continue
        created,finished=_number(outcome.get('created_at')),_number(outcome.get('finished_at'))
        if created is None or finished is None or created<now-LOOKBACK or finished>now:
            problems.append('task_boundary_unconfirmed');continue
        if any((r.get('study_context') or {}).get('route_revision')!=context['route_revision'] for r in calls):
            problems.append('sample_route_mixed');continue
        if any(r.get('credential_revision')!=identity['credential_revision'] or r.get('provider_id')!=identity['provider_id'] or r.get('connection_revision')!=identity['connection_revision'] for r in calls):
            problems.append('multiple_funding_sources');continue
        low=high=Decimal(0);valid=True
        for row in calls:
            if row['cost'] is None or row['status'] not in ['completed','failed','interrupted']:
                problems.append('sample_cost_unknown');valid=False;continue
            if row['cost']['currency']!=plan['currency']:
                problems.append('sample_currency_mismatch');valid=False;continue
            model=row['model']
            if model not in current_prices:current_prices[model]=select_price(identity,model,now)
            price,_=current_prices[model]
            if not price or not row.get('price_snapshot') or price['price_id']!=row['price_snapshot']['price_id']:
                problems.append('sample_price_changed');valid=False;continue
            low+=Decimal(row['cost']['lower']);high+=Decimal(row['cost']['upper'])
            failed_calls+=row['status'] in ['failed','interrupted']
        if not valid:continue
        if outcome['status']=='completed':costs.append((low,high))
        else:failed_tasks+=1;failed_low+=low;failed_high+=high
    count=len(costs)
    summary={'completed_tasks':count,'failed_or_cancelled_tasks':failed_tasks,'failed_or_interrupted_calls':failed_calls,
             'excluded_other_task_kinds':excluded,'minimum_required':MIN_SAMPLES,'cost_lower':None,'cost_upper':None,
             'failed_task_cost_lower':str(failed_low),'failed_task_cost_upper':str(failed_high),'confidence':'preliminary' if count<10 else 'observed_range',
             'prices_valid_until':min((p[0]['expires_at'] for p in current_prices.values() if p[0]),default=now)}
    if count:
        # Failed tasks are not free; spread their whole cost across successful tasks.
        summary.update(cost_lower=str(min(x[0] for x in costs)+failed_low/count),cost_upper=str(max(x[1] for x in costs)+failed_high/count))
    if count<MIN_SAMPLES:problems.append('samples_insufficient')
    return summary,sorted(set(problems))

def load_inputs():
    now=time.time();catalog=get_model_catalog_service().load();policy=read_policy();plan=policy['plan']
    revision=route_revision(catalog);options=targets(catalog)
    context=None
    try:
        if plan:profile_id,model_id=plan['profile_id'],plan['model_id']
        else:
            from deeptutor.services.llm.config import get_llm_config
            config=get_llm_config();profile_id,model_id=config.profile_id,config.model_id
        context=selected_context(profile_id,model_id,catalog)
    except (ValueError,KeyError,TypeError,LLMConfigError):pass
    criteria={**(plan or {'capability':'immersive_reading','material_id':'','currency':'CNY','funding_source':'official_balance'}),**REFERENCE_PACE}
    if context:criteria.update(profile_id=context['profile_id'],model_id=context['model_id'])
    result={'schema_version':1,'generated_at':now,'context_revision':revision,'policy':policy,'targets':options,'capabilities':list(CAPABILITIES),
            'default_target':{k:context[k] for k in ['profile_id','model_id']} if context else None,
            'status':'insufficient_data','estimate':None,'reasons':[],'balance':None,'remaining_funds':None,'current_price':None,'sample':None,
            'lookback_days':30,'minimum_samples':MIN_SAMPLES,'valid_until':now+60,'scope':'selected_completed_turn_tasks_one_funding_source',
            'effective_plan':criteria,'pace_assumption':{'source':'preset',**REFERENCE_PACE},
            'amounts_are_estimates':True,'provider_confirmed_charges':False,'uses_model_latency_as_study_time':False,
            'price_policy_version':read_billing_policy()['version']}
    if plan and plan['route_revision']!=revision:result['reasons'].append('route_changed')
    if context is None:
        result['reasons'].append('model_unavailable');return result,None,criteria,[],{}
    identity=context['identity']
    if not all(identity.get(k) for k in ['provider_id','connection_revision','credential_revision']):
        result['reasons'].append('provider_identity_unknown');return result,context,criteria,[],{}
    price,reason=select_price(identity,context['model'],now)
    result['current_price']=price
    if not plan and price:criteria['currency']=price['currency']
    if not price:result['reasons'].append(reason or 'price_missing')
    elif price['currency']!=criteria['currency']:result['reasons'].append('price_currency_mismatch')
    balance,reason=funding(context,criteria['funding_source'],criteria['currency'],now)
    # An existing manual observation is an explicit source, never a fabricated balance.
    if not plan and reason in {'balance_missing','balance_expired','balance_currency_or_kind_mismatch'}:
        manual,manual_reason=funding(context,'manual_snapshot',criteria['currency'],now)
        if manual is not None and manual_reason is None:
            balance,reason=manual,None;criteria['funding_source']='manual_snapshot'
    result['balance']=balance
    if reason:result['reasons'].append(reason)
    rows=ledger_rows(now-LOOKBACK,now)
    if balance:
        result['remaining_funds'],problems=remaining_funds(balance,rows,identity)
        result['reasons'].extend(problems)
        result['valid_until']=min(result['valid_until'],balance['expires_at'])
    if price:result['valid_until']=min(result['valid_until'],price['expires_at'])
    groups,legacy=collect_groups(rows,context,criteria)
    result['legacy_calls_excluded']=legacy
    if len(groups)>MAX_TASKS:
        result['reasons'].append('sample_range_too_large');groups={}
    return result,context,criteria,rows,groups

def calculate_interval(balance,sample,plan):
    low_cost,high_cost=Decimal(sample['cost_lower']),Decimal(sample['cost_upper'])
    if low_cost<=0 or high_cost<=0:return None,'zero_cost_sample'
    slow,fast=Decimal(plan['tasks_per_hour_min']),Decimal(plan['tasks_per_hour_max'])
    low=Decimal(balance['lower'])/(high_cost*fast)
    high=Decimal(balance['upper'])/(low_cost*slow)
    if high>Decimal('1000000'):return None,'duration_range_too_large'
    return {'hours_lower':format(low.quantize(Decimal('.01'),rounding=ROUND_FLOOR),'f'),
            'hours_upper':format(high.quantize(Decimal('.01'),rounding=ROUND_CEILING),'f'),
            'hourly_cost_lower':str(low_cost*slow),'hourly_cost_upper':str(high_cost*fast),
            'currency':plan['currency'],'method':'observed_task_range_plus_failed_task_cost_per_success'},None

async def forecast():
    result,context,plan,rows,groups=await asyncio.to_thread(load_inputs)
    if context and groups:
        outcomes=await task_outcomes(groups)
        sample,problems=await asyncio.to_thread(sample_costs,groups,outcomes,context,plan,result['generated_at'])
        result['sample']=sample;result['reasons'].extend(problems)
        result['valid_until']=min(result['valid_until'],sample['prices_valid_until'])
    else:
        result['sample']={'completed_tasks':0,'minimum_required':MIN_SAMPLES,'cost_lower':None,'cost_upper':None,'failed_or_cancelled_tasks':0,'failed_or_interrupted_calls':0}
        result['reasons'].append('samples_insufficient')
    # A price/route edit during the read cannot turn a stale cohort into a forecast.
    if route_revision()!=result['context_revision']:result['reasons'].append('route_changed')
    if read_policy()['version']!=result['policy']['version'] or read_billing_policy()['version']!=result['price_policy_version']:
        result['reasons'].append('evidence_changed')
    if result['balance'] and context:
        from .provider_funds_store import read_store,store_path,entry_for
        identity=context['identity']
        entry=entry_for(read_store(store_path()),identity['provider_id'],identity['connection_revision'])
        if entry['version']!=result['balance']['source_version']:result['reasons'].append('evidence_changed')
    if time.time()>=result['valid_until']:result['reasons'].append('estimate_expired')
    result['reasons']=list(dict.fromkeys(result['reasons']))
    if not result['reasons']:
        result['estimate'],reason=calculate_interval(result['remaining_funds'],result['sample'],plan)
        if reason:result['reasons'].append(reason)
        else:result['status']='ready'
    return result
