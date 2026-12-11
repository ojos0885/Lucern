"use client";

import { useEffect, useRef, useSyncExternalStore } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";
import { wsUrl } from "@/lib/api";
import {
  completeBackgroundTask,
  decodeTaskPathname,
  dismissCompletedTaskToasts,
  getActiveBackgroundTasks,
  getBackgroundTask,
  getLiveOwnedSessionIds,
  getServerActiveBackgroundTasks,
  getServerLiveOwnedSessionIds,
  hasCompletedBackgroundTask,
  isKnowledgePageMounted,
  rekeyBackgroundTask,
  removeBackgroundTask,
  resolveLiveSessionHref,
  subscribeBackgroundTasks,
  subscribeRuntimePresence,
  wasTaskRegisteredBeforeCompletion,
  type BackgroundTask,
} from "@/lib/background-tasks";
import { formatKnowledgeBaseDisplayName, type ProgressInfo } from "@/lib/knowledge-helpers";
import { masteryTopicRoute } from "@/lib/learning-routes";
import { MasteryTopicSocket } from "@/lib/mastery-ws";
import { knowledgeBaseRoute } from "@/lib/resource-routes";
import { listAllSessions, sessionWorkspaceId, type SessionSummary } from "@/lib/session-api";
import { navigateTask } from "@/lib/workspace-scope";

const DETACHED_POLL_MS = 3000;

function matchesDraftToSession(
  task: BackgroundTask,
  session: SessionSummary,
): boolean {
  if (task.meta?.knownSessionIds?.includes(session.session_id)) {
    return false;
  }
  const prefs = session.preferences;
  const expectedMode =
    task.meta?.workspaceMode ||
    (task.kind === "reading"
      ? "immersive_reading"
      : task.kind === "mastery"
        ? "mastery_path"
        : "");
  const actualMode = prefs?.workspace_mode || "";

  if (expectedMode) {
    if (actualMode !== expectedMode) return false;
  } else {
    if (actualMode !== "") return false;
    if (
      prefs?.reading_workspace_id ||
      prefs?.mastery_path_id ||
      prefs?.note_document_id ||
      prefs?.book_id ||
      prefs?.timed_media_id
    ) {
      return false;
    }
  }

  if (
    task.meta?.readingWorkspaceId &&
    prefs?.reading_workspace_id !== task.meta.readingWorkspaceId
  ) {
    return false;
  }
  if (
    task.meta?.readingMaterialId &&
    prefs?.reading_material_id &&
    prefs.reading_material_id !== task.meta.readingMaterialId
  ) {
    return false;
  }
  if (
    task.meta?.masteryPathId &&
    prefs?.mastery_path_id !== task.meta.masteryPathId
  ) {
    return false;
  }

  const taskWs = task.workspaceId || "";
  const sessionWs = sessionWorkspaceId(session);
  if (taskWs !== sessionWs) {
    return false;
  }

  if (typeof session.created_at === "number" && session.created_at > 0) {
    const createdMs = session.created_at * 1000;
    if (createdMs < task.startedAt - 2_000) {
      return false;
    }
  }

  const updatedMs = (session.updated_at || session.created_at || 0) * 1000;
  if (session.status === "idle" && updatedMs < task.startedAt) {
    return false;
  }
  return updatedMs >= task.startedAt - 1_000;
}

