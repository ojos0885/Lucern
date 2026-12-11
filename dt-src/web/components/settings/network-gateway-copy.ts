import { useTranslation } from 'react-i18next';
import zh from '@/locales/zh/network-gateway.json';
import en from '@/locales/en/network-gateway.json';

export function useGatewayCopy() {
  const { i18n } = useTranslation();
  const copy: Record<string, string> = (i18n?.resolvedLanguage ?? i18n?.language ?? '').startsWith('zh') ? zh : en;
  return (key: string, values?: Record<string, string | number>) => {
    let result = copy[key] ?? copy['Setup request failed'];
    for (const [name, value] of Object.entries(values ?? {})) result = result.replaceAll(`{{${name}}}`, String(value));
    return result;
  };
}
