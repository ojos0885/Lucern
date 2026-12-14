"use client";

import Link from "next/link";
import { DailyChart } from "./insights/DailyChart";
import { FsrsAdvancedSchedulingPanel } from "./insights/FsrsAdvancedSchedulingPanel";
import { number, dateLabel } from "./insights/format";
import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";
import { ArrowRight, BarChart3, ChartNoAxesCombined, ChevronDown, RefreshCw } from "lucide-react";
import { practiceRoute } from "@/lib/learning-routes";
import { scopedUrl } from "@/lib/workspace-scope";
import { useAnimatedNumber } from "@/lib/use-animated-number";
import { subscribeFocusRevalidate } from "@/lib/focus-revalidate";
import Tooltip from "@/shared/ui/Tooltip";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  getCardQualityAudit,
  getPersonalizedFsrsProfile,
  getPracticeAnalytics,
  refitPersonalizedFsrsProfile,
  resetPersonalizedFsrsProfile,
  suspendPracticeCard,
  updateLocalExperiment,
  type CardQualityAuditResponse,
  type PersonalizedFsrsProfile,
  type PracticeAnalytics,
  type PracticeMetric,
} from "@/lib/practice-api";

const CQ_ISSUE_KEYS: Record<string, string> = {
  high_lapse_rate: "closedLoop.cqIssueHighLapse",
  open_appeal: "closedLoop.cqIssueOpenAppeal",
  giveaway_distractor: "closedLoop.cqIssueGiveaway",
  empty_or_unverifiable_answer: "closedLoop.cqIssueUnverifiable",
  empty_question: "closedLoop.cqIssueEmptyQuestion",
  too_long_non_atomic: "closedLoop.cqIssueNonAtomic",
  repeated_familiar_skip: "closedLoop.cqIssueRepeatedSkip",
  weak_source_grounding: "closedLoop.cqIssueWeakGrounding",
  duplicate_options: "closedLoop.cqIssueDuplicateOpts",
};

