/**
 * Theme persistence utilities.
 * An explicit palette is stored as itself. "system", and a missing value,
 * follow the OS and must not freeze the first detected palette into storage.
 */

import { browserStorage } from "@/shared/storage";

export type Theme = "light" | "dark";

/** Explicit palette, or "system" to follow prefers-color-scheme. */
export type ThemePreference = Theme | "system";
export type ProseFont = "sans" | "serif";

export const THEME_STORAGE_KEY = "deeptutor-theme";
export const SYSTEM_LIGHT_THEME_STORAGE_KEY = "deeptutor-system-light-theme";
export const SYSTEM_DARK_THEME_STORAGE_KEY = "deeptutor-system-dark-theme";
export const PROSE_FONT_STORAGE_KEY = "deeptutor-prose-font";

const EXPLICIT_THEMES = new Set<string>(["dark", "light"]);

type ThemeChangeListener = (theme: Theme) => void;
const themeListeners = new Set<ThemeChangeListener>();

let systemMedia: MediaQueryList | null = null;
let systemMediaHandler: ((event: MediaQueryListEvent) => void) | null = null;
let revealVersion = 0;
let switchingClearRaf = 0;

function beginThemeSwitching(html: HTMLElement): void {
  if (switchingClearRaf && typeof window !== "undefined" && typeof window.cancelAnimationFrame === "function") {
    window.cancelAnimationFrame(switchingClearRaf);
    switchingClearRaf = 0;
  }
  html.setAttribute("data-theme-switching", "true");
}

function endThemeSwitching(html: HTMLElement): void {
  html.removeAttribute("data-theme-switching");
}

function scheduleEndThemeSwitching(html: HTMLElement, version: number): void {
  if (typeof window === "undefined" || typeof window.requestAnimationFrame !== "function") {
    endThemeSwitching(html);
    return;
  }
  switchingClearRaf = window.requestAnimationFrame(() => {
    switchingClearRaf = 0;
    if (version === revealVersion) {
      endThemeSwitching(html);
    }
  });
}

function isExplicitTheme(value: string | null): value is Theme {
  return value !== null && EXPLICIT_THEMES.has(value);
}

/** Resolve durable preferences from earlier clients, including restored backups. */
export function normalizeThemePreference(value: unknown): ThemePreference | null {
  if (typeof value === "string" && ["glass", "glacier", "snow", "study", "gemini"].includes(value)) return "light";
  if (value === "system") return value;
  return typeof value === "string" && isExplicitTheme(value) ? value : null;
}

export function normalizeExplicitTheme(value: unknown, fallback: Theme): Theme {
  const pref = normalizeThemePreference(value);
  return pref && pref !== "system" ? pref : fallback;
}

export function normalizeProseFont(value: unknown): ProseFont {
  return value === "serif" ? "serif" : "sans";
}

function followsSystem(preference: ThemePreference | null): boolean {
  return preference === "system";
}

/**
 * Subscribe to resolved theme changes (explicit choices and live OS updates).
 */
export function subscribeToThemeChanges(listener: ThemeChangeListener): () => void {
  themeListeners.add(listener);
  return () => themeListeners.delete(listener);
}

/**
 * Notify all listeners of a resolved theme change.
 */
function notifyThemeChange(theme: Theme): void {
  themeListeners.forEach((listener) => listener(theme));
}

function readLocal(key: string): string | null {
  if (typeof window === "undefined") return null;
  try {
    return browserStorage.readRaw("local", key);
  } catch {
    return null;
  }
}

function writeLocal(key: string, value: string): boolean {
  if (typeof window === "undefined") return false;
  try {
    return browserStorage.writeRaw("local", key, value);
  } catch {
    return false;
  }
}

function readStoredPreferenceRaw(): string | null {
  return readLocal(THEME_STORAGE_KEY);
}

/**
 * Stored choice, including "system". Missing or unrecognized values are null,
 * which means "follow the OS" without writing anything.
 */
export function getStoredThemePreference(): ThemePreference | null {
  return normalizeThemePreference(readStoredPreferenceRaw());
}

/**
 * Explicit stored palette. "system" and a missing value return null so callers
 * can fall through to the live OS palette without treating it as a choice.
 */
export function getStoredTheme(): Theme | null {
  const preference = getStoredThemePreference();
  if (!preference || preference === "system") return null;
  return preference;
}

