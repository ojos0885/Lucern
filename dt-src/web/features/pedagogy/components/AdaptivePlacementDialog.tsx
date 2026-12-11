"use client";

import { useCallback, useEffect, useId, useState } from "react";
import { ArrowRight, CheckCircle2, Compass, Loader2, SkipForward } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/shared/ui/Button";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import { CbmConfidenceBar } from "@/components/learning/practice/session/CbmConfidenceBar";
import type { CbmConfidence } from "@/lib/learning-api";
import { isImeComposing } from "@/lib/ime";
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

  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    setHydrated(true);
  }, []);
  const [phase, setPhase] = useState<PlacementPhase>("launch");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sessionToken, setSessionToken] = useState("");
  const [currentItem, setCurrentItem] = useState<StemPlacementItem | null>(null);
  const [questionIndex, setQuestionIndex] = useState(1);
  const [maxQuestions, setMaxQuestions] = useState(15);
  const [selectedChoice, setSelectedChoice] = useState("");
  const [shortAnswer, setShortAnswer] = useState("");
  const [confidence, setConfidence] = useState<CbmConfidence | null>(null);
  const [consecutiveSkips, setConsecutiveSkips] = useState(0);
  const [lastFeedback, setLastFeedback] =
    useState<StemPlacementAnswerFeedback | null>(null);
  const [summary, setSummary] = useState<StemPlacementSummary | null>(null);

  useEffect(() => {
    if (!open) return;
    setPhase("launch");
    setBusy(false);
    setError(null);
    setSessionToken("");
    setCurrentItem(null);
    setQuestionIndex(1);
    setMaxQuestions(15);
    setSelectedChoice("");
    setShortAnswer("");
    setConfidence(null);
    setConsecutiveSkips(0);
    setLastFeedback(null);
    setSummary(null);
  }, [open, pathId, subjectId]);

  const handleStart = useCallback(
    async (zeroBaseFastStart: boolean) => {
      if (busy) return;
      setBusy(true);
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
        setBusy(false);
      }
    },
    [busy, language, onApplied, pathId, subjectId, t, workspaceId],
  );

  const handleZeroBaseShortcut = useCallback(async () => {
    if (busy) return;
    setBusy(true);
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
      setBusy(false);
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

      setBusy(true);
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
        setBusy(false);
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
      selectedChoice,
      sessionToken,
      shortAnswer,
      subjectId,
      t,
      workspaceId,
    ],
  );

  const optionEntries = currentItem
    ? Object.entries(currentItem.options ?? {}).sort(([a], [b]) =>
        a.localeCompare(b),
      )
    : [];

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t("pedagogy.stem.placement.title")}
      description={t("pedagogy.stem.placement.subtitle")}
      closeLabel={t("Close")}
      busy={busy}
      size="lg"
    >
      <div className="space-y-4" data-testid="stem-adaptive-placement-dialog">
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
                data-testid="stem-placement-zero-base-launch-btn"
                onClick={() => void handleStart(true)}
                className="min-h-[44px] w-full sm:w-auto"
              >
                {t("pedagogy.stem.placement.zeroBaseBtn")}
              </Button>
              <Button
                type="button"
                variant="primary"
                loading={!hydrated || busy}
                data-testid="stem-placement-start-btn"
                onClick={() => void handleStart(false)}
                className="min-h-[44px] w-full sm:w-auto"
              >
                <span>{t("pedagogy.stem.placement.startBtn")}</span>
                <ArrowRight size={15} aria-hidden="true" />
              </Button>
            </div>
          </div>
        ) : null}

        {phase === "quiz" && currentItem ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2.5 text-[13px]">
              <div className="flex items-center gap-2 text-[var(--muted-foreground)]">
                <Compass size={15} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
                <span className="font-medium text-[var(--foreground)]">
                  {currentItem.module_name ? (
                    <>
                      <InlineMathText text={currentItem.module_name} inlineDisplayMath />
                      {" · "}
                    </>
                  ) : null}
                  <InlineMathText text={currentItem.kc_name} inlineDisplayMath />
                </span>
              </div>
              <span className="tabular-nums text-[12.5px] text-[var(--muted-foreground)]">
                {t("pedagogy.stem.placement.progressLabel", {
                  current: questionIndex,
                  total: maxQuestions,
                })}
              </span>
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
                {optionEntries.map(([letter, text]) => {
                  const chosen = selectedChoice === letter;
                  return (
                    <button
                      key={letter}
                      type="button"
                      role="radio"
                      aria-checked={chosen}
                      disabled={busy}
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

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-3">
              <Button
                type="button"
                variant="ghost"
                disabled={busy}
                data-testid="stem-placement-skip-item-btn"
                onClick={() => void submitAnswerOrSkip(true)}
                className="min-h-[44px]"
              >
                <SkipForward size={15} aria-hidden="true" />
                <span>{t("pedagogy.stem.placement.skipItemBtn")}</span>
              </Button>

              <Button
                type="button"
                variant="primary"
                disabled={
                  busy ||
                  (currentItem.question_type === "choice"
                    ? !selectedChoice
                    : !shortAnswer.trim())
                }
                data-testid="stem-placement-submit-item-btn"
                onClick={() => void submitAnswerOrSkip(false)}
                className="min-h-[44px]"
              >
                {busy ? (
                  <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                ) : null}
                <span>{t("pedagogy.stem.placement.submitItemBtn")}</span>
              </Button>
            </div>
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
              <div className="space-y-2 border-t border-[var(--border)] pt-3">
                <h3 className="text-[13px] font-semibold text-[var(--foreground)]">
                  {t("pedagogy.stem.placement.m0Heading", {
                    count: summary.m0_prereqs.length,
                  })}
                </h3>
                <ul className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
                  {summary.m0_prereqs.map((prereq) => (
                    <li
                      key={prereq.atlas_kc_id}
                      className="flex items-center justify-between gap-2 py-2 text-[13px]"
                    >
                      <span className="flex items-center gap-2 text-[var(--foreground)]">
                        <CheckCircle2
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
              </div>
            ) : null}

            <div className="flex justify-end pt-1">
              <Button
                type="button"
                variant="primary"
                data-testid="stem-placement-done-btn"
                onClick={onClose}
                className="min-h-[44px]"
              >
                {t("pedagogy.stem.placement.doneBtn")}
              </Button>
            </div>
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
