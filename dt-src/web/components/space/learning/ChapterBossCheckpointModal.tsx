"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Award,
  CheckCircle2,
  Clock,
  Loader2,
  RefreshCw,
  Sparkles,
  XCircle,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { CbmConfidenceBar } from "@/components/learning/practice/session/CbmConfidenceBar";
import { isImeComposing } from "@/lib/ime";
import type { CbmConfidence } from "@/lib/learning-api";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  startChapterCheckpoint,
  submitChapterCheckpoint,
  type ChapterCheckpointResult,
  type ChapterCheckpointSession,
} from "@/lib/closed-loop-api";
import { scopedUrl } from "@/lib/workspace-scope";

export function ChapterBossCheckpointModal({
  pathId,
  moduleId,
  moduleName,
  mode = "boss",
  onPassed,
  onSubmitted,
  onClose,
}: {
  pathId: string;
  moduleId: string;
  moduleName: string;
  mode?: "boss" | "pretest";
  onPassed?: () => void;
  onSubmitted?: (res: ChapterCheckpointResult) => void;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const isPretest = mode === "pretest";
  const zh = String(i18n.language || "zh")
    .toLowerCase()
    .startsWith("zh");
  const [session, setSession] = useState<ChapterCheckpointSession | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [confidences, setConfidences] = useState<Record<string, CbmConfidence | null>>({});
  const [activeItemIdx, setActiveItemIdx] = useState(0);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<ChapterCheckpointResult | null>(null);
  const [error, setError] = useState("");
  const currentAttempt = useRef<string | null>(null);
  const requestSeqRef = useRef(0);
  const mountedRef = useRef(true);

  const loadCheckpoint = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    currentAttempt.current = null;
    setLoading(true);
    setError("");
    setResult(null);
    setSession(null);
    setAnswers({});
    setConfidences({});
    setActiveItemIdx(0);
    setSubmitting(false);
    try {
      const res = await startChapterCheckpoint({
        path_id: pathId,
        module_id: moduleId,
        mode,
        language: i18n.language || "zh",
      });
      if (!mountedRef.current || seq !== requestSeqRef.current) return;
      currentAttempt.current = res.checkpoint_id;
      setSession(res);
      setElapsedSec(0);
    } catch (err) {
      if (!mountedRef.current || seq !== requestSeqRef.current) return;
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (mountedRef.current && seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [i18n.language, mode, moduleId, pathId]);

  useEffect(() => {
    mountedRef.current = true;
    void loadCheckpoint();
    return () => {
      mountedRef.current = false;
      requestSeqRef.current += 1;
      currentAttempt.current = null;
    };
  }, [loadCheckpoint]);

  useEffect(() => {
    if (!session || result) return;
    const timer = window.setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [session, result]);

  const totalQuestions = session?.questions.length ?? 0;
  const clampedIdx =
    totalQuestions > 0 ? Math.min(Math.max(0, activeItemIdx), totalQuestions - 1) : 0;
  const activeQuestion =
    session && totalQuestions > 0 ? session.questions[clampedIdx] : null;

  useEffect(() => {
    if (!session || result || submitting || !activeQuestion) return;
    const optionKeys = Object.keys(activeQuestion.options || {});
    if (optionKeys.length === 0) return;

    const handleKeyDown = (event: KeyboardEvent) => {
      if (isImeComposing(event)) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }

      let choiceIdx = -1;
      if (/^[1-4]$/.test(event.key)) {
        choiceIdx = Number(event.key) - 1;
      } else if (/^[a-d]$/i.test(event.key)) {
        choiceIdx = event.key.toUpperCase().charCodeAt(0) - 65;
      }
      if (choiceIdx < 0 || choiceIdx >= optionKeys.length) return;

      event.preventDefault();
      const chosenKey = optionKeys[choiceIdx];
      setAnswers((prev) => ({ ...prev, [activeQuestion.item_id]: chosenKey }));
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [activeQuestion, result, session, submitting]);

  const limitSec = session?.time_limit_sec ?? 300;
  const remainingSec = Math.max(0, limitSec - elapsedSec);
  const mins = String(Math.floor(remainingSec / 60)).padStart(2, "0");
  const secs = String(remainingSec % 60).padStart(2, "0");

  async function handleSubmit() {
    if (!session || submitting) return;
    const attemptId = session.checkpoint_id;
    setSubmitting(true);
    setError("");
    try {
      const selectedConfidences: Record<string, CbmConfidence> = {};
      for (const [itemId, val] of Object.entries(confidences)) {
        if (val) selectedConfidences[itemId] = val;
      }
      const submitPayload = {
        answers,
        elapsed_sec: elapsedSec,
        language: i18n.language || "zh",
        ...(Object.keys(selectedConfidences).length > 0
          ? { confidences: selectedConfidences }
          : {}),
      };
      const res = await submitChapterCheckpoint(
        attemptId,
        submitPayload as Parameters<typeof submitChapterCheckpoint>[1],
      );
      if (!mountedRef.current || currentAttempt.current !== attemptId) return;
      setResult(res);
      if (onSubmitted) {
        onSubmitted(res);
      }
      if (!isPretest && res.verified_chapter_mastery && onPassed) {
        onPassed();
      }
    } catch (err) {
      if (mountedRef.current && currentAttempt.current === attemptId) {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      if (mountedRef.current && currentAttempt.current === attemptId) {
        setSubmitting(false);
      }
    }
  }

  const modalTitle = isPretest
    ? t("closedLoop.pretestModalTitle", { name: moduleName })
    : t("closedLoop.bossModalTitle", { name: moduleName });

  return (
    <Dialog
      open={true}
      title={modalTitle}
      onClose={onClose}
      size="lg"
      busy={submitting}
      closeOnBackdrop={!submitting}
      closeOnEscape={!submitting}
      closeLabel={t("Close")}
      className="bg-[var(--card)]"
    >
      <div
        data-testid="chapter-boss-checkpoint-modal"
        className="space-y-4 text-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="rounded-full bg-[var(--accent)] px-2.5 py-0.5 text-xs font-medium text-[var(--accent-foreground)]">
            {isPretest
              ? t("closedLoop.pretestOptionalBadge")
              : t("closedLoop.bossZeroHintBadge")}
          </span>
          {session && !result && (
            <span
              data-testid="chapter-boss-timer"
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold tabular-nums ${
                remainingSec <= 60
                  ? "border-destructive/40 bg-destructive/10 text-destructive"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)]"
              }`}
            >
              <Clock size={12} aria-hidden="true" />
              <span>{`${mins}:${secs}`}</span>
            </span>
          )}
        </div>

        {error && session && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        {loading ? (
          <div className="flex items-center gap-2 py-8 text-[var(--muted-foreground)]">
            <Loader2 size={15} className="animate-spin text-[var(--primary)]" aria-hidden="true" />
            <span>
              {isPretest
                ? t("closedLoop.pretestLoading", {
                    defaultValue: "Preparing baseline pre-test questions...",
                  })
                : t("closedLoop.bossLoading")}
            </span>
          </div>
        ) : !session && error ? (
          <div
            role="alert"
            data-testid="chapter-boss-error-card"
            className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-destructive/30 bg-destructive/10 px-3.5 py-3 text-xs text-destructive"
          >
            <div className="flex min-w-0 flex-1 items-start gap-2">
              <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span className="leading-5">
                {t("closedLoop.checkpointLoadError", {
                  reason: error,
                  defaultValue: "题目生成失败：{{reason}}",
                })}
              </span>
            </div>
            <button
              type="button"
              data-testid="chapter-boss-regenerate-btn"
              disabled={loading}
              onClick={() => void loadCheckpoint()}
              className="inline-flex min-h-[44px] shrink-0 items-center gap-1.5 rounded-lg border border-destructive/35 bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors duration-short ease-standard hover:bg-[var(--muted)] disabled:opacity-50"
            >
              <RefreshCw size={12.5} aria-hidden="true" />
              <span>
                {t("closedLoop.regenerateQuestionsBtn", { defaultValue: "重新生成题目" })}
              </span>
            </button>
          </div>
        ) : result ? (
          <div data-testid="chapter-boss-result-panel" className="space-y-3">
            <div
              className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 ${
                result.verifiable === false
                  ? "border-warning/35 bg-warning-surface"
                  : result.passed
                    ? "border-success/35 bg-success-surface"
                    : "border-[var(--border)] bg-[var(--background)]"
              }`}
            >
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  {(isPretest || result.mode === "pretest") && result.verifiable !== false && !result.timed_out ? (
                    <span
                      data-testid="chapter-pretest-result-pill"
                      className="inline-flex items-center gap-1 rounded-full border border-primary/35 bg-primary/10 px-2.5 py-0.5 text-xs font-semibold tabular-nums text-[var(--primary)]"
                    >
                      <Sparkles size={12.5} aria-hidden="true" />
                      <span>
                        {t("closedLoop.pretestScorePill", {
                          pct: Math.round(result.score_pct),
                        })}
                      </span>
                    </span>
                  ) : result.verifiable === false ? (
                    <span
                      data-testid="chapter-boss-unverifiable-banner"
                      className="inline-flex items-center gap-1 rounded-full border border-warning/40 bg-warning-surface px-2.5 py-0.5 text-xs font-semibold text-warning-foreground"
                    >
                      <AlertTriangle size={12.5} aria-hidden="true" />
                      <span>
                        {t("closedLoop.checkpointFallbackBadge", {
                          defaultValue: "自查练习模式（暂未计入认证）",
                        })}
                      </span>
                    </span>
                  ) : result.passed ? (
                    <span
                      data-testid="chapter-boss-unlocked-pill"
                      className="inline-flex items-center gap-1 rounded-full border border-success/35 bg-success-surface px-2.5 py-0.5 text-xs font-semibold text-success-foreground"
                    >
                      <Award size={13} aria-hidden="true" />
                      <span>{t("closedLoop.bossGoldBadge")}</span>
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full bg-[var(--muted)] px-2.5 py-0.5 text-xs font-semibold tabular-nums text-[var(--foreground)]">
                      <AlertTriangle size={12.5} aria-hidden="true" />
                      <span>
                        {t("closedLoop.bossScoreSummary", {
                          earned: result.score_earned,
                          total: result.score_total,
                          pct: Math.round(result.score_pct),
                        })}
                      </span>
                    </span>
                  )}
                </div>
                <p className="text-xs leading-5 text-[var(--foreground)]">
                  <InlineMathText text={result.feedback_summary} inlineDisplayMath />
                </p>
              </div>

              {result.queued_phase1_count > 0 && (
                <Link
                  href={scopedUrl("/learning/practice?autostart=daily")}
                  data-testid="chapter-boss-go-phase1-link"
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-2 text-xs font-medium text-[var(--primary-foreground)] transition-opacity duration-short ease-standard hover:opacity-90"
                >
                  <span>
                    {t("closedLoop.bossGoPhase1Btn", { count: result.queued_phase1_count })}
                  </span>
                  <ArrowRight size={12} aria-hidden="true" />
                </Link>
              )}
            </div>

            <div className="space-y-2">
              {result.results.map((item, idx) => (
                <div
                  key={item.item_id}
                  className={`flex items-start justify-between gap-2 rounded-xl border px-3.5 py-2.5 ${
                    item.correct === true
                      ? "border-success/25 bg-success-surface/50"
                      : item.correct === false
                        ? "border-destructive/25 bg-destructive/5"
                        : "border-[var(--border)] bg-[var(--background)]"
                  }`}
                >
                  <div className="flex min-w-0 items-start gap-2">
                    {item.correct === true ? (
                      <CheckCircle2
                        size={14}
                        className="mt-0.5 shrink-0 text-success"
                        aria-hidden="true"
                      />
                    ) : item.correct === false ? (
                      <XCircle
                        size={14}
                        className="mt-0.5 shrink-0 text-destructive"
                        aria-hidden="true"
                      />
                    ) : null}
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-semibold text-[var(--foreground)]">
                          <span className="tabular-nums">#{idx + 1}</span> ·{" "}
                          <InlineMathText text={item.kc_name} inlineDisplayMath />
                        </span>
                        {item.correct === null && (
                          <span className="rounded bg-[var(--muted)] px-1.5 py-0.5 text-xs font-medium text-[var(--muted-foreground)]">
                            {t("Not Graded")}
                          </span>
                        )}
                        {item.is_unseen_transfer && (
                          <span className="rounded bg-primary/10 px-1.5 py-0.5 text-xs font-medium text-[var(--primary)]">
                            {t("closedLoop.bossUnseenTransferTag")}
                          </span>
                        )}
                      </div>
                      {item.correct !== null && (item.user_answer || item.expected_answer) && (
                        <div className="flex flex-wrap items-center gap-1.5 text-xs tabular-nums text-[var(--muted-foreground)]">
                          <span className="font-medium text-[var(--foreground)]">
                            <InlineMathText text={item.user_answer || "—"} inlineDisplayMath />
                          </span>
                          {item.expected_answer && (
                            <>
                              <span aria-hidden="true">/</span>
                              <span className="font-medium text-success-foreground">
                                <InlineMathText text={item.expected_answer} inlineDisplayMath />
                              </span>
                            </>
                          )}
                        </div>
                      )}
                      {item.explanation && (
                        <p className="text-xs leading-5 text-[var(--foreground-secondary)]">
                          <InlineMathText text={item.explanation} inlineDisplayMath />
                        </p>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : session && activeQuestion ? (
          <div className="space-y-4">
            {session.verifiable === false ? (
              <div
                data-testid="chapter-boss-unverifiable-banner"
                className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-warning/35 bg-warning-surface px-3.5 py-2.5 text-xs text-warning-foreground"
              >
                <div className="flex min-w-0 flex-1 items-start gap-2">
                  <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                  <span className="leading-5">
                    {t("closedLoop.checkpointFallbackBanner", {
                      defaultValue:
                        "当前章节暂无法通过在线模型生成新题，已切换为自查练习模式；薄弱项仍可正常记录，点击右侧可重试在线出题。",
                    })}
                  </span>
                </div>
                <button
                  type="button"
                  data-testid="chapter-boss-regenerate-btn"
                  disabled={loading || submitting}
                  onClick={() => void loadCheckpoint()}
                  className="inline-flex min-h-[36px] shrink-0 items-center gap-1.5 rounded-lg border border-warning/40 bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors duration-short ease-standard hover:bg-[var(--muted)] disabled:opacity-50"
                >
                  <RefreshCw size={12} aria-hidden="true" />
                  <span>
                    {t("closedLoop.regenerateQuestionsBtn", { defaultValue: "重新生成题目" })}
                  </span>
                </button>
              </div>
            ) : (
              <p className="text-xs leading-5 text-[var(--muted-foreground)]">
                {isPretest
                  ? t("closedLoop.pretestIntroNote", {
                      defaultValue:
                        "3 quick baseline questions to measure your starting point before studying; does not block module progress.",
                    })
                  : t("closedLoop.bossIntroNote")}
              </p>
            )}

            {/* Question Stepper Header */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2">
              <div
                role="tablist"
                aria-label={t("closedLoop.questionStepperLabel", {
                  defaultValue: "Question stepper",
                })}
                className="flex flex-wrap items-center gap-1.5"
              >
                {session.questions.map((qItem, idx) => {
                  const isCurrent = idx === clampedIdx;
                  const isAnswered = Boolean(answers[qItem.item_id]?.trim());
                  return (
                    <button
                      key={qItem.item_id}
                      type="button"
                      role="tab"
                      aria-selected={isCurrent}
                      aria-current={isCurrent ? "step" : undefined}
                      data-testid={`boss-step-dot-${idx + 1}`}
                      onClick={() => setActiveItemIdx(idx)}
                      className={`inline-flex h-8 min-w-[32px] items-center justify-center rounded-full border px-2 text-xs font-semibold tabular-nums transition-colors duration-150 ${
                        isCurrent
                          ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                          : isAnswered
                            ? "border-[color-mix(in_srgb,var(--primary)_45%,transparent)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                            : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      }`}
                    >
                      {idx + 1}
                    </button>
                  );
                })}
              </div>
              <span
                data-testid="chapter-boss-step-counter"
                className="text-xs font-medium tabular-nums text-[var(--muted-foreground)]"
              >
                {t("closedLoop.stepQuestionCounter", {
                  current: clampedIdx + 1,
                  total: totalQuestions,
                  defaultValue: "Question {{current}} of {{total}}",
                })}
              </span>
            </div>

            {/* Single-Focus Active Question Card */}
            {(() => {
              const q = activeQuestion;
              const idx = clampedIdx;
              const hasChoices = q.options && Object.keys(q.options).length > 0;
              return (
                <div
                  key={q.item_id}
                  data-testid={`boss-question-${idx + 1}`}
                  className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-4"
                >
                  <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-[var(--muted-foreground)]">
                      <span className="tabular-nums">#{idx + 1}</span> ·{" "}
                      <InlineMathText text={q.kc_name} inlineDisplayMath />
                    </span>
                    {q.is_unseen_transfer && (
                      <span
                        data-testid="boss-unseen-transfer-badge"
                        className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-xs font-semibold text-[var(--primary)]"
                      >
                        <Sparkles size={11} aria-hidden="true" />
                        <span>{t("closedLoop.bossUnseenTransferTag")}</span>
                      </span>
                    )}
                  </div>
                  <div className="text-[15px] leading-relaxed text-[var(--foreground)]">
                    <Markdown variant="compact" content={q.question} />
                  </div>
                  {hasChoices ? (
                    <div className="mt-3 flex flex-col gap-2">
                      {Object.entries(q.options).map(([key, label]) => {
                        const chosen = answers[q.item_id] === key;
                        return (
                          <button
                            key={key}
                            type="button"
                            onClick={() =>
                              setAnswers((prev) => ({ ...prev, [q.item_id]: key }))
                            }
                            className={`flex min-h-[44px] w-full items-start gap-2 rounded-lg border px-3.5 py-2.5 text-left text-[13px] leading-5 transition-colors duration-short ease-standard ${
                              chosen
                                ? "border-primary bg-[var(--accent)] font-medium text-[var(--foreground)]"
                                : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:bg-[var(--muted)]"
                            }`}
                          >
                            <span className="shrink-0 font-semibold tabular-nums">{key}.</span>
                            <span className="min-w-0 flex-1">
                              <InlineMathText text={label} inlineDisplayMath />
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  ) : (
                    <input
                      aria-label={t("closedLoop.bossInputPlaceholder")}
                      type="text"
                      data-testid={`boss-input-${idx + 1}`}
                      value={answers[q.item_id] || ""}
                      onChange={(e) =>
                        setAnswers((prev) => ({ ...prev, [q.item_id]: e.target.value }))
                      }
                      placeholder={t("closedLoop.bossInputPlaceholder")}
                      className="mt-3 min-h-[44px] w-full rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[13px] text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                    />
                  )}
                  <div className="mt-3">
                    <CbmConfidenceBar
                      compact
                      value={confidences[q.item_id] ?? null}
                      onChange={(next) => {
                        setConfidences((prev) => ({ ...prev, [q.item_id]: next }));
                      }}
                      disabled={submitting}
                      enableHotkeys
                      testIdPrefix={`boss-cbm-${idx + 1}`}
                    />
                  </div>
                </div>
              );
            })()}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <div className="flex flex-wrap items-center gap-2">
                {session.verifiable !== false && (
                  <button
                    type="button"
                    data-testid="chapter-boss-regenerate-btn"
                    disabled={loading || submitting}
                    onClick={() => void loadCheckpoint()}
                    className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 text-xs font-medium text-[var(--foreground-secondary)] transition-colors duration-short ease-standard hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-45"
                  >
                    <RefreshCw size={12.5} aria-hidden="true" />
                    <span>
                      {t("closedLoop.regenerateQuestionsBtn", { defaultValue: "重新生成题目" })}
                    </span>
                  </button>
                )}
                {totalQuestions > 1 && clampedIdx > 0 && (
                  <button
                    type="button"
                    data-testid="chapter-boss-prev-btn"
                    disabled={submitting}
                    onClick={() => setActiveItemIdx((prev) => Math.max(0, prev - 1))}
                    className="inline-flex min-h-[44px] items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 text-xs font-medium text-[var(--foreground)] transition-colors duration-short ease-standard hover:bg-[var(--muted)] disabled:opacity-45"
                  >
                    <ArrowLeft size={13} aria-hidden="true" />
                    <span>
                      {t("closedLoop.prevQuestionBtn", {
                        defaultValue: "Previous",
                      })}
                    </span>
                  </button>
                )}
              </div>

              {clampedIdx < totalQuestions - 1 ? (
                <button
                  type="button"
                  data-testid="chapter-boss-next-btn"
                  disabled={submitting}
                  onClick={() =>
                    setActiveItemIdx((prev) => Math.min(totalQuestions - 1, prev + 1))
                  }
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity duration-short ease-standard hover:opacity-90 disabled:opacity-45"
                >
                  <span>
                    {t("closedLoop.nextQuestionBtn", {
                      defaultValue: "Next",
                    })}
                  </span>
                  <ArrowRight size={13} aria-hidden="true" />
                </button>
              ) : (
                <button
                  type="button"
                  data-testid="chapter-boss-submit-btn"
                  disabled={submitting}
                  onClick={() => void handleSubmit()}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity duration-short ease-standard hover:opacity-90 disabled:opacity-45"
                >
                  {submitting && <Loader2 size={13} className="animate-spin" aria-hidden="true" />}
                  <span>
                    {isPretest
                      ? t("closedLoop.pretestSubmitBtn", {
                          defaultValue: "Submit Baseline Check",
                        })
                      : t("closedLoop.bossSubmitBtn")}
                  </span>
                </button>
              )}
            </div>
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
