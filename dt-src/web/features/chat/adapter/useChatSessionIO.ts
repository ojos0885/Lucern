"use client";

import { useCallback, useLayoutEffect } from "react";
import {
  isResponseLanguage,
  readStoredChatResponseTimeout,
  readStoredResponseLanguage,
} from "@/context/app-shell-storage";
import type { StreamEvent } from "@/features/chat/model/protocol";
import {
  compactTracePreview,
  settleMessageTrace,
  traceSettleAction,
  type MessageTraceMetadata,
} from "@/features/chat/trace/memory";
import { resolveLoadedRunStatus } from "@/lib/chat-idle-recovery";
import {
  clearFailedSubmission,
  readFailedSubmissions,
  serverContainsFailedSubmission,
} from "@/lib/failed-submissions";
import {
  buildVisiblePath,
  persistedBranchSelections,
  tipMessageId,
} from "@/lib/message-branches";
import {
  getMessageTrace,
  getSession,
  type MessageTracePage,
  type OrphanedFailedTurn,
} from "@/lib/session-api";
import { reconcileTurnIds } from "@/lib/turn-reconcile";
import { normalizeWorkspaceMode } from "@/lib/workspace-mode";
import {
  asLLMSelection,
  asStringArray,
  hydrateSessionMessages,
  normalizeSelectedBranches,
} from "./hydration";
import { restoredFailedMessage } from "./reducer";
import type {
  AdapterDispatch,
  AdapterRuntimeRefs,
  MessageItem,
  RunnerRecord,
  SendThroughRunnerFn,
  SessionRuntimeStatus,
} from "./types";

export interface UseChatSessionIOParams {
  dispatch: AdapterDispatch;
  refs: AdapterRuntimeRefs;
  ensureRunner: (key: string) => RunnerRecord;
  sendThroughRunner: SendThroughRunnerFn;
}

