"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { CheckCircle2, Compass, RotateCcw, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/ime";
import { flashKeycapEcho } from "@/lib/keycap-echo";
import { isTopLayerOverlayActive } from "@/lib/practice-keyboard";
import {
  evaluateIntuitionHook,
  type IntuitionHookPreset,
} from "@/lib/p1-hook-presets";

export interface IntuitionHookMicroCardProps {
  preset: IntuitionHookPreset;
  compact?: boolean;
  enableHotkeys?: boolean;
  onAnswered?: (matched: boolean) => void;
  testId?: string;
  className?: string;
}

/**
 * 5-second intuition micro-interaction for `p1_hook` and sample micro-lessons.
 * Zero heavy dependencies, instant <1ms local evaluation, non-shaming amber
 * surprise reveal vs restrained green match confirmation.
 */
export function IntuitionHookMicroCard({
  preset,
  compact = false,
  enableHotkeys = false,
  onAnswered,
  testId = "p1-hook-micro-card",
  className = "",
}: IntuitionHookMicroCardProps) {
  const { t } = useTranslation();
  const sliderId = useId();
  const cardRef = useRef<HTMLElement | null>(null);
  const [sliderValue, setSliderValue] = useState<number>(
    preset.defaultValue ?? Math.round(((preset.min ?? 0) + (preset.max ?? 100)) / 2),
  );
  const [choiceId, setChoiceId] = useState<string>("");
  const [submitted, setSubmitted] = useState(false);
  const [matched, setMatched] = useState<boolean | null>(null);

  const [prevPresetId, setPrevPresetId] = useState(preset.id);
  if (preset.id !== prevPresetId) {
    setPrevPresetId(preset.id);
    setSliderValue(
      preset.defaultValue ?? Math.round(((preset.min ?? 0) + (preset.max ?? 100)) / 2),
    );
    setChoiceId("");
    setSubmitted(false);
    setMatched(null);
  }

  const commitChoice = useCallback(
    (optionId: string, optionIdx?: number) => {
      if (optionIdx !== undefined) {
        flashKeycapEcho(`[data-hook-choice-idx="${optionIdx}"]`);
      }
      const res = evaluateIntuitionHook(preset, optionId);
      setChoiceId(optionId);
      setSubmitted(true);
      setMatched(res.matched);
      onAnswered?.(res.matched);
    },
    [onAnswered, preset],
  );

  const commitSlider = useCallback(() => {
    flashKeycapEcho(`[data-testid="${testId}-lock-btn"]`);
    const res = evaluateIntuitionHook(preset, sliderValue);
    setSubmitted(true);
    setMatched(res.matched);
    onAnswered?.(res.matched);
  }, [onAnswered, preset, sliderValue, testId]);

  useEffect(() => {
    if (!enableHotkeys || submitted || preset.kind !== "predict_choice") return;
    const options = preset.options ?? [];
    if (options.length === 0) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        isImeComposing(event) ||
        isTopLayerOverlayActive(event.target, cardRef.current) ||
        event.metaKey ||
        event.ctrlKey ||
        event.altKey
      ) {
        return;
      }
      const target = event.target;
      if (
        target instanceof Element &&
        target.closest('input, textarea, select, [contenteditable="true"]')
      ) {
        return;
      }
      let idx = -1;
      if (/^[1-4]$/.test(event.key)) {
        idx = Number(event.key) - 1;
      } else if (/^[a-d]$/i.test(event.key)) {
        idx = event.key.toLowerCase().charCodeAt(0) - 97;
      }
      if (idx >= 0 && idx < options.length) {
        event.preventDefault();
        commitChoice(options[idx].id, idx);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [commitChoice, enableHotkeys, preset.kind, preset.options, submitted]);

  const min = preset.min ?? 0;
  const max = preset.max ?? 100;
  const actual = preset.actualValue ?? 0;
  const unit = preset.unit ?? "";
  const guessPct = max > min ? Math.max(0, Math.min(100, ((sliderValue - min) / (max - min)) * 100)) : 0;
  const actualPct = max > min ? Math.max(0, Math.min(100, ((actual - min) / (max - min)) * 100)) : 0;

  return (
    <section
      ref={cardRef}
      data-testid={testId}
      data-wb-interactive="true"
      data-hook-state={submitted ? (matched ? "matched" : "surprise") : "idle"}
      aria-label={t("p1Hook.badge")}
      className={`rounded-[var(--dt-radius-xl)] border transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none ${
        submitted
          ? matched
            ? "border-[var(--success)] bg-[var(--success-surface)]"
            : "border-[var(--warning)] bg-[var(--warning-surface)]"
          : "border-[var(--border)] bg-[var(--background)]"
      } ${compact ? "p-3" : "p-4"} ${className}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--primary)]">
          <Compass size={14} aria-hidden="true" />
          <span>{t("p1Hook.badge")}</span>
        </span>
        {submitted ? (
          <button
            type="button"
            data-testid={`${testId}-retry-btn`}
            onClick={() => {
              setSubmitted(false);
              setMatched(null);
            }}
            className="inline-flex items-center gap-1 rounded-[var(--dt-radius-sm)] px-2 py-0.5 text-xs font-medium text-[var(--foreground-secondary)] transition-colors hover:bg-[var(--card)] hover:text-[var(--foreground)]"
          >
            <RotateCcw size={12} aria-hidden="true" />
            <span>{t("p1Hook.retryBtn")}</span>
          </button>
        ) : null}
      </div>

      <p className="mt-1.5 text-[14px] font-medium leading-[22px] text-[var(--foreground)]">
        {t(preset.promptKey)}
      </p>

      {preset.kind === "predict_choice" && preset.options ? (
        <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-3">
          {preset.options.map((opt, idx) => {
            const isChosen = choiceId === opt.id;
            const isExpected = opt.id === preset.expectedOptionId;
            return (
              <button
                key={opt.id}
                type="button"
                data-liquid-control="button"
                data-hook-choice-idx={idx}
                data-testid={`${testId}-option-${opt.id}`}
                aria-pressed={isChosen}
                onClick={() => commitChoice(opt.id, idx)}
                className={`flex min-h-[40px] items-center justify-between gap-2 rounded-[var(--dt-radius-md)] border px-3 py-2 text-left text-[13px] font-medium transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                  submitted && isExpected
                    ? "border-[var(--success)] bg-[var(--card)] text-[var(--success-foreground)]"
                    : submitted && isChosen && !isExpected
                      ? "border-[var(--warning)] bg-[var(--card)] text-[var(--warning-foreground)]"
                      : isChosen
                        ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--foreground)]"
                        : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-[var(--ring)]"
                }`}
              >
                <span className="min-w-0 flex-1">{t(opt.labelKey)}</span>
                {enableHotkeys ? (
                  <kbd
                    aria-hidden="true"
                    className="hidden shrink-0 rounded border border-[var(--border)] bg-[var(--background)] px-1.5 py-0.5 font-sans text-xs tabular-nums text-[var(--muted-foreground)] sm:inline-block"
                  >
                    {idx + 1}
                  </kbd>
                ) : null}
              </button>
            );
          })}
        </div>
      ) : (
        <div className="mt-3 space-y-2.5">
          <div className="flex items-center justify-between gap-3">
            <label
              htmlFor={sliderId}
              className="text-xs font-medium text-[var(--foreground-secondary)]"
            >
              {t("p1Hook.yourEstimateLabel")}
            </label>
            <span
              data-testid={`${testId}-slider-value`}
              className="rounded-md bg-[var(--card)] px-2 py-0.5 text-sm font-semibold tabular-nums text-[var(--primary)]"
            >
              {`${sliderValue}${unit}`}
            </span>
          </div>

          <input
            id={sliderId}
            type="range"
            data-testid={`${testId}-slider`}
            min={min}
            max={max}
            step={preset.step ?? 1}
            value={sliderValue}
            disabled={submitted}
            onChange={(event) => setSliderValue(Number(event.target.value))}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !submitted) {
                event.preventDefault();
                commitSlider();
              }
            }}
            className="h-2 w-full cursor-pointer accent-[var(--primary)] disabled:cursor-default"
          />

          {submitted ? (
            <div
              data-testid={`${testId}-comparison-bar`}
              className="space-y-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] p-2.5 text-xs"
            >
              <div className="flex items-center justify-between tabular-nums">
                <span className="text-[var(--muted-foreground)]">
                  {t("p1Hook.yourEstimateLabel")}
                </span>
                <span className="font-semibold text-[var(--foreground)]">
                  {`${sliderValue}${unit}`}
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--muted)]">
                <div
                  className="h-full rounded-full bg-[var(--warning)] transition-[width] duration-medium ease-standard motion-reduce:transition-none"
                  style={{ width: `${guessPct}%` }}
                />
              </div>
              <div className="flex items-center justify-between pt-1 tabular-nums">
                <span className="font-medium text-[var(--success-foreground)]">
                  {t("p1Hook.actualValueLabel")}
                </span>
                <span className="font-semibold text-[var(--success)]">
                  {`${actual}${unit}`}
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--muted)]">
                <div
                  className="h-full rounded-full bg-[var(--success)] transition-[width] duration-medium ease-standard motion-reduce:transition-none"
                  style={{ width: `${actualPct}%` }}
                />
              </div>
            </div>
          ) : (
            <div className="flex items-center justify-end">
              <button
                type="button"
                data-tactile="commit"
                data-testid={`${testId}-lock-btn`}
                onClick={commitSlider}
                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] hover:brightness-95 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <Sparkles size={13} aria-hidden="true" />
                <span>{t("p1Hook.lockEstimateBtn")}</span>
              </button>
            </div>
          )}
        </div>
      )}

      {submitted ? (
        <div
          role="status"
          data-testid={`${testId}-verdict`}
          className={`mt-2.5 flex items-start gap-2 text-[13px] leading-5 ${
            matched
              ? "text-[var(--success-foreground)]"
              : "text-[var(--warning-foreground)]"
          }`}
        >
          {matched ? (
            <CheckCircle2 size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          ) : (
            <Sparkles size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          )}
          <span>
            {matched ? t(preset.revealMatchKey) : t(preset.revealSurpriseKey)}
          </span>
        </div>
      ) : null}
    </section>
  );
}
