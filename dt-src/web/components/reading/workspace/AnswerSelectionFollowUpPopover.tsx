"use client";

import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { GitBranchPlus, MessageSquareText, Scale } from "lucide-react";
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
import {
  DRILL_SELECTION_BRANCH_EVENT,
  type DrillSelectionBranchDetail,
} from "@/features/drill-tree/model/types";
import { parsePageNumber } from "@/features/drill-tree/model/tree-utils";
import { safeMathSlice } from "@/shared/ui/InlineMathText";

interface AnswerSelectionState {
  quote: string;
  anchor: { x: number; y: number };
  parentNodeId: string | null;
  pageNumber: number | null;
}

function extractSelectionQuote(range: Range, fallbackText: string): string {
  const ancestor = range.commonAncestorContainer;
  const el = ancestor instanceof Element ? ancestor : ancestor.parentElement;
  const katexHost = el?.closest(".katex");
  if (katexHost) {
    const texAnnotation = katexHost.querySelector('annotation[encoding="application/x-tex"]');
    const tex = texAnnotation?.textContent?.trim();
    if (tex) return `$${tex}$`;
  }
  // Handle mixed prose + KaTeX selections cleanly (including drags starting or ending
  // partially inside a .katex span) without duplicating MathML and HTML glyphs.
  if (typeof document !== "undefined" && typeof range.cloneContents === "function") {
    try {
      let workingRange = range;
      const startEl =
        range.startContainer instanceof Element
          ? range.startContainer
          : range.startContainer.parentElement;
      const endEl =
        range.endContainer instanceof Element
          ? range.endContainer
          : range.endContainer.parentElement;
      const startKatex = startEl?.closest(".katex");
      const endKatex = endEl?.closest(".katex");
      if ((startKatex || endKatex) && typeof range.cloneRange === "function") {
        const expanded = range.cloneRange();
        if (startKatex) expanded.setStartBefore(startKatex);
        if (endKatex) expanded.setEndAfter(endKatex);
        workingRange = expanded;
      }
      const frag = workingRange.cloneContents();
      const katexNodes = frag.querySelectorAll(".katex");
      if (katexNodes.length > 0) {
        katexNodes.forEach((node) => {
          const tex = node
            .querySelector('annotation[encoding="application/x-tex"]')
            ?.textContent?.trim();
          const replacement = tex
            ? `$${tex}$`
            : node.querySelector(".katex-html")?.textContent?.trim() || "";
          node.replaceWith(document.createTextNode(replacement));
        });
        const extracted = (frag.textContent || "").replace(/\s+/g, " ").trim();
        if (extracted.length >= 2) return extracted;
      }
    } catch {
      // Fall back to plain selection string on unusual DOM range structures.
    }
  }
  return fallbackText;
}

/**
 * Entry #3: Floating "Follow up" & v1.3.0 Selection-to-Branch capsule when selecting text
 * or formulas inside an AI answer in the right-hand ReadingCompanion transcript
 * (covers both FastAskThread & ChatMessageList).
 */
export function AnswerSelectionFollowUpPopover({
  containerRef,
  onSubmitFollowUp,
  onDrillBranch,
}: {
  containerRef: RefObject<HTMLDivElement | null>;
  onSubmitFollowUp: (quote: string, prompt: string) => void;
  onDrillBranch?: (detail: DrillSelectionBranchDetail) => void;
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
      const rawText = sel.toString().replace(/\s+/g, " ").trim();
      if (rawText.length < 2) return;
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
      const drillHost = ancestorEl.closest<HTMLElement>("[data-drill-node-id]");
      const parentNodeId = drillHost?.dataset.drillNodeId?.trim() || null;
      const locatorHost = ancestorEl.closest<HTMLElement>(
        "[data-drill-page-number], [data-fast-ask-answer-locator]",
      );
      const pageNumber = parsePageNumber(
        locatorHost?.dataset.drillPageNumber || locatorHost?.dataset.fastAskAnswerLocator,
      );
      const quote = extractSelectionQuote(range, rawText).slice(0, 600);
      const rect = range.getBoundingClientRect();
      const x = rect.width || rect.height ? rect.left + rect.width / 2 : 240;
      const y = rect.width || rect.height ? rect.top : 180;
      setSelectionState({
        quote,
        anchor: { x, y },
        parentNodeId,
        pageNumber,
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
    const width = el.offsetWidth || 320;
    const height = el.offsetHeight || 44;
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

  const fireBranchAction = (actionKind: "drill" | "counterexample" | "plain") => {
    const quote = selectionState.quote;
    const promptKey =
      actionKind === "counterexample"
        ? "v130DrillTree.promptCounterexample"
        : actionKind === "plain"
          ? "v130DrillTree.promptPlain"
          : "v130DrillTree.promptDrillSelection";
    const detail: DrillSelectionBranchDetail = {
      parentNodeId: selectionState.parentNodeId,
      anchorQuote: quote,
      pageNumber: selectionState.pageNumber,
      actionKind,
      question: t(promptKey, { quote: safeMathSlice(quote, 120) }),
    };
    setSelectionState(null);
    setExpanded(false);
    window.getSelection()?.removeAllRanges();
    if (onDrillBranch) {
      onDrillBranch(detail);
    } else if (typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent<DrillSelectionBranchDetail>(DRILL_SELECTION_BRANCH_EVENT, {
          detail,
        }),
      );
    }
  };

  return (
    <div
      ref={popoverRef}
      role="dialog"
      data-testid="answer-selection-followup-popover"
      data-answer-selection-popover="true"
      aria-label={t("readingSpeed.followUp.answerSelectionAria")}
      style={{ left: pos.left, top: pos.top }}
      className="fixed z-popover max-w-[min(380px,92vw)] rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1.5 shadow-[var(--shadow-raised)]"
    >
      <div className="flex flex-wrap items-center gap-1">
        <button
          type="button"
          data-testid="answer-selection-drill-branch"
          onClick={() => fireBranchAction("drill")}
          className="inline-flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-full border border-[var(--primary)] bg-[var(--primary)] px-2.5 text-xs font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
        >
          <GitBranchPlus size={12} aria-hidden="true" className="shrink-0" />
          <span>{t("v130DrillTree.selectionDrill")}</span>
        </button>

        <button
          type="button"
          data-testid="answer-selection-drill-counterexample"
          onClick={() => fireBranchAction("counterexample")}
          className="inline-flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-full border border-[var(--border)] bg-[var(--background)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
        >
          <Scale size={12} aria-hidden="true" className="shrink-0" />
          <span>{t("v130DrillTree.selectionCounterexample")}</span>
        </button>

        <button
          type="button"
          data-testid="answer-selection-drill-plain"
          onClick={() => fireBranchAction("plain")}
          className="inline-flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-full border border-[var(--border)] bg-[var(--background)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
        >
          <MessageSquareText size={12} aria-hidden="true" className="shrink-0" />
          <span>{t("v130DrillTree.selectionPlain")}</span>
        </button>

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
