"use client";

import { useEffect, useRef, useState } from "react";

interface StreamOptions {
  enabled?: boolean;
  /** Batch network deltas, without a character-by-character backlog. */
  batchIntervalMs?: number;
}

/** Coalesce deltas without delaying a finished, replaced or shortened answer. */
export function useSmoothStreamText(content: string, isStreaming: boolean, { enabled = true, batchIntervalMs = 40 }: StreamOptions = {}): string {
  const [shown, setShown] = useState(content);
  const lastFlush = useRef(-Infinity);
  const interval = Math.min(120, Math.max(16, batchIntervalMs));
  useEffect(() => {
    // The deadline belongs to the last flush. Frequent deltas cannot postpone it.
    const wait = enabled && isStreaming && shown && content.startsWith(shown)
      ? Math.max(0, interval - (performance.now() - lastFlush.current)) : 0;
    const timer = window.setTimeout(() => {
      lastFlush.current = performance.now();
      setShown(content);
    }, wait);
    return () => window.clearTimeout(timer);
    // shown changes only when this effect flushes. Including it schedules an
    // unnecessary second update after every flush.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [content, isStreaming, enabled, interval]);
  // Finalization and branch replacement never wait for an effect or frame.
  return !enabled || !isStreaming || !content.startsWith(shown) ? content : shown;
}
