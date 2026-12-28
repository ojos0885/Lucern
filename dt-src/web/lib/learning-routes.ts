import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";

const inWorkspace = (path: string, id: string) =>
  id || activeWorkspaceId() ? scopedUrl(path, id) : path;

/** Canonical browser routes for personalized learning. Never use these for API requests. */
export const LEARNING_HUB = '/learning'
export const GROWTH_HOME = `${LEARNING_HUB}/growth`
export const BOOKS_HOME = `${LEARNING_HUB}/books`
export const PRACTICE_HOME = `${LEARNING_HUB}/practice`
export const MASTERY_HOME = `${LEARNING_HUB}/mastery`
export const READING_HOME = `${LEARNING_HUB}/reading`
export const READING_MATERIALS = `${READING_HOME}/materials`
export const WATCHING_HOME = `${LEARNING_HUB}/watching`

const segment = (value: string) => encodeURIComponent(value.trim())

export function studyRoute(courseId: string, workspaceId = activeWorkspaceId()): string {
  return inWorkspace(`${LEARNING_HUB}/study/${segment(courseId)}`, workspaceId)
}

export function bookRoute(_bookId?: string | null, _pageId?: string | null, workspaceId = activeWorkspaceId()): string {
  return inWorkspace(READING_MATERIALS, workspaceId)
}
export function masteryTopicRoute(pathId: string, workspaceId = activeWorkspaceId()): string {
  return inWorkspace(`${MASTERY_HOME}/${segment(pathId)}`, workspaceId)
}
export function masterySessionsRoute(pathId: string, query?: URLSearchParams, workspaceId = activeWorkspaceId()): string {
  const suffix = query?.toString()
  return inWorkspace(`${MASTERY_HOME}/${segment(pathId)}/sessions${suffix ? `?${suffix}` : ''}`, workspaceId)
}
export function masterySessionRoute(pathId: string, sessionId: string, workspaceId = activeWorkspaceId()): string {
  return inWorkspace(`${MASTERY_HOME}/${segment(pathId)}/sessions/${segment(sessionId)}`, workspaceId)
}
/** Old search results and sidecar citations call the target page a locator. */
export function requestedReadingUnit(params: Pick<URLSearchParams, "get">): string {
  return (params.get("unit") || params.get("page") || params.get("locator") || "").trim()
}

export function readingCollectionRoute(workspaceId: string, contentWorkspaceId = activeWorkspaceId()): string {
  return inWorkspace(`${READING_HOME}/${segment(workspaceId)}`, contentWorkspaceId)
}
/** Open a reading collection focused on a specific material inside it. */
export function readingMaterialRoute(
  workspaceId: string,
  materialId: string,
  contentWorkspaceId = activeWorkspaceId(),
  action?: "breakdown",
): string {
  const base = `${READING_HOME}/${segment(workspaceId)}`
  const cleanMaterial = materialId.trim()
  const suffix = action === "breakdown" ? "&breakdown=1" : ""
  const path = cleanMaterial ? `${base}?material=${encodeURIComponent(cleanMaterial)}${suffix}` : base
  return inWorkspace(path, contentWorkspaceId)
}
/** A collection seen as a folder: its files, its conversations, and the way into reading. */
export function readingFolderRoute(workspaceId: string, contentWorkspaceId = activeWorkspaceId()): string {
  return inWorkspace(`${READING_HOME}/folders/${segment(workspaceId)}`, contentWorkspaceId)
}
export function readingSessionRoute(workspaceId: string, sessionId: string, contentWorkspaceId = activeWorkspaceId()): string {
  return inWorkspace(`${READING_HOME}/${segment(workspaceId)}/sessions/${segment(sessionId)}`, contentWorkspaceId)
}
export function watchingRoute(sessionId?: string | null, workspaceId = activeWorkspaceId()): string {
  return inWorkspace(sessionId?.trim() ? `${WATCHING_HOME}/${segment(sessionId)}` : WATCHING_HOME, workspaceId)
}
/** Carry the video and its conversation into the same content workspace. */
export function videoStudyRoute(
  target: { workspace_id: string; material_id: string; session_id: string; resumed: boolean },
  startSeconds = 0,
  contentWorkspaceId = activeWorkspaceId(),
  playlistId = "",
): string {
  const base = target.session_id
    ? `${READING_HOME}/${segment(target.workspace_id)}/sessions/${segment(target.session_id)}`
    : `${READING_HOME}/${segment(target.workspace_id)}`;
  const query = new URLSearchParams({ material: target.material_id });
  if (/^[\w-]{10,130}$/.test(playlistId)) query.set("list", playlistId);
  if (!target.resumed && Number.isFinite(startSeconds) && startSeconds > 0)
    query.set("videoStart", String(Math.floor(startSeconds)));
  return inWorkspace(base + "?" + query, contentWorkspaceId);
}
/** Follows native history binding as well as router navigation; rejects malformed URLs. */
export function readingSessionIdFromPath(pathname: string): string | null {
  const path = pathname.split(/[?#]/, 1)[0]
  if (!path.startsWith(`${READING_HOME}/`)) return null
  const parts = path.slice(READING_HOME.length + 1).split('/')
  if (!parts[0] || parts[1] !== 'sessions' || !parts[2] || parts.slice(3).some(Boolean)) return null
  try {
    return decodeURIComponent(parts[2]).trim() || null
  } catch {
    return null
  }
}

export function practiceRoute(query?: URLSearchParams, workspaceId = activeWorkspaceId()): string {
  const suffix = query?.toString();
  return inWorkspace(`${PRACTICE_HOME}${suffix ? `?${suffix}` : ""}`, workspaceId);
}

export function questionBankRoute(query?: URLSearchParams, workspaceId = activeWorkspaceId()): string {
  const suffix = query?.toString();
  return inWorkspace(`/space/questions${suffix ? `?${suffix}` : ""}`, workspaceId);
}
