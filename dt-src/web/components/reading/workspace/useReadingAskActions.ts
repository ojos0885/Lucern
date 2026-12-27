"use client";

import { useCallback, useEffect, type RefObject } from "react";
import { buildSearchScopePayload } from "@/lib/search-scope";
import { focusReadingComposer, READER_ASK_EVENT } from "@/components/reading/reading-actions-context";
import { setReadingViewport } from "@/lib/reading-turn-state";
import { workspaceActionNeedsConfiguration } from "@/lib/workspace-mode";
import {
  PAGE_QUIZ_CAPABILITY,
  PAGE_QUIZ_CONFIG,
} from "@/lib/reading-passage-prompts";
import type {
  ExplanationMove,
  PedagogyTurnWithExplanationMove,
} from "@/features/chat/messages/TurnPostActionBar";
import { publishSampleDemoAsk } from "./sample-demo-events";

interface ReaderAskDetail {
  breakdown?: boolean;
  wholeUnit?: boolean;
  quote?: string;
  locator?: number;
  unit?: string;
  /** Send this about the passage now, instead of waiting for a question. */
  prompt?: string;
  /** Prefill the Reading composer only without triggering `sendMessage` (ADR-LAB-2.0). */
  prefillOnly?: boolean;
  videoTask?: "points" | "article";
  pedagogyTurn?: PedagogyTurnWithExplanationMove | null;
  explanationMove?: ExplanationMove;
  attachments?: Array<{
    type: string;
    filename?: string;
    base64?: string;
    mime_type?: string;
  }>;
}

type SendReadingMessage = (
  text: string,
  files?: unknown,
  config?: Record<string, unknown>,
  preset?: unknown,
  linkedSessionIds?: string[],
  options?: {
    capability?: string;
    pedagogyTurn?: PedagogyTurnWithExplanationMove | null;
  },
) => unknown;

/**
 * Handles ask/quiz triggers dispatched from the active reading or media stage.
 */
export function useReadingAskActions({
  getActiveLocator,
  linkedSessionIds,
  activeCapability,
  isStreaming,
  sendMessage,
  toggleCompanion,
  setSelection,
  prefillInputRef,
  quizLabel,
  sampleDemoActive = false,
  requestModel,
}: {
  getActiveLocator: () => number;
  linkedSessionIds: string[];
  activeCapability?: string | null;
  isStreaming: boolean;
  sendMessage: SendReadingMessage;
  toggleCompanion: (open: boolean) => void;
  setSelection: (next: { quote: string; locator: number } | null) => void;
  prefillInputRef: RefObject<((text: string) => void) | null>;
  quizLabel: string;
  sampleDemoActive?: boolean;
  requestModel?: () => boolean;
}) {
  useEffect(() => {
    const onAsk = (event: Event) => {
      const detail = (event as CustomEvent<ReaderAskDetail>).detail;
      const quote = String(detail?.quote ?? "").trim();
      const prompt = String(detail?.prompt ?? "").trim();
      if (!quote && !prompt) return;
      const locator = Number(detail.locator || getActiveLocator());
      const videoTask = detail.videoTask;
      if (!videoTask) toggleCompanion(true);
      if (detail.prefillOnly) {
        if (quote) setSelection({ quote, locator });
        setReadingViewport({ locator, selection: quote });
        window.requestAnimationFrame(() => {
          if (prompt) {
            prefillInputRef.current?.(prompt);
          } else {
            focusReadingComposer();
          }
        });
        return;
      }
      // An explicit breakdown belongs to this selection. A prewritten tour
      // answer could concern another exercise, even on the very same page.
      if (detail.breakdown && isStreaming) {
        event.preventDefault();
        return;
      }
      if (sampleDemoActive && !videoTask && !detail.breakdown) {
        const isFormulaSnip = Boolean(detail.attachments?.length || /^\[p\.\d+\]$/.test(quote));
        if (!isFormulaSnip) {
          publishSampleDemoAsk({ quote, prompt, locator, source: "auto" });
          setSelection(null);
        }
        window.dispatchEvent(new CustomEvent("dt:reader-ask-cleared"));
        return;
      }
      if (!videoTask && (requestModel?.() || (sampleDemoActive && detail.breakdown))) {
        if (detail.breakdown) {
          // Leave the snip in place. Setting up a model never auto-submits it.
          event.preventDefault();
          if (quote && !detail.attachments?.length) setSelection({ quote, locator });
          return;
        }
        window.dispatchEvent(new CustomEvent("dt:reader-ask-cleared"));
        return;
      }
      if (
        prompt &&
        !isStreaming &&
        !workspaceActionNeedsConfiguration(activeCapability)
      ) {
        setReadingViewport({ locator, selection: videoTask ? "" : quote });
        const readingConfig: Record<string, unknown> = { auto_reading_action: true };
        if (detail.breakdown) {
          readingConfig.reading_breakdown = detail.wholeUnit ? "unit" : "selection";
          if (locator > 0 && (detail.unit === "page" || detail.attachments?.length)) {
            readingConfig.search_scope = buildSearchScopePayload("section", {
              pageFrom: locator, pageTo: locator,
            });
          }
        }
        const mergedPedagogyTurn: PedagogyTurnWithExplanationMove | undefined =
          detail.pedagogyTurn || detail.explanationMove
            ? {
                ...(detail.pedagogyTurn ?? {}),
                ...(detail.explanationMove
                  ? { explanation_move: detail.explanationMove }
                  : {}),
              }
            : undefined;
        sendMessage(
          prompt,
          detail.attachments?.length ? detail.attachments : undefined,
          videoTask ? { video_study_task: videoTask } : readingConfig,
          undefined,
          linkedSessionIds,
          mergedPedagogyTurn ? { pedagogyTurn: mergedPedagogyTurn } : undefined,
        );
        setSelection(null);
        window.setTimeout(() => setReadingViewport({ selection: "" }), 0);
        return;
      }
      if (videoTask) return;
      setSelection({ quote, locator });
      setReadingViewport({ locator, selection: quote });
      if (prompt) {
        window.requestAnimationFrame(() => prefillInputRef.current?.(prompt));
        return;
      }
      window.requestAnimationFrame(focusReadingComposer);
    };
    window.addEventListener(READER_ASK_EVENT, onAsk);
    return () => window.removeEventListener(READER_ASK_EVENT, onAsk);
  }, [
    activeCapability,
    getActiveLocator,
    isStreaming,
    linkedSessionIds,
    prefillInputRef,
    sampleDemoActive,
    requestModel,
    sendMessage,
    setSelection,
    toggleCompanion,
  ]);

  return useCallback(() => {
    if (isStreaming) return;
    toggleCompanion(true);
    if (sampleDemoActive) {
      publishSampleDemoAsk({ prompt: quizLabel, locator: getActiveLocator(), action: "quiz", source: "auto" });
      return;
    }
    if (requestModel?.()) return;
    setReadingViewport({ locator: getActiveLocator(), selection: "" });
    sendMessage(
      quizLabel,
      undefined,
      { ...PAGE_QUIZ_CONFIG, auto_reading_action: true },
      undefined,
      linkedSessionIds,
      { capability: PAGE_QUIZ_CAPABILITY },
    );
  }, [
    getActiveLocator,
    isStreaming,
    linkedSessionIds,
    quizLabel,
    sampleDemoActive,
    requestModel,
    sendMessage,
    toggleCompanion,
  ]);
}
