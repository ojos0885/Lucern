"use client";

import { useTranslation } from "react-i18next";
import { StepChecklist, type TaskStepItem } from "@/components/activity";
import ProcessLogs from "@/components/common/ProcessLogs";
import type { TaskState } from "@/hooks/useKnowledgeProgress";
import {
  IMPORT_PHASE_LABELS,
  importPhaseSteps,
  kbHasLiveProgress,
  progressMessage,
  knownProgressPercent,
  type KnowledgeBase,
} from "@/lib/knowledge-helpers";

/** Shared by all detail tabs so processing logs are visible on arrival. */
export default function KbTaskLogs({
  kb,
  task,
}: {
  kb: KnowledgeBase;
  task?: TaskState;
}) {
  const { t } = useTranslation();
  const executing = task?.executing ?? kbHasLiveProgress(kb);
  const message = kb.progress ? progressMessage(kb.progress, t) : undefined;
  const logs = task?.logs.length ? task.logs : message ? [message] : [];
  if (!task && !executing) return null;
  if (!executing && !logs.length && !task?.error) return null;
  const percent = knownProgressPercent(kb.progress);
  const observedSeconds = kb.progress?.phase_elapsed_seconds;
  // D1: the four-step rail only appears when the producer actually reported
  // phases. LightRAG and pre-D1 snapshots keep the plain bar — a rail whose
  // only fact was the percentage would be decoration pretending to be insight.
  const phaseSteps = executing ? importPhaseSteps(kb.progress) : null;

  return (
    <section
      aria-label={t("Process Logs")}
      className="shrink-0 space-y-2 border-b border-[var(--border)] px-6 py-3"
    >
      {phaseSteps ? (
        <div data-kb-phases="">
          <StepChecklist
            compact
            ariaLabel={t("Import phases")}
            dataTestId="kb-import-step-checklist"
            steps={phaseSteps.map<TaskStepItem>((step) => ({
              id: step.phase,
              title: t(IMPORT_PHASE_LABELS[step.phase]),
              status:
                step.state === "done"
                  ? "done"
                  : step.state === "current"
                    ? "in_progress"
                    : "pending",
              detail: step.seconds !== undefined ? `${step.seconds}s` : undefined,
            }))}
          />
        </div>
      ) : null}
      {executing && kb.progress?.parser_activity && message && (
        <p data-kb-parser-progress="" className="break-words text-xs text-[var(--foreground-secondary)]">
          {message}
        </p>
      )}
      {executing && (
        <div className="flex flex-wrap items-center gap-3">
          <div
            role="progressbar"
            aria-label={t("Processing live")}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            aria-valuetext={percent === undefined ? t("Phase progress is indeterminate.") : undefined}
            className="h-1.5 flex-1 overflow-hidden rounded-full bg-border/70"
          >
            {percent !== undefined && <div
              className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-300 ease-out motion-reduce:transition-none"
              style={{ width: `${percent}%` }}
            />}
          </div>
          <span className="text-[11px] tabular-nums text-[var(--muted-foreground)]">
            {percent === undefined ? t("Phase progress is indeterminate.") : `${t("Current phase")}: ${percent}%`}
          </span>
        </div>
      )}
      {executing && kb.progress?.phase && (
        <p className="text-xs text-[var(--muted-foreground)]">
          {t("Phase completion does not mean the whole index is ready.")}
          {typeof observedSeconds === "number" && Number.isFinite(observedSeconds) && observedSeconds >= 0
            ? ` ${t("Observed phase time: {{seconds}} s", { seconds: Math.floor(observedSeconds) })}`
            : ""}
        </p>
      )}
      {task?.error && (
        <p
          role="alert"
          className="whitespace-pre-wrap break-words text-xs text-red-600 dark:text-red-300"
        >
          {task.error}
        </p>
      )}
      {(logs.length > 0 || executing) ? (
        <details
          open={Boolean(task?.error) || !phaseSteps}
          data-kb-raw-logs=""
          className="text-xs text-[var(--muted-foreground)]"
        >
          <summary className="cursor-pointer select-none py-0.5 text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
            {t("checklist.action.viewTechnicalDetails")}
          </summary>
          <div className="mt-1.5">
            <ProcessLogs
              logs={logs}
              executing={executing}
              title={t("Process Logs")}
              emptyMessage={t("Waiting for output...")}
            />
          </div>
        </details>
      ) : null}
    </section>
  );
}
