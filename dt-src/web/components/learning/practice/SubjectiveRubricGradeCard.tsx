"use client";

import { AlertTriangle, CheckCircle2, Code2, PauseCircle, Sparkles, XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { SubjectiveGradeResponse } from "@/lib/closed-loop-api";

export function SubjectiveRubricGradeCard({
  result,
}: {
  result: SubjectiveGradeResponse;
}) {
  const { t } = useTranslation();

  const categoryLabel =
    result.error_category === "reading_misread"
      ? t("closedLoop.rubricCatMisread")
      : result.error_category === "premise_misuse"
        ? t("closedLoop.rubricCatPremise")
        : result.error_category === "algebra_slip"
          ? t("closedLoop.rubricCatAlgebra")
          : "";

  const hasProcessSteps = Boolean(result.step_verdicts && result.step_verdicts.length > 0);

  return (
    <div
      data-testid="subjective-rubric-grade-card"
      className={`rounded-2xl border p-4 text-xs ${
        result.passed
          ? "border-emerald-500/35 bg-emerald-500/[0.04]"
          : "border-amber-500/35 bg-amber-500/[0.04]"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold tabular-nums ${
              result.passed
                ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                : "bg-amber-500/15 text-amber-800 dark:text-amber-200"
            }`}
          >
            {result.passed ? (
              <CheckCircle2 size={12.5} aria-hidden="true" />
            ) : (
              <AlertTriangle size={12.5} aria-hidden="true" />
            )}
            <span>
              {t("closedLoop.rubricScoreBadge", {
                earned: result.score_earned,
                max: result.score_max,
              })}
            </span>
          </span>

          {result.grading_mode === "symbolic_verified" && (
            <span className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2.5 py-0.5 text-[11px] font-medium text-primary">
              <Sparkles size={11.5} aria-hidden="true" />
              <span>{t("closedLoop.rubricSymbolicPass")}</span>
            </span>
          )}

          {result.grading_mode === "code_unit_test" && (
            <span
              data-testid="code-unit-test-badge"
              className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2.5 py-0.5 text-[11px] font-medium text-primary"
            >
              <Code2 size={11.5} aria-hidden="true" />
              <span>
                {result.passed
                  ? t("closedLoop.codeSandboxPassBadge")
                  : t("closedLoop.codeSandboxFailBadge")}
              </span>
            </span>
          )}

          {!result.passed && categoryLabel && (
            <span className="rounded-full border border-destructive/30 bg-destructive/10 px-2 py-0.5 text-[11px] font-medium text-destructive">
              {categoryLabel}
            </span>
          )}
        </div>
      </div>

      {result.feedback_summary && (
        <div className="mt-2.5 text-xs leading-relaxed text-foreground">
          <Markdown content={result.feedback_summary} />
        </div>
      )}

      {result.code_counterexample && (
        <div
          data-testid="code-counterexample-box"
          className="mt-3 rounded-xl border border-destructive/30 bg-destructive/[0.04] p-3 text-xs"
        >
          <p className="text-[11px] font-semibold text-destructive">
            {t("closedLoop.codeCounterexampleTitle")}
          </p>
          <div className="mt-1.5 grid gap-1 font-mono text-[11.5px] text-foreground">
            <div>
              <span className="text-muted-foreground">{t("closedLoop.codeCounterexampleInput")}: </span>
              <span>{result.code_counterexample.input}</span>
            </div>
            <div>
              <span className="text-muted-foreground">{t("closedLoop.codeCounterexampleExpected")}: </span>
              <span className="text-emerald-700 dark:text-emerald-300">
                {result.code_counterexample.expected}
              </span>
            </div>
            <div>
              <span className="text-muted-foreground">{t("closedLoop.codeCounterexampleActual")}: </span>
              <span className="text-destructive">{result.code_counterexample.actual}</span>
            </div>
          </div>
        </div>
      )}

      {hasProcessSteps && (
        <div
          data-testid="process-bench-step-card"
          className="mt-3 rounded-xl border border-border bg-background/85 p-3"
        >
          <p className="text-[11px] font-semibold text-muted-foreground">
            {t("closedLoop.processBenchTitle")}
          </p>
          <ol className="mt-2 space-y-1.5 text-xs">
            {result.step_verdicts!.map((step) => {
              const isErr = step.status === "error";
              const isValid = step.status === "valid";
              return (
                <li
                  key={`${step.index}-${step.text.slice(0, 16)}`}
                  data-testid={`process-step-${step.index}-${step.status}`}
                  className={`flex items-start gap-2 rounded-lg border px-2.5 py-1.5 ${
                    isErr
                      ? "border-destructive/35 bg-destructive/10 text-destructive"
                      : isValid
                        ? "border-emerald-500/25 bg-emerald-500/[0.04] text-foreground"
                        : "border-border/60 bg-muted/30 text-muted-foreground"
                  }`}
                >
                  {isValid ? (
                    <CheckCircle2
                      size={13.5}
                      className="mt-0.5 shrink-0 text-emerald-600 dark:text-emerald-400"
                      aria-hidden="true"
                    />
                  ) : isErr ? (
                    <XCircle
                      size={13.5}
                      className="mt-0.5 shrink-0 text-destructive"
                      aria-hidden="true"
                    />
                  ) : (
                    <PauseCircle
                      size={13.5}
                      className="mt-0.5 shrink-0 text-muted-foreground"
                      aria-hidden="true"
                    />
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono text-[10.5px] font-semibold opacity-75">
                        #{step.index}
                      </span>
                      <div className="min-w-0 font-medium [&_p]:inline">
                        <Markdown variant="compact" className="inline [&_p]:inline" content={step.text} />
                      </div>
                    </div>
                    {step.hint && (
                      <p className="mt-0.5 text-[11px] opacity-90">
                        <InlineMathText text={step.hint} inlineDisplayMath />
                      </p>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        </div>
      )}

      {!hasProcessSteps && result.transcribed_steps && result.transcribed_steps.length > 0 && (
        <div
          data-testid="rubric-transcribed-steps"
          className="mt-3 rounded-xl border border-border bg-background/80 p-3"
        >
          <p className="text-[11px] font-semibold text-muted-foreground">
            {t("closedLoop.rubricTranscribedTitle")}
          </p>
          <ol className="mt-1.5 space-y-1 pl-4 list-decimal text-xs text-foreground">
            {result.transcribed_steps.map((step, idx) => {
              const isBroken = result.earliest_error_step === idx + 1;
              return (
                <li
                  key={`${idx}-${step.slice(0, 16)}`}
                  className={
                    isBroken
                      ? "rounded-md bg-destructive/10 px-2 py-1 font-medium text-destructive"
                      : "py-0.5"
                  }
                >
                  <Markdown variant="compact" className="inline [&_p]:inline" content={step} />
                </li>
              );
            })}
          </ol>
        </div>
      )}

      {!result.passed && result.earliest_error_step && (
        <div
          data-testid="rubric-earliest-error"
          className="mt-2.5 rounded-xl border border-destructive/30 bg-destructive/[0.05] px-3 py-2 text-xs"
        >
          <p className="font-semibold text-destructive">
            {t("closedLoop.rubricEarliestError", { step: result.earliest_error_step })}
          </p>
          {result.earliest_error_text && (
            <div className="mt-1 text-foreground">
              <Markdown variant="compact" content={result.earliest_error_text} />
            </div>
          )}
        </div>
      )}

      {result.key_point_checklist && result.key_point_checklist.length >= 2 && (
        <div data-testid="rubric-checklist-pills" className="mt-2.5 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium text-muted-foreground">
            {t("closedLoop.keyPointChecklistLabel")}
          </span>
          {result.key_point_checklist.map((pt, idx) => (
            <span
              key={`${idx}-${pt.slice(0, 12)}`}
              className="rounded-md border border-border bg-background px-2 py-0.5 text-[11px] text-foreground"
            >
              {idx + 1}. <InlineMathText text={pt} inlineDisplayMath />
            </span>
          ))}
        </div>
      )}

      {result.rubric_items && result.rubric_items.length > 0 && (
        <div data-testid="rubric-checklist" className="mt-3 space-y-1.5">
          <p className="text-[11px] font-semibold text-muted-foreground">
            {t("closedLoop.rubricChecklistTitle")}
          </p>
          {result.rubric_items.map((item, idx) => (
            <div
              key={`${idx}-${item.criterion.slice(0, 16)}`}
              className="flex items-start justify-between gap-2 rounded-lg border border-border/70 bg-background/85 px-2.5 py-2"
            >
              <div className="flex min-w-0 items-start gap-2">
                {item.hit ? (
                  <CheckCircle2
                    size={14}
                    className="mt-0.5 shrink-0 text-emerald-600 dark:text-emerald-400"
                    aria-hidden="true"
                  />
                ) : (
                  <XCircle
                    size={14}
                    className="mt-0.5 shrink-0 text-destructive"
                    aria-hidden="true"
                  />
                )}
                <div className="min-w-0">
                  <div className="font-medium text-foreground [&_p]:inline">
                    <Markdown variant="compact" className="inline [&_p]:inline" content={item.criterion} />
                  </div>
                  {item.comment && (
                    <div className="mt-0.5 text-[11.5px] text-muted-foreground">
                      <Markdown variant="compact" content={item.comment} />
                    </div>
                  )}
                </div>
              </div>
              <span className="shrink-0 font-mono text-[11px] font-semibold tabular-nums text-foreground">
                {item.earned}/{item.points}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
