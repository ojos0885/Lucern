"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  BookOpenCheck,
  BookmarkPlus,
  CheckCircle2,
  ChevronUp,
  Eye,
  Loader2,
  RefreshCw,
  Sigma,
  Sparkles,
  WifiOff,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { MathRecallField } from "@/components/common/math/MathRecallField";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import dynamic from "next/dynamic";

const GoalGradedRoadmapPanel = dynamic(
  () =>
    import("@/components/reading/workspace/GoalGradedRoadmapPanel").then(
      (mod) => mod.GoalGradedRoadmapPanel,
    ),
  { ssr: false },
);
import { activeWorkspaceId } from "@/lib/workspace-scope";
import {
  captureTurnAsMistake,
  commitMicroCheck,
  completeReadingUnitCheckpoint,
  generateReadingActiveBrief,
  type MicroCheckCommitResult,
  type ReadingActiveBriefResponse,
  type ReadingUnitCheckpointResponse,
} from "@/lib/closed-loop-api";

export interface ReadingActiveBriefCardProps {
  materialId: string;
  materialTitle?: string;
  locator: number;
  /** Render as a full-height companion tab instead of a top-pinned compact bar. */
  fullHeightTab?: boolean;
  /** Round 72 D6: auto-generate the page brief & mastery gate on mount (e.g. from section-end checkpoint). */
  autoTrigger?: boolean;
  onAutoTriggered?: () => void;
  onJumpToLocator?: (locator: number) => void;
  onStartDrill?: (locator: number) => void;
}

export function ReadingActiveBriefCard({
  materialId,
  materialTitle = "",
  locator,
  fullHeightTab = false,
  autoTrigger = false,
  onAutoTriggered,
  onJumpToLocator,
  onStartDrill,
}: ReadingActiveBriefCardProps) {
  if (!materialId) return null;
  const page = Math.max(1, Math.floor(locator || 1));
  const workspaceId = activeWorkspaceId();
  return (
    <div
      className={
        fullHeightTab
          ? "min-h-0 flex-1 overflow-y-auto px-4 py-3 [scrollbar-gutter:stable]"
          : "shrink-0 border-b border-border/70 bg-secondary/25 px-3.5 py-2"
      }
    >
      <GoalGradedRoadmapPanel
        key={JSON.stringify([workspaceId, materialId, "goal"])}
        materialId={materialId}
        materialTitle={materialTitle}
        currentLocator={page}
        onJumpToLocator={onJumpToLocator}
      />
      <ReadingPageBrief
        key={JSON.stringify([workspaceId, materialId, page])}
        materialId={materialId}
        materialTitle={materialTitle}
        page={page}
        workspaceId={workspaceId}
        fullHeightTab={fullHeightTab}
        autoTrigger={autoTrigger}
        onAutoTriggered={onAutoTriggered}
        onStartDrill={onStartDrill}
      />
    </div>
  );
}

