"use client";

import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/ime";
import { isTopLayerOverlayActive } from "@/lib/practice-keyboard";
import type { CbmConfidence } from "@/lib/learning-api";

export interface CbmConfidenceBarProps {
  value: CbmConfidence | null;
  onChange: (next: CbmConfidence | null) => void;
  disabled?: boolean;
  required?: boolean;
  enableHotkeys?: boolean;
  compact?: boolean;
  visible?: boolean;
  className?: string;
  testIdPrefix?: string;
}

const CONFIDENCE_OPTIONS: ReadonlyArray<{
  value: CbmConfidence;
  labelKey: string;
  hotkeyKey: string;
  digit: "1" | "2" | "3";
}> = [
  {
    value: "certain",
    labelKey: "phase1_ui.cbm.certain",
    hotkeyKey: "phase1_ui.cbm.hotkey1",
    digit: "1",
  },
  {
    value: "unsure",
    labelKey: "phase1_ui.cbm.unsure",
    hotkeyKey: "phase1_ui.cbm.hotkey2",
    digit: "2",
  },
  {
    value: "guess",
    labelKey: "phase1_ui.cbm.guess",
    hotkeyKey: "phase1_ui.cbm.hotkey3",
    digit: "3",
  },
];

export function CbmConfidenceBar({
  value,
  onChange,
  disabled = false,
  required = false,
  enableHotkeys = false,
  compact = false,
  visible = true,
  className = "",
  testIdPrefix = "cbm-confidence",
}: CbmConfidenceBarProps) {
  const { t } = useTranslation();
  const host = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!enableHotkeys || disabled || !visible) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        isImeComposing(event) ||
        isTopLayerOverlayActive(event.target, host.current) ||
        !event.altKey ||
        event.ctrlKey ||
        event.metaKey
      ) {
        return;
      }
      const digit = /^Digit[1-3]$/.test(event.code)
        ? event.code.slice(5)
        : event.key;
      const mapped: CbmConfidence | null =
        digit === "1"
          ? "certain"
          : digit === "2"
            ? "unsure"
            : digit === "3"
              ? "guess"
              : null;
      if (!mapped) return;
      event.preventDefault();
      if (!required && value === mapped) {
        onChange(null);
      } else {
        onChange(mapped);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [disabled, enableHotkeys, onChange, required, value, visible]);

  return (
    <div
      ref={host}
      data-testid={testIdPrefix}
      aria-hidden={!visible || undefined}
      className={`flex flex-col gap-1.5 transition-[opacity,max-height] duration-200 motion-reduce:transition-none ${
        visible
          ? "max-h-64 opacity-100"
          : "pointer-events-none max-h-0 overflow-hidden opacity-0"
      } ${className}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
          {t("phase1_ui.cbm.prompt")}
        </span>
        {required && !value ? (
          <span className="text-[12.5px] text-[var(--warning)]">
            {t("phase1_ui.cbm.requiredHint")}
          </span>
        ) : null}
      </div>

      <div
        role="radiogroup"
        aria-label={t("phase1_ui.cbm.ariaLabel")}
        className={`grid gap-2 ${
          compact ? "grid-cols-3" : "grid-cols-1 sm:grid-cols-3"
        }`}
      >
        {CONFIDENCE_OPTIONS.map((option) => {
          const selected = value === option.value;
          return (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={selected}
              disabled={disabled}
              data-testid={`${testIdPrefix}-${option.value}`}
              onClick={() => {
                if (disabled) return;
                if (!required && selected) {
                  onChange(null);
                } else {
                  onChange(option.value);
                }
              }}
              className={`inline-flex min-h-[44px] items-center justify-between gap-2 rounded-[var(--dt-radius-md)] border px-3 py-2 text-[13px] transition-[border-color,background-color,color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:cursor-not-allowed disabled:opacity-50 ${
                selected
                  ? "border-[var(--primary)] bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                  : "border-[var(--border)] bg-[var(--card)] font-medium text-[var(--foreground-secondary)] hover:border-[var(--ring)] hover:text-[var(--foreground)]"
              }`}
            >
              <span className="truncate">{t(option.labelKey)}</span>
              <kbd
                aria-hidden="true"
                className="shrink-0 rounded-[var(--dt-radius-xs)] border border-[var(--border)] bg-[var(--background)] px-1.5 py-0.5 font-sans text-[12.5px] font-medium tabular-nums text-[var(--muted-foreground)]"
              >
                {t(option.hotkeyKey)}
              </kbd>
            </button>
          );
        })}
      </div>
    </div>
  );
}
