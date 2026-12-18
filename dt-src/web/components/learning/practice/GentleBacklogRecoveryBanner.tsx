"use client";

import { useState } from "react";
import { Feather, X } from "lucide-react";
import { useTranslation } from "react-i18next";

export const STREAK_GAP_TRIGGER_DAYS = 3;
export const OVERDUE_PILEUP_TRIGGER_COUNT = 40;
export const DEFAULT_GENTLE_DAILY_CAP = 15;
export const DEFAULT_GENTLE_SPREAD_DAYS = 5;

export function shouldSuggestGentleRecovery({
  overdueCount,
  daysSinceLastReview,
}: {
  overdueCount: number;
  daysSinceLastReview?: number | null;
}): boolean {
  const gap = typeof daysSinceLastReview === "number" && Number.isFinite(daysSinceLastReview)
    ? daysSinceLastReview
    : 0;
  const overdue = Number.isFinite(overdueCount) ? Math.max(0, Math.floor(overdueCount)) : 0;
  return gap >= STREAK_GAP_TRIGGER_DAYS || overdue > OVERDUE_PILEUP_TRIGGER_COUNT;
}

export interface GentleBacklogRecoveryBannerProps {
  overdueCount: number;
  daysSinceLastReview?: number | null;
  dailyCap?: number;
  spreadDays?: number;
  /** Controlled active flag; omit to manage toggle state internally. */
  active?: boolean;
  busy?: boolean;
  /** Force render even when below default trigger thresholds (e.g. preview). */
  forceVisible?: boolean;
  onToggleRecovery?: (nextActive: boolean) => void | Promise<void>;
  onDismiss?: () => void;
  className?: string;
}

/**
 * Warm-paper Anti-Backlog Soft Recovery banner (Lucern v1.4.0 Boost #7C).
 *
 * Strictly non-punitive: zero harsh red overdue counters, respects single-banner
 * viewport budget (`data-banner-budget="single"`), and reassures the learner that
 * FSRS-6 stability (S) and difficulty (D) remain untouched.
 */
