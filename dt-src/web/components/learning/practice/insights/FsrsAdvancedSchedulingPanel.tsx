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
const DEFAULT_RESTORE_NEW_CARDS = 15;
const SAFE_INTERVAL_MIN_DAYS = 1;
const SAFE_INTERVAL_ABS_MAX_DAYS = 365;
const SAFE_INTERVAL_SCALE_UP = 3;
const SAFE_INTERVAL_UPWARD_FLOOR_DAYS = 14;

export interface SafeIntervalNudgeResult {
  cardId?: string | number;
  previousDays: number;
  requestedDays: number;
  appliedDays: number;
  safeMinDays: number;
  safeMaxDays: number;
  clamped: boolean;
  clampReason: "below_safe_min" | "above_safe_max" | null;
}

export function clampSafeIntervalDays(
  requestedDays: number,
  currentIntervalDays: number,
): SafeIntervalNudgeResult {
  const safeCurrent =
    Number.isFinite(currentIntervalDays) && currentIntervalDays > 0
      ? Math.round(Math.max(SAFE_INTERVAL_MIN_DAYS, currentIntervalDays) * 100) / 100
      : 10;
  const safeMinDays = SAFE_INTERVAL_MIN_DAYS;
  const relativeCap = Math.max(
    SAFE_INTERVAL_UPWARD_FLOOR_DAYS,
    Math.round(safeCurrent * SAFE_INTERVAL_SCALE_UP * 100) / 100,
  );
  const safeMaxDays = Math.min(SAFE_INTERVAL_ABS_MAX_DAYS, relativeCap);
  if (Number.isNaN(requestedDays)) {
    return {
      previousDays: safeCurrent,
      requestedDays: safeCurrent,
      appliedDays: safeCurrent,
      safeMinDays,
      safeMaxDays,
      clamped: false,
      clampReason: null,
    };
  }
  const raw = requestedDays;
  if (raw < safeMinDays) {
    return {
      previousDays: safeCurrent,
      requestedDays: Number.isFinite(raw) ? raw : safeMinDays,
      appliedDays: safeMinDays,
      safeMinDays,
      safeMaxDays,
      clamped: true,
      clampReason: "below_safe_min",
    };
  }
  if (raw > safeMaxDays) {
    return {
      previousDays: safeCurrent,
      requestedDays: Number.isFinite(raw) ? raw : safeMaxDays,
      appliedDays: safeMaxDays,
      safeMinDays,
      safeMaxDays,
      clamped: true,
      clampReason: "above_safe_max",
    };
  }
  return {
    previousDays: safeCurrent,
    requestedDays: raw,
    appliedDays: Math.round(raw * 100) / 100,
    safeMinDays,
    safeMaxDays,
    clamped: false,
    clampReason: null,
  };
}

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
  overdueCount = 0,
  daysSinceLastReview = null,
  activeCardId,
  activeCardIntervalDays = 10,
  activeCardStability,
  activeCardDifficulty,
  onApplyGentleRecovery,
  onTogglePauseNewCards,
  onNudgeCardInterval,
}: {
  profile: PersonalizedFsrsProfile | null;
  workspaceId?: string;
  onProfileChanged?: () => void;
  overdueCount?: number;
  daysSinceLastReview?: number | null;
  activeCardId?: string | number;
  activeCardIntervalDays?: number;
  activeCardStability?: number;
  activeCardDifficulty?: number;
  onApplyGentleRecovery?: (opts: {
    dailyCap: number;
    spreadDays: number;
    active: boolean;
  }) => void | Promise<void>;
  onTogglePauseNewCards?: (
    paused: boolean,
    restoredNewCardsPerDay: number,
  ) => void | Promise<void>;
  onNudgeCardInterval?: (result: SafeIntervalNudgeResult) => void | Promise<void>;
}) {
  const { t, i18n } = useTranslation();
  const isZh = (i18n?.resolvedLanguage ?? i18n?.language ?? "zh").toLowerCase().startsWith("zh");
  const isEn = !isZh;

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

  // Boost #7C: Pre-exam stop-bleeding (pause new cards), gentle recovery & safe single-card interval nudge
  const [newCardsPaused, setNewCardsPaused] = useState(false);
  const [rememberedNewCards, setRememberedNewCards] = useState(DEFAULT_RESTORE_NEW_CARDS);
  const [pauseNewStatus, setPauseNewStatus] = useState("");
  const [pauseNewError, setPauseNewError] = useState("");

  const [recoveryDailyCap, setRecoveryDailyCap] = useState(15);
  const [recoverySpreadDays, setRecoverySpreadDays] = useState(5);
  const [recoveryActive, setRecoveryActive] = useState(false);
  const [recoveryStatus, setRecoveryStatus] = useState("");
  const [recoveryError, setRecoveryError] = useState("");

  const cardNudgeScopeKey = `${activeCardId ?? ""}:${activeCardIntervalDays}`;
  const safeDefaultInterval =
    Number.isFinite(activeCardIntervalDays) && activeCardIntervalDays > 0
      ? Math.round(Math.max(SAFE_INTERVAL_MIN_DAYS, activeCardIntervalDays) * 100) / 100
      : 10;
  const defaultNudgeText = String(safeDefaultInterval);
  const [nudgeDraftState, setNudgeDraftState] = useState<{
    scope: string;
    text: string;
    status: string;
    error: string;
  }>(() => ({
    scope: cardNudgeScopeKey,
    text: defaultNudgeText,
    status: "",
    error: "",
  }));

  const nudgeInputText =
    nudgeDraftState.scope === cardNudgeScopeKey ? nudgeDraftState.text : defaultNudgeText;
  const nudgeStatus =
    nudgeDraftState.scope === cardNudgeScopeKey ? nudgeDraftState.status : "";
  const nudgeError =
    nudgeDraftState.scope === cardNudgeScopeKey ? nudgeDraftState.error : "";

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
      const rawNew = (target as { new_cards_per_day?: unknown } | null | undefined)?.new_cards_per_day;
      if (typeof rawNew === "number" && Number.isFinite(rawNew)) {
        if (rawNew <= 0) {
          setNewCardsPaused(true);
        } else {
          setNewCardsPaused(false);
          setRememberedNewCards(Math.max(1, Math.min(100, Math.round(rawNew))));
        }
      }
    } catch {
      // Non-blocking: default assumes standard 90% retention
    }
  }

  async function togglePauseNewCards(nextPaused: boolean) {
    if (busyAction) return;
    setBusyAction("pause-new-cards");
    setPauseNewError("");
    const restoreQuota = Math.max(1, Math.min(100, Math.round(rememberedNewCards || DEFAULT_RESTORE_NEW_CARDS)));
    try {
      if (onTogglePauseNewCards) {
        await onTogglePauseNewCards(nextPaused, restoreQuota);
      } else {
        await updatePracticeStudyTarget(
          { new_cards_per_day: nextPaused ? 0 : restoreQuota },
          workspaceId,
        );
      }
      setNewCardsPaused(nextPaused);
      setPauseNewStatus(
        nextPaused
          ? t("boost7c.fsrs.pauseNewEnabledNotice", {
              defaultValue: isEn
                ? "Pre-exam stop-bleeding active: new cards paused (0/day) so you can clear due reviews first."
                : "考前止血已开启：新卡已暂停（每日 0 张），专注清理到期旧债。",
            })
          : t("boost7c.fsrs.pauseNewResumedNotice", {
              count: restoreQuota,
              defaultValue: isEn
                ? `New-card intake resumed (${restoreQuota}/day).`
                : `已恢复每日新卡导入（每日 ${restoreQuota} 张）。`,
            }),
      );
      onProfileChanged?.();
    } catch (err) {
      setPauseNewError(err instanceof Error ? err.message : t("fsrsAdvanced.actionFailed"));
    } finally {
      setBusyAction(null);
    }
  }

  async function toggleGentleRecovery() {
    if (busyAction) return;
    const safeCap = Math.max(5, Math.min(30, Math.round(recoveryDailyCap || 15)));
    const safeSpread = Math.max(2, Math.min(14, Math.round(recoverySpreadDays || 5)));
    const nextActive = !recoveryActive;
    setBusyAction("gentle-recovery");
    setRecoveryError("");
    try {
      await onApplyGentleRecovery?.({
        dailyCap: safeCap,
        spreadDays: safeSpread,
        active: nextActive,
      });
      setRecoveryDailyCap(safeCap);
      setRecoverySpreadDays(safeSpread);
      setRecoveryActive(nextActive);
      setRecoveryStatus(
        nextActive
          ? t("boost7c.fsrs.recoveryEnabledNotice", {
              cap: safeCap,
              days: safeSpread,
              defaultValue: isEn
                ? `Gentle recovery active: up to ${safeCap} urgent cards today, rest spread over ${safeSpread} days (memory stability and difficulty stay intact).`
                : `护肝归队已开启：今日上限 ${safeCap} 张核心旧卡，其余平滑顺延至未来 ${safeSpread} 天（原有记忆稳定度与难度不变）。`,
            })
          : t("boost7c.fsrs.recoveryDisabledNotice", {
              defaultValue: isEn
                ? "Gentle recovery paused; normal daily scheduling restored."
                : "已暂停护肝归队，恢复常规日程调度。",
            }),
      );
      if (nextActive) onProfileChanged?.();
    } catch (err) {
      setRecoveryError(err instanceof Error ? err.message : t("fsrsAdvanced.actionFailed"));
    } finally {
      setBusyAction(null);
    }
  }

  const parsedNudgeInput =
    nudgeInputText.trim() === "" ? Number.NaN : Number(nudgeInputText);
  const nudgeInputValid = nudgeInputText.trim() !== "" && !Number.isNaN(parsedNudgeInput);
  const nudgePreview = clampSafeIntervalDays(parsedNudgeInput, activeCardIntervalDays);

  async function applySingleCardIntervalNudge() {
    if (busyAction || !nudgeInputValid) return;
    setBusyAction("interval-nudge");
    setNudgeDraftState({
      scope: cardNudgeScopeKey,
      text: nudgeInputText,
      status: "",
      error: "",
    });
    try {
      const result: SafeIntervalNudgeResult = {
        ...nudgePreview,
        cardId: activeCardId,
      };
      await onNudgeCardInterval?.(result);
      const nextNotice = result.clamped
        ? t("boost7c.fsrs.nudgeClampedNotice", {
            applied: result.appliedDays,
            min: result.safeMinDays,
            max: result.safeMaxDays,
            defaultValue: isEn
              ? `Clamped safely to ${result.appliedDays}d (safe range ${result.safeMinDays}–${result.safeMaxDays}d); memory stability and difficulty stay unchanged.`
              : `已防手滑安全夹紧至 ${result.appliedDays} 天（安全区间 ${result.safeMinDays}–${result.safeMaxDays} 天），卡片原有记忆稳定度与难度保持不变。`,
          })
        : t("boost7c.fsrs.nudgeAppliedNotice", {
            applied: result.appliedDays,
            defaultValue: isEn
              ? `Next review nudged to ${result.appliedDays}d; underlying memory stability and difficulty stay unchanged.`
              : `下次复习间隔已微调至 ${result.appliedDays} 天；卡片原有记忆稳定度与难度保持不变。`,
          });
      setNudgeDraftState({
        scope: cardNudgeScopeKey,
        text: String(result.appliedDays),
        status: nextNotice,
        error: "",
      });
      onProfileChanged?.();
    } catch (err) {
      setNudgeDraftState({
        scope: cardNudgeScopeKey,
        text: nudgeInputText,
        status: "",
        error: err instanceof Error ? err.message : t("fsrsAdvanced.actionFailed"),
      });
    } finally {
      setBusyAction(null);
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
        setNewCardsPaused(true);
        setMaintenanceStatus(t("closedLoop.lowMaintenanceEnabledNotice"));
      } else {
        await updatePracticeStudyTarget(
          { desired_retention: 0.9, new_cards_per_day: 15 },
          workspaceId,
        );
        setTargetRetentionState({ workspace: scopeKey, value: 0.9 });
        setNewCardsPaused(false);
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

          {/* 6. Pre-Exam Stop-Bleeding: Pause New Cards Only */}
          <div
            data-testid="fsrs-pause-new-cards-section"
            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-background p-3"
          >
            <div className="min-w-0 flex-1 space-y-0.5">
              <div className="font-semibold text-foreground">
                {t("boost7c.fsrs.pauseNewTitle", {
                  defaultValue: isEn
                    ? "Pre-exam stop-bleeding: pause new cards"
                    : "考前止血：暂停新卡仅清旧债",
                })}
              </div>
              <div
                data-testid="fsrs-pause-new-cards-status"
                className="text-muted-foreground"
              >
                {pauseNewStatus ||
                  t("boost7c.fsrs.pauseNewHint", {
                    defaultValue: isEn
                      ? "Temporarily sets new cards/day to 0 while keeping your existing spaced-review queue intact."
                      : "临时将每日新卡设为 0，专注清理到期旧卡，不打乱既有间隔复习节奏。",
                  })}
              </div>
              {pauseNewError && (
                <div role="alert" className="text-destructive">
                  {pauseNewError}
                </div>
              )}
            </div>
            <button
              type="button"
              data-testid="fsrs-pause-new-cards-toggle-btn"
              aria-pressed={newCardsPaused}
              disabled={busyAction !== null}
              onClick={() => void togglePauseNewCards(!newCardsPaused)}
              className={`shrink-0 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-50 ${
                newCardsPaused
                  ? "bg-primary text-primary-foreground hover:opacity-90"
                  : "border border-border bg-card text-foreground hover:bg-muted"
              }`}
            >
              {newCardsPaused
                ? t("boost7c.fsrs.pauseNewResumeBtn", {
                    defaultValue: isEn ? "Resume new cards" : "恢复新卡导入",
                  })
                : t("boost7c.fsrs.pauseNewEnableBtn", {
                    defaultValue: isEn ? "Pause new cards" : "暂停新卡",
                  })}
            </button>
          </div>

          {/* 7. Gentle Anti-Backlog Soft Recovery Controls */}
          <div
            data-testid="fsrs-gentle-recovery-section"
            data-recovery-suggested={
              overdueCount > 40 || (daysSinceLastReview ?? 0) >= 3 ? "true" : "false"
            }
            className="space-y-2 rounded-lg border border-border bg-background p-3"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-semibold text-foreground">
                {t("boost7c.fsrs.recoveryTitle", {
                  defaultValue: isEn
                    ? "Gentle backlog recovery"
                    : "护肝归队 · 平滑顺延",
                })}
              </span>
              <span className="text-muted-foreground">
                {overdueCount > 0
                  ? t("boost7c.fsrs.recoveryPressureHint", {
                      overdue: overdueCount,
                      defaultValue: isEn
                        ? `${overdueCount} overdue · shifts schedule smoothly while keeping memory stability untouched`
                        : `当前到期 ${overdueCount} 张 · 仅顺延排期，不损记忆稳定度`,
                    })
                  : t("boost7c.fsrs.recoveryHint", {
                      defaultValue: isEn
                        ? "Caps today's urgent cards and spreads the rest smoothly without altering memory stability or difficulty."
                        : "按遗忘风险挑出今日上限旧卡，其余平滑顺延，绝不破坏原有记忆稳定度与难度。",
                    })}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2.5">
              <label className="inline-flex items-center gap-1.5 text-muted-foreground">
                <span>
                  {t("boost7c.fsrs.recoveryCapLabel", {
                    defaultValue: isEn ? "Today cap" : "今日上限",
                  })}
                </span>
                <input
                  type="number"
                  min={5}
                  max={30}
                  data-testid="fsrs-recovery-cap-input"
                  value={recoveryDailyCap}
                  onChange={e => setRecoveryDailyCap(Number(e.target.value))}
                  className="h-8 w-16 rounded-md border border-border bg-card px-2 text-xs tabular-nums text-foreground"
                />
              </label>
              <label className="inline-flex items-center gap-1.5 text-muted-foreground">
                <span>
                  {t("boost7c.fsrs.recoverySpreadLabel", {
                    defaultValue: isEn ? "Spread days" : "顺延天数",
                  })}
                </span>
                <input
                  type="number"
                  min={2}
                  max={14}
                  data-testid="fsrs-recovery-spread-input"
                  value={recoverySpreadDays}
                  onChange={e => setRecoverySpreadDays(Number(e.target.value))}
                  className="h-8 w-16 rounded-md border border-border bg-card px-2 text-xs tabular-nums text-foreground"
                />
              </label>
              <button
                type="button"
                data-testid="fsrs-gentle-recovery-toggle-btn"
                aria-pressed={recoveryActive}
                disabled={busyAction !== null}
                onClick={() => void toggleGentleRecovery()}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-50 ${
                  recoveryActive
                    ? "border border-border bg-card text-foreground hover:bg-muted"
                    : "bg-primary text-primary-foreground hover:opacity-90"
                }`}
              >
                {recoveryActive
                  ? t("boost7c.fsrs.recoveryStopBtn", {
                      defaultValue: isEn ? "Stop recovery" : "停用护肝归队",
                    })
                  : t("boost7c.fsrs.recoveryStartBtn", {
                      defaultValue: isEn ? "Enable gentle recovery" : "开启护肝归队",
                    })}
              </button>
            </div>
            {recoveryStatus && (
              <p data-testid="fsrs-gentle-recovery-status" className="text-muted-foreground">
                {recoveryStatus}
              </p>
            )}
            {recoveryError && (
              <p role="alert" className="text-destructive">
                {recoveryError}
              </p>
            )}
          </div>

          {/* 8. Transparent Single-Card Interval Micro-Adjustment (Slip-Safe Clamped) */}
          <div
            data-testid="fsrs-interval-nudge-section"
            className="space-y-2 rounded-lg border border-border bg-background p-3"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-semibold text-foreground">
                {t("boost7c.fsrs.nudgeTitle", {
                  defaultValue: isEn
                    ? "Single-card next interval nudge"
                    : "单卡下次复习间隔透明微调",
                })}
              </span>
              <span className="font-mono tabular-nums text-muted-foreground">
                {t("boost7c.fsrs.nudgeRangeBadge", {
                  min: nudgePreview.safeMinDays,
                  max: nudgePreview.safeMaxDays,
                  defaultValue: isEn
                    ? `Safe range ${nudgePreview.safeMinDays}–${nudgePreview.safeMaxDays}d`
                    : `安全区间 ${nudgePreview.safeMinDays}–${nudgePreview.safeMaxDays} 天`,
                })}
              </span>
            </div>
            {((typeof activeCardStability === "number" && Number.isFinite(activeCardStability)) ||
              (typeof activeCardDifficulty === "number" && Number.isFinite(activeCardDifficulty))) && (
              <p className="font-mono text-xs tabular-nums text-muted-foreground">
                {t("boost7c.fsrs.nudgeSdPreserved", {
                  stability:
                    typeof activeCardStability === "number" && Number.isFinite(activeCardStability)
                      ? activeCardStability.toFixed(1)
                      : "—",
                  difficulty:
                    typeof activeCardDifficulty === "number" && Number.isFinite(activeCardDifficulty)
                      ? activeCardDifficulty.toFixed(1)
                      : "—",
                  defaultValue: isEn
                    ? `Memory stability ${typeof activeCardStability === "number" && Number.isFinite(activeCardStability) ? activeCardStability.toFixed(1) : "—"} · Difficulty ${typeof activeCardDifficulty === "number" && Number.isFinite(activeCardDifficulty) ? activeCardDifficulty.toFixed(1) : "—"} (preserved)`
                    : `原卡记忆稳定度 ${typeof activeCardStability === "number" && Number.isFinite(activeCardStability) ? activeCardStability.toFixed(1) : "—"} · 难度 ${typeof activeCardDifficulty === "number" && Number.isFinite(activeCardDifficulty) ? activeCardDifficulty.toFixed(1) : "—"}（保持不变）`,
                })}
              </p>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <label className="inline-flex items-center gap-1.5 text-muted-foreground">
                <span>
                  {t("boost7c.fsrs.nudgeInputLabel", {
                    defaultValue: isEn ? "Target days" : "目标间隔（天）",
                  })}
                </span>
                <input
                  type="number"
                  data-testid="fsrs-interval-nudge-input"
                  value={nudgeInputText}
                  onChange={e => {
                    setNudgeDraftState({
                      scope: cardNudgeScopeKey,
                      text: e.target.value,
                      status: "",
                      error: "",
                    });
                  }}
                  className="h-8 w-20 rounded-md border border-border bg-card px-2 text-xs tabular-nums text-foreground"
                />
              </label>
              <button
                type="button"
                data-testid="fsrs-interval-nudge-apply-btn"
                disabled={busyAction !== null || !nudgeInputValid}
                onClick={() => void applySingleCardIntervalNudge()}
                className="rounded-lg bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground transition-colors hover:opacity-90 disabled:opacity-50"
              >
                {t("boost7c.fsrs.nudgeApplyBtn", {
                  defaultValue: isEn ? "Apply nudge" : "应用微调",
                })}
              </button>
            </div>
            {nudgePreview.clamped && (
              <p
                data-testid="fsrs-interval-nudge-clamp-notice"
                className="text-xs text-warning-foreground"
              >
                {t("boost7c.fsrs.nudgeLiveClampHint", {
                  applied: nudgePreview.appliedDays,
                  min: nudgePreview.safeMinDays,
                  max: nudgePreview.safeMaxDays,
                  defaultValue: isEn
                    ? `Slip guard: will clamp to ${nudgePreview.appliedDays}d (safe range ${nudgePreview.safeMinDays}–${nudgePreview.safeMaxDays}d).`
                    : `防手滑保护：应用时将自动安全夹紧至 ${nudgePreview.appliedDays} 天（安全区间 ${nudgePreview.safeMinDays}–${nudgePreview.safeMaxDays} 天）。`,
                })}
              </p>
            )}
            {nudgeStatus && (
              <p data-testid="fsrs-interval-nudge-status" className="text-muted-foreground">
                {nudgeStatus}
              </p>
            )}
            {nudgeError && (
              <p role="alert" className="text-destructive">
                {nudgeError}
              </p>
            )}
          </div>
        </div>
        )}
      </details>
    </div>
  );
}
