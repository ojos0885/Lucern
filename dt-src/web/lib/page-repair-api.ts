import { apiFetch, apiUrl, requestJson } from '@/shared/api/client';
import { scopedUrl } from '@/lib/workspace-scope';

export interface PageView { rotation: 0 | 90 | 180 | 270; crop: [number, number, number, number] }
export type PageRepairState = 'queued' | 'extracting' | 'loading_index' | 'embedding' | 'writing_index' | 'verifying_index' | 'ready' | 'applied' | 'cancelled' | 'interrupted' | 'failed';
export interface PageRepairTask {
  id: string; material_id: string; locator: number; base_revision: number;
  state: PageRepairState; text: string | null; before_text: string;
  view: PageView; engine: string; error?: string; applied_revision?: number;
  index?: { scope: 'reading_only' | 'reading_and_index'; reused_vectors: number; embedded_nodes: number };
}
export interface PageRepairContext {
  revision: number; text: string; view: Partial<PageView>; revisions: number[]; tasks: PageRepairTask[];
}
const root = (id: string) => `/api/reading/materials/${encodeURIComponent(id)}`;
export const pageRepairWorking = (state?: PageRepairState) => state != null && ['queued', 'extracting', 'loading_index', 'embedding', 'writing_index', 'verifying_index'].includes(state);
export function getPageRepairContext(id: string, page: number, workspace: string, signal?: AbortSignal) {
  return requestJson<PageRepairContext>(scopedUrl(`${root(id)}/page-repair-context/${page}`, workspace), { cache: 'no-store', signal });
}
export function getPageRepair(id: string, task: string, workspace: string, signal?: AbortSignal) {
  return requestJson<PageRepairTask>(scopedUrl(`${root(id)}/page-repairs/${task}`, workspace), { cache: 'no-store', signal });
}
export function preparePageRepair(id: string, plan: { locator: number; base_revision: number; text?: string; engine: string; source_revision?: number } & PageView, workspace: string) {
  return requestJson<PageRepairTask>(scopedUrl(`${root(id)}/page-repairs`, workspace), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(plan) });
}
export function changePageRepair(id: string, task: string, action: 'cancel' | 'resume' | 'apply', workspace: string) {
  return requestJson<PageRepairTask>(scopedUrl(`${root(id)}/page-repairs/${task}/${action}`, workspace), { method: 'POST' });
}
export async function pageRepairImage(id: string, page: number, view: PageView, workspace: string, signal?: AbortSignal) {
  const [left, top, right, bottom] = view.crop;
  const query = new URLSearchParams({ rotation: String(view.rotation), left: String(left), top: String(top), right: String(right), bottom: String(bottom) });
  const response = await apiFetch(apiUrl(scopedUrl(`${root(id)}/page-image/${page}?${query}`, workspace)), { cache: 'no-store', signal });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.blob();
}
