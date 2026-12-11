"use client";

import {
  BookOpen,
  CalendarClock,
  ClipboardList,
  Flame,
  LineChart,
  RotateCcw,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { STEM_ATLAS_SUBJECTS } from "@/features/pedagogy/data/stem-atlas-catalog";
import type { KaoyanTrack } from "@/lib/learning-api";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { WarmSelect } from "@/shared/ui/WarmSelect";

export type CockpitPane =
  | "classroom"
  | "heatmap"
  | "diagnosis"
  | "today"
  | "archive";

export interface SubjectCockpitBarProps {
  activePane: CockpitPane;
  onPaneChange: (pane: CockpitPane) => void;
  currentSubjectId?: string | null;
  subjectLabel: string;
  kaoyanTrack?: KaoyanTrack | null;
  onOpenPacingDrawer: () => void;
  onSwitchSubject?: (subjectId: string) => void;
  switchingSubject?: boolean;
  className?: string;
  learningStage?: "learn" | "practice";
  onLearningStageChange?: (stage: "learn" | "practice") => void;
  showStageSwitch?: boolean;
}

const UNIV_MATH_SUBJECTS = new Set(["u_calc", "u_linalg", "u_prob"]);

const KAOYAN_PILL_META: Record<
  Exclude<KaoyanTrack, "all">,
  { key: string; defaultLabel: string }
> = {
  M1: {
    key: "phase4_ui.kaoyan.pillOne",
    defaultLabel: "Grad Math I",
  },
  M2: {
    key: "phase4_ui.kaoyan.pillTwo",
    defaultLabel: "Grad Math II",
  },
  M3: {
    key: "phase4_ui.kaoyan.pillThree",
    defaultLabel: "Grad Math III",
  },
};

const COCKPIT_TABS: ReadonlyArray<{
  id: CockpitPane;
  labelKey: string;
  defaultLabel?: string;
  icon: typeof BookOpen;
}> = [
  { id: "classroom", labelKey: "phase1_ui.cockpit.tab.classroom", icon: BookOpen },
  {
    id: "heatmap",
    labelKey: "phase1_ui.cockpit.tab.heatmap",
    defaultLabel: "Exam Heatmap",
    icon: Flame,
  },
  { id: "diagnosis", labelKey: "phase1_ui.cockpit.tab.diagnosis", icon: LineChart },
  { id: "today", labelKey: "phase1_ui.cockpit.tab.today", icon: RotateCcw },
  { id: "archive", labelKey: "phase1_ui.cockpit.tab.archive", icon: ClipboardList },
];

export function SubjectCockpitBar({
  activePane,
  onPaneChange,
  currentSubjectId,
  subjectLabel,
  kaoyanTrack,
  onOpenPacingDrawer,
  onSwitchSubject,
  switchingSubject = false,
  className = "",
  learningStage = "practice",
  onLearningStageChange,
  showStageSwitch = false,
}: SubjectCockpitBarProps) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("zh");
  const isUnivMath = Boolean(
    currentSubjectId && UNIV_MATH_SUBJECTS.has(currentSubjectId),
  );
  const pillMeta =
    isUnivMath &&
    kaoyanTrack &&
    kaoyanTrack !== "all" &&
    kaoyanTrack in KAOYAN_PILL_META
      ? KAOYAN_PILL_META[kaoyanTrack]
      : null;
  const pillLabel = pillMeta
    ? t(pillMeta.key, {
        defaultValue: pillMeta.defaultLabel,
      })
    : null;

  return (
    <div
      data-testid="subject-cockpit-bar"
      className={`flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--card)] px-3 py-1 sm:min-h-[34px] sm:px-4 ${className}`}
    >
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        {onSwitchSubject ? (
          <WarmSelect
            ariaLabel={t("phase1_ui.cockpit.subjectLabel")}
            testId="cockpit-subject-select"
            sizeVariant="sm"
            searchable={false}
            disabled={switchingSubject}
            value={currentSubjectId || ""}
            placeholder={subjectLabel}
            onChange={(nextSubjectId) => {
              if (nextSubjectId) {
                onSwitchSubject(nextSubjectId);
              }
            }}
            className="w-auto min-w-[116px] max-w-[172px] bg-[var(--background)] text-[13px] font-medium"
            options={[
              ...(!currentSubjectId
                ? [{ value: "", label: subjectLabel, disabled: true }]
                : []),
              ...STEM_ATLAS_SUBJECTS.map((subj) => ({
                value: subj.subjectId,
                label: zh ? subj.nameZh : subj.nameEn,
              })),
            ]}
          />
        ) : (
          <span className="truncate px-1 text-[13px] font-semibold text-[var(--foreground)]">
            <InlineMathText text={subjectLabel} inlineDisplayMath />
          </span>
        )}

        <nav
          role="tablist"
          aria-label={t("phase1_ui.cockpit.ariaLabel")}
          className="inline-flex max-w-full flex-wrap items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] p-0.5"
        >
          {COCKPIT_TABS.map((tab) => {
            const Icon = tab.icon;
            const selected = activePane === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={selected}
                data-testid={`cockpit-tab-${tab.id}`}
                onClick={() => onPaneChange(tab.id)}
                className={`inline-flex min-h-[44px] items-center gap-1.5 whitespace-nowrap rounded-[var(--dt-radius-sm)] px-3 text-[13px] transition-[background-color,color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)] sm:min-h-[32px] ${
                  selected
                    ? "bg-[var(--card)] font-semibold text-[var(--primary)]"
                    : "font-medium text-[var(--foreground-secondary)] hover:text-[var(--foreground)]"
                }`}
              >
                <Icon size={14} aria-hidden="true" />
                <span>
                  {tab.defaultLabel
                    ? t(tab.labelKey, { defaultValue: tab.defaultLabel })
                    : t(tab.labelKey)}
                </span>
              </button>
            );
          })}
        </nav>
      </div>

      <div className="flex shrink-0 flex-wrap items-center gap-2">
        {showStageSwitch &&
        activePane === "classroom" &&
        onLearningStageChange ? (
          <div
            role="group"
            aria-label={t("whiteboard.stageTabLearn", {
              defaultValue: "Whiteboard Lesson",
            })}
            className="inline-flex items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] p-0.5"
          >
            <button
              type="button"
              data-testid="mastery-stage-learn-btn"
              aria-pressed={learningStage === "learn"}
              onClick={() => onLearningStageChange("learn")}
              className={`inline-flex min-h-[44px] items-center gap-1.5 whitespace-nowrap rounded-[var(--dt-radius-sm)] px-2.5 text-[12.5px] transition-colors sm:min-h-[30px] ${
                learningStage === "learn"
                  ? "bg-[var(--card)] font-semibold text-[var(--primary)]"
                  : "font-medium text-[var(--foreground-secondary)] hover:text-[var(--foreground)]"
              }`}
            >
              <span>
                {t("whiteboard.stageTabLearn", {
                  defaultValue: "Whiteboard Lesson",
                })}
              </span>
            </button>
            <button
              type="button"
              data-testid="mastery-stage-practice-btn"
              aria-pressed={learningStage === "practice"}
              onClick={() => onLearningStageChange("practice")}
              className={`inline-flex min-h-[44px] items-center gap-1.5 whitespace-nowrap rounded-[var(--dt-radius-sm)] px-2.5 text-[12.5px] transition-colors sm:min-h-[30px] ${
                learningStage === "practice"
                  ? "bg-[var(--card)] font-semibold text-[var(--primary)]"
                  : "font-medium text-[var(--foreground-secondary)] hover:text-[var(--foreground)]"
              }`}
            >
              <span>
                {t("whiteboard.stageTabPractice", {
                  defaultValue: "Zen Practice",
                })}
              </span>
            </button>
          </div>
        ) : null}
        {pillLabel ? (
          <button
            type="button"
            data-testid="cockpit-kaoyan-pill"
            onClick={onOpenPacingDrawer}
            className="inline-flex min-h-[44px] shrink-0 items-center rounded-[var(--dt-radius-full)] border border-[var(--warning)] bg-[var(--warning-surface)] px-3 text-[12.5px] font-medium text-[var(--warning-foreground)] transition-[border-color,background-color,color] duration-150 motion-reduce:transition-none hover:border-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] sm:min-h-[34px]"
          >
            {pillLabel}
          </button>
        ) : null}
        <button
          type="button"
          data-testid="cockpit-pacing-btn"
          onClick={onOpenPacingDrawer}
          className="inline-flex min-h-[44px] shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[13px] font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] sm:min-h-[32px]"
        >
          <CalendarClock size={14} className="text-[var(--primary)]" aria-hidden="true" />
          <span>{t("phase1_ui.cockpit.pacingBtn")}</span>
        </button>
      </div>
    </div>
  );
}