/**
 * Save a theme preference to localStorage.
 * Pass "system" to remember that the OS should keep winning.
 */
export function saveThemeToStorage(theme: ThemePreference): boolean {
  return writeLocal(THEME_STORAGE_KEY, theme);
}

export function applyProseFontToDocument(font: ProseFont): void {
  if (typeof document !== "undefined") {
    document.documentElement.dataset.proseFont = normalizeProseFont(font);
  }
}

export function saveProseFont(font: ProseFont): void {
  const normalized = normalizeProseFont(font);
  applyProseFontToDocument(normalized);
  writeLocal(PROSE_FONT_STORAGE_KEY, normalized);
}

export function saveSystemThemePairing(light: Theme, dark: Theme): void {
  writeLocal(SYSTEM_LIGHT_THEME_STORAGE_KEY, normalizeExplicitTheme(light, "light"));
  writeLocal(SYSTEM_DARK_THEME_STORAGE_KEY, normalizeExplicitTheme(dark, "dark"));
  if (followsSystem(getStoredThemePreference())) {
    const resolved = getSystemTheme();
    applyThemeToDocument(resolved);
    notifyThemeChange(resolved);
  }
}

export function syncStudioThemePrefs(payload: {
  prose_font?: unknown;
  system_light_theme?: unknown;
  system_dark_theme?: unknown;
}): void {
  if (typeof payload.prose_font === "string") {
    saveProseFont(normalizeProseFont(payload.prose_font));
  }
  if (
    typeof payload.system_light_theme === "string" ||
    typeof payload.system_dark_theme === "string"
  ) {
    saveSystemThemePairing(
      normalizeExplicitTheme(payload.system_light_theme, "light"),
      normalizeExplicitTheme(payload.system_dark_theme, "dark"),
    );
  }
}

const storedPair = () => ({
  light: normalizeExplicitTheme(readLocal(SYSTEM_LIGHT_THEME_STORAGE_KEY), "light"),
  dark: normalizeExplicitTheme(readLocal(SYSTEM_DARK_THEME_STORAGE_KEY), "dark"),
});

/**
 * Get system preference for theme.
 * Follows the configured light/dark OS pairing (defaulting to "light" / "dark").
 * Must stay in sync with the inline ThemeScript fallback.
 */
export function getSystemTheme(): Theme {
  const pair = storedPair();
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return pair.light;
  }

  return window.matchMedia("(prefers-color-scheme: dark)").matches ? pair.dark : pair.light;
}

/** Resolve a preference to the palette that should be on the document.
 * Fresh installs with no stored preference default to light; only an explicit
 * "system" choice follows prefers-color-scheme.
 */
export function resolveTheme(preference: ThemePreference | null): Theme {
  if (preference === "system") return getSystemTheme();
  if (preference) return preference;
  return "light";
}

/**
 * Apply a resolved palette to the document.
 */
export function applyThemeToDocument(theme: Theme): void {
  if (typeof document === "undefined") return;

  const html = document.documentElement;

  html.classList.remove("dark", "theme-light", "theme-glass", "theme-snow", "theme-glacier", "theme-study", "theme-gemini");
  html.classList.add(theme === "dark" ? "dark" : "theme-light");

  html.dataset.theme = theme;
  html.dataset.themeMode = theme === "dark" ? "dark" : "light";
}

function detachSystemThemeListener(): void {
  if (systemMedia && systemMediaHandler) {
    systemMedia.removeEventListener("change", systemMediaHandler);
  }
  systemMedia = null;
  systemMediaHandler = null;
}

/**
 * Subscribe while the preference follows the OS. Explicit palettes detach.
 * Rebinding replaces any previous listener so a new matchMedia mock or a
 * preference change cannot stack handlers.
 */
function syncSystemThemeSubscription(preference: ThemePreference | null): void {
  detachSystemThemeListener();
  if (!followsSystem(preference)) return;
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return;
  }

  const media = window.matchMedia("(prefers-color-scheme: dark)");
  const onChange = (event: MediaQueryListEvent) => {
    if (!followsSystem(getStoredThemePreference())) {
      detachSystemThemeListener();
      return;
    }
    const pair = storedPair();
    const next: Theme = event.matches ? pair.dark : pair.light;
    applyThemeToDocument(next);
    notifyThemeChange(next);
  };
  media.addEventListener("change", onChange);
  systemMedia = media;
  systemMediaHandler = onChange;
}

