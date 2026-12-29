"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpenText,
  Loader2,
  PencilLine,
  Sparkles,
  Square,
  Volume2,
  X,
} from "lucide-react";
import Link from "next/link";
import InlineMarkdown from "@/components/common/InlineMarkdown";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { practiceMarkdown } from "@/lib/practice-content";
import { practiceRoute } from "@/lib/learning-routes";
import { useTranslation } from "react-i18next";
import { fetchAuthStatus } from "@/lib/auth";
import { randomUuid } from "@/lib/random-uuid";
import { getOwnLearnerProfile } from "@/lib/profile-api";
import {
  primaryReadingActionRank,
  readingActionClass,
  resolveReadingAgeMode,
  type ReadingAgeMode,
} from "@/lib/reading-age-presentation";
import {
  listReadingExtensions,
  runReadingExtension,
  submitReadingQuizAnswers,
  type ReadingExtensionManifest,
  type ReadingExtensionResult,
  type ReadingQuizSummary,
} from "@/lib/reading-api";
import { useReadingActions } from "./reading-actions-context";
import { useReadAloudRequest } from "./use-read-aloud-request";
import { useReadAloudSpeech } from "./use-read-aloud-speech";
import Tooltip from "@/shared/ui/Tooltip";
import { OperationUsageDetails } from "@/components/common/OperationUsageDetails";
import { errorUsageReceipt, receiptSessionId, type OperationUsageReceipt } from "@/lib/operation-usage";
import { builtInActionLabel } from "./reading-extension-labels";

export { builtInActionLabel };

type VocabularyTerm = {
  term: string;
  meaning: string;
  usage: string;
};

type QuizQuestion = {
  id?: string;
  prompt: string;
  choices: string[];
  correct_choice_index?: number;
};

type TranslationResult = {
  translation: string;
  alternatives: string[];
  note: string;
};

const PRIMARY_ACTION_ICONS = [Volume2, BookOpenText, PencilLine] as const;

type ReadingExtensionBarProps = {
  materialId: string;
  locator: number;
  /**
   * The unit the selection was made in, when there is one.
   *
   * `locator` is the *viewport* locator and drifts as the reader scrolls. The
   * server verifies the quote against the text of the unit it is told about
   * and 400s when they disagree, so a selection has to travel with its own.
   */
  selectionLocator?: number;
  selection?: string;
  sessionId?: string | null;
  onError: (message: string) => void;
};

/**
 * The strip of action buttons above the page.
 *
 * Inside a reading workspace an adult reader does not get it: the same
 * actions live where they are needed — on the selection popover, in the
 * companion's tools menu and on the header's read-aloud button — and their
 * results land in the companion column. A strip of chips that were greyed
 * out until something was selected, with a result slot of its own between
 * the toolbar and the page, was a third place to look. Younger learners keep
 * it: three big coloured buttons are the whole point of their layout.
 */
export function ReadingExtensionBar(props: ReadingExtensionBarProps) {
  const shared = useReadingActions();
  if (shared && shared.ageMode === "default") return null;
  return <ExtensionToolbar key={JSON.stringify([props.materialId, props.sessionId || ""])} {...props} />;
}

