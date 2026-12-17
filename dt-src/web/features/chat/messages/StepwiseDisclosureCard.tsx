"use client";

import { useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Eye,
  GitBranch,
  Layers,
  X,
} from "lucide-react";
import Markdown from "@/components/common/MarkdownRenderer";
import type { StepwiseBlock } from "@/features/pedagogy/model/paragraph-fold";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface StepwiseDisclosureCardProps {
  steps: readonly StepwiseBlock[];
  language?: "zh" | "en";
  onClose: () => void;
  onBranchStep?: (stepIndex: number) => void;
}

const COPY = {
  zh: {
    regionAria: "分步精读卡片",
    title: "分步精读",
    zeroLlmBadge: "本地零消耗",
    stepProgress: (shown: number, total: number) => `已展开 ${shown} / ${total} 步`,
    nextStep: (next: number, total: number) => `显示第 ${next} 步（共 ${total} 步）`,
    revealAll: "展开全部步骤",
    collapseToOne: "收回到第 1 步",
    branchThisStep: "追问这一步",
    closeAria: "收起分步精读",
  },
  en: {
    regionAria: "Step-by-step walkthrough card",
    title: "Step-by-step",
    zeroLlmBadge: "Instant local",
    stepProgress: (shown: number, total: number) => `Showing ${shown} / ${total}`,
    nextStep: (next: number, total: number) => `Reveal step ${next} of ${total}`,
    revealAll: "Reveal all steps",
    collapseToOne: "Reset to step 1",
    branchThisStep: "Ask about this step",
    closeAria: "Close step-by-step view",
  },
} as const;

export function StepwiseDisclosureCard({
  steps,
  language = "zh",
  onClose,
  onBranchStep,
}: StepwiseDisclosureCardProps) {
  const copy = COPY[language];
  const total = steps.length;
  const [revealedCount, setRevealedCount] = useState(1);

  if (total === 0) return null;

  const clampedRevealed = Math.min(total, Math.max(1, revealedCount));
  const hasMore = clampedRevealed < total;
  const progressPercent = Math.round((clampedRevealed / total) * 100);

  return (
    <section
      data-study-actions=""
      data-testid="stepwise-disclosure-card"
      aria-label={copy.regionAria}
      className="mt-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3 text-[var(--foreground)] shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2">
        <div className="flex min-w-0 items-center gap-2">
          <Layers
            size={14}
            aria-hidden="true"
            className="shrink-0 text-[var(--primary)]"
          />
          <span className="text-xs font-semibold text-[var(--foreground)]">
            {copy.title}
          </span>
          <span className="rounded-full bg-[var(--secondary)] px-2 py-0.5 text-[11px] font-medium text-[var(--muted-foreground)] tabular-nums">
            {copy.stepProgress(clampedRevealed, total)}
          </span>
          <span className="hidden rounded-full border border-[var(--border)] px-1.5 py-0.5 text-[10px] text-[var(--muted-foreground)] sm:inline-block">
            {copy.zeroLlmBadge}
          </span>
        </div>
        <button
          type="button"
          data-testid="stepwise-close-btn"
          aria-label={copy.closeAria}
          onClick={onClose}
          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--accent)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
        >
          <X size={13} aria-hidden="true" />
        </button>
      </div>

      <div
        aria-hidden="true"
        className="mt-2 h-1 w-full overflow-hidden rounded-full bg-[var(--secondary)]"
      >
        <div
          className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-200 motion-reduce:transition-none"
          style={{ width: `${progressPercent}%` }}
        />
      </div>

      <ol className="mt-2.5 space-y-2">
        {steps.slice(0, clampedRevealed).map((step) => (
          <li key={step.index}>
            <details
              open
              data-testid={`stepwise-step-${step.index}`}
              className="group rounded-lg border border-[var(--border)] bg-background/60 px-3 py-2"
            >
              <summary className="flex cursor-pointer list-none items-center justify-between gap-2 select-none text-xs font-medium text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] [&::-webkit-details-marker]:hidden">
                <span className="flex min-w-0 items-center gap-1.5">
                  <ChevronDown
                    size={13}
                    aria-hidden="true"
                    className="shrink-0 text-[var(--muted-foreground)] transition-transform duration-150 motion-reduce:transition-none group-open:rotate-0 -rotate-90"
                  />
                  <span className="truncate">
                    <InlineMathText text={step.label} />
                  </span>
                </span>
                {onBranchStep ? (
                  <button
                    type="button"
                    data-testid={`stepwise-branch-step-${step.index}`}
                    onClick={(event) => {
                      event.preventDefault();
                      event.stopPropagation();
                      onBranchStep(step.index);
                    }}
                    className="inline-flex shrink-0 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-[11px] font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  >
                    <GitBranch
                      size={11}
                      aria-hidden="true"
                      className="text-[var(--primary)]"
                    />
                    <span>{copy.branchThisStep}</span>
                  </button>
                ) : null}
              </summary>
              <div className="mt-2 border-t border-border/70 pt-2 text-[13px] leading-relaxed">
                <Markdown content={step.body} />
              </div>
            </details>
          </li>
        ))}
      </ol>

      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 pt-1">
        <div className="flex flex-wrap items-center gap-1.5">
          {hasMore ? (
            <>
              <button
                type="button"
                data-testid="stepwise-next-btn"
                onClick={() => setRevealedCount((prev) => Math.min(total, prev + 1))}
                className="inline-flex min-h-7 items-center gap-1.5 rounded-full border border-[var(--primary)] bg-[var(--accent)] px-3 py-1 text-xs font-medium text-[var(--accent-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <ChevronRight size={13} aria-hidden="true" />
                <span>{copy.nextStep(clampedRevealed + 1, total)}</span>
              </button>
              <button
                type="button"
                data-testid="stepwise-reveal-all-btn"
                onClick={() => setRevealedCount(total)}
                className="inline-flex min-h-7 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <Eye size={12} aria-hidden="true" />
                <span>{copy.revealAll}</span>
              </button>
            </>
          ) : (
            <button
              type="button"
              data-testid="stepwise-reset-btn"
              onClick={() => setRevealedCount(1)}
              className="inline-flex min-h-7 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <span>{copy.collapseToOne}</span>
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
