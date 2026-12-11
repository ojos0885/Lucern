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
  engagementRatio: number;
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
  engagementRatio,
}: CockpitResumeAttentionCardsProps) {
  const { t, i18n } = useTranslation();
  const resumeTitleId = useId();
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
                className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-primary/35 bg-primary/[0.06] px-3 py-1.5 text-xs font-semibold text-[var(--primary)] transition-colors hover:bg-primary/12"
              >
                <span>{t("studio.cockpit.resumeAction")}</span>
                <ArrowRight size={13} aria-hidden="true" />
              </Link>
            ) : (
              <Link
                href={scopedUrl(`${LEARNING_HUB}/reading/materials`)}
                prefetch={false}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
              >
                <BookOpen size={13} aria-hidden="true" />
                <span>{t("studio.cockpit.openMaterials")}</span>
              </Link>
            )}
            <Link
              href={scopedUrl(`${LEARNING_HUB}/new`)}
              prefetch={false}
              className="text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
            >
              {t("navigation.createLearning")}
            </Link>
          </div>
          <LearningSupportPanel title={t("studio.cockpit.chapterRecords")}>
            <ChapterResumeCard />
          </LearningSupportPanel>
        </div>
      </article>

      {/* Card 2: Orbit-inspired Calm Attention Queue + Dual SVG Rings */}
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

          <div className="mt-3 flex items-center justify-between gap-4">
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
                  t("studio.cockpit.allCaughtUp")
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
                    : t("Nothing due today")}
              </p>
              {unifiedQueue && unifiedQueue.total_due > 0 && (
                <div
                  data-testid="cockpit-unified-today-queue"
                  className="mt-2 flex flex-wrap items-center gap-1.5"
                >
                  <Link
                    href={scopedUrl(`${LEARNING_HUB}/practice`)}
                    prefetch={false}
                    className="inline-flex items-center gap-1 rounded-md border border-primary/35 bg-primary/[0.06] px-2.5 py-1 text-xs font-semibold text-[var(--primary)] transition-colors hover:bg-primary/12"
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
              <div className="flex flex-col items-center gap-1">
                <ProgressRing value={engagementRatio} size={42} stroke={2} />
                <span className="text-xs text-[var(--muted-foreground)]">
                  {t("studio.cockpit.coverageGauge")}
                </span>
              </div>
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
