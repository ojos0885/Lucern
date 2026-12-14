"use client";
import dynamic from "next/dynamic";
import type { RefObject } from "react";
import Link from '@/components/common/IntentLink';
import { BookOpen, ChevronDown, ArrowUpRight } from 'lucide-react';
import { useTranslation } from "react-i18next";
import { scopedUrl } from '@/lib/workspace-scope';
import Tooltip from '@/shared/ui/Tooltip';
const QuickPdfDropEntry = dynamic(
  () => import("./onboarding/QuickPdfDropEntry").then(module => module.QuickPdfDropEntry),
  { ssr: false },
);

export default function TextbookEntry({ name, onChoose, compact = false, triggerRef, open }: {
  name: string;
  onChoose: () => void;
  compact?: boolean;
  triggerRef?: RefObject<HTMLButtonElement | null>;
  open?: boolean;
}) {
  const {t: entryText}=useTranslation();
  return <div data-textbook-entry className={compact ? "mx-3 mb-0.5 mt-1.5 border-b border-border/60 pb-1.5" : "mx-3 mb-1 mt-3 border-b border-border/60 pb-3"} aria-label={entryText('Textbook')}>
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <Tooltip label={name || entryText('Choose textbook')} suppressed={Boolean(open)} className="inline-flex min-w-0 max-w-full"><button ref={triggerRef} type="button" aria-haspopup="dialog" aria-expanded={Boolean(open)} onClick={onChoose} aria-label={entryText(name?'Change textbook':'Choose textbook')} data-liquid-control="button" className="inline-flex min-h-11 min-w-0 max-w-full items-center gap-2 rounded-lg bg-[var(--accent)] px-3 py-2 text-sm font-medium text-[var(--accent-foreground)] transition-colors hover:bg-[var(--secondary)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]">
        <BookOpen size={17} className="shrink-0" aria-hidden="true"/><span className="min-w-0 truncate">{name||entryText('Choose textbook')}</span><ChevronDown size={14} className="shrink-0" aria-hidden="true"/>
      </button></Tooltip>
      {!name && !compact && <QuickPdfDropEntry surface="chat" variant="quiet" />}
      <Link href={scopedUrl('/knowledge-bases?create=textbook')} prefetch={false} className="inline-flex min-h-11 shrink-0 items-center gap-1 rounded-md px-1 text-sm text-[var(--muted-foreground)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]">{entryText('Add a textbook')}<ArrowUpRight size={14} aria-hidden="true"/></Link>
    </div>
    {!name && !compact?<p className="mt-1 text-sm leading-6 text-[var(--muted-foreground)]">{entryText('Choose a textbook to ask about its content and follow page references.')}</p>:null}
  </div>;
}
