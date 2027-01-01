"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useMemo, useState } from "react";
import {
  ArrowRight,
  Bell,
  CalendarDays,
  Check,
  ChevronDown,
  Clock,
  Download,
  Library,
  Loader2,
  Palmtree,
  ShieldCheck,
  Sparkles,
  Wind,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { ProgressRing } from "@/components/space/learning/ProgressRing";
import { formatReadableKcLabel } from "@/lib/kc-labels";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import {
  updatePracticeStudyTarget,
  type PracticeSummary,
  type UnifiedTodayQueue,
} from "@/lib/practice-api";
import type {
  ReviewReminderPrefs,
  StagedCardItem,
  StagedCardListResponse,
} from "@/lib/closed-loop-api";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import Tooltip from "@/shared/ui/Tooltip";
import { WarmSelect } from "@/shared/ui/WarmSelect";
import { StagedInboxCallout } from "./StagedInboxCallout";
import type { ReviewPracticeMode } from "../model/review-scope";
import { practicePrefetchQueue, useNextCardPrefetch } from "../hooks/useNextCardPrefetch";
import { resumeFromPracticeVacation } from "../transport/vacation-api";
import { smoothOverdueBacklog } from "@/lib/practice-export-api";
import { useSubjectFocusScope } from "@/hooks/useSubjectFocusScope";

const GuidedDailyDirectorCard = dynamic(
  () =>
    import("@/features/director/components/GuidedDailyDirectorCard").then(
      (m) => m.GuidedDailyDirectorCard,
    ),
  { ssr: false },
);
const VacationProtectionSheet = dynamic(
  () =>
    import("./VacationProtectionSheet").then(
      (m) => m.VacationProtectionSheet,
    ),
  { ssr: false },
);

const ExamTriageAndLeechPanel = dynamic(
  () =>
    import("@/components/learning/practice/ExamTriageAndLeechPanel").then(
      (m) => m.ExamTriageAndLeechPanel,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="h-[112px] rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="h-4 w-44 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
        <div className="mt-3 h-10 w-full animate-pulse rounded-lg bg-[var(--muted)] motion-reduce:animate-none" />
      </div>
    ),
  },
);
const CuratedPacksAndRetentionStrip = dynamic(
  () =>
    import("@/components/learning/practice/CuratedPacksAndRetentionStrip").then(
      (m) => m.CuratedPacksAndRetentionStrip,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="h-[96px] rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="h-4 w-40 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
        <div className="mt-3 h-8 w-full animate-pulse rounded-lg bg-[var(--muted)] motion-reduce:animate-none" />
      </div>
    ),
  },
);
const AmbientAutopilotStrip = dynamic(
  () =>
    import("@/components/learning/AmbientAutopilotStrip").then(
      (m) => m.AmbientAutopilotStrip,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="h-[48px] rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] px-4 py-3"
      >
        <div className="h-5 w-64 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
      </div>
    ),
  },
);
const LazyGentleBacklogRecoveryBanner = dynamic(
  () =>
    import("@/components/learning/practice/GentleBacklogRecoveryBanner").then(
      (m) => m.GentleBacklogRecoveryBanner,
    ),
  { ssr: false },
);
const LazyLetterpressStudyReceiptCard = dynamic(
  () =>
    import("./LetterpressStudyReceiptCard").then(
      (m) => m.LetterpressStudyReceiptCard,
    ),
  { ssr: false },
);

export interface TodayReviewTabProps {
  scope: string;
  workspaces: Array<{ workspace_id: string; display_name: string }>;
  summary: PracticeSummary | null;
  unifiedQueue: UnifiedTodayQueue | null;
  stagedInbox: StagedCardListResponse | null;
  visibleStagedItems: StagedCardItem[];
  visibleAutoEnqueuedItems: StagedCardItem[];
  stagedBusy: string | null;
  reminderPrefs: ReviewReminderPrefs | null;
  reminderTimeDraft: string;
  setReminderTimeDraft: (val: string) => void;
  reminderOpen: boolean;
  setReminderOpen: (open: boolean | ((prev: boolean) => boolean)) => void;
  reminderBusy: boolean;
  onSaveReminder: (enabled: boolean) => void;
  onSyncReminderCalendar: () => void;
  targetOpen: boolean;
  onToggleTarget: () => void;
  examDateDraft: string;
  setExamDateDraft: (val: string) => void;
  budgetDraft: number;
  setBudgetDraft: (val: number) => void;
  newPerDayDraft: number;
  setNewPerDayDraft: (val: number) => void;
  savingTarget: boolean;
  boostingNew: boolean;
  onSaveStudyTarget: () => void;
  onBoostExtraNew: () => void;
  onDecideStaged: (draftId: string, action: "accept" | "discard") => void;
  onBatchStaged: (action: "accept" | "discard") => void;
  onUndoAutoEnqueued: (draftId: string) => void;
  onChangeWorkspaceScope: (nextScope: string) => void;
  onStart: (requestScope?: string, overrideLimit?: number, allowManualOverride?: boolean) => void;
  onStartIds: (ids: number[], cramOnly?: boolean) => void;
  onOpenImport: () => void;
  onOpenExport?: () => void;
  onRefresh: () => void;
  onSetNotice: (msg: string) => void;
  starting: boolean;
  roundLimit?: number;
  revision: number;
  isFocusedStudySurface: boolean;
  isResearchStudioSurface: boolean;
  hasNarrowTaxonomyScope: boolean;
  practiceMode: ReviewPracticeMode;
  onChangePracticeMode: (mode: ReviewPracticeMode) => void;
  activeSubjectId?: string;
  activeModuleId?: string;
}

function reviewDayLabel(summary: PracticeSummary): string | undefined {
  if (!Number.isFinite(summary.day_end) || summary.day_end <= 0) return undefined;
  // Attribute a receipt to the study day the server counted, including UTC boundaries.
  try {
    return new Intl.DateTimeFormat("sv-SE", {
      timeZone: summary.timezone, year: "numeric", month: "2-digit", day: "2-digit",
    }).format(new Date(summary.day_end * 1000 - 1));
  } catch {
    return undefined;
  }
}

