'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { activeWorkspaceId } from '@/lib/workspace-scope';
import { chapterStudyRoute, listChapterStudies, type ChapterStudy } from '@/lib/chapter-study-api';
import { subscribeFocusRevalidate } from '@/lib/focus-revalidate';

export function ChapterResumeCard() {
  const {t} = useTranslation();
  const [scope] = useState(activeWorkspaceId);
  const [studies, setStudies] = useState<ChapterStudy[]>([]);
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let alive = true;
    let busy = false;
    const refresh = async () => {
      if (busy) return; busy = true;
      try {const result = await listChapterStudies('', '', true); if (alive) {setStudies(result.studies.slice(0, 3)); setFailed(Boolean(result.unavailable_workspaces?.length));}}
      catch {if (alive) setFailed(true);}
      finally {busy = false; if (alive) setLoading(false);}
    };
    void refresh();
    const unsubFocus = subscribeFocusRevalidate(`chapter-resume:${scope}`, () => refresh(), { cooldownMs: 60_000 });
    return () => { alive = false; unsubFocus(); };
  }, [scope, reload]);
  if (loading) return <p role="status" className="text-xs text-[var(--muted-foreground)]">{t('Loading chapter records…')}</p>;
  if (!failed && !studies.length) return <p className="py-4 text-sm text-muted-foreground">{t('No saved chapter task yet.')}</p>;
  return <section className="dt-chapter-resume my-4 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
    <h2 className="mb-2 font-medium">{t('Continue a chapter')}</h2>
    {failed && <div role="alert"><p>{t('Chapter records could not be loaded. Retry before editing.')}</p><button onClick={() => setReload(value => value + 1)}>{t('Retry')}</button></div>}
    {studies.map(study => <div key={study.study_id} className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] py-2 text-sm">
      <div className="min-w-0 flex-1"><p className="font-medium break-words">{study.title}</p><p className="line-clamp-2 text-[var(--muted-foreground)]">{study.next_focus || study.goals.map(goal => goal.text).join(' · ')}</p><p className="text-xs">{t('Source range: {{from}}–{{to}} · revision {{revision}}', {from: study.page_from, to: study.page_to, revision: study.material_revision})}</p></div>
      {study.resume_available !== false ? <Link href={chapterStudyRoute(study, study.content_workspace_id ?? scope)} className="shrink-0 rounded-lg border border-[var(--border)] px-3 py-1.5">{t('Resume this task')}</Link> : <span>{t('Textbook version changed')}</span>}
    </div>)}
  </section>;
}
