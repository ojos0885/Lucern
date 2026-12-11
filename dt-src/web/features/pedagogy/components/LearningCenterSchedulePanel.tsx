"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  CalendarDays,
  Check,
  Clock,
  Flame,
  HeartHandshake,
  Loader2,
  Pencil,
  Play,
  RefreshCw,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { injectExamRoiIntoPacing } from "@/features/director/transport/director-api";
import {
  fetchWeeklyPacingPlanV2,
  recomputeTopicPacingPlan,
  toggleDailyTaskCheckin,
  updateWeeklyPacingPreferencesV2,
  type DailyPlanSlotV2,
  type DailyTaskItem,
  type WeekdaySlot,
  type WeeklyPacingPlanV2Response,
} from "@/features/pedagogy/transport/knowledge-map-api";
import type { PacingPreferencesUpdateRequest, StudyGoal } from "@/lib/learning-api";
import { scopedUrl } from "@/lib/workspace-scope";
import { InlineMathText } from "@/shared/ui/InlineMathText";

const GuidedDailyDirectorCard = dynamic(
  () =>
    import("@/features/director/components/GuidedDailyDirectorCard").then(
      (module) => module.GuidedDailyDirectorCard,
    ),
  { ssr: false },
);

export interface LearningCenterSchedulePanelProps {
  pathId: string;
  initialPlan: WeeklyPacingPlanV2Response;
  workspaceId?: string;
  onPlanChange?: (next: WeeklyPacingPlanV2Response) => void;
}

const WEEKDAY_COLUMNS: ReadonlyArray<{
  slot: WeekdaySlot;
  key: string;
  def: string;
}> = [
  { slot: "mon", key: "Mon", def: "周一" },
  { slot: "tue", key: "Tue", def: "周二" },
  { slot: "wed", key: "Wed", def: "周三" },
  { slot: "thu", key: "Thu", def: "周四" },
  { slot: "fri", key: "Fri", def: "周五" },
  { slot: "weekend", key: "Wknd", def: "周末" },
];

const STUDY_GOAL_OPTIONS: ReadonlyArray<{
  id: StudyGoal;
  key: string;
  def: string;
}> = [
  {
    id: "self_study",
    key: "pedagogy.schedule.goal.steadyDaily",
    def: "日常稳步",
  },
  {
    id: "exam_sprint",
    key: "phase1_ui.pacing.goal.exam_sprint",
    def: "考前冲刺",
  },
];

function computeGanttStageGeometry(
  stages: NonNullable<WeeklyPacingPlanV2Response["gantt_stages"]>,
): Array<{ leftPct: number; widthPct: number }> {
  if (!stages.length) return [];
  const starts = stages.map((s) => Date.parse(s.start_date));
  const ends = stages.map((s) => Date.parse(s.end_date));
  const validStarts = starts.filter((v) => Number.isFinite(v));
  const validEnds = ends.filter((v) => Number.isFinite(v));
  const minT = validStarts.length ? Math.min(...validStarts) : NaN;
  const maxT = validEnds.length ? Math.max(...validEnds) : NaN;

  if (!Number.isFinite(minT) || !Number.isFinite(maxT) || maxT <= minT) {
    const step = 100 / stages.length;
    return stages.map((_, idx) => ({
      leftPct: idx * step,
      widthPct: step,
    }));
  }

  const span = maxT - minT;
  return stages.map((_, idx) => {
    const s = Number.isFinite(starts[idx]) ? starts[idx] : minT;
    const e = Number.isFinite(ends[idx]) ? ends[idx] : maxT;
    const rawLeft = ((s - minT) / span) * 100;
    const rawRight = ((e - minT) / span) * 100;
    const leftPct = Math.max(0, Math.min(92, rawLeft));
    const widthPct = Math.max(8, Math.min(100 - leftPct, rawRight - leftPct));
    return { leftPct, widthPct };
  });
}

function computeTodayLinePct(
  todayIso: string | undefined,
  stages: NonNullable<WeeklyPacingPlanV2Response["gantt_stages"]>,
): number {
  if (!stages.length) return 42;
  const starts = stages
    .map((s) => Date.parse(s.start_date))
    .filter((t) => Number.isFinite(t));
  const ends = stages
    .map((s) => Date.parse(s.end_date))
    .filter((t) => Number.isFinite(t));
  if (!starts.length || !ends.length) return 42;
  const minT = Math.min(...starts);
  const maxT = Math.max(...ends);
  const todayT = todayIso ? Date.parse(todayIso) : Date.now();
  if (!Number.isFinite(todayT) || maxT <= minT) return 42;
  return Math.max(4, Math.min(96, ((todayT - minT) / (maxT - minT)) * 100));
}

function actionLabelKey(action: DailyTaskItem["recommended_action"]): {
  key: string;
  def: string;
} {
  switch (action) {
    case "learn_whiteboard":
      return { key: "Lesson", def: "听白板课" };
    case "zen_practice":
      return { key: "Practice drill", def: "全屏闯关" };
    case "review_notes":
    default:
      return { key: "Review notes", def: "查看笔记" };
  }
}

