"use client";

import { ChevronDown, Sparkles, Undo2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { sanitizePracticeSourceLabel } from "@/lib/practice-source-clean";
import type { StagedCardItem } from "@/lib/closed-loop-api";

export interface StagedInboxCalloutProps {
  visibleStagedItems: StagedCardItem[];
  visibleAutoEnqueuedItems: StagedCardItem[];
  pendingCount: number;
  autoEnqueuedCount: number;
  acceptanceRatePct: number | null;
  stagedBusy: string | null;
  onDecideStaged: (draftId: string, action: "accept" | "discard") => void;
  onBatchStaged: (action: "accept" | "discard") => void;
  onUndoAutoEnqueued: (draftId: string) => void;
}

export function StagedInboxCallout({
  visibleStagedItems,
  visibleAutoEnqueuedItems,
  pendingCount,
  autoEnqueuedCount,
  acceptanceRatePct,
  stagedBusy,
  onDecideStaged,
  onBatchStaged,
  onUndoAutoEnqueued,
}: StagedInboxCalloutProps) {
  const { t } = useTranslation();

  if (visibleAutoEnqueuedItems.length === 0 && visibleStagedItems.length === 0) {
    return null;
  }

  return (
    <details
      data-testid="review-inbox-drawer"
      className="group overflow-hidden rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)]"
    >
      <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-3 px-4 py-3 text-[13px] transition-colors duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] hover:bg-muted/40">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <Sparkles size={14} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
          <span className="font-semibold text-[var(--foreground)]">
            {t("closedLoop.reviewInboxSummaryTitle")}
          </span>
          {visibleStagedItems.length > 0 && (
            <span className="text-[12.5px] font-medium tabular-nums text-[var(--primary)]">
              {`· ${t("closedLoop.stagedInboxTitle", { count: pendingCount })}`}
            </span>
          )}
          {visibleAutoEnqueuedItems.length > 0 && (
            <span className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
              {`· ${t("closedLoop.autoEnqueuedTitle", { count: autoEnqueuedCount })}`}
            </span>
          )}
        </div>
        <ChevronDown
          size={15}
          aria-hidden="true"
          className="shrink-0 text-[var(--muted-foreground)] transition-transform duration-[var(--dt-duration-short)] group-open:rotate-180"
        />
      </summary>

      <div className="space-y-3 border-t border-[var(--border)] p-4">
        {visibleAutoEnqueuedItems.length > 0 && (
          <SemanticCallout
            tone="success"
            data-testid="auto-enqueued-cards-strip"
            title={t("closedLoop.autoEnqueuedTitle", { count: autoEnqueuedCount })}
          >
            <p className="text-[12.5px] text-[var(--muted-foreground)]">
              {t("closedLoop.autoEnqueuedSubtitle")}
            </p>
            <ul className="mt-2 space-y-1.5">
              {visibleAutoEnqueuedItems.slice(0, 3).map((card) => (
                <li
                  key={card.draft_id}
                  data-testid={`auto-enqueued-item-${card.draft_id}`}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[13px]"
                >
                  <span className="min-w-0 flex-1 truncate text-[var(--foreground)]">
                    <InlineMathText text={card.question} inlineDisplayMath />
                  </span>
                  <button
                    type="button"
                    data-testid={`auto-enqueued-undo-${card.draft_id}`}
                    disabled={Boolean(stagedBusy)}
                    onClick={() => onUndoAutoEnqueued(card.draft_id)}
                    className="inline-flex min-h-[32px] shrink-0 items-center gap-1 rounded-[var(--dt-radius-sm)] border border-[var(--border)] px-2.5 py-1 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:bg-muted hover:text-[var(--foreground)] disabled:opacity-45"
                  >
                    <Undo2 size={12} aria-hidden="true" />
                    <span>{t("closedLoop.autoEnqueuedUndoBtn")}</span>
                  </button>
                </li>
              ))}
            </ul>
          </SemanticCallout>
        )}

        {visibleStagedItems.length > 0 && (
          <SemanticCallout
            tone="info"
            data-testid="staged-cards-inbox"
            title={
              <span className="inline-flex flex-wrap items-center gap-2">
                <span>{t("closedLoop.stagedInboxTitle", { count: pendingCount })}</span>
                {acceptanceRatePct !== null && (
                  <span className="text-[12.5px] font-normal tabular-nums text-[var(--muted-foreground)]">
                    {`· ${t("closedLoop.stagedAcceptanceRate", {
                      rate: Math.round(acceptanceRatePct),
                    })}`}
                  </span>
                )}
              </span>
            }
            action={
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  data-testid="staged-accept-all-btn"
                  disabled={Boolean(stagedBusy)}
                  onClick={() => onBatchStaged("accept")}
                  className="rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-45"
                >
                  {t("closedLoop.stagedAcceptAllBtn")}
                </button>
                <button
                  type="button"
                  data-testid="staged-discard-all-btn"
                  disabled={Boolean(stagedBusy)}
                  onClick={() => onBatchStaged("discard")}
                  className="rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:bg-muted disabled:opacity-45"
                >
                  {t("closedLoop.stagedDiscardAllBtn")}
                </button>
              </div>
            }
          >
            <p className="text-[12.5px] text-[var(--muted-foreground)]">
              {t("closedLoop.stagedInboxSubtitle")}
            </p>
            <ul className="mt-3 space-y-2">
              {visibleStagedItems.slice(0, 5).map((card) => {
                const cleanMat = sanitizePracticeSourceLabel(card.material_title);
                return (
                  <li
                    key={card.draft_id}
                    data-testid={`staged-card-${card.draft_id}`}
                    className="flex flex-wrap items-start justify-between gap-3 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3.5 py-2.5 text-[13px]"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      {(card.knowledge_point_id || cleanMat) && (
                        <div className="flex flex-wrap items-center gap-1.5 text-[12.5px] text-[var(--muted-foreground)]">
                          {card.knowledge_point_id && (
                            <span className="font-medium text-[var(--primary)]">
                              {card.knowledge_point_id}
                            </span>
                          )}
                          {card.knowledge_point_id && cleanMat && <span>·</span>}
                          {cleanMat && (
                            <span className="tabular-nums">
                              {card.locator > 0 ? `${cleanMat} p.${card.locator}` : cleanMat}
                            </span>
                          )}
                        </div>
                      )}
                      <p className="font-medium text-[var(--foreground)]">
                        <InlineMathText text={card.question} inlineDisplayMath />
                      </p>
                      <p className="text-[12.5px] text-[var(--muted-foreground)]">
                        {`${t("closedLoop.stagedAnswerLabel")}: `}
                        <InlineMathText text={card.correct_answer} inlineDisplayMath />
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <button
                        type="button"
                        data-testid={`staged-accept-${card.draft_id}`}
                        disabled={Boolean(stagedBusy)}
                        onClick={() => onDecideStaged(card.draft_id, "accept")}
                        className="rounded-[var(--dt-radius-md)] border border-success/35 bg-success-surface px-2.5 py-1 text-[12.5px] font-medium text-success-foreground transition-opacity hover:opacity-90 disabled:opacity-45"
                      >
                        {t("closedLoop.stagedAcceptBtn")}
                      </button>
                      <button
                        type="button"
                        data-testid={`staged-discard-${card.draft_id}`}
                        disabled={Boolean(stagedBusy)}
                        onClick={() => onDecideStaged(card.draft_id, "discard")}
                        className="rounded-[var(--dt-radius-md)] border border-[var(--border)] px-2.5 py-1 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:bg-muted disabled:opacity-45"
                      >
                        {t("closedLoop.stagedDiscardBtn")}
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          </SemanticCallout>
        )}
      </div>
    </details>
  );
}
