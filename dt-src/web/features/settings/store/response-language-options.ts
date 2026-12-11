import type { ResponseLanguage } from "@/i18n/languages";

export type ResponseLanguageOption = {
  value: ResponseLanguage;
  label: string;
};

/**
 * Every reply language the backend accepts (strictly converged to English & Simplified Chinese).
 */
export const RESPONSE_LANGUAGE_OPTIONS: readonly ResponseLanguageOption[] = [
  { value: "en", label: "English" },
  { value: "zh", label: "简体中文" },
];
