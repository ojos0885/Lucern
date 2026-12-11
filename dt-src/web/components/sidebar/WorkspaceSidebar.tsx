"use client";

import { activeWorkspaceId, navigateTask } from "@/lib/workspace-scope";
import { sessionWorkspaceId } from "@/lib/session-api";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import { usePathname, useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { LayoutSidebarShell } from "@/features/ui-layout/slots";
import { dismissNotification } from "@/lib/notifications";
import {
  clearLiveRuntimeTaskIds,
  completeBackgroundTask,
  decodeTaskPathname,
  getBackgroundTask,
  registerBackgroundTask,
  rekeyBackgroundTask,
  resolveLiveSessionHref,
  setLiveRuntimeTaskIds,
  type BackgroundTaskKind,
} from "@/lib/background-tasks";
import { reconcileUnread } from "@/lib/session-unread";
import { LogoutButton } from "@/components/auth/LogoutButton";
import { AdminLink } from "@/components/auth/AdminLink";
import { useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import {
  batchDeleteSessionsAcrossWorkspaces,
  deleteSession,
  listAllSessions,
  updateSessionOrganization,
  updateSessionTitle,
  type SessionOrganizationPatch,
  type SessionSummary,
} from "@/lib/session-api";
import type { ReadingCollectionLabel } from "@/lib/reading-workspace-api";
import type { MasteryTopicLabel } from "@/lib/learning-api";
import { readingWorkspaceIdOf, sessionRoute } from "@/lib/mastery-session";
import { readingCollectionRoute } from "@/lib/learning-routes";
import { subscribeSessionChanges } from "@/lib/session-events";
import { readClientCache } from "@/lib/client-cache";
import { isPlaceholderSessionTitle } from "@/lib/session-title";

function readCachedSessions(): SessionSummary[] | undefined {
  return (
    readClientCache<SessionSummary[]>("sessions:200:0:account", {
      allowStale: true,
    }) ?? readClientCache<SessionSummary[]>("sessions:all", { allowStale: true })
  );
}

export default function WorkspaceSidebar() {
  const { t } = useTranslation();
  const router = useRouter();
  const pathname = usePathname();
  const {
    newSession,
    configureSession,
    cancelStreamingTurn,
    selectedSessionId,
    sessionStatuses,
    sessionTitles = {},
    sidebarRefreshToken,
  } = useChatStateAdapter();
  const [sessions, setSessions] = useState<SessionSummary[]>(
    () => readCachedSessions() ?? [],
  );
  const [masteryTopics, setMasteryTopics] = useState<MasteryTopicLabel[]>([]);
  const [readingCollections, setReadingCollections] = useState<
    ReadingCollectionLabel[]
  >([]);
  const [loadingSessions, setLoadingSessions] = useState(false);
  const hasLoadedSessionsRef = useRef(readCachedSessions() !== undefined);
  const refreshSeqRef = useRef(0);
  const sidebarOwnerId = useId();

  const refreshSessions = useCallback(async (force = false) => {
    const seq = ++refreshSeqRef.current;
    if (!hasLoadedSessionsRef.current) {
      setLoadingSessions(true);
    }
    try {
      // Only this workspace's conversations: switching workspace is switching
      // stores. Topic labels only name a group heading, so a failure to load
      // them must not cost the session list.
      const [nextSessions, nextTopics, nextCollections] =
        await Promise.all([
          listAllSessions({ allWorkspaces: true, ...(force ? { force: true } : {}) }),
          import("@/lib/learning-api")
            .then((mod) => mod.fetchMasteryTopicIndex())
            .catch(() => [] as MasteryTopicLabel[]),
          import("@/lib/reading-workspace-api")
            .then((mod) => mod.fetchReadingCollectionIndex())
            .catch(() => [] as ReadingCollectionLabel[]),
        ]);
      if (seq !== refreshSeqRef.current) return;
      setSessions(nextSessions);
      setMasteryTopics(nextTopics);
      setReadingCollections(nextCollections);
      hasLoadedSessionsRef.current = true;
    } catch (error) {
      if (seq === refreshSeqRef.current) {
        console.error("Failed to load sessions", error);
      }
    } finally {
      if (seq === refreshSeqRef.current) {
        setLoadingSessions(false);
      }
    }
  }, []);

  // First mount hydrates synchronously from SWR client-cache if available and
  // silently refreshes in background without skeleton flash; subsequent
  // refreshes triggered by `sidebarRefreshToken` force-revalidate.
  const prevRefreshTokenRef = useRef(sidebarRefreshToken);
  useEffect(() => {
    const isMutationRefresh = prevRefreshTokenRef.current !== sidebarRefreshToken;
    prevRefreshTokenRef.current = sidebarRefreshToken;
    void refreshSessions(isMutationRefresh);
  }, [refreshSessions, sidebarRefreshToken]);

  // The token above covers mutations made through the chat runtime. A restore
  // from Settings › Archive, or a delete from another surface, arrives on the
  // bus instead.
  useEffect(
    () => subscribeSessionChanges(() => void refreshSessions(true)),
    [refreshSessions],
  );

  // What the runtime knows about turns in flight, folded onto the server's
  // list so a row's avatar spins for the turn it is actually running.
  //
  // ``sessionStatuses`` holds running sessions only, which is why it doubles as
  // the "streaming right now" set the sidebar orders by. That set is the
  // client's own view on purpose: a persisted ``status`` of "running" outlives
  // the turn that wrote it whenever a turn dies without a terminal event, and
  // ordering by it would nail a long-dead conversation to the top.
  const liveSessions = useMemo(
    () =>
      sessions.map((session) => {
        const runtime = sessionStatuses[session.session_id];
        const liveTitle = (
          sessionTitles[session.session_id] ??
          runtime?.title ??
          ""
        ).trim();
        const nextTitle =
          liveTitle &&
          !isPlaceholderSessionTitle(liveTitle) &&
          isPlaceholderSessionTitle(session.title)
            ? liveTitle
            : session.title;
        if (!runtime && nextTitle === session.title) return session;
        return {
          ...session,
          ...(runtime
            ? {
                status: runtime.status,
                active_turn_id: runtime.activeTurnId || session.active_turn_id,
              }
            : {}),
          ...(nextTitle !== session.title ? { title: nextTitle } : {}),
        };
      }),
    [sessionStatuses, sessionTitles, sessions],
  );
  const liveSessionIds = useMemo(
    () => new Set(Object.keys(sessionStatuses)),
    [sessionStatuses],
  );

  // Track which sessions finished while the reader was elsewhere. This lives
  // here rather than in a list component because the lists unmount as the
  // reader moves between surfaces, and because this is where the runtime
  // status map — the only honest source for "still running" — is held.
  const prevLiveIdsRef = useRef<Set<string> | null>(null);
  const runningMetaRef = useRef<
    Map<string, { title: string; href: string; kind?: BackgroundTaskKind }>
  >(new Map());
  const completionToastIdsRef = useRef<Map<string, number>>(new Map());

  useEffect(() => {
    reconcileUnread(liveSessionIds, selectedSessionId);
  }, [liveSessionIds, selectedSessionId]);

  useEffect(() => {
    const owned: string[] = [];
    for (const [id, entry] of Object.entries(sessionStatuses)) {
      owned.push(id);
      if (entry && "boundFromKey" in entry && entry.boundFromKey && entry.boundFromKey !== id) {
        owned.push(entry.boundFromKey);
      }
    }
    setLiveRuntimeTaskIds(sidebarOwnerId, owned);
  }, [sessionStatuses, sidebarOwnerId]);

  useEffect(() => {
    return () => {
      clearLiveRuntimeTaskIds(sidebarOwnerId);
    };
  }, [sidebarOwnerId]);

  useEffect(() => {
    const activeIds = Array.from(liveSessionIds);
    for (const id of activeIds) {
      const statusMeta = sessionStatuses[id];
      const matched = sessions.find((item) => item.session_id === id);
      const existing = runningMetaRef.current.get(id);
      const prevBoundMeta = statusMeta?.boundFromKey
        ? runningMetaRef.current.get(statusMeta.boundFromKey)
        : undefined;
      const href = resolveLiveSessionHref(id, matched, statusMeta);
      const resolvedHref =
        matched || statusMeta?.workspaceMode
          ? href
          : existing?.href || prevBoundMeta?.href || href;
      const title =
        matched?.title?.trim() ||
        statusMeta?.title?.trim() ||
        existing?.title ||
        prevBoundMeta?.title ||
        "";
      const kind: BackgroundTaskKind =
        statusMeta?.workspaceMode === "immersive_reading"
          ? "reading"
          : statusMeta?.workspaceMode === "mastery_path"
            ? "mastery"
            : "chat";
      runningMetaRef.current.set(id, { title, href: resolvedHref, kind });
      const fallbackLabel =
        kind === "reading"
          ? t("studio.taskReadingFallbackTitle", {
              defaultValue: "Reading conversation",
            })
          : t("studio.taskCompletedFallbackTitle");

      if (statusMeta?.boundFromKey && statusMeta.boundFromKey !== id) {
        rekeyBackgroundTask(statusMeta.boundFromKey, id, {
          kind,
          label: title || fallbackLabel,
          href: resolvedHref,
          workspaceId: statusMeta.workspaceId ?? activeWorkspaceId() ?? null,
          meta: {
            activeTurnId: statusMeta.activeTurnId,
            workspaceMode: statusMeta.workspaceMode ?? null,
            readingWorkspaceId: statusMeta.readingWorkspaceId ?? null,
            readingMaterialId: statusMeta.readingMaterialId ?? null,
            masteryPathId: statusMeta.masteryPathId ?? null,
          },
        });
      } else {
        const existingTask = getBackgroundTask(id);
        const knownSessionIds =
          id.startsWith("draft_") &&
          !existingTask?.meta?.knownSessionIds &&
          hasLoadedSessionsRef.current
            ? sessions.map((item) => item.session_id)
            : undefined;
        registerBackgroundTask({
          id,
          kind,
          label: title || fallbackLabel,
          href: resolvedHref,
          workspaceId: statusMeta?.workspaceId ?? activeWorkspaceId() ?? null,
          startedAt: statusMeta?.updatedAt || Date.now(),
          meta: {
            activeTurnId: statusMeta?.activeTurnId ?? null,
            workspaceMode: statusMeta?.workspaceMode ?? null,
            readingWorkspaceId: statusMeta?.readingWorkspaceId ?? null,
            readingMaterialId: statusMeta?.readingMaterialId ?? null,
            masteryPathId: statusMeta?.masteryPathId ?? null,
            ...(knownSessionIds ? { knownSessionIds } : {}),
          },
        });
      }
    }
  }, [liveSessionIds, sessionStatuses, sessions, t]);

  // Notify the user with a persistent floating card + 1-click return action
  // whenever a background AI reasoning task completes while they are viewing
  // another page or another conversation.
  useEffect(() => {
    const currentPath = decodeTaskPathname(pathname || "");
    const isViewingSession = (sessionId: string, href: string) => {
      const targetPath = decodeTaskPathname(href);
      if (currentPath.startsWith("/chat") && selectedSessionId === sessionId) {
        return true;
      }
      return Boolean(targetPath && currentPath === targetPath);
    };

    // Auto-dismiss any completion alert once the user navigates back to that task.
    for (const [sid, toastId] of Array.from(completionToastIdsRef.current.entries())) {
      const meta = runningMetaRef.current.get(sid);
      const href = meta?.href || `/chat/${encodeURIComponent(sid)}`;
      if (isViewingSession(sid, href)) {
        dismissNotification(toastId);
        completionToastIdsRef.current.delete(sid);
      }
    }

    const prev = prevLiveIdsRef.current;
    prevLiveIdsRef.current = new Set(liveSessionIds);
    if (!prev) return;

    const rekeyedOldKeys = new Set(
      Object.values(sessionStatuses)
        .map((entry) => entry.boundFromKey)
        .filter((value): value is string => Boolean(value)),
    );

    for (const finishedId of prev) {
      if (liveSessionIds.has(finishedId) || rekeyedOldKeys.has(finishedId)) {
        continue;
      }
      const matched = sessions.find((item) => item.session_id === finishedId);
      const cached = runningMetaRef.current.get(finishedId);
      const targetHref = matched
        ? resolveLiveSessionHref(finishedId, matched, null)
        : cached?.href || `/chat/${encodeURIComponent(finishedId)}`;
      const rawTitle = (matched?.title || cached?.title || "").trim();
      const isReading =
        matched?.preferences?.workspace_mode === "immersive_reading" ||
        cached?.kind === "reading" ||
        getBackgroundTask(finishedId)?.kind === "reading";
      const fallbackTitle = isReading
        ? t("studio.taskReadingFallbackTitle", {
            defaultValue: "Reading conversation",
          })
        : t("studio.taskCompletedFallbackTitle");
      const displayTitle = rawTitle || fallbackTitle;
      const viewing = isViewingSession(finishedId, targetHref);
      const noticeText = t("studio.taskCompletedNotice", { title: displayTitle });

      const toastId = completeBackgroundTask(finishedId, {
        status: "completed",
        label: displayTitle,
        href: targetHref,
        message: noticeText,
        actionLabel: t("studio.taskCompletedReturnBtn"),
        isViewing: viewing,
        onNavigate: (href) => {
          completionToastIdsRef.current.delete(finishedId);
          runningMetaRef.current.delete(finishedId);
          navigateTask(href, router.push);
        },
      });
      if (viewing) {
        runningMetaRef.current.delete(finishedId);
      } else if (toastId) {
        completionToastIdsRef.current.set(finishedId, toastId);
      }
    }
  }, [liveSessionIds, pathname, router, selectedSessionId, sessionStatuses, sessions, t]);

  // Starting a new chat must NOT touch whatever else is running.
  //
  // This used to call `cancelStreamingTurn()` first, on the reasoning that a
  // fresh chat should not "inherit" a still-running turn. It cannot: that
  // function cancels the *currently selected* session's turn — sending
  // `cancel_turn` to the backend and dropping its socket — so opening a new
  // chat killed the answer you had just asked for in the previous one. Ask a
  // question, start another chat, and the first conversation was left with
  // your message and no reply, permanently.
  //
  // Nothing was needed in its place. `selectFreshDraft` keys the new draft
  // separately and leaves the old entry in the map — it even refuses to evict
  // sessions whose status is `running`, which is the architecture stating
  // outright that background conversations are meant to keep going.
  const handleNewChat = useCallback(() => {
    newSession({ workspaceId: activeWorkspaceId() || null });
    navigateTask("/chat", router.push);
  }, [newSession, router]);

  // A study conversation opens on its own path, not in the main chat: the
  // outline, the waypoint header and the tutor's own composer are the context
  // it was held in, and /chat would drop all three.
  const handleSelectSession = useCallback(
    async (sessionId: string) => {
      const session = sessions.find((item) => item.session_id === sessionId);
      navigateTask(session ? sessionRoute(session) : `/chat/${sessionId}`, router.push);
    },
    [router, sessions],
  );

  const handleRenameSession = useCallback(
    async (sessionId: string, title: string) => {
      const updated = await updateSessionTitle(sessionId, title, sessionWorkspaceId(sessions.find(item => item.session_id === sessionId)));
      setSessions((prev) =>
        prev.map((session) =>
          session.session_id === sessionId
            ? {
                ...session,
                title: updated.title,
                updated_at: updated.updated_at,
              }
            : session,
        ),
      );
    },
    [sessions],
  );

  const handleDeleteSession = useCallback(
    async (sessionId: string) => {
      if (!window.confirm(t("Permanently delete this chat and its tutor threads? This cannot be undone."))) return;
      const deleted = sessions.find(item => item.session_id === sessionId);
      await deleteSession(sessionId, sessionWorkspaceId(deleted));
      setSessions((prev) =>
        prev.filter((session) => session.session_id !== sessionId),
      );
      if (selectedSessionId === sessionId) {
        cancelStreamingTurn();
        newSession({ workspaceId: activeWorkspaceId() || null });
        // A reading conversation was open beside its material; deleting it
        // should leave the reader on that material, not throw them to /chat.
        const readingId = deleted ? readingWorkspaceIdOf(deleted) : "";
        navigateTask(
          readingId
            ? readingCollectionRoute(readingId, sessionWorkspaceId(deleted))
            : "/chat",
          router.push,
        );
      }
    },
    [cancelStreamingTurn, newSession, router, selectedSessionId, t, sessions],
  );

  const handleBatchDelete = useCallback(
    async (sessionIds: string[]) => {
      const result = await batchDeleteSessionsAcrossWorkspaces(sessionIds, sessions);
      const failed = new Set(result.failed_ids ?? (result.failed > 0 ? sessionIds : []));
      const removed = new Set(sessionIds.filter((id) => !failed.has(id)));
      setSessions((previous) => previous.filter((session) => !removed.has(session.session_id)));
      if (selectedSessionId && removed.has(selectedSessionId)) {
        const deleted = sessions.find((session) => session.session_id === selectedSessionId);
        cancelStreamingTurn();
        newSession({ workspaceId: null });
        const readingId = deleted ? readingWorkspaceIdOf(deleted) : "";
        navigateTask(
          readingId ? readingCollectionRoute(readingId, sessionWorkspaceId(deleted)) : "/chat",
          router.push,
        );
      }
      await refreshSessions();
      return result;
    },
    [cancelStreamingTurn, newSession, refreshSessions, router, selectedSessionId, sessions],
  );

  const handleOrganizeSession = useCallback(
    async (sessionId: string, patch: SessionOrganizationPatch) => {
      const updated = await updateSessionOrganization(sessionId, patch, sessionWorkspaceId(sessions.find(item => item.session_id === sessionId)));
      if ("workspace_id" in patch) {
        configureSession({ workspaceId: updated.preferences?.workspace_id ?? null }, sessionId);
        if (selectedSessionId === sessionId) {
          navigateTask(sessionRoute({ ...sessions.find(row => row.session_id === sessionId)!,
            preferences: updated.preferences, content_workspace_id: updated.preferences?.workspace_id || "" }), router.push);
        }
      }
      // A conversation moved to another workspace has left this list.
      const movedAway = "workspace_id" in patch &&
        (updated.preferences?.workspace_id || "") !== activeWorkspaceId();
      setSessions((previous) =>
        movedAway
          ? previous.filter((session) => session.session_id !== sessionId)
          : previous.map((session) =>
              session.session_id === sessionId
                ? { ...session, updated_at: updated.updated_at, preferences: updated.preferences }
                : session,
            ),
      );
    },
    [configureSession, sessions, selectedSessionId, router],
  );

  return (
    <LayoutSidebarShell
      showSessions
      sessions={liveSessions}
      liveSessionIds={liveSessionIds}
      masteryTopics={masteryTopics}
      readingCollections={readingCollections}
      activeSessionId={selectedSessionId}
      loadingSessions={loadingSessions}
      onNewChat={handleNewChat}
      onSelectSession={handleSelectSession}
      onRenameSession={handleRenameSession}
      onDeleteSession={handleDeleteSession}
      onOrganizeSession={handleOrganizeSession}
      onBatchDelete={handleBatchDelete}
      footerSlot={(collapsed) => (
        <>
          <AdminLink collapsed={collapsed} />
          <LogoutButton collapsed={collapsed} />
        </>
      )}
    />
  );
}
