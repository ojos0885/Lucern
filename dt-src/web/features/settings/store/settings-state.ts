"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { recoveryPrincipal, recoveryPrincipalVersion } from "@/lib/recovery-principal";
import { apiFetch, apiUrl } from "@/lib/api";
import { EXTENSION_ENDPOINTS, type ExtensionKey } from "@/lib/settings-extensions";
import { DEFAULT_LEARNING_DISPLAY } from "@/lib/learning-display";
import { type ProseFont, type RevealOrigin, type Theme } from "@/lib/theme";
import { type IncompleteModel, type ModelTestState } from "@/lib/model-settings";
import {
  type ServiceName,
  type LlmContextWindowDetection,
  type ConnectionTarget,
  type Catalog,
  type ProviderOption,
  type TaskKindInfo,
} from "@/lib/model-catalog-types";
import {
  type UiSettings,
  type CodeBlockUiSettings,
  type SystemStatus,
  type EmbeddingCapabilities,
  type DiagnosticsResult,
  type DraftState,
  type StoredDraft,
  defaultCatalog,
  readStoredDiagnosticsResults,
  type SettingsExtension,
} from "./settings-model";

/** One mounted editor owns a read at a time. A write fences both older
 * reads and reads started during the PUT, even if fetch ignores its signal. */
export function useSettingsRequests<Payload>(objectKey: ExtensionKey) {
  const endpoint = EXTENSION_ENDPOINTS[objectKey];
  const owner = recoveryPrincipalVersion();
  const active = useRef(false);
  const read = useRef<AbortController | null>(null);
  const writeSequence = useRef(0);

  const cancelRead = useCallback(() => {
    read.current?.abort();
    read.current = null;
  }, []);

  useLayoutEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      writeSequence.current += 1;
      cancelRead();
    };
  }, [objectKey, owner, cancelRead]);

  const startRead = useCallback(() => {
    cancelRead();
    const controller = new AbortController();
    read.current = controller;
    return {
      response: apiFetch(apiUrl(endpoint), { signal: controller.signal }),
      isCurrent: () => active.current && read.current === controller &&
        !controller.signal.aborted && owner === recoveryPrincipalVersion(),
    };
  }, [cancelRead, endpoint, owner]);

  const startWrite = useCallback((payload: Payload) => {
    cancelRead();
    const sequence = ++writeSequence.current;
    return {
      response: apiFetch(apiUrl(endpoint), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
      isCurrent: () => active.current && sequence === writeSequence.current &&
        owner === recoveryPrincipalVersion(),
    };
  }, [cancelRead, endpoint, owner]);

  return { startRead, cancelRead, startWrite, owner };
}

interface CodeBlockPreferences {
  codeBlockTheme: string;
  codeBlockShowLineNumbers: boolean;
  codeBlockWrapLongLines: boolean;
  setCodeBlockTheme: (theme: string) => void;
  setCodeBlockShowLineNumbers: (show: boolean) => void;
  setCodeBlockWrapLongLines: (wrap: boolean) => void;
}

