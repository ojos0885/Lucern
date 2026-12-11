"use client";

import { useTranslation } from "react-i18next";
import en from "@/locales/en/chat-stage.json";
import zh from "@/locales/zh/chat-stage.json";

export type ChatStageCopyKey = keyof typeof en;

export function useChatStageCopy() {
  const { i18n } = useTranslation();
  const dict: Record<string, string> = i18n?.language?.startsWith("zh") ? zh : en;
  return (key: ChatStageCopyKey) => dict[key] ?? en[key];
}
