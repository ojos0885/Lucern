"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  ArrowUpRight,
  CheckCircle2,
  Loader2,
  Mic,
  MicOff,
  Sigma,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/shared/ui/Button";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { registerOverlay } from "@/shared/ui/overlay-stack";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";
import type {
  DrillAnswerResponse,
  DrillSameDayVariant,
  SocraticDrillItemPublic,
  SocraticDrillPublicView,
} from "../model/socratic-drill";
import {
  optInDrillMemory,
  startSocraticDrill,
  submitDrillAnswer,
} from "../transport/socratic-drill-api";

export interface SocraticDrillDrawerProps {
  open: boolean;
  materialId: string;
  materialTitle?: string;
  pageFrom: number;
  pageTo: number;
  sessionId?: string;
  workspaceId?: string;
  initialDrill?: SocraticDrillPublicView | null;
  onClose: () => void;
  onJumpToLocator?: (locator: number) => void;
}

export function SocraticDrillDrawer({
  open,
  materialId,
  materialTitle,
  pageFrom,
  pageTo,
  sessionId,
  workspaceId,
  initialDrill = null,
  onClose,
  onJumpToLocator,
}: SocraticDrillDrawerProps) {
  const { t, i18n } = useTranslation();
  const tRef = useRef(t);
  useEffect(() => {
    tRef.current = t;
  }, [t]);
  const titleId = useId();
  const answerId = useId();
  const language: "zh" | "en" = i18n.language?.toLowerCase().startsWith("en") ? "en" : "zh";

  const [drill, setDrill] = useState<SocraticDrillPublicView | null>(initialDrill);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [optInBusy, setOptInBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answerText, setAnswerText] = useState("");
  const [inputMode, setInputMode] = useState<"text" | "voice" | "math">("text");
  const [lastFeedback, setLastFeedback] = useState<DrillAnswerResponse | null>(null);
  const [selectedOptInIds, setSelectedOptInIds] = useState<Set<string>>(() => new Set());
  const [optInCommittedCount, setOptInCommittedCount] = useState<number | null>(null);
  const [sameDayVariant, setSameDayVariant] = useState<DrillSameDayVariant | null>(null);
  const [showVariantAnswer, setShowVariantAnswer] = useState(false);

  const loadDrill = useCallback(async () => {
    if (!materialId) return;
    setLoading(true);
    setError(null);
    setLastFeedback(null);
    setAnswerText("");
    setSelectedOptInIds(new Set());
    setOptInCommittedCount(null);
    setSameDayVariant(null);
    setShowVariantAnswer(false);
    try {
      const from = Math.max(1, Math.floor(Math.min(pageFrom, pageTo)));
      const to = Math.max(from, Math.floor(Math.max(pageFrom, pageTo)));
      const created = await startSocraticDrill(
        materialId,
        {
          page_from: from,
          page_to: to,
          language,
          ...(sessionId ? { session_id: sessionId } : {}),
        },
        workspaceId,
      );
      setDrill(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : tRef.current("pedagogy.drill.loadError"));
    } finally {
      setLoading(false);
    }
  }, [language, materialId, pageFrom, pageTo, sessionId, workspaceId]);

  useEffect(() => {
    if (!open) return;
    if (initialDrill && initialDrill.material_id === materialId) {
      setDrill(initialDrill);
      return;
    }
    void loadDrill();
  }, [initialDrill, loadDrill, materialId, open]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
      }
    };
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [onClose, open]);

  const recorder = useVoiceRecorder(
    useCallback((transcript: string) => {
      setInputMode("voice");
      setAnswerText((prev) => (prev.trim() ? `${prev.trimEnd()} ${transcript}` : transcript));
    }, []),
    { enableAltV: open, disabled: submitting || loading },
  );

  const currentItem: SocraticDrillItemPublic | null = useMemo(() => {
    if (!drill || !drill.items.length) return null;
    const active = drill.items.find((item) => item.index === drill.current_index);
    return active ?? drill.items[drill.items.length - 1] ?? null;
  }, [drill]);

  const handleSubmit = useCallback(
    async (explicitText?: string) => {
      if (!drill || !currentItem || submitting) return;
      const trimmed = (explicitText ?? answerText).trim();
      if (!trimmed) return;
      setSubmitting(true);
      setError(null);
      try {
        const effectiveMode: "text" | "voice" | "math" =
          inputMode === "math" || trimmed.includes("$") ? "math" : inputMode;
        const response = await submitDrillAnswer(
          drill.drill_id,
          {
            item_id: currentItem.item_id,
            answer_text: trimmed,
            input_mode: effectiveMode,
          },
          workspaceId,
        );
        setDrill(response.session);
        setLastFeedback(response);
        if (!response.needs_followup) {
          setAnswerText("");
          setInputMode("text");
        } else {
          setAnswerText("");
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : t("pedagogy.drill.submitError"));
      } finally {
        setSubmitting(false);
      }
    },
    [answerText, currentItem, drill, inputMode, submitting, t, workspaceId],
  );

  const handleOptInPaperMemory = useCallback(
    async (practiceTodayVariant = false) => {
      if (!drill || selectedOptInIds.size === 0 || optInBusy) return;
      setOptInBusy(true);
      setError(null);
      try {
        const payload = practiceTodayVariant
          ? {
              item_ids: Array.from(selectedOptInIds),
              practice_today_variant: true,
            }
          : { item_ids: Array.from(selectedOptInIds) };
        const res = await optInDrillMemory(drill.drill_id, payload, workspaceId);
        setOptInCommittedCount(res.committed_count);
        if (res.immediate_practice_ready && res.same_day_variant?.question) {
          setSameDayVariant(res.same_day_variant);
          setShowVariantAnswer(false);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : t("pedagogy.drill.optInError"));
      } finally {
        setOptInBusy(false);
      }
    },
    [drill, optInBusy, selectedOptInIds, t, workspaceId],
  );

  const drawerRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open || !drawerRef.current) return;
    return registerOverlay({
      root: drawerRef.current,
      modal: false,
      depth: 1,
      onEscape: onClose,
    });
  }, [onClose, open]);

  if (!open) return null;

  const isCompleted = drill?.status === "completed";
  const resolvedItems = drill?.items.filter((item) => item.resolved) ?? [];
  const paperOptInCandidates = resolvedItems.filter(
    (item) =>
      drill?.track === "paper" &&
      (item.final_verdict === "misconception" || Boolean(item.blindspot_summary)),
  );
  const routedCount = resolvedItems.filter(
    (item) => item.routed_destination === "fsrs_staged",
  ).length;

  return (
    <aside
      ref={drawerRef}
      role="region"
      aria-labelledby={titleId}
      data-testid="socratic-drill-drawer"
      className="fixed inset-y-0 right-0 z-modal flex w-[min(440px,100vw)] flex-col border-l border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] shadow-[var(--shadow-raised)]"
    >
      <header className="flex items-center justify-between gap-3 border-b border-[var(--border)] px-4 py-3">
        <div className="min-w-0">
          <h2 id={titleId} className="truncate text-sm font-semibold text-[var(--foreground)]">
            {t("pedagogy.drill.title")}
          </h2>
          <p className="mt-0.5 truncate text-xs tabular-nums text-[var(--muted-foreground)]">
            {materialTitle ? `${materialTitle} · ` : ""}
            {t("pedagogy.drill.pageRange", {
              from: drill?.page_from ?? pageFrom,
              to: drill?.page_to ?? pageTo,
            })}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {drill && (
            <div className="flex items-center gap-1.5 text-xs tabular-nums text-[var(--muted-foreground)]">
              <span>
                {Math.min(drill.current_index + 1, drill.total_items)} / {drill.total_items}
              </span>
              <span className="inline-flex items-center gap-1" aria-hidden="true">
                {Array.from({ length: drill.total_items }).map((_, idx) => {
                  const item = drill.items[idx];
                  const done = Boolean(item?.resolved);
                  const active = idx === drill.current_index && !isCompleted;
                  return (
                    <span
                      key={idx}
                      className={`h-2 w-2 rounded-full ${
                        done
                          ? "bg-[var(--primary)]"
                          : active
                            ? "border border-[var(--primary)] bg-[var(--accent)]"
                            : "border border-[var(--border)] bg-transparent"
                      }`}
                    />
                  );
                })}
              </span>
            </div>
          )}
          <button
            type="button"
            data-testid="socratic-drill-close-btn"
            aria-label={t("Close")}
            onClick={onClose}
            className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      </header>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain p-4">
        {loading && (
          <div role="status" className="flex items-center gap-2 py-8 text-sm text-[var(--muted-foreground)]">
            <Loader2 size={16} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
            <span>{t("pedagogy.drill.loading")}</span>
          </div>
        )}

        {error && (
          <InlineAlert
            tone="danger"
            role="alert"
            action={
              <Button size="sm" variant="secondary" onClick={() => void loadDrill()}>
                {t("Retry")}
              </Button>
            }
          >
            {error}
          </InlineAlert>
        )}

        {!loading && drill && !isCompleted && currentItem && (
          <div className="space-y-4">
            <div className="space-y-2 border-b border-[var(--border)] pb-3">
              <div className="flex items-center justify-between gap-2 text-xs tabular-nums text-[var(--muted-foreground)]">
                <span>
                  {t("pedagogy.drill.questionIndex", {
                    current: currentItem.index + 1,
                    total: drill.total_items,
                  })}
                </span>
                {onJumpToLocator && (
                  <button
                    type="button"
                    onClick={() => onJumpToLocator(currentItem.locator)}
                    className="inline-flex items-center gap-1 font-medium text-[var(--primary)] hover:underline"
                  >
                    <span>{t("pedagogy.drill.locatorLabel", { page: currentItem.locator })}</span>
                    <ArrowUpRight size={12} aria-hidden="true" />
                  </button>
                )}
              </div>
              <div className="text-[16px] font-medium leading-relaxed text-[var(--foreground)]">
                <InlineMathText text={currentItem.question} inlineDisplayMath />
              </div>
            </div>

            {currentItem.active_followup_prompt && (
              <div
                data-testid="socratic-drill-followup"
                className="border-l-2 border-[var(--primary)] bg-[var(--secondary)] px-3 py-2.5 text-sm leading-relaxed text-[var(--foreground)]"
              >
                <p className="text-xs font-semibold text-[var(--primary)]">
                  {t("pedagogy.drill.followupHeading")}
                </p>
                <p className="mt-1">
                  <InlineMathText text={currentItem.active_followup_prompt} inlineDisplayMath />
                </p>
              </div>
            )}

            {lastFeedback && lastFeedback.item_id === currentItem.item_id && !currentItem.resolved && (
              <div className="space-y-1.5 border-l-2 border-[var(--border)] pl-3 text-xs leading-relaxed text-[var(--foreground-secondary)]">
                {lastFeedback.what_is_solid && (
                  <p>
                    <strong className="text-[var(--foreground)]">{t("pedagogy.drill.whatIsSolid")}: </strong>
                    <InlineMathText text={lastFeedback.what_is_solid} inlineDisplayMath />
                  </p>
                )}
                {lastFeedback.misalignment && (
                  <p>
                    <strong className="text-[var(--foreground)]">{t("pedagogy.drill.misalignment")}: </strong>
                    <InlineMathText text={lastFeedback.misalignment} inlineDisplayMath />
                  </p>
                )}
                {lastFeedback.missing_link && (
                  <p>
                    <strong className="text-[var(--foreground)]">{t("pedagogy.drill.missingLink")}: </strong>
                    <InlineMathText text={lastFeedback.missing_link} inlineDisplayMath />
                  </p>
                )}
              </div>
            )}

            <div className="space-y-2">
              <label htmlFor={answerId} className="sr-only">
                {t("pedagogy.drill.answerLabel")}
              </label>
              <textarea
                id={answerId}
                data-testid="socratic-drill-answer-input"
                rows={4}
                disabled={submitting}
                value={answerText}
                onChange={(event) => setAnswerText(event.target.value)}
                onKeyDown={(event) => {
                  if (event.nativeEvent.isComposing || event.keyCode === 229) return;
                  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                    event.preventDefault();
                    void handleSubmit();
                  }
                }}
                placeholder={t("pedagogy.drill.answerPlaceholder")}
                className="w-full resize-y rounded-xl border border-[var(--input)] bg-[var(--background)] p-3 text-sm leading-relaxed text-[var(--foreground)] outline-2 outline-offset-0 outline-transparent transition-colors focus:border-[var(--ring)] focus:outline-[var(--ring)]"
              />

              {recorder.state === "recording" && recorder.interimTranscript && (
                <p className="text-xs italic text-[var(--muted-foreground)]">
                  {recorder.interimTranscript}
                </p>
              )}

              {recorder.error && (
                <p role="alert" className="text-xs text-[var(--danger-text)]">
                  {recorder.error}
                </p>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    data-testid="socratic-drill-voice-btn"
                    onPointerEnter={recorder.prewarm}
                    onPointerDown={recorder.handlePointerDown}
                    onPointerUp={recorder.handlePointerUp}
                    onPointerCancel={recorder.handlePointerCancel}
                    onClick={recorder.handleClick}
                    aria-pressed={recorder.state === "recording"}
                    className={`inline-flex min-h-9 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition-colors ${
                      recorder.state === "recording"
                        ? "border-[var(--danger-text)] bg-[var(--secondary)] text-[var(--danger-text)]"
                        : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:bg-[var(--muted)]"
                    }`}
                  >
                    {recorder.state === "recording" ? (
                      <MicOff size={13} aria-hidden="true" />
                    ) : (
                      <Mic size={13} aria-hidden="true" />
                    )}
                    <span>
                      {recorder.state === "recording"
                        ? t("Stop recording")
                        : t("pedagogy.drill.voiceBtn")}
                    </span>
                  </button>
                  <button
                    type="button"
                    data-testid="socratic-drill-math-toggle"
                    aria-pressed={inputMode === "math"}
                    onClick={() => {
                      setInputMode((prev) => (prev === "math" ? "text" : "math"));
                      if (!answerText.includes("$")) {
                        setAnswerText((prev) => (prev ? `${prev} $$` : "$$"));
                      }
                    }}
                    className={`inline-flex min-h-9 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium transition-colors ${
                      inputMode === "math"
                        ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                        : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:bg-[var(--muted)]"
                    }`}
                  >
                    <Sigma size={13} aria-hidden="true" />
                    <span>{t("pedagogy.drill.mathBtn")}</span>
                  </button>
                  <button
                    type="button"
                    data-testid="socratic-drill-skip-btn"
                    disabled={submitting}
                    onClick={() => void handleSubmit(t("pedagogy.drill.skipAnswerText"))}
                    className="inline-flex min-h-9 items-center rounded-lg px-2.5 text-xs text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-50"
                  >
                    {t("pedagogy.drill.skipBtn")}
                  </button>
                </div>

                <Button
                  type="button"
                  size="sm"
                  data-testid="socratic-drill-submit-btn"
                  disabled={submitting || !answerText.trim()}
                  onClick={() => void handleSubmit()}
                >
                  {submitting ? (
                    <>
                      <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                      <span>{t("pedagogy.drill.submitting")}</span>
                    </>
                  ) : (
                    <span>{t("pedagogy.drill.submitBtn")}</span>
                  )}
                </Button>
              </div>
            </div>
          </div>
        )}

        {!loading && drill && isCompleted && (
          <div data-testid="socratic-drill-summary" className="space-y-4">
            <div className="flex items-start gap-2.5 border-b border-[var(--border)] pb-3">
              <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-[var(--success)]" aria-hidden="true" />
              <div className="space-y-1">
                <h3 className="text-sm font-semibold text-[var(--foreground)]">
                  {t("pedagogy.drill.completedTitle")}
                </h3>
                <p className="text-xs leading-relaxed tabular-nums text-[var(--muted-foreground)]">
                  {drill.track === "paper"
                    ? t("pedagogy.drill.paperTrackSummary", { total: drill.total_items })
                    : t("pedagogy.drill.textbookTrackSummary", {
                        total: drill.total_items,
                        routed: routedCount,
                      })}
                </p>
              </div>
            </div>

            <ol className="space-y-3">
              {resolvedItems.map((item) => (
                <li
                  key={item.item_id}
                  className="space-y-1.5 border-b border-[var(--border)] pb-3 text-xs leading-relaxed"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[var(--foreground)]">
                      {t("pedagogy.drill.questionIndex", {
                        current: item.index + 1,
                        total: drill.total_items,
                      })}
                      {item.final_verdict ? ` · ${t(`pedagogy.drill.verdict.${item.final_verdict}`)}` : ""}
                    </span>
                    {onJumpToLocator && (
                      <button
                        type="button"
                        onClick={() => onJumpToLocator(item.locator)}
                        className="inline-flex items-center gap-0.5 tabular-nums text-[var(--primary)] hover:underline"
                      >
                        <span>{t("pedagogy.drill.locatorLabel", { page: item.locator })}</span>
                        <ArrowUpRight size={11} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                  <p className="text-[var(--foreground)]">
                    <InlineMathText text={item.question} inlineDisplayMath />
                  </p>
                  {item.blindspot_summary && (
                    <p className="text-[var(--foreground-secondary)]">
                      <InlineMathText text={item.blindspot_summary} inlineDisplayMath />
                    </p>
                  )}
                  {item.evidence_quote && (
                    <blockquote className="border-l-2 border-[var(--border)] pl-2.5 italic text-[var(--muted-foreground)]">
                      <InlineMathText text={item.evidence_quote} inlineDisplayMath />
                    </blockquote>
                  )}
                  {drill.track === "paper" &&
                    (item.final_verdict === "misconception" || Boolean(item.blindspot_summary)) && (
                      <label className="mt-1.5 flex items-center gap-2 text-xs text-[var(--foreground)]">
                        <input
                          type="checkbox"
                          data-testid={`socratic-drill-optin-${item.item_id}`}
                          checked={selectedOptInIds.has(item.item_id)}
                          onChange={(event) => {
                            const checked = event.target.checked;
                            setSelectedOptInIds((prev) => {
                              const next = new Set(prev);
                              if (checked) next.add(item.item_id);
                              else next.delete(item.item_id);
                              return next;
                            });
                          }}
                        />
                        <span>{t("pedagogy.drill.paperOptInItem")}</span>
                      </label>
                    )}
                </li>
              ))}
            </ol>

            {drill.track === "paper" && paperOptInCandidates.length > 0 && (
              <div className="space-y-2.5 pt-1">
                {optInCommittedCount !== null ? (
                  <p role="status" className="text-xs font-medium text-[var(--success)] tabular-nums">
                    {t("pedagogy.drill.optInCommitted", { count: optInCommittedCount })}
                  </p>
                ) : (
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      data-testid="socratic-drill-optin-submit"
                      disabled={optInBusy || selectedOptInIds.size === 0}
                      onClick={() => void handleOptInPaperMemory(false)}
                    >
                      {t("pedagogy.drill.optInSubmitBtn")}
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="primary"
                      data-testid="socratic-drill-optin-practice-today"
                      disabled={optInBusy || selectedOptInIds.size === 0}
                      onClick={() => void handleOptInPaperMemory(true)}
                    >
                      {t("practice.tryAgainBtn")}
                    </Button>
                  </div>
                )}

                {sameDayVariant ? (
                  <div
                    data-testid="socratic-drill-same-day-variant"
                    className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 text-xs leading-relaxed"
                  >
                    <p className="font-medium text-[var(--foreground)]">
                      <InlineMathText text={sameDayVariant.question} inlineDisplayMath />
                    </p>
                    {sameDayVariant.hint ? (
                      <p className="text-[var(--muted-foreground)]">
                        <InlineMathText text={sameDayVariant.hint} inlineDisplayMath />
                      </p>
                    ) : null}
                    {(sameDayVariant.answer || sameDayVariant.solution || sameDayVariant.explanation) ? (
                      <div className="space-y-1.5 pt-1">
                        <button
                          type="button"
                          data-testid="socratic-drill-variant-toggle-answer"
                          onClick={() => setShowVariantAnswer((prev) => !prev)}
                          className="text-xs font-medium text-[var(--primary)] hover:underline"
                        >
                          {showVariantAnswer ? t("Hide answer") : t("Show answer")}
                        </button>
                        {showVariantAnswer ? (
                          <div
                            data-testid="socratic-drill-variant-answer"
                            className="rounded-lg border border-[var(--border)] bg-[var(--card)] p-2.5 text-[var(--foreground-secondary)]"
                          >
                            <InlineMathText
                              text={
                                sameDayVariant.solution ||
                                sameDayVariant.answer ||
                                sameDayVariant.explanation ||
                                ""
                              }
                              inlineDisplayMath
                            />
                          </div>
                        ) : null}
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </div>
            )}

            <div className="flex justify-end pt-2">
              <Button type="button" size="sm" onClick={onClose}>
                {t("Done")}
              </Button>
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
