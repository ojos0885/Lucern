"use client";

import dynamic from "next/dynamic";

const TaskWaitStatus = dynamic(() => import("@/components/activity/TaskWaitStatus").then(module => module.TaskWaitStatus));
const BtwOverlay = dynamic(
  () => import("@/components/shared/BtwOverlay").then((module) => module.BtwOverlay),
  { ssr: false },
);

/**
 * The reading companion's composer — the same one the main chat page and
 * mastery study use, wired through the unified chat context.
 *
 * A reading conversation is a chat session like any other, so it gets the
 * whole composer: attachments, the knowledge-base picker (with real scope
 * activation, not a reading-local facsimile), the model selector, dictation.
 * The one thing specific to this surface is grounding: when the learner has
 * a passage selected, the pending viewport/quote has to reach the backend
 * before the message does, exactly like the retired bespoke textarea did.
 */

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Sparkles } from "lucide-react";
import { COMMAND_CONFIRMATION_FAILED } from "@/features/chat/transport/command-delivery";
import { useTranslation } from "react-i18next";

const QuotedPassage = dynamic(
  () => import("@/components/chat/home/QuotedPassage").then((module) => module.QuotedPassage),
  { ssr: false },
);
import StandaloneComposer, {
  type StandaloneComposerSubmission,
} from "@/components/chat/home/StandaloneComposer";
import { ScopeSelector } from "@/components/chat/home/ScopeSelector";
import { useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import { useChatWorkspaces } from "@/hooks/useChatWorkspaces";
import { useComposerResources } from "@/hooks/useComposerResources";
import { useWorkspaceChatActions } from "@/hooks/useWorkspaceChatActions";
import {
  hasPendingAskUser,
  REPLY_SENT_AS_NEW_MESSAGE,
} from "@/lib/ask-user-state";
import { notify } from "@/lib/notifications";
import { setReadingViewport } from "@/lib/reading-turn-state";
import { subscribeVisualizePrompt } from "@/lib/visual-artifact-bridge";
import {
  attachObservedVisualStateToPrompt,
  clearObservedVisualState,
  getObservedVisualState,
  shouldConsumeObservedVisualState,
} from "@/lib/visual-state-store";
import { ObservedVisualStateChip } from "@/components/visualize/ObservedVisualStateChip";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import { browserStorage } from "@/shared/storage";
import {
  buildSearchScopePayload,
  readSearchScope,
  writeSearchScope,
  type SearchScopeKind,
  type SearchScopeRange,
} from "@/lib/search-scope";
import Tooltip from "@/shared/ui/Tooltip";
import type { ReadingAskGear } from "@/lib/reading-fast-ask";
import { useReadingAskGear } from "./useReadingFastAsk";

const COMPOSER_STORAGE_CHANGED = "dt:reading-composer-storage-changed";

function subscribeComposerStorage(onChange: () => void): () => void {
  window.addEventListener("storage", onChange);
  window.addEventListener(COMPOSER_STORAGE_CHANGED, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(COMPOSER_STORAGE_CHANGED, onChange);
  };
}

const serverSearchScope = (): SearchScopeKind => "book";
const serverBookDismissed = () => false;

export function ReadingComposer({
  placeholder,
  placeholderCompletion,
  selection,
  onSent,
  onRemoveSelection,
  linkedSessionIds,
  prefillInputRef,
  scopePageRange,
  material,
  activeLocator = 1,
  askGear: controlledAskGear,
  onAskGearChange,
  isFastStreaming = false,
  onCancelFastAsk,
  onSubmitFastAsk,
  hideObservedVisualChip = false,
}: {
  placeholder: string;
  /** Offered question the composer lets the learner take with Tab. */
  placeholderCompletion?: string;
  selection: { quote: string; locator: number } | null;
  /** Clears the pending selection once the message is on its way. */
  onSent: () => void;
  /** The learner dropped the quoted passage before sending. */
  onRemoveSelection: () => void;
  /** Reading-specific "reference these other reading conversations" links. */
  linkedSessionIds: string[];
  /** Lets the reader pane drop a quoted selection's focus into the box. */
  prefillInputRef?: React.MutableRefObject<((text: string) => void) | null>;
  /**
   * The pages the current section covers, resolved by the workspace from the
   * open material's outline and the reader's viewport. Absent for materials
   * whose units are not PDF pages — "this section" then means "ask me".
   */
  scopePageRange?: SearchScopeRange | null;
  /**
   * The material open in the reader. It names the knowledge base this file
   * was indexed into, so the turn arrives already grounded in the book the
   * learner is looking at instead of falling back to the no-textbook guard.
   */
  material?: ReadingLibraryMaterial | null;
  /** Current page locator for grounding fast-intuition questions. */
  activeLocator?: number;
  /** Optional controlled gear state ("fast" default | "deep"). */
  askGear?: ReadingAskGear;
  onAskGearChange?: (gear: ReadingAskGear) => void;
  /** True while /api/chat/btw/stream is actively streaming. */
  isFastStreaming?: boolean;
  onCancelFastAsk?: () => void;
  onSubmitFastAsk?: (payload: {
    question: string;
    quote?: string;
    locator: number;
    includeBook: boolean;
  }) => void;
  /** Suppresses duplicate ObservedVisualStateChip when companion owns exclusive footer slot. */
  hideObservedVisualChip?: boolean;
}) {
  const {
    state,
    sendMessage,
    submitUserReply,
    cancelStreamingTurn,
    reconnectStream,
    abandonAndResendStream,
    setKBs,
    setLLMSelection,
    setPersonaSelection,
    setResourceSelection,
  } = useChatStateAdapter();
  const { workspaces } = useChatWorkspaces();
  const resourceCatalog = useComposerResources(state.workspaceId, workspaces);
  const { capabilities, activeCapabilityValue, selectCapability } =
    useWorkspaceChatActions();
  const { gear: storedGear, setGear: setStoredGear } = useReadingAskGear();
  const askGear: ReadingAskGear = controlledAskGear ?? storedGear;
  const handleAskGearChange = useCallback(
    (next: ReadingAskGear) => {
      setStoredGear(next);
      onAskGearChange?.(next);
    },
    [onAskGearChange, setStoredGear],
  );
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
  const [btwFallback, setBtwFallback] = useState<{
    open: boolean;
    initialQuestion?: string;
    contextExcerpt?: string;
  }>({ open: false });

  const triggerBtw = useCallback(
    (initialQuestion?: string) => {
      const detail = {
        initialQuestion,
        contextExcerpt: selection?.quote,
      };
      const event = new CustomEvent("dt:reading-open-btw", {
        cancelable: true,
        detail,
      });
      const notPrevented = window.dispatchEvent(event);
      if (notPrevented) {
        setBtwFallback({
          open: true,
          initialQuestion: detail.initialQuestion,
          contextExcerpt: detail.contextExcerpt,
        });
      }
    },
    [selection?.quote],
  );

  const awaitingUserReply = hasPendingAskUser(
    state.messages[state.messages.length - 1]?.events,
  );

  // Read external preferences through a server-safe snapshot. Storage events
  // cover other tabs; our event covers writes in this document.
  const storedSearchScope = useSyncExternalStore(
    subscribeComposerStorage,
    readSearchScope,
    serverSearchScope,
  );
  const [scopeFallback, setScopeFallback] = useState<SearchScopeKind | null>(null);
  // The quick reader uses the open book without web tools. Selecting
  // the web option changes the visible mode before the learner sends.
  const quickReader = askGear === "fast" && Boolean(onSubmitFastAsk);
  const searchScope = quickReader ? "book" : (scopeFallback ?? storedSearchScope);
  const handleSearchScopeChange = useCallback((kind: SearchScopeKind) => {
    if (quickReader && kind === "web") handleAskGearChange("deep");
    writeSearchScope(kind);
    // A restricted browser can deny storage; the current choice still works.
    setScopeFallback(readSearchScope() === kind ? null : kind);
    window.dispatchEvent(new Event(COMPOSER_STORAGE_CHANGED));
  }, [handleAskGearChange, quickReader]);

  // L1: the book inherited from the open material. The dismissal is the
  // learner's, so it has to outlive a re-render *and* the tab session: parked in
  // sessionStorage, and sent to the backend once so the stored flag makes every
  // later turn ungrounded too. Hiding the chip without that flag would let the
  // next turn inherit a book the learner just removed.
  const inheritedBookName = material?.knowledge_base || "";
  const dismissKey = inheritedBookName
    ? `dt:reading-kb-dismissed:${material?.material_id || ""}:${inheritedBookName}`
    : "";
  const storedBookDismissed = useSyncExternalStore(
    subscribeComposerStorage,
    useCallback(
      () => Boolean(dismissKey) && browserStorage.readRaw("session", dismissKey) === "1",
      [dismissKey],
    ),
    serverBookDismissed,
  );
  const [localDismissKey, setLocalDismissKey] = useState("");
  const bookDismissed = Boolean(dismissKey) &&
    (storedBookDismissed || localDismissKey === dismissKey);
  const inheritedBook =
    inheritedBookName && !bookDismissed && state.knowledgeBases.length === 0
      ? inheritedBookName
      : "";
  const dismissInheritedBook = useCallback(() => {
    if (!dismissKey) return;
    setLocalDismissKey(dismissKey);
    browserStorage.writeRaw("session", dismissKey, "1");
    window.dispatchEvent(new Event(COMPOSER_STORAGE_CHANGED));
  }, [dismissKey]);

  const handleRemoveSelection = useCallback(() => {
    window.dispatchEvent(new CustomEvent("dt:reader-ask-cleared"));
    onRemoveSelection();
  }, [onRemoveSelection]);

  const handleSubmit = useCallback(
    (submission: StandaloneComposerSubmission) => {
      const sendAsNewMessage = () => {
        if (
          askGear === "fast" &&
          onSubmitFastAsk &&
          submission.content.trim() &&
          !submission.attachments.length &&
          !submission.pedagogyTurn
        ) {
          const targetLocator = selection?.locator ?? activeLocator ?? 1;
          onSubmitFastAsk({
            question: submission.content.trim(),
            quote: selection?.quote,
            locator: targetLocator,
            includeBook: !bookDismissed,
          });
          onSent();
          window.setTimeout(() => setReadingViewport({ selection: "" }), 0);
          return;
        }
        if (selection) {
          setReadingViewport({
            locator: selection.locator,
            selection: selection.quote,
          });
          window.dispatchEvent(
            new CustomEvent("dt:reader-ask-submitted", {
              detail: {
                locator: selection.locator,
                quote: selection.quote,
              },
            }),
          );
        }
        // The composer's own "@ reference an earlier session" picker and this
        // surface's persistent linked-conversations list share one wire slot;
        // union them rather than letting either silently win.
        const historyReferences = Array.from(
          new Set([...linkedSessionIds, ...submission.historyReferences]),
        );
        const observedVisual = getObservedVisualState(state.sessionId ?? null);
        const outgoingContent = observedVisual
          ? attachObservedVisualStateToPrompt(submission.content, observedVisual)
          : submission.content;
        sendMessage(
          outgoingContent,
          submission.attachments,
          {
            ...(submission.config ?? {}),
            // How many times the companion may consult the selected agent this
            // turn. Absent when no agent is picked, which is the ordinary case.
            ...(submission.subagentBudget
              ? { subagent_consult_budget: submission.subagentBudget }
              : {}),
            // What this question may search, resolved against the page the
            // reader is showing. Sent every turn: the scope is part of the
            // question, not a session setting.
            search_scope: buildSearchScopePayload(searchScope, scopePageRange),
            // The learner removed the inherited book: this turn runs
            // ungrounded, and the backend persists the flag so no later turn
            // re-attaches it (L1).
            ...(bookDismissed ? { reading_kb_dismissed: true } : {}),
          },
          submission.notebookReferences,
          historyReferences,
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
        onSent();
        window.setTimeout(() => setReadingViewport({ selection: "" }), 0);
      };

      // A turn paused on a question: what the reader typed is their answer,
      // not a new message. See ChatWorkspace's handleSend for the same routing
      // — including the fall-through on a refusal, which is what keeps a dead
      // question from swallowing the text they just wrote.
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
    [
      activeLocator,
      askGear,
      awaitingUserReply,
      linkedSessionIds,
      onSent,
      onSubmitFastAsk,
      selection,
      sendMessage,
      submitUserReply,
      replyInputRef,
      searchScope,
      scopePageRange,
      bookDismissed,
      state.sessionId,
      t,
    ],
  );

  const effectiveStreaming = askGear === "fast" && isFastStreaming ? true : state.isStreaming;
  const effectiveCancel =
    askGear === "fast" && isFastStreaming && onCancelFastAsk
      ? onCancelFastAsk
      : cancelStreamingTurn;

  return (
    <>
    {state.isStreaming && (
      <TaskWaitStatus
        state={state}
        onCancel={cancelStreamingTurn}
        onReconnect={reconnectStream}
        onAbandonAndResend={abandonAndResendStream}
      />
    )}
    <div className="mx-3 mb-1 flex items-center justify-between gap-2">
      <div
        role="radiogroup"
        data-testid="reading-ask-gear-switch"
        aria-label={t("readingSpeed.gear.groupAria")}
        className="inline-flex items-center rounded-full border border-[var(--border)] bg-[var(--background)] p-0.5 text-xs"
      >
        {(["fast", "deep"] as const).map((mode) => {
          const active = askGear === mode;
          return (
            <button
              key={mode}
              type="button"
              role="radio"
              aria-checked={active}
              data-testid={`reading-gear-${mode}`}
              onClick={() => handleAskGearChange(mode)}
              className={`inline-flex h-6 items-center rounded-full px-2.5 text-xs font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
                active
                  ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                  : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              {t(mode === "fast" ? "readingSpeed.gear.fast" : "readingSpeed.gear.deep")}
            </button>
          );
        })}
      </div>
    </div>
    <StandaloneComposer
      docked
      capabilities={capabilities}
      activeCapValue={activeCapabilityValue}
      onSelectCapability={selectCapability}
      showCapabilityChip
      hasMessages={state.messages.length > 0}
      hideTextbookEntry={Boolean(material)}
      isStreaming={effectiveStreaming}
      awaitingUserReply={awaitingUserReply}
      selectedKnowledgeBases={state.knowledgeBases}
      onKnowledgeBasesChange={setKBs}
      inheritedBook={
        inheritedBook
          ? { name: inheritedBook, onDismiss: dismissInheritedBook }
          : null
      }
      // L1 outranks L2: the reader's own material is the ground truth here, so
      // the workspace default textbook never shows up on this surface.
      suppressDefaultBook
      llmSelection={state.llmSelection}
      onLLMSelectionChange={setLLMSelection}
      personaSelection={state.personaSelection}
      onPersonaSelectionChange={setPersonaSelection}
      resourceCatalog={resourceCatalog}
      resourceSelection={state.resourceSelection}
      onResourceSelectionChange={setResourceSelection}
      onSubmit={handleSubmit}
      onCancelStreaming={effectiveCancel}
      onTriggerBtw={(question) => triggerBtw(question)}
      trayEnd={
        <button
          type="button"
          data-testid="reading-composer-btw-btn"
          aria-label={t("phase4_ui.btw.triggerLabel", { defaultValue: "Side question" })}
          onClick={() => triggerBtw()}
          className="ml-auto inline-flex min-h-[44px] items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--foreground-secondary)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] active:scale-[0.97] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] sm:min-h-[28px]"
        >
          <Sparkles size={13} aria-hidden="true" />
          <span>
            {t("phase4_ui.btw.triggerLabel", { defaultValue: "Side question" })}
          </span>
        </button>
      }
      inputPlaceholder={
        askGear === "fast"
          ? t("readingSpeed.gear.fastPlaceholder")
          : placeholder
      }
      inputPlaceholderCompletion={askGear === "fast" ? undefined : placeholderCompletion}
      scopeSelector={
        <ScopeSelector
          value={searchScope}
          onChange={handleSearchScopeChange}
          pageRange={scopePageRange}
          disabled={effectiveStreaming}
        />
      }
      inputHeader={
        <>
          {!hideObservedVisualChip && (
            <ObservedVisualStateChip sessionKey={state.sessionId ?? null} />
          )}
          {selection ? (
            <QuotedPassage
              quote={selection.quote}
              onRemove={handleRemoveSelection}
            />
          ) : null}
        </>
      }
      prefillInputRef={replyInputRef}
    />
    {btwFallback.open ? (
      <BtwOverlay
        open
        onClose={() => setBtwFallback({ open: false })}
        initialQuestion={btwFallback.initialQuestion}
        contextExcerpt={btwFallback.contextExcerpt}
        parentSessionId={state.sessionId}
        materialId={material?.material_id}
        locator={selection?.locator}
      />
    ) : null}
    </>
  );
}
