"use client";

import { useEffect, useMemo, useState } from "react";
import { Clock, Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  fetchWeeklyFocusSummary,
  type FocusWeeklySummaryResponse,
} from "../transport/focus-ledger-api";

export interface WeeklyFocusSummaryCardProps {
  workspaceId?: string;
}

function getLocalTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export function WeeklyFocusSummaryCard({
  workspaceId,
}: WeeklyFocusSummaryCardProps) {
  const { t } = useTranslation();
  const [summary, setSummary] = useState<FocusWeeklySummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void Promise.resolve()
      .then(() => {
        if (!active) return null;
        setLoading(true);
        setError(null);
        return fetchWeeklyFocusSummary(
          { timezone: getLocalTimeZone() },
          workspaceId,
        );
      })
      .then((res) => {
        if (active && res) setSummary(res);
      })
      .catch((err) => {
        if (!active) return;
        setError(
          err instanceof Error
            ? err.message
            : t("focusLedger.weeklyLoadError", {
                defaultValue: "Could not load weekly focus summary.",
              }),
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [workspaceId, t]);

  const weekdayLabels = useMemo(
    () => [
      t("focusLedger.weekday.mon", { defaultValue: "Mon" }),
      t("focusLedger.weekday.tue", { defaultValue: "Tue" }),
      t("focusLedger.weekday.wed", { defaultValue: "Wed" }),
      t("focusLedger.weekday.thu", { defaultValue: "Thu" }),
      t("focusLedger.weekday.fri", { defaultValue: "Fri" }),
      t("focusLedger.weekday.sat", { defaultValue: "Sat" }),
      t("focusLedger.weekday.sun", { defaultValue: "Sun" }),
    ],
    [t],
  );

  const maxDailyMinutes = useMemo(() => {
    const vals = (summary?.daily_7d ?? []).map((d) => d.minutes);
    return Math.max(10, ...vals);
  }, [summary]);

  return (
    <section
      data-testid="weekly-focus-summary-card"
      className="space-y-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--secondary)] text-[#a84b18]">
            <Clock size={17} aria-hidden="true" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-[var(--foreground)]">
              {t("focusLedger.weeklyTitle", {
                defaultValue: "Weekly Study Focus",
              })}
            </h2>
            <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
              {summary
                ? t("focusLedger.weeklyRange", {
                    start: summary.week_start,
                    end: summary.week_end,
                    defaultValue: "{{start}} – {{end}}",
                  })
                : t("focusLedger.weeklySubtitle", {
                    defaultValue:
                      "Automatic active-study time recorded across reading, whiteboard, and drills.",
                  })}
            </p>
          </div>
        </div>

        {summary ? (
          <div className="text-right">
            <div
              data-testid="weekly-focus-total-minutes"
              className="text-lg font-semibold tabular-nums text-[var(--foreground)]"
            >
              {t("focusLedger.minutesValue", {
                minutes: Math.round(summary.total_minutes),
                defaultValue: "{{minutes}} min",
              })}
            </div>
            <div className="text-xs tabular-nums text-[var(--muted-foreground)]">
              {summary.delta_pct !== null
                ? t("focusLedger.deltaVsLastWeek", {
                    delta: `${summary.delta_pct >= 0 ? "+" : ""}${summary.delta_pct.toFixed(1)}%`,
                    days: summary.active_days,
                    defaultValue: "{{delta}} vs last week · {{days}}/7 active days",
                  })
                : t("focusLedger.activeDaysSummary", {
                    days: summary.active_days,
                    defaultValue: "{{days}}/7 active days this week",
                  })}
            </div>
          </div>
        ) : null}
      </div>

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-8 text-xs text-[var(--muted-foreground)]">
          <Loader2 size={14} className="animate-spin" aria-hidden="true" />
          <span>
            {t("focusLedger.loading", { defaultValue: "Loading focus ledger…" })}
          </span>
        </div>
      ) : error ? (
        <div
          role="alert"
          className="rounded-lg border border-[var(--destructive)] bg-[var(--background)] px-3 py-2 text-xs text-[var(--danger-text)]"
        >
          {error}
        </div>
      ) : !summary || summary.total_minutes <= 0 ? (
        <p
          data-testid="weekly-focus-empty"
          className="rounded-xl border border-[var(--border)] bg-[var(--background)] px-4 py-4 text-xs text-[var(--muted-foreground)]"
        >
          {t("focusLedger.weeklyEmpty", {
            defaultValue:
              "No active focus time logged this week yet. Open any reading, whiteboard, or calculation drill to begin.",
          })}
        </p>
      ) : (
        <div className="space-y-4 border-t border-[var(--border)] pt-4">
          {/* 7-day handwritten CSS bar chart */}
          <div
            data-testid="weekly-focus-daily-bars"
            className="grid grid-cols-7 items-end gap-2"
          >
            {summary.daily_7d.map((day) => {
              const pct =
                day.minutes > 0
                  ? Math.max(8, Math.round((day.minutes / maxDailyMinutes) * 100))
                  : 4;
              const lbl = weekdayLabels[day.weekday_index] ?? day.date.slice(5);
              return (
                <div key={day.date} className="flex flex-col items-center gap-1.5">
                  <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
                    {Math.round(day.minutes)}
                  </span>
                  <div className="flex h-16 w-full items-end justify-center rounded-md bg-[var(--background)] p-1">
                    <div
                      className="w-full rounded-sm transition-[height] duration-150"
                      style={{
                        height: `${pct}%`,
                        backgroundColor:
                          day.minutes > 0 ? "#a84b18" : "var(--border)",
                      }}
                    />
                  </div>
                  <span className="text-[12px] font-medium text-[#6e665d]">
                    {lbl}
                  </span>
                </div>
              );
            })}
          </div>

          {/* Subject share breakdown */}
          {summary.subjects.length > 0 ? (
            <div className="space-y-2">
              <p className="text-xs font-semibold text-[var(--foreground)]">
                {t("focusLedger.subjectsHeading", {
                  defaultValue: "Time by subject",
                })}
              </p>
              <div className="space-y-1.5">
                {summary.subjects.map((subj) => (
                  <div
                    key={subj.subject_id || subj.label_zh}
                    className="space-y-1"
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-[var(--foreground)]">
                        {subj.label_zh}
                      </span>
                      <span className="tabular-nums text-[var(--muted-foreground)]">
                        {t("focusLedger.subjectMinutesShare", {
                          minutes: Math.round(subj.minutes),
                          pct: subj.share_pct.toFixed(0),
                          defaultValue: "{{minutes}} min ({{pct}}%)",
                        })}
                      </span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--background)]">
                      <div
                        className="h-full rounded-full"
                        style={{
                          width: `${Math.max(3, Math.min(100, subj.share_pct))}%`,
                          backgroundColor: "#1e6f43",
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      )}
    </section>
  );
}

export default WeeklyFocusSummaryCard;
