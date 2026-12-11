'use client';
import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import en from '@/locales/en/video-learning.json';
import zh from '@/locales/zh/video-learning.json';

/** Loaded only with the video workspace, outside the startup dictionary. */
export function useVideoLearningText() {
  const { i18n } = useTranslation();
  const copy: Record<string, string> = i18n?.language?.startsWith('zh') ? zh : en;
  return useCallback(
    (key: string, values?: Record<string, string | number>) => {
      const template = copy[key] ?? copy.request_failed;
      if (!values) return template;
      return Object.entries(values).reduce(
        (out, [k, v]) => out.replaceAll(`{{${k}}}`, String(v)),
        template,
      );
    },
    [copy],
  );
}
