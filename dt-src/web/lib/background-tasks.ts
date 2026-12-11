import {
  masterySessionRoute,
  masteryTopicRoute,
  readingCollectionRoute,
  readingSessionRoute,
} from "@/lib/learning-routes";
import { sessionRoute } from "@/lib/mastery-session";
import { dismissNotification, notify } from "@/lib/notifications";
import type { SessionSummary } from "@/lib/session-api";
import { publishStudioTaskStatus } from "@/lib/studio-chrome";
import { scopedUrl } from "@/lib/workspace-scope";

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
  matched?: SessionSummary | null,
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
const completedToasts = new Map<string, { toastId: number; href: string }>();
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

export function getBackgroundTask(id: string): BackgroundTask | undefined {
  return activeTasks.get(id);
}

export function hasCompletedBackgroundTask(id: string): boolean {
  return lastCompletedById.has(id);
}

export function wasTaskRegisteredBeforeCompletion(
  taskId: string,
  completedId: string,
): boolean {
  const taskSeq = taskSeqById.get(taskId);
  const firstSeq =
    firstSessionSeqById.get(completedId) ??
    lastCompletedSeqById.get(completedId);
  return (
    taskSeq !== undefined &&
    firstSeq !== undefined &&
    taskSeq < firstSeq
  );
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
  const existing = activeTasks.get(input.id);
  const prevToast = completedToasts.get(input.id);
  if (prevToast) {
    dismissNotification(prevToast.toastId);
    completedToasts.delete(input.id);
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
    existing &&
    existing.label === nextTask.label &&
    existing.href === nextTask.href &&
    existing.status === nextTask.status &&
    existing.workspaceId === nextTask.workspaceId &&
    JSON.stringify(existing.meta) === JSON.stringify(nextTask.meta)
  ) {
    return;
  }
  lastCompletedById.delete(input.id);
  lastCompletedSeqById.delete(input.id);
  if (!existing) {
    const seq = ++nextTaskSeq;
    taskSeqById.set(input.id, seq);
    if (!input.id.startsWith("draft_") && !firstSessionSeqById.has(input.id)) {
      firstSessionSeqById.set(input.id, seq);
    }
  } else if (!input.id.startsWith("draft_") && !firstSessionSeqById.has(input.id)) {
    firstSessionSeqById.set(input.id, taskSeqById.get(input.id) ?? ++nextTaskSeq);
  }
  activeTasks.set(input.id, nextTask);
  rebuildSnapshotAndEmit();
}

export function rekeyBackgroundTask(
  oldId: string,
  newId: string,
  patch: Partial<Omit<BackgroundTask, "id">> = {},
): void {
  if (!oldId || !newId || oldId === newId) {
    if (patch.label || patch.href || patch.meta) {
      const cur = activeTasks.get(newId);
      if (cur) {
        registerBackgroundTask({
          ...cur,
          ...patch,
          id: newId,
          meta: { ...(cur.meta ?? {}), ...(patch.meta ?? {}) },
        });
      }
    }
    return;
  }
  const oldTask = activeTasks.get(oldId);
  const existingNew = activeTasks.get(newId);
  if (!oldTask && !existingNew) return;
  if (!existingNew && lastCompletedById.has(newId)) {
    lastCompletedById.delete(oldId);
    lastCompletedSeqById.delete(oldId);
    if (oldTask) {
      activeTasks.delete(oldId);
      taskSeqById.delete(oldId);
      rebuildSnapshotAndEmit();
    }
    return;
  }
  activeTasks.delete(oldId);
  const merged: BackgroundTask = {
    ...(oldTask ?? existingNew!),
    ...(existingNew ?? {}),
    ...patch,
    id: newId,
    startedAt: oldTask?.startedAt ?? existingNew?.startedAt ?? Date.now(),
    updatedAt: Date.now(),
    status: patch.status ?? oldTask?.status ?? existingNew?.status ?? "running",
    meta: {
      ...(oldTask?.meta ?? {}),
      ...(existingNew?.meta ?? {}),
      ...(patch.meta ?? {}),
      boundFromKey: oldId,
    },
  };
  lastCompletedById.delete(oldId);
  lastCompletedById.delete(newId);
  lastCompletedSeqById.delete(oldId);
  lastCompletedSeqById.delete(newId);
  const seq =
    taskSeqById.get(oldId) ??
    taskSeqById.get(newId) ??
    ++nextTaskSeq;
  taskSeqById.delete(oldId);
  taskSeqById.set(newId, seq);
  if (!newId.startsWith("draft_") && !firstSessionSeqById.has(newId)) {
    firstSessionSeqById.set(newId, seq);
  }
  activeTasks.set(newId, merged);
  rebuildSnapshotAndEmit();
}

export function removeBackgroundTask(id: string): void {
  if (!activeTasks.has(id)) return;
  activeTasks.delete(id);
  taskSeqById.delete(id);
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
): number {
  const existing = activeTasks.get(id);
  if (!existing && lastCompletedById.has(id)) {
    return 0;
  }

  const finalHref = outcome.href || existing?.href || "/chat";
  const seq = taskSeqById.get(id) ?? 0;
  const token = `${id}:${existing?.meta?.activeTurnId ?? seq}:${outcome.status}`;

  if (existing) {
    activeTasks.delete(id);
    taskSeqById.delete(id);
    rebuildSnapshotAndEmit();
  }
  const completedSeq = ++nextTaskSeq;
  lastCompletedById.set(id, token);
  lastCompletedSeqById.set(id, completedSeq);
  if (!id.startsWith("draft_") && !firstSessionSeqById.has(id)) {
    firstSessionSeqById.set(id, completedSeq);
  }

  if (outcome.isViewing || notifiedTokens.has(token)) {
    return 0;
  }
  notifiedTokens.add(token);

  const toastId = notify(outcome.message, {
    tone: outcome.status === "error" ? "error" : "success",
    durationMs: 0,
    dedupeKey: `task-done:${id}`,
    ...(outcome.actionLabel && outcome.onNavigate
      ? {
          action: {
            label: outcome.actionLabel,
            onClick: () => {
              completedToasts.delete(id);
              outcome.onNavigate!(finalHref);
            },
          },
        }
      : {}),
  });

  if (toastId) {
    completedToasts.set(id, { toastId, href: finalHref });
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
        completedToasts.delete(id);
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
    if (shouldDismiss(taskId, entry.href)) {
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
