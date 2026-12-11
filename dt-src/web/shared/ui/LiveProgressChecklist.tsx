"use client";

import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { ProgressStepGlyph } from "./ProgressStepGlyph";
import type {
  ChecklistVariant,
  ProgressRecoveryActionKind,
  ProgressStepItem,
  ProgressStepStatus,
} from "./progress-checklist-types";
import { cn } from "./styles";
import { useChecklistAutoSettle } from "./useChecklistAutoSettle";

export interface LiveProgressChecklistProps {
  mode: "execution" | "study";
  variant: ChecklistVariant;
  steps: ProgressStepItem[];
  /** execution mode defaults to true; degrades to in-place retirement (Δh=0) if downstream content painted. */
  autoCollapseOnSettle?: boolean;
  /** True once any sibling content below the checklist has painted (monotonic zero-CLS guard). */
  hasDownstreamContent?: boolean;
  /** Historical/restored turns mount collapsed at frame 0. */
  defaultCollapsed?: boolean;
  summaryLabel?: string;
  /** Tabular-nums reading (e.g. "8.2s" or "4/12"). Strictly isolated outside aria-live. */
  summaryDetail?: string;
  live?: boolean;
  renderStepDetail?: (step: ProgressStepItem) => ReactNode;
  onSelectStep?: (step: ProgressStepItem) => void;
  onAction?: (action: ProgressRecoveryActionKind, step?: ProgressStepItem) => void;
  ariaLabel?: string;
  dataTestId?: string;
  className?: string;
}

function deriveSummaryStatus(steps: ProgressStepItem[], live?: boolean): ProgressStepStatus {
  if (steps.some((s) => s.status === "failed")) return "failed";
  if (steps.some((s) => s.status === "waiting_approval")) return "waiting_approval";
  if (steps.some((s) => s.status === "paused")) return "paused";
  if (live || steps.some((s) => s.status === "in_progress")) return "in_progress";
  if (steps.length > 0 && steps.every((s) => s.status === "done" || s.status === "skipped")) {
    return "done";
  }
  return "pending";
}

function statusTextKey(status: ProgressStepStatus): string {
  return `checklist.status.${status}`;
}

