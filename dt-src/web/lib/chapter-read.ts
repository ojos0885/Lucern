"use client";

import { useCallback, useMemo, useState } from "react";
import { browserStorage } from "@/shared/storage";

/**
 * Chapter "read" marks are a learner's own record, so they live in this browser
 * only — same policy as reading display preferences. They are keyed by the
 * material id so two books with identically named chapters stay independent.
 */
const STORAGE_KEY = "deeptutor-read-chapters";

type Store = Record<string, string[]>;

function readStore(): Store {
  try {
    const raw = browserStorage.readRaw("local", STORAGE_KEY);
    const parsed = raw ? (JSON.parse(raw) as unknown) : null;
    return parsed && typeof parsed === "object" ? (parsed as Store) : {};
  } catch {
    return {};
  }
}

function writeStore(store: Store): void {
  try {
    browserStorage.writeRaw("local", STORAGE_KEY, JSON.stringify(store));
  } catch {
    // Quota or a disabled storage backend: the mark simply does not persist.
  }
}

export function useChapterReadState(scope: string) {
  const [state, setState] = useState<{ scope: string; ids: Set<string> }>(() => ({
    scope,
    ids: new Set(readStore()[scope] ?? []),
  }));

  // Derive synchronously when scope switches instead of calling setState in an effect.
  const ids = useMemo(
    () => (state.scope === scope ? state.ids : new Set(readStore()[scope] ?? [])),
    [scope, state],
  );

  const toggle = useCallback(
    (id: string) => {
      setState((current) => {
        const base =
          current.scope === scope ? current.ids : new Set(readStore()[scope] ?? []);
        const next = new Set(base);
        if (next.has(id)) next.delete(id);
        else next.add(id);
        const store = readStore();
        if (next.size) store[scope] = Array.from(next);
        else delete store[scope];
        writeStore(store);
        return { scope, ids: next };
      });
    },
    [scope],
  );

  const isRead = useCallback((id: string) => ids.has(id), [ids]);

  return { isRead, toggle, count: ids.size };
}
