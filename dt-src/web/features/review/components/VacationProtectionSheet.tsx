"use client";

import { useEffect, useState } from "react";
import { CalendarRange, Check, Loader2, Palmtree, ShieldCheck } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { PracticeSummary } from "@/lib/practice-api";
import { Dialog } from "@/shared/ui/Dialog";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import { WarmSelect } from "@/shared/ui/WarmSelect";
import {
  resumeFromPracticeVacation,
  setPracticeVacationMode,
} from "../transport/vacation-api";

export interface VacationProtectionSheetProps {
  open: boolean;
  onClose: () => void;
  scope: string;
  summary: PracticeSummary | null;
  onUpdated: () => void;
  onSetNotice?: (msg: string) => void;
}

const PRESET_DAYS = [1, 3, 7, 14] as const;
const DAILY_CAP_OPTIONS = [0, 3, 5, 10, 15, 20] as const;

export function VacationProtectionSheet({
  open,
  onClose,
  scope,
  summary,
  onUpdated,
  onSetNotice,
}: VacationProtectionSheetProps) {
  const { t } = useTranslation();
  const [selectedDays, setSelectedDays] = useState<number>(7);
  const [customDatesOpen, setCustomDatesOpen] = useState(false);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [dailyCap, setDailyCap] = useState<number>(0);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"save" | "resume" | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setSelectedDays(
      typeof summary?.vacation_days === "number" &&
        PRESET_DAYS.includes(summary.vacation_days as (typeof PRESET_DAYS)[number])
        ? summary.vacation_days
        : 7,
    );
    setCustomDatesOpen(false);
    setStartDate(summary?.vacation_start_date || "");
    setEndDate(summary?.vacation_until || "");
    setDailyCap(
      typeof summary?.vacation_daily_cap === "number"
        ? Math.max(0, Math.min(20, summary.vacation_daily_cap))
        : 0,
    );
    setNote((summary?.vacation_note || "").slice(0, 80));
    setError("");
  }, [
    open,
    summary?.vacation_daily_cap,
    summary?.vacation_days,
    summary?.vacation_note,
    summary?.vacation_start_date,
    summary?.vacation_until,
  ]);

  const isActive = Boolean(summary?.vacation_active);
  const needsRamp = Boolean(summary?.needs_post_vacation_ramp);
  const suppressedCount = summary?.vacation_suppressed_due_count ?? 0;

  const handleSave = async () => {
    if (busy) return;
    setError("");
    if (customDatesOpen) {
      if (!startDate.trim() || !endDate.trim() || endDate < startDate) {
        setError(
          t("reviewWorkbench.vacation.validationCustomDates", {
            defaultValue: "请填写有效的开始与结束日期，且结束日期不能早于开始日期。",
          }),
        );
        return;
      }
    }
    setBusy("save");
    try {
      const res = await setPracticeVacationMode(
        customDatesOpen
          ? {
              start_date: startDate.trim(),
              end_date: endDate.trim(),
              daily_cap: dailyCap,
              note: note.trim().slice(0, 80),
            }
          : {
              days: selectedDays,
              daily_cap: dailyCap,
              note: note.trim().slice(0, 80),
            },
        scope,
      );
      onSetNotice?.(
        t("reviewWorkbench.vacation.activatedNotice", {
          until: res.vacation_until || "",
          defaultValue: "已开启休假缓冲保护，持续至 {{until}}。",
        }),
      );
      onUpdated();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const handleResumeEarly = async () => {
    if (busy) return;
    setError("");
    setBusy("resume");
    try {
      const keepToday = Math.min(60, Math.max(5, summary?.daily_budget ?? 15));
      const res = await resumeFromPracticeVacation(
        {
          spread_days: 3,
          keep_today: keepToday,
        },
        scope,
      );
      onSetNotice?.(
        t("reviewWorkbench.vacation.resumedNotice", {
          count: res.rescheduled_count,
          days: res.spread_days,
          today: res.kept_today,
          defaultValue: "已平滑复工：{{count}} 张卡片分散至未来 {{days}} 天（今日保留 {{today}} 题）。",
        }),
      );
      onUpdated();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      busy={busy !== null}
      size="md"
      title={t("reviewWorkbench.vacation.sheetTitle", {
        defaultValue: "休假 / 缓冲保护模式",
      })}
      description={t("reviewWorkbench.vacation.sheetDescription", {
        defaultValue: "临时外出、考后休整或状态低谷时，温和暂停复习队列而不打乱真实记忆统计。",
      })}
      closeLabel={t("reviewWorkbench.vacation.closeLabel", {
        defaultValue: "关闭休假保护设置",
      })}
      footer={
        <>
          <button
            type="button"
            data-testid="vacation-cancel-btn"
            disabled={busy !== null}
            onClick={onClose}
            className="h-9 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3.5 text-[13px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-muted disabled:opacity-50"
          >
            {t("reviewWorkbench.vacation.cancelBtn", { defaultValue: "取消" })}
          </button>
          <button
            type="button"
            data-testid="vacation-save-btn"
            disabled={busy !== null}
            onClick={() => void handleSave()}
            className="inline-flex h-9 items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-[13px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            {busy === "save" ? (
              <Loader2 size={14} className="animate-spin" aria-hidden="true" />
            ) : (
              <Check size={14} aria-hidden="true" />
            )}
            <span>
              {isActive
                ? t("reviewWorkbench.vacation.updateBtn", {
                    defaultValue: "更新休假缓冲",
                  })
                : t("reviewWorkbench.vacation.saveBtn", {
                    defaultValue: "开启休假缓冲",
                  })}
            </span>
          </button>
        </>
      }
    >
      <div className="space-y-4" data-testid="vacation-protection-sheet">
        {(isActive || needsRamp) && (
          <div
            data-testid="vacation-sheet-status-strip"
            className="space-y-2.5 rounded-[var(--dt-radius-lg)] border border-warning/30 bg-warning-surface p-3.5 text-[13px] text-warning-foreground"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold">
                <Palmtree size={15} aria-hidden="true" />
                <span>
                  {isActive
                    ? t("reviewWorkbench.vacation.statusActiveTitle", {
                        start: summary?.vacation_start_date || "",
                        until: summary?.vacation_until || "",
                        defaultValue: "当前保护期：{{start}} 至 {{until}}",
                      })
                    : t("reviewWorkbench.vacation.statusRampTitle", {
                        defaultValue: "休假时段已结束 — 建议开启平滑复工",
                      })}
                </span>
              </div>
            </div>
            {suppressedCount > 0 && (
              <p className="text-[12.5px] tabular-nums opacity-90">
                {t("reviewWorkbench.vacation.statusSuppressedCount", {
                  count: suppressedCount,
                  defaultValue: "本时段内有 {{count}} 道到期复习已温和暂隐。",
                })}
              </p>
            )}
            <div>
              <button
                type="button"
                data-testid="vacation-resume-ramp-btn"
                disabled={busy !== null}
                onClick={() => void handleResumeEarly()}
                className="inline-flex h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-muted disabled:opacity-50"
              >
                {busy === "resume" ? (
                  <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                ) : (
                  <ShieldCheck size={13} className="text-[var(--primary)]" aria-hidden="true" />
                )}
                <span>
                  {t("reviewWorkbench.vacation.resumeRampBtn", {
                    defaultValue: "提前复工 · 3–5 天平滑接回",
                  })}
                </span>
              </button>
            </div>
          </div>
        )}

        <SemanticCallout
          tone="info"
          data-testid="vacation-honest-recall-hint"
        >
          <span className="text-[12.5px]">
            {t("reviewWorkbench.vacation.honestRecallHint", {
              defaultValue:
                "诚实回忆原则：休假缓冲绝不修改、冻结或伪造卡片的记忆稳定性或真实可提取率。",
            })}
          </span>
        </SemanticCallout>

        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[13px] font-medium text-[var(--foreground)]">
              {t("reviewWorkbench.vacation.presetsLabel", {
                defaultValue: "快捷休假天数",
              })}
            </span>
            <button
              type="button"
              data-testid="vacation-custom-dates-toggle"
              onClick={() => setCustomDatesOpen((prev) => !prev)}
              className="inline-flex items-center gap-1 text-[12.5px] font-medium text-[var(--primary)] underline-offset-2 hover:underline"
            >
              <CalendarRange size={13} aria-hidden="true" />
              <span>
                {customDatesOpen
                  ? t("reviewWorkbench.vacation.customDatesToggleHide", {
                      defaultValue: "改用快捷天数",
                    })
                  : t("reviewWorkbench.vacation.customDatesToggleShow", {
                      defaultValue: "自定义起止日期",
                    })}
              </span>
            </button>
          </div>

          {!customDatesOpen ? (
            <div className="grid grid-cols-4 gap-2">
              {PRESET_DAYS.map((days) => {
                const selected = selectedDays === days;
                return (
                  <button
                    key={days}
                    type="button"
                    data-testid={`vacation-preset-${days}`}
                    aria-pressed={selected}
                    onClick={() => setSelectedDays(days)}
                    className={`h-9 rounded-[var(--dt-radius-md)] border text-[13px] font-medium tabular-nums transition-colors ${
                      selected
                        ? "border-[var(--primary)] bg-primary/10 text-[var(--primary)]"
                        : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:bg-muted/60"
                    }`}
                  >
                    {days === 1
                      ? t("reviewWorkbench.vacation.presetOneDay", {
                          defaultValue: "1 天",
                        })
                      : t("reviewWorkbench.vacation.presetDays", {
                          days,
                          defaultValue: "{{days}} 天",
                        })}
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-muted/30 p-3 sm:grid-cols-2">
              <label className="flex flex-col gap-1 text-[12.5px]">
                <span className="font-medium text-[var(--muted-foreground)]">
                  {t("reviewWorkbench.vacation.startDateLabel", {
                    defaultValue: "开始日期",
                  })}
                </span>
                <input
                  type="date"
                  data-testid="vacation-start-date-input"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="h-9 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[13px] tabular-nums text-[var(--foreground)]"
                />
              </label>
              <label className="flex flex-col gap-1 text-[12.5px]">
                <span className="font-medium text-[var(--muted-foreground)]">
                  {t("reviewWorkbench.vacation.endDateLabel", {
                    defaultValue: "结束日期",
                  })}
                </span>
                <input
                  type="date"
                  data-testid="vacation-end-date-input"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="h-9 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[13px] tabular-nums text-[var(--foreground)]"
                />
              </label>
            </div>
          )}
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <span className="text-[13px] font-medium text-[var(--foreground)]">
              {t("reviewWorkbench.vacation.dailyCapLabel", {
                defaultValue: "可选每日轻量上限",
              })}
            </span>
            <WarmSelect
              testId="vacation-daily-cap-select"
              ariaLabel={t("reviewWorkbench.vacation.dailyCapLabel", {
                defaultValue: "可选每日轻量上限",
              })}
              value={String(dailyCap)}
              onChange={(val) => {
                const parsed = Number.parseInt(val, 10);
                setDailyCap(Number.isFinite(parsed) ? Math.max(0, Math.min(20, parsed)) : 0);
              }}
              options={DAILY_CAP_OPTIONS.map((cap) => ({
                value: String(cap),
                label:
                  cap === 0
                    ? t("reviewWorkbench.vacation.dailyCapZero", {
                        defaultValue: "0 题 · 全休暂停（默认）",
                      })
                    : t("reviewWorkbench.vacation.dailyCapOption", {
                        count: cap,
                        defaultValue: "每日最多 {{count}} 题",
                      }),
              }))}
              className="w-full"
            />
          </div>

          <label className="flex flex-col gap-1.5">
            <span className="text-[13px] font-medium text-[var(--foreground)]">
              {t("reviewWorkbench.vacation.noteLabel", {
                defaultValue: "可选备注（最多 80 字）",
              })}
            </span>
            <input
              type="text"
              data-testid="vacation-note-input"
              maxLength={80}
              value={note}
              onChange={(e) => setNote(e.target.value.slice(0, 80))}
              placeholder={t("reviewWorkbench.vacation.notePlaceholder", {
                defaultValue: "例如：外出旅行、考后休整、生病休息",
              })}
              className="h-9 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[13px] text-[var(--foreground)] placeholder:text-[var(--muted-foreground)]"
            />
          </label>
        </div>

        {error && (
          <p
            role="alert"
            data-testid="vacation-sheet-error"
            className="text-[12.5px] font-medium text-[var(--danger-text)]"
          >
            {error}
          </p>
        )}
      </div>
    </Dialog>
  );
}
