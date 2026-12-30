'use client';

import { useEffect, useRef, useState } from 'react';
import dynamic from 'next/dynamic';
import { flushSync } from 'react-dom';
import { useRouter, useSearchParams } from 'next/navigation';
import { useTranslation } from 'react-i18next';
import { BookCopy, Download, FilePlus2, FileText, GitBranch, Layers, Printer, Save } from 'lucide-react';
import MarkdownRenderer from '@/components/common/MarkdownRenderer';
import { LearningShell } from '@/components/learning/LearningShell';
import { ExamCheatsheetModal } from '@/components/learning/ExamCheatsheetModal';
import type { MaterialInfo } from '@/lib/reading-api';
import { requestJson } from '@/shared/api/client';
import { buildSheetSourceUrl } from '@/features/knowledge-sheet/transport/knowledge-sheet-client';
import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope';
import { recoveryPrincipal } from '@/lib/recovery-principal';
import { notifyClosedLoopUpdated } from '@/lib/closed-loop-events';
import { browserStorage } from '@/shared/storage';
import { comparisonActive, downloadOutcome, outcomeRequest, type ComparisonJob, type LearningOutcome, type OutcomeKind, type SourceSelection } from '@/lib/learning-outcomes-api';
import styles from './LearningOutcomes.module.css';

const LazyConceptMapModal = dynamic(
  () => import('@/components/reading/ReadingConceptMapModal').then((m) => m.ReadingConceptMapModal),
  { ssr: false, loading: () => null },
);

type Draft = { title: string; body: string; prompt: string; kind: OutcomeKind; session_id: string; message_id: string };
const EMPTY: Draft = { title: '', body: '', prompt: '', kind: 'note', session_id: '', message_id: '' };
const KINDS: OutcomeKind[] = ['note', 'card', 'mistake', 'comparison'];
const STATUS = { queued: 'outputs.queued', generating: 'outputs.generating', checking: 'outputs.checking', completed: 'outputs.completed', failed: 'outputs.failed', cancelled: 'outputs.cancelled', interrupted: 'outputs.interrupted' };

