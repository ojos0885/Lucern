"use client";

import { Clock, PlayCircle, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { LectureCheckpoint } from "../api";

function formatClockShort(sec: number): string {
  const total = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

export interface BrowserSessionTabsProps {
  checkpoints: LectureCheckpoint[];
  activeUrl?: string;
  onSelect: (checkpoint: LectureCheckpoint) => void;
  onClose?: (checkpoint: LectureCheckpoint) => void;
}

/**
 * C5: Single-active-view recent-6 lightweight lecture checkpoint switcher.
 * Keeps 16GB RAM lean by never holding multiple live WebContentsViews.
 */
export function BrowserSessionTabs({
  checkpoints,
  activeUrl,
  onSelect,
  onClose,
}: BrowserSessionTabsProps) {
  const { t } = useTranslation();
  if (checkpoints.length === 0) return null;

  return (
    <nav
      aria-label={t("Recent lecture checkpoints")}
      data-testid="browser-session-tabs"
      className="flex items-center gap-1.5 overflow-x-auto border-t border-[var(--border)] bg-[var(--background)] px-3 py-1.5"
    >
      <span className="inline-flex shrink-0 items-center gap-1 text-[11px] font-medium text-[var(--muted-foreground)]">
        <Clock className="size-3" aria-hidden="true" />
        <span>{t("Recent")}</span>
      </span>
      {checkpoints.slice(0, 6).map((ckpt) => {
        const isCurrent = Boolean(activeUrl && activeUrl === ckpt.canonical_url);
        const label = ckpt.title || ckpt.provider;
        return (
          <div
            key={ckpt.tab_id}
            data-testid={`browser-session-tab-${ckpt.tab_id}`}
            className={
              isCurrent
                ? "inline-flex min-h-7 max-w-[228px] shrink-0 items-center rounded-lg border border-[var(--primary)] bg-[var(--card)] text-[11.5px] font-medium text-[var(--foreground)]"
                : "inline-flex min-h-7 max-w-[228px] shrink-0 items-center rounded-lg border border-[var(--border)] bg-[var(--card)] text-[11.5px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            }
          >
            <button
              type="button"
              onClick={() => onSelect(ckpt)}
              aria-current={isCurrent ? "page" : undefined}
              className="inline-flex min-w-0 flex-1 items-center gap-1.5 py-0.5 pl-2.5 pr-1 text-left"
            >
              <PlayCircle className="size-3 shrink-0 text-[var(--primary)]" aria-hidden="true" />
              <span className="truncate">{label}</span>
              {ckpt.current_seconds > 0 && (
                <span className="shrink-0 font-mono text-[10.5px] tabular-nums text-[var(--muted-foreground)]">
                  {formatClockShort(ckpt.current_seconds)}
                </span>
              )}
            </button>
            {onClose && (
              <button
                type="button"
                data-testid={`browser-session-tab-close-${ckpt.tab_id}`}
                aria-label={t("browserTabs.closeTab", { title: label })}
                onClick={(event) => {
                  event.stopPropagation();
                  onClose(ckpt);
                }}
                className="mr-1 inline-flex size-5 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)]"
              >
                <X className="size-3" aria-hidden="true" />
              </button>
            )}
          </div>
        );
      })}
    </nav>
  );
}
