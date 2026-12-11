"use client";

import { useEffect, useRef } from "react";
import {
  getReadingTurnState,
  subscribeReadingViewport,
} from "@/lib/reading-turn-state";

/**
 * A 2px reading-progress line pinned to the top of the viewport.
 *
 * Why fixed and not part of the layout: the reader is a three-column shell with
 * resizable panes, and a line in the flow would move every pane by 2px whenever
 * it appears. Fixed + pointer-events:none keeps it purely additive.
 *
 * The scroll container is ReaderPane's `.dt-reader-scroll`; the component
 * re-resolves it when the pane remounts (switching material swaps the node).
 * Progress is written as a transform so no layout is triggered while scrolling.
 */
export default function ReadingProgressLine() {
  const barRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const reduced = window.matchMedia?.(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    const bar = barRef.current;
    if (!bar) return;
    if (reduced) bar.style.transition = "none";

    let scroller: HTMLElement | null = null;
    let observedChild: Element | null = null;
    let maxScroll = 0;
    let measuredFallback = false;
    let frame = 0;

    const measureMax = () => {
      maxScroll = scroller
        ? Math.max(0, scroller.scrollHeight - scroller.clientHeight)
        : 0;
    };

    const resolve = (): HTMLElement | null => {
      const nodes = Array.from(
        document.querySelectorAll<HTMLElement>(".dt-reader-scroll"),
      );
      // The visible pane wins when a comparison view mounts two readers.
      return (
        nodes.find(node => node.getClientRects().length > 0) ?? nodes[0] ?? null
      );
    };

    let resize: ResizeObserver | null = null;
    const syncObservedChild = () => {
      if (!resize || !scroller) return;
      const child = scroller.firstElementChild;
      if (child && child !== observedChild) {
        resize.disconnect();
        resize.observe(scroller);
        observedChild = child;
        resize.observe(child);
      }
    };

    const paint = () => {
      frame = 0;
      if (!scroller) {
        bar.style.opacity = "0";
        return;
      }
      const scrollTop = scroller.scrollTop;
      if (maxScroll <= 0 && (scrollTop > 0 || !measuredFallback)) {
        measuredFallback = true;
        measureMax();
        if (maxScroll > 0) syncObservedChild();
      }
      const max = maxScroll;
      const ratio =
        max > 0 ? Math.min(1, Math.max(0, scrollTop / max)) : 0;
      bar.style.transform = `scaleX(${ratio})`;
      // At the very top there is nothing to report; at the end the line is full.
      bar.style.opacity = max > 0 && ratio > 0.002 ? "1" : "0";
    };

    const schedule = () => {
      if (frame) return;
      frame = window.requestAnimationFrame(paint);
    };

    resize =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(() => {
            measuredFallback = false;
            measureMax();
            syncObservedChild();
            schedule();
          });
    const bind = (candidate?: HTMLElement) => {
      const next = candidate ?? resolve();
      if (next !== scroller) {
        resize?.disconnect();
        observedChild = null;
        scroller = next;
        if (scroller) {
          resize?.observe(scroller);
          if (scroller.firstElementChild) {
            observedChild = scroller.firstElementChild;
            resize?.observe(observedChild);
          }
        }
      } else {
        syncObservedChild();
      }
      measuredFallback = false;
      measureMax();
      schedule();
    };
    const onScroll = (event: Event) => {
      const node = event.target;
      if (node === scroller && scroller) {
        schedule();
        return;
      }
      if (node instanceof HTMLElement && node.matches(".dt-reader-scroll"))
        bind(node);
    };
    const onResize = () => bind();
    let owner = getReadingTurnState();
    let ownerFrame = 0;
    const unsubscribe = subscribeReadingViewport(() => {
      const current = getReadingTurnState();
      if (
        current.workspaceId === owner.workspaceId &&
        current.materialId === owner.materialId
      )
        return;
      owner = current;
      window.cancelAnimationFrame(ownerFrame);
      ownerFrame = window.requestAnimationFrame(() => bind());
    });
    bind();
    document.addEventListener("scroll", onScroll, {
      capture: true,
      passive: true,
    });
    window.addEventListener("resize", onResize);
    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      window.cancelAnimationFrame(ownerFrame);
      unsubscribe();
      document.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onResize);
      resize?.disconnect();
    };
  }, []);

  return (
    <div
      aria-hidden="true"
      style={{
        position: "fixed",
        top: 0,
        left: 0,
        right: 0,
        height: "2px",
        zIndex: 40,
        pointerEvents: "none",
        contain: "layout paint",
      }}
    >
      <div
        ref={barRef}
        style={{
          height: "100%",
          width: "100%",
          transform: "scaleX(0)",
          transformOrigin: "0 50%",
          background: "var(--dt-color-primary)",
          opacity: 0,
          transition: "opacity 120ms linear",
        }}
      />
    </div>
  );
}