export default function LearningOutcomes() {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const search = useSearchParams();
  const answerSession = search.get('answer_session');
  const workspace = activeWorkspaceId();
  const owner = recoveryPrincipal();
  const [rows, setRows] = useState<LearningOutcome[]>([]);
  const [materials, setMaterials] = useState<MaterialInfo[]>([]);
  const [jobs, setJobs] = useState<ComparisonJob[]>([]);
  const [mode, setMode] = useState<'new' | 'compare' | 'view' | 'edit' | 'board'>('new');
  const [conceptMapMaterialId, setConceptMapMaterialId] = useState('');
  const [conceptMapOpen, setConceptMapOpen] = useState(false);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [topic, setTopic] = useState('');
  const [sources, setSources] = useState<SourceSelection[]>([{ material_id: '', locator: 1, revision: 1 }, { material_id: '', locator: 1, revision: 1 }]);
  const [selected, setSelected] = useState<LearningOutcome | null>(null);
  const [job, setJob] = useState<ComparisonJob | null>(null);
  const [versions, setVersions] = useState<{ revision: number; title: string }[]>([]);
  const [showAnswer, setShowAnswer] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [enqueueFsrs, setEnqueueFsrs] = useState(true);
  const [enqueueFsrsTouched, setEnqueueFsrsTouched] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [draftReady, setDraftReady] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [reload, setReload] = useState(0);
  const [cheatsheetOpen, setCheatsheetOpen] = useState(false);
  const alive = useRef(true);
  const locked = useRef(false);
  const readyRef = useRef(false);
  const translateRef = useRef(t); translateRef.current = t;
  const draftRef = useRef(draft); draftRef.current = draft;
  const modeRef = useRef(mode); modeRef.current = mode;
  const selectedRef = useRef(selected); selectedRef.current = selected;
  const key = owner ? `deeptutor.outcomeDraft.v1.${encodeURIComponent(owner)}:${encodeURIComponent(workspace)}` : '';
  const inputClass = styles.field;
  const buttonClass = styles.button;
  function persistDraft() {
    if (!key || !readyRef.current || owner !== recoveryPrincipal()) return;
    if (modeRef.current === 'new') browserStorage.writeRaw('local', key, JSON.stringify(draftRef.current));
    if (modeRef.current === 'edit' && selectedRef.current) browserStorage.writeRaw('local', `${key}:${selectedRef.current.id}`, JSON.stringify({ revision: selectedRef.current.revision, draft: draftRef.current }));
  }
  const persistRef = useRef(persistDraft); persistRef.current = persistDraft;

  useEffect(() => {
    alive.current = true;
    const flush = () => persistRef.current();
    window.addEventListener('pagehide', flush);
    return () => { flush(); alive.current = false; window.removeEventListener('pagehide', flush); };
  }, [key, owner]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError('');
    Promise.all([
      outcomeRequest<LearningOutcome[]>(workspace, '', 'GET', undefined, controller.signal),
      requestJson<MaterialInfo[]>(scopedUrl('/api/reading/materials', workspace), { signal: controller.signal }),
      outcomeRequest<ComparisonJob[]>(workspace, '/comparisons', 'GET', undefined, controller.signal),
    ]).then(([saved, books, tasks]) => {
      if (!controller.signal.aborted) {
        setRows(Array.isArray(saved) ? saved : []);
        setMaterials(
          (Array.isArray(books) ? books : []).filter(
            b => b.render_mode !== 'video' && b.render_mode !== 'audio' && (b.unit_count ?? 1) > 0,
          ),
        );
        setJobs(Array.isArray(tasks) ? tasks : []);
      }
    })
      .catch(() => { if (!controller.signal.aborted) setError(t('outputs.loadError')); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [workspace, reload, t]);

  useEffect(() => {
    const controller = new AbortController();
    readyRef.current = false; setDraftReady(false);
    const ready = () => { if (!controller.signal.aborted) { readyRef.current = true; setDraftReady(true); } };
    let recovered: Draft | null = null;
    try {
      const value = key ? JSON.parse(browserStorage.readRaw('local', key) || 'null') : null;
      if (value && typeof value.title === 'string' && typeof value.body === 'string' && typeof value.prompt === 'string' && KINDS.includes(value.kind) && (!answerSession || value.session_id === answerSession)) recovered = { ...EMPTY, ...value };
    } catch { /* Invalid local data never replaces a stored output. */ }
    if (recovered) {
      setDraft(recovered); setMode('new'); ready();
    } else if (answerSession) {
      outcomeRequest<Partial<Draft>>(workspace, `/from-session/${encodeURIComponent(answerSession)}`, 'GET', undefined, controller.signal)
        .then(value => { if (!controller.signal.aborted) { setDraft({ ...EMPTY, ...value }); setMode('new'); setNotice(translateRef.current('outputs.answerImported')); } })
        .catch(() => { if (!controller.signal.aborted) setError(translateRef.current('outputs.answerError')); })
        .finally(ready);
    } else {
      setDraft(EMPTY); ready();
    }
    return () => controller.abort();
  }, [answerSession, key, workspace]);

  useEffect(() => {
    if (!key || !draftReady || !['new', 'edit'].includes(mode) || owner !== recoveryPrincipal()) return;
    const timer = setTimeout(() => {
      const target = mode === 'edit' && selected ? `${key}:${selected.id}` : key;
      const value = mode === 'edit' && selected ? { revision: selected.revision, draft } : draft;
      if (!browserStorage.writeRaw('local', target, JSON.stringify(value))) setError(t('outputs.draftError'));
    }, 300);
    return () => clearTimeout(timer);
  }, [draft, draftReady, key, mode, owner, selected, t]);

  // Only a change of job or phase should restart the initial polling delay.
  const jobId = job?.id;
  const activePhase = job && comparisonActive(job) ? job.state : null;
  useEffect(() => {
    if (!jobId || !activePhase) return;
    const controller = new AbortController(); let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const next = await outcomeRequest<ComparisonJob>(workspace, `/comparisons/${jobId}`, 'GET', undefined, controller.signal);
        if (!controller.signal.aborted) { setJob(next); setJobs(previous => previous.map(row => row.id === next.id ? next : row)); if (comparisonActive(next)) timer = setTimeout(poll, document.hidden ? 4000 : 1000); }
      } catch { if (!controller.signal.aborted) { setError(t('outputs.progressError')); timer = setTimeout(poll, 4000); } }
    };
    timer = setTimeout(poll, 600);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [jobId, activePhase, workspace, t]);

  async function act(work: () => Promise<void>) {
    if (locked.current) return;
    locked.current = true; setBusy(true); setError(''); setNotice('');
    try { await work(); }
    catch (reason) { if (alive.current) setError(`${t('outputs.actionError')} ${reason instanceof Error ? reason.message : ''}`); }
    finally { locked.current = false; if (alive.current) setBusy(false); }
  }
  function accept(row: LearningOutcome) {
    if (!alive.current) return;
    setSelected(row); setMode('view'); setShowAnswer(false); setVersions([]); setConfirmed(false); setEnqueueFsrsTouched(false);
    setRows(previous => [row, ...previous.filter(value => value.id !== row.id)]);
  }
  function open(row: LearningOutcome) { persistDraft(); void act(async () => accept(await outcomeRequest(workspace, `/${row.id}`))); }
  function newDraft() {
    persistDraft(); let next = EMPTY;
    try { const cached = JSON.parse(browserStorage.readRaw('local', key) || 'null'); if (cached && typeof cached.body === 'string' && typeof cached.title === 'string') next = { ...EMPTY, ...cached }; } catch { /* Keep an empty editor if the local draft is invalid. */ }
    setDraft(next); setMode('new'); setConfirmed(false); setEnqueueFsrsTouched(false); setEnqueueFsrs(true); setNotice(''); setError('');
  }
  function startComparison() {
    persistDraft();
    setMode('compare'); setConfirmed(false); setError('');
  }
  function edit() {
    if (!selected) return;
    let next: Draft = { ...EMPTY, ...selected };
    try { const cached = JSON.parse(browserStorage.readRaw('local', `${key}:${selected.id}`) || 'null'); if (cached?.revision === selected.revision && typeof cached.draft?.body === 'string' && typeof cached.draft?.title === 'string') next = { ...EMPTY, ...cached.draft }; } catch { /* A stale draft cannot replace the current record. */ }
    setDraft(next); setMode('edit');
  }
  async function print() {
    await act(async () => {
      await import('@/components/common/RichMarkdownRenderer');
      flushSync(() => setShowAnswer(true));
      await new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
      await document.fonts.ready;
      window.print();
    });
  }
  function selectedSources() { return sources.filter(source => source.material_id); }
  const hasPaperSource = selectedSources().some((source) => {
    const mat = materials.find((row) => row.material_id === source.material_id) as
      | (MaterialInfo & { material_kind?: string })
      | undefined;
    return mat?.material_kind === 'paper';
  });
  useEffect(() => {
    if (!enqueueFsrsTouched) {
      setEnqueueFsrs(!hasPaperSource);
    }
  }, [hasPaperSource, enqueueFsrsTouched]);
  function save() {
    void act(async () => {
      if (mode === 'edit' && selected) {
        accept(await outcomeRequest(workspace, `/${selected.id}`, 'PUT', { revision: selected.revision, title: draft.title, body: draft.body, prompt: draft.prompt }));
        if (key) browserStorage.removeRaw('local', `${key}:${selected.id}`);
      } else {
        const includeFsrsFlag = mode === 'new' && (draft.kind === 'card' || draft.kind === 'mistake');
        const body = mode === 'compare' && job
          ? { kind: 'comparison', title: job.topic, job_id: job.id, confirmed }
          : { ...draft, sources: selectedSources(), confirmed, ...(includeFsrsFlag ? { enqueue_fsrs: enqueueFsrs } : {}) };
        const saved = await outcomeRequest<LearningOutcome>(workspace, '', 'POST', body);
        accept(saved);
        if (saved.kind === 'card' || saved.kind === 'mistake') {
          notifyClosedLoopUpdated();
        }
        if (mode === 'new') {
          if (key) browserStorage.removeRaw('local', key);
          setDraft(EMPTY);
        }
      }
      setNotice(t('outputs.saved'));
    });
  }
  function compare(retry?: ComparisonJob) {
    void act(async () => {
      const next = await outcomeRequest<ComparisonJob>(workspace, '/comparisons', 'POST', {
        topic: retry?.topic ?? topic, sources: retry?.sources ?? selectedSources(), locale: retry?.locale ?? i18n.language, retry_of: retry?.id ?? '',
      });
      if (alive.current) { setJob(next); setJobs(previous => [next, ...previous.filter(value => value.id !== next.id)]); setConfirmed(false); }
    });
  }

  const SourcePicker = <div className={styles.sources}>{sources.map((source, index) => {
    const material = materials.find(book => book.material_id === source.material_id);
    return <fieldset key={index}><legend>{t(index === 0 ? 'outputs.sourceA' : 'outputs.sourceB')}</legend>
      <label className={styles.label}>{t('outputs.material')}<select className={inputClass} value={source.material_id} onChange={event => { const book = materials.find(row => row.material_id === event.target.value); setSources(previous => previous.map((row, n) => n === index ? { material_id: book?.material_id ?? '', locator: 1, revision: book?.revision ?? 1 } : row)); }}>
        <option value="">{t('outputs.chooseSource')}</option>{materials.map(book => <option key={book.material_id} value={book.material_id}>{book.title}</option>)}
      </select></label>
      <label className={styles.label}>{t('outputs.locator')}<input type="number" min="1" max={material?.unit_count ?? 1} className={inputClass} disabled={!material} value={source.locator} onChange={event => setSources(previous => previous.map((row, n) => n === index ? { ...row, locator: Number(event.target.value) } : row))} /></label>
      {material && <p className={styles.help}>{t('outputs.sourceVersion', { revision: source.revision, count: material.unit_count })}</p>}
    </fieldset>;
  })}</div>;

  return <LearningShell title={t('outputs.title')} subtitle={t('outputs.subtitle')} icon={BookCopy}>
    <div className={styles.workspace}>
      <aside className={styles.library} aria-label={t('outputs.library')}>
        <div className={styles.toolbar}>
          <button className={buttonClass} onClick={newDraft} disabled={busy || !draftReady}><FilePlus2 size={16} />{t('outputs.new')}</button>
          <button className={buttonClass} onClick={startComparison} disabled={busy || !draftReady}>{t('outputs.compare')}</button>
          <button
            type="button"
            data-testid="outcomes-spatial-board-btn"
            className={`${buttonClass} ${mode === 'board' ? styles.primary : ''}`}
            onClick={() => {
              persistDraft();
              const defaultMatId =
                conceptMapMaterialId ||
                selected?.sources?.[0]?.material_id ||
                materials[0]?.material_id ||
                '';
              if (defaultMatId) setConceptMapMaterialId(defaultMatId);
              setMode('board');
            }}
          >
            <GitBranch size={16} />
            {t('Concept Map')}
          </button>
          <button type="button" data-testid="outcomes-cheatsheet-btn" className={`${buttonClass} ${styles.primary}`} onClick={() => setCheatsheetOpen(true)}><FileText size={16} />{t('closedLoop.cheatsheetBtn')}</button>
        </div>
        {loading ? <p role="status">{t('Loading...')}</p> : !error && !rows.length && <p className={styles.help}>{t('outputs.empty')}</p>}
        <nav>{rows.map(row => <button type="button" key={row.id} aria-current={selected?.id === row.id && mode === 'view'} onClick={() => open(row)} disabled={busy || !draftReady}>{row.title}<small>{t(`outputs.${row.kind}`)} · {t('outputs.revision', { revision: row.revision })}</small></button>)}</nav>
        {!!jobs.length && <details className={styles.history}><summary>{t('outputs.recentComparisons')}</summary><nav>{jobs.map(task => <button key={task.id} disabled={busy || !draftReady} onClick={() => { persistDraft(); void act(async () => { const value = await outcomeRequest<ComparisonJob>(workspace, `/comparisons/${task.id}`); if (alive.current) { setJob(value); setMode('compare'); setConfirmed(false); } }); }}>{task.topic}<small>{t(STATUS[task.state])}</small></button>)}</nav></details>}
      </aside>
      <div className={styles.main}>
        {error && <div className={`${styles.notice} ${styles.error}`} role="alert">{error} <button className={buttonClass} disabled={busy} onClick={() => setReload(value => value + 1)}>{t('outputs.refreshLists')}</button></div>}
        {notice && <p className={styles.notice} role="status">{notice}</p>}
        {!draftReady && <p role="status">{t('Loading...')}</p>}
        {mode === 'board' && (
          <section className={styles.form} data-testid="outcomes-concept-map-panel">
            <h2>{t('Traceable Concept Map')}</h2>
            <p className={styles.help}>
              {t('Build an interactive outline & mistake-linked concept map from any imported textbook or study material — zero mock cards.')}
            </p>
            {materials.length === 0 ? (
              <p className={styles.help}>
                {t('Import a PDF or textbook in Immersive Reading to generate a traceable concept map.')}
              </p>
            ) : (
              <div className="flex flex-wrap items-end gap-3">
                <label className={`${styles.label} min-w-[220px] flex-1`}>
                  {t('outputs.material')}
                  <select
                    className={inputClass}
                    value={conceptMapMaterialId || materials[0]?.material_id || ''}
                    onChange={(event) => setConceptMapMaterialId(event.target.value)}
                  >
                    {materials.map((book) => (
                      <option key={book.material_id} value={book.material_id}>
                        {book.title}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  data-testid="outcomes-open-concept-map-btn"
                  className={`${buttonClass} ${styles.primary}`}
                  onClick={() => {
                    if (!conceptMapMaterialId && materials[0]) {
                      setConceptMapMaterialId(materials[0].material_id);
                    }
                    setConceptMapOpen(true);
                  }}
                >
                  <GitBranch size={16} />
                  {t('Open Concept Map')}
                </button>
              </div>
            )}
          </section>
        )}
        {(mode === 'new' || mode === 'edit') && <form onSubmit={event => { event.preventDefault(); if (draftReady) save(); }}><fieldset className={styles.form} disabled={busy || !draftReady}>
          <h2>{t(mode === 'edit' ? 'outputs.edit' : 'outputs.new')}</h2>
          <label className={styles.label}>{t('outputs.name')}<input className={inputClass} required maxLength={300} value={draft.title} onChange={event => setDraft({ ...draft, title: event.target.value })} /></label>
          {mode === 'new' && <label className={styles.label}>{t('outputs.type')}<select className={inputClass} value={draft.kind} onChange={event => setDraft({ ...draft, kind: event.target.value as OutcomeKind })}>{KINDS.filter(kind => kind !== 'comparison').map(kind => <option key={kind} value={kind}>{t(`outputs.${kind}`)}</option>)}</select></label>}
          {(draft.kind === 'card' || draft.kind === 'mistake') && <label className={styles.label}>{t(draft.kind === 'card' ? 'outputs.recallPrompt' : 'outputs.mistakePrompt')}<input className={inputClass} required maxLength={4000} value={draft.prompt} onChange={event => setDraft({ ...draft, prompt: event.target.value })} /></label>}
          <label className={styles.label}>{t('outputs.explanation')}<textarea className={inputClass} required maxLength={100000} rows={12} value={draft.body} onChange={event => setDraft({ ...draft, body: event.target.value })} /></label>
          <p className={styles.help}>{t('outputs.noModelSave')}</p>
          {mode === 'new' && <details><summary>{t('outputs.attachSources')}</summary>{SourcePicker}</details>}
          {mode === 'new' && (draft.kind === 'card' || draft.kind === 'mistake') && (
            <label>
              <input
                type="checkbox"
                data-testid="outcome-enqueue-fsrs-checkbox"
                checked={enqueueFsrs}
                onChange={event => {
                  setEnqueueFsrsTouched(true);
                  setEnqueueFsrs(event.target.checked);
                }}
              />{' '}
              {t('outputs.enqueueMemory')}
            </label>
          )}
          {mode === 'new' && <label><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} /> {t('outputs.confirm')}</label>}
          <div className={styles.toolbar}><button type="submit" className={`${buttonClass} ${styles.primary}`} disabled={busy || (mode === 'new' && !confirmed)}><Save size={16} />{t(busy ? 'Saving...' : 'outputs.save')}</button>{mode === 'edit' && <button type="button" className={buttonClass} onClick={() => { persistDraft(); setMode('view'); }}>{t('Cancel')}</button>}</div>
        </fieldset></form>}
        {mode === 'compare' && <section className={styles.form}>
          <h2>{t('outputs.compare')}</h2><p className={styles.help}>{t('outputs.compareHelp')}</p>
          <label className={styles.label}>{t('outputs.topic')}<input className={inputClass} maxLength={300} value={topic} onChange={event => setTopic(event.target.value)} /></label>
          {SourcePicker}
          <div><button className={`${buttonClass} ${styles.primary}`} disabled={busy || comparisonActive(job) || !topic.trim() || selectedSources().length !== 2} onClick={() => compare()}>{t('outputs.generate')}</button></div>
          {job && <>
            <p role="status">{t(STATUS[job.state])}</p>
            {comparisonActive(job) && <div><p className={styles.help}>{t('outputs.leaveSafe')}</p><button className={buttonClass} disabled={busy} onClick={() => void act(async () => { const next = await outcomeRequest<ComparisonJob>(workspace, `/comparisons/${job.id}/cancel`, 'POST'); if (alive.current) setJob(next); })}>{t('outputs.cancel')}</button></div>}
            {['failed', 'interrupted', 'cancelled'].includes(job.state) && <div><p className={styles.help}>{t('outputs.retryHelp')}</p><button className={buttonClass} disabled={busy} onClick={() => compare(job)}>{t('outputs.retryModel')}</button></div>}
            {job.result && <article className={styles.article}><h2>{job.topic}</h2><p className={styles.help}>{t('outputs.reviewWarning')}</p>
              {job.result.points.map((point, index) => <section className={styles.point} key={index}><h3>{point.aspect}</h3>{(['a', 'b'] as const).map((side, sourceIndex) => <div key={side}><h4>{job.sources[sourceIndex].title} · {t('outputs.sourceLocation', { page: job.sources[sourceIndex].locator, revision: job.sources[sourceIndex].revision })}</h4><MarkdownRenderer content={point[side].explanation} />{point[side].quote && <blockquote className={styles.quote}><MarkdownRenderer content={point[side].quote!} /></blockquote>}</div>)}</section>)}
              <h3>{t('outputs.gaps')}</h3><MarkdownRenderer content={job.result.gaps} />
              {job.sources.map((source, index) => <details className={styles.source} key={index}><summary>{t('outputs.sourceSnapshot')} · {source.title} · {t('outputs.sourceLocation', { page: source.locator, revision: source.revision })}</summary><pre>{source.text}</pre></details>)}
              <label className="my-5 block"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} /> {t('outputs.confirm')}</label>
              <button className={`${buttonClass} ${styles.primary}`} disabled={busy || !confirmed} onClick={save}>{t('outputs.saveComparison')}</button>
            </article>}
          </>}
        </section>}
        {mode === 'view' && selected && <>
          <div className={styles.toolbar}>
            <button className={buttonClass} disabled={busy} onClick={edit}>{t('outputs.edit')}</button>
            {(selected.kind === 'card' || selected.kind === 'mistake') && (
              <button
                type="button"
                data-testid="outcome-to-fsrs-btn"
                className={`${buttonClass} ${styles.primary}`}
                disabled={busy}
                onClick={() =>
                  void act(async () => {
                    await outcomeRequest(workspace, `/${selected.id}/to-fsrs`, 'POST');
                    notifyClosedLoopUpdated();
                    setNotice(t('Added to your review queue (duplicate-safe).'));
                  })
                }
              >
                <Layers size={16} />
                {t('Add to review queue')}
              </button>
            )}
            <button className={buttonClass} disabled={busy} onClick={() => void act(() => downloadOutcome(workspace, selected))}><Download size={16} />{t('Download Markdown')}</button>
            <button className={buttonClass} disabled={busy} onClick={() => void print()}><Printer size={16} />{t('outputs.print')}</button>
            <button className={buttonClass} disabled={busy} onClick={() => void act(async () => { const history = await outcomeRequest<{ revision: number; title: string }[]>(workspace, `/${selected.id}/versions`); if (alive.current) setVersions(history); })}>{t('outputs.history')}</button>
          </div>
          <article className={styles.article} data-learning-output>
            <h2>{selected.title}</h2><p className={styles.help}>{t(`outputs.${selected.kind}`)} · {t('outputs.revision', { revision: selected.revision })}</p>
            {selected.prompt && <div className={styles.point}><MarkdownRenderer content={selected.prompt} />{!showAnswer && <button className={buttonClass} onClick={() => setShowAnswer(true)}>{t('outputs.reveal')}</button>}</div>}
            {(!selected.prompt || showAnswer) && <MarkdownRenderer content={selected.body} />}
            <h3 className="mt-7 font-semibold">{t('outputs.sources')}</h3>
            {!selected.sources.length && <p className={styles.help}>{t('outputs.noSources')}</p>}
            {selected.sources.map((source, index) => <details className={styles.source} key={index}><summary>{source.title} · {t('outputs.sourceLocation', { page: source.locator, revision: source.revision })}</summary><pre>{source.text}</pre></details>)}
          </article>
          {!!versions.length && <section className={styles.history}><h3>{t('outputs.history')}</h3><p className={styles.help}>{t('outputs.restoreHelp')}</p><ul>{versions.map(version => <li key={version.revision}><span>{t('outputs.revision', { revision: version.revision })} · {version.title}</span><button className={buttonClass} disabled={busy || version.revision === selected.revision} onClick={() => void act(async () => { accept(await outcomeRequest(workspace, `/${selected.id}/restore/${version.revision}`, 'POST')); setNotice(t('outputs.restored')); })}>{t('outputs.restoreCopy')}</button></li>)}</ul></section>}
        </>}
      </div>
    </div>
    <ExamCheatsheetModal
      open={cheatsheetOpen}
      onClose={() => setCheatsheetOpen(false)}
      onSavedToOutcomes={() => setReload(value => value + 1)}
    />
    {conceptMapOpen && (() => {
      const targetId = conceptMapMaterialId || materials[0]?.material_id || '';
      const targetMat = materials.find((m) => m.material_id === targetId);
      if (!targetId) return null;
      return (
        <LazyConceptMapModal
          open={conceptMapOpen}
          materialId={targetId}
          materialTitle={targetMat?.title || targetId}
          currentLocator={1}
          onJumpToLocator={(locator, sourceId, bboxNorm) => {
            setConceptMapOpen(false);
            router.push(buildSheetSourceUrl(sourceId || targetId, locator, bboxNorm, workspace));
          }}
          onClose={() => setConceptMapOpen(false)}
        />
      );
    })()}
    <style>{`@media print {
      @page { size: A4; margin: 18mm; }
      html:has([data-learning-output]), body:has([data-learning-output]) { height: auto !important; min-height: 0 !important; max-height: none !important; overflow: visible !important; }
      body { background: white !important; color: #111 !important; }
      body:has([data-learning-output]) *:not(:has([data-learning-output])):not([data-learning-output]):not([data-learning-output] *) { display: none !important; }
      body *:has([data-learning-output]) { display: block !important; position: static !important; width: 100% !important; height: auto !important; min-height: 0 !important; max-height: none !important; margin: 0 !important; padding: 0 !important; overflow: visible !important; contain: none !important; container-type: normal !important; }
      [data-learning-output] { --foreground: #111; --muted-foreground: #333; --background: white; --border: #ccc; width: 100%; max-width: none; background: white; color: #111; font-size: 11pt; line-height: 1.65; }
      [data-learning-output] button { display: none; }
      [data-learning-output] h2, [data-learning-output] h3 { break-after: avoid; }
      [data-learning-output] .katex-display { break-inside: avoid; }
    }`}</style>
  </LearningShell>;
}
