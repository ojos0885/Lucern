"use client";

import { masterySessionRoute as existingMasterySessionRoute } from "@/lib/learning-routes";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  useChatStateAdapter,
  type SessionConfiguration,
} from "@/features/chat/ChatStateAdapter";
import { MASTERY_CAPABILITY_VALUE } from "@/features/capabilities/presentation";
import { useMasteryPathActivity } from "@/hooks/useMasteryPathActivity";
import {
  fetchMasteryTopic,
  fetchMasteryTopicSessions,
  type MasteryTopic,
} from "@/lib/learning-api";
import {
  isMasteryDraftSessionReady,
  isMasteryDraftSendReady,
  type MasteryDraftRouteGuard,
} from "@/lib/mastery-study-route";
import { courseSessionConfiguration } from "@/lib/course-session-scope";
import type { MasteryMode } from "@/lib/mastery-mode";
import { consumePendingLLMSelection } from "@/lib/pending-llm-selection";
import { rememberWorkspaceId, workspaceIdOf } from "@/lib/workspace-scope";
import { MASTERY_WORKSPACE_MODE } from "@/lib/workspace-mode";

/**
 * Resolves which topic and which chat session a study route is showing.
 *
 * Route → session is a small state machine: a bare `/sessions` route opens a
 * draft and rewrites the URL once the session exists, while a route that
 * names a session must first prove that session belongs to this topic. Both
 * paths key their bookkeeping on the route so a fast topic switch can never
 * apply a stale answer to the wrong screen.
 */