export function LearningCenterSchedulePanel({
  pathId,
  initialPlan,
  workspaceId,
  onPlanChange,
}: LearningCenterSchedulePanelProps) {
  const { t, i18n } = useTranslation();
  const zh = !String(i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("en");

  const [plan, setPlan] = useState<WeeklyPacingPlanV2Response>(initialPlan);
  const [roadmapMode, setRoadmapMode] = useState<"gantt" | "milestones">(
    "gantt",
  );
  const [tuningOpen, setTuningOpen] = useState(false);
  const [expandedCols, setExpandedCols] = useState<Record<string, boolean>>({});
  const [recomputing, setRecomputing] = useState(false);
  const [injectingRoi, setInjectingRoi] = useState(false);
  const [savingPrefs, setSavingPrefs] = useState(false);
  const [draftBudget, setDraftBudget] = useState<number | null>(null);
  const draftBudgetRef = useRef<number | null>(null);
  const budgetTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastCommittedBudgetRef = useRef<number | null>(null);
  const queuedBudgetRef = useRef<number | null>(null);
  const savingPrefsRef = useRef(false);
  const [togglingTaskIds, setTogglingTaskIds] = useState<
    Record<string, boolean>
  >({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setPlan(initialPlan);
    setDraftBudget(null);
    draftBudgetRef.current = null;
    lastCommittedBudgetRef.current = null;
  }, [initialPlan]);

  useEffect(() => {
    return () => {
      if (budgetTimerRef.current !== null) {
        clearTimeout(budgetTimerRef.current);
        budgetTimerRef.current = null;
      }
    };
  }, []);

  const ganttStages = useMemo(() => {
    if (plan.gantt_stages && plan.gantt_stages.length > 0) {
      return plan.gantt_stages;
    }
    return [
      {
        stage_id: "stage_1",
        label_zh: t("Foundations & Prerequisites", {
          defaultValue: "基础筑基",
        }),
        start_date: plan.week_start,
        end_date: plan.week_start,
        progress_pct: 60,
        status: "active" as const,
      },
      {
        stage_id: "stage_2",
        label_zh: t("Core Practice & Consolidation", {
          defaultValue: "专题强化",
        }),
        start_date: plan.week_start,
        end_date: plan.week_start,
        progress_pct: 20,
        status: "upcoming" as const,
      },
    ];
  }, [plan.gantt_stages, plan.week_start, t]);

  const milestones = useMemo(() => {
    if (plan.five_phase_milestones && plan.five_phase_milestones.length > 0) {
      return plan.five_phase_milestones;
    }
    return [
      {
        phase_index: 1 as const,
        label_zh: t("Foundations", { defaultValue: "摸底定位" }),
        status: "done" as const,
      },
      {
        phase_index: 2 as const,
        label_zh: t("Guided Lessons", { defaultValue: "核心筑基" }),
        status: "current" as const,
      },
      {
        phase_index: 3 as const,
        label_zh: t("Active Practice", { defaultValue: "专题突破" }),
        status: "pending" as const,
      },
      {
        phase_index: 4 as const,
        label_zh: t("Cross-chapter synthesis", { defaultValue: "考前急救" }),
        status: "pending" as const,
      },
      {
        phase_index: 5 as const,
        label_zh: t("Final Readiness", { defaultValue: "整卷复盘" }),
        status: "pending" as const,
      },
    ];
  }, [plan.five_phase_milestones, t]);

  const slotsByWeekday = useMemo(() => {
    const map = new Map<WeekdaySlot, DailyPlanSlotV2[]>();
    for (const col of WEEKDAY_COLUMNS) map.set(col.slot, []);
    plan.days.forEach((day, idx) => {
      const fallbackSlot: WeekdaySlot =
        idx < 5 ? WEEKDAY_COLUMNS[idx].slot : "weekend";
      const slot = day.weekday_slot || fallbackSlot;
      const arr = map.get(slot) ?? [];
      arr.push(day);
      map.set(slot, arr);
    });
    return map;
  }, [plan.days]);

  const todaySlot = useMemo(
    () => plan.days.find((d) => d.is_today) ?? plan.days[0] ?? null,
    [plan.days],
  );

  const todayTasks: DailyTaskItem[] = useMemo(() => {
    if (todaySlot?.tasks && todaySlot.tasks.length > 0) {
      return todaySlot.tasks;
    }
    return [];
  }, [todaySlot]);

  const kpi = useMemo(() => {
    if (plan.kpi_summary) return plan.kpi_summary;
    const total = todayTasks.length;
    const done = todayTasks.filter((item) => item.completed).length;
    const remainingMin = todayTasks
      .filter((item) => !item.completed)
      .reduce((acc, item) => acc + item.est_minutes, 0);
    return {
      plan_progress_pct: 0,
      exam_countdown_days: null,
      weekly_days: plan.study_days_per_week,
      weekly_minutes: plan.weekly_minutes_budget,
      today_done_count: done,
      today_total_count: total,
      today_remaining_minutes: remainingMin,
      fire_saved_reviews_7d: 0,
    };
  }, [
    plan.kpi_summary,
    plan.study_days_per_week,
    plan.weekly_minutes_budget,
    todayTasks,
  ]);

  const todayLinePct = useMemo(
    () => computeTodayLinePct(plan.today_iso, ganttStages),
    [ganttStages, plan.today_iso],
  );

  const ganttGeometry = useMemo(
    () => computeGanttStageGeometry(ganttStages),
    [ganttStages],
  );

  const handleToggleTask = async (task: DailyTaskItem) => {
    if (togglingTaskIds[task.task_id]) return;
    const nextCompleted = !task.completed;
    setTogglingTaskIds((prev) => ({ ...prev, [task.task_id]: true }));
    setError(null);

    // Optimistic update (zero FSRS mutation)
    const previous = plan;
    const applyToggle = (
      source: WeeklyPacingPlanV2Response,
      value: boolean,
    ): WeeklyPacingPlanV2Response => {
      const nextDays = source.days.map((d) => ({
        ...d,
        tasks: (d.tasks || []).map((tItem) =>
          tItem.task_id === task.task_id
            ? { ...tItem, completed: value }
            : tItem,
        ),
      }));
      const nextToday = nextDays.find((d) => d.is_today) ?? nextDays[0];
      const nextTasks = nextToday?.tasks ?? [];
      const doneCount = nextTasks.filter((i) => i.completed).length;
      const remMin = nextTasks
        .filter((i) => !i.completed)
        .reduce((acc, i) => acc + i.est_minutes, 0);
      return {
        ...source,
        days: nextDays,
        kpi_summary: source.kpi_summary
          ? {
              ...source.kpi_summary,
              today_done_count: doneCount,
              today_total_count: nextTasks.length,
              today_remaining_minutes: remMin,
            }
          : undefined,
      };
    };

    const optimistic = applyToggle(plan, nextCompleted);
    setPlan(optimistic);
    try {
      const res = await toggleDailyTaskCheckin(
        pathId,
        task.task_id,
        nextCompleted,
        workspaceId,
      );
      const synced = applyToggle(optimistic, res.completed);
      setPlan(synced);
      onPlanChange?.(synced);
    } catch (err) {
      setPlan(previous);
      setError(
        err instanceof Error
          ? err.message
          : t("Action failed", { defaultValue: "操作失败，请重试" }),
      );
    } finally {
      setTogglingTaskIds((prev) => ({ ...prev, [task.task_id]: false }));
    }
  };

  const handleRecompute = async () => {
    if (recomputing) return;
    setRecomputing(true);
    setError(null);
    try {
      const next = await recomputeTopicPacingPlan(
        pathId,
        { days_inactive_override: 2 },
        workspaceId,
      );
      setPlan(next);
      onPlanChange?.(next);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("Action failed", { defaultValue: "重算失败，请重试" }),
      );
    } finally {
      setRecomputing(false);
    }
  };

  const handleRefreshPlan = async () => {
    try {
      const next = await fetchWeeklyPacingPlanV2(pathId, workspaceId);
      setPlan(next);
      onPlanChange?.(next);
    } catch {
      /* ignore background refresh failure */
    }
  };

  const handleInjectExamRoi = async () => {
    if (injectingRoi) return;
    setInjectingRoi(true);
    setError(null);
    try {
      const next = await injectExamRoiIntoPacing(
        pathId,
        { target_exam_date: plan.target_exam_date ?? null },
        workspaceId,
      );
      setPlan(next);
      onPlanChange?.(next);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("Action failed", { defaultValue: "重排失败，请重试" }),
      );
    } finally {
      setInjectingRoi(false);
    }
  };

  const clearBudgetTimer = () => {
    if (budgetTimerRef.current !== null) {
      clearTimeout(budgetTimerRef.current);
      budgetTimerRef.current = null;
    }
  };

  const handleSavePrefs = async (patch: PacingPreferencesUpdateRequest) => {
    if (savingPrefsRef.current) {
      if (typeof patch.weekly_minutes_budget === "number") {
        queuedBudgetRef.current = patch.weekly_minutes_budget;
      }
      return;
    }
    savingPrefsRef.current = true;
    setSavingPrefs(true);
    setError(null);
    try {
      const next = await updateWeeklyPacingPreferencesV2(
        pathId,
        patch,
        workspaceId,
      );
      setPlan(next);
      if (
        typeof patch.weekly_minutes_budget === "number" &&
        draftBudgetRef.current === patch.weekly_minutes_budget
      ) {
        draftBudgetRef.current = null;
        setDraftBudget(null);
      }
      onPlanChange?.(next);
    } catch (err) {
      if (
        typeof patch.weekly_minutes_budget === "number" &&
        draftBudgetRef.current === patch.weekly_minutes_budget
      ) {
        draftBudgetRef.current = null;
        lastCommittedBudgetRef.current = null;
        setDraftBudget(null);
      }
      setError(
        err instanceof Error
          ? err.message
          : t("Action failed", { defaultValue: "保存设置失败" }),
      );
    } finally {
      savingPrefsRef.current = false;
      setSavingPrefs(false);
      const queuedBudget = queuedBudgetRef.current;
      if (queuedBudget !== null) {
        queuedBudgetRef.current = null;
        void handleSavePrefs({ weekly_minutes_budget: queuedBudget });
      }
    }
  };

  const commitDraftBudget = (rawVal: number) => {
    const clamped = Math.min(600, Math.max(60, rawVal));
    if (lastCommittedBudgetRef.current === clamped) return;
    if (clamped === plan.weekly_minutes_budget && !savingPrefsRef.current) {
      draftBudgetRef.current = null;
      setDraftBudget(null);
      return;
    }
    lastCommittedBudgetRef.current = clamped;
    void handleSavePrefs({ weekly_minutes_budget: clamped });
  };

  const displayedBudget = Math.min(
    600,
    Math.max(60, draftBudget ?? plan.weekly_minutes_budget),
  );
  const budgetPct = Math.round(((displayedBudget - 60) / (600 - 60)) * 100);
  const activeGoalMode: "self_study" | "exam_sprint" =
    plan.study_goal === "exam_sprint" ? "exam_sprint" : "self_study";

  return (
    <section
      data-testid="learning-center-schedule-panel"
      aria-label={t("Learning center planning panel", {
        defaultValue: "学习中心四合一排期面板",
      })}
      className="flex flex-col gap-5 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5"
    >
      <GuidedDailyDirectorCard
        pathId={pathId}
        subjectId={plan.subject_id}
        workspaceId={workspaceId}
        onPlanUpdated={() => {
          void handleRefreshPlan();
        }}
      />

      {/* 1. Top 4-Metric Warm-Paper KPI Strip */}
      <div
        data-testid="schedule-kpi-strip"
        className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
      >
        <div className="flex flex-col justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5">
          <div className="flex items-center justify-between text-[12.5px] text-[var(--muted-foreground)]">
            <span>
              {t("Overall Progress", { defaultValue: "计划进度" })}
            </span>
            <span className="font-semibold tabular-nums text-[var(--foreground)]">
              {kpi.plan_progress_pct}%
            </span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]">
            <div
              className="h-full rounded-full bg-[var(--primary)]"
              style={{
                width: `${Math.max(0, Math.min(100, kpi.plan_progress_pct))}%`,
              }}
            />
          </div>
        </div>

        <div className="flex flex-col justify-between gap-1 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5">
          <span className="text-[12.5px] text-[var(--muted-foreground)]">
            {t("Current goal", { defaultValue: "距考倒计时" })}
          </span>
          <span className="font-serif text-[16px] font-semibold tabular-nums text-[var(--foreground)]">
            {kpi.exam_countdown_days !== null
              ? t("{{days}}d to goal", {
                  days: kpi.exam_countdown_days,
                  defaultValue: "{{days}} 天",
                })
              : t("Self-paced", {
                  defaultValue: "未设考期",
                })}
          </span>
        </div>

        <div className="flex flex-col justify-between gap-1 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12.5px] text-[var(--muted-foreground)]">
              {t("Weekly Rhythm", { defaultValue: "每周节奏" })}
            </span>
            <button
              type="button"
              data-testid="schedule-tune-btn"
              aria-expanded={tuningOpen}
              onClick={() => setTuningOpen((v) => !v)}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-[12.5px] font-medium text-[var(--primary)] hover:border-[var(--primary)]"
            >
              <SlidersHorizontal size={12} aria-hidden="true" />
              <span>{t("Tune Rhythm", { defaultValue: "调" })}</span>
            </button>
          </div>
          <span className="text-[14px] font-semibold tabular-nums text-[var(--foreground)]">
            {t("{{days}}d/wk · {{minutes}}m", {
              days: kpi.weekly_days,
              minutes: kpi.weekly_minutes,
              defaultValue: "每周 {{days}} 天 · {{minutes}} 分钟",
            })}
          </span>
        </div>

        <div className="flex flex-col justify-between gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5">
          <div className="flex items-center justify-between gap-2 text-[12.5px] text-[var(--muted-foreground)]">
            <span>
              {t("Today's Queue", { defaultValue: "今日清单" })}
            </span>
            <span className="font-semibold tabular-nums text-[var(--foreground)]">
              {kpi.today_done_count}/{kpi.today_total_count}
            </span>
          </div>
          <div
            data-testid="schedule-fire-badge"
            className="inline-flex w-fit items-center gap-1 rounded-full px-2.5 py-0.5 text-[12.5px] font-medium tabular-nums"
            style={{
              backgroundColor: "var(--dt-state-verified-wash)",
              color: "var(--dt-state-verified)",
            }}
          >
            <Sparkles size={12} aria-hidden="true" />
            <span>
              {t("{{count}} cards implicitly saved this week", {
                count: kpi.fire_saved_reviews_7d,
                defaultValue: "本周 FIRe 隐式免刷 {{count}} 张",
              })}
            </span>
          </div>
        </div>
      </div>

      {/* Inline Warm-Paper Rhythm Tuning Controls (NO native <select>) */}
      {tuningOpen ? (
        <div
          data-testid="schedule-tuning-drawer"
          className="flex flex-col gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-[13px] font-semibold text-[var(--foreground)]">
              {t("Rhythm & Goal Preferences", {
                defaultValue: "学习目标模式",
              })}
            </span>
            <div
              role="radiogroup"
              aria-label={t("Rhythm & Goal Preferences", {
                defaultValue: "学习目标模式",
              })}
              className="lk-seg flex-wrap"
            >
              {STUDY_GOAL_OPTIONS.map((g) => (
                <button
                  key={g.id}
                  type="button"
                  role="radio"
                  data-testid={`schedule-goal-${g.id}`}
                  disabled={savingPrefs}
                  aria-checked={activeGoalMode === g.id}
                  onClick={() => void handleSavePrefs({ study_goal: g.id })}
                >
                  {t(g.key, { defaultValue: g.def })}
                </button>
              ))}
            </div>
          </div>
          <p
            data-testid="schedule-goal-feedback"
            className="text-[12px] text-[var(--muted-foreground)]"
          >
            {activeGoalMode === "exam_sprint"
              ? t("pedagogy.schedule.goal.examSprintHint", {
                  defaultValue:
                    "优先高频交叉巩固与考前防坑，自动收起低收益拔高拓展。",
                })
              : t("pedagogy.schedule.goal.steadyDailyHint", {
                  defaultValue:
                    "兼顾主线新知推进与遗忘节点巩固，按日均预算平稳排程。",
                })}
          </p>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <label className="flex flex-col gap-2">
              <div className="flex items-center justify-between text-[12.5px]">
                <span className="font-medium text-[var(--foreground-secondary)]">
                  {t("Weekly study budget", {
                    defaultValue: "每周投入预算",
                  })}
                </span>
                <span className="font-mono font-semibold tabular-nums text-[var(--primary)]">
                  {t("{{minutes}}m", {
                    minutes: displayedBudget,
                    defaultValue: "{{minutes}} 分钟",
                  })}
                </span>
              </div>
              <input
                type="range"
                min={60}
                max={600}
                step={30}
                value={displayedBudget}
                onChange={(e) => {
                  const nextVal = Math.min(
                    600,
                    Math.max(60, Number(e.target.value)),
                  );
                  draftBudgetRef.current = nextVal;
                  lastCommittedBudgetRef.current = null;
                  setDraftBudget(nextVal);
                  clearBudgetTimer();
                  budgetTimerRef.current = setTimeout(() => {
                    budgetTimerRef.current = null;
                    commitDraftBudget(nextVal);
                  }, 250);
                }}
                onPointerUp={() => {
                  if (draftBudgetRef.current !== null) {
                    clearBudgetTimer();
                    commitDraftBudget(draftBudgetRef.current);
                  }
                }}
                onMouseUp={() => {
                  if (draftBudgetRef.current !== null) {
                    clearBudgetTimer();
                    commitDraftBudget(draftBudgetRef.current);
                  }
                }}
                onKeyUp={() => {
                  if (draftBudgetRef.current !== null) {
                    clearBudgetTimer();
                    commitDraftBudget(draftBudgetRef.current);
                  }
                }}
                style={
                  {
                    "--pct": `${Math.max(0, Math.min(100, budgetPct))}%`,
                  } as React.CSSProperties
                }
                className="lk-slider"
              />
            </label>
            <div className="flex flex-col gap-2">
              <span className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
                {t("Study days per week", {
                  defaultValue: "每周学习天数",
                })}
              </span>
              <div
                role="radiogroup"
                aria-label={t("Study days per week", {
                  defaultValue: "每周学习天数",
                })}
                className="lk-seg w-fit"
              >
                {[3, 4, 5, 6, 7].map((d) => (
                  <button
                    key={d}
                    type="button"
                    role="radio"
                    disabled={savingPrefs}
                    aria-checked={plan.study_days_per_week === d}
                    onClick={() =>
                      void handleSavePrefs({ study_days_per_week: d })
                    }
                  >
                    {t("{{days}}d", {
                      days: d,
                      defaultValue: "{{days}}天",
                    })}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      ) : null}

      {plan.burnout_rescheduled || plan.overdue_cap_applied ? (
        <div
          role="status"
          data-testid="schedule-anti-burnout-notice"
          className="flex items-start gap-2.5 rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-3.5 py-2.5 text-[13px] text-[var(--warning-foreground)]"
        >
          <HeartHandshake
            size={16}
            className="mt-0.5 shrink-0"
            aria-hidden="true"
          />
          <span>
            {zh
              ? plan.burnout_notice_zh ||
                t("phase1_ui.pacing.burnoutDefault", {
                  defaultValue: "已自动平滑本周任务负荷，优先稳住核心知识点。",
                })
              : plan.burnout_notice_en ||
                plan.burnout_notice_zh ||
                t("phase1_ui.pacing.burnoutDefault", {
                  defaultValue:
                    "Tasks have been balanced to avoid overload.",
                })}
          </span>
        </div>
      ) : null}

      {error ? (
        <p
          role="alert"
          className="rounded-xl border border-[var(--destructive)] bg-[var(--background)] px-3 py-2 text-[12.5px] text-[var(--danger-text)]"
        >
          {error}
        </p>
      ) : null}

      {/* 2. Stage Roadmap (Gantt Bar with Terracotta Today Line | 5-Phase Stepper) */}
      <div className="flex flex-col gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <CalendarDays
              size={15}
              className="text-[var(--primary)]"
              aria-hidden="true"
            />
            <h3 className="text-[13px] font-semibold text-[var(--foreground)]">
              {t("Stage Roadmap", { defaultValue: "阶段路线图" })}
            </h3>
          </div>
          <div
            role="radiogroup"
            aria-label={t("Roadmap view switch", {
              defaultValue: "路线图视图切换",
            })}
            className="lk-seg"
          >
            <button
              type="button"
              role="radio"
              data-testid="schedule-roadmap-gantt"
              aria-checked={roadmapMode === "gantt"}
              onClick={() => setRoadmapMode("gantt")}
            >
              {t("Stage Gantt", { defaultValue: "阶段甘特图" })}
            </button>
            <button
              type="button"
              role="radio"
              data-testid="schedule-roadmap-milestones"
              aria-checked={roadmapMode === "milestones"}
              onClick={() => setRoadmapMode("milestones")}
            >
              {t("5-Phase Milestones", {
                defaultValue: "5 阶段里程碑",
              })}
            </button>
          </div>
        </div>

        {roadmapMode === "gantt" ? (
          <div
            data-testid="schedule-gantt-view"
            className="overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--card)] p-3"
          >
            <div className="flex min-w-[360px] items-stretch gap-3">
              {/* Left fixed-width label column */}
              <div className="flex w-36 shrink-0 flex-col gap-2 sm:w-52">
                <div className="h-6 border-b border-[var(--border)]" />
                {ganttStages.map((stage) => (
                  <div
                    key={stage.stage_id}
                    className="flex h-11 flex-col justify-center gap-0.5 pr-1"
                  >
                    <div className="flex items-center justify-between gap-1.5 text-[12.5px]">
                      <span className="truncate font-medium text-[var(--foreground)]">
                        <InlineMathText
                          text={stage.label_zh}
                          inlineDisplayMath
                        />
                      </span>
                      <span className="shrink-0 tabular-nums text-[var(--muted-foreground)]">
                        {stage.progress_pct}%
                      </span>
                    </div>
                    {stage.start_date && stage.end_date ? (
                      <div className="truncate text-[12px] tabular-nums text-[var(--muted-foreground)]">
                        {`${stage.start_date.slice(5)}–${stage.end_date.slice(5)}`}
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>

              {/* Right unified timeline track column */}
              <div className="relative flex min-w-[180px] flex-1 flex-col gap-2">
                {/* Timeline axis header with "今天" badge */}
                <div className="relative h-6 border-b border-[var(--border)]">
                  <span
                    className="absolute top-0.5 -translate-x-1/2 rounded bg-[var(--primary)] px-1.5 py-0.5 text-[12px] font-medium leading-none text-[var(--primary-foreground)]"
                    style={{ left: `${todayLinePct}%` }}
                  >
                    {t("pedagogy.schedule.todayMarker", {
                      defaultValue: "今天",
                    })}
                  </span>
                </div>

                {/* Vertical "今天" marker inside track column only */}
                <div
                  data-testid="schedule-gantt-today-line"
                  aria-hidden="true"
                  className="pointer-events-none absolute bottom-0 top-6 z-10 w-0.5 bg-[var(--primary)]"
                  style={{ left: `${todayLinePct}%` }}
                />

                {ganttStages.map((stage, idx) => {
                  const geom = ganttGeometry[idx] ?? {
                    leftPct: 0,
                    widthPct: 100,
                  };
                  const fillColor =
                    stage.status === "completed"
                      ? "var(--dt-state-verified)"
                      : stage.status === "compressed"
                        ? "var(--dt-state-decaying)"
                        : "var(--primary)";
                  return (
                    <div
                      key={stage.stage_id}
                      className="relative flex h-11 items-center rounded-lg border border-[var(--border)] bg-[var(--background)] px-1"
                    >
                      <div
                        className="relative h-5 overflow-hidden rounded-md bg-[var(--muted)]"
                        style={{
                          marginLeft: `${geom.leftPct}%`,
                          width: `${geom.widthPct}%`,
                        }}
                      >
                        <div
                          className="h-full rounded-md"
                          style={{
                            width: `${Math.max(0, Math.min(100, stage.progress_pct))}%`,
                            backgroundColor: fillColor,
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        ) : (
          <div
            data-testid="schedule-milestones-view"
            className="grid grid-cols-1 gap-2 sm:grid-cols-5"
          >
            {milestones.map((ms) => {
              const done = ms.status === "done";
              const current = ms.status === "current";
              return (
                <div
                  key={ms.phase_index}
                  className={`flex items-center gap-2 rounded-xl border px-3 py-2.5 text-[12.5px] ${
                    current
                      ? "border-[var(--primary)] bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                      : done
                        ? "border-[var(--border)] bg-[var(--card)] text-[var(--dt-state-verified)]"
                        : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)]"
                  }`}
                >
                  <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-current text-[12.5px] tabular-nums">
                    {done ? (
                      <Check size={12} aria-hidden="true" />
                    ) : (
                      ms.phase_index
                    )}
                  </span>
                  <span className="truncate">{ms.label_zh}</span>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* 3. Mon-Weekend 6-Column Horizontal Calendar (Capped at 3 pills/col + "+N 项") */}
      <div className="flex flex-col gap-2.5">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-[13px] font-semibold text-[var(--foreground)]">
            {t("Weekly Schedule", {
              defaultValue: "本周 6 栏学习日历",
            })}
          </h3>
          <span className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
            {t("~{{minutes}} min/study day", {
              minutes: plan.daily_budget_minutes,
              defaultValue: "日均预算 {{minutes}} 分钟",
            })}
          </span>
        </div>

        <div
          data-testid="schedule-6col-calendar"
          className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6"
        >
          {WEEKDAY_COLUMNS.map((col) => {
            const colSlots = slotsByWeekday.get(col.slot) ?? [];
            const primarySlot = colSlots[0];
            const isToday = colSlots.some((s) => s.is_today);
            const allTasks = colSlots.flatMap((s) => s.tasks || []);
            const expanded = Boolean(expandedCols[col.slot]);
            const visibleTasks = expanded ? allTasks : allTasks.slice(0, 3);
            const hiddenCount = Math.max(0, allTasks.length - 3);

            return (
              <div
                key={col.slot}
                data-testid={`schedule-col-${col.slot}`}
                className={`relative flex min-h-[168px] flex-col justify-between gap-2 rounded-xl border p-3 ${
                  isToday
                    ? "border-[var(--primary)] bg-[var(--accent)]"
                    : "border-[var(--border)] bg-[var(--background)]"
                }`}
              >
                <div className="flex flex-col gap-2">
                  <div className="flex items-center justify-between gap-1.5 border-b border-[var(--border)] pb-1.5">
                    <span className="text-[12.5px] font-semibold text-[var(--foreground)]">
                      {t(col.key, { defaultValue: col.def })}
                    </span>
                    {isToday ? (
                      <span className="rounded-full bg-[var(--primary)] px-2 py-0.5 text-[12.5px] font-medium text-[var(--primary-foreground)]">
                        {t("Today", {
                          defaultValue: "今天",
                        })}
                      </span>
                    ) : primarySlot?.iso_date ? (
                      <span className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                        {primarySlot.iso_date.slice(5)}
                      </span>
                    ) : null}
                  </div>

                  {visibleTasks.length > 0 ? (
                    <div className="flex flex-col gap-1.5">
                      {visibleTasks.map((task) => (
                        <div
                          key={task.task_id}
                          data-testid={`schedule-pill-${task.task_id}`}
                          className={`rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-[12.5px] ${
                            task.completed ? "opacity-65 line-through" : ""
                          }`}
                        >
                          <div className="line-clamp-2 font-medium leading-snug text-[var(--foreground)]">
                            <InlineMathText
                              text={task.title_zh}
                              inlineDisplayMath
                            />
                          </div>
                          <div className="mt-0.5 flex items-center justify-between gap-1 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                            <span className="truncate">{task.tag_zh}</span>
                            <span>
                              {t("{{minutes}} min", {
                                minutes: task.est_minutes,
                                defaultValue: "{{minutes}}m",
                              })}
                            </span>
                          </div>
                        </div>
                      ))}
                      {!expanded && hiddenCount > 0 ? (
                        <button
                          type="button"
                          data-testid={`schedule-expand-col-${col.slot}`}
                          onClick={() =>
                            setExpandedCols((prev) => ({
                              ...prev,
                              [col.slot]: true,
                            }))
                          }
                          className="rounded-lg border border-dashed border-[var(--border)] bg-[var(--card)] px-2 py-1 text-[12.5px] font-medium text-[var(--primary)]"
                        >
                          {t("+{{count}} more", {
                            count: hiddenCount,
                            defaultValue: "+{{count}} 项",
                          })}
                        </button>
                      ) : null}
                    </div>
                  ) : (
                    <p className="py-4 text-center text-[12.5px] text-[var(--muted-foreground)]">
                      {t("Rest day", { defaultValue: "弹性留白" })}
                    </p>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* 4. Today's Task Checklist + [计划被打乱？一键重算] */}
      <div className="flex flex-col gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
              {t("Today's Checklist ({{done}}/{{total}} · ~{{minutes}} min)", {
                done: kpi.today_done_count,
                total: kpi.today_total_count,
                minutes: kpi.today_remaining_minutes,
                defaultValue:
                  "今日任务清单（{{done}}/{{total}} · 剩 {{minutes}} 分钟）",
              })}
            </h3>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid="schedule-inject-exam-roi-btn"
              disabled={injectingRoi}
              onClick={() => void handleInjectExamRoi()}
              className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-[var(--primary)] bg-[var(--accent)] px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--accent-foreground)] transition-colors hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] disabled:opacity-55"
            >
              {injectingRoi ? (
                <Loader2
                  size={13}
                  className="animate-spin motion-reduce:animate-none"
                  aria-hidden="true"
                />
              ) : (
                <Flame size={13} aria-hidden="true" />
              )}
              <span>
                {t("director.schedule.injectExamRoiBtn", {
                  defaultValue: "按考情 ROI 重排",
                })}
              </span>
            </button>

            <button
              type="button"
              data-testid="schedule-recompute-btn"
              disabled={recomputing}
              onClick={() => void handleRecompute()}
              className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] disabled:opacity-55"
            >
              {recomputing ? (
                <Loader2
                  size={13}
                  className="animate-spin motion-reduce:animate-none"
                  aria-hidden="true"
                />
              ) : (
                <RefreshCw size={13} aria-hidden="true" />
              )}
              <span>
                {t("Schedule disrupted? Recompute", {
                  defaultValue: "计划被打乱？一键重算",
                })}
              </span>
            </button>
          </div>
        </div>

        {todayTasks.length > 0 ? (
          <div className="flex flex-col gap-2">
            {todayTasks.map((task) => {
              const busy = Boolean(togglingTaskIds[task.task_id]);
              const cta = actionLabelKey(task.recommended_action);
              return (
                <div
                  key={task.task_id}
                  data-testid={`schedule-today-task-${task.task_id}`}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2.5"
                >
                  <div className="flex min-w-0 flex-1 items-center gap-3">
                    <button
                      type="button"
                      role="checkbox"
                      aria-checked={task.completed}
                      aria-label={task.title_zh}
                      disabled={busy}
                      data-testid={`schedule-task-checkbox-${task.task_id}`}
                      onClick={() => void handleToggleTask(task)}
                      className={`inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md border transition-colors ${
                        task.completed
                          ? "border-[var(--dt-state-verified)] bg-[var(--dt-state-verified)] text-[var(--primary-foreground)]"
                          : "border-[var(--input)] bg-[var(--background)] text-transparent hover:border-[var(--primary)]"
                      }`}
                    >
                      <Check size={14} aria-hidden="true" />
                    </button>

                    <div className="min-w-0 flex-1">
                      <div
                        className={`truncate text-[13.5px] font-medium ${
                          task.completed
                            ? "text-[var(--muted-foreground)] line-through"
                            : "text-[var(--foreground)]"
                        }`}
                      >
                        <InlineMathText text={task.title_zh} />
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                        <span className="rounded-full bg-[var(--muted)] px-2 py-0.5 text-[12.5px]">
                          {task.tag_zh}
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <Clock size={12} aria-hidden="true" />
                          <span>
                            {t("{{minutes}}m", {
                              minutes: task.est_minutes,
                              defaultValue: "约 {{minutes}} 分钟",
                            })}
                          </span>
                        </span>
                        {typeof task.retention_pct === "number" ? (
                          <span
                            style={{ color: "var(--dt-state-decaying)" }}
                          >
                            {t("Retention {{pct}}%", {
                              pct: Math.round(task.retention_pct),
                              defaultValue: "留存 {{pct}}%",
                            })}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  </div>

                  <Link
                    href={scopedUrl(task.action_href, workspaceId)}
                    className="inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    {task.recommended_action === "learn_whiteboard" ? (
                      <Play size={12} aria-hidden="true" />
                    ) : task.recommended_action === "zen_practice" ? (
                      <Pencil size={12} aria-hidden="true" />
                    ) : null}
                    <span>{t(cta.key, { defaultValue: cta.def })}</span>
                  </Link>
                </div>
              );
            })}
          </div>
        ) : (
          <p className="py-5 text-center text-[13px] text-[var(--muted-foreground)]">
            {t("Today's checklist is clear—jump into the next lesson or take a break.", {
              defaultValue: "今日暂未排入新任务，可根据需要调整节奏或一键重算。",
            })}
          </p>
        )}
      </div>
    </section>
  );
}
