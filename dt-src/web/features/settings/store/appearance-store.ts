"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { recoveryPrincipal, RECOVERY_PRINCIPAL_CHANGED } from "@/lib/recovery-principal";
import {
  DEFAULT_LEARNING_DISPLAY,
  normalizeLearningDisplay,
  publishLearningDisplay,
  type LearningDisplay,
} from "@/lib/learning-display";
import type { CodeBlockThemeId } from "@/lib/code-block-theme-id";
import {
  hasStoredLanguage,
  hasStoredResponseLanguage,
  readStoredLanguage,
  readStoredResponseLanguage,
  writeStoredLanguage,
  writeStoredResponseLanguage,
} from "@/lib/app-shell-storage";
import { apiFetch, apiUrl } from "@/lib/api";
import { hasPendingQuickThemeSave, persistUiImmediate } from "@/lib/quick-theme-preference";
import {
  getStoredThemePreference,
  normalizeExplicitTheme,
  normalizeProseFont,
  normalizeThemePreference,
  saveProseFont,
  saveSystemThemePairing,
  type ProseFont,
  type RevealOrigin,
  type Theme,
  setTheme as applyThemePreference,
} from "@/lib/theme";
import { browserStorage } from "@/shared/storage";
import {
  type UiSettings,
  syncLoadedCodeBlockSettingsToAppShell,
  type SystemStatus,
  normalizeStoredDraft,
  type SettingsPayload,
  DIAGNOSTICS_RESULTS_KEY,
  cloneCatalog,
  defaultCatalog,
} from "./settings-model";
import type { useSettingsState } from "./settings-state";

const studyFields = ["content_font_scale", "content_line_spacing", "prose_font"] as const;
type StudyField = (typeof studyFields)[number];

