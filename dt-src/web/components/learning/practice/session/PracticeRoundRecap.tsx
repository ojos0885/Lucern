"use client";

import dynamic from "next/dynamic";
import { useState } from "react";
import { CheckCircle2, ChevronDown, ChevronRight, History, XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import {
  ScratchpadStepAuditCard,
  type ScratchpadAuditStepVerdict,
} from "@/features/pedagogy/components/ScratchpadStepAuditCard";
import type { RoundRecap, RoundRecapItem } from "@/lib/feedback-experience";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";

const LazyMistakeTriageQuickBar = dynamic(
  () =>
    import("@/features/mistake-triage/components/MistakeTriageQuickBar").then(
      (mod) => mod.MistakeTriageQuickBar,
    ),
  { ssr: false },
);

const LazyTasteFeedbackPills = dynamic(
  () =>
    import("@/features/mistake-triage/components/TasteFeedbackPills").then(
      (mod) => mod.TasteFeedbackPills,
    ),
  { ssr: false },
);

export interface EnrichedRoundRecapItem extends RoundRecapItem {
  user_answer?: string;
  correct_answer?: string;
  explanation?: string;
  rating?: string;
  is_correct?: boolean | null;
  misconception_code?: string;
  misconception_tag?: string;
  misconception_bridge?: string;
  step_verdicts?: ScratchpadAuditStepVerdict[];
  earliest_error_step?: number | null;
  rubric_items?: Array<{
    criterion: string;
    points: number;
    earned: number;
    hit: boolean;
    comment?: string;
  }>;
  scratchpad_image_urls?: string[];
}

export function PracticeRoundRecap({
  roundRecap,
  workspaceName,
  workspaceId,
  onInspectEntry,
}: {
  roundRecap: RoundRecap;
  workspaceName?: string;
  workspaceId?: string;
  onInspectEntry?: (entryId: number) => void;
}) {
  const { t } = useTranslation();
  const resolvedWorkspaceId = workspaceId ?? activeWorkspaceId();
  const [expandedIds, setExpandedIds] = useState<Record<number, boolean>>({});
  const reaction = roundRecap.partnerReaction;
  const feedback =
    reaction && "message" in reaction && typeof reaction.message === "string"
      ? reaction.message
      : reaction && "utterance" in reaction && typeof reaction.utterance === "string"
        ? reaction.utterance
        : "";

  const items = roundRecap.items as EnrichedRoundRecapItem[];

  return (
    <div
      data-testid="honest-round-recap"
      className="mx-auto mt-6 max-w-2xl space-y-4 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--background)] p-4 text-left"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 text-[12.5px] text-[var(--muted-foreground)]">
        <span className="font-semibold text-[var(--foreground)]">
          {t("Honest schedule recap")}
          {workspaceName ? ` · ${workspaceName}` : ""}
        </span>
        <span className="tabular-nums">
          {t("{{count}} scheduled", { count: items.length })}
        </span>
      </div>

      {feedback && (
        <p className="text-[14px] leading-6 text-[var(--foreground)]">{feedback}</p>
      )}

      {items.length > 0 && (
        <ul className="space-y-2 text-[13px]">
          {items.map((item) => {
            const isWrong =
              item.is_correct === false ||
              item.rating === "again" ||
              Boolean(item.is_mistake);
            const hasDetails = Boolean(
              item.user_answer ||
                item.correct_answer ||
                item.explanation ||
                item.misconception_tag ||
                (item.step_verdicts && item.step_verdicts.length > 0) ||
                (item.rubric_items && item.rubric_items.length > 0),
            );
            const canExpand = hasDetails || isWrong;
            const isExpanded = Boolean(expandedIds[item.id]);

            return (
              <li
                key={item.id}
                data-testid={`recap-item-${item.id}`}
                className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] px-3.5 py-2.5"
              >
                <div className="flex items-center justify-between gap-3">
                  <button
                    type="button"
                    aria-expanded={isExpanded}
                    onClick={() =>
                      setExpandedIds((prev) => ({
                        ...prev,
                        [item.id]: !isExpanded,
                      }))
                    }
                    className="flex min-w-0 flex-1 items-center gap-2 text-left"
                  >
                    {canExpand ? (
                      isExpanded ? (
                        <ChevronDown
                          size={14}
                          className="shrink-0 text-[var(--muted-foreground)]"
                        />
                      ) : (
                        <ChevronRight
                          size={14}
                          className="shrink-0 text-[var(--muted-foreground)]"
                        />
                      )
                    ) : null}
                    {item.is_correct === true ? (
                      <CheckCircle2
                        size={14}
                        className="shrink-0 text-[var(--success)]"
                        aria-hidden="true"
                      />
                    ) : item.is_correct === false ? (
                      <XCircle
                        size={14}
                        className="shrink-0 text-[var(--danger-text)]"
                        aria-hidden="true"
                      />
                    ) : null}
                    <span className="min-w-0 flex-1 truncate text-[var(--foreground)]">
                      <InlineMathText text={item.question} inlineDisplayMath />
                    </span>
                  </button>

                  <div className="flex shrink-0 items-center gap-2.5">
                    <span className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                      {`${Math.max(1, Math.round(item.interval_days))}d · ${new Date(
                        item.due_at * 1000,
                      ).toLocaleDateString()}`}
                    </span>
                    {onInspectEntry && (
                      <button
                        type="button"
                        data-testid={`recap-inspect-entry-${item.id}`}
                        onClick={() => onInspectEntry(item.id)}
                        className="inline-flex items-center gap-1 rounded-[var(--dt-radius-sm)] border border-[var(--border)] px-2 py-0.5 text-[12.5px] text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                      >
                        <History size={12} aria-hidden="true" />
                        <span>{t("reviewWorkbench.recap.inspectBtn")}</span>
                      </button>
                    )}
                  </div>
                </div>

                {isExpanded && canExpand && (
                  <div className="mt-3 space-y-2.5 border-t border-[var(--border)] pt-2.5 text-[13px]">
                    {item.user_answer && (
                      <div>
                        <span className="font-medium text-[var(--muted-foreground)]">
                          {`${t("Your Answer")}: `}
                        </span>
                        <InlineMathText text={item.user_answer} inlineDisplayMath />
                      </div>
                    )}
                    {item.correct_answer && (
                      <div>
                        <span className="font-medium text-[var(--success)]">
                          {`${t("Reference Answer")}: `}
                        </span>
                        <InlineMathText text={item.correct_answer} inlineDisplayMath />
                      </div>
                    )}
                    {item.explanation && (
                      <div className="text-[12.5px] leading-5 text-[var(--foreground-secondary)]">
                        <span className="font-medium text-[var(--foreground)]">
                          {`${t("Explanation")}: `}
                        </span>
                        <InlineMathText text={item.explanation} inlineDisplayMath />
                      </div>
                    )}
                    {item.misconception_tag && (
                      <SemanticCallout tone="warning" title={item.misconception_tag}>
                        {item.misconception_bridge ? (
                          <InlineMathText
                            text={item.misconception_bridge}
                            inlineDisplayMath
                          />
                        ) : null}
                      </SemanticCallout>
                    )}
                    {item.step_verdicts && item.step_verdicts.length > 0 && (
                      <ScratchpadStepAuditCard
                        stepVerdicts={item.step_verdicts}
                        earliestErrorStep={item.earliest_error_step ?? null}
                        bridgeZh={item.misconception_bridge}
                      />
                    )}
                    {isWrong && (
                      <div className="space-y-2.5 pt-1">
                        <LazyMistakeTriageQuickBar
                          entryId={item.id}
                          chapterKey={item.section_title ?? ""}
                          enableShortcuts={false}
                          compact
                          workspaceId={resolvedWorkspaceId}
                        />
                        <LazyTasteFeedbackPills
                          entryId={item.id}
                          questionText={item.question}
                          workspaceId={resolvedWorkspaceId}
                        />
                      </div>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
