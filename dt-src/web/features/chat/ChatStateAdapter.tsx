"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useReducer,
  useRef,
} from "react";
import {
  RESPONSE_LANGUAGE_EVENT,
  RESPONSE_LANGUAGE_STORAGE_KEY,
  readStoredResponseLanguage,
  resolveResponseLanguage,
  writeStoredActiveSessionId,
} from "@/context/app-shell-storage";
import { TraceCache } from "@/features/chat/trace/memory";
import { readFailedSubmissions } from "@/lib/failed-submissions";
import {
  clearLiveRuntimeTaskIds,
  mountChatRuntime,
  setLiveRuntimeTaskIds,
  unmountChatRuntime,
} from "@/lib/background-tasks";
import { recoveryPrincipal, RECOVERY_PRINCIPAL_CHANGED } from "@/lib/recovery-principal";
import { draftFailedSubmissionKey, initialState, reducer } from "./adapter/reducer";
import type {
  AdapterRuntimeRefs,
  ChatContextValue,
  ChatState,
  MessageItem,
  PendingSubmissionRecord,
  RunnerRecord,
  SessionStatusSnapshot,
} from "./adapter/types";
import { useChatSessionIO } from "./adapter/useChatSessionIO";
import { useChatSessionSettings } from "./adapter/useChatSessionSettings";
import { useChatTransport } from "./adapter/useChatTransport";
import { useChatTurnActions } from "./adapter/useChatTurnActions";

export { emptyResourceSelection } from "./adapter/types";
export type {
  ChatState,
  MessageAttachment,
  MessageItem,
  MessageRequestSnapshot,
  QueuedMessage,
  ReadingSelectionSnapshot,
  ResourceSelection,
  SendMessageOptions,
  SessionConfiguration,
} from "./adapter/types";
export { readUserInputIds } from "./adapter/reducer";
export { hydrateMessageAttachments } from "./adapter/hydration";

export interface ChatStateContextValue {
  state: ChatState;
  selectedSessionId: string | null;
  sessionStatuses: Record<string, SessionStatusSnapshot>;
  sessionTitles?: Record<string, string>;
  sidebarRefreshToken: number;
}

export type ChatActionsContextValue = Omit<
  ChatContextValue,
  "state" | "selectedSessionId" | "sessionStatuses" | "sidebarRefreshToken"
>;

export type ChatAdapterContextValue = ChatContextValue & {
  sessionTitles?: Record<string, string>;
};

const ChatStateContext = createContext<ChatStateContextValue | null>(null);
const ChatActionsContext = createContext<ChatActionsContextValue | null>(null);
const ChatCtx = createContext<ChatAdapterContextValue | null>(null);

