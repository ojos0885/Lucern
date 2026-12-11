"use client";

import Link from "next/link";
import { useState } from "react";
import {
  ArrowRight,
  BookMarked,
  CheckCircle2,
  Circle,
  ListChecks,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { LEARNING_HUB } from "@/lib/learning-routes";
import { scopedUrl } from "@/lib/workspace-scope";
import { updateTaskCard } from "@/lib/task-board-api";
import type { TaskCard } from "@/lib/task-board-api";
import { recordLearningXpEvent } from "@/lib/practice-api";
import { getStudyStyleMode } from "@/lib/study-style";
import { playSubtleFoley } from "@/lib/feedback-sound";

export interface CockpitPlanCardProps {
  cards: TaskCard[];
  chatSurfaceAllowed: boolean;
  isModuleAvailable: (modulePath: string) => boolean;
}

export function CockpitPlanCard({
  cards,
  chatSurfaceAllowed,
  isModuleAvailable,
}: CockpitPlanCardProps) {
  const { t } = useTranslation();
  const [planTab, setPlanTab] = useState<"tasks" | "exams">("tasks");
  const [updatingId, setUpdatingId] = useState<string | null>(null);

  const activeCards = cards.filter((card) => !card.archived);
  const doneCards = activeCards.filter((card) => card.status === "done");
  const sortedCards = [...activeCards]
    .sort((a, b) => {
      const rank = { doing: 0, todo: 1, done: 2 } as const;
      return rank[a.status] - rank[b.status];
    })
    .slice(0, 4);

  const examLinks = [
    {
      href: `${LEARNING_HUB}/practice`,
      module: `${LEARNING_HUB}/practice`,
      labelKey: "Practice",
      icon: ListChecks,
      allowed: chatSurfaceAllowed,
    },
    {
      href: `${LEARNING_HUB}/outcomes`,
      module: `${LEARNING_HUB}/outcomes`,
      labelKey: "outputs.title",
      icon: Sparkles,
      allowed: true,
    },
  ].filter((entry) => entry.allowed && isModuleAvailable(entry.module));

  const toggleCard = async (
    cardId: string,
    currentStatus: "todo" | "doing" | "done",
    cardTitle?: string,
  ) => {
    setUpdatingId(cardId);
    const nextStatus = currentStatus === "done" ? "todo" : "done";
    try {
      await updateTaskCard(cardId, { status: nextStatus });
      if (nextStatus === "done") {
        playSubtleFoley("task_check");
      }
      if (
        nextStatus === "done" &&
        getStudyStyleMode() !== "pure" &&
        typeof recordLearningXpEvent === "function"
      ) {
        const now = new Date();
        const localDate = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
        void Promise.resolve(
          recordLearningXpEvent({
            request_id: `task-done:${cardId}:${localDate}`,
            kind: "task_done",
            label: cardTitle || "Task completed",
            domain: "rhythm",
          }),
        ).catch(() => {});
      }
    } finally {
      setUpdatingId((current) => (current === cardId ? null : current));
    }
  };

  return (
    <article className="flex min-w-0 flex-col justify-between rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[11.5px] font-medium text-[var(--muted-foreground)]">
            {t("studio.cockpit.planTitle")}
          </span>
          <div
            role="group"
            aria-label={t("studio.cockpit.planTitle")}
            className="inline-flex rounded-lg border border-[var(--border)] p-0.5 text-[11px]"
          >
            <button
              type="button"
              aria-pressed={planTab === "tasks"}
              onClick={() => setPlanTab("tasks")}
              className={`rounded-md px-2 py-0.5 transition-colors ${
                planTab === "tasks"
                  ? "bg-[var(--muted)] font-medium text-[var(--foreground)]"
                  : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              {t("studio.cockpit.tabTasks")}
            </button>
            <button
              type="button"
              aria-pressed={planTab === "exams"}
              onClick={() => setPlanTab("exams")}
              className={`rounded-md px-2 py-0.5 transition-colors ${
                planTab === "exams"
                  ? "bg-[var(--muted)] font-medium text-[var(--foreground)]"
                  : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              {t("studio.cockpit.tabExams")}
            </button>
          </div>
        </div>

        {planTab === "tasks" ? (
          <div className="mt-3 space-y-1.5">
            {sortedCards.length > 0 ? (
              <>
                <p className="text-[11px] text-[var(--muted-foreground)] tabular-nums">
                  {t("studio.cockpit.tasksDoneCount", {
                    done: doneCards.length,
                    total: activeCards.length,
                  })}
                </p>
                <ul className="space-y-1">
                  {sortedCards.map((card) => {
                    const done = card.status === "done";
                    return (
                      <li key={card.id} className="flex items-center gap-2 text-xs">
                        <button
                          type="button"
                          aria-label={t("studio.cockpit.toggleTaskDone")}
                          aria-pressed={done}
                          disabled={updatingId === card.id}
                          onClick={() => void toggleCard(card.id, card.status, card.title)}
                          className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-50"
                        >
                          {done ? (
                            <CheckCircle2 size={14} className="text-[var(--primary)]" />
                          ) : (
                            <Circle size={14} />
                          )}
                        </button>
                        <span
                          className={`min-w-0 flex-1 truncate ${
                            done
                              ? "text-[var(--muted-foreground)] line-through"
                              : "text-[var(--foreground)]"
                          }`}
                        >
                          {card.title}
                        </span>
                        {card.due_date && (
                          <span className="shrink-0 text-[10.5px] tabular-nums text-[var(--muted-foreground)]">
                            {card.due_date.slice(5)}
                          </span>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </>
            ) : (
              <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
                {t("studio.cockpit.noWeeklyTasks")}
              </p>
            )}
          </div>
        ) : (
          <div className="mt-3 grid grid-cols-1 gap-1.5">
            {examLinks.map((entry) => (
              <Link
                key={entry.href}
                href={scopedUrl(entry.href)}
                prefetch={false}
                className="flex min-h-8 items-center gap-2 rounded-lg px-2 py-1 text-xs text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
              >
                <entry.icon size={14} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
                <span className="min-w-0 flex-1 truncate">{t(entry.labelKey)}</span>
                <ArrowRight size={12} aria-hidden="true" className="shrink-0 opacity-50" />
              </Link>
            ))}
          </div>
        )}
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-3 text-xs">
        <Link
          href={scopedUrl(`${LEARNING_HUB}/practice`)}
          prefetch={false}
          className="inline-flex items-center gap-1 text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
        >
          <ListChecks size={13} aria-hidden="true" />
          <span>{t("Practice")}</span>
        </Link>
        <Link
          href={scopedUrl("/notebooks")}
          prefetch={false}
          className="inline-flex items-center gap-1 text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
        >
          <BookMarked size={13} aria-hidden="true" />
          <span>{t("Notebooks")}</span>
        </Link>
      </div>
    </article>
  );
}
