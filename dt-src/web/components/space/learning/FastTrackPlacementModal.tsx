"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  RefreshCw,
  Sparkles,
  Target,
  X,
  XCircle,
  Zap,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  generateMasteryPlacement,
  submitMasteryPlacement,
  type PlacementGenerateResponse,
  type PlacementSubmitResponse,
} from "@/lib/closed-loop-api";

export interface FastTrackPlacementModalProps {
  pathId: string;
  subjectName?: string;
  open: boolean;
  onClose: () => void;
  onApplied: () => void;
}

export function FastTrackPlacementModal({
  pathId,
  subjectName,
  open,
  onClose,
  onApplied,
}: FastTrackPlacementModalProps) {
  const { t, i18n } = useTranslation();
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    setHydrated(true);
  }, []);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [quiz, setQuiz] = useState<PlacementGenerateResponse | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [submitted, setSubmitted] = useState<PlacementSubmitResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const requestSeqRef = useRef(0);
  const activeTokenRef = useRef<string | null>(null);
  const mountedRef = useRef(true);

  const loadQuiz = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    activeTokenRef.current = null;
    setLoading(true);
    setSubmitting(false);
    setErrorMessage(null);
    setAnswers({});
    setSubmitted(null);
    setQuiz(null);
    try {
      const res = await generateMasteryPlacement({
        path_id: pathId,
        max_questions: 5,
        language: i18n.language || "zh",
      });
      if (!mountedRef.current || seq !== requestSeqRef.current) return;
      activeTokenRef.current = res.token ?? null;
      setQuiz(res);
    } catch (err) {
      if (!mountedRef.current || seq !== requestSeqRef.current) return;
      const reason = err instanceof Error ? err.message.trim() : "";
      setErrorMessage(reason);
    } finally {
      if (mountedRef.current && seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [i18n.language, pathId]);

  useEffect(() => {
    mountedRef.current = true;
    if (!open) {
      requestSeqRef.current += 1;
      activeTokenRef.current = null;
      setSubmitting(false);
      return;
    }
    void loadQuiz();
    return () => {
      mountedRef.current = false;
      requestSeqRef.current += 1;
      activeTokenRef.current = null;
    };
  }, [loadQuiz, open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !submitting) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open, submitting]);

  if (!open) return null;

  const totalQuestions = quiz?.questions.length ?? 0;
  const answeredCount = Object.keys(answers).length;
  const placementFallbackCopy = t("closedLoop.placementError", {
    defaultValue: "摸底题目生成失败，请检查模型配置后重试。",
  });

  async function handleSubmit() {
    if (!quiz || !quiz.token || submitting || answeredCount < totalQuestions) return;
    const seqAtSubmit = requestSeqRef.current;
    const tokenAtSubmit = quiz.token;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      const res = await submitMasteryPlacement({
        path_id: pathId,
        token: tokenAtSubmit,
        answers,
        language: i18n.language || "zh",
      });
      if (
        !mountedRef.current ||
        requestSeqRef.current !== seqAtSubmit ||
        activeTokenRef.current !== tokenAtSubmit
      ) {
        return;
      }
      setSubmitted(res);
      onApplied();
    } catch (err) {
      if (
        !mountedRef.current ||
        requestSeqRef.current !== seqAtSubmit ||
        activeTokenRef.current !== tokenAtSubmit
      ) {
        return;
      }
      const reason = err instanceof Error ? err.message.trim() : "";
      setErrorMessage(reason);
    } finally {
      if (
        mountedRef.current &&
        requestSeqRef.current === seqAtSubmit &&
        activeTokenRef.current === tokenAtSubmit
      ) {
        setSubmitting(false);
      }
    }
  }

  const modalTitle = subjectName
    ? `${subjectName} · ${t("closedLoop.placementModalTitle")}`
    : t("closedLoop.placementModalTitle");

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={modalTitle}
      data-testid="mastery-fast-track-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--overlay)] p-4 backdrop-blur-sm"
    >
      <div className="flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--surface-solid)] text-[var(--foreground)] shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[var(--border)] px-5 py-4">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="inline-flex size-7 shrink-0 items-center justify-center rounded-lg bg-[var(--accent)] text-[var(--primary)]">
                <Zap size={15} aria-hidden="true" />
              </span>
              <h2 className="text-base font-semibold">{modalTitle}</h2>
            </div>
            <p className="mt-1 text-xs text-[var(--muted-foreground)]">
              {t("closedLoop.placementSubtitle")}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t("Close")}
            className="inline-flex size-8 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors duration-short ease-standard hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4" data-scroll-stable="true">
          {errorMessage !== null && quiz && !submitted && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs text-destructive"
            >
              <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>{errorMessage || placementFallbackCopy}</span>
            </div>
          )}

          {loading ? (
            <div className="flex flex-col items-center justify-center gap-3 py-14 text-sm text-[var(--muted-foreground)]">
              <Loader2 size={22} className="animate-spin text-[var(--primary)]" aria-hidden="true" />
              <span>{t("closedLoop.placementGenerating")}</span>
            </div>
          ) : errorMessage !== null && !quiz ? (
            <div
              role="alert"
              data-testid="placement-error-card"
              className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-destructive/25 bg-destructive/5 px-5 py-10 text-center"
            >
              <AlertTriangle size={24} className="text-destructive" aria-hidden="true" />
              <div className="space-y-1">
                <p className="text-sm font-medium text-destructive">{placementFallbackCopy}</p>
                {errorMessage && errorMessage !== placementFallbackCopy && (
                  <p className="text-xs text-[var(--muted-foreground)]">{errorMessage}</p>
                )}
              </div>
              <button
                type="button"
                data-testid="placement-regenerate-btn"
                onClick={() => void loadQuiz()}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-2 text-xs font-medium text-[var(--foreground)] transition-colors duration-short ease-standard hover:bg-[var(--muted)]"
              >
                <RefreshCw size={13} aria-hidden="true" />
                <span>
                  {t("closedLoop.regenerateQuestionsBtn", { defaultValue: "重新生成题目" })}
                </span>
              </button>
            </div>
          ) : quiz?.all_mastered ? (
            <div className="flex flex-col items-center justify-center gap-2 py-12 text-center">
              <CheckCircle2 size={28} className="text-success" aria-hidden="true" />
              <p className="text-sm font-medium">{t("closedLoop.placementAllMastered")}</p>
            </div>
          ) : submitted ? (
            <div className="space-y-4" data-testid="mastery-placement-results">
              <div className="rounded-2xl border border-success/35 bg-success-surface p-4">
                <div className="flex items-center gap-2 text-sm font-semibold tabular-nums text-success-foreground">
                  <Sparkles size={16} aria-hidden="true" />
                  <span>
                    {(submitted.cascaded_exempted_count ?? 0) > 0
                      ? t("closedLoop.placementCascadeSummary", {
                          direct: submitted.direct_passed_count ?? submitted.exempted_count,
                          exempted: submitted.exempted_count,
                          cascaded: submitted.cascaded_exempted_count ?? 0,
                        })
                      : t("closedLoop.placementResultSummary", {
                          exempted: submitted.exempted_count,
                          total: submitted.total_tested,
                        })}
                  </span>
                </div>
                {submitted.remaining_weak_objectives.length > 0 && (
                  <div className="mt-2.5 text-xs">
                    <p className="font-medium text-[var(--foreground)]">
                      {t("closedLoop.placementRemainingLabel")}
                    </p>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {submitted.remaining_weak_objectives.map((name) => (
                        <span
                          key={name}
                          className="inline-flex items-center gap-1 rounded-full border border-warning/35 bg-warning-surface px-2.5 py-0.5 text-xs font-medium text-warning-foreground"
                        >
                          <Target size={11} aria-hidden="true" />
                          <InlineMathText text={name} inlineDisplayMath />
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <div className="space-y-2.5">
                {submitted.results.map((item) => (
                  <div
                    key={item.item_id}
                    className={`rounded-xl border p-3 text-xs ${
                      item.passed
                        ? "border-success/30 bg-success-surface/60"
                        : "border-warning/30 bg-warning-surface/60"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
                      <span className="inline-flex min-w-0 items-center gap-1.5">
                        {item.passed ? (
                          <CheckCircle2
                            size={14}
                            className="shrink-0 text-success"
                            aria-hidden="true"
                          />
                        ) : (
                          <XCircle
                            size={14}
                            className="shrink-0 text-warning"
                            aria-hidden="true"
                          />
                        )}
                        <span className="min-w-0">
                          <InlineMathText text={item.module_name} inlineDisplayMath /> ·{" "}
                          <InlineMathText text={item.kp_name} inlineDisplayMath />
                        </span>
                      </span>
                      <span className="text-xs tabular-nums text-[var(--muted-foreground)]">
                        <InlineMathText text={item.user_answer} inlineDisplayMath /> /{" "}
                        <InlineMathText text={item.correct_answer} inlineDisplayMath />
                      </span>
                    </div>
                    {item.explanation && (
                      <p className="mt-1.5 leading-5 text-[var(--foreground-secondary)]">
                        <InlineMathText text={item.explanation} inlineDisplayMath />
                      </p>
                    )}
                    {item.cascaded_names && item.cascaded_names.length > 0 && (
                      <p className="mt-1 font-medium text-success-foreground">
                        <InlineMathText
                          text={t("closedLoop.placementCascadedItemNote", {
                            names: item.cascaded_names.join(", "),
                          })}
                          inlineDisplayMath
                        />
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <>
              <div
                data-testid="placement-warm-hint-box"
                className="flex items-start gap-2 rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-3.5 py-2.5 text-[12.5px] leading-[18px] text-[var(--warning-foreground)]"
              >
                <Sparkles size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                <span>
                  {t("v1_1_polish_a.trackC.placementWarmHint", {
                    defaultValue:
                      "通过即直接免修并跳过前置基础点；未通过仅标记为优先巩固区，不影响后续自由练习。",
                  })}
                </span>
              </div>
              {(quiz?.potential_exempted_total ?? 0) > totalQuestions && (
                <div
                  data-testid="placement-topological-banner"
                  className="rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-3.5 py-2.5 text-xs font-medium tabular-nums text-[var(--warning-foreground)]"
                >
                  {t("closedLoop.placementPotentialBanner", {
                    questions: totalQuestions,
                    total: quiz?.potential_exempted_total ?? totalQuestions,
                  })}
                </div>
              )}
              {quiz?.questions.map((q, idx) => (
                <div
                  key={q.item_id}
                  className="space-y-2.5 rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)] p-4"
                >
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="rounded-md bg-primary/12 px-2 py-0.5 font-semibold tabular-nums text-[var(--primary)]">
                      #{idx + 1} · <InlineMathText text={q.module_name} inlineDisplayMath />
                    </span>
                    <span className="font-medium text-[var(--muted-foreground)]">
                      <InlineMathText text={q.kp_name} inlineDisplayMath />
                    </span>
                    {(q.cascaded_count ?? 0) > 0 && (
                      <span className="rounded-full border border-success/35 bg-success-surface px-2 py-0.5 text-xs font-semibold tabular-nums text-success-foreground">
                        {t("closedLoop.placementCascadeBadge", { count: q.cascaded_count })}
                      </span>
                    )}
                  </div>

                  <div className="text-[13.5px] font-medium leading-relaxed">
                    <Markdown content={q.question} allowHtml={false} variant="compact" />
                  </div>

                  <div className="grid gap-1.5">
                    {Object.entries(q.options).map(([letter, optText]) => {
                      const chosen = answers[q.item_id] === letter;
                      return (
                        <button
                          key={letter}
                          type="button"
                          data-testid={`placement-${q.item_id}-${letter}`}
                          onClick={() =>
                            setAnswers((prev) => ({ ...prev, [q.item_id]: letter }))
                          }
                          className={`flex w-full items-start gap-2.5 rounded-xl border px-3 py-2 text-left text-xs leading-5 transition-colors duration-short ease-standard ${
                            chosen
                              ? "border-primary bg-primary/10 font-medium text-[var(--foreground)]"
                              : "border-[var(--border)] bg-[var(--card)] hover:bg-muted/60"
                          }`}
                        >
                          <span className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-md bg-[var(--muted)] text-xs font-semibold tabular-nums">
                            {letter}
                          </span>
                          <span className="min-w-0 flex-1">
                            <InlineMathText text={optText} inlineDisplayMath />
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}
            </>
          )}
        </div>

        {/* Footer */}
        <div
          className={`flex flex-wrap items-center gap-2.5 border-t border-[var(--border)] bg-[var(--surface-raised)] px-5 py-3.5 ${
            quiz && !submitted && !quiz.all_mastered ? "justify-between" : "justify-end"
          }`}
        >
          {submitted || quiz?.all_mastered ? (
            <button
              type="button"
              data-testid="mastery-placement-done-btn"
              onClick={onClose}
              className="inline-flex min-h-9 items-center justify-center rounded-xl bg-[var(--primary)] px-4 py-2 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity duration-short ease-standard hover:opacity-90"
            >
              {t("closedLoop.placementDoneBtn")}
            </button>
          ) : (
            <>
              {quiz && (
                <button
                  type="button"
                  data-testid="placement-regenerate-btn"
                  disabled={!hydrated || loading || submitting}
                  onClick={() => void loadQuiz()}
                  className="inline-flex min-h-9 items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-xs font-medium text-[var(--foreground-secondary)] transition-colors duration-short ease-standard hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-50"
                >
                  {!hydrated || loading ? (
                    <Loader2 size={12.5} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                  ) : (
                    <RefreshCw size={12.5} aria-hidden="true" />
                  )}
                  <span>
                    {t("closedLoop.regenerateQuestionsBtn", { defaultValue: "重新生成题目" })}
                  </span>
                </button>
              )}
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={onClose}
                  className="inline-flex min-h-9 items-center justify-center rounded-xl border border-[var(--border)] px-3.5 py-2 text-xs font-medium transition-colors duration-short ease-standard hover:bg-[var(--muted)]"
                >
                  {t("Cancel")}
                </button>
                <button
                  type="button"
                  data-testid="mastery-placement-submit-btn"
                  disabled={!hydrated || submitting || loading || totalQuestions === 0 || answeredCount < totalQuestions}
                  onClick={() => void handleSubmit()}
                  className="inline-flex min-h-9 items-center justify-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 py-2 text-xs font-semibold tabular-nums text-[var(--primary-foreground)] transition-opacity duration-short ease-standard hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {(!hydrated || submitting) && <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />}
                  <span>
                    {submitting
                      ? t("closedLoop.placementSubmitting")
                      : t("closedLoop.placementSubmitBtn", {
                          answered: answeredCount,
                          total: totalQuestions,
                        })}
                  </span>
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
