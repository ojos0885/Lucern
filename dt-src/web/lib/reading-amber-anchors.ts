import { useEffect, useState } from "react";
import { browserStorage } from "@/shared/storage";
import type { NormalisedRect } from "@/lib/reading-api";

export interface AmberAnchorItem {
  anchorId: string;
  materialId: string;
  locator: number;
  rects: NormalisedRect[];
  quote: string;
  question: string;
  source: "text" | "snip" | "hook";
  createdAt: number;
}

export const AMBER_ANCHORS_CHANGED_EVENT = "dt:reading-amber-anchors-changed";
export const READER_FOCUS_AMBER_ANCHOR_EVENT = "dt:reading-focus-amber-anchor";

const STORAGE_PREFIX = "dt.reading.amberAnchors.v1:";
const MAX_ANCHORS_PER_MATERIAL = 60;

function storageKey(materialId: string): string {
  return `${STORAGE_PREFIX}${materialId}`;
}

export function loadAmberAnchors(materialId: string | null | undefined): AmberAnchorItem[] {
  if (!materialId) return [];
  const raw = browserStorage.readRaw("local", storageKey(materialId));
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is AmberAnchorItem =>
        Boolean(item) &&
        typeof item === "object" &&
        typeof item.anchorId === "string" &&
        typeof item.materialId === "string" &&
        typeof item.locator === "number" &&
        Array.isArray(item.rects),
    );
  } catch {
    return [];
  }
}

export function saveAmberAnchor(anchor: AmberAnchorItem): AmberAnchorItem {
  if (!anchor.materialId) return anchor;
  const existing = loadAmberAnchors(anchor.materialId);
  const filtered = existing.filter((item) => item.anchorId !== anchor.anchorId);
  const next = [...filtered, anchor].slice(-MAX_ANCHORS_PER_MATERIAL);
  browserStorage.writeRaw("local", storageKey(anchor.materialId), JSON.stringify(next));
  if (typeof window !== "undefined") {
    window.dispatchEvent(
      new CustomEvent(AMBER_ANCHORS_CHANGED_EVENT, {
        detail: { materialId: anchor.materialId, anchorId: anchor.anchorId },
      }),
    );
  }
  return anchor;
}

export function removeAmberAnchor(materialId: string, anchorId: string): void {
  if (!materialId || !anchorId) return;
  const existing = loadAmberAnchors(materialId);
  const next = existing.filter((item) => item.anchorId !== anchorId);
  browserStorage.writeRaw("local", storageKey(materialId), JSON.stringify(next));
  if (typeof window !== "undefined") {
    window.dispatchEvent(
      new CustomEvent(AMBER_ANCHORS_CHANGED_EVENT, {
        detail: { materialId, anchorId },
      }),
    );
  }
}

const AMBER_PULSE_DURATION_MS = 1500;
let pendingAmberPulse: {
  anchorId: string;
  materialId: string;
  locator: number;
  expiresAt: number;
} | null = null;

export function focusAmberAnchor(
  anchor: Pick<AmberAnchorItem, "anchorId" | "materialId" | "locator" | "rects" | "quote">,
  options?: { skipReaderJump?: boolean },
): void {
  pendingAmberPulse = {
    anchorId: anchor.anchorId,
    materialId: anchor.materialId,
    locator: anchor.locator,
    expiresAt: Date.now() + AMBER_PULSE_DURATION_MS,
  };
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent(READER_FOCUS_AMBER_ANCHOR_EVENT, {
      detail: { anchor, skipReaderJump: Boolean(options?.skipReaderJump) },
    }),
  );
}

export function createAmberAnchorId(): string {
  return `amber-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
}

/**
 * Subscribe to persisted warm-amber anchors for a single PDF page and listen
 * for micro-pulse focus signals dispatched when the learner clicks a question's anchor pill.
 */
export function usePageAmberAnchors(
  materialId: string | null | undefined,
  locator: number,
): { anchors: AmberAnchorItem[]; pulsingAnchorId: string | null } {
  const [anchors, setAnchors] = useState<AmberAnchorItem[]>(() =>
    loadAmberAnchors(materialId).filter((a) => a.locator === locator),
  );
  const [pulsingAnchorId, setPulsingAnchorId] = useState<string | null>(null);

  useEffect(() => {
    const sync = () => {
      setAnchors(loadAmberAnchors(materialId).filter((a) => a.locator === locator));
    };
    sync();
    const onChanged = (event: Event) => {
      const detail = (event as CustomEvent<{ materialId?: string }>).detail;
      if (!detail?.materialId || detail.materialId === materialId) {
        sync();
      }
    };
    const onStorage = (event: StorageEvent) => {
      if (!event.key || (materialId && event.key === storageKey(materialId))) {
        sync();
      }
    };
    let pulseTimer: number | null = null;
    const triggerPulse = (anchorId: string, durationMs: number) => {
      setPulsingAnchorId(anchorId);
      if (pulseTimer !== null) window.clearTimeout(pulseTimer);
      pulseTimer = window.setTimeout(() => {
        setPulsingAnchorId((cur) => (cur === anchorId ? null : cur));
      }, Math.max(200, durationMs));
    };
    if (
      pendingAmberPulse &&
      pendingAmberPulse.materialId === materialId &&
      pendingAmberPulse.locator === locator
    ) {
      const remaining = pendingAmberPulse.expiresAt - Date.now();
      if (remaining > 0) {
        triggerPulse(pendingAmberPulse.anchorId, remaining);
      } else {
        pendingAmberPulse = null;
      }
    }
    const onFocus = (event: Event) => {
      const detail = (event as CustomEvent<{ anchor?: AmberAnchorItem }>).detail;
      const target = detail?.anchor;
      if (!target || target.materialId !== materialId || target.locator !== locator) return;
      triggerPulse(target.anchorId, AMBER_PULSE_DURATION_MS);
    };
    window.addEventListener(AMBER_ANCHORS_CHANGED_EVENT, onChanged);
    window.addEventListener("storage", onStorage);
    window.addEventListener(READER_FOCUS_AMBER_ANCHOR_EVENT, onFocus);
    return () => {
      if (pulseTimer !== null) window.clearTimeout(pulseTimer);
      window.removeEventListener(AMBER_ANCHORS_CHANGED_EVENT, onChanged);
      window.removeEventListener("storage", onStorage);
      window.removeEventListener(READER_FOCUS_AMBER_ANCHOR_EVENT, onFocus);
    };
  }, [materialId, locator]);

  return { anchors, pulsingAnchorId };
}