export function ChatStateAdapterProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const stateRef = useRef(initialState);
  const runtimeGeneration = useRef(0);
  const runnersRef = useRef<Map<string, RunnerRecord>>(new Map());
  const draftCounterRef = useRef(0);
  const retryTimersRef = useRef<Set<ReturnType<typeof setTimeout>>>(new Set());
  const pendingRegenerateRef = useRef<Map<string, MessageItem>>(new Map());
  const pendingResendRef = useRef<Map<string, MessageItem>>(new Map());
  const pendingSubmissionIdsRef = useRef<Map<string, PendingSubmissionRecord>>(new Map());
  const resolvingResendRef = useRef<Set<string>>(new Set());
  const resumedParkedTurnsRef = useRef<Set<string>>(new Set());
  const traceCacheRef = useRef<TraceCache>(new TraceCache());
  const traceRequestsRef = useRef<Map<string, AbortController>>(new Map());
  const loadSessionRef = useRef<
    ((sessionId: string) => Promise<MessageItem[] | undefined>) | null
  >(null);
  const initialPrincipal = recoveryPrincipal();
  const principalRef = useRef(initialPrincipal);
  const principalResolvedRef = useRef(initialPrincipal !== null);
  const runtimeOwnerId = useId();

  const refs = useMemo<AdapterRuntimeRefs>(
    () => ({
      stateRef,
      runtimeGeneration,
      runnersRef,
      draftCounterRef,
      retryTimersRef,
      pendingRegenerateRef,
      pendingResendRef,
      pendingSubmissionIdsRef,
      resolvingResendRef,
      resumedParkedTurnsRef,
      traceCacheRef,
      traceRequestsRef,
      loadSessionRef,
    }),
    [],
  );

  useEffect(() => {
    const onPrincipalChanged = () => {
      const principal = recoveryPrincipal();
      if (principal === principalRef.current) return;
      const firstResolution = !principalResolvedRef.current && principalRef.current === null;
      principalRef.current = principal;
      if (principal !== null) principalResolvedRef.current = true;
      if (!firstResolution) {
        runtimeGeneration.current += 1;
        runnersRef.current.forEach(({ client }) => client.disconnect());
        runnersRef.current.clear();
        retryTimersRef.current.forEach(clearTimeout);
        retryTimersRef.current.clear();
        traceRequestsRef.current.forEach((controller) => controller.abort());
        traceRequestsRef.current.clear();
        traceCacheRef.current.clear();
        pendingSubmissionIdsRef.current.clear();
        pendingRegenerateRef.current.clear();
        pendingResendRef.current.clear();
        resolvingResendRef.current.clear();
        resumedParkedTurnsRef.current.clear();
        stateRef.current = initialState;
        dispatch({ type: "RESET_ACCOUNT" });
        writeStoredActiveSessionId(null);
      }
      dispatch({
        type: "ENSURE_DRAFT_SESSION",
        key: `draft_${Date.now()}_${++draftCounterRef.current}`,
        failedRecords: readFailedSubmissions(draftFailedSubmissionKey()),
      });
    };
    window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, onPrincipalChanged);
    onPrincipalChanged();
    return () => window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, onPrincipalChanged);
  }, []);

  useLayoutEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    if (!state.selectedKey) return;
    for (const [key, controller] of traceRequestsRef.current) {
      if (key.startsWith(`${state.selectedKey}:`)) continue;
      controller.abort();
      traceRequestsRef.current.delete(key);
    }
    const released = traceCacheRef.current.releaseExcept(state.selectedKey);
    for (const [key, snapshot] of released) {
      const [sessionId, messageId] = key.split(":");
      dispatch({
        type: "SET_MESSAGE_TRACE",
        key: sessionId,
        messageId: Number(messageId),
        events: snapshot.events,
        trace: snapshot.metadata ?? {},
      });
    }
  }, [state.selectedKey]);

  useEffect(() => {
    mountChatRuntime();
    return () => {
      clearLiveRuntimeTaskIds(runtimeOwnerId);
      unmountChatRuntime();
      runtimeGeneration.current += 1;
      runnersRef.current.forEach(({ client }) => client.disconnect());
      runnersRef.current.clear();
      retryTimersRef.current.forEach((id) => clearTimeout(id));
      retryTimersRef.current.clear();
      traceRequestsRef.current.forEach((controller) => controller.abort());
      traceRequestsRef.current.clear();
    };
  }, [runtimeOwnerId]);

  const makeDraftKey = useCallback(() => {
    draftCounterRef.current += 1;
    return `draft_${Date.now()}_${draftCounterRef.current}`;
  }, []);

  const transport = useChatTransport({ dispatch, refs });
  const sessionIO = useChatSessionIO({
    dispatch,
    refs,
    ensureRunner: transport.ensureRunner,
    sendThroughRunner: transport.sendThroughRunner,
  });

  useEffect(() => {
    if (typeof window === "undefined") return;
    const current = state.selectedKey
      ? state.sessions[state.selectedKey]
      : null;
    writeStoredActiveSessionId(current?.sessionId ?? null);
  }, [state.selectedKey, state.sessions]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const syncLanguage = (language: string | null | undefined) => {
      dispatch({
        type: "SET_LANGUAGE",
        lang: resolveResponseLanguage(language, readStoredResponseLanguage()),
      });
    };
    const onResponseLanguage = (event: Event) => {
      const detail = (event as CustomEvent<{ language?: string }>).detail;
      syncLanguage(detail?.language);
    };
    const onStorage = (event: StorageEvent) => {
      if (event.key === RESPONSE_LANGUAGE_STORAGE_KEY)
        syncLanguage(event.newValue);
    };
    window.addEventListener(RESPONSE_LANGUAGE_EVENT, onResponseLanguage);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(RESPONSE_LANGUAGE_EVENT, onResponseLanguage);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    dispatch({
      type: "ENSURE_DRAFT_SESSION",
      key: makeDraftKey(),
      failedRecords: readFailedSubmissions(draftFailedSubmissionKey()),
    });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const turnActions = useChatTurnActions({
    dispatch,
    refs,
    makeDraftKey,
    ensureRunner: transport.ensureRunner,
    sendThroughRunner: transport.sendThroughRunner,
    loadSession: sessionIO.loadSession,
  });

  const settings = useChatSessionSettings({
    state,
    dispatch,
    refs,
    makeDraftKey,
  });

  useEffect(() => {
    const owned: string[] = [];
    for (const [id, entry] of Object.entries(settings.sessionStatuses)) {
      owned.push(id);
      if (entry.boundFromKey && entry.boundFromKey !== id) {
        owned.push(entry.boundFromKey);
      }
    }
    setLiveRuntimeTaskIds(runtimeOwnerId, owned);
  }, [runtimeOwnerId, settings.sessionStatuses]);

  const selectedSession = state.selectedKey ? state.sessions[state.selectedKey] : undefined;

  useEffect(() => {
    const key = state.selectedKey;
    const turnId = selectedSession?.activeTurnId;
    if (!key || !selectedSession?.isStreaming || !turnId) return;
    const offers = (selectedSession.queuedMessages ?? []).filter(
      (queued) => queued.steerable && queued.offeredTo !== turnId,
    );
    if (!offers.length) return;
    dispatch({ type: "OFFER_QUEUED", key, ids: offers.map((queued) => queued.id), turnId });
    for (const queued of offers) {
      void transport.sendThroughRunner(
        key,
        {
          type: "user_input",
          turn_id: turnId,
          content: queued.content,
          command_id: queued.id,
          protocol_version: "2.0",
        },
        { awaitAck: true },
      );
    }
  }, [selectedSession, transport.sendThroughRunner, state.selectedKey]);

  useEffect(() => {
    const key = state.selectedKey;
    const next = selectedSession?.queuedMessages?.[0];
    if (
      !key ||
      !next ||
      selectedSession.isStreaming ||
      selectedSession.status === "running" ||
      settings.derivedState.submissionFailed
    ) {
      return;
    }
    dispatch({ type: "DROP_QUEUED", key, ids: [next.id] });
    turnActions.sendMessage(...next.send);
  }, [settings.derivedState.submissionFailed, selectedSession, turnActions.sendMessage, state.selectedKey]);

  const actionsValue = useMemo<ChatActionsContextValue>(
    () => ({
      setTools: settings.setTools,
      setCapability: settings.setCapability,
      setKBs: settings.setKBs,
      setLLMSelection: settings.setLLMSelection,
      setMasteryPathId: settings.setMasteryPathId,
      setMasterySessionMode: settings.setMasterySessionMode,
      setCourseId: settings.setCourseId,
      setPersonaSelection: settings.setPersonaSelection,
      setAnswerBy: settings.setAnswerBy,
      setResourceSelection: settings.setResourceSelection,
      setCreateTarget: settings.setCreateTarget,
      setLanguage: settings.setLanguage,
      setReplyLanguageOverride: settings.setReplyLanguageOverride,
      sendMessage: turnActions.sendMessage,
      queueMessage: turnActions.queueMessage,
      withdrawQueuedMessage: turnActions.withdrawQueuedMessage,
      cancelStreamingTurn: transport.cancelStreamingTurn,
      reconnectStream: turnActions.reconnectStream,
      abandonAndResendStream: turnActions.abandonAndResendStream,
      submitUserReply: transport.submitUserReply,
      regenerateLastMessage: turnActions.regenerateLastMessage,
      resendLastMessage: turnActions.resendLastMessage,
      deleteTurn: turnActions.deleteTurn,
      discardFailedSubmission: turnActions.discardFailedSubmission,
      retryFailedSubmission: turnActions.retryFailedSubmission,
      editMessage: turnActions.editMessage,
      switchBranch: turnActions.switchBranch,
      renameSessionTitle: settings.renameSessionTitle,
      newSession: settings.newSession,
      configureSession: settings.configureSession,
      loadSession: sessionIO.loadSession,
      showCachedSession: sessionIO.showCachedSession,
      loadMessageTrace: sessionIO.loadMessageTrace,
      releaseMessageTrace: sessionIO.releaseMessageTrace,
    }),
    [
      settings.setTools,
      settings.setCapability,
      settings.setKBs,
      settings.setLLMSelection,
      settings.setMasteryPathId,
      settings.setMasterySessionMode,
      settings.setCourseId,
      settings.setPersonaSelection,
      settings.setAnswerBy,
      settings.setResourceSelection,
      settings.setCreateTarget,
      settings.setLanguage,
      settings.setReplyLanguageOverride,
      settings.renameSessionTitle,
      settings.newSession,
      settings.configureSession,
      turnActions,
      transport.cancelStreamingTurn,
      transport.submitUserReply,
      sessionIO.loadSession,
      sessionIO.showCachedSession,
      sessionIO.loadMessageTrace,
      sessionIO.releaseMessageTrace,
    ],
  );

  const stateValue = useMemo<ChatStateContextValue>(
    () => ({
      state: settings.derivedState,
      selectedSessionId: settings.derivedState.sessionId,
      sessionStatuses: settings.sessionStatuses,
      sessionTitles: settings.sessionTitles,
      sidebarRefreshToken: state.sidebarRefreshToken,
    }),
    [
      settings.derivedState,
      settings.sessionStatuses,
      settings.sessionTitles,
      state.sidebarRefreshToken,
    ],
  );

  const value = useMemo<ChatAdapterContextValue>(
    () => ({
      ...actionsValue,
      ...stateValue,
    }),
    [actionsValue, stateValue],
  );

  return (
    <ChatActionsContext.Provider value={actionsValue}>
      <ChatStateContext.Provider value={stateValue}>
        <ChatCtx.Provider value={value}>{children}</ChatCtx.Provider>
      </ChatStateContext.Provider>
    </ChatActionsContext.Provider>
  );
}

export function useChatActions(): ChatActionsContextValue {
  const ctx = useContext(ChatActionsContext);
  if (!ctx)
    throw new Error("useChatActions must be inside ChatStateAdapterProvider");
  return ctx;
}

export function useOptionalChatActions(): ChatActionsContextValue | null {
  return useContext(ChatActionsContext);
}

export function useChatState(): ChatStateContextValue {
  const ctx = useContext(ChatStateContext);
  if (!ctx)
    throw new Error("useChatState must be inside ChatStateAdapterProvider");
  return ctx;
}

export function useOptionalChatState(): ChatStateContextValue | null {
  return useContext(ChatStateContext);
}

/** Transitional state adapter for surfaces that have not moved to store selectors yet. */
export function useChatStateAdapter() {
  const ctx = useContext(ChatCtx);
  if (!ctx)
    throw new Error(
      "useChatStateAdapter must be inside ChatStateAdapterProvider",
    );
  return ctx;
}
