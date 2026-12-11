"use client";

import { useEffect } from "react";
import Tooltip from "@/shared/ui/Tooltip";
import { PageContainer } from "@/components/layout/FeaturePage";
import { Loader2, Undo2, Check } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useSettings } from "@/features/settings/store/SettingsStore";

/** A single, explicit save bar with two calm actions: Discard or Apply immediately. */
export function SettingsToolbar() {
  const { t } = useTranslation();
  const {
    draftState,
    saving,
    applying,
    applyCatalog,
    discardDraft,
    toast,
  } = useSettings();
  const busy = saving || applying;

  useEffect(() => {
    if (draftState === "clean" || busy) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        (event.metaKey || event.ctrlKey) &&
        !event.altKey &&
        !event.shiftKey &&
        event.key.toLowerCase() === "s"
      ) {
        event.preventDefault();
        void applyCatalog();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [applyCatalog, busy, draftState]);

  if (draftState === "clean")
    return toast ? (
      <div
        role="status"
        className="shrink-0 border-t border-[color-mix(in_srgb,var(--border)_50%,transparent)] px-5 py-3 text-center text-xs text-[var(--muted-foreground)]"
      >
        {toast}
      </div>
    ) : null;
  return (
    <div
      data-tour="tour-actions"
      data-selection-toolbar
      className="shrink-0 border-t border-[var(--border)] bg-[var(--background)]"
    >
      <PageContainer spacing="toolbar" className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0" role="status">
          <p className="text-[13px] font-medium">
            {draftState === "saved"
              ? t("Draft not applied yet")
              : t("Unsaved changes")}
          </p>
          <p className="mt-0.5 text-[11px] text-[var(--muted-foreground)]">
            {toast || t("Applies pending changes across all settings pages.")}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={discardDraft}
            data-liquid-control="button"
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs text-[var(--muted-foreground)] hover:bg-[var(--accent)] disabled:opacity-40"
          >
            <Undo2 size={14} />
            {t("Discard")}
          </button>
          <Tooltip
            label={t("Apply changes immediately (Ctrl+S / ⌘S)")}
            side="top"
          >
            <button
              type="button"
              onClick={() => void applyCatalog()}
              data-liquid-control="primary"
              aria-busy={applying || undefined}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-2 text-xs font-semibold text-[var(--primary-foreground)] shadow-xs hover:brightness-95 disabled:opacity-40"
            >
              {applying ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <Check size={14} />
              )}
              {t("Apply changes")}
            </button>
          </Tooltip>
        </div>
      </PageContainer>
    </div>
  );
}
