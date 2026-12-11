"use client";

import { useState } from "react";
import { CheckCircle2, Layers, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";

export const DAILY_SOFT_CAP = 15;

export interface StagedLectureCard {
  draft_id: string;
  question_id: string;
  timestamp_seconds: number;
  clock: string;
  section_title: string;
  question: string;
  correct_answer: string;
  explanation: string;
}

export interface CardStagingPreviewProps {
  cards: StagedLectureCard[];
  acceptedTodayCount?: number;
  busy?: boolean;
  onAcceptIds: (draftIds: string[]) => Promise<void>;
  onRejectIds: (draftIds: string[]) => Promise<void>;
}

/**
 * ADR-VID-200 V2-P2 §4.3: Clean Card Inbox staging review drawer adhering to
 * `DAILY_SOFT_CAP = 15` and 100% semantic design tokens (`ui/boundary clean: true`).
 */
export function CardStagingPreview({
  cards,
  acceptedTodayCount = 0,
  busy = false,
  onAcceptIds,
  onRejectIds,
}: CardStagingPreviewProps) {
  const { t } = useTranslation();
  const [deselected, setDeselected] = useState<Set<string>>(() => new Set());

  if (cards.length === 0) return null;

  const selectedIds = cards
    .map((c) => c.draft_id)
    .filter((id) => !deselected.has(id));
  const projectedTotal = acceptedTodayCount + selectedIds.length;
  const nearCap = projectedTotal >= DAILY_SOFT_CAP;

  const toggle = (draftId: string) => {
    setDeselected((prev) => {
      const next = new Set(prev);
      if (next.has(draftId)) next.delete(draftId);
      else next.add(draftId);
      return next;
    });
  };

  return (
    <section
      data-testid="card-staging-preview"
      aria-label={t("Card inbox preview")}
      className="space-y-2.5 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2">
        <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--foreground)]">
          <Layers className="size-3.5 text-[var(--primary)]" aria-hidden="true" />
          <span>{t("Card Inbox ({{count}})", { count: cards.length })}</span>
        </span>
        <span
          className={
            nearCap
              ? "rounded-full border border-[var(--warning)] bg-[var(--warning-surface)] px-2 py-0.5 text-[10.5px] font-medium tabular-nums text-[var(--warning-foreground)]"
              : "rounded-full border border-[var(--border)] bg-[var(--muted)] px-2 py-0.5 text-[10.5px] tabular-nums text-[var(--muted-foreground)]"
          }
        >
          {t("Today {{used}} / {{cap}}", {
            used: acceptedTodayCount,
            cap: DAILY_SOFT_CAP,
          })}
        </span>
      </div>

      {nearCap && (
        <p className="rounded-lg border border-[var(--warning)] bg-[var(--warning-surface)] px-2.5 py-1.5 text-[11px] text-[var(--warning-foreground)]">
          {t("Less is more: keeping daily new cards around 15 prevents review burnout.")}
        </p>
      )}

      <div className="space-y-2">
        {cards.map((card) => {
          const checked = !deselected.has(card.draft_id);
          return (
            <div
              key={card.draft_id}
              className="rounded-lg border border-[var(--border)] bg-[var(--background)] p-2"
            >
              <div className="flex items-start gap-2">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => toggle(card.draft_id)}
                  aria-label={card.section_title || card.clock}
                  className="mt-1 shrink-0"
                />
                <details className="min-w-0 flex-1">
                  <summary className="cursor-pointer select-none font-medium text-[var(--foreground)]">
                    {card.clock} · {card.section_title}
                  </summary>
                  <div className="mt-2 space-y-1.5 border-t border-[var(--border)] pt-2">
                    <div className="text-[var(--foreground)]">
                      <MarkdownRenderer content={card.question} />
                    </div>
                    <div className="rounded-md bg-[var(--muted)] px-2 py-1 text-[var(--foreground)]">
                      <MarkdownRenderer content={card.correct_answer} />
                    </div>
                  </div>
                </details>
              </div>
            </div>
          );
        })}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        <button
          type="button"
          disabled={busy}
          onClick={() => void onRejectIds(cards.map((c) => c.draft_id))}
          className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 py-1 text-[11px] font-medium text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-45"
        >
          <Trash2 className="size-3" aria-hidden="true" />
          <span>{t("Dismiss all")}</span>
        </button>
        <button
          type="button"
          data-testid="card-staging-accept-btn"
          disabled={busy || selectedIds.length === 0}
          onClick={() => void onAcceptIds(selectedIds)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1 text-[11px] font-semibold text-[var(--primary-foreground)] hover:opacity-95 disabled:opacity-45"
        >
          <CheckCircle2 className="size-3.5" aria-hidden="true" />
          <span>
            {t("Add {{count}} previewed cards to Practice", { count: selectedIds.length })}
          </span>
        </button>
      </div>
    </section>
  );
}
