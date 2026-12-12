"use client";

import { useCallback, useEffect, useMemo, useRef, useSyncExternalStore } from "react";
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
  FileText,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { MathRecallField } from "@/components/common/math/MathRecallField";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import dynamic from "next/dynamic";
import { PageExcerpt, MarginNotes } from "./ReaderMargin";
import { createBriefSession, type BriefSession } from "./brief-session";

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
} from "@/lib/closed-loop-api";

export interface ReadingActiveBriefCardProps {
  materialId: string;
  materialTitle?: string;
  locator: number;
  /** Render as a full-height companion tab instead of a top-pinned compact bar. */
  fullHeightTab?: boolean;
  session?: BriefSession;
  offline?: boolean;
  revision?: number;
  isSection?: boolean;
  /** Round 72 D6: auto-generate the page brief & mastery gate on mount (e.g. from section-end checkpoint). */
  autoTrigger?: boolean;
  onAutoTriggered?: () => void;
  onJumpToLocator?: (locator: number) => void;
  onStartDrill?: (locator: number) => void;
}

export function ReadingActiveBriefCard({
  materialId,
  materialTitle = "",
  session,
  revision = 0,
  offline = false,
  isSection = false,
  locator,
  fullHeightTab = false,
  autoTrigger = false,
  onAutoTriggered,
  onJumpToLocator,
  onStartDrill,
}: ReadingActiveBriefCardProps) {
  const { i18n } = useTranslation();
  const localSession = useMemo(() => createBriefSession(), []);
  if (!materialId) return null;
  const page = Math.max(1, Math.floor(locator || 1));
  const workspaceId = activeWorkspaceId();
  const identity = JSON.stringify([workspaceId, materialId, revision, page, i18n?.language || "zh"]);
  return (
    <div
      className={
        fullHeightTab
          ? "min-h-0 flex-1 overflow-y-auto px-4 py-3 [scrollbar-gutter:stable]"
          : "flex min-w-0 flex-1 flex-col px-5 pt-6 pb-2"
      }
    >
      <ReadingPageBrief
        key={identity}
        identity={identity}
        session={session ?? localSession}
        showMargin={Boolean(session)}
        offline={offline}
        isSection={isSection}
        materialId={materialId}
        materialTitle={materialTitle}
        page={page}
        workspaceId={workspaceId}
        fullHeightTab={fullHeightTab}
        autoTrigger={autoTrigger}
        onAutoTriggered={onAutoTriggered}
        onStartDrill={onStartDrill}
      />
      {session && (
        <MarginNotes key={"notes-" + identity} materialId={materialId} page={page}
          identity={identity} isSection={isSection} session={session} />
      )}
      <div className="mt-auto pt-6">
        <GoalGradedRoadmapPanel
          key={JSON.stringify([workspaceId, materialId, "goal"])}
          materialId={materialId}
          materialTitle={materialTitle}
          currentLocator={page}
          onJumpToLocator={onJumpToLocator}
        />
      </div>
    </div>
  );
}

