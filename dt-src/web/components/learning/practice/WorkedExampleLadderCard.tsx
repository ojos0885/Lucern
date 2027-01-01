"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowDownLeft,
  CheckCircle2,
  Layers,
  Loader2,
  Send,
  Sparkles,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { MathRecallField } from "@/components/common/math/MathRecallField";
import { isImeComposing } from "@/lib/ime";
import { normalizeChemProseAndMath } from "@/lib/katex-config";
import type { AssessmentModality } from "@/lib/practice-source-clean";
import {
  startEncodingLadder,
  submitEncodingLadderStep,
  type EncodingLadderState,
  type EncodingLadderSubmitResult,
} from "@/lib/closed-loop-api";

export interface WorkedExampleLadderCardProps {
  userPrompt?: string;
  assistantAnswer?: string;
  kcId?: string;
  kcLabel?: string;
  sessionId?: string;
  turnId?: string;
  pathId?: string;
  materialId?: string;
  assessmentModality?: AssessmentModality;
  autoStart?: boolean;
  onClose?: () => void;
  onCompleted?: (result: EncodingLadderSubmitResult) => void;
}

export function WorkedExampleLadderCard({
  userPrompt = "",
  assistantAnswer = "",
  kcId = "",
  kcLabel = "",
  sessionId = "",
  turnId = "",
  pathId = "",
  materialId = "",
  assessmentModality = "stem_symbolic",
  autoStart = true,
  onClose,
  onCompleted,
}: WorkedExampleLadderCardProps) {
  const { t, i18n } = useTranslation();
  const isStemSymbolic = assessmentModality === "stem_symbolic";
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(false);
  const [ladder, setLadder] = useState<EncodingLadderState | null>(null);
  const [completionAns, setCompletionAns] = useState("");
  const [selfExplain, setSelfExplain] = useState("");
  const [independentAns, setIndependentAns] = useState("");
  const [lastResult, setLastResult] = useState<EncodingLadderSubmitResult | null>(null);

  async function initLadder() {
    if (loading) return;
    setLoading(true);
    setError(false);
    setLastResult(null);
    setCompletionAns("");
    setSelfExplain("");
    setIndependentAns("");
    try {
      const next = await startEncodingLadder({
        user_prompt: userPrompt,
        assistant_answer: assistantAnswer,
        kc_id: kcId,
        kc_label: kcLabel,
        session_id: sessionId,
        turn_id: turnId,
        path_id: pathId,
        material_id: materialId,
        assessment_modality: assessmentModality,
        language: i18n.language || "zh",
      });
      setLadder(next);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (autoStart && !ladder && !loading) {
      void initLadder();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoStart, kcId, turnId, pathId]);

  async function handleSubmitCompletion() {
    if (!ladder || submitting || !completionAns.trim()) return;
    setSubmitting(true);
    setError(false);
    try {
      const res = await submitEncodingLadderStep(ladder.ladder_id, {
        step: "completion",
        answer: completionAns.trim(),
        self_explanation: selfExplain.trim(),
        language: i18n.language || "zh",
      });
      setLastResult(res);
      setLadder((prev) =>
        prev
          ? {
              ...prev,
              stage: res.stage,
              fallback_count: res.fallback_count,
              completed: res.completed,
            }
          : prev,
      );
    } catch {
      setError(true);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSubmitIndependent() {
    if (!ladder || submitting || !independentAns.trim()) return;
    setSubmitting(true);
    setError(false);
    try {
      const res = await submitEncodingLadderStep(ladder.ladder_id, {
        step: "independent",
        answer: independentAns.trim(),
        language: i18n.language || "zh",
      });
      setLastResult(res);
      setLadder((prev) =>
        prev
          ? {
              ...prev,
              stage: res.stage,
              fallback_count: res.fallback_count,
              completed: res.completed,
            }
          : prev,
      );
      if (res.completed && onCompleted) {
        onCompleted(res);
      }
    } catch {
      setError(true);
    } finally {
      setSubmitting(false);
    }
  }

  const stage = ladder?.stage || "completion";

  return (
    <section
      data-testid="worked-example-ladder-card"
      data-modality={assessmentModality}
      className="mt-2.5 space-y-3 rounded-2xl border border-primary/25 bg-[var(--card)] p-3.5 text-xs shadow-xs sm:p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--foreground)]">
            <Layers size={14} className="text-[var(--primary)]" aria-hidden="true" />
            <span>
              {isStemSymbolic
                ? t("closedLoop.ladderTitle")
                : t("closedLoop.ladderReasoningTitle")}
            </span>
          </span>
          {ladder?.kc_label && (
            <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-[var(--primary)]">
              <InlineMathText text={ladder.kc_label} inlineDisplayMath />
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-medium ${
              stage === "completion"
                ? "bg-primary/15 text-[var(--primary)]"
                : "bg-success-surface text-success-foreground"
            }`}
          >
            {isStemSymbolic
              ? t("closedLoop.ladderStep1Badge")
              : t("closedLoop.ladderReasoningStep1Badge")}
          </span>
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-medium ${
              stage === "independent"
                ? "bg-primary/15 text-[var(--primary)]"
                : stage === "completed"
                  ? "bg-success-surface text-success-foreground"
                  : "bg-muted text-muted-foreground"
            }`}
          >
            {isStemSymbolic
              ? t("closedLoop.ladderStep2Badge")
              : t("closedLoop.ladderReasoningStep2Badge")}
          </span>
          {onClose && (
            <button
              type="button"
              aria-label={t("Close")}
              onClick={onClose}
              className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <X size={13} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      {loading && (
        <div className="flex items-center gap-2 py-3 text-muted-foreground">
          <Loader2 size={14} className="animate-spin text-primary" aria-hidden="true" />
          <span>
            {isStemSymbolic
              ? t("closedLoop.ladderGenerating")
              : t("closedLoop.ladderReasoningGenerating")}
          </span>
        </div>
      )}

      {error && !loading && (
        <div className="flex items-center justify-between gap-2 rounded-xl border border-warning/35 bg-warning-surface px-3 py-2 text-warning-foreground">
          <span className="inline-flex items-center gap-1.5">
            <AlertTriangle size={13} aria-hidden="true" />
            <span>
              {isStemSymbolic
                ? t("closedLoop.ladderError")
                : t("closedLoop.ladderReasoningError")}
            </span>
          </span>
          <button
            type="button"
            onClick={() => void initLadder()}
            className="rounded-md border border-warning/40 px-2 py-0.5 text-xs font-medium hover:bg-background/60"
          >
            {t("Retry")}
          </button>
        </div>
      )}

      {!loading && ladder && (
        <>
          {lastResult?.stepped_down && (
            <div
              data-testid="ladder-stepdown-banner"
              className="flex items-start gap-2 rounded-xl border border-warning/35 bg-warning-surface px-3 py-2 text-xs text-warning-foreground"
            >
              <ArrowDownLeft size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
              <div className="space-y-0.5">
                <div className="font-semibold">
                  {isStemSymbolic
                    ? t("closedLoop.ladderStepdownTitle")
                    : t("closedLoop.ladderReasoningStepdownTitle")}
                </div>
                <div>
                  <InlineMathText text={lastResult.feedback || ""} inlineDisplayMath />
                </div>
              </div>
            </div>
          )}

          {stage === "completion" && (
            <div data-testid="ladder-stage-completion" className="space-y-3">
              <div className="rounded-xl border border-border/70 bg-muted/25 px-3 py-2.5 text-xs leading-relaxed text-foreground">
                <Markdown content={normalizeChemProseAndMath(ladder.completion_prompt)} allowHtml={false} variant="compact" />
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs font-medium text-muted-foreground">
                  {isStemSymbolic
                    ? t("closedLoop.ladderCompletionLabel")
                    : t("closedLoop.ladderReasoningCompletionLabel")}
                </label>
                {isStemSymbolic ? (
                  <MathRecallField
                    testId="ladder-completion-input"
                    value={completionAns}
                    onChange={setCompletionAns}
                    placeholder={t("closedLoop.ladderCompletionPlaceholder")}
                    disabled={submitting}
                    onSubmit={() => {
                      if (selfExplain.trim()) void handleSubmitCompletion();
                    }}
                  />
                ) : (
                  <input
                    aria-label={t("closedLoop.ladderReasoningCompletionPlaceholder")}
                    type="text"
                    data-testid="ladder-completion-input"
                    value={completionAns}
                    disabled={submitting}
                    onChange={(e) => setCompletionAns(e.target.value)}
                    onKeyDown={(e) => {
                      if (isImeComposing(e)) return;
                      if (e.key === "Enter" && completionAns.trim() && selfExplain.trim()) {
                        e.preventDefault();
                        void handleSubmitCompletion();
                      }
                    }}
                    placeholder={t("closedLoop.ladderReasoningCompletionPlaceholder")}
                    className="h-9 w-full rounded-lg border border-border bg-background px-3 text-xs text-foreground placeholder:text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"
                  />
                )}
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor={`ladder-se-${ladder.ladder_id}`}
                  className="block text-xs font-medium text-muted-foreground [&_p]:mb-0"
                >
                  <Markdown content={normalizeChemProseAndMath(ladder.self_explain_prompt)} allowHtml={false} variant="compact" />
                </label>
                <input
                  id={`ladder-se-${ladder.ladder_id}`}
                  type="text"
                  data-testid="ladder-self-explain-input"
                  value={selfExplain}
                  disabled={submitting}
                  onChange={(e) => setSelfExplain(e.target.value)}
                  onKeyDown={(e) => {
                    if (isImeComposing(e)) return;
                    if (e.key === "Enter" && completionAns.trim() && selfExplain.trim()) {
                      e.preventDefault();
                      void handleSubmitCompletion();
                    }
                  }}
                  placeholder={
                    isStemSymbolic
                      ? t("closedLoop.ladderSelfExplainPlaceholder")
                      : t("closedLoop.ladderReasoningSelfExplainPlaceholder")
                  }
                  className="h-9 w-full rounded-lg border border-border bg-background px-3 text-xs text-foreground placeholder:text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"
                />
              </div>

              {lastResult && lastResult.step === "completion" && !lastResult.passed && (
                <div
                  data-testid="ladder-completion-feedback"
                  className="rounded-xl border border-warning/35 bg-warning-surface px-3 py-2 text-xs text-warning-foreground"
                >
                  <InlineMathText text={lastResult.feedback || ""} inlineDisplayMath />
                </div>
              )}

              <div className="flex justify-end">
                <button
                  type="button"
                  data-testid="ladder-submit-completion-btn"
                  disabled={submitting || !completionAns.trim() || !selfExplain.trim()}
                  onClick={() => void handleSubmitCompletion()}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-primary px-3 text-xs font-medium text-primary-foreground transition-[opacity] duration-[var(--dt-duration-short)] hover:opacity-90 disabled:opacity-45"
                >
                  {submitting ? (
                    <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                  ) : (
                    <Send size={12.5} aria-hidden="true" />
                  )}
                  <span>
                    {isStemSymbolic
                      ? t("closedLoop.ladderSubmitStep1")
                      : t("closedLoop.ladderReasoningSubmitStep1")}
                  </span>
                </button>
              </div>
            </div>
          )}

          {stage === "independent" && (
            <div data-testid="ladder-stage-independent" className="space-y-3">
              {lastResult?.step === "completion" && lastResult.passed && (
                <div className="flex items-center gap-1.5 rounded-xl border border-success/35 bg-success-surface px-3 py-1.5 text-xs text-success-foreground">
                  <Sparkles size={13} aria-hidden="true" />
                  <span>
                    <InlineMathText text={lastResult.feedback || ""} inlineDisplayMath />
                  </span>
                </div>
              )}

              <div className="rounded-xl border border-primary/25 bg-accent/60 px-3 py-2.5 text-xs leading-relaxed text-foreground">
                <Markdown content={normalizeChemProseAndMath(ladder.independent_prompt)} allowHtml={false} variant="compact" />
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs font-medium text-muted-foreground">
                  {isStemSymbolic
                    ? t("closedLoop.ladderIndependentLabel")
                    : t("closedLoop.ladderReasoningIndependentLabel")}
                </label>
                {isStemSymbolic ? (
                  <MathRecallField
                    testId="ladder-independent-input"
                    value={independentAns}
                    onChange={setIndependentAns}
                    placeholder={t("closedLoop.ladderIndependentPlaceholder")}
                    disabled={submitting}
                    onSubmit={() => void handleSubmitIndependent()}
                  />
                ) : (
                  <input
                    aria-label={t("closedLoop.ladderReasoningIndependentPlaceholder")}
                    type="text"
                    data-testid="ladder-independent-input"
                    value={independentAns}
                    disabled={submitting}
                    onChange={(e) => setIndependentAns(e.target.value)}
                    onKeyDown={(e) => {
                      if (isImeComposing(e)) return;
                      if (e.key === "Enter" && independentAns.trim()) {
                        e.preventDefault();
                        void handleSubmitIndependent();
                      }
                    }}
                    placeholder={t("closedLoop.ladderReasoningIndependentPlaceholder")}
                    className="h-9 w-full rounded-lg border border-border bg-background px-3 text-xs text-foreground placeholder:text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"
                  />
                )}
              </div>

              <div className="flex justify-end">
                <button
                  type="button"
                  data-testid="ladder-submit-independent-btn"
                  disabled={submitting || !independentAns.trim()}
                  onClick={() => void handleSubmitIndependent()}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-primary px-3 text-xs font-medium text-primary-foreground transition-[opacity] duration-[var(--dt-duration-short)] hover:opacity-90 disabled:opacity-45"
                >
                  {submitting ? (
                    <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                  ) : (
                    <Send size={12.5} aria-hidden="true" />
                  )}
                  <span>{t("closedLoop.ladderSubmitStep2")}</span>
                </button>
              </div>
            </div>
          )}

          {stage === "completed" && (
            <div
              data-testid="ladder-completed-banner"
              className="flex items-start gap-2 rounded-xl border border-success/35 bg-success-surface px-3 py-2.5 text-xs text-success-foreground"
            >
              <CheckCircle2 size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
              <div className="space-y-0.5">
                <div className="font-semibold">
                  {isStemSymbolic
                    ? t("closedLoop.ladderCompletedTitle")
                    : t("closedLoop.ladderReasoningCompletedTitle")}
                </div>
                <div className="text-xs">
                  <InlineMathText
                    text={lastResult?.feedback || t("closedLoop.ladderCompletedSub")}
                    inlineDisplayMath
                  />
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
