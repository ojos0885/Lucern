"use client";

import { useSyncExternalStore } from "react";
import { browserStorage } from "@/shared/storage";

export type StudyStyleMode = "pure" | "partner";

export const STUDY_STYLE_STORAGE_KEY = "dt_study_style";
export const STUDY_STYLE_MIGRATED_V2_KEY = "dt_study_style_migrated_v2";
export const LABS_EXTENSIONS_STORAGE_KEY = "dt_labs_extensions_enabled";
const FEEDBACK_MODE_KEY = "dt_feedback_mode";
const FEEDBACK_SOUND_KEY = "dt_feedback_sound";
const DISMISS_STREAK_KEY = "dt_growth_toast_dismiss_streak";
const NUDGE_DISMISSED_KEY = "dt_study_style_nudge_dismissed";

const STYLE_EVENT = "dt-study-style-changed";
const LABS_EVENT = "dt-labs-extensions-changed";
const FEEDBACK_PREFS_EVENT = "dt-feedback-prefs-changed";
const CHOOSER_OPEN_EVENT = "dt-study-style-chooser-open";

const DEEP_FOCUS_PATTERNS: readonly RegExp[] = [
  /^\/learning\/reading\/(?!folders\/|materials$)[^/]+/,
  /^\/learning\/watching\/[^/]+/,
  /^\/learning\/video-browser(\/|$)/,
];

function safeRead(key: string): string | null {
  if (typeof window === "undefined") return null;
  try {
    return browserStorage.readRaw("local", key);
  } catch {
    return null;
  }
}

function safeWrite(key: string, value: string): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw("local", key, value);
  } catch {
    // Ignore storage quota or sandbox restrictions
  }
}

/**
 * R73 P3-3 (D3): Lossless one-time v2 migration.
 * - Fresh installs default to Pure Focus Mode ('pure') without pre-marking hasChosenStudyStyle().
 * - Legacy users who explicitly enabled 'partner' keep 'partner' and their exact mute flag.
 * - Legacy users on 'minimal' keep dt_feedback_mode='minimal' and mute preferences untouched.
 */
export function ensureStudyStyleMigratedV2(): void {
  if (typeof window === "undefined") return;
  const legacyStyle = safeRead(STUDY_STYLE_STORAGE_KEY);
  const legacyFeedback = safeRead(FEEDBACK_MODE_KEY);
  // Stripped companion/partner gamification is permanently retired: coerce any
  // returning-user `partner` preference cleanly into calm Pure Focus mode.
  if (legacyStyle === "partner") {
    safeWrite(STUDY_STYLE_STORAGE_KEY, "pure");
  }
  if (legacyFeedback === "partner") {
    safeWrite(FEEDBACK_MODE_KEY, "pure");
  }
  if (safeRead(STUDY_STYLE_MIGRATED_V2_KEY) !== "1") {
    safeWrite(STUDY_STYLE_MIGRATED_V2_KEY, "1");
  }
}

export function hasChosenStudyStyle(): boolean {
  const raw = safeRead(STUDY_STYLE_STORAGE_KEY);
  return raw === "pure";
}

export function getStudyStyleMode(): StudyStyleMode {
  ensureStudyStyleMigratedV2();
  return "pure";
}

export function getServerStudyStyleSnapshot(): StudyStyleMode {
  return "pure";
}

export function applyStudyStyleToDocument(mode: StudyStyleMode = getStudyStyleMode()): void {
  if (typeof document === "undefined") return;
  document.documentElement.dataset.studyStyle = mode === "pure" ? "pure" : "pure";
}