export default function BackgroundTaskMonitor() {
  const { t } = useTranslation();
  const router = useRouter();
  const pathname = usePathname() || "";
  const searchParams = useSearchParams();
  const searchStr = searchParams?.toString() || "";
  const currentPathRef = useRef(pathname);
  currentPathRef.current = pathname;

  const tasks = useSyncExternalStore(
    subscribeBackgroundTasks,
    getActiveBackgroundTasks,
    getServerActiveBackgroundTasks,
  );
  const liveOwnedSessionIds = useSyncExternalStore(
    subscribeRuntimePresence,
    getLiveOwnedSessionIds,
    getServerLiveOwnedSessionIds,
  );
  const knowledgeMounted = useSyncExternalStore(
    subscribeRuntimePresence,
    isKnowledgePageMounted,
    () => false,
  );

  // Auto-dismiss completion toasts when the user returns to that task route.
  useEffect(() => {
    const cleanPath = decodeTaskPathname(pathname);
    dismissCompletedTaskToasts((taskId, href) => {
      const targetPath = decodeTaskPathname(href);
      if (!targetPath) return false;
      if (cleanPath === targetPath) return true;
      if (
        cleanPath.startsWith("/chat/") &&
        cleanPath.endsWith(`/${decodeTaskPathname(taskId)}`)
      ) {
        return true;
      }
      return false;
    });
  }, [pathname, searchStr]);

  // 1. Detached Chat / Reading / Mastery turn polling when no live workspace owns the session
  const detachedSessionTasks = tasks.filter(
    (task) =>
      task.status === "running" &&
      (task.kind === "chat" ||
        task.kind === "reading" ||
        (task.kind === "mastery" &&
          !task.id.startsWith("mastery:") &&
          !task.id.startsWith("mastery-ws:"))) &&
      !liveOwnedSessionIds.has(task.id) &&
      !(
        task.meta?.boundFromKey &&
        liveOwnedSessionIds.has(task.meta.boundFromKey)
      ),
  );
  const hasDetachedSessionTasks = detachedSessionTasks.length > 0;
  const detachedTasksRef = useRef(detachedSessionTasks);
  detachedTasksRef.current = detachedSessionTasks;

  useEffect(() => {
    if (!hasDetachedSessionTasks) return;
    let cancelled = false;
    let inFlight = false;

    const pollOnce = async () => {
      if (cancelled || inFlight) return;
      const snapshot = detachedTasksRef.current;
      if (snapshot.length === 0) return;
      inFlight = true;
      try {
        const sessions = await listAllSessions({
          force: true,
          allWorkspaces: true,
        });
        if (cancelled) return;
        const currentOwned = getLiveOwnedSessionIds();
        for (const task of snapshot) {
          if (
            currentOwned.has(task.id) ||
            (task.meta?.boundFromKey && currentOwned.has(task.meta.boundFromKey))
          ) {
            continue;
          }
          let matched = sessions.find((s) => s.session_id === task.id);
          if (!matched && task.id.startsWith("draft_")) {
            const candidates = sessions
              .filter(
                (s) =>
                  !currentOwned.has(s.session_id) &&
                  !getBackgroundTask(s.session_id) &&
                  matchesDraftToSession(task, s),
              )
              .sort((a, b) => (b.updated_at || 0) - (a.updated_at || 0));
            const candidate =
              candidates.find(
                (s) => !hasCompletedBackgroundTask(s.session_id),
              ) ?? candidates[0];
            if (candidate) {
              if (hasCompletedBackgroundTask(candidate.session_id)) {
                if (
                  wasTaskRegisteredBeforeCompletion(
                    task.id,
                    candidate.session_id,
                  )
                ) {
                  removeBackgroundTask(task.id);
                }
                continue;
              }
              matched = candidate;
              const nextHref = resolveLiveSessionHref(
                candidate.session_id,
                candidate,
                task.meta,
              );
              rekeyBackgroundTask(task.id, candidate.session_id, {
                label: candidate.title?.trim() || task.label,
                href: nextHref,
              });
            }
          }
          if (!matched || currentOwned.has(matched.session_id)) continue;
          if (matched.status && matched.status !== "running") {
            const targetHref = resolveLiveSessionHref(
              matched.session_id,
              matched,
              task.meta,
            );
            const fallbackTitle =
              task.kind === "reading"
                ? t("studio.taskReadingFallbackTitle", {
                    defaultValue: "Reading conversation",
                  })
                : t("studio.taskCompletedFallbackTitle");
            const displayTitle =
              matched.title?.trim() || task.label || fallbackTitle;
            const targetPath = decodeTaskPathname(targetHref);
            const cleanCurrent = decodeTaskPathname(currentPathRef.current);
            const failed =
              matched.status === "failed" || matched.status === "rejected";
            completeBackgroundTask(matched.session_id, {
              status: failed ? "error" : "completed",
              label: displayTitle,
              href: targetHref,
              message: t("studio.taskCompletedNotice", {
                title: displayTitle,
              }),
              actionLabel: t("studio.taskCompletedReturnBtn"),
              isViewing: Boolean(targetPath && cleanCurrent === targetPath),
              onNavigate: (href) => navigateTask(href, router.push),
            });
          }
        }
      } catch {
        /* transient poll errors wait for next interval */
      } finally {
        inFlight = false;
      }
    };

    void pollOnce();
    const timer = window.setInterval(() => void pollOnce(), DETACHED_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [hasDetachedSessionTasks, router, t]);

  // 2. Detached Knowledge indexing WebSocket watcher when KnowledgePage is unmounted
  const detachedKbTasks = knowledgeMounted
    ? []
    : tasks.filter(
        (task) =>
          task.status === "running" &&
          task.kind === "knowledge" &&
          Boolean(task.meta?.kbName),
      );
  const detachedKbKey = detachedKbTasks
    .map((task) => `${task.id}:${task.meta?.wsTaskId ?? ""}`)
    .join("|");
  const detachedKbTasksRef = useRef(detachedKbTasks);
  detachedKbTasksRef.current = detachedKbTasks;

  useEffect(() => {
    if (!detachedKbKey || typeof WebSocket === "undefined") return;
    let disposed = false;
    const sockets: WebSocket[] = [];
    const retryTimers: ReturnType<typeof setTimeout>[] = [];

    for (const task of detachedKbTasksRef.current) {
      const kbName = task.meta?.kbName;
      if (!kbName) continue;
      const expectedTaskId = task.meta?.wsTaskId || undefined;

      const connect = (attempt: number) => {
        if (disposed || isKnowledgePageMounted()) return;
        const query = expectedTaskId
          ? `?task_id=${encodeURIComponent(expectedTaskId)}`
          : "";
        const socket = new WebSocket(
          wsUrl(
            `/ws/knowledge-bases/${encodeURIComponent(kbName)}/progress${query}`,
          ),
        );
        sockets.push(socket);

        socket.onmessage = (event) => {
          if (disposed) return;
          try {
            const raw = JSON.parse(event.data) as {
              type?: string;
              data?: ProgressInfo;
            } & ProgressInfo;
            const progress: ProgressInfo =
              raw?.type === "progress" && raw.data ? raw.data : raw;
            if (!progress || typeof progress !== "object") return;
            if (
              expectedTaskId &&
              progress.task_id &&
              progress.task_id !== expectedTaskId
            ) {
              return;
            }
            if (progress.stage === "completed" || progress.stage === "error") {
              const isErr = progress.stage === "error";
              const targetHref = task.href || knowledgeBaseRoute(kbName);
              const cleanCurrent = decodeTaskPathname(currentPathRef.current);
              const targetPath = decodeTaskPathname(targetHref);
              const displayKbTitle = formatKnowledgeBaseDisplayName(kbName);
              completeBackgroundTask(task.id, {
                status: isErr ? "error" : "completed",
                href: targetHref,
                label: formatKnowledgeBaseDisplayName(task.label || kbName),
                message: isErr
                  ? t("studio.taskKnowledgeFailedNotice", {
                      title: displayKbTitle,
                      defaultValue:
                        'Material "{{title}}" failed to index',
                    })
                  : t("studio.taskKnowledgeCompletedNotice", {
                      title: displayKbTitle,
                      defaultValue:
                        'Material "{{title}}" is indexed and ready',
                    }),
                actionLabel: t("studio.taskCompletedReturnBtn"),
                isViewing: Boolean(targetPath && cleanCurrent === targetPath),
                onNavigate: (href) => navigateTask(href, router.push),
              });
              socket.close();
            }
          } catch {
            /* ignore malformed frame */
          }
        };

        socket.onclose = () => {
          if (disposed || isKnowledgePageMounted()) return;
          const stillRunning = getActiveBackgroundTasks().some(
            (item) => item.id === task.id && item.status === "running",
          );
          if (!stillRunning) return;
          const delay = Math.min(800 * 2 ** attempt, 5000);
          retryTimers.push(setTimeout(() => connect(attempt + 1), delay));
        };
      };

      connect(0);
    }

    return () => {
      disposed = true;
      retryTimers.forEach((timer) => clearTimeout(timer));
      sockets.forEach((socket) => {
        try {
          socket.close();
        } catch {
          /* ignore */
        }
      });
    };
  }, [detachedKbKey, router, t]);

  // 3. Detached Mastery path WebSocket watcher (/ws/mastery-paths).
  // Note: `useMasteryPathActivity.ts` is strictly a passive live-sync listener
  // while a mastery page is open and does not initiate background jobs; active
  // mastery flows already register `mastery:create:`/`mastery:notebook:`/
  // `mastery:reading:`/`mastery:draft:` or `"mastery"` chat session tasks.
  // This watcher handles any explicitly registered `mastery-ws:` task.
  const cleanPathname = decodeTaskPathname(pathname);
  const detachedMasteryWsTasks = tasks.filter(
    (task) =>
      task.status === "running" &&
      task.kind === "mastery" &&
      task.id.startsWith("mastery-ws:") &&
      Boolean(task.meta?.masteryPathId) &&
      !cleanPathname.startsWith(
        `/learning/mastery/${decodeTaskPathname(task.meta?.masteryPathId || "")}`,
      ),
  );
  const detachedMasteryKey = detachedMasteryWsTasks
    .map((task) => `${task.id}:${task.meta?.masteryPathId ?? ""}`)
    .join("|");
  const detachedMasteryRef = useRef(detachedMasteryWsTasks);
  detachedMasteryRef.current = detachedMasteryWsTasks;

  useEffect(() => {
    if (!detachedMasteryKey) return;
    const sockets: MasteryTopicSocket[] = [];
    for (const task of detachedMasteryRef.current) {
      const pathId = task.meta?.masteryPathId;
      if (!pathId) continue;
      const socket = new MasteryTopicSocket(pathId, {
        onEnvelope: (envelope) => {
          if (envelope.type !== "topic_event") return;
          const reason = envelope.reason.toLowerCase();
          if (
            reason.includes("outline") ||
            reason.includes("module") ||
            reason.includes("ready") ||
            reason.includes("complete")
          ) {
            const targetHref =
              task.href || masteryTopicRoute(pathId, task.workspaceId ?? "");
            const targetPath = decodeTaskPathname(targetHref);
            completeBackgroundTask(task.id, {
              status: "completed",
              href: targetHref,
              label: task.label,
              message: t("studio.taskMasteryCompletedNotice", {
                title: task.label,
                defaultValue: 'Study path "{{title}}" is ready',
              }),
              actionLabel: t("studio.taskCompletedReturnBtn"),
              isViewing: Boolean(
                targetPath &&
                  decodeTaskPathname(currentPathRef.current) === targetPath,
              ),
              onNavigate: (href) => navigateTask(href, router.push),
            });
            socket.stop();
          }
        },
      });
      socket.start();
      sockets.push(socket);
    }
    return () => {
      sockets.forEach((socket) => socket.stop());
    };
  }, [detachedMasteryKey, router, t]);

  return null;
}
