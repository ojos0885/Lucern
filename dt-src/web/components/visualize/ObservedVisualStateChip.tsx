"use client";

import { useSyncExternalStore } from "react";
import { SlidersHorizontal, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  clearObservedVisualState,
  formatObservedVisualStateSummary,
  getObservedVisualState,
  subscribeObservedVisualState,
  type ObservedVisualState,
} from "@/lib/visual-state-store";

const getServerSnapshot = (): ObservedVisualState | null => null;

export function useObservedVisualState(
  sessionKey?: string | null,
): ObservedVisualState | null {
  return useSyncExternalStore(
    subscribeObservedVisualState,
    () => getObservedVisualState(sessionKey),
    getServerSnapshot,
  );
}

export function ObservedVisualStateChip({
  sessionKey,
  className = "",
}: {
  sessionKey?: string | null;
  className?: string;
}) {
  const { t } = useTranslation();
  const observed = useObservedVisualState(sessionKey);

  if (!observed) return null;
  const summary = formatObservedVisualStateSummary(observed.state);
  if (!summary) return null;

  const labelText = observed.title
    ? t("inlineVisual.observedStateWithTitle", { title: observed.title })
    : t("inlineVisual.observedStateLabel");

  return (
    <div
      data-testid="observed-visual-state-chip"
      className={`flex min-w-0 items-center gap-2 px-3 pt-1.5 text-xs ${className}`}
    >
      <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-1">
        <SlidersHorizontal
          size={13}
          strokeWidth={1.8}
          aria-hidden="true"
          className="shrink-0 text-[var(--primary)]"
        />
        <span
          title={labelText}
          className="min-w-0 max-w-[62%] truncate font-medium text-[var(--foreground)]"
        >
          {labelText}
        </span>
        <span
          data-testid="observed-visual-state-summary"
          title={summary}
          className="min-w-0 flex-1 truncate font-mono text-xs text-[var(--muted-foreground)]"
        >
          {summary}
        </span>
        <button
          type="button"
          data-testid="observed-visual-state-clear"
          aria-label={t("inlineVisual.clearObservedState")}
          onClick={() => clearObservedVisualState(observed.visualId, sessionKey)}
          className="-mr-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
        >
          <X size={12} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

export default ObservedVisualStateChip;