function ReadingPageBrief({
  materialId,
  materialTitle,
  page,
  workspaceId,
  fullHeightTab = false,
  autoTrigger = false,
  onAutoTriggered,
  onStartDrill,
}: {
  materialId: string;
  materialTitle: string;
  page: number;
  workspaceId: string;
  fullHeightTab?: boolean;
  autoTrigger?: boolean;
  onAutoTriggered?: () => void;
  onStartDrill?: (locator: number) => void;
}) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [brief, setBrief] = useState<ReadingActiveBriefResponse | null>(null);
  const [selectedChoice, setSelectedChoice] = useState<string | null>(null);
  const [clozeInput, setClozeInput] = useState("");
  const [clozeSubmitted, setClozeSubmitted] = useState(false);
  const [gateSubmitting, setGateSubmitting] = useState(false);
  const [gateCommitResult, setGateCommitResult] = useState<MicroCheckCommitResult | null>(null);
  const [capturing, setCapturing] = useState(false);
  const [captured, setCaptured] = useState(false);
  const [unitSync, setUnitSync] = useState<ReadingUnitCheckpointResponse | null>(null);
  const didAutoTriggerRef = useRef(false);

  const loadBrief = useCallback(async () => {
    if (loading || gateSubmitting) return;
    setOpen(true);
    setLoading(true);
    setError("");
    setSelectedChoice(null);
    setClozeInput("");
    setClozeSubmitted(false);
    setGateCommitResult(null);
    setCaptured(false);
    setUnitSync(null);
    try {
      const res = await generateReadingActiveBrief({
        material_id: materialId,
        locator: page,
        language: i18n?.language || "zh",
      });
      setBrief(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [gateSubmitting, i18n?.language, loading, materialId, page]);

  useEffect(() => {
    if (!autoTrigger || didAutoTriggerRef.current || open || loading || brief) return;
    didAutoTriggerRef.current = true;
    onAutoTriggered?.();
    void loadBrief();
  }, [autoTrigger, brief, loadBrief, loading, onAutoTriggered, open]);

  async function submitGateAnswer(rawAnswer: string, choiceKey?: string) {
    const gq = brief?.gate_question;
    if (!brief || !gq || gateSubmitting) return;
    if (choiceKey) setSelectedChoice(choiceKey);
    if (!gq.check_id) {
      setClozeSubmitted(true);
      return;
    }
    setGateSubmitting(true);
    try {
      const res = await commitMicroCheck({
        check_id: gq.check_id,
        user_answer: rawAnswer.trim(),
        session_title: materialTitle || brief.material_title,
        language: i18n?.language || "zh",
      });
      setGateCommitResult(res);
      setClozeSubmitted(true);
      if (!res.is_correct && res.entry_id > 0) {
        setCaptured(true);
      }
      if (res.is_correct && !res.pending_confirmation && res.entry_id > 0) {
        const checkpoint = await completeReadingUnitCheckpoint({
          check_id: gq.check_id,
          material_id: brief.material_id,
          locator: brief.locator,
          language: i18n?.language || "zh",
        }, workspaceId).catch(() => null);
        if (checkpoint?.mastered) setUnitSync(checkpoint);
      }
    } catch {
      // Fall back cleanly if mock/offline check_id cannot be committed
      setClozeSubmitted(true);
    } finally {
      setGateSubmitting(false);
    }
  }

  async function handleCaptureGateMiss() {
    if (!brief || capturing || captured) return;
    setCapturing(true);
    try {
      const gq = brief.gate_question;
      const targetAnswer =
        gq.options[gq.correct_answer] || gq.expected_answer || gq.correct_answer;
      await captureTurnAsMistake({
        user_prompt: gq.question,
        assistant_answer: `${targetAnswer}\n\n${gq.explanation}\n\n${brief.core_formula_and_boundary}`,
        material_id: brief.material_id,
        material_title: materialTitle || brief.material_title,
        locator: brief.locator,
        language: i18n?.language || "zh",
      });
      setCaptured(true);
    } catch {
      // Keep button retryable on transient error
    } finally {
      setCapturing(false);
    }
  }

  const gate = brief?.gate_question;
  const optionEntries = gate?.options ? Object.entries(gate.options) : [];
  const isClozeGate =
    gate != null &&
    (gate.question_mode === "cloze" || optionEntries.length === 0);
  const normalizeCloze = (value: string) =>
    value
      .replace(/[\$\s`~*_.,;:!?'"()\[\]{}]/g, "")
      .toLowerCase();
  const expectedCloze = gate?.expected_answer || gate?.correct_answer || "";
  const gateAnswered =
    gateCommitResult !== null || (isClozeGate ? clozeSubmitted : selectedChoice !== null);
  const gatePassed = (() => {
    if (!gate || !gateAnswered) return false;
    if (gateCommitResult !== null) {
      return gateCommitResult.is_correct;
    }
    if (!isClozeGate) {
      return (
        selectedChoice !== null &&
        selectedChoice.toUpperCase() === gate.correct_answer.toUpperCase()
      );
    }
    const normUser = normalizeCloze(clozeInput);
    const normExp = normalizeCloze(expectedCloze);
    if (!normUser || !normExp) return false;
    return normUser === normExp;
  })();

  return (
    <>
      {!open ? (
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            data-testid="reading-active-brief-trigger"
            onClick={() => void loadBrief()}
            className="flex min-w-0 flex-1 items-center justify-between gap-2 rounded-xl border border-primary/25 bg-card px-3 py-1.5 text-left text-xs font-medium text-foreground transition-colors hover:border-primary/45 hover:bg-primary/[0.05]"
          >
            <span className="inline-flex min-w-0 items-center gap-1.5">
              <BookOpenCheck size={14} className="shrink-0 text-primary" aria-hidden="true" />
              <span className="truncate">{t("closedLoop.readingBriefTrigger")}</span>
            </span>
            <span className="shrink-0 rounded-full bg-primary/10 px-2 py-0.5 text-[10.5px] font-semibold tabular-nums text-primary">
              {`p.${page}`}
            </span>
          </button>
          <button
            type="button"
            data-testid="reading-unit-checkpoint-btn"
            onClick={() => {
              if (onStartDrill) {
                onStartDrill(page);
              } else {
                void loadBrief();
              }
            }}
            className="inline-flex shrink-0 items-center gap-1 rounded-xl bg-primary px-2.5 py-1.5 text-[11px] font-semibold text-primary-foreground transition-opacity hover:opacity-92"
          >
            <CheckCircle2 size={12.5} aria-hidden="true" />
            <span>{t("closedLoop.readingUnitCheckpointBtn")}</span>
          </button>
        </div>
      ) : (
        <section
          data-testid="reading-active-brief-card"
          className={`${
            fullHeightTab ? "space-y-3.5" : "max-h-[54vh] space-y-3 overflow-y-auto"
          } rounded-xl border border-primary/25 bg-card p-3.5 text-xs shadow-xs`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Sparkles size={13.5} className="shrink-0 text-primary" aria-hidden="true" />
              <span className="font-semibold text-foreground">
                {t("closedLoop.readingBriefTitle", { page })}
              </span>
              {brief?.vision_used && (
                <span className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-[10px] font-medium text-primary">
                  <Eye size={10.5} aria-hidden="true" />
                  <span>{t("closedLoop.readingBriefVisionBadge")}</span>
                </span>
              )}
              {brief?.is_offline_fallback && (
                <span
                  data-testid="reading-brief-offline-badge"
                  className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-800 dark:text-amber-200"
                >
                  <WifiOff size={10.5} aria-hidden="true" />
                  <span>{t("closedLoop.readingBriefOfflineBadge")}</span>
                </span>
              )}
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={loading || gateSubmitting}
                onClick={() => void loadBrief()}
                className="inline-flex items-center gap-1 rounded-md border border-border px-2 py-0.5 text-[11px] text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-45"
              >
                <RefreshCw size={11} aria-hidden="true" />
                <span>{t("closedLoop.readingBriefRefresh")}</span>
              </button>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="inline-flex items-center gap-1 rounded-md border border-border px-2 py-0.5 text-[11px] text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <ChevronUp size={11} aria-hidden="true" />
                <span>{t("closedLoop.readingBriefClose")}</span>
              </button>
            </div>
          </div>

          {loading ? (
            <div className="flex items-center gap-2 py-3 text-muted-foreground">
              <Loader2 size={14} className="animate-spin text-primary" aria-hidden="true" />
              <span>{t("closedLoop.readingBriefLoading")}</span>
            </div>
          ) : error ? (
            <p role="alert" className="text-destructive">
              {error}
            </p>
          ) : brief ? (
            <div className="space-y-3">
              {/* 1. 3-Sentence Conceptual Backbone */}
              <div>
                <p className="mb-1 text-[11px] font-semibold text-muted-foreground">
                  {t("closedLoop.readingBriefSkeletonLabel")}
                </p>
                <ol className="space-y-1 pl-4 text-foreground list-decimal">
                  {brief.skeleton.map((line, idx) => (
                    <li key={idx} className="leading-relaxed">
                      <Markdown
                        variant="compact"
                        allowHtml={false}
                        className="inline [&_p]:inline"
                        content={line}
                      />
                    </li>
                  ))}
                </ol>
              </div>

              {/* 2. Core Formula & Domain Boundary */}
              <div className="rounded-lg border border-primary/25 bg-primary/[0.05] px-3 py-2">
                <p className="mb-1 text-[11px] font-semibold text-primary">
                  {t("closedLoop.readingBriefFormulaLabel")}
                </p>
                <div className="leading-relaxed text-foreground">
                  <Markdown
                    variant="compact"
                    allowHtml={false}
                    className="[&_p]:mb-0"
                    content={brief.core_formula_and_boundary}
                  />
                </div>
              </div>

              {/* 2.5 ScholarPhi Cross-Page Symbol Notes */}
              {brief.page_symbols && brief.page_symbols.length > 0 && (
                <div
                  data-testid="reading-brief-symbols"
                  className="rounded-lg border border-border/80 bg-secondary/25 px-3 py-2"
                >
                  <p className="mb-1.5 inline-flex items-center gap-1 text-[11px] font-semibold text-foreground">
                    <Sigma size={12} className="text-primary" aria-hidden="true" />
                    <span>{t("closedLoop.readingBriefSymbolsLabel")}</span>
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {brief.page_symbols.map((sym, idx) => {
                      const isTerm = sym.kind === "term";
                      const symbolText = isTerm
                        ? sym.symbol
                        : sym.symbol.includes("$")
                          ? sym.symbol
                          : `$${sym.symbol}$`;
                      return (
                        <span
                          key={`${sym.symbol}-${idx}`}
                          className="inline-flex max-w-full flex-wrap items-baseline gap-1.5 rounded-md border border-border bg-card px-2 py-1 text-[11.5px]"
                        >
                          <span className="shrink-0 font-semibold text-primary">
                            <InlineMathText text={symbolText} inlineDisplayMath />
                          </span>
                          <span className="min-w-0 text-muted-foreground">
                            <InlineMathText text={sym.definition} inlineDisplayMath />
                          </span>
                          <span className="shrink-0 font-mono text-[10.5px] tabular-nums text-primary/80">
                            {`p.${sym.first_locator}`}
                          </span>
                        </span>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* 3. Killer Counterexample */}
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/[0.06] px-3 py-2">
                <p className="mb-1 inline-flex items-center gap-1 text-[11px] font-semibold text-amber-800 dark:text-amber-200">
                  <AlertTriangle size={12} aria-hidden="true" />
                  <span>{t("closedLoop.readingBriefCounterexampleLabel")}</span>
                </p>
                <div className="leading-relaxed text-foreground">
                  <Markdown
                    variant="compact"
                    allowHtml={false}
                    className="[&_p]:mb-0"
                    content={brief.killer_counterexample}
                  />
                </div>
              </div>

              {/* 4. Orbit-Style Embedded Mastery Gate */}
              {gate && (
                <div
                  data-testid="reading-brief-gate"
                  className="space-y-2 rounded-lg border border-border bg-secondary/35 p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="font-semibold text-foreground">
                      {t("closedLoop.readingBriefGateTitle")}
                    </span>
                    {gate.blindspot_tag &&
                      (!isClozeGate ||
                        gateAnswered ||
                        normalizeCloze(gate.blindspot_tag) !== normalizeCloze(expectedCloze)) && (
                      <span className="rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
                        <InlineMathText text={gate.blindspot_tag} inlineDisplayMath />
                      </span>
                    )}
                  </div>
                  <div className="font-medium leading-relaxed text-foreground">
                    <Markdown
                      variant="compact"
                      allowHtml={false}
                      className="[&_p]:mb-0"
                      content={gate.question}
                    />
                  </div>
                  {isClozeGate ? (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (!gateAnswered && clozeInput.trim()) {
                          void submitGateAnswer(clozeInput);
                        }
                      }}
                      className="space-y-2"
                    >
                      <MathRecallField
                        testId="reading-brief-cloze-input"
                        value={clozeInput}
                        disabled={gateAnswered || gateSubmitting}
                        onChange={setClozeInput}
                        onSubmit={() => {
                          if (!gateAnswered && clozeInput.trim()) {
                            void submitGateAnswer(clozeInput);
                          }
                        }}
                        placeholder={gate.prompt_hint || t("closedLoop.clozeInputPlaceholder")}
                      />
                      <div className="flex justify-end">
                        <button
                          type="submit"
                          data-testid="reading-brief-cloze-submit"
                          disabled={gateAnswered || gateSubmitting || !clozeInput.trim()}
                          className="shrink-0 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-95 disabled:opacity-45"
                        >
                          {t("closedLoop.clozeSubmitBtn")}
                        </button>
                      </div>
                    </form>
                  ) : (
                    <div className="grid gap-1.5">
                      {optionEntries.map(([key, text]) => {
                        const picked = selectedChoice === key;
                        const isTarget = key.toUpperCase() === gate.correct_answer.toUpperCase();
                        const style =
                          selectedChoice === null
                            ? "border-border bg-card hover:border-primary/40 hover:bg-primary/[0.04]"
                            : isTarget
                              ? "border-emerald-500/50 bg-emerald-500/10 text-emerald-900 dark:text-emerald-100"
                              : picked
                                ? "border-destructive/50 bg-destructive/10 text-destructive"
                                : "border-border/60 bg-card/60 opacity-65";
                        return (
                          <button
                            key={key}
                            type="button"
                            disabled={selectedChoice !== null || gateSubmitting}
                            data-testid={`reading-brief-option-${key}`}
                            onClick={() => void submitGateAnswer(key, key)}
                            className={`flex items-start gap-2 rounded-lg border px-2.5 py-1.5 text-left transition-colors ${style}`}
                          >
                            <span className="shrink-0 font-semibold">{key}.</span>
                            <span className="min-w-0 flex-1">
                              <Markdown
                                variant="compact"
                                allowHtml={false}
                                className="inline [&_p]:inline"
                                content={text}
                              />
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                  {gateAnswered && (
                    <div
                      data-testid="reading-brief-gate-verdict"
                      className={`space-y-2 rounded-lg border px-2.5 py-2 ${
                        gatePassed
                          ? "border-emerald-500/35 bg-emerald-500/10"
                          : "border-destructive/35 bg-destructive/10"
                      }`}
                    >
                      <p className="flex items-center gap-1.5 font-semibold text-foreground">
                        <CheckCircle2
                          size={13}
                          className={gatePassed ? "text-emerald-600" : "text-destructive"}
                          aria-hidden="true"
                        />
                        <span>
                          {gatePassed ? (
                            gateCommitResult?.pending_confirmation
                              ? t("closedLoop.pendingConfirmationPass")
                              : t("closedLoop.readingBriefGatePass")
                          ) : (
                            <InlineMathText
                              text={t("closedLoop.readingBriefGateFail", {
                                answer:
                                  gateCommitResult?.correct_answer ||
                                  (isClozeGate ? expectedCloze : gate.correct_answer),
                              })}
                              inlineDisplayMath
                            />
                          )}
                        </span>
                      </p>
                      {gateCommitResult && gateCommitResult.entry_id > 0 && (
                        <p
                          data-testid="reading-brief-evidence-recorded"
                          className="text-[11px] font-medium text-primary"
                        >
                          {gateCommitResult.pending_confirmation
                            ? t("closedLoop.pendingConfirmationBadge")
                            : t("closedLoop.evidenceRecordedBadge")}
                        </p>
                      )}
                      <div className="leading-relaxed text-muted-foreground">
                        <Markdown
                          variant="compact"
                          allowHtml={false}
                          className="[&_p]:mb-0"
                          content={gate.explanation}
                        />
                      </div>
                      {gatePassed && unitSync && (
                        <p
                          data-testid="reading-unit-checkpoint-synced"
                          className="inline-flex items-center gap-1 rounded-md border border-emerald-500/35 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300"
                        >
                          <CheckCircle2 size={11.5} aria-hidden="true" />
                          <span>
                            {unitSync.next_kp_name
                              ? t("closedLoop.readingUnitSyncedNext", {
                                  next: unitSync.next_kp_name,
                                })
                              : t("closedLoop.readingUnitSyncedDone")}
                          </span>
                        </p>
                      )}
                      {!gatePassed && (
                        <div>
                          {captured ? (
                            <span
                              data-testid="reading-brief-captured-badge"
                              className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 dark:text-emerald-300"
                            >
                              <CheckCircle2 size={12} aria-hidden="true" />
                              <span>{t("closedLoop.readingBriefCaptured")}</span>
                            </span>
                          ) : (
                            <button
                              type="button"
                              data-testid="reading-brief-capture-btn"
                              disabled={capturing}
                              onClick={() => void handleCaptureGateMiss()}
                              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-2.5 py-1 text-[11px] font-semibold text-primary-foreground hover:opacity-95 disabled:opacity-50"
                            >
                              {capturing ? (
                                <Loader2 size={11} className="animate-spin" aria-hidden="true" />
                              ) : (
                                <BookmarkPlus size={11.5} aria-hidden="true" />
                              )}
                              <span>{t("closedLoop.readingBriefCaptureBtn")}</span>
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : null}
        </section>
      )}
    </>
  );
}
