"use client";

import { useCallback } from "react";
import { useTranslation } from "react-i18next";
import en from "@/locales/en/reading-studio.json";
import zh from "@/locales/zh/reading-studio.json";

export type ReadingStudioCopyKey = keyof typeof en;

export function useReadingStudioCopy() {
  const { i18n } = useTranslation();
  const isZh = Boolean(i18n?.language?.startsWith("zh"));
  return useCallback(
    (key: ReadingStudioCopyKey) => {
      const dict: Record<string, string> = isZh ? zh : en;
      return dict[key] ?? en[key];
    },
    [isZh],
  );
}