function ReadingPageBrief({
  session,
  offline,
  showMargin,
  identity,
  isSection,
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
  session: BriefSession;
  offline: boolean;
  showMargin: boolean;
  identity: string;
  isSection: boolean;
  page: number;
  workspaceId: string;
  fullHeightTab?: boolean;
  autoTrigger?: boolean;
  onAutoTriggered?: () => void;
  onStartDrill?: (locator: number) => void;
}) {
  const { t, i18n } = useTranslation();
  const entry = useMemo(() => session(identity), [identity, session]);
  const { open, loading, error, brief, selectedChoice, clozeInput, clozeSubmitted,
    gateSubmitting, gateCommitResult, capturing, captured, unitSync, syncFailed, captureFailed,
  } = useSyncExternalStore(entry.subscribe, entry.read, entry.read);
  const didAutoTriggerRef = useRef(false);

  const loadBrief = useCallback(async () => {
    const current = entry.read();
    if (current.loading || current.gateSubmitting || current.capturing) return;
    entry.start();
    try {
      const result = await generateReadingActiveBrief({
        material_id: materialId,
        locator: page,
        language: i18n?.language || "zh",
      });
      if (result.material_id !== materialId || result.locator !== page) {
        entry.update({ error: t("reader.guide.noAnswer"), loading: false });
        return;
      }
      entry.update({ brief: result, loading: false });
    } catch (err) {
      entry.update({ error: err instanceof Error ? err.message : String(err), loading: false });
    }
  }, [entry, i18n?.language, materialId, page, t]);

  useEffect(() => {
    if (!autoTrigger || didAutoTriggerRef.current) return;
    didAutoTriggerRef.current = true;
    onAutoTriggered?.();
    if (brief || loading) entry.update({ open: true });
    else void loadBrief();
  }, [autoTrigger, brief, entry, loadBrief, loading, onAutoTriggered]);

  async function submitGateAnswer(rawAnswer: string, choiceKey?: string) {
    const gq = brief?.gate_question;
    if (!brief || !gq || entry.read().gateSubmitting || entry.read().clozeSubmitted) return;
    if (choiceKey) entry.update({ selectedChoice: choiceKey });
    if (!gq.check_id) {
      entry.update({ clozeSubmitted: true });
      return;
    }
    entry.update({ gateSubmitting: true });
    try {
      const res = await commitMicroCheck({
        check_id: gq.check_id,
        user_answer: rawAnswer.trim(),
        session_title: materialTitle || brief.material_title,
        language: i18n?.language || "zh",
      });
      entry.update({ gateCommitResult: res });
      entry.update({ clozeSubmitted: true });
      if (!res.is_correct && res.entry_id > 0) {
        entry.update({ captured: true });
      }
      if (res.is_correct && !res.pending_confirmation && res.entry_id > 0) {
        const checkpoint = await completeReadingUnitCheckpoint({
          check_id: gq.check_id,
          material_id: brief.material_id,
          locator: brief.locator,
          language: i18n?.language || "zh",
        }, workspaceId).catch(() => null);
        if (checkpoint?.mastered) entry.update({ unitSync: checkpoint });
      }
    } catch {
      // Local comparison is still useful, but must not look like a saved result.
      entry.update({ clozeSubmitted: true, syncFailed: true });
    } finally {
      entry.update({ gateSubmitting: false });
    }
  }

  async function handleCaptureGateMiss() {
    if (!brief || capturing || captured) return;
    entry.update({ capturing: true, captureFailed: false });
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
      entry.update({ captured: true });
    } catch {
      entry.update({ captureFailed: true });
    } finally {
      entry.update({ capturing: false });
    }
  }

  const showBrief = () => {
    if (brief || loading) entry.update({ open: true });
    else void loadBrief();
  };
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
    gateCommitResult !== null || clozeSubmitted;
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
        <div>
          {showMargin && <PageExcerpt materialId={materialId} page={page} isSection={isSection} />}
          <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1">
          <button
            type="button"
            data-testid="reading-active-brief-trigger"
            onClick={showBrief}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-secondary px-3.5 py-2 text-sm font-medium text-primary hover:bg-primary/10"
          >
            <BookOpenCheck size={16} className="shrink-0" aria-hidden />
            {brief ? t("reader.margin.reopen") : offline ? t("reader.margin.recall")
              : isSection ? t("reader.guide.explainSection") : t("reader.guide.open")}
          </button>
          {!offline && <button
            type="button"
            data-testid="reading-unit-checkpoint-btn"
            onClick={() => {
              if (onStartDrill) {
                onStartDrill(page);
              } else {
                showBrief();
              }
            }}
            className="inline-flex min-h-11 shrink-0 items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm font-medium text-foreground hover:bg-secondary"
          >
            <CheckCircle2 size={16} className="text-muted-foreground" aria-hidden />
            <span>{t("reader.guide.practice")}</span>
          </button>}
          </div>
        </div>
      ) : (
        <section
          data-testid="reading-active-brief-card"
          className={`${
            fullHeightTab ? "space-y-4" : "space-y-3"
          } min-w-0 text-sm leading-relaxed`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {!brief?.is_offline_fallback && (
                <span className="font-semibold text-foreground">
                  {t(isSection ? "reader.guide.unit" : "reader.guide.page", { page })}
                </span>
              )}
              {brief?.vision_used && !brief.is_offline_fallback && (
                <span className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
                  <Eye size={10.5} aria-hidden="true" />
                  <span>{t("closedLoop.readingBriefVisionBadge")}</span>
                </span>
              )}
              {brief?.is_offline_fallback && (
                <span
                  data-testid="reading-brief-offline-badge"
                  className="inline-flex items-center gap-1 rounded-full bg-secondary px-2 py-0.5 text-xs font-medium text-foreground"
                >
                  <FileText size={13} aria-hidden="true" />
                  <span>{t("reader.guide.extract")}</span>
                </span>
              )}
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={loading || gateSubmitting || capturing}
                onClick={() => void loadBrief()}
                className="inline-flex min-h-11 items-center gap-1 rounded-md px-2 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-45"
              >
                <RefreshCw size={11} aria-hidden="true" />
                <span>{t("closedLoop.readingBriefRefresh")}</span>
              </button>
              <button
                type="button"
                onClick={() => entry.update({ open: false })}
                className="inline-flex min-h-11 items-center gap-1 rounded-md px-2 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <ChevronUp size={11} aria-hidden="true" />
                <span>{t("closedLoop.readingBriefClose")}</span>
              </button>
            </div>
          </div>

          {loading ? (
            <div className="flex items-center gap-2 py-3 text-muted-foreground">
              <Loader2 size={14} className="animate-spin motion-reduce:animate-none text-primary" aria-hidden="true" />
              <span>{t("reader.guide.loading")}</span>
            </div>
          ) : error ? (
            <p role="alert" className="text-destructive">
              {error}
            </p>
          ) : brief ? (
            <div className="space-y-3">
              {brief.is_offline_fallback ? (
                <div className="space-y-2">
                  <blockquote className="border-l-2 border-primary pl-3">
                    {Array.from(new Set(brief.skeleton.map(line =>
                      line.replace(/^(?:【原文句 \d+】|Excerpt \d+:\s*)/, "").trim(),
                    ))).filter(Boolean).map(line => (
                      <Markdown key={line} variant="compact" allowHtml={false} content={line} />
                    ))}
                  </blockquote>
                  <p className="text-xs leading-relaxed text-muted-foreground">
                    {t("reader.guide.textOnly")}
                  </p>
                </div>
              ) : (
                <>
                  {/* 1. 3-Sentence Conceptual Backbone */}
                  <div>
                    <p className="mb-1 text-xs font-semibold text-muted-foreground">
                      {t("reader.guide.summary")}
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
                  <div className="border-l-2 border-primary pl-3">
                    <p className="mb-1 text-xs font-semibold text-primary">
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
                </>
              )}

              {/* 2.5 ScholarPhi Cross-Page Symbol Notes */}
              {brief.page_symbols && brief.page_symbols.length > 0 && (
                <div
                  data-testid="reading-brief-symbols"
                  className="rounded-lg border border-border/80 bg-secondary/25 px-3 py-2"
                >
                  <p className="mb-1.5 inline-flex items-center gap-1 text-xs font-semibold text-foreground">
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
                          className="inline-flex max-w-full flex-wrap items-baseline gap-1.5 rounded-md border border-border bg-card px-2 py-1 text-xs"
                        >
                          <span className="shrink-0 font-semibold text-primary">
                            <InlineMathText text={symbolText} inlineDisplayMath />
                          </span>
                          <span className="min-w-0 text-muted-foreground">
                            <InlineMathText text={sym.definition} inlineDisplayMath />
                          </span>
                          <span className="shrink-0 font-mono text-xs tabular-nums text-primary">
                            {`p.${sym.first_locator}`}
                          </span>
                        </span>
                      );
                    })}
                  </div>
                </div>
              )}

              {!brief.is_offline_fallback && (
                <div className="rounded-lg border border-border bg-secondary/40 px-3 py-2">
                  <p className="mb-1 inline-flex items-center gap-1 text-xs font-semibold text-foreground">
                    <AlertTriangle size={12} aria-hidden="true" />
                    <span>{t("reader.guide.counterexample")}</span>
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
              )}

              {/* 4. Orbit-Style Embedded Mastery Gate */}
              {gate && (
                <div
                  data-testid="reading-brief-gate"
                  className="space-y-2 border-t border-border pt-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="font-semibold text-foreground">
                      {t("reader.guide.question")}
                    </span>
                    {!brief.is_offline_fallback && gate.blindspot_tag &&
                      (!isClozeGate ||
                        gateAnswered ||
                        normalizeCloze(gate.blindspot_tag) !== normalizeCloze(expectedCloze)) && (
                      <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium text-muted-foreground">
                        <InlineMathText text={gate.blindspot_tag} inlineDisplayMath />
                      </span>
                    )}
                  </div>
                  <div className="font-medium leading-relaxed text-foreground">
                    <Markdown
                      variant="compact"
                      allowHtml={false}
                      className="[&_p]:mb-0"
                      content={brief.is_offline_fallback ? gate.question.replace(/^【离线原文挖空核验】/, "") : gate.question}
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
                        onChange={value => entry.update({ clozeInput: value })}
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
                          className="min-h-11 shrink-0 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-95 disabled:opacity-45"
                        >
                          {t("reader.guide.check")}
                        </button>
                      </div>
                    </form>
                  ) : (
                    <div className="grid gap-1.5">
                      {optionEntries.map(([key, text]) => {
                        const picked = selectedChoice === key;
                        const isTarget = key.toUpperCase() === gate.correct_answer.toUpperCase();
                        const style =
                          !gateAnswered
                            ? "border-border bg-card hover:border-primary/40 hover:bg-primary/[0.04]"
                            : isTarget
                              ? "border-success/50 bg-success/10 text-foreground"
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
                            className={`flex min-h-11 items-start gap-2 rounded-lg border px-2.5 py-2 text-left transition-colors ${style}`}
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
                          ? "border-success/35 bg-success/10"
                          : "border-destructive/35 bg-destructive/10"
                      }`}
                    >
                      <p className="flex items-center gap-1.5 font-semibold text-foreground">
                        <CheckCircle2
                          size={13}
                          className={gatePassed ? "text-success" : "text-destructive"}
                          aria-hidden="true"
                        />
                        <span>
                          {gatePassed ? (
                            gateCommitResult?.pending_confirmation
                              ? t("closedLoop.pendingConfirmationPass")
                              : t("reader.guide.correct")
                          ) : (
                            <InlineMathText
                              text={t("reader.guide.compare", {
                                answer:
                                  gateCommitResult?.correct_answer ||
                                  (isClozeGate ? expectedCloze : gate.correct_answer),
                              })}
                              inlineDisplayMath
                            />
                          )}
                        </span>
                      </p>
                      {syncFailed && <p role="alert">{t("reader.guide.unsynced")}</p>}
                      {captureFailed && <p role="alert">{t("reader.guide.captureFailed")}</p>}
                      {gateCommitResult && gateCommitResult.entry_id > 0 && (
                        <p
                          data-testid="reading-brief-evidence-recorded"
                          className="text-xs font-medium text-primary"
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
                          className="inline-flex items-center gap-1 rounded-md border border-success/35 bg-success/10 px-2 py-0.5 text-xs font-medium text-success"
                        >
                          <CheckCircle2 size={11.5} aria-hidden="true" />
                          <span>
                            {unitSync.next_kp_name
                              ? t("reader.guide.next", {
                                  next: unitSync.next_kp_name,
                                })
                              : t("reader.guide.done")}
                          </span>
                        </p>
                      )}
                      {!gatePassed && (
                        <div>
                          {captured ? (
                            <span
                              data-testid="reading-brief-captured-badge"
                              className="inline-flex items-center gap-1 text-xs font-medium text-success"
                            >
                              <CheckCircle2 size={12} aria-hidden="true" />
                              <span>{t("reader.guide.saved")}</span>
                            </span>
                          ) : (
                            <button
                              type="button"
                              data-testid="reading-brief-capture-btn"
                              disabled={capturing}
                              onClick={() => void handleCaptureGateMiss()}
                              className="inline-flex min-h-11 items-center gap-1.5 rounded-lg bg-primary px-2.5 py-1 text-xs font-semibold text-primary-foreground hover:opacity-95 disabled:opacity-50"
                            >
                              {capturing ? (
                                <Loader2 size={11} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                              ) : (
                                <BookmarkPlus size={11.5} aria-hidden="true" />
                              )}
                              <span>{t("reader.guide.save")}</span>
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
