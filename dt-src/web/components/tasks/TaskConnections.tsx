"use client";
import {useTaskFlowText} from '@/hooks/useTaskFlowText';
import {useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import {useTranslation} from 'react-i18next';
import {getTaskBoard,linkSessionTasks,type TaskBoard,type TaskCard} from '@/lib/task-board-api';
import {activeWorkspaceId,scopedUrl} from '@/lib/workspace-scope';
import {recoveryPrincipal} from '@/lib/recovery-principal';
import {taskLearningLinks} from '@/lib/task-learning-links';
const HistoryPicker=dynamic(()=>import('@/components/chat/HistorySessionPicker'),{ssr:false});
export default function TaskConnections({card,board}:{card:TaskCard;board:TaskBoard}){
  const {t}=useTranslation();const taskText=useTaskFlowText();const [open,setOpen]=useState(false);const [busy,setBusy]=useState(false);const [error,setError]=useState(false);const lock=useRef(false);
  const workspace=activeWorkspaceId();const links=board.session_links.filter(row=>row.workspace_id===workspace&&row.task_ids.includes(card.id));
  const mounted=useRef(false);useEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[]);
  async function connect(sessions:{sessionId:string}[]){
    if(lock.current)return;lock.current=true;setBusy(true);setError(false);const owner=recoveryPrincipal();
    const current=()=>mounted.current&&owner===recoveryPrincipal()&&workspace===activeWorkspaceId();
    try{for(const session of sessions){
      if(!current())return;
      const latest=await getTaskBoard(undefined,workspace);if(!current())return;
      const old=latest.session_links.find(row=>row.session_id===session.sessionId&&row.workspace_id===workspace)?.task_ids??[];
      await linkSessionTasks(session.sessionId,workspace,[...new Set([...old,card.id])]);
    }}catch{if(current())setError(true)}finally{lock.current=false;if(current())setBusy(false)}
  }
  return <div className="mt-3 border-t border-[var(--border)] pt-2 text-xs">
    <nav aria-label={taskText('taskFlow.links')} className="flex flex-wrap gap-x-3 gap-y-1">
      {taskLearningLinks(card.note).map(link=><Link key={link.href} href={link.href} prefetch={false} className="inline-flex min-h-11 items-center break-words text-[var(--primary)] underline underline-offset-4">{link.label}</Link>)}
      {links.map((link,index)=><Link key={link.session_id} href={scopedUrl(`/chat/${encodeURIComponent(link.session_id)}`,workspace)} prefetch={false} className="inline-flex min-h-11 items-center text-[var(--primary)] underline underline-offset-4">{t('Conversation {{number}}',{number:index+1})}</Link>)}
      {!card.archived?<><Link href={scopedUrl(`/calendar?task_id=${encodeURIComponent(card.id)}`,workspace)} prefetch={false} className="inline-flex min-h-11 items-center text-[var(--primary)] underline underline-offset-4">{t('Block out time')}</Link><button type="button" disabled={busy} onClick={()=>setOpen(true)} className="min-h-11 text-[var(--primary)] underline underline-offset-4">{taskText('taskFlow.linkChat')}</button></>:null}
    </nav>
    {error?<p role="alert" className="mt-2 leading-5 text-[var(--destructive)]">{taskText('taskFlow.linkPartial')}</p>:null}
    {open?<HistoryPicker open onClose={()=>setOpen(false)} onApply={sessions=>void connect(sessions)}/>:null}
  </div>;
}
