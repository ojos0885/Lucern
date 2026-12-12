import {
  masterySessionRoute,
  masteryTopicRoute,
  readingCollectionRoute,
  readingSessionRoute,
} from "@/lib/learning-routes";
import { sessionRoute } from "@/lib/mastery-session";
import { dismissNotification, notify } from "@/lib/notifications";
import type { SessionStatusRow } from "@/lib/session-api";
import { publishStudioTaskStatus } from "@/lib/studio-chrome";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";

export type BackgroundTaskKind =
  | "chat"
  | "reading"
  | "mastery"
  | "knowledge"
  | "audio_brief";

export type BackgroundTaskStatus = "running" | "completed" | "error";

export interface BackgroundTaskMeta {
  boundFromKey?: string | null;
  readingWorkspaceId?: string | null;
  readingMaterialId?: string | null;
  masteryPathId?: string | null;
  kbName?: string | null;
  wsTaskId?: string | null;
  workspaceMode?: string | null;
  sourceRoute?: string | null;
  briefKey?: string | null;
  activeTurnId?: string | null;
  knownSessionIds?: string[];
}

export interface BackgroundTask {
  id: string;
  kind: BackgroundTaskKind;
  label: string;
  href: string;
  workspaceId?: string | null;
  startedAt: number;
  updatedAt: number;
  status: BackgroundTaskStatus;
  meta?: BackgroundTaskMeta;
}

export interface LiveSessionRouteMeta {
  workspaceMode?: string | null;
  workspaceId?: string | null;
  masteryPathId?: string | null;
  readingWorkspaceId?: string | null;
  readingMaterialId?: string | null;
}

