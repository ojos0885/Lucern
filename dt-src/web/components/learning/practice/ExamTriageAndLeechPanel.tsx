"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CalendarClock,
  ChevronDown,
  ChevronUp,
  Flame,
  Loader2,
  PauseCircle,
  ShieldCheck,
  Zap,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import { notify } from "@/lib/notifications";
import { practiceModelErrorMessage } from "@/lib/practice-model-status";
import {
  getPracticeStudyTarget,
  updatePracticeStudyTarget,
} from "@/lib/practice-api";
import {
  analyzeExamTriage,
  applyExamBleedingStop,
  buildExamCramQueue,
  fetchCardInboxOverview,
  suspendLeechCard,
  splitLeechCard, commitLeechSplit, type LeechSplitPreview,
  type CardInboxOverviewResponse,
  type ExamTriageResponse,
} from "@/lib/r82-batch1-api";
export interface ExamTriageAndLeechPanelProps {
  initialExamDate?: string;
  subjectId?: string;
  moduleId?: string;
  onStartCramSession?: (entryIds: number[]) => void;
  onChanged?: () => void;
}

/**
 * R82-B1 unified Exam Triage (0-Token FSRS-6 circuit breaker) + Card Inbox Soft Cap & Leech Sweeper.
 */
export function ExamTriageAndLeechPanel({
  initialExamDate = "",
  subjectId = "",
  moduleId = "",
  onStartCramSession,
  onChanged,
}: ExamTriageAndLeechPanelProps) {
  const { t, i18n } = useTranslation();
  const [preview, setPreview] = useState<(LeechSplitPreview & { entry: number }) | null>(null);
  const [splitError, setSplitError] = useState("");
  const [splitBusy, setSplitBusy] = useState(false);
  const [suspendParent, setSuspendParent] = useState(false);
  const lang: "zh" | "en" = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
  const [inboxOverview, setInboxOverview] = useState<CardInboxOverviewResponse | null>(null);
  const [leechBusyId, setLeechBusyId] = useState<number | null>(null);
  const [batchLeechBusy, setBatchLeechBusy] = useState(false);
  const [triageOpen, setTriageOpen] = useState(false);
  const [examDate, setExamDate] = useState(() => initialExamDate);
  const [dailyMinutes, setDailyMinutes] = useState(30);
  const [triage, setTriage] = useState<ExamTriageResponse | null>(null);
  const [triageBusy, setTriageBusy] = useState(false);
  const [triageFailed, setTriageFailed] = useState(false);
  const [reloadPlan, setReloadPlan] = useState(0);
  const [actionBusy, setActionBusy] = useState(false);

  // Unify exam date source on backend study-target (+ initialExamDate prop), zero localStorage prefs.
  useEffect(() => {
    if (initialExamDate) {
      setExamDate(initialExamDate);
      return;
    }
    let alive = true;
    void Promise.resolve(getPracticeStudyTarget())
      .then((target) => {
        if (alive && target && typeof target.exam_date === "string" && target.exam_date) {
          setExamDate(target.exam_date);
        }
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [initialExamDate]);

  const handleExamDateChange = useCallback(
    (nextDate: string) => {
      setExamDate(nextDate);
      const trimmed = nextDate.trim();
      if (trimmed === "" || /^\d{4}-\d{2}-\d{2}$/.test(trimmed)) {
        void Promise.resolve(
          updatePracticeStudyTarget({ exam_date: trimmed || "" }),
        )
          .then(() => {
            onChanged?.();
          })
          .catch(() => {});
      }
    },
    [onChanged],
  );

  const handleDailyMinutesChange = useCallback((nextMinutes: number) => {
    setDailyMinutes(nextMinutes);
  }, []);

  const loadOverview = useCallback(async () => {
    try {
      const data = await fetchCardInboxOverview(25, lang);
      setInboxOverview(data);
    } catch {
      // Quiet fallback in isolated tests
    }
  }, [lang]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  // R84.1 Zero-Click Exam Watchdog: when examDate is known, silently simulate 0-token FSRS-6
  // workload on mount so impending overload surfaces as a 1-click Rescue Strip without 4 manual clicks.
  useEffect(() => {
    // A date, scope or budget change invalidates the old plan immediately.
    // Manual retries use the same effect so late responses cannot win.
    setTriage(null);
    setTriageFailed(false);
    setTriageBusy(Boolean(examDate.trim()));
    if (!examDate.trim()) return;
    let alive = true;
    void analyzeExamTriage({
      exam_date: examDate.trim(),
      daily_minutes: dailyMinutes,
      language: lang,
      ...(subjectId ? { subject_id: subjectId } : {}),
      ...(moduleId ? { module_id: moduleId } : {}),
    } as Parameters<typeof analyzeExamTriage>[0])
      .then((res) => {
        if (alive) setTriage(res);
      })
      .catch(() => {
        if (alive) setTriageFailed(true);
      })
      .finally(() => {
        if (alive) setTriageBusy(false);
      });
    return () => {
      alive = false;
    };
  }, [dailyMinutes, examDate, lang, moduleId, reloadPlan, subjectId]);

  const handleBatchSuspendLeeches = async () => {
    const items = inboxOverview?.leeches || [];
    if (!items.length || batchLeechBusy) return;
    setBatchLeechBusy(true);
    try {
      await Promise.allSettled(items.map((item) => suspendLeechCard(item.entry_id)));
      notify(t("r84.leech.batchSuspendedNotice", { count: items.length }), { tone: "success" });
      await loadOverview();
      onChanged?.();
    } finally {
      setBatchLeechBusy(false);
    }
  };

  const handleOneClickExamRescue = async () => {
    if (!examDate.trim() || actionBusy) return;
    setActionBusy(true);
    try {
      const stopRes = await applyExamBleedingStop({
        exam_date: examDate.trim(),
        daily_minutes: dailyMinutes,
        ...(subjectId ? { subject_id: subjectId } : {}),
        ...(moduleId ? { module_id: moduleId } : {}),
      } as Parameters<typeof applyExamBleedingStop>[0]);
      notify(
        t("r82.examTriage.stopBleedingApplied", {
          dr: Math.round(stopRes.recommended_desired_retention * 100),
        }),
        { tone: "success" },
      );
      const cramRes = await buildExamCramQueue({
        exam_date: examDate.trim(),
        limit: triage?.workload.focus_cram_limit || 30,
        ...(subjectId ? { subject_id: subjectId } : {}),
        ...(moduleId ? { module_id: moduleId } : {}),
      } as Parameters<typeof buildExamCramQueue>[0]);
      onChanged?.();
      if (cramRes.entry_ids.length) {
        onStartCramSession?.(cramRes.entry_ids);
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), { tone: "error" });
    } finally {
      setActionBusy(false);
    }
  };

  const handleSuspendLeech = async (entryId: number) => {
    setLeechBusyId(entryId);
    try {
      await suspendLeechCard(entryId);
      notify(t("r82.leech.suspendedNotice"), { tone: "success" });
      await loadOverview();
      onChanged?.();
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), { tone: "error" });
    } finally {
      setLeechBusyId(null);
    }
  };

  const handleStopBleeding = async () => {
    if (!examDate.trim() || actionBusy) return;
    setActionBusy(true);
    try {
      const res = await applyExamBleedingStop({
        exam_date: examDate.trim(),
        daily_minutes: dailyMinutes,
        ...(subjectId ? { subject_id: subjectId } : {}),
        ...(moduleId ? { module_id: moduleId } : {}),
      } as Parameters<typeof applyExamBleedingStop>[0]);
      notify(
        t("r82.examTriage.stopBleedingApplied", {
          dr: Math.round(res.recommended_desired_retention * 100),
        }),
        { tone: "success" },
      );
      setReloadPlan((n) => n + 1);
      onChanged?.();
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), { tone: "error" });
    } finally {
      setActionBusy(false);
    }
  };

  const handleLaunchCram = async () => {
    if (!examDate.trim() || actionBusy) return;
    setActionBusy(true);
    try {
      const res = await buildExamCramQueue({
        exam_date: examDate.trim(),
        limit: triage?.workload.focus_cram_limit || 30,
        ...(subjectId ? { subject_id: subjectId } : {}),
        ...(moduleId ? { module_id: moduleId } : {}),
      } as Parameters<typeof buildExamCramQueue>[0]);
      if (!res.entry_ids.length) {
        notify(t("r82.examTriage.noHighRiskCards"), { tone: "info" });
        return;
      }
      onStartCramSession?.(res.entry_ids);
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), { tone: "error" });
    } finally {
      setActionBusy(false);
    }
  };

  const hasExamDate = Boolean(examDate.trim());
  const reviewed = triage?.reviewed_card_count;
  const hasPractice = Boolean(triage && triage.workload.focus_cram_limit > 0);
  const hasOverload = Boolean(triage && triage.workload.overload_ratio > 1.25);
  const hasInboxAlerts = Boolean(
    inboxOverview && (inboxOverview.over_daily_soft_cap || inboxOverview.leech_count > 0),
  );

  // Stay completely silent when no exam date is configured and there are no leeches or overload alerts.
  if (!hasExamDate && !hasOverload && !hasInboxAlerts) {
    return null;
  }

  return (
    <div className="space-y-3" data-testid="r82-triage-and-leech-panel">
      {/* R84.1 Zero-Click Exam Overload Auto-Rescue Strip (surfaces automatically ONLY when overload > 1.25x) */}
      {triage && triage.workload.overload_ratio > 1.25 && (
        <SemanticCallout
          tone="danger"
          data-testid="exam-triage-auto-rescue-banner"
          title={t("r84.examTriage.autoRescueHeadline", {
            days: triage.days_left,
            ratio: triage.workload.overload_ratio.toFixed(1),
          })}
          action={
            <button
              type="button"
              data-testid="exam-triage-oneclick-rescue-btn"
              disabled={actionBusy}
              onClick={() => void handleOneClickExamRescue()}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--destructive)] px-3 py-1.5 text-[12.5px] font-semibold text-[var(--destructive-foreground)] hover:opacity-90 disabled:opacity-50"
            >
              {actionBusy ? <Loader2 size={12} className="animate-spin" /> : <Zap size={12} />}
              {t("r84.examTriage.oneClickRescueBtn")}
            </button>
          }
        >
          <p className="text-[12.5px]">
            {t("r84.examTriage.autoRescueSub", { count: triage.counts.high_risk_total })}
          </p>
        </SemanticCallout>
      )}

      {/* Soft Daily Cap Banner & Leech Sweeper */}
      {inboxOverview && (inboxOverview.over_daily_soft_cap || inboxOverview.leech_count > 0) && (
        <div className="space-y-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4">
          {inboxOverview.over_daily_soft_cap && (
            <SemanticCallout tone="warning" data-testid="inbox-soft-cap-advisory">
              {inboxOverview.advisory}
            </SemanticCallout>
          )}

          {inboxOverview.leech_count > 0 && (
            <div data-testid="leech-sweeper-section" className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-[13px] font-semibold">
                  <Flame size={14} className="text-[var(--danger-text)]" />
                  <span>{t("r82.leech.title", { count: inboxOverview.leech_count })}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-[12.5px] text-[var(--muted-foreground)]">
                    {t("r82.leech.subtitle")}
                  </span>
                  {inboxOverview.leech_count >= 2 && (
                    <button
                      type="button"
                      data-testid="leech-batch-suspend-btn"
                      disabled={batchLeechBusy}
                      onClick={() => void handleBatchSuspendLeeches()}
                      className="inline-flex items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12.5px] font-medium hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
                    >
                      {batchLeechBusy ? <Loader2 size={10} className="animate-spin" /> : <PauseCircle size={10} />}
                      {t("r84.leech.batchSuspendBtn")}
                    </button>
                  )}
                </div>
              </div>
              <div className="space-y-1.5">
                {splitError && <p role="alert">{splitError}</p>}
                {inboxOverview.leeches.slice(0, 4).map((item) => (
                  <div
                    key={item.entry_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[13px]"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium">
                        <InlineMathText text={item.question} inlineDisplayMath />
                      </p>
                      <p className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                        {t("r82.leech.lapsesBadge", { count: item.lapses })}
                      </p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        data-testid={`leech-suspend-${item.entry_id}`}
                        disabled={leechBusyId === item.entry_id}
                        onClick={() => void handleSuspendLeech(item.entry_id)}
                        className="inline-flex items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] px-2.5 py-1 text-[12.5px] font-medium text-[var(--muted-foreground)] hover:bg-[var(--muted)] disabled:opacity-50"
                      >
                        <PauseCircle size={11} />
                        {t("r82.leech.suspendAction")}
                      </button>
                      <button type="button" disabled={splitBusy} onClick={async () => {
                        setSplitBusy(true); setSplitError(""); setPreview(null); setSuspendParent(false);
                        try {
                          const result = await splitLeechCard(item.entry_id, lang);
                          if (result.status === "preview") setPreview({ ...result, entry: item.entry_id });
                          else setSplitError(t(practiceModelErrorMessage(result.status)));
                        } catch (err) { setSplitError(String(err)); } finally { setSplitBusy(false); }
                      }}>{lang === "zh" ? t("reviewWorkbench.triage.previewSplitBtn") : t("Preview split")}</button>
                      {preview?.entry === item.entry_id && <div className="space-y-2">
                        <ol>{preview.cards?.map(card => <li key={card.question}><InlineMathText text={card.question} inlineDisplayMath /> · <InlineMathText text={card.answer} inlineDisplayMath /></li>)}</ol>
                        <label><input type="checkbox" checked={suspendParent} onChange={e => setSuspendParent(e.target.checked)} /> {lang === "zh" ? t("reviewWorkbench.triage.suspendOriginalLabel") : t("Suspend original")}</label>
                        <button type="button" disabled={splitBusy} onClick={async () => {
                          if (!preview.preview_token) return;
                          setSplitBusy(true); setSplitError("");
                          try {
                            await commitLeechSplit(item.entry_id, preview.preview_token, suspendParent);
                            setPreview(null); await loadOverview(); onChanged?.();
                          } catch (err) { setSplitError(String(err)); } finally { setSplitBusy(false); }
                        }}>{lang === "zh" ? t("reviewWorkbench.triage.confirmStageBtn") : t("Confirm and stage cards")}</button>
                        <button type="button" onClick={() => setPreview(null)}>{t("Cancel")}</button>
                      </div>}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* 0-Token Exam / Deadline FSRS-6 Triage Drawer — shown only when an exam date is set */}
      {hasExamDate && (
      <div className="rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)]">
        <button
          type="button"
          data-testid="exam-triage-toggle"
          aria-expanded={triageOpen}
          onClick={() => setTriageOpen((o) => !o)}
          className="flex w-full items-center justify-between px-4 py-3 text-left"
        >
          <div className="flex items-center gap-2">
            <CalendarClock size={15} className="text-[var(--primary)]" />
            <div>
              <p className="text-[13px] font-semibold">{t("r82.examTriage.title")}</p>
              <p className="text-[12.5px] text-[var(--muted-foreground)]">
                {t("r82.examTriage.subtitle")}
              </p>
            </div>
          </div>
          {triageOpen ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
        </button>

        {triageOpen && (
          <div className="space-y-3 border-t border-[var(--border)] px-4 py-3.5 text-[13px]">
            <div className="flex flex-wrap items-end gap-2.5">
              <div>
                <label className="mb-1 block text-[12.5px] text-[var(--muted-foreground)]">
                  {t("r82.examTriage.dateLabel")}
                </label>
                <input
                  type="date"
                  data-testid="exam-triage-date-input"
                  aria-label={t("r82.examTriage.dateLabel")}
                  value={examDate}
                  onChange={(e) => handleExamDateChange(e.target.value)}
                  className="rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[12.5px]"
                />
              </div>
              <div>
                <label className="mb-1 block text-[12.5px] text-[var(--muted-foreground)]">
                  {t("r82.examTriage.minutesLabel")}
                </label>
                <input
                  type="number"
                  min={5}
                  max={360}
                  aria-label={t("r82.examTriage.minutesLabel")}
                  value={dailyMinutes}
                  onChange={(e) =>
                    handleDailyMinutesChange(
                      Math.max(5, Math.min(360, Number(e.target.value) || 30)),
                    )
                  }
                  className="w-24 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[12.5px] tabular-nums"
                />
              </div>
              <button
                type="button"
                data-testid="exam-triage-run-btn"
                disabled={!examDate.trim() || triageBusy}
                onClick={() => setReloadPlan((n) => n + 1)}
                className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 py-1.5 text-[12.5px] font-semibold text-[var(--primary-foreground)] hover:opacity-90 disabled:opacity-50"
              >
                {triageBusy && <Loader2 size={12} className="animate-spin" />}
                {t("r82.examTriage.simulateBtn")}
              </button>
            </div>

            {triageFailed && (
              <p role="alert" data-testid="exam-triage-error" className="text-[var(--danger-text)]">
                {t("r82.examTriage.loadError")}
              </p>
            )}
            {triage && (
              <div data-testid="exam-triage-result" className="space-y-3 pt-1">
                {triage.total_active_cards === 0 ? (
                  <p data-testid="exam-triage-empty" className="text-[var(--muted-foreground)]">
                    {t("r82.examTriage.noCards")}
                  </p>
                ) : (
                  <>
                    <div className="grid grid-cols-3 gap-2">
                      <div className="rounded-[var(--dt-radius-lg)] border border-primary/25 bg-primary/5 p-2.5">
                        <div className="text-[12.5px] text-[var(--foreground)]">
                          {t("r82.examTriage.criticalBucket")}
                        </div>
                        <div className="mt-0.5 text-[16px] font-bold tabular-nums text-[var(--foreground)]">
                          {triage.counts.critical}
                        </div>
                      </div>
                      <div className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-muted/40 p-2.5">
                        <div className="text-[12.5px] text-[var(--foreground)]">
                          {t("r82.examTriage.atRiskBucket")}
                        </div>
                        <div className="mt-0.5 text-[16px] font-bold tabular-nums text-[var(--foreground)]">
                          {triage.counts.at_risk}
                        </div>
                      </div>
                      <div className="rounded-[var(--dt-radius-lg)] border border-success/25 bg-success-surface p-2.5">
                        <div className="text-[12.5px] text-[var(--success-foreground)]">
                          {t("r82.examTriage.safeBucket")}
                        </div>
                        <div className="mt-0.5 text-[16px] font-bold tabular-nums text-[var(--success)]">
                          {triage.counts.safe}
                        </div>
                      </div>
                    </div>

                    <div className="space-y-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3 text-[13px] leading-relaxed">
                      {reviewed === 0 ? (
                        <p data-testid="exam-triage-first-study">{t("r82.examTriage.firstStudy")}</p>
                      ) : reviewed != null && triage.reviewed_exam_recall_pct != null ? (
                        <div data-testid="exam-triage-forecast">
                          <p className="font-medium tabular-nums">
                            {t("r82.examTriage.readinessSummary", {
                              reviewed,
                              pct: triage.reviewed_exam_recall_pct,
                            })}
                          </p>
                          {reviewed < triage.total_active_cards && (
                            <p className="text-[var(--muted-foreground)]">
                              {t("r82.examTriage.notEstimated", {
                                pending: triage.total_active_cards - reviewed,
                              })}
                            </p>
                          )}
                        </div>
                      ) : (
                        <p>{t("r82.examTriage.oldEstimate")}</p>
                      )}
                      {hasPractice ? (
                        <p className="tabular-nums text-[var(--muted-foreground)]">
                          {triage.workload.required_daily_minutes < 1
                            ? t("r82.examTriage.shortPractice", { days: triage.days_left })
                            : t("r82.examTriage.requiredMinutes", {
                                days: triage.days_left,
                                min: triage.workload.required_daily_minutes,
                              })}
                        </p>
                      ) : (
                        <p>{t("r82.examTriage.noHighRiskCards")}</p>
                      )}
                      {hasPractice && triage.actions.map((act) => (
                        <p key={act.id} className="text-[var(--muted-foreground)]">
                          <span className="mr-2 font-medium text-[var(--foreground)]">{act.label}</span>
                          {act.detail}
                        </p>
                      ))}
                    </div>

                    {hasPractice && (
                      <div className="flex flex-wrap gap-2">
                        {triage.workload.overloaded && (
                          <button
                            type="button"
                            data-testid="exam-triage-stop-bleeding-btn"
                            disabled={actionBusy}
                            onClick={() => void handleStopBleeding()}
                            className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[12.5px] font-medium hover:bg-[var(--muted)] disabled:opacity-50"
                          >
                            <ShieldCheck size={13} className="text-[var(--success)]" />
                            {t("r82.examTriage.stopBleedingBtn")}
                          </button>
                        )}
                        <button
                          type="button"
                          data-testid="exam-triage-launch-cram-btn"
                          disabled={actionBusy}
                          onClick={() => void handleLaunchCram()}
                          className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 py-1.5 text-[12.5px] font-semibold text-[var(--primary-foreground)] hover:opacity-90 disabled:opacity-50"
                        >
                          <Zap size={13} />
                          {t("r82.examTriage.launchCramBtn", { count: triage.workload.focus_cram_limit })}
                        </button>
                      </div>
                    )}
                  </>
                )}
              </div>
            )}
          </div>
        )}
      </div>
      )}
    </div>
  );
}
