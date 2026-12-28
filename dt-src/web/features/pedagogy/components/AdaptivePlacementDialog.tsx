"use client";

import { useCallback, useEffect, useId, useMemo, useState } from "react";
import { ArrowRight, BookOpen, Compass, SkipForward, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/shared/ui/Button";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import { CbmConfidenceBar } from "@/components/learning/practice/session/CbmConfidenceBar";
import type { CbmConfidence } from "@/lib/learning-api";
import { isImeComposing } from "@/lib/ime";
import { flashKeycapEcho } from "@/lib/keycap-echo";
import {
  isEditableTextTarget,
  isNonChoiceInteractiveTarget,
  resolveChoiceKeyIndex,
} from "@/lib/practice-keyboard";
import { findStemAtlasSubject } from "../data/stem-atlas-catalog";
import {
  answerStemPlacement,
  commitStemPlacement,
  startStemPlacement,
  type StemPlacementAnswerFeedback,
  type StemPlacementItem,
  type StemPlacementSummary,
} from "../transport/stem-atlas-api";

export interface AdaptivePlacementDialogProps {
  open: boolean;
  pathId: string;
  subjectId?: string;
  workspaceId?: string;
  onClose: () => void;
  onApplied: (summary: StemPlacementSummary) => void;
}

type PlacementPhase = "launch" | "quiz" | "summary";

export function AdaptivePlacementDialog({
  open,
  pathId,
  subjectId,
  workspaceId,
  onClose,
  onApplied,
}: AdaptivePlacementDialogProps) {
  const { t, i18n } = useTranslation();
  const shortInputId = useId();
  const language: "zh" | "en" = i18n.language?.toLowerCase().startsWith("en")
    ? "en"
    : "zh";

  const subject = subjectId ? findStemAtlasSubject(subjectId) : undefined;
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    setHydrated(true);
  }, []);
  const [phase, setPhase] = useState<PlacementPhase>("launch");
  const [pendingAction, setPendingAction] = useState<
    "zero" | "start" | "skip" | "submit" | "shortcut" | null
  >(null);
  const busy = pendingAction !== null;
  const [error, setError] = useState<string | null>(null);
  const [sessionToken, setSessionToken] = useState("");
  const [currentItem, setCurrentItem] = useState<StemPlacementItem | null>(null);
  const [questionIndex, setQuestionIndex] = useState(1);
  const [maxQuestions, setMaxQuestions] = useState(15);
  const [selectedChoice, setSelectedChoice] = useState("");
  const [shortAnswer, setShortAnswer] = useState("");
  const [confidence, setConfidence] = useState<CbmConfidence | null>(null);
  const [consecutiveSkips, setConsecutiveSkips] = useState(0);
  const [leapPrereqCount, setLeapPrereqCount] = useState(0);
  const [nonlinearProgressPct, setNonlinearProgressPct] = useState(0);
  const [lastFeedback, setLastFeedback] =
    useState<StemPlacementAnswerFeedback | null>(null);
  const [summary, setSummary] = useState<StemPlacementSummary | null>(null);

  useEffect(() => {
    if (!open) return;
    setPhase("launch");
    setPendingAction(null);
    setError(null);
    setSessionToken("");
    setCurrentItem(null);
    setQuestionIndex(1);
    setMaxQuestions(15);
    setSelectedChoice("");
    setShortAnswer("");
    setConfidence(null);
    setConsecutiveSkips(0);
    setLeapPrereqCount(0);
    setNonlinearProgressPct(0);
    setLastFeedback(null);
    setSummary(null);
  }, [open, pathId, subjectId]);

  const handleStart = useCallback(
    async (zeroBaseFastStart: boolean) => {
      if (busy) return;
      setPendingAction(zeroBaseFastStart ? "zero" : "start");
      setError(null);
      try {
        const res = await startStemPlacement(
          {
            path_id: pathId,
            ...(subjectId ? { subject_id: subjectId } : {}),
            zero_base_fast_start: zeroBaseFastStart,
            language,
          },
          workspaceId,
        );
        setSessionToken(res.session_token);
        setQuestionIndex(Math.max(1, res.question_index || 1));
        setMaxQuestions(Math.max(10, res.max_questions || 15));
        if (zeroBaseFastStart || res.completed || !res.current_item) {
          const resolvedSummary =
            res.summary ??
            (await commitStemPlacement(
              {
                session_token: res.session_token,
                path_id: pathId,
                ...(subjectId ? { subject_id: subjectId } : {}),
                zero_base_fast_start: zeroBaseFastStart,
                language,
              },
              workspaceId,
            ));
          setSummary(resolvedSummary);
          setPhase("summary");
          onApplied(resolvedSummary);
          return;
        }
        setCurrentItem(res.current_item);
        setSelectedChoice("");
        setShortAnswer("");
        setConfidence(null);
        setConsecutiveSkips(0);
        setLastFeedback(null);
        setPhase("quiz");
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : t("pedagogy.stem.placement.startError"),
        );
      } finally {
        setPendingAction(null);
      }
    },
    [busy, language, onApplied, pathId, subjectId, t, workspaceId],
  );

  const handleZeroBaseShortcut = useCallback(async () => {
    if (busy) return;
    setPendingAction("shortcut");
    setError(null);
    try {
      const committed = await commitStemPlacement(
        {
          ...(sessionToken ? { session_token: sessionToken } : {}),
          path_id: pathId,
          ...(subjectId ? { subject_id: subjectId } : {}),
          zero_base_fast_start: true,
          language,
        },
        workspaceId,
      );
      setSummary(committed);
      setPhase("summary");
      onApplied(committed);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("pedagogy.stem.placement.commitError"),
      );
    } finally {
      setPendingAction(null);
    }
  }, [busy, language, onApplied, pathId, sessionToken, subjectId, t, workspaceId]);

  const submitAnswerOrSkip = useCallback(
    async (skipped: boolean) => {
      if (busy || !currentItem || !sessionToken) return;
      const answerValue =
        currentItem.question_type === "choice"
          ? selectedChoice
          : shortAnswer.trim();
      if (!skipped && !answerValue) return;

      // <16ms local optimistic tactile feedback before server roundtrip.
      flashKeycapEcho(
        skipped
          ? '[data-testid="stem-placement-skip-item-btn"]'
          : '[data-testid="stem-placement-submit-item-btn"]',
      );
      setPendingAction(skipped ? "skip" : "submit");
      setError(null);
      try {
        const res = await answerStemPlacement(
          {
            session_token: sessionToken,
            item_id: currentItem.item_id,
            ...(skipped
              ? { skipped: true }
              : {
                  answer: answerValue,
                  skipped: false,
                  ...(confidence ? { confidence } : {}),
                }),
            language,
          },
          workspaceId,
        );
        const nextSkipStreak =
          typeof res.consecutive_skips === "number"
            ? res.consecutive_skips
            : skipped
              ? consecutiveSkips + 1
              : 0;
        setConsecutiveSkips(nextSkipStreak);
        setLastFeedback(res.last_feedback ?? null);
        const passed = Boolean(res.last_feedback?.passed && !res.last_feedback?.skipped);
        const rawSkippedAncestors = Number(
          (res as unknown as { inferred_ancestor_count?: number; skipped_prereqs_count?: number })
            .skipped_prereqs_count ??
            (res as unknown as { inferred_ancestor_count?: number }).inferred_ancestor_count ??
            0,
        );
        const jumpedSteps = Math.max(0, (res.question_index || questionIndex) - questionIndex - 1);
        const leapCount = passed ? Math.max(rawSkippedAncestors, jumpedSteps) : 0;
        setLeapPrereqCount(leapCount);
        const resolvedMax = Math.max(10, res.max_questions || maxQuestions);
        const linearStep = Math.round((Math.max(1, res.question_index) / resolvedMax) * 100);
        setNonlinearProgressPct((prev) =>
          Math.min(
            96,
            Math.max(
              prev + (skipped ? 4 : passed ? 10 + leapCount * 6 : 6),
              linearStep,
            ),
          ),
        );

        if (res.completed || !res.next_item) {
          const committed = await commitStemPlacement(
            {
              session_token: res.session_token || sessionToken,
              path_id: pathId,
              ...(subjectId ? { subject_id: subjectId } : {}),
              language,
            },
            workspaceId,
          );
          setSummary(committed);
          setPhase("summary");
          onApplied(committed);
          return;
        }

        setQuestionIndex(Math.max(1, res.question_index));
        setMaxQuestions(Math.max(10, res.max_questions || maxQuestions));
        setCurrentItem(res.next_item);
        setSelectedChoice("");
        setShortAnswer("");
        setConfidence(null);
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : t("pedagogy.stem.placement.answerError"),
        );
      } finally {
        setPendingAction(null);
      }
    },
    [
      busy,
      consecutiveSkips,
      currentItem,
      language,
      maxQuestions,
      onApplied,
      pathId,
      confidence,
      questionIndex,
      selectedChoice,
      sessionToken,
      shortAnswer,
      subjectId,
      t,
      workspaceId,
    ],
  );

  const optionEntries = useMemo(
    () =>
      currentItem
        ? Object.entries(currentItem.options ?? {}).sort(([a], [b]) =>
            a.localeCompare(b),
          )
        : [],
    [currentItem],
  );

  // Unified 1-4 / A-D / Enter keyboard protocol for adaptive placement quiz.
  useEffect(() => {
    if (!open || phase !== "quiz" || !currentItem || busy) return;
    const optionKeys = optionEntries.map(([letter]) => letter);
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        event.isComposing ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey
      ) {
        return;
      }
      if (isEditableTextTarget(event.target)) return;
      if (currentItem.question_type === "choice" && optionKeys.length > 0) {
        const idx = resolveChoiceKeyIndex(event.key, optionKeys);
        if (idx >= 0 && idx < optionKeys.length) {
          event.preventDefault();
          const letter = optionKeys[idx];
          const optionSelector = `[data-testid="stem-placement-option-${letter}"]`;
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
          setSelectedChoice(letter);
          return;
        }
      }
      if (event.key === "Enter" && !isNonChoiceInteractiveTarget(event.target)) {
        const hasAnswer =
          currentItem.question_type === "choice"
            ? Boolean(selectedChoice)
            : Boolean(shortAnswer.trim());
        if (hasAnswer) {
          event.preventDefault();
          void submitAnswerOrSkip(false);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [busy, currentItem, open, optionEntries, phase, selectedChoice, shortAnswer, submitAnswerOrSkip]);

  // Some subject packs only provide Chinese topic metadata. In an English
  // check, keep the localized subject as context next to the question index.
  const useSubjectLabel =
    language === "en" &&
    subject &&
    currentItem &&
    /[\u3400-\u9fff]/u.test(currentItem.kc_name + (currentItem.module_name ?? ""));
  const dialogFooter =
    phase === "quiz" && currentItem ? (
      <div
        data-testid="stem-placement-action-pair"
        className="grid w-full min-w-0 grid-cols-2 items-stretch gap-2"
      >
        <Button
          type="button"
          variant="secondary"
          disabled={busy}
          icon={<SkipForward size={15} className="shrink-0" aria-hidden="true" />}
          loading={pendingAction === "skip"}
          data-optimistic-pending={pendingAction === "skip" ? "true" : undefined}
          data-testid="stem-placement-skip-item-btn"
          onClick={() => void submitAnswerOrSkip(true)}
          className="min-h-[42px] w-full min-w-0 px-3 text-center whitespace-normal leading-tight"
        >
          <span className="break-words">{t("pedagogy.stem.placement.skipItemBtn")}</span>
        </Button>

        <Button
          type="button"
          variant="primary"
          data-tactile="commit"
          loading={pendingAction === "submit"}
          data-optimistic-pending={pendingAction === "submit" ? "true" : undefined}
          disabled={
            busy ||
            (currentItem.question_type === "choice"
              ? !selectedChoice
              : !shortAnswer.trim())
          }
          data-testid="stem-placement-submit-item-btn"
          onClick={() => void submitAnswerOrSkip(false)}
          className="min-h-[42px] w-full min-w-0 px-3 text-center whitespace-normal leading-tight"
        >
          <span className="break-words">{t("pedagogy.stem.placement.submitItemBtn")}</span>
        </Button>
      </div>
    ) : phase === "summary" && summary ? (
      <Button
        type="button"
        variant="primary"
        data-tactile="commit"
        data-testid="stem-placement-done-btn"
        onClick={onClose}
        className="min-h-[42px]"
      >
        {t("pedagogy.stem.placement.doneBtn")}
      </Button>
    ) : undefined;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={
        phase === "launch"
          ? t("pedagogy.stem.placement.title")
          : phase === "quiz"
            ? t("pedagogy.stem.placement.quizTitle")
            : t("pedagogy.stem.placement.resultTitle")
      }
      description={phase === "launch" ? t("pedagogy.stem.placement.subtitle") : undefined}
      footer={dialogFooter}
      closeLabel={t("Close")}
      busy={busy}
      size="lg"
    >
      <div
        className="space-y-3"
        data-testid="stem-adaptive-placement-dialog"
        data-untimed="true"
      >
        {error ? (
          <SemanticCallout tone="danger">{error}</SemanticCallout>
        ) : null}

        {phase === "launch" ? (
          <div className="space-y-4">
            <SemanticCallout tone="info" title={t("pedagogy.stem.placement.launchTitle")}>
              <p className="text-[13px] leading-5">
                {t("pedagogy.stem.placement.launchBody")}
              </p>
            </SemanticCallout>

            <div className="flex flex-col gap-2.5 pt-1 sm:flex-row sm:items-center sm:justify-between">
              <Button
                type="button"
                variant="secondary"
                disabled={!hydrated || busy}
                loading={pendingAction === "zero"}
                data-testid="stem-placement-zero-base-launch-btn"
                onClick={() => void handleStart(true)}
                className="min-h-[44px] w-full sm:w-auto"
              >
                {t("pedagogy.stem.placement.zeroBaseBtn")}
              </Button>
              <Button
                type="button"
                variant="primary"
                disabled={!hydrated || busy}
                loading={pendingAction === "start"}
                data-testid="stem-placement-start-btn"
                onClick={() => void handleStart(false)}
                className="min-h-[44px] w-full sm:w-auto"
              >
                <span>{t("pedagogy.stem.placement.startBtn")}</span>
                {pendingAction !== "start" && <ArrowRight size={15} aria-hidden="true" />}
              </Button>
            </div>
          </div>
        ) : null}

        {phase === "quiz" && currentItem ? (
          <div className="space-y-3">
            <div className="space-y-2 border-b border-[var(--border)] pb-2.5 text-[13px]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-[var(--muted-foreground)]">
                  <Compass size={15} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
                  <span className="font-medium text-[var(--foreground)]">
                    {useSubjectLabel ? (
                      subject.nameEn
                    ) : (
                      <>
                        {currentItem.module_name ? (
                          <>
                            <InlineMathText text={currentItem.module_name} inlineDisplayMath />
                            {" · "}
                          </>
                        ) : null}
                        <InlineMathText text={currentItem.kc_name} inlineDisplayMath />
                      </>
                    )}
                  </span>
                </div>
                <span className="tabular-nums text-[12.5px] text-[var(--muted-foreground)]">
                  {t("pedagogy.stem.placement.progressLabel", {
                    current: questionIndex,
                    total: maxQuestions,
                  })}
                </span>
              </div>
              <p className="text-xs leading-5 text-[var(--muted-foreground)]">
                {t("placement.calmReassuranceLine")}
              </p>
              <div
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={nonlinearProgressPct}
                aria-label={t("placement.progressBarAria")}
                data-testid="stem-placement-progress-bar"
                className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]"
              >
                <div
                  className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-long ease-standard motion-reduce:transition-none"
                  style={{ width: `${Math.max(6, nonlinearProgressPct)}%` }}
                />
              </div>
              {leapPrereqCount > 0 ? (
                <p
                  role="status"
                  data-testid="stem-placement-leap-notice"
                  className="inline-flex items-center gap-1 rounded-full bg-[var(--success-surface)] px-2.5 py-0.5 text-xs font-medium text-[var(--success-foreground)]"
                >
                  <Sparkles size={11} aria-hidden="true" />
                  <span>{t("placement.leapConfirmed", { count: leapPrereqCount })}</span>
                </p>
              ) : null}
            </div>

            {lastFeedback?.skipped ? (
              <SemanticCallout tone="info">
                <InlineMathText
                  text={lastFeedback.note || t("pedagogy.stem.placement.skippedNote")}
                  inlineDisplayMath
                />
              </SemanticCallout>
            ) : null}

            {consecutiveSkips >= 3 ? (
              <SemanticCallout
                tone="warning"
                title={t("pedagogy.stem.placement.skipThresholdTitle")}
                action={
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={busy}
                    loading={pendingAction === "shortcut"}
                    data-testid="stem-placement-zero-base-skip-btn"
                    onClick={() => void handleZeroBaseShortcut()}
                    className="min-h-[44px]"
                  >
                    {t("pedagogy.stem.placement.zeroBaseBtn")}
                  </Button>
                }
              >
                <p className="text-[13px] leading-5">
                  {t("pedagogy.stem.placement.skipThresholdBody")}
                </p>
              </SemanticCallout>
            ) : null}

            <div className="text-[15px] leading-relaxed text-[var(--foreground)]">
              <InlineMathText text={currentItem.prompt} inlineDisplayMath />
            </div>

            {currentItem.question_type === "choice" && optionEntries.length > 0 ? (
              <div
                role="radiogroup"
                aria-label={t("pedagogy.stem.placement.optionsLabel")}
                className="space-y-2"
              >
                {optionEntries.map(([letter, text], optIdx) => {
                  const chosen = selectedChoice === letter;
                  return (
                    <button
                      key={letter}
                      type="button"
                      role="radio"
                      aria-checked={chosen}
                      disabled={busy}
                      data-liquid-control="button"
                      data-placement-choice-idx={optIdx}
                      data-testid={`stem-placement-option-${letter}`}
                      onClick={() => setSelectedChoice(letter)}
                      className={`flex min-h-[44px] w-full items-start gap-3 rounded-[var(--dt-radius-lg)] border px-3.5 py-2.5 text-left text-[14px] leading-6 transition-[border-color,background-color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                        chosen
                          ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--foreground)]"
                          : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-[var(--ring)]"
                      }`}
                    >
                      <span className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] text-[12.5px] font-semibold tabular-nums">
                        {letter}
                      </span>
                      <span className="min-w-0 flex-1">
                        <InlineMathText text={text} inlineDisplayMath />
                      </span>
                      {optIdx < 4 ? (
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
            ) : (
              <div className="space-y-1.5">
                <label
                  htmlFor={shortInputId}
                  className="block text-[13px] font-medium text-[var(--foreground)]"
                >
                  {t("pedagogy.stem.placement.shortAnswerLabel")}
                </label>
                <input
                  id={shortInputId}
                  type="text"
                  data-testid="stem-placement-short-input"
                  disabled={busy}
                  value={shortAnswer}
                  onChange={(event) => setShortAnswer(event.target.value)}
                  onKeyDown={(event) => {
                    if (isImeComposing(event)) return;
                    if (event.key === "Enter" && shortAnswer.trim()) {
                      event.preventDefault();
                      void submitAnswerOrSkip(false);
                    }
                  }}
                  placeholder={t("pedagogy.stem.placement.shortAnswerPlaceholder")}
                  className="min-h-[44px] w-full rounded-[var(--dt-radius-lg)] border border-[var(--input)] bg-[var(--background)] px-3.5 py-2 text-[14px] text-[var(--foreground)] focus:border-[var(--ring)] focus:outline-2 focus:outline-[var(--ring)]"
                />
              </div>
            )}

            <CbmConfidenceBar
              value={confidence}
              onChange={setConfidence}
              disabled={busy}
              enableHotkeys={phase === "quiz"}
              testIdPrefix="placement-cbm-confidence"
            />
          </div>
        ) : null}

        {phase === "summary" && summary ? (
          <div className="space-y-4" data-testid="stem-placement-summary">
            <SemanticCallout
              tone="success"
              title={
                summary.zero_base_fast_start
                  ? t("pedagogy.stem.placement.zeroBaseSummaryTitle")
                  : t("pedagogy.stem.placement.summaryTitle", {
                      exempted: summary.exempted_count,
                    })
              }
            >
              <p className="text-[13px] leading-5">
                <InlineMathText
                  text={
                    summary.starting_kp_name
                      ? t("pedagogy.stem.placement.startingPoint", {
                          name: summary.starting_kp_name,
                        })
                      : summary.message || t("pedagogy.stem.placement.readyNotice")
                  }
                  inlineDisplayMath
                />
              </p>
            </SemanticCallout>

            {summary.m0_prereqs.length > 0 ? (
              <details className="space-y-2 border-t border-[var(--border)] pt-2">
                <summary
                  data-testid="stem-placement-review-list"
                  className="cursor-pointer rounded-md py-2 text-[13px] font-semibold text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--primary)]"
                >
                  {t("pedagogy.stem.placement.m0Heading", {
                    count: summary.m0_prereqs.length,
                  })}
                </summary>
                <ul className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
                  {summary.m0_prereqs.map((prereq) => (
                    <li
                      key={prereq.atlas_kc_id}
                      className="flex items-center justify-between gap-2 py-2 text-[13px]"
                    >
                      <span className="flex items-center gap-2 text-[var(--foreground)]">
                        <BookOpen
                          size={14}
                          className="shrink-0 text-[var(--primary)]"
                          aria-hidden="true"
                        />
                        <InlineMathText text={prereq.name_zh} inlineDisplayMath />
                      </span>
                      {prereq.subject_id
                        ? (() => {
                            const subjMeta = findStemAtlasSubject(
                              prereq.subject_id,
                            );
                            const subjLabel = subjMeta
                              ? language === "zh"
                                ? subjMeta.nameZh
                                : subjMeta.nameEn
                              : "";
                            return subjLabel ? (
                              <span className="text-[12.5px] text-[var(--muted-foreground)]">
                                {subjLabel}
                              </span>
                            ) : null;
                          })()
                        : null}
                    </li>
                  ))}
                </ul>
              </details>
            ) : null}
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
