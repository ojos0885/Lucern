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
const MAX_TRACKED_SESSIONS = 16;
const UNSCOPED_SESSION_KEY = "__unscoped__";
const ALREADY_TAGGED_RE = /\[(?:当前图解参数|Visual state)(?:[\s:：(（]|$)/i;

const snapshotsBySession = new Map<string, ObservedVisualState>();
const listeners = new Set<() => void>();

function normalizeSessionKey(sessionKey?: string | null): string | null {
  return typeof sessionKey === "string" && sessionKey.trim()
    ? sessionKey.trim()
    : null;
}

function sessionBucket(sessionKey?: string | null): string {
  return normalizeSessionKey(sessionKey) ?? UNSCOPED_SESSION_KEY;
}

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
  const cleanSession = normalizeSessionKey(input.sessionKey);
  const bucket = cleanSession ?? UNSCOPED_SESSION_KEY;

  const next: ObservedVisualState = {
    visualId: cleanId,
    title: cleanTitle,
    state: cleanState,
    updatedAt: Date.now(),
    sessionKey: cleanSession,
  };
  snapshotsBySession.delete(bucket);
  snapshotsBySession.set(bucket, next);
  while (snapshotsBySession.size > MAX_TRACKED_SESSIONS) {
    const oldestKey = snapshotsBySession.keys().next().value;
    if (oldestKey !== undefined) snapshotsBySession.delete(oldestKey);
    else break;
  }
  emitChange();
  return next;
}

export function clearObservedVisualState(
  visualId?: string,
  sessionKey?: string | null,
): void {
  if (snapshotsBySession.size === 0) return;
  let changed = false;
  if (sessionKey !== undefined) {
    const bucket = sessionBucket(sessionKey);
    const existing = snapshotsBySession.get(bucket);
    if (existing && (!visualId || existing.visualId === visualId)) {
      snapshotsBySession.delete(bucket);
      changed = true;
    }
  } else if (visualId) {
    for (const [bucket, snap] of snapshotsBySession.entries()) {
      if (snap.visualId === visualId) {
        snapshotsBySession.delete(bucket);
        changed = true;
      }
    }
  } else {
    snapshotsBySession.clear();
    changed = true;
  }
  if (changed) emitChange();
}

export function getRawObservedVisualState(): ObservedVisualState | null {
  let latest: ObservedVisualState | null = null;
  for (const snap of snapshotsBySession.values()) {
    if (!latest || snap.updatedAt >= latest.updatedAt) {
      latest = snap;
    }
  }
  return latest;
}

export function getObservedVisualState(
  sessionKey?: string | null,
  options: { now?: number; ttlMs?: number } = {},
): ObservedVisualState | null {
  const bucket = sessionBucket(sessionKey);
  const snap = snapshotsBySession.get(bucket) ?? null;
  if (!snap) return null;
  const now = options.now ?? Date.now();
  const ttlMs = options.ttlMs ?? DEFAULT_STALE_TTL_MS;
  if (now - snap.updatedAt > ttlMs) {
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
 * Preserves full learner composer text without truncating long questions.
 */
export function attachObservedVisualStateToPrompt(
  content: string,
  snapshot: ObservedVisualState | null,
): string {
  const trimmed = String(content ?? "").trim();
  if (!trimmed || !snapshot) return content;
  if (/^\/btw\b/i.test(trimmed)) return content;
  if (ALREADY_TAGGED_RE.test(trimmed)) return content;
  return formatVisualizePromptWithState(
    trimmed,
    snapshot.state,
    snapshot.title || undefined,
    { maxTextChars: Number.POSITIVE_INFINITY },
  );
}

/**
 * Return true when sending `finalContent` (derived from `originalContent`) should
 * consume & clear the active observed-state chip — covering both passively attached
 * state AND messages already tagged via in-widget `window.sendPrompt(text, state)`.
 */
export function shouldConsumeObservedVisualState(
  originalContent: string,
  finalContent: string,
): boolean {
  const trimmed = String(originalContent ?? "").trim();
  if (!trimmed || /^\/btw\b/i.test(trimmed)) return false;
  return finalContent !== originalContent || ALREADY_TAGGED_RE.test(trimmed);
}

export function resetObservedVisualStateForTest(): void {
  snapshotsBySession.clear();
  emitChange();
}
