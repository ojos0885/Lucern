"use client";

import { type LearningDisplay } from "@/lib/learning-display";
import type { CodeBlockThemeId } from "@/lib/code-block-theme-id";
import {
  normalizeCodeBlockTheme,
  writeStoredCodeBlockShowLineNumbers,
  writeStoredCodeBlockTheme,
  writeStoredCodeBlockWrapLongLines,
  type ResponseLanguage,
} from "@/lib/app-shell-storage";
import { apiFetch, apiUrl } from "@/lib/api";
import {
  normalizeThemePreference,
  type ProseFont,
  type RevealOrigin,
  type Theme,
  type ThemePreference,
} from "@/lib/theme";
import { type IncompleteModel, type ModelTestState } from "@/lib/model-settings";
import { type RegistryEdit } from "@/lib/provider-registry";
import { browserStorage } from "@/shared/storage";
import type { AppLanguage } from "@/i18n/init";
import {
  type ServiceName,
  type ModelCapabilityKey,
  type CatalogModel,
  type LlmContextWindowDetection,
  type CatalogProfile,
  type CatalogConnection,
  type ConnectionTarget,
  type Catalog,
  type ProviderOption,
  type TaskKindInfo,
} from "@/lib/model-catalog-types";

export type UiSettings = LearningDisplay & {
  theme: ThemePreference;
  system_light_theme?: Theme;
  system_dark_theme?: Theme;
  prose_font?: ProseFont;
  language: AppLanguage;
  response_language: ResponseLanguage;
  code_block_theme: string;
  code_block_show_line_numbers: boolean;
  code_block_wrap_long_lines: boolean;
};

export type CodeBlockUiSettings = Pick<
  UiSettings,
  "code_block_theme" | "code_block_show_line_numbers" | "code_block_wrap_long_lines"
>;

type UiSettingsPatch = Partial<UiSettings>;

/** Drop theme so an unconfirmed placeholder cannot be staged or applied. */
function withoutUnconfirmedTheme(ui: UiSettings): Omit<UiSettings, "theme"> {
  const { theme: _theme, ...rest } = ui;
  return rest;
}

export function syncLoadedCodeBlockSettingsToAppShell(ui: Partial<CodeBlockUiSettings>): CodeBlockUiSettings {
  const normalized = {
    code_block_theme: normalizeCodeBlockTheme(ui.code_block_theme),
    code_block_show_line_numbers:
      ui.code_block_show_line_numbers === true ||
      String(ui.code_block_show_line_numbers).toLowerCase() === "true",
    code_block_wrap_long_lines:
      ui.code_block_wrap_long_lines === true ||
      String(ui.code_block_wrap_long_lines).toLowerCase() === "true",
  };

  writeStoredCodeBlockTheme(normalized.code_block_theme);
  writeStoredCodeBlockShowLineNumbers(normalized.code_block_show_line_numbers);
  writeStoredCodeBlockWrapLongLines(normalized.code_block_wrap_long_lines);

  return normalized;
}

