"use client";

import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import {
  BookmarkPlus,
  CheckCircle2,
  FastForward,
  HelpCircle,
  Loader2,
  Pause,
  Play,
  RotateCcw,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  DeterministicVerificationBadge,
  type StemSubjectId,
  type TenSubjectVerificationSummary,
} from "@/shared/ui/DeterministicVerificationBadge";
import type { WhiteboardQuickCheckSpec } from "../transport/whiteboard-api";

export interface QuickCheckSubmitFeedback {
  correct: boolean;
  explanation: string;
  verdictLabel?: string;
  verificationSummary?: TenSubjectVerificationSummary | null;
}

export interface LectureClosureVariantPayload {
  variant_id: string;
  source_notebook_item_id?: number;
  subject_id?: StemSubjectId;
  question_mode: "choice" | "symbolic" | "written";
  question: string;
  options?: Record<string, string>;
  expected_answer?: string;
  accepted_variants?: string[];
  hint?: string;
  explanation?: string;
  generator_mode?: string;
  verification_badge?: string;
  verification_summary?: TenSubjectVerificationSummary | null;
}

export interface LectureClosureResult {
  notebook_item_id: number;
  fsrs_scheduled: boolean;
  mutates_verified_mastered?: false;
  fsrs_state?: {
    scheduler_version?: string;
    card_state?: string;
    interval_days?: number;
    review_count?: number;
    due_at?: number;
  };
  isomorphic_variant: LectureClosureVariantPayload;
  verification_summary?: TenSubjectVerificationSummary | null;
}

export interface LectureClosureSource {
  question: string;
  correct_answer?: string;
  user_answer?: string;
  explanation?: string;
  subject_id?: StemSubjectId;
  knowledge_point_id?: string;
  mastery_path_id?: string;
  deck_id?: string;
  frame_id?: string;
  question_id?: string;
  options?: Record<string, string>;
}

export interface LectureQuickCheckOverlayProps {
  mode: "quick_check" | "end_card";
  quickCheck?: WhiteboardQuickCheckSpec | null;
  quickCheckOptions?: Record<string, string>;
  countdownSeconds?: number;
  subjectId?: StemSubjectId;
  verificationSummary?: TenSubjectVerificationSummary | null;
  onSubmitAnswer?: (
    answer: string,
  ) => Promise<QuickCheckSubmitFeedback> | QuickCheckSubmitFeedback;
  onSkip?: () => void;
  onContinue?: () => void;
  onCountdownElapsed?: () => void;
  closureSource?: LectureClosureSource | null;
  onCollectAndGenerate?: (
    source: LectureClosureSource,
  ) => Promise<LectureClosureResult>;
  onGradeVariant?: (
    variant: LectureClosureVariantPayload,
    answer: string,
  ) => Promise<{ correct: boolean; explanation?: string }> | { correct: boolean; explanation?: string };
  className?: string;
}

function normalizeAnswerToken(raw: string): string {
  return raw
    .trim()
    .replace(/^\$+|\$+$/g, "")
    .replace(/\u2212/g, "-")
    .replace(/＝/g, "=")
    .replace(/\s+/g, "")
    .toLowerCase();
}

function evaluateLocalAnswer(
  answer: string,
  expected: string,
  accepted: string[] = [],
  options?: Record<string, string>,
): boolean {
  const norm = normalizeAnswerToken(answer);
  if (!norm) return false;
  const pool = [expected, ...accepted].filter(Boolean);
  if (options && expected) {
    const optVal = options[expected.trim().toUpperCase()];
    if (optVal) pool.push(optVal);
  }
  return pool.some((candidate) => normalizeAnswerToken(candidate) === norm);
}

