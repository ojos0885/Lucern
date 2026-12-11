"use client";

import { useCallback, useMemo } from "react";
import { isResponseLanguage } from "@/context/app-shell-storage";
import type { LLMSelection } from "@/features/chat/model/protocol";
import { isFailedTurnVisible } from "@/lib/chat-resend";
import { readFailedSubmissions } from "@/lib/failed-submissions";
import { isPlaceholderSessionTitle } from "@/lib/session-title";
import { updateSessionReplyLanguage, updateSessionTitle } from "@/lib/session-api";
import { draftFailedSubmissionKey, ensureSelectedSession } from "./reducer";
import type {
  AdapterDispatch,
  AdapterRuntimeRefs,
  ChatState,
  ProviderState,
  ResourceSelection,
  SessionConfiguration,
  SessionStatusSnapshot,
} from "./types";

export interface UseChatSessionSettingsParams {
  state: ProviderState;
  dispatch: AdapterDispatch;
  refs: AdapterRuntimeRefs;
  makeDraftKey: () => string;
}

export function useChatSessionSettings({
  state,
  dispatch,
  refs,
  makeDraftKey,
}: UseChatSessionSettingsParams) {
  const { stateRef } = refs;

  const derivedState = useMemo<ChatState>(() => {
    const current = ensureSelectedSession(state);
    return {
      sessionKey: current.key,
      boundFromKey: current.boundFromKey ?? null,
      sessionId: current.sessionId,
      sessionTitle: current.sessionTitle,
      enabledTools: current.enabledTools,
      activeCapability: current.activeCapability,
      workspaceMode: current.workspaceMode,
      knowledgeBases: current.knowledgeBases,
      llmSelection: current.llmSelection,
      masteryPathId: current.masteryPathId,
      masterySessionMode: current.masterySessionMode,
      noteDocumentId: current.noteDocumentId,
      createTarget: current.createTarget,
      workspaceId: current.workspaceId,
      courseId: current.courseId,
      personaSelection: current.personaSelection,
      answerBy: current.answerBy,
      resourceSelection: current.resourceSelection,
      messages: current.messages,
      isStreaming: current.isStreaming,
      currentStage: current.currentStage,
      cancellationState: current.cancellationState,
      connectionState: current.connectionState,
      language: current.language,
      replyLanguageOverride: current.replyLanguageOverride,
      selectedBranches: current.selectedBranches,
      queuedMessages: current.queuedMessages ?? [],
      lastTurnFailed: isFailedTurnVisible(
        current.messages,
        current.selectedBranches,
        current.status,
        current.isStreaming,
      ),
      submissionFailed: (() => {
        if (current.isStreaming) return false;
        const tail = current.messages[current.messages.length - 1];
        return (
          (current.status === "failed" || current.status === "rejected") &&
          tail?.role === "user" &&
          tail.failedSubmission === true
        );
      })(),
      submissionNeedsReview: (() => {
        const tail = current.messages[current.messages.length - 1];
        return tail?.role === "user" && tail.failedSubmissionNeedsReview === true;
      })(),
      submissionNotSaved: (() => {
        const tail = current.messages[current.messages.length - 1];
        return tail?.role === "user" && tail.failedSubmissionNotSaved === true;
      })(),
    };
  }, [state]);

  const sessionStatuses = useMemo<Record<string, SessionStatusSnapshot>>(() => {
    const entries: Record<string, SessionStatusSnapshot> = {};
    for (const session of Object.values(state.sessions)) {
      if (session.status !== "running") continue;
      const id = session.sessionId || session.key;
      if (!id) continue;
      entries[id] = {
        sessionId: id,
        status: session.status,
        activeTurnId: session.activeTurnId,
        updatedAt: session.updatedAt,
        boundFromKey: session.boundFromKey ?? null,
        workspaceMode: session.workspaceMode,
        workspaceId: session.workspaceId,
        masteryPathId: session.masteryPathId,
        readingWorkspaceId: session.readingWorkspaceId ?? null,
        readingMaterialId: session.readingMaterialId ?? null,
        title: session.sessionTitle,
      };
    }
    return entries;
  }, [state.sessions]);

  const sessionTitles = useMemo<Record<string, string>>(() => {
    const titles: Record<string, string> = {};
    for (const session of Object.values(state.sessions)) {
      const id = session.sessionId || session.key;
      const title = (session.sessionTitle || "").trim();
      if (!id || isPlaceholderSessionTitle(title)) continue;
      titles[id] = title;
    }
    return titles;
  }, [state.sessions]);

  const setTools = useCallback((tools: string[]) => {
    dispatch({ type: "SET_TOOLS", tools });
  }, [dispatch]);

  const setCapability = useCallback((cap: string | null) => {
    dispatch({ type: "SET_CAPABILITY", cap });
  }, [dispatch]);

  const setKBs = useCallback((kbs: string[]) => {
    dispatch({ type: "SET_KB", kbs });
  }, [dispatch]);

  const setLLMSelection = useCallback((selection: LLMSelection | null) => {
    dispatch({ type: "SET_LLM_SELECTION", selection });
  }, [dispatch]);

  const setMasteryPathId = useCallback((masteryPathId: string | null) => {
    const normalized = masteryPathId?.trim() || null;
    dispatch({ type: "SET_MASTERY_PATH_ID", masteryPathId: normalized });
  }, [dispatch]);

  const setMasterySessionMode = useCallback((mode: string | null) => {
    dispatch({
      type: "SET_MASTERY_SESSION_MODE",
      mode: mode?.trim() || null,
    });
  }, [dispatch]);

  const setCourseId = useCallback((courseId: string) => {
    dispatch({ type: "SET_COURSE_ID", courseId: courseId.trim() });
  }, [dispatch]);

  const setPersonaSelection = useCallback((persona: string) => {
    dispatch({ type: "SET_PERSONA_SELECTION", persona });
  }, [dispatch]);

  const setAnswerBy = useCallback((answerBy: string | null) => {
    dispatch({ type: "SET_ANSWER_BY", answerBy });
  }, [dispatch]);

  const setResourceSelection = useCallback((selection: ResourceSelection) => {
    dispatch({ type: "SET_RESOURCE_SELECTION", selection });
  }, [dispatch]);
  const setCreateTarget = useCallback((createTarget: string | null) => {
    dispatch({ type: "SET_CREATE_TARGET", createTarget });
  }, [dispatch]);

  const setLanguage = useCallback((lang: string) => {
    dispatch({ type: "SET_LANGUAGE", lang });
  }, [dispatch]);

  const setReplyLanguageOverride = useCallback(async (language: string | null) => {
    if (language !== null && !isResponseLanguage(language)) {
      throw new Error("Unsupported reply language");
    }
    const currentState = stateRef.current;
    const key = currentState.selectedKey;
    if (!key) return;
    const session = currentState.sessions[key];
    if (!session) return;
    if (!session.sessionId) {
      dispatch({ type: "SET_REPLY_LANGUAGE_OVERRIDE", key, language });
      return;
    }
    const updated = await updateSessionReplyLanguage(
      session.sessionId,
      language,
      session.workspaceId ?? undefined,
    );
    const saved = updated.preferences?.reply_language_override;
    dispatch({
      type: "SET_REPLY_LANGUAGE_OVERRIDE",
      key,
      language: isResponseLanguage(saved) ? saved : null,
    });
  }, [dispatch, stateRef]);

  const renameSessionTitle = useCallback(async (title: string) => {
    const trimmed = title.trim();
    if (!trimmed) return;
    const currentState = stateRef.current;
    const key = currentState.selectedKey;
    if (!key) return;
    const session = currentState.sessions[key];
    const sessionId = session?.sessionId;
    if (!sessionId) return;
    const updated = await updateSessionTitle(sessionId, trimmed);
    dispatch({
      type: "SET_SESSION_TITLE",
      key,
      title: updated.title || trimmed,
    });
  }, [dispatch, stateRef]);

  const newSession = useCallback(
    (configuration?: SessionConfiguration) => {
      const key = makeDraftKey();
      dispatch({ type: "NEW_SESSION", key, configuration });
      // The provider stays mounted while /chat pages come and go. Restore
      // unsent first turns every time a page creates a fresh draft, too.
      dispatch({
        type: "ENSURE_DRAFT_SESSION",
        key,
        failedRecords: readFailedSubmissions(draftFailedSubmissionKey()),
      });
      return key;
    },
    [dispatch, makeDraftKey],
  );

  const configureSession = useCallback(
    (configuration: SessionConfiguration, sessionKey?: string) => {
      dispatch({
        type: "CONFIGURE_SESSION",
        key: sessionKey,
        configuration,
      });
    },
    [dispatch],
  );

  return {
    derivedState,
    sessionStatuses,
    sessionTitles,
    setTools,
    setCapability,
    setKBs,
    setLLMSelection,
    setMasteryPathId,
    setMasterySessionMode,
    setCourseId,
    setPersonaSelection,
    setAnswerBy,
    setResourceSelection,
    setCreateTarget,
    setLanguage,
    setReplyLanguageOverride,
    renameSessionTitle,
    newSession,
    configureSession,
  };
}
