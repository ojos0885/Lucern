"use client";

import { browserStorage } from "@/shared/storage";

const ANNOTATIONS_REVISION_KEY = "dt.reader.annotationsRevision";

let revisionSeq = 0;

const TAB_ID =
  typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID().slice(0, 8)
    : Math.random().toString(36).slice(2, 10);

/** Announce that this tab changed the marks on `materialId`. */
export function publishAnnotationsChange(materialId: string): void {
  if (typeof window === "undefined") return;
  revisionSeq += 1;
  try {
    browserStorage.writeRaw(
      "local",
      ANNOTATIONS_REVISION_KEY,
      JSON.stringify({ materialId, at: Date.now(), seq: revisionSeq, tab: TAB_ID }),
    );
  } catch {
    // Storage can be denied (private mode or restricted iframe); cross-tab sync is opportunistic.
  }
}

/**
 * Run `listener` when another tab reports a change to `materialId`.
 *
 * Returns an unsubscribe function. Storage events do not fire in the tab that
 * wrote them, so this never reacts to the local tab's own writes.
 */
export function subscribeToAnnotationsChange(
  materialId: string | null,
  listener: () => void,
): () => void {
  if (typeof window === "undefined" || !materialId) return () => undefined;
  const onStorage = (event: StorageEvent) => {
    if (event.key !== ANNOTATIONS_REVISION_KEY || !event.newValue) return;
    if (event.storageArea && event.storageArea !== window.localStorage) return;
    try {
      const payload = JSON.parse(event.newValue) as { materialId?: string };
      if (payload.materialId === materialId) listener();
    } catch {
      // Malformed payload is ignored; subsequent real writes recover cleanly.
    }
  };
  window.addEventListener("storage", onStorage);
  return () => window.removeEventListener("storage", onStorage);
}
