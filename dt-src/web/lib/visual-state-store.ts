/**
 * Session-scoped passive observation store for interactive visual slider/control states.
 *
 * Mirrors OpenMAIC's `chat-observation.ts` contract: when a learner tweaks a slider
 * inside an inline visual or side-canvas artifact and then types directly into the
 * Chat / Reading / Mastery composer (without clicking an in-widget button), the
 * composer can transparently attach the latest active parameter snapshot — with
 * one-click manual clearing, strict sanitization, and freshness/session scoping
 * to prevent stale cross-topic pollution.
 */

import {
  formatVisualizePromptWithState,
  sanitizeVisualState,
  type VisualStateSnapshot,
} from "@/lib/visual-artifact-bridge";

export interface ObservedVisualState {
  visualId: string;
  title: string;
  state: VisualStateSnapshot;
  updatedAt: number;
  sessionKey: string | null;
}

const DEFAULT_STALE_TTL_MS = 15 * 60 * 1000;
const ALREADY_TAGGED_RE = /\[(?:当前图解参数|Visual state)(?:[\s:：(（]|$)/i;

let currentSnapshot: ObservedVisualState | null = null;
const listeners = new Set<() => void>();

function emitChange(): void {
  for (const listener of listeners) {
    try {
      listener();
    } catch {
      /* isolate subscriber errors */
    }
  }
}

export function publishObservedVisualState(input: {
  visualId: string;
  title?: string;
  state: unknown;
  sessionKey?: string | null;
}): ObservedVisualState | null {
  const cleanState = sanitizeVisualState(input.state);
  if (!cleanState) return null;
  const cleanId = String(input.visualId || "").trim().slice(0, 120) || "active-visual";
  const cleanTitle = String(input.title || "")
    .replace(/[\r\n\t]+/g, " ")
    .trim()
    .slice(0, 60);
  const cleanSession =
    typeof input.sessionKey === "string" && input.sessionKey.trim()
      ? input.sessionKey.trim()
      : null;

  const next: ObservedVisualState = {
    visualId: cleanId,
    title: cleanTitle,
    state: cleanState,
    updatedAt: Date.now(),
    sessionKey: cleanSession,
  };
  currentSnapshot = next;
  emitChange();
  return next;
}

export function clearObservedVisualState(visualId?: string): void {
  if (!currentSnapshot) return;
  if (visualId && currentSnapshot.visualId !== visualId) return;
  currentSnapshot = null;
  emitChange();
}

export function getRawObservedVisualState(): ObservedVisualState | null {
  return currentSnapshot;
}

export function getObservedVisualState(
  sessionKey?: string | null,
  options: { now?: number; ttlMs?: number } = {},
): ObservedVisualState | null {
  const snap = currentSnapshot;
  if (!snap) return null;
  const now = options.now ?? Date.now();
  const ttlMs = options.ttlMs ?? DEFAULT_STALE_TTL_MS;
  if (now - snap.updatedAt > ttlMs) {
    return null;
  }
  const normalizedTarget =
    typeof sessionKey === "string" && sessionKey.trim() ? sessionKey.trim() : null;
  if (snap.sessionKey && normalizedTarget && snap.sessionKey !== normalizedTarget) {
    return null;
  }
  return snap;
}

export function subscribeObservedVisualState(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function formatObservedVisualStateSummary(
  state: VisualStateSnapshot,
  maxPairs = 4,
): string {
  const entries = Object.entries(state);
  if (entries.length === 0) return "";
  const shown = entries
    .slice(0, maxPairs)
    .map(([k, v]) => `${k}=${String(v)}`)
    .join(", ");
  return entries.length > maxPairs ? `${shown} …` : shown;
}

/**
 * Attach the currently observed visual slider state to a learner's outgoing message
 * unless the message already carries an explicit state tag or is a `/btw` command.
 */
export function attachObservedVisualStateToPrompt(
  content: string,
  snapshot: ObservedVisualState | null,
): string {
  const trimmed = String(content ?? "").trim();
  if (!trimmed || !snapshot) return content;
  if (/^\/btw\b/i.test(trimmed)) return content;
  if (ALREADY_TAGGED_RE.test(trimmed)) return content;
  return formatVisualizePromptWithState(trimmed, snapshot.state, snapshot.title || undefined);
}

export function resetObservedVisualStateForTest(): void {
  currentSnapshot = null;
  emitChange();
}
