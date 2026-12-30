"use client";

import { SourceImage } from '@/shared/ui/SourceImage';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, Check, Loader2, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { type MaterialDetail } from '@/lib/reading-api';
import { activeWorkspaceId } from '@/lib/workspace-scope';
import { recoveryPrincipal } from '@/lib/recovery-principal';
import { browserStorage } from '@/shared/storage';
import { changePageRepair, getPageRepair, getPageRepairContext, pageRepairImage, pageRepairWorking, preparePageRepair, type PageRepairContext, type PageRepairState, type PageRepairTask, type PageView } from '@/lib/page-repair-api';
import styles from './PageCorrectionPanel.module.css';

const FULL: PageView = { rotation: 0, crop: [0, 0, 1, 1] };
const statusKeys: Record<PageRepairState, string> = {
  queued: 'Page correction queued', extracting: 'Extracting this page', loading_index: 'Reading the current search index',
  embedding: 'Updating vectors for this page', writing_index: 'Saving the candidate search index', verifying_index: 'Checking the candidate search index',
  ready: 'Ready for your review', applied: 'Correction applied', cancelled: 'Preparation cancelled', interrupted: 'Preparation interrupted', failed: 'Preparation failed',
};
function difference(before: string, after: string) {
  let start = 0; let end = 0;
  while (start < Math.min(before.length, after.length) && before[start] === after[start]) start++;
  while (end < Math.min(before.length, after.length) - start && before[before.length - end - 1] === after[after.length - end - 1]) end++;
  return { prefix: before.slice(Math.max(0, start - 90), start), removed: before.slice(start, before.length - end), added: after.slice(start, after.length - end), suffix: after.slice(after.length - end, after.length - end + 90) };
}

export interface PageCorrectionPanelProps {
  material: MaterialDetail; locator: number; onNavigate: (page: number) => void; onClose: () => void; onApplied?: () => Promise<unknown>;
}

