"use client";

import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { StepChecklist, type TaskStepItem } from "@/components/activity";
import type { StreamEvent } from "@/features/chat/model/protocol";
import {
  buildChecklistFromTurn,
  buildStageSteps,
  formatStepDuration,
  labelForStage,
  type StageStep,
} from "./step-checklist-selector";

export { buildStageSteps, type StageStep };

/**
 * The turn's declarative task checklist & stage bar.
 *
 * Renders the unified `<StepChecklist />`:
 * - While live & expanded: concise status overview (`Processing · N/M`) with zero
 *   header/row-1 duplication of active step icon, title, or live timer;
 * - While live & collapsed: refined single-line status bar (breathing terracotta
 *   dot + shimmering active step title + tabular-nums duration);
 * - Once settled: folds cleanly into a 1-line summary bar (`Completed · N steps · Xs`)
 *   that expands back into the full step checklist on demand; interrupted turns
 *   stay visibly marked at the exact failing step with a single-step retry CTA.
 */
export function TurnStageBar({
  steps,
  events,
  streaming,
  failed,
  onRetryStep,
}: {
  steps: StageStep[];
  events?: StreamEvent[];
  streaming: boolean;
  failed: boolean;
  onRetryStep?: (step: TaskStepItem) => void;
}) {
  const { t, i18n } = useTranslation();
  const zh = (i18n.language || "").toLowerCase().startsWith("zh");
  const [now, setNow] = useState(() => Date.now());

  const hasOpenStep = streaming && steps.some((step) => step.endedAt === null);
  useEffect(() => {
    if (!hasOpenStep) return;
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, [hasOpenStep]);

  const checklistSteps = useMemo(
    () =>
      buildChecklistFromTurn({
        events,
        stageSteps: steps,
        streaming,
        failed,
        zh,
        nowMs: now,
      }),
    [events, steps, streaming, failed, zh, now],
  );

  const wallMs = useMemo(() => {
    if (!steps.length) return 0;
    const last = steps[steps.length - 1];
    const settledAt = last?.endedAt ?? now;
    return Math.max(0, settledAt - steps[0].startedAt);
  }, [steps, now]);

  if (!checklistSteps.length) return null;

  const summaryDuration = formatStepDuration(wallMs);
  const doneCount = checklistSteps.filter((s) => s.status === "done").length;
  const activeIndex = checklistSteps.findIndex(
    (s) => s.status === "in_progress" || s.status === "waiting_approval",
  );
  const activeStep = activeIndex >= 0 ? checklistSteps[activeIndex] : undefined;
  const failedStep = checklistSteps.find((s) => s.status === "failed");
  const interrupted = !streaming && (failed || Boolean(failedStep));

  const openStage = steps.find((step) => step.endedAt === null);
  const openLabel = activeStep?.title || (openStage ? labelForStage(openStage.name, zh) : "");
  const currentStepNum =
    activeIndex >= 0
      ? activeIndex + 1
      : Math.min(checklistSteps.length, doneCount + 1);

  const summaryLabel = streaming
    ? openLabel || t("Working…")
    : interrupted
      ? [t("Interrupted"), failedStep?.title || openLabel].filter(Boolean).join(" · ")
      : [
          t("Completed"),
          t("{{count}} steps", { count: checklistSteps.length }),
        ].join(" · ");

  const expandedSummaryLabel = streaming
    ? `${t("Processing")} · ${currentStepNum}/${checklistSteps.length}`
    : interrupted
      ? t("Interrupted")
      : undefined;

  return (
    <div data-turn-stages="true" className="mx-auto w-full max-w-[960px] px-6 pb-1.5">
      <StepChecklist
        key={streaming ? "live" : interrupted ? "failed" : "settled"}
        steps={checklistSteps}
        collapsible
        defaultCollapsed={!streaming && !interrupted}
        compact
        summaryLabel={summaryLabel}
        expandedSummaryLabel={expandedSummaryLabel}
        hideSummaryDetailWhenExpanded={streaming}
        summaryDetail={summaryDuration || undefined}
        onRetryStep={interrupted ? onRetryStep : undefined}
        ariaLabel={openLabel || t("Task progress")}
        dataTestId="turn-step-checklist"
      />
    </div>
  );
}

export default TurnStageBar;