export async function persistUiSettingsPatch(
  patch: UiSettingsPatch,
  fetcher: typeof apiFetch = apiFetch,
): Promise<void> {
  await fetcher(apiUrl("/api/settings/ui"), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
}

export type SystemStatus = {
  backend: { status: string; timestamp: string };
  llm: { status: string; model?: string; error?: string };
  embeddings: { status: string; model?: string; error?: string };
  search: { status: string; provider?: string; error?: string };
};

export type EmbeddingCapabilities = {
  detected_dim?: number;
  default_dim?: number;
  supported_dimensions?: number[];
  supports_variable_dimensions?: boolean;
  model_known?: boolean;
  active_dim?: number;
  active_dim_source?: string;
};

export type DiagnosticsResult = {
  state: "success" | "failed";
  message: string;
  profileId: string | null;
  modelId: string | null;
};

export type ServiceReadiness = "not_configured" | "untested" | "passed" | "failed";

/**
 * Where the current settings state lives.
 *   clean   — identical to what is applied
 *   unsaved — edited, not written anywhere yet
 *   saved   — written to the draft store, not applied
 */
export type DraftState = "clean" | "unsaved" | "saved";

/** What the server holds as unapplied. `catalog` comes back redacted. */
export type StoredDraft = {
  version: number;
  updated_at: string;
  catalog: Catalog | null;
  extensions: Record<string, unknown>;
};

export function normalizeStoredDraft(draft: StoredDraft | null): StoredDraft | null {
  const ui = draft?.extensions?.ui;
  if (!draft || !ui || typeof ui !== "object" || !("theme" in ui)) return draft;
  const theme = normalizeThemePreference(ui.theme);
  if (!theme || theme === ui.theme) return draft;
  return { ...draft, extensions: { ...draft.extensions, ui: { ...ui, theme } } };
}

export type SettingsPayload = {
  pending?: StoredDraft | null;
  ui: UiSettings;
  catalog?: Catalog;
  providers?: Record<ServiceName, ProviderOption[]>;
  connection_targets?: ConnectionTarget[];
  task_kinds?: TaskKindInfo[];
};

export const DIAGNOSTICS_RESULTS_KEY = "deeptutor.settings.diagnosticsResults.v1";

export function cloneCatalog(catalog: Catalog): Catalog {
  return JSON.parse(JSON.stringify(catalog)) as Catalog;
}

/** TTS/STT share the catalog shape but configure audio providers. */
export function voiceService(service: ServiceName): boolean {
  return service === "tts" || service === "stt";
}

/** imagegen/videogen share the catalog shape but configure media generation. */
export function generationService(service: ServiceName): boolean {
  return service === "imagegen" || service === "videogen";
}

/** Services whose model entry should prefill from the provider's default model. */
export function prefillsDefaultModel(service: ServiceName): boolean {
  return voiceService(service) || generationService(service);
}

export function defaultCatalog(): Catalog {
  return {
    version: 1,
    connections: [],
    services: {
      llm: { active_profile_id: null, active_model_id: null, profiles: [] },
      task: {
        active_profile_id: null,
        active_model_id: null,
        profiles: [],
      },
      embedding: {
        active_profile_id: null,
        active_model_id: null,
        profiles: [],
      },
      search: { active_profile_id: null, profiles: [] },
      tts: { active_profile_id: null, active_model_id: null, profiles: [] },
      stt: { active_profile_id: null, active_model_id: null, profiles: [] },
      imagegen: {
        active_profile_id: null,
        active_model_id: null,
        profiles: [],
      },
      videogen: {
        active_profile_id: null,
        active_model_id: null,
        profiles: [],
      },
    },
  };
}

export function getActiveProfile(catalog: Catalog, serviceName: ServiceName): CatalogProfile | null {
  const service = catalog.services[serviceName];
  return (
    service.profiles.find((profile) => profile.id === service.active_profile_id) ??
    service.profiles[0] ??
    null
  );
}

export function getActiveModel(catalog: Catalog, serviceName: ServiceName): CatalogModel | null {
  if (serviceName === "search") return null;
  const service = catalog.services[serviceName];
  const profile = getActiveProfile(catalog, serviceName);
  if (!profile) return null;
  return profile.models.find((model) => model.id === service.active_model_id) ?? profile.models[0] ?? null;
}

export function serviceConfigured(catalog: Catalog, serviceName: ServiceName): boolean {
  return serviceName === "search"
    ? Boolean(getActiveProfile(catalog, serviceName)?.provider)
    : Boolean(getActiveModel(catalog, serviceName)?.model);
}

export function currentDiagnosticsResult(
  catalog: Catalog,
  serviceName: ServiceName,
  diagnosticsResults: Partial<Record<ServiceName, DiagnosticsResult>>,
): DiagnosticsResult | null {
  const service = catalog.services[serviceName];
  const diagnostics = diagnosticsResults[serviceName];
  if (!diagnostics) return null;
  const profileId = service.active_profile_id ?? null;
  const modelId = serviceName === "search" ? null : (service.active_model_id ?? null);
  return diagnostics.profileId === profileId && diagnostics.modelId === modelId ? diagnostics : null;
}

export function serviceReadiness(
  catalog: Catalog,
  serviceName: ServiceName,
  diagnosticsResults: Partial<Record<ServiceName, DiagnosticsResult>>,
): ServiceReadiness {
  if (!serviceConfigured(catalog, serviceName)) return "not_configured";
  const diagnostics = currentDiagnosticsResult(catalog, serviceName, diagnosticsResults);
  if (diagnostics?.state === "failed") return "failed";
  if (diagnostics?.state === "success") return "passed";
  return "untested";
}

export function servicePendingApply(catalog: Catalog, draft: Catalog, service: ServiceName): boolean {
  return JSON.stringify(catalog.services[service]) !== JSON.stringify(draft.services[service]);
}

export function nextModelName(models: CatalogModel[], nameFor: (index: number) => string): string {
  const used = new Set(models.map((model) => model.name.trim()));
  let index = models.length + 1;
  while (used.has(nameFor(index))) {
    index += 1;
  }
  return nameFor(index);
}

export function readStoredDiagnosticsResults(): Partial<Record<ServiceName, DiagnosticsResult>> {
  if (typeof window === "undefined") return {};
  try {
    const parsed = JSON.parse(browserStorage.readRaw("session", DIAGNOSTICS_RESULTS_KEY) || "{}") as Partial<
      Record<ServiceName, DiagnosticsResult>
    >;
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

export interface SettingsExtension {
  dirty: boolean;
  save: () => Promise<void>;
  /**
   * The page's current editable state. Retained by the provider after the
   * page unmounts, so navigating away from a half-edited settings page no
   * longer throws the edit away, and stored in the draft so it survives a
   * reload. Pages that omit it keep the old (lossy) behaviour.
   */
  payload?: unknown;
}

export type SettingsContextValue = {
  // State
  catalog: Catalog;
  draft: Catalog;
  status: SystemStatus | null;
  providers: Record<ServiceName, ProviderOption[]>;
  catalogEditable: boolean | null;
  settingsLoading: boolean;
  settingsError: string | null;
  reloadSettings: () => Promise<void>;
  hasUnsavedChanges: boolean;
  theme: UiSettings["theme"];
  language: UiSettings["language"];
  responseLanguage: UiSettings["response_language"];
  systemLightTheme: Theme;
  systemDarkTheme: Theme;
  proseFont: ProseFont;
  codeBlockTheme: UiSettings["code_block_theme"];
  codeBlockShowLineNumbers: UiSettings["code_block_show_line_numbers"];
  codeBlockWrapLongLines: UiSettings["code_block_wrap_long_lines"];
  contentFontScale: LearningDisplay["content_font_scale"];
  contentLineSpacing: LearningDisplay["content_line_spacing"];
  toast: string;
  setToast: (value: string) => void;
  /** A blank model Apply refused, so its own page can open that row. */
  focusModel: IncompleteModel | null;
  clearFocusModel: () => void;

  // UI prefs
  updateTheme: (next: UiSettings["theme"], origin?: RevealOrigin) => Promise<void>;
  updateSystemLightTheme: (next: Theme) => Promise<void>;
  updateSystemDarkTheme: (next: Theme) => Promise<void>;
  updateProseFont: (next: ProseFont) => Promise<void>;
  updateLanguage: (next: UiSettings["language"]) => Promise<void>;
  updateResponseLanguage: (next: UiSettings["response_language"]) => Promise<void>;
  updateCodeBlockTheme: (next: CodeBlockThemeId) => Promise<void>;
  updateCodeBlockShowLineNumbers: (next: boolean) => Promise<void>;
  updateCodeBlockWrapLongLines: (next: boolean) => Promise<void>;

  updateContentFontScale: (next: LearningDisplay["content_font_scale"]) => Promise<void>;
  updateContentLineSpacing: (next: LearningDisplay["content_line_spacing"]) => Promise<void>;
  resetLearningText: () => Promise<void>;
  retryLearningText?: () => Promise<void>;

  // Catalog mutation
  mutateCatalog: (mutator: (next: Catalog) => void) => void;
  addProfile: (service: ServiceName) => void;
  /** Omitting the id targets whatever is in use — the historical meaning. */
  removeActiveProfile: (service: ServiceName, profileId?: string) => void;
  addModel: (service: ServiceName, profileId?: string) => void;
  removeActiveModel: (service: ServiceName, profileId?: string, modelId?: string) => void;
  updateProfileField: (
    service: ServiceName,
    field: keyof CatalogProfile,
    value: string,
    profileId?: string,
  ) => void;
  updateModelField: (
    service: ServiceName,
    field: keyof CatalogModel,
    value: string,
    profileId?: string,
    modelId?: string,
  ) => void;
  updateModelBoolField: (
    service: ServiceName,
    field: keyof CatalogModel,
    value: boolean,
    profileId?: string,
    modelId?: string,
  ) => void;
  updateContextWindowField: (value: string, profileId?: string, modelId?: string) => void;
  updateReasoningEffort: (value: string, profileId?: string, modelId?: string) => void;
  /** `null` clears the override so the built-in tables decide again. */
  updateModelCapability: (
    service: ServiceName,
    key: ModelCapabilityKey,
    value: boolean | null,
    profileId?: string,
    modelId?: string,
  ) => void;

  // Connections + task models
  connectionTargets: ConnectionTarget[];
  /** The calls DeepTutor makes on its own, in the order the backend lists them. */
  taskKinds: TaskKindInfo[];
  connectionTarget: (provider: string) => ConnectionTarget | null;
  addConnection: (input: {
    provider: string;
    name: string;
    api_key: string;
    base_url: string;
  }) => CatalogConnection;
  updateConnectionField: (id: string, field: keyof CatalogConnection, value: string) => void;
  removeConnection: (id: string) => void;
  unlinkProfile: (service: ServiceName, profileId: string) => void;
  linkConnectionToServices: (
    connection: Pick<CatalogConnection, "id" | "provider" | "name" | "api_key" | "base_url">,
    requests: { service: ServiceName; model: string }[],
  ) => { created: ServiceName[]; activated: ServiceName[] };
  llmContextDetection: LlmContextWindowDetection | null;
  applyDetectedContextWindow: () => void;

  // Save / apply
  saving: boolean;
  applying: boolean;
  saveDraft: () => Promise<boolean | null>;
  applyCatalog: () => Promise<void>;
  applyCatalogWithResult?: () => Promise<boolean | null>;
  /** Promote one model service without applying unrelated Settings drafts. */
  applyService: (service: ServiceName) => Promise<boolean>;
  saveRegistry: (edit: RegistryEdit) => Promise<boolean>;
  saveProvider: (service: ServiceName, profileId: string) => Promise<boolean>;
  discardDraft: () => Promise<void>;
  /** A draft parked on the server, waiting to be applied. */
  storedDraft: StoredDraft | null;
  draftState: DraftState;
  /** Bumped when a draft is discarded so pages re-read from the server. */
  draftRevision: number;
  pendingExtensionPayload: (key: string) => unknown;

  // Sub-page extension hooks. Sub-routes (e.g. /settings#memory) that own
  // state outside the catalog register a "dirty + save" pair so the global
  // Apply button can flush them alongside the catalog. Re-register on every
  // render — the latest closure wins.
  registerExtension: (key: string, ext: SettingsExtension | null) => void;

  // Diagnostics
  modelTests: Record<string, ModelTestState>;
  logs: string;
  testRunning: ServiceName | null;
  diagnosticsResults: Partial<Record<ServiceName, DiagnosticsResult>>;
  embeddingCapabilities: EmbeddingCapabilities | null;
  runDetailedTest: (
    service: ServiceName,
    selection?: { profileId: string; modelId?: string },
  ) => Promise<void>;

  // Helpers
  embeddingDefaultDim: (binding?: string) => string;

  // Which leaf is on screen inside a merged category page (models / chat /
  // agents). Null outside of one — the nav falls back to plain pathname
  // matching for every other route.
  activeSection: string | null;
  setActiveSection: (key: string | null) => void;
};