/** The page owns a single candidate; leaving never cancels or applies it. */
export default function PageCorrectionPanel({ material, locator, onNavigate, onClose, onApplied }: PageCorrectionPanelProps) {
  const { t } = useTranslation();
  const [workspace] = useState(activeWorkspaceId);
  const [owner] = useState(recoveryPrincipal);
  const id = material.material_id;
  const localKey = owner ? 'deeptutor.pageCorrectionDraft.v1.' + [owner, workspace, id, locator].map(encodeURIComponent).join(':') : null;
  const [context, setContext] = useState<PageRepairContext | null>(null);
  const [text, setText] = useState('');
  const [view, setView] = useState<PageView>(FULL);
  const [task, setTask] = useState<PageRepairTask | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [image, setImage] = useState('');
  const [imageError, setImageError] = useState('');
  const [reload, setReload] = useState(0);
  const [engine, setEngine] = useState('native');
  const [oldRevision, setOldRevision] = useState('');
  const [draftSaved, setDraftSaved] = useState(false);
  const [draggingEdge, setDraggingEdge] = useState<'left' | 'top' | 'right' | 'bottom' | null>(null);
  const cropStageRef = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement>(null);
  const alive = useRef(true);
  const flushDraft = useRef(() => {});
  const working = pageRepairWorking(task?.state);
  const taskId = task?.id;
  const disabled = busy || working || !context;
  const matches = task?.state === 'ready' && task.base_revision === context?.revision && task.text === text && JSON.stringify(task.view) === JSON.stringify(view);
  const diff = useMemo(() => task?.state === 'ready' && task.text !== null ? difference(task.before_text, task.text) : null, [task]);
  flushDraft.current = () => {
    if (context && localKey && owner === recoveryPrincipal() && (text !== context.text || JSON.stringify(view) !== JSON.stringify({ ...FULL, ...context.view }))) {
      browserStorage.writeRaw('local', localKey, JSON.stringify({ revision: context.revision, text, view }));
    }
  };

  useEffect(() => {
    alive.current = true;
    const prior = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    panel.current?.focus();
    const flush = () => flushDraft.current();
    window.addEventListener('pagehide', flush);
    return () => { flush(); window.removeEventListener('pagehide', flush); alive.current = false; prior?.focus(); };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setError('');
    getPageRepairContext(id, locator, workspace, controller.signal).then(value => {
      setContext(value);
      const pending = value.tasks.find(row => row.base_revision === value.revision && row.state !== 'applied' && row.state !== 'cancelled');
      setTask(pending ?? value.tasks[0] ?? null);
      const candidate = pending?.text ?? value.text;
      const candidateView = pending?.view ?? { ...FULL, ...value.view };
      setText(candidate); setView(candidateView);
      if (localKey) {
        try {
          const draft = JSON.parse(browserStorage.readRaw('local', localKey) || 'null');
          if (draft?.revision === value.revision && typeof draft.text === 'string' && draft.text.length <= 64000 && draft.view && [0, 90, 180, 270].includes(draft.view.rotation) && Array.isArray(draft.view.crop) && draft.view.crop.length === 4 && draft.view.crop.every((n: unknown) => typeof n === 'number' && Number.isFinite(n) && n >= 0 && n <= 1)) {
            setText(draft.text); setView(draft.view); setDraftSaved(true);
          }
        } catch { /* An invalid local draft never replaces server text. */ }
      }
    }).catch((reason: unknown) => { if (!controller.signal.aborted) setError(String(reason instanceof Error ? reason.message : reason)); });
    return () => controller.abort();
  }, [id, locator, workspace, localKey, reload]);

  useEffect(() => {
    if (!context || !localKey || owner !== recoveryPrincipal()) return;
    const changed = text !== context.text || JSON.stringify(view) !== JSON.stringify({ ...FULL, ...context.view });
    if (!changed) { browserStorage.removeRaw('local', localKey); setDraftSaved(false); return; }
    const timer = setTimeout(() => setDraftSaved(browserStorage.writeRaw('local', localKey, JSON.stringify({ revision: context.revision, text, view }))), 250);
    return () => clearTimeout(timer);
  }, [context, localKey, owner, text, view]);

  useEffect(() => {
    const controller = new AbortController(); let url = '';
    setImage(''); setImageError('');
    const timer = setTimeout(() => {
      pageRepairImage(id, locator, { rotation: view.rotation, crop: [0, 0, 1, 1] }, workspace, controller.signal).then(blob => {
        if (controller.signal.aborted) return;
        url = URL.createObjectURL(blob); setImage(url);
      }).catch((reason: unknown) => { if (!controller.signal.aborted) setImageError(reason instanceof Error ? reason.message : String(reason)); });
    }, 180);
    return () => { clearTimeout(timer); controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [id, locator, view.rotation, workspace]);

  useEffect(() => {
    if (!draggingEdge) return;
    const onMove = (event: PointerEvent) => {
      const stage = cropStageRef.current;
      if (!stage) return;
      const rect = stage.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      setView(prev => {
        const next = [...prev.crop] as PageView['crop'];
        if (draggingEdge === 'left') {
          next[0] = Math.round(Math.max(0, Math.min(next[2] - 0.05, (event.clientX - rect.left) / rect.width)) * 100) / 100;
        } else if (draggingEdge === 'right') {
          next[2] = Math.round(Math.min(1, Math.max(next[0] + 0.05, (event.clientX - rect.left) / rect.width)) * 100) / 100;
        } else if (draggingEdge === 'top') {
          next[1] = Math.round(Math.max(0, Math.min(next[3] - 0.05, (event.clientY - rect.top) / rect.height)) * 100) / 100;
        } else if (draggingEdge === 'bottom') {
          next[3] = Math.round(Math.min(1, Math.max(next[1] + 0.05, (event.clientY - rect.top) / rect.height)) * 100) / 100;
        }
        return { ...prev, crop: next };
      });
    };
    const onUp = () => setDraggingEdge(null);
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp, { once: true });
    return () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
  }, [draggingEdge]);

  useEffect(() => {
    if (!taskId || !working) return;
    const controller = new AbortController(); let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const row = await getPageRepair(id, taskId, workspace, controller.signal);
        if (controller.signal.aborted) return;
        setTask(row);
        if (row.state === 'ready' && row.text !== null) { setText(row.text); setView(row.view); }
        if (pageRepairWorking(row.state)) timer = setTimeout(poll, document.hidden ? 5000 : 1000);
      } catch (reason) {
        if (!controller.signal.aborted) { setError(reason instanceof Error ? reason.message : String(reason)); timer = setTimeout(poll, 5000); }
      }
    };
    timer = setTimeout(poll, 600);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [id, taskId, working, workspace]);

  const prepare = async (method: string) => {
    if (!context) return;
    setBusy(true); setError('');
    try {
      const row = await preparePageRepair(id, { locator, base_revision: context.revision, engine: method,
        ...(method === 'manual' ? { text } : {}), ...(method === 'restore' ? { source_revision: Number(oldRevision) } : {}), ...view }, workspace);
      if (alive.current) { setTask(row); if (row.state === 'ready' && row.text !== null) setText(row.text); }
    } catch (reason) { if (alive.current) setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { if (alive.current) setBusy(false); }
  };
  const action = async (name: 'apply' | 'cancel' | 'resume') => {
    if (!task) return;
    setBusy(true); setError('');
    try {
      const row = await changePageRepair(id, task.id, name, workspace);
      if (!alive.current) return;
      setTask(row);
      if (name === 'apply') {
        if (localKey) browserStorage.removeRaw('local', localKey);
        setDraftSaved(false);
        const latest = await getPageRepairContext(id, locator, workspace);
        if (!alive.current) return;
        setContext(latest); setText(latest.text); setView({ ...FULL, ...latest.view });
        await onApplied?.();
      }
    } catch (reason) { if (alive.current) setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { if (alive.current) setBusy(false); }
  };

  return <section ref={panel} tabIndex={-1} aria-label={t('Correct this page')} className={styles.panel} data-page-correction="true" onKeyDown={event => {
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); onClose(); }
    if (event.key === 'Tab') {
      const elements = [...(panel.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), textarea:not(:disabled), select:not(:disabled), summary, [tabindex="0"]') ?? [])].filter(element => element.getClientRects().length > 0);
      const first = elements[0]; const last = elements.at(-1);
      if (event.shiftKey && (document.activeElement === first || document.activeElement === panel.current)) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    }
  }}>
    <header className={styles.header}>
      <div className={styles.heading}><h2>{t('Correct this page')}</h2><p className={styles.muted}>{t('Page {{page}} of {{total}}', { page: locator, total: material.unit_count })}{context ? ` · ${t('Text revision {{revision}}', { revision: context.revision })}` : ''}</p></div>
      <nav className={styles.navigation} aria-label={t('Page navigation')}>
        <button className={styles.button} aria-label={t('Previous page')} disabled={locator <= 1} onClick={() => onNavigate(locator - 1)}><ArrowLeft size={16} /></button>
        <button className={styles.button} aria-label={t('Next page')} disabled={locator >= material.unit_count} onClick={() => onNavigate(locator + 1)}><ArrowRight size={16} /></button>
        <button className={styles.button} aria-label={t('Close')} onClick={onClose}><X size={18} /></button>
      </nav>
    </header>
    <div className={styles.body}>
      {error && <div role="alert" className={styles.error}><p>{t('This action could not be completed. Reload the page to check its current state.')}</p><details><summary>{t('Details')}</summary>{error}</details><button className={styles.button} disabled={busy} onClick={() => setReload(value => value + 1)}>{t('Reload this page')}</button></div>}
      <div className={styles.columns}>
        <div className={styles.section}>
          <h3 className={styles.label}>{t('Original page')}</h3>
          <div className={styles.source}>
            {image ? (
              <div ref={cropStageRef} className={styles.cropStage} data-testid="visual-crop-stage">
                <SourceImage src={image} alt={t('Original page {{page}}', { page: locator })} />
                <div
                  data-testid="visual-crop-box"
                  className={styles.cropBox}
                  style={{
                    left: `${view.crop[0] * 100}%`,
                    top: `${view.crop[1] * 100}%`,
                    width: `${Math.max(5, (view.crop[2] - view.crop[0]) * 100)}%`,
                    height: `${Math.max(5, (view.crop[3] - view.crop[1]) * 100)}%`,
                  }}
                >
                  {!disabled && (
                    <>
                      <span
                        role="slider"
                        aria-label={t('Crop left')}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={Math.round(view.crop[0] * 100)}
                        data-testid="crop-handle-left"
                        className={`${styles.cropHandle} ${styles.cropHandleLeft}`}
                        style={{ left: 0 }}
                        onPointerDown={e => { e.preventDefault(); setDraggingEdge('left'); }}
                      />
                      <span
                        role="slider"
                        aria-label={t('Crop right')}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={Math.round(view.crop[2] * 100)}
                        data-testid="crop-handle-right"
                        className={`${styles.cropHandle} ${styles.cropHandleRight}`}
                        style={{ left: '100%' }}
                        onPointerDown={e => { e.preventDefault(); setDraggingEdge('right'); }}
                      />
                      <span
                        role="slider"
                        aria-label={t('Crop top')}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={Math.round(view.crop[1] * 100)}
                        data-testid="crop-handle-top"
                        className={`${styles.cropHandle} ${styles.cropHandleTop}`}
                        style={{ top: 0 }}
                        onPointerDown={e => { e.preventDefault(); setDraggingEdge('top'); }}
                      />
                      <span
                        role="slider"
                        aria-label={t('Crop bottom')}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={Math.round(view.crop[3] * 100)}
                        data-testid="crop-handle-bottom"
                        className={`${styles.cropHandle} ${styles.cropHandleBottom}`}
                        style={{ top: '100%' }}
                        onPointerDown={e => { e.preventDefault(); setDraggingEdge('bottom'); }}
                      />
                    </>
                  )}
                </div>
              </div>
            ) : imageError ? <p className={styles.error}>{t('The original page could not be loaded.')}</p> : <p role="status" className={styles.muted}>{t('Loading original page')}</p>}
          </div>
          <p className={styles.muted}>{t('Check formulas and conditions against the original. The source PDF stays unchanged.')}</p>
          <details className={styles.details}><summary>{t('Rotate, crop or extract again')}</summary>
            <div className={styles.tools}>
              <label className={styles.field}>{t('Rotation')}<select className={styles.input} disabled={disabled} value={view.rotation} onChange={event => setView({ ...view, rotation: Number(event.target.value) as PageView['rotation'] })}>{[0, 90, 180, 270].map(value => <option key={value} value={value}>{value}°</option>)}</select></label>
              <label className={styles.field}>{t('Extraction method')}<select className={styles.input} disabled={disabled} value={engine} onChange={event => setEngine(event.target.value)}><option value="native">{t('PDF text layer (fast)')}</option><option value="configured">{t('Configured document parser')}</option></select></label>
            </div>
            <p className={styles.muted}>{t('Crop coordinates use the unrotated page, from 0 to 100 percent.')}</p>
            <div className={styles.crop}>{['Crop left', 'Crop top', 'Crop right', 'Crop bottom'].map((label, index) => <label className={styles.field} key={label}>{t(label)}<input type="number" min={0} max={100} step={1} className={styles.input} disabled={disabled} value={Math.round(view.crop[index] * 100)} onChange={event => { const crop = [...view.crop] as PageView['crop']; crop[index] = Math.max(0, Math.min(100, Number(event.target.value))) / 100; setView({ ...view, crop }); }} /></label>)}</div>
            <div className={styles.tools}><button className={styles.button} disabled={disabled} onClick={() => void prepare(engine)}>{t('Re-extract this page')}</button><button className={styles.button} disabled={disabled} onClick={() => setView(FULL)}>{t('Reset page view')}</button></div>
            <p className={styles.muted}>{t('The configured parser may take longer. Only this page is processed.')}</p>
          </details>
        </div>
        <div className={styles.section}>
          <label className={styles.label} htmlFor="page-correction-text">{t('Text used for learning')}</label>
          {context ? <textarea id="page-correction-text" className={styles.editor} value={text} maxLength={64000} disabled={busy || working} spellCheck={false} onChange={event => { setDraftSaved(false); setText(event.target.value); }} /> : <div className={styles.loading} aria-busy="true" />}
          <p className={styles.muted}>{draftSaved ? t('Editing draft saved on this device') : t('Prepare a candidate before applying your edits.')}</p>
          {task && <div className={styles.status} role="status">{working ? <Loader2 size={16} className={styles.spin} /> : task.state === 'applied' ? <Check size={16} /> : null}<div><p>{t(statusKeys[task.state])}</p>{working && <p className={styles.muted}>{t('You can leave this page and return to the same preparation.')}</p>}{task.state === 'ready' && <p className={styles.muted}>{task.index?.scope === 'reading_and_index' ? t('The correction will update this textbook and its linked search index.') : t('This material has no linked search index. Only its reading text will change.')}</p>}{task.error && <p className={styles.error}>{task.error}</p>}</div></div>}
          {diff && <details open className={styles.details}><summary>{t('Changes to review')}</summary><p className={styles.muted}>{t('Removed text is crossed out; added text is underlined.')}</p><pre className={`${styles.text} ${styles.diff}`}>{diff.prefix}<del>{diff.removed.slice(0, 1800)}</del><ins>{diff.added.slice(0, 1800)}</ins>{diff.suffix}</pre>{(diff.removed.length > 1800 || diff.added.length > 1800) && <p className={styles.muted}>{t('Change preview shortened. Check the full text above and the current version below.')}</p>}</details>}
          {context && <details className={styles.details}><summary>{t('Current saved text')}</summary><pre className={styles.text}>{context.text || t('This page has no extracted text.')}</pre></details>}
          {!!context?.revisions.length && <details className={styles.details}><summary>{t('Earlier text versions')}</summary><p className={styles.muted}>{t('Restoring text creates a new candidate. Notes and learning records are not restored.')}</p><div className={styles.tools}><label className={styles.field}>{t('Text revision')}<select className={styles.input} value={oldRevision} disabled={disabled} onChange={event => setOldRevision(event.target.value)}><option value="">{t('Choose a version')}</option>{context.revisions.map(revision => <option key={revision} value={revision}>{t('Text revision {{revision}}', { revision })}</option>)}</select></label><button className={styles.button} disabled={disabled || !oldRevision} onClick={() => void prepare('restore')}>{t('Prepare restored text')}</button></div></details>}
        </div>
      </div>
    </div>
    <footer className={styles.footer}>
      <p className={styles.muted}>{task?.state === 'applied' ? t('Saved. Future learning uses this text revision.') : t('The current version stays usable until you confirm.')}</p>
      <div className={styles.actions}>
        {task && (working || task.state === 'ready') && <button className={styles.button} disabled={busy} onClick={() => void action('cancel')}>{t('Cancel preparation')}</button>}
        {task && ['failed', 'interrupted'].includes(task.state) && <button className={styles.button} disabled={busy} onClick={() => void action('resume')}>{t('Resume preparation')}</button>}
        {matches ? <button className={`${styles.button} ${styles.primary}`} disabled={busy} onClick={() => void action('apply')}>{t('Confirm and apply')}</button> : <button className={`${styles.button} ${styles.primary}`} disabled={disabled || text === context?.text && JSON.stringify(view) === JSON.stringify({ ...FULL, ...context?.view })} onClick={() => void prepare('manual')}>{t('Prepare correction')}</button>}
      </div>
    </footer>
  </section>;
}