/**
 * Initialize theme on app startup.
 * Priority: explicit localStorage palette > live system preference.
 * A missing value follows the OS and is not written back.
 */
export function initializeTheme(): Theme {
  const raw = readStoredPreferenceRaw();
  const preference = normalizeThemePreference(raw);
  if (raw && preference && preference !== raw) saveThemeToStorage(preference);
  const resolved = resolveTheme(preference);
  applyThemeToDocument(resolved);
  applyProseFontToDocument(normalizeProseFont(readLocal(PROSE_FONT_STORAGE_KEY)));
  syncSystemThemeSubscription(preference);
  return resolved;
}

export type RevealOrigin = { x: number; y: number };

/**
 * Theme switches get a circular reveal from the control that changed them.
 * It is opt-in per call and skipped for reduced motion, so a settings toggle
 * animates while an OS-driven palette change still snaps.
 */
function applyThemeWithReveal(resolved: Theme, origin?: RevealOrigin): void {
  const version = ++revealVersion;
  if (typeof document === "undefined" || typeof window === "undefined") {
    applyThemeToDocument(resolved);
    return;
  }
  const html = document.documentElement;
  if (html.dataset.theme === resolved) {
    html.style.removeProperty("--dt-theme-anim");
    applyThemeToDocument(resolved);
    return;
  }
  const doc = document as Document & {
    startViewTransition?: (callback: () => void) => {
      ready?: Promise<void>;
      updateCallbackDone?: Promise<void>;
      finished?: Promise<void>;
    };
  };
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const hidden = document.visibilityState === "hidden";
  // In the frameless Electron desktop shell, Windows titleBarOverlay updates run
  // concurrently with theme switches and can abort in-flight view transitions.
  // Applying directly keeps header popover and Settings theme switches instant
  // and deterministic.
  const desktopShell = html.getAttribute("data-desktop-shell") === "true";
  if (!doc.startViewTransition || reduced || hidden || desktopShell) {
    html.style.removeProperty("--dt-theme-anim");
    beginThemeSwitching(html);
    applyThemeToDocument(resolved);
    void html.offsetHeight;
    scheduleEndThemeSwitching(html, version);
    return;
  }
  const x = origin?.x ?? Math.round(window.innerWidth / 2);
  const y = origin?.y ?? Math.round(window.innerHeight * 0.12);
  html.style.setProperty("--dt-reveal-x", `${x}px`);
  html.style.setProperty("--dt-reveal-y", `${y}px`);
  html.style.setProperty("--dt-theme-anim", "dt-theme-reveal");
  let applied = false;
  let cleared = false;
  const ensureApplied = () => {
    if (version === revealVersion && !applied) {
      applied = true;
      beginThemeSwitching(html);
      applyThemeToDocument(resolved);
      // Force synchronous style computation while transition: none is active so
      // ::view-transition-new(root) captures final dark/light colors cleanly.
      void html.offsetHeight;
    }
  };
  const clear = () => {
    if (cleared || version !== revealVersion) return;
    cleared = true;
    ensureApplied();
    html.style.removeProperty("--dt-theme-anim");
    endThemeSwitching(html);
  };
  try {
    const transition = doc.startViewTransition(ensureApplied);
    const failsafe = window.setTimeout(ensureApplied, 120);
    const finishFailsafe = window.setTimeout(clear, 600);
    transition.updateCallbackDone?.then(
      () => window.clearTimeout(failsafe),
      () => {
        window.clearTimeout(failsafe);
        ensureApplied();
      },
    );
    transition.ready?.catch(() => {});
    if (transition.finished) {
      transition.finished.then(
        () => {
          window.clearTimeout(finishFailsafe);
          clear();
        },
        () => {
          window.clearTimeout(finishFailsafe);
          clear();
        },
      );
    }
  } catch {
    clear();
  }
}

/**
 * Set a preference and persist it.
 * "system" is stored as the choice itself; the document gets the live palette.
 * Pass the control's viewport position to reveal the new palette from there.
 */
export function setTheme(theme: ThemePreference, origin?: RevealOrigin): void {
  const normalized = normalizeThemePreference(theme) ?? "system";
  const resolved = resolveTheme(normalized);
  applyThemeWithReveal(resolved, origin);
  saveThemeToStorage(normalized);
  syncSystemThemeSubscription(normalized);
  notifyThemeChange(resolved);
}