export function LectureQuickCheckOverlay({
  mode,
  quickCheck,
  quickCheckOptions,
  countdownSeconds = 10,
  subjectId = "h_math",
  verificationSummary = null,
  onSubmitAnswer,
  onSkip,
  onContinue,
  onCountdownElapsed,
  closureSource = null,
  onCollectAndGenerate,
  onGradeVariant,
  className = "",
}: LectureQuickCheckOverlayProps) {
  const { t, i18n } = useTranslation();
  const isEn = (i18n.language || "zh").toLowerCase().startsWith("en");
  const totalSeconds = Number.isFinite(countdownSeconds)
    ? Math.max(1, Math.round(countdownSeconds))
    : 10;
  const inputId = useId();
  const variantInputId = useId();

  // QuickCheck 10s countdown state
  const [remainingSeconds, setRemainingSeconds] = useState(totalSeconds);
  const [paused, setPaused] = useState(false);
  const [answerDraft, setAnswerDraft] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<QuickCheckSubmitFeedback | null>(null);
  const elapsedFiredRef = useRef(false);
  const submitSeqRef = useRef(0);
  const closureSeqRef = useRef(0);
  const variantSeqRef = useRef(0);
  const onElapsedRef = useRef(onCountdownElapsed);
  onElapsedRef.current = onCountdownElapsed;

  // End-card closure state
  const [closureLoading, setClosureLoading] = useState(false);
  const [closureError, setClosureError] = useState<string | null>(null);
  const [closureResult, setClosureResult] = useState<LectureClosureResult | null>(
    null,
  );
  const [variantDraft, setVariantDraft] = useState("");
  const [showVariantHint, setShowVariantHint] = useState(false);
  const [variantSubmitting, setVariantSubmitting] = useState(false);
  const [variantError, setVariantError] = useState<string | null>(null);
  const [variantGraded, setVariantGraded] = useState<{
    correct: boolean;
    explanation: string;
  } | null>(null);

  const closureSourceKey = `${closureSource?.deck_id ?? ""}|${closureSource?.frame_id ?? ""}|${closureSource?.question_id ?? ""}|${closureSource?.question ?? ""}`;

  // Reset countdown and invalidate any in-flight QuickCheck request when a new QuickCheck mounts
  useEffect(() => {
    submitSeqRef.current += 1;
    setRemainingSeconds(totalSeconds);
    setPaused(false);
    setAnswerDraft("");
    setSubmitting(false);
    setSubmitError(null);
    setFeedback(null);
    elapsedFiredRef.current = false;
  }, [quickCheck?.check_id, totalSeconds, mode]);

  // Reset end-card closure state and invalidate stale requests when moving to a different source question
  useEffect(() => {
    closureSeqRef.current += 1;
    variantSeqRef.current += 1;
    setClosureLoading(false);
    setClosureError(null);
    setClosureResult(null);
    setVariantDraft("");
    setShowVariantHint(false);
    setVariantSubmitting(false);
    setVariantError(null);
    setVariantGraded(null);
  }, [closureSourceKey]);

  const timerFinished = remainingSeconds <= 0;

  useEffect(() => {
    if (mode !== "quick_check" || paused || feedback !== null || timerFinished) {
      return;
    }
    const timer = window.setInterval(() => {
      setRemainingSeconds((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [mode, paused, feedback, timerFinished]);

  useEffect(() => {
    if (
      mode === "quick_check" &&
      remainingSeconds === 0 &&
      feedback === null &&
      !elapsedFiredRef.current
    ) {
      elapsedFiredRef.current = true;
      onElapsedRef.current?.();
    }
  }, [mode, remainingSeconds, feedback]);

  const ringGeometry = useMemo(() => {
    const r = 17;
    const circumference = 2 * Math.PI * r;
    const ratio = Math.max(0, Math.min(1, remainingSeconds / totalSeconds));
    const dashOffset = circumference * (1 - ratio);
    return { r, circumference, dashOffset };
  }, [remainingSeconds, totalSeconds]);

  const handleQuickCheckSubmit = async (rawValue: string) => {
    const cleaned = rawValue.trim();
    if (!cleaned || submitting) return;
    const seq = ++submitSeqRef.current;
    setSubmitting(true);
    setSubmitError(null);
    try {
      if (onSubmitAnswer) {
        const res = await onSubmitAnswer(cleaned);
        if (seq !== submitSeqRef.current) return;
        setFeedback(res);
      } else {
        const correct = evaluateLocalAnswer(
          cleaned,
          quickCheck?.expected_answer_canonical ?? "",
          quickCheck?.accepted_variants ?? [],
          quickCheckOptions,
        );
        const explanation = correct
          ? quickCheck?.praise_zh ||
            t("boost6c.quickCheck.verdictCorrect", {
              defaultValue: isEn ? "Spot on" : "回答准确",
            })
          : quickCheck?.gentle_nudge_zh ||
            (quickCheck?.expected_answer_canonical
              ? `${quickCheck.expected_answer_canonical}`
              : t("boost6c.quickCheck.verdictNeedsReview", {
                  defaultValue: isEn
                    ? "Review this inflection point"
                    : "再看一眼关键拐点",
                }));
        if (seq !== submitSeqRef.current) return;
        setFeedback({ correct, explanation, verificationSummary });
      }
    } catch (err) {
      if (seq !== submitSeqRef.current) return;
      setSubmitError(
        err instanceof Error
          ? err.message
          : t("boost6c.quickCheck.submitError", {
              defaultValue: isEn
                ? "Could not verify right now — retry or skip."
                : "暂时无法校验，请重试或直接跳过。",
            }),
      );
    } finally {
      if (seq === submitSeqRef.current) {
        setSubmitting(false);
      }
    }
  };

  const handleQuickCheckForm = (event: FormEvent) => {
    event.preventDefault();
    void handleQuickCheckSubmit(answerDraft);
  };

  const effectiveClosureQuestion = (
    closureSource?.question ||
    quickCheck?.question_zh ||
    ""
  ).trim();

  const handleCollectClosure = async () => {
    if (closureLoading || !effectiveClosureQuestion) return;
    const src: LectureClosureSource = closureSource
      ? {
          ...closureSource,
          subject_id: closureSource.subject_id ?? subjectId,
        }
      : {
          question: effectiveClosureQuestion,
          correct_answer: quickCheck?.expected_answer_canonical || "",
          subject_id: subjectId,
          knowledge_point_id: quickCheck?.kc_id || "",
          frame_id: quickCheck?.anchor_frame_id || "",
        };
    const seq = ++closureSeqRef.current;
    variantSeqRef.current += 1;
    setClosureLoading(true);
    setClosureError(null);
    try {
      if (onCollectAndGenerate) {
        const res = await onCollectAndGenerate(src);
        if (seq !== closureSeqRef.current) return;
        setClosureResult(res);
      } else {
        const response = await fetch("/api/whiteboard/lecture-closure", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            ...src,
            language: isEn ? "en" : "zh",
          }),
        });
        if (!response.ok) {
          let reason = `HTTP ${response.status}`;
          try {
            const errBody = (await response.json()) as { detail?: string };
            if (errBody?.detail) reason = errBody.detail;
          } catch {
            // keep HTTP status reason
          }
          throw new Error(reason);
        }
        const data = (await response.json()) as LectureClosureResult;
        if (seq !== closureSeqRef.current) return;
        setClosureResult(data);
      }
      setVariantDraft("");
      setVariantGraded(null);
      setVariantError(null);
      setShowVariantHint(false);
    } catch (err) {
      if (seq !== closureSeqRef.current) return;
      setClosureError(err instanceof Error ? err.message : "Request failed");
    } finally {
      if (seq === closureSeqRef.current) {
        setClosureLoading(false);
      }
    }
  };

  const handleVariantSubmit = async (rawValue: string) => {
    const cleaned = rawValue.trim();
    const variant = closureResult?.isomorphic_variant;
    if (!cleaned || !variant || variantSubmitting) return;
    const seq = ++variantSeqRef.current;
    setVariantSubmitting(true);
    setVariantError(null);
    try {
      if (onGradeVariant) {
        const graded = await onGradeVariant(variant, cleaned);
        if (seq !== variantSeqRef.current) return;
        setVariantGraded({
          correct: graded.correct,
          explanation: graded.explanation ?? variant.explanation ?? "",
        });
        return;
      }
      const correct = evaluateLocalAnswer(
        cleaned,
        variant.expected_answer ?? "",
        variant.accepted_variants ?? [],
        variant.options,
      );
      if (seq !== variantSeqRef.current) return;
      setVariantGraded({
        correct,
        explanation: variant.explanation ?? "",
      });
    } catch (err) {
      if (seq !== variantSeqRef.current) return;
      setVariantError(
        err instanceof Error
          ? err.message
          : t("boost6c.closure.variantGradeError", {
              defaultValue: isEn
                ? "Could not grade variant — please try again."
                : "变式判题失败，请重试。",
            }),
      );
    } finally {
      if (seq === variantSeqRef.current) {
        setVariantSubmitting(false);
      }
    }
  };

  if (mode === "quick_check") {
    const optionEntries = quickCheckOptions
      ? Object.entries(quickCheckOptions)
      : [];
    const activeSummary =
      feedback?.verificationSummary ?? verificationSummary ?? null;

    return (
      <section
        data-testid="lecture-quickcheck-overlay"
        data-wb-interactive="true"
        aria-label={t("boost6c.quickCheck.eyebrow", {
          defaultValue: isEn
            ? "Key Inflection · 10s QuickCheck"
            : "关键拐点 · 10s 快检",
        })}
        className={`rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5 ${className}`}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            {/* Soft-glow 10s countdown ring with semantic <progress> */}
            <div
              data-testid="quickcheck-countdown-ring"
              className="relative inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[var(--accent)]"
            >
              <progress
                value={remainingSeconds}
                max={totalSeconds}
                aria-label={t("boost6c.quickCheck.countdownAria", {
                  seconds: remainingSeconds,
                  defaultValue: isEn
                    ? `${remainingSeconds} seconds remaining`
                    : `剩余倒计时 ${remainingSeconds} 秒`,
                })}
                aria-valuetext={`${remainingSeconds}s`}
                className="sr-only"
              />
              <svg
                viewBox="0 0 42 42"
                className="h-11 w-11 -rotate-90"
                aria-hidden="true"
              >
                <circle
                  cx="21"
                  cy="21"
                  r={ringGeometry.r}
                  fill="none"
                  stroke="var(--border)"
                  strokeWidth="3"
                />
                <circle
                  cx="21"
                  cy="21"
                  r={ringGeometry.r}
                  fill="none"
                  stroke="var(--primary)"
                  strokeWidth="3"
                  strokeLinecap="round"
                  strokeDasharray={ringGeometry.circumference}
                  strokeDashoffset={ringGeometry.dashOffset}
                  className="transition-[stroke-dashoffset] duration-300 motion-reduce:transition-none"
                />
              </svg>
              <span
                aria-hidden="true"
                data-testid="quickcheck-countdown-value"
                className="absolute font-mono text-xs font-semibold tabular-nums text-[var(--accent-foreground)]"
              >
                {`${remainingSeconds}s`}
              </span>
            </div>

            <div className="min-w-0">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--primary)]">
                <Sparkles size={13} aria-hidden="true" className="shrink-0" />
                <span>
                  {t("boost6c.quickCheck.eyebrow", {
                    defaultValue: isEn
                      ? "Key Inflection · 10s QuickCheck"
                      : "关键拐点 · 10s 快检",
                  })}
                </span>
              </div>
              {remainingSeconds === 0 && !feedback ? (
                <p
                  data-testid="quickcheck-elapsed-hint"
                  className="mt-0.5 text-xs text-[var(--muted-foreground)]"
                >
                  {t("boost6c.quickCheck.timerElapsedHint", {
                    defaultValue: isEn
                      ? "Time is up — answer anytime or continue playback."
                      : "10 秒已到，可随时补答或直接继续播放。",
                  })}
                </p>
              ) : null}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {!feedback ? (
              <button
                type="button"
                data-testid="quickcheck-pause-countdown"
                aria-pressed={paused}
                onClick={() => setPaused((prev) => !prev)}
                className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-3 text-xs font-medium text-[var(--foreground-secondary)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                {paused ? (
                  <>
                    <Play size={12} aria-hidden="true" />
                    <span>
                      {t("boost6c.quickCheck.resumeCountdown", {
                        defaultValue: isEn ? "Resume timer" : "继续倒计时",
                      })}
                    </span>
                  </>
                ) : (
                  <>
                    <Pause size={12} aria-hidden="true" />
                    <span>
                      {t("boost6c.quickCheck.pauseCountdown", {
                        defaultValue: isEn ? "Pause timer" : "暂停倒计时",
                      })}
                    </span>
                  </>
                )}
              </button>
            ) : null}

            <button
              type="button"
              data-testid="quickcheck-skip-btn"
              onClick={() => onSkip?.()}
              className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--background)] px-3 text-xs font-medium text-[var(--foreground-secondary)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <FastForward size={12} aria-hidden="true" />
              <span>
                {t("boost6c.quickCheck.skipBtn", {
                  defaultValue: isEn ? "Skip & keep watching" : "跳过不卡人",
                })}
              </span>
            </button>
          </div>
        </div>

        {quickCheck?.question_zh ? (
          <div
            data-testid="quickcheck-question"
            className="mt-3 rounded-[var(--dt-radius-lg)] bg-[var(--background)] px-3.5 py-3 text-sm leading-6 text-[var(--foreground)]"
          >
            <InlineMathText text={quickCheck.question_zh} inlineDisplayMath />
          </div>
        ) : null}

        {!feedback ? (
          optionEntries.length > 0 ? (
            <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
              {optionEntries.map(([key, val]) => (
                <button
                  key={key}
                  type="button"
                  data-testid={`quickcheck-option-${key}`}
                  disabled={submitting}
                  onClick={() => void handleQuickCheckSubmit(key)}
                  className="flex min-h-10 items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-left text-sm text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                >
                  <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[var(--secondary)] font-mono text-xs font-semibold text-[var(--foreground)]">
                    {key}
                  </span>
                  <span className="min-w-0 flex-1">
                    <InlineMathText text={val} inlineDisplayMath />
                  </span>
                </button>
              ))}
            </div>
          ) : (
            <form
              onSubmit={handleQuickCheckForm}
              className="mt-3 flex flex-wrap items-center gap-2"
            >
              <label htmlFor={inputId} className="sr-only">
                {t("boost6c.quickCheck.inputPlaceholder", {
                  defaultValue: isEn
                    ? "Enter your quick answer or expression..."
                    : "输入你的直觉答案或表达式…",
                })}
              </label>
              <input
                id={inputId}
                type="text"
                data-testid="quickcheck-answer-input"
                value={answerDraft}
                onChange={(e) => setAnswerDraft(e.target.value)}
                placeholder={t("boost6c.quickCheck.inputPlaceholder", {
                  defaultValue: isEn
                    ? "Enter your quick answer or expression..."
                    : "输入你的直觉答案或表达式…",
                })}
                className="min-h-10 min-w-[200px] flex-1 rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-3 text-sm text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              />
              <button
                type="submit"
                data-testid="quickcheck-submit-btn"
                disabled={submitting || !answerDraft.trim()}
                className="inline-flex min-h-10 shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-xs font-semibold text-[var(--primary-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
              >
                {submitting ? (
                  <Loader2
                    size={13}
                    aria-hidden="true"
                    className="animate-spin motion-reduce:animate-none"
                  />
                ) : null}
                <span>
                  {submitting
                    ? t("boost6c.quickCheck.submitting", {
                        defaultValue: isEn ? "Checking..." : "核验中…",
                      })
                    : t("boost6c.quickCheck.submitBtn", {
                        defaultValue: isEn ? "Check answer" : "提交检验",
                      })}
                </span>
              </button>
            </form>
          )
        ) : (
          <div
            data-testid="quickcheck-feedback-panel"
            className={`mt-3 space-y-2.5 rounded-[var(--dt-radius-lg)] border p-3.5 ${
              feedback.correct
                ? "border-success/35 bg-success-surface text-success-foreground"
                : "border-warning/35 bg-warning-surface text-warning-foreground"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold">
                {feedback.correct ? (
                  <CheckCircle2
                    size={14}
                    aria-hidden="true"
                    data-testid="quickcheck-feedback-icon-correct"
                    className="shrink-0"
                  />
                ) : (
                  <HelpCircle
                    size={14}
                    aria-hidden="true"
                    data-testid="quickcheck-feedback-icon-review"
                    className="shrink-0"
                  />
                )}
                <span>
                  {feedback.verdictLabel ||
                    (feedback.correct
                      ? t("boost6c.quickCheck.verdictCorrect", {
                          defaultValue: isEn ? "Spot on" : "回答准确",
                        })
                      : t("boost6c.quickCheck.verdictNeedsReview", {
                          defaultValue: isEn
                            ? "Review this inflection point"
                            : "再看一眼关键拐点",
                        }))}
                </span>
              </div>
              {activeSummary ? (
                <DeterministicVerificationBadge
                  summary={activeSummary}
                  surface="whiteboard"
                  compact
                />
              ) : null}
            </div>
            <p className="text-sm leading-6 text-[var(--foreground)]">
              <InlineMathText text={feedback.explanation} inlineDisplayMath />
            </p>
            <div className="flex justify-end">
              <button
                type="button"
                data-testid="quickcheck-continue-btn"
                onClick={() => onContinue?.()}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-xs font-semibold text-[var(--primary-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <Play size={12} aria-hidden="true" />
                <span>
                  {t("boost6c.quickCheck.continueBtn", {
                    defaultValue: isEn ? "Continue playback" : "继续播放",
                  })}
                </span>
              </button>
            </div>
          </div>
        )}
        {submitError && !feedback ? (
          <p
            role="alert"
            data-testid="quickcheck-submit-error"
            className="mt-2 rounded-[var(--dt-radius-md)] border border-warning/35 bg-warning-surface px-3 py-1.5 text-xs text-warning-foreground"
          >
            {submitError}
          </p>
        ) : null}
      </section>
    );
  }

  // End-of-lecture action card ("收进错题本 + 做 1 道同构变式")
  const variant = closureResult?.isomorphic_variant ?? null;
  const variantOptions = variant?.options ? Object.entries(variant.options) : [];

  return (
    <section
      data-testid="lecture-closure-end-card"
      data-wb-interactive="true"
      aria-label={t("boost6c.closure.eyebrow", {
        defaultValue: isEn ? "End-of-Lecture Closure" : "本节剧场片尾闭环",
      })}
      className={`rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5 ${className}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--primary)]">
          <BookmarkPlus size={14} aria-hidden="true" className="shrink-0" />
          <span>
            {t("boost6c.closure.eyebrow", {
              defaultValue: isEn ? "End-of-Lecture Closure" : "本节剧场片尾闭环",
            })}
          </span>
        </div>

        {closureResult?.fsrs_scheduled ? (
          <span
            data-testid="lecture-closure-fsrs-badge"
            className="inline-flex items-center gap-1.5 rounded-full border border-success/35 bg-success-surface px-2.5 py-1 text-xs font-medium text-success-foreground"
          >
            <CheckCircle2
              size={13}
              aria-hidden="true"
              className="shrink-0 text-[var(--success)]"
            />
            <span>
              {t("boost6c.closure.fsrsConfirmed", {
                defaultValue: isEn
                  ? "Queued in FSRS-6 Review"
                  : "已入 FSRS-6 复习队列",
              })}
            </span>
          </span>
        ) : null}
      </div>

      {closureSource?.question ? (
        <p className="mt-2.5 text-sm leading-6 text-[var(--foreground-secondary)]">
          <InlineMathText text={closureSource.question} inlineDisplayMath />
        </p>
      ) : null}

      {!closureResult ? (
        <div className="mt-3.5 flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            data-testid="lecture-closure-trigger"
            disabled={closureLoading || !effectiveClosureQuestion}
            onClick={() => void handleCollectClosure()}
            className="inline-flex min-h-10 items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-xs font-semibold text-[var(--primary-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-55"
          >
            {closureLoading ? (
              <Loader2
                size={14}
                aria-hidden="true"
                className="animate-spin motion-reduce:animate-none"
              />
            ) : (
              <BookmarkPlus size={14} aria-hidden="true" />
            )}
            <span>
              {closureLoading
                ? t("boost6c.closure.loadingBtn", {
                    defaultValue: isEn
                      ? "Saving & building isomorphic variant..."
                      : "正在入库并生成同构变式…",
                  })
                : t("boost6c.closure.ctaBtn", {
                    defaultValue: isEn
                      ? "Save to Mistake Bank + Try 1 Isomorphic Variant"
                      : "收进错题本 + 做 1 道同构变式",
                  })}
            </span>
          </button>

          {closureError ? (
            <button
              type="button"
              data-testid="lecture-closure-error-retry"
              onClick={() => void handleCollectClosure()}
              className="inline-flex min-h-9 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-warning/35 bg-warning-surface px-3 text-xs font-medium text-warning-foreground"
            >
              <RotateCcw size={12} aria-hidden="true" />
              <span>
                {t("boost6c.closure.errorRetry", {
                  defaultValue: isEn
                    ? "Failed to save — click to retry"
                    : "闭环保存失败，点击重试",
                })}
              </span>
            </button>
          ) : null}
        </div>
      ) : (
        <div
          data-testid="lecture-closure-variant-panel"
          className="mt-3.5 space-y-3 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="space-y-0.5">
              <div className="text-xs font-semibold text-[var(--foreground)]">
                {t("boost6c.closure.variantTitle", {
                  defaultValue: isEn
                    ? "In-Place Isomorphic Self-Check"
                    : "原地同构变式自测",
                })}
              </div>
              <div className="font-mono text-xs tabular-nums text-[var(--muted-foreground)]">
                {t("boost6c.closure.fsrsDetail", {
                  id: closureResult.notebook_item_id,
                  defaultValue: isEn
                    ? `Entry #${closureResult.notebook_item_id} · First review in +1d · No false mastery`
                    : `编号 #${closureResult.notebook_item_id} · 首次复习 +1 天 · 不计虚假掌握`,
                })}
              </div>
            </div>

            {variant?.verification_summary || closureResult.verification_summary ? (
              <DeterministicVerificationBadge
                summary={
                  variant?.verification_summary ??
                  closureResult.verification_summary
                }
                surface="whiteboard"
                compact
              />
            ) : null}
          </div>

          {variant ? (
            <>
              <div
                data-testid="lecture-closure-variant-question"
                className="rounded-[var(--dt-radius-md)] bg-[var(--card)] px-3 py-2.5 text-sm leading-6 text-[var(--foreground)]"
              >
                <InlineMathText text={variant.question} inlineDisplayMath />
              </div>

              {variant.hint ? (
                <div>
                  <button
                    type="button"
                    data-testid="lecture-closure-hint-toggle"
                    aria-expanded={showVariantHint}
                    onClick={() => setShowVariantHint((prev) => !prev)}
                    className="inline-flex items-center gap-1 text-xs font-medium text-[var(--primary)] hover:underline"
                  >
                    <HelpCircle size={12} aria-hidden="true" />
                    <span>
                      {showVariantHint
                        ? t("boost6c.closure.hideHint", {
                            defaultValue: isEn ? "Hide hint" : "收起提示",
                          })
                        : t("boost6c.closure.toggleHint", {
                            defaultValue: isEn ? "Show hint" : "查看思路提示",
                          })}
                    </span>
                  </button>
                  {showVariantHint ? (
                    <p
                      data-testid="lecture-closure-hint-text"
                      className="mt-1.5 rounded-[var(--dt-radius-md)] bg-[var(--secondary)] px-3 py-2 text-xs leading-5 text-[var(--foreground-secondary)]"
                    >
                      {variant.hint}
                    </p>
                  ) : null}
                </div>
              ) : null}

              {variantOptions.length > 0 ? (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {variantOptions.map(([key, val]) => (
                    <button
                      key={key}
                      type="button"
                      data-testid={`lecture-closure-variant-option-${key}`}
                      disabled={variantSubmitting}
                      onClick={() => void handleVariantSubmit(key)}
                      className="flex min-h-9 items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-left text-sm text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                    >
                      <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[var(--secondary)] font-mono text-xs font-semibold">
                        {key}
                      </span>
                      <span className="min-w-0 flex-1">
                        <InlineMathText text={val} inlineDisplayMath />
                      </span>
                    </button>
                  ))}
                </div>
              ) : (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void handleVariantSubmit(variantDraft);
                  }}
                  className="flex flex-wrap items-center gap-2"
                >
                  <label htmlFor={variantInputId} className="sr-only">
                    {t("boost6c.closure.variantPlaceholder", {
                      defaultValue: isEn
                        ? "Enter your answer..."
                        : "输入变式答案…",
                    })}
                  </label>
                  <input
                    id={variantInputId}
                    type="text"
                    data-testid="lecture-closure-variant-input"
                    value={variantDraft}
                    onChange={(e) => setVariantDraft(e.target.value)}
                    placeholder={t("boost6c.closure.variantPlaceholder", {
                      defaultValue: isEn
                        ? "Enter your answer..."
                        : "输入变式答案…",
                    })}
                    className="min-h-9 min-w-[180px] flex-1 rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--card)] px-3 text-sm text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  />
                  <button
                    type="submit"
                    data-testid="lecture-closure-variant-submit"
                    disabled={variantSubmitting || !variantDraft.trim()}
                    className="inline-flex min-h-9 items-center rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 text-xs font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
                  >
                    {t("boost6c.closure.variantSubmit", {
                      defaultValue: isEn ? "Check variant" : "提交自测",
                    })}
                  </button>
                </form>
              )}

              {variantError ? (
                <p
                  role="alert"
                  data-testid="lecture-closure-variant-error"
                  className="rounded-[var(--dt-radius-md)] border border-warning/35 bg-warning-surface px-3 py-2 text-xs text-warning-foreground"
                >
                  {variantError}
                </p>
              ) : null}

              {variantGraded ? (
                <div
                  data-testid="lecture-closure-variant-result"
                  className={`rounded-[var(--dt-radius-md)] border p-3 text-xs leading-5 ${
                    variantGraded.correct
                      ? "border-success/35 bg-success-surface text-success-foreground"
                      : "border-warning/35 bg-warning-surface text-warning-foreground"
                  }`}
                >
                  <div className="font-semibold">
                    {variantGraded.correct
                      ? t("boost6c.closure.variantCorrect", {
                          defaultValue: isEn
                            ? "Variant correct — transfer verified"
                            : "变式答对，迁移成立",
                        })
                      : t("boost6c.closure.variantRetry", {
                          defaultValue: isEn
                            ? "Not quite — review the derivation below"
                            : "思路稍有偏差，可对照下方解析复盘",
                        })}
                  </div>
                  {variantGraded.explanation ? (
                    <p className="mt-1.5 text-[var(--foreground)]">
                      <InlineMathText
                        text={variantGraded.explanation}
                        inlineDisplayMath
                      />
                    </p>
                  ) : null}
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      )}
    </section>
  );
}

export default LectureQuickCheckOverlay;
