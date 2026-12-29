"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { apiFetch, apiUrl } from "@/lib/api";
import {
  getStoredThemePreference,
  normalizeThemePreference,
  resolveTheme,
  initializeTheme,
  syncStudioThemePrefs,
  setTheme as applyThemePreference,
  subscribeToThemeChanges,
  type Theme,
} from "@/lib/theme";
import {
  ACTIVE_SESSION_EVENT,
  ACTIVE_SESSION_STORAGE_KEY,
  CODE_BLOCK_SHOW_LINE_NUMBERS_STORAGE_KEY,
  CODE_BLOCK_SETTINGS_EVENT,
  CODE_BLOCK_THEME_STORAGE_KEY,
  CODE_BLOCK_WRAP_LONG_LINES_STORAGE_KEY,
  DEFAULT_CODE_BLOCK_SHOW_LINE_NUMBERS,
  DEFAULT_CODE_BLOCK_THEME,
  DEFAULT_CODE_BLOCK_WRAP_LONG_LINES,
  LANGUAGE_EVENT,
  LANGUAGE_STORAGE_KEY,
  hasStoredLanguage,
  hasStoredResponseLanguage,
  SIDEBAR_COLLAPSED_EVENT,
  SIDEBAR_COLLAPSED_STORAGE_KEY,
  normalizeCodeBlockShowLineNumbers,
  normalizeCodeBlockTheme,
  normalizeCodeBlockWrapLongLines,
  normalizeLanguage,
  resolveResponseLanguage,
  readStoredActiveSessionId,
  readStoredCodeBlockShowLineNumbers,
  readStoredCodeBlockTheme,
  readStoredCodeBlockWrapLongLines,
  readStoredLanguage,
  writeStoredResponseLanguage,
  readStoredSidebarCollapsedPreference,
  writeStoredActiveSessionId,
  writeStoredCodeBlockShowLineNumbers,
  writeStoredCodeBlockTheme,
  writeStoredCodeBlockWrapLongLines,
  writeStoredLanguage,
  writeStoredSidebarCollapsed,
  type AppLanguage,
} from "@/context/app-shell-storage";
import { fetchAuthStatus } from "@/lib/auth";
import {
  recoveryPrincipal,
  RECOVERY_PRINCIPAL_CHANGED,
} from "@/lib/recovery-principal";
import {
  DEFAULT_LEARNING_DISPLAY,
  CONTENT_LINE_SPACING,
  LEARNING_DISPLAY_APPLIED,
  normalizeLearningDisplay,
  type LearningDisplay,
} from "@/lib/learning-display";
import { isAppLanguage } from "@/i18n/languages";

export interface AppShellSessionContextValue {
  activeSessionId: string | null;
  setActiveSessionId: (sessionId: string | null) => void;
}

export interface AppShellPrefsContextValue {
  theme: Theme;
  setTheme: (theme: Theme) => void;
  language: AppLanguage;
  languageReady: boolean;
  setLanguage: (language: AppLanguage) => void;
  sidebarCollapsed: boolean;
  sidebarCollapsedPreference: boolean | null;
  setSidebarCollapsed: (collapsed: boolean) => void;
  // null until the chat home knows whether it needs the full-screen wizard.
  fullscreenOnboarding: boolean | null;
  setFullscreenOnboarding: (active: boolean | null) => void;
  zenPracticeMode: boolean;
  setZenPracticeMode: (enabled: boolean) => void;
  codeBlockTheme: string;
  setCodeBlockTheme: (theme: string) => void;
  codeBlockShowLineNumbers: boolean;
  setCodeBlockShowLineNumbers: (show: boolean) => void;
  codeBlockWrapLongLines: boolean;
  setCodeBlockWrapLongLines: (wrap: boolean) => void;
}

export interface AppShellContextValue
  extends AppShellPrefsContextValue,
    AppShellSessionContextValue {}

const AppShellSessionContext =
  createContext<AppShellSessionContextValue | null>(null);
const AppShellPrefsContext = createContext<AppShellPrefsContextValue | null>(
  null,
);