export function GentleBacklogRecoveryBanner({
  overdueCount,
  daysSinceLastReview = null,
  dailyCap = DEFAULT_GENTLE_DAILY_CAP,
  spreadDays = DEFAULT_GENTLE_SPREAD_DAYS,
  active,
  busy = false,
  forceVisible = false,
  onToggleRecovery,
  onDismiss,
  className = "",
}: GentleBacklogRecoveryBannerProps) {
  const { t, i18n } = useTranslation();
  const isEn = (i18n?.resolvedLanguage ?? i18n?.language ?? "zh").toLowerCase().startsWith("en");

  const [internalActive, setInternalActive] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const [pending, setPending] = useState(false);

  const isControlled = typeof active === "boolean";
  const isActive = isControlled ? active : internalActive;

  const safeOverdue = Number.isFinite(overdueCount) ? Math.max(0, Math.floor(overdueCount)) : 0;
  const safeCap = Math.max(1, Math.min(60, Math.round(dailyCap || DEFAULT_GENTLE_DAILY_CAP)));
  const safeSpread = Math.max(1, Math.min(30, Math.round(spreadDays || DEFAULT_GENTLE_SPREAD_DAYS)));
  const isZeroBacklogComeback = safeOverdue === 0 && !forceVisible;
  const todayCount = isZeroBacklogComeback
    ? 0
    : safeOverdue > 0
      ? Math.min(safeOverdue, safeCap)
      : safeCap;
  const deferredCount = Math.max(0, safeOverdue - todayCount);

  const shouldRender =
    !dismissed &&
    (forceVisible ||
      isActive ||
      shouldSuggestGentleRecovery({ overdueCount: safeOverdue, daysSinceLastReview }));

  if (!shouldRender) return null;

  async function handleToggle() {
    if (busy || pending) return;
    const prev = isActive;
    const next = !prev;
    if (!isControlled) setInternalActive(next);
    if (!onToggleRecovery) return;
    setPending(true);
    try {
      await onToggleRecovery(next);
    } catch {
      if (!isControlled) setInternalActive(prev);
    } finally {
      setPending(false);
    }
  }

  function handleDismiss() {
    setDismissed(true);
    onDismiss?.();
  }

  const headline = isZeroBacklogComeback
    ? t("boost7c.backlogBanner.messageNoBacklog", {
        defaultValue: isEn
          ? "Welcome back! You have no overdue backlog right now — ease back in at your own pace."
          : "欢迎回来！目前暂无积压到期卡，按自己的节奏轻松重新开始即可。",
      })
    : deferredCount > 0
      ? t("boost7c.backlogBanner.messageWithDeferred", {
          cap: todayCount,
          deferred: deferredCount,
          days: safeSpread,
          defaultValue: isEn
            ? `Welcome back! Only the ${todayCount} most urgent reviews are queued today; the remaining ${deferredCount} will spread smoothly over ${safeSpread} days.`
            : `欢迎回来！今日仅为你安排 ${todayCount} 张最紧迫复习，其余 ${deferredCount} 张平滑顺延至未来 ${safeSpread} 天。`,
        })
      : t("boost7c.backlogBanner.messageSimple", {
          cap: todayCount,
          defaultValue: isEn
            ? `Welcome back! Only the ${todayCount} most urgent reviews are scheduled today; the rest smoothly defer.`
            : `欢迎回来！今日仅为你安排 ${todayCount} 张最紧迫复习，其余平滑顺延。`,
        });

  const subtext = t("boost7c.backlogBanner.fsrsSafeHint", {
    defaultValue: isEn
      ? "Your original memory stability and card difficulty stay 100% intact."
      : "所有卡片原有的记忆稳定度与难度记录均保持完整不损。",
  });

  const toggleLabel = isActive
    ? t("boost7c.backlogBanner.disableBtn", {
        defaultValue: isEn ? "Pause gentle recovery" : "暂停护肝归队",
      })
    : t("boost7c.backlogBanner.enableBtn", {
        defaultValue: isEn ? "Enable gentle recovery" : "开启护肝归队",
      });

  const activeBadgeLabel = t("boost7c.backlogBanner.activeBadge", {
    defaultValue: isEn ? "Gentle recovery active" : "护肝归队已开启",
  });

  const dismissLabel = t("boost7c.backlogBanner.dismissAria", {
    defaultValue: isEn ? "Dismiss comeback banner" : "收起归队提示",
  });

  return (
    <aside
      data-testid="gentle-backlog-recovery-banner"
      data-banner-budget="single"
      data-tone="warm-gentle"
      data-recovery-active={isActive ? "true" : "false"}
      aria-label={t("boost7c.backlogBanner.regionAria", {
        defaultValue: isEn ? "Gentle backlog recovery suggestion" : "温和护肝归队建议",
      })}
      className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-secondary px-4 py-3 text-foreground transition-colors duration-short motion-reduce:transition-none ${className}`}
      style={{
        backgroundColor: "var(--dt-bridge-ochre-wash)",
      }}
    >
      <div className="flex min-w-0 flex-1 items-start gap-2.5">
        <span
          aria-hidden="true"
          className="mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-border bg-card"
          style={{ color: "var(--dt-bridge-ochre)" }}
        >
          <Feather size={14} />
        </span>
        <div className="min-w-0 flex-1 space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-sm font-medium leading-snug text-foreground">
              {headline}
            </p>
            {isActive ? (
              <span
                role="status"
                data-testid="gentle-recovery-active-pill"
                className="inline-flex items-center rounded-full border border-success/40 bg-success-surface px-2 py-0.5 text-xs font-medium text-success-foreground"
              >
                {activeBadgeLabel}
              </span>
            ) : null}
          </div>
          <p className="text-xs text-muted-foreground">{subtext}</p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2">
        {!isZeroBacklogComeback || isActive ? (
          <button
            type="button"
            data-testid="gentle-recovery-toggle-btn"
            aria-pressed={isActive}
            disabled={busy || pending}
            onClick={() => void handleToggle()}
            className={`min-h-8 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors duration-short motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50 ${
              isActive
                ? "border border-border bg-card text-foreground hover:bg-muted"
                : "bg-primary text-primary-foreground hover:opacity-90"
            }`}
          >
            {toggleLabel}
          </button>
        ) : null}
        <button
          type="button"
          data-testid="gentle-recovery-dismiss-btn"
          aria-label={dismissLabel}
          onClick={handleDismiss}
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-muted-foreground transition-colors duration-short hover:bg-card hover:text-foreground motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
        >
          <X size={14} aria-hidden="true" />
        </button>
      </div>
    </aside>
  );
}

export default GentleBacklogRecoveryBanner;
