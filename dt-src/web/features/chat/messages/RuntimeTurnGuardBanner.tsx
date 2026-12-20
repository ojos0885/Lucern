"use client";

import { AlertTriangle, CheckCircle2, Eye, EyeOff, PenLine, ShieldCheck } from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import type { TrustPostureMeta, TurnPedagogyMeta } from "@/contracts/generated/turn-protocol";
import type { TurnGuardRecord } from "@/lib/closed-loop-api";

export interface RuntimeTurnGuardBannerProps {
  guard?: TurnGuardRecord | null;
  unfolded: boolean;
  onToggleUnfold: () => void;
  onPrefillComposer?: (text: string) => void;
  turnPedagogyMeta?: TurnPedagogyMeta | null;
  trustPostureMeta?: TrustPostureMeta | null;
  materialKind?: "general" | "paper";
}

export function RuntimeTurnGuardBanner({
  guard,
  unfolded,
  onToggleUnfold,
  onPrefillComposer,
  turnPedagogyMeta,
  trustPostureMeta,
}: RuntimeTurnGuardBannerProps) {
  const { t } = useTranslation();
  const hasLeakFold = Boolean(guard?.leaked && guard.leak_fold_char_offset !== null);
  const hasMismatch =
    guard?.tutor_consistency === "mismatch" ||
    trustPostureMeta?.consistency_status === "mismatch";
  const hasGradedAttempt = Boolean(
    guard?.student_attempt_graded && guard.student_attempt_correct !== null,
  );
  const useCognitiveFocusLockCopy = turnPedagogyMeta !== undefined;
  const quietFold = turnPedagogyMeta?.suppress_followup_suggestions === true;

  if (!hasLeakFold && !hasMismatch && !hasGradedAttempt) {
    return null;
  }

  return (
    <div className="mt-2.5 space-y-2">
      {hasLeakFold && quietFold && (
        <div data-testid="runtime-leak-fold-card" className="space-y-1">
          {!unfolded && guard?.leak_fold_char_offset === 0 && guard.followup_question && (
            <div data-testid="runtime-leak-followup">
              <Markdown content={guard.followup_question} allowHtml={false} variant="compact" />
            </div>
          )}
          <button
            type="button"
            data-testid="runtime-leak-unfold-btn"
            aria-expanded={unfolded}
            onClick={onToggleUnfold}
            className="inline-flex min-h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] px-2 text-xs text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            {unfolded ? <EyeOff size={14} aria-hidden="true" /> : <Eye size={14} aria-hidden="true" />}
            {unfolded ? t("cognitive.hintCollapse") : t("cognitive.hintReveal")}
          </button>
        </div>
      )}
      {hasLeakFold && !quietFold && (
        <div
          data-testid="runtime-leak-fold-card"
          className="rounded-[var(--dt-radius-xl)] border border-[var(--border)] border-l-[3px] border-l-[var(--primary)] bg-[var(--secondary)] px-4 py-3 text-[13px] leading-relaxed text-[var(--foreground)]"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--primary)]">
              <ShieldCheck size={15} className="shrink-0" aria-hidden="true" />
              <span>
                {useCognitiveFocusLockCopy
                  ? t("cognitive.focusLockTitle")
                  : t("closedLoop.runtimeLeakFoldTitle")}
              </span>
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {!unfolded && onPrefillComposer && (
                <button
                  type="button"
                  data-testid="runtime-leak-try-step-btn"
                  onClick={() => onPrefillComposer(t("closedLoop.runtimeLeakTryPrompt"))}
                  className="inline-flex min-h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--primary)] bg-[var(--card)] px-3 py-1 text-xs font-medium text-[var(--primary)] transition-colors hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                >
                  <PenLine size={12} aria-hidden="true" />
                  <span>
                    {useCognitiveFocusLockCopy
                      ? t("cognitive.focusLockTryStep")
                      : t("closedLoop.runtimeLeakTryBtn")}
                  </span>
                </button>
              )}
              <button
                type="button"
                data-testid="runtime-leak-unfold-btn"
                aria-expanded={unfolded}
                onClick={onToggleUnfold}
                className="inline-flex min-h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                {unfolded ? (
                  <>
                    <EyeOff size={12} aria-hidden="true" />
                    <span>
                      {useCognitiveFocusLockCopy
                        ? t("cognitive.focusLockHide")
                        : t("closedLoop.runtimeLeakHideFullBtn")}
                    </span>
                  </>
                ) : (
                  <>
                    <Eye size={12} aria-hidden="true" />
                    <span>
                      {useCognitiveFocusLockCopy
                        ? t("cognitive.focusLockShow")
                        : t("closedLoop.runtimeLeakShowFullBtn")}
                    </span>
                  </>
                )}
              </button>
            </div>
          </div>
          <div
            className={`grid transition-[grid-template-rows] duration-200 ease-[var(--dt-ease-standard)] motion-reduce:transition-none ${
              unfolded ? "grid-rows-[0fr]" : "grid-rows-[1fr]"
            }`}
          >
            <div className="min-h-0 overflow-hidden">
              {guard?.followup_question && !unfolded && (
                <div
                  data-testid="runtime-leak-followup"
                  className="mt-2 text-[13px] font-medium text-[var(--foreground)]"
                >
                  <Markdown content={guard.followup_question} allowHtml={false} variant="compact" />
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {hasMismatch && (
        <div
          role="alert"
          data-testid="tutor-consistency-warning"
          className="flex items-start gap-2 rounded-[var(--dt-radius-xl)] border border-warning/35 bg-warning-surface px-3 py-2 text-xs text-warning-foreground"
        >
          <AlertTriangle size={14} className="mt-0.5 shrink-0 text-[var(--warning)]" aria-hidden="true" />
          <div className="min-w-0 flex-1">
            <span className="font-semibold">{t("closedLoop.tutorConsistencyWarningTitle")}</span>
            <span className="ml-1.5">
              {guard?.tutor_consistency !== "mismatch" && trustPostureMeta?.consistency_warning
                ? trustPostureMeta.consistency_warning
                : t("closedLoop.tutorConsistencyWarningBody")}
            </span>
          </div>
        </div>
      )}

      {hasGradedAttempt && guard && (
        <div
          data-testid="student-try-first-graded-badge"
          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
            guard.student_attempt_correct
              ? "border-success/35 bg-success-surface text-success-foreground"
              : "border-warning/35 bg-warning-surface text-warning-foreground"
          }`}
        >
          <CheckCircle2 size={12} aria-hidden="true" />
          <span>
            {guard.student_attempt_correct
              ? t("closedLoop.tryFirstAttemptCorrectBadge")
              : t("closedLoop.tryFirstAttemptRetryBadge")}
          </span>
        </div>
      )}
    </div>
  );
}
