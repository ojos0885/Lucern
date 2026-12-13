"use client";

import Link from "next/link";
import { type ReactNode, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookmarkPlus,
  CheckCircle2,
  Eye,
  EyeOff,
  Layers,
  Lightbulb,
  Loader2,
  MoreHorizontal,
  PenLine,
  Sparkles,
  Target,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { MathRecallField } from "@/components/common/math/MathRecallField";
import { WorkedExampleLadderCard } from "@/components/learning/practice/WorkedExampleLadderCard";
import { AnchoredMenu } from "@/shared/ui/AnchoredMenu";
import Tooltip from "@/shared/ui/Tooltip";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  captureTurnAsMistake,
  commitMicroCheck,
  generateMicroCheck,
  usePedagogyMode,
  type MicroCheckCommitResult,
  type MicroCheckItem,
  type QuestionMode,
  type TurnCaptureResponse,
} from "@/lib/closed-loop-api";
import { scopedUrl } from "@/lib/workspace-scope";

export interface TurnMicroCheckBarProps {
  userPrompt?: string;
  assistantAnswer: string;
  sessionId?: string | null;
  sessionTitle?: string;
  turnId?: string;
  materialId?: string;
  materialTitle?: string;
  locator?: number;
  isLastAssistant?: boolean;
  overflowOnly?: boolean;
  defaultCollapsed?: boolean;
  materialKind?: "general" | "paper";
  onAnalogyLens?: () => void;
  children?: ReactNode;
  onPrefillComposer?: (text: string) => void;
}

export {
  isProblemOrCodeExplanation,
  shouldShowTurnPedagogyBar,
} from "./turn-pedagogy-utils";
import {
  isProblemOrCodeExplanation,
  shouldShowTurnPedagogyBar,
} from "./turn-pedagogy-utils";

