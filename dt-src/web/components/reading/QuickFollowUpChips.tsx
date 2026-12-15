"use client";

import { useState, type KeyboardEvent } from "react";
import { CornerDownLeft, MessageCircleQuestion } from "lucide-react";
import { useTranslation } from "react-i18next";

export type ZeroTypingChipId = "plain" | "example" | "why_step" | "compare";

export interface ZeroTypingFollowUpChip {
  id: ZeroTypingChipId;
  labelKey: string;
  promptKey: string;
}

export const ZERO_TYPING_FOLLOWUP_CHIPS: readonly ZeroTypingFollowUpChip[] = [
  {
    id: "plain",
    labelKey: "readingSpeed.followUp.chipPlain",
    promptKey: "readingSpeed.followUp.promptPlain",
  },
  {
    id: "example",
    labelKey: "readingSpeed.followUp.chipExample",
    promptKey: "readingSpeed.followUp.promptExample",
  },
  {
    id: "why_step",
    labelKey: "readingSpeed.followUp.chipWhyStep",
    promptKey: "readingSpeed.followUp.promptWhyStep",
  },
  {
    id: "compare",
    labelKey: "readingSpeed.followUp.chipCompare",
    promptKey: "readingSpeed.followUp.promptCompare",
  },
] as const;

export function QuickFollowUpPanel({
  onSubmitPrompt,
  testIdPrefix = "quick-followup",
  autoFocusInput = false,
}: {
  onSubmitPrompt: (prompt: string, chipId?: ZeroTypingChipId) => void;
  testIdPrefix?: string;
  autoFocusInput?: boolean;
}) {
  const { t } = useTranslation();
  const [customNote, setCustomNote] = useState("");

  const submitCustom = () => {
    const trimmed = customNote.trim();
    if (!trimmed) return;
    setCustomNote("");
    onSubmitPrompt(trimmed);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submitCustom();
    }
  };

  return (
    <div
      data-testid={`${testIdPrefix}-panel`}
      aria-label={t("readingSpeed.followUp.chipsAria")}
      className="mt-1.5 space-y-1.5 border-t border-[var(--border)] pt-1.5"
    >
      <div className="flex flex-wrap items-center gap-1">
        {ZERO_TYPING_FOLLOWUP_CHIPS.map((chip) => (
          <button
            key={chip.id}
            type="button"
            data-testid={`${testIdPrefix}-chip-${chip.id}`}
            onClick={() => onSubmitPrompt(t(chip.promptKey), chip.id)}
            className="inline-flex h-7 shrink-0 items-center rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
          >
            {t(chip.labelKey)}
          </button>
        ))}
      </div>
      <div className="flex items-center gap-1">
        <input
          type="text"
          autoFocus={autoFocusInput}
          data-testid={`${testIdPrefix}-custom-input`}
          value={customNote}
          onChange={(event) => setCustomNote(event.target.value)}
          onKeyDown={handleKeyDown}
          aria-label={t("readingSpeed.followUp.customAria")}
          placeholder={t("readingSpeed.followUp.customPlaceholder")}
          className="h-7 min-w-0 flex-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-xs text-[var(--foreground)] outline-none transition-colors placeholder:text-[var(--muted-foreground)] focus:border-[var(--ring)]"
        />
        <button
          type="button"
          data-testid={`${testIdPrefix}-custom-send`}
          disabled={!customNote.trim()}
          onClick={submitCustom}
          aria-label={t("readingSpeed.followUp.send")}
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded-lg bg-[var(--primary)] px-2 text-xs font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <CornerDownLeft size={12} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

export function QuickFollowUpTrigger({
  expanded,
  onToggle,
  testId = "quick-followup-trigger",
}: {
  expanded: boolean;
  onToggle: () => void;
  testId?: string;
}) {
  const { t } = useTranslation();
  return (
    <span className="inline-flex items-center gap-1">
      <button
        type="button"
        data-testid={testId}
        aria-expanded={expanded}
        aria-label={t("readingSpeed.followUp.triggerAria")}
        onClick={onToggle}
        className={`inline-flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-2.5 text-xs font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
          expanded
            ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
            : "border-[var(--primary)] bg-[var(--warning-surface)] text-[var(--warning-foreground)] hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)]"
        }`}
      >
        <MessageCircleQuestion size={13} aria-hidden="true" className="shrink-0" />
        <span>{t("readingSpeed.followUp.trigger")}</span>
      </button>
      {/* Reserved unobtrusive extension slot for v1.3.0 follow-up actions */}
      <span data-v130-extension-slot="reserved" hidden aria-hidden="true" />
    </span>
  );
}
