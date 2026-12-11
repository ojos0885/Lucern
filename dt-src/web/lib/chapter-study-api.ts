import { apiFetch } from '@/lib/api';
import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope';
import { readingSessionRoute } from '@/lib/learning-routes';

export interface ChapterGoal { text: string; self_checked: boolean }
export interface ChapterStudy {
  study_id: string; workspace_id: string; session_id: string; material_id: string;
  material_revision: number; page_from: number; page_to: number; title: string;
  goals: ChapterGoal[]; next_focus: string; note: string; resume_locator: number;
  version: number; updated_at: number; resume_available?: boolean;
  content_workspace_id?: string; content_workspace_name?: string;
}
export type ChapterCheckpoint = Omit<ChapterStudy, 'study_id' | 'version' | 'updated_at' | 'resume_available'> & {
  expected_version: number; request_id: string;
};
export interface ChapterJournal {
  study: ChapterStudy; entries: ChapterStudy[]; next_before_version: number | null;
  recorded_answers: {entry_id: number; result: string; locator: number}[];
  answers_truncated: boolean;
}
export class ChapterStudyError extends Error {
  constructor(public status: number) { super('Chapter study request failed'); }
}
async function request<T>(path: string, workspaceId: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(scopedUrl(`/api/reading/studies${path}`, workspaceId), {
    ...init, headers: {'Content-Type': 'application/json'}, signal: AbortSignal.timeout(20000),
  });
  if (!response.ok) throw new ChapterStudyError(response.status);
  return response.json() as Promise<T>;
}
export const listChapterStudies = (sessionId = '', workspaceId = activeWorkspaceId(), allWorkspaces = false) =>
  request<{studies: ChapterStudy[]; unavailable_workspaces?: string[]}>(`?session_id=${encodeURIComponent(sessionId)}&all_workspaces=${allWorkspaces}`, workspaceId);
export const getChapterStudy = (id: string, workspaceId: string, beforeVersion?: number) =>
  request<ChapterJournal>(`/${encodeURIComponent(id)}${beforeVersion ? `?before_version=${beforeVersion}` : ''}`, workspaceId);
export const lookupChapterStudy = (scope: Pick<ChapterStudy, 'workspace_id'|'session_id'|'material_id'|'material_revision'|'page_from'|'page_to'>, workspaceId: string) =>
  request<{study: ChapterStudy | null}>(`/lookup?${new URLSearchParams(Object.entries(scope).map(([key, value]) => [key, String(value)]))}`, workspaceId);
export async function saveChapterStudy(value: ChapterCheckpoint, workspaceId: string): Promise<{study: ChapterStudy}> {
  const result = await request<{study: ChapterStudy}>('', workspaceId, {method: 'PUT', body: JSON.stringify(value)});
  const saved = result.study;
  if (!saved?.study_id || saved.session_id !== value.session_id || saved.workspace_id !== value.workspace_id ||
    saved.material_id !== value.material_id || saved.material_revision !== value.material_revision ||
    saved.page_from !== value.page_from || saved.page_to !== value.page_to ||
    saved.version !== value.expected_version + 1 || !Number.isFinite(saved.updated_at) || saved.updated_at <= 0)
    throw new Error('Invalid chapter save receipt');
  return result;
}
export async function createChapterConversation(collectionId: string, title: string, materialId: string, scope: string): Promise<string> {
  const response = await apiFetch(scopedUrl(`/api/reading/workspaces/${encodeURIComponent(collectionId)}/sessions`, scope), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, signal: AbortSignal.timeout(20000),
    body: JSON.stringify({title, active_material_id: materialId}),
  });
  if (!response.ok) throw new ChapterStudyError(response.status);
  const body = await response.json();
  if (!body.session?.session_id || body.session?.workspace_id !== collectionId) throw new Error('Invalid reading session receipt');
  return body.session.session_id;
}
export function chapterStudyRoute(study: ChapterStudy, workspaceId: string): string {
  const url = new URL(readingSessionRoute(study.workspace_id, study.session_id, workspaceId), 'http://local');
  url.searchParams.set('unit', String(study.resume_locator));
  url.searchParams.set('material', study.material_id);
  url.searchParams.set('study', study.study_id);
  return `${url.pathname}${url.search}`;
}
export function chapterStudyPrompt(study: ChapterStudy): string {
  // Only an editable composer draft: opening or resuming never calls a model.
  return `${study.title}\n${study.goals.map(goal => `- ${goal.text}`).join('\n')}\n${study.next_focus}`.trim();
}
