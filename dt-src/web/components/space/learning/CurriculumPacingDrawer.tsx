"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpenCheck,
  CalendarDays,
  Compass,
  Flame,
  HeartHandshake,
  Loader2,
  Target,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  fetchWeeklyPacingPlan,
  updatePacingPreferences,
  type KaoyanTrack,
  type KnowledgeTier,
  type MapModule,
  type PacingPreferencesUpdateRequest,
  type StudyGoal,
  type WeeklyPacingPlanResponse,
} from "@/lib/learning-api";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";

export interface CurriculumPacingDrawerProps {
  open: boolean;
  onClose: () => void;
  pathId: string;
  subjectId?: string | null;
  plan?: WeeklyPacingPlanResponse | null;
  onPlanChange?: (next: WeeklyPacingPlanResponse) => void;
  onLoadPlan?: (pathId: string) => Promise<WeeklyPacingPlanResponse>;
  onUpdatePreferences?: (
    req: PacingPreferencesUpdateRequest,
  ) => Promise<WeeklyPacingPlanResponse>;
  onSelectKc?: (kcId: string) => void;
  onSwitchSubject?: (subjectId: string) => void;
  switchingSubject?: boolean;
  kcLabelMap?: Record<string, string>;
  modules?: MapModule[];
  onNavigateToDiagnosis?: () => void;
  workspaceId?: string;
}

const UNIV_MATH_SUBJECTS = new Set(["u_calc", "u_linalg", "u_prob"]);

const KAOYAN_TRACK_OPTIONS: ReadonlyArray<{
  id: KaoyanTrack;
  labelKey: string;
  defaultLabel: string;
}> = [
  {
    id: "all",
    labelKey: "phase4_ui.kaoyan.trackAll",
    defaultLabel: "Full Syllabus",
  },
  {
    id: "M1",
    labelKey: "phase4_ui.kaoyan.trackOne",
    defaultLabel: "Grad Math I",
  },
  {
    id: "M2",
    labelKey: "phase4_ui.kaoyan.trackTwo",
    defaultLabel: "Grad Math II",
  },
  {
    id: "M3",
    labelKey: "phase4_ui.kaoyan.trackThree",
    defaultLabel: "Grad Math III",
  },
];

const STUDY_GOALS: readonly StudyGoal[] = [
  "sync_class",
  "self_study",
  "remediate_gaps",
  "exam_sprint",
];

const GOAL_CARD_META: Record<StudyGoal, { icon: typeof BookOpenCheck }> = {
  sync_class: { icon: BookOpenCheck },
  self_study: { icon: Compass },
  remediate_gaps: { icon: Target },
  exam_sprint: { icon: Flame },
};

function computeExamCountdownDays(targetExamDate: string | null): number | null {
  if (!targetExamDate || !/^\d{4}-\d{2}-\d{2}$/.test(targetExamDate)) {
    return null;
  }
  const [y, m, d] = targetExamDate.split("-").map(Number);
  const target = new Date(y, m - 1, d);
  if (Number.isNaN(target.getTime())) return null;
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((target.getTime() - today.getTime()) / (1000 * 60 * 60 * 24));
}

