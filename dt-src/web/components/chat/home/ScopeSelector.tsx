"use client";
import { useEffect, useRef } from 'react';
import { BookOpen, Globe } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import type { SearchScopeKind, SearchScopeRange } from '@/lib/search-scope';
import Tooltip from '@/shared/ui/Tooltip';
const choices=[{id:'book',label:'This book',hint:'The whole selected textbook',Icon:BookOpen},{id:'web',label:'Web allowed',hint:'Let the answer look things up online',Icon:Globe}] as const;
export function ScopeSelector({value,onChange,disabled=false}:{value:SearchScopeKind;onChange:(value:SearchScopeKind)=>void;pageRange?:SearchScopeRange|null;disabled?:boolean}){
  const {t}=useTranslation();const root=useRef<HTMLDivElement>(null);const selected=value==='web'?'web':'book';
  useEffect(()=>{const focus=()=>{if(!disabled)root.current?.querySelector<HTMLButtonElement>('[aria-checked="true"]')?.focus()};window.addEventListener('dt:open-search-scope',focus);return()=>window.removeEventListener('dt:open-search-scope',focus)},[disabled]);
  return <div ref={root} role="radiogroup" aria-label={t('Search scope')} className="flex max-w-full flex-wrap items-center gap-1">
    {choices.map(({id,label,hint,Icon})=><Tooltip key={id} label={t(label)} description={t(hint)}><button type="button" role="radio" aria-checked={selected===id} tabIndex={selected===id?0:-1} disabled={disabled} onClick={()=>onChange(id)} onKeyDown={event=>{
      if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(event.key))return;
      event.preventDefault();const next=event.key==='Home'?'book':event.key==='End'?'web':selected==='book'?'web':'book';onChange(next);root.current?.querySelector<HTMLButtonElement>(`[data-scope="${next}"]`)?.focus();
    }} data-scope={id} data-liquid-control="tab" className={`inline-flex min-h-11 items-center gap-1.5 whitespace-nowrap rounded-lg px-2 text-xs font-medium transition-colors disabled:opacity-50 ${selected===id?'bg-[var(--muted)] text-[var(--foreground)]':'text-[var(--muted-foreground)] hover:bg-[var(--muted)]'}`}><Icon size={14} aria-hidden="true"/>{t(label)}</button></Tooltip>)}
  </div>;
}
