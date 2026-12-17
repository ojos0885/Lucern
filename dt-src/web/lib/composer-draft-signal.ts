"use client";

import { useSyncExternalStore } from "react";

export interface ComposerDraftSignal {
  getSnapshot: () => boolean;
  set: (hasDraft: boolean) => void;
  subscribe: (listener: () => void) => () => void;
}

const NOOP_SUBSCRIBE = () => () => {};

/**
 * Lightweight external store for composer draft presence (empty vs non-empty).
 *
 * Keeps draft transitions out of `ChatWorkspace` React state so typing in a
 * long session never invalidates `memo(ChatConversationPane)` or
 * `memo(ChatMessageList)` while still letting `TurnStageBar` react instantly.
 */
export function createComposerDraftSignal(initial = false): ComposerDraftSignal {
  let current = Boolean(initial);
  const listeners = new Set<() => void>();

  return {
    getSnapshot: () => current,
    set: (next: boolean) => {
      const normalized = Boolean(next);
      if (normalized === current) return;
      current = normalized;
      for (const listener of listeners) {
        listener();
      }
    },
    subscribe: (listener: () => void) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}

export function useComposerDraftSignal(
  signal: ComposerDraftSignal | null | undefined,
  fallback = false,
): boolean {
  return useSyncExternalStore(
    signal ? signal.subscribe : NOOP_SUBSCRIBE,
    () => (signal ? signal.getSnapshot() : fallback),
    () => fallback,
  );
}
