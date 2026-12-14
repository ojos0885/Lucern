"use client";

import { useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import {
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Compass,
  Repeat2,
  Shuffle,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export type ExamVariantDifficulty = "foundation" | "standard" | "challenge";

export type ExamVariantQuestionType =
  | "calculation"
  | "parameter_range"
  | "inverse_design"
  | "proof_boundary"
  | "graph_experiment";

export interface ExamVariantPreviewItem {
  variant_id: string;
  variant_index: 1 | 2 | 3;
  title: string;
  change_point: string;
  opening_move: string;
  common_trap: string;
  difficulty: ExamVariantDifficulty;
  question_type: ExamVariantQuestionType;
  difficulty_label?: string;
  question_type_label?: string;
  preview_prompt?: string;
}

export interface ExamVariantPreviewCardProps {
  topic?: string;
  variants: readonly ExamVariantPreviewItem[];
  language?: string;
  defaultExpanded?: boolean;
  defaultActiveIndex?: number;
  onSelectVariant?: (variant: ExamVariantPreviewItem) => void;
  onTryVariant?: (variant: ExamVariantPreviewItem) => void;
  className?: string;
}

const COPY = {
  zh: {
    heading: "考官换壳 · 3 变式预览",
    subtitle: "过关后提前看清 3 种高频改法，考试换壳也能一眼起手。",
    collapseLabel: "收起变式预览",
    expandLabel: "展开变式预览",
    tablistAria: "切换 3 个考法变式",
    variantBadgePrefix: "变式",
    changePointLabel: "改变点",
    openingMoveLabel: "起手式",
    commonTrapLabel: "易错坑",
    sampleShellLabel: "换壳样例",
    tryVariantBtn: "演练此变式",
    difficulty: {
      foundation: "基础变式",
      standard: "高频考法",
      challenge: "压轴拉分",
    },
    questionType: {
      calculation: "计算求解",
      parameter_range: "含参临界",
      inverse_design: "逆向设问",
      proof_boundary: "边界辨析",
      graph_experiment: "图像与实验",
    },
  },
  en: {
    heading: "Examiner Twists · 3 Variant Previews",
    subtitle:
      "Preview 3 common ways exams disguise this concept so you spot the opening move immediately.",
    collapseLabel: "Collapse variant previews",
    expandLabel: "Expand variant previews",
    tablistAria: "Switch among 3 exam variants",
    variantBadgePrefix: "Variant ",
    changePointLabel: "Change Point",
    openingMoveLabel: "Opening Move",
    commonTrapLabel: "Common Trap",
    sampleShellLabel: "Sample Shell",
    tryVariantBtn: "Practice this variant",
    difficulty: {
      foundation: "Core Variant",
      standard: "High-Yield Exam",
      challenge: "Stretch Variant",
    },
    questionType: {
      calculation: "Computation",
      parameter_range: "Parameter Bounds",
      inverse_design: "Inverse Setup",
      proof_boundary: "Boundary & Proof",
      graph_experiment: "Graph & Lab",
    },
  },
} as const;

const DIFFICULTY_BADGE_CLASSES: Record<ExamVariantDifficulty, string> = {
  foundation: "bg-success-surface text-success-foreground border border-[var(--border)]",
  standard: "bg-info-surface text-info-foreground border border-[var(--border)]",
  challenge: "bg-warning-surface text-warning-foreground border border-[var(--border)]",
};

export function ExamVariantPreviewCard({
  topic,
  variants,
  language,
  defaultExpanded = true,
  defaultActiveIndex = 0,
  onSelectVariant,
  onTryVariant,
  className = "",
}: ExamVariantPreviewCardProps) {
  const { i18n } = useTranslation();
  const baseId = useId();
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const resolvedLang: "zh" | "en" = (language || i18n.language || "zh")
    .toLowerCase()
    .startsWith("en")
    ? "en"
    : "zh";
  const copy = COPY[resolvedLang];

  const cleanVariants = useMemo(() => {
    const out: ExamVariantPreviewItem[] = [];
    const seenIds = new Set<string>();
    const seenTitles = new Set<string>();
    const seenChanges = new Set<string>();
    const fp = (s: string) =>
      String(s || "")
        .toLowerCase()
        .replace(/[\s,.;:!?，。；：！？、·\-—_()（）[\]【】"'`]+/g, "");
    for (const item of variants) {
      if (out.length >= 3) break;
      const idKey = item.variant_id || `${item.variant_index}:${item.title}`;
      const titleKey = fp(item.title);
      const changeKey = fp(item.change_point);
      if (
        seenIds.has(idKey) ||
        (titleKey && seenTitles.has(titleKey)) ||
        (changeKey && seenChanges.has(changeKey))
      ) {
        continue;
      }
      seenIds.add(idKey);
      if (titleKey) seenTitles.add(titleKey);
      if (changeKey) seenChanges.add(changeKey);
      out.push(item);
    }
    return out;
  }, [variants]);

  const initialSafePos = Number.isFinite(defaultActiveIndex)
    ? Math.max(0, Math.floor(defaultActiveIndex))
    : 0;
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [activePos, setActivePos] = useState(initialSafePos);

  if (cleanVariants.length === 0) return null;

  const numericPos = Number.isFinite(activePos) ? Math.floor(activePos) : 0;
  const safePos = Math.min(Math.max(0, numericPos), cleanVariants.length - 1);
  const active = cleanVariants[safePos];

  const selectPos = (nextPos: number, moveFocus = false) => {
    const bounded = Math.min(Math.max(0, nextPos), cleanVariants.length - 1);
    setActivePos(bounded);
    if (moveFocus) {
      tabRefs.current[bounded]?.focus();
    }
    const chosen = cleanVariants[bounded];
    if (chosen) {
      onSelectVariant?.(chosen);
    }
  };

  const handleTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, idx: number) => {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      selectPos((idx + 1) % cleanVariants.length, true);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      selectPos((idx - 1 + cleanVariants.length) % cleanVariants.length, true);
    } else if (event.key === "Home") {
      event.preventDefault();
      selectPos(0, true);
    } else if (event.key === "End") {
      event.preventDefault();
      selectPos(cleanVariants.length - 1, true);
    }
  };

  const diffBadgeClass =
    DIFFICULTY_BADGE_CLASSES[active.difficulty] ?? DIFFICULTY_BADGE_CLASSES.standard;
  const diffLabel =
    active.difficulty_label?.trim() ||
    copy.difficulty[active.difficulty] ||
    copy.difficulty.standard;
  const typeLabel =
    active.question_type_label?.trim() ||
    copy.questionType[active.question_type] ||
    copy.questionType.calculation;
  const panelId = `${baseId}-panel`;
  const activeTabId = `${baseId}-tab-${safePos}`;

  return (
    <section
      data-testid="exam-variant-preview-card"
      aria-label={copy.heading}
      className={`overflow-hidden rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] text-[var(--card-foreground)] ${className}`.trim()}
    >
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--secondary)] px-4 py-3">
        <div className="min-w-0 flex-1 space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <Shuffle
              size={14}
              aria-hidden="true"
              className="shrink-0 text-[var(--primary)]"
            />
            <h3 className="text-[13.5px] font-semibold text-[var(--foreground)]">
              {copy.heading}
            </h3>
            {topic?.trim() ? (
              <span className="truncate rounded-full border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-xs font-medium text-[var(--foreground-secondary)]">
                <InlineMathText text={topic.trim()} inlineDisplayMath />
              </span>
            ) : null}
          </div>
          <p className="text-xs text-[var(--muted-foreground)]">
            {copy.subtitle}
          </p>
        </div>

        <button
          type="button"
          data-testid="exam-variant-collapse-toggle"
          aria-expanded={expanded}
          aria-label={expanded ? copy.collapseLabel : copy.expandLabel}
          onClick={() => setExpanded((prev) => !prev)}
          className="inline-flex min-h-[32px] min-w-[32px] shrink-0 items-center justify-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
        >
          {expanded ? (
            <ChevronUp size={15} aria-hidden="true" />
          ) : (
            <ChevronDown size={15} aria-hidden="true" />
          )}
        </button>
      </header>

      {expanded ? (
        <div className="space-y-3 p-4">
          <div
            role="tablist"
            aria-label={copy.tablistAria}
            className="flex flex-wrap gap-2"
          >
            {cleanVariants.map((item, idx) => {
              const selected = idx === safePos;
              const displayIndex = idx + 1;
              const badge = `${copy.variantBadgePrefix}${item.variant_index || displayIndex}`;
              return (
                <button
                  key={item.variant_id || idx}
                  ref={(el) => {
                    tabRefs.current[idx] = el;
                  }}
                  id={`${baseId}-tab-${idx}`}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  aria-controls={panelId}
                  tabIndex={selected ? 0 : -1}
                  data-testid={`exam-variant-tab-${displayIndex}`}
                  onClick={() => selectPos(idx)}
                  onKeyDown={(e) => handleTabKeyDown(e, idx)}
                  className={`inline-flex min-h-[34px] min-w-0 items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                    selected
                      ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                      : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                  }`}
                >
                  <span className="shrink-0 font-semibold">{badge}</span>
                  <span className="truncate">
                    <InlineMathText text={item.title} inlineDisplayMath />
                  </span>
                </button>
              );
            })}
          </div>

          <div
            id={panelId}
            role="tabpanel"
            aria-labelledby={activeTabId}
            data-testid="exam-variant-panel"
            className="space-y-3 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3.5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="min-w-0 text-sm font-semibold text-[var(--foreground)]">
                <InlineMathText text={active.title} inlineDisplayMath />
              </h4>
              <div className="flex flex-wrap items-center gap-1.5">
                <span
                  data-testid="exam-variant-difficulty-badge"
                  className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${diffBadgeClass}`}
                >
                  {diffLabel}
                </span>
                <span
                  data-testid="exam-variant-type-badge"
                  className="inline-flex items-center rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-0.5 text-xs font-medium text-[var(--foreground-secondary)]"
                >
                  {typeLabel}
                </span>
              </div>
            </div>

            {active.preview_prompt?.trim() ? (
              <div
                data-testid="exam-variant-sample-shell"
                className="rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-xs leading-relaxed text-[var(--foreground)]"
              >
                <span className="mr-1.5 font-semibold text-[var(--muted-foreground)]">
                  {copy.sampleShellLabel}
                </span>
                <InlineMathText
                  text={active.preview_prompt.trim()}
                  inlineDisplayMath
                />
              </div>
            ) : null}

            <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
              <div
                data-testid="exam-variant-change-point"
                className="space-y-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] p-3"
              >
                <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--foreground)]">
                  <Repeat2
                    size={13}
                    aria-hidden="true"
                    className="shrink-0 text-[var(--primary)]"
                  />
                  <span>{copy.changePointLabel}</span>
                </div>
                <p className="text-xs leading-relaxed text-[var(--foreground-secondary)]">
                  <InlineMathText text={active.change_point} inlineDisplayMath />
                </p>
              </div>

              <div
                data-testid="exam-variant-opening-move"
                className="space-y-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-info-surface p-3"
              >
                <div className="flex items-center gap-1.5 text-xs font-semibold text-info-foreground">
                  <Compass size={13} aria-hidden="true" className="shrink-0" />
                  <span>{copy.openingMoveLabel}</span>
                </div>
                <p className="text-xs leading-relaxed text-info-foreground">
                  <InlineMathText text={active.opening_move} inlineDisplayMath />
                </p>
              </div>

              <div
                data-testid="exam-variant-common-trap"
                className="space-y-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-warning-surface p-3"
              >
                <div className="flex items-center gap-1.5 text-xs font-semibold text-warning-foreground">
                  <AlertTriangle
                    size={13}
                    aria-hidden="true"
                    className="shrink-0"
                  />
                  <span>{copy.commonTrapLabel}</span>
                </div>
                <p className="text-xs leading-relaxed text-warning-foreground">
                  <InlineMathText text={active.common_trap} inlineDisplayMath />
                </p>
              </div>
            </div>

            {onTryVariant ? (
              <div className="flex justify-end">
                <button
                  type="button"
                  data-testid="exam-variant-try-btn"
                  onClick={() => onTryVariant(active)}
                  className="inline-flex min-h-[32px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--primary)] bg-[var(--accent)] px-3 py-1 text-xs font-semibold text-[var(--accent-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                >
                  <span>{copy.tryVariantBtn}</span>
                  <ArrowRight size={12.5} aria-hidden="true" />
                </button>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}

export default ExamVariantPreviewCard;
