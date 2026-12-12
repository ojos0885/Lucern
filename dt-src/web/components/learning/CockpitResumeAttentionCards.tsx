"use client";

import Link from "next/link";
import { useId } from "react";
import { ArrowRight, BookOpen, PlayCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import { ProgressRing } from "@/components/space/learning/ProgressRing";
import { formatRelativeTime } from "@/lib/relative-time";
import { useAnimatedNumber } from "@/lib/use-animated-number";
import { LEARNING_HUB } from "@/lib/learning-routes";
import { scopedUrl } from "@/lib/workspace-scope";
import type { UnifiedTodayQueue } from "@/lib/practice-api";
import { learningTodos } from "@/lib/learning-dashboard";
import { LearningSupportPanel } from "./LearningSupportPanel";
import { ChapterResumeCard } from "./ChapterResumeCard";
import { TodayReviewCard } from "./TodayReviewCard";

export interface CockpitResumeInfo {
  title: string;
  href: string;
  subtitle: string;
  updatedAt: number;
  progress?: number;
}

export interface CockpitResumeAttentionCardsProps {
  continueLoading: boolean;
  resumeCard: CockpitResumeInfo | null;
  todos: ReturnType<typeof learningTodos>;
  attentionCount: number;
  estimatedMinutes: number;
  dueMistakesCount: number;
  unifiedQueue?: UnifiedTodayQueue | null;
  masteryRatio: number;
  historyCount: number;
  materialCount: number;
  resumeFailed: boolean;
  attentionStatus: "loading" | "ready" | "error";
  primaryElsewhere: boolean;
  sourcesIncomplete: boolean;
  onRetry: () => void;
}

export function CockpitResumeAttentionCards({
  continueLoading,
  resumeCard,
  todos,
  attentionCount,
  estimatedMinutes,
  dueMistakesCount,
  unifiedQueue,
  masteryRatio,
  historyCount,
  materialCount,
  resumeFailed,
  attentionStatus,
  primaryElsewhere,
  sourcesIncomplete,
  onRetry,
}: CockpitResumeAttentionCardsProps) {
  const { t, i18n } = useTranslation();
  const resumeTitleId = useId();
  const reviewFirst = !primaryElsewhere && !resumeCard && (unifiedQueue?.total_due ?? 0) > 0;
  const primary = !primaryElsewhere && !reviewFirst && !continueLoading && !resumeFailed;
  const actionClass = `inline-flex min-h-9 pointer-coarse:min-h-11 items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium ${
    primary ? "bg-primary text-primary-foreground hover:opacity-90" : "border border-border hover:bg-muted"
  }`;
  const animatedDue = useAnimatedNumber(attentionCount);
  const animatedMinutes = useAnimatedNumber(estimatedMinutes);

  return (
    <>
      {/* Card 1: Continue Reading / Learning */}
      <article className="flex min-w-0 flex-col justify-between rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5">
        <div className="min-w-0">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--muted-foreground)]">
              <PlayCircle size={14} aria-hidden="true" className="text-[var(--primary)]" />
              {t("studio.cockpit.continueTitle")}
            </span>
            {resumeCard?.progress !== undefined && (
              <ProgressRing value={resumeCard.progress} size={30} stroke={1.75} />
            )}
          </div>
          {continueLoading ? (
            <p role="status" className="mt-3 min-h-[44px] text-xs text-[var(--muted-foreground)]">
              {t("Loading your last learning task…")}
            </p>
          ) : resumeFailed && !resumeCard ? (
            <p role="alert" className="mt-3 text-sm">{t("learning.resumeUnavailable")}</p>
          ) : resumeCard ? (
            <div className="mt-3 min-h-[44px] min-w-0">
              <p
                id={resumeTitleId}
                className="truncate text-[15px] font-semibold leading-snug text-[var(--foreground)]"
              >
                {resumeCard.title}
              </p>
              <p className="mt-1 flex flex-wrap items-center gap-1.5 text-xs tabular-nums text-[var(--muted-foreground)]">
                <span>{resumeCard.subtitle}</span>
                {resumeCard.updatedAt > 0 && Number.isFinite(resumeCard.updatedAt) && (
                  <>
                    <span aria-hidden="true">·</span>
                    <span>{formatRelativeTime(resumeCard.updatedAt, i18n.language)}</span>
                  </>
                )}
              </p>
            </div>
          ) : (
            <p className="mt-3 text-xs leading-relaxed text-[var(--muted-foreground)]">
              {t("studio.cockpit.continueEmpty")}
            </p>
          )}
        </div>

        <div className="mt-4 space-y-2 border-t border-border/60 pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            {resumeCard ? (
              <Link
                href={resumeCard.href}
                prefetch={false}
                aria-describedby={resumeTitleId}
                className={actionClass}
              >
                <span>{t("studio.cockpit.resumeAction")}</span>
                <ArrowRight size={13} aria-hidden="true" />
              </Link>
            ) : (
              <Link
                href={scopedUrl(`${LEARNING_HUB}/reading/materials`)}
                prefetch={false}
                className={actionClass}
              >
                <BookOpen size={13} aria-hidden="true" />
                <span>{t("studio.cockpit.openMaterials")}</span>
              </Link>
            )}
          </div>
          {resumeFailed && <button type="button" onClick={onRetry} className="min-h-11 text-sm text-primary">
            {t("learning.retryHistory")}
          </button>}
          <LearningSupportPanel title={t("studio.cockpit.chapterRecords")}>
            <ChapterResumeCard />
          </LearningSupportPanel>
        </div>
      </article>

      {/* Only confirmed counts may imply completion. */}
      <article className="flex min-w-0 flex-col justify-between rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5">
        <div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[var(--muted-foreground)]">
              {t("studio.cockpit.attentionTitle")}
            </span>
            {estimatedMinutes > 0 && (
              <span className="text-xs text-[var(--muted-foreground)] tabular-nums">
                <span aria-hidden="true">
                  {t("studio.cockpit.estMinutes", { mins: animatedMinutes })}
                </span>
                <span className="sr-only">
                  {t("studio.cockpit.estMinutes", { mins: estimatedMinutes })}
                </span>
              </span>
            )}
          </div>

          <div className="mt-3 flex flex-wrap items-center justify-between gap-4">
            <div className="min-w-0">
              <p className="text-lg font-semibold leading-tight tracking-[-0.02em] text-[var(--foreground)] tabular-nums">
                {attentionCount > 0 ? (
                  <>
                    <span aria-hidden="true">
                      {t("studio.cockpit.dueCount", { count: animatedDue })}
                    </span>
                    <span className="sr-only">
                      {t("studio.cockpit.dueCount", { count: attentionCount })}
                    </span>
                  </>
                ) : (
                  attentionStatus === "ready" ? t("studio.cockpit.allCaughtUp")
                    : attentionStatus === "loading" ? t("Loading...") : t("learning.queueUnavailable")
                )}
              </p>
              <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                {todos.reviews.length > 0
                  ? todos.reviews
                      .slice(0, 2)
                      .map((topic) => topic.name || topic.metadata.goal)
                      .join(" · ")
                  : dueMistakesCount > 0
                    ? t("closedLoop.cockpitAttentionBlindspots", { count: dueMistakesCount })
                    : attentionStatus === "ready" && attentionCount === 0 ? t("Nothing due today") : null}
              </p>
              {attentionStatus === "error" && !sourcesIncomplete && <p role="alert" className="text-sm">
                {attentionCount > 0 && t("learning.queueUnavailable")}{" "}
                <button type="button" className="min-h-11 font-medium text-primary" onClick={onRetry}>{t("Retry")}</button>
              </p>}
              {unifiedQueue && unifiedQueue.total_due > 0 && (
                <div
                  data-testid="cockpit-unified-today-queue"
                  className="mt-2 flex flex-wrap items-center gap-1.5"
                >
                  <Link
                    href={scopedUrl(`${LEARNING_HUB}/practice`)}
                    prefetch={false}
                    className={`inline-flex min-h-9 pointer-coarse:min-h-11 items-center gap-1 rounded-md px-3 py-1 text-sm font-medium ${
                      reviewFirst ? "bg-primary text-primary-foreground" : "border border-border hover:bg-muted"
                    }`}
                  >
                    <span>{t("Start review")}</span>
                    <ArrowRight size={11} aria-hidden="true" />
                  </Link>
                  {unifiedQueue.breakdown && (
                    <span className="text-xs text-[var(--muted-foreground)] tabular-nums">
                      {[
                        unifiedQueue.breakdown.practice > 0
                          ? `${t("Practice")} ${unifiedQueue.breakdown.practice}`
                          : null,
                        unifiedQueue.breakdown.mastery > 0
                          ? `${t("Mastery")} ${unifiedQueue.breakdown.mastery}`
                          : null,
                        unifiedQueue.breakdown.sprint > 0
                          ? `${t("Sprint")} ${unifiedQueue.breakdown.sprint}`
                          : null,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  )}
                </div>
              )}
            </div>

            <div className="flex shrink-0 items-center gap-3">
              <div className="flex flex-col items-center gap-1">
                <ProgressRing value={masteryRatio} size={42} stroke={2} />
                <span className="text-xs text-[var(--muted-foreground)]">
                  {t("studio.cockpit.readinessGauge")}
                </span>
              </div>
              <dl className="space-y-1 text-xs text-muted-foreground tabular-nums">
                <div className="flex justify-between gap-2">
                  <dt>{t("Learning history")}</dt><dd className="text-foreground">{historyCount}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt>{t("Textbooks and materials")}</dt><dd className="text-foreground">{materialCount}</dd>
                </div>
              </dl>
            </div>
          </div>
        </div>

        <div className="mt-4 border-t border-border/60 pt-2">
          <LearningSupportPanel title={t("studio.cockpit.openReviewQueue")}>
            <TodayReviewCard />
          </LearningSupportPanel>
        </div>
      </article>
    </>
  );
}
