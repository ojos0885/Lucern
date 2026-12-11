"use client";

import { useEffect, useMemo, useState } from "react";
import type { JumpRequest } from "@/components/reading/PdfDocumentView";
import { takeReaderTarget, type ReaderTarget } from "@/lib/reader-target";

/** Consume the external handoff only for the mount that survives setup cleanup. */
export function useReaderHandoff(workspaceId?: string): ReaderTarget | null {
  const [handoff, setHandoff] = useState<ReaderTarget | null>(null);
  useEffect(() => {
    let active = true;
    // Render must not consume storage. Deferring until setup completes also
    // keeps StrictMode's discarded setup from taking the only copy of a target.
    queueMicrotask(() => {
      if (active) setHandoff(takeReaderTarget(Date.now(), workspaceId));
    });
    return () => { active = false; };
  }, [workspaceId]);
  return handoff?.workspaceId && handoff.workspaceId !== workspaceId ? null : handoff;
}

/** URL changes issue a new jump; ordinary renders preserve manual navigation. */
export function useCitationDocumentJump({
  unit,
  bbox,
  bboxSpace,
  quote,
}: {
  unit: string;
  bbox?: number[];
  bboxSpace?: "normalised";
  quote?: string;
}) {
  const requested = useMemo(() => {
    const locator = Number.parseInt(unit, 10);
    return Number.isFinite(locator) && locator > 0
      ? { locator, bbox, bboxSpace, quote }
      : null;
  }, [unit, bbox, bboxSpace, quote]);
  const [appliedRequest, setAppliedRequest] = useState(requested);
  const [documentJump, setDocumentJump] = useState<JumpRequest | null>(() =>
    requested ? { ...requested, nonce: 1 } : null,
  );
  // Adjust only when these navigation inputs change. Applying an effect after
  // paint would give the reader a stale jump for one render before replacing it.
  if (requested !== appliedRequest) {
    setAppliedRequest(requested);
    if (requested) {
      setDocumentJump(current => ({ ...requested, nonce: (current?.nonce ?? 0) + 1 }));
    }
  }
  return [documentJump, setDocumentJump] as const;
}