export function TurnMicroCheckBar({
  userPrompt,
  assistantAnswer,
  sessionId,
  sessionTitle,
  turnId,
  materialId,
  materialTitle,
  locator,
  isLastAssistant = false,
  overflowOnly = false,
  defaultCollapsed = false,
  materialKind,
  onAnalogyLens,
  children,
  onPrefillComposer,
}: TurnMicroCheckBarProps) {
  const effectiveOverflowOnly = overflowOnly || defaultCollapsed;
  const { t, i18n } = useTranslation();
  const [pedagogyMode] = usePedagogyMode();
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<QuestionMode>("generative");
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [item, setItem] = useState<MicroCheckItem | null>(null);
  const [selected, setSelected] = useState<string>("");
  const [freeInput, setFreeInput] = useState<string>("");
  const [committed, setCommitted] = useState<MicroCheckCommitResult | null>(null);
  const [error, setError] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [captured, setCaptured] = useState<TurnCaptureResponse | null>(null);
  const [pivotOpen, setPivotOpen] = useState(false);
  const [ladderOpen, setLadderOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  const pivotSentence = (() => {
    const body = (assistantAnswer || "").trim();
    if (body.length < 140) return "";
    const parts = body
      .split(/(?:\n+|(?<=[。！？.!?])\s*)/)
      .map((s) => s.replace(/^\s*(?:\d+[.)、]\s*|[-*]\s*)/, "").trim())
      .filter((s) => s.length >= 16 && s.length <= 240 && !/[:：]$/.test(s));
    const pivotRe =
      /(?:关键步骤|破局|令\s*\$?[a-zA-Z]|换元|构造|利用.*性|由.*可知|因此|所以|Step\s*[23]|Therefore|Thus|key\s+step)/i;
    return (
      parts.find((s) => pivotRe.test(s) && s.includes("$")) ||
      parts.find((s) => pivotRe.test(s)) ||
      ""
    );
  })();

  async function handleCaptureMistake() {
    if (capturing || captured) return;
    setCapturing(true);
    try {
      const res = await captureTurnAsMistake({
        user_prompt: userPrompt || "",
        assistant_answer: assistantAnswer,
        session_id: sessionId || "",
        turn_id: turnId || "",
        material_id: materialId || "",
        material_title: materialTitle || "",
        locator: locator || 0,
        language: i18n.language || "zh",
      });
      setCaptured(res);
    } catch {
      // Keep button retryable
    } finally {
      setCapturing(false);
    }
  }

  async function fetchCheck(nextMode: QuestionMode) {
    setLoading(true);
    setError(false);
    setSelected("");
    setFreeInput("");
    setCommitted(null);
    try {
      const next = await generateMicroCheck({
        user_prompt: userPrompt || "",
        assistant_answer: assistantAnswer,
        session_id: sessionId || "",
        turn_id: turnId || "",
        material_id: materialId || "",
        material_title: materialTitle || "",
        locator: locator || 0,
        mode: nextMode,
        language: i18n.language || "zh",
      });
      setItem(next);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }

  async function handleOpenCheck() {
    if (open && item) {
      setOpen(false);
      return;
    }
    setOpen(true);
    if (item || loading) return;
    await fetchCheck(mode);
  }

  async function handleSwitchMode(nextMode: QuestionMode) {
    if (loading || submitting || nextMode === mode) return;
    setMode(nextMode);
    await fetchCheck(nextMode);
  }

  async function submitAnswer(rawAnswer: string) {
    if (!item || committed || submitting || !rawAnswer.trim()) return;
    setSelected(rawAnswer);
    setSubmitting(true);
    setError(false);
    try {
      const res = await commitMicroCheck({
        check_id: item.check_id,
        user_answer: rawAnswer.trim(),
        session_title: sessionTitle || "",
        language: i18n.language || "zh",
      });
      setCommitted(res);
    } catch {
      setError(true);
    } finally {
      setSubmitting(false);
    }
  }

  if (!shouldShowTurnPedagogyBar(userPrompt, assistantAnswer)) {
    return null;
  }

  const hasOptions = Boolean(item?.options && Object.keys(item.options).length > 0);
  const isGenerative = item
    ? item.question_mode === "generative" || (!hasOptions && mode === "generative")
    : mode === "generative";
  const problemPrimary = isProblemOrCodeExplanation(userPrompt, assistantAnswer);

  return (
    <div className={effectiveOverflowOnly ? "contents [&>div:not(:first-child)]:order-last [&>div:not(:first-child)]:w-full" : undefined} data-study-actions="" data-testid="turn-closed-loop-bar">
      <div className="relative inline-flex max-w-full flex-wrap items-center gap-1.5">
        {!effectiveOverflowOnly && (problemPrimary ? (
          <button
            type="button"
            data-testid="worked-example-ladder-trigger"
            aria-expanded={ladderOpen}
            onClick={() => setLadderOpen((v) => !v)}
            className={`inline-flex h-7 items-center gap-1.5 rounded-full border px-3 text-xs font-medium transition-colors ${
              ladderOpen
                ? "border-primary/45 bg-primary/12 text-[var(--primary)]"
                : "border-primary/35 bg-primary/[0.08] text-[var(--foreground)] hover:bg-primary/15"
            }`}
          >
            <Layers size={12.5} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{t("closedLoop.ladderTriggerBtn")}</span>
          </button>
        ) : (
          <Tooltip
            label={t("closedLoop.microCheckBtn")}
            description={t("closedLoop.microCheckTooltip")}
            side="top"
          >
            <button
              type="button"
              data-testid="turn-micro-check-trigger"
              aria-expanded={open}
              onClick={() => void handleOpenCheck()}
              className={`inline-flex h-7 items-center gap-1.5 rounded-full border px-3 text-xs font-medium transition-colors ${
                committed
                  ? committed.is_correct
                    ? "border-success/35 bg-success-surface text-success-foreground"
                    : "border-warning/35 bg-warning-surface text-warning-foreground"
                  : open
                    ? "border-primary/45 bg-primary/12 text-[var(--primary)]"
                    : "border-primary/35 bg-primary/[0.08] text-[var(--foreground)] hover:bg-primary/15"
              }`}
            >
              <Target size={12.5} className="text-[var(--primary)]" aria-hidden="true" />
              <span>{t("closedLoop.microCheckBtn")}</span>
            </button>
          </Tooltip>
        ))}
        {children}

        {captured && (
          <span
            data-testid="capture-turn-mistake-done"
            className="inline-flex h-7 items-center gap-1.5 rounded-full border border-success/35 bg-success-surface px-2.5 text-xs font-medium text-success-foreground"
          >
            <CheckCircle2 size={12.5} aria-hidden="true" />
            <span>{t("closedLoop.captureMistakeDone")}</span>
            <Link
              href={scopedUrl(captured.practice_href)}
              className="inline-flex items-center gap-0.5 underline underline-offset-2"
            >
              <span>{t("closedLoop.captureMistakeGo")}</span>
              <ArrowRight size={11} aria-hidden="true" />
            </Link>
          </span>
        )}

        <div className="relative shrink-0" ref={menuRef}>
          <button
            type="button"
            data-testid="turn-pedagogy-more-btn"
            aria-haspopup="menu"
            aria-expanded={moreOpen}
            aria-label={t("closedLoop.moreStudyActions")}
            onClick={() => setMoreOpen((v) => !v)}
            className={`inline-flex h-7 w-7 items-center justify-center rounded-full border text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] ${
              moreOpen
                ? "border-primary/40 bg-primary/10 text-[var(--primary)]"
                : "border-[var(--border)] bg-[var(--background)]"
            }`}
          >
            <MoreHorizontal size={14} aria-hidden="true" />
          </button>

          {moreOpen && (
            <AnchoredMenu
              anchor={menuRef}
              setOpen={setMoreOpen}
              testId="turn-pedagogy-more-menu"
              label={t("closedLoop.moreStudyActions")}
              className="gap-1"
            >
              {onAnalogyLens && (
                <button
                  role="menuitem"
                  type="button"
                  data-testid="turn-analogy-lens-btn"
                  onClick={() => {
                    setMoreOpen(false);
                    onAnalogyLens();
                  }}
                  className="inline-flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  <Lightbulb size={12.5} className="text-[var(--primary)]" aria-hidden="true" />
                  <span>{t("cognitive.lensAnalogyBtn")}</span>
                </button>
              )}
              {(effectiveOverflowOnly || problemPrimary) && (
                <button
                  role="menuitem"
                  type="button"
                  data-testid="turn-micro-check-trigger"
                  onClick={() => {
                    setMoreOpen(false);
                    void handleOpenCheck();
                  }}
                  className="inline-flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  <Target size={12.5} className="text-[var(--primary)]" aria-hidden="true" />
                  <span>{t("closedLoop.microCheckBtn")}</span>
                </button>
              )}
              {(effectiveOverflowOnly || !problemPrimary) && (
                <button
                  role="menuitem"
                  type="button"
                  data-testid="worked-example-ladder-trigger"
                  onClick={() => {
                    setMoreOpen(false);
                    setLadderOpen((v) => !v);
                  }}
                  className="inline-flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  <Layers size={12.5} className="text-[var(--primary)]" aria-hidden="true" />
                  <span>{t("closedLoop.ladderTriggerBtn")}</span>
                </button>
              )}

              {!captured && materialKind !== "paper" && (
                <button
                  role="menuitem"
                  type="button"
                  data-testid="capture-turn-mistake-btn"
                  disabled={capturing}
                  onClick={() => {
                    setMoreOpen(false);
                    void handleCaptureMistake();
                  }}
                  className="inline-flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)] disabled:opacity-50"
                >
                  {capturing ? (
                    <Loader2 size={12} className="animate-spin motion-reduce:animate-none text-[var(--primary)]" aria-hidden="true" />
                  ) : (
                    <BookmarkPlus size={12.5} className="text-[var(--primary)]" aria-hidden="true" />
                  )}
                  <span>
                    {capturing
                      ? t("closedLoop.captureMistakeLoading")
                      : t("closedLoop.captureMistakeBtn")}
                  </span>
                </button>
              )}

              {pivotSentence && (
                <button
                  role="menuitem"
                  type="button"
                  data-testid="pivot-cloak-btn"
                  onClick={() => {
                    setMoreOpen(false);
                    setPivotOpen((v) => !v);
                  }}
                  className="inline-flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  {pivotOpen ? (
                    <EyeOff size={12} className="text-[var(--primary)]" aria-hidden="true" />
                  ) : (
                    <Eye size={12} className="text-[var(--primary)]" aria-hidden="true" />
                  )}
                  <span>
                    {pivotOpen
                      ? t("closedLoop.pivotCloakHide")
                      : t("closedLoop.pivotCloakBadge")}
                  </span>
                </button>
              )}

              {pedagogyMode !== "direct" && isLastAssistant && onPrefillComposer && (
                <>
                  <button
                    role="menuitem"
                    type="button"
                    data-testid="try-first-hint-btn"
                    onClick={() => {
                      setMoreOpen(false);
                      onPrefillComposer(t("closedLoop.tryFirstHintPrompt"));
                    }}
                    className="inline-flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                  >
                    <PenLine size={12} aria-hidden="true" />
                    <span>{t("closedLoop.tryFirstHintBtn")}</span>
                  </button>
                  <button
                    role="menuitem"
                    type="button"
                    data-testid="coach-reveal-full-btn"
                    onClick={() => {
                      setMoreOpen(false);
                      onPrefillComposer(t("closedLoop.revealFullSolutionPrompt"));
                    }}
                    className="inline-flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                  >
                    <Sparkles size={12} aria-hidden="true" />
                    <span>{t("closedLoop.revealFullSolution")}</span>
                  </button>
                </>
              )}
            </AnchoredMenu>
          )}
        </div>
      </div>

      {pivotOpen && pivotSentence && (
        <div
          data-testid="pivot-cloak-card"
          className="mt-2 rounded-xl border border-primary/25 bg-primary/[0.04] px-3 py-2 text-xs text-[var(--foreground)]"
        >
          <p className="mb-1 text-xs font-semibold text-[var(--primary)]">
            {t("closedLoop.pivotCloakReveal")}
          </p>
          <Markdown content={pivotSentence} allowHtml={false} variant="compact" />
        </div>
      )}

      {ladderOpen && (
        <WorkedExampleLadderCard
          userPrompt={userPrompt || ""}
          assistantAnswer={assistantAnswer}
          sessionId={sessionId || ""}
          turnId={turnId || ""}
          materialId={materialId || ""}
          onClose={() => setLadderOpen(false)}
        />
      )}

      {open && (
        <div
          data-testid="turn-micro-check-card"
          className="mt-2.5 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-3.5 text-sm shadow-xs sm:p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-[var(--foreground)]">
                {t("closedLoop.microCheckTitle")}
              </span>
              {item?.blindspot_tag && (
                <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-[var(--primary)]">
                  {t("closedLoop.microCheckBlindspot")} · {item.blindspot_tag}
                </span>
              )}
            </div>

            <div className="flex items-center gap-1.5">
              <div className="inline-flex rounded-lg border border-[var(--border)] bg-background/70 p-0.5 text-xs">
                <button
                  type="button"
                  data-testid="micro-check-mode-choice"
                  disabled={loading || submitting}
                  onClick={() => void handleSwitchMode("choice")}
                  className={`rounded-md px-2 py-0.5 font-medium transition-colors ${
                    mode === "choice"
                      ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                      : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  {t("closedLoop.modeChoice")}
                </button>
                <button
                  type="button"
                  data-testid="micro-check-mode-generative"
                  disabled={loading || submitting}
                  onClick={() => void handleSwitchMode("generative")}
                  className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-medium transition-colors ${
                    mode === "generative"
                      ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                      : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  <PenLine size={10.5} aria-hidden="true" />
                  <span>{t("closedLoop.modeGenerative")}</span>
                </button>
              </div>

              <button
                type="button"
                aria-label={t("closedLoop.microCheckClose")}
                onClick={() => setOpen(false)}
                className="inline-flex size-6 items-center justify-center rounded-md text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          </div>

          {loading ? (
            <div className="mt-3 flex items-center gap-2 py-2 text-xs text-[var(--muted-foreground)]">
              <Loader2 size={14} className="animate-spin motion-reduce:animate-none text-[var(--primary)]" aria-hidden="true" />
              <span>{t("closedLoop.microCheckGenerating")}</span>
            </div>
          ) : error ? (
            <div className="mt-2.5 flex items-center justify-between gap-2 text-xs text-[var(--destructive)]">
              <span>{t("Retry")}</span>
              <button
                type="button"
                onClick={() => void fetchCheck(mode)}
                className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs text-[var(--foreground)] hover:bg-[var(--muted)]"
              >
                {t("Retry")}
              </button>
            </div>
          ) : item ? (
            <div className="mt-2.5 space-y-2.5">
              <div className="text-[13.5px] font-medium leading-relaxed text-[var(--foreground)]">
                <Markdown content={item.question} allowHtml={false} variant="compact" />
              </div>

              {isGenerative ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void submitAnswer(freeInput);
                  }}
                  className="flex flex-col gap-2 sm:flex-row"
                >
                  <MathRecallField
                    testId="micro-check-generative-input"
                    disabled={Boolean(committed) || submitting}
                    value={freeInput}
                    onChange={setFreeInput}
                    onSubmit={() => void submitAnswer(freeInput)}
                    placeholder={item.prompt_hint || t("closedLoop.generativePlaceholder")}
                  />
                  {!committed && (
                    <button
                      type="submit"
                      data-testid="micro-check-generative-submit"
                      disabled={submitting || !freeInput.trim()}
                      className="inline-flex min-h-8 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-[var(--primary)] px-3.5 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
                    >
                      {submitting && <Loader2 size={12} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />}
                      <span>{t("closedLoop.generativeSubmit")}</span>
                    </button>
                  )}
                </form>
              ) : (
                <div className="grid gap-1.5">
                  {Object.entries(item.options).map(([letter, optText]) => {
                    const isSelected = selected === letter;
                    const isRight = committed?.correct_answer === letter;
                    const stateClass = committed
                      ? isRight
                        ? "border-success/55 bg-success-surface text-[var(--foreground)]"
                        : isSelected
                          ? "border-destructive/55 bg-destructive/10 text-[var(--foreground)]"
                          : "border-border/60 bg-background/40 opacity-65"
                      : "border-[var(--border)] bg-background/75 hover:border-primary/45 hover:bg-primary/5";

                    return (
                      <button
                        key={letter}
                        type="button"
                        data-testid={`micro-check-option-${letter}`}
                        disabled={Boolean(committed) || submitting}
                        onClick={() => void submitAnswer(letter)}
                        className={`flex w-full items-start gap-2.5 rounded-xl border px-3 py-2 text-left text-xs leading-5 transition-colors ${stateClass}`}
                      >
                        <span className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-md bg-[var(--muted)] font-semibold text-xs text-[var(--foreground)]">
                          {letter}
                        </span>
                        <span className="min-w-0 flex-1">
                          <InlineMathText text={optText} inlineDisplayMath />
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}

              {committed && (
                <div
                  role="status"
                  data-testid="micro-check-verdict"
                  className={`rounded-xl border p-3 text-xs leading-relaxed ${
                    committed.is_correct
                      ? "border-success/35 bg-success-surface"
                      : "border-warning/40 bg-warning-surface"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
                    <span className="inline-flex items-center gap-1.5">
                      {committed.is_correct ? (
                        <CheckCircle2
                          size={14}
                          className="shrink-0 text-[var(--success)]"
                          aria-hidden="true"
                        />
                      ) : (
                        <AlertTriangle
                          size={14}
                          className="shrink-0 text-[var(--warning)]"
                          aria-hidden="true"
                        />
                      )}
                      {committed.is_correct
                        ? committed.pending_confirmation
                          ? t("closedLoop.pendingConfirmationPass")
                          : t("closedLoop.microCheckPassed", { days: committed.scheduled_in_days })
                        : t("closedLoop.microCheckCaught")}
                    </span>

                    {!committed.is_correct && (
                      <Link
                        href={scopedUrl("/learning/practice")}
                        prefetch={false}
                        className="inline-flex items-center gap-1 font-semibold text-[var(--primary)] hover:underline"
                      >
                        <span>{t("closedLoop.microCheckViewQueue")}</span>
                        <ArrowRight size={12} aria-hidden="true" />
                      </Link>
                    )}
                  </div>

                  {isGenerative && committed.correct_answer && (
                    <p className="mt-1.5 font-medium text-[var(--foreground)]">
                      {t("closedLoop.generativeTargetLabel")}{" "}
                      <InlineMathText text={committed.correct_answer} inlineDisplayMath />
                    </p>
                  )}

                  {!committed.is_correct && committed.misconception_tag && (
                    <div
                      data-testid="micro-check-misconception-card"
                      className="mt-2 space-y-1 rounded-lg border border-warning/35 bg-background/80 px-2.5 py-2 text-xs"
                    >
                      <div className="font-semibold text-warning-foreground">
                        {t("closedLoop.microCheckMisconceptionTitle", {
                          tag: committed.misconception_tag,
                        })}
                      </div>
                      {committed.misconception_reason && (
                        <div className="text-[var(--foreground)]">
                          <Markdown content={committed.misconception_reason} allowHtml={false} variant="compact" />
                        </div>
                      )}
                      {committed.misconception_bridge && (
                        <div className="text-success-foreground">
                          <Markdown content={committed.misconception_bridge} allowHtml={false} variant="compact" />
                        </div>
                      )}
                    </div>
                  )}

                  {committed.explanation && (
                    <div className="mt-1.5 text-[var(--muted-foreground)]">
                      <Markdown content={committed.explanation} allowHtml={false} variant="compact" />
                    </div>
                  )}

                  {committed.synced_mastery_kps && committed.synced_mastery_kps.length > 0 && (
                    <p className="mt-1.5 text-xs font-medium text-[var(--primary)]">
                      {t("closedLoop.syncedMasteryNotice", {
                        names: committed.synced_mastery_kps.join(", "),
                      })}
                    </p>
                  )}
                </div>
              )}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