function ExtensionToolbar({
  materialId,
  locator,
  selectionLocator,
  selection,
  sessionId,
  onError,
}: ReadingExtensionBarProps) {
  const { i18n, t } = useTranslation();
  const [extensions, setExtensions] = useState<ReadingExtensionManifest[]>([]);
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState<ReadingExtensionResult | null>(null);
  const [failure, setFailure] = useState<{ message: string; receipt?: OperationUsageReceipt } | null>(null);
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);
  const [resultLocator, setResultLocator] = useState(locator);
  const [ageMode, setAgeMode] = useState<ReadingAgeMode>("default");
  const { speak, speaking, stop } = useReadAloudSpeech();
  const { begin, complete, cancel, waiting } = useReadAloudRequest();
  const stopSpeaking = useCallback(() => {
    cancel();
    stop();
    setBusy((current) => current === "read_aloud:read" ? "" : current);
  }, [cancel, stop]);

  useEffect(() => {
    let active = true;
    void listReadingExtensions()
      .then((rows) => {
        if (active) setExtensions(rows);
      })
      .catch((error) => {
        if (active) onError(error instanceof Error ? error.message : String(error));
      });
    return () => {
      active = false;
    };
  }, [onError]);

  useEffect(() => {
    let active = true;
    void fetchAuthStatus().then(async (status) => {
      const learnerMode = status?.preset === "learner" || Boolean(status?.learning_policy);
      if (!learnerMode) {
        if (active) setAgeMode("default");
        return;
      }
      const profile = await getOwnLearnerProfile().catch(() => null);
      if (active) {
        setAgeMode(
          resolveReadingAgeMode({
            learnerMode,
            profileAge: profile?.age,
            policyAgeBand: status?.learning_policy?.age_band,
          }),
        );
      }
    });
    return () => {
      active = false;
    };
  }, []);

  // Speech, on the other hand, must stop the moment the reader navigates
  // away from the passage being read aloud — so this one keeps both keys.
  useEffect(() => stopSpeaking, [locator, materialId, stopSpeaking]);

  const actions = useMemo(
    () =>
      extensions
        .flatMap((extension) => extension.actions.map((action) => ({ extension, action })))
        .sort((left, right) => {
          const leftRank = primaryReadingActionRank(`${left.extension.id}:${left.action.id}`);
          const rightRank = primaryReadingActionRank(`${right.extension.id}:${right.action.id}`);
          return (leftRank < 0 ? 3 : leftRank) - (rightRank < 0 ? 3 : rightRank);
        }),
    [extensions],
  );

  async function run(
    extension: ReadingExtensionManifest,
    action: ReadingExtensionManifest["actions"][number],
  ) {
    const key = `${extension.id}:${action.id}`;
    const requestedLocator = selection?.trim() ? (selectionLocator ?? locator) : locator;
    const signal = key === "read_aloud:read" ? begin() : undefined;
    const current = () =>
      active.current && !signal?.aborted;
    setBusy(key);
    setFailure(null);
    try {
      const next = await runReadingExtension(materialId, extension.id, action.id, {
        locator: requestedLocator,
        selection: selection || "",
        locale: i18n.language,
        session_id: sessionId || "",
      }, ...(signal ? [signal] : []));
      if (!current()) return;
      setResult(next);
      setResultLocator(requestedLocator);
      if (next.type === "browser_speech") {
        const text = String(next.payload.text || "");
        const played = await speak({
          materialId,
          locator: requestedLocator,
          locale: String(next.payload.locale || i18n.language),
          fallbackText: text,
          ttsConfigured: next.payload.tts_configured !== false,
          onPlaybackError: () => {
            if (current()) onError(t("reading.readAloudFailed"));
          },
        });
        if (!played && current()) {
          onError(t("No speech voice is available in this browser."));
        }
      }
    } catch (error) {
      if (!current()) return;
      const message = error instanceof Error ? error.message : String(error);
      setFailure({ message, receipt: errorUsageReceipt(error) });
      // This request owns its inline error. Do not also leave a global reader
      // notice behind, or clear unrelated notices when this action retries.
    } finally {
      if (signal) complete(signal);
      if (current()) setBusy((pending) => pending === key ? "" : pending);
    }
  }

  if (actions.length === 0) return null;
  return (
    <>
      <div
        data-reading-presentation={ageMode}
        className="dt-reading-extensions flex shrink-0 gap-1.5 overflow-x-auto border-b border-[var(--border)] bg-[color-mix(in_srgb,var(--muted)_25%,transparent)] px-2.5 py-2"
      >
        {actions.map(({ extension, action }) => {
          const key = `${extension.id}:${action.id}`;
          const needsSelection = action.requires.includes("selection") && !selection?.trim();
          // `busy === key`, not `Boolean(busy)`: an action can take the full
          // server timeout, and disabling all six meanwhile is
          // indistinguishable from the toolbar being broken.
          const canStop = key === "read_aloud:read" && (waiting || speaking);
          const disabled = !canStop && (busy === key || needsSelection);
          const builtInLabel = builtInActionLabel(extension.id, action.id);
          const primaryRank = primaryReadingActionRank(key);
          const shortLabel =
            ageMode === "early"
              ? primaryRank === 0
                ? "Listen"
                : primaryRank === 1
                  ? "Look up word"
                  : primaryRank === 2
                    ? "Quiz"
                    : null
              : null;
          const Icon =
            (ageMode !== "default" ? PRIMARY_ACTION_ICONS[primaryRank] : null) ?? Sparkles;
          const iconSize = primaryRank >= 0 && ageMode === "early" ? 18 : 14;
          const button = (
            <button
              key={key}
              type="button"
              disabled={disabled}
              aria-busy={busy === key || undefined}
              aria-label={
                canStop ? t("Stop reading aloud") : shortLabel && builtInLabel
                  ? `${t(shortLabel)} — ${t(builtInLabel)}`
                  : undefined
              }
              onClick={() => canStop ? stopSpeaking() : void run(extension, action)}
              className={readingActionClass(ageMode, key)}
            >
              {canStop ? (
                <Square size={iconSize} fill="currentColor" />
              ) : busy === key ? (
                <Loader2 size={iconSize} className="animate-spin" />
              ) : (
                <Icon size={iconSize} aria-hidden="true" />
              )}
              <span
                className={
                  primaryRank >= 0 && ageMode !== "default"
                    ? "min-w-0 text-center max-sm:break-words sm:whitespace-nowrap"
                    : "truncate text-center"
                }
              >
                {canStop ? t("readingSpeed.chrome.stopAloudShort") : shortLabel ? t(shortLabel) : builtInLabel ? t(builtInLabel) : action.label}
              </span>
            </button>
          );
          if (!needsSelection) return button;
          return (
            <span
              key={key}
              className={
                ageMode === "default"
                  ? "inline-flex min-w-[88px] flex-1 [&>span]:w-full [&>span>button]:w-full"
                  : "inline-flex w-max flex-none max-sm:min-w-0 max-sm:w-0 max-sm:flex-1 [&>span]:w-full [&>span>button]:w-full"
              }
            >
              <Tooltip label={t("Select text in the document first.")}>
                {button}
              </Tooltip>
            </span>
          );
        })}
      </div>
      {speaking ? (
        <div
          role="status"
          className="mx-3 mb-2 flex shrink-0 items-center gap-2 rounded-xl bg-[var(--card)] px-3 py-2 text-xs text-[var(--muted-foreground)] shadow-[var(--dt-shadow-xs,0_0_0_1px_rgba(0,0,0,.06))]"
        >
          <Volume2 size={14} />
          <span>{t("Reading aloud")}</span>
          <span className="ml-auto">
            <Tooltip label={t("Stop reading aloud")}>
              <button
                type="button"
                aria-label={t("Stop reading aloud")}
                onClick={stopSpeaking}
                className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[var(--foreground)] transition hover:bg-[var(--muted)]"
              >
                <Square size={12} fill="currentColor" />
              </button>
            </Tooltip>
          </span>
        </div>
      ) : null}
      {failure ? (
        <section className="border-b border-[var(--border)] px-3 py-2 text-xs">
          <p role="alert" className="text-[var(--destructive)]">{failure.message}</p>
          <OperationUsageDetails receipt={failure.receipt} />
        </section>
      ) : null}
      {result && result.type !== "browser_speech" ? (
        <ExtensionResult
          result={result}
          materialId={materialId}
          locator={resultLocator}
          sessionId={receiptSessionId(result.usage_receipt, sessionId)}
          closeLabel={t("Close")}
          onClose={() => setResult(null)}
          onError={onError}
        />
      ) : null}
    </>
  );
}

