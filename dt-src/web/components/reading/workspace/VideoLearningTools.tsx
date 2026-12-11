'use client';

import Link from 'next/link';
import { Captions, ChevronDown, FileText, Film, ListChecks, Upload, Zap } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import {useChatStateAdapter} from '@/features/chat/ChatStateAdapter';
import { useVideoLearningText } from '@/hooks/useVideoLearningText';
import { READER_ASK_EVENT } from '@/components/reading/ReaderPane';
import { LiveProgressChecklist, type ProgressStepItem } from '@/shared/ui';
import {
  TRANSCRIPTION_ACTIVE,
  checkVoiceSttConfigured,
  cloudTranscribeVideoMaterial,
  videoTranscriptionRequest,
  type VideoTranscriptionStatus,
} from '@/lib/video-transcription-api';
import type { TranscriptRow } from './types';

const button = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-lg px-3 text-sm font-medium text-[var(--foreground)] hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]';

export function VideoLearningTools({ materialId, revision, transcript, unavailable, onRefresh }: {
  materialId: string; revision: number; transcript: TranscriptRow[]; unavailable: boolean;
  onRefresh: () => Promise<unknown>;
}) {
  const text = useVideoLearningText();
  const {state:chat} = useChatStateAdapter();
  const [expanded, setExpanded] = useState(false);
  const [status, setStatus] = useState<VideoTranscriptionStatus | null>(null);
  const [language, setLanguage] = useState('zh');
  const [busy, setBusy] = useState(false);
  const [cloudBusy, setCloudBusy] = useState(false);
  const [cloudHint, setCloudHint] = useState<'none' | 'unconfigured' | 'done'>('none');
  const [error, setError] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const cloudAudioInput = useRef<HTMLInputElement>(null);
  const refresh = useRef(onRefresh);
  const request = useRef(0);
  const job = status?.job;
  const active = !!job && TRANSCRIPTION_ACTIVE.has(job.state);
  const usable = !unavailable && transcript.length > 0 && !active;
  useEffect(() => { refresh.current = onRefresh; }, [onRefresh]);

  useEffect(() => {
    const version = ++request.current;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const value = await videoTranscriptionRequest<VideoTranscriptionStatus>(materialId, 'local-transcription', 'GET', undefined, controller.signal);
        if (version !== request.current) return;
        setStatus(value);
        setError('');
        if (value.job?.state === 'completed' && (value.job.applied_revision ?? 0) > revision) await refresh.current();
        if (value.job && TRANSCRIPTION_ACTIVE.has(value.job.state)) timer = setTimeout(poll, document.hidden ? 5000 : 1500);
      } catch {
        if (!controller.signal.aborted && version === request.current) setError('status_failed');
      }
    }
    void poll();
    return () => { ++request.current; controller.abort(); clearTimeout(timer); };
  }, [materialId, revision, job?.id, active]);

  async function action(kind: 'start' | 'cancel' | 'subtitles', file?: File) {
    if (busy) return;
    setBusy(true); setError('');
    try {
      if (kind === 'subtitles' && file) {
        if (file.size > 2 * 1024 * 1024 || !/\.(srt|vtt)$/i.test(file.name)) throw new Error('subtitle_format');
        await videoTranscriptionRequest(materialId, 'timed-subtitles', 'PUT', {base_revision: revision, text: await file.text()});
        await refresh.current();
      } else {
        const path = kind === 'cancel' ? `local-transcription/${job?.id}/cancel` : 'local-transcription';
        const value = await videoTranscriptionRequest<VideoTranscriptionStatus>(materialId, path, 'POST',
          kind === 'start' ? {base_revision: revision, language} : undefined);
        setStatus(value);
        if (value.job?.state === 'completed') await refresh.current();
      }
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'request_failed'); }
    finally { setBusy(false); if (input.current) input.current.value = ''; }
  }

  function ask(kind: 'points' | 'article') {
    if (!usable) return;
    window.dispatchEvent(new CustomEvent(READER_ASK_EVENT, {detail: {
      quote: transcript[0].text, locator: transcript[0].locator, unit: 'segment', prompt: text(kind), videoTask: kind,
    }}));
  }

  function askSlidesFallback() {
    if (chat.isStreaming) return;
    window.dispatchEvent(new CustomEvent(READER_ASK_EVENT, {detail: {
      quote: text('extract_from_slides'),
      locator: 1,
      unit: 'segment',
      prompt: text('prompt_slide_points'),
      videoTask: 'points',
    }}));
  }

  async function triggerCloudFastStt() {
    if (busy || cloudBusy || active) return;
    setError('');
    setCloudHint('none');
    try {
      const configured = await checkVoiceSttConfigured();
      if (!configured) {
        setCloudHint('unconfigured');
        return;
      }
      cloudAudioInput.current?.click();
    } catch {
      setCloudHint('unconfigured');
    }
  }

  async function uploadCloudFastStt(file: File) {
    if (busy || cloudBusy || active) return;
    setCloudBusy(true);
    setError('');
    setCloudHint('none');
    try {
      await cloudTranscribeVideoMaterial(materialId, file, revision, language);
      setCloudHint('done');
      await refresh.current();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'request_failed');
    } finally {
      setCloudBusy(false);
      if (cloudAudioInput.current) cloudAudioInput.current.value = '';
    }
  }

  const progress = job?.total && job.total > 0 ? Math.min(100, Math.round(job.completed / job.total * 100)) : null;
  const amount = job?.unit === 'bytes' ? `${Math.round((job.completed || 0) / 1048576)} MB` : `${Math.floor((job?.completed || 0) / 60)}:${String(Math.floor((job?.completed || 0) % 60)).padStart(2, '0')}`;
  const transcriptionSteps: ProgressStepItem[] = cloudBusy
    ? [
        {
          id: 'cloud-stt',
          title: text('cloud_fast_stt_busy'),
          status: 'in_progress',
        },
      ]
    : active && job
      ? [
          {
            id: job.id || 'local-stt',
            title: text(`state_${job.state}`),
            status: 'in_progress',
            detail: job.completed > 0 ? `${amount}${progress !== null ? ` · ${progress}%` : ''}` : undefined,
            actions: [
              {
                kind: 'cancel_job',
                label: text('cancel'),
                disabled: busy,
              },
            ],
          },
        ]
      : [];
  return <section data-video-tools className="mb-4 border-b border-[var(--border)] pb-3">
    <div className="flex flex-wrap items-center gap-1" aria-label={text('tools')}>
      <button type="button" className={button} aria-expanded={expanded} aria-controls="video-transcript-options" onClick={() => setExpanded(v => !v)}><Captions size={16} aria-hidden="true" />{text('subtitles')}<ChevronDown size={14} aria-hidden="true" /></button>
      <button type="button" className={button} disabled={!usable||chat.isStreaming} onClick={() => ask('points')}><ListChecks size={16} aria-hidden="true" />{text('points')}</button>
      <button type="button" className={button} disabled={!usable||chat.isStreaming} onClick={() => ask('article')}><FileText size={16} aria-hidden="true" />{text('article')}</button>
      {unavailable && !active && (
        <button type="button" data-testid="video-slide-points-fallback" className={button} disabled={chat.isStreaming} onClick={askSlidesFallback}>
          <Film size={15} aria-hidden="true" />
          {text('extract_from_slides')}
        </button>
      )}
    </div>
    {expanded && <div id="video-transcript-options" className="space-y-3 px-2 pt-3 text-sm leading-6">
      <p className="max-w-[68ch] text-[var(--muted-foreground)]">{text('intro')}</p>
      <div className="flex flex-wrap items-center gap-2">
        <input ref={input} type="file" accept=".srt,.vtt" className="hidden" aria-label={text('import')} onChange={event => { const file = event.target.files?.[0]; if (file) void action('subtitles', file); }} />
        <input ref={cloudAudioInput} type="file" accept="audio/*,video/*" className="hidden" aria-label={text('cloud_fast_stt')} onChange={event => { const file = event.target.files?.[0]; if (file) void uploadCloudFastStt(file); }} />
        <button type="button" className={`${button} border border-[var(--border)]`} disabled={busy || cloudBusy || active} onClick={() => input.current?.click()}><Upload size={15} aria-hidden="true" />{text('import')}</button>
        <label className="flex min-h-10 items-center gap-2">{text('language')}<select className="min-h-10 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2" value={language} disabled={busy || cloudBusy || active} onChange={event => setLanguage(event.target.value)}><option value="zh">{text('chinese')}</option><option value="en">{text('english') || 'English'}</option><option value="auto">{text('auto')}</option></select></label>
        <button type="button" className={`${button} border border-[var(--border)]`} disabled={busy || cloudBusy || active || !status?.dependencies_ready} onClick={() => void action('start')}>{text(['cancelled', 'interrupted', 'failed'].includes(job?.state || '') ? 'resume' : 'start')}</button>
        <button type="button" data-testid="video-cloud-fast-stt-btn" className={`${button} border border-primary/35 bg-primary/5 text-[var(--primary)]`} disabled={busy || cloudBusy || active} onClick={() => void triggerCloudFastStt()}>
          <Zap size={14} aria-hidden="true" />
          {cloudBusy ? text('cloud_fast_stt_busy') : text('cloud_fast_stt')}
        </button>
      </div>
      {cloudHint === 'unconfigured' && (
        <p role="status" className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-muted/40 px-2.5 py-2 text-xs text-[var(--muted-foreground)]">
          <span>{text('cloud_fast_stt_unconfigured')}</span>
          <Link href="/settings/voice" className="font-semibold text-[var(--primary)] underline underline-offset-2">
            {text('cloud_fast_stt_setup')}
          </Link>
        </p>
      )}
      {cloudHint === 'done' && (
        <p role="status" className="text-xs text-emerald-700 dark:text-emerald-300">
          {text('cloud_fast_stt_done')}
        </p>
      )}
      <p className="max-w-[68ch] text-xs text-[var(--muted-foreground)]">{text('cloud_fast_stt_hint')}</p>
      <p className="max-w-[68ch] text-[var(--muted-foreground)]">{text(status?.model_ready ? 'local_ready' : 'model_download')}</p>
      {status && !status.dependencies_ready && <p role="alert">{text('video_components_missing')}</p>}
      <p className="max-w-[68ch] text-[var(--muted-foreground)]">{text('analysis_cost')}</p>
    </div>}
    {transcriptionSteps.length > 0 && (
      <div className="mt-3 px-2">
        <LiveProgressChecklist
          mode="execution"
          variant="card-compact"
          live
          autoCollapseOnSettle={false}
          steps={transcriptionSteps}
          summaryDetail={
            !cloudBusy && job && job.completed > 0
              ? `${amount}${progress !== null ? ` · ${progress}%` : ''}`
              : undefined
          }
          onAction={(kind) => {
            if (kind === 'cancel_job') void action('cancel');
          }}
        />
      </div>
    )}
    {!active && job?.state === 'completed' && expanded && <p role="status" className="mt-3 px-2 text-sm text-[var(--muted-foreground)]">{text('completed')}</p>}
    {!active && job && ['cancelled', 'interrupted'].includes(job.state) && <p role="status" className="mt-3 px-2 text-sm">{text('paused')}</p>}
    {(error || job?.error && job.state === 'failed') && <p role="alert" className="mt-3 px-2 text-sm text-[var(--destructive)]">{text(error || job?.error || 'request_failed')}</p>}
    {job?.warnings?.length ? <p className="mt-3 px-2 text-sm text-[var(--muted-foreground)]">{text('video_check_transcript')}</p> : null}
    {unavailable && !expanded && !active && <p className="mt-2 px-3 text-sm text-[var(--muted-foreground)]">{text('needs_transcript')}</p>}
  </section>;
}
