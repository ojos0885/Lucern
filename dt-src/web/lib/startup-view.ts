"use client";

import { useEffect, useState } from "react";
import { browserStorage } from "@/shared/storage";

export type StartupViewMode = "chat" | "learning" | "last";

const STARTUP_VIEW_KEY = "dt_startup_view";
const LAST_STUDY_PATH_KEY = "dt_last_study_path";
const COLD_BOOT_ROUTED_KEY = "dt_cold_boot_routed";
const STARTUP_PREF_EVENT = "dt-startup-view-changed";

export function normalizeStartupViewMode(raw?: string | null): StartupViewMode {
  if (raw === "learning" || raw === "last" || raw === "chat") return raw;
  return "chat";
}

export function getStartupViewMode(): StartupViewMode {
  return normalizeStartupViewMode(browserStorage.readRaw("local", STARTUP_VIEW_KEY));
}

export function setStartupViewMode(mode: StartupViewMode): void {
  const normalized = normalizeStartupViewMode(mode);
  browserStorage.writeRaw("local", STARTUP_VIEW_KEY, normalized);
  if (typeof window !== "undefined") {
    try {
      window.dispatchEvent(new Event(STARTUP_PREF_EVENT));
    } catch {
      // Ignore sandboxed event errors
    }
  }
}

export function isTrackableStudyPath(pathname?: string | null): boolean {
  if (!pathname) return false;
  if (pathname.startsWith("/learning")) return true;
  if (pathname.startsWith("/notebooks")) return true;
  if (pathname.startsWith("/chat/") && pathname.length > "/chat/".length) return true;
  return false;
}

export function recordLastStudyPath(pathname?: string | null): void {
  if (!pathname || !isTrackableStudyPath(pathname)) return;
  browserStorage.writeRaw("local", LAST_STUDY_PATH_KEY, pathname);
}

export function getLastStudyPath(): string {
  const stored = browserStorage.readRaw("local", LAST_STUDY_PATH_KEY)?.trim() ?? "";
  return isTrackableStudyPath(stored) ? stored : "/learning";
}

/**
 * Evaluate once per browser tab / desktop window launch whether a cold entry
 * onto `/chat` should redirect to `/learning` or the learner's last study path.
 * Subsequent explicit clicks to `/chat` within the session stay on `/chat`.
 */
export function consumeColdStartupDestination(opts?: {
  needsModelSetup?: boolean;
  pathname?: string;
}): string | null {
  if (typeof window === "undefined") return null;
  if (opts?.needsModelSetup) return null;
  const alreadyRouted = browserStorage.readRaw("session", COLD_BOOT_ROUTED_KEY);
  if (alreadyRouted === "1") return null;
  browserStorage.writeRaw("session", COLD_BOOT_ROUTED_KEY, "1");

  const currentPath = opts?.pathname ?? window.location.pathname;
  if (currentPath !== "/chat" && currentPath !== "/") return null;

  const mode = getStartupViewMode();
  if (mode === "chat") return null;
  if (mode === "learning") return "/learning";
  return getLastStudyPath();
}

export function useStartupViewMode(): [StartupViewMode, (next: StartupViewMode) => void] {
  const [mode, setMode] = useState<StartupViewMode>(() => getStartupViewMode());

  useEffect(() => {
    const sync = () => setMode(getStartupViewMode());
    window.addEventListener(STARTUP_PREF_EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(STARTUP_PREF_EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, []);

  return [
    mode,
    (next: StartupViewMode) => {
      setStartupViewMode(next);
      setMode(normalizeStartupViewMode(next));
    },
  ];
}

export function resetStartupViewForTests(): void {
  browserStorage.removeRaw("local", STARTUP_VIEW_KEY);
  browserStorage.removeRaw("local", LAST_STUDY_PATH_KEY);
  browserStorage.removeRaw("session", COLD_BOOT_ROUTED_KEY);
}
