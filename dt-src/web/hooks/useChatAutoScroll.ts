"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

interface AutoScrollOptions {
  hasMessages: boolean;
  isStreaming: boolean;
  composerHeight: number;
  messageCount: number;
  lastMessageContent?: string;
  lastEventCount?: number;
  /** Opt-in for the main transcript; history loads must not count as completion. */
  completionSessionId?: string | null;
  completionMessageId?: string;
  focusCompletedAnswer?: boolean;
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
  completionSessionId, completionMessageId, focusCompletedAnswer = false,
}: AutoScrollOptions) {
  const containerRef = useRef<HTMLDivElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const shouldAutoScrollRef = useRef(true);
  const scrolledAwayRef = useRef(false);
  const [isScrolledAway, setIsScrolledAway] = useState(false);
  const positionRef = useRef({ top: 0, height: 0, viewport: 0 });
  const answerAnchorRef = useRef<HTMLElement | null>(null);
  const previousTurnRef = useRef({ isStreaming, sessionId: completionSessionId });

  const syncScrolledAway = useCallback((container: HTMLDivElement | null, following = shouldAutoScrollRef.current) => {
    if (!container) return;
    const remaining = container.scrollHeight - container.scrollTop - container.clientHeight;
    const next = !following && remaining > SCROLLED_AWAY_THRESHOLD;
    if (scrolledAwayRef.current !== next) {
      scrolledAwayRef.current = next;
      setIsScrolledAway(next);
    }
  }, []);

  const rememberPosition = useCallback((container: HTMLDivElement) => {
    positionRef.current = {
      top: container.scrollTop,
      height: container.scrollHeight,
      viewport: container.clientHeight,
    };
  }, []);

  const pinToBottom = useCallback(() => {
    answerAnchorRef.current = null;
    const container = containerRef.current;
    if (!container) return;
    container.scrollTop = container.scrollHeight;
    rememberPosition(container);
    syncScrolledAway(container, true);
  }, [rememberPosition, syncScrolledAway]);

  const pinToAnswer = useCallback(() => {
    const container = containerRef.current;
    const anchor = answerAnchorRef.current;
    if (!container || !anchor || !container.contains(anchor)) {
      answerAnchorRef.current = null;
      return;
    }
    // Clear the transcript's top fade. Keep the same line visible while late
    // images/formulas settle, until the reader scrolls or opens a citation.
    container.scrollTop += anchor.getBoundingClientRect().top - container.getBoundingClientRect().top - 56;
    rememberPosition(container);
    syncScrolledAway(container, false);
  }, [rememberPosition, syncScrolledAway]);

  useLayoutEffect(() => {
    const previous = previousTurnRef.current;
    const sameSession = previous.sessionId === completionSessionId;
    previousTurnRef.current = { isStreaming, sessionId: completionSessionId };
    if (!sameSession || isStreaming) answerAnchorRef.current = null;
    if (sameSession && previous.isStreaming && !isStreaming && focusCompletedAnswer &&
        completionMessageId && shouldAutoScrollRef.current) {
      const rows = containerRef.current?.querySelectorAll<HTMLElement>("[data-chat-message-id]");
      const row = Array.from(rows ?? []).find(element => element.dataset.chatMessageId === completionMessageId);
      answerAnchorRef.current = row?.querySelector<HTMLElement>("[data-chat-final-answer] [data-chat-answer-text]") ?? null;
      if (answerAnchorRef.current) shouldAutoScrollRef.current = false;
    }
    if (answerAnchorRef.current) pinToAnswer();
    else if (hasMessages && shouldAutoScrollRef.current) pinToBottom();
  }, [pinToBottom, pinToAnswer, hasMessages, isStreaming, messageCount,
    lastMessageContent, lastEventCount, composerHeight, completionSessionId,
    completionMessageId, focusCompletedAnswer]);

  const handleScroll = useCallback(() => {
    const container = containerRef.current;
    if (!container) return;
    const previous = positionRef.current;
    // The browser clamps scrollTop when content shrinks. That is not a user
    // gesture. Growth never moves it (overflow-anchor: none), so whatever the
    // layout did, the position without the reader is at most the new maximum.
    // Comparing against that keeps a scrollbar drag during streaming, when the
    // reply grows between the drag and its scroll event, a gesture (#2072).
    const max = Math.max(0, container.scrollHeight - container.clientHeight);
    const expected = Math.min(previous.top, max);
    if (Math.abs(container.scrollTop - expected) > 4) answerAnchorRef.current = null;
    const remaining = container.scrollHeight - container.scrollTop - container.clientHeight;
    if (remaining < 80 && (shouldAutoScrollRef.current || container.scrollTop > expected + 4)) {
      shouldAutoScrollRef.current = true;
    }
    else if (container.scrollTop < expected - 4) shouldAutoScrollRef.current = false;
    rememberPosition(container);
    syncScrolledAway(container);
  }, [rememberPosition, syncScrolledAway]);

  useEffect(() => {
    if (!hasMessages) return;
    const container = containerRef.current;
    if (!container) return;
    let rafId = 0;
    const schedule = () => {
      if (rafId) return;
      rafId = requestAnimationFrame(() => {
        rafId = 0;
        if (shouldAutoScrollRef.current) pinToBottom();
        else if (answerAnchorRef.current) pinToAnswer();
        else {
          rememberPosition(container);
          syncScrolledAway(container);
        }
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
      answerAnchorRef.current = null;
      shouldAutoScrollRef.current = false;
      syncScrolledAway(container, false);
    };
    const onWheel = (event: WheelEvent) => {
      if (event.deltaY !== 0) answerAnchorRef.current = null;
      if (event.deltaY < 0) release();
    };
    let touchY = 0;
    const onTouchStart = (event: TouchEvent) => { touchY = event.touches[0]?.clientY ?? 0; };
    const onTouchMove = (event: TouchEvent) => {
      const y = event.touches[0]?.clientY ?? 0;
      if (Math.abs(y - touchY) > 4) answerAnchorRef.current = null;
      if (y - touchY > 4) release();
      touchY = y;
    };
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target;
      if (target instanceof Element && target.closest("input,textarea,[contenteditable='true']")) return;
      if (["ArrowDown", "PageDown", "End", " "].includes(event.key)) answerAnchorRef.current = null;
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
  }, [hasMessages, pinToBottom, pinToAnswer, rememberPosition, syncScrolledAway]);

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
