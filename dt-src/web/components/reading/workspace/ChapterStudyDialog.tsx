'use client';

import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useRouter } from 'next/navigation';
import PickerShell from '@/components/common/PickerShell';
import { activeWorkspaceId } from '@/lib/workspace-scope';
import {
  ChapterStudyError, createChapterConversation, chapterStudyPrompt, chapterStudyRoute, getChapterStudy,
  lookupChapterStudy, saveChapterStudy,
  type ChapterCheckpoint, type ChapterGoal, type ChapterJournal, type ChapterStudy,
} from '@/lib/chapter-study-api';
import { practiceRoute } from '@/lib/learning-routes';

interface Props {
  workspaceId: string; sessionId: string; materialId: string; revision: number;
  pageFrom: number; pageTo: number; locator: number; title: string; studyId?: string;
  onClose: () => void; onDiscuss: (prompt: string) => void;
  onStartDrill?: (study: ChapterStudy) => void;
}
const field = 'w-full rounded-lg border border-[var(--border)] bg-[var(--background)] p-2 text-sm';
const button = 'rounded-lg border border-[var(--border)] px-3 py-1.5 text-sm disabled:opacity-50';

export default function ChapterStudyDialog(props: Props) {
  const {t} = useTranslation();
  const [context] = useState(props);
  const [draftToRestore, setDraftToRestore] = useState<{title: string; goals: ChapterGoal[]; note: string; focus: string} | null>(null);
  const router = useRouter();
  const [contentWorkspace] = useState(activeWorkspaceId);
  const [sessionId, setSessionId] = useState(context.sessionId);
  const [study, setStudy] = useState<ChapterStudy | null>(null);
  const [journal, setJournal] = useState<ChapterJournal | null>(null);
  const [title, setTitle] = useState(context.title);
  const [goals, setGoals] = useState<ChapterGoal[]>([{text: '', self_checked: false}]);
  const [note, setNote] = useState('');
  const [focus, setFocus] = useState('');
  const [phase, setPhase] = useState<'loading'|'ready'|'saving'|'error'>('loading');
  const [error, setError] = useState('');
  const [dirty, setDirty] = useState(false);
  const [confirmClose, setConfirmClose] = useState(false);
  const [reload, setReload] = useState(0);
  const [saved, setSaved] = useState(false);
  const busy = useRef(false);
  const alive = useRef(true);
  const pending = useRef<ChapterCheckpoint | null>(null);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const apply = (value: ChapterStudy) => {
    setStudy(value); setTitle(value.title); setGoals(value.goals); setNote(value.note); setFocus(value.next_focus);
  };
  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const lookup = context.studyId || !context.sessionId ? null : await lookupChapterStudy({workspace_id: context.workspaceId,
          session_id: context.sessionId, material_id: context.materialId, material_revision: context.revision,
          page_from: context.pageFrom, page_to: context.pageTo}, contentWorkspace);
        const found = context.studyId || lookup?.study?.study_id;
        const result = found ? await getChapterStudy(found, contentWorkspace) : null;
        if (!active) return;
        if (result && (result.study.session_id !== context.sessionId || result.study.material_id !== context.materialId || result.study.workspace_id !== context.workspaceId))
          throw new Error('Study does not belong to the open reading task');
        if (result) { apply(result.study); setJournal(result); }
        setError(''); setDirty(false); pending.current = null; setPhase('ready');
      } catch { if (active) { setError(t('Chapter records could not be loaded. Retry before editing.')); setPhase('error'); } }
    };
    void load();
    return () => { active = false; };
  }, [contentWorkspace, context.materialId, context.pageFrom, context.pageTo, context.revision, context.sessionId, context.studyId, context.workspaceId, reload, t]);
  useEffect(() => {
    if (!dirty && phase !== 'saving') return;
    const guard = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [dirty, phase]);
  const changed = () => { setDirty(true); setSaved(false); pending.current = null; setError(''); };
  const close = () => { if (busy.current) return; if (dirty) setConfirmClose(true); else props.onClose(); };
  const save = async () => {
    if (busy.current || phase !== 'ready' || study?.resume_available === false) return;
    busy.current = true; setPhase('saving'); setError('');
    try {
      let sid = sessionId;
      if (!sid) {
        sid = await createChapterConversation(context.workspaceId, title, context.materialId, contentWorkspace);
        if (!alive.current) return;
        setSessionId(sid);
      }
      const value = pending.current ?? {
        workspace_id: context.workspaceId, session_id: sid, material_id: context.materialId,
        material_revision: study?.material_revision ?? context.revision,
        page_from: study?.page_from ?? context.pageFrom, page_to: study?.page_to ?? context.pageTo,
        resume_locator: props.locator >= (study?.page_from ?? context.pageFrom) && props.locator <= (study?.page_to ?? context.pageTo)
          ? props.locator : study?.resume_locator ?? context.locator,
        title: title.trim(), goals: goals.map(goal => ({...goal, text: goal.text.trim()})), note: note.trim(), next_focus: focus.trim(),
        expected_version: study?.version ?? 0, request_id: crypto.randomUUID(),
      };
      pending.current = value;
      const result = await saveChapterStudy(value, contentWorkspace);
      if (!alive.current) return;
      apply(result.study); setDirty(false); setSaved(true); pending.current = null;
      // The acknowledged receipt itself is sufficient to show Saved even if
      // refreshing evidence later fails. A lost reply retries the same id.
      setJournal(previous => ({study: result.study, entries: [result.study, ...(previous?.entries ?? [])],
        next_before_version: previous?.next_before_version ?? null, recorded_answers: previous?.recorded_answers ?? [], answers_truncated: previous?.answers_truncated ?? false}));
      if (!context.sessionId) router.push(chapterStudyRoute(result.study, contentWorkspace));
    } catch (caught) {
      if (!alive.current) return;
      setError(t(caught instanceof ChapterStudyError && caught.status === 409
        ? 'This chapter changed. Keep your draft and reload the saved version before saving again.'
        : 'Save was not confirmed. Your draft is still here; retry to confirm.'));
    } finally { busy.current = false; if (alive.current) setPhase('ready'); }
  };
  const disabled = phase !== 'ready' || study?.resume_available === false;
  return <PickerShell open onClose={close} ariaLabel={t('Chapter goals and journal')}>
    <section className="dt-chapter-study max-h-[85vh] w-[min(94vw,760px)] overflow-y-auto rounded-2xl border border-[var(--border)] bg-[var(--background)] p-5 text-[var(--foreground)] shadow-xl">
      <header className="mb-4 flex items-center justify-between"><h2 className="font-semibold">{t('Chapter goals and journal')}</h2><button className={button} onClick={close} disabled={phase === 'saving'}>{t('Close')}</button></header>
      <p className="mb-3 text-xs text-[var(--muted-foreground)]">{t('Source range: {{from}}–{{to}} · revision {{revision}}', {from: study?.page_from ?? context.pageFrom, to: study?.page_to ?? context.pageTo, revision: study?.material_revision ?? context.revision})}</p>
      {phase === 'loading' && <p role="status">{t('Loading chapter records…')}</p>}
      {error && <div role="alert" className="mb-3"><p>{error}</p><button className={button} onClick={() => {if (dirty) setDraftToRestore({title, goals, note, focus}); setPhase('loading'); setReload(value => value + 1);}} disabled={phase === 'saving'}>{t('Reload saved version')}</button></div>}
      {draftToRestore && <div role="status"><p>{t('Unsaved chapter changes')}</p><button className={button} disabled={disabled} onClick={() => {setTitle(draftToRestore.title); setGoals(draftToRestore.goals); setNote(draftToRestore.note); setFocus(draftToRestore.focus); setDraftToRestore(null); changed();}}>{t('Keep editing')}</button></div>}
      {study?.resume_available === false && <p role="alert">{t('The textbook changed. This journal is read-only; create goals for the new version.')}</p>}
      {phase !== 'loading' && phase !== 'error' && <>
        <label className="mb-3 block text-sm">{t('Chapter title')}<input className={field} value={title} maxLength={200} disabled={disabled} onChange={event => {setTitle(event.target.value); changed();}} /></label>
        <fieldset className="dt-chapter-goals"><legend>{t("Learning goals")}</legend>
        <p className="mb-2 text-xs text-[var(--muted-foreground)]">{t('Goal checkboxes are self-assessment, not verified mastery.')}</p>
        {goals.map((goal, index) => <div key={index} className="mb-2 flex items-center gap-2">
          <label className="dt-goal-check"><input type="checkbox" aria-label={t('Self-check goal {{number}}', {number: index + 1})} checked={goal.self_checked} disabled={disabled} onChange={event => {setGoals(goals.map((item, i) => i === index ? {...item, self_checked: event.target.checked} : item)); changed();}} /></label>
          <input aria-label={t('Goal {{number}}', {number: index + 1})} className={field} value={goal.text} maxLength={300} disabled={disabled} onChange={event => {setGoals(goals.map((item, i) => i === index ? {text: event.target.value, self_checked: false} : item)); changed();}} />
          <button className={button} aria-label={t('Remove goal {{number}}', {number: index + 1})} disabled={disabled || goals.length === 1} onClick={() => {setGoals(goals.filter((_, i) => i !== index)); changed();}}>−</button>
        </div>)}
        <button className={button} disabled={disabled || goals.length >= 8} onClick={() => {setGoals([...goals, {text: '', self_checked: false}]); changed();}}>{t('Add goal')}</button>
        </fieldset>
        <div className="dt-chapter-notes">
        <label className="mt-3 block text-sm">{t('Learning note')}<textarea className={field} value={note} maxLength={2000} disabled={disabled} onChange={event => {setNote(event.target.value); changed();}} /></label>
        <label className="mt-3 block text-sm">{t('Next learning focus')}<textarea className={field} value={focus} maxLength={600} disabled={disabled} onChange={event => {setFocus(event.target.value); changed();}} /></label>
        </div>
        <div className="dt-chapter-actions my-3 flex flex-wrap gap-2">
          <button className={button} disabled={disabled || !title.trim() || goals.some(goal => !goal.text.trim()) || new Set(goals.map(goal => goal.text.trim())).size !== goals.length} onClick={() => void save()}>{phase === 'saving' ? t('Saving…') : t('Save chapter checkpoint')}</button>
          <button className={button} disabled={disabled || !study || dirty} onClick={() => {if (study) props.onDiscuss(chapterStudyPrompt(study));}}>{t('Discuss these goals')}</button>
          {props.onStartDrill && (
            <button
              type="button"
              data-testid="chapter-study-drill-btn"
              className={button}
              disabled={disabled || !study || dirty}
              onClick={() => {
                if (study) props.onStartDrill?.(study);
              }}
            >
              {t('pedagogy.drill.fromChapterBtn')}
            </button>
          )}
        </div>
        {props.onStartDrill && dirty && study && (
          <p className="mb-2 text-xs text-[var(--muted-foreground)]">
            {t('pedagogy.drill.saveChapterFirst')}
          </p>
        )}
        {saved && <p role="status">{t('Chapter saved. You can resume this learning task.')}</p>}
        {study && <p className="mb-4 text-xs">{t('Saved at {{time}} · version {{version}}', {time: new Date(study.updated_at * 1000).toLocaleString(), version: study.version})}</p>}
        <h3 className="mt-4 font-medium">{t('Learning journal')}</h3>
        {!journal?.entries.length && <p className="text-sm text-[var(--muted-foreground)]">{t('No saved chapter checkpoints yet.')}</p>}
        {journal?.entries.map(entry => <details key={entry.version} open={entry.version === study?.version} className="dt-chapter-checkpoint">
          <summary>{t('Saved at {{time}} · version {{version}}', {time: new Date(entry.updated_at * 1000).toLocaleString(), version: entry.version})}</summary>
          <p className="whitespace-pre-wrap">{entry.note || entry.title}</p><p className="whitespace-pre-wrap text-[var(--muted-foreground)]">{entry.next_focus}</p>
        </details>)}
        {journal?.next_before_version && <button className={button} disabled={disabled} onClick={async () => {
          if (!study || busy.current) return; busy.current = true;
          try {const older = await getChapterStudy(study.study_id, contentWorkspace, journal.next_before_version!); if (alive.current) setJournal(previous => previous ? {...previous, entries: [...previous.entries, ...older.entries], next_before_version: older.next_before_version} : older);}
          catch {if (alive.current) setError(t('Chapter records could not be loaded. Retry before editing.'));}
          finally {busy.current = false;}
        }}>{t('Earlier checkpoints')}</button>}
        {!!journal?.recorded_answers.length && <div className="mt-4"><h3>{t('Recorded answers for this source range')}</h3><div className="flex flex-wrap gap-2">{journal.recorded_answers.map(answer => <a key={answer.entry_id} className={button} href={practiceRoute(new URLSearchParams({question: String(answer.entry_id)}), contentWorkspace)}>#{answer.entry_id} · {t(answer.result)}</a>)}</div></div>}
        {journal?.answers_truncated && <p>{t('Only the latest 200 recorded answers were checked.')}</p>}
      </>}
      {confirmClose && <div role="alertdialog" aria-label={t('Unsaved chapter changes')} className="mt-4 border-t border-[var(--border)] pt-3"><p>{t('Chapter changes have not been saved.')}</p><button className={button} onClick={() => setConfirmClose(false)}>{t('Keep editing')}</button><button className={button} onClick={props.onClose}>{t('Discard changes')}</button></div>}
    </section>
  </PickerShell>;
}
