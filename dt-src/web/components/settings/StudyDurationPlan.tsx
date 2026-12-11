'use client';
import {useEffect,useRef,useState} from 'react';
import {useTranslation} from 'react-i18next';
import {DurationError,saveDurationPlan,durationTaskLabels,type DurationPlan,type DurationReport} from '@/lib/study-duration';
import {randomUuid} from '@/lib/random-uuid';
import {selectClass} from './shared';
import {registryButton} from './RegistryControls';

export default function StudyDurationPlan({data,onSaved,onReload,loading}:{data:DurationReport;onSaved:()=>void;onReload:()=>void;loading:boolean}){
  const {t}=useTranslation();const [editing,setEditing]=useState(false);
  const defaults=():DurationPlan=>({...data.effective_plan,...(data.policy.plan??{}),profile_id:data.policy.plan?.profile_id??data.default_target?.profile_id??'',model_id:data.policy.plan?.model_id??data.default_target?.model_id??'',capability:data.effective_plan?.capability??data.policy.plan?.capability??'immersive_reading',material_id:'',currency:data.effective_plan?.currency??data.policy.plan?.currency??'CNY',funding_source:data.effective_plan?.funding_source??data.policy.plan?.funding_source??'official_balance',tasks_per_hour_min:'5',tasks_per_hour_max:'10'});
  const [draft,setDraft]=useState<DurationPlan>(defaults),[base,setBase]=useState({version:data.policy.version,revision:data.context_revision});
  const [saving,setSaving]=useState(false),[message,setMessage]=useState(''),[error,setError]=useState('');
  const pending=useRef<{signature:string;id:string}|null>(null),controller=useRef<AbortController|null>(null);
  useEffect(()=>()=>controller.current?.abort(),[]);
  const key=(v:{profile_id:string;model_id:string})=>JSON.stringify([v.profile_id,v.model_id]);
  const stale=base.version!==data.policy.version||base.revision!==data.context_revision;
  function begin(){setDraft(defaults());setBase({version:data.policy.version,revision:data.context_revision});pending.current=null;setError('');setMessage('');setEditing(true);}
  async function save(clear=false){
    if(saving||loading||stale)return;
    if(!clear&&!data.targets.some(v=>key(v)===key(draft))){setError('Select a saved model');return;}
    const plan=clear?null:draft;const signature=JSON.stringify({plan,base});
    if(pending.current?.signature!==signature)pending.current={signature,id:randomUuid()};
    const abort=new AbortController();controller.current=abort;setSaving(true);setError('');
    try{
      await saveDurationPlan(base.version,base.revision,pending.current.id,plan,abort.signal);
      if(abort.signal.aborted)return;
      setEditing(false);pending.current=null;setMessage('Estimate scope saved.');onSaved();
    }catch(failure){
      if(abort.signal.aborted)return;
      if(failure instanceof DurationError&&failure.status===409){setError('Estimate scope or model routing changed. Reload and compare your selection.');onReload();}
      else setError('Estimate scope could not be confirmed. Your selection is retained.');
    }finally{if(!abort.signal.aborted)setSaving(false);}
  }
  return <div className="space-y-3">
    {!editing&&<button type="button" className={`${registryButton} min-h-11`} disabled={loading} onClick={begin}>{t('Adjust estimate scope')}</button>}
    {message&&<p role="status" className="text-sm">{t(message)}</p>}
    {editing&&<form onSubmit={e=>{e.preventDefault();void save();}} className="space-y-3">
      <p className="text-sm leading-relaxed">{t('Uses a preset of 5–10 tasks per hour, including reading and thinking. No learning-pace entry is required.')}</p>
      <fieldset disabled={saving||loading} className="grid gap-3 sm:grid-cols-2">
        <label className="text-sm">{t('Model for this estimate')}<select className={selectClass} value={key(draft)} onChange={e=>{const target=data.targets.find(v=>key(v)===e.target.value);if(target)setDraft({...draft,profile_id:target.profile_id,model_id:target.model_id});}}><option value="">{t('Select a saved model')}</option>{data.targets.map(v=><option key={key(v)} value={key(v)}>{v.profile_name} · {v.name}</option>)}</select></label>
        <label className="text-sm">{t('Type of learning task')}<select className={selectClass} value={draft.capability} onChange={e=>setDraft({...draft,capability:e.target.value,material_id:''})}>{data.capabilities.map(v=><option key={v} value={v}>{t(durationTaskLabels[v]??'Learning task')}</option>)}</select></label>
        <label className="text-sm">{t('Balance source for this estimate')}<select className={selectClass} value={draft.funding_source} onChange={e=>setDraft({...draft,funding_source:e.target.value})}><option value="official_balance">{t('Official account balance')}</option><option value="manual_snapshot">{t('My dated balance snapshot')}</option></select></label>
        <label className="text-sm">{t('Currency')}<select className={selectClass} value={draft.currency} onChange={e=>setDraft({...draft,currency:e.target.value})}>{['CNY','USD','EUR','GBP','JPY','HKD'].map(v=><option key={v}>{v}</option>)}</select></label>
      </fieldset>
      {stale&&<div className="space-y-2 text-sm"><p>{t('Compare the refreshed sources with your draft before confirming.')}</p><button type="button" className={`${registryButton} min-h-11`} disabled={saving||loading} onClick={()=>{setBase({version:data.policy.version,revision:data.context_revision});pending.current=null;}}>{t('Use refreshed evidence')}</button></div>}
      {error&&<p role="alert" className="text-sm text-[var(--destructive)]">{t(error)}</p>}
      <div className="flex flex-wrap gap-2"><button className={`${registryButton} min-h-11`} disabled={saving||loading||stale} type="submit">{t(saving?'Saving estimate scope…':'Apply estimate scope')}</button><button className={`${registryButton} min-h-11`} disabled={saving} type="button" onClick={()=>setEditing(false)}>{t('Cancel')}</button>{data.policy.plan&&<button className={`${registryButton} min-h-11`} disabled={saving||loading||stale} type="button" onClick={()=>void save(true)}>{t('Use automatic estimate')}</button>}</div>
    </form>}
  </div>;
}
