"use client";

/**
 * The study screen's composer — the same one the main chat page uses,
 * sending through the unified chat context.
 *
 * A mastery session is a chat session, so the learner gets the whole
 * composer: attachments, `@`-space references, the knowledge picker, the
 * model selector, dictation, and the Skills/MCP narrowing Chat uses. Those
 * last controls are session-scoped rather than per-turn — knowledge bases,
 * the pinned model, and the resource selection — so they are driven
 * straight off the session state instead of a second copy inside the
 * composer.
 *
 * What it does NOT get is the action menu. This screen runs one loop — the
 * tutor — and it used to open on "Chat" instead, which reached the same tutor
 * by a different route (the workspace flag made a chat turn mount the mastery
 * tools). Two entrances to one place, with the visible label naming the wrong
 * one. The action is now the screen itself.
 */

import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef } from "react";
import { COMMAND_CONFIRMATION_FAILED } from "@/features/chat/transport/command-delivery";
import { useTranslation } from "react-i18next";
import type { MathInsertMode, MathSymbolItem } from "@/lib/math-input";

const StemQuickSymbolBar = dynamic(
  () =>
    import("@/features/pedagogy/components/StemQuickSymbolBar").then(
      (mod) => mod.StemQuickSymbolBar,
    ),
  { ssr: false },
);

