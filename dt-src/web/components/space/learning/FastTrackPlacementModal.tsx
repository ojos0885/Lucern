"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  RefreshCw,
  SkipForward,
  Sparkles,
  Target,
  X,
  XCircle,
  Zap,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { isImeComposing } from "@/lib/ime";
import { flashKeycapEcho } from "@/lib/keycap-echo";
import {
  isEditableTextTarget,
  isNonChoiceInteractiveTarget,
  isTopLayerOverlayActive,
  resolveChoiceKeyIndex,
} from "@/lib/practice-keyboard";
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
  const [skippedIds, setSkippedIds] = useState<Record<string, boolean>>({});
  const [activeIndex, setActiveIndex] = useState(0);
  const [leapNotice, setLeapNotice] = useState<{
    kind: "preview" | "confirmed";
    count: number;
  } | null>(null);
  const [submitted, setSubmitted] = useState<PlacementSubmitResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const requestSeqRef = useRef(0);
  const activeTokenRef = useRef<string | null>(null);
  const mountedRef = useRef(true);
  const leapTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cardRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const modalRef = useRef<HTMLDivElement | null>(null);

  const flashLeapNotice = useCallback(
    (kind: "preview" | "confirmed", count: number) => {
      if (count <= 0) return;
      if (leapTimerRef.current !== null) {
        clearTimeout(leapTimerRef.current);
      }
      setLeapNotice({ kind, count });
      if (kind === "preview") {
        leapTimerRef.current = setTimeout(() => {
          leapTimerRef.current = null;
          setLeapNotice((prev) => (prev?.kind === "preview" ? null : prev));
        }, 3200);
      }
    },
    [],
  );

  const loadQuiz = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    activeTokenRef.current = null;
    if (leapTimerRef.current !== null) {
      clearTimeout(leapTimerRef.current);
      leapTimerRef.current = null;
    }
    setLoading(true);
    setSubmitting(false);
    setErrorMessage(null);
    setAnswers({});
    setSkippedIds({});
    setActiveIndex(0);
    setLeapNotice(null);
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
      if (leapTimerRef.current !== null) {
        clearTimeout(leapTimerRef.current);
        leapTimerRef.current = null;
      }
    };
  }, [loadQuiz, open]);

  const questions = useMemo(() => quiz?.questions ?? [], [quiz?.questions]);
  const totalQuestions = questions.length;

  const isResolved = useCallback(
    (itemId: string) => Boolean(answers[itemId] || skippedIds[itemId]),
    [answers, skippedIds],
  );

  const resolvedCount = useMemo(
    () => questions.filter((q) => Boolean(answers[q.item_id] || skippedIds[q.item_id])).length,
    [answers, questions, skippedIds],
  );

  // Nonlinear weighted progress: high-leverage anchor items with cascaded prereqs
  // leap the bar noticeably further than basic single-skill items.
  const progressPct = useMemo(() => {
    if (submitted) return 100;
    if (totalQuestions === 0) return 0;
    let totalWeight = 0;
    let earnedWeight = 0;
    for (const q of questions) {
      const cascadeBonus = Math.max(0, q.cascaded_count ?? 0);
      const itemWeight = 1 + cascadeBonus;
      totalWeight += itemWeight;
      if (answers[q.item_id]) {
        earnedWeight += itemWeight;
      } else if (skippedIds[q.item_id]) {
        // Skips resolve the item without granting prerequisite-skip credit.
        earnedWeight += 1;
      }
    }
    if (totalWeight <= 0) return 0;
    return Math.min(100, Math.round((earnedWeight / totalWeight) * 100));
  }, [answers, questions, skippedIds, submitted, totalQuestions]);

  const findNextUnresolvedIndex = useCallback(
    (
      fromIdx: number,
      nextAnswers: Record<string, string>,
      nextSkipped: Record<string, boolean>,
    ) => {
      for (let offset = 1; offset <= questions.length; offset += 1) {
        const candidate = (fromIdx + offset) % questions.length;
        const item = questions[candidate];
        if (item && !nextAnswers[item.item_id] && !nextSkipped[item.item_id]) {
          return candidate;
        }
      }
      return fromIdx;
    },
    [questions],
  );

  const selectOption = useCallback(
    (qIndex: number, itemId: string, letter: string) => {
      if (submitting) return;
      const nextAnswers = { ...answers, [itemId]: letter };
      const nextSkipped = { ...skippedIds };
      delete nextSkipped[itemId];
      setAnswers(nextAnswers);
      setSkippedIds(nextSkipped);

      const q = questions[qIndex];
      if (q && (q.cascaded_count ?? 0) > 0) {
        flashLeapNotice("preview", q.cascaded_count ?? 0);
      }

      const nextIdx = findNextUnresolvedIndex(qIndex, nextAnswers, nextSkipped);
      setActiveIndex(nextIdx);
    },
    [answers, findNextUnresolvedIndex, flashLeapNotice, questions, skippedIds, submitting],
  );

  // Instant <16ms optimistic skip with zero confirmation modal.
  const handleSkipQuestion = useCallback(
    (targetIdx?: number) => {
      if (submitting || totalQuestions === 0) return;
      let idx =
        typeof targetIdx === "number"
          ? targetIdx
          : Math.min(Math.max(0, activeIndex), totalQuestions - 1);
      if (
        targetIdx === undefined &&
        questions[idx] &&
        isResolved(questions[idx].item_id)
      ) {
        const firstOpen = questions.findIndex((q) => !isResolved(q.item_id));
        if (firstOpen >= 0) idx = firstOpen;
      }
      const targetQ = questions[idx];
      if (!targetQ) return;
      flashKeycapEcho('[data-testid="mastery-placement-skip-btn"]');
      const nextAnswers = { ...answers };
      delete nextAnswers[targetQ.item_id];
      const nextSkipped = { ...skippedIds, [targetQ.item_id]: true };
      setAnswers(nextAnswers);
      setSkippedIds(nextSkipped);
      setActiveIndex(findNextUnresolvedIndex(idx, nextAnswers, nextSkipped));
    },
    [
      activeIndex,
      answers,
      findNextUnresolvedIndex,
      isResolved,
      questions,
      skippedIds,
      submitting,
      totalQuestions,
    ],
  );

  const handleSubmit = useCallback(async () => {
    if (!quiz || !quiz.token || submitting || resolvedCount < totalQuestions) return;
    const seqAtSubmit = requestSeqRef.current;
    const tokenAtSubmit = quiz.token;
    flashKeycapEcho('[data-testid="mastery-placement-submit-btn"]');
    setSubmitting(true);
    setErrorMessage(null);
    const payloadAnswers: Record<string, string> = {};
    for (const q of questions) {
      payloadAnswers[q.item_id] = skippedIds[q.item_id] ? "" : (answers[q.item_id] ?? "");
    }
    try {
      const res = await submitMasteryPlacement({
        path_id: pathId,
        token: tokenAtSubmit,
        answers: payloadAnswers,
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
      if ((res.cascaded_exempted_count ?? 0) > 0) {
        flashLeapNotice("confirmed", res.cascaded_exempted_count ?? 0);
      }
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
  }, [
    answers,
    flashLeapNotice,
    i18n.language,
    onApplied,
    pathId,
    questions,
    quiz,
    resolvedCount,
    skippedIds,
    submitting,
    totalQuestions,
  ]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || isImeComposing(event) || event.altKey) return;
      if (isTopLayerOverlayActive(event.target, modalRef.current)) return;
      if (event.key === "Escape") {
        if (!submitting) {
          event.preventDefault();
          onClose();
        }
        return;
      }
      if (loading || submitting || submitted || quiz?.all_mastered || totalQuestions === 0) {
        return;
      }
      if (event.ctrlKey || event.metaKey || isEditableTextTarget(event.target)) {
        return;
      }
      const clampedIdx = Math.min(Math.max(0, activeIndex), totalQuestions - 1);
      const activeQuestion = questions[clampedIdx];
      if (!activeQuestion) return;
      const optionKeys = Object.keys(activeQuestion.options);
      const choiceIdx = resolveChoiceKeyIndex(event.key, optionKeys);
      if (choiceIdx >= 0 && choiceIdx < optionKeys.length) {
        event.preventDefault();
        const letter = optionKeys[choiceIdx];
        const optionSelector = `[data-testid="placement-${activeQuestion.item_id}-${letter}"]`;
        flashKeycapEcho(optionSelector);
        const focusedEl = isNonChoiceInteractiveTarget(event.target)
          ? event.target
          : isNonChoiceInteractiveTarget(document.activeElement)
            ? document.activeElement
            : null;
        if (focusedEl) {
          const optionNode = document.querySelector<HTMLElement>(optionSelector);
          if (optionNode) optionNode.focus({ preventScroll: true });
          if (document.activeElement === focusedEl && focusedEl instanceof HTMLElement) {
            focusedEl.blur();
          }
        }
        selectOption(clampedIdx, activeQuestion.item_id, letter);
        return;
      }
      if (event.key === "Enter" && !isNonChoiceInteractiveTarget(event.target)) {
        if (resolvedCount >= totalQuestions) {
          event.preventDefault();
          void handleSubmit();
        } else if (isResolved(activeQuestion.item_id)) {
          event.preventDefault();
          setActiveIndex(findNextUnresolvedIndex(clampedIdx, answers, skippedIds));
        } else if (
          event.target instanceof Element &&
          event.target.closest("[data-placement-choice-idx]")
        ) {
          // Focus stayed on a previously clicked option while activeIndex already moved on;
          // prevent native button click from re-selecting the previous question.
          event.preventDefault();
          const activeCard = cardRefs.current[activeQuestion.item_id];
          activeCard?.scrollIntoView?.({ block: "nearest" });
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    activeIndex,
    answers,
    findNextUnresolvedIndex,
    handleSubmit,
    isResolved,
    loading,
    onClose,
    open,
    questions,
    quiz?.all_mastered,
    resolvedCount,
    selectOption,
    skippedIds,
    submitted,
    submitting,
    totalQuestions,
  ]);

  const activeQuestion =
    totalQuestions > 0
      ? questions[Math.min(Math.max(0, activeIndex), totalQuestions - 1)]
      : null;

  const activeQuestionId = activeQuestion?.item_id ?? null;
  const prevActiveQuestionIdRef = useRef<string | null>(null);
  useEffect(() => {
    if (!open || !activeQuestionId || submitted) {
      prevActiveQuestionIdRef.current = null;
      return;
    }
    const prevId = prevActiveQuestionIdRef.current;
    prevActiveQuestionIdRef.current = activeQuestionId;
    // Preserve scrollTop = 0 on initial open so the calming reassurance banner
    // stays cleanly visible above Q1; only auto-scroll when advancing between items.
    if (prevId === null || prevId === activeQuestionId) return;
    const card = cardRefs.current[activeQuestionId];
    if (!card || typeof card.scrollIntoView !== "function") return;
    const reduce =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    card.scrollIntoView({
      block: "nearest",
      behavior: reduce ? "auto" : "smooth",
    });
  }, [activeQuestionId, open, submitted]);

  if (!open) return null;

  const placementFallbackCopy = t("closedLoop.placementError", {
    defaultValue: "摸底题目生成失败，请检查模型配置后重试。",
  });

  const modalTitle = subjectName
    ? `${subjectName} · ${t("closedLoop.placementModalTitle")}`
    : t("closedLoop.placementModalTitle");

  return (
    <div
      ref={modalRef}
      role="dialog"
      aria-modal="true"
      aria-label={modalTitle}
      data-testid="mastery-fast-track-modal"
      data-untimed="true"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--overlay)] p-2.5 backdrop-blur-sm sm:p-4"
    >
      <div className="dt-dialog-panel flex max-h-[min(92vh,calc(100vh-1.25rem))] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--surface-solid)] text-[var(--foreground)] shadow-2xl">
        {/* Header — deliberately untimed, zero countdown */}
        <div className="shrink-0 space-y-2.5 border-b border-[var(--border)] px-4 py-3 sm:px-5 sm:py-3.5">
          <div className="flex items-start justify-between gap-3">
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

          {!loading && totalQuestions > 0 && !quiz?.all_mastered ? (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="tabular-nums text-[var(--muted-foreground)]">
                  {t("placement.progressStatus", {
                    done: resolvedCount,
                    total: totalQuestions,
                    pct: progressPct,
                  })}
                </span>
                {leapNotice ? (
                  <span
                    role="status"
                    data-testid="placement-leap-notice"
                    className="inline-flex items-center gap-1 rounded-full bg-[var(--success-surface)] px-2.5 py-0.5 text-xs font-medium text-[var(--success-foreground)]"
                  >
                    <Sparkles size={11} aria-hidden="true" />
                    <span>
                      {leapNotice.kind === "confirmed"
                        ? t("placement.leapConfirmed", { count: leapNotice.count })
                        : t("placement.leapPreview", { count: leapNotice.count })}
                    </span>
                  </span>
                ) : null}
              </div>
              <div
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={progressPct}
                aria-label={t("placement.progressBarAria")}
                data-testid="placement-nonlinear-progress"
                data-progress-pct={progressPct}
                className="h-2 w-full overflow-hidden rounded-full bg-[var(--muted)]"
              >
                <div
                  className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-long ease-standard motion-reduce:transition-none"
                  style={{ width: `${progressPct}%` }}
                />
              </div>
            </div>
          ) : null}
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
              <Loader2 size={22} className="animate-spin motion-reduce:animate-none text-[var(--primary)]" aria-hidden="true" />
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
                {submitted.results.map((item) => {
                  const wasSkipped = Boolean(skippedIds[item.item_id]) || !item.user_answer;
                  return (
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
                          {wasSkipped ? (
                            <span>{t("placement.skippedTag")}</span>
                          ) : (
                            <InlineMathText text={item.user_answer} inlineDisplayMath />
                          )}{" "}
                          / <InlineMathText text={item.correct_answer} inlineDisplayMath />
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
                  );
                })}
              </div>
            </div>
          ) : (
            <>
              <div
                data-testid="placement-warm-hint-box"
                className="flex items-start gap-2 rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-3.5 py-2.5 text-[12.5px] leading-[18px] text-[var(--warning-foreground)]"
              >
                <Sparkles size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                <div className="space-y-0.5">
                  <p className="font-medium">
                    {t("placement.calmReassuranceLine")}
                  </p>
                  <p>
                    {t("v1_1_polish_a.trackC.placementWarmHint", {
                      defaultValue:
                        "通过即直接免修并跳过前置基础点；未通过仅标记为优先巩固区，不影响后续自由练习。",
                    })}
                  </p>
                </div>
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
              {questions.map((q, idx) => {
                const isActiveCard = activeQuestion?.item_id === q.item_id;
                const isSkippedCard = Boolean(skippedIds[q.item_id]);
                const optionEntries = Object.entries(q.options);
                return (
                  <div
                    key={q.item_id}
                    ref={(node) => {
                      cardRefs.current[q.item_id] = node;
                    }}
                    data-testid={`placement-card-${q.item_id}`}
                    data-active-question={isActiveCard ? "true" : undefined}
                    data-skipped={isSkippedCard ? "true" : undefined}
                    onClick={() => setActiveIndex(idx)}
                    className={`space-y-2.5 rounded-2xl border bg-[var(--surface-raised)] p-4 transition-[border-color] duration-short ease-standard motion-reduce:transition-none ${
                      isActiveCard
                        ? "border-[var(--primary)]"
                        : "border-[var(--border)]"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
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
                      {isSkippedCard ? (
                        <span
                          data-testid={`placement-skipped-pill-${q.item_id}`}
                          className="rounded-full border border-[var(--border)] bg-[var(--muted)] px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)]"
                        >
                          {t("placement.skippedTag")}
                        </span>
                      ) : (
                        <button
                          type="button"
                          data-testid={`placement-skip-${q.item_id}`}
                          disabled={submitting}
                          onClick={(event) => {
                            event.stopPropagation();
                            handleSkipQuestion(idx);
                          }}
                          className="rounded-md px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                        >
                          {t("placement.dontKnowSkipBtn")}
                        </button>
                      )}
                    </div>

                    <div className="text-[13.5px] font-medium leading-relaxed">
                      <Markdown content={q.question} allowHtml={false} variant="compact" />
                    </div>

                    <div className="grid gap-1.5">
                      {optionEntries.map(([letter, optText], optIdx) => {
                        const chosen = !isSkippedCard && answers[q.item_id] === letter;
                        return (
                          <button
                            key={letter}
                            type="button"
                            data-liquid-control="button"
                            data-placement-choice-idx={optIdx}
                            data-testid={`placement-${q.item_id}-${letter}`}
                            onClick={(event) => {
                              event.stopPropagation();
                              selectOption(idx, q.item_id, letter);
                            }}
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
                            {isActiveCard && optIdx < 4 ? (
                              <kbd
                                aria-hidden="true"
                                className="mt-0.5 hidden shrink-0 rounded border border-[var(--border)] bg-[var(--background)] px-1.5 py-0.5 font-sans text-xs tabular-nums text-[var(--muted-foreground)] sm:inline-block"
                              >
                                {optIdx + 1}
                              </kbd>
                            ) : null}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </>
          )}
        </div>

        {/* Footer — equal-width Don't Know / Skip fixed right beside Submit */}
        <div
          data-testid="mastery-placement-footer"
          className={`flex shrink-0 flex-col-reverse gap-2 border-t border-[var(--border)] bg-[var(--surface-raised)] px-4 py-2.5 sm:flex-row sm:flex-nowrap sm:items-center sm:px-5 sm:py-3 ${
            !submitted && !quiz?.all_mastered ? "sm:justify-between" : "sm:justify-end"
          }`}
        >
          {submitted || quiz?.all_mastered ? (
            <button
              type="button"
              data-testid="mastery-placement-done-btn"
              data-tactile="commit"
              onClick={onClose}
              className="inline-flex min-h-9 items-center justify-center rounded-xl bg-[var(--primary)] px-4 py-2 text-xs font-semibold text-[var(--primary-foreground)] hover:opacity-90"
            >
              {t("closedLoop.placementDoneBtn")}
            </button>
          ) : (
            <>
              <div className="flex shrink-0 items-center justify-between gap-1.5 sm:justify-start">
                {quiz && (
                  <button
                    type="button"
                    data-testid="placement-regenerate-btn"
                    disabled={!hydrated || loading || submitting}
                    onClick={() => void loadQuiz()}
                    className="inline-flex min-h-9 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-xs font-medium text-[var(--foreground-secondary)] transition-colors duration-short ease-standard hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-50"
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
                <button
                  type="button"
                  onClick={onClose}
                  className="inline-flex min-h-9 shrink-0 items-center justify-center whitespace-nowrap rounded-xl px-2.5 py-2 text-xs font-medium text-[var(--muted-foreground)] transition-colors duration-short ease-standard hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                >
                  {t("Cancel")}
                </button>
              </div>
              <div
                data-testid="mastery-placement-action-pair"
                className="grid w-full min-w-0 grid-cols-2 items-stretch gap-2 sm:w-[336px] sm:flex-none"
              >
                <button
                  type="button"
                  data-liquid-control="button"
                  data-testid="mastery-placement-skip-btn"
                  disabled={!hydrated || submitting || loading || totalQuestions === 0}
                  onClick={() => handleSkipQuestion()}
                  className="inline-flex min-h-9 w-full min-w-0 items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-center text-xs font-medium leading-tight text-[var(--foreground)] transition-colors duration-short ease-standard hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <SkipForward size={13} className="shrink-0" aria-hidden="true" />
                  <span className="break-words">{t("placement.dontKnowSkipBtn")}</span>
                </button>
                <button
                  type="button"
                  data-liquid-control="primary"
                  data-tactile="commit"
                  data-testid="mastery-placement-submit-btn"
                  aria-label={t("closedLoop.placementSubmitBtn", {
                    answered: resolvedCount,
                    total: totalQuestions,
                  })}
                  disabled={!hydrated || submitting || loading || totalQuestions === 0 || resolvedCount < totalQuestions}
                  onClick={() => void handleSubmit()}
                  className="inline-flex min-h-9 w-full min-w-0 items-center justify-center gap-1.5 rounded-xl bg-[var(--primary)] px-3 py-2 text-center text-xs font-semibold leading-tight tabular-nums text-[var(--primary-foreground)] hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {(!hydrated || submitting) && <Loader2 size={14} className="shrink-0 animate-spin motion-reduce:animate-none" aria-hidden="true" />}
                  <span className="break-words">
                    {submitting
                      ? t("placement.submittingBtn")
                      : t("placement.submitBtn", {
                          answered: resolvedCount,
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
