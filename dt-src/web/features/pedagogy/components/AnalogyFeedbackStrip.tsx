"use client";

import { useState } from "react";
import { Check, RefreshCw, Sigma, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { AnalogyFeedbackAction } from "../model/types";

export interface AnalogyFeedbackStripProps {
  /** Controlled active feedback selection (optional; falls back to internal state) */
  selectedAction?: AnalogyFeedbackAction | null;
  /** Disable buttons while a follow-up regeneration is running */
  disabled?: boolean;
  /** Tighter spacing for compact reading sidebars / popovers */
  compact?: boolean;
  /** Optional className override */
  className?: string;
  /** Unified feedback callback fired for all 3 chips */
  onFeedback?: (action: AnalogyFeedbackAction) => void;
  /** Convenience callback for "秒懂" / "Clicked instantly" */
  onHelpful?: () => void;
  /** Convenience callback for "换个类比" / "Try another analogy" */
  onSwapAnalogy?: () => void;
  /** Convenience callback for "切回纯数学" / "Pure math only" */
  onSwitchPureMath?: () => void;
}

const FEEDBACK_CHIPS: ReadonlyArray<{
  action: AnalogyFeedbackAction;
  labelKey: string;
  noticeKey: string;
}> = [
  {
    action: "helpful",
    labelKey: "analogyBridge.feedback.helpful",
    noticeKey: "analogyBridge.feedback.helpfulNotice",
  },
  {
    action: "swap",
    labelKey: "analogyBridge.feedback.swap",
    noticeKey: "analogyBridge.feedback.swapNotice",
  },
  {
    action: "pure_math",
    labelKey: "analogyBridge.feedback.pureMath",
    noticeKey: "analogyBridge.feedback.pureMathNotice",
  },
];

export function AnalogyFeedbackStrip({
  selectedAction,
  disabled = false,
  compact = false,
  className = "",
  onFeedback,
  onHelpful,
  onSwapAnalogy,
  onSwitchPureMath,
}: AnalogyFeedbackStripProps) {
  const { t } = useTranslation();
  const [internalAction, setInternalAction] =
    useState<AnalogyFeedbackAction | null>(null);

  const activeAction =
    selectedAction !== undefined ? selectedAction : internalAction;

  const handleClick = (action: AnalogyFeedbackAction) => {
    if (disabled) return;
    if (selectedAction === undefined) {
      setInternalAction(action);
    }
    onFeedback?.(action);
    if (action === "helpful") {
      onHelpful?.();
    } else if (action === "swap") {
      onSwapAnalogy?.();
    } else if (action === "pure_math") {
      onSwitchPureMath?.();
    }
  };

  const activeChipSpec = activeAction
    ? FEEDBACK_CHIPS.find((item) => item.action === activeAction) ?? null
    : null;

  return (
    <div
      data-testid="analogy-feedback-strip"
      className={`flex flex-col gap-1.5 ${className}`.trim()}
    >
      <div
        role="group"
        aria-label={t("analogyBridge.feedback.groupAria")}
        className="flex flex-wrap items-center gap-1.5"
      >
        {FEEDBACK_CHIPS.map((chip) => {
          const active = activeAction === chip.action;
          const Icon =
            chip.action === "helpful"
              ? active
                ? Check
                : Sparkles
              : chip.action === "swap"
                ? RefreshCw
                : Sigma;
          return (
            <button
              key={chip.action}
              type="button"
              disabled={disabled}
              aria-pressed={active}
              data-testid={`analogy-feedback-${chip.action}`}
              onClick={() => handleClick(chip.action)}
              className={`inline-flex items-center gap-1.5 rounded-full border text-xs transition-[border-color,background-color,color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50 ${
                compact ? "min-h-7 px-2.5 py-0.5" : "min-h-8 px-3 py-1"
              } ${
                active
                  ? "border-[var(--primary)] bg-[var(--accent)] font-medium text-[var(--accent-foreground)]"
                  : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:border-[var(--ring)] hover:text-[var(--foreground)]"
              }`}
            >
              <Icon
                size={12}
                aria-hidden="true"
                className={
                  active
                    ? "shrink-0 text-[var(--primary)]"
                    : "shrink-0 text-[var(--muted-foreground)]"
                }
              />
              <span className="whitespace-nowrap">{t(chip.labelKey)}</span>
            </button>
          );
        })}
      </div>
      {activeChipSpec ? (
        <p
          role="status"
          data-testid="analogy-feedback-status"
          className="text-xs text-[var(--muted-foreground)]"
        >
          {t(activeChipSpec.noticeKey)}
        </p>
      ) : null}
    </div>
  );
}
