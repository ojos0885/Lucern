"use client";

import { Mic } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Tooltip } from "@/shared/ui/Tooltip";
import {
  dispatchOpenFeynmanRubric,
  type OpenFeynmanRubricDetail,
} from "./events";

export interface FeynmanTriggerButtonProps {
  detail: OpenFeynmanRubricDetail;
  testId?: string;
  compact?: boolean;
  className?: string;
}

/**
 * Lightweight 1-element trigger button that opens the singleton Feynman Rubric modal
 * via the `lucern:open-feynman-rubric` custom event without coupling host state.
 */
export function FeynmanTriggerButton({
  detail,
  testId = "open-feynman-rubric-btn",
  compact = false,
  className,
}: FeynmanTriggerButtonProps) {
  const { t } = useTranslation();
  const label = t("feynmanRubric.triggerBtn");

  return (
    <Tooltip label={label} suppressed={!compact}>
      <button
        type="button"
        data-testid={testId}
        aria-label={label}
        onClick={() => dispatchOpenFeynmanRubric(detail)}
        className={
          className ??
          `inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
            compact ? "h-7 px-2 text-xs" : "min-h-8 px-2.5 py-1 text-xs"
          }`
        }
      >
        <Mic size={12} aria-hidden="true" className="shrink-0" />
        <span className={compact ? "dt-feynman-compact-label" : undefined}>{label}</span>
      </button>
    </Tooltip>
  );
}