export function LiveProgressChecklist({
  mode,
  variant,
  steps,
  autoCollapseOnSettle = true,
  hasDownstreamContent = false,
  defaultCollapsed = false,
  summaryLabel,
  summaryDetail,
  live,
  renderStepDetail,
  onSelectStep,
  onAction,
  ariaLabel,
  dataTestId,
  className,
}: LiveProgressChecklistProps) {
  const { t } = useTranslation();
  const listId = useId();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [expandedTechIds, setExpandedTechIds] = useState<Record<string, boolean>>({});
  const [tabHidden, setTabHidden] = useState<boolean>(false);

  useEffect(() => {
    if (typeof document === "undefined") return;
    const onVis = () => setTabHidden(Boolean(document.hidden));
    onVis();
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, []);

  const { expanded, retiredInPlace, isSettled, toggleExpanded, collapseFromKeyboard } =
    useChecklistAutoSettle({
      mode,
      steps,
      autoCollapseOnSettle,
      hasDownstreamContent,
      defaultCollapsed,
    });

  const summaryStatus = useMemo(() => deriveSummaryStatus(steps, live), [steps, live]);
  const doneCount = useMemo(() => steps.filter((s) => s.status === "done").length, [steps]);
  const skippedCount = useMemo(() => steps.filter((s) => s.status === "skipped").length, [steps]);

  const resolvedSummaryLabel = useMemo(() => {
    if (summaryLabel) return summaryLabel;
    if (summaryStatus === "failed") {
      return t("checklist.summary.failed", { defaultValue: "Action needed" });
    }
    if (summaryStatus === "paused") {
      return t("checklist.summary.paused", { defaultValue: "Paused" });
    }
    if (summaryStatus === "waiting_approval") {
      return t("checklist.summary.waitingApproval", { defaultValue: "Waiting for confirmation" });
    }
    if (summaryStatus === "in_progress") {
      const current = steps.find((s) => s.status === "in_progress");
      return current?.title || t("checklist.summary.running", { defaultValue: "Working…" });
    }
    if (isSettled) {
      return skippedCount > 0
        ? t("checklist.summary.completedWithSkipped", {
            done: doneCount,
            skipped: skippedCount,
            defaultValue: `Completed ${doneCount} steps (${skippedCount} skipped)`,
          })
        : t("checklist.summary.completed", {
            count: doneCount,
            defaultValue: `Completed ${doneCount} steps`,
          });
    }
    return t("checklist.summary.progress", {
      done: doneCount,
      total: steps.length,
      defaultValue: `${doneCount}/${steps.length}`,
    });
  }, [doneCount, isSettled, skippedCount, steps, summaryLabel, summaryStatus, t]);

  // Discrete transition-only screen-reader announcement (strictly excludes elapsed timers/details)
  const srAnnouncement = useMemo(() => {
    if (steps.length === 0) return "";
    const active = steps.find(
      (s) =>
        s.status === "failed" ||
        s.status === "paused" ||
        s.status === "waiting_approval" ||
        s.status === "in_progress",
    );
    if (active) {
      return `${active.title}: ${t(statusTextKey(active.status), { defaultValue: active.status })}`;
    }
    if (isSettled) {
      return resolvedSummaryLabel;
    }
    return "";
  }, [isSettled, resolvedSummaryLabel, steps, t]);

  if (steps.length === 0) return null;

  const isInlineQuiet = variant === "inline-quiet";
  const isCardCompact = variant === "card-compact";
  const isRailStudy = variant === "rail-study";
  const collapsible = !isRailStudy;

  const handleFoldKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape" && collapsible && expanded) {
      event.preventDefault();
      event.stopPropagation();
      collapseFromKeyboard();
      triggerRef.current?.focus();
    }
  };

  return (
    <section
      className={cn(
        "dt-checklist",
        isInlineQuiet && "dt-checklist--inline-quiet",
        isCardCompact &&
          "dt-checklist--card-compact rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2.5",
        isRailStudy && "dt-checklist--rail-study",
        className,
      )}
      data-testid={dataTestId}
      data-mode={mode}
      data-variant={variant}
      data-open={expanded ? "true" : "false"}
      data-retired-inplace={retiredInPlace ? "true" : "false"}
      data-anim-paused={tabHidden ? "true" : "false"}
      aria-label={ariaLabel || resolvedSummaryLabel}
    >
      {/* Discrete status announcements only — timers and numeric counters stay strictly outside */}
      <span className="sr-only" role="status" aria-live="polite" aria-atomic="true">
        {srAnnouncement}
      </span>

      {collapsible ? (
        <button
          ref={triggerRef}
          type="button"
          aria-expanded={expanded}
          aria-controls={listId}
          onClick={toggleExpanded}
          className={cn(
            "dt-checklist__trigger dt-checklist__summary flex w-full items-center justify-between gap-2 rounded-lg text-left",
            isInlineQuiet ? "min-h-8 px-1.5 py-1" : "min-h-8 px-1 py-0.5",
          )}
        >
          <span className="flex min-w-0 items-center gap-2">
            <ProgressStepGlyph status={summaryStatus} className="mt-0" />
            <span
              className={cn(
                "truncate",
                isInlineQuiet
                  ? "text-[13px] leading-[1.45] font-medium"
                  : "text-[13px] leading-[1.45] font-medium",
                summaryStatus === "failed"
                  ? "text-[var(--danger-text)]"
                  : summaryStatus === "done" || retiredInPlace
                    ? "text-[var(--muted-foreground)]"
                    : "text-[var(--foreground)]",
              )}
            >
              {resolvedSummaryLabel}
            </span>
          </span>
          <span className="flex shrink-0 items-center gap-1.5">
            {summaryDetail ? (
              <span className="dt-checklist__meta text-[var(--muted-foreground)]">
                {summaryDetail}
              </span>
            ) : null}
            {expanded ? (
              <ChevronDown className="size-3.5 text-[var(--muted-foreground)]" aria-hidden="true" />
            ) : (
              <ChevronRight className="size-3.5 text-[var(--muted-foreground)]" aria-hidden="true" />
            )}
          </span>
        </button>
      ) : summaryLabel ? (
        <div className="mb-2 flex items-center justify-between gap-2 px-1">
          <span className="text-[13px] leading-[1.45] font-medium text-[var(--foreground)]">
            {summaryLabel}
          </span>
          {summaryDetail ? (
            <span className="dt-checklist__meta text-[var(--muted-foreground)]">
              {summaryDetail}
            </span>
          ) : null}
        </div>
      ) : null}

      <div
        id={listId}
        className={cn(collapsible && "dt-checklist__fold")}
        data-open={expanded ? "true" : "false"}
        aria-hidden={collapsible ? !expanded : undefined}
        inert={collapsible && !expanded ? true : undefined}
        onKeyDown={handleFoldKeyDown}
      >
        <div className={cn(collapsible && "dt-checklist__fold-inner")}>
          <ol
            role="list"
            aria-label={ariaLabel || resolvedSummaryLabel}
            className={cn(
              "dt-checklist__list m-0 list-none p-0",
              isInlineQuiet && "dt-checklist__list--inline-quiet mt-1.5 ml-2 pl-3",
              isCardCompact && "mt-2 space-y-1.5",
              isRailStudy && "dt-checklist__list--rail space-y-1",
            )}
          >
            {steps.map((step) => {
              const isCurrent = step.status === "in_progress";
              const isFailed = step.status === "failed";
              const isPaused = step.status === "paused" || step.status === "waiting_approval";
              const isDoneOrSkipped = step.status === "done" || step.status === "skipped";
              const techOpen = Boolean(expandedTechIds[step.id]);
              const statusSr = t(statusTextKey(step.status), { defaultValue: step.status });

              const rowContent = (
                <div className="flex min-w-0 flex-1 flex-col gap-1">
                  <div className="flex min-w-0 items-start justify-between gap-2">
                    <span
                      className={cn(
                        "dt-checklist__title line-clamp-2 min-w-0 flex-1",
                        isFailed
                          ? "text-[var(--danger-text)] font-medium"
                          : isCurrent
                            ? mode === "execution"
                              ? "text-[var(--foreground)] font-semibold"
                              : "text-[var(--foreground)] font-medium"
                            : isDoneOrSkipped
                              ? "text-[var(--muted-foreground)] font-normal"
                              : "text-[var(--foreground-secondary)] font-normal",
                      )}
                    >
                      {step.title}
                    </span>
                    {step.detail ? (
                      <span className="dt-checklist__meta shrink-0 pt-[2px] text-[var(--muted-foreground)]">
                        {step.detail}
                      </span>
                    ) : null}
                  </div>

                  {step.reason ? (
                    <p
                      className={cn(
                        "m-0 text-[12px] leading-[1.45]",
                        isFailed
                          ? "text-[var(--danger-text)]"
                          : isPaused
                            ? "text-[var(--warning-foreground)]"
                            : "text-[var(--muted-foreground)]",
                      )}
                    >
                      {step.reason}
                    </p>
                  ) : null}

                  {step.checkpointSaved ? (
                    <span className="inline-flex w-fit items-center rounded-md bg-[var(--warning-surface)] px-1.5 py-0.5 text-[12px] leading-[1.35] text-[var(--warning-foreground)]">
                      {t("checklist.checkpointSaved", {
                        defaultValue: "Progress saved",
                      })}
                    </span>
                  ) : null}

                  {renderStepDetail ? renderStepDetail(step) : null}

                  {(step.actions && step.actions.length > 0) || step.technicalDetail ? (
                    <div className="mt-1 flex flex-wrap items-center justify-end gap-1.5">
                      {step.technicalDetail ? (
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedTechIds((prev) => ({
                              ...prev,
                              [step.id]: !prev[step.id],
                            }))
                          }
                          className="dt-checklist__action rounded-md px-2 py-1 text-[12px] text-[var(--muted-foreground)] underline-offset-2 hover:underline"
                        >
                          {t("checklist.action.viewTechnicalDetails", {
                            defaultValue: "Technical details",
                          })}
                        </button>
                      ) : null}
                      {step.actions?.map((act) => (
                        <button
                          key={`${step.id}-${act.kind}`}
                          type="button"
                          disabled={act.disabled}
                          onClick={() => onAction?.(act.kind, step)}
                          className={cn(
                            "dt-checklist__action rounded-lg border px-2.5 py-1 text-[12px] font-medium disabled:opacity-50",
                            act.primary
                              ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                              : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)]",
                          )}
                        >
                          {act.label}
                        </button>
                      ))}
                    </div>
                  ) : null}

                  {step.technicalDetail && techOpen ? (
                    <pre className="m-0 mt-1 max-h-32 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--background)] p-2 text-[12px] leading-[1.4] text-[var(--muted-foreground)] whitespace-pre-wrap break-words">
                      {step.technicalDetail}
                    </pre>
                  ) : null}
                </div>
              );

              return (
                <li
                  key={step.id}
                  aria-current={isCurrent ? "step" : undefined}
                  data-step-id={step.id}
                  data-step-status={step.status}
                  className={cn(
                    "dt-checklist__row flex items-start gap-2 rounded-lg px-1.5 py-1",
                    isFailed && "dt-checklist__row--failed px-2 py-1.5",
                    isPaused && "dt-checklist__row--paused px-2 py-1.5",
                    isRailStudy && isCurrent && "dt-checklist__row--rail-active",
                    isRailStudy && "min-h-9 items-center",
                  )}
                >
                  <ProgressStepGlyph status={step.status} />
                  <span className="sr-only">{statusSr}</span>
                  {onSelectStep ? (
                    <button
                      type="button"
                      onClick={() => onSelectStep(step)}
                      className="dt-checklist__trigger flex min-w-0 flex-1 items-start text-left"
                    >
                      {rowContent}
                    </button>
                  ) : (
                    rowContent
                  )}
                </li>
              );
            })}
          </ol>
        </div>
      </div>
    </section>
  );
}

export default LiveProgressChecklist;
