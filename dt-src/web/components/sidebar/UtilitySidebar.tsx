"use client";

import { activeWorkspaceId, navigateTask } from "@/lib/workspace-scope";
import { sessionWorkspaceId } from "@/lib/session-api";
import { useCallback, useEffect } from "react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { LayoutSidebarShell } from "@/features/ui-layout/slots";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { LogoutButton } from "@/components/auth/LogoutButton";
import { AdminLink } from "@/components/auth/AdminLink";
import { useAppShell } from "@/context/AppShellContext";
import {
  deleteSession,
  updateSessionOrganization,
  updateSessionTitle,
  type SessionOrganizationPatch,
  type SessionSummary,
} from "@/lib/session-api";
import { sessionRoute } from "@/lib/mastery-session";
import { subscribeSessionChanges } from "@/lib/session-events";
import { useSidebarSessions } from "./useSidebarSessions";

export default function UtilitySidebar() {
  const { t } = useTranslation();
  const { confirm: confirmAction, dialog: confirmDialog } = useConfirmDialog();
  const router = useRouter();
  const { activeSessionId, setActiveSessionId } = useAppShell();
  const {
    sessions, setSessions, sessionForAction, masteryTopics, readingCollections, refreshSessions,
    loadingSessions, loadingMoreSessions, onLoadMoreSessions,
  } = useSidebarSessions();

  useEffect(() => {
    void refreshSessions(false);
  }, [refreshSessions]);

  // A conversation can be archived, restored or deleted from a route the
  // sidebar knows nothing about — Settings › Archive being the reason this
  // exists. Without it the list keeps hiding a conversation that was just
  // restored two panes away.
  useEffect(
    () => subscribeSessionChanges(() => void refreshSessions(true)),
    [refreshSessions],
  );

  // A study conversation opens on its own path — see ``sessionRoute``.
  const handleSelectSession = useCallback(
    async (sessionId: string, row?: SessionSummary) => {
      setActiveSessionId(sessionId);
      const session = row ?? sessions.find((item) => item.session_id === sessionId);
      navigateTask(session ? sessionRoute(session) : `/chat/${sessionId}`, router.push);
    },
    [router, sessions, setActiveSessionId],
  );

  const handleRenameSession = useCallback(
    async (sessionId: string, title: string) => {
      const source = sessionForAction(sessionId);
      if (!source) return;
      const updated = await updateSessionTitle(sessionId, title, sessionWorkspaceId(source));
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
    [sessionForAction, setSessions],
  );

  const handleDeleteSession = useCallback(
    async (sessionId: string) => {
      const deleted = sessionForAction(sessionId);
      if (!deleted) return;
      const ok = await confirmAction({
        title: t("Delete chat"),
        description: t("Permanently delete this chat and its tutor threads? This cannot be undone."),
        confirmLabel: t("Delete"),
        tone: "danger",
      });
      if (!ok) return;
      await deleteSession(sessionId, sessionWorkspaceId(deleted));
      setSessions((prev) =>
        prev.filter((session) => session.session_id !== sessionId),
      );
      if (activeSessionId === sessionId) {
        setActiveSessionId(null);
      }
    },
    [activeSessionId, confirmAction, setActiveSessionId, t, sessionForAction, setSessions],
  );

  const handleOrganizeSession = useCallback(
    async (sessionId: string, patch: SessionOrganizationPatch) => {
      const source = sessionForAction(sessionId);
      if (!source) return;
      const updated = await updateSessionOrganization(sessionId, patch, sessionWorkspaceId(source));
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
    [sessionForAction, setSessions],
  );

  return (
    <>
      <LayoutSidebarShell
        showSessions
      sessions={sessions}
      masteryTopics={masteryTopics}
      readingCollections={readingCollections}
      activeSessionId={activeSessionId}
      loadingSessions={loadingSessions}
      loadingMoreSessions={loadingMoreSessions}
      onLoadMoreSessions={onLoadMoreSessions}
      onNewChat={() => setActiveSessionId(null)}
      onSelectSession={handleSelectSession}
      onRenameSession={handleRenameSession}
      onDeleteSession={handleDeleteSession}
      onOrganizeSession={handleOrganizeSession}
      footerSlot={(collapsed) => (
        <>
          <AdminLink collapsed={collapsed} />
          <LogoutButton collapsed={collapsed} />
        </>
      )}
    />
    {confirmDialog}
    </>
  );
}
