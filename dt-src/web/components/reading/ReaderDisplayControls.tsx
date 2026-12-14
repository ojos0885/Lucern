"use client";

import {
  ListChevronsUpDown,
  Columns2,
  Minus,
  Plus,
  RotateCcw,
  Rows3,
  SunMoon,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";

import {
  DEFAULT_READER_DISPLAY_PREFERENCES,
  DEFAULT_FONT_SIZE,
  MAX_FONT_SIZE,
  MIN_FONT_SIZE,
  MIN_LINE_WIDTH,
  type ReaderDisplayPreferences,
} from "@/lib/reading-display-preferences";

const LINE_WIDTH_STEPS = [48, 64, 84, 104];

export function PreferenceButton({
  label,
  icon: Icon,
  active,
  disabled = false,
  onClick,
}: {
  label: string;
  icon: LucideIcon;
  active?: boolean;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <Tooltip label={label}>
      <button
        type="button"
        aria-label={label}
        data-liquid-control="icon"
        aria-pressed={active}
        disabled={disabled}
        onClick={onClick}
        className={`inline-flex size-11 shrink-0 items-center justify-center rounded-lg text-inherit transition-colors hover:bg-[color-mix(in_srgb,currentColor_8%,transparent)] focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-50 disabled:hover:bg-transparent ${
          active ? "bg-[color-mix(in_srgb,currentColor_10%,transparent)]" : ""
        }`}
      >
        <Icon size={15} />
      </button>
    </Tooltip>
  );
}

/** The text and native EPUB readers share one display preference contract. */
export function ReaderDisplayControls({
  preferences,
  onChange,
  showSpread = false,
}: {
  preferences: ReaderDisplayPreferences;
  onChange: (next: Partial<ReaderDisplayPreferences>) => void;
  showSpread?: boolean;
}) {
  const { t } = useTranslation();
  const { fontSize, lineWidth, lineHeight = 1.75, serif, readerTheme, spreadMode } = preferences;
  const percent = Math.round((fontSize / DEFAULT_FONT_SIZE) * 100);
  const rhythm = lineHeight === 1.55 ? t("reader.type.close") : lineHeight === 2 ? t("reader.type.loose") : t("reader.type.base");

  return (
    <div className="flex w-max shrink-0 items-center" role="group" aria-label={t("reader.type.fit")}>
      <PreferenceButton
        label={t("Smaller text ({{percent}}%)", { percent })}
        icon={Minus}
        disabled={fontSize <= MIN_FONT_SIZE}
        onClick={() => onChange({ fontSize: Math.max(MIN_FONT_SIZE, fontSize - 1) })}
      />
      <output className="min-w-[3em] text-center text-sm tabular-nums"
        aria-label={t("reader.type.size", { size: fontSize })}>
        {t("reader.type.pixels", { size: fontSize })}
      </output>
      <PreferenceButton
        label={t("Larger text ({{percent}}%)", { percent })}
        icon={Plus}
        disabled={fontSize >= MAX_FONT_SIZE}
        onClick={() => onChange({ fontSize: Math.min(MAX_FONT_SIZE, fontSize + 1) })}
      />
      <div className="lk-seg mx-1" role="group" aria-label={t("reader.type.font")}>
        <button type="button" aria-pressed={serif} aria-label={t("Use serif font")}
          onClick={() => onChange({ serif: true })}>{t("reader.type.book")}</button>
        <button type="button" aria-pressed={!serif} aria-label={t("Use sans-serif font")}
          onClick={() => onChange({ serif: false })}>{t("reader.type.clean")}</button>
      </div>
      <PreferenceButton
        label={t("reader.type.measure", {
          width: lineWidth,
          defaultValue: t("Change line width ({{width}} characters)", { width: lineWidth }),
        })}
        icon={Rows3}
        onClick={() => onChange({ lineWidth: LINE_WIDTH_STEPS.find(width => width > lineWidth) ?? MIN_LINE_WIDTH })}
      />
      <PreferenceButton
        label={`${t("Line spacing")} · ${rhythm}`}
        icon={ListChevronsUpDown}
        onClick={() => onChange({ lineHeight: lineHeight === 1.75 ? 2 : lineHeight === 2 ? 1.55 : 1.75 })}
      />
      <PreferenceButton
        label={t("Change reading theme")}
        icon={SunMoon}
        active={readerTheme !== "auto"}
        onClick={() =>
          onChange({
            readerTheme:
              readerTheme === "auto"
                ? "sepia"
                : readerTheme === "sepia"
                  ? "night"
                  : "auto",
          })
        }
      />
      {showSpread && (
        <PreferenceButton
          label={
            spreadMode === "none"
              ? t("Switch to two-page spread")
              : t("Switch to single-page view")
          }
          icon={Columns2}
          active={spreadMode === "auto"}
          onClick={() =>
            onChange({ spreadMode: spreadMode === "none" ? "auto" : "none" })
          }
        />
      )}
      <PreferenceButton
        label={t("Reset reading display")}
        icon={RotateCcw}
        onClick={() => onChange({ ...DEFAULT_READER_DISPLAY_PREFERENCES, lineHeight: 1.75 })}
      />
    </div>
  );
}
