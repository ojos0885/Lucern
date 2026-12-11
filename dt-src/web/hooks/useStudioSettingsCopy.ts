"use client";

import { useTranslation } from "react-i18next";
import en from "@/locales/en/studio-settings.json";
import zh from "@/locales/zh/studio-settings.json";

export type StudioSettingsCopyKey = keyof typeof en;

export function useStudioSettingsCopy() {
  const { i18n } = useTranslation();
  const dict: Record<string, string> = i18n?.language?.startsWith("zh") ? zh : en;
  return (key: StudioSettingsCopyKey) => dict[key] ?? en[key];
}