export function setStudyStyleMode(
  _mode: StudyStyleMode,
  options?: { syncFeedback?: boolean },
): void {
  const normalized: StudyStyleMode = "pure";
  safeWrite(STUDY_STYLE_MIGRATED_V2_KEY, "1");
  safeWrite(STUDY_STYLE_STORAGE_KEY, normalized);
  safeWrite(DISMISS_STREAK_KEY, "0");
  applyStudyStyleToDocument(normalized);

  if (options?.syncFeedback !== false) {
    safeWrite(FEEDBACK_MODE_KEY, normalized);
    safeWrite(FEEDBACK_SOUND_KEY, "false");
    if (typeof window !== "undefined") {
      try {
        window.dispatchEvent(new Event(FEEDBACK_PREFS_EVENT));
      } catch {
        // Ignore restricted environments
      }
    }
  }

  if (typeof window !== "undefined") {
    try {
      window.dispatchEvent(new Event(STYLE_EVENT));
    } catch {
      // Ignore restricted environments
    }
  }
}

export function subscribeStudyStyle(listener: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const onStorage = (event: StorageEvent) => {
    if (!event.key || event.key === STUDY_STYLE_STORAGE_KEY) listener();
  };
  window.addEventListener(STYLE_EVENT, listener);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(STYLE_EVENT, listener);
    window.removeEventListener("storage", onStorage);
  };
}

export function useStudyStyleMode(): StudyStyleMode {
  return useSyncExternalStore(
    subscribeStudyStyle,
    getStudyStyleMode,
    getServerStudyStyleSnapshot,
  );
}

export function isDeepFocusPath(pathname: string | null | undefined): boolean {
  if (!pathname) return false;
  return DEEP_FOCUS_PATTERNS.some((pattern) => pattern.test(pathname));
}

export function shouldShowStudyStyleNudge(): boolean {
  if (safeRead(NUDGE_DISMISSED_KEY) === "1") return false;
  const streak = Number(safeRead(DISMISS_STREAK_KEY) || "0");
  return Number.isFinite(streak) && streak >= 3;
}

export function recordGrowthToastManualDismiss(): boolean {
  if (safeRead(NUDGE_DISMISSED_KEY) === "1") return false;
  const prev = Number(safeRead(DISMISS_STREAK_KEY) || "0");
  const next = (Number.isFinite(prev) ? prev : 0) + 1;
  safeWrite(DISMISS_STREAK_KEY, String(next));
  return next >= 3;
}

export function dismissStudyStyleNudge(): void {
  safeWrite(NUDGE_DISMISSED_KEY, "1");
}

export function openStudyStyleChooser(): void {
  if (typeof window === "undefined") return;
  try {
    window.dispatchEvent(new Event(CHOOSER_OPEN_EVENT));
  } catch {
    // Ignore restricted environments
  }
}

export function subscribeStudyStyleChooser(listener: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  window.addEventListener(CHOOSER_OPEN_EVENT, listener);
  return () => window.removeEventListener(CHOOSER_OPEN_EVENT, listener);
}

/**
 * R75 Phase 2: Labs & Extensions sidebar toggle (default OFF).
 * When false, the sidebar converges to strictly 3 learning stages (Study & Q&A,
 * Review & Practice, Mastery Map). Power-user/vertical tools stay URL-accessible
 * and surface in the sidebar when turned ON.
 */
export function getLabsExtensionsEnabled(): boolean {
  return safeRead(LABS_EXTENSIONS_STORAGE_KEY) === "1";
}

export function getServerLabsExtensionsSnapshot(): boolean {
  return false;
}

export function setLabsExtensionsEnabled(enabled: boolean): void {
  safeWrite(LABS_EXTENSIONS_STORAGE_KEY, enabled ? "1" : "0");
  if (typeof window !== "undefined") {
    try {
      window.dispatchEvent(new Event(LABS_EVENT));
    } catch {
      // Ignore restricted environments
    }
  }
}

export function subscribeLabsExtensions(listener: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const onStorage = (event: StorageEvent) => {
    if (!event.key || event.key === LABS_EXTENSIONS_STORAGE_KEY) listener();
  };
  window.addEventListener(LABS_EVENT, listener);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(LABS_EVENT, listener);
    window.removeEventListener("storage", onStorage);
  };
}

export function useLabsExtensionsEnabled(): boolean {
  return useSyncExternalStore(
    subscribeLabsExtensions,
    getLabsExtensionsEnabled,
    getServerLabsExtensionsSnapshot,
  );
}
