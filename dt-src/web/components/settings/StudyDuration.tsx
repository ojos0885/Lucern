'use client';
import {useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {useTranslation} from 'react-i18next';
import {getStudyDuration,durationReasons,type DurationReport} from '@/lib/study-duration';
import {RECOVERY_PRINCIPAL_CHANGED,recoveryPrincipal} from '@/lib/recovery-principal';
import {subPanelClass} from './shared';
import {registryButton} from './RegistryControls';
import StudyDurationPlan from './StudyDurationPlan';

export default function StudyDuration(){
  const {t,i18n}=useTranslation();const [version,setVersion]=useState(0);
  const [data,setData]=useState<DurationReport|null>(null),[settled,setSettled]=useState(-1),[failed,setFailed]=useState(false),[expired,setExpired]=useState(false);
  const busy=settled!==version,error=!busy&&failed;
  const controller=useRef<AbortController|null>(null);
  useEffect(()=>{
    const abort=new AbortController(),principal=recoveryPrincipal();controller.current=abort;
    getStudyDuration(abort.signal).then(value=>{if(!abort.signal.aborted&&principal===recoveryPrincipal()){setData(value);setFailed(false);setExpired(Date.now()/1000>=value.valid_until);}})
      .catch(()=>{if(!abort.signal.aborted)setFailed(true);}).finally(()=>{if(!abort.signal.aborted)setSettled(version);});
    return()=>abort.abort();
  },[version]);
  useEffect(()=>{
    if(!data)return;
    const timer=setTimeout(()=>setExpired(true),Math.max(0,Math.min(2147483647,data.valid_until*1000-Date.now())));
    return()=>clearTimeout(timer);
  },[data]);
  useEffect(()=>{
    function reset(){controller.current?.abort();setData(null);setFailed(false);setExpired(false);setVersion(v=>v+1);}
    function focus(){if(document.visibilityState!=='hidden')setVersion(v=>v+1);}
    window.addEventListener(RECOVERY_PRINCIPAL_CHANGED,reset);window.addEventListener('focus',focus);
    return()=>{window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED,reset);window.removeEventListener('focus',focus);};
  },[]);
  const ready=!busy&&!error&&!expired&&data?.status==='ready'&&data.estimate;
  const date=(stamp:number)=>new Date(stamp*1000).toLocaleString(i18n?.language);
  const refresh=()=>setVersion(v=>v+1);
  return <section className="mb-8 space-y-4 border-b border-[var(--border)] pb-8" aria-label={t('Estimated available study time')}>
    <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-lg font-medium">{t('Estimated available study time')}</h2><button type="button" className={`${registryButton} min-h-11`} disabled={busy} onClick={refresh}>{t('Recalculate study time')}</button></div>
    <p className="text-sm leading-relaxed text-[var(--muted-foreground)]">{t('Reference pace: 5–10 tasks per hour, including reading and thinking. Available time is estimated from your balance and comparable task costs; actual use may vary.')}</p>
    {busy&&<p role="status">{t('Checking study-time evidence…')}</p>}
    {error&&<p role="alert" className="text-sm text-[var(--destructive)]">{t('Study-time evidence could not be loaded. No zero or unlimited duration was substituted.')}</p>}
    {!busy&&!error&&expired&&<p role="status">{t('This estimate needs refreshed evidence.')}</p>}
    {ready&&<div className={`${subPanelClass} space-y-2 p-4`}><p className="text-2xl tabular-nums">{data.estimate!.hours_lower} – {data.estimate!.hours_upper} {t('hours of the selected activity')}</p><p className="text-sm">{t('Estimated model cost per study hour')}: {data.estimate!.currency} {data.estimate!.hourly_cost_lower} – {data.estimate!.hourly_cost_upper}</p><p className="text-sm">{t(data.sample?.confidence==='preliminary'?'Small sample: treat this as a preliminary range.':'Observed sample range; future tasks may cost more.')}</p></div>}
    {!busy&&!error&&data&&data.reasons.length>0&&<div className={`${subPanelClass} space-y-2 p-4`}><h3 className="font-medium">{t('More evidence is needed')}</h3><ul className="list-disc space-y-1 pl-5 text-sm">{data.reasons.map(reason=><li key={reason}>{t(durationReasons[reason]??'Study-time evidence could not be confirmed.')}</li>)}</ul></div>}
    {data&&!error&&<details className="text-sm"><summary className="cursor-pointer py-2">{t('Calculation evidence and scope')}</summary><div className="mt-2 space-y-2 break-words leading-relaxed">
      <p>{t('Evidence checked at')}: {date(data.generated_at)} · {t('Comparable completed tasks')}: {data.sample?.completed_tasks??0} / {data.minimum_samples}</p>
      <p>{t('Sample window')}: {data.lookback_days} {t('days')} · {t('Historical calls without routing evidence excluded')}: {data.legacy_calls_excluded??0}</p>
      <p>{t('Failed or cancelled tasks included')}: {data.sample?.failed_or_cancelled_tasks??0} · {t('Failed or interrupted calls included')}: {data.sample?.failed_or_interrupted_calls??0}</p>
      {data.balance&&<p>{t(data.balance.source==='official_balance'?'Official account balance':'My dated balance snapshot')}: {data.balance.currency} {data.balance.amount} · {date(data.balance.observed_at)}</p>}
      {data.remaining_funds&&<p>{t('Estimated funds after recorded spending')}: {data.balance?.currency} {data.remaining_funds.lower} – {data.remaining_funds.upper}</p>}
      {data.current_price&&<p>{t('Price version')}: {data.current_price.price_id} · {t('Expires at')}: {date(data.current_price.expires_at)}</p>}
      {data.sample?.cost_lower&&<p>{t('Observed cost per completed task')}: {data.effective_plan?.currency??data.balance?.currency} {data.sample.cost_lower} – {data.sample.cost_upper}</p>}
      <p>{t('All calls within a completed task are counted. Failed and cancelled task costs are spread across successful tasks. These are price-based estimates, not provider-confirmed deductions.')}</p>
      <p>{t('Only the selected task type and funding source are estimated. Other learning activities, remote embedding charges and spending outside this app are not predicted. The range assumes similar tasks, unchanged prices and no outside spending.')}</p>
      <p>{t('A manual balance observation must be within 24 hours and unexpired. Personal budgets and key limits are not account balances. No currencies are converted.')}</p>
    </div></details>}
    <div className="flex flex-wrap gap-3 text-sm"><Link className="underline" href="/settings#connections">{t('Update balance evidence')}</Link><a className="underline" href="#learning-prices">{t('Update price evidence')}</a></div>
    {data&&<StudyDurationPlan key={data.account_id??'local'} data={data} loading={busy||error} onSaved={refresh} onReload={refresh}/>}
  </section>;
}
