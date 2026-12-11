import { apiFetch, apiUrl, requestJson } from '@/shared/api/client';
import { scopedUrl } from '@/lib/workspace-scope';

export interface OutcomeSource { material_id: string; locator: number; revision: number; title: string; unit: string; text: string; text_sha256: string }
export interface SourceSelection { material_id: string; locator: number; revision: number }
export type OutcomeKind = 'note' | 'card' | 'mistake' | 'comparison';
export interface LearningOutcome { id: string; revision: number; kind: OutcomeKind; title: string; body: string; prompt: string; sources: OutcomeSource[]; updated_at: number }
export interface ComparisonPoint { aspect: string; a: { explanation: string; quote: string | null }; b: { explanation: string; quote: string | null } }
export interface ComparisonJob { id: string; state: 'queued' | 'generating' | 'checking' | 'completed' | 'failed' | 'cancelled' | 'interrupted'; topic: string; locale: string; sources: OutcomeSource[]; result?: { points: ComparisonPoint[]; gaps: string }; error?: string; usage_receipt?: { summary?: { total_tokens?: number } } }
export const comparisonActive = (job?: ComparisonJob | null) => !!job && ['queued', 'generating', 'checking'].includes(job.state);
export function outcomeRequest<T>(workspace: string, path = '', method = 'GET', body?: unknown, signal?: AbortSignal) {
  return requestJson<T>(scopedUrl(`/api/reading/outcomes${path}`, workspace), { method, signal, cache: 'no-store', ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) });
}
export async function downloadOutcome(workspace: string, row: LearningOutcome) {
  const response = await apiFetch(apiUrl(scopedUrl(`/api/reading/outcomes/${row.id}/export`, workspace)));
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a'); link.href = url; link.download = `${row.title.replace(/[\\/:*?"<>|]/g, '_')}.md`; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
