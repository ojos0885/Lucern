"use client";

import { useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  disperseFsrsSiblings,
  getPracticeStudyTarget,
  remedyFsrsHardMisuse,
  scheduleFsrsBreak,
  undoFsrsHardMisuse,
  updateFsrsEasyDays,
  updatePracticeStudyTarget,
  type FsrsOperationResponse,
  type PersonalizedFsrsProfile,
} from "@/lib/practice-api";

const WEEKDAY_KEYS = [
  "reviewBento.weekday.mon",
  "reviewBento.weekday.tue",
  "reviewBento.weekday.wed",
  "reviewBento.weekday.thu",
  "reviewBento.weekday.fri",
  "reviewBento.weekday.sat",
  "reviewBento.weekday.sun",
] as const;

const DEFAULT_WEIGHTS = [1, 1, 1, 1, 1, 1, 1];

interface HardDriftInfo {
  detected?: boolean;
  severity?: string;
  hard_count?: number;
  recommended_window?: { start_ts?: number; end_ts?: number } | null;
  reason_zh?: string;
  reason_en?: string;
  latest_undoable_batch_id?: string | null;
}

function parseWeekdayWeights(profile: PersonalizedFsrsProfile | null): number[] {
  const raw = (profile?.easy_days as { weekday_weights?: unknown } | null | undefined)?.weekday_weights;
  if (Array.isArray(raw) && raw.length === 7) {
    return raw.map(v => {
      const n = Number(v);
      return Number.isFinite(n) && n >= 0 && n <= 1 ? n : 1;
    });
  }
  return [...DEFAULT_WEIGHTS];
}

function nextWeight(current: number): number {
  if (current >= 0.75) return 0.5;
  if (current >= 0.25) return 0;
  return 1;
}

function weightModeKey(weight: number): string {
  if (weight >= 0.75) return "fsrsAdvanced.easyDaysNormal";
  if (weight >= 0.25) return "fsrsAdvanced.easyDaysLight";
  return "fsrsAdvanced.easyDaysOff";
}