export function useAppearanceSettings(state: ReturnType<typeof useSettingsState>) {
  const {
    t,
    setCodeBlockTheme,
    setCodeBlockShowLineNumbers,
    setCodeBlockWrapLongLines,
    setLocalCodeBlock,
    effectiveCodeBlockTheme,
    effectiveCodeBlockShowLineNumbers,
    effectiveCodeBlockWrapLongLines,
    setStatus,
    theme,
    setTheme,
    systemLightTheme,
    setSystemLightTheme,
    systemDarkTheme,
    setSystemDarkTheme,
    proseFont,
    setProseFont,
    systemPairRef,
    serverThemeLoadedRef,
    serverDisplayLoadedRef,
    serverStudioUiLoadedRef,
    settingsGenerationRef,
    captureSettingsOwnership,
    initialSettingsSettledRef,
    displayOwnerRef,
    learningDisplay,
    setLearningDisplay,
    stageUiRef,
    language,
    setLanguage,
    responseLanguage,
    setResponseLanguage,
    setCatalog,
    setDraft,
    setCatalogEditable,
    setProviders,
    setConnectionTargets,
    setTaskKinds,
    setStoredDraft,
    setSavedSignature,
    setDraftRevision,
    toast,
    setToast,
    setSaving,
    setApplying,
    setModelTests,
    diagnosticsResults,
    eventSourceRef,
    extensionsRef,
    pendingRef,
    pendingThemeOriginRef,
    pendingSignature,
    syncPendingKeys,
    clearPending,
    setSettingsError,
  } = state;
  const loadStudioUi = useCallback((ui: Partial<UiSettings>) => {
    const studioLoaded = {
      systemLight: typeof ui.system_light_theme === "string",
      systemDark: typeof ui.system_dark_theme === "string",
      proseFont: typeof ui.prose_font === "string",
    };
    serverStudioUiLoadedRef.current = studioLoaded;
    setSystemLightTheme(
      studioLoaded.systemLight ? normalizeExplicitTheme(ui.system_light_theme, "light") : "light",
    );
    setSystemDarkTheme(
      studioLoaded.systemDark ? normalizeExplicitTheme(ui.system_dark_theme, "dark") : "dark",
    );
    setProseFont(studioLoaded.proseFont ? normalizeProseFont(ui.prose_font) : "sans");
  }, [serverStudioUiLoadedRef, setProseFont, setSystemDarkTheme, setSystemLightTheme]);
  // Single load step. Kept separate from the mount effect so a "Retry" action
  // can re-run it without remounting the provider.
  const loadSettings = useCallback(async () => {
    const displayOwner = recoveryPrincipal();
    const isCurrent = captureSettingsOwnership();
    const themeAtRequest = getStoredThemePreference();
    const hadLanguageAtRequest = hasStoredLanguage();
    const languageAtRequest = hadLanguageAtRequest ? readStoredLanguage() : null;
    const hadResponseLanguageAtRequest = hasStoredResponseLanguage();
    const responseLanguageAtRequest = hadResponseLanguageAtRequest
      ? readStoredResponseLanguage()
      : null;
    const quickThemeSaving = hasPendingQuickThemeSave();
    setSettingsError(null);
    let settingsLoaded = false;
    let failureStatus: number | undefined;
    try {
      const settingsResponse = await apiFetch(apiUrl("/api/settings"));
      if (!isCurrent()) return;
      if (!settingsResponse.ok) {
        failureStatus = settingsResponse.status;
        throw new Error("Settings request failed");
      }
      const payload = (await settingsResponse.json()) as SettingsPayload;
      if (!isCurrent()) return;
      if (payload.catalog) {
        setCatalog(payload.catalog);
        setDraft(cloneCatalog(payload.catalog));
        setCatalogEditable(true);
      } else {
        setCatalogEditable(false);
      }
      initialSettingsSettledRef.current = true;
      const currentTheme = getStoredThemePreference();
      const localThemeChanged =
        quickThemeSaving || hasPendingQuickThemeSave() || currentTheme !== themeAtRequest;
      // Match AppShellContext: an explicit browser-stored theme preference is
      // the live DOM palette and must not be overwritten by the server default,
      // preventing Settings from highlighting "Warm Paper" on a Dark canvas.
      const loadedTheme =
        (localThemeChanged ? currentTheme : null) ??
        currentTheme ??
        normalizeThemePreference(payload.ui.theme) ??
        "system";
      const loadedDisplay = normalizeLearningDisplay(payload.ui);
      if (displayOwner === recoveryPrincipal()) {
        serverDisplayLoadedRef.current = true;
        displayOwnerRef.current = displayOwner;
        setLearningDisplay(loadedDisplay);
        publishLearningDisplay(loadedDisplay, displayOwner);
      }
      serverThemeLoadedRef.current = true;
      setTheme(loadedTheme);
      setLocalCodeBlock({});
      loadStudioUi(payload.ui);
      const currentHasLanguage = hasStoredLanguage();
      const currentLocalLanguage = currentHasLanguage ? readStoredLanguage() : null;
      const localLanguageChanged =
        quickThemeSaving ||
        hasPendingQuickThemeSave() ||
        (currentHasLanguage && currentLocalLanguage !== languageAtRequest);
      const loadedLanguage =
        localLanguageChanged && currentLocalLanguage
          ? currentLocalLanguage
          : currentHasLanguage &&
              currentLocalLanguage &&
              payload.ui.language === "en" &&
              currentLocalLanguage !== "en"
            ? currentLocalLanguage
            : currentHasLanguage && currentLocalLanguage
              ? currentLocalLanguage
              : payload.ui.language;
      setLanguage(loadedLanguage);

      const serverResponseLanguage = payload.ui.response_language ?? payload.ui.language;
      const currentHasResponseLanguage = hasStoredResponseLanguage();
      const currentLocalResponseLanguage = currentHasResponseLanguage
        ? readStoredResponseLanguage()
        : null;
      const localResponseLanguageChanged =
        quickThemeSaving ||
        hasPendingQuickThemeSave() ||
        (currentHasResponseLanguage &&
          currentLocalResponseLanguage !== responseLanguageAtRequest);
      const loadedResponseLanguage =
        localResponseLanguageChanged && currentLocalResponseLanguage
          ? currentLocalResponseLanguage
          : currentHasResponseLanguage &&
              currentLocalResponseLanguage &&
              serverResponseLanguage === "en" &&
              currentLocalResponseLanguage !== "en"
            ? currentLocalResponseLanguage
            : currentHasResponseLanguage && currentLocalResponseLanguage
              ? currentLocalResponseLanguage
              : serverResponseLanguage;
      setResponseLanguage(loadedResponseLanguage);

      if (!currentHasLanguage || loadedLanguage !== currentLocalLanguage) {
        writeStoredLanguage(loadedLanguage);
      }
      if (
        !currentHasResponseLanguage ||
        loadedResponseLanguage !== currentLocalResponseLanguage
      ) {
        writeStoredResponseLanguage(loadedResponseLanguage);
      }
      // Writes the backend-loaded values into app-shell storage and dispatches
      // the code-block settings event; AppShellContext (the single source) picks
      // them up, so no separate copy needs seeding here.
      syncLoadedCodeBlockSettingsToAppShell(payload.ui);
      if (payload.providers) setProviders(payload.providers);
      if (payload.connection_targets) setConnectionTargets(payload.connection_targets);
      if (payload.task_kinds) setTaskKinds(payload.task_kinds);

      // A draft parked in an earlier session takes over the editable copy —
      // otherwise "Save Draft" would look like it had done nothing at all.
      {
        const stored = { draft: normalizeStoredDraft(payload.pending ?? null) };
        if (stored.draft) {
          setStoredDraft(stored.draft);
          if (stored.draft.catalog) setDraft(cloneCatalog(stored.draft.catalog));
          for (const [key, value] of Object.entries(stored.draft.extensions ?? {})) {
            // R73 P3-2: UI preferences persist immediately; drop any legacy
            // parked `extensions.ui` so stale drafts never revert live theme/UI.
            if (key === "ui") continue;
            pendingRef.current.set(key, value);
          }
          syncPendingKeys();
          setSavedSignature(
            JSON.stringify({
              catalog: payload.catalog ? (stored.draft.catalog ?? payload.catalog) : null,
              extensions: JSON.stringify(
                Object.fromEntries(
                  Array.from(pendingRef.current.entries()).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)),
                ),
              ),
            }),
          );
          // Pages fetch their own state in parallel with this and may have
          // already read an empty pending map. Bumping the revision re-runs
          // their load effect now that the draft is actually here.
          setDraftRevision((value) => value + 1);
        }
      }
      // A UI draft staged while this GET was failing omitted theme so a
      // placeholder could not be saved. Once the server confirms a theme,
      // put that value on the draft; Apply otherwise keeps the closed-over
      // payload and leaves localStorage and the document unchanged.
      if (!isCurrent()) return;
      const pendingUi = pendingRef.current.get("ui");
      if (
        loadedTheme &&
        extensionsRef.current.get("ui")?.dirty &&
        pendingUi &&
        typeof pendingUi === "object" &&
        !("theme" in pendingUi)
      ) {
        await stageUiRef.current({ theme: loadedTheme });
      }
      if (!isCurrent()) return;
      settingsLoaded = true;
    } catch (err) {
      if (!isCurrent()) return;
      // Transport errors can include the request URL and response details.
      console.error("Failed to load settings:", failureStatus ?? (err instanceof Error ? err.name : "Error"));
      const message = t("Could not load settings.");
      setSettingsError(failureStatus ? `${message} (HTTP ${failureStatus})` : message);
      // Resolve the loading gate so the page can render the error UI instead
      // of staying in an infinite skeleton state.
      setCatalogEditable((current) => (current === null ? false : current));
      initialSettingsSettledRef.current = true;
    }
    try {
      const statusResponse = await apiFetch(apiUrl("/api/system/status"));
      if (!isCurrent()) return;
      if (statusResponse.ok) {
        const payload = (await statusResponse.json()) as SystemStatus;
        if (!isCurrent()) return;
        setStatus(payload);
      }
    } catch (err) {
      if (!isCurrent()) return;
      console.error("Failed to load system status:", err instanceof Error ? err.name : "Error");
      // Only surface this when settings itself loaded; otherwise the
      // settings-fetch error already explains the disconnect.
      if (settingsLoaded) {
        setSettingsError((current) => current ?? t("System status unavailable."));
      }
    }
  }, [
    captureSettingsOwnership, displayOwnerRef, extensionsRef, initialSettingsSettledRef, loadStudioUi,
    pendingRef, serverDisplayLoadedRef, serverThemeLoadedRef, setCatalog, setCatalogEditable,
    setConnectionTargets, setDraft, setDraftRevision, setLanguage, setLearningDisplay, setLocalCodeBlock,
    setProviders, setResponseLanguage, setSavedSignature, setSettingsError, setStatus, setStoredDraft,
    setTaskKinds, setTheme, stageUiRef, syncPendingKeys, t,
  ]);
  const loadSettingsRef = useRef(loadSettings);
  loadSettingsRef.current = loadSettings;
  // Preview browser preferences while the server is unavailable. Do not
  // persist a fallback reply language: a later retry may supply its own.
  useEffect(() => {
    if (serverThemeLoadedRef.current) return;
    const stored = getStoredThemePreference();
    if (stored) setTheme(stored);
    if (hasStoredLanguage()) setLanguage(readStoredLanguage());
    if (hasStoredResponseLanguage() || hasStoredLanguage()) {
      setResponseLanguage(readStoredResponseLanguage());
    }
  }, [serverThemeLoadedRef, setLanguage, setResponseLanguage, setTheme]);
  // A language change recreates loadSettings; it must not close an ongoing test.
  useEffect(() => () => eventSourceRef.current?.close(), [eventSourceRef]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(""), 3500);
    return () => clearTimeout(timer);
  }, [setToast, toast]);
  useEffect(() => {
    try {
      browserStorage.writeRaw("session", DIAGNOSTICS_RESULTS_KEY, JSON.stringify(diagnosticsResults));
    } catch {
      // Session storage is an enhancement for cross-route feedback only.
    }
  }, [diagnosticsResults]);
  // Preferences are drafts too. Browser-wide appearance/language changes only
  // when Apply succeeds, so Discard has no global side effects to undo.
  const liveUi = useMemo<UiSettings>(
    () => ({
      ...learningDisplay,
      theme,
      system_light_theme: systemLightTheme,
      system_dark_theme: systemDarkTheme,
      prose_font: proseFont,
      language,
      response_language: responseLanguage,
      code_block_theme: effectiveCodeBlockTheme,
      code_block_show_line_numbers: effectiveCodeBlockShowLineNumbers,
      code_block_wrap_long_lines: effectiveCodeBlockWrapLongLines,
    }),
    [
      learningDisplay,
      theme,
      systemLightTheme,
      systemDarkTheme,
      proseFont,
      language,
      responseLanguage,
      effectiveCodeBlockTheme,
      effectiveCodeBlockShowLineNumbers,
      effectiveCodeBlockWrapLongLines,
    ],
  );
  const applyUi = useCallback((ui: Partial<UiSettings>) => {
    if (ui.system_light_theme !== undefined) {
      setSystemLightTheme(normalizeExplicitTheme(ui.system_light_theme, "light"));
    }
    if (ui.system_dark_theme !== undefined) {
      setSystemDarkTheme(normalizeExplicitTheme(ui.system_dark_theme, "dark"));
    }
    if (ui.system_light_theme !== undefined || ui.system_dark_theme !== undefined) {
      saveSystemThemePairing(
        normalizeExplicitTheme(ui.system_light_theme ?? systemPairRef.current.light, "light"),
        normalizeExplicitTheme(ui.system_dark_theme ?? systemPairRef.current.dark, "dark"),
      );
    }
    if (ui.prose_font !== undefined) {
      const nextFont = normalizeProseFont(ui.prose_font);
      setProseFont(nextFont);
      saveProseFont(nextFont);
    }
    if (serverThemeLoadedRef.current && ui.theme) {
      const origin = pendingThemeOriginRef.current;
      pendingThemeOriginRef.current = undefined;
      setTheme(ui.theme);
      if (origin) applyThemePreference(ui.theme, origin);
      else applyThemePreference(ui.theme);
    }
    if (ui.language) {
      setLanguage(ui.language);
      writeStoredLanguage(ui.language);
    }
    if (ui.response_language) {
      setResponseLanguage(ui.response_language);
      writeStoredResponseLanguage(ui.response_language);
    }
    syncLoadedCodeBlockSettingsToAppShell(ui);
  }, [
    pendingThemeOriginRef, serverThemeLoadedRef, setLanguage, setProseFont, setResponseLanguage,
    setSystemDarkTheme, setSystemLightTheme, setTheme, systemPairRef,
  ]);
  const [unsavedText, setUnsavedText] = useState<StudyField[]>([]);
  const persistUiImmediatePatch = useCallback(
    async (patch: Partial<UiSettings>, options?: { themeAlreadyApplied?: boolean }) => {
      const sanitized: Partial<UiSettings> = { ...patch };
      // Guard against persisting an unconfirmed theme placeholder if initial load failed.
      if ("theme" in sanitized && !serverThemeLoadedRef.current && !options?.themeAlreadyApplied) {
        delete sanitized.theme;
      }
      if (Object.keys(sanitized).length === 0) return;

      // Apply minimal delta optimistically so appearance/language/typography take effect immediately.
      if (sanitized.theme !== undefined && !options?.themeAlreadyApplied) {
        const origin = pendingThemeOriginRef.current;
        pendingThemeOriginRef.current = undefined;
        setTheme(sanitized.theme);
        if (origin) applyThemePreference(sanitized.theme, origin);
        else applyThemePreference(sanitized.theme);
      }
      if (sanitized.system_light_theme !== undefined) {
        const nextLight = normalizeExplicitTheme(sanitized.system_light_theme, "light");
        setSystemLightTheme(nextLight);
        saveSystemThemePairing(nextLight, systemPairRef.current.dark);
      }
      if (sanitized.system_dark_theme !== undefined) {
        const nextDark = normalizeExplicitTheme(sanitized.system_dark_theme, "dark");
        setSystemDarkTheme(nextDark);
        saveSystemThemePairing(systemPairRef.current.light, nextDark);
      }
      if (sanitized.prose_font !== undefined) {
        const nextFont = normalizeProseFont(sanitized.prose_font);
        setProseFont(nextFont);
        saveProseFont(nextFont);
      }
      if (sanitized.language !== undefined) {
        setLanguage(sanitized.language);
        writeStoredLanguage(sanitized.language);
      }
      if (sanitized.response_language !== undefined) {
        setResponseLanguage(sanitized.response_language);
        writeStoredResponseLanguage(sanitized.response_language);
      }
      if (
        sanitized.code_block_theme !== undefined ||
        sanitized.code_block_show_line_numbers !== undefined ||
        sanitized.code_block_wrap_long_lines !== undefined
      ) {
        const nextCodeBlock = syncLoadedCodeBlockSettingsToAppShell({
          code_block_theme: sanitized.code_block_theme ?? effectiveCodeBlockTheme,
          code_block_show_line_numbers:
            sanitized.code_block_show_line_numbers ?? effectiveCodeBlockShowLineNumbers,
          code_block_wrap_long_lines: sanitized.code_block_wrap_long_lines ?? effectiveCodeBlockWrapLongLines,
        });
        if (sanitized.code_block_theme !== undefined) {
          setCodeBlockTheme?.(nextCodeBlock.code_block_theme);
        }
        if (sanitized.code_block_show_line_numbers !== undefined) {
          setCodeBlockShowLineNumbers?.(nextCodeBlock.code_block_show_line_numbers);
        }
        if (sanitized.code_block_wrap_long_lines !== undefined) {
          setCodeBlockWrapLongLines?.(nextCodeBlock.code_block_wrap_long_lines);
        }
        setLocalCodeBlock((prev) => ({
          ...prev,
          ...(sanitized.code_block_theme !== undefined
            ? { code_block_theme: nextCodeBlock.code_block_theme }
            : {}),
          ...(sanitized.code_block_show_line_numbers !== undefined
            ? {
                code_block_show_line_numbers: nextCodeBlock.code_block_show_line_numbers,
              }
            : {}),
          ...(sanitized.code_block_wrap_long_lines !== undefined
            ? {
                code_block_wrap_long_lines: nextCodeBlock.code_block_wrap_long_lines,
              }
            : {}),
        }));
      }
      if (sanitized.content_font_scale !== undefined || sanitized.content_line_spacing !== undefined) {
        const nextDisplay = normalizeLearningDisplay({
          content_font_scale: sanitized.content_font_scale ?? learningDisplay.content_font_scale,
          content_line_spacing: sanitized.content_line_spacing ?? learningDisplay.content_line_spacing,
        });
        setLearningDisplay(nextDisplay);
        publishLearningDisplay(nextDisplay, displayOwnerRef.current);
      }

      // Drop any legacy parked UI extension so Apply never replays stale UI fields.
      if (pendingRef.current.has("ui")) {
        pendingRef.current.delete("ui");
        extensionsRef.current.delete("ui");
        syncPendingKeys();
      }

      const generation = settingsGenerationRef.current;
      const result = await persistUiImmediate(sanitized as Record<string, unknown>);
      if (result.aborted || generation !== settingsGenerationRef.current) return;
      // The write queue serializes deltas. A successful change to line spacing
      // cannot acknowledge a separate failed size or font-family change.
      const touched = studyFields.filter(key => sanitized[key] !== undefined);
      if (touched.length) {
        setUnsavedText(previous => {
          const remaining = previous.filter(key => !touched.includes(key));
          if (!result.ok) return [...remaining, ...touched];
          return remaining.length === previous.length ? previous : remaining;
        });
      }
      if (result.ok && result.data) {
        if (
          !serverDisplayLoadedRef.current &&
          (result.data.content_font_scale !== undefined || result.data.content_line_spacing !== undefined)
        ) {
          serverDisplayLoadedRef.current = true;
          const authoritative = normalizeLearningDisplay({
            content_font_scale:
              (result.data.content_font_scale as LearningDisplay["content_font_scale"]) ??
              sanitized.content_font_scale ??
              learningDisplay.content_font_scale,
            content_line_spacing:
              (result.data.content_line_spacing as LearningDisplay["content_line_spacing"]) ??
              sanitized.content_line_spacing ??
              learningDisplay.content_line_spacing,
          });
          setLearningDisplay(authoritative);
          publishLearningDisplay(authoritative, displayOwnerRef.current);
        }
      }
    },
    [settingsGenerationRef, displayOwnerRef, effectiveCodeBlockShowLineNumbers, effectiveCodeBlockTheme, effectiveCodeBlockWrapLongLines, extensionsRef, learningDisplay.content_font_scale, learningDisplay.content_line_spacing, pendingRef, pendingThemeOriginRef, serverDisplayLoadedRef, serverThemeLoadedRef, setCodeBlockShowLineNumbers, setCodeBlockTheme, setCodeBlockWrapLongLines, setLanguage, setLearningDisplay, setLocalCodeBlock, setProseFont, setResponseLanguage, setSystemDarkTheme, setSystemLightTheme, setTheme, syncPendingKeys, systemPairRef],
  );
  stageUiRef.current = persistUiImmediatePatch;
  const updateTheme = useCallback(
    async (theme: UiSettings["theme"], origin?: RevealOrigin) => {
      // Explicit selection is authoritative even while GET is unavailable.
      // It does not confirm the server's placeholder or the rest of its UI draft.
      pendingThemeOriginRef.current = undefined;
      // Apply DOM palette & React state synchronously before queueing persistence
      // so clicking Dark/Warm Paper responds on the current frame (<16ms).
      setTheme(theme);
      if (origin) applyThemePreference(theme, origin);
      else applyThemePreference(theme);
      return persistUiImmediatePatch({ theme }, { themeAlreadyApplied: true });
    },
    [pendingThemeOriginRef, persistUiImmediatePatch, setTheme],
  );
  const updateSystemLightTheme = useCallback(
    async (system_light_theme: Theme) => persistUiImmediatePatch({ system_light_theme }),
    [persistUiImmediatePatch],
  );
  const updateSystemDarkTheme = useCallback(
    async (system_dark_theme: Theme) => persistUiImmediatePatch({ system_dark_theme }),
    [persistUiImmediatePatch],
  );
  const updateProseFont = useCallback(
    async (prose_font: ProseFont) => persistUiImmediatePatch({ prose_font }),
    [persistUiImmediatePatch],
  );
  const updateLanguage = useCallback(
    async (language: UiSettings["language"]) => persistUiImmediatePatch({ language }),
    [persistUiImmediatePatch],
  );
  const updateResponseLanguage = useCallback(
    async (response_language: UiSettings["response_language"]) =>
      persistUiImmediatePatch({ response_language }),
    [persistUiImmediatePatch],
  );
  const updateCodeBlockTheme = useCallback(
    async (code_block_theme: CodeBlockThemeId) => persistUiImmediatePatch({ code_block_theme }),
    [persistUiImmediatePatch],
  );
  const updateCodeBlockShowLineNumbers = useCallback(
    async (code_block_show_line_numbers: boolean) =>
      persistUiImmediatePatch({ code_block_show_line_numbers }),
    [persistUiImmediatePatch],
  );
  const updateCodeBlockWrapLongLines = useCallback(
    async (code_block_wrap_long_lines: boolean) => persistUiImmediatePatch({ code_block_wrap_long_lines }),
    [persistUiImmediatePatch],
  );
  const updateContentFontScale = useCallback(
    async (content_font_scale: LearningDisplay["content_font_scale"]) =>
      persistUiImmediatePatch({ content_font_scale }),
    [persistUiImmediatePatch],
  );
  const updateContentLineSpacing = useCallback(
    async (content_line_spacing: LearningDisplay["content_line_spacing"]) =>
      persistUiImmediatePatch({ content_line_spacing }),
    [persistUiImmediatePatch],
  );
  const retryLearningText = useMemo(() => {
    if (!unsavedText.length) return undefined;
    return () => persistUiImmediatePatch(Object.fromEntries(
      unsavedText.map(key => [key, liveUi[key]]),
    ));
  }, [liveUi, persistUiImmediatePatch, unsavedText]);
  const resetLearningText = useCallback(
    async () => persistUiImmediatePatch(DEFAULT_LEARNING_DISPLAY),
    [persistUiImmediatePatch],
  );
  useEffect(() => {
    const onBoundary = () => {
      settingsGenerationRef.current += 1;
      setUnsavedText([]);
      setApplying(false);
      setSaving(false);
      const owner = recoveryPrincipal();
      serverDisplayLoadedRef.current = false;
      serverStudioUiLoadedRef.current = {
        systemLight: false,
        systemDark: false,
        proseFont: false,
      };
      displayOwnerRef.current = owner;
      setLearningDisplay(DEFAULT_LEARNING_DISPLAY);
      setLocalCodeBlock({});
      setSystemLightTheme("light");
      setSystemDarkTheme("dark");
      setProseFont("sans");
      clearPending();
      setStoredDraft(null);
      setSavedSignature(null);
      setCatalog(defaultCatalog());
      setDraft(defaultCatalog());
      setCatalogEditable(null);
      setProviders({
        llm: [],
        task: [],
        embedding: [],
        search: [],
        tts: [],
        stt: [],
        imagegen: [],
        videogen: [],
      });
      setConnectionTargets([]);
      setTaskKinds([]);
      setModelTests({});
      setDraftRevision((value) => value + 1);
      initialSettingsSettledRef.current = false;
      if (owner) void loadSettingsRef.current();
    };
    window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, onBoundary);
    // Tie the initial attempt to this lifecycle, not to the translated callback.
    // StrictMode cleanup invalidates an unfinished read; replay starts its replacement.
    if (!initialSettingsSettledRef.current) void loadSettingsRef.current();
    return () => {
      settingsGenerationRef.current += 1;
      window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, onBoundary);
    };
  }, [
    clearPending, displayOwnerRef, initialSettingsSettledRef, serverDisplayLoadedRef,
    serverStudioUiLoadedRef, setApplying, setCatalog, setCatalogEditable, setConnectionTargets, setDraft,
    setDraftRevision, setLearningDisplay, setLocalCodeBlock, setModelTests, setProseFont, setProviders,
    setSavedSignature, setSaving, setStoredDraft, setSystemDarkTheme, setSystemLightTheme, setTaskKinds,
    settingsGenerationRef,
  ]);
  const editedUi = useMemo(
    () => ({ ...liveUi, ...(JSON.parse(pendingSignature).ui as Partial<UiSettings> | undefined) }),
    [liveUi, pendingSignature],
  );
  return {
    loadSettings,
    applyUi,
    updateTheme,
    updateSystemLightTheme,
    updateSystemDarkTheme,
    updateProseFont,
    updateLanguage,
    updateResponseLanguage,
    updateCodeBlockTheme,
    updateCodeBlockShowLineNumbers,
    updateCodeBlockWrapLongLines,
    updateContentFontScale,
    updateContentLineSpacing,
    resetLearningText,
    retryLearningText,
    editedUi,
  };
}
