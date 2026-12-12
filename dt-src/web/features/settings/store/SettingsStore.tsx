"use client";

import { createContext, useContext, useMemo, type ReactNode } from "react";
import {
  type SettingsContextValue,
} from "./settings-model";
export { CONNECTABLE_SERVICES } from "@/lib/model-catalog-types";
export type {
  ProviderRef,
  Discovery,
  ServiceName,
  ModelCapabilities,
  ModelCapabilityKey,
  ApiFormat,
  CatalogModel,
  LlmContextWindowDetection,
  CatalogProfile,
  CatalogService,
  CatalogTaskOverride,
  TaskKindInfo,
  CatalogConnection,
  ConnectionTargetService,
  ConnectionTarget,
  Catalog,
  ProviderOption,
} from "@/lib/model-catalog-types";
export {
  RESPONSE_LANGUAGE_OPTIONS,
  type ResponseLanguageOption,
} from "./response-language-options";
export {
  type UiSettings, syncLoadedCodeBlockSettingsToAppShell, persistUiSettingsPatch,
  type SystemStatus, type EmbeddingCapabilities, type DiagnosticsResult,
  type ServiceReadiness, type DraftState, type StoredDraft, cloneCatalog,
  voiceService, generationService, defaultCatalog, getActiveProfile, getActiveModel,
  serviceConfigured, currentDiagnosticsResult, serviceReadiness, servicePendingApply,
  type SettingsExtension, type SettingsContextValue,
} from "./settings-model";
import { useAppShell } from "@/context/AppShellContext";
import { useSettingsState } from "./settings-state";
import { useAppearanceSettings } from "./appearance-store";
import { useCatalogEditor } from "./catalog-store";
import { useSettingsActions } from "./draft-store";
import { useSettingsDiagnostics } from "./diagnostics-store";

const SettingsContext = createContext<SettingsContextValue | null>(null);
export function useSettings(): SettingsContextValue {
  const ctx = useContext(SettingsContext);
  if (!ctx) {
    throw new Error("useSettings must be used inside <SettingsProvider>");
  }
  return ctx;
}

