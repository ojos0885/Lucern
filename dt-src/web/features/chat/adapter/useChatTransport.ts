"use client";

import { useCallback, useEffect } from "react";
import i18n from "i18next";
import type { ClientCommand } from "@/contracts/generated/turn-protocol";
import { newCommandId } from "@/contracts/parse/turn-command";
import { readStoredChatResponseTimeout } from "@/context/app-shell-storage";
import type { ChatMessage, StreamEvent } from "@/features/chat/model/protocol";
import { UnifiedTurnClient } from "@/features/chat/transport/UnifiedTurnClient";
import { hasPendingAskUserInMessages, pendingAskUserKeyInMessages } from "@/lib/ask-user-state";
import { decideIdleTurnRecovery } from "@/lib/chat-idle-recovery";
import { requestChatRetry } from "@/lib/chat-retry-bridge";
import { emitLiveTurnGuard, type TurnGuardRecord } from "@/lib/closed-loop-events";
import { clearFailedSubmission, moveFailedSubmissions } from "@/lib/failed-submissions";
import { invalidateClientCache } from "@/lib/client-cache";
import { notify } from "@/lib/notifications";
import { forwardReaderAction } from "@/lib/reading-reader-action";
import {
  SUBMIT_CONNECT_RETRY_INTERVAL_MS,
  SUBMIT_CONNECT_RETRY_LIMIT,
} from "@/lib/send-retry";
import { notifySessionsChanged } from "@/lib/session-events";
import { isPlaceholderSessionTitle } from "@/lib/session-title";
import { TurnCancellation, pendingCancellation } from "@/lib/turn-cancellation";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import {
  POST_DONE_DISCONNECT_DELAY_MS,
  POST_DONE_TITLE_REFRESH_MS,
  readUserInputIds,
  sendTargetKey,
} from "./reducer";
import type {
  AdapterDispatch,
  AdapterRuntimeRefs,
  RunnerRecord,
  SessionRuntimeStatus,
} from "./types";

export interface UseChatTransportParams {
  dispatch: AdapterDispatch;
  refs: AdapterRuntimeRefs;
}

