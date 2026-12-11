"use client";

import { useEffect, useState } from "react";
import i18n from "i18next";

import {
  ensureLanguage,
  initI18n,
  normalizeLanguage,
  type AppLanguage,
} from "./init";
import { hasStoredLanguage, readStoredLanguage } from "@/context/app-shell-storage";

// Initialize i18next at module load (before any React render) so that the
// `init()` call — which fires `initialized` / `languageChanged` events that
// trigger setState on subscribed components — never happens during another
// component's render phase.
initI18n();

// R73 P4-1: Preload the browser's stored locale bundle (defaulting to Simplified Chinese on fresh install)
// immediately at module load, in parallel with React hydration.
if (typeof window !== "undefined") {
  void ensureLanguage(hasStoredLanguage() ? readStoredLanguage() : "zh");
}

export function I18nProvider({
  language,
  enabled = true,
  children,
}: {
  language: AppLanguage | string;
  enabled?: boolean;
  children: React.ReactNode;
}) {
  const nextLang = normalizeLanguage(language);
  const [readyLanguage, setReadyLanguage] = useState<AppLanguage | null>(() =>
    enabled &&
    i18n.language === nextLang &&
    i18n.hasResourceBundle(nextLang, "app")
      ? nextLang
      : null,
  );

  useEffect(() => {
    let cancelled = false;
    if (!enabled) return () => undefined;
    void ensureLanguage(nextLang).then(async () => {
      if (cancelled) return;
      if (i18n.language !== nextLang) {
        await i18n.changeLanguage(nextLang);
      }
      if (cancelled) return;
      // Keep <html lang="..."> in sync for CJK glyph forms, accessibility & Intl defaults.
      document.documentElement.lang = nextLang === "zh" ? "zh-CN" : nextLang;
      setReadyLanguage(nextLang);
    });
    return () => {
      cancelled = true;
    };
  }, [enabled, nextLang]);

  // R73 P4-1: Only render the zero-text matching shell skeleton on the initial cold load
  // (`readyLanguage === null`). Once mounted, language switches NEVER unmount the React tree.
  if (!enabled || readyLanguage === null) {
    return (
      <div
        aria-busy="true"
        aria-hidden="true"
        className="flex min-h-dvh w-full bg-[var(--background)]"
      >
        <div className="hidden w-[240px] shrink-0 border-r border-border/60 bg-[var(--sidebar-background,var(--card))] p-3 md:flex md:flex-col md:gap-2.5">
          <div className="h-7 w-28 rounded-lg bg-muted/60" />
          <div className="mt-2 h-8 w-full rounded-lg bg-muted/45" />
          <div className="h-8 w-4/5 rounded-lg bg-muted/35" />
          <div className="h-8 w-3/4 rounded-lg bg-muted/30" />
        </div>
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="h-11 shrink-0 border-b border-border/60 bg-[var(--background)]" />
          <div className="mx-auto mt-10 w-full max-w-3xl space-y-4 px-6">
            <div className="h-7 w-52 rounded-lg bg-muted/50" />
            <div className="h-28 w-full rounded-2xl bg-muted/35" />
          </div>
        </div>
      </div>
    );
  }
  return children;
}
