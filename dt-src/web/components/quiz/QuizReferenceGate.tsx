'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { getPracticeHintState, getPracticeReference } from '@/lib/practice-api';

/** Reference content is revealed only by an explicit, durably recorded action. */
export function QuizReferenceGate({entryId, workspaceId, children}: {entryId?: number; workspaceId: string; children: ReactNode}) {
  const {t} = useTranslation();
  const [loading, setLoading] = useState(Boolean(entryId));
  const [revealed, setRevealed] = useState(false);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const alive = useRef(false);
  const pending = useRef(false);
  useEffect(() => {
    let active = true; alive.current = true;
    if (entryId) void getPracticeHintState(entryId, workspaceId).then(value => {
      if (active) {setRevealed(value.answer_revealed); setFailed(false);}
    }).catch(() => {if (active) setFailed(true);}).finally(() => {if (active) setLoading(false);});
    return () => {active = false; alive.current = false;};
  }, [entryId, workspaceId, retry]);
  if (loading) return <p role="status">{t('Restoring saved hints…')}</p>;
  if (revealed) return <>{children}{entryId && <p className="mt-2 text-xs text-[var(--muted-foreground)]">{t('This attempt is recorded as “answer revealed”.')}</p>}</>;
  if (failed) return <div role="alert"><p>{t('Could not restore saved hints. Retry before requesting more help.')}</p><button onClick={() => {setLoading(true); setRetry(value => value + 1);}}>{t('Retry')}</button></div>;
  return <button className="rounded-md border border-[var(--border)] px-3 py-1.5 text-sm" onClick={async () => {
    if (pending.current) return; pending.current = true; setLoading(true);
    try {if (entryId) await getPracticeReference(entryId, workspaceId); if (alive.current) setRevealed(true);}
    catch {if (alive.current) setFailed(true);}
    finally {pending.current = false; if (alive.current) setLoading(false);}
  }}>{t('Show the full solution')}</button>;
}
