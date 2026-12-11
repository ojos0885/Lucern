'use client';
import {useEffect,useRef,useState} from 'react';
import {useTranslation} from 'react-i18next';
import {apiFetch} from '@/shared/api/client';
import {BillingError,saveBudget,savePrice,type BillingPolicy,type Budget,type PriceInput} from '@/lib/billing';
import {randomUuid} from '@/lib/random-uuid';
import {flattenModels,modelProvider, type RegistryModelRow} from '@/lib/provider-registry';
import type {Catalog,ProviderRef} from '@/lib/model-catalog-types';
import {getProviderFunds} from '@/lib/provider-funds';
import {inputClass,selectClass,subPanelClass} from './shared';
import {registryButton} from './RegistryControls';

type Target={key:string;label:string;model:string;ref:ProviderRef};
const currencies=['CNY','USD','EUR','GBP','JPY','HKD'];
const stampInput=(stamp:number)=>new Date(stamp*1000-new Date().getTimezoneOffset()*60000).toISOString().slice(0,16);
export default function BillingPolicyEditor({policy,onSaved}:{policy:BillingPolicy;onSaved:()=>void}){
  const {t}=useTranslation();
  const [mode,setMode]=useState<'budget'|'price'|null>(null);
  const [base,setBase]=useState(policy.version);
  const [budget,setBudget]=useState<Budget>(policy.budget??{amount:'',currency:'CNY',threshold_percent:80,hard_stop:false,timezone:Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC'});
  const [targets,setTargets]=useState<Target[]>([]),[selected,setSelected]=useState('');
  const [revision,setRevision]=useState('');
  const [price,setPrice]=useState({currency:'CNY',input:'',output:'',cache_read:'',cache_write:'',source_url:'',observed:stampInput(Date.now()/1000),expires:stampInput(Date.now()/1000+7*86400)});
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const pending=useRef<{signature:string;id:string}|null>(null),controller=useRef<AbortController|null>(null);
  useEffect(()=>()=>controller.current?.abort(),[]);
  useEffect(()=>{
    if(mode!=='price')return;
    const abort=new AbortController();
    apiFetch('/api/settings/catalog',{signal:abort.signal,skipAuthRedirect:true}).then(async response=>{
      if(!response.ok)throw new BillingError(response.status);
      const catalog=(await response.json()).catalog as Catalog;
      const rows=flattenModels(catalog,['llm','task']).flatMap((row:RegistryModelRow)=>{
        const provider=modelProvider(catalog,row.service,row.profile,row.model);
        return row.model&&provider?[{key:row.key,label:`${provider.name} · ${row.model.name}`,model:row.model.model,ref:provider.ref}]:[];
      });
      if(!abort.signal.aborted)setTargets(rows);
    }).catch(()=>{if(!abort.signal.aborted)setError('Billing data could not be loaded. Saved values were not replaced.');});
    return()=>abort.abort();
  },[mode]);
  useEffect(()=>{
    setRevision('');
    const target=targets.find(v=>v.key===selected);if(!target)return;
    const abort=new AbortController();
    getProviderFunds(target.ref,abort.signal).then(value=>{if(!abort.signal.aborted)setRevision(value.connection_revision);}).catch(()=>{if(!abort.signal.aborted)setError('Billing data could not be loaded. Saved values were not replaced.');});
    return()=>abort.abort();
  },[selected,targets]);
  function begin(next:'budget'|'price'){
    setMode(next);setBase(policy.version);setError('');setNotice('');pending.current=null;
    if(next==='budget')setBudget(policy.budget??{amount:'',currency:'CNY',threshold_percent:80,hard_stop:false,timezone:Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC'});
  }
  async function save(clear=false){
    if(busy||!mode)return;
    let record:Budget|PriceInput|null=budget;
    if(mode==='budget'&&clear)record=null;
    if(mode==='price'){
      const target=targets.find(v=>v.key===selected);if(!target||!revision)return;
      const rates=Object.fromEntries(['input','output','cache_read','cache_write'].map(k=>{const v=price[k as 'input'];return[k,v?[v,v]:null];})) as PriceInput['rates'];
      const observed=new Date(price.observed).getTime()/1000,expires=new Date(price.expires).getTime()/1000;
      if(!rates.input||!rates.output||!Number.isFinite(observed)||!Number.isFinite(expires)||expires<=Date.now()/1000){setError('Enter valid prices and an expiry time.');return;}
      record={ref:target.ref,connection_revision:revision,model:target.model,currency:price.currency,source_url:price.source_url,observed_at:observed,expires_at:expires,rates};
    }
    const signature=JSON.stringify({mode,record,base});
    if(pending.current?.signature!==signature)pending.current={signature,id:randomUuid()};
    const abort=new AbortController();controller.current=abort;setBusy(true);setError('');
    try{
      if(mode==='budget')await saveBudget(base,pending.current.id,record as Budget|null,abort.signal);
      else await savePrice(base,pending.current.id,record as PriceInput,abort.signal);
      if(abort.signal.aborted)return;
      setMode(null);pending.current=null;setNotice('Billing settings saved and confirmed.');onSaved();
      window.dispatchEvent(new Event('deeptutor:billing-policy-changed'));
    }catch(failure){if(!abort.signal.aborted)setError(failure instanceof BillingError&&failure.status===409?'Billing settings changed. Reload, compare, and keep your draft.':'Billing settings could not be confirmed. Your draft is retained.');}
    finally{if(!abort.signal.aborted)setBusy(false);}
  }
  return <section id="learning-prices" className={`${subPanelClass} space-y-3 p-4`} aria-label={t('Prices and budget reminders')}>
    <h3 className="font-medium">{t('Prices and budget reminders')}</h3>
    <p className="text-sm leading-relaxed">{t('Monthly estimates use the budget currency. Local models remain available after a hard stop.')}</p>
    {!mode&&<div className="flex flex-wrap gap-2"><button type="button" className={`${registryButton} min-h-11`} onClick={()=>begin('budget')}>{t('Set monthly budget reminder')}</button><button type="button" className={`${registryButton} min-h-11`} onClick={()=>begin('price')}>{t('Record model prices')}</button></div>}
    {error&&<p role="alert" className="text-sm text-[var(--destructive)]">{t(error)}</p>}{notice&&<p role="status" className="text-sm">{t(notice)}</p>}
    {mode&&<form className="space-y-3" onSubmit={e=>{e.preventDefault();void save();}}>
      <fieldset disabled={busy} className="grid gap-3 sm:grid-cols-2">
        {mode==='budget'?<>
          <label>{t('Monthly budget')}<input className={inputClass} inputMode="decimal" required value={budget.amount} onChange={e=>setBudget({...budget,amount:e.target.value})}/></label>
          <label>{t('Currency')}<select className={selectClass} value={budget.currency} onChange={e=>setBudget({...budget,currency:e.target.value})}>{currencies.map(c=><option key={c}>{c}</option>)}</select></label>
          <label>{t('Reminder threshold (%)')}<input className={inputClass} type="number" min={10} max={100} required value={budget.threshold_percent} onChange={e=>setBudget({...budget,threshold_percent:Number(e.target.value)})}/></label>
          <label className="flex items-center gap-2 sm:col-span-2"><input type="checkbox" checked={budget.hard_stop === true}
            onChange={event => setBudget({ ...budget, hard_stop: event.target.checked })} />{t('Stop paid calls at the monthly budget')}</label>
          <label>{t('Budget timezone')}<input className={inputClass} required value={budget.timezone} onChange={e=>setBudget({...budget,timezone:e.target.value})}/></label>
        </>:<>
          <label className="sm:col-span-2">{t('Saved model and provider')}<select className={selectClass} required value={selected} onChange={e=>setSelected(e.target.value)}><option value="">{t('Select a model')}</option>{targets.map(target=><option value={target.key} key={target.key}>{target.label}</option>)}</select></label>
          <label>{t('Currency')}<select className={selectClass} value={price.currency} onChange={e=>setPrice({...price,currency:e.target.value})}>{currencies.map(c=><option key={c}>{c}</option>)}</select></label>
          {(['input','output','cache_read','cache_write'] as const).map((key,index)=><label key={key}>{t(['Uncached input / 1M tokens','Output / 1M tokens','Cached read / 1M tokens','Cache write / 1M tokens'][index])}<input className={inputClass} inputMode="decimal" required={index<2} value={price[key]} onChange={e=>setPrice({...price,[key]:e.target.value})}/></label>)}
          <label>{t('Price source link (optional)')}<input className={inputClass} type="url" value={price.source_url} onChange={e=>setPrice({...price,source_url:e.target.value})}/></label>
          <label>{t('Observed at')}<input className={inputClass} type="datetime-local" required value={price.observed} onChange={e=>setPrice({...price,observed:e.target.value})}/></label>
          <label>{t('Expires at')}<input className={inputClass} type="datetime-local" required value={price.expires} onChange={e=>setPrice({...price,expires:e.target.value})}/></label>
        </>}
      </fieldset>
      {mode==='price'&&<p className="text-xs leading-relaxed">{t('User-entered flat prices apply only to future calls on this saved connection. Leave unknown cache prices blank; enter 0 only for a verified free rate.')}</p>}
      {base!==policy.version&&<div className="space-y-2"><p className="text-sm">{t('Billing settings changed. Reload, compare, and keep your draft.')}</p><button type="button" disabled={busy} className={`${registryButton} min-h-11`} onClick={()=>{setBase(policy.version);pending.current=null;}}>{t('Use loaded billing version')}</button></div>}
      <div className="flex flex-wrap gap-2"><button type="submit" className={`${registryButton} min-h-11`} disabled={busy||(mode==='price'&&!revision)}>{t(busy?'Saving billing settings…':'Save billing settings')}</button><button type="button" disabled={busy} className={`${registryButton} min-h-11`} onClick={()=>setMode(null)}>{t('Cancel')}</button>{mode==='budget'&&policy.budget&&<button type="button" className={`${registryButton} min-h-11`} disabled={busy} onClick={()=>void save(true)}>{t('Turn off budget reminders')}</button>}</div>
    </form>}
    <details><summary className="cursor-pointer py-2 text-sm">{t('Saved price versions')}</summary><div className="space-y-3 text-xs">{[...(policy.builtin_prices??[]),...policy.prices].map(p=><div key={p.price_id} className="space-y-1 break-words border-t border-[var(--border)] pt-2"><p>{p.model} · {p.currency} · {t(p.source==='user_price'?'User-entered price':'Official published price')}</p><p>{t('Price version')}: {p.price_id}</p><p>{t('Observed at')}: {new Date(p.observed_at*1000).toLocaleString()} · {t('Expires at')}: {new Date(p.expires_at*1000).toLocaleString()}</p><p>{t('Uncached input / 1M tokens')}: {p.rates.input?.join(' – ')} · {t('Output / 1M tokens')}: {p.rates.output?.join(' – ')}</p>{p.source_url&&<a className="underline" href={p.source_url} target="_blank" rel="noopener noreferrer">{t('Price source')}</a>}</div>)}</div></details>
  </section>;
}
