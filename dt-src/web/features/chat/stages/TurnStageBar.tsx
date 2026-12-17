"use client";

import { memo, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { StepChecklist, type TaskStepItem } from "@/components/activity";
import type { StreamEvent } from "@/features/chat/model/protocol";
import {
  useComposerDraftSignal,
  type ComposerDraftSignal,
} from "@/lib/composer-draft-signal";
import {
  buildChecklistFromTurn,
  buildStageSteps,
  deriveTurnPetActivity,
  formatGentleDuration,
  formatStepDuration,
  labelForStage,
  resolveLongWaitHint,
  type StageStep,
} from "./step-checklist-selector";

export { buildStageSteps, deriveTurnPetActivity, type StageStep };

/**
 * The turn's declarative task checklist & stage bar.
 *
 * Renders the unified `<StepChecklist />`:
 * - Single live step: streamlined 1-line breathing bar (no redundant "1/1" nesting,
 *   no stopwatch flicker in the first 3s, honest long-wait whisper after 10s);
 * - Multi-step live & expanded: concise status overview (`Processing · N/M`) with zero
 *   header/row-1 duplication of active step icon, title, or live timer;
 * - Auto-yields once answer text is streaming and retires cleanly as soon as the
 *   learner starts composing the next turn (interrupted runs stay pinned for retry).
 */
export const TurnStageBar = memo(function TurnStageBar({
  steps,
  events,
  streaming,
  failed,
  hasStreamingContent = false,
  composerHasDraft = false,
  draftSignal,
  inReadingWorkspace = false,
  onRetryStep,
}: {
  steps: StageStep[];
  events?: StreamEvent[];
  streaming: boolean;
  failed: boolean;
  hasStreamingContent?: boolean;
  composerHasDraft?: boolean;
  draftSignal?: ComposerDraftSignal;
  inReadingWorkspace?: boolean;
  onRetryStep?: (step: TaskStepItem) => void;
}) {
  const liveHasDraft = useComposerDraftSignal(draftSignal, composerHasDraft);
  const { t, i18n } = useTranslation();
  const zh = (i18n.language || "").toLowerCase().startsWith("zh");
  const [now, setNow] = useState(() => Date.now());
  const [tabHidden, setTabHidden] = useState(false);

  useEffect(() => {
    if (typeof document === "undefined") return;
    const onVis = () => setTabHidden(Boolean(document.hidden));
    onVis();
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, []);

  const hasOpenStep = streaming && steps.some((step) => step.endedAt === null);
  useEffect(() => {
    if (!hasOpenStep || tabHidden) return;
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, [hasOpenStep, tabHidden]);

  const rawChecklistSteps = useMemo(
    () =>
      buildChecklistFromTurn({
        events,
        stageSteps: steps,
        streaming,
        failed,
        zh,
        nowMs: now,
        hasStreamingContent,
      }),
    [events, steps, streaming, failed, zh, now, hasStreamingContent],
  );

  const wallMs = useMemo(() => {
    if (!steps.length) return 0;
    const last = steps[steps.length - 1];
    const settledAt = last?.endedAt ?? now;
    return Math.max(0, settledAt - steps[0].startedAt);
  }, [steps, now]);

  const activeStageElapsedMs = useMemo(() => {
    const open = steps.find((step) => step.endedAt === null);
    if (!open) return wallMs;
    return Math.max(0, now - open.startedAt);
  }, [steps, now, wallMs]);

  const activePetPhase = useMemo(
    () => deriveTurnPetActivity({ events, stageSteps: steps, streaming, failed }),
    [events, steps, streaming, failed],
  );

  const singleLiveStep =
    streaming &&
    rawChecklistSteps.length === 1 &&
    rawChecklistSteps[0].status !== "failed";

  const checklistSteps = useMemo(() => {
    if (!rawChecklistSteps.length) return rawChecklistSteps;
    const longWaitHint = streaming
      ? resolveLongWaitHint({
          phase: activePetPhase,
          elapsedMs: activeStageElapsedMs,
          zh,
          inReadingWorkspace,
        })
      : null;

    return rawChecklistSteps.map((item) => {
      if (item.status !== "in_progress") return item;
      const gentleDetail = singleLiveStep
        ? formatGentleDuration(activeStageElapsedMs, {
            hideUnderMs: 3000,
            wholeSeconds: true,
          }) || undefined
        : item.detail;
      return {
        ...item,
        detail: gentleDetail,
        subtitle: longWaitHint ?? item.subtitle,
      };
    });
  }, [
    rawChecklistSteps,
    streaming,
    activePetPhase,
    activeStageElapsedMs,
    zh,
    inReadingWorkspace,
    singleLiveStep,
  ]);

  if (!checklistSteps.length) return null;

  const doneCount = checklistSteps.filter((s) => s.status === "done").length;
  const activeIndex = checklistSteps.findIndex(
    (s) => s.status === "in_progress" || s.status === "waiting_approval",
  );
  const activeStep = activeIndex >= 0 ? checklistSteps[activeIndex] : undefined;
  const failedStep = checklistSteps.find((s) => s.status === "failed");
  const interrupted = !streaming && (failed || Boolean(failedStep));

  // Once the learner starts composing their next message after a successful turn,
  // retire the settled summary strip gracefully to keep the desk clear.
  if (!streaming && !interrupted && liveHasDraft) return null;

  const summaryDuration = formatStepDuration(wallMs);
  const openStage = steps.find((step) => step.endedAt === null);
  const openLabel =
    activeStep?.title || (openStage ? labelForStage(openStage.name, zh) : "");
  const currentStepNum =
    activeIndex >= 0
      ? activeIndex + 1
      : Math.min(checklistSteps.length, doneCount + 1);

  const summaryLabel = streaming
    ? openLabel || t("Working…")
    : interrupted
      ? [t("Interrupted"), failedStep?.title || openLabel]
          .filter(Boolean)
          .join(" · ")
      : [
          t("Completed"),
          checklistSteps.length === 1
            ? t("1 step")
            : t("{{count}} steps", { count: checklistSteps.length }),
        ].join(" · ");

  const expandedSummaryLabel = streaming
    ? `${t("Processing")} · ${currentStepNum}/${checklistSteps.length}`
    : interrupted
      ? t("Interrupted")
      : undefined;

  // When text has started flowing and all earlier tools are already settled,
  // yield focus back to the prose by defaulting multi-step view to collapsed.
  const onlyFinalWritingActive =
    streaming &&
    hasStreamingContent &&
    checklistSteps.length > 1 &&
    activeIndex === checklistSteps.length - 1;

  return (
    <div data-turn-stages="true" className="mx-auto w-full max-w-[960px] px-6 pb-1.5">
      <StepChecklist
        key={streaming ? (onlyFinalWritingActive ? "writing" : "live") : interrupted ? "failed" : "settled"}
        steps={checklistSteps}
        collapsible={!singleLiveStep}
        singleStepInline={singleLiveStep}
        defaultCollapsed={(!streaming && !interrupted) || onlyFinalWritingActive}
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
});

export default TurnStageBar;
