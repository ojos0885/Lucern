"use client";

import { useCallback, useMemo } from "react";
import { preloadRichMarkdownRenderer } from "@/components/common/preload-rich-markdown";
import i18n from "i18next";
import type { PedagogyTurnClientConfig } from "@/contracts/generated/turn-protocol";
import { newCommandId } from "@/contracts/parse/turn-command";
import { readStoredResponseLanguage } from "@/context/app-shell-storage";
import { readDataSaverMode } from "@/shared/storage/data-saver";
import { buildStartTurnInput } from "@/features/chat/controllers/buildStartTurnInput";
import type { ChatMessage } from "@/features/chat/model/protocol";
import {
  canRegenerateVisibleTail,
  decideFailedTurnReplay,
  isFailedTurnVisible,
} from "@/lib/chat-resend";
import { requestChatRetry } from "@/lib/chat-retry-bridge";
import {
  clearFailedSubmission,
  readFailedSubmissions,
  storeFailedSubmission,
  type FailedSubmissionRecord,
} from "@/lib/failed-submissions";
import {
  buildVisiblePath,
  persistedBranchSelections,
  selectChildBranch,
  tipMessageId,
} from "@/lib/message-branches";
import { notify } from "@/lib/notifications";
import { nextOptimisticId, resolvePersistedMessage } from "@/lib/optimistic-id";
import { randomUuid } from "@/lib/random-uuid";
import {
  normalizeReadingMaterialId,
  normalizeReadingMaterialRevision,
  readingTurnFields,
} from "@/lib/reading-turn-state";
import {
  deleteMessage,
  getSession,
  replaceSubmission,
  supportsSubmissionReplacement,
  updateBranchSelection,
  type DeleteMessageResult,
} from "@/lib/session-api";
import { notifySessionsChanged } from "@/lib/session-events";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import {
  createSessionEntry,
  draftFailedSubmissionKey,
  sendTargetKey,
  withCurrentGenerationSettings,
} from "./reducer";
import {
  emptyResourceSelection,
  type AdapterDispatch,
  type AdapterRuntimeRefs,
  type HistoryReferencePayload,
  type MemoryReferencePayload,
  type MessageAttachment,
  type MessageItem,
  type MessageRequestSnapshot,
  type NotebookReferencePayload,
  type OutgoingAttachment,
  type QuestionNotebookReferencePayload,
  type QueuedMessage,
  type ReadingSelectionSnapshot,
  type RunnerRecord,
  type SendMessageOptions,
  type SendThroughRunnerFn,
} from "./types";

export interface UseChatTurnActionsParams {
  dispatch: AdapterDispatch;
  refs: AdapterRuntimeRefs;
  makeDraftKey: () => string;
  ensureRunner: (key: string) => RunnerRecord;
  sendThroughRunner: SendThroughRunnerFn;
  loadSession: (
    sessionId: string,
    options?: { revalidate?: boolean },
  ) => Promise<MessageItem[] | undefined>;
}