export function TodayReviewTab({
  scope,
  workspaces,
  summary,
  unifiedQueue,
  stagedInbox,
  visibleStagedItems,
  visibleAutoEnqueuedItems,
  stagedBusy,
  reminderPrefs,
  reminderTimeDraft,
  setReminderTimeDraft,
  reminderOpen,
  setReminderOpen,
  reminderBusy,
  onSaveReminder,
  onSyncReminderCalendar,
  targetOpen,
  onToggleTarget,
  examDateDraft,
  setExamDateDraft,
  budgetDraft,
  setBudgetDraft,
  newPerDayDraft,
  setNewPerDayDraft,
  savingTarget,
  boostingNew,
  onSaveStudyTarget,
  onBoostExtraNew,
  onDecideStaged,
  onBatchStaged,
  onUndoAutoEnqueued,
  onChangeWorkspaceScope,
  onStart,
  onStartIds,
  onOpenImport,
  onOpenExport,
  onRefresh,
  onSetNotice,
  starting,
  roundLimit,
  revision,
  isFocusedStudySurface,
  isResearchStudioSurface,
  hasNarrowTaxonomyScope,
  practiceMode,
  onChangePracticeMode,
  activeSubjectId,
  activeModuleId,
}: TodayReviewTabProps) {
  const { t } = useTranslation();
  const [planningOpen, setPlanningOpen] = useState(false);
  const [vacationSheetOpen, setVacationSheetOpen] = useState(false);
  const [resumingVacation, setResumingVacation] = useState(false);
  const [smoothingOverdueDays, setSmoothingOverdueDays] = useState<number | null>(null);
  const [restarting15, setRestarting15] = useState(false);
  const [togglingMaintenance, setTogglingMaintenance] = useState(false);
  const focusScope = useSubjectFocusScope(
    scope && scope !== "*" ? { workspaceId: scope } : undefined,
  );
  const effectiveSubjectId =
    activeSubjectId || (focusScope.isScoped ? focusScope.subjectId : undefined);

  const isVacationActive = Boolean(summary?.vacation_active);
  const needsVacationRamp = Boolean(summary?.needs_post_vacation_ramp);
  const isVacationPaused = Boolean(
    isVacationActive && (summary?.vacation_daily_cap ?? 0) === 0,
  );
  const isOverviewNoDebt = Boolean(summary?.overview_only_no_debt);
  const isGentleNoDebtView = isOverviewNoDebt || isFocusedStudySurface;
  const suppressedDueCount = summary?.suppressed_due_count ?? 0;
  const totalTodayDue = summary
    ? isOverviewNoDebt || isVacationPaused
      ? 0
      : isVacationActive
        ? (summary.due ?? 0)
        : Math.max(summary.due ?? 0, unifiedQueue?.total_due ?? 0)
    : undefined;
  const newTodayAvailable =
    isOverviewNoDebt || isVacationPaused
      ? 0
      : (summary?.new_available ?? unifiedQueue?.new_available ?? 0);
  const unseenBankTotal = summary?.unseen_bank_total ?? unifiedQueue?.unseen_bank_total ?? 0;
  const newThrottledByReviews = Boolean(
    !isOverviewNoDebt && !isVacationPaused && summary?.new_throttled_by_reviews,
  );

  const dailyBudget = summary?.daily_budget ?? 20;
  const hasBacklogOverflow =
    typeof totalTodayDue === "number" && totalTodayDue > dailyBudget;
  const dueTodayTarget =
    typeof totalTodayDue === "number"
      ? hasBacklogOverflow
        ? dailyBudget
        : totalTodayDue
      : undefined;
  const remainingQuestions =
    typeof dueTodayTarget === "number"
      ? dueTodayTarget > 0
        ? dueTodayTarget
        : !isFocusedStudySurface && !isVacationPaused
          ? newTodayAvailable
          : 0
      : undefined;
  const estimatedMinutes =
    typeof remainingQuestions === "number" && remainingQuestions > 0
      ? Math.max(1, Math.round((remainingQuestions * 45) / 60))
      : 0;
  const reviewedToday = summary?.reviewed_today ?? 0;
  const reviewedDue = summary?.reviewed_due_count;
  const recall = summary?.reviewed_due_retrievability;
  const hasRecall =
    typeof reviewedDue === "number" && Number.isInteger(reviewedDue) &&
    reviewedDue > 0 && reviewedDue <= (summary?.due ?? 0) &&
    typeof recall === "number" && recall >= 0 && recall <= 1;
  const emptyStudySet =
    summary?.total === 0 && reviewedToday === 0 && remainingQuestions === 0 &&
    totalTodayDue === 0 && !isVacationActive && !isGentleNoDebtView;
  const totalPlannedToday =
    typeof remainingQuestions === "number" ? reviewedToday + remainingQuestions : 0;
  const todayDoneRatio =
    totalPlannedToday > 0
      ? reviewedToday / totalPlannedToday
      : reviewedToday > 0
        ? 1
        : 0;
  const backlogPool =
    typeof totalTodayDue === "number" && !isVacationActive
      ? Math.max(0, totalTodayDue - dailyBudget)
      : 0;
  const overdueRescueCount = Math.max(
    summary?.overdue ?? 0,
    typeof totalTodayDue === "number" ? totalTodayDue : 0,
  );
  const showTopOverdueRescue = Boolean(
    !isFocusedStudySurface &&
      !isVacationActive &&
      !needsVacationRamp &&
      !isGentleNoDebtView &&
      overdueRescueCount >= 30,
  );

  const currentDesiredRetention =
    typeof summary?.desired_retention === "number" ? summary.desired_retention : 0.9;
  const isLowMaintenanceMode = currentDesiredRetention <= 0.78;
  const fireSavedCount = Math.max(0, Number(summary?.fire_saved_reviews_7d ?? 0));
  const showVacationBanner = Boolean(
    !isFocusedStudySurface && (isVacationActive || needsVacationRamp),
  );
  const topBannerKind: "vacation" | "overdue" | "low_maintenance" | null =
    showVacationBanner
      ? "vacation"
      : showTopOverdueRescue
        ? "overdue"
        : !isFocusedStudySurface && isLowMaintenanceMode
          ? "low_maintenance"
          : null;

  const handleSmoothOverdueFromTop = async (spreadDays: number) => {
    if (smoothingOverdueDays !== null || restarting15) return;
    setSmoothingOverdueDays(spreadDays);
    const tz =
      typeof Intl !== "undefined"
        ? Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Shanghai"
        : "Asia/Shanghai";
    try {
      const res = await smoothOverdueBacklog(
        { spread_days: spreadDays, keep_today: 15, timezone: tz },
        scope === "*" ? undefined : scope,
      );
      onSetNotice(
        t("r79.backlogSmoothedNotice", {
          moved: res.rescheduled_count,
          kept: res.kept_today,
          days: res.spread_days,
        }),
      );
      onRefresh();
    } catch {
      onSetNotice(t("r79.backlogSmoothFailed"));
    } finally {
      setSmoothingOverdueDays(null);
    }
  };

  const handleGuiltFree15Restart = async () => {
    if (restarting15 || smoothingOverdueDays !== null) return;
    setRestarting15(true);
    const tz =
      typeof Intl !== "undefined"
        ? Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Shanghai"
        : "Asia/Shanghai";
    try {
      const res = await smoothOverdueBacklog(
        { spread_days: 5, keep_today: 15, timezone: tz },
        scope === "*" ? undefined : scope,
      );
      onSetNotice(
        t("r79.guiltFree15RestartNotice", {
          moved: res.rescheduled_count,
          kept: res.kept_today || 15,
          days: res.spread_days,
        }),
      );
      onRefresh();
      onStart(scope, 15, isVacationActive);
    } catch {
      onSetNotice(t("r79.backlogSmoothFailed"));
    } finally {
      setRestarting15(false);
    }
  };

  const handleToggleLowMaintenance = async (enable: boolean) => {
    if (togglingMaintenance || savingTarget) return;
    setTogglingMaintenance(true);
    try {
      if (enable) {
        await updatePracticeStudyTarget(
          { desired_retention: 0.75, new_cards_per_day: 0, exam_date: "" },
          scope === "*" ? undefined : scope,
        );
        setExamDateDraft("");
        setNewPerDayDraft(0);
        onSetNotice(t("closedLoop.lowMaintenanceEnabledNotice"));
      } else {
        await updatePracticeStudyTarget(
          { desired_retention: 0.9, new_cards_per_day: 15 },
          scope === "*" ? undefined : scope,
        );
        setNewPerDayDraft(15);
        onSetNotice(t("closedLoop.lowMaintenanceRestoredNotice"));
      }
      onRefresh();
    } catch {
      onSetNotice(t("closedLoop.lowMaintenanceActionFailed"));
    } finally {
      setTogglingMaintenance(false);
    }
  };

  const handleResumeFromBanner = async () => {
    if (resumingVacation) return;
    setResumingVacation(true);
    try {
      const keepToday = Math.min(60, Math.max(5, summary?.daily_budget ?? 15));
      const res = await resumeFromPracticeVacation(
        { spread_days: 3, keep_today: keepToday },
        scope,
      );
      onSetNotice(
        t("reviewWorkbench.vacation.resumedNotice", {
          count: res.rescheduled_count,
          days: res.spread_days,
          today: res.kept_today,
          defaultValue:
            "已平滑复工：{{count}} 张卡片分散至未来 {{days}} 天（今日保留 {{today}} 题）。",
        }),
      );
      onRefresh();
    } catch (err) {
      onSetNotice(err instanceof Error ? err.message : String(err));
    } finally {
      setResumingVacation(false);
    }
  };

  const visibleUnifiedQueueItems = useMemo(() => {
    const base = (unifiedQueue?.items ?? []).filter(
      (item) =>
        !isResearchStudioSurface ||
        (!/^paper:/i.test(String(item.kc_id || "")) &&
          !/^paper:/i.test(String(item.kc_label || ""))),
    );
    if (!effectiveSubjectId || hasNarrowTaxonomyScope) return base;
    return base.filter(
      (item) =>
        String(item.kc_id || "").startsWith(`${effectiveSubjectId}.`) ||
        String(item.kc_id || "") === effectiveSubjectId ||
        String(item.href || "").includes(effectiveSubjectId),
    );
  }, [
    effectiveSubjectId,
    hasNarrowTaxonomyScope,
    isResearchStudioSurface,
    unifiedQueue?.items,
  ]);

  const visibleKcMasterySummary = useMemo(() => {
    const base = (unifiedQueue?.kc_mastery_summary ?? []).filter(
      (kc) =>
        !/^paper:/i.test(String(kc.kc_id || "")) &&
        !/^paper:/i.test(String(kc.label || "")),
    );
    if (!effectiveSubjectId || hasNarrowTaxonomyScope) return base;
    return base.filter(
      (kc) =>
        String(kc.kc_id || "").startsWith(`${effectiveSubjectId}.`) ||
        String(kc.kc_id || "") === effectiveSubjectId,
    );
  }, [
    effectiveSubjectId,
    hasNarrowTaxonomyScope,
    unifiedQueue?.kc_mastery_summary,
  ]);

  const prefetchQueue = useMemo(
    () => practicePrefetchQueue(visibleUnifiedQueueItems, scope),
    [visibleUnifiedQueueItems, scope],
  );
  useNextCardPrefetch({
    queueIds: prefetchQueue.ids,
    currentIndex: -1,
    workspaceId: scope === "*" ? undefined : scope,
    resolveWorkspaceId: (_, index) => prefetchQueue.workspaces[index],
    enabled: !starting && prefetchQueue.ids.length > 0,
  });

  return (
    <div className="space-y-4">
      {topBannerKind !== null && (
        <div data-testid="today-top-banner-slot">
          {topBannerKind === "vacation" ? (
            <SemanticCallout
              tone="warning"
              data-testid="vacation-active-banner"
              title={
                isVacationActive
                  ? summary?.vacation_until
                    ? t("reviewWorkbench.vacation.activeBannerTitle", {
                        until: summary.vacation_until,
                        defaultValue: "休假缓冲保护中 · 至 {{until}}",
                      })
                    : t("reviewWorkbench.vacation.activeBannerTitleNoDate", {
                        defaultValue: "休假缓冲保护中",
                      })
                  : t("reviewWorkbench.vacation.rampBannerTitle", {
                      defaultValue: "休假已结束 · 可选 3–5 天平滑接回",
                    })
              }
              action={
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    data-testid="vacation-banner-resume-btn"
                    disabled={resumingVacation}
                    onClick={() => void handleResumeFromBanner()}
                    className="inline-flex h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-muted disabled:opacity-50"
                  >
                    {resumingVacation ? (
                      <Loader2 size={12} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                    ) : (
                      <ShieldCheck size={12} className="text-[var(--primary)]" aria-hidden="true" />
                    )}
                    <span>
                      {t("reviewWorkbench.vacation.resumeRampBtn", {
                        defaultValue: "提前复工 · 3–5 天平滑接回",
                      })}
                    </span>
                  </button>
                  <button
                    type="button"
                    data-testid="vacation-banner-manage-btn"
                    onClick={() => setVacationSheetOpen(true)}
                    className="inline-flex h-8 items-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-muted hover:text-[var(--foreground)]"
                  >
                    {t("reviewWorkbench.vacation.manageBtn", {
                      defaultValue: "调整缓冲",
                    })}
                  </button>
                </div>
              }
            >
              <p className="text-[12.5px] tabular-nums">
                {isVacationActive
                  ? t("reviewWorkbench.vacation.activeBannerBody", {
                      count: summary?.vacation_suppressed_due_count ?? 0,
                      defaultValue:
                        "已温和暂存 {{count}} 道到期复习，未篡改或冻结真实记忆曲线与掌握度。",
                    })
                  : t("reviewWorkbench.vacation.rampBannerBody", {
                      defaultValue:
                        "可将积累的待复习卡片温和分散至未来 3–5 天，避免单日集中爆发。",
                    })}
                {isVacationActive && (summary?.vacation_daily_cap ?? 0) > 0
                  ? ` · ${t("reviewWorkbench.vacation.activeBannerCappedNote", {
                      cap: summary?.vacation_daily_cap ?? 0,
                      defaultValue: "轻量限流：每日最多 {{cap}} 题。",
                    })}`
                  : ""}
              </p>
            </SemanticCallout>
          ) : topBannerKind === "overdue" ? (
            <SemanticCallout
              tone="warning"
              data-testid="today-overdue-rescue-card"
              title={t("r79.backlogAlertTitle", { count: overdueRescueCount })}
              action={
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    data-testid="today-rescue-15-start-btn"
                    disabled={restarting15 || smoothingOverdueDays !== null || starting}
                    onClick={() => void handleGuiltFree15Restart()}
                    className="inline-flex h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-45"
                  >
                    {restarting15 ? (
                      <Loader2 size={12} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                    ) : (
                      <Wind size={12} aria-hidden="true" />
                    )}
                    <span>{t("r79.guiltFree15RestartBtn")}</span>
                  </button>
                  <button
                    type="button"
                    data-testid="today-smooth-3d-btn"
                    disabled={restarting15 || smoothingOverdueDays !== null}
                    onClick={() => void handleSmoothOverdueFromTop(3)}
                    className="inline-flex h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-muted disabled:opacity-45"
                  >
                    {smoothingOverdueDays === 3 ? (
                      <Loader2 size={12} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                    ) : null}
                    <span>{t("r79.smooth3DaysBtn")}</span>
                  </button>
                  <button
                    type="button"
                    data-testid="today-smooth-5d-btn"
                    disabled={restarting15 || smoothingOverdueDays !== null}
                    onClick={() => void handleSmoothOverdueFromTop(5)}
                    className="inline-flex h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-muted disabled:opacity-45"
                  >
                    {smoothingOverdueDays === 5 ? (
                      <Loader2 size={12} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                    ) : null}
                    <span>{t("r79.smooth5DaysBtn")}</span>
                  </button>
                </div>
              }
            >
              <p className="text-[12.5px] text-[var(--warning-foreground)]">
                {t("r79.backlogAlertSubtitle")}
              </p>
            </SemanticCallout>
          ) : (
            <SemanticCallout
              tone="info"
              data-testid="low-maintenance-active-banner"
              title={t("closedLoop.lowMaintenanceBannerTitle", {
                retention: Math.round(currentDesiredRetention * 100),
              })}
              action={
                <button
                  type="button"
                  data-testid="low-maintenance-restore-btn"
                  disabled={togglingMaintenance || savingTarget}
                  onClick={() => void handleToggleLowMaintenance(false)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-muted disabled:opacity-50"
                >
                  {togglingMaintenance ? (
                    <Loader2 size={12} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                  ) : (
                    <ShieldCheck size={12} className="text-[var(--primary)]" aria-hidden="true" />
                  )}
                  <span>{t("closedLoop.lowMaintenanceRestoreBtn")}</span>
                </button>
              }
            >
              <p className="text-[12.5px] text-[var(--info-foreground)]">
                {t("closedLoop.lowMaintenanceBannerBody")}
              </p>
            </SemanticCallout>
          )}
        </div>
      )}

      {topBannerKind === null && summary && (summary.overdue ?? 0) > 40 && (
        <LazyGentleBacklogRecoveryBanner
          overdueCount={summary.overdue}
          dailyCap={15}
          spreadDays={5}
          busy={smoothingOverdueDays !== null}
          onToggleRecovery={async (nextActive) => {
            if (nextActive) {
              await handleSmoothOverdueFromTop(5);
            }
          }}
        />
      )}

      <section
        className="overflow-hidden rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)]"
        aria-labelledby="review-today"
      >
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] px-5 py-3.5">
          <h2 id="review-today" className="font-serif text-[17px] font-semibold tracking-[-0.01em]">
            {t("Today's review")}
          </h2>
          <div className="flex flex-wrap items-center gap-3">
            {hasNarrowTaxonomyScope && (
              <div
                role="group"
                aria-label={t("reviewWorkbench.today.modeToggleLabel")}
                className="inline-flex rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] p-0.5 text-[12.5px]"
              >
                {(["interleaved", "targeted"] as const).map((modeVal) => (
                  <button
                    key={modeVal}
                    type="button"
                    data-testid={`review-mode-${modeVal}-btn`}
                    aria-pressed={practiceMode === modeVal}
                    onClick={() => onChangePracticeMode(modeVal)}
                    className={`rounded-[var(--dt-radius-sm)] px-2.5 py-1 font-medium transition-colors ${
                      practiceMode === modeVal
                        ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                        : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    {t(`reviewWorkbench.today.mode.${modeVal}`)}
                  </button>
                ))}
              </div>
            )}

            {(!emptyStudySet || workspaces.length > 0 || scope !== "*") && (
              <div className="flex items-center gap-2 text-[12.5px] text-[var(--muted-foreground)]">
                <span>{t("Review scope")}</span>
                <WarmSelect
                  ariaLabel={t("Review scope")}
                  value={scope}
                  disabled={starting}
                  onChange={onChangeWorkspaceScope}
                  options={[
                    { value: "*", label: t("All workspaces") },
                    { value: "", label: t("Default workspace") },
                    ...workspaces.map((row) => ({
                      value: row.workspace_id,
                      label: row.display_name,
                    })),
                  ]}
                  className="min-w-[136px] max-w-56"
                />
              </div>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-5 px-5 py-6 md:px-6">
          <div className="min-w-0 grow basis-[260px]">
            <div className="flex items-start gap-3.5 sm:items-center">
              {!emptyStudySet && <ProgressRing value={todayDoneRatio} size={52} stroke={3} showLabel />}
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline gap-2.5">
                  <span
                    data-testid="review-hero-remaining-summary"
                    className="text-[20px] font-semibold tracking-tight tabular-nums text-[var(--foreground)] sm:text-[24px]"
                  >
                    {emptyStudySet ? t("reviewWorkbench.hero.emptyTitle") : typeof remainingQuestions === "number"
                      ? t("reviewWorkbench.hero.remainingAndMinutes", {
                          count: remainingQuestions,
                          minutes: estimatedMinutes,
                          defaultValue: "还剩 {{count}} 题 · 预计 {{minutes}} 分钟",
                        })
                      : t("reviewWorkbench.hero.loadingSummary", {
                          defaultValue: "正在同步今日复习计划…",
                        })}
                  </span>
                  {!isFocusedStudySurface && backlogPool > 0 && (
                    <span
                      data-testid="review-backlog-pool-pill"
                      className="text-[12.5px] font-medium tabular-nums text-[var(--muted-foreground)]"
                    >
                      {`· ${t("r80.backlogPoolPill", { count: backlogPool })}`}
                    </span>
                  )}
                </div>
                <p className="mt-1.5 max-w-lg text-[13.5px] leading-5 text-[var(--muted-foreground)]">
                  {emptyStudySet ? t("reviewWorkbench.hero.emptyHint") : isVacationActive
                    ? t("reviewWorkbench.hero.vacationMicroNote", {
                        defaultValue:
                          "休假缓冲保护已开启：记忆曲线按真实时间记录，不制造逾期焦虑。",
                      })
                    : isGentleNoDebtView
                      ? t("goalPlan.l0ZeroDebtPracticeNotice")
                      : t(
                          "Mastered questions leave this round and return when your next review is due.",
                        )}
                </p>
              </div>
            </div>

            {isOverviewNoDebt && suppressedDueCount > 0 && (
              <div
                data-testid="review-l0-zero-debt-banner"
                className="mt-3 inline-flex flex-wrap items-center gap-2 rounded-[var(--dt-radius-md)] bg-muted/50 px-3 py-1.5 text-[12.5px] text-[var(--muted-foreground)]"
              >
                <span>{t("goalPlan.l0ZeroDebtPausedCount", { count: suppressedDueCount })}</span>
                <button
                  type="button"
                  data-testid="review-l0-manual-override-btn"
                  onClick={() => onStart(scope, undefined, true)}
                  className="font-semibold text-[var(--primary)] underline-offset-2 hover:underline"
                >
                  {t("goalPlan.l0ManualReviewAnyway")}
                </button>
              </div>
            )}

            {summary && !isFocusedStudySurface && (!emptyStudySet || fireSavedCount > 0) && (
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <div
                  data-testid="review-fire-saved-pill"
                  data-fire-saved={String(fireSavedCount)}
                  className={
                    fireSavedCount > 0
                      ? "inline-flex flex-wrap items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-success-surface px-2.5 py-1.5 text-[12.5px] text-[var(--success-foreground)]"
                      : "inline-flex flex-wrap items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--muted)] px-2.5 py-1.5 text-[12.5px] text-[var(--muted-foreground)]"
                  }
                >
                  <Sparkles
                    size={13}
                    className={
                      fireSavedCount > 0
                        ? "shrink-0 text-[var(--success)]"
                        : "shrink-0 text-[var(--primary)]"
                    }
                    aria-hidden="true"
                  />
                  <span className="font-medium tabular-nums">
                    {fireSavedCount > 0
                      ? t("reviewWorkbench.hero.fireSavedPositive", {
                          count: fireSavedCount,
                        })
                      : t("reviewWorkbench.hero.fireSavedZero")}
                  </span>
                </div>

                {summary.due > 0 && !summary.vacation_suppressed_due_count && (
                  <div
                    data-testid="review-fsrs-forecast"
                    className="inline-flex flex-wrap items-center gap-2 rounded-[var(--dt-radius-md)] bg-primary/10 px-3 py-1.5 text-[12.5px] text-[var(--foreground)]"
                  >
                    <span className="font-semibold text-[var(--primary)]">
                      {t("closedLoop.fsrsForecastLabel")}
                    </span>
                    <span className="tabular-nums text-[var(--muted-foreground)]">
                      {hasRecall
                        ? t("closedLoop.fsrsForecastMetrics", {
                            cards: reviewedDue,
                            current: Math.round(recall * 100),
                          })
                        : t("closedLoop.fsrsForecastUnavailable")}
                    </span>
                  </div>
                )}

                {!isVacationPaused && unseenBankTotal > 0 && (
                  <div
                    data-testid="review-new-quota-pill"
                    className="inline-flex flex-wrap items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-success-surface px-2.5 py-1.5 text-[12.5px] text-[var(--success-foreground)]"
                  >
                    <span className="font-medium tabular-nums">
                      {newThrottledByReviews
                        ? t("closedLoop.newQuotaThrottledPill", { bank: unseenBankTotal })
                        : t("closedLoop.newQuotaActivePill", {
                            available: newTodayAvailable,
                            limit: summary.new_cards_per_day ?? 15,
                            bank: unseenBankTotal,
                          })}
                    </span>
                    {unseenBankTotal > newTodayAvailable && (
                      <button
                        type="button"
                        data-testid="boost-extra-new-btn"
                        disabled={boostingNew || savingTarget}
                        onClick={onBoostExtraNew}
                        className="ml-1 rounded-[var(--dt-radius-sm)] border border-success/40 bg-[var(--background)] px-2 py-0.5 text-[12.5px] font-medium text-[var(--success)] hover:opacity-90 disabled:opacity-45"
                      >
                        {t("closedLoop.boostExtraNewBtn", { count: 15 })}
                      </button>
                    )}
                  </div>
                )}
              </div>
            )}

            {!isFocusedStudySurface && reminderOpen && (
              <div
                data-testid="review-reminder-editor"
                className="mt-2.5 flex flex-wrap items-center gap-2 rounded-[var(--dt-radius-md)] bg-muted/45 p-3 text-[12.5px]"
              >
                <input
                  aria-label={t("Reminders")}
                  type="time"
                  value={reminderTimeDraft}
                  onChange={(e) => setReminderTimeDraft(e.target.value)}
                  className="h-8 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2 text-[12.5px] tabular-nums text-[var(--foreground)]"
                />
                <button
                  type="button"
                  disabled={reminderBusy}
                  onClick={() => onSaveReminder(true)}
                  className="inline-flex h-8 items-center gap-1 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 text-[12.5px] font-medium text-[var(--primary-foreground)] hover:opacity-90 disabled:opacity-45"
                >
                  {t("closedLoop.reminderEnableBtn")}
                </button>
                <button
                  type="button"
                  disabled={reminderBusy}
                  onClick={onSyncReminderCalendar}
                  className="inline-flex h-8 items-center gap-1 rounded-[var(--dt-radius-md)] border border-primary/35 bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--primary)] hover:bg-primary/10 disabled:opacity-45"
                >
                  {t("closedLoop.reminderCalendarBtn")}
                </button>
                {reminderPrefs?.enabled && (
                  <button
                    type="button"
                    disabled={reminderBusy}
                    onClick={() => onSaveReminder(false)}
                    className="h-8 rounded-[var(--dt-radius-md)] border border-[var(--border)] px-2.5 text-[12.5px] text-[var(--muted-foreground)] hover:bg-muted"
                  >
                    {t("closedLoop.reminderTurnOffBtn")}
                  </button>
                )}
              </div>
            )}

            {!isFocusedStudySurface && targetOpen && (
              <div
                data-testid="study-target-editor"
                className="mt-2.5 flex flex-wrap items-end gap-3 rounded-[var(--dt-radius-md)] bg-muted/45 p-3 text-[12.5px]"
              >
                <label className="flex flex-col gap-1">
                  <span className="font-medium text-[var(--muted-foreground)]">
                    {t("closedLoop.examTargetDateLabel")}
                  </span>
                  <input
                    type="date"
                    data-testid="study-target-date-input"
                    value={examDateDraft}
                    onChange={(e) => setExamDateDraft(e.target.value)}
                    className="h-8 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2 text-[12.5px] text-[var(--foreground)]"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="font-medium text-[var(--muted-foreground)]">
                    {t("closedLoop.examTargetBudgetLabel")}
                  </span>
                  <select
                    data-testid="study-target-budget-select"
                    value={budgetDraft}
                    onChange={(e) => setBudgetDraft(Number(e.target.value))}
                    className="h-8 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2 text-[12.5px] text-[var(--foreground)]"
                  >
                    {[10, 20, 35, 50].map((n) => (
                      <option key={n} value={n}>
                        {t("closedLoop.examTargetBudgetOption", { count: n })}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="flex flex-col gap-1">
                  <span className="font-medium text-[var(--muted-foreground)]">
                    {t("closedLoop.newPerDayLabel")}
                  </span>
                  <select
                    data-testid="study-target-new-per-day-select"
                    value={newPerDayDraft}
                    onChange={(e) => setNewPerDayDraft(Number(e.target.value))}
                    className="h-8 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2 text-[12.5px] text-[var(--foreground)]"
                  >
                    {[0, 10, 15, 20, 30, 50].map((n) => (
                      <option key={n} value={n}>
                        {t("closedLoop.newPerDayOption", { count: n })}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  data-testid="study-target-save-btn"
                  disabled={savingTarget || boostingNew}
                  onClick={onSaveStudyTarget}
                  className="inline-flex h-8 items-center gap-1 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 text-[12.5px] font-medium text-[var(--primary-foreground)] hover:opacity-90 disabled:opacity-50"
                >
                  {savingTarget ? (
                    <Loader2 size={12} className="animate-spin motion-reduce:animate-none" />
                  ) : (
                    <Check size={12} />
                  )}
                  <span>{t("closedLoop.examTargetSaveBtn")}</span>
                </button>
                {examDateDraft && (
                  <button
                    type="button"
                    disabled={savingTarget}
                    onClick={() => setExamDateDraft("")}
                    className="h-8 rounded-[var(--dt-radius-md)] border border-[var(--border)] px-2.5 text-[12.5px] text-[var(--muted-foreground)] hover:bg-muted"
                  >
                    {t("closedLoop.examTargetClearBtn")}
                  </button>
                )}
                <button
                  type="button"
                  data-testid="study-target-low-maintenance-btn"
                  disabled={togglingMaintenance || savingTarget || boostingNew}
                  onClick={() => void handleToggleLowMaintenance(!isLowMaintenanceMode)}
                  className="inline-flex h-8 items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-muted disabled:opacity-50"
                >
                  {togglingMaintenance ? (
                    <Loader2 size={12} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                  ) : null}
                  <span>
                    {isLowMaintenanceMode
                      ? t("closedLoop.lowMaintenanceRestoreBtn")
                      : t("closedLoop.lowMaintenanceEnterBtn")}
                  </span>
                </button>
              </div>
            )}
          </div>

          <div className="flex max-w-full flex-col items-stretch gap-2 xl:items-end">
            <div className="flex shrink-0 flex-wrap items-center gap-2.5">
              <button
                type="button"
                data-testid="start-daily-learning-btn"
                onClick={() => onStart()}
                disabled={
                  starting ||
                  !summary ||
                  (Boolean(roundLimit) && !totalTodayDue && !newTodayAvailable)
                }
                className="inline-flex h-11 shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-6 text-[14px] font-medium text-[var(--primary-foreground)] transition-transform transition-opacity hover:opacity-90 active:scale-[0.98] disabled:opacity-40"
              >
                {starting ? (
                  <Loader2 size={16} className="animate-spin motion-reduce:animate-none" />
                ) : (
                  <ArrowRight size={16} />
                )}
                {roundLimit
                  ? t("Start {{count}}-question round", { count: roundLimit })
                  : (totalTodayDue ?? 0) > 0
                    ? t("Start today's review")
                    : newTodayAvailable > 0
                      ? t("closedLoop.startTodayNewQuota", { count: newTodayAvailable })
                      : t("Continue learning")}
              </button>

              {summary && !emptyStudySet && (
                <button
                  type="button"
                  data-testid="start-quick-5min-btn"
                  onClick={() => onStart(scope, 7, isVacationActive)}
                  disabled={starting || !summary}
                  className="inline-flex h-11 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-transparent px-3.5 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-muted/60 active:scale-[0.98] disabled:opacity-40"
                >
                  <Clock size={14} className="text-[var(--primary)]" aria-hidden="true" />
                  <span>
                    {t("reviewWorkbench.hero.quick5MinBtn", {
                      defaultValue: "轻量 5 分钟",
                    })}
                  </span>
                </button>
              )}

              {summary && !isFocusedStudySurface && !emptyStudySet && (
                <button
                  type="button"
                  data-testid="vacation-mode-toggle"
                  onClick={() => setVacationSheetOpen(true)}
                  className={`inline-flex h-11 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-[var(--dt-radius-md)] border px-3.5 text-[13px] font-medium transition-colors active:scale-[0.98] ${
                    isVacationActive || needsVacationRamp
                      ? "border-warning/40 bg-warning-surface text-warning-foreground"
                      : "border-[var(--border)] bg-transparent text-[var(--foreground)] hover:border-primary/40 hover:bg-muted/60"
                  }`}
                >
                  <Palmtree size={14} aria-hidden="true" />
                  <span>
                    {t("reviewWorkbench.hero.vacationToggleBtn", {
                      defaultValue: "休假缓冲",
                    })}
                  </span>
                </button>
              )}
            </div>

            {summary && !isFocusedStudySurface && !emptyStudySet && (
              <div
                data-testid="review-customize-group"
                className="flex flex-wrap items-center gap-1.5 text-[12.5px]"
              >
                <span className="text-[var(--muted-foreground)]">
                  {t("reviewWorkbench.hero.customizeGroupLabel", {
                    defaultValue: "自定义：",
                  })}
                </span>
                <button
                  type="button"
                  data-testid="study-target-toggle"
                  onClick={onToggleTarget}
                  className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12.5px] text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-muted/60"
                >
                  <CalendarDays size={13} className="text-[var(--primary)]" aria-hidden="true" />
                  <span className="tabular-nums">
                    {typeof summary.days_to_exam === "number"
                      ? t("closedLoop.examTargetPillActive", {
                          days: summary.days_to_exam,
                          retention: Math.round((summary.desired_retention ?? 0.9) * 100),
                          budget: summary.daily_budget ?? 20,
                        })
                      : t("closedLoop.examTargetPillEmpty", {
                          budget: summary.daily_budget ?? 20,
                        })}
                  </span>
                  {summary.safe_dr_clamped && (
                    <span
                      data-testid="review-safe-dr-clamped-tag"
                      className="rounded-[var(--dt-radius-sm)] bg-primary/10 px-1.5 py-0.5 text-[12px] font-medium text-[var(--primary)]"
                    >
                      {t("reviewWorkbench.hero.safeDrGuardTag", {
                        defaultValue: "稳态复习保护",
                      })}
                    </span>
                  )}
                </button>

                <button
                  type="button"
                  data-testid="review-reminder-pill"
                  onClick={() => setReminderOpen((v) => !v)}
                  className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12.5px] text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-muted/60"
                >
                  <Bell size={13} className="text-[var(--primary)]" aria-hidden="true" />
                  <span className="tabular-nums">
                    {reminderPrefs?.enabled
                      ? t("closedLoop.reminderPillActive", { time: reminderPrefs.reminder_time })
                      : t("closedLoop.reminderPillOff")}
                  </span>
                </button>
              </div>
            )}
          </div>
        </div>

        <div className="grid grid-cols-3 divide-x divide-[var(--border)] border-t border-[var(--border)] bg-muted/20 px-2 py-3.5">
          {[
            ["Reviewed today", summary?.reviewed_today],
            ["Scheduled for later", summary ? summary.total - summary.due : undefined],
            ["Question Bank", summary?.total],
          ].map(([label, count]) => (
            <div key={String(label)} className="px-4 text-center">
              <span className="block text-[18px] font-medium tabular-nums">{count ?? "—"}</span>
              <span className="text-[12.5px] text-[var(--muted-foreground)]">
                {t(String(label))}
              </span>
            </div>
          ))}
        </div>

        {unifiedQueue &&
          ((unifiedQueue.breakdown.course_study ?? 0) > 0 ||
            unifiedQueue.breakdown.mastery > 0 ||
            unifiedQueue.breakdown.sprint > 0 ||
            visibleKcMasterySummary.length > 0) && (
            <div
              data-testid="unified-today-queue-strip"
              className="space-y-2 border-t border-[var(--border)] bg-[var(--card)] px-5 py-3 text-[12.5px]"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-[var(--foreground)]">
                  {t("closedLoop.unifiedQueueTitle")}
                </span>
                <span className="tabular-nums text-[var(--muted-foreground)]">
                  {t("closedLoop.unifiedQueueBreakdown", {
                    practice: unifiedQueue.breakdown.practice,
                    course: unifiedQueue.breakdown.course_study ?? 0,
                    mastery: unifiedQueue.breakdown.mastery,
                    sprint: unifiedQueue.breakdown.sprint,
                    budget: unifiedQueue.daily_budget,
                  })}
                </span>
              </div>
              {visibleUnifiedQueueItems.filter((i) => i.kind !== "practice").length > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-[var(--muted-foreground)]">
                  <span className="font-medium text-[var(--primary)]">
                    {t("closedLoop.inlineUnifiedSessionHint")}
                  </span>
                  {visibleUnifiedQueueItems
                    .filter((i) => i.kind !== "practice")
                    .slice(0, 4)
                    .map((item) => (
                      <span key={item.id} className="truncate font-medium text-[var(--foreground)]">
                        {"· "}
                        <InlineMathText text={item.title} inlineDisplayMath />
                      </span>
                    ))}
                </div>
              )}
              {visibleKcMasterySummary.length > 0 && (
                <div
                  data-testid="kc-mastery-pills"
                  className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-0.5"
                >
                  <span className="text-[var(--muted-foreground)]">
                    {t("closedLoop.unifiedKcMasteryLabel")}
                  </span>
                  {visibleKcMasterySummary
                    .slice(0, 5)
                    .map((kc) => {
                      const displayLabel = formatReadableKcLabel(kc.label, t);
                      const measured =
                        kc.verified_attempts > 0 && Number.isFinite(kc.p_mastery) &&
                        kc.p_mastery >= 0 && kc.p_mastery <= 1;
                      return (
                        <span
                          key={kc.kc_id}
                          title={displayLabel}
                          className={`inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-[12px] leading-snug tabular-nums ${
                            !measured
                              ? "text-[var(--muted-foreground)]"
                              : kc.status === "mastered"
                              ? "text-[var(--success)]"
                              : kc.status === "in_progress"
                                ? "text-[var(--primary)]"
                                : "text-[var(--warning)]"
                          }`}
                        >
                          <span className="break-words">
                            <InlineMathText text={displayLabel} inlineDisplayMath />
                          </span>
                          <strong>
                            {measured
                              ? `${Math.round(kc.p_mastery * 100)}%`
                              : t("closedLoop.kcAwaitingEvidence")}
                          </strong>
                        </span>
                      );
                    })}
                </div>
              )}
            </div>
          )}
      </section>

      <GuidedDailyDirectorCard
        subjectId={effectiveSubjectId}
        workspaceId={scope === "*" ? undefined : scope}
        compact
        onPlanUpdated={onRefresh}
      />

      {stagedInbox && (
        <StagedInboxCallout
          visibleStagedItems={visibleStagedItems}
          visibleAutoEnqueuedItems={visibleAutoEnqueuedItems}
          pendingCount={
            isResearchStudioSurface ? visibleStagedItems.length : stagedInbox.pending_count
          }
          autoEnqueuedCount={
            isResearchStudioSurface
              ? visibleAutoEnqueuedItems.length
              : (stagedInbox.auto_enqueued_count ?? visibleAutoEnqueuedItems.length)
          }
          acceptanceRatePct={stagedInbox.acceptance_rate_pct}
          stagedBusy={stagedBusy}
          onDecideStaged={onDecideStaged}
          onBatchStaged={onBatchStaged}
          onUndoAutoEnqueued={onUndoAutoEnqueued}
        />
      )}

      {!isFocusedStudySurface &&
        reminderPrefs &&
        !reminderPrefs.asked_once &&
        (totalTodayDue ?? 0) > 0 && (
          <SemanticCallout
            tone="info"
            data-testid="review-reminder-optin-banner"
            title={t("closedLoop.reminderOptInTitle")}
            action={
              <div className="flex flex-wrap items-center gap-2">
                <input
                  aria-label={t("Reminders")}
                  type="time"
                  data-testid="review-reminder-time-input"
                  value={reminderTimeDraft}
                  onChange={(e) => setReminderTimeDraft(e.target.value)}
                  className="h-8 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2 text-[12.5px] tabular-nums text-[var(--foreground)]"
                />
                <button
                  type="button"
                  data-testid="review-reminder-enable-btn"
                  disabled={reminderBusy}
                  onClick={() => onSaveReminder(true)}
                  className="rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] hover:opacity-90 disabled:opacity-45"
                >
                  {t("closedLoop.reminderEnableBtn")}
                </button>
                <button
                  type="button"
                  data-testid="review-reminder-calendar-btn"
                  disabled={reminderBusy}
                  onClick={onSyncReminderCalendar}
                  className="rounded-[var(--dt-radius-md)] border border-primary/35 bg-[var(--background)] px-2.5 py-1.5 text-[12.5px] font-medium text-[var(--primary)] hover:bg-primary/10 disabled:opacity-45"
                >
                  {t("closedLoop.reminderCalendarBtn")}
                </button>
                <button
                  type="button"
                  data-testid="review-reminder-dismiss-btn"
                  disabled={reminderBusy}
                  onClick={() => onSaveReminder(false)}
                  className="rounded-[var(--dt-radius-md)] border border-[var(--border)] px-2.5 py-1.5 text-[12.5px] text-[var(--muted-foreground)] hover:bg-muted disabled:opacity-45"
                >
                  {t("closedLoop.reminderDismissBtn")}
                </button>
              </div>
            }
          >
            <p className="text-[12.5px] text-[var(--muted-foreground)]">
              {t("closedLoop.reminderOptInSubtitle")}
            </p>
          </SemanticCallout>
        )}

      <AmbientAutopilotStrip
        showClosedBookInline
        onRetestCleared={onRefresh}
        onStartMicroSession={(ids) => {
          if (ids.length) onStartIds(ids, false);
        }}
      />

      {summary && summary.reviewed_today > 0 ? (
        <LazyLetterpressStudyReceiptCard
          dateLabel={reviewDayLabel(summary)}
          metrics={[
            {
              id: "reviewed",
              label: t("boost7c.receipt.metricReviewed"),
              value: String(summary.reviewed_today),
              unit: summary.reviewed_today === 1 ? t("boost7c.receipt.unitCard") : t("boost7c.receipt.unitCards"),
            },
            {
              id: "due",
              label: t("boost7c.receipt.barRevisit"),
              value: String(Math.max(0, summary.due)),
              unit: summary.due === 1 ? t("boost7c.receipt.unitCard") : t("boost7c.receipt.unitCards"),
            },
          ]}
          distributionTitle={t("boost7c.receipt.bankTitle")}
          distribution={
            summary.total > 0 && summary.mistakes >= 0 && summary.mistakes <= summary.total
              ? [
                  {
                    id: "flagged",
                    label: t("boost7c.receipt.barFlagged"),
                    value: summary.mistakes,
                    tone: "terracotta",
                  },
                  {
                    id: "other",
                    label: t("boost7c.receipt.barOther"),
                    value: summary.total - summary.mistakes,
                    tone: "sage",
                  },
                ]
              : []
          }
        />
      ) : null}

      <details
        data-testid="review-planning-health-drawer"
        className="group rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)]"
        onToggle={(event) => setPlanningOpen(event.currentTarget.open)}
      >
        <summary className="flex cursor-pointer list-none items-center justify-between px-5 py-3.5 text-[13px] font-medium text-[var(--foreground)]">
          <span>{t("reviewWorkbench.today.planningAndHealthTitle")}</span>
          <ChevronDown
            size={15}
            className="text-[var(--muted-foreground)] transition-transform duration-[var(--dt-duration-short)] group-open:rotate-180"
          />
        </summary>
        <div className="space-y-4 border-t border-[var(--border)] p-4">
          {planningOpen ? (
            <>
              {!isFocusedStudySurface && (
                <ExamTriageAndLeechPanel
                  initialExamDate={summary?.exam_date || examDateDraft}
                  subjectId={effectiveSubjectId}
                  moduleId={activeModuleId}
                  onStartCramSession={(ids) => {
                    if (ids.length) onStartIds(ids, true);
                  }}
                  onChanged={onRefresh}
                />
              )}
              <CuratedPacksAndRetentionStrip
                workspaceId={scope}
                revision={revision}
                totalCards={summary?.total ?? 0}
                dueCount={isGentleNoDebtView ? 0 : (totalTodayDue ?? summary?.due ?? 0)}
                hideBacklogRescue
                onStartQuickContract={(limit) => onStart(scope, limit)}
                onOpenAnkiImport={onOpenImport}
                onChanged={(msg) => {
                  onSetNotice(msg);
                  onRefresh();
                }}
              />
            </>
          ) : null}
        </div>
      </details>

      <div className="flex flex-wrap items-center justify-between gap-3 px-1 text-[12.5px] text-[var(--muted-foreground)]">
        <p>{t("Recall first, then check. Forgotten questions come back in this round.")}</p>
        <div className="flex flex-wrap items-center gap-4">
          {onOpenExport && summary && !emptyStudySet ? (
            <Tooltip
              label={t("export_btn_apkg")}
              description={t("export_modal_subtitle")}
            >
              <button
                type="button"
                data-testid="today-free-apkg-export-btn"
                onClick={onOpenExport}
                className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[12px] font-medium text-[var(--foreground)] transition-colors motion-reduce:transition-none hover:border-[var(--primary)] hover:bg-muted/60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <Download size={13} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
                <span>{t("export_btn_apkg")}</span>
              </button>
            </Tooltip>
          ) : null}
          <Link
            href={scopedUrl(
              "/learning/reading/materials",
              scope === "*" ? activeWorkspaceId() : scope,
            )}
            className="inline-flex items-center gap-1.5 text-[var(--muted-foreground)] hover:text-[var(--foreground)] hover:underline"
          >
            <Library size={14} />
            <span>{t("b2b.nav.library", { defaultValue: "Library" })}</span>
            <ArrowRight size={13} />
          </Link>
          <Link
            href={scopedUrl("/notebooks", scope === "*" ? activeWorkspaceId() : scope)}
            className="inline-flex items-center gap-1.5 text-[var(--foreground)] hover:underline"
          >
            <span>{t("b2b.nav.notebooks", { defaultValue: "Notes" })}</span>
            <ArrowRight size={13} />
          </Link>
        </div>
      </div>

      {vacationSheetOpen && (
        <VacationProtectionSheet
          open={vacationSheetOpen}
          onClose={() => setVacationSheetOpen(false)}
          scope={scope}
          summary={summary}
          onUpdated={onRefresh}
          onSetNotice={onSetNotice}
        />
      )}
    </div>
  );
}
