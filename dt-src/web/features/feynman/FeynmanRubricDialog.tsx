"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Award,
  CheckCircle2,
  Compass,
  HelpCircle,
  Loader2,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
  WifiOff,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { ApiError } from "@/shared/api/errors";
import { browserStorage } from "@/shared/storage";
import { isImeComposing } from "@/lib/ime";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import type { OpenFeynmanRubricDetail } from "./events";
import {
  evaluateFeynmanRubric,
  normalizeContentWorkspaceId,
  type FeynmanRubricResponse,
} from "./feynman-client";
import { FeynmanVoiceInput } from "./FeynmanVoiceInput";

const DRAFT_STORAGE_PREFIX = "lucern:feynman-draft:v1:";
const inMemoryDrafts = new Map<string, string>();

function makeDraftKey(request: OpenFeynmanRubricDetail | null): string {
  if (!request) return "default";
  const wsRaw = (request.workspaceId ?? activeWorkspaceId()) || "";
  const ws = wsRaw ? `${wsRaw}:` : "";
  const pathPrefix = request.pathId ? `path-${request.pathId}:` : "";
  const targetParts: string[] = [];
  if (request.entryId) targetParts.push(`entry-${request.entryId}`);
  if (request.kcId) targetParts.push(`kc-${request.kcId}`);
  const target =
    targetParts.length > 0
      ? targetParts.join(":")
      : `${request.materialId ? `${request.materialId}:` : ""}${request.conceptTitle.slice(0, 64)}`;
  return `${ws}${request.entrySource ?? "manual"}:${pathPrefix}${target}`;
}

function loadDraft(key: string, fallback = ""): string {
  const mem = inMemoryDrafts.get(key);
  if (typeof mem === "string") return mem;
  const saved = browserStorage.readRaw("session", DRAFT_STORAGE_PREFIX + key);
  if (typeof saved === "string") {
    inMemoryDrafts.set(key, saved);
    return saved;
  }
  return fallback;
}

function saveDraft(key: string, value: string): void {
  inMemoryDrafts.set(key, value);
  if (value) {
    browserStorage.writeRaw("session", DRAFT_STORAGE_PREFIX + key, value);
  } else {
    browserStorage.removeRaw("session", DRAFT_STORAGE_PREFIX + key);
  }
}

export function clearFeynmanDraftStore(): void {
  inMemoryDrafts.clear();
}

export interface FeynmanRubricDialogProps {
  open: boolean;
  request: OpenFeynmanRubricDetail | null;
  onClose: () => void;
}

function ScoreRing({
  score,
  tier,
}: {
  score: number;
  tier: "retry" | "patch" | "promoted";
}) {
  const radius = 34;
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.max(0, Math.min(100, score));
  const offset = circumference - (clamped / 100) * circumference;

  const strokeColor =
    tier === "promoted"
      ? "var(--success)"
      : tier === "patch"
        ? "var(--warning)"
        : "var(--destructive)";

  return (
    <div
      data-testid="feynman-score-ring"
      data-tier={tier}
      className="relative flex h-24 w-24 shrink-0 items-center justify-center"
    >
      <svg
        viewBox="0 0 84 84"
        aria-hidden="true"
        className="h-24 w-24 -rotate-90"
      >
        <circle
          cx="42"
          cy="42"
          r={radius}
          fill="none"
          stroke="var(--border)"
          strokeWidth="7"
        />
        <circle
          data-testid="feynman-score-ring-arc"
          cx="42"
          cy="42"
          r={radius}
          fill="none"
          stroke={strokeColor}
          strokeWidth="7"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          className="transition-[stroke-dashoffset] duration-300 motion-reduce:transition-none"
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span
          data-testid="feynman-score-value"
          className="text-2xl font-semibold leading-none tabular-nums text-[var(--foreground)]"
        >
          {clamped}
        </span>
        <span className="mt-1 text-xs tabular-nums text-[var(--muted-foreground)]">
          / 100
        </span>
      </div>
    </div>
  );
}