export function useChatSessionIO({
  dispatch,
  refs,
  ensureRunner,
  sendThroughRunner,
}: UseChatSessionIOParams) {
  const {
    stateRef,
    runtimeGeneration,
    runnersRef,
    resumedParkedTurnsRef,
    traceCacheRef,
    traceRequestsRef,
    loadSessionRef,
  } = refs;

  /** Select a session we already hold in memory, if we do.
   *
   *  Lets a caller paint a previously-opened conversation immediately and
   *  refresh it in the background (``loadSession`` with ``revalidate``),
   *  rather than blanking the view behind a spinner for a round-trip whose
   *  result it usually already has. */
  const showCachedSession = useCallback((sessionId: string) => {
    const cached = stateRef.current.sessions[sessionId];
    if (!cached?.messages.length) return false;
    dispatch({ type: "SELECT_SESSION", key: sessionId });
    return true;
  }, [dispatch, stateRef]);

  const releaseMessageTrace = useCallback((sessionId: string, messageId: number) => {
    const key = `${sessionId}:${messageId}`;
    traceRequestsRef.current.get(key)?.abort();
    traceRequestsRef.current.delete(key);
    const preview = traceCacheRef.current.release(key);
    if (!preview) return;
    dispatch({
      type: "SET_MESSAGE_TRACE",
      key: sessionId,
      messageId,
      events: preview.events,
      trace: preview.metadata ?? {},
    });
  }, [dispatch, traceCacheRef, traceRequestsRef]);

  const loadMessageTrace = useCallback(
    async (sessionId: string, messageId: number) => {
      const key = `${sessionId}:${messageId}`;
      if (traceCacheRef.current.has(key) || traceRequestsRef.current.has(key)) return;
      const session = stateRef.current.sessions[sessionId];
      if (!session || session.isStreaming || session.status === "running") return;
      const message = session.messages.find(
        (item) => item.id === messageId && item.role === "assistant",
      );
      if (!message?.trace?.turn_id) return;
      // Already holding the whole thing — the turn that just finished keeps
      // its events. Fetching would replace them with an identical list and
      // repaint the trace for nothing.
      if (
        !message.trace.truncated &&
        (message.events?.length ?? 0) >= (message.trace.total ?? 0)
      ) {
        return;
      }

      const controller = new AbortController();
      traceRequestsRef.current.set(key, controller);
      try {
        const events: StreamEvent[] = [];
        let afterSeq = 0;
        let page: MessageTracePage | null = null;
        for (let pageCount = 0; pageCount < 1000; pageCount += 1) {
          page = await getMessageTrace(
            sessionId,
            messageId,
            afterSeq,
            controller.signal,
          );
          if (controller.signal.aborted) return;
          events.push(...page.events);
          if (page.complete || page.next_seq == null) break;
          if (page.next_seq <= afterSeq) return;
          afterSeq = page.next_seq;
        }
        if (!page || controller.signal.aborted) return;
        const metadata: MessageTraceMetadata = {
          turn_id: page.turn_id,
          total: page.total,
          last_seq: page.last_seq,
          truncated: false,
          // The turn's span is measured over the whole stream and the trace
          // pages do not carry it, so dropping it here left the duration to be
          // re-derived from whatever events came back — and a turn that read
          // "11s" while collapsed read "12s" the moment it was opened.
          ...(typeof message.trace.started_at === "number"
            ? { started_at: message.trace.started_at }
            : {}),
          ...(typeof message.trace.ended_at === "number"
            ? { ended_at: message.trace.ended_at }
            : {}),
        };
        const preview = compactTracePreview(message.events ?? []);
        const evicted = traceCacheRef.current.retain(key, {
          events: preview.events,
          metadata: message.trace,
        });
        for (const [evictedKey, snapshot] of evicted) {
          const [evictedSession, evictedMessage] = evictedKey.split(":");
          dispatch({
            type: "SET_MESSAGE_TRACE",
            key: evictedSession,
            messageId: Number(evictedMessage),
            events: snapshot.events,
            trace: snapshot.metadata ?? {},
          });
        }
        dispatch({
          type: "SET_MESSAGE_TRACE",
          key: sessionId,
          messageId,
          events,
          trace: metadata,
        });
      } catch (reason) {
        if (!(reason instanceof DOMException && reason.name === "AbortError")) {
          console.warn("Failed to load message trace", reason);
        }
      } finally {
        if (traceRequestsRef.current.get(key) === controller) {
          traceRequestsRef.current.delete(key);
        }
      }
    },
    [dispatch, stateRef, traceCacheRef, traceRequestsRef],
  );

  const loadSession = useCallback(
    async (
      sessionId: string,
      options?: { signal?: AbortSignal; revalidate?: boolean },
    ) => {
      const generation = runtimeGeneration.current;
      const session = await getSession(sessionId, options?.signal);
      if (options?.signal?.aborted || generation !== runtimeGeneration.current) return;
      const key = session.session_id || session.id;
      const activeTurn = Array.isArray(session.active_turns)
        ? session.active_turns[0]
        : undefined;
      if (options?.revalidate) {
        // Background refresh of a session already on screen. Drop the whole
        // snapshot — data *and* the re-subscribe below — once a turn is live
        // locally: this tab is already receiving that turn's events, so
        // re-subscribing from ``after_seq: 0`` would replay them on top of
        // what we have, and the snapshot predates the turn anyway.
        const local = stateRef.current.sessions[key];
        if (!local || local.isStreaming || local.status === "running") return;
      }
      // Other conversations' opened traces go back to their previews, as on
      // any switch; this one's are moot, its messages are read afresh below.
      // Clearing outright left those traces whole in memory for good.
      for (const [cacheKey, snapshot] of traceCacheRef.current.releaseExcept(key)) {
        const [sessionId, messageId] = cacheKey.split(":");
        dispatch({
          type: "SET_MESSAGE_TRACE",
          key: sessionId,
          messageId: Number(messageId),
          events: snapshot.events,
          trace: snapshot.metadata ?? {},
        });
      }
      traceCacheRef.current.clear();
      const messages = hydrateSessionMessages(session.messages ?? []);
      const loadedWorkspaceMode = normalizeWorkspaceMode(
        session.preferences?.workspace_mode,
        session.preferences?.capability,
      );
      const replyLanguageOverride = isResponseLanguage(
        session.preferences?.reply_language_override,
      )
        ? session.preferences.reply_language_override
        : null;
      // A stored `running` is only believable while it is recent — see
      // `resolveLoadedRunStatus`. A turn the backend never got to close out
      // (crash, restart) would otherwise open the conversation into a
      // permanent "answering" state: Stop instead of Send, with no stream to
      // stop and no way back except starting a new conversation.
      const loadedStatus = resolveLoadedRunStatus(
        (session.status as SessionRuntimeStatus | undefined) ||
          (activeTurn ? "running" : "idle"),
        Number(session.updated_at) > 0 ? Number(session.updated_at) * 1000 : 0,
        Date.now(),
        readStoredChatResponseTimeout() * 1000,
      );
      // Restore every pending submission. A matching client_submission_id on
      // a persisted user row is the only evidence that this particular send
      // was accepted; equal text from another tab is not enough.
      let restoredMessages = messages;
      let restoredStatus = loadedStatus;
      const pendingRecords = readFailedSubmissions(key).filter(record => {
        if (!serverContainsFailedSubmission(session.messages ?? [], record)) return true;
        clearFailedSubmission(key, record.submissionId);
        return false;
      });
      // A background refresh must reconcile pending records exactly like a
      // foreground load; otherwise they vanish until the next full reload.
      if (loadedStatus !== "running") {
        for (const failedRecord of pendingRecords) {
          restoredMessages = [
            ...restoredMessages,
            restoredFailedMessage(
              failedRecord,
              tipMessageId(buildVisiblePath(
                restoredMessages,
                normalizeSelectedBranches(session.preferences?.selected_branches),
              ).messages),
            ),
          ];
          restoredStatus = "failed";
        }
      }
      if (loadedStatus !== "running") {
        for (const local of stateRef.current.sessions[key]?.messages ?? []) {
          if (!local.failedSubmission || !local.failedSubmissionNotSaved ||
              !local.failedSubmissionId ||
              serverContainsFailedSubmission(session.messages ?? [], { submissionId: local.failedSubmissionId }) ||
              restoredMessages.some(message => message.failedSubmissionId === local.failedSubmissionId)) continue;
          restoredMessages = [...restoredMessages, {
            ...local,
            parentMessageId: tipMessageId(buildVisiblePath(
              restoredMessages,
              normalizeSelectedBranches(session.preferences?.selected_branches),
            ).messages),
          }];
          restoredStatus = "failed";
        }
      }
      dispatch({
        type: options?.revalidate ? "REVALIDATE_SESSION" : "LOAD_SESSION",
        key,
        sessionId: key,
        title: session.title || "",
        messages: restoredMessages,
        activeTurnId: activeTurn?.turn_id || activeTurn?.id || null,
        status: restoredStatus,
        serverStatus: loadedStatus,
        tools: Array.isArray(session.preferences?.tools)
          ? session.preferences.tools
          : [],
        // Old sessions stored Reading/Mastery as the capability itself. Once
        // promoted to a workspace mode, that value means the default Chat
        // action rather than a hidden legacy entry in the action picker.
        capability:
          session.preferences?.capability === loadedWorkspaceMode
            ? null
            : session.preferences?.capability || null,
        workspaceMode: loadedWorkspaceMode,
        knowledgeBases: Array.isArray(session.preferences?.knowledge_bases)
          ? session.preferences.knowledge_bases
          : [],
        llmSelection: asLLMSelection(session.preferences?.llm_selection),
        masteryPathId:
          typeof session.preferences?.mastery_path_id === "string"
            ? session.preferences.mastery_path_id
            : null,
        masterySessionMode:
          typeof session.preferences?.mastery_session_mode === "string"
            ? session.preferences.mastery_session_mode
            : null,
        noteDocumentId:
          typeof session.preferences?.note_document_id === "string"
            ? session.preferences.note_document_id || null
            : null,
        createTarget:
          typeof session.preferences?.create_target === "string"
            ? session.preferences.create_target || null
            : null,
        workspaceId: session.preferences?.workspace_id || null,
        courseId:
          typeof session.preferences?.course_id === "string"
            ? session.preferences.course_id
            : "",
        personaSelection:
          typeof session.preferences?.persona === "string"
            ? session.preferences.persona
            : "",
        answerBy:
          typeof session.preferences?.answer_by === "string" && session.preferences.answer_by
            ? session.preferences.answer_by
            : null,
        resourceSelection: {
          skills: asStringArray(session.preferences?.skills),
          mcp: asStringArray(session.preferences?.mcp),
        },
        // Historical `preferences.language` is only the last turn's account
        // default. The dedicated selector is the durable conversation choice.
        language: replyLanguageOverride ?? readStoredResponseLanguage(),
        replyLanguageOverride,
        selectedBranches: normalizeSelectedBranches(
          session.preferences?.selected_branches,
        ),
      });
      const activeTurnId = activeTurn?.turn_id || activeTurn?.id || "";
      if (activeTurnId && loadedStatus === "running") {
        // Reached on a revalidate too, when the turn is live on the server but
        // not in this tab (started in another tab, or our socket dropped) —
        // that is exactly the case that still needs a subscribe. A turn we
        // just judged stale is not one of them: subscribing would open a
        // socket for a turn that will never speak again.
        sendThroughRunner(key, {
          type: "subscribe_turn",
          turn_id: activeTurnId,
          after_seq: 0,
        });
      } else if (activeTurnId && String(session.status || "") === "waiting_input") {
        // A parked turn still owns the conversation's lease, and its ask_user
        // card only lives in the live event stream: nothing about the pause is
        // persisted as a message until the turn settles. Without a
        // resubscribe, a reload loses the card while the turn keeps waiting —
        // the user can neither answer nor send, and only a backend restart
        // recovers the conversation. Send through the client's durable queue
        // rather than ``sendThroughRunner``: its retry gate drops a command
        // for a session that is not streaming, and a parked turn is exactly
        // that. Once per turn per tab is enough; the reducer de-duplicates a
        // replayed stream anyway.
        const resumeKey = `${key}:${activeTurnId}`;
        if (!resumedParkedTurnsRef.current.has(resumeKey)) {
          resumedParkedTurnsRef.current.add(resumeKey);
          ensureRunner(key).client.send({
            type: "subscribe_turn",
            turn_id: activeTurnId,
            after_seq: 0,
          });
        }
      }
      return messages;
    },
    [
      dispatch,
      ensureRunner,
      resumedParkedTurnsRef,
      runtimeGeneration,
      sendThroughRunner,
      stateRef,
      traceCacheRef,
    ],
  );

  useLayoutEffect(() => {
    loadSessionRef.current = loadSession;
  }, [loadSession, loadSessionRef]);

  return {
    showCachedSession,
    releaseMessageTrace,
    loadMessageTrace,
    loadSession,
  };
}
