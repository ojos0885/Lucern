"use client";

import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { useTranslation } from "react-i18next";
import {
  collectProtectedSubmitRects,
  computeSafeFloatingPosition,
  toRectLike,
} from "@/shared/ui/floating-collision";
import {
  QuickFollowUpPanel,
  QuickFollowUpTrigger,
} from "@/components/reading/QuickFollowUpChips";

interface AnswerSelectionState {
  quote: string;
  anchor: { x: number; y: number };
}

/**
 * Entry #3: Floating "Follow up" capsule when selecting text inside an AI answer
 * in the right-hand ReadingCompanion transcript (covers both FastAskThread & ChatMessageList).
 */
export function AnswerSelectionFollowUpPopover({
  containerRef,
  onSubmitFollowUp,
}: {
  containerRef: RefObject<HTMLDivElement | null>;
  onSubmitFollowUp: (quote: string, prompt: string) => void;
}) {
  const { t } = useTranslation();
  const popoverRef = useRef<HTMLDivElement | null>(null);
  const [selectionState, setSelectionState] = useState<AnswerSelectionState | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [pos, setPos] = useState<{ left: number; top: number }>({ left: 0, top: 0 });

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const inspectSelection = () => {
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed || sel.rangeCount === 0) return;
      const text = sel.toString().replace(/\s+/g, " ").trim();
      if (text.length < 2) return;
      const range = sel.getRangeAt(0);
      const ancestor = range.commonAncestorContainer;
      const ancestorEl =
        ancestor instanceof Element ? ancestor : ancestor.parentElement;
      if (!ancestorEl || !container.contains(ancestorEl)) return;
      if (
        ancestorEl.closest(
          'input, textarea, button, [data-answer-selection-popover], [data-user-message], [data-chat-message-role="user"]',
        )
      ) {
        return;
      }
      // Restrict Entry #3 strictly to AI answer prose (FastAskThread or ChatMessageList assistant messages).
      if (
        !ancestorEl.closest(
          '[data-ai-answer-body], [data-chat-message-role="assistant"], [data-chat-final-answer], [data-chat-answer-text]',
        )
      ) {
        return;
      }
      const rect = range.getBoundingClientRect();
      const x = rect.width || rect.height ? rect.left + rect.width / 2 : 240;
      const y = rect.width || rect.height ? rect.top : 180;
      setSelectionState({
        quote: text.slice(0, 600),
        anchor: { x, y },
      });
      setExpanded(false);
    };

    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (popoverRef.current?.contains(target)) return;
      setSelectionState(null);
      setExpanded(false);
    };

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setSelectionState(null);
        setExpanded(false);
      }
    };

    const onScroll = () => {
      setSelectionState(null);
      setExpanded(false);
    };

    container.addEventListener("mouseup", inspectSelection);
    container.addEventListener("keyup", inspectSelection);
    container.addEventListener("scroll", onScroll, { passive: true });
    document.addEventListener("pointerdown", onPointerDown, true);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      container.removeEventListener("mouseup", inspectSelection);
      container.removeEventListener("keyup", inspectSelection);
      container.removeEventListener("scroll", onScroll);
      document.removeEventListener("pointerdown", onPointerDown, true);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [containerRef]);

  useLayoutEffect(() => {
    if (!selectionState || !popoverRef.current) return;
    const el = popoverRef.current;
    const width = el.offsetWidth || 260;
    const height = el.offsetHeight || 42;
    const anchorRect = toRectLike({
      left: selectionState.anchor.x - 32,
      top: selectionState.anchor.y - 2,
      width: 64,
      height: 22,
    });
    const placed = computeSafeFloatingPosition({
      anchor: anchorRect,
      panel: { width, height, minHeight: height },
      preferredSide: "top",
      align: "center",
      viewport: {
        width: typeof window !== "undefined" ? window.innerWidth : 1024,
        height: typeof window !== "undefined" ? window.innerHeight : 768,
      },
      gap: 8,
      margin: 10,
      avoidRects: collectProtectedSubmitRects(el),
      protectedAnchorRect: anchorRect,
    });
    setPos({ left: placed.left, top: placed.top });
  }, [selectionState, expanded]);

  if (!selectionState) return null;

  return (
    <div
      ref={popoverRef}
      role="dialog"
      data-testid="answer-selection-followup-popover"
      data-answer-selection-popover="true"
      aria-label={t("readingSpeed.followUp.answerSelectionAria")}
      style={{ left: pos.left, top: pos.top }}
      className="fixed z-popover max-w-[min(360px,92vw)] rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1.5 shadow-[var(--shadow-raised)]"
    >
      <div className="flex items-center gap-1.5">
        <QuickFollowUpTrigger
          expanded={expanded}
          testId="answer-selection-followup-trigger"
          onToggle={() => setExpanded((open) => !open)}
        />
      </div>
      {expanded && (
        <QuickFollowUpPanel
          testIdPrefix="answer-selection-followup"
          onSubmitPrompt={(prompt) => {
            const quote = selectionState.quote;
            setSelectionState(null);
            setExpanded(false);
            window.getSelection()?.removeAllRanges();
            onSubmitFollowUp(quote, prompt);
          }}
        />
      )}
    </div>
  );
}