export function AppShellProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(() => {
    return resolveTheme(getStoredThemePreference());
  });
  const themeRef = useRef<Theme>(theme);
  useEffect(() => {
    themeRef.current = theme;
  }, [theme]);
  // Start with "zh" to match SSR & fresh-install defaults; hydrate from localStorage after mount
  const [language, setLanguageState] = useState<AppLanguage>("zh");
  const [languageReady, setLanguageReady] = useState(false);
  const [activeSessionId, setActiveSessionIdState] = useState<string | null>(
    () => readStoredActiveSessionId(),
  );
  // Always start expanded to match SSR; hydrate preference & viewport after mount
  const [sidebarCollapsedPreference, setSidebarCollapsedPreference] = useState<
    boolean | null
  >(null);
  const [viewportCompact, setViewportCompact] = useState<boolean>(false);
  const sidebarCollapsed = sidebarCollapsedPreference ?? viewportCompact;
  // Standalone first-run onboarding hides sidebar & top workspace chrome until setup completes or is skipped.
  const [fullscreenOnboarding, setFullscreenOnboarding] = useState<boolean | null>(null);
  // Zen Practice mode unmounts sidebar & workspace chrome cleanly (0px) while practicing.
  const [zenPracticeMode, setZenPracticeMode] = useState<boolean>(false);
  // Code block settings - start with defaults, hydrate from localStorage after mount
  const [codeBlockTheme, setCodeBlockThemeState] = useState<string>(
    DEFAULT_CODE_BLOCK_THEME,
  );
  const [codeBlockShowLineNumbers, setCodeBlockShowLineNumbersState] =
    useState<boolean>(DEFAULT_CODE_BLOCK_SHOW_LINE_NUMBERS);
  const [codeBlockWrapLongLines, setCodeBlockWrapLongLinesState] =
    useState<boolean>(DEFAULT_CODE_BLOCK_WRAP_LONG_LINES);

  const [learningDisplay, setLearningDisplay] = useState(
    DEFAULT_LEARNING_DISPLAY,
  );

  useEffect(() => {
    let generation = 0;
    let alive = true;
    const reload = async () => {
      const request = ++generation;
      setLearningDisplay(DEFAULT_LEARNING_DISPLAY);
      // The existing auth boundary is authoritative, including cross-tab logout.
      const owner = recoveryPrincipal();
      if (!owner) return;
      try {
        const response = await apiFetch(apiUrl("/api/settings/display"), {
          skipAuthRedirect: true,
        });
        if (!response.ok) return;
        const payload = await response.json();
        if (alive && request === generation && recoveryPrincipal() === owner) {
          setLearningDisplay(normalizeLearningDisplay(payload));
          syncStudioThemePrefs(payload);
        }
      } catch {
        /* Offline: retain defaults, never another account's preferences. */
      }
    };
    let displayOwner = recoveryPrincipal();
    const onBoundary = () => {
      const owner = recoveryPrincipal();
      if (displayOwner && owner !== displayOwner) {
        syncStudioThemePrefs({
          prose_font: "sans", system_light_theme: "light", system_dark_theme: "dark",
        });
      }
      displayOwner = owner;
      void reload();
    };
    const onApplied = (event: Event) => {
      const detail = (
        event as CustomEvent<{
          preferences: LearningDisplay;
          principal: string | null;
        }>
      ).detail;
      if (!recoveryPrincipal() || detail?.principal !== recoveryPrincipal())
        return;
      // A successful Apply supersedes any in-flight bootstrap response.
      generation += 1;
      setLearningDisplay(normalizeLearningDisplay(detail.preferences));
    };
    window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, onBoundary);
    window.addEventListener(LEARNING_DISPLAY_APPLIED, onApplied);
    if (recoveryPrincipal()) void reload();
    else void fetchAuthStatus();
    return () => {
      alive = false;
      generation += 1;
      window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, onBoundary);
      window.removeEventListener(LEARNING_DISPLAY_APPLIED, onApplied);
    };
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    root.style.setProperty(
      "--learning-font-scale",
      String(learningDisplay.content_font_scale / 100),
    );
    root.style.setProperty(
      "--learning-line-height",
      String(CONTENT_LINE_SPACING[learningDisplay.content_line_spacing]),
    );
    return () => {
      root.style.removeProperty("--learning-font-scale");
      root.style.removeProperty("--learning-line-height");
    };
  }, [learningDisplay]);

  useEffect(() => {
    // Hydrate client-only preferences after SSR-safe first render.
    setSidebarCollapsedPreference(readStoredSidebarCollapsedPreference());
    setCodeBlockThemeState(readStoredCodeBlockTheme());
    setCodeBlockShowLineNumbersState(readStoredCodeBlockShowLineNumbers());
    setCodeBlockWrapLongLinesState(readStoredCodeBlockWrapLongLines());
    if (typeof window !== "undefined") {
      const syncViewport = () => {
        const next = window.innerWidth < 1280;
        setViewportCompact((prev) => (prev === next ? prev : next));
      };
      syncViewport();
      window.addEventListener("resize", syncViewport);
      return () => window.removeEventListener("resize", syncViewport);
    }
    return undefined;
  }, []);

  useEffect(() => {
    // The saved languages live in the backend's ui settings, but only the
    // settings route ever read them, so every other page started in English
    // until the user changed it again in this browser. Adopt them once, and
    // only when this browser has made no choice of its own — a local selection
    // is the more specific signal and must win.
    //
    // One fetch carries both fields: the interface locale and the
    // reader-facing output language are stored together and are gated by the
    // same "has this browser chosen yet?" question, so splitting them into two
    // bootstraps would only give them a chance to disagree.
    const controller = new AbortController();
    let cancelled = false;
    let fallbackTimer: ReturnType<typeof setTimeout> | undefined;
    void (async () => {
      // Both keys are checked, not just the interface one. They were split
      // after the interface language shipped, so a browser from before the
      // split has `deeptutor-language` and no `deeptutor-response-language` —
      // and returning here on the first alone locked it out of ever adopting
      // the account's model output language.
      const hadLanguageAtStart = hasStoredLanguage();
      if (hadLanguageAtStart && !cancelled) {
        setLanguageState(readStoredLanguage());
        // R73 P4-1: Never block first paint waiting on /api/settings/ui for default theme or
        // response_language when the browser already knows the UI language. Reconcile them
        // non-blocking in the background below.
        setLanguageReady(true);
      }
      if (hadLanguageAtStart && hasStoredResponseLanguage() && getStoredThemePreference() !== null) {
        return;
      }
      if (!hadLanguageAtStart) {
        // Release first-paint gating at 300ms without aborting /api/settings/ui so
        // cold-start backend language & response_language preferences still settle.
        fallbackTimer = setTimeout(() => {
          if (!cancelled) setLanguageReady(true);
        }, 300);
      }
      try {
        const response = await apiFetch(apiUrl("/api/settings/ui"), {
          signal: controller.signal,
          skipAuthRedirect: true,
        });
        if (!response.ok) return;
        const payload = (await response.json()) as {
          language?: unknown;
          response_language?: unknown;
          theme?: unknown;
        };
        if (cancelled || controller.signal.aborted) return;
        const savedTheme = normalizeThemePreference(payload.theme);
        syncStudioThemePrefs(payload as Record<string, unknown>);
        // Re-check at resolution: a choice made while loading wins, including system.
        if (savedTheme !== null && getStoredThemePreference() === null) {
          applyThemePreference(savedTheme);
        }
        if (!isAppLanguage(payload.language)) return;
        // Only what this browser is actually missing: a stored interface
        // language is this user's own choice and the server must not overwrite
        // it just because the response key was absent.
        const hadLanguage = hasStoredLanguage();
        if (!hadLanguage) writeStoredLanguage(payload.language);
        if (!hasStoredResponseLanguage()) {
          // A backend that predates the split sends no response_language;
          // resolveResponseLanguage inherits the interface locale, matching
          // what the server does for a legacy interface.json.
          writeStoredResponseLanguage(
            resolveResponseLanguage(
              typeof payload.response_language === "string"
                ? payload.response_language
                : null,
              payload.language,
            ),
          );
        }
        if (!cancelled && !hadLanguage) setLanguageState(payload.language);
      } catch {
        // Offline or unauthenticated: keep the local default.
      } finally {
        if (fallbackTimer) clearTimeout(fallbackTimer);
        if (!cancelled) setLanguageReady(true);
      }
    })();
    return () => {
      cancelled = true;
      if (fallbackTimer) clearTimeout(fallbackTimer);
      controller.abort();
    };
  }, []);

  useEffect(() => {
    // ThemeScript paints before hydration. This starts the live
    // prefers-color-scheme listener when the choice is system or unset.
    const initial = initializeTheme();
    if (initial !== themeRef.current) {
      themeRef.current = initial;
      setThemeState(initial);
    }
  }, []);

  useEffect(() => {
    return subscribeToThemeChanges((nextTheme) => {
      if (nextTheme === themeRef.current) return;
      themeRef.current = nextTheme;
      setThemeState(nextTheme);
    });
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;

    const onStorage = (event: StorageEvent) => {
      if (event.key === LANGUAGE_STORAGE_KEY) {
        setLanguageState(normalizeLanguage(event.newValue));
      }
      if (event.key === ACTIVE_SESSION_STORAGE_KEY) {
        setActiveSessionIdState(event.newValue);
      }
      if (event.key === SIDEBAR_COLLAPSED_STORAGE_KEY) {
        setSidebarCollapsedPreference(
          event.newValue === "1"
            ? true
            : event.newValue === "0"
              ? false
              : null,
        );
      }
      if (event.key === CODE_BLOCK_THEME_STORAGE_KEY) {
        setCodeBlockThemeState(normalizeCodeBlockTheme(event.newValue));
      }
      if (event.key === CODE_BLOCK_SHOW_LINE_NUMBERS_STORAGE_KEY) {
        setCodeBlockShowLineNumbersState(
          normalizeCodeBlockShowLineNumbers(event.newValue),
        );
      }
      if (event.key === CODE_BLOCK_WRAP_LONG_LINES_STORAGE_KEY) {
        setCodeBlockWrapLongLinesState(
          normalizeCodeBlockWrapLongLines(event.newValue),
        );
      }
    };

    const onLanguage = (event: Event) => {
      const detail = (event as CustomEvent<{ language?: AppLanguage }>).detail;
      setLanguageState(normalizeLanguage(detail?.language));
    };

    const onActiveSession = (event: Event) => {
      const detail = (event as CustomEvent<{ sessionId?: string | null }>)
        .detail;
      setActiveSessionIdState(detail?.sessionId ?? null);
    };

    const onSidebarCollapsed = (event: Event) => {
      const detail = (event as CustomEvent<{ collapsed?: boolean }>).detail;
      setSidebarCollapsedPreference(Boolean(detail?.collapsed));
    };

    const onCodeBlockSettings = (event: Event) => {
      const detail = (
        event as CustomEvent<{
          codeBlockTheme?: string;
          codeBlockShowLineNumbers?: boolean;
          codeBlockWrapLongLines?: boolean;
        }>
      ).detail;

      if (detail?.codeBlockTheme !== undefined) {
        setCodeBlockThemeState(normalizeCodeBlockTheme(detail.codeBlockTheme));
      }
      if (detail?.codeBlockShowLineNumbers !== undefined) {
        setCodeBlockShowLineNumbersState(
          Boolean(detail.codeBlockShowLineNumbers),
        );
      }
      if (detail?.codeBlockWrapLongLines !== undefined) {
        setCodeBlockWrapLongLinesState(Boolean(detail.codeBlockWrapLongLines));
      }
    };

    window.addEventListener("storage", onStorage);
    window.addEventListener(LANGUAGE_EVENT, onLanguage);
    window.addEventListener(ACTIVE_SESSION_EVENT, onActiveSession);
    window.addEventListener(SIDEBAR_COLLAPSED_EVENT, onSidebarCollapsed);
    window.addEventListener(CODE_BLOCK_SETTINGS_EVENT, onCodeBlockSettings);

    return () => {
      window.removeEventListener("storage", onStorage);
      window.removeEventListener(LANGUAGE_EVENT, onLanguage);
      window.removeEventListener(ACTIVE_SESSION_EVENT, onActiveSession);
      window.removeEventListener(SIDEBAR_COLLAPSED_EVENT, onSidebarCollapsed);
      window.removeEventListener(
        CODE_BLOCK_SETTINGS_EVENT,
        onCodeBlockSettings,
      );
    };
  }, []);

  const setTheme = useCallback((nextTheme: Theme) => {
    applyThemePreference(nextTheme);
    if (nextTheme !== themeRef.current) {
      themeRef.current = nextTheme;
      setThemeState(nextTheme);
    }
  }, []);

  const setLanguage = useCallback((nextLanguage: AppLanguage) => {
    writeStoredLanguage(nextLanguage);
    setLanguageState(nextLanguage);
    setLanguageReady(true);
  }, []);

  const setActiveSessionId = useCallback((sessionId: string | null) => {
    writeStoredActiveSessionId(sessionId);
    setActiveSessionIdState(sessionId);
  }, []);

  const setSidebarCollapsed = useCallback((collapsed: boolean) => {
    writeStoredSidebarCollapsed(collapsed);
    setSidebarCollapsedPreference(collapsed);
  }, []);

  const setCodeBlockTheme = useCallback((nextTheme: string) => {
    const normalizedTheme = normalizeCodeBlockTheme(nextTheme);
    writeStoredCodeBlockTheme(normalizedTheme);
    setCodeBlockThemeState(normalizedTheme);
  }, []);

  const setCodeBlockShowLineNumbers = useCallback((show: boolean) => {
    writeStoredCodeBlockShowLineNumbers(show);
    setCodeBlockShowLineNumbersState(show);
  }, []);

  const setCodeBlockWrapLongLines = useCallback((wrap: boolean) => {
    writeStoredCodeBlockWrapLongLines(wrap);
    setCodeBlockWrapLongLinesState(wrap);
  }, []);

  const sessionValue = useMemo<AppShellSessionContextValue>(
    () => ({
      activeSessionId,
      setActiveSessionId,
    }),
    [activeSessionId, setActiveSessionId],
  );

  const prefsValue = useMemo<AppShellPrefsContextValue>(
    () => ({
      theme,
      setTheme,
      language,
      languageReady,
      setLanguage,
      sidebarCollapsed,
      sidebarCollapsedPreference,
      setSidebarCollapsed,
      fullscreenOnboarding,
      setFullscreenOnboarding,
      zenPracticeMode,
      setZenPracticeMode,
      codeBlockTheme,
      setCodeBlockTheme,
      codeBlockShowLineNumbers,
      setCodeBlockShowLineNumbers,
      codeBlockWrapLongLines,
      setCodeBlockWrapLongLines,
    }),
    [
      codeBlockShowLineNumbers,
      codeBlockTheme,
      codeBlockWrapLongLines,
      fullscreenOnboarding,
      language,
      languageReady,
      setCodeBlockShowLineNumbers,
      setCodeBlockTheme,
      setCodeBlockWrapLongLines,
      setLanguage,
      setSidebarCollapsed,
      setTheme,
      sidebarCollapsed,
      sidebarCollapsedPreference,
      theme,
      zenPracticeMode,
    ],
  );

  return (
    <AppShellPrefsContext.Provider value={prefsValue}>
      <AppShellSessionContext.Provider value={sessionValue}>
        {children}
      </AppShellSessionContext.Provider>
    </AppShellPrefsContext.Provider>
  );
}

export function useAppShellSession() {
  const context = useContext(AppShellSessionContext);
  if (!context) {
    throw new Error("useAppShellSession must be used inside AppShellProvider");
  }
  return context;
}

export function useOptionalAppShellSession() {
  return useContext(AppShellSessionContext);
}

export function useAppShellPrefs() {
  const context = useContext(AppShellPrefsContext);
  if (!context) {
    throw new Error("useAppShellPrefs must be used inside AppShellProvider");
  }
  return context;
}

export function useOptionalAppShellPrefs() {
  return useContext(AppShellPrefsContext);
}

export function useAppShell(): AppShellContextValue {
  const prefs = useContext(AppShellPrefsContext);
  const session = useContext(AppShellSessionContext);
  if (!prefs || !session) {
    throw new Error("useAppShell must be used inside AppShellProvider");
  }
  return useMemo(() => ({ ...prefs, ...session }), [prefs, session]);
}

export function useOptionalAppShell(): AppShellContextValue | null {
  const prefs = useContext(AppShellPrefsContext);
  const session = useContext(AppShellSessionContext);
  return useMemo(
    () => (prefs && session ? { ...prefs, ...session } : null),
    [prefs, session],
  );
}
