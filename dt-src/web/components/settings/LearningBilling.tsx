'use client';
import {useEffect,useRef,useState} from 'react';
import {useTranslation} from 'react-i18next';
import {fetchBill,fetchBillingPolicy,fetchBudgetStatus,costText,budgetMessage,type BillReport,type BillingPolicy,type BudgetStatus} from '@/lib/billing';
import {inputClass,selectClass,subPanelClass} from './shared';
import {registryButton} from './RegistryControls';
import BillingPolicyEditor from './BillingPolicyEditor';
import {RECOVERY_PRINCIPAL_CHANGED} from '@/lib/recovery-principal';
import {useModelSetupAccess} from '@/hooks/useModelSetupAccess';
import {resolveCacheDisplay} from '@/features/chat/messages/usage-summary';

const groups=[['task_kind','Purpose'],['model','Model'],['material_id','Textbook'],['session_id','Session'],['provider_id','Provider'],['day','Date']];
const filters=[['task_kind','Purpose'],['model','Model'],['material_id','Textbook'],['session_id','Session'],['provider_id','Provider'],['status','Call outcome']];
const reasons:Record<string,string>={historical_price_unknown:'Historical price unknown',price_missing:'Price unavailable',price_expired:'Price expired',transport_unknown:'Provider identity unknown',pricing_unavailable:'Pricing could not be read',usage_estimated:'Token usage estimated; monetary cost unknown',cache_usage_unknown:'Cache usage unknown',usage_invalid:'Usage could not be verified',price_incomplete:'Price incomplete',outcome_unconfirmed:'Call outcome unconfirmed'};
const outcomes:Record<string,string>={completed:'Call completed',failed:'Call failed',interrupted:'Call interrupted',unconfirmed:'Call outcome unconfirmed'};
export default function LearningBilling(){
  const access=useModelSetupAccess();
  return access ? <AccountBill key={access.owner+":"+access.admin} admin={access.admin}/> : null;
}
function AccountBill({admin}:{admin:boolean}){
  const {t,i18n}=useTranslation();
  const [month,setMonth]=useState(()=>{const date=new Date();return`${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}`;});
  const timezone=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
  const [group,setGroup]=useState('task_kind'),[chosen,setChosen]=useState<Record<string,string>>({}),[offset,setOffset]=useState(0),[version,setVersion]=useState(0);
  const [data,setData]=useState<BillReport|null>(null),[policy,setPolicy]=useState<BillingPolicy|null>(null),[budget,setBudget]=useState<BudgetStatus|null>(null);
  const [busy,setBusy]=useState(true),[error,setError]=useState(''),[exporting,setExporting]=useState(false);
  const exportAbort=useRef<AbortController|null>(null);
  const activeRequest=useRef<AbortController|null>(null);
  const params=new URLSearchParams({month,timezone,group_by:group,offset:String(offset),...Object.fromEntries(Object.entries(chosen).filter(([,v])=>v))});
  const query=params.toString();
  useEffect(()=>{
    const abort=new AbortController();activeRequest.current=abort;setBusy(true);setError('');setData(null);
    Promise.all([fetchBill(new URLSearchParams(query),abort.signal),admin ? fetchBillingPolicy(abort.signal) : null,fetchBudgetStatus(abort.signal)]).then(([bill,settings,notice])=>{
      if(!abort.signal.aborted){setData(bill);setPolicy(settings);setBudget(notice);}
    }).catch(()=>{if(!abort.signal.aborted)setError('Billing data could not be loaded. Saved values were not replaced.');}).finally(()=>{if(!abort.signal.aborted)setBusy(false);});
    return()=>abort.abort();
  },[admin,query,version]);
  useEffect(()=>()=>exportAbort.current?.abort(),[]);
  useEffect(()=>{
    const reset=()=>{activeRequest.current?.abort();exportAbort.current?.abort();setData(null);setPolicy(null);setBudget(null);setVersion(v=>v+1);};
    window.addEventListener(RECOVERY_PRINCIPAL_CHANGED,reset);
    return()=>window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED,reset);
  },[]);
  async function download(){
    if(exporting)return;
    const abort=new AbortController();exportAbort.current=abort;setExporting(true);
    try{
      const all=new URLSearchParams(query);all.set('export','true');all.set('offset','0');
      const value=await fetchBill(all,abort.signal);if(abort.signal.aborted)return;
      const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));
      const a=document.createElement('a');a.href=url;a.download=`lucern-bill-${month}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch{if(!abort.signal.aborted)setError('Billing export failed. Please retry.');}finally{if(!abort.signal.aborted)setExporting(false);}
  }
  const when=(stamp:number)=>new Date(stamp*1000).toLocaleString(i18n?.language);
  const fmtCount=(v?:number|null)=>typeof v==='number'?v.toLocaleString(i18n?.language):'—';
  const formatCachedTokens=(tokens:Record<string,number|null>)=>{
    const cacheRead=tokens.cache_read_input_tokens;
    const rawImplicit=tokens.implicit_cache_supported as number|boolean|null|undefined;
    const implicitSupported=rawImplicit===1||rawImplicit===true?true:rawImplicit===0||rawImplicit===false?false:null;
    const cacheState=resolveCacheDisplay({
      cache_read_input_tokens:cacheRead,
      cache_hit_rate:typeof cacheRead==='number'&&typeof tokens.prompt_tokens==='number'&&tokens.prompt_tokens>0?cacheRead/tokens.prompt_tokens:cacheRead===0?0:null,
      cache_reported_calls:cacheRead!=null?1:0,
      implicit_cache_supported:implicitSupported,
    });
    if(cacheState.kind==='cold_miss'){
      return `${fmtCount(cacheRead??0)} (${t('usage.coldCacheShort',{defaultValue:'Warming'})})`;
    }
    return fmtCount(cacheRead);
  };
  const summary=data?.summary;
  return <section aria-label={t('Learning spending')} className="mb-8 space-y-4 border-b border-[var(--border)] pb-8">
    <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-lg font-medium">{t('Learning spending')}</h2><button type="button" disabled={busy} className={`${registryButton} min-h-11`} onClick={()=>setVersion(v=>v+1)}>{t('Refresh bill')}</button></div>
    <p className="text-sm leading-relaxed text-[var(--muted-foreground)]">{t('Estimates use the price snapshot saved before each call. They are not provider-confirmed charges. Unknown costs remain unknown; currencies are never added together.')}</p>

    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><label className="text-sm">{t('Billing month')}<input type="month" className={inputClass} value={month} onChange={e=>{if(e.target.value){setMonth(e.target.value);setOffset(0);}}}/></label><label className="text-sm">{t('Group spending by')}<select className={selectClass} value={group} onChange={e=>setGroup(e.target.value)}>{groups.map(([key,label])=><option key={key} value={key}>{t(label)}</option>)}</select></label>{filters.map(([key,label])=><label key={key} className="text-sm">{t(label)}<select className={selectClass} value={chosen[key]??''} onChange={e=>{setChosen({...chosen,[key]:e.target.value});setOffset(0);}}><option value="">{t('All')}</option>{(data?.filters[key]??(chosen[key]?[chosen[key]]:[])).map(v=><option key={v} value={v}>{key==='task_kind'&&v==='free_learning_gateway'?t('Local free model gateway'):v}</option>)}</select></label>)}</div>
    <p className="text-xs">{t('Billing timezone')}: {timezone}</p>
    {busy&&<p role="status">{t('Loading bill…')}</p>}{error&&<p role="alert" className="text-sm text-[var(--destructive)]">{t(error)}</p>}
    {data&&summary&&<>
      <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{[['Recorded calls',summary.total_calls],['Recorded tokens',summary.total_tokens],['Unpriced calls',summary.unknown_cost_calls],['Pending calls',summary.pending_calls]].map(([label,value])=><div key={label} className={`${subPanelClass} p-3`}><dt className="text-xs">{t(String(label))}</dt><dd className="mt-1 text-xl tabular-nums">{value}</dd></div>)}</dl>
      <div className={`${subPanelClass} space-y-2 p-4`}><h3 className="font-medium">{t('Estimated spending by currency')}</h3>{summary.currencies.length?summary.currencies.map(cost=><p className="break-words tabular-nums" key={cost.currency}>{costText(cost)} · {cost.priced_calls} {t('Priced calls')}</p>):<p>{t('No priced amount available.')}</p>}<p className="text-xs">{t('Failed, interrupted and retry attempts remain in the bill. Reasoning tokens are included in output; cached tokens are separated from regular input.')}</p></div>
      {summary.total_calls===0&&<p>{t('No durable call records in this period.')}</p>}
      <p className="text-xs leading-relaxed">{t('Older session-only usage and external provider spending are outside this bill. Historical records without a price snapshot are not retroactively repriced.')}</p>
      {data.groups.length>0&&<details><summary className="cursor-pointer py-2">{t('Spending breakdown')}</summary><ul className="space-y-2 text-sm">{data.groups.map(row=><li key={row.key??'unknown'} className="break-words">{group==='task_kind'&&row.key==='free_learning_gateway'?t('Local free model gateway'):row.key??t('Unassigned')} · {row.summary.total_calls} {t('Recorded calls')} · {row.summary.currencies.map(costText).join(' / ')||'—'} · {t('Unpriced calls')}: {row.summary.unknown_cost_calls}</li>)}</ul></details>}
      <div className="overflow-x-auto rounded-lg border border-[var(--border)]" tabIndex={0} role="region" aria-label={t('Call-by-call bill')}><table className="w-full min-w-[680px] text-left text-sm"><thead><tr>{['Date','Purpose','Model','Call outcome','Estimated cost / price snapshot'].map(label=><th scope="col" key={label} className="border-b border-[var(--border)] p-3 font-medium">{t(label)}</th>)}</tr></thead><tbody>{data.rows.map(row=><tr key={row.call_id} className="align-top"><td className="border-b border-[var(--border)] p-3">{when(row.started_at)}</td><td className="break-all border-b border-[var(--border)] p-3">{row.task_kind==='free_learning_gateway'?t('Local free model gateway'):row.task_kind}</td><td className="max-w-52 break-all border-b border-[var(--border)] p-3">{row.model??'—'}</td><td className="border-b border-[var(--border)] p-3">{t(outcomes[row.status]??'Not verified')}</td><td className="border-b border-[var(--border)] p-3"><p className="tabular-nums">{costText(row.cost)}</p>{!row.cost&&<p className="text-xs">{t(reasons[row.cost_reason??'']??'Price unavailable')}</p>}<details className="mt-2 text-xs"><summary className="cursor-pointer">{t('Call and price details')}</summary><p className="mt-2 break-all">{t('Call ID')}: {row.call_id}<br/>{t('Session')}: {row.session_id??'—'}<br/>{t('Textbook')}: {row.material_id??'—'}</p>{row.selected_model && row.selected_model !== row.model && <p>{t('Originally selected model')} · {row.selected_model}</p>}{row.reported_model && row.reported_model !== row.model && <p>{t('Model reported by provider')} · {row.reported_model}</p>}{row.tokens&&<p className="tabular-nums">{t('Input tokens')}: {fmtCount(row.tokens.prompt_tokens)} · {t('Output tokens')}: {fmtCount(row.tokens.completion_tokens)} · {t('Cached tokens')}: {formatCachedTokens(row.tokens)} · {t('Reasoning tokens')}: {fmtCount(row.tokens.reasoning_tokens)}</p>}{row.price_snapshot&&<div className="mt-2 space-y-1 break-all"><p>{t('Price version')}: {row.price_snapshot.price_id}</p><p>{t(row.price_snapshot.source==='user_price'?'User-entered price':'Official published price')} · {when(row.price_snapshot.observed_at)}</p><p>{t('Rates per 1M tokens')}: {Object.entries(row.price_snapshot.rates).map(([key,rate])=>`${t(({input:'Uncached input',output:'Output tokens',cache_read:'Cached read',cache_write:'Cache write'} as Record<string,string>)[key])}: ${rate?.join(' – ')??'—'}`).join(' · ')}</p>{row.price_snapshot.source_url&&<a className="underline" target="_blank" rel="noopener noreferrer" href={row.price_snapshot.source_url}>{t('Price source')}</a>}</div>}</details></td></tr>)}</tbody></table></div>
      <div className="flex flex-wrap gap-2"><button type="button" className={`${registryButton} min-h-11`} disabled={offset===0||busy} onClick={()=>setOffset(Math.max(0,offset-50))}>{t('Previous page')}</button><button type="button" className={`${registryButton} min-h-11`} disabled={!data.has_more||busy} onClick={()=>setOffset(offset+50)}>{t('Next page')}</button><button type="button" disabled={exporting||busy} className={`${registryButton} min-h-11`} onClick={()=>void download()}>{t('Export filtered bill (JSON)')}</button></div>
    </>}
    {summary?.cache_read_savings?.map(value => <p key={value.currency} className="text-sm">{i18n.language.startsWith("zh") ? "已报告缓存读取的预计节省" : t("Estimated savings from reported cache reads")} · {costText(value)}</p>)}
    {budget&&<div role={['estimated_exceeded','possibly_exceeded','estimated_near_limit','possibly_near_limit'].includes(budget.status)?'status':undefined} className={`${subPanelClass} space-y-1 p-4`}><h3 className="font-medium">{t('Monthly budget reminder')}</h3><p className="text-sm">{t(budgetMessage[budget.status]??'Budget status unavailable.')}</p>{budget.budget&&<><p className="text-sm">{budget.month} · {budget.budget.currency} {budget.lower} – {budget.upper} / {budget.budget.amount} · {budget.budget.timezone}</p><p className="text-xs">{t('Unpriced calls')}: {budget.unknown_cost_calls} · {t('Pending calls')}: {budget.pending_calls}</p></>}</div>}
    {policy&&<BillingPolicyEditor policy={policy} onSaved={()=>setVersion(v=>v+1)}/>}
  </section>;
}
