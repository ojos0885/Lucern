"use client";

import { useState } from "react";
import { Camera, CheckCircle2, Edit3, PauseCircle, XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/shared/ui/Button";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { isImeComposing } from "@/lib/ime";

export interface ScratchpadAuditStepVerdict {
  index: number;
  text: string;
  status: "valid" | "error" | "unverified" | string;
  hint?: string;
}

/**
 * Props intentionally exclude `expected_answer` / `correct_answer` so the
 * solution is never leaked into the client component props or DOM.
 */
export interface ScratchpadStepAuditCardProps {
  stepVerdicts: ScratchpadAuditStepVerdict[];
  earliestErrorStep: number | null;
  bridgeZh?: string;
  onCorrectTranscript?: (editedSteps: string[]) => void;
  onRetakeStep?: (stepIndex: number) => void;
}

export function ScratchpadStepAuditCard({
  stepVerdicts,
  earliestErrorStep,
  bridgeZh,
  onCorrectTranscript,
  onRetakeStep,
}: ScratchpadStepAuditCardProps) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [draftText, setDraftText] = useState(() =>
    stepVerdicts.map((step) => step.text).join("\n"),
  );

  if (!stepVerdicts.length) return null;

  const handleCommitTranscript = () => {
    if (!onCorrectTranscript) return;
    const lines = draftText
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    if (!lines.length) return;
    onCorrectTranscript(lines);
    setEditing(false);
  };

  return (
    <section
      data-testid="scratchpad-step-audit-card"
      aria-label={t("pedagogy.stem.stepAudit.title")}
      className="rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4 text-[13px]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2.5">
        <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
          {t("pedagogy.stem.stepAudit.title")}
        </h3>
        {earliestErrorStep !== null ? (
          <span className="text-[12.5px] font-medium tabular-nums text-[var(--warning)]">
            {t("pedagogy.stem.stepAudit.earliestStep", {
              step: earliestErrorStep,
            })}
          </span>
        ) : (
          <span className="text-[12.5px] font-medium text-[var(--success)]">
            {t("pedagogy.stem.stepAudit.allPassed")}
          </span>
        )}
      </div>

      {!editing ? (
        <ol className="mt-3 space-y-2">
          {stepVerdicts.map((step) => {
            const isValid =
              step.status === "valid" ||
              (earliestErrorStep !== null && step.index < earliestErrorStep);
            const isError =
              !isValid &&
              (step.status === "error" ||
                (earliestErrorStep !== null && step.index === earliestErrorStep));

            const rowTone = isValid
              ? "border-success/30 bg-[var(--success-surface)] text-[var(--success-foreground)]"
              : isError
                ? "border-warning/35 bg-[var(--warning-surface)] text-[var(--warning-foreground)]"
                : "border-[var(--border)] bg-[var(--secondary)] text-[var(--muted-foreground)]";

            return (
              <li
                key={`${step.index}-${step.text.slice(0, 24)}`}
                data-testid={`scratchpad-audit-step-${step.index}-${isValid ? "valid" : isError ? "error" : "unverified"}`}
                className={`flex items-start gap-2.5 rounded-[var(--dt-radius-md)] border px-3 py-2 ${rowTone}`}
              >
                {isValid ? (
                  <CheckCircle2
                    size={15}
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-[var(--success)]"
                  />
                ) : isError ? (
                  <XCircle
                    size={15}
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-[var(--warning)]"
                  />
                ) : (
                  <PauseCircle
                    size={15}
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-[var(--muted-foreground)]"
                  />
                )}

                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-baseline gap-2">
                    <span className="text-[12.5px] font-semibold tabular-nums opacity-80">
                      #{step.index}
                    </span>
                    <span className="min-w-0 flex-1 text-[14px] leading-6">
                      <InlineMathText text={step.text} inlineDisplayMath />
                    </span>
                  </div>

                  {isError && step.hint ? (
                    <p className="text-[12.5px] leading-5">
                      <InlineMathText text={step.hint} inlineDisplayMath />
                    </p>
                  ) : null}

                  {isError && bridgeZh ? (
                    <p className="mt-1.5 border-l-2 border-[var(--info)] pl-2.5 text-[12.5px] leading-5 text-[var(--foreground)]">
                      <InlineMathText text={bridgeZh} inlineDisplayMath />
                    </p>
                  ) : null}

                  {!isValid && !isError ? (
                    <p className="text-[12.5px] leading-5 opacity-85">
                      {earliestErrorStep !== null
                        ? t("pedagogy.stem.stepAudit.pendingStep", {
                            step: earliestErrorStep,
                          })
                        : t("pedagogy.stem.stepAudit.unverifiedStep")}
                    </p>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ol>
      ) : (
        <div className="mt-3 space-y-2">
          <textarea
            rows={Math.max(3, stepVerdicts.length)}
            value={draftText}
            data-testid="scratchpad-audit-edit-textarea"
            onChange={(event) => setDraftText(event.target.value)}
            onKeyDown={(event) => {
              if (isImeComposing(event)) return;
              if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                event.preventDefault();
                handleCommitTranscript();
              } else if (event.key === "Escape") {
                event.preventDefault();
                setEditing(false);
              }
            }}
            aria-label={t("pedagogy.stem.stepAudit.editTranscriptLabel")}
            className="w-full rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] p-2.5 text-[13px] leading-5 text-[var(--foreground)] focus:border-[var(--ring)] focus:outline-2 focus:outline-[var(--ring)]"
          />
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setEditing(false)}
              className="min-h-[44px]"
            >
              {t("Cancel")}
            </Button>
            <Button
              type="button"
              variant="primary"
              size="sm"
              data-testid="scratchpad-audit-recheck-btn"
              onClick={handleCommitTranscript}
              className="min-h-[44px]"
            >
              {t("pedagogy.stem.stepAudit.recheckBtn")}
            </Button>
          </div>
        </div>
      )}

      {!editing && (onCorrectTranscript || (onRetakeStep && earliestErrorStep !== null)) ? (
        <div className="mt-3 flex flex-wrap items-center justify-end gap-2 border-t border-[var(--border)] pt-2.5">
          {onCorrectTranscript ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              data-testid="scratchpad-audit-edit-btn"
              onClick={() => {
                setDraftText(stepVerdicts.map((s) => s.text).join("\n"));
                setEditing(true);
              }}
              className="min-h-[44px]"
            >
              <Edit3 size={14} aria-hidden="true" />
              <span>{t("pedagogy.stem.stepAudit.editBtn")}</span>
            </Button>
          ) : null}
          {onRetakeStep && earliestErrorStep !== null ? (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              data-testid="scratchpad-audit-retake-btn"
              onClick={() => onRetakeStep(earliestErrorStep)}
              className="min-h-[44px]"
            >
              <Camera size={14} aria-hidden="true" />
              <span>
                {t("pedagogy.stem.stepAudit.retakeBtn", {
                  step: earliestErrorStep,
                })}
              </span>
            </Button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