export function FsrsAdvancedSchedulingPanel({
  profile,
  workspaceId,
  onProfileChanged,
}: {
  profile: PersonalizedFsrsProfile | null;
  workspaceId?: string;
  onProfileChanged?: () => void;
}) {
  const { t, i18n } = useTranslation();
  const isZh = (i18n?.resolvedLanguage ?? i18n?.language ?? "zh").toLowerCase().startsWith("zh");

  const [open, setOpen] = useState(false);
  const [weights, setWeights] = useState<number[]>(() => parseWeekdayWeights(profile));
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [easyStatus, setEasyStatus] = useState("");
  const [easyError, setEasyError] = useState("");

  const [breakDays, setBreakDays] = useState(3);
  const [spreadDays, setSpreadDays] = useState(7);
  const [breakDirection, setBreakDirection] = useState<"advance" | "postpone">("advance");
  const [breakPreview, setBreakPreview] = useState<FsrsOperationResponse | null>(null);
  const [breakStatus, setBreakStatus] = useState("");
  const [breakError, setBreakError] = useState("");

  const [disperseStatus, setDisperseStatus] = useState("");
  const [disperseError, setDisperseError] = useState("");

  const [remedyPreview, setRemedyPreview] = useState<FsrsOperationResponse | null>(null);
  const [lastRemedyBatchId, setLastRemedyBatchId] = useState<string | null>(null);
  const [undoneBatchId, setUndoneBatchId] = useState<string | null>(null);
  const [remedyStatus, setRemedyStatus] = useState("");
  const [remedyError, setRemedyError] = useState("");
  const [targetRetentionState, setTargetRetentionState] = useState<{
    workspace: string;
    value: number;
  } | null>(null);
  const [maintenanceStatus, setMaintenanceStatus] = useState("");
  const [maintenanceError, setMaintenanceError] = useState("");

  useEffect(() => {
    setWeights(parseWeekdayWeights(profile));
  }, [profile]);

  const drift = (profile?.hard_misuse_drift ?? null) as HardDriftInfo | null;
  const persistedUndoBatchId =
    typeof drift?.latest_undoable_batch_id === "string" &&
    drift.latest_undoable_batch_id &&
    drift.latest_undoable_batch_id !== undoneBatchId
      ? drift.latest_undoable_batch_id
      : null;
  const effectiveUndoBatchId = lastRemedyBatchId ?? persistedUndoBatchId;
  const showHardRemedy = Boolean(drift?.detected) || Boolean(effectiveUndoBatchId);

  function toggleDayWeight(index: number) {
    setWeights(prev => {
      const next = [...prev];
      const candidate = nextWeight(next[index] ?? 1);
      next[index] = candidate;
      // Backend requires at least one weekday with load > 0.0
      if (next.every(w => w <= 0)) {
        next[index] = 1;
      }
      return next;
    });
    setEasyStatus("");
    setEasyError("");
  }

  async function runEasyDays(dryRun: boolean) {
    if (busyAction) return;
    setBusyAction(dryRun ? "easy-preview" : "easy-apply");
    setEasyError("");
    try {
      const res = await updateFsrsEasyDays(
        {
          weekday_weights: weights,
          apply_now: true,
          dry_run: dryRun,
        },
        workspaceId,
      );
      const applyResult = (res.apply_result ?? {}) as { rescheduled_count?: number };
      const count = Number(applyResult.rescheduled_count ?? res.rescheduled_count ?? 0);
      setEasyStatus(
        dryRun
          ? t("fsrsAdvanced.easyDaysPreviewResult", { count })
          : t("fsrsAdvanced.easyDaysAppliedResult", { count }),
      );
      if (!dryRun) onProfileChanged?.();
    } catch (err) {
      setEasyError(err instanceof Error ? err.message : t("fsrsAdvanced.actionFailed"));
    } finally {
      setBusyAction(null);
    }
  }

  async function runScheduleBreak(dryRun: boolean) {
    if (busyAction) return;
    const safeBreak = Math.max(1, Math.min(60, Math.round(breakDays || 1)));
    const safeSpread = Math.max(1, Math.min(60, Math.round(spreadDays || 1)));
    setBusyAction(dryRun ? "break-preview" : "break-apply");
    setBreakError("");
    try {
      const res = await scheduleFsrsBreak(
        {
          break_days: safeBreak,
          spread_days: safeSpread,
          direction: breakDirection,
          dry_run: dryRun,
        },
        workspaceId,
      );
      const count = Number(res.migrated_count ?? res.rescheduled_count ?? 0);
      if (dryRun) {
        setBreakPreview(res);
        setBreakStatus(t("fsrsAdvanced.breakPreviewResult", { count }));
      } else {
        setBreakPreview(null);
        setBreakStatus(t("fsrsAdvanced.breakAppliedResult", { count }));
        onProfileChanged?.();
      }
    } catch (err) {
      setBreakError(err instanceof Error ? err.message : t("fsrsAdvanced.actionFailed"));
    } finally {
      setBusyAction(null);
    }
  }

  async function runDisperseSiblings(dryRun: boolean) {
    if (busyAction) return;
    setBusyAction(dryRun ? "disperse-preview" : "disperse-apply");
    setDisperseError("");
    try {
      const res = await disperseFsrsSiblings({ dry_run: dryRun }, workspaceId);
      const groups = Number(res.groups_processed ?? 0);
      const moved = Number(res.moved_count ?? 0);
      setDisperseStatus(
        dryRun
          ? t("fsrsAdvanced.dispersePreviewResult", { groups, moved })
          : t("fsrsAdvanced.disperseAppliedResult", { groups, moved }),
      );
      if (!dryRun) onProfileChanged?.();
    } catch (err) {
      setDisperseError(err instanceof Error ? err.message : t("fsrsAdvanced.actionFailed"));
    } finally {
      setBusyAction(null);
    }
  }

  function resolveRemedyWindow(): { start_ts: number; end_ts: number } {
    const nowSec = Math.floor(Date.now() / 1000);
    const recStart = Number(drift?.recommended_window?.start_ts);
    const recEnd = Number(drift?.recommended_window?.end_ts);
    if (Number.isFinite(recStart) && Number.isFinite(recEnd) && recStart > 0 && recEnd >= recStart) {
      return { start_ts: recStart, end_ts: recEnd };
    }
    return { start_ts: nowSec - 30 * 86400, end_ts: nowSec };
  }

  async function runHardRemedy(dryRun: boolean) {
    if (busyAction) return;
    setBusyAction(dryRun ? "remedy-preview" : "remedy-apply");
    setRemedyError("");
    try {
      const { start_ts, end_ts } = resolveRemedyWindow();
      const res = await remedyFsrsHardMisuse(
        {
          start_ts,
          end_ts,
          dry_run: dryRun,
        },
        workspaceId,
      );
      const events = Number(res.affected_event_count ?? 0);
      const cards = Number(res.affected_card_count ?? 0);
      if (dryRun) {
        setRemedyPreview(res);
        setRemedyStatus(t("fsrsAdvanced.remedyPreviewResult", { events, cards }));
      } else {
        setRemedyPreview(null);
        setUndoneBatchId(null);
        if (typeof res.batch_id === "string" && res.batch_id) {
          setLastRemedyBatchId(res.batch_id);
        }
        setRemedyStatus(t("fsrsAdvanced.remedyAppliedResult", { events, cards }));
        onProfileChanged?.();
      }
    } catch (err) {
      setRemedyError(err instanceof Error ? err.message : t("fsrsAdvanced.actionFailed"));
    } finally {
      setBusyAction(null);
    }
  }

  async function runHardRemedyUndo() {
    if (busyAction) return;
    setBusyAction("remedy-undo");
    setRemedyError("");
    try {
      const targetBatchId = effectiveUndoBatchId;
      const res = await undoFsrsHardMisuse(
        targetBatchId ? { batch_id: targetBatchId } : {},
        workspaceId,
      );
      const restored = Number(res.restored_event_count ?? 0);
      if (res.ok) {
        if (targetBatchId) setUndoneBatchId(targetBatchId);
        setLastRemedyBatchId(null);
        setRemedyPreview(null);
        setRemedyStatus(t("fsrsAdvanced.remedyUndoneResult", { count: restored }));
        onProfileChanged?.();
      } else {
        setRemedyStatus(t("fsrsAdvanced.remedyNothingToUndo"));
      }
    } catch (err) {
      setRemedyError(err instanceof Error ? err.message : t("fsrsAdvanced.actionFailed"));
    } finally {
      setBusyAction(null);
    }
  }

  const scopeKey = workspaceId ?? "";
  const targetRetention =
    targetRetentionState?.workspace === scopeKey ? targetRetentionState.value : null;

  async function syncStudyTargetRetention() {
    try {
      const target = await getPracticeStudyTarget(workspaceId);
      const raw = (target as { desired_retention?: unknown } | null | undefined)?.desired_retention;
      if (typeof raw === "number" && Number.isFinite(raw)) {
        setTargetRetentionState({ workspace: scopeKey, value: raw });
      }
    } catch {
      // Non-blocking: default assumes standard 90% retention
    }
  }

  async function toggleLowMaintenanceMode(enable: boolean) {
    if (busyAction) return;
    setBusyAction("low-maintenance");
    setMaintenanceError("");
    try {
      if (enable) {
        await updatePracticeStudyTarget(
          { desired_retention: 0.75, new_cards_per_day: 0, exam_date: "" },
          workspaceId,
        );
        setTargetRetentionState({ workspace: scopeKey, value: 0.75 });
        setMaintenanceStatus(t("closedLoop.lowMaintenanceEnabledNotice"));
      } else {
        await updatePracticeStudyTarget(
          { desired_retention: 0.9, new_cards_per_day: 15 },
          workspaceId,
        );
        setTargetRetentionState({ workspace: scopeKey, value: 0.9 });
        setMaintenanceStatus(t("closedLoop.lowMaintenanceRestoredNotice"));
      }
      onProfileChanged?.();
    } catch (err) {
      setMaintenanceError(
        err instanceof Error ? err.message : t("closedLoop.lowMaintenanceActionFailed"),
      );
    } finally {
      setBusyAction(null);
    }
  }

  const isLowMaintenanceActive = typeof targetRetention === "number" && targetRetention <= 0.78;

  return (
    <div className="border-t border-border px-5 py-3">
      <details
        data-testid="fsrs-advanced-scheduling-drawer"
        open={open}
        onToggle={e => {
          const nextOpen = e.currentTarget.open;
          setOpen(nextOpen);
          if (nextOpen && targetRetention === null) {
            void syncStudyTargetRetention();
          }
        }}
        className="group/fsrs rounded-xl border border-border bg-card"
      >
        <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3.5 py-2.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground">
          <span>{t("fsrsAdvanced.drawerTitle")}</span>
          <ChevronDown
            size={14}
            className="shrink-0 transition-transform group-open/fsrs:rotate-180"
            aria-hidden="true"
          />
        </summary>

        {open && (
        <div className="space-y-3 border-t border-border p-3.5 text-xs">
          {/* 1. Easy Days */}
          <div
            data-testid="fsrs-easy-days-section"
            className="space-y-2 rounded-lg border border-border bg-background p-3"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-semibold text-foreground">{t("fsrsAdvanced.easyDaysTitle")}</span>
              <span className="text-muted-foreground">{t("fsrsAdvanced.easyDaysHint")}</span>
            </div>
            <div className="grid grid-cols-7 gap-1.5" role="group" aria-label={t("fsrsAdvanced.easyDaysTitle")}>
              {WEEKDAY_KEYS.map((dayKey, idx) => {
                const w = weights[idx] ?? 1;
                const modeLabel = t(weightModeKey(w));
                const isReduced = w < 0.75;
                return (
                  <button
                    key={dayKey}
                    type="button"
                    data-testid={`fsrs-easy-day-${idx}`}
                    aria-pressed={isReduced}
                    onClick={() => toggleDayWeight(idx)}
                    className={`flex flex-col items-center rounded-lg border px-1.5 py-1.5 text-xs transition-colors ${
                      isReduced
                        ? "border-primary bg-muted font-medium text-foreground"
                        : "border-border bg-card text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    <span>{t(dayKey)}</span>
                    <span className="mt-0.5 tabular-nums">{modeLabel}</span>
                  </button>
                );
              })}
            </div>
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button
                type="button"
                data-testid="fsrs-easy-days-preview-btn"
                disabled={busyAction !== null}
                onClick={() => void runEasyDays(true)}
                className="rounded-lg border border-border bg-card px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:bg-muted disabled:opacity-50"
              >
                {t("fsrsAdvanced.previewBtn")}
              </button>
              <button
                type="button"
                data-testid="fsrs-easy-days-apply-btn"
                disabled={busyAction !== null}
                onClick={() => void runEasyDays(false)}
                className="rounded-lg bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground transition-colors hover:opacity-90 disabled:opacity-50"
              >
                {t("fsrsAdvanced.applyBtn")}
              </button>
              {easyStatus && (
                <span data-testid="fsrs-easy-days-status" className="text-muted-foreground">
                  {easyStatus}
                </span>
              )}
              {easyError && (
                <span role="alert" className="text-destructive">
                  {easyError}
                </span>
              )}
            </div>
          </div>

          {/* 2. Schedule Break */}
          <div
            data-testid="fsrs-schedule-break-section"
            className="space-y-2 rounded-lg border border-border bg-background p-3"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-semibold text-foreground">{t("fsrsAdvanced.breakTitle")}</span>
              <span className="text-muted-foreground">{t("fsrsAdvanced.breakHint")}</span>
            </div>
            <div className="flex flex-wrap items-center gap-2.5">
              <label className="inline-flex items-center gap-1.5 text-muted-foreground">
                <span>{t("fsrsAdvanced.breakDaysLabel")}</span>
                <input
                  type="number"
                  min={1}
                  max={60}
                  data-testid="fsrs-break-days-input"
                  value={breakDays}
                  onChange={e => {
                    setBreakDays(Number(e.target.value));
                    setBreakPreview(null);
                  }}
                  className="h-8 w-16 rounded-md border border-border bg-card px-2 text-xs tabular-nums text-foreground"
                />
              </label>
              <label className="inline-flex items-center gap-1.5 text-muted-foreground">
                <span>{t("fsrsAdvanced.spreadDaysLabel")}</span>
                <input
                  type="number"
                  min={1}
                  max={60}
                  data-testid="fsrs-spread-days-input"
                  value={spreadDays}
                  onChange={e => {
                    setSpreadDays(Number(e.target.value));
                    setBreakPreview(null);
                  }}
                  className="h-8 w-16 rounded-md border border-border bg-card px-2 text-xs tabular-nums text-foreground"
                />
              </label>
              <select
                aria-label={t("fsrsAdvanced.breakDirectionLabel")}
                data-testid="fsrs-break-direction-select"
                value={breakDirection}
                onChange={e => {
                  setBreakDirection(e.target.value as "advance" | "postpone");
                  setBreakPreview(null);
                }}
                className="h-8 rounded-md border border-border bg-card px-2 text-xs text-foreground"
              >
                <option value="advance">{t("fsrsAdvanced.breakAdvance")}</option>
                <option value="postpone">{t("fsrsAdvanced.breakPostpone")}</option>
              </select>
            </div>
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button
                type="button"
                data-testid="fsrs-break-preview-btn"
                disabled={busyAction !== null}
                onClick={() => void runScheduleBreak(true)}
                className="rounded-lg border border-border bg-card px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:bg-muted disabled:opacity-50"
              >
                {t("fsrsAdvanced.previewBtn")}
              </button>
              <button
                type="button"
                data-testid="fsrs-break-apply-btn"
                disabled={busyAction !== null || !breakPreview}
                onClick={() => void runScheduleBreak(false)}
                className="rounded-lg bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground transition-colors hover:opacity-90 disabled:opacity-50"
              >
                {t("fsrsAdvanced.confirmApplyBtn")}
              </button>
              {breakStatus && (
                <span data-testid="fsrs-break-status" className="text-muted-foreground">
                  {breakStatus}
                </span>
              )}
              {breakError && (
                <span role="alert" className="text-destructive">
                  {breakError}
                </span>
              )}
            </div>
          </div>

          {/* 3. Disperse Siblings */}
          <div
            data-testid="fsrs-disperse-siblings-section"
            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-background p-3"
          >
            <div className="space-y-0.5">
              <div className="font-semibold text-foreground">{t("fsrsAdvanced.disperseTitle")}</div>
              <div className="text-muted-foreground">
                {disperseStatus || t("fsrsAdvanced.disperseHint")}
              </div>
              {disperseError && (
                <div role="alert" className="text-destructive">
                  {disperseError}
                </div>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="fsrs-disperse-preview-btn"
                disabled={busyAction !== null}
                onClick={() => void runDisperseSiblings(true)}
                className="rounded-lg border border-border bg-card px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:bg-muted disabled:opacity-50"
              >
                {t("fsrsAdvanced.previewBtn")}
              </button>
              <button
                type="button"
                data-testid="fsrs-disperse-apply-btn"
                disabled={busyAction !== null}
                onClick={() => void runDisperseSiblings(false)}
                className="rounded-lg bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground transition-colors hover:opacity-90 disabled:opacity-50"
              >
                {t("fsrsAdvanced.applyBtn")}
              </button>
            </div>
          </div>

          {/* 4. Reversible Hard-Misuse Remedy (only shown when drift detected or after remedy applied) */}
          {showHardRemedy && (
            <div
              data-testid="fsrs-hard-remedy-section"
              className="space-y-2 rounded-lg border border-border bg-muted p-3"
            >
              <div className="font-semibold text-foreground">{t("fsrsAdvanced.remedyTitle")}</div>
              <p className="text-muted-foreground">
                {drift?.detected
                  ? (isZh ? drift?.reason_zh : drift?.reason_en) || t("fsrsAdvanced.remedyFallbackReason")
                  : t("fsrsAdvanced.remedyUndoAvailableHint")}
              </p>
              <div className="flex flex-wrap items-center gap-2">
                {drift?.detected && (
                  <>
                    <button
                      type="button"
                      data-testid="fsrs-hard-remedy-preview-btn"
                      disabled={busyAction !== null}
                      onClick={() => void runHardRemedy(true)}
                      className="rounded-lg border border-border bg-card px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:bg-background disabled:opacity-50"
                    >
                      {t("fsrsAdvanced.previewBtn")}
                    </button>
                    <button
                      type="button"
                      data-testid="fsrs-hard-remedy-apply-btn"
                      disabled={busyAction !== null || !remedyPreview}
                      onClick={() => void runHardRemedy(false)}
                      className="rounded-lg bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground transition-colors hover:opacity-90 disabled:opacity-50"
                    >
                      {t("fsrsAdvanced.remedyApplyBtn")}
                    </button>
                  </>
                )}
                {effectiveUndoBatchId && (
                  <button
                    type="button"
                    data-testid="fsrs-hard-remedy-undo-btn"
                    disabled={busyAction !== null}
                    onClick={() => void runHardRemedyUndo()}
                    className="rounded-lg border border-border bg-card px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:bg-background disabled:opacity-50"
                  >
                    {t("fsrsAdvanced.remedyUndoBtn")}
                  </button>
                )}
                {remedyStatus && (
                  <span data-testid="fsrs-hard-remedy-status" className="text-muted-foreground">
                    {remedyStatus}
                  </span>
                )}
                {remedyError && (
                  <span role="alert" className="text-destructive">
                    {remedyError}
                  </span>
                )}
              </div>
            </div>
          )}

          {/* 5. Post-Exam Low-Maintenance Mode (90% <-> 75%) */}
          <div
            data-testid="fsrs-low-maintenance-section"
            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-background p-3"
          >
            <div className="min-w-0 flex-1 space-y-0.5">
              <div className="font-semibold text-foreground">{t("fsrsAdvanced.lowMaintenanceTitle")}</div>
              <div className="text-muted-foreground">
                {maintenanceStatus || t("fsrsAdvanced.lowMaintenanceHint")}
              </div>
              {maintenanceError && (
                <div role="alert" className="text-destructive">
                  {maintenanceError}
                </div>
              )}
            </div>
            <button
              type="button"
              data-testid="fsrs-low-maintenance-toggle-btn"
              disabled={busyAction !== null}
              onClick={() => void toggleLowMaintenanceMode(!isLowMaintenanceActive)}
              className="shrink-0 rounded-lg border border-border bg-card px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:bg-muted disabled:opacity-50"
            >
              {isLowMaintenanceActive
                ? t("closedLoop.lowMaintenanceRestoreBtn")
                : t("closedLoop.lowMaintenanceEnterBtn")}
            </button>
          </div>
        </div>
        )}
      </details>
    </div>
  );
}
