"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

interface AutoScrollOptions {
  hasMessages: boolean;
  isStreaming: boolean;
  composerHeight: number;
  messageCount: number;
  lastMessageContent?: string;
  lastEventCount?: number;
  sessionId?: string | null;
}

const SCROLLED_AWAY_THRESHOLD = 160;

/** Follow layout changes until the reader intentionally leaves the live end.
 * Observe content size, not an arbitrary post-stream timeout: markdown, images
 * and disclosure animations can settle independently of the transport.
 * The scroll root must retain overflow-anchor: none to avoid competing writers.
 */
export function useChatAutoScroll({
  hasMessages, isStreaming, composerHeight, messageCount,
  lastMessageContent, lastEventCount,
  sessionId,
}: AutoScrollOptions) {
  const containerRef = useRef<HTMLDivElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const shouldAutoScrollRef = useRef(true);
  const scrolledAwayRef = useRef(false);
  const [isScrolledAway, setIsScrolledAway] = useState(false);
  const lastTop = useRef(0);
  const lastSession = useRef(sessionId);

  const syncScrolledAway = useCallback((container: HTMLDivElement | null, following = shouldAutoScrollRef.current) => {
    if (!container) return;
    const remaining = container.scrollHeight - container.scrollTop - container.clientHeight;
    const next = !following && remaining > SCROLLED_AWAY_THRESHOLD;
    if (scrolledAwayRef.current !== next) {
      scrolledAwayRef.current = next;
      setIsScrolledAway(next);
    }
  }, []);

  // Layout can clamp scrollTop to a smaller maximum. Only movement above
  // that clamped position indicates a deliberate upward scroll.
  const expectedTop = useCallback((container: HTMLDivElement) =>
    Math.min(lastTop.current, Math.max(0, container.scrollHeight - container.clientHeight)), []);

  const pinToBottom = useCallback(() => {
    const container = containerRef.current;
    if (!container) return;
    container.scrollTop = container.scrollHeight;
    lastTop.current = container.scrollTop;
    syncScrolledAway(container, true);
  }, [syncScrolledAway]);

  const followLayout = useCallback(() => {
    const container = containerRef.current;
    if (!container) return;
    // A scrollbar drag can have moved the viewport before its scroll event
    // runs. Never overwrite that movement with a streaming or resize update.
    if (container.scrollTop < expectedTop(container) - 4) {
      shouldAutoScrollRef.current = false;
    }
    if (shouldAutoScrollRef.current) pinToBottom();
    else {
      lastTop.current = container.scrollTop;
      syncScrolledAway(container);
    }
  }, [expectedTop, pinToBottom, syncScrolledAway]);

  useLayoutEffect(() => {
    if (lastSession.current !== sessionId || !hasMessages) {
      lastTop.current = 0;
      lastSession.current = sessionId;
    }
    if (hasMessages) followLayout();
  }, [followLayout, hasMessages, isStreaming, messageCount,
    lastMessageContent, lastEventCount, composerHeight, sessionId]);

  const handleScroll = useCallback(() => {
    const container = containerRef.current;
    if (!container) return;
    const expected = expectedTop(container);
    const remaining = container.scrollHeight - container.scrollTop - container.clientHeight;
    if (container.scrollTop < expected - 4) shouldAutoScrollRef.current = false;
    else if (remaining < 80 && container.scrollTop > expected + 4) shouldAutoScrollRef.current = true;
    lastTop.current = container.scrollTop;
    syncScrolledAway(container);
  }, [expectedTop, syncScrolledAway]);

  useEffect(() => {
    if (!hasMessages) return;
    const container = containerRef.current;
    if (!container) return;
    let rafId = 0;
    const schedule = () => {
      if (rafId) return;
      rafId = requestAnimationFrame(() => {
        rafId = 0;
        followLayout();
      });
    };
    // A scrollport's own box does not grow with scrollHeight. Observe its
    // content children too: main chat has a wrapper, PartnerChat has rows.
    const observed = new Set<Element>();
    const resize = new ResizeObserver(schedule);
    const observeContent = () => {
      const targets = new Set<Element>([container, ...container.children]);
      for (const target of observed) {
        if (!targets.has(target)) { resize.unobserve(target); observed.delete(target); }
      }
      for (const target of targets) {
        if (!observed.has(target)) { resize.observe(target); observed.add(target); }
      }
      schedule();
    };
    const mutations = new MutationObserver(observeContent);
    mutations.observe(container, { childList: true, subtree: true });
    container.addEventListener("load", schedule, true);
    observeContent();

    const release = () => {
      shouldAutoScrollRef.current = false;
      syncScrolledAway(container, false);
    };
    const onWheel = (event: WheelEvent) => {
      if (event.deltaY < 0) release();
    };
    let touchY = 0;
    const onTouchStart = (event: TouchEvent) => { touchY = event.touches[0]?.clientY ?? 0; };
    const onTouchMove = (event: TouchEvent) => {
      const y = event.touches[0]?.clientY ?? 0;
      if (y - touchY > 4) release();
      touchY = y;
    };
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target;
      if (target instanceof Element && target.closest("input,textarea,[contenteditable='true']")) return;
      if (["ArrowUp", "PageUp", "Home"].includes(event.key) || (event.key === " " && event.shiftKey)) release();
    };
    const onPointerDown = (event: PointerEvent) => {
      // Opening a trace/citation is deliberate browsing, not late model output.
      // Sending/answering re-arms follow at the existing caller-owned boundary.
      const target = event.target;
      if (target instanceof Element && target.closest("button,a,summary,[role='button']")) release();
    };
    container.addEventListener("wheel", onWheel, { passive: true });
    container.addEventListener("touchstart", onTouchStart, { passive: true });
    container.addEventListener("touchmove", onTouchMove, { passive: true });
    container.addEventListener("keydown", onKeyDown);
    container.addEventListener("pointerdown", onPointerDown, true);
    return () => {
      resize.disconnect(); mutations.disconnect();
      container.removeEventListener("load", schedule, true);
      container.removeEventListener("wheel", onWheel);
      container.removeEventListener("touchstart", onTouchStart);
      container.removeEventListener("touchmove", onTouchMove);
      container.removeEventListener("keydown", onKeyDown);
      container.removeEventListener("pointerdown", onPointerDown, true);
      if (rafId) cancelAnimationFrame(rafId);
    };
  }, [hasMessages, followLayout, syncScrolledAway]);

  const scrollToBottom = useCallback((_behavior: ScrollBehavior) => {
    void _behavior;
    pinToBottom();
  }, [pinToBottom]);

  return {
    containerRef,
    endRef,
    shouldAutoScrollRef,
    scrollToBottom,
    handleScroll,
    isScrolledAway: hasMessages && isScrolledAway,
  };
}