export function SettingsProvider({ children }: { children: ReactNode }) {
  const appShell = useAppShell();
  const state = useSettingsState(appShell);
  const appearance = useAppearanceSettings(state);
  const catalogEditor = useCatalogEditor(state);
  const actions = useSettingsActions(state, appearance);
  const diagnostics = useSettingsDiagnostics(state);
  const {
    status, systemLightTheme, systemDarkTheme, proseFont, catalog, draft,
    catalogEditable, providers, connectionTargets, taskKinds, storedDraft,
    draftRevision, toast, setToast, saving, applying, focusModel, clearFocusModel,
    logs, modelTests, testRunning, diagnosticsResults, llmContextDetection,
    embeddingCapabilities, activeSection, setActiveSection, registerExtension,
    pendingExtensionPayload, settingsError, draftState, hasUnsavedChanges,
    settingsLoading,
  } = state;
  const {
    loadSettings, updateTheme, updateSystemLightTheme, updateSystemDarkTheme,
    updateProseFont, updateLanguage, updateResponseLanguage, updateCodeBlockTheme,
    updateCodeBlockShowLineNumbers, updateCodeBlockWrapLongLines,
    updateContentFontScale, updateContentLineSpacing, resetLearningText, retryLearningText, editedUi,
  } = appearance;
  const {
    mutateCatalog, embeddingDefaultDim, addProfile, removeActiveProfile, addModel,
    connectionTarget, addConnection, updateConnectionField, removeConnection,
    unlinkProfile, linkConnectionToServices, removeActiveModel, updateProfileField,
    updateModelField, updateModelBoolField, updateContextWindowField,
    updateReasoningEffort, updateModelCapability, applyDetectedContextWindow,
  } = catalogEditor;
  const {
    saveDraft, applyService, saveRegistry, saveProvider, applyCatalogWithResult,
    applyCatalog, discardDraft,
  } = actions;
  const {
    runDetailedTest,
  } = diagnostics;
  const value = useMemo<SettingsContextValue>(
    () => ({
      catalog,
      draft,
      status,
      providers,
      catalogEditable,
      settingsLoading,
      settingsError,
      reloadSettings: loadSettings,
      hasUnsavedChanges,
      theme: editedUi.theme,
      systemLightTheme: editedUi.system_light_theme ?? systemLightTheme,
      systemDarkTheme: editedUi.system_dark_theme ?? systemDarkTheme,
      proseFont: editedUi.prose_font ?? proseFont,
      language: editedUi.language,
      responseLanguage: editedUi.response_language,
      codeBlockTheme: editedUi.code_block_theme,
      codeBlockShowLineNumbers: editedUi.code_block_show_line_numbers,
      codeBlockWrapLongLines: editedUi.code_block_wrap_long_lines,
      contentFontScale: editedUi.content_font_scale,
      contentLineSpacing: editedUi.content_line_spacing,
      updateContentFontScale,
      updateContentLineSpacing,
      resetLearningText,
      retryLearningText,
      toast,
      setToast,
      focusModel,
      clearFocusModel,
      updateTheme,
      updateSystemLightTheme,
      updateSystemDarkTheme,
      updateProseFont,
      updateLanguage,
      updateResponseLanguage,
      updateCodeBlockTheme,
      updateCodeBlockShowLineNumbers,
      updateCodeBlockWrapLongLines,
      mutateCatalog,
      addProfile,
      removeActiveProfile,
      addModel,
      removeActiveModel,
      updateProfileField,
      updateModelField,
      updateModelBoolField,
      updateContextWindowField,
      updateReasoningEffort,
      updateModelCapability,
      connectionTargets,
      taskKinds,
      connectionTarget,
      addConnection,
      updateConnectionField,
      removeConnection,
      unlinkProfile,
      linkConnectionToServices,
      llmContextDetection,
      applyDetectedContextWindow,
      saving,
      applying,
      saveDraft,
      applyCatalog,
      applyCatalogWithResult,
      saveProvider,
      saveRegistry,
      applyService,
      discardDraft,
      storedDraft,
      draftState,
      draftRevision,
      pendingExtensionPayload,
      registerExtension,
      logs,
      testRunning,
      modelTests,
      diagnosticsResults,
      embeddingCapabilities,
      runDetailedTest,
      embeddingDefaultDim,
      activeSection,
      setActiveSection,
    }),
    [
      editedUi,
      activeSection,
      addModel,
      addProfile,
      applyDetectedContextWindow,
      applyCatalog,
      applyCatalogWithResult,
      saveProvider,
      saveRegistry,
      applyService,
      applying,
      draftState,
      storedDraft,
      draftRevision,
      pendingExtensionPayload,
      discardDraft,
      catalog,
      catalogEditable,
      modelTests,
      diagnosticsResults,
      draft,
      embeddingCapabilities,
      embeddingDefaultDim,
      hasUnsavedChanges,
      llmContextDetection,
      logs,
      mutateCatalog,
      connectionTargets,
      taskKinds,
      connectionTarget,
      addConnection,
      updateConnectionField,
      removeConnection,
      unlinkProfile,
      linkConnectionToServices,
      providers,
      registerExtension,
      removeActiveModel,
      removeActiveProfile,
      runDetailedTest,
      saveDraft,
      saving,
      setActiveSection,
      settingsError,
      loadSettings,
      settingsLoading,
      status,
      testRunning,
      toast,
      setToast,
      focusModel,
      clearFocusModel,
      updateCodeBlockShowLineNumbers,
      updateCodeBlockTheme,
      updateCodeBlockWrapLongLines,
      updateContextWindowField,
      updateReasoningEffort,
      updateModelCapability,
      updateLanguage,
      updateResponseLanguage,
      updateModelBoolField,
      updateModelField,
      updateProfileField,
      updateContentFontScale,
      updateContentLineSpacing,
      resetLearningText,
      retryLearningText,
      updateTheme,
      updateSystemLightTheme,
      updateSystemDarkTheme,
      updateProseFont,
      systemLightTheme,
      systemDarkTheme,
      proseFont,
    ],
  );
  return (
    <SettingsContext.Provider value={value}>
      {children}
    </SettingsContext.Provider>
  );
}