export function useSettingsState(preferences: CodeBlockPreferences) {
  const { t } = useTranslation();
  const router = useRouter();
  // Code-block appearance lives in AppShellContext (the single source of truth,
  // also consumed by RichCodeBlock). Read the values from there and delegate
  // writes to its setters; this provider only adds backend persistence on top.
  const {
    codeBlockTheme,
    codeBlockShowLineNumbers,
    codeBlockWrapLongLines,
    setCodeBlockTheme,
    setCodeBlockShowLineNumbers,
    setCodeBlockWrapLongLines,
  } = preferences;
  const [localCodeBlock, setLocalCodeBlock] = useState<Partial<CodeBlockUiSettings>>({});
  const effectiveCodeBlockTheme = localCodeBlock.code_block_theme ?? codeBlockTheme;
  const effectiveCodeBlockShowLineNumbers =
    localCodeBlock.code_block_show_line_numbers ?? codeBlockShowLineNumbers;
  const effectiveCodeBlockWrapLongLines = localCodeBlock.code_block_wrap_long_lines ?? codeBlockWrapLongLines;
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [theme, setTheme] = useState<UiSettings["theme"]>("system");
  const [systemLightTheme, setSystemLightTheme] = useState<Theme>("light");
  const [systemDarkTheme, setSystemDarkTheme] = useState<Theme>("dark");
  const [proseFont, setProseFont] = useState<ProseFont>("sans");
  const systemPairRef = useRef({ light: "light" as Theme, dark: "dark" as Theme });
  useLayoutEffect(() => {
    systemPairRef.current = { light: systemLightTheme, dark: systemDarkTheme };
  }, [systemLightTheme, systemDarkTheme]);
  // Stays false until GET /api/settings returns a theme. The "system"
  // placeholder above must not be written over a palette this browser chose.
  const serverThemeLoadedRef = useRef(false);
  const serverDisplayLoadedRef = useRef(false);
  const serverStudioUiLoadedRef = useRef({
    systemLight: false,
    systemDark: false,
    proseFont: false,
  });
  // An ownership epoch also rejects Alice → Bob → Alice stale responses.
  const settingsGenerationRef = useRef(0);
  const captureSettingsOwnership = useCallback(() => {
    const owner = recoveryPrincipal();
    const generation = settingsGenerationRef.current;
    return () => generation === settingsGenerationRef.current && owner === recoveryPrincipal();
  }, []);
  const initialSettingsSettledRef = useRef(false);
  const displayOwnerRef = useRef<string | null | undefined>(undefined);
  const [learningDisplay, setLearningDisplay] = useState(DEFAULT_LEARNING_DISPLAY);
  // Latest stageUi, so a confirmed load can rebuild a draft that omitted theme.
  const stageUiRef = useRef<(patch: Partial<UiSettings>) => Promise<void>>(async () => {});
  const [language, setLanguage] = useState<UiSettings["language"]>("en");
  const [responseLanguage, setResponseLanguage] = useState<UiSettings["response_language"]>("en");
  const [catalog, setCatalog] = useState<Catalog>(defaultCatalog());
  const [draft, setDraft] = useState<Catalog>(defaultCatalog());
  const [catalogEditable, setCatalogEditable] = useState<boolean | null>(null);
  const [providers, setProviders] = useState<Record<ServiceName, ProviderOption[]>>({
    llm: [],
    task: [],
    embedding: [],
    search: [],
    tts: [],
    stt: [],
    imagegen: [],
    videogen: [],
  });
  const [connectionTargets, setConnectionTargets] = useState<ConnectionTarget[]>([]);
  const [taskKinds, setTaskKinds] = useState<TaskKindInfo[]>([]);
  const [storedDraft, setStoredDraft] = useState<StoredDraft | null>(null);
  // Signature of the envelope as last written to the draft store.
  const [savedSignature, setSavedSignature] = useState<string | null>(null);
  const [draftRevision, setDraftRevision] = useState(0);
  const [toast, setToast] = useState("");
  const [saving, setSaving] = useState(false);
  const [applying, setApplying] = useState(false);
  const [focusModel, setFocusModel] = useState<IncompleteModel | null>(null);
  const clearFocusModel = useCallback(() => setFocusModel(null), []);
  // Empty string is the "no diagnostics yet" sentinel; the editor renders
  // a localized placeholder when logs is falsy. Don't seed an English
  // literal here — older code did, then read it back via .startsWith.
  const [logs, setLogs] = useState<string>("");
  const [modelTests, setModelTests] = useState<Record<string, ModelTestState>>({});
  const testBusyRef = useRef(false);
  const [testRunning, setTestRunning] = useState<ServiceName | null>(null);
  const [diagnosticsResults, setDiagnosticsResults] = useState<
    Partial<Record<ServiceName, DiagnosticsResult>>
  >(() => readStoredDiagnosticsResults());
  const [llmContextDetection, setLlmContextDetection] = useState<LlmContextWindowDetection | null>(null);
  const [embeddingCapabilities, setEmbeddingCapabilities] = useState<EmbeddingCapabilities | null>(null);
  const [activeSection, setActiveSection] = useState<string | null>(null);
  const eventSourceRef = useRef<EventSource | null>(null);
  // Extensions register their latest dirty/save on each render. Keep the
  // derived dirty state explicit instead of using an indirect version counter.
  const extensionsRef = useRef<Map<string, SettingsExtension>>(new Map());
  // Pending edits from settings pages that keep state outside the catalog,
  // kept here rather than in the pages themselves. A page unmounts on every
  // navigation inside Settings; holding its unsaved payload at the provider
  // is what makes leaving the page non-destructive.
  const pendingRef = useRef<Map<string, unknown>>(new Map());
  const pendingThemeOriginRef = useRef<RevealOrigin | undefined>(undefined);
  // A signature of the pending payloads rather than just their keys: the
  // toolbar has to notice the second edit to the same field, not only the
  // first, or "Draft saved" would keep showing after further typing.
  const [pendingSignature, setPendingSignature] = useState("{}");
  const syncPendingKeys = useCallback(() => {
    const entries = Array.from(pendingRef.current.entries()).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
    const next = JSON.stringify(Object.fromEntries(entries));
    setPendingSignature((current) => (current === next ? current : next));
  }, []);
  const registerExtension = useCallback(
    (key: string, ext: SettingsExtension | null) => {
      const map = extensionsRef.current;
      if (ext === null) {
        // Deregistration means "this page left the screen", never "discard
        // what was typed" — the pending payload deliberately outlives it.
        map.delete(key);
        return;
      }
      map.set(key, ext);
      if (ext.dirty) {
        if (ext.payload !== undefined) pendingRef.current.set(key, ext.payload);
      } else if (ext.payload != null) {
        // Clean *and* loaded means the user reverted, so the pending edit goes.
        // A null payload means the page is still fetching and has nothing to
        // say yet — dropping the pending edit there would delete it during the
        // very remount it is supposed to survive.
        pendingRef.current.delete(key);
      }
      syncPendingKeys();
    },
    [syncPendingKeys],
  );
  /** A payload this page left behind earlier in the session, if any. */
  const pendingExtensionPayload = useCallback((key: string) => pendingRef.current.get(key), []);
  const clearPending = useCallback(
    (applied?: Map<string, unknown>) => {
      if (!applied) pendingThemeOriginRef.current = undefined;
      for (const [key, payload] of pendingRef.current) {
        if (!applied || (applied.has(key) && applied.get(key) === payload)) {
          pendingRef.current.delete(key);
        }
      }
      for (const [key, ext] of extensionsRef.current) {
        if (!applied || (applied.has(key) && applied.get(key) === ext.payload)) {
          extensionsRef.current.set(key, { ...ext, dirty: false });
        }
      }
      syncPendingKeys();
    },
    [syncPendingKeys],
  );
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const envelopeSignature = useMemo(
    () =>
      JSON.stringify({
        catalog: catalogEditable ? draft : null,
        extensions: pendingSignature,
      }),
    [catalogEditable, draft, pendingSignature],
  );
  const differsFromLive = useMemo(
    () =>
      pendingSignature !== "{}" ||
      (catalogEditable === true && JSON.stringify(catalog) !== JSON.stringify(draft)),
    [catalog, catalogEditable, draft, pendingSignature],
  );
  const envelopeSignatureRef = useRef(envelopeSignature);
  useLayoutEffect(() => {
    envelopeSignatureRef.current = envelopeSignature;
  }, [envelopeSignature]);
  const changedStoredDraft =
    storedDraft !== null && savedSignature !== null && envelopeSignature !== savedSignature;
  const draftState: DraftState =
    !differsFromLive && !changedStoredDraft
      ? "clean"
      : envelopeSignature === savedSignature
        ? "saved"
        : "unsaved";
  const hasUnsavedChanges = draftState === "unsaved";
  // Moving between settings pages keeps unsaved edits (they live on the
  // provider), but closing or reloading the tab cannot — that is the moment
  // the work would disappear, so warn there. Only for edits with nowhere to
  // fall back to: once saved as a draft the server already has them.
  useEffect(() => {
    if (!hasUnsavedChanges) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [hasUnsavedChanges]);
  const settingsLoading = catalogEditable === null;
  return {
    t,
    router,
    setCodeBlockTheme,
    setCodeBlockShowLineNumbers,
    setCodeBlockWrapLongLines,
    setLocalCodeBlock,
    effectiveCodeBlockTheme,
    effectiveCodeBlockShowLineNumbers,
    effectiveCodeBlockWrapLongLines,
    status,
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
    catalog,
    setCatalog,
    draft,
    setDraft,
    catalogEditable,
    setCatalogEditable,
    providers,
    setProviders,
    connectionTargets,
    setConnectionTargets,
    taskKinds,
    setTaskKinds,
    storedDraft,
    setStoredDraft,
    setSavedSignature,
    draftRevision,
    setDraftRevision,
    toast,
    setToast,
    saving,
    setSaving,
    applying,
    setApplying,
    focusModel,
    setFocusModel,
    clearFocusModel,
    logs,
    setLogs,
    modelTests,
    setModelTests,
    testBusyRef,
    testRunning,
    setTestRunning,
    diagnosticsResults,
    setDiagnosticsResults,
    llmContextDetection,
    setLlmContextDetection,
    embeddingCapabilities,
    setEmbeddingCapabilities,
    activeSection,
    setActiveSection,
    eventSourceRef,
    extensionsRef,
    pendingRef,
    pendingThemeOriginRef,
    pendingSignature,
    syncPendingKeys,
    registerExtension,
    pendingExtensionPayload,
    clearPending,
    settingsError,
    setSettingsError,
    envelopeSignatureRef,
    draftState,
    hasUnsavedChanges,
    settingsLoading,
  };
}
