"use client";

import { useEffect, useState } from "react";
import { fetchReadingAskHint } from "@/lib/reading-workspace-api";

interface ReadingAskHintContext {
  /** Only an explicit learner action may opt into a billed suggestion. */
  allowModel?: boolean;
  workspaceId: string;
  materialId: string;
  materialReady: boolean;
  routeSessionId: string | null;
  sessionId: string | null;
  isStreaming: boolean;
  messageCount: number;
  locator: number;
  selection: string;
}

/** An optional composer suggestion never races session hydration or a live turn. */
export function useReadingAskHint({
  allowModel = false,
  workspaceId,
  materialId,
  materialReady,
  routeSessionId,
  sessionId,
  isStreaming,
  messageCount,
  locator,
  selection,
}: ReadingAskHintContext): string {
  const [result, setResult] = useState<{ key: string; hint: string } | null>(null);
  const enabled = Boolean(
    allowModel && workspaceId && materialId && materialReady && !isStreaming &&
    (sessionId ?? "") === (routeSessionId ?? ""),
  );
  const key = JSON.stringify([
    workspaceId, materialId, sessionId, messageCount, locator, selection,
  ]);

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    const controller = new AbortController();
    // Coalesce transient page/selection changes before starting a billed call.
    // Cancelling a request after it reaches a provider may not cancel its cost.
    const timer = window.setTimeout(() => {
      void fetchReadingAskHint(
        workspaceId,
        { sessionId: sessionId ?? "", locator, selection },
        { signal: controller.signal },
      ).then((hint) => {
        if (!cancelled) setResult({ key, hint });
      }).catch(() => {
        // The static placeholder remains usable; no automatic retry loop.
      });
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [enabled, key, workspaceId, sessionId, locator, selection]);

  // Never show a suggestion from a different material/conversation/location.
  return enabled && result?.key === key ? result.hint : "";
}
