"use client";

import { useCallback, useMemo, useSyncExternalStore } from "react";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { browserStorage } from "@/shared/storage";

export const SUBJECT_FOCUS_ALL = "all";
export const SUBJECT_FOCUS_CHANGE_EVENT = "dt:subject-focus-change";
const SUBJECT_FOCUS_STORAGE_PREFIX = "dt_subject_focus:";

export interface UseSubjectFocusScopeOptions {
  workspaceId?: string;
}

export interface SubjectFocusScope {
  subjectId: string;
  setSubjectId: (next: string) => void;
  clearSubject: () => void;
  isScoped: boolean;
}

function normalizeSubjectId(raw: string | null | undefined): string {
  const clean = (raw ?? "").trim();
  if (!clean || clean === SUBJECT_FOCUS_ALL) return SUBJECT_FOCUS_ALL;
  return clean;
}

function resolveWorkspaceScope(explicitWorkspaceId?: string): string {
  if (explicitWorkspaceId !== undefined) {
    return explicitWorkspaceId.trim() || "general";
  }
  return activeWorkspaceId() || "general";
}

function storageKeyForWorkspace(workspaceScope: string): string {
  return `${SUBJECT_FOCUS_STORAGE_PREFIX}${workspaceScope}`;
}

function readUrlSubjectParam(): string | null {
  if (typeof window === "undefined") return null;
  try {
    const params = new URLSearchParams(window.location.search);
    const param = params.get("subject") ?? params.get("subject_id");
    return param !== null ? normalizeSubjectId(param) : null;
  } catch {
    return null;
  }
}

export function readSubjectFocusScope(workspaceId?: string): string {
  if (typeof window === "undefined") return SUBJECT_FOCUS_ALL;
  const fromUrl = readUrlSubjectParam();
  if (fromUrl !== null) return fromUrl;
  const ws = resolveWorkspaceScope(workspaceId);
  const stored = browserStorage.readRaw("session", storageKeyForWorkspace(ws));
  return normalizeSubjectId(stored);
}

function writeUrlSubjectParamIfPresent(normalized: string): void {
  if (typeof window === "undefined") return;
  try {
    const url = new URL(window.location.href);
    const hasSubject = url.searchParams.has("subject");
    const hasSubjectId = url.searchParams.has("subject_id");
    if (!hasSubject && !hasSubjectId) return;

    if (normalized === SUBJECT_FOCUS_ALL) {
      url.searchParams.delete("subject");
      url.searchParams.delete("subject_id");
    } else if (hasSubject) {
      url.searchParams.set("subject", normalized);
      if (hasSubjectId) url.searchParams.delete("subject_id");
    } else {
      url.searchParams.set("subject_id", normalized);
    }
    const nextUrl = `${url.pathname}${url.search}${url.hash}`;
    window.history.replaceState(window.history.state, "", nextUrl);
  } catch {
    /* Ignore read-only location errors in constrained environments. */
  }
}

export function setSubjectFocusScope(
  next: string,
  options?: UseSubjectFocusScopeOptions,
): string {
  const normalized = normalizeSubjectId(next);
  if (typeof window === "undefined") return normalized;
  const ws = resolveWorkspaceScope(options?.workspaceId);
  const key = storageKeyForWorkspace(ws);
  if (normalized === SUBJECT_FOCUS_ALL) {
    browserStorage.removeRaw("session", key);
  } else {
    browserStorage.writeRaw("session", key, normalized);
  }
  writeUrlSubjectParamIfPresent(normalized);
  window.dispatchEvent(
    new CustomEvent(SUBJECT_FOCUS_CHANGE_EVENT, {
      detail: { workspaceId: ws, subjectId: normalized },
    }),
  );
  return normalized;
}

export function useSubjectFocusScope(
  options?: UseSubjectFocusScopeOptions,
): SubjectFocusScope {
  const explicitWorkspaceId = options?.workspaceId;
  const ws = resolveWorkspaceScope(explicitWorkspaceId);

  const subscribe = useCallback(
    (onStoreChange: () => void) => {
      if (typeof window === "undefined") return () => undefined;
      const expectedKey = storageKeyForWorkspace(ws);
      const onCustomChange = (event: Event) => {
        const detail = (
          event as CustomEvent<{ workspaceId?: string; subjectId?: string }>
        ).detail;
        if (!detail?.workspaceId || detail.workspaceId === ws) {
          onStoreChange();
        }
      };
      const onStorage = (event: StorageEvent) => {
        if (event.key === null || event.key === expectedKey) {
          onStoreChange();
        }
      };
      const onPopState = () => onStoreChange();

      window.addEventListener(SUBJECT_FOCUS_CHANGE_EVENT, onCustomChange);
      window.addEventListener("storage", onStorage);
      window.addEventListener("popstate", onPopState);
      return () => {
        window.removeEventListener(SUBJECT_FOCUS_CHANGE_EVENT, onCustomChange);
        window.removeEventListener("storage", onStorage);
        window.removeEventListener("popstate", onPopState);
      };
    },
    [ws],
  );

  const getSnapshot = useCallback(
    () => readSubjectFocusScope(ws),
    [ws],
  );

  const subjectId = useSyncExternalStore(
    subscribe,
    getSnapshot,
    () => SUBJECT_FOCUS_ALL,
  );

  const setSubjectId = useCallback(
    (next: string) => {
      setSubjectFocusScope(next, { workspaceId: ws });
    },
    [ws],
  );

  const clearSubject = useCallback(() => {
    setSubjectFocusScope(SUBJECT_FOCUS_ALL, { workspaceId: ws });
  }, [ws]);

  return useMemo<SubjectFocusScope>(
    () => ({
      subjectId,
      setSubjectId,
      clearSubject,
      isScoped: subjectId !== SUBJECT_FOCUS_ALL,
    }),
    [clearSubject, setSubjectId, subjectId],
  );
}