export function useMasteryStudySession(
  pathId: string,
  routeSessionId?: string,
  courseId = "",
  /**
   * What a conversation opened on this route is for. Only meaningful for a
   * new one: an existing conversation's kind was decided when it was opened
   * and is read back from the server, because letting a URL restate it would
   * let a link hand a session tools its kind withholds.
   */
  requestedMode: MasteryMode = "study",
) {
  const router = useRouter();
  const { t } = useTranslation();
  const {
    state,
    newSession,
    configureSession,
    loadSession,
    showCachedSession,
  } = useChatStateAdapter();

  const normalizedRouteSessionId =
    routeSessionId && routeSessionId !== "new" ? routeSessionId : undefined;
  const [topic, setTopic] = useState<MasteryTopic | null>(null);
  const [topicError, setTopicError] = useState<string | null>(null);
  const currentRouteKey = `${pathId}:${normalizedRouteSessionId || "new"}`;
  const [sessionResolution, setSessionResolution] = useState<{
    routeKey: string;
    error: string | null;
  } | null>(null);
  const [draftBinding, setDraftBinding] = useState<{
    routeKey: string;
    draftKey: string;
    previousSessionId: string | null;
  } | null>(null);
  const initializedRouteRef = useRef("");
  // Retain the one-time handoff across StrictMode setup replay, but not route changes.
  const openingSelectionRef = useRef<{
    routeKey: string;
    selection: ReturnType<typeof consumePendingLLMSelection>;
  } | null>(null);
  useEffect(() => {
    if (
      openingSelectionRef.current !== null &&
      openingSelectionRef.current.routeKey !== currentRouteKey
    ) {
      openingSelectionRef.current = null;
    }
  }, [currentRouteKey]);
  const sessionLoadRef = useRef<AbortController | null>(null);
  const draftRouteGuardRef = useRef<MasteryDraftRouteGuard | null>(null);
  const prevTopicPathIdRef = useRef(pathId);
  const activity = useMasteryPathActivity(pathId || null);

  useEffect(() => {
    let active = true;
    const switchedPath = prevTopicPathIdRef.current !== pathId;
    prevTopicPathIdRef.current = pathId;
    if (switchedPath) {
      // Clear stale topic from the previous subject immediately so old breadcrumbs
      // and counts never bleed across a subject switch.
      // eslint-disable-next-line react-hooks/set-state-in-effect -- route-owned state reset on path change.
      setTopic(null);
    }
    setTopicError(null);
    void fetchMasteryTopic(pathId, { cache: "no-store" })
      .then((result) => {
        if (!active) return;
        if (result.content_workspace_id) {
          rememberWorkspaceId(result.content_workspace_id);
        }
        setTopic(result);
      })
      .catch((reason: unknown) => {
        if (!active) return;
        setTopicError(
          reason instanceof Error
            ? reason.message
            : t("The learning map could not be loaded"),
        );
      });
    return () => {
      active = false;
    };
  }, [activity.revision, pathId, t]);

  // A turn that just ended is the moment the map is most likely to have moved:
  // grading an answer and recording an assessment both happen inside one. The
  // socket normally says so first — but it is the only thing that does, and it
  // is the part most likely to be missing, since a reverse proxy that will not
  // upgrade WebSockets fails silently. Without this the rail then sits frozen
  // until the learner happens to switch windows and come back, which is the
  // one thing someone working through a question never does.
  const wasStreamingRef = useRef(false);
  const refreshActivity = activity.refresh;
  useEffect(() => {
    const streaming = state.isStreaming;
    if (wasStreamingRef.current && !streaming) refreshActivity();
    wasStreamingRef.current = streaming;
  }, [refreshActivity, state.isStreaming]);

  const knowledgeBases = useMemo(
    () =>
      topic?.sources
        .filter(
          (source) =>
            source.kind === "knowledge_base" &&
            source.available &&
            source.source_id,
        )
        .map((source) => source.source_id) ?? [],
    [topic],
  );
  const topicWorkspaceId = topic?.content_workspace_id ?? "";
  const sessionConfiguration = useMemo<SessionConfiguration>(
    () => ({
      workspaceMode: MASTERY_WORKSPACE_MODE,
      // Sent only when opening a new conversation; a route that names an
      // existing one leaves the stored kind alone (see the parameter's note).
      ...(normalizedRouteSessionId ? {} : { masterySessionMode: requestedMode }),
      // The study screen runs one action: the tutor loop. Stated here, at the
      // session's source of truth, rather than only asserted by the composer —
      // otherwise every configuration pass would reset it to chat and the
      // composer would set it back, once per render.
      capability: MASTERY_CAPABILITY_VALUE,
      masteryPathId: pathId,
      knowledgeBases,
      ...(topicWorkspaceId ? { workspaceId: topicWorkspaceId } : {}),
    }),
    [knowledgeBases, normalizedRouteSessionId, pathId, requestedMode, topicWorkspaceId],
  );

  // Only leaving the route cancels its load. A refreshed learning map must
  // not reload the conversation while a turn is streaming (#1392).
  useEffect(
    () => () => {
      sessionLoadRef.current?.abort();
      initializedRouteRef.current = "";
    },
    [currentRouteKey],
  );

  useEffect(() => {
    if (topic?.path_id !== pathId) return;
    const routeKey = currentRouteKey;
    if (initializedRouteRef.current === routeKey) return;
    initializedRouteRef.current = routeKey;

    if (!normalizedRouteSessionId) {
      draftRouteGuardRef.current = {
        routeKey,
        previousSessionId: state.sessionId,
      };
      let configuration = courseSessionConfiguration(sessionConfiguration, courseId);
      if (requestedMode === "outline") {
        if (
          openingSelectionRef.current === null ||
          openingSelectionRef.current.routeKey !== routeKey
        ) {
          openingSelectionRef.current = {
            routeKey,
            selection: consumePendingLLMSelection(`mastery.outline.${pathId}`),
          };
        }
        configuration = {
          ...configuration,
          llmSelection: openingSelectionRef.current.selection,
        };
      }
      const draftKey = newSession(configuration);
      // eslint-disable-next-line react-hooks/set-state-in-effect -- record the draft created for this route.
      setDraftBinding({
        routeKey,
        draftKey,
        previousSessionId: state.sessionId,
      });
      return;
    }

    draftRouteGuardRef.current = null;
    const controller = new AbortController();
    sessionLoadRef.current = controller;

    void fetchMasteryTopicSessions(
      pathId,
      { cache: "no-store" },
      topic.content_workspace_id || undefined,
    )
      .then((topicSessions) => {
        if (controller.signal.aborted) return;
        if (
          !topicSessions.some(
            (candidate) => candidate.session_id === normalizedRouteSessionId,
          )
        ) {
          throw new Error(
            t(
              "This session belongs to a different topic. Open a session from this topic instead.",
            ),
          );
        }
        const cached = showCachedSession(normalizedRouteSessionId);
        if (cached) {
          configureSession(
            courseSessionConfiguration(sessionConfiguration, courseId),
            normalizedRouteSessionId,
          );
        }
        return loadSession(normalizedRouteSessionId, {
          signal: controller.signal,
          revalidate: Boolean(cached),
        });
      })
      .then(() => {
        if (controller.signal.aborted) return;
        configureSession(
          courseSessionConfiguration(sessionConfiguration, courseId),
          normalizedRouteSessionId,
        );
        setSessionResolution({ routeKey, error: null });
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setSessionResolution({
          routeKey,
          error:
            reason instanceof Error
              ? reason.message
              : t("This learning session could not be opened"),
        });
      });
  }, [
    courseId,
    configureSession,
    currentRouteKey,
    loadSession,
    newSession,
    normalizedRouteSessionId,
    pathId,
    requestedMode,
    sessionConfiguration,
    showCachedSession,
    state.sessionId,
    t,
    topic,
  ]);

  useEffect(() => {
    const newSessionId = state.sessionId;
    if (
      normalizedRouteSessionId ||
      !newSessionId ||
      state.workspaceMode !== MASTERY_WORKSPACE_MODE ||
      topic?.path_id !== pathId ||
      !isMasteryDraftSessionReady({
        guard: draftRouteGuardRef.current,
        routeKey: currentRouteKey,
        sessionId: newSessionId,
        masteryPathId: state.masteryPathId,
        pathId,
      })
    )
      return;
    const destination = new URL(
      existingMasterySessionRoute(
        pathId,
        newSessionId,
        topic?.content_workspace_id || undefined,
      ),
      window.location.origin,
    );
    const current = new URL(window.location.href);
    const base = destination.pathname.slice(0, destination.pathname.lastIndexOf("/"));
    const pathname = current.pathname.replace(/\/$/, "");
    const workspace = workspaceIdOf(current.searchParams);
    if (
      (pathname !== base && pathname !== `${base}/new`) ||
      (workspace !== null && topic.content_workspace_id && workspace !== topic.content_workspace_id)
    ) return;

    if (courseId) destination.searchParams.set("course", courseId);
    const studyKeys = new Set(["kc", "stage", "director", "item", "boss", "step0", "mode"]);
    for (const [key, raw] of current.searchParams) {
      const value = raw.trim();
      if (studyKeys.has(key) && value && !destination.searchParams.has(key)) {
        destination.searchParams.set(key, value);
      }
    }
    // Switching App Router segments here would remount the card and reload
    // the just-opened chat while its reply is streaming. Only update its URL.
    const href = `${destination.pathname}${destination.search}${current.hash}`;
    try {
      window.history.replaceState(null, "", href);
    } catch {
      router.replace(href, { scroll: false });
    }
  }, [
    courseId,
    currentRouteKey,
    normalizedRouteSessionId,
    pathId,
    router,
    state.masteryPathId,
    state.sessionId,
    state.workspaceMode,
    topic?.path_id,
    topic?.content_workspace_id,
  ]);

  const sessionError =
    sessionResolution?.routeKey === currentRouteKey
      ? sessionResolution.error
      : null;
  const bindingMatches =
    topic?.path_id === pathId &&
    state.workspaceMode === MASTERY_WORKSPACE_MODE &&
    state.masteryPathId === pathId;
  const sessionLoading = normalizedRouteSessionId
    ? sessionResolution?.routeKey !== currentRouteKey ||
      (!sessionError && (!bindingMatches || state.sessionId !== normalizedRouteSessionId))
    : !bindingMatches ||
      !(
        isMasteryDraftSendReady({
          binding: draftBinding,
          routeKey: currentRouteKey,
          sessionKey: state.sessionKey,
          workspaceMode: state.workspaceMode,
          masteryPathId: state.masteryPathId,
          pathId,
          masterySessionMode: state.masterySessionMode,
          requestedMode,
        }) ||
        isMasteryDraftSessionReady({
          guard: draftBinding,
          routeKey: currentRouteKey,
          sessionId: state.sessionId,
          masteryPathId: state.masteryPathId,
          pathId,
        })
      );

  // The kind actually in force: what the server remembers for an existing
  // conversation, and what this route asked for while a new one is still
  // being created.
  const sessionMode: MasteryMode =
    (state.masterySessionMode as MasteryMode | null) || requestedMode;

  return {
    topic,
    topicError,
    knowledgeBases,
    sessionError,
    sessionLoading,
    sessionMode,
    refreshTopic: refreshActivity,
  };
}