export function FeynmanRubricDialog({
  open,
  request,
  onClose,
}: FeynmanRubricDialogProps) {
  const { t, i18n } = useTranslation();
  const draftKey = useMemo(() => makeDraftKey(request), [request]);

  const [draft, setDraft] = useState<string>(() =>
    loadDraft(draftKey, request?.initialDraft ?? ""),
  );
  const [previousExplanation, setPreviousExplanation] = useState("");
  const [previousMissingPoints, setPreviousMissingPoints] = useState<string[]>(
    [],
  );
  const [attemptNumber, setAttemptNumber] = useState(1);
  const [isPatchRetry, setIsPatchRetry] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<FeynmanRubricResponse | null>(null);
  const [errorBanner, setErrorBanner] = useState<{
    kind: "rate_limit" | "timeout" | "generic";
    message: string;
  } | null>(null);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const isComposingRef = useRef(false);
  const lastSubmittedDraftRef = useRef("");

  // Sync draft & abort any stale in-flight evaluation when switching concepts or closing
  useEffect(() => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    setSubmitting(false);
    if (!open || !request) return;
    setDraft(loadDraft(draftKey, request.initialDraft ?? ""));
    setPreviousExplanation("");
    setPreviousMissingPoints([]);
    setAttemptNumber(1);
    setIsPatchRetry(false);
    setResult(null);
    setErrorBanner(null);
    lastSubmittedDraftRef.current = "";
  }, [open, draftKey, request]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      abortRef.current = null;
    };
  }, []);

  const updateDraft = useCallback(
    (next: string) => {
      setDraft(next);
      saveDraft(draftKey, next);
    },
    [draftKey],
  );

  const handleAppendTranscript = useCallback(
    (spoken: string) => {
      const piece = spoken.trim();
      if (!piece) return;
      setDraft((prev) => {
        const merged = prev.trim() ? `${prev.trim()} ${piece}` : piece;
        saveDraft(draftKey, merged);
        return merged;
      });
    },
    [draftKey],
  );

  const handleEvaluate = useCallback(async () => {
    if (!request || submitting) return;
    const trimmed = draft.trim();
    if (!trimmed) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setSubmitting(true);
    setErrorBanner(null);

    try {
      const uiLocale: "zh" | "en" | "auto" = i18n.language
        ?.toLowerCase()
        .startsWith("en")
        ? "auto"
        : "zh";
      const ws =
        normalizeContentWorkspaceId(request.workspaceId) ??
        normalizeContentWorkspaceId(activeWorkspaceId());
      const response = await evaluateFeynmanRubric(
        {
          concept_title: request.conceptTitle,
          explanation: trimmed,
          concept_summary: request.conceptSummary ?? "",
          key_points: request.keyPoints ?? [],
          source_context: request.sourceContext ?? "",
          previous_explanation: previousExplanation,
          previous_missing_points: previousMissingPoints,
          attempt_number: Math.min(20, Math.max(1, attemptNumber)),
          familiar_domain: request.familiarDomain ?? "",
          locale: uiLocale,
          entry_source: request.entrySource ?? "manual",
          path_id: request.pathId ?? null,
          kc_id: request.kcId ?? null,
          entry_id: request.entryId ?? null,
          material_id: request.materialId ?? null,
          workspace_id: ws ?? null,
          session_id: request.sessionId ?? null,
        },
        ws,
        controller.signal,
      );

      if (abortRef.current !== controller) return;
      lastSubmittedDraftRef.current = trimmed;
      setResult(response);
      setIsPatchRetry(false);
      if (response.promoted) {
        request.onPromoted?.(response);
      }
    } catch (err) {
      if (abortRef.current !== controller) return;
      // Canvas-protection iron rule: NEVER wipe or overwrite `draft` on 429/timeout/error!
      if (
        (err instanceof DOMException &&
          (err.name === "AbortError" || err.name === "TimeoutError")) ||
        (err instanceof ApiError &&
          (err.code === "request_timeout" || err.status === 408))
      ) {
        setErrorBanner({
          kind: "timeout",
          message: t("feynmanRubric.errorTimeoutDraftPreserved"),
        });
      } else if (err instanceof ApiError && err.status === 429) {
        setErrorBanner({
          kind: "rate_limit",
          message: t("feynmanRubric.errorRateLimitDraftPreserved"),
        });
      } else if (
        err instanceof Error &&
        /timeout|timed?\s*out|aborted/i.test(err.message)
      ) {
        setErrorBanner({
          kind: "timeout",
          message: t("feynmanRubric.errorTimeoutDraftPreserved"),
        });
      } else {
        setErrorBanner({
          kind: "generic",
          message: t("feynmanRubric.errorGenericDraftPreserved"),
        });
      }
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setSubmitting(false);
      }
    }
  }, [
    attemptNumber,
    draft,
    i18n.language,
    previousExplanation,
    previousMissingPoints,
    request,
    submitting,
    t,
  ]);

  const handleStartPatchRetry = useCallback(() => {
    if (!result) return;
    if (!isPatchRetry) {
      const submitted = (lastSubmittedDraftRef.current || draft).trim();
      if (result.scoring_mode === "llm_rubric") {
        // Avoid exponential duplication when the learner edits the preserved draft in place
        const prev = previousExplanation.trim();
        const nextPrev =
          !prev || submitted.includes(prev)
            ? submitted
            : `${prev}\n${submitted}`.slice(-4000);
        setPreviousExplanation(nextPrev);
        setPreviousMissingPoints(result.missing_or_wrong_points);
      } else {
        // Offline heuristic notices are structural diagnostics, not LLM rubric gaps
        setPreviousMissingPoints([]);
      }
      setAttemptNumber((n) => Math.min(20, n + 1));
      setIsPatchRetry(true);
    }
    setErrorBanner(null);
    window.requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (el) {
        el.focus();
        el.setSelectionRange(el.value.length, el.value.length);
      }
    });
  }, [draft, isPatchRetry, previousExplanation, result]);

  if (!open || !request) return null;

  const isOfflineResult = result?.scoring_mode === "offline_heuristic";
  const isTransientDegraded = Boolean(
    isOfflineResult &&
      result &&
      (result.degraded_reason === "rate_limited" ||
        result.degraded_reason === "llm_timeout" ||
        result.degraded_reason === "llm_error" ||
        result.degraded_reason === "llm_parse_error"),
  );
  const isPromoted = Boolean(
    result &&
      result.promoted &&
      result.scoring_mode === "llm_rubric" &&
      result.score >= 80,
  );
  const isPassedUnpersisted = Boolean(
    result &&
      !result.promoted &&
      result.scoring_mode === "llm_rubric" &&
      result.score >= 80,
  );

  const ringTier: "retry" | "patch" | "promoted" = result
    ? isPromoted
      ? "promoted"
      : isPassedUnpersisted || result.tier === "patch"
        ? "patch"
        : "retry"
    : "retry";

  const tierLabel = result
    ? isPromoted
      ? t("feynmanRubric.tierPromoted")
      : isPassedUnpersisted
        ? t("feynmanRubric.tierPassedNotPersisted")
        : result.tier === "patch"
          ? t("feynmanRubric.tierPatch")
          : t("feynmanRubric.tierRetry")
    : "";

  const tierBadgeClass = result
    ? isPromoted
      ? "border-[var(--success)] bg-[var(--success-surface)] text-[var(--success-foreground)]"
      : isPassedUnpersisted || result.tier === "patch"
        ? "border-[var(--warning)] bg-[var(--warning-surface)] text-[var(--warning-foreground)]"
        : "border-[var(--destructive)] bg-[var(--background)] text-[var(--danger-text)]"
    : "";

  const promotionStatusText = !result
    ? ""
    : isPromoted
      ? t("feynmanRubric.promotionGrantedDesc")
      : isPassedUnpersisted
        ? t("feynmanRubric.promotionWritePendingDesc")
        : isOfflineResult
          ? result.degraded_reason === "rate_limited"
            ? t("feynmanRubric.degradedRateLimitDesc")
            : result.degraded_reason === "llm_timeout"
              ? t("feynmanRubric.degradedTimeoutDesc")
              : isTransientDegraded
                ? t("feynmanRubric.degradedTransientErrorDesc")
                : t("feynmanRubric.promotionBlockedOfflineDesc")
          : t("feynmanRubric.promotionBlockedScoreDesc");

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t("feynmanRubric.dialogTitle")}
      description={t("feynmanRubric.dialogSubtitle")}
      closeLabel={t("Close")}
      size="lg"
      busy={submitting}
      closeOnBackdrop={!submitting}
    >
      <div data-testid="feynman-rubric-dialog" className="space-y-4">
        {/* Target Concept Banner */}
        <section className="rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0 flex-1">
              <p className="text-xs font-medium text-[var(--muted-foreground)]">
                {t("feynmanRubric.conceptLabel")}
              </p>
              <p
                data-testid="feynman-concept-title"
                className="mt-0.5 text-sm font-semibold text-[var(--foreground)]"
              >
                <InlineMathText text={request.conceptTitle} inlineDisplayMath />
              </p>
            </div>
            {attemptNumber > 1 && (
              <span
                data-testid="feynman-attempt-badge"
                className="inline-flex items-center rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 text-xs font-medium tabular-nums text-[var(--foreground)]"
              >
                {t("feynmanRubric.attemptBadge", { count: attemptNumber })}
              </span>
            )}
          </div>
        </section>

        {/* Patch-Retry Missing Points Guidance */}
        {isPatchRetry && previousMissingPoints.length > 0 && (
          <section
            data-testid="feynman-patch-guidance"
            className="rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-3.5 py-2.5 text-xs text-[var(--warning-foreground)]"
          >
            <p className="font-semibold">
              {t("feynmanRubric.patchGuidanceTitle")}
            </p>
            <ul className="mt-1.5 list-disc space-y-1 pl-4">
              {previousMissingPoints.map((pt, idx) => (
                <li key={idx}>
                  <InlineMathText text={pt} inlineDisplayMath />
                </li>
              ))}
            </ul>
          </section>
        )}

        {/* Voice + Text Composer (Draft is ALWAYS preserved) */}
        <section className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label
              htmlFor="feynman-explanation-input"
              className="text-xs font-medium text-[var(--foreground)]"
            >
              {t("feynmanRubric.inputLabel")}
            </label>
            <FeynmanVoiceInput
              key={draftKey}
              onAppendTranscript={handleAppendTranscript}
              disabled={submitting}
            />
          </div>

          <textarea
            id="feynman-explanation-input"
            ref={textareaRef}
            data-testid="feynman-explanation-textarea"
            data-autofocus="true"
            rows={4}
            value={draft}
            disabled={submitting}
            onChange={(e) => updateDraft(e.target.value)}
            onCompositionStart={() => {
              isComposingRef.current = true;
            }}
            onCompositionEnd={() => {
              window.setTimeout(() => {
                isComposingRef.current = false;
              }, 0);
            }}
            onKeyDown={(e) => {
              if (
                (e.ctrlKey || e.metaKey) &&
                e.key === "Enter" &&
                !isComposingRef.current &&
                !isImeComposing(e)
              ) {
                e.preventDefault();
                void handleEvaluate();
              }
            }}
            placeholder={t("feynmanRubric.inputPlaceholder")}
            className="block w-full resize-y rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 text-sm leading-relaxed text-[var(--foreground)] outline-none transition-colors focus:border-[var(--primary)] disabled:opacity-60"
          />

          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs tabular-nums text-[var(--muted-foreground)]">
              {t("feynmanRubric.charCountHint", { count: draft.trim().length })}
            </span>
            <button
              type="button"
              data-testid="feynman-submit-btn"
              disabled={submitting || !draft.trim()}
              onClick={() => void handleEvaluate()}
              className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? (
                <>
                  <Loader2
                    size={14}
                    aria-hidden="true"
                    className="animate-spin motion-reduce:animate-none"
                  />
                  <span>{t("feynmanRubric.scoringBusy")}</span>
                </>
              ) : (
                <>
                  <Send size={13} aria-hidden="true" />
                  <span>
                    {isPatchRetry
                      ? t("feynmanRubric.resubmitPatchedBtn")
                      : t("feynmanRubric.submitBtn")}
                  </span>
                </>
              )}
            </button>
          </div>
        </section>

        {/* Canvas-Protecting Error Banner (429 / Timeout / Network) */}
        {errorBanner && (
          <div
            role="alert"
            data-testid="feynman-error-banner"
            className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-3.5 py-2.5 text-xs text-[var(--warning-foreground)]"
          >
            <div className="flex min-w-0 flex-1 items-start gap-2">
              <AlertTriangle size={14} aria-hidden="true" className="mt-0.5 shrink-0" />
              <span>{errorBanner.message}</span>
            </div>
            <button
              type="button"
              data-testid="feynman-error-retry-btn"
              disabled={submitting || !draft.trim()}
              onClick={() => void handleEvaluate()}
              className="inline-flex h-7 shrink-0 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
            >
              <RefreshCw size={12} aria-hidden="true" />
              <span>{t("feynmanRubric.retryNowBtn")}</span>
            </button>
          </div>
        )}

        {/* 100-Point Structured Rubric Verdict */}
        {result && (
          <div data-testid="feynman-result-section" className="space-y-3.5 pt-1">
            {/* Score Gauge + Tier Badge + Scoring Mode + Promotion Status */}
            <section
              data-testid="feynman-score-panel"
              className="flex flex-wrap items-center gap-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
            >
              <ScoreRing score={result.score} tier={ringTier} />

              <div className="min-w-0 flex-1 space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    data-testid="feynman-tier-badge"
                    className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${tierBadgeClass}`}
                  >
                    {isPromoted ? (
                      <Award size={12} aria-hidden="true" />
                    ) : isPassedUnpersisted || result.tier === "patch" ? (
                      <Compass size={12} aria-hidden="true" />
                    ) : (
                      <RotateCcw size={12} aria-hidden="true" />
                    )}
                    <span>{tierLabel}</span>
                  </span>

                  <span
                    data-testid="feynman-scoring-mode-badge"
                    data-scoring-mode={result.scoring_mode}
                    className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                      isOfflineResult
                        ? "border-[var(--warning)] bg-[var(--warning-surface)] text-[var(--warning-foreground)]"
                        : "border-[var(--border)] bg-[var(--secondary)] text-[var(--foreground-secondary)]"
                    }`}
                  >
                    {isOfflineResult ? (
                      <WifiOff size={12} aria-hidden="true" />
                    ) : (
                      <Sparkles size={12} aria-hidden="true" />
                    )}
                    <span>
                      {isOfflineResult
                        ? t("feynmanRubric.modeOfflineHeuristic")
                        : t("feynmanRubric.modeLlmRubric")}
                    </span>
                  </span>
                </div>

                <p
                  data-testid="feynman-promotion-status"
                  className="text-xs leading-relaxed text-[var(--foreground-secondary)]"
                >
                  {promotionStatusText}
                </p>
              </div>
            </section>

            {/* Two-Column Covered vs Missing/Wrong Cards */}
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <section
                data-testid="feynman-covered-card"
                className="rounded-xl border border-[var(--success)] bg-[var(--success-surface)] p-3.5"
              >
                <h3 className="flex items-center gap-1.5 text-xs font-semibold text-[var(--success-foreground)]">
                  <CheckCircle2 size={14} aria-hidden="true" />
                  <span>{t("feynmanRubric.coveredHeading")}</span>
                </h3>
                {result.covered_points.length > 0 ? (
                  <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-[var(--foreground)]">
                    {result.covered_points.map((point, idx) => (
                      <li key={idx}>
                        <InlineMathText text={point} inlineDisplayMath />
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-2 text-xs text-[var(--muted-foreground)]">
                    {t("feynmanRubric.coveredEmpty")}
                  </p>
                )}
              </section>

              <section
                data-testid="feynman-missing-card"
                className="rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] p-3.5"
              >
                <h3 className="flex items-center gap-1.5 text-xs font-semibold text-[var(--warning-foreground)]">
                  <AlertTriangle size={14} aria-hidden="true" />
                  <span>{t("feynmanRubric.missingHeading")}</span>
                </h3>
                {result.missing_or_wrong_points.length > 0 ? (
                  <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-[var(--foreground)]">
                    {result.missing_or_wrong_points.map((point, idx) => (
                      <li key={idx}>
                        <InlineMathText text={point} inlineDisplayMath />
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-2 text-xs text-[var(--foreground-secondary)]">
                    {t("feynmanRubric.missingEmpty")}
                  </p>
                )}
              </section>
            </div>

            {/* Familiar-Domain Analogy Evaluation + Anti-Distortion Caution */}
            <section
              data-testid="feynman-analogy-card"
              className="rounded-xl border border-[var(--border)] bg-[var(--secondary)] p-3.5 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="flex items-center gap-1.5 font-semibold text-[var(--foreground)]">
                  <Sparkles size={13} aria-hidden="true" className="text-[var(--primary)]" />
                  <span>{t("feynmanRubric.analogyHeading")}</span>
                </h3>
                {result.analogy_feedback.detected &&
                  result.analogy_feedback.domain_label && (
                    <span
                      data-testid="feynman-analogy-domain-pill"
                      className="rounded-full border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-xs font-medium text-[var(--foreground)]"
                    >
                      {result.analogy_feedback.domain_label}
                    </span>
                  )}
              </div>
              <p className="mt-1.5 leading-relaxed text-[var(--foreground-secondary)]">
                <InlineMathText
                  text={result.analogy_feedback.summary}
                  inlineDisplayMath
                />
              </p>
              {result.analogy_feedback.distortion_warning && (
                <div
                  data-testid="feynman-analogy-distortion"
                  className="mt-2 flex items-start gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-2 text-xs text-[var(--foreground)]"
                >
                  <ShieldAlert
                    size={13}
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-[var(--warning)]"
                  />
                  <span className="leading-relaxed">
                    <InlineMathText
                      text={result.analogy_feedback.distortion_warning}
                      inlineDisplayMath
                    />
                  </span>
                </div>
              )}
            </section>

            {/* Targeted Follow-Up Question */}
            {result.followup_prompt && (
              <section
                data-testid="feynman-followup-card"
                className="rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2.5 text-xs"
              >
                <p className="flex items-center gap-1.5 font-semibold text-[var(--foreground)]">
                  <HelpCircle size={13} aria-hidden="true" className="text-[var(--primary)]" />
                  <span>{t("feynmanRubric.followupHeading")}</span>
                </p>
                <p className="mt-1 leading-relaxed text-[var(--foreground-secondary)]">
                  <InlineMathText
                    text={result.followup_prompt}
                    inlineDisplayMath
                  />
                </p>
              </section>
            )}

            {/* One-Click Incremental Patch Retry Footer */}
            <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
              {isPassedUnpersisted && (
                <button
                  type="button"
                  data-testid="feynman-retry-sync-btn"
                  disabled={submitting || !draft.trim()}
                  onClick={() => void handleEvaluate()}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
                >
                  <RefreshCw size={13} aria-hidden="true" />
                  <span>{t("feynmanRubric.retrySyncBtn")}</span>
                </button>
              )}
              {isTransientDegraded && (
                <button
                  type="button"
                  data-testid="feynman-degraded-retry-btn"
                  disabled={submitting || !draft.trim()}
                  onClick={() => void handleEvaluate()}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--primary)] bg-[var(--card)] px-3.5 py-1.5 text-xs font-semibold text-[var(--primary)] transition-colors hover:bg-[var(--secondary)] disabled:opacity-50"
                >
                  <RefreshCw size={13} aria-hidden="true" />
                  <span>{t("feynmanRubric.retryAiGradeBtn")}</span>
                </button>
              )}
              {!isPromoted && !isPassedUnpersisted && (
                <button
                  type="button"
                  data-testid="feynman-patch-retry-btn"
                  disabled={submitting}
                  onClick={handleStartPatchRetry}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
                >
                  <RotateCcw size={13} aria-hidden="true" />
                  <span>{t("feynmanRubric.patchAndRetryBtn")}</span>
                </button>
              )}
              <button
                type="button"
                data-testid="feynman-close-done-btn"
                onClick={onClose}
                className="inline-flex min-h-9 items-center rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
              >
                {isPromoted
                  ? t("feynmanRubric.donePromotedBtn")
                  : t("Close")}
              </button>
            </div>
          </div>
        )}
      </div>
    </Dialog>
  );
}