export function useChatTransport({ dispatch, refs }: UseChatTransportParams) {
  const {
    stateRef,
    runtimeGeneration,
    runnersRef,
    runtimeTimers,
    pendingRegenerateRef,
    pendingResendRef,
    pendingSubmissionIdsRef,
    resolvingResendRef,
    loadSessionRef,
  } = refs;

  const moveRunner = useCallback((oldKey: string, newKey: string) => {
    if (oldKey === newKey) return;
    const runner = runnersRef.current.get(oldKey);
    if (!runner) return;
    runnersRef.current.delete(oldKey);
    runner.key = newKey;
    runnersRef.current.set(newKey, runner);
  }, [runnersRef]);

  const restoreCancellation = useCallback((key: string, turnId: string | null, requested = false) => {
    const runner = runnersRef.current.get(key);
    if (!runner) return;
    const workspace = runner.workspace ?? activeWorkspaceId();
    const saved = turnId ? pendingCancellation(workspace, turnId) : null;
    if (!runner.cancellation && (requested || saved)) {
      const generation = runtimeGeneration.current;
      runner.cancellation = new TurnCancellation({
        workspace, commandId: saved || undefined,
        send: (id, commandId) => runner.client.sendAwaitingAck({ type: "cancel_turn", turn_id: id, command_id: commandId }),
        onState: (value) => {
          if (generation === runtimeGeneration.current) dispatch({ type: "CANCELLATION_STATE", key: runner.key, state: value });
        },
        onUnconfirmed: () => {
          if (generation !== runtimeGeneration.current) return;
          // Reconcile a completion/cancel race or lost ACK against the same
          // durable turn. Never start another model request to check status.
          if (turnId) runner.client.send({ type: "subscribe_turn", turn_id: turnId, after_seq: 0 });
          notify(i18n.t("Stop has not been confirmed. Reconnect or retry."), { tone: "error" });
        },
      });
    }
    if (turnId) runner.cancellation?.bind(turnId);
    if (requested) void runner.cancellation?.request();
  }, [dispatch, runnersRef, runtimeGeneration]);

  const handleRunnerEvent = useCallback(
    (runnerKey: string, event: StreamEvent) => {
      const runner = runnersRef.current.get(runnerKey);
      const effectiveKey = runner?.key || runnerKey;
      // DONE retires a runner; post-turn titles may still arrive, but late
      // answer/tool frames must never reopen the settled learning task.
      if (!runner && event.type !== "session_meta") return;
      const incomingTurn = event.turn_id || (event.metadata as { turn_id?: string })?.turn_id || null;
      if (incomingTurn && event.type !== "done") restoreCancellation(effectiveKey, incomingTurn);
      // Reading tools ask the reader to act (scroll to a locator, show a mark
      // they just made) by tagging their result metadata. Re-broadcast it as a
      // DOM event so the reader pane can listen without the chat knowing it
      // exists — the same pattern the visualize prompt bridge uses.
      forwardReaderAction(event);
      if (event.type === "session") {
        const sessionId =
          (event.metadata as { session_id?: string } | undefined)?.session_id ||
          event.session_id ||
          "";
        const turnId =
          (event.metadata as { turn_id?: string } | undefined)?.turn_id ||
          event.turn_id ||
          null;
        if (sessionId) {
          const pendingSubmission = pendingSubmissionIdsRef.current.get(effectiveKey);
          const draftSession = stateRef.current.sessions[effectiveKey];
          const movedIds = pendingSubmission && !draftSession?.sessionId
            ? moveFailedSubmissions(
                pendingSubmission.storageKey,
                sessionId,
                pendingSubmission.visibleSubmissionIds,
              )
            : [];
          if (pendingSubmission && !draftSession?.sessionId &&
              movedIds.length < new Set(pendingSubmission.visibleSubmissionIds).size) {
            notify(i18n.t(
              "Some unsent messages could not be moved into this conversation. Open a new chat to recover them.",
            ), { tone: "error", durationMs: 10_000 });
          }
          if (pendingSubmission) {
            pendingSubmissionIdsRef.current.delete(effectiveKey);
            pendingSubmissionIdsRef.current.set(sessionId, movedIds.includes(pendingSubmission.submissionId)
              ? {
                  ...pendingSubmission,
                  sourceStorageKey: pendingSubmission.storageKey,
                  storageKey: sessionId,
                }
              : pendingSubmission);
          }
          dispatch({
            type: "BIND_SERVER_SESSION",
            key: effectiveKey,
            sessionId,
            turnId,
          });
          moveRunner(effectiveKey, sessionId);
        }
        return;
      }
      if (event.type === "session_meta") {
        // Post-turn metadata push: session state the backend settled during
        // the turn. It writes each value to its store *before* sending this,
        // so applying it here only catches the open client up to what a
        // reload would already show.
        const meta = event.metadata as
          | {
              title?: string;
              mastery_path_id?: string;
              mastery_session_mode?: string;
            }
          | undefined;
        // The tutor can move a conversation between mastery paths mid-turn;
        // without this the composer would keep naming the path it started on.
        if (typeof meta?.mastery_path_id === "string") {
          dispatch({
            type: "SET_MASTERY_PATH_ID",
            key: effectiveKey,
            masteryPathId: meta.mastery_path_id.trim() || null,
          });
        }
        // …and it can change what the conversation is doing. The three mode
        // buttons above the transcript are the learner's only sign of which
        // tools the tutor may reach for, so a switch the tutor made itself has
        // to move them: "I've switched to outline mode" over a header still
        // reading "Study" is the product contradicting itself out loud.
        if (typeof meta?.mastery_session_mode === "string") {
          dispatch({
            type: "SET_MASTERY_SESSION_MODE",
            key: effectiveKey,
            mode: meta.mastery_session_mode.trim() || null,
          });
        }
        const title = String(meta?.title || "").trim();
        if (title) {
          invalidateClientCache("sessions:");
          dispatch({
            type: "SET_SESSION_TITLE",
            key: effectiveKey,
            title,
          });
        } else if (!meta?.mastery_path_id) {
          dispatch({ type: "BUMP_SIDEBAR_REFRESH" });
        }
        return;
      }
      if (event.type === "done") {
        runnersRef.current.get(effectiveKey)?.cancellation?.finish();
        const liveTurnGuard = (
          event.metadata as { turn_guard?: TurnGuardRecord } | undefined
        )?.turn_guard;
        if (liveTurnGuard && typeof liveTurnGuard === "object") {
          emitLiveTurnGuard(liveTurnGuard);
        }
        const status = String(
          (event.metadata as { status?: string } | undefined)?.status ||
            "completed",
        );
        // DONE identifies a persisted user row. Clear only this submission;
        // earlier failed sends in the same conversation remain recoverable.
        const pendingSubmission = pendingSubmissionIdsRef.current.get(effectiveKey);
        const doneUserMessageId = (event.metadata as {
          user_message_id?: number | string | null;
        } | undefined)?.user_message_id;
        if (pendingSubmission && doneUserMessageId != null) {
          clearFailedSubmission(pendingSubmission.storageKey, pendingSubmission.submissionId);
          if (pendingSubmission.sourceStorageKey) {
            clearFailedSubmission(pendingSubmission.sourceStorageKey, pendingSubmission.submissionId);
          }
        }
        pendingSubmissionIdsRef.current.delete(effectiveKey);
        const doneEventMetadata = event.metadata as
          | {
              usage_summary?: unknown;
              turn_pedagogy_meta?: unknown;
              trust_posture_meta?: unknown;
              turn_guard?: unknown;
            }
          | undefined;
        if (
          doneEventMetadata?.usage_summary ||
          doneEventMetadata?.turn_pedagogy_meta ||
          doneEventMetadata?.trust_posture_meta ||
          doneEventMetadata?.turn_guard
        ) {
          dispatch({ type: "STREAM_EVENT", key: effectiveKey, event });
        }
        dispatch({
          type: "STREAM_END",
          key: effectiveKey,
          status: (status as SessionRuntimeStatus) || "completed",
          turnId: event.turn_id || null,
        });
        pendingRegenerateRef.current.delete(effectiveKey);
        pendingResendRef.current.delete(effectiveKey);
        const runner = runnersRef.current.get(effectiveKey);
        // Hold the WS open briefly so post-turn ``session_meta`` events
        // (e.g. the LLM-generated title for the first user/assistant
        // pair) can still reach us. The backend generates the title
        // before its finally block sends the subscriber sentinel, but
        // the title model can take a couple of seconds — disconnecting
        // synchronously on ``done`` would race that publish.
        if (runner) {
          runnersRef.current.delete(effectiveKey);
          const disconnect = () => runner.client.disconnect();
          runtimeTimers.schedule(disconnect, POST_DONE_DISCONNECT_DELAY_MS, disconnect);
        }
        // Pick up a title written after this point — see
        // POST_DONE_TITLE_REFRESH_MS.
        const generation = runtimeGeneration.current;
        runtimeTimers.schedule(() => {
          if (generation !== runtimeGeneration.current) return;
          dispatch({ type: "BUMP_SIDEBAR_REFRESH" });
        }, POST_DONE_TITLE_REFRESH_MS);
        runtimeTimers.schedule(() => {
          if (generation !== runtimeGeneration.current) return;
          const settledSession = stateRef.current.sessions[effectiveKey];
          if (!settledSession || isPlaceholderSessionTitle(settledSession.sessionTitle)) {
            invalidateClientCache("sessions:");
            dispatch({ type: "BUMP_SIDEBAR_REFRESH" });
          }
        }, 12_000);
        // Reconcile optimistic client-side message ids with the
        // server's real ids after the turn finishes. Without this the
        // Edit button (which needs a real id to attach the new branch
        // under) and branch navigation (which keys off real ids) would
        // stay disabled until the user navigates away and back. The
        // backend attaches the persisted ids to the ``done`` event, so
        // this is an in-place swap — refetching the whole session here
        // (the previous approach) re-downloaded, re-normalized, and
        // re-rendered the entire transcript after every turn, freezing
        // the tab for seconds on long conversations.
        const doneMeta = event.metadata as {
          user_message_id?: number;
          assistant_message_id?: number;
        } | null;
        const userMessageId = doneMeta?.user_message_id ?? null;
        const assistantMessageId = doneMeta?.assistant_message_id ?? null;
        // A failed turn can still have persisted its user row. Reconcile its
        // id too, or Resend would treat it as an unsaved optimistic row and
        // submit a duplicate user message on the next attempt.
        if (assistantMessageId != null || userMessageId != null) {
          dispatch({
            type: "RECONCILE_TURN",
            key: effectiveKey,
            turnId: event.turn_id || null,
            userMessageId,
            assistantMessageId,
          });
          if (assistantMessageId != null) {
            // Compact the trace from the reducer, which sees the just-arrived
            // events that stateRef has not observed yet.
            dispatch({
              type: "SETTLE_MESSAGE_TRACE",
              key: effectiveKey,
              messageId: assistantMessageId,
              turnId: event.turn_id || null,
            });
          }
        } else if (status === "completed") {
          // Older backend without ids on ``done`` — fall back to a refetch.
          const finishedSession = stateRef.current.sessions[effectiveKey];
          const sessionId = finishedSession?.sessionId;
          if (sessionId) {
            loadSessionRef.current?.(sessionId).catch(() => {
              /* non-fatal — local state remains usable */
            });
          }
        }
        return;
      }
      const terminalError = event.type === "error" &&
        Boolean((event.metadata as { turn_terminal?: boolean } | undefined)?.turn_terminal);
      const reason = terminalError
        ? String((event.metadata as { reason?: string } | undefined)?.reason || "")
        : "";
      const submissionRejected = new Set([
        "start_turn_rejected", "invalid_command", "invalid_json",
        "unsupported_protocol_version", "unknown_message_type",
      ]).has(reason);
      // An admission rejection is not an assistant reply. Keep the
      // placeholder empty so STREAM_END can flag the optimistic user row.
      if (!submissionRejected) {
        dispatch({ type: "STREAM_EVENT", key: effectiveKey, event });
      } else {
        notify(event.content, { tone: "error", durationMs: 10_000 });
      }
      if (terminalError) {
        // The cancellation error is emitted while teardown is still saving
        // partial work. Only the following durable DONE confirms the stop.
        if (event.metadata?.status === "cancelled") return;
        // Pre-flight regenerate rejections never mutate server state, so we
        // roll back the optimistic POP_LAST_ASSISTANT/STREAM_START placeholder
        // to keep the transcript in sync with the server.
        if (
          reason === "regenerate_busy" ||
          reason === "regenerate_rejected" ||
          reason === "nothing_to_regenerate" ||
          reason === "start_turn_rejected"
        ) {
          const stash =
            pendingRegenerateRef.current.get(effectiveKey) ??
            pendingResendRef.current.get(effectiveKey);
          if (stash) {
            dispatch({
              type: "RESTORE_ASSISTANT",
              key: effectiveKey,
              message: stash,
            });
          }
        }
        pendingRegenerateRef.current.delete(effectiveKey);
        pendingResendRef.current.delete(effectiveKey);
        // start_turn_rejected happens before the server creates a turn or
        // user row. Other terminal errors are not causal proof that the user
        // row was persisted either; transcript reconciliation uses the
        // client_submission_id stored on that row.
        pendingSubmissionIdsRef.current.delete(effectiveKey);
        const status = String(
          (event.metadata as { status?: string } | undefined)?.status ||
            "failed",
        );
        dispatch({
          type: "STREAM_END",
          key: effectiveKey,
          status: status as SessionRuntimeStatus,
          turnId: event.turn_id || null,
          submissionFailed: submissionRejected,
        });
      }
    },
    [
      dispatch,
      loadSessionRef,
      moveRunner,
      pendingRegenerateRef,
      pendingResendRef,
      pendingSubmissionIdsRef,
      restoreCancellation,
      runnersRef,
      runtimeGeneration,
      runtimeTimers,
      stateRef,
    ],
  );

  const ensureRunner = useCallback(
    (key: string) => {
      const existing = runnersRef.current.get(key);
      if (existing) {
        const session = stateRef.current.sessions[key];
        if (session) {
          existing.client.setResumeState(session.activeTurnId, session.lastSeq);
        }
        if (!existing.client.connected) existing.client.connect();
        return existing;
      }
      const generation = runtimeGeneration.current;
      const record: {
        key: string;
        client: UnifiedTurnClient;
        replyCommand?: { fingerprint: string; commandId: string };
        startDispatched?: boolean;
        workspace?: string;
        cancellation?: TurnCancellation;
      } = {
        key,
        workspace: stateRef.current.sessions[key]?.workspaceId || activeWorkspaceId(),
        client: new UnifiedTurnClient(
          (event) => {
            if (generation === runtimeGeneration.current) handleRunnerEvent(record.key, event);
          },
          () => {
            if (generation !== runtimeGeneration.current) return;
            const session = stateRef.current.sessions[record.key];
            if (session?.isStreaming) {
              if (
                hasPendingAskUserInMessages(
                  session.messages,
                  session.activeTurnId,
                )
              ) {
                return;
              }
              dispatch({
                type: "STREAM_END",
                key: record.key,
                status: "failed",
                errorMessage: i18n.t("Connection lost while generating. Please retry your message."),
              });
              // Surface the disconnect to the user. The WS client already
              // logs to console — we add a toast so non-debugging users
              // don't see streaming silently flatline.
              notify(
                i18n.t(
                  "Connection lost while generating. Please retry your message.",
                ),
                {
                  tone: "error",
                  // Sticky: a dropped turn leaves a half-written reply on
                  // screen, and the only way forward is this button.
                  action: {
                    label: i18n.t("Retry"),
                    onClick: () => {
                      requestChatRetry();
                    },
                  },
                },
              );
            }
          },
          (connectionState) => {
            if (generation === runtimeGeneration.current) {
              dispatch({ type: "CONNECTION_STATE", key: record.key, state: connectionState });
            }
          },
        ),
      };
      runnersRef.current.set(key, record);
      const session = stateRef.current.sessions[key];
      if (session?.sessionId) {
        record.client.setSessionId?.(session.sessionId);
      }
      if (session?.activeTurnId) {
        record.client.setResumeState(session.activeTurnId, session.lastSeq);
      }
      record.client.connect();
      if (session?.activeTurnId) restoreCancellation(key, session.activeTurnId);
      return record;
    },
    [dispatch, handleRunnerEvent, restoreCancellation, runnersRef, runtimeGeneration, stateRef],
  );

  const sendThroughRunner = useCallback(
    function dispatchToRunner(
      key: string,
      msg: ChatMessage | ClientCommand,
      options: { awaitAck?: boolean; attempt?: number } = {},
    ): Promise<boolean> {
      const attempt = options.attempt ?? 0;
      if (attempt > 0 && !stateRef.current.sessions[key]?.isStreaming) {
        return Promise.resolve(false);
      }
      const runner = ensureRunner(key);
      // The transport owns reconnection and queues durable replies. Local
      // connection retries must not end this already-running turn (#1648).
      if (options.awaitAck) {
        return runner.client.sendAwaitingAck(msg as ClientCommand);
      }
      if (!runner.client.connected) {
        if (attempt >= SUBMIT_CONNECT_RETRY_LIMIT) {
          console.error("WebSocket failed to connect after retries");
          dispatch({
            type: "STREAM_END",
            key,
            status: "failed",
            errorMessage: i18n.t(
              "Couldn't reach the server. Please check your connection and retry.",
            ),
            // The start_turn command never left this tab — mark the turn
            // as an unsent submission rather than a failed assistant
            // reply (#1594).
            submissionFailed: true,
          });
          // Surfaces the dead-after-N-retries case (different code path
          // from the close-while-streaming handler above). Same user
          // mental model, so same toast copy.
          notify(
            i18n.t(
              "Couldn't reach the server. Please check your connection and retry.",
            ),
            {
              tone: "error",
              // The submission is already parked with its client_submission_id;
              // the action resends that same id, so the server de-dupes.
              action: {
                label: i18n.t("Retry"),
                onClick: () => {
                  requestChatRetry();
                },
              },
            },
          );
          return Promise.resolve(false);
        }
        return new Promise<boolean>((resolve) => {
          runtimeTimers.schedule(() => {
            resolve(
              dispatchToRunner(key, msg, { ...options, attempt: attempt + 1 }),
            );
          }, SUBMIT_CONNECT_RETRY_INTERVAL_MS, () => resolve(false));
        });
      }
      if (msg.type === "start_turn" || msg.type === "regenerate") runner.startDispatched = true;
      runner.client.send(msg);
      return Promise.resolve(true);
    },
    [dispatch, ensureRunner, runtimeTimers, stateRef],
  );

  const cancelStreamingTurn = useCallback(async () => {
    const currentState = stateRef.current;
    const key = currentState.selectedKey;
    const session = key ? currentState.sessions[key] : undefined;
    if (!key || !session || (!session.isStreaming && !session.activeTurnId)) return;
    const runner = runnersRef.current.get(key);
    if (!session.activeTurnId && !runner?.startDispatched) {
      // No start command left this tab. Retain the durable unsent message;
      // queued connection retries see isStreaming=false and cannot send it.
      runner?.client.disconnect();
      runnersRef.current.delete(key);
      pendingSubmissionIdsRef.current.delete(key);
      dispatch({ type: "STREAM_END", key, status: "failed", submissionFailed: true });
      return;
    }
    ensureRunner(key);
    // Keep the subscription and partial answer until the server's terminal
    // event. Before admission arrives, bind this intent to its eventual ID.
    restoreCancellation(key, session.activeTurnId, true);
  }, [
    dispatch,
    ensureRunner,
    pendingSubmissionIdsRef,
    restoreCancellation,
    runnersRef,
    stateRef,
  ]);

  const submitUserReply = useCallback(
    async (
      reply:
        | string
        | {
            text?: string;
            answers?: Array<{ questionId: string; text: string }>;
          },
      targetKey?: string,
    ): Promise<boolean> => {
      const currentState = stateRef.current;
      const key = sendTargetKey(currentState, targetKey);
      if (!key) return false;
      const session = currentState.sessions[key];
      const turnId = session?.activeTurnId;
      const pendingAskUser = session
        ? hasPendingAskUserInMessages(session.messages, turnId)
        : false;
      // Only meaningful while a turn is live. A paused ask_user turn can be
      // silent long enough for the socket to reconnect, so allow submission
      // whenever the unresolved card and active turn id are still present.
      if (!session || !turnId || (!session.isStreaming && !pendingAskUser)) {
        return false;
      }
      const message: import("@/features/chat/model/protocol").SubmitUserReplyMessage =
        {
          type: "submit_user_reply",
          turn_id: turnId,
        };
      if (typeof reply === "string") {
        message.text = reply;
      } else {
        if (typeof reply.text === "string") message.text = reply.text;
        if (Array.isArray(reply.answers)) message.answers = reply.answers;
      }
      const runner = ensureRunner(key);
      const fingerprint = JSON.stringify([
        message, pendingAskUserKeyInMessages(session.messages, turnId),
      ]);
      // Retrying an unconfirmed answer reuses its idempotency key. The server
      // may already have accepted it even if its ACK was lost (#1648).
      const commandId = runner.replyCommand?.fingerprint === fingerprint
        ? runner.replyCommand.commandId
        : newCommandId();
      runner.replyCommand = { fingerprint, commandId };
      message.command_id = commandId;
      return sendThroughRunner(key, message, { awaitAck: true });
    },
    [ensureRunner, sendThroughRunner, stateRef],
  );

  // Idle recovery: if a streaming session receives no events for the
  // configured window (default 180s, set in Settings > Network), re-subscribe
  // from the last sequence. A quiet stream is not terminal: long research
  // calls can emit nothing for minutes, while a dropped browser connection
  // leaves the backend turn alive with replayable events.
  useEffect(() => {
    const CHECK_INTERVAL_MS = 10_000;

    const timer = setInterval(() => {
      const timeoutSeconds = readStoredChatResponseTimeout();
      const idleTimeoutMs = timeoutSeconds * 1000;
      const current = stateRef.current;
      for (const [key, session] of Object.entries(current.sessions)) {
        const decision = decideIdleTurnRecovery({
          isStreaming: session.isStreaming,
          hasPendingUserInput: hasPendingAskUserInMessages(
            session.messages,
            session.activeTurnId,
          ),
          activeTurnId: session.activeTurnId,
          lastSeq: session.lastSeq,
          updatedAt: session.updatedAt,
          now: Date.now(),
          idleTimeoutMs,
        });
        if (decision.kind === "none") continue;

        if (decision.kind === "resubscribe") {
          // Avoid retrying on every watchdog tick while the re-subscription is
          // opening. The next event will replace this timestamp naturally.
          dispatch({ type: "STREAM_TOUCH", key });
          sendThroughRunner(key, decision.message);
          continue;
        }

        // A local timeout cannot invent a terminal state. Mark the session as
        // observed so the runtime/session reconciliation path can query the
        // authoritative turn once the server supplies its id.
        dispatch({ type: "STREAM_TOUCH", key });
      }
    }, CHECK_INTERVAL_MS);

    return () => clearInterval(timer);
  }, [dispatch, sendThroughRunner, stateRef]);

  // R73 P0-5: Wire browser visibility + network online/offline events into TurnRuntimeClient.
  useEffect(() => {
    if (typeof window === "undefined" || typeof document === "undefined") return;
    const onVisibility = () => {
      const visible = !document.hidden;
      for (const runner of runnersRef.current.values()) {
        runner.client.setPageVisible?.(visible);
      }
    };
    const onOnline = () => {
      for (const runner of runnersRef.current.values()) {
        if (!runner.client.connected) {
          runner.client.manualRetry?.({ force: true });
        }
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("online", onOnline);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("online", onOnline);
    };
  }, [runnersRef]);

  return {
    moveRunner,
    restoreCancellation,
    handleRunnerEvent,
    ensureRunner,
    sendThroughRunner,
    cancelStreamingTurn,
    submitUserReply,
  };
}