export function ExtensionResult({
  result,
  materialId,
  locator,
  sessionId,
  closeLabel,
  onClose,
  onError,
  variant = "strip",
}: {
  result: ReadingExtensionResult;
  materialId: string;
  locator: number;
  sessionId?: string | null;
  closeLabel: string;
  onClose: () => void;
  onError: (message: string) => void;
  /**
   * `strip` is the band under the toolbar, with its own title and close
   * button. `card` is the body of a companion card, whose header already
   * carries both.
   */
  variant?: "strip" | "card";
}) {
  const { t } = useTranslation();
  const questions = Array.isArray(result.payload.questions)
    ? (result.payload.questions as QuizQuestion[])
    : [];
  const items = Array.isArray(result.payload.items) ? result.payload.items.map(String) : [];
  const steps = Array.isArray(result.payload.steps) ? result.payload.steps.map(String) : [];
  const terms: VocabularyTerm[] = Array.isArray(result.payload.terms)
    ? result.payload.terms
        .map((row) => {
          if (typeof row !== "object" || row === null) return null;
          const term = row as Partial<VocabularyTerm>;
          return {
            term: String(term.term || ""),
            meaning: String(term.meaning || ""),
            usage: String(term.usage || ""),
          };
        })
        .filter((row): row is VocabularyTerm => row !== null)
    : [];
  const translation: TranslationResult = {
    translation: String(result.payload.translation || ""),
    alternatives: Array.isArray(result.payload.alternatives)
      ? result.payload.alternatives.map(String)
      : [],
    note: String(result.payload.note || ""),
  };
  const body = String(result.payload.body || result.payload.overview || "");
  const card = variant === "card";
  return (
    <section
      className={
        card
          ? "text-[12.5px] leading-relaxed text-[var(--foreground)] [&>*:first-child]:mt-0"
          : "relative mx-3 mb-2 shrink-0 rounded-xl bg-[var(--card)] px-3 py-3 text-xs text-[var(--foreground)] shadow-[var(--dt-shadow-xs,0_0_0_1px_rgba(0,0,0,.06))]"
      }
    >
      {card ? null : (
        <>
          <button
            type="button"
            onClick={onClose}
            aria-label={closeLabel}
            className="absolute right-2 top-2 text-[var(--muted-foreground)]"
          >
            <X size={14} />
          </button>
          <h3 className="pr-6 font-semibold">
            <InlineMathText text={result.title} inlineDisplayMath />
          </h3>
        </>
      )}
      {result.message ? (
        <p className="mt-1 text-[var(--muted-foreground)]">
          <InlineMathText text={result.message} inlineDisplayMath />
        </p>
      ) : null}
      {body ? (
        <div className="mt-2 whitespace-pre-wrap">
          <InlineMathText text={body} />
        </div>
      ) : null}
      {translation.translation ? (
        <div className="mt-2 whitespace-pre-wrap font-medium">
          <InlineMathText text={translation.translation} />
        </div>
      ) : null}
      {translation.note ? (
        <p className="mt-1 text-[var(--muted-foreground)]">
          <InlineMathText text={translation.note} inlineDisplayMath />
        </p>
      ) : null}
      {translation.alternatives.length ? (
        <ul className="mt-2 list-disc space-y-1 pl-5 text-[var(--muted-foreground)]">
          {translation.alternatives.map((alternative, index) => (
            <li key={`${index}-${alternative}`}>
              <InlineMathText text={alternative} inlineDisplayMath />
            </li>
          ))}
        </ul>
      ) : null}
      {items.length ? (
        <ul className="mt-2 list-disc space-y-1 pl-5">
          {items.map((item, index) => (
            <li key={`${index}-${item}`}>
              <InlineMathText text={item} inlineDisplayMath />
            </li>
          ))}
        </ul>
      ) : null}
      {steps.length ? (
        <ol className="mt-2 list-decimal space-y-1 pl-5">
          {steps.map((step, index) => (
            <li key={`${index}-${step}`}>
              <InlineMathText text={step} inlineDisplayMath />
            </li>
          ))}
        </ol>
      ) : null}
      {terms.length ? (
        <dl className="mt-2 space-y-2">
          {terms.map((term, index) => (
            <div
              key={`${index}-${term.term}`}
              className="pt-2.5 first:pt-0"
            >
              <dt className="font-medium">
                <InlineMathText text={term.term} inlineDisplayMath />
              </dt>
              <dd className="mt-1 text-[var(--muted-foreground)]">
                <InlineMathText text={term.meaning} inlineDisplayMath />
              </dd>
              <dd className="mt-1 text-[var(--muted-foreground)]">
                <InlineMathText text={term.usage} inlineDisplayMath />
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
      {questions.length ? (
        <QuizQuestions
          key={[materialId, locator, sessionId, ...questions.map(q => q.id || q.prompt)].join("|")}
          questions={questions}
          materialId={materialId}
          locator={locator}
          sessionId={sessionId}
          usageReceipt={result.usage_receipt}
          onError={onError}
        />
      ) : <OperationUsageDetails receipt={result.usage_receipt} label={t("Model request details")} />}
    </section>
  );
}

function QuizQuestions({
  questions,
  materialId,
  locator,
  sessionId,
  usageReceipt,
  onError,
}: {
  questions: QuizQuestion[];
  materialId: string;
  locator: number;
  sessionId?: string | null;
  usageReceipt?: OperationUsageReceipt;
  onError: (message: string) => void;
}) {
  const { t } = useTranslation();
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [practiceEntries, setPracticeEntries] = useState<Record<string, number>>({});
  const busyAnswers = useRef(new Set<string>());
  const [verdicts, setVerdicts] = useState<Record<string, boolean>>({});
  const [quizSummary, setQuizSummary] = useState<ReadingQuizSummary | null>(null);
  const [saving, setSaving] = useState<Record<string, boolean>>({});
  const [gradingMethods, setGradingMethods] = useState<Record<string, string>>({});
  const [generationReceipts, setGenerationReceipts] = useState<OperationUsageReceipt[]>([]);
  const receiptRows = usageReceipt
    ? [usageReceipt, ...generationReceipts.filter(receipt => receipt.operation_id !== usageReceipt.operation_id)]
    : generationReceipts;
  const pendingSubmissions = useRef<Record<string, { selected: number; id: string }>>({});

  async function persistAnswer(question: QuizQuestion, index: number, choiceIndex: number) {
    const questionId = question.id || `q_${index + 1}`;
    const key = question.id || String(index);
    if (busyAnswers.current.has(key)) return;
    busyAnswers.current.add(key);
    const pending = pendingSubmissions.current[key];
    const submissionId = pending?.selected === choiceIndex ? pending.id : randomUuid();
    pendingSubmissions.current[key] = { selected: choiceIndex, id: submissionId };
    setSaving((current) => ({ ...current, [key]: true }));
    try {
      const results = await submitReadingQuizAnswers(materialId, {
        locator,
        session_id: sessionId || "",
        submission_id: submissionId,
        answers: [{ question_id: questionId, selected_index: choiceIndex }],
      });
      const verdict = results.answers.find((item) => item.question_id === questionId);
      if (!verdict) throw new Error(t("Failed to save answer. Please try again."));
      setAnswers((current) => ({ ...current, [key]: choiceIndex }));
      setVerdicts((current) => ({ ...current, [key]: verdict.is_correct }));
      setQuizSummary(results.quiz_summary ?? null);
      if (Number.isSafeInteger(verdict.entry_id) && Number(verdict.entry_id) > 0) {
        setPracticeEntries(current => ({ ...current, [key]: Number(verdict.entry_id) }));
      }
      setGradingMethods(current => ({ ...current, [key]: results.grading_method || "" }));
      setGenerationReceipts(current => {
        const byOperation = new Map(current.map(receipt => [receipt.operation_id, receipt]));
        for (const receipt of results.generation_usage_receipts ?? []) byOperation.set(receipt.operation_id, receipt);
        return [...byOperation.values()];
      });
      delete pendingSubmissions.current[key];
    } catch (error) {
      onError(error instanceof Error ? error.message : String(error));
    } finally {
      busyAnswers.current.delete(key);
      setSaving((current) => ({ ...current, [key]: false }));
    }
  }

  return (
    <>
      {receiptRows.length ? receiptRows.map(receipt => (
        <OperationUsageDetails key={receipt.operation_id} receipt={receipt} label={t("Generation request details")} />
      )) : <OperationUsageDetails label={t("Generation request details")} />}
      {questions.map((question, index) => {
        const key = question.id || String(index);
        const selected = answers[key];
        const correctChoiceIndex = Number.isInteger(question.correct_choice_index)
          ? Number(question.correct_choice_index)
          : -1;
        const canGrade = correctChoiceIndex >= 0 && correctChoiceIndex < question.choices.length;
        if (!canGrade) {
          return (
            <div key={key} className="mt-3">
              <InlineMarkdown content={practiceMarkdown(question.prompt)} />
              <ol className="mt-1 list-inside list-[upper-alpha] space-y-0.5 text-[var(--muted-foreground)]">
                {question.choices.map((choice) => (
                  <li key={choice}><InlineMarkdown content={practiceMarkdown(choice)} /></li>
                ))}
              </ol>
            </div>
          );
        }
        return (
          <fieldset key={key} className="mt-3">
            <legend className="max-w-full font-medium"><InlineMarkdown content={practiceMarkdown(question.prompt)} /></legend>
            <div className="mt-1 grid gap-1">
              {question.choices.map((choice, choiceIndex) => (
                <button
                  key={choice}
                  type="button"
                  aria-pressed={selected === choiceIndex}
                  disabled={Boolean(saving[key])}
                  onClick={() => {
                    void persistAnswer(question, index, choiceIndex);
                  }}
                  className="rounded-md bg-muted/50 px-2 py-1.5 text-left text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] aria-pressed:bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] aria-pressed:text-[var(--foreground)]"
                >
                  <InlineMarkdown content={`${String.fromCharCode(65 + choiceIndex)}. ${practiceMarkdown(choice)}`} className="min-w-0 [overflow-wrap:anywhere]" />
                </button>
              ))}
            </div>
            {selected !== undefined ? (
              <>
              <p
                role="status"
                className={`mt-1 font-medium ${
                  verdicts[key]
                    ? "text-success"
                    : "text-warning"
                }`}
              >
                {verdicts[key] ? t("Correct") : t("Incorrect")}
              </p>
              <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                {gradingMethods[key] === "stored_answer_key"
                  ? t("Checked against the saved answer; no model was called for grading.")
                  : t("Grading method was not recorded.")}
              </p>
              {practiceEntries[key] ? (
                <Link href={practiceRoute(new URLSearchParams({ question: String(practiceEntries[key]) }))} className="mt-2 inline-flex rounded-md border border-border px-3 py-1.5 text-xs font-medium hover:bg-muted">
                  {t('Practice this question step by step')}
                </Link>
              ) : null}
              </>
            ) : null}
          </fieldset>
        );
      })}
      {quizSummary ? (
        <p
          role="status"
          data-testid="reading-quiz-summary"
          className="mt-3 text-xs font-medium text-[var(--foreground)]"
        >
          {quizSummary.needs_review
            ? t("Completed {{attempted}} question(s), {{correct}} correct — review page {{locator}}.", {
                attempted: quizSummary.attempted,
                correct: quizSummary.correct,
                locator: quizSummary.locator,
              })
            : t("Completed {{attempted}} question(s), {{correct}} correct.", {
                attempted: quizSummary.attempted,
                correct: quizSummary.correct,
              })}
        </p>
      ) : null}
    </>
  );
}