export function decodeTaskPathname(rawHrefOrPath: string): string {
  const pathOnly = (rawHrefOrPath || "").split(/[?#]/, 1)[0];
  if (!pathOnly) return "";
  try {
    return decodeURIComponent(pathOnly);
  } catch {
    return pathOnly;
  }
}

function appendMaterialQuery(href: string, materialId?: string | null): string {
  const clean = materialId?.trim();
  if (!clean) return href;
  if (/(?:[?&])material=/.test(href)) return href;
  const sep = href.includes("?") ? "&" : "?";
  return `${href}${sep}material=${encodeURIComponent(clean)}`;
}

export function resolveLiveSessionHref(
  id: string,
  matched?: SessionStatusRow | null,
  statusMeta?: LiveSessionRouteMeta | null,
): string {
  if (matched) {
    const base = sessionRoute(matched);
    const matId =
      statusMeta?.readingMaterialId || matched.preferences?.reading_material_id;
    return matched.preferences?.workspace_mode === "immersive_reading"
      ? appendMaterialQuery(base, matId)
      : base;
  }

  const wsId = statusMeta?.workspaceId ?? "";
  const isDraft = id.startsWith("draft_");

  if (
    statusMeta?.workspaceMode === "immersive_reading" &&
    statusMeta.readingWorkspaceId
  ) {
    const base = isDraft
      ? readingCollectionRoute(statusMeta.readingWorkspaceId, wsId)
      : readingSessionRoute(statusMeta.readingWorkspaceId, id, wsId);
    return appendMaterialQuery(base, statusMeta.readingMaterialId);
  }

  if (
    statusMeta?.workspaceMode === "mastery_path" &&
    statusMeta.masteryPathId
  ) {
    return isDraft
      ? masteryTopicRoute(statusMeta.masteryPathId, wsId)
      : masterySessionRoute(statusMeta.masteryPathId, id, wsId);
  }

  const chatBase = isDraft ? "/chat" : `/chat/${encodeURIComponent(id)}`;
  return wsId ? scopedUrl(chatBase, wsId) : chatBase;
}

const EMPTY_TASKS: BackgroundTask[] = [];

const activeTasks = new Map<string, BackgroundTask>();
const listeners = new Set<() => void>();
const notifiedTokens = new Set<string>();
const completedToasts = new Map<string, { id: string; toastId: number; href: string }>();
const EMPTY_OWNED_IDS: ReadonlySet<string> = new Set();
const liveOwnedByOwner = new Map<string, Set<string>>();
let liveOwnedSessionIdsCache: ReadonlySet<string> = EMPTY_OWNED_IDS;
let nextTaskSeq = 0;
const taskSeqById = new Map<string, number>();
const firstSessionSeqById = new Map<string, number>();
const lastCompletedById = new Map<string, string>();
const lastCompletedSeqById = new Map<string, number>();

let snapshotCache: BackgroundTask[] = EMPTY_TASKS;
let chatRuntimeMounts = 0;
let knowledgePageMounts = 0;
const runtimeListeners = new Set<() => void>();

function rebuildSnapshotAndEmit(): void {
  snapshotCache = Array.from(activeTasks.values()).sort(
    (a, b) => a.startedAt - b.startedAt,
  );
  const first = snapshotCache[0] ?? null;
  publishStudioTaskStatus({
    activeCount: snapshotCache.length,
    primaryLabel: first?.label ?? "",
    activeSessionId: first?.id ?? null,
    activeHref: first?.href ?? null,
  });
  for (const listener of Array.from(listeners)) {
    try {
      listener();
    } catch {
      /* ignore subscriber errors */
    }
  }
}

function emitRuntimeChange(): void {
  for (const listener of Array.from(runtimeListeners)) {
    try {
      listener();
    } catch {
      /* ignore */
    }
  }
}

function setsEqual(a: ReadonlySet<string>, b: ReadonlySet<string>): boolean {
  if (a.size !== b.size) return false;
  for (const item of a) {
    if (!b.has(item)) return false;
  }
  return true;
}

function rebuildLiveOwnedSessionIds(): void {
  if (liveOwnedByOwner.size === 0) {
    liveOwnedSessionIdsCache = EMPTY_OWNED_IDS;
    return;
  }
  const combined = new Set<string>();
  for (const ids of liveOwnedByOwner.values()) {
    for (const id of ids) {
      combined.add(id);
    }
  }
  liveOwnedSessionIdsCache = combined.size === 0 ? EMPTY_OWNED_IDS : combined;
}

export function setLiveRuntimeTaskIds(
  ownerId: string,
  ids: Iterable<string>,
): void {
  const next = new Set<string>();
  for (const id of ids) {
    if (id) next.add(id);
  }
  const prevOwner = liveOwnedByOwner.get(ownerId);
  if (prevOwner && setsEqual(prevOwner, next)) return;
  if (!prevOwner && next.size === 0) return;

  if (next.size === 0) {
    liveOwnedByOwner.delete(ownerId);
  } else {
    liveOwnedByOwner.set(ownerId, next);
  }
  const prevCombined = liveOwnedSessionIdsCache;
  rebuildLiveOwnedSessionIds();
  if (!setsEqual(prevCombined, liveOwnedSessionIdsCache)) {
    emitRuntimeChange();
  }
}

export function clearLiveRuntimeTaskIds(ownerId: string): void {
  if (!liveOwnedByOwner.has(ownerId)) return;
  liveOwnedByOwner.delete(ownerId);
  const prevCombined = liveOwnedSessionIdsCache;
  rebuildLiveOwnedSessionIds();
  if (!setsEqual(prevCombined, liveOwnedSessionIdsCache)) {
    emitRuntimeChange();
  }
}

export function setLiveOwnedSessionIds(ids: Iterable<string>): void {
  setLiveRuntimeTaskIds("__default__", ids);
}

export function getLiveOwnedSessionIds(): ReadonlySet<string> {
  return liveOwnedSessionIdsCache;
}

export function getServerLiveOwnedSessionIds(): ReadonlySet<string> {
  return EMPTY_OWNED_IDS;
}

export function mountChatRuntime(): void {
  chatRuntimeMounts += 1;
  emitRuntimeChange();
}

export function unmountChatRuntime(): void {
  chatRuntimeMounts = Math.max(0, chatRuntimeMounts - 1);
  if (chatRuntimeMounts === 0) {
    liveOwnedByOwner.delete("__default__");
    rebuildLiveOwnedSessionIds();
  }
  emitRuntimeChange();
}

export function isChatRuntimeMounted(): boolean {
  return chatRuntimeMounts > 0;
}

export function mountKnowledgePage(): void {
  knowledgePageMounts += 1;
  emitRuntimeChange();
}

export function unmountKnowledgePage(): void {
  knowledgePageMounts = Math.max(0, knowledgePageMounts - 1);
  emitRuntimeChange();
}

export function isKnowledgePageMounted(): boolean {
  return knowledgePageMounts > 0;
}

export function subscribeRuntimePresence(listener: () => void): () => void {
  runtimeListeners.add(listener);
  return () => {
    runtimeListeners.delete(listener);
  };
}

export function getActiveBackgroundTasks(): BackgroundTask[] {
  return snapshotCache;
}

export function getServerActiveBackgroundTasks(): BackgroundTask[] {
  return EMPTY_TASKS;
}

type Scope = Pick<BackgroundTask, "workspaceId" | "meta">;

function sessionKey(id: string, workspaceId?: string | null): string {
  return JSON.stringify([id, workspaceId ?? ""]);
}

function taskKey(id: string, scope: Scope): string {
  return JSON.stringify([id, scope.workspaceId ?? "", scope.meta?.activeTurnId || ""]);
}

export function liveSessionKeys(
  id: string,
  entry: { workspaceId?: string | null; activeTurnId?: string | null; boundFromKey?: string | null },
): string[] {
  const scope = { workspaceId: entry.workspaceId ?? activeWorkspaceId(), meta: entry };
  const ids = entry.boundFromKey ? [id, entry.boundFromKey] : [id];
  return ids.map((key) => taskKey(key, scope));
}

export function isLiveSession(owned: ReadonlySet<string>, id: string, scope: Scope): boolean {
  return owned.has(taskKey(id, scope)) ||
    owned.has(taskKey(id, { workspaceId: scope.workspaceId })) ||
    // Legacy owners only published a bare id. Never let it mask two workspaces.
    (owned.has(id) && snapshotCache.filter((t) => t.id === id).length <= 1);
}

export function getBackgroundTask(id: string, scope?: Scope): BackgroundTask | undefined {
  if (scope?.meta?.activeTurnId) return activeTasks.get(taskKey(id, scope));
  const matches = snapshotCache.filter((task) =>
    task.id === id && (!scope || (task.workspaceId ?? "") === (scope.workspaceId ?? "")),
  );
  return matches.length === 1 ? matches[0] : undefined;
}

export function hasCompletedBackgroundTask(id: string, workspaceId?: string | null): boolean {
  if (workspaceId !== undefined) return lastCompletedById.has(sessionKey(id, workspaceId));
  return Array.from(lastCompletedById.keys()).some((key) => JSON.parse(key)[0] === id);
}

export function wasTaskRegisteredBeforeCompletion(
  taskId: string,
  completedId: string,
  scope: Scope,
): boolean {
  const taskSeq = taskSeqById.get(taskKey(taskId, scope));
  const key = sessionKey(completedId, scope.workspaceId);
  const firstSeq = firstSessionSeqById.get(key) ?? lastCompletedSeqById.get(key);
  return taskSeq !== undefined && firstSeq !== undefined && taskSeq < firstSeq;
}

export function subscribeBackgroundTasks(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function registerBackgroundTask(
  input: Omit<BackgroundTask, "status" | "updatedAt"> & {
    status?: BackgroundTaskStatus;
  },
): void {
  const key = taskKey(input.id, input);
  const session = sessionKey(input.id, input.workspaceId);
  const unboundKey = taskKey(input.id, { workspaceId: input.workspaceId });
  const existing = activeTasks.get(key) ?? activeTasks.get(unboundKey);
  const prevToast = completedToasts.get(session);
  if (prevToast) {
    dismissNotification(prevToast.toastId);
    completedToasts.delete(session);
  }
  const now = Date.now();
  const nextTask: BackgroundTask = {
    ...existing,
    ...input,
    startedAt: existing?.startedAt ?? input.startedAt ?? now,
    updatedAt: now,
    status: input.status ?? "running",
    meta: {
      ...(existing?.meta ?? {}),
      ...(input.meta ?? {}),
    },
  };
  if (
    existing && taskKey(existing.id, existing) === key &&
    existing.label === nextTask.label &&
    existing.href === nextTask.href &&
    existing.status === nextTask.status &&
    existing.workspaceId === nextTask.workspaceId &&
    JSON.stringify(existing.meta) === JSON.stringify(nextTask.meta)
  ) {
    return;
  }
  lastCompletedById.delete(session);
  lastCompletedSeqById.delete(session);
  const seq = taskSeqById.get(key) ?? taskSeqById.get(unboundKey) ?? ++nextTaskSeq;
  if (key !== unboundKey) {
    activeTasks.delete(unboundKey);
    taskSeqById.delete(unboundKey);
  }
  taskSeqById.set(key, seq);
  if (!input.id.startsWith("draft_") && !firstSessionSeqById.has(session)) {
    firstSessionSeqById.set(session, seq);
  }
  activeTasks.set(key, nextTask);
  rebuildSnapshotAndEmit();
}

export function rekeyBackgroundTask(
  oldId: string,
  newId: string,
  patch: Partial<Omit<BackgroundTask, "id">> = {},
): void {
  if (!oldId || !newId) return;
  const scope = patch.workspaceId === undefined ? undefined : { workspaceId: patch.workspaceId };
  const oldTask = getBackgroundTask(oldId, scope);
  const targetScope = scope ?? (oldTask && { workspaceId: oldTask.workspaceId });
  const existing = getBackgroundTask(newId, targetScope && { ...targetScope, meta: patch.meta });
  const base = oldTask ?? existing;
  if (!base) return;
  if (!existing && hasCompletedBackgroundTask(newId, base.workspaceId ?? "")) {
    if (oldTask) removeBackgroundTask(oldId, oldTask);
    return;
  }
  const merged = {
    ...base,
    ...existing,
    ...patch,
    id: newId,
    startedAt: base.startedAt,
    meta: {
      ...oldTask?.meta,
      ...existing?.meta,
      ...patch.meta,
      ...(oldId !== newId ? { boundFromKey: oldId } : {}),
    },
  };
  if (oldTask) {
    const oldKey = taskKey(oldId, oldTask);
    const seq = taskSeqById.get(oldKey);
    activeTasks.delete(oldKey);
    taskSeqById.delete(oldKey);
    if (seq !== undefined) taskSeqById.set(taskKey(newId, merged), seq);
  }
  registerBackgroundTask(merged);
}

export function removeBackgroundTask(id: string, scope?: Scope): void {
  const task = getBackgroundTask(id, scope);
  if (!task) return;
  const key = taskKey(id, task);
  activeTasks.delete(key);
  taskSeqById.delete(key);
  rebuildSnapshotAndEmit();
}

export interface CompleteBackgroundTaskOptions {
  status: "completed" | "error";
  label?: string;
  href?: string;
  message: string;
  actionLabel?: string;
  isViewing?: boolean;
  onNavigate?: (href: string) => void;
  notifyNativeWhenHidden?: boolean;
}

export function completeBackgroundTask(
  id: string,
  outcome: CompleteBackgroundTaskOptions,
  scope?: Scope,
): number {
  const existing = getBackgroundTask(id, scope);
  if (!existing) return 0;

  const finalHref = outcome.href || existing.href || "/chat";
  const key = taskKey(id, existing);
  const session = sessionKey(id, existing.workspaceId);
  const token = existing.meta?.activeTurnId ? key : JSON.stringify([key, taskSeqById.get(key)]);
  removeBackgroundTask(id, existing);
  const completedSeq = ++nextTaskSeq;
  lastCompletedById.set(session, token);
  lastCompletedSeqById.set(session, completedSeq);
  if (!id.startsWith("draft_") && !firstSessionSeqById.has(session)) {
    firstSessionSeqById.set(session, completedSeq);
  }
  if (notifiedTokens.has(token)) return 0;
  notifiedTokens.add(token);
  if (outcome.isViewing) return 0;

  const toastId = notify(outcome.message, {
    tone: outcome.status === "error" ? "error" : "success",
    durationMs: 0,
    dedupeKey: `task-done:${token}`,
    ...(outcome.actionLabel && outcome.onNavigate
      ? {
          action: {
            label: outcome.actionLabel,
            onClick: () => {
              completedToasts.delete(session);
              outcome.onNavigate!(finalHref);
            },
          },
        }
      : {}),
  });

  if (toastId) {
    completedToasts.set(session, { id, toastId, href: finalHref });
  }

  if (
    outcome.notifyNativeWhenHidden !== false &&
    typeof document !== "undefined" &&
    document.hidden &&
    typeof window !== "undefined" &&
    "Notification" in window &&
    window.Notification.permission === "granted"
  ) {
    try {
      const nativeNotice = new window.Notification(outcome.message);
      nativeNotice.onclick = () => {
        window.focus();
        completedToasts.delete(session);
        outcome.onNavigate?.(finalHref);
      };
    } catch {
      /* optional desktop notification */
    }
  }

  return toastId;
}

export function dismissCompletedTaskToasts(
  shouldDismiss: (taskId: string, href: string) => boolean,
): void {
  for (const [taskId, entry] of Array.from(completedToasts.entries())) {
    if (shouldDismiss(entry.id, entry.href)) {
      dismissNotification(entry.toastId);
      completedToasts.delete(taskId);
    }
  }
}

export function resetBackgroundTasksForTest(): void {
  activeTasks.clear();
  notifiedTokens.clear();
  completedToasts.clear();
  taskSeqById.clear();
  firstSessionSeqById.clear();
  lastCompletedById.clear();
  lastCompletedSeqById.clear();
  nextTaskSeq = 0;
  liveOwnedByOwner.clear();
  liveOwnedSessionIdsCache = EMPTY_OWNED_IDS;
  chatRuntimeMounts = 0;
  knowledgePageMounts = 0;
  snapshotCache = EMPTY_TASKS;
  publishStudioTaskStatus({
    activeCount: 0,
    primaryLabel: "",
    activeSessionId: null,
    activeHref: null,
  });
}
