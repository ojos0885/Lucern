"use client";

import { useCallback, useEffect, useMemo, useState, type Dispatch, type SetStateAction } from "react";
import type { JumpRequest } from "@/components/reading/PdfDocumentView";
import type { Citation } from "@/lib/citation-sources";
import { takeReaderTarget, type ReaderTarget } from "@/lib/reader-target";
import type { ReadingLibraryMaterial, ReadingWorkspaceTab } from "@/lib/reading-workspace-api";

export type JumpToCitationHandler = (
  citation: Citation,
  targetPage: number,
  options?: { compare?: boolean },
) => boolean | Promise<boolean>;

/** In-place jump for citations targeting a material already open in this workspace. */
export function useWorkspaceCitationJump({
  tabs,
  activeMaterialId,
  switchMaterial,
  setActiveLocator,
  reportViewport,
  setDocumentJump,
  onLocatorOnly,
}: {
  tabs: ReadingWorkspaceTab[] | undefined;
  activeMaterialId: string | null | undefined;
  switchMaterial: (candidate: ReadingLibraryMaterial) => Promise<void>;
  setActiveLocator: (locator: number) => void;
  reportViewport: (payload: { locator: number }) => void;
  setDocumentJump: Dispatch<SetStateAction<JumpRequest | null>>;
  onLocatorOnly: () => void;
}): JumpToCitationHandler {
  return useCallback(
    async (citation, targetPage, options) => {
      if (options?.compare) return false;
      const list = tabs ?? [];
      const digestId = citation.digest ? citation.digest.slice(0, 16) : "";
      const matchingTab =
        list.find(
          (tab) =>
            tab.material.material_id === citation.materialId ||
            (digestId && tab.material.material_id === digestId),
        ) ??
        (list.length === 1 &&
        citation.title &&
        (list[0].material.title === citation.title ||
          list[0].material.filename === citation.title)
          ? list[0]
          : undefined);
      if (!matchingTab) return false;
      if (activeMaterialId !== matchingTab.material.material_id) {
        await switchMaterial(matchingTab.material);
      }
      const sameAsCited = targetPage === citation.readerPage;
      const quote = sameAsCited ? citation.quote : undefined;
      setActiveLocator(targetPage);
      reportViewport({ locator: targetPage });
      setDocumentJump((current) => ({
        locator: targetPage,
        ...(sameAsCited && citation.bbox ? { bbox: citation.bbox } : {}),
        ...(sameAsCited && citation.bboxSpace ? { bboxSpace: citation.bboxSpace } : {}),
        ...(quote ? { quote } : {}),
        nonce: (current?.nonce ?? 0) + 1,
      }));
      if (citation.locatorOnly) onLocatorOnly();
      return true;
    },
    [activeMaterialId, onLocatorOnly, reportViewport, setActiveLocator, setDocumentJump, switchMaterial, tabs],
  );
}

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