const METRICS: { key: PracticeMetric; label: string; color: string }[] = [
  { key: "questions", label: "New questions", color: "var(--primary)" },
  { key: "mistakes", label: "New mistakes", color: "var(--danger-text)" },
  { key: "reviews", label: "Review submissions", color: "var(--success)" },
];
const SOURCES: Record<string, string> = {
  mastery_path: "Mastery Path",
  book: "Book",
  deep_question: "Deep Question",
  immersive_reading: "Immersive Reading",
  partner_chat: "Chat",
  import: "Imported",
};
export function PracticeInsights({ courseId = "", revision, workspaceId }: { courseId?: string; revision: number; workspaceId?: string }) {
  const { t, i18n } = useTranslation();
  const isZh = (i18n?.resolvedLanguage ?? i18n?.language ?? "zh").toLowerCase().startsWith("zh");
  const search = useSearchParams();
  const router = useRouter();
  const days = [7, 30, 90].includes(Number(search.get("stats_days")))
    ? Number(search.get("stats_days"))
    : 30;
  const metric = METRICS.find(item => item.key === search.get("stats_metric")) || METRICS[0];
  const style = search.get("stats_chart") === "bars" ? "bars" : "line";
  const [result, setResult] = useState<{ scope: string; data: PracticeAnalytics } | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [retry, setRetry] = useState(0);
  const [qualityAudit, setQualityAudit] = useState<CardQualityAuditResponse | null>(null);
  const [fsrsProfile, setFsrsProfile] = useState<PersonalizedFsrsProfile | null>(null);
  const [fsrsBusy, setFsrsBusy] = useState(false);
  const [suspendingId, setSuspendingId] = useState<number | null>(null);
  const [expandedAuditIds, setExpandedAuditIds] = useState<Record<number, boolean>>({});
  const [showAllAuditItems, setShowAllAuditItems] = useState(false);
  const scope = `${workspaceId}:${courseId}:${days}`;
  const data = result?.scope === scope ? result.data : null;
  function setView(key: string, value: string) {
    const query = new URLSearchParams(search.toString());
    query.set(key, value);
    router.replace(practiceRoute(query), { scroll: false });
  }
  useEffect(() => {
    let active = true;
    let sequence = 0;
    async function load() {
      const request = ++sequence;
      setLoading(true);
      try {
        const next = await getPracticeAnalytics(courseId, days, workspaceId);
        if (active && request === sequence) {
          setResult({ scope, data: next });
          setError("");
        }
      } catch (err) {
        if (active && request === sequence)
          setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (active && request === sequence) setLoading(false);
      }
    }
    void load();
    const refresh = () => {
      if (!document.hidden) void load();
    };
    const unsubFocus = subscribeFocusRevalidate(`practice-insights:${scope}`, () => load(), {
      cooldownMs: 90_000,
    });
    const timer = window.setInterval(refresh, 60000);
    return () => {
      active = false;
      window.clearInterval(timer);
      unsubFocus();
    };
  }, [courseId, days, scope, revision, retry, workspaceId]);

  useEffect(() => {
    let active = true;
    void getCardQualityAudit(10, workspaceId)
      .then(res => {
        if (active) setQualityAudit(res);
      })
      .catch(() => {
        // Optional post-ingestion quality audit; keep insights resilient
      });
    return () => {
      active = false;
    };
  }, [revision, retry, workspaceId]);

  useEffect(() => {
    if (typeof getPersonalizedFsrsProfile !== "function") return;
    let active = true;
    void Promise.resolve(getPersonalizedFsrsProfile(workspaceId))
      .then(res => {
        if (active && res) setFsrsProfile(res);
      })
      .catch(() => {
        // Resilient optional profile fetch
      });
    return () => {
      active = false;
    };
  }, [revision, retry, workspaceId]);

  async function handleResetFsrs() {
    if (fsrsBusy || typeof resetPersonalizedFsrsProfile !== "function") return;
    setFsrsBusy(true);
    try {
      const next = await resetPersonalizedFsrsProfile(workspaceId);
      setFsrsProfile(next);
    } catch {
      // Keep interactive
    } finally {
      setFsrsBusy(false);
    }
  }

  async function handleRefitFsrs() {
    if (fsrsBusy || typeof refitPersonalizedFsrsProfile !== "function") return;
    setFsrsBusy(true);
    try {
      const next = await refitPersonalizedFsrsProfile(workspaceId);
      setFsrsProfile(next);
    } catch {
      // Keep interactive
    } finally {
      setFsrsBusy(false);
    }
  }

  async function handleToggleSuspend(entryId: number, nextSuspended: boolean) {
    if (suspendingId !== null) return;
    setSuspendingId(entryId);
    try {
      await suspendPracticeCard(entryId, nextSuspended, workspaceId);
      const updated = await getCardQualityAudit(10, workspaceId);
      setQualityAudit(updated);
    } catch {
      // Keep interactive on transient network failure
    } finally {
      setSuspendingId(null);
    }
  }
  const total = data?.totals[metric.key] || 0;
  // H2: accuracy is answered per attempt, not per question. The backend already
  // removed attempts made after the answer was revealed (and ones an undo
  // retracted) from `graded`; `revealed` is that excluded count, printed so the
  // denominator is never quietly narrower than the activity chart next to it.
  const graded = data?.totals.graded ?? 0;
  const correct = data?.totals.correct ?? 0;
  const revealed = data?.totals.revealed ?? 0;
  const accuracy = graded > 0 ? Math.round((correct / graded) * 100) : null;
  const animatedAccuracy = useAnimatedNumber(accuracy ?? 0);
  const sources = [...(data?.sources || [])]
    .filter(row => row[metric.key] > 0)
    .sort((a, b) => b[metric.key] - a[metric.key]);
  return (
    <section
      aria-label={t("Practice activity")}
      className="mb-5 overflow-hidden rounded-2xl border border-border bg-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5">
        <div>
          <h2 className="text-sm font-semibold">{t("Practice activity")}</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            {data
              ? `${dateLabel(data.start_date)} – ${dateLabel(data.end_date)}`
              : t("Daily activity and sources")}
          </p>
          {data ? (
            <p
              data-practice-accuracy={accuracy === null ? "none" : String(accuracy)}
              className="mt-1 text-[length:var(--dt-text-body-sm)] text-[color:var(--dt-color-ink-3)]"
            >
              {accuracy === null
                ? t(
                    "No graded attempt yet — answer a few questions and the accuracy appears here."
                  )
                : t("Accuracy {{percent}}% · {{correct}}/{{graded}} graded attempts", {
                    percent: animatedAccuracy,
                    correct,
                    graded
                  })}
              {revealed > 0
                ? ` · ${t("{{count}} answered after seeing the answer, not counted", {
                    count: revealed
                  })}`
                : ""}
            </p>
          ) : null}
          {data?.calibration && data.calibration.samples > 0 && (
            <div
              data-testid="practice-cbm-calibration"
              className="mt-2 inline-flex flex-wrap items-center gap-2 rounded-xl border border-primary/20 bg-primary/[0.05] px-3 py-1.5 text-[11.5px] text-foreground"
            >
              <span className="font-semibold text-primary">
                {t("closedLoop.cbmCalibrationTitle")}
              </span>
              <span className="tabular-nums text-muted-foreground">
                {t("closedLoop.cbmCalibrationSummary", {
                  score: Math.round(data.calibration.calibration_accuracy_pct ?? 0),
                  brier: (data.calibration.brier_score ?? 0).toFixed(2),
                  traps: data.calibration.hypercorrection_traps,
                  lucky: data.calibration.lucky_guesses_intercepted,
                })}
              </span>
            </div>
          )}
        </div>
        <div className="flex items-center gap-2">
          <select
            aria-label={t("Statistics period")}
            value={days}
            onChange={e => setView("stats_days", e.target.value)}
            className="h-9 rounded-lg border border-border bg-background px-2 text-xs"
          >
            {[7, 30, 90].map(value => (
              <option key={value} value={value}>
                {t("Last {{count}} days", { count: value })}
              </option>
            ))}
          </select>
          <div
            className="flex rounded-lg border border-border p-0.5"
            role="group"
            aria-label={t("Chart style")}
          >
            {(["line", "bars"] as const).map(value => (
              <Tooltip key={value} label={t(value === "line" ? "Line chart" : "Bar chart")}>
                <button
                  type="button"
                  aria-pressed={style === value}
                  aria-label={t(value === "line" ? "Line chart" : "Bar chart")}
                  onClick={() => setView("stats_chart", value)}
                  className={`rounded-md p-2 ${style === value ? "bg-muted text-foreground" : "text-muted-foreground hover:text-foreground"}`}
                >
                  {value === "line" ? <ChartNoAxesCombined size={15} /> : <BarChart3 size={15} />}
                </button>
              </Tooltip>
            ))}
          </div>
        </div>
      </div>
      {data?.north_star && (
        <div
          data-testid="practice-north-star-panel"
          className="mx-5 mt-4 space-y-3 rounded-xl border border-border/80 bg-muted/20 p-3.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-semibold text-foreground">
              {t("closedLoop.northStarTitle")}
            </span>
            <span className="text-[11px] text-muted-foreground">
              {t("closedLoop.northStarSubtitle")}
            </span>
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            {/* 1. Delayed Retention */}
            <div
              data-testid="north-star-delayed-retention"
              className="rounded-xl border border-border/70 bg-card p-3"
            >
              <div className="flex items-center justify-between gap-2 text-[11px] text-muted-foreground">
                <span>{t("closedLoop.nsDelayedTitle")}</span>
                <span className="tabular-nums">
                  {`n=${data.north_star.delayed_retention.samples}`}
                </span>
              </div>
              <div className="mt-1.5 text-xl font-semibold tabular-nums text-foreground">
                {data.north_star.delayed_retention.rate_pct != null
                  ? `${Math.round(data.north_star.delayed_retention.rate_pct)}%`
                  : t("closedLoop.ledgerInsufficientSamples")}
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {data.north_star.delayed_retention.buckets.map(b => (
                  <span
                    key={b.key}
                    className="rounded-md border border-border/70 bg-muted/40 px-1.5 py-0.5 text-[10.5px] tabular-nums text-muted-foreground"
                  >
                    {`${b.label}: ${b.rate_pct != null ? `${Math.round(b.rate_pct)}%` : "—"} (${b.samples})`}
                  </span>
                ))}
              </div>
            </div>

            {/* 2. Unseen Isomorphic Transfer */}
            <div
              data-testid="north-star-transfer-mastery"
              className="rounded-xl border border-border/70 bg-card p-3"
            >
              <div className="flex items-center justify-between gap-2 text-[11px] text-muted-foreground">
                <span>{t("closedLoop.nsTransferTitle")}</span>
                <span className="tabular-nums">
                  {`${data.north_star.transfer_mastery.passed}/${data.north_star.transfer_mastery.samples}`}
                </span>
              </div>
              <div className="mt-1.5 text-xl font-semibold tabular-nums text-foreground">
                {data.north_star.transfer_mastery.rate_pct != null
                  ? `${Math.round(data.north_star.transfer_mastery.rate_pct)}%`
                  : t("closedLoop.ledgerInsufficientSamples")}
              </div>
              <p className="mt-2 text-[10.5px] text-muted-foreground">
                {t("closedLoop.nsTransferCaption")}
              </p>
            </div>

            {/* 3. Plain-Language Top-3 Highest-ROI Weaknesses (R67 P1.2 Q10) */}
            <div
              data-testid="top-roi-weaknesses-card"
              className="rounded-xl border border-border/70 bg-card p-3"
            >
              <div className="flex items-center justify-between gap-2 text-[11px] text-muted-foreground">
                <span>{t("closedLoop.roiTopWeaknessesTitle")}</span>
                <Link
                  href={scopedUrl(
                    "/learning/practice?autostart=daily&limit=5",
                    workspaceId === "*" ? undefined : workspaceId,
                  )}
                  data-testid="insights-roi-sweep-link"
                  className="inline-flex items-center gap-0.5 font-semibold text-primary hover:underline"
                >
                  <span>{t("closedLoop.roiTenMinSweepBtn")}</span>
                  <ArrowRight size={11} aria-hidden="true" />
                </Link>
              </div>
              {data.north_star.top_roi_weaknesses &&
              data.north_star.top_roi_weaknesses.length > 0 ? (
                <ul className="mt-2 space-y-1 text-xs">
                  {data.north_star.top_roi_weaknesses.slice(0, 3).map((w, idx) => (
                    <li
                      key={w.kc_id}
                      data-testid={`insights-roi-item-${idx + 1}`}
                      className="flex items-center justify-between gap-2 rounded-md bg-muted/35 px-2 py-1"
                    >
                      <span className="truncate font-medium text-foreground">
                        {`${idx + 1}. `}
                        <InlineMathText text={w.kc_label} inlineDisplayMath />
                      </span>
                      <span className="shrink-0 tabular-nums text-[10.5px] text-muted-foreground">
                        {t("closedLoop.roiItemMeta", {
                          mastery: w.mastery_pct,
                          retention: w.retrievability_pct,
                        })}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-2 text-xs text-muted-foreground">
                  {t("closedLoop.roiEmptyHint")}
                </p>
              )}
            </div>
          </div>

          {/* Collapsible Advanced Algorithm & Calibration Drawer (R67 P1.2 Q10) */}
          <details
            data-testid="advanced-calibration-drawer"
            className="group/cal rounded-xl border border-border/70 bg-card/70"
          >
            <summary className="flex cursor-pointer list-none items-center justify-between px-3.5 py-2.5 text-xs font-medium text-muted-foreground hover:text-foreground">
              <span>{t("closedLoop.advancedCalibrationDrawerTitle")}</span>
              <ChevronDown
                size={14}
                className="transition group-open/cal:rotate-180"
                aria-hidden="true"
              />
            </summary>
            <div className="space-y-3 border-t border-border/60 p-3">
              {/* FSRS Scheduler Calibration (Log-Loss + Predicted vs Actual Bins) */}
              <div
                data-testid="north-star-scheduler-calibration"
                className="rounded-xl border border-border/70 bg-card p-3"
              >
                <div className="flex items-center justify-between gap-2 text-[11px] text-muted-foreground">
                  <span>{t("closedLoop.nsCalibrationTitle")}</span>
                  <span className="tabular-nums">
                    {data.north_star.scheduler_calibration.log_loss != null
                      ? t("closedLoop.nsCalibrationScore", {
                          score: data.north_star.scheduler_calibration.log_loss.toFixed(3),
                        })
                      : `n=${data.north_star.scheduler_calibration.samples}`}
                  </span>
                </div>
                <div
                  data-testid="fsrs-calibration-chart"
                  className="mt-2 grid grid-cols-4 items-end gap-2 pt-1"
                >
                  {data.north_star.scheduler_calibration.bins.map(bin => {
                    const predH = Math.max(4, Math.round(((bin.predicted_avg_pct ?? 0) / 100) * 40));
                    const actH = Math.max(4, Math.round(((bin.actual_avg_pct ?? 0) / 100) * 40));
                    return (
                      <div key={bin.label} className="flex flex-col items-center gap-1">
                        <div className="flex h-11 items-end gap-1">
                          <div
                            className="w-2 rounded-t bg-primary/55"
                            style={{ height: bin.samples > 0 ? `${predH}px` : "3px" }}
                          />
                          <div
                            className="w-2 rounded-t bg-emerald-500/80"
                            style={{ height: bin.samples > 0 ? `${actH}px` : "3px" }}
                          />
                        </div>
                        <span className="text-[9.5px] tabular-nums text-muted-foreground">
                          {bin.label}
                        </span>
                      </div>
                    );
                  })}
                </div>
                <p className="mt-1 text-[10px] text-muted-foreground">
                  {t("closedLoop.nsCalibrationLegend")}
                </p>
              </div>

          {/* Round 66 P0.2: Runtime Tutoring Guard Telemetry (First-Turn Leakage Rate & Student Try-First Rate) */}
          {data.north_star.tutor_guard && (
            <div
              data-testid="north-star-tutor-guard"
              className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border/70 bg-card px-3.5 py-2.5 text-xs"
            >
              <div className="space-y-0.5">
                <div className="font-semibold text-foreground">
                  {t("closedLoop.nsTutorGuardTitle")}
                </div>
                <div className="text-[11px] text-muted-foreground">
                  {t("closedLoop.nsTutorGuardSubtitle", {
                    turns: data.north_star.tutor_guard.problem_turns,
                  })}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-3 tabular-nums">
                <span
                  data-testid="ns-first-turn-leakage-rate"
                  className="rounded-lg border border-border/70 bg-muted/30 px-2.5 py-1 text-[11.5px] font-medium text-foreground"
                >
                  {`${t("closedLoop.nsFirstTurnLeakRate")}: ${
                    data.north_star.tutor_guard.first_turn_leakage_rate_pct != null
                      ? `${Math.round(data.north_star.tutor_guard.first_turn_leakage_rate_pct)}%`
                      : "—"
                  }`}
                </span>
                <span
                  data-testid="ns-student-try-first-rate"
                  className="rounded-lg border border-border/70 bg-muted/30 px-2.5 py-1 text-[11.5px] font-medium text-foreground"
                >
                  {`${t("closedLoop.nsStudentTryFirstRate")}: ${
                    data.north_star.tutor_guard.student_try_first_rate_pct != null
                      ? `${Math.round(data.north_star.tutor_guard.student_try_first_rate_pct)}%`
                      : "—"
                  }`}
                </span>
                {data.north_star.tutor_guard.consistency_mismatches > 0 && (
                  <span
                    data-testid="ns-consistency-mismatches"
                    className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11.5px] font-medium text-amber-800 dark:text-amber-200"
                  >
                    {t("closedLoop.nsConsistencyMismatchCount", {
                      count: data.north_star.tutor_guard.consistency_mismatches,
                    })}
                  </span>
                )}
              </div>
            </div>
          )}

          {/* Round 66 P1.1: Personalized 19-Weight FSRS-5 Parameter Strip (Q12 & Q13) */}
          {fsrsProfile && (
            <div
              data-testid="personalized-fsrs-strip"
              className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border/70 bg-card px-3.5 py-2.5 text-xs"
            >
              <div className="space-y-0.5">
                <div className="font-semibold text-foreground">
                  {fsrsProfile.active
                    ? t("closedLoop.fsrsPersonalActiveTitle")
                    : t("closedLoop.fsrsPersonalPendingTitle")}
                </div>
                <div className="tabular-nums text-[11px] text-muted-foreground">
                  {fsrsProfile.active &&
                  fsrsProfile.default_holdout_log_loss != null &&
                  fsrsProfile.personalized_holdout_log_loss != null
                    ? t("closedLoop.fsrsPersonalLogLossGain", {
                        before: fsrsProfile.default_holdout_log_loss.toFixed(4),
                        after: fsrsProfile.personalized_holdout_log_loss.toFixed(4),
                        count: fsrsProfile.valid_reviews,
                      })
                    : t("closedLoop.fsrsPersonalProgress", {
                        valid: fsrsProfile.valid_reviews,
                        required: fsrsProfile.min_reviews_required,
                      })}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {fsrsProfile.active ? (
                  <button
                    type="button"
                    data-testid="personalized-fsrs-reset-btn"
                    disabled={fsrsBusy}
                    onClick={() => void handleResetFsrs()}
                    className="rounded-lg border border-border bg-background px-2.5 py-1 text-[11px] font-medium text-foreground transition hover:bg-muted disabled:opacity-45"
                  >
                    {t("closedLoop.fsrsPersonalResetBtn")}
                  </button>
                ) : fsrsProfile.valid_reviews >= fsrsProfile.min_reviews_required ? (
                  <button
                    type="button"
                    data-testid="personalized-fsrs-refit-btn"
                    disabled={fsrsBusy}
                    onClick={() => void handleRefitFsrs()}
                    className="rounded-lg bg-primary px-2.5 py-1 text-[11px] font-medium text-primary-foreground transition hover:opacity-90 disabled:opacity-45"
                  >
                    {t("closedLoop.fsrsPersonalRefitBtn")}
                  </button>
                ) : null}
              </div>
            </div>
          )}

          {/* Local Per-KC A/B Experiments Strip (Q14: Bayesian Posterior ONLY at >=30/arm, never raw %) */}
          {data.north_star.experiments.length > 0 && (
            <div
              data-testid="local-ab-experiments-panel"
              className="rounded-xl border border-border/70 bg-card px-3 py-2.5 text-[11px]"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-foreground">
                  {t("closedLoop.localAbTitle")}
                </span>
                <span className="text-[10.5px] text-muted-foreground">
                  {t("closedLoop.localAbPrivacyNote")}
                </span>
              </div>
              <div className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-2">
                {data.north_star.experiments.map(exp => {
                  const minArm = exp.min_samples_per_arm ?? 30;
                  const canShowPosterior =
                    exp.sufficient_samples && exp.posterior_prob_treatment_better_pct != null;
                  return (
                    <div
                      key={exp.experiment_id}
                      data-testid={`local-ab-card-${exp.experiment_id}`}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/60 bg-muted/20 px-2.5 py-2"
                    >
                      <div className="min-w-0 space-y-0.5">
                        <div className="font-medium text-foreground">
                          {isZh ? exp.title_zh : exp.title_en}
                        </div>
                        {canShowPosterior ? (
                          <div
                            data-testid={`ab-bayesian-verdict-${exp.experiment_id}`}
                            className="tabular-nums text-[10.5px] font-medium text-emerald-700 dark:text-emerald-300"
                          >
                            {t("closedLoop.localAbBayesianVerdict", {
                              prob: Math.round(exp.posterior_prob_treatment_better_pct ?? 50),
                              nt: exp.treatment.delayed_samples,
                              nc: exp.control.delayed_samples,
                            })}
                          </div>
                        ) : (
                          <div
                            data-testid={`ab-insufficient-evidence-${exp.experiment_id}`}
                            className="tabular-nums text-[10.5px] text-muted-foreground"
                          >
                            {t("closedLoop.localAbInsufficientEvidence", {
                              min: minArm,
                              nt: exp.treatment.delayed_samples,
                              nc: exp.control.delayed_samples,
                            })}
                          </div>
                        )}
                      </div>
                      <select
                        aria-label={isZh ? exp.title_zh : exp.title_en}
                        data-testid={`local-ab-override-${exp.experiment_id}`}
                        value={exp.override}
                        onChange={e => {
                          const val = e.target.value as "auto" | "treatment" | "control";
                          void updateLocalExperiment(
                            exp.experiment_id,
                            { override: val, enabled: val === "auto" },
                            workspaceId
                          ).then(() => setRetry(v => v + 1));
                        }}
                        className="h-7 rounded-md border border-border bg-background px-1.5 text-[10.5px] text-foreground"
                      >
                        <option value="auto">{t("closedLoop.localAbModeAuto")}</option>
                        <option value="treatment">{t("closedLoop.localAbModeAlwaysOn")}</option>
                        <option value="control">{t("closedLoop.localAbModeControl")}</option>
                      </select>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
            </div>
          </details>
        </div>
      )}
      <div className="mt-4 grid grid-cols-3 border-b border-border px-3">
        {METRICS.map(item => (
          <button
            key={item.key}
            type="button"
            aria-pressed={metric.key === item.key}
            onClick={() => setView("stats_metric", item.key)}
            className={`relative min-w-0 px-2 pb-4 pt-2 text-left sm:px-3 ${metric.key === item.key ? "text-foreground" : "text-muted-foreground hover:text-foreground"}`}
          >
            <span className="flex items-center gap-1.5 text-[11px] sm:text-xs">
              <span
                className="h-1.5 w-1.5 shrink-0 rounded-full"
                style={{ background: item.color }}
              />
              {t(item.label)}
            </span>
            <span className="mt-2 block text-2xl font-semibold tabular-nums tracking-tight">
              {data ? number(data.totals[item.key]) : "—"}
            </span>
            {metric.key === item.key && (
              <span
                className="absolute inset-x-2 bottom-0 h-0.5 rounded-t"
                style={{ background: item.color }}
              />
            )}
          </button>
        ))}
      </div>
      {error && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 px-5 pt-3 text-xs text-muted-foreground"
        >
          <span>
            {data
              ? t("Could not refresh statistics. Showing the last loaded data.")
              : t("Could not load statistics.")}{" "}
            {error}
          </span>
          <button
            type="button"
            onClick={() => setRetry(value => value + 1)}
            className="inline-flex shrink-0 items-center gap-1 underline"
          >
            <RefreshCw size={12} />
            {t("Retry")}
          </button>
        </div>
      )}
      {data ? (
        <div className="grid lg:grid-cols-[minmax(0,1fr)_240px]">
          <div className="min-w-0 px-4 pb-3 pt-4 sm:px-5">
            <DailyChart
              rows={data.daily}
              metric={metric.key}
              color={metric.color}
              label={t(metric.label)}
              style={style}
            />
          </div>
          <div className="border-t border-border px-5 py-4 lg:border-l lg:border-t-0">
            <div className="mb-4 flex items-center justify-between gap-2 text-xs">
              <h3 className="font-medium">{t("Sources in this period")}</h3>
              <span className="text-muted-foreground">{t(metric.label)}</span>
            </div>
            {sources.length ? (
              <ul className="space-y-3.5">
                {sources.map(source => (
                  <li key={source.source}>
                    <div className="mb-1.5 flex items-center justify-between gap-3 text-xs">
                      <span>{t(SOURCES[source.source] || "Other")}</span>
                      <span className="whitespace-nowrap tabular-nums">
                        {number(source[metric.key])}
                        <span className="ml-2 text-muted-foreground">
                          {Math.round((source[metric.key] / total) * 100)}%
                        </span>
                      </span>
                    </div>
                    <div className="h-1 overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full rounded-full"
                        style={{
                          width: `${(source[metric.key] / total) * 100}%`,
                          background: metric.color,
                          opacity: 0.8,
                        }}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="py-6 text-center text-xs text-muted-foreground">
                {t("No activity in this period")}
              </p>
            )}
          </div>
        </div>
      ) : (
        <div
          role="status"
          className="flex h-52 items-center justify-center text-sm text-muted-foreground"
        >
          {loading ? t("Loading…") : t("Statistics unavailable")}
        </div>
      )}
      {qualityAudit && qualityAudit.items.length > 0 && (
        <div
          data-testid="card-quality-audit-panel"
          className="border-t border-border px-5 py-4"
        >
          <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-xs font-semibold text-foreground">
                {t("closedLoop.cardQualityAuditTitle")}
              </h3>
              <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10.5px] font-medium tabular-nums text-amber-800 dark:text-amber-200">
                {t("closedLoop.cardQualityFlaggedBadge", {
                  flagged: qualityAudit.flagged_count,
                  suspended: qualityAudit.suspended_count,
                })}
              </span>
            </div>
            <span className="text-[11px] text-muted-foreground">
              {t("closedLoop.cardQualitySubtitle")}
            </span>
          </div>
          <ul className="space-y-2">
            {(showAllAuditItems ? qualityAudit.items : qualityAudit.items.slice(0, 6)).map(item => {
              const isExpanded = Boolean(expandedAuditIds[item.entry_id]);
              return (
                <li
                  key={item.entry_id}
                  data-testid={`quality-audit-item-${item.entry_id}`}
                  className={`flex flex-wrap items-start justify-between gap-2.5 rounded-xl border px-3 py-2 text-xs ${
                    item.suspended
                      ? "border-border/60 bg-muted/30 opacity-70"
                      : item.severity === "high"
                        ? "border-amber-500/35 bg-amber-500/[0.04]"
                        : "border-border bg-card"
                  }`}
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-start gap-1.5">
                      <span className="mt-0.5 shrink-0 rounded bg-muted px-1.5 py-px font-mono text-[10px] tabular-nums text-muted-foreground">
                        #{item.entry_id}
                      </span>
                      <p
                        className={`min-w-0 flex-1 font-medium leading-snug text-foreground break-words ${
                          isExpanded ? "whitespace-pre-wrap" : "line-clamp-2"
                        }`}
                      >
                        <InlineMathText text={item.question} inlineDisplayMath />
                      </p>
                    </div>
                    {isExpanded && item.correct_answer && (
                      <p
                        data-testid={`quality-audit-answer-${item.entry_id}`}
                        className="rounded-lg bg-muted/50 px-2 py-1 text-[11px] text-muted-foreground"
                      >
                        <InlineMathText
                          text={t("closedLoop.cardQualityAnswerPreview", {
                            answer: item.correct_answer,
                          })}
                          inlineDisplayMath
                        />
                      </p>
                    )}
                    <div className="flex flex-wrap items-center gap-1.5 text-[10.5px]">
                      <span className="rounded bg-muted px-1.5 py-0.5 tabular-nums text-muted-foreground">
                        {t("closedLoop.cardQualityScore", { score: item.quality_score })}
                      </span>
                      {!isExpanded && item.correct_answer && (
                        <span className="max-w-[160px] truncate rounded bg-muted/60 px-1.5 py-0.5 text-muted-foreground">
                          <InlineMathText
                            text={t("closedLoop.cardQualityAnswerPreview", {
                              answer: item.correct_answer,
                            })}
                            inlineDisplayMath
                          />
                        </span>
                      )}
                      {item.review_count > 0 && (
                        <span className="tabular-nums text-muted-foreground">
                          {t("closedLoop.cardQualityLapseMeta", {
                            lapses: item.lapses,
                            reviews: item.review_count,
                          })}
                        </span>
                      )}
                      {item.issues.map(code => (
                        <span
                          key={code}
                          className="rounded-full bg-amber-500/15 px-2 py-0.5 font-medium text-amber-800 dark:text-amber-200"
                        >
                          {t(CQ_ISSUE_KEYS[code] || code)}
                        </span>
                      ))}
                      {item.suspended && (
                        <span className="rounded-full bg-muted px-2 py-0.5 font-medium text-muted-foreground">
                          {t("closedLoop.cardQualitySuspendedTag")}
                        </span>
                      )}
                      <button
                        type="button"
                        data-testid={`quality-audit-expand-${item.entry_id}`}
                        aria-expanded={isExpanded}
                        onClick={() =>
                          setExpandedAuditIds(prev => ({
                            ...prev,
                            [item.entry_id]: !prev[item.entry_id],
                          }))
                        }
                        className="ml-auto text-[10.5px] font-medium text-primary hover:underline"
                      >
                        {isExpanded
                          ? t("closedLoop.cardQualityCollapse")
                          : t("closedLoop.cardQualityExpand")}
                      </button>
                    </div>
                  </div>
                  <button
                    type="button"
                    data-testid={`suspend-bad-card-${item.entry_id}`}
                    disabled={suspendingId === item.entry_id}
                    onClick={() => void handleToggleSuspend(item.entry_id, !item.suspended)}
                    className={`shrink-0 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition disabled:opacity-45 ${
                      item.suspended
                        ? "border-border bg-background text-foreground hover:bg-muted"
                        : "border-amber-500/45 bg-amber-500/10 text-amber-900 hover:bg-amber-500/20 dark:text-amber-100"
                    }`}
                  >
                    {item.suspended
                      ? t("closedLoop.cardQualityRestoreBtn")
                      : t("closedLoop.cardQualitySuspendBtn")}
                  </button>
                </li>
              );
            })}
          </ul>
          {qualityAudit.items.length > 6 && (
            <button
              type="button"
              data-testid="quality-audit-toggle-all"
              onClick={() => setShowAllAuditItems(prev => !prev)}
              className="mt-2.5 w-full rounded-lg border border-border bg-background px-3 py-1.5 text-center text-[11px] font-medium text-muted-foreground transition hover:bg-muted hover:text-foreground"
            >
              {showAllAuditItems
                ? t("closedLoop.cardQualityShowLess")
                : t("closedLoop.cardQualityShowAll", { count: qualityAudit.items.length })}
            </button>
          )}
        </div>
      )}
      {fsrsProfile && (
        <FsrsAdvancedSchedulingPanel
          profile={fsrsProfile}
          workspaceId={workspaceId}
          onProfileChanged={() => setRetry(value => value + 1)}
        />
      )}
      <div className="border-t border-border px-5 py-3 text-[11px] leading-relaxed text-muted-foreground">
        {t(
          "New mistakes count each question once, on its first wrong day. Reviews count saved submissions. Deleted questions are excluded."
        )}
        {data && (
          <details className="mt-2">
            <summary className="w-fit cursor-pointer font-medium hover:text-foreground">
              {t("View daily data")}
            </summary>
            <div className="mt-2 max-h-60 overflow-auto">
              <table className="w-full text-right tabular-nums">
                <caption className="sr-only">{t("Daily practice data")}</caption>
                <thead className="sticky top-0 bg-card">
                  <tr>
                    <th scope="col" className="py-2 text-left">
                      {t("Date")}
                    </th>
                    {METRICS.map(item => (
                      <th key={item.key} scope="col">
                        {t(item.label)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.daily.map(row => (
                    <tr key={row.date} className="border-t border-border/60">
                      <th scope="row" className="py-2 text-left font-normal">
                        {row.date}
                      </th>
                      {METRICS.map(item => (
                        <td key={item.key}>{number(row[item.key])}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        )}
      </div>
    </section>
  );
}
