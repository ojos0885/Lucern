"use client";

import { createContext, useContext, useMemo, type ReactNode } from "react";
import { useSettings, type SettingsContextValue } from "./SettingsStore";

type UiSettingsSlice = Pick<
  SettingsContextValue,
  | "contentFontScale"
  | "contentLineSpacing"
  | "updateContentFontScale"
  | "updateContentLineSpacing"
  | "resetLearningText"
  | "retryLearningText"
  | "theme"
  | "systemLightTheme"
  | "systemDarkTheme"
  | "proseFont"
  | "language"
  | "responseLanguage"
  | "codeBlockTheme"
  | "codeBlockShowLineNumbers"
  | "codeBlockWrapLongLines"
  | "updateTheme"
  | "updateSystemLightTheme"
  | "updateSystemDarkTheme"
  | "updateProseFont"
  | "updateLanguage"
  | "updateResponseLanguage"
  | "updateCodeBlockTheme"
  | "updateCodeBlockShowLineNumbers"
  | "updateCodeBlockWrapLongLines"
>;

const UiSettingsContext = createContext<UiSettingsSlice | null>(null);

export function UiSettingsProvider({ children }: { children: ReactNode }) {
  const source = useSettings();
  const value = useMemo<UiSettingsSlice>(
    () => ({
      contentFontScale: source.contentFontScale,
      contentLineSpacing: source.contentLineSpacing,
      updateContentFontScale: source.updateContentFontScale,
      updateContentLineSpacing: source.updateContentLineSpacing,
      resetLearningText: source.resetLearningText,
      retryLearningText: source.retryLearningText,
      theme: source.theme,
      systemLightTheme: source.systemLightTheme,
      systemDarkTheme: source.systemDarkTheme,
      proseFont: source.proseFont,
      language: source.language,
      responseLanguage: source.responseLanguage,
      codeBlockTheme: source.codeBlockTheme,
      codeBlockShowLineNumbers: source.codeBlockShowLineNumbers,
      codeBlockWrapLongLines: source.codeBlockWrapLongLines,
      updateTheme: source.updateTheme,
      updateSystemLightTheme: source.updateSystemLightTheme,
      updateSystemDarkTheme: source.updateSystemDarkTheme,
      updateProseFont: source.updateProseFont,
      updateLanguage: source.updateLanguage,
      updateResponseLanguage: source.updateResponseLanguage,
      updateCodeBlockTheme: source.updateCodeBlockTheme,
      updateCodeBlockShowLineNumbers: source.updateCodeBlockShowLineNumbers,
      updateCodeBlockWrapLongLines: source.updateCodeBlockWrapLongLines,
    }),
    [
      source.contentFontScale,
      source.contentLineSpacing,
      source.updateContentFontScale,
      source.updateContentLineSpacing,
      source.resetLearningText,
      source.retryLearningText,
      source.theme,
      source.systemLightTheme,
      source.systemDarkTheme,
      source.proseFont,
      source.language,
      source.responseLanguage,
      source.codeBlockTheme,
      source.codeBlockShowLineNumbers,
      source.codeBlockWrapLongLines,
      source.updateTheme,
      source.updateSystemLightTheme,
      source.updateSystemDarkTheme,
      source.updateProseFont,
      source.updateLanguage,
      source.updateResponseLanguage,
      source.updateCodeBlockTheme,
      source.updateCodeBlockShowLineNumbers,
      source.updateCodeBlockWrapLongLines,
    ],
  );
  return (
    <UiSettingsContext.Provider value={value}>
      {children}
    </UiSettingsContext.Provider>
  );
}

export function useUiSettings(): UiSettingsSlice {
  const value = useContext(UiSettingsContext);
  if (!value)
    throw new Error("useUiSettings must be used inside UiSettingsProvider");
  return value;
}
