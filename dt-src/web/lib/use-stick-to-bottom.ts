"use client";

import { useCallback, useEffect, useRef, useState, type CSSProperties, type RefObject } from "react";

export interface StickScrollMetrics {
  scrollTop: number;
  scrollHeight: number;
  clientHeight: number;
}

export interface StickDecision {
  isAtBottom: boolean;
  distanceFromBottom: number;
}

/**
 * Pure distance check matching StackBlitz `use-stick-to-bottom` semantics:
 * once the user pulls away above `thresholdPx`, auto-follow yields immediately.
 */
export function evaluateStickToBottom(
  metrics: StickScrollMetrics,
  thresholdPx = 48,
): StickDecision {
  const distanceFromBottom = Math.max(
    0,
    metrics.scrollHeight - metrics.clientHeight - metrics.scrollTop,
  );
  return {
    isAtBottom: distanceFromBottom <= thresholdPx,
    distanceFromBottom,
  };
}

export interface MessageWindowSlice {
  startIndex: number;
  hiddenCount: number;
  isWindowed: boolean;
}

/**
 * Progressive windowing calculator for long conversation threads so 200+ turn
 * chats do not mount every historical KaTeX / attachment DOM subtree at once.
 */
export function computeMessageWindow(
  totalCount: number,
  extraRevealed: number,
  initialWindow = 40,
): MessageWindowSlice {
  const safeTotal = Math.max(0, Math.floor(totalCount));
  const safeWindow = Math.max(10, Math.floor(initialWindow) + Math.max(0, Math.floor(extraRevealed)));
  if (safeTotal <= safeWindow) {
    return { startIndex: 0, hiddenCount: 0, isWindowed: false };
  }
  const startIndex = safeTotal - safeWindow;
  return {
    startIndex,
    hiddenCount: startIndex,
    isWindowed: true,
  };
}

/**
 * Native browser paint/layout skipping for offscreen chat bubbles (zero JS
 * height-measurement jank, works seamlessly with dynamic KaTeX & collapsibles).
 */
export const CHAT_ROW_CONTENT_VISIBILITY_STYLE: CSSProperties = {
  contentVisibility: "auto",
  containIntrinsicSize: "auto 180px",
};

/**
 * ResizeObserver + user-intent-first stick-to-bottom hook for streaming feeds.
 * Respects manual upward wheel/touch intent immediately so the app never fights
 * the user while reading earlier steps during live generation.
 */
export function useStickToBottom(
  scrollRef: RefObject<HTMLElement | null>,
  contentRef: RefObject<HTMLElement | null>,
  options: { active?: boolean; thresholdPx?: number } = {},
) {
  const { active = false, thresholdPx = 56 } = options;
  const stickyRef = useRef(true);
  const [isAtBottom, setIsAtBottom] = useState(true);

  const scrollToBottom = useCallback(
    (behavior: ScrollBehavior = "smooth") => {
      const el = scrollRef.current;
      if (!el) return;
      stickyRef.current = true;
      setIsAtBottom(true);
      el.scrollTo({ top: el.scrollHeight, behavior });
    },
    [scrollRef],
  );

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;

    const handleScroll = () => {
      const decision = evaluateStickToBottom(
        {
          scrollTop: el.scrollTop,
          scrollHeight: el.scrollHeight,
          clientHeight: el.clientHeight,
        },
        thresholdPx,
      );
      stickyRef.current = decision.isAtBottom;
      setIsAtBottom(decision.isAtBottom);
    };

    const handleWheel = (event: WheelEvent) => {
      if (event.deltaY < -2) {
        stickyRef.current = false;
        setIsAtBottom(false);
      }
    };

    el.addEventListener("scroll", handleScroll, { passive: true });
    el.addEventListener("wheel", handleWheel, { passive: true });
    return () => {
      el.removeEventListener("scroll", handleScroll);
      el.removeEventListener("wheel", handleWheel);
    };
  }, [scrollRef, thresholdPx]);

  useEffect(() => {
    if (!active || typeof ResizeObserver === "undefined") return;
    const scrollEl = scrollRef.current;
    const contentEl = contentRef.current;
    if (!scrollEl || !contentEl) return;

    let raf = 0;
    const observer = new ResizeObserver(() => {
      if (!stickyRef.current) return;
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        if (!stickyRef.current) return;
        scrollEl.scrollTo({ top: scrollEl.scrollHeight, behavior: "auto" });
      });
    });
    observer.observe(contentEl);
    return () => {
      cancelAnimationFrame(raf);
      observer.disconnect();
    };
  }, [active, contentRef, scrollRef]);

  return { isAtBottom, scrollToBottom, stickyRef };
}
