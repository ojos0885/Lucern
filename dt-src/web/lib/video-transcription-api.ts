import { apiFetch, apiUrl } from '@/lib/api';

export interface VideoTranscriptionJob {
  id: string;
  state: string;
  error: string | null;
  completed: number;
  total: number | null;
  unit: 'bytes' | 'seconds';
  applied_revision?: number;
  warnings: string[];
}
export interface VideoTranscriptionStatus {
  job: VideoTranscriptionJob | null;
  model_ready: boolean;
  dependencies_ready: boolean;
  download_bytes: number;
  revision: number;
}
export const TRANSCRIPTION_ACTIVE = new Set(['queued', 'downloading_audio', 'downloading_model', 'loading_model', 'transcribing', 'saving']);

export async function videoTranscriptionRequest<T>(material: string, path: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await apiFetch(apiUrl(`/api/reading/materials/${encodeURIComponent(material)}/${path}`), {
    method, cache: 'no-store', signal,
    ...(body === undefined ? {} : {headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)}),
  });
  if (!response.ok) throw new Error(response.status === 409 ? 'changed' : response.status === 404 ? 'missing' : 'request_failed');
  return response.json() as Promise<T>;
}
export async function checkVoiceSttConfigured(): Promise<boolean> {
  const capRes = await apiFetch(apiUrl('/api/voice/capabilities'));
  if (!capRes.ok) return false;
  const cap = (await capRes.json()) as { stt_configured?: boolean };
  return Boolean(cap?.stt_configured);
}

export async function cloudTranscribeVideoMaterial(
  material: string,
  file: File,
  baseRevision: number,
  language?: string,
): Promise<{ revision: number; segments: number; engine: string; timed: boolean }> {
  const form = new FormData();
  form.append('file', file);
  form.append('base_revision', String(baseRevision));
  if (language && language !== 'auto') form.append('language', language);
  const res = await apiFetch(
    apiUrl(`/api/reading/materials/${encodeURIComponent(material)}/cloud-transcribe`),
    { method: 'POST', body: form },
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'request_failed');
  }
  return res.json() as Promise<{ revision: number; segments: number; engine: string; timed: boolean }>;
}

export async function transcribeLectureWavChunk(payload: {
  wavBlob: Blob;
  signal?: AbortSignal;
  startSeconds: number;
  language?: string;
  workspaceId?: string;
  materialId?: string;
}): Promise<{
  ok: boolean;
  engine: string;
  text: string;
  segments: Array<{ start: number; end?: number; clock?: string; text: string; source?: string }>;
  message: string;
}> {
  const form = new FormData();
  form.append('file', payload.wavBlob, 'lecture_chunk.wav');
  form.append('start_seconds', String(Math.max(0, payload.startSeconds)));
  form.append('language', payload.language || 'zh');
  if (payload.workspaceId) form.append('workspace_id', payload.workspaceId);
  if (payload.materialId) form.append('material_id', payload.materialId);
  const res = await apiFetch(apiUrl('/api/reading/browser-sidecar/transcribe-wav'), {
    method: 'POST',
    body: form,
    signal: payload.signal,
  });
  if (res.status === 503) {
    return {
      ok: false,
      engine: 'memory_critical',
      text: '',
      segments: [],
      message: 'memory_critical',
    };
  }
  if (!res.ok) {
    throw new Error('lecture_transcribe_failed');
  }
  return res.json() as Promise<{
    ok: boolean;
    engine: string;
    text: string;
    segments: Array<{ start: number; end?: number; clock?: string; text: string; source?: string }>;
    message: string;
  }>;
}

export interface SidecarStreamStep {
  id: string;
  title: string;
  status: 'pending' | 'in_progress' | 'done' | 'failed' | 'skipped';
  detail?: string;
}

export interface SidecarStreamCitation {
  source_id: string;
  material_id: string;
  workspace_id: string;
  locator: number;
  title: string;
  snippet: string;
  kind?: 'material' | 'video';
}

export async function streamBrowserSidecarAsk(
  payload: {
    title: string;
    timestamp_seconds: number;
    question: string;
    history: Array<{ role: 'user' | 'assistant'; content: string }>;
    recent_subtitles?: string;
    image_base64?: string;
    language?: string;
    workspace_id?: string;
    material_id?: string;
    keyframe_id?: string;
    rag_mode?: 'auto' | 'workspace' | 'library' | 'off';
    include_cognition?: boolean;
  },
  callbacks: {
    signal?: AbortSignal;
    onStepsSnapshot?: (steps: SidecarStreamStep[]) => void;
    onCitations?: (sources: SidecarStreamCitation[]) => void;
    onDelta?: (text: string) => void;
    onDone?: (meta: { vision_used?: boolean; vision_required?: boolean; elapsed_ms?: number }) => void;
    onError?: (err: { code?: string; message?: string; retryable?: boolean; partial_preserved?: boolean }) => void;
  },
): Promise<boolean> {
  const res = await apiFetch(apiUrl('/api/reading/browser-sidecar/ask/stream'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(payload),
    signal: callbacks.signal,
  });
  if (!res.ok || !res.body) {
    return false;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  const dispatchBlock = (block: string) => {
    let eventName = 'message';
    const dataLines: string[] = [];
    for (const rawLine of block.split(/\r?\n/)) {
      if (rawLine.startsWith('event:')) {
        eventName = rawLine.slice(6).trim();
      } else if (rawLine.startsWith('data:')) {
        dataLines.push(rawLine.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    let parsed: Record<string, unknown> = {};
    try {
      parsed = JSON.parse(dataLines.join('\n')) as Record<string, unknown>;
    } catch {
      return;
    }
    if (eventName === 'steps_snapshot' && Array.isArray(parsed.steps)) {
      callbacks.onStepsSnapshot?.(parsed.steps as SidecarStreamStep[]);
    } else if (eventName === 'citations' && Array.isArray(parsed.sources)) {
      callbacks.onCitations?.(parsed.sources as SidecarStreamCitation[]);
    } else if (eventName === 'delta' && typeof parsed.text === 'string') {
      callbacks.onDelta?.(parsed.text);
    } else if (eventName === 'done') {
      callbacks.onDone?.(parsed as { vision_used?: boolean; vision_required?: boolean; elapsed_ms?: number });
    } else if (eventName === 'error') {
      callbacks.onError?.(parsed as { code?: string; message?: string; retryable?: boolean; partial_preserved?: boolean });
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx = buffer.indexOf('\n\n');
    while (idx !== -1) {
      const block = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      if (block.trim()) dispatchBlock(block);
      idx = buffer.indexOf('\n\n');
    }
  }
  if (buffer.trim()) dispatchBlock(buffer);
  return true;
}

export async function fetchKeyframeAsDataUrl(imagePath: string): Promise<string> {
  const res = await apiFetch(apiUrl(imagePath));
  if (!res.ok) return '';
  const blob = await res.blob();
  return new Promise<string>((resolve) => {
    const reader = new FileReader();
    reader.onloadend = () => resolve(String(reader.result || ''));
    reader.readAsDataURL(blob);
  });
}

export const TRANSCRIPT_UNAVAILABLE = new Set(['youtube-no-captions', 'bilibili-no-subtitles', 'bilibili-chapters-only', 'media-pending', 'media-no-speech']);
