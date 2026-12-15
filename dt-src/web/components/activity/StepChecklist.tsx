"use client";

import { useId, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { useTranslation } from "react-i18next";

export type TaskStepStatus =
  | "pending"
  | "in_progress"
  | "done"
  | "paused"
  | "waiting_approval"
  | "failed"
  | "skipped";

export interface TaskStepItem {
  id: string;
  title: string;
  status: TaskStepStatus;
  /** Optional short tabular readout such as "1.4s" or "8/14". */
  detail?: string;
  /** Optional calm secondary whisper (e.g. honest long-wait reassurance). */
  subtitle?: string;
  retryable?: boolean;
  approvalToken?: string;
  traceGroupId?: string;
}

function StepStatusGlyph({ status }: { status: TaskStepStatus }) {
  if (status === "done") {
    return (
      <span
        aria-hidden="true"
        className="inline-flex h-5 w-4 shrink-0 items-center justify-center text-[var(--success)]"
      >
        <svg
          viewBox="0 0 16 16"
          width={13}
          height={13}
          fill="none"
        >
          <path
            className="dt-step-check-path"
            d="M3.5 8.5L6.5 11.4L12.5 5"
            stroke="currentColor"
            strokeWidth="1.65"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
    );
  }

  if (status === "in_progress") {
    return (
      <span
        aria-hidden="true"
        className="inline-flex h-5 w-4 shrink-0 items-center justify-center"
      >
        <span className="dt-step-pulse">
          <span className="dt-step-pulse__halo" />
          <span className="dt-step-pulse__core" />
        </span>
      </span>
    );
  }

  if (status === "failed") {
    return (
      <span
        aria-hidden="true"
        className="inline-flex h-5 w-4 shrink-0 items-center justify-center text-[var(--danger-text)]"
      >
        <svg
          viewBox="0 0 16 16"
          width={14}
          height={14}
          fill="none"
        >
          <circle
            cx="8"
            cy="8"
            r="6"
            stroke="currentColor"
            strokeWidth="1.35"
          />
          <path
            d="M5.8 5.8L10.2 10.2M10.2 5.8L5.8 10.2"
            stroke="currentColor"
            strokeWidth="1.35"
            strokeLinecap="round"
          />
        </svg>
      </span>
    );
  }

  if (status === "paused") {
    return (
      <span
        aria-hidden="true"
        className="inline-flex h-5 w-4 shrink-0 items-center justify-center text-[var(--warning)]"
      >
        <svg
          viewBox="0 0 16 16"
          width={14}
          height={14}
          fill="none"
        >
          <circle
            cx="8"
            cy="8"
            r="6"
            stroke="currentColor"
            strokeWidth="1.35"
          />
          <path
            d="M6.4 5.7V10.3M9.6 5.7V10.3"
            stroke="currentColor"
            strokeWidth="1.4"
            strokeLinecap="round"
          />
        </svg>
      </span>
    );
  }

  if (status === "waiting_approval") {
    return (
      <span
        aria-hidden="true"
        className="inline-flex h-5 w-4 shrink-0 items-center justify-center text-[var(--warning)]"
      >
        <svg
          viewBox="0 0 16 16"
          width={14}
          height={14}
          fill="none"
        >
          <circle
            cx="8"
            cy="8"
            r="6"
            stroke="currentColor"
            strokeWidth="1.35"
            strokeDasharray="2.6 2.2"
          />
          <circle cx="8" cy="8" r="2.1" fill="currentColor" />
        </svg>
      </span>
    );
  }

  if (status === "skipped") {
    return (
      <span
        aria-hidden="true"
        className="inline-flex h-5 w-4 shrink-0 items-center justify-center text-[var(--muted-foreground)] opacity-65"
      >
        <svg
          viewBox="0 0 16 16"
          width={12}
          height={12}
          fill="none"
        >
          <path
            d="M4.5 8H11.5"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
        </svg>
      </span>
    );
  }

  // pending
  return (
    <span
      aria-hidden="true"
      className="inline-flex h-5 w-4 shrink-0 items-center justify-center"
    >
      <span className="dt-step-dot--pending" />
    </span>
  );
}

export interface StepChecklistProps {
  steps: TaskStepItem[];
  /** Optional summary text shown in the collapsed header bar. */
  summaryLabel?: string;
  /** Optional overview text shown in the header bar when expanded (prevents row-1 duplication). */
  expandedSummaryLabel?: string;
  /** Hide summaryDetail in the header when expanded (prevents duplicate live timer with row 1). */
  hideSummaryDetailWhenExpanded?: boolean;
  /** Enable subtle CSS shimmer on active step text. */
  shimmerActive?: boolean;
  /** Optional total duration readout for the summary header. */
  summaryDetail?: string;
  /** When true, starts collapsed into a single summary row (ideal for completed runs). */
  defaultCollapsed?: boolean;
  /** Allow toggling between expanded checklist and 1-line summary bar. */
  collapsible?: boolean;
  /** Compact density for tight surfaces like sidebars or KB log rails. */
  compact?: boolean;
  /** Render a single live step as a streamlined 1-line breathing bar (no 1/1 nesting). */
  singleStepInline?: boolean;
  /** Optional per-step expandable detail / trace renderer (progressive disclosure). */
  renderStepDetail?: (step: TaskStepItem) => ReactNode;
  onRetryStep?: (step: TaskStepItem) => void;
  onApproveStep?: (step: TaskStepItem) => void;
  onSkipStep?: (step: TaskStepItem) => void;
  className?: string;
  ariaLabel?: string;
  dataTestId?: string;
}

/**
 * Unified declarative task step checklist shared across multi-step chat turns,
 * KB indexing jobs, learning checklists, and sync pipelines.
 *
 * Quiet editorial timeline design:
 * - Blends cleanly into Warm Paper and Night Study canvases without heavy card chrome
 * - Done rows step back with a restrained success checkmark
 * - Active row anchors attention with a breathing terracotta pulse dot + subtle shimmer
 * - Pending rows keep silent 6px dots along a 1px vertical timeline rail
 */
export function StepChecklist({
  steps,
  summaryLabel,
  expandedSummaryLabel,
  hideSummaryDetailWhenExpanded = false,
  shimmerActive = true,
  summaryDetail,
  defaultCollapsed = false,
  collapsible = false,
  compact = false,
  singleStepInline = false,
  renderStepDetail,
  onRetryStep,
  onApproveStep,
  onSkipStep,
  className = "",
  ariaLabel,
  dataTestId,
}: StepChecklistProps) {
  const { t } = useTranslation();
  const listId = useId();
  const [userExpanded, setUserExpanded] = useState<boolean | null>(null);
  const [expandedStepId, setExpandedStepId] = useState<string | null>(null);

  if (!steps.length) return null;

  const isExpanded = collapsible ? (userExpanded ?? !defaultCollapsed) : true;
  const activeStep = steps.find(
    (s) => s.status === "in_progress" || s.status === "waiting_approval",
  );
  const failedStep = steps.find((s) => s.status === "failed");
  const doneCount = steps.filter((s) => s.status === "done").length;

  const headerStatus: TaskStepStatus = failedStep
    ? "failed"
    : activeStep
      ? activeStep.status
      : doneCount === steps.length
        ? "done"
        : "pending";

  const collapsedSummary =
    summaryLabel ||
    (activeStep
      ? activeStep.title
      : failedStep
        ? `${t("Interrupted")} · ${failedStep.title}`
        : `${t("Completed")} · ${doneCount}/${steps.length}`);

  const headerText =
    isExpanded && expandedSummaryLabel ? expandedSummaryLabel : collapsedSummary;
  const showHeaderShimmer =
    shimmerActive &&
    !isExpanded &&
    (headerStatus === "in_progress" || headerStatus === "waiting_approval");
  const showHeaderDetail =
    Boolean(summaryDetail) && !(isExpanded && hideSummaryDetailWhenExpanded);
  const suppressExpandedActivePulse =
    isExpanded && Boolean(expandedSummaryLabel) && headerStatus === "in_progress";

  // Discrete transition-only screen-reader announcement (strictly excludes numeric timers)
  const srAnnouncement = failedStep
    ? `${failedStep.title}: ${t("Interrupted")}`
    : activeStep
      ? `${activeStep.title}: ${t("Processing")}`
      : doneCount === steps.length
        ? t("Completed")
        : "";

  // Streamlined single-step live mode: avoids redundant "Processing · 1/1" header + 1-row nesting
  // and eliminates the stacked double-dot visual noise while keeping SR status intact.
  if (singleStepInline && steps.length === 1 && !failedStep) {
    const only = steps[0];
    const isActive = only.status === "in_progress";
    const titleContent =
      isActive && shimmerActive ? (
        <span className="dt-step-shimmer" data-text={only.title}>
          {only.title}
        </span>
      ) : (
        only.title
      );
    return (
      <div
        data-testid={dataTestId ?? "step-checklist"}
        data-expanded="false"
        data-single-step="true"
        className={`dt-step-checklist dt-step-checklist--single-step ${className}`}
      >
        <span className="sr-only" role="status" aria-live="polite" aria-atomic="true">
          {srAnnouncement}
        </span>
        <div
          className={`flex min-h-8 min-w-0 items-center gap-2.5 ${
            compact ? "px-3 py-1.5" : "px-3.5 py-2"
          }`}
        >
          <StepStatusGlyph status={only.status} />
          <span
            className={`min-w-0 flex-1 truncate ${
              compact ? "text-[12.5px]" : "text-[13px]"
            } font-medium leading-[1.4] ${
              isActive ? "text-[var(--foreground)]" : "text-[var(--muted-foreground)]"
            }`}
          >
            {titleContent}
          </span>
          {only.detail ? (
            <span className="shrink-0 text-xs tabular-nums text-[var(--muted-foreground)] opacity-80">
              {only.detail}
            </span>
          ) : null}
        </div>
        {only.subtitle ? (
          <p className="dt-step-subtitle px-9 pb-2 text-xs leading-[1.45] text-[var(--muted-foreground)]">
            {only.subtitle}
          </p>
        ) : null}
      </div>
    );
  }

  const rootSurfaceClass = collapsible
    ? isExpanded
      ? "dt-step-checklist--collapsible dt-step-checklist--expanded"
      : "dt-step-checklist--collapsible dt-step-checklist--collapsed"
    : "dt-step-checklist--static";

  return (
    <div
      data-testid={dataTestId ?? "step-checklist"}
      data-expanded={isExpanded ? "true" : "false"}
      className={`dt-step-checklist ${rootSurfaceClass} ${className}`}
    >
      <span className="sr-only" role="status" aria-live="polite" aria-atomic="true">
        {srAnnouncement}
      </span>

      {collapsible ? (
        <button
          type="button"
          onClick={() => setUserExpanded(!isExpanded)}
          aria-expanded={isExpanded}
          aria-controls={listId}
          className={`dt-step-checklist__trigger flex min-h-8 w-full items-center gap-2 rounded-lg text-left ${
            isExpanded ? "px-3 pt-2 pb-1" : "px-2.5 py-1.5"
          }`}
        >
          {suppressExpandedActivePulse ? null : (
            <StepStatusGlyph status={headerStatus} />
          )}
          <span
            className={`min-w-0 flex-1 truncate text-[12.5px] leading-[1.4] ${
              isExpanded && expandedSummaryLabel
                ? "font-medium text-[var(--muted-foreground)]"
                : activeStep || failedStep
                  ? "font-medium text-[var(--foreground)]"
                  : "font-medium text-[var(--muted-foreground)]"
            }`}
          >
            {showHeaderShimmer ? (
              <span className="dt-step-shimmer" data-text={headerText}>
                {headerText}
              </span>
            ) : (
              headerText
            )}
          </span>
          {showHeaderDetail ? (
            <span className="shrink-0 text-xs tabular-nums text-[var(--muted-foreground)]">
              {summaryDetail}
            </span>
          ) : null}
          <ChevronDown
            size={14}
            aria-hidden="true"
            data-open={isExpanded ? "true" : "false"}
            className="dt-step-checklist__chevron shrink-0 text-[var(--muted-foreground)]"
          />
        </button>
      ) : null}

      {isExpanded ? (
        <ol
          id={listId}
          role="list"
          aria-label={ariaLabel ?? t("Task progress")}
          className={`dt-step-checklist__list ${
            collapsible
              ? "px-3 pt-1 pb-2.5"
              : compact
                ? "px-3 py-2"
                : "px-3.5 py-2.5"
          } ${compact ? "space-y-1.5" : "space-y-2"}`}
        >
          {steps.map((step) => {
            const isActive = step.status === "in_progress";
            const isDone = step.status === "done";
            const isSkipped = step.status === "skipped";
            const isFailed = step.status === "failed";
            const isApproval = step.status === "waiting_approval";
            const detailNode = renderStepDetail ? renderStepDetail(step) : null;
            const stepDetailOpen = Boolean(detailNode) && expandedStepId === step.id;

            const titleClass = isActive
              ? "font-medium text-[var(--foreground)]"
              : isDone || isSkipped
                ? "font-normal text-[var(--muted-foreground)]"
                : isFailed
                  ? "font-medium text-[var(--danger-text)]"
                  : "font-normal text-[var(--muted-foreground)]";

            const titleContent =
              isActive && shimmerActive ? (
                <span className="dt-step-shimmer" data-text={step.title}>
                  {step.title}
                </span>
              ) : (
                step.title
              );

            return (
              <li
                key={step.id}
                data-step-status={step.status}
                aria-current={isActive ? "step" : undefined}
                className={`dt-step-checklist__item relative flex flex-col gap-1 ${
                  isFailed ? "dt-step-checklist__row--failed -mx-1.5 rounded-lg px-1.5 py-0.5" : ""
                }`}
              >
                <div className="flex min-w-0 items-center gap-2.5">
                  <StepStatusGlyph status={step.status} />
                  {detailNode ? (
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedStepId((cur) => (cur === step.id ? null : step.id))
                      }
                      aria-expanded={stepDetailOpen}
                      className={`min-w-0 flex-1 truncate text-left ${
                        compact ? "text-xs" : "text-[13px]"
                      } leading-[1.4] ${titleClass} hover:underline`}
                    >
                      {titleContent}
                    </button>
                  ) : (
                    <span
                      className={`min-w-0 flex-1 truncate ${
                        compact ? "text-xs" : "text-[13px]"
                      } leading-[1.4] ${titleClass}`}
                    >
                      {titleContent}
                    </span>
                  )}
                  {step.detail ? (
                    <span className="shrink-0 text-xs tabular-nums text-[var(--muted-foreground)]">
                      {step.detail}
                    </span>
                  ) : null}
                  {isFailed && step.retryable && onRetryStep ? (
                    <button
                      type="button"
                      onClick={() => onRetryStep(step)}
                      className="dt-step-checklist__action shrink-0 rounded-md border border-destructive/35 bg-destructive/10 px-2 py-0.5 text-xs font-medium text-[var(--danger-text)] transition-colors hover:bg-destructive/15"
                    >
                      {t("Retry")}
                    </button>
                  ) : null}
                  {isApproval && (onApproveStep || onSkipStep) ? (
                    <span className="flex shrink-0 items-center gap-1">
                      {onApproveStep ? (
                        <button
                          type="button"
                          onClick={() => onApproveStep(step)}
                          className="dt-step-checklist__action rounded-md bg-[var(--primary)] px-2 py-0.5 text-xs font-medium text-[var(--primary-foreground)] hover:opacity-95"
                        >
                          {t("Continue")}
                        </button>
                      ) : null}
                      {onSkipStep ? (
                        <button
                          type="button"
                          onClick={() => onSkipStep(step)}
                          className="dt-step-checklist__action rounded-md border border-[var(--border)] px-2 py-0.5 text-xs text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                        >
                          {t("Skip")}
                        </button>
                      ) : null}
                    </span>
                  ) : null}
                </div>
                {step.subtitle && isActive ? (
                  <p className="dt-step-subtitle ml-6 text-xs leading-[1.45] text-[var(--muted-foreground)]">
                    {step.subtitle}
                  </p>
                ) : null}
                {stepDetailOpen ? (
                  <div className="ml-6 border-l border-dt-line/60 pl-2.5 text-xs text-[var(--muted-foreground)]">
                    {detailNode}
                  </div>
                ) : null}
              </li>
            );
          })}
        </ol>
      ) : null}
    </div>
  );
}

export default StepChecklist;