export function CurriculumPacingDrawer({
  open,
  onClose,
  pathId,
  subjectId,
  plan: planProp,
  onPlanChange,
  onLoadPlan,
  onUpdatePreferences,
  onSelectKc,
  onSwitchSubject,
  switchingSubject = false,
  kcLabelMap,
  modules = [],
  onNavigateToDiagnosis,
  workspaceId,
}: CurriculumPacingDrawerProps) {
  const { t, i18n } = useTranslation();
  const zh = !String(i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("en");

  const [plan, setPlan] = useState<WeeklyPacingPlanResponse | null>(
    planProp ?? null,
  );
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (planProp !== undefined) {
      setPlan(planProp);
    }
  }, [planProp]);

  const loadPlan = useCallback(async () => {
    if (!pathId) return;
    setLoading(true);
    setError(null);
    try {
      const next = onLoadPlan
        ? await onLoadPlan(pathId)
        : await fetchWeeklyPacingPlan(pathId, workspaceId);
      setPlan(next);
      onPlanChange?.(next);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : t("phase1_ui.pacing.loadError"),
      );
    } finally {
      setLoading(false);
    }
  }, [onLoadPlan, onPlanChange, pathId, t, workspaceId]);

  useEffect(() => {
    if (!open || planProp != null) return;
    void loadPlan();
  }, [loadPlan, open, planProp]);

  const applyPreferences = async (req: PacingPreferencesUpdateRequest) => {
    if (!pathId || saving) return;
    setSaving(true);
    setError(null);
    try {
      const next = onUpdatePreferences
        ? await onUpdatePreferences(req)
        : await updatePacingPreferences(pathId, req, workspaceId);
      setPlan(next);
      onPlanChange?.(next);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : t("phase1_ui.pacing.loadError"),
      );
    } finally {
      setSaving(false);
    }
  };

  const tierCUnfolded = Boolean(plan?.active_unfolded_tiers.includes("C"));

  const selectableUnits = useMemo(
    () =>
      modules.filter(
        (mod) =>
          !(mod.order === 0 || mod.id === "M0" || mod.id.endsWith(".m0")),
      ),
    [modules],
  );

  const examCountdownDays = useMemo(
    () => computeExamCountdownDays(plan?.target_exam_date ?? null),
    [plan?.target_exam_date],
  );

  const handleToggleTierC = () => {
    if (!plan) return;
    const base = plan.active_unfolded_tiers.filter((tier) => tier !== "C");
    const nextTiers: KnowledgeTier[] = tierCUnfolded
      ? base.length > 0
        ? base
        : ["A"]
      : Array.from(new Set<KnowledgeTier>([...base, "C"]));
    void applyPreferences({ active_unfolded_tiers: nextTiers });
  };

  const burnoutNotice = plan
    ? zh
      ? plan.burnout_notice_zh || t("phase1_ui.pacing.burnoutDefault")
      : plan.burnout_notice_en ||
        plan.burnout_notice_zh ||
        t("phase1_ui.pacing.burnoutDefault")
    : "";

  const effectiveSubjectId = (subjectId ?? plan?.subject_id ?? "").trim();
  const isUnivMath = UNIV_MATH_SUBJECTS.has(effectiveSubjectId);
  const activeTrack: KaoyanTrack = plan?.kaoyan_track ?? "all";
  const activeTrackOption =
    KAOYAN_TRACK_OPTIONS.find((opt) => opt.id === activeTrack) ??
    KAOYAN_TRACK_OPTIONS[0];
  const activeTrackLabel = t(activeTrackOption.labelKey, {
    defaultValue: activeTrackOption.defaultLabel,
  });
  const isProbTrackTwo =
    effectiveSubjectId === "u_prob" && activeTrack === "M2";
  const showKaoyanFocusSummary =
    isUnivMath &&
    activeTrack !== "all" &&
    !isProbTrackTwo &&
    (plan?.kaoyan_track_active_count != null ||
      plan?.kaoyan_track_pruned_count != null);
  const probTrackTwoBody =
    (zh ? plan?.kaoyan_track_notice_zh : plan?.kaoyan_track_notice_en) ||
    t("phase4_ui.kaoyan.probTrackTwoBody", {
      defaultValue:
        "Switch to Calculus or Linear Algebra to focus on tested topics, or return to Full Syllabus.",
    });

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t("phase1_ui.pacing.title")}
      description={t("phase1_ui.pacing.subtitle")}
      closeLabel={t("Close")}
      size="lg"
    >
      <div data-testid="curriculum-pacing-drawer" className="space-y-5">
        {loading && !plan ? (
          <div className="flex items-center gap-2 py-8 text-[13px] text-[var(--muted-foreground)]">
            <Loader2
              size={16}
              className="animate-spin motion-reduce:animate-none"
              aria-hidden="true"
            />
            <span>{t("phase1_ui.pacing.loading")}</span>
          </div>
        ) : error && !plan ? (
          <div className="space-y-3 rounded-[var(--dt-radius-lg)] border border-[var(--destructive)] bg-[var(--background)] p-4 text-[13px] text-[var(--destructive)]">
            <p>{error}</p>
            <button
              type="button"
              onClick={() => void loadPlan()}
              className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 text-[13px] font-medium text-[var(--foreground)]"
            >
              {t("phase1_ui.pacing.retryBtn")}
            </button>
          </div>
        ) : plan ? (
          <>
            {error ? (
              <div
                role="alert"
                className="rounded-[var(--dt-radius-md)] border border-[var(--destructive)] bg-[var(--background)] px-3 py-2 text-[13px] text-[var(--destructive)]"
              >
                {error}
              </div>
            ) : null}

            {plan.burnout_rescheduled || plan.overdue_cap_applied ? (
              <div
                role="status"
                data-testid="pacing-anti-burnout-banner"
                className="space-y-1 rounded-[var(--dt-radius-lg)] border border-[var(--warning)] bg-[var(--warning-surface)] p-3.5 text-[13px] leading-5 text-[var(--warning-foreground)]"
              >
                <div className="flex items-center gap-2 font-semibold">
                  <HeartHandshake size={15} aria-hidden="true" />
                  <span>{t("phase1_ui.pacing.burnoutTitle")}</span>
                </div>
                <p>{burnoutNotice}</p>
                {plan.deferred_overdue_count > 0 ? (
                  <p className="text-[12.5px] tabular-nums opacity-90">
                    {t("phase1_ui.pacing.deferredNote", {
                      count: plan.deferred_overdue_count,
                    })}
                  </p>
                ) : null}
              </div>
            ) : null}

            {isUnivMath ? (
              <div
                data-testid="pacing-kaoyan-section"
                className="space-y-2.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3.5"
              >
                <div className="space-y-0.5">
                  <div className="text-[13px] font-semibold text-[var(--foreground)]">
                    {t("phase4_ui.kaoyan.sectionTitle", {
                      defaultValue: "Exam Track",
                    })}
                  </div>
                  <p className="text-[12.5px] leading-[18px] text-[var(--muted-foreground)]">
                    {t("phase4_ui.kaoyan.sectionHint", {
                      defaultValue:
                        "Focus on tested syllabus skills while keeping extra topics accessible",
                    })}
                  </p>
                </div>

                <div
                  role="radiogroup"
                  aria-label={t("phase4_ui.kaoyan.sectionTitle", {
                    defaultValue: "Exam Track",
                  })}
                  className="grid grid-cols-2 gap-2 sm:grid-cols-4"
                >
                  {KAOYAN_TRACK_OPTIONS.map((opt) => {
                    const selected = activeTrack === opt.id;
                    const optLabel = t(opt.labelKey, {
                      defaultValue: opt.defaultLabel,
                    });
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        disabled={saving}
                        data-testid={`pacing-kaoyan-track-${opt.id}`}
                        onClick={() =>
                          void applyPreferences({ kaoyan_track: opt.id })
                        }
                        className={`inline-flex min-h-[44px] items-center justify-center rounded-[var(--dt-radius-md)] border px-2.5 text-[13px] transition-[border-color,background-color,color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50 ${
                          selected
                            ? "border-[var(--primary)] bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                            : "border-[var(--border)] bg-[var(--card)] font-medium text-[var(--foreground)] hover:border-[var(--ring)]"
                        }`}
                      >
                        {optLabel}
                      </button>
                    );
                  })}
                </div>

                {showKaoyanFocusSummary ? (
                  <p
                    data-testid="pacing-kaoyan-focus-summary"
                    className="text-[12.5px] leading-[18px] tabular-nums text-[var(--foreground-secondary)]"
                  >
                    {t("phase4_ui.kaoyan.focusSummary", {
                      track: activeTrackLabel,
                      active: plan?.kaoyan_track_active_count ?? 0,
                      pruned: plan?.kaoyan_track_pruned_count ?? 0,
                      defaultValue:
                        "Focused on {{active}} core skills for {{track}}; {{pruned}} out-of-track topics tucked aside",
                    })}
                  </p>
                ) : null}

                {isProbTrackTwo ? (
                  <div
                    role="status"
                    data-testid="pacing-kaoyan-uprob-m2-warning"
                    className="space-y-2.5 rounded-[var(--dt-radius-lg)] border border-[var(--warning)] bg-[var(--warning-surface)] p-3.5 text-[13px] leading-5 text-[var(--warning-foreground)]"
                  >
                    <p className="font-semibold">
                      {t("phase4_ui.kaoyan.probTrackTwoTitle", {
                        defaultValue:
                          "Grad Math II does not cover Probability & Statistics",
                      })}
                    </p>
                    <p>
                      <InlineMathText text={probTrackTwoBody} inlineDisplayMath />
                    </p>
                    {onSwitchSubject ? (
                      <div className="flex flex-wrap gap-2 pt-0.5">
                        <button
                          type="button"
                          data-testid="pacing-kaoyan-switch-calc"
                          disabled={switchingSubject}
                          onClick={() => {
                            onClose();
                            onSwitchSubject("u_calc");
                          }}
                          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--warning)] bg-[var(--card)] px-3 text-[12.5px] font-semibold text-[var(--foreground)] transition-[border-color,color] duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                        >
                          <span>
                            {t("phase4_ui.kaoyan.switchToCalc", {
                              defaultValue: "Switch to Calculus",
                            })}
                          </span>
                          <ArrowRight size={13} aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          data-testid="pacing-kaoyan-switch-linalg"
                          disabled={switchingSubject}
                          onClick={() => {
                            onClose();
                            onSwitchSubject("u_linalg");
                          }}
                          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--warning)] bg-[var(--card)] px-3 text-[12.5px] font-semibold text-[var(--foreground)] transition-[border-color,color] duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                        >
                          <span>
                            {t("phase4_ui.kaoyan.switchToLinalg", {
                              defaultValue: "Switch to Linear Algebra",
                            })}
                          </span>
                          <ArrowRight size={13} aria-hidden="true" />
                        </button>
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </div>
            ) : null}

            {/* 4-Goal Strategy Cards + Inline Goal-Specific Config */}
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[13px] font-semibold text-[var(--foreground)]">
                  {t("phase1_ui.pacing.goalLabel")}
                </span>
                {saving ? (
                  <span className="text-[12.5px] text-[var(--muted-foreground)]">
                    {t("phase1_ui.pacing.saving")}
                  </span>
                ) : null}
              </div>
              <div
                role="radiogroup"
                aria-label={t("phase1_ui.pacing.goalLabel")}
                className="grid grid-cols-1 gap-2.5 sm:grid-cols-2"
              >
                {STUDY_GOALS.map((goal) => {
                  const selected = plan.study_goal === goal;
                  const Icon = GOAL_CARD_META[goal].icon;
                  return (
                    <button
                      key={goal}
                      type="button"
                      role="radio"
                      aria-checked={selected}
                      disabled={saving}
                      data-testid={`pacing-goal-${goal}`}
                      onClick={() => void applyPreferences({ study_goal: goal })}
                      className={`flex min-h-[44px] flex-col items-start gap-1 rounded-[var(--dt-radius-lg)] border p-3 text-left transition-[border-color,background-color,color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                        selected
                          ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                          : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-[var(--ring)]"
                      }`}
                    >
                      <div className="flex w-full items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold">
                          <Icon
                            size={15}
                            className={
                              selected
                                ? "text-[var(--primary)]"
                                : "text-[var(--muted-foreground)]"
                            }
                            aria-hidden="true"
                          />
                          <span>{t(`phase1_ui.pacing.goal.${goal}`)}</span>
                        </span>
                        <span className="shrink-0 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-[12px] font-medium tabular-nums text-[var(--foreground-secondary)]">
                          {t(`phase3_ui.pacing.card.${goal}.ratio`)}
                        </span>
                      </div>
                      <span className="text-[12.5px] leading-[18px] text-[var(--muted-foreground)]">
                        {t(`phase3_ui.pacing.card.${goal}.desc`)}
                      </span>
                    </button>
                  );
                })}
              </div>

              <div
                data-testid={`pacing-goal-detail-${plan.study_goal}`}
                className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3.5 text-[13px]"
              >
                {plan.study_goal === "sync_class" ? (
                  <div className="space-y-2">
                    <label className="flex flex-col gap-1.5">
                      <span className="text-[12.5px] font-semibold text-[var(--foreground)]">
                        {t("phase3_ui.pacing.syncClassUnitLabel")}
                      </span>
                      {selectableUnits.length > 0 ? (
                        <select
                          data-testid="pacing-school-unit-select"
                          disabled={saving}
                          value={plan.current_school_unit_id ?? ""}
                          onChange={(event) =>
                            void applyPreferences({
                              study_goal: "sync_class",
                              current_school_unit_id: event.target.value || null,
                            })
                          }
                          className="min-h-[44px] rounded-[var(--dt-radius-sm)] border border-[var(--input)] bg-[var(--card)] px-2.5 text-[13px] text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                        >
                          <option value="">
                            {t("phase3_ui.pacing.syncClassSelectPlaceholder")}
                          </option>
                          {selectableUnits.map((unit) => (
                            <option key={unit.id} value={unit.id}>
                              {stripMathDelimitersToPlainText(unit.name)}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <p className="text-[12.5px] text-[var(--muted-foreground)]">
                          {t("phase3_ui.pacing.syncClassNoUnits")}
                        </p>
                      )}
                    </label>
                    <p className="text-[12.5px] leading-[18px] text-[var(--muted-foreground)]">
                      {t("phase3_ui.pacing.syncClassHint")}
                    </p>
                  </div>
                ) : plan.study_goal === "self_study" ? (
                  <div className="space-y-2.5">
                    <p className="text-[12.5px] leading-[18px] text-[var(--foreground-secondary)]">
                      {t("phase3_ui.pacing.selfStudyDesc")}
                    </p>
                    <button
                      type="button"
                      data-testid="pacing-self-study-tier-btn"
                      disabled={saving}
                      onClick={handleToggleTierC}
                      className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[12.5px] font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                    >
                      {tierCUnfolded
                        ? t("phase3_ui.pacing.selfStudyTierExtended")
                        : t("phase3_ui.pacing.selfStudyTierCore")}
                    </button>
                  </div>
                ) : plan.study_goal === "remediate_gaps" ? (
                  <div className="space-y-2.5">
                    <p className="text-[12.5px] leading-[18px] text-[var(--foreground-secondary)]">
                      {t("phase3_ui.pacing.remediateGapsDesc")}
                    </p>
                    {onNavigateToDiagnosis ? (
                      <button
                        type="button"
                        data-testid="pacing-goto-diagnosis-btn"
                        onClick={onNavigateToDiagnosis}
                        className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border border-[var(--primary)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-semibold text-[var(--primary)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--accent)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                      >
                        {t("phase3_ui.pacing.gotoDiagnosisBtn")}
                      </button>
                    ) : null}
                  </div>
                ) : (
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-end justify-between gap-2.5">
                      <label className="flex min-w-[180px] flex-1 flex-col gap-1.5">
                        <span className="text-[12.5px] font-semibold text-[var(--foreground)]">
                          {t("phase3_ui.pacing.examDateLabel")}
                        </span>
                        <input
                          type="date"
                          data-testid="pacing-exam-date-input"
                          disabled={saving}
                          value={plan.target_exam_date ?? ""}
                          onChange={(event) =>
                            void applyPreferences({
                              study_goal: "exam_sprint",
                              target_exam_date: event.target.value || null,
                            })
                          }
                          className="min-h-[44px] rounded-[var(--dt-radius-sm)] border border-[var(--input)] bg-[var(--card)] px-2.5 text-[13px] tabular-nums text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                        />
                      </label>
                      {examCountdownDays !== null ? (
                        <span
                          data-testid="pacing-exam-countdown"
                          className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] bg-[var(--accent)] px-3 text-[12.5px] font-semibold tabular-nums text-[var(--accent-foreground)]"
                        >
                          {examCountdownDays > 0
                            ? t("phase3_ui.pacing.examCountdownDays", {
                                days: examCountdownDays,
                              })
                            : examCountdownDays === 0
                              ? t("phase3_ui.pacing.examCountdownToday")
                              : t("phase3_ui.pacing.examCountdownPast")}
                        </span>
                      ) : null}
                    </div>
                    <p className="text-[12.5px] leading-[18px] text-[var(--muted-foreground)]">
                      {t("phase3_ui.pacing.examSprintNote")}
                    </p>
                  </div>
                )}
              </div>
            </div>

            {/* Budget, Study Days & Tier-C Toggle */}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="flex flex-col gap-1.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3">
                <span className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
                  {t("phase1_ui.pacing.budgetLabel")}
                </span>
                <select
                  data-testid="pacing-budget-select"
                  disabled={saving}
                  value={plan.weekly_minutes_budget}
                  onChange={(event) =>
                    void applyPreferences({
                      weekly_minutes_budget: Number(event.target.value),
                    })
                  }
                  className="min-h-[44px] rounded-[var(--dt-radius-sm)] border border-[var(--input)] bg-[var(--card)] px-2.5 text-[14px] tabular-nums text-[var(--foreground)]"
                >
                  {[90, 120, 180, 240, 300, 420, 600].map((val) => (
                    <option key={val} value={val}>
                      {val}
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex flex-col gap-1.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3">
                <span className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
                  {t("phase1_ui.pacing.daysLabel")}
                </span>
                <select
                  data-testid="pacing-days-select"
                  disabled={saving}
                  value={plan.study_days_per_week}
                  onChange={(event) =>
                    void applyPreferences({
                      study_days_per_week: Number(event.target.value),
                    })
                  }
                  className="min-h-[44px] rounded-[var(--dt-radius-sm)] border border-[var(--input)] bg-[var(--card)] px-2.5 text-[14px] tabular-nums text-[var(--foreground)]"
                >
                  {[2, 3, 4, 5, 6, 7].map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {/* 7-day / study-day 3-bucket schedule */}
            <div className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-[13px] font-semibold text-[var(--foreground)]">
                  <CalendarDays
                    size={15}
                    className="text-[var(--primary)]"
                    aria-hidden="true"
                  />
                  <span>{t("phase1_ui.pacing.scheduleTitle")}</span>
                </div>
                <span className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                  {t("phase1_ui.pacing.dailySummary", {
                    minutes: plan.daily_budget_minutes,
                  })}
                </span>
              </div>

              {plan.days.length === 0 ? (
                <p className="rounded-[var(--dt-radius-lg)] border border-dashed border-[var(--border)] py-5 text-center text-[13px] text-[var(--muted-foreground)]">
                  {t("phase1_ui.pacing.emptyDays")}
                </p>
              ) : (
                <div className="space-y-2">
                  {plan.days.map((day) => {
                    const newMin = day.buckets?.new_min ?? 0;
                    const interMin = day.buckets?.interleave_min ?? 0;
                    const delayMin = day.buckets?.delayed_min ?? 0;
                    const totalMin = Math.max(
                      1,
                      day.budget_minutes || newMin + interMin + delayMin,
                    );
                    const kcList = [
                      ...day.m0_patch_kcs,
                      ...day.new_lesson_kcs,
                      ...day.interleave_review_kcs,
                      ...day.delayed_recall_kcs,
                    ];

                    return (
                      <div
                        key={day.day_index}
                        data-testid={`pacing-day-${day.day_index}`}
                        className="space-y-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-[12.5px] tabular-nums">
                          <span className="font-semibold text-[var(--foreground)]">
                            {t("phase1_ui.pacing.dayLabel", {
                              day: day.day_index,
                            })}
                          </span>
                          <div className="flex flex-wrap items-center gap-3 text-[var(--muted-foreground)]">
                            <span>
                              {t("phase1_ui.pacing.bucketNew", { min: newMin })}
                            </span>
                            <span>
                              {t("phase1_ui.pacing.bucketInterleave", {
                                min: interMin,
                              })}
                            </span>
                            <span>
                              {t("phase1_ui.pacing.bucketDelayed", {
                                min: delayMin,
                              })}
                            </span>
                          </div>
                        </div>

                        <div className="flex h-2 w-full overflow-hidden rounded-[var(--dt-radius-full)] bg-[var(--muted)]">
                          {newMin > 0 ? (
                            <div
                              style={{ width: `${(newMin / totalMin) * 100}%` }}
                              className="h-full bg-[var(--primary)]"
                            />
                          ) : null}
                          {interMin > 0 ? (
                            <div
                              style={{
                                width: `${(interMin / totalMin) * 100}%`,
                              }}
                              className="h-full bg-[var(--info)]"
                            />
                          ) : null}
                          {delayMin > 0 ? (
                            <div
                              style={{
                                width: `${(delayMin / totalMin) * 100}%`,
                              }}
                              className="h-full bg-[var(--success)]"
                            />
                          ) : null}
                        </div>

                        {kcList.length > 0 ? (
                          <div className="flex flex-wrap gap-1.5 pt-0.5">
                            {kcList.map((kcId, idx) => {
                              const label =
                                kcLabelMap?.[kcId]?.trim() ||
                                t("phase1_ui.pacing.lessonItem", {
                                  index: idx + 1,
                                });
                              return onSelectKc ? (
                                <button
                                  key={`${day.day_index}:${kcId}`}
                                  type="button"
                                  data-testid={`pacing-kc-btn-${day.day_index}-${idx}`}
                                  onClick={() => onSelectKc(kcId)}
                                  className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[12.5px] font-medium text-[var(--foreground-secondary)] transition-colors duration-150 hover:border-[var(--primary)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                                >
                                  <InlineMathText text={label} inlineDisplayMath />
                                </button>
                              ) : (
                                <span
                                  key={`${day.day_index}:${kcId}`}
                                  data-testid={`pacing-kc-pill-${day.day_index}-${idx}`}
                                  className="inline-flex min-h-[32px] items-center rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12.5px] text-[var(--foreground-secondary)]"
                                >
                                  <InlineMathText text={label} inlineDisplayMath />
                                </span>
                              );
                            })}
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </>
        ) : null}
      </div>
    </Dialog>
  );
}