import StandaloneComposer, {
  type StandaloneComposerSubmission,
} from "@/components/chat/home/StandaloneComposer";
import { MASTERY_CAPABILITY_VALUE } from "@/features/capabilities/presentation";
import { useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import { useChatWorkspaces } from "@/hooks/useChatWorkspaces";
import { useComposerResources } from "@/hooks/useComposerResources";
import { useContextBudget } from "@/hooks/useContextBudget";
import { useWorkspaceChatActions } from "@/hooks/useWorkspaceChatActions";
import {
  hasPendingAskUser,
  REPLY_SENT_AS_NEW_MESSAGE,
} from "@/lib/ask-user-state";
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";
import { notify } from "@/lib/notifications";
import { subscribeVisualizePrompt } from "@/lib/visual-artifact-bridge";
import {
  attachObservedVisualStateToPrompt,
  clearObservedVisualState,
  getObservedVisualState,
  shouldConsumeObservedVisualState,
} from "@/lib/visual-state-store";
import { ObservedVisualStateChip } from "@/components/visualize/ObservedVisualStateChip";

import type { ScaffoldFollowup } from "./scaffold-follow-up";

export function MasteryComposer({
  stepQuestion,
  activePointId,
  placeholder,
  askHint,
  disabled,
  prefillInputRef,
  focusInputRef,
  openTextbookRef,
  onReady,
  compact = false,
  onOpenSideQuest,
  onTriggerBtw,
  subjectId,
}: {
  stepQuestion?: ScaffoldFollowup;
  activePointId?: string;
  placeholder: string;
  /** A question the tutor suggests asking here; Tab takes it. "" for none. */
  askHint?: string;
  /** The session is still opening — nothing can be sent yet. */
  disabled?: boolean;
  /** Lets the screen drop a handed-off opening line into the textarea. */
  prefillInputRef?: React.MutableRefObject<((text: string) => void) | null>;
  /** Lets the screen focus the textarea when expanding from collapsed state. */
  focusInputRef?: React.MutableRefObject<(() => void) | null>;
  /** Lets the screen open the textbook selector when triggered from collapsed state. */
  openTextbookRef?: React.MutableRefObject<(() => void) | null>;
  /** Notifies the host once the underlying composer refs are ready. */
  onReady?: () => void;
  /** Compact learning-stage mode collapses the 2-line textbook helper. */
  compact?: boolean;
  /** Opens a side-quest thread without displacing the main study flow. */
  onOpenSideQuest?: () => void;
  /** Opens the zero-pollution side-question overlay when `/btw ...` is submitted. */
  onTriggerBtw?: (initialQuestion: string) => void;
  /** STEM Atlas subject ID (e.g. `h_bio`, `h_phys`, `u_calc`) for quick symbol presets. */
  subjectId?: string;
}) {
  const {
    state,
    sendMessage,
    submitUserReply,
    cancelStreamingTurn,
    setKBs,
    setLLMSelection,
    setPersonaSelection,
    setResourceSelection,
  } = useChatStateAdapter();
  // A mastery session is a chat session in a workspace, so the same skills and
  // MCP servers are on offer here. Without the catalog the composer had no
  // Skills entry at all, and a learner whose workspace allows a skill could
  // only reach it by opening the chat page instead (#1534).
  const { workspaces } = useChatWorkspaces();
  const resourceCatalog = useComposerResources(state.workspaceId, workspaces);
  // Pins the turn to the tutor loop; returns no capabilities to offer.
  useWorkspaceChatActions({ pinnedCapability: MASTERY_CAPABILITY_VALUE });
  const contextBudget = useContextBudget(state.messages);
  const { t } = useTranslation();
  const fallbackInputRef = useRef<((text: string) => void) | null>(null);
  const replyInputRef = prefillInputRef ?? fallbackInputRef;
  useEffect(
    () =>
      subscribeVisualizePrompt((formatted) => {
        if (!replyInputRef.current) return false;
        replyInputRef.current(formatted);
        return true;
      }),
    [replyInputRef],
  );
  const prevObservedSessionIdRef = useRef<string | null>(state.sessionId ?? null);
  useEffect(() => {
    const prev = prevObservedSessionIdRef.current;
    const next = state.sessionId ?? null;
    if (prev !== next) {
      clearObservedVisualState(undefined, prev);
    }
    prevObservedSessionIdRef.current = next;
  }, [state.sessionId]);
  const insertMathItemRef = useRef<
    | ((
        item: MathSymbolItem,
        options?: { mode?: MathInsertMode; forceBlock?: boolean },
      ) => void)
    | null
  >(null);
  const openMathPaletteRef = useRef<(() => void) | null>(null);

  // A turn paused on an ask_user card is still "streaming", but typing an
  // answer is exactly how it moves forward — the composer stays live.
  //
  // A question card is NOT that: posing one ends the turn, so what the learner
  // types next is a new message — an answer they would rather write out, or a
  // question about the material. Routing it as a same-turn reply sent it into
  // a turn that was already over, and every message after a question came back
  // "this question is no longer active" until they reloaded.
  const awaitingUserReply = hasPendingAskUser(
    state.messages[state.messages.length - 1]?.events,
  );

  const handleSubmit = useCallback(
    (submission: StandaloneComposerSubmission) => {
      if (disabled) return;
      const sendAsNewMessage = () => {
        const observedVisual = getObservedVisualState(state.sessionId ?? null);
        const outgoingContent = observedVisual
          ? attachObservedVisualStateToPrompt(submission.content, observedVisual)
          : submission.content;
        const config = stepQuestion && !submission.config?.followup_question_context
          ? { ...submission.config, followup_question_context: stepQuestion }
          : activePointId
            ? { ...submission.config, mastery_view_kc_id: activePointId }
            : submission.config;
        sendMessage(
          outgoingContent,
          submission.attachments,
          // How many times the tutor may consult the selected agent this turn.
          // Absent when no agent is picked, which is the ordinary case.
          submission.subagentBudget
            ? {
                ...config,
                subagent_consult_budget: submission.subagentBudget,
              }
            : config,
          submission.notebookReferences,
          submission.historyReferences,
          {
            bookReferences: submission.bookReferences,
            ...(submission.pedagogyTurn
              ? { pedagogyTurn: submission.pedagogyTurn }
              : {}),
          },
          submission.questionNotebookReferences,
          submission.persona ?? undefined,
          submission.memoryReferences,
        );
        if (
          observedVisual &&
          shouldConsumeObservedVisualState(submission.content, outgoingContent)
        ) {
          clearObservedVisualState(observedVisual.visualId, state.sessionId ?? null);
        }
      };

      // A turn paused on a question: what the learner typed is their answer,
      // not a new message. See ChatWorkspace's handleSend for the same routing
      // — including the fall-through, which is the part that matters: the
      // composer has already cleared the box, so stopping on a refusal
      // discarded what they wrote.
      if (awaitingUserReply && submission.content.trim()) {
        void submitUserReply({ text: submission.content }).then((sent) => {
          if (sent) return;
          notify(t(REPLY_SENT_AS_NEW_MESSAGE));
          sendAsNewMessage();
        }).catch(() => {
          notify(t(COMMAND_CONFIRMATION_FAILED), { tone: "error" });
          replyInputRef.current?.(submission.content);
        });
        return;
      }
      sendAsNewMessage();
    },
    [activePointId, awaitingUserReply, disabled, sendMessage, state.sessionId, stepQuestion, submitUserReply, replyInputRef, t],
  );

  return (
    <StandaloneComposer
      workspaceId={state.workspaceId ?? undefined}
      showCapabilityChip={false}
      hasMessages={state.messages.length > 0}
      isStreaming={state.isStreaming}
      awaitingUserReply={awaitingUserReply}
      selectedKnowledgeBases={state.knowledgeBases}
      onKnowledgeBasesChange={setKBs}
      llmSelection={state.llmSelection}
      onLLMSelectionChange={setLLMSelection}
      personaSelection={state.personaSelection}
      onPersonaSelectionChange={setPersonaSelection}
      resourceCatalog={resourceCatalog}
      resourceSelection={state.resourceSelection}
      onResourceSelectionChange={setResourceSelection}
      onSubmit={handleSubmit}
      onCancelStreaming={cancelStreamingTurn}
      onOpenSideQuest={onOpenSideQuest}
      onTriggerBtw={onTriggerBtw}
      // The suggested question *is* the placeholder once there is one: naming
      // the waypoint a third time says nothing the header has not, whereas the
      // question shows the learner a way in. Strip LaTeX delimiters/commands so
      // plain-text placeholders never leak `$` or `Amid`.
      inputPlaceholder={stripMathDelimitersToPlainText(askHint || placeholder)}
      inputPlaceholderCompletion={askHint}
      inputHeader={
        <>
          <ObservedVisualStateChip sessionKey={state.sessionId ?? null} />
          <StemQuickSymbolBar
            subjectId={subjectId}
            defaultExpanded={false}
            onInsertSymbol={(item, options) => {
              insertMathItemRef.current?.(item, options);
            }}
            onOpenPalette={() => {
              openMathPaletteRef.current?.();
            }}
          />
        </>
      }
      compact={compact}
      // This tutor already has a chapter. Keep explicit attachment and
      // textbook picker actions without the empty-chat onboarding row.
      hideTextbookEntry
      prefillInputRef={replyInputRef}
      focusInputRef={focusInputRef}
      openTextbookRef={openTextbookRef}
      onReady={onReady}
      insertMathItemRef={insertMathItemRef}
      openMathPaletteRef={openMathPaletteRef}
      // A tutoring transcript fills a window faster than a chat one — a topic's
      // materials, the map, and the whole history of questions all ride along —
      // so the reading belongs here at least as much as on the chat page.
      contextBudget={contextBudget}
    />
  );
}
