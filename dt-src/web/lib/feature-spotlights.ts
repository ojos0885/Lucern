"use client";

import { browserStorage } from "@/shared/storage";

const DISMISSED_KEY = "dt.featureSpotlights.dismissed.v1";
const CHANGE_EVENT = "dt:feature-spotlights-changed";

let cachedRaw: string | null | undefined;
let cachedSet: ReadonlySet<string> = new Set();

function readDismissedSet(): ReadonlySet<string> {
  if (typeof window === "undefined") return cachedSet;
  const raw = browserStorage.readRaw("local", DISMISSED_KEY);
  if (raw === cachedRaw) return cachedSet;
  cachedRaw = raw;
  if (!raw) {
    cachedSet = new Set();
    return cachedSet;
  }
  try {
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      cachedSet = new Set(parsed.filter((item): item is string => typeof item === "string"));
      return cachedSet;
    }
  } catch {
    // Corrupted local storage value falls back cleanly to empty set.
  }
  cachedSet = new Set();
  return cachedSet;
}

function emitChange(): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

export function getDismissedSpotlightsSnapshot(): ReadonlySet<string> {
  return readDismissedSet();
}

const EMPTY_SET: ReadonlySet<string> = new Set();
export function getServerSpotlightsSnapshot(): ReadonlySet<string> {
  return EMPTY_SET;
}

export function subscribeFeatureSpotlights(callback: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = () => callback();
  window.addEventListener(CHANGE_EVENT, handler);
  window.addEventListener("storage", handler);
  return () => {
    window.removeEventListener(CHANGE_EVENT, handler);
    window.removeEventListener("storage", handler);
  };
}

export function isSpotlightDismissed(id: string): boolean {
  return readDismissedSet().has(id);
}

export function dismissSpotlight(id: string): void {
  if (typeof window === "undefined" || !id) return;
  const next = new Set(readDismissedSet());
  if (next.has(id)) return;
  next.add(id);
  const serialized = JSON.stringify(Array.from(next));
  browserStorage.writeRaw("local", DISMISSED_KEY, serialized);
  cachedRaw = serialized;
  cachedSet = next;
  emitChange();
}

export function resetAllFeatureSpotlights(): void {
  if (typeof window === "undefined") return;
  browserStorage.writeRaw("local", DISMISSED_KEY, "[]");
  cachedRaw = "[]";
  cachedSet = new Set();
  emitChange();
}
