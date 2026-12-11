"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Award,
  FileSearch,
  Loader2,
  Microscope,
  PenLine,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  createTransferChallenge,
  diagnoseDerivationSteps,
  verifyTransferChallenge,
  type QuestionMode,
  type StepDiagnosisResult,
  type TransferChallengeItem,
  type TransferVerifyResult,
} from "@/lib/closed-loop-api";

export interface IsomorphicTransferCardProps {
  entryId: number;
  userAnswer: string;
  wasCorrect: boolean;
  workspaceId?: string;
  autoStart?: boolean;
  isRepeatMistake?: boolean;
  onVerdictChange?: (verdict: TransferVerifyResult["verdict"] | null) => void;
}

export function IsomorphicTransferCard({
  entryId,
  userAnswer,
  wasCorrect,
  workspaceId,
  autoStart = false,
  isRepeatMistake = false,
  onVerdictChange,
}: IsomorphicTransferCardProps) {
  const { t, i18n } = useTranslation();
  const [mode, setMode] = useState<QuestionMode>("choice");
  const [loading, setLoading] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [challenge, setChallenge] = useState<TransferChallengeItem | null>(null);
  const [selected, setSelected] = useState<string>("");
  const [freeInput, setFreeInput] = useState<string>("");
  const [result, setResult] = useState<TransferVerifyResult | null>(null);
  const [error, setError] = useState(false);

  // Step-by-Step Scratchpad Bug Slicer state
  const [slicerOpen, setSlicerOpen] = useState(false);
  const [stepsText, setStepsText] = useState("");
  const [slicerBusy, setSlicerBusy] = useState(false);
  const [stepDiag, setStepDiag] = useState<StepDiagnosisResult | null>(null);

  const autoStartedRef = useRef(false);

  const startVariant = useCallback(
    async (overrideMode?: QuestionMode, focusBug = "", silentOnAutoError = false) => {
      const targetMode = overrideMode ?? mode;
      setLoading(true);
      setError(false);
      setSelected("");
      setFreeInput("");
      setResult(null);
      onVerdictChange?.(null);
      try {
        const next = await createTransferChallenge(
          entryId,
          {
            user_answer: userAnswer,
            was_correct: wasCorrect,
            mode: targetMode,
            focus_bug: focusBug,
            language: i18n.language || "zh",
          },
          workspaceId,
        );
        setChallenge(next);
      } catch {
        if (!silentOnAutoError) {
          setError(true);
        }
      } finally {
        setLoading(false);
      }
    },
    [entryId, i18n.language, mode, onVerdictChange, userAnswer, wasCorrect, workspaceId],
  );

  useEffect(() => {
    if (!autoStart || autoStartedRef.current) return;
    autoStartedRef.current = true;
    void startVariant("choice", "", true);
  }, [autoStart, startVariant]);

  async function submitVariantAnswer(rawAnswer: string) {
    if (!challenge || result || verifying || !rawAnswer.trim()) return;
    setSelected(rawAnswer);
    setVerifying(true);
    setError(false);
    try {
      const verified = await verifyTransferChallenge(
        entryId,
        {
          challenge_id: challenge.challenge_id,
          answer: rawAnswer.trim(),
        },
        workspaceId,
      );
      setResult(verified);
      onVerdictChange?.(verified.verdict);
    } catch {
      setError(true);
    } finally {
      setVerifying(false);
    }
  }

  async function handleSwitchMode(nextMode: QuestionMode) {
    if (loading || verifying || nextMode === mode) return;
    setMode(nextMode);
    if (challenge) {
      await startVariant(nextMode, stepDiag?.bug_tag || "");
    }
  }

  async function handleRunStepSlicer() {
    if (slicerBusy || !stepsText.trim()) return;
    setSlicerBusy(true);
    setError(false);
    try {
      const diag = await diagnoseDerivationSteps(
        entryId,
        {
          steps_text: stepsText.trim(),
          language: i18n.language || "zh",
        },
        workspaceId,
      );
      setStepDiag(diag);
    } catch {
      setError(true);
    } finally {
      setSlicerBusy(false);
    }
  }

  const isGenerative = (challenge?.question_mode ?? mode) === "generative";

  return (
    <div
      data-testid="isomorphic-transfer-card"
      className={`space-y-3 rounded-2xl border p-4 transition-colors ${
        wasCorrect
          ? "border-primary/25 bg-primary/5"
          : "border-amber-500/35 bg-amber-500/6"
      }`}
    >
      {/* Top Toolbar: Mode Switch + Anti-Rote Badge + Step Slicer Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {isRepeatMistake && wasCorrect && (
            <span
              data-testid="anti-rote-gate-badge"
              className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800 dark:text-amber-200"
            >
              <ShieldCheck size={12} aria-hidden="true" />
              <span>{t("closedLoop.antiRoteGateBadge")}</span>
            </span>
          )}
          <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--card)] p-0.5 text-[11px]">
            <button
              type="button"
              data-testid="transfer-mode-choice"
              disabled={loading || verifying}
              onClick={() => void handleSwitchMode("choice")}
              className={`rounded-md px-2 py-0.5 font-medium transition-colors ${
                mode === "choice"
                  ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                  : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              {t("closedLoop.modeChoice")}
            </button>
            <button
              type="button"
              data-testid="transfer-mode-generative"
              disabled={loading || verifying}
              onClick={() => void handleSwitchMode("generative")}
              className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-medium transition-colors ${
                mode === "generative"
                  ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                  : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              <PenLine size={10.5} aria-hidden="true" />
              <span>{t("closedLoop.modeGenerative")}</span>
            </button>
          </div>
        </div>

        <button
          type="button"
          data-testid="step-slicer-toggle"
          aria-expanded={slicerOpen}
          onClick={() => setSlicerOpen((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
        >
          <FileSearch size={12.5} className="text-[var(--primary)]" aria-hidden="true" />
          <span>{t("closedLoop.stepSlicerToggle")}</span>
        </button>
      </div>

      {/* Step-by-Step Scratchpad Bug Slicer Panel */}
      {slicerOpen && (
        <div
          data-testid="step-slicer-panel"
          className="space-y-2.5 rounded-xl border border-border/80 bg-[var(--card)] p-3 text-xs"
        >
          <textarea
            rows={3}
            data-testid="step-slicer-textarea"
            value={stepsText}
            onChange={(e) => setStepsText(e.target.value)}
            placeholder={t("closedLoop.stepSlicerPlaceholder")}
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] p-2.5 font-mono text-xs leading-5 text-[var(--foreground)] placeholder:font-sans placeholder:text-[var(--muted-foreground)] focus:border-[var(--primary)] focus:outline-none"
          />
          <div className="flex justify-end">
            <button
              type="button"
              data-testid="step-slicer-submit"
              disabled={slicerBusy || !stepsText.trim()}
              onClick={() => void handleRunStepSlicer()}
              className="inline-flex min-h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
            >
              {slicerBusy && <Loader2 size={12} className="animate-spin" aria-hidden="true" />}
              <span>
                {slicerBusy ? t("closedLoop.stepSlicerAnalyzing") : t("closedLoop.stepSlicerSubmit")}
              </span>
            </button>
          </div>

          {stepDiag && (
            <div
              data-testid="step-slicer-result"
              className="space-y-2 rounded-lg border border-amber-500/35 bg-amber-500/8 p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-semibold text-amber-800 dark:text-amber-200">
                  <AlertTriangle size={13.5} aria-hidden="true" />
                  <span>{t("closedLoop.stepSlicerBrokenAt", { step: stepDiag.broken_step_number })}</span>
                  <span>· <InlineMathText text={stepDiag.bug_tag} inlineDisplayMath /></span>
                </span>
                <button
                  type="button"
                  data-testid="step-slicer-target-variant-btn"
                  onClick={() => void startVariant(mode, stepDiag.bug_tag)}
                  className="inline-flex items-center gap-1 rounded-md border border-primary/40 bg-[var(--card)] px-2 py-0.5 text-[11px] font-semibold text-[var(--primary)] hover:bg-primary/10"
                >
                  <RefreshCw size={11} aria-hidden="true" />
                  <span>
                    {t("closedLoop.stepSlicerGenerateTargeted", { step: stepDiag.broken_step_number })}
                  </span>
                </button>
              </div>
              <div className="overflow-x-auto rounded-md bg-background/80 px-2.5 py-1.5 text-[11.5px] text-[var(--foreground)]">
                <InlineMathText text={stepDiag.broken_step_text} inlineDisplayMath />
              </div>
              <p className="leading-relaxed text-[var(--foreground)]">
                <InlineMathText text={stepDiag.diagnosis} inlineDisplayMath />
              </p>
              <p className="font-medium text-[var(--primary)]">
                <InlineMathText text={stepDiag.fix_guide} inlineDisplayMath />
              </p>
            </div>
          )}
        </div>
      )}

      {/* Main Variant Challenge Body */}
      {!challenge && !loading ? (
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 text-xs font-semibold text-[var(--foreground)]">
              {wasCorrect ? (
                <ShieldCheck size={15} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
              ) : (
                <Microscope
                  size={15}
                  className="shrink-0 text-amber-600 dark:text-amber-400"
                  aria-hidden="true"
                />
              )}
              <span>
                {t(wasCorrect ? "closedLoop.transferRightTitle" : "closedLoop.transferWrongTitle")}
              </span>
            </div>
            <p className="mt-1 text-xs leading-5 text-[var(--muted-foreground)]">
              {t(wasCorrect ? "closedLoop.transferRightDesc" : "closedLoop.transferWrongDesc")}
            </p>
          </div>

          <button
            type="button"
            data-testid="isomorphic-transfer-trigger"
            onClick={() => void startVariant(mode, stepDiag?.bug_tag || "")}
            className={`inline-flex min-h-9 shrink-0 items-center justify-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition-colors ${
              wasCorrect
                ? "border border-primary/40 bg-[var(--card)] text-[var(--primary)] hover:bg-primary/10"
                : "bg-[var(--primary)] text-[var(--primary-foreground)] hover:opacity-95"
            }`}
          >
            {wasCorrect ? (
              <ShieldCheck size={14} aria-hidden="true" />
            ) : (
              <Microscope size={14} aria-hidden="true" />
            )}
            <span>
              {t(wasCorrect ? "closedLoop.transferStartRight" : "closedLoop.transferStartWrong")}
            </span>
          </button>
        </div>
      ) : loading ? (
        <div className="flex items-center gap-2.5 py-2 text-xs text-[var(--muted-foreground)]">
          <Loader2 size={15} className="animate-spin text-[var(--primary)]" aria-hidden="true" />
          <span>{t("closedLoop.transferGenerating")}</span>
        </div>
      ) : challenge ? (
        <div className="space-y-3">
          {/* Root-Cause Diagnosis Slice */}
          <div className="rounded-xl border border-border/70 bg-card/90 px-3 py-2.5 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-700 dark:text-amber-300">
                {t("closedLoop.transferDiagnosisLabel")} ·{" "}
                <InlineMathText text={challenge.diagnosis_tag} inlineDisplayMath />
              </span>
              <span className="text-[11px] font-medium text-[var(--primary)]">
                {t("closedLoop.transferVariantBadge")}
              </span>
            </div>
            <p className="mt-1.5 leading-relaxed text-[var(--muted-foreground)]">
              <InlineMathText text={challenge.diagnosis_detail} inlineDisplayMath />
            </p>
          </div>

          {/* Isomorphic Variant Stem */}
          <div className="text-sm font-medium leading-relaxed text-[var(--foreground)]">
            <Markdown content={challenge.question} allowHtml={false} variant="compact" />
          </div>

          {/* Generative Input OR 4 Shuffled Options */}
          {isGenerative ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void submitVariantAnswer(freeInput);
              }}
              className="flex flex-col gap-2 sm:flex-row"
            >
              <input
                type="text"
                data-testid="transfer-generative-input"
                disabled={Boolean(result) || verifying}
                value={freeInput}
                onChange={(e) => setFreeInput(e.target.value)}
                placeholder={challenge.prompt_hint || t("closedLoop.generativePlaceholder")}
                className="min-w-0 flex-1 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-xs text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus:border-[var(--primary)] focus:outline-none"
              />
              {!result && (
                <button
                  type="submit"
                  data-testid="transfer-generative-submit"
                  disabled={verifying || !freeInput.trim()}
                  className="inline-flex min-h-9 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 py-2 text-xs font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
                >
                  {verifying && <Loader2 size={13} className="animate-spin" aria-hidden="true" />}
                  <span>{t("closedLoop.generativeSubmit")}</span>
                </button>
              )}
            </form>
          ) : (
            <div className="grid gap-2">
              {Object.entries(challenge.options).map(([letter, optText]) => {
                const isChosen = selected === letter;
                const isRight = result?.correct_answer === letter;
                const optStyle = result
                  ? isRight
                    ? "border-emerald-500/55 bg-emerald-500/12 text-[var(--foreground)]"
                    : isChosen
                      ? "border-destructive/55 bg-destructive/10 text-[var(--foreground)]"
                      : "border-border/60 bg-card/50 opacity-65"
                  : "border-[var(--border)] bg-[var(--card)] hover:border-primary/45 hover:bg-primary/5";

                return (
                  <button
                    key={letter}
                    type="button"
                    data-testid={`transfer-option-${letter}`}
                    disabled={Boolean(result) || verifying}
                    onClick={() => void submitVariantAnswer(letter)}
                    className={`flex w-full items-start gap-2.5 rounded-xl border px-3 py-2.5 text-left text-xs leading-5 transition-colors ${optStyle}`}
                  >
                    <span className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-md bg-[var(--muted)] font-semibold text-[11px]">
                      {letter}
                    </span>
                    <span className="min-w-0 flex-1">
                      <Markdown content={optText} allowHtml={false} variant="compact" />
                    </span>
                  </button>
                );
              })}
            </div>
          )}

          {/* Verdict Banner */}
          {result && (
            <div
              role="status"
              data-testid="transfer-verdict-banner"
              className={`rounded-xl border p-3 text-xs leading-relaxed ${
                result.passed
                  ? "border-emerald-500/35 bg-emerald-500/10"
                  : "border-amber-500/40 bg-amber-500/12"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
                <span className="inline-flex items-center gap-1.5">
                  {result.passed ? (
                    <Award
                      size={15}
                      className="shrink-0 text-emerald-600 dark:text-emerald-400"
                      aria-hidden="true"
                    />
                  ) : (
                    <AlertTriangle
                      size={15}
                      className="shrink-0 text-amber-600 dark:text-amber-400"
                      aria-hidden="true"
                    />
                  )}
                  {result.verdict === "transfer_mastered"
                    ? t("closedLoop.transferVerdictMastered")
                    : result.verdict === "illusion_caught"
                      ? t("closedLoop.transferVerdictIllusion")
                      : t("closedLoop.transferVerdictBlocked")}
                </span>

                <button
                  type="button"
                  onClick={() => void startVariant(mode, stepDiag?.bug_tag || "")}
                  className="inline-flex items-center gap-1 rounded-lg border border-border/80 bg-[var(--card)] px-2.5 py-1 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  <RefreshCw size={11.5} aria-hidden="true" />
                  <span>{t("closedLoop.transferAnotherBtn")}</span>
                </button>
              </div>

              {isGenerative && result.correct_answer && (
                <p className="mt-1.5 font-medium text-[var(--foreground)]">
                  {t("closedLoop.generativeTargetLabel")}{" "}
                  <InlineMathText text={result.correct_answer} inlineDisplayMath />
                </p>
              )}

              {result.explanation && (
                <div className="mt-2 border-t border-border/50 pt-2 text-[var(--muted-foreground)]">
                  <Markdown content={result.explanation} allowHtml={false} variant="compact" />
                </div>
              )}

              {result.synced_mastery_kps && result.synced_mastery_kps.length > 0 && (
                <p className="mt-1.5 text-[11px] font-medium text-[var(--primary)]">
                  {t("closedLoop.syncedMasteryNotice", {
                    names: result.synced_mastery_kps.join(", "),
                  })}
                </p>
              )}
            </div>
          )}
        </div>
      ) : null}

      {error && (
        <div className="mt-2 flex items-center justify-between text-xs text-[var(--destructive)]">
          <span>{t("Retry")}</span>
          <button
            type="button"
            onClick={() => void startVariant(mode, stepDiag?.bug_tag || "")}
            className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[var(--foreground)]"
          >
            {t("Retry")}
          </button>
        </div>
      )}
    </div>
  );
}