export function useChatTurnActions({
  dispatch,
  refs,
  makeDraftKey,
  ensureRunner,
  sendThroughRunner,
  loadSession,
}: UseChatTurnActionsParams) {
  const {
    stateRef,
    runtimeGeneration,
    runtimeTimers,
    runnersRef,
    pendingRegenerateRef,
    pendingResendRef,
    pendingSubmissionIdsRef,
    resolvingResendRef,
    loadSessionRef,
  } = refs;

  const sendMessage = useCallback(
    async (
      content: string,
      attachments?: OutgoingAttachment[],
      config?: Record<string, unknown>,
      notebookReferences?: NotebookReferencePayload[],
      historyReferences?: HistoryReferencePayload,
      options?: SendMessageOptions,
      questionNotebookReferences?: QuestionNotebookReferencePayload,
      persona?: string,
      memoryReferences?: MemoryReferencePayload,
    ) => {
      void preloadRichMarkdownRenderer().catch(() => { /* Retried when the renderer mounts. */ });
      const generation = runtimeGeneration.current;
      const msgAttachments = attachments?.map((a) => ({
        type: a.type,
        filename: a.filename,
        base64: a.base64,
        url: a.url,
        mime_type: a.mime_type,
      }));
      const currentState = stateRef.current;
      let key = sendTargetKey(currentState, options?.targetKey);
      if (options?.targetKey && !key) return false;
      if (!key) {
        key = makeDraftKey();
        dispatch({ type: "NEW_SESSION", key });
      }
      const session = currentState.sessions[key] ?? createSessionEntry(key);
      const replaySnapshot = options?.requestSnapshotOverride;
      const exactReplay = Boolean(replaySnapshot);
      const effectiveCapability =
        exactReplay ? (replaySnapshot?.capability ?? null) :
        replaySnapshot?.capability ??
        options?.capability ??
        session.activeCapability;
      const capabilityOnce = replaySnapshot
        ? replaySnapshot.capabilityOnce === true
        : Boolean(options?.capability);
      const effectiveWorkspaceMode =
        exactReplay ? (replaySnapshot?.workspaceMode ?? null) :
        replaySnapshot?.workspaceMode ?? session.workspaceMode;
      const effectiveTools =
        replaySnapshot?.enabledTools ?? options?.enabledTools ?? session.enabledTools;
      const effectiveKnowledgeBases =
        replaySnapshot?.knowledgeBases ?? session.knowledgeBases;
      const effectiveLLMSelection =
        exactReplay ? (replaySnapshot?.llmSelection ?? null) :
        replaySnapshot && "llmSelection" in replaySnapshot
          ? (replaySnapshot.llmSelection ?? null)
          : session.llmSelection;
      const effectiveMasteryPathId =
        exactReplay ? (replaySnapshot?.masteryPathId ?? null) :
        replaySnapshot?.masteryPathId ?? session.masteryPathId;
      const effectiveMasterySessionMode =
        exactReplay ? (replaySnapshot?.masterySessionMode ?? null) :
        replaySnapshot?.masterySessionMode ?? session.masterySessionMode;
      const effectiveLanguage =
        replaySnapshot?.language ??
        session.replyLanguageOverride ??
        readStoredResponseLanguage();
      // Persona resolution: replay snapshot wins; then an explicit per-call
      // persona (quiz follow-up surface); then the session-level preference.
      // Always a string — "" means Default / no persona.
      const effectivePersona =
        exactReplay ? (replaySnapshot?.persona ?? "") :
        replaySnapshot?.persona ?? persona ?? session.personaSelection ?? "";
      // Replays retain the original resource selection, including one-turn choices.
      const effectiveResources =
        exactReplay ? (replaySnapshot?.resourceSelection ?? emptyResourceSelection()) :
        replaySnapshot?.resourceSelection ?? session.resourceSelection ?? emptyResourceSelection();
      // Create mode: a replay restates the exact kind it ran with (the chip
      // may have been removed, or the session moved on, since); a live turn
      // sends the session's current choice.
      const effectiveCreateTarget =
        exactReplay ? (replaySnapshot?.createTarget ?? null) :
        replaySnapshot?.createTarget ?? session.createTarget ?? null;
      const effectiveMemoryReferences =
        exactReplay ? replaySnapshot?.memoryReferences :
        replaySnapshot?.memoryReferences ?? memoryReferences;
      const effectiveBookReferences =
        exactReplay ? replaySnapshot?.bookReferences :
        replaySnapshot?.bookReferences ?? options?.bookReferences;
      const effectiveReadingReferences =
        exactReplay ? replaySnapshot?.readingReferences :
        replaySnapshot?.readingReferences ?? options?.readingReferences;
      const effectiveAttachments =
        replaySnapshot?.attachments?.map((a) => ({
          type: a.type,
          filename: a.filename,
          base64: a.base64,
          url: a.url,
          mime_type: a.mime_type,
        })) ?? (exactReplay ? undefined : msgAttachments);
      const effectiveConfig = exactReplay ? replaySnapshot?.config : config ?? replaySnapshot?.config;
      const effectiveNotebookReferences =
        exactReplay ? replaySnapshot?.notebookReferences :
        replaySnapshot?.notebookReferences ?? notebookReferences;
      const effectiveHistoryReferences =
        exactReplay ? replaySnapshot?.historyReferences :
        replaySnapshot?.historyReferences ?? historyReferences;
      const effectiveQuestionNotebookReferences =
        exactReplay ? replaySnapshot?.questionNotebookReferences :
        replaySnapshot?.questionNotebookReferences ??
        questionNotebookReferences;
      const liveReadingFields = exactReplay ? {} : readingTurnFields(effectiveWorkspaceMode);
      const replaySelection = replaySnapshot?.readingSelection;
      const effectiveReadingTurnFields = exactReplay
        ? (replaySnapshot?.readingTurnFields ?? (replaySnapshot?.readingMaterialId
          ? {
              reading_material_id: replaySnapshot.readingMaterialId,
              ...(replaySnapshot.readingMaterialRevision
                ? { reading_material_revision: replaySnapshot.readingMaterialRevision }
                : {}),
              ...(replaySelection
                ? { reading_viewport: { selection: replaySelection.quote,
                    locator: replaySelection.locator } }
                : {}),
            }
          : {}))
        : replaySnapshot?.readingMaterialId
        ? {
            reading_material_id: replaySnapshot.readingMaterialId,
            ...(replaySnapshot.readingMaterialRevision
              ? {
                  reading_material_revision:
                    replaySnapshot.readingMaterialRevision,
                }
              : {}),
            // A regenerate answers the same passage, not whatever the reader
            // happens to have selected now.
            ...(replaySelection
              ? {
                  reading_viewport: {
                    selection: replaySelection.quote,
                    ...(replaySelection.locator
                      ? { locator: replaySelection.locator }
                      : {}),
                  },
                }
              : {}),
          }
        : liveReadingFields;
      const liveViewport = liveReadingFields.reading_viewport;
      const effectiveReadingSelection: ReadingSelectionSnapshot | undefined =
        replaySelection ??
        (liveReadingFields.reading_material_id && liveViewport?.selection
          ? {
              quote: liveViewport.selection,
              locator: liveViewport.locator ?? 0,
            }
          : undefined);
      const effectiveReadingMaterialId =
        effectiveReadingTurnFields.reading_material_id;
      const effectiveReadingMaterialRevision =
        effectiveReadingTurnFields.reading_material_revision;
      const effectiveTimedMediaId = replaySnapshot?.timedMediaId;
      const effectiveWatchingTurnFields = replaySnapshot?.watchingTurnFields ??
        (effectiveTimedMediaId ? { timed_media_id: effectiveTimedMediaId } : {});
      // The bubble names who it was handed to, as the stored snapshot will.
      const effectivePedagogyTurn =
        exactReplay ? replaySnapshot?.pedagogyTurn :
        replaySnapshot?.pedagogyTurn ?? options?.pedagogyTurn;
      const snapshotConfig =
        session.answerBy && effectiveConfig?.answer_by === undefined
          ? { ...(effectiveConfig ?? {}), answer_by: session.answerBy }
          : effectiveConfig;
      const requestSnapshot: MessageRequestSnapshot = replaySnapshot ? { ...replaySnapshot } : {
        resourceSelection: {skills:[...effectiveResources.skills],mcp:[...effectiveResources.mcp]},
        content,
        capability: effectiveCapability,
        workspaceMode: effectiveWorkspaceMode,
        workspaceId: session.workspaceId ?? null,
        courseId: session.courseId.trim() || null,
        replyLanguageOverride: session.replyLanguageOverride ?? null,
        enabledTools: [...effectiveTools],
        knowledgeBases: [...effectiveKnowledgeBases],
        language: effectiveLanguage,
        ...(effectiveAttachments?.length
          ? { attachments: effectiveAttachments }
          : {}),
        ...(snapshotConfig && Object.keys(snapshotConfig).length > 0
          ? { config: snapshotConfig }
          : {}),
        ...(effectiveNotebookReferences?.length
          ? { notebookReferences: effectiveNotebookReferences }
          : {}),
        ...(effectiveHistoryReferences?.length
          ? { historyReferences: [...effectiveHistoryReferences] }
          : {}),
        ...(effectiveQuestionNotebookReferences?.length
          ? {
              questionNotebookReferences: [
                ...effectiveQuestionNotebookReferences,
              ],
            }
          : {}),
        ...(effectiveBookReferences?.length
          ? { bookReferences: effectiveBookReferences }
          : {}),
        ...(effectiveReadingReferences?.length
          ? { readingReferences: effectiveReadingReferences }
          : {}),
        ...(effectiveMasteryPathId
          ? { masteryPathId: effectiveMasteryPathId }
          : {}),
        ...(effectiveMasterySessionMode
          ? { masterySessionMode: effectiveMasterySessionMode }
          : {}),
        ...(options?.masteryAnswer ? { masteryAnswer: options.masteryAnswer } : {}),
        ...(options?.noteGeneration ? { noteGeneration: options.noteGeneration } : {}),
        ...(options?.masterySkip ? { masterySkip: options.masterySkip } : {}),
        ...(effectivePersona ? { persona: effectivePersona } : {}),
        ...(effectiveCreateTarget ? { createTarget: effectiveCreateTarget } : {}),
        ...(effectiveMemoryReferences?.length
          ? { memoryReferences: [...effectiveMemoryReferences] }
          : {}),
        ...(effectiveLLMSelection
          ? { llmSelection: effectiveLLMSelection }
          : {}),
        ...(effectiveReadingMaterialId
          ? { readingMaterialId: effectiveReadingMaterialId }
          : {}),
        ...(effectiveReadingMaterialId && effectiveReadingMaterialRevision
          ? { readingMaterialRevision: effectiveReadingMaterialRevision }
          : {}),
        ...(effectiveReadingSelection
          ? { readingSelection: effectiveReadingSelection }
          : {}),
        ...(Object.keys(effectiveReadingTurnFields).length
          ? { readingTurnFields: effectiveReadingTurnFields }
          : {}),
        ...(capabilityOnce ? { capabilityOnce: true } : {}),
        ...(effectiveTimedMediaId
          ? { timedMediaId: effectiveTimedMediaId }
          : {}),
        ...(Object.keys(effectiveWatchingTurnFields).length
          ? { watchingTurnFields: effectiveWatchingTurnFields }
          : {}),
        ...(effectivePedagogyTurn !== undefined
          ? { pedagogyTurn: effectivePedagogyTurn }
          : {}),
      };
      // Default the new message's parent to the tip of the currently-
      // visible path so the local chat tree stays connected during
      // streaming. The wire-level ``parent_message_id`` is computed
      // separately further down: only persisted (positive) ids or an
      // explicit ``null`` (root edit) are sent — optimistic negative ids
      // would be meaningless to the server.
      const visible = buildVisiblePath(
        session.messages,
        session.selectedBranches,
      ).messages;
      const tipId = tipMessageId(visible);
      const localParentId =
        options?.parentMessageId !== undefined
          ? options.parentMessageId
          : tipId;
      const wireParentId: number | null | undefined =
        options?.parentMessageId !== undefined
          ? options.parentMessageId
          : tipId !== null && tipId > 0
            ? tipId
            : undefined;
      const trackNewSubmission =
        options?.displayUserMessage !== false &&
        !options?.masteryAnswer &&
        !options?.masterySkip &&
        (content.trim() !== "" || Boolean(effectiveAttachments?.length));
      const submissionId = options?.retrySubmissionId ??
        (trackNewSubmission ? randomUuid() : undefined);
      const persistSubmission = Boolean(submissionId) &&
        (trackNewSubmission || Boolean(options?.retrySubmissionId));
      const replacesSubmissionId = options?.replacesSubmissionId ?? replaySnapshot?.replacesSubmissionId;
      if (replacesSubmissionId && !(await supportsSubmissionReplacement())) return false;
      if (generation !== runtimeGeneration.current) return false;
      const showSubmission = () => {
        if (options?.displayUserMessage !== false) {
        dispatch({
          type: "ADD_USER_MSG",
          key,
          content,
          capability: effectiveCapability,
          attachments: effectiveAttachments,
          requestSnapshot,
          parentMessageId: localParentId,
          failedSubmissionId: submissionId,
        });
        }
        dispatch({
          type: "STREAM_START",
          key,
          startedAt: Date.now() / 1000,
          capability: effectiveCapability,
          readingWorkspaceId: effectiveReadingTurnFields.reading_workspace_id ?? null,
          readingMaterialId: effectiveReadingMaterialId ?? null,
        });
      };
      const {
        _persist_user_message: legacyPersistUserMessage,
        _course_id: _legacyCourseId,
        followup_question_context: followupQuestionContext,
        selection_tutor_context: selectionTutorContext,
        subagent_consult_budget: subagentConsultBudget,
        consult_partner_id: consultPartnerId,
        partner_discussion_group_id: partnerDiscussionGroupId,
        answer_by: answerBy,
        auto_route: autoRoute,
        pedagogy_turn: configPedagogyTurn,
        ...finalTurnConfig
      } = effectiveConfig ?? {};
      const resolvedTurnConfig: Record<string, unknown> =
        !exactReplay && readDataSaverMode() && finalTurnConfig.data_saver_mode === undefined
          ? { ...finalTurnConfig, data_saver_mode: true }
          : finalTurnConfig;
      const resolvedPedagogyTurn =
        effectivePedagogyTurn !== undefined
          ? effectivePedagogyTurn
          : configPedagogyTurn && typeof configPedagogyTurn === "object"
            ? (configPedagogyTurn as PedagogyTurnClientConfig)
            : undefined;
      const persistUserMessage =
        options?.persistUserMessage === false ||
        legacyPersistUserMessage === false
          ? false
          : undefined;
      // Capture the complete command before persisting or displaying its snapshot.
      const submissionStorageKey = session.sessionId ?? draftFailedSubmissionKey();
      if (submissionId) {
        pendingSubmissionIdsRef.current.set(key, {
          storageKey: submissionStorageKey,
          submissionId,
          visibleSubmissionIds: [
            ...session.messages
              .map((message) => message.failedSubmissionId)
              .filter((id): id is string => Boolean(id)),
            submissionId,
          ],
        });
      }
      let command = buildStartTurnInput({
        content,
        clientSubmissionId: submissionId,
        tools: effectiveTools,
        capability: effectiveCapability,
        workspaceMode: effectiveWorkspaceMode ?? "",
        knowledgeBases: effectiveKnowledgeBases,
        skills: effectiveResources.skills,
        mcp: effectiveResources.mcp,
        sessionId: session.sessionId,
        // Existing sessions inherit server ownership; new drafts declare it once.
        ...(!session.sessionId ? {
          workspaceId: exactReplay
            ? (replaySnapshot?.workspaceId ?? null)
            : (session.workspaceId ?? null),
        } : {}),
        courseId: exactReplay
          ? (replaySnapshot?.courseId ?? null)
          : (session.courseId.trim() || null),
        persistUserMessage,
        followupQuestionContext:
          followupQuestionContext && typeof followupQuestionContext === "object"
            ? (followupQuestionContext as Record<string, unknown>)
            : null,
        selectionTutorContext:
          selectionTutorContext && typeof selectionTutorContext === "object"
            ? (selectionTutorContext as Record<string, unknown>)
            : null,
        consultPartnerId: typeof consultPartnerId === "string" ? consultPartnerId : null,
        partnerDiscussionGroupId: typeof partnerDiscussionGroupId === "string" ? partnerDiscussionGroupId : null,
        // A replay restates the answerer it ran with; a new turn goes to
        // whoever this conversation is handed to now.
        answerBy: typeof answerBy === "string"
          ? answerBy
          : exactReplay ? null : session.answerBy,
        subagentConsultBudget:
          typeof subagentConsultBudget === "number"
            ? subagentConsultBudget
            : null,
        autoRoute: typeof autoRoute === "boolean" ? autoRoute : null,
        capabilityOnce,
        attachments: effectiveAttachments,
        language: effectiveLanguage,
        // A draft has no session to PATCH yet. Persist its selector with the
        // first turn; existing sessions use their server-side preference.
        ...(!session.sessionId && (exactReplay
          ? replaySnapshot?.replyLanguageOverride
          : session.replyLanguageOverride)
          ? { replyLanguageOverride: exactReplay
              ? replaySnapshot?.replyLanguageOverride
              : session.replyLanguageOverride }
          : {}),
        notebookReferences: effectiveNotebookReferences,
        historyReferences: effectiveHistoryReferences,
        questionNotebookReferences: effectiveQuestionNotebookReferences,
        bookReferences: effectiveBookReferences,
        readingReferences: effectiveReadingReferences,
        masteryPathId: effectiveMasteryPathId || null,
        masterySessionMode: effectiveMasterySessionMode || null,
        // A note companion's conversation stays bound to its page for every
        // turn, regenerations included: the binding is the session's, not the
        // request's.
        noteDocumentId: session.noteDocumentId || null,
        // Always sent, string or null — the wire contract for create mode.
        createTarget: effectiveCreateTarget,
        noteGeneration: options?.noteGeneration ?? replaySnapshot?.noteGeneration ?? null,
        masteryAnswer: options?.masteryAnswer ?? replaySnapshot?.masteryAnswer ?? null,
        masterySkip: options?.masterySkip ?? replaySnapshot?.masterySkip ?? null,
        // Immersive reading. Gated on the stable workspace mode as well as on
        // an open document: the reader outlives action switches and new
        // sessions, so Home must never inherit its source context.
        // Read from a module cell rather than context state so scrolling the
        // reader never re-renders the chat.
        readingWorkspaceId:
          effectiveReadingTurnFields.reading_workspace_id ?? null,
        readingMaterialId:
          effectiveReadingTurnFields.reading_material_id ?? null,
        readingMaterialRevision:
          effectiveReadingTurnFields.reading_material_revision ?? null,
        readingViewport: effectiveReadingTurnFields.reading_viewport ?? null,
        timedMediaId: effectiveTimedMediaId ?? null,
        timedMediaViewport: null,
        // Always sent (possibly ""): an explicit key is the backend's signal
        // to persist the value into session.preferences — "" clears back to
        // Default. Omitting the key would make the backend fall back to the
        // stored preference, so a clear could never propagate.
        persona: effectivePersona,
        memoryReferences: effectiveMemoryReferences,
        llmSelection: effectiveLLMSelection,
        capabilityConfig: resolvedTurnConfig,
        // Send ``parent_message_id`` only when we have a real (positive)
        // server id to chain under, or when the caller explicitly pinned
        // a parent (incl. ``null`` for editing the session's first
        // message). When the visible tip is still an optimistic
        // negative id, omit the key and let the backend auto-append to
        // the latest persisted row.
        parentMessageId: wireParentId,
        ...(resolvedPedagogyTurn !== undefined
          ? { pedagogyTurn: resolvedPedagogyTurn }
          : {}),
        });
      const originalRequest = replaySnapshot?.submissionRequest;
      if (!replacesSubmissionId && submissionId &&
          originalRequest?.client_submission_id === submissionId) {
        // Only the assigned session can change; it is excluded from the
        // server's submission digest. Preserve even omitted/null fields.
        command = { ...originalRequest,
          session_id: session.sessionId ?? originalRequest.session_id,
        } as typeof command;
      }
      requestSnapshot.submissionRequest = { ...command };
      if (!replacesSubmissionId) showSubmission();
      // Persist before attempting the socket, including a first turn that
      // has no server session yet. Replays reuse their original identity.
      if (persistSubmission && submissionId && !replacesSubmissionId) {
        const saved = storeFailedSubmission(submissionStorageKey, {
          content, capability: effectiveCapability, requestSnapshot, submissionId,
        });
        dispatch({ type: "SET_SUBMISSION_PERSISTENCE", key, submissionId, saved: saved !== null });
        if (!saved) {
          notify(i18n.t(
            "This unsent message could not be saved in your browser. Copy it before leaving this page.",
          ), { tone: "error", durationMs: 10_000 });
        }
      }
      if (replacesSubmissionId && submissionId) {
        command = (replaySnapshot?.replacementRequest ?? command) as typeof command;
        requestSnapshot.replacesSubmissionId = replacesSubmissionId;
        requestSnapshot.replacementRootSubmissionId = options?.replacementRootSubmissionId ??
          replaySnapshot?.replacementRootSubmissionId ?? replacesSubmissionId;
        requestSnapshot.replacementRequest = { ...command };
        // Save the edit and its identity before fencing the original. A lost
        // HTTP receipt then retries the same native reservation after reload.
        if (!storeFailedSubmission(submissionStorageKey, {
          content, capability: effectiveCapability, requestSnapshot, submissionId,
        })) return false;
        const durable = readFailedSubmissions(submissionStorageKey).find((record) => record.submissionId === submissionId);
        if (!durable || durable.retryRequiresReview || JSON.stringify(durable.requestSnapshot) !== JSON.stringify(requestSnapshot)) {
          notify(i18n.t("This unsent message could not be saved in your browser. Copy it before leaving this page."), { tone: "error" });
          return false;
        }
        try {
          const receipt = await replaceSubmission(replacesSubmissionId, { ...command });
          if (generation !== runtimeGeneration.current) return true;
          command.session_id = receipt.session_id;
          // The server receipt, not transcript absence, authorizes retirement
          // of the superseded local copy. The new durable record already exists.
          clearFailedSubmission(submissionStorageKey, replacesSubmissionId);
          if (options?.replacedMessageId != null) {
            const replaced = session.messages.find((message) => message.id === options.replacedMessageId);
            if (replaced?.failedSubmissionId) dispatch({ type: "DISCARD_FAILED_SUBMISSION", key,
              messageId: options.replacedMessageId, submissionId: replaced.failedSubmissionId });
          }
          showSubmission();
          // HTTP acknowledged native admission. Subscribe/replay the same
          // turn; never send another start command for this edit.
          ensureRunner(key).client.send({ type: "subscribe_turn", turn_id: receipt.turn.id, after_seq: 0 });
          return true;
        } catch {
          pendingSubmissionIdsRef.current.delete(key);
          return false;
        }
      }
      return sendThroughRunner(key, command);
    },
    [
      dispatch,
      ensureRunner,
      makeDraftKey,
      pendingSubmissionIdsRef,
      runtimeGeneration,
      sendThroughRunner,
      stateRef,
    ],
  );

  const regenerateLastMessage = useCallback((replaySnapshot = false, confirmedUser?: MessageItem) => {
    const currentState = stateRef.current;
    const key = currentState.selectedKey;
    if (!key) return;
    const session = currentState.sessions[key];
    if (!session || !session.sessionId) return;
    if (session.isStreaming) return;
    const visible = buildVisiblePath(
      session.messages,
      session.selectedBranches,
    ).messages;
    if (!canRegenerateVisibleTail(session.messages, session.selectedBranches, confirmedUser, visible)) return;
    // Legacy rows can have no parent pointers at all; buildVisiblePath then
    // walks only one root. The flat list is the honest transcript there.
    const linear = session.messages.every(
      (message) => message.parentMessageId == null,
    );
    const transcript = linear ? session.messages : visible;
    const lastUser = [...transcript]
      .reverse()
      .find((m) => m.role === "user");
    if (!lastUser) return;
    // Snapshot the trailing assistant (if any) so we can put it back when the
    // server rejects the request. We intentionally keep events/attachments so
    // the restored bubble round-trips identically.
    const lastMessage = transcript[transcript.length - 1];
    if (lastMessage && lastMessage.role === "assistant") {
      pendingRegenerateRef.current.set(key, { ...lastMessage });
    } else {
      pendingRegenerateRef.current.delete(key);
    }
    dispatch({ type: "POP_LAST_ASSISTANT", key });
    dispatch({
      type: "STREAM_START", key, startedAt: Date.now() / 1000,
      capability: lastUser.requestSnapshot?.capability ?? lastUser.capability ?? null,
    });
    sendThroughRunner(key, {
      type: "regenerate",
      session_id: session.sessionId,
      overrides: replaySnapshot
        ? {
            replay_snapshot: true,
            // The failed turn's context is replayed, but the model and the
            // reply language are the ones selected right now (#2105).
            llm_selection: session.llmSelection ?? null,
            language: session.replyLanguageOverride ?? readStoredResponseLanguage(),
          }
        : { language: readStoredResponseLanguage() },
    });
  }, [dispatch, pendingRegenerateRef, sendThroughRunner, stateRef]);

  const resendLastMessage = useCallback(async () => {
    const currentState = stateRef.current;
    const key = currentState.selectedKey;
    if (!key) return;
    const session = currentState.sessions[key];
    if (!session) return;
    if (!isFailedTurnVisible(
      session.messages,
      session.selectedBranches,
      session.status,
      session.isStreaming,
    )) return;
    const lastUser = [...session.messages]
      .reverse()
      .find((m) => m.role === "user" && m.requestSnapshot);
    if (!lastUser?.requestSnapshot) return;
    // Retry the failed tail as a new turn, keeping the existing optimistic
    // user row visible. An unconfirmed submission is replayed with its own
    // parameters: the server may already hold that submission id, and a
    // changed request would no longer match it (#2105).
    const retryUnsavedTail = () => {
      const live = stateRef.current;
      const liveSession = live.sessions[key];
      if (
        live.selectedKey !== key ||
        !liveSession ||
        !isFailedTurnVisible(
          liveSession.messages,
          liveSession.selectedBranches,
          liveSession.status,
          liveSession.isStreaming,
        )
      ) return;
      const liveLastUser = [...liveSession.messages]
        .reverse()
        .find((message) => message.role === "user" && message.requestSnapshot);
      if (!liveLastUser?.requestSnapshot) return;
      const lastMessage =
        liveSession.messages[liveSession.messages.length - 1];
      if (lastMessage?.role === "assistant") {
        pendingResendRef.current.set(key, { ...lastMessage });
      }
      // Remove the trailing failed assistant bubble so the new turn's
      // STREAM_START placeholder replaces it rather than stacking below.
      dispatch({ type: "POP_LAST_ASSISTANT", key });
      const snapshot = liveLastUser.requestSnapshot;
      void sendMessage(
        snapshot.content,
        undefined,
        undefined,
        undefined,
        undefined,
        {
          targetKey: key,
          displayUserMessage: false,
          requestSnapshotOverride: snapshot,
          retrySubmissionId: liveLastUser.failedSubmissionId,
          parentMessageId:
            typeof liveLastUser.parentMessageId === "number" &&
            liveLastUser.parentMessageId <= 0
              ? undefined
              : liveLastUser.parentMessageId,
        },
      ).then((sent) => {
        if (sent) return;
        const stash = pendingResendRef.current.get(key);
        pendingResendRef.current.delete(key);
        // A submission failure settles the tail itself (pops the
        // placeholder, flags the user row) — restoring the stash then
        // would resurrect an empty assistant bubble (#1594).
        const tail = stateRef.current.sessions[key]?.messages.at(-1);
        if (!stash || tail?.role === "user") return;
        dispatch({ type: "RESTORE_ASSISTANT", key, message: stash });
      });
    };
    // A draft has no server session to reconcile against — nothing was
    // persisted, so retry directly (#1594).
    if (!session.sessionId) {
      retryUnsavedTail();
      return;
    }
    // A dropped socket can hide a successfully persisted user row before its
    // DONE ids reach this tab. Query the server before deciding whether this
    // is a regenerate or a genuinely unsaved first attempt.
    if (resolvingResendRef.current.has(key)) return;
    resolvingResendRef.current.add(key);
    let remote: Awaited<ReturnType<typeof getSession>>;
    try {
      remote = await getSession(session.sessionId);
    } catch {
      notify(i18n.t("Couldn't reach the server. Please check your connection and retry."), {
        tone: "error",
      });
      return;
    } finally {
      resolvingResendRef.current.delete(key);
    }
    const live = stateRef.current;
    const liveSession = live.sessions[key];
    if (
      live.selectedKey !== key ||
      !liveSession ||
      !isFailedTurnVisible(
        liveSession.messages,
        liveSession.selectedBranches,
        liveSession.status,
        liveSession.isStreaming,
      )
    ) return;
    const liveLastUser = [...liveSession.messages]
      .reverse()
      .find((message) => message.role === "user" && message.requestSnapshot);
    if (!liveLastUser?.requestSnapshot) return;
    const decision = decideFailedTurnReplay(
      liveSession.messages,
      { ...liveLastUser, requestSnapshot: liveLastUser.requestSnapshot },
      remote,
    );
    if (decision.kind === "refresh") {
      void loadSessionRef.current?.(session.sessionId);
      return;
    }
    if (decision.kind === "reconcile_regenerate") {
      // Replay has verified the persisted user row. Install the assistant
      // placeholder first so RECONCILE_TURN remaps that pair, not the last
      // completed turn. Both actions run before the next React render.
      regenerateLastMessage(true, liveLastUser);
      dispatch({
        type: "RECONCILE_TURN",
        key,
        turnId: null,
        // Runtime storage can return PocketBase string IDs; the existing
        // reconciliation path preserves them despite its numeric legacy type.
        userMessageId: decision.userId as number,
        assistantMessageId: null,
      });
      if (liveLastUser.failedSubmissionId) {
        clearFailedSubmission(session.sessionId, liveLastUser.failedSubmissionId);
      }
      return;
    }
    if (decision.kind === "regenerate") {
      regenerateLastMessage(true);
      return;
    }
    // The first attempt failed before the user row reached storage.
    retryUnsavedTail();
  }, [
    dispatch,
    loadSessionRef,
    pendingResendRef,
    regenerateLastMessage,
    resolvingResendRef,
    sendMessage,
    stateRef,
  ]);

  const discardFailedSubmission = useCallback((messageId: number): boolean => {
    const currentState = stateRef.current;
    const key = currentState.selectedKey;
    const session = key ? currentState.sessions[key] : undefined;
    if (!key || !session || session.isStreaming) return false;
    const message = session.messages.find((item) => item.id === messageId);
    if (message?.role !== "user" || !message.failedSubmission || messageId >= 0 || !message.failedSubmissionId) return false;
    const storageKey = session.sessionId ?? draftFailedSubmissionKey();
    const rootId = message.requestSnapshot?.replacementRootSubmissionId ?? message.failedSubmissionId;
    const pendingEdits = readFailedSubmissions(storageKey, true).filter((record) => {
      const snapshot = record.requestSnapshot as MessageRequestSnapshot;
      return (snapshot?.replacementRootSubmissionId ?? snapshot?.replacesSubmissionId) === rootId;
    });
    for (const pendingEdit of pendingEdits) {
      if (pendingEdit.submissionId && !clearFailedSubmission(storageKey, pendingEdit.submissionId)) return false;
    }
    if (rootId !== message.failedSubmissionId && !clearFailedSubmission(storageKey, rootId)) return false;
    if (!clearFailedSubmission(storageKey, message.failedSubmissionId) && !message.failedSubmissionNotSaved) return false;
    dispatch({ type: "DISCARD_FAILED_SUBMISSION", key, messageId, submissionId: message.failedSubmissionId });
    return true;
  }, [dispatch, stateRef]);

  const editMessage = useCallback(
    async (messageId: number, newContent: string): Promise<boolean> => {
      const generation = runtimeGeneration.current;
      const trimmed = newContent.trim();
      if (!trimmed) return false;
      const currentState = stateRef.current;
      const key = currentState.selectedKey;
      if (!key) return false;
      const session = currentState.sessions[key];
      if (!session) return false;
      // Edits create a new branch via a fresh turn — block while one is
      // already running so we don't queue against an in-flight stream
      // (matches the delete-turn guard).
      if (session.isStreaming) return false;
      const local = session.messages.find((message) => message.id === messageId && message.role === "user");
      if (local?.failedSubmission && local.failedSubmissionId && local.requestSnapshot && !local.failedSubmissionNeedsReview) {
        if (!(await supportsSubmissionReplacement()) || generation !== runtimeGeneration.current) return false;
        const rootId = local.requestSnapshot.replacementRootSubmissionId ?? local.failedSubmissionId;
        const pending = readFailedSubmissions(session.sessionId ?? draftFailedSubmissionKey()).find((record) => {
          const snapshot = record.requestSnapshot as MessageRequestSnapshot;
          return (snapshot?.replacementRootSubmissionId ?? snapshot?.replacesSubmissionId) === rootId;
        });
        const sameEdit = pending?.content === trimmed;
        if (pending && !sameEdit) {
          const priorEdit = pending.requestSnapshot as MessageRequestSnapshot;
          if (!priorEdit.replacesSubmissionId || !priorEdit.replacementRequest) return false;
          try {
            // Before chaining another edit, resolve the uncertain predecessor.
            // It might never have reached the server, so replacing its ID alone
            // would leave the original delayed request free to be admitted.
            await replaceSubmission(priorEdit.replacesSubmissionId, priorEdit.replacementRequest);
            if (generation !== runtimeGeneration.current) return false;
          } catch { return false; }
        }
        const snapshot = { ...(sameEdit ? pending.requestSnapshot as MessageRequestSnapshot : local.requestSnapshot), content: trimmed };
        if (!sameEdit) {
          delete snapshot.replacementRequest;
          delete snapshot.replacesSubmissionId;
        }
        return sendMessage(trimmed, undefined, undefined, undefined, undefined, {
          targetKey: key,
          requestSnapshotOverride: snapshot,
          retrySubmissionId: sameEdit ? pending.submissionId : undefined,
          replacesSubmissionId: sameEdit ? (pending.requestSnapshot as MessageRequestSnapshot).replacesSubmissionId : pending?.submissionId ?? local.failedSubmissionId,
          replacementRootSubmissionId: rootId,
          replacedMessageId: messageId,
          parentMessageId: local.parentMessageId != null && local.parentMessageId > 0 ? local.parentMessageId : null,
        });
      }
      let original: MessageItem | undefined;
      try {
        original = await resolvePersistedMessage(
          session.messages,
          messageId,
          "user",
          async () =>
            session.sessionId
              ? await loadSession(session.sessionId)
              : undefined,
        );
      } catch {
        return false;
      }
      if (!original || generation !== runtimeGeneration.current) return false;
      const parentId = original.parentMessageId ?? null;
      return sendMessage(
        trimmed,
        original.attachments,
        undefined,
        undefined,
        undefined,
        { parentMessageId: parentId,
          targetKey: key,
          requestSnapshotOverride: (local?.requestSnapshot ?? original.requestSnapshot)
            ? withCurrentGenerationSettings(
                {
                  ...(local?.requestSnapshot ?? original.requestSnapshot)!,
                  content: trimmed,
                  // An edit is a new turn under the current settings; it does
                  // not inherit the failed submission's replacement identity.
                  replacesSubmissionId: undefined,
                  replacementRequest: undefined,
                },
                session,
              )
            : undefined },
        undefined,
        undefined,
        undefined,
      );
    },
    [loadSession, runtimeGeneration, sendMessage, stateRef],
  );

  const retryFailedSubmission = useCallback(async (messageId: number): Promise<boolean> => {
    const current = stateRef.current;
    const key = current.selectedKey;
    const session = key ? current.sessions[key] : undefined;
    const message = session?.messages.find((item) => item.id === messageId);
    if (!key || !session || session.isStreaming || !message?.failedSubmission ||
      !message.failedSubmissionId || !message.requestSnapshot || message.failedSubmissionNeedsReview) return false;
    if (message.requestSnapshot.replacesSubmissionId && !(await supportsSubmissionReplacement())) return false;
    const rootId = message.requestSnapshot.replacementRootSubmissionId ?? message.failedSubmissionId;
    const pending = readFailedSubmissions(session.sessionId ?? draftFailedSubmissionKey()).find((record) => {
      const snapshot = record.requestSnapshot as MessageRequestSnapshot;
      return (snapshot?.replacementRootSubmissionId ?? snapshot?.replacesSubmissionId) === rootId;
    });
    if (pending && pending.submissionId !== message.failedSubmissionId) return editMessage(messageId, pending.content);
    // Older recovery records did not retain the actual wire request. Reusing
    // their ID can conflict with an already-reserved digest after a reload.
    // Fence that ID before starting anew, including attachment-only drafts.
    if (!message.requestSnapshot.submissionRequest && !message.requestSnapshot.replacementRequest) {
      return sendMessage(message.content, undefined, undefined, undefined, undefined, {
        targetKey: key,
        requestSnapshotOverride: message.requestSnapshot,
        replacesSubmissionId: message.failedSubmissionId,
        replacementRootSubmissionId: rootId,
        replacedMessageId: messageId,
        parentMessageId: message.parentMessageId != null && message.parentMessageId > 0 ? message.parentMessageId : null,
      });
    }
    // Move this exact local row to the active tail while retaining its causal
    // ID; retrying an older draft must never resend the newest row instead.
    dispatch({ type: "DISCARD_FAILED_SUBMISSION", key, messageId, submissionId: message.failedSubmissionId });
    return sendMessage(message.content, undefined, undefined, undefined, undefined, {
      targetKey: key,
      requestSnapshotOverride: message.requestSnapshot, retrySubmissionId: message.failedSubmissionId,
      parentMessageId: message.parentMessageId != null && message.parentMessageId > 0 ? message.parentMessageId : null,
    });
  }, [dispatch, editMessage, sendMessage, stateRef]);

  const switchBranch = useCallback(
    (parentMessageId: number | null, childId: number) => {
      const currentState = stateRef.current;
      const key = currentState.selectedKey;
      if (!key) return;
      const session = currentState.sessions[key];
      if (!session) return;
      const parentKey =
        parentMessageId == null ? "null" : String(parentMessageId);
      dispatch({
        type: "SET_SELECTED_BRANCH",
        key,
        parentKey,
        childId,
      });
      const sessionId = session.sessionId;
      if (!sessionId || childId < 0) return;
      const nextSelections = persistedBranchSelections({
        ...session.selectedBranches,
        [parentKey]: childId,
      });
      if (Object.keys(nextSelections).length === 0) return;
      // Fire-and-forget — local state is the source of truth for the UI;
      // the server copy only matters for reload-time hydration.
      updateBranchSelection(sessionId, nextSelections).catch((err) => {
        console.warn("Failed to persist branch selection:", err);
      });
    },
    [dispatch, stateRef],
  );

  const deleteTurn = useCallback(
    async (messageId: number): Promise<DeleteMessageResult> => {
      const generation = runtimeGeneration.current;
      const currentState = stateRef.current;
      const key = currentState.selectedKey;
      const empty = (): DeleteMessageResult => ({
        detachedThreadIds: [],
        deletedMessageIds: [],
      });
      if (!key) return empty();
      const session = currentState.sessions[key];
      if (!session || !session.sessionId) return empty();
      if (session.isStreaming) return empty();
      // Same optimistic-id race as editMessage (#739): after loadSession
      // dispatches, stateRef can still hold the negative sentinel until
      // React commits. Resolve from the returned snapshot instead.
      let target: MessageItem | undefined;
      try {
        target = await resolvePersistedMessage(
          session.messages,
          messageId,
          "user",
          async () =>
            session.sessionId
              ? await loadSession(session.sessionId)
              : undefined,
        );
      } catch {
        return empty();
      }
      if (
        !target ||
        typeof target.id !== "number" ||
        target.id < 0 ||
        generation !== runtimeGeneration.current
      ) {
        return empty();
      }
      const effectiveId = target.id;
      try {
        const result = await deleteMessage(session.sessionId, effectiveId);
        if (generation !== runtimeGeneration.current) return empty();
        dispatch({
          type: "DELETE_TURN",
          key,
          deletedIds: result.deletedMessageIds ?? [effectiveId],
        });
        // The server detached any Little Tutor thread filed under the deleted
        // message. Both the thread list and the open side-chat tabs subscribe
        // to this bus, so marker/popover/context state refresh together.
        notifySessionsChanged();
        return result;
      } catch (err) {
        console.error("Failed to delete turn:", err);
        return empty();
      }
    },
    [dispatch, loadSession, runtimeGeneration, stateRef],
  );

  // ── Messages sent while a turn runs ───────────────────────────
  const queueMessage = useCallback(
    (
      content: string,
      send: QueuedMessage["send"],
      steerable: boolean,
      targetKey?: string,
    ) => {
      const key = sendTargetKey(stateRef.current, targetKey);
      if (!key) return;
      dispatch({
        type: "QUEUE_MESSAGE",
        key,
        message: { id: newCommandId(), content, send, steerable, offeredTo: null },
      });
    },
    [dispatch, stateRef],
  );

  const withdrawQueuedMessage = useCallback(
    (id: string) => {
      const key = stateRef.current.selectedKey;
      const session = key ? stateRef.current.sessions[key] : undefined;
      const queued = session?.queuedMessages?.find((item) => item.id === id);
      if (!key || !session || !queued) return;
      dispatch({ type: "DROP_QUEUED", key, ids: [id] });
      // Already offered: take it back before the turn's next step reads it.
      if (queued.offeredTo && queued.offeredTo === session.activeTurnId) {
        void sendThroughRunner(key, {
          type: "user_input",
          turn_id: queued.offeredTo,
          content: "",
          withdraw: id,
          command_id: newCommandId(),
          protocol_version: "2.0",
        });
      }
    },
    [dispatch, sendThroughRunner, stateRef],
  );

  const reconnectStream = useCallback(() => {
    const key = stateRef.current.selectedKey;
    if (!key) return;
    const session = stateRef.current.sessions[key];
    const runner = runnersRef.current.get(key);
    if (runner) {
      if (session?.sessionId) runner.client.setSessionId?.(session.sessionId);
      runner.client.manualRetry?.({ force: true });
    } else if (session?.isStreaming) {
      ensureRunner(key).client.manualRetry?.({ force: true });
    }
    if (session?.sessionId) {
      void getSession(session.sessionId)
        .then((remote) => {
          const current = stateRef.current.sessions[key];
          if (current?.isStreaming && remote.status !== "running") {
            void loadSession(session.sessionId!);
          }
        })
        .catch(() => {});
    }
  }, [ensureRunner, loadSession, runnersRef, stateRef]);

  const abandonAndResendStream = useCallback(async () => {
    const generation = runtimeGeneration.current;
    const key = stateRef.current.selectedKey;
    if (!key) return;
    const session = stateRef.current.sessions[key];
    if (!session) return;
    // R73 P0-5: Always reconcile with server first so a completed reply is never wiped!
    if (session.sessionId) {
      try {
        const remote = await getSession(session.sessionId);
        if (generation !== runtimeGeneration.current || key !== stateRef.current.selectedKey) return;
        const latestMsg = remote.messages?.at(-1);
        if (
          remote.status !== "running" &&
          latestMsg?.role === "assistant" &&
          String(latestMsg.content || "").trim().length > 0
        ) {
          await loadSession(session.sessionId);
          return;
        }
      } catch {
        // Backend unreachable or session missing: proceed with local reset + resend.
      }
    }
    if (generation !== runtimeGeneration.current || key !== stateRef.current.selectedKey) return;
    const runner = runnersRef.current.get(key);
    if (runner) {
      runner.client.disconnect();
      runnersRef.current.delete(key);
    }
    dispatch({
      type: "STREAM_END",
      key,
      status: "failed",
      errorMessage: i18n.t("Connection lost while generating. Please retry your message."),
    });
    runtimeTimers.schedule(() => {
      if (generation === runtimeGeneration.current && key === stateRef.current.selectedKey) {
        resendLastMessage();
      }
    }, 50);
  }, [
    dispatch,
    loadSession,
    resendLastMessage,
    runnersRef,
    runtimeGeneration,
    runtimeTimers,
    stateRef,
  ]);

  return useMemo(
    () => ({
      sendMessage,
      regenerateLastMessage,
      resendLastMessage,
      discardFailedSubmission,
      editMessage,
      retryFailedSubmission,
      switchBranch,
      deleteTurn,
      queueMessage,
      withdrawQueuedMessage,
      reconnectStream,
      abandonAndResendStream,
    }),
    [
      sendMessage,
      regenerateLastMessage,
      resendLastMessage,
      discardFailedSubmission,
      editMessage,
      retryFailedSubmission,
      switchBranch,
      deleteTurn,
      queueMessage,
      withdrawQueuedMessage,
      reconnectStream,
      abandonAndResendStream,
    ],
  );
}
