"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useMemo, useState } from "react";
import { ArrowRight, BookOpen, CheckCircle2, History, RotateCcw } from "lucide-react";
import { scopedUrl } from "@/lib/workspace-scope";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { PracticeQueueState } from "./usePracticeQueueController";
import { PracticeRoundRecap, type EnrichedRoundRecapItem } from "./PracticeRoundRecap";

const QuestionAttemptDrawer = dynamic(
  () =>
    import("@/features/review/components/QuestionAttemptDrawer").then(
      (m) => m.QuestionAttemptDrawer,
    ),
  { ssr: false },
);

export function PracticeCompletion({
  againCount,
  backLabel,
  cramOnly,
  mode,
  nextDue,
  onClose,
  phase2NewLesson,
  recapFailed,
  retryMistakes,
  roundAgainCount,
  roundRecaps,
  saved,
  sessionRunId,
  sessionWorkspaceId,
  setRecapAttempt,
  skipped,
  t,
}: Pick<
  PracticeQueueState,
  | "againCount"
  | "backLabel"
  | "complete"
  | "cramOnly"
  | "mode"
  | "nextDue"
  | "onClose"
  | "phase2NewLesson"
  | "questions"
  | "recapFailed"
  | "retryMistakes"
  | "roundAgainCount"
  | "roundRecaps"
  | "saved"
  | "sessionRunId"
  | "sessionWorkspaceId"
  | "setRecapAttempt"
  | "skipped"
  | "t"
>) {
  const [drawerEntryId, setDrawerEntryId] = useState<number | null>(null);

  const mistakeCount = useMemo(() => {
    const ids = new Set<number>();
    for (const entry of roundRecaps) {
      for (const item of entry.recap.items as EnrichedRoundRecapItem[]) {
        if (item.is_correct === false || item.rating === "again" || item.is_mistake) {
          ids.add(item.id);
        }
      }
    }
    return Math.max(ids.size, againCount);
  }, [againCount, roundRecaps]);

  const historyPath = `/learning/practice?tab=history${
    sessionRunId ? `&run=${encodeURIComponent(sessionRunId)}` : ""
  }`;
  const historyHref = sessionWorkspaceId
    ? scopedUrl(historyPath, sessionWorkspaceId)
    : historyPath;

  return (
    <>
      <div className="rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] px-6 py-10 text-center">
        <CheckCircle2 className="mx-auto mb-4 text-[var(--success)]" size={32} />
        <h2 className="font-serif text-[22px] font-semibold text-[var(--foreground)]">
          {t("Practice complete")}
        </h2>
        <p className="mt-3 text-[14px] text-[var(--muted-foreground)]">
          {t("reviewWorkbench.recap.savedRatings", { count: saved + roundAgainCount })}
        </p>
        {cramOnly && (
          <p className="mt-2 text-[14px] text-[var(--muted-foreground)]">
            {t("reviewWorkbench.recap.focusedPractice")}
          </p>
        )}
        {skipped > 0 && (
          <p className="mt-2 text-[14px] text-[var(--muted-foreground)]">
            {t("reviewWorkbench.recap.skipped", { count: skipped })}
          </p>
        )}
        {againCount > 0 && (
          <p className="mt-2 text-[14px] text-[var(--muted-foreground)]">
            {t("reviewWorkbench.recap.markedAgain", { count: againCount })}
          </p>
        )}
        {!cramOnly && nextDue != null && (
          <p className="mt-2 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
            {t("Next review: {{date}}", {
              date: new Date(nextDue * 1000).toLocaleDateString(),
            })}
          </p>
        )}

        {mode !== "pure" &&
          roundRecaps.map(({ key, workspaceName, recap }) => (
            <PracticeRoundRecap
              key={key}
              roundRecap={recap}
              workspaceName={workspaceName}
              onInspectEntry={(entryId) => setDrawerEntryId(entryId)}
            />
          ))}

        {mode !== "pure" && recapFailed && (
          <div className="mt-4 flex flex-wrap items-center justify-center gap-2 text-[14px]">
            <span role="status" className="text-[var(--muted-foreground)]">
              {t("Could not load learning records.")}
            </span>
            <button
              type="button"
              className="text-[var(--primary)] underline"
              onClick={() => setRecapAttempt((value) => value + 1)}
            >
              {t("Retry")}
            </button>
          </div>
        )}

        {phase2NewLesson && (
          <div
            data-testid="session-phase2-new-learning"
            className="mx-auto mt-6 max-w-2xl rounded-[var(--dt-radius-xl)] border border-primary/35 bg-primary/10 p-5 text-left"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--primary)]">
                <BookOpen size={14} aria-hidden="true" />
                <span>{t("closedLoop.phase2UnlockedTitle")}</span>
              </span>
              <span className="text-[12.5px] font-medium text-[var(--muted-foreground)]">
                {phase2NewLesson.path_name}
              </span>
            </div>
            <p className="mt-2 text-[14px] font-semibold text-[var(--foreground)]">
              {phase2NewLesson.module_name ? (
                <>
                  <InlineMathText text={phase2NewLesson.module_name} inlineDisplayMath />
                  {" · "}
                </>
              ) : null}
              <InlineMathText text={phase2NewLesson.kp_name} inlineDisplayMath />
            </p>
            <p className="mt-1 text-[12.5px] text-[var(--muted-foreground)]">
              {t("closedLoop.phase2UnlockedSubtitle")}
            </p>
            <div className="mt-3.5">
              <Link
                data-testid="phase2-start-lesson-link"
                href={scopedUrl(phase2NewLesson.href, sessionWorkspaceId)}
                className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 py-2 text-[12.5px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
              >
                <span>{t("closedLoop.phase2StartLessonBtn")}</span>
                <ArrowRight size={13} aria-hidden="true" />
              </Link>
            </div>
          </div>
        )}

        <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
          {mistakeCount > 0 && (
            <button
              type="button"
              data-testid="recap-retry-mistakes-btn"
              onClick={retryMistakes}
              className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 py-2.5 text-[14px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>
                {t("reviewWorkbench.recap.retryMistakesBtn", { count: mistakeCount })}
              </span>
            </button>
          )}

          <Link
            href={historyHref}
            data-testid="recap-view-history-link"
            className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-4 py-2.5 text-[14px] font-medium text-[var(--foreground)] transition-colors hover:bg-muted"
          >
            <History size={14} aria-hidden="true" />
            <span>{t("reviewWorkbench.recap.viewHistoryBtn")}</span>
          </Link>

          <button
            type="button"
            onClick={onClose}
            className={`rounded-[var(--dt-radius-md)] px-5 py-2.5 text-[14px] font-medium ${
              mistakeCount > 0
                ? "border border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:bg-muted"
                : "bg-[var(--primary)] text-[var(--primary-foreground)] hover:opacity-90"
            }`}
          >
            {backLabel ?? t("Back to practice")}
          </button>
        </div>
      </div>

      {drawerEntryId !== null && (
        <QuestionAttemptDrawer
          entryId={drawerEntryId}
          workspaceId={sessionWorkspaceId}
          onClose={() => setDrawerEntryId(null)}
        />
      )}
    </>
  );
}
