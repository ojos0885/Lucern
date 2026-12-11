"use client";
import {useRecoveryPrincipal} from '@/hooks/useRecoveryPrincipal';
import {useActiveWorkspaceId} from '@/hooks/useActiveWorkspaceId';
import {useTaskFlowText} from '@/hooks/useTaskFlowText';
import {useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {useTranslation} from 'react-i18next';
import PickerShell from '@/components/common/PickerShell';
import {pageActionClass} from '@/components/layout/FeaturePage';
import {createTaskCard,getTaskBoard,linkSessionTasks,type TaskCard} from '@/lib/task-board-api';
import {activeWorkspaceId,scopedUrl} from '@/lib/workspace-scope';
import {recoveryPrincipal} from '@/lib/recovery-principal';
import {safeLearningHref,taskSourceNote} from '@/lib/task-learning-links';
export default function AddLearningTask({onClose}:{onClose:()=>void}){
  const {t}=useTranslation();const taskText=useTaskFlowText();
  const [origin]=useState(()=>({owner:recoveryPrincipal(),workspace:activeWorkspaceId(),href:safeLearningHref(scopedUrl(window.location.pathname+window.location.search))}));
  const owner=useRecoveryPrincipal();const workspace=useActiveWorkspaceId();
  useEffect(()=>{if(owner!==origin.owner||workspace!==origin.workspace)onClose()},[owner,workspace,origin,onClose]);
  const [title,setTitle]=useState('');const [date,setDate]=useState('');const [busy,setBusy]=useState(false);const lock=useRef(false);
  const [error,setError]=useState('');const [saved,setSaved]=useState<TaskCard|null>(null);const [uncertain,setUncertain]=useState(false);
  const before=useRef<Set<string>|null>(null);const sent=useRef<{title:string;note:string;date:string}|null>(null);
  const mounted=useRef(false);useEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[]);
  const current=()=>mounted.current&&origin.owner===recoveryPrincipal()&&origin.workspace===activeWorkspaceId();
  async function reconcile(){
    if(lock.current||!current()||!sent.current||!before.current)return;lock.current=true;setBusy(true);
    try{const board=await getTaskBoard(undefined,origin.workspace);if(!current())return;
      const rows=board.cards.filter(c=>!before.current!.has(c.id)&&c.title===sent.current!.title&&c.note===sent.current!.note&&(c.due_date??'')===sent.current!.date);
      if(rows.length===1){setSaved(rows[0]);setError('');setUncertain(false)}else setError(taskText('taskFlow.unconfirmed'));
    }catch{if(current())setError(taskText('taskFlow.unconfirmed'))}finally{lock.current=false;if(mounted.current)setBusy(false)}
  }
  async function submit(event:React.FormEvent){
    event.preventDefault();if(!title.trim()||lock.current||!current()||uncertain||saved)return;
    lock.current=true;setBusy(true);setError('');
    let posted=false;
    try{
      const board=await getTaskBoard(undefined,origin.workspace);if(!current())return;
      before.current=new Set(board.cards.map(c=>c.id));sent.current={title:title.trim(),note:taskSourceNote(taskText('taskFlow.source'),origin.href??''),date};
      posted=true;const next=await createTaskCard(sent.current.title,{note:sent.current.note,due_date:date||null},origin.workspace);if(!current())return;
      const created=next.cards.filter(c=>!before.current!.has(c.id)&&c.title===sent.current!.title&&c.note===sent.current!.note);
      if(created.length!==1)throw new Error('unconfirmed');setSaved(created[0]);
      const session=origin.href?.match(/^\/chat\/([^?\/]+)/)?.[1];
      if(session){try{
        const id=decodeURIComponent(session);const fresh=await getTaskBoard(undefined,origin.workspace);if(!current())return;
        const ids=fresh.session_links.find(row=>row.session_id===id&&row.workspace_id===origin.workspace)?.task_ids??[];
        await linkSessionTasks(id,origin.workspace,[...new Set([...ids,created[0].id])]);
      }catch{if(current())setError(taskText('taskFlow.linkPartial'))}}
    }catch{if(current()){setUncertain(posted);setError(taskText(posted?'taskFlow.unconfirmed':'taskFlow.loadFailed'))}}
    finally{lock.current=false;if(mounted.current)setBusy(false)}
  }
  return <PickerShell open onClose={()=>{if(!busy)onClose()}} labelledBy="add-learning-task-title" className="p-4"><section className="max-h-[85dvh] w-full max-w-lg overflow-y-auto rounded-2xl bg-[var(--popover)] p-5 shadow-[var(--shadow-raised)] sm:p-6">
    <h2 id="add-learning-task-title" className="text-xl font-semibold">{taskText('taskFlow.add')}</h2><p className="mt-2 text-sm leading-6 text-[var(--muted-foreground)]">{taskText('taskFlow.addHint')}</p>
    {saved?<div className="mt-5 space-y-3"><p role="status" className="text-sm">{taskText('taskFlow.saved')}</p><Link href={scopedUrl('/kanban',origin.workspace)} className={pageActionClass()}>{t('Open board')}</Link></div>:<form onSubmit={event=>void submit(event)} id="add-learning-task-form" className="mt-5 space-y-4">
      <label className="block text-sm font-medium">{t('kanban.taskTitle')}<input required maxLength={160} disabled={busy||uncertain} value={title} onChange={e=>setTitle(e.target.value)} placeholder={taskText('taskFlow.example')} className="mt-2 min-h-11 w-full rounded-lg border border-[var(--input)] bg-[var(--background)] px-3 py-2 text-base"/></label>
      <label className="block text-sm font-medium">{t('Due date')}<input type="date" disabled={busy||uncertain} value={date} onChange={e=>setDate(e.target.value)} className="mt-2 block min-h-11 w-full rounded-lg border border-[var(--input)] bg-[var(--background)] px-3 py-2"/></label>
    </form>}
    {error?<p role="alert" className="mt-4 text-sm leading-6 text-[var(--destructive)]">{error}</p>:null}
    <div className="mt-6 flex flex-wrap items-center justify-end gap-3 border-t border-[var(--border)] pt-4">{uncertain?<button type="button" disabled={busy} onClick={()=>void reconcile()} className={pageActionClass('secondary')}>{taskText('taskFlow.checkSave')}</button>:null}<button type="button" disabled={busy} onClick={onClose} className={pageActionClass('secondary')}>{t(saved?'Close':'Cancel')}</button>{!saved&&!uncertain?<button type="submit" form="add-learning-task-form" disabled={busy||!title.trim()} className={pageActionClass()}>{t(busy?'Saving…':'kanban.add')}</button>:null}</div>
  </section></PickerShell>;
}
