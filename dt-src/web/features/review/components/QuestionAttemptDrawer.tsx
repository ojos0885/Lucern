"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ExternalLink,
  ImageIcon,
  Loader2,
  MessageSquare,
  PauseCircle,
  Play,
  RotateCcw,
  Sparkles,
  Tag,
  X,
  XCircle,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { ScratchpadStepAuditCard } from "@/features/pedagogy/components/ScratchpadStepAuditCard";
import { isImeComposing } from "@/lib/ime";
import { updateNotebookEntry } from "@/lib/notebook-api";
import {
  requestIsomorphicVariant,
  suspendPracticeCard,
  type IsomorphicVariantResponse,
} from "@/lib/practice-api";
import { optionIsAnswer } from "@/lib/question-bank-answers";
import { filterChoiceOptionEntries } from "@/lib/practice-source-clean";
import { scopedUrl } from "@/lib/workspace-scope";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import {
  getQuestionAttemptArchive,
  type QuestionAttemptArchiveResponse,
} from "../transport/review-workbench-api";

const TaxonomyKcPicker = dynamic(
  () => import("./TaxonomyKcPicker").then((m) => m.TaxonomyKcPicker),
  { ssr: false },
);

export interface QuestionAttemptDrawerProps {
  entryId: number | null;
  workspaceId?: string;
  onClose: () => void;
  onRedoQuestion?: (entryId: number, cramOnly?: boolean) => void;
  onChanged?: () => void;
}

function formatDurationMs(ms: number | null): string {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms <= 0) return "—";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  const sec = Math.round(ms / 1000);
  if (sec < 60) return `${sec}s`;
  const min = Math.floor(sec / 60);
  const rem = sec % 60;
  return `${min}m ${rem}s`;
}

export function QuestionAttemptDrawer({
  entryId,
  workspaceId,
  onClose,
  onRedoQuestion,
  onChanged,
}: QuestionAttemptDrawerProps) {
  const { t, i18n } = useTranslation();
  const [data, setData] = useState<QuestionAttemptArchiveResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [pickerOpen, setPickerOpen] = useState(false);
  const [zoomImageUrl, setZoomImageUrl] = useState<string | null>(null);
  const [suspendBusy, setSuspendBusy] = useState(false);
  const [resolveBusy, setResolveBusy] = useState(false);
  const [variantBusy, setVariantBusy] = useState(false);
  const [variant, setVariant] = useState<IsomorphicVariantResponse | null>(null);
  const [actionNotice, setActionNotice] = useState("");

  const loadArchive = useCallback(async () => {
    if (!entryId) return false;
    setLoading(true);
    setError("");
    try {
      const res = await getQuestionAttemptArchive(entryId, workspaceId);
      setData(res);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      return false;
    } finally {
      setLoading(false);
    }
  }, [entryId, workspaceId]);

  useEffect(() => {
    setVariant(null);
    setActionNotice("");
    setPickerOpen(false);
    setZoomImageUrl(null);
    if (!entryId) {
      setData(null);
      return;
    }
    void loadArchive();
  }, [entryId, loadArchive]);

  useEffect(() => {
    if (!entryId) return;
    const onKey = (event: KeyboardEvent) => {
      if (isImeComposing(event)) return;
      if (event.key === "Escape") {
        if (zoomImageUrl) {
          setZoomImageUrl(null);
          return;
        }
        if (pickerOpen) {
          setPickerOpen(false);
          return;
        }
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [entryId, onClose, pickerOpen, zoomImageUrl]);

  if (!entryId) return null;

  const entry = data?.entry;
  const state = data?.review_state;
  const attempts = data?.attempts ?? [];
  const optionEntries = filterChoiceOptionEntries(entry?.options as Record<string, unknown> | undefined);
  const hasOptions = optionEntries.length > 0;
  const entryUserAnswer = (entry as { user_answer?: string } | undefined)?.user_answer || "";
  const effectiveUserAnswer =
    entryUserAnswer || attempts[attempts.length - 1]?.user_answer || "";
  const latestMisconception =
    attempts.find((a) => a.misconception_code)?.misconception_code || "";

  const handleToggleResolved = async () => {
    if (!entry || resolveBusy) return;
    setResolveBusy(true);
    setActionNotice("");
    try {
      const nextResolved = !Boolean(entry.resolved);
      await updateNotebookEntry(entry.id, { resolved: nextResolved });
      setData((prev) =>
        prev
          ? {
              ...prev,
              entry: { ...prev.entry, resolved: nextResolved },
            }
          : prev,
      );
      onChanged?.();
      const reloaded = await loadArchive();
      if (reloaded) {
        setActionNotice(nextResolved ? t("Mark Resolved") : t("Reopen Review"));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setResolveBusy(false);
    }
  };

  const handleToggleSuspend = async () => {
    if (!entry || suspendBusy) return;
    setSuspendBusy(true);
    setActionNotice("");
    try {
      const nextSuspended = !Boolean(state?.suspended);
      await suspendPracticeCard(entry.id, nextSuspended, workspaceId);
      setData((prev) =>
        prev && prev.review_state
          ? {
              ...prev,
              review_state: { ...prev.review_state, suspended: nextSuspended },
            }
          : prev,
      );
      onChanged?.();
      const reloaded = await loadArchive();
      if (reloaded) {
        setActionNotice(
          nextSuspended
            ? t("reviewWorkbench.drawer.cardSuspendedNotice")
            : t("reviewWorkbench.drawer.cardResumedNotice"),
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSuspendBusy(false);
    }
  };

  const handleGenerateVariant = async () => {
    if (!entry || variantBusy) return;
    setVariantBusy(true);
    setActionNotice("");
    try {
      const res = await requestIsomorphicVariant(
        entry.id,
        {
          ...(latestMisconception ? { misconception_code: latestMisconception } : {}),
          language: i18n.language || "zh",
        },
        workspaceId,
      );
      setVariant(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setVariantBusy(false);
    }
  };

  const tutorHref = entry?.session_id
    ? scopedUrl(`/chat/${encodeURIComponent(entry.session_id)}?entry=${entry.id}`, workspaceId)
    : scopedUrl(`/chat?entry=${entry?.id ?? entryId}`, workspaceId);

  return (
    <div
      data-testid="question-attempt-drawer"
      role="complementary"
      aria-label={t("reviewWorkbench.drawer.title")}
      className="fixed inset-0 z-modal flex justify-end"
    >
      <div
        className="fixed inset-0 bg-[var(--overlay)]"
        aria-hidden="true"
        onClick={onClose}
      />

      <div className="relative z-10 flex h-full w-full max-w-2xl flex-col border-l border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] shadow-[var(--shadow-raised)]">
        <header className="flex items-start justify-between gap-3 border-b border-[var(--border)] px-5 py-4">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="relative flex flex-wrap items-center gap-1.5 text-[12.5px] text-[var(--muted-foreground)]">
              <button
                type="button"
                data-testid="drawer-taxonomy-trigger"
                onClick={() => setPickerOpen((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)]"
              >
                <Tag size={12} className="text-[var(--primary)]" aria-hidden="true" />
                <span>
                  {[entry?.subject_name, entry?.module_name, entry?.kc_label || entry?.knowledge_point_id]
                    .filter(Boolean)
                    .join(" · ") || t("kcRetag.untagged")}
                </span>
              </button>
              {pickerOpen && entry && (
                <div className="absolute left-0 top-full z-30 mt-1.5">
                  <TaxonomyKcPicker
                    entryId={entry.id}
                    initialGradeBand={entry.grade_band}
                    initialSubjectId={entry.subject_id}
                    initialModuleId={entry.module_id}
                    initialKcId={entry.knowledge_point_id}
                    initialKcLabel={entry.kc_label || entry.knowledge_point_id}
                    workspaceId={workspaceId}
                    onSaved={async () => {
                      await loadArchive();
                      onChanged?.();
                    }}
                    onClose={() => setPickerOpen(false)}
                  />
                </div>
              )}
            </div>
            <h2 className="text-[14px] font-semibold text-[var(--foreground)]">
              {t("reviewWorkbench.drawer.title")}
            </h2>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label={t("Close")}
            className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-[var(--dt-radius-md)] text-[var(--muted-foreground)] transition-colors hover:bg-muted hover:text-[var(--foreground)]"
          >
            <X size={18} />
          </button>
        </header>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-5 py-4">
          {loading && !data ? (
            <div className="flex items-center justify-center py-12 text-[13px] text-[var(--muted-foreground)]">
              <Loader2 size={18} className="mr-2 animate-spin" />
              <span>{t("Loading…")}</span>
            </div>
          ) : null}

          {error ? (
            <SemanticCallout tone="danger">{error}</SemanticCallout>
          ) : null}

          {actionNotice ? (
            <SemanticCallout tone="success">{actionNotice}</SemanticCallout>
          ) : null}

          {entry && (
            <>
              <section className="space-y-3 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-4">
                <div className="text-[14px] leading-relaxed text-[var(--foreground)]">
                  <MarkdownRenderer
                    content={entry.question}
                    variant="prose"
                    enableMath
                    allowHtml={false}
                  />
                </div>

                {hasOptions && (
                  <ul className="space-y-1.5 text-[13px]">
                    {optionEntries.map(([optKey, optText]) => {
                      const isCorrectOption = optionIsAnswer(
                        optKey,
                        optText,
                        entry.correct_answer || "",
                      );
                      const isUserOption = optionIsAnswer(
                        optKey,
                        optText,
                        effectiveUserAnswer,
                      );
                      const isWrongOption = isUserOption && !isCorrectOption;
                      return (
                        <li
                          key={optKey}
                          className={`flex items-start gap-2 rounded-[var(--dt-radius-sm)] border px-3 py-1.5 ${
                            isCorrectOption
                              ? "border-success/30 bg-success-surface"
                              : isWrongOption
                                ? "border-destructive/30 bg-destructive/10"
                                : "border-[var(--border)] bg-[var(--card)]"
                          }`}
                        >
                          <span
                            className={`font-semibold ${
                              isCorrectOption
                                ? "text-[var(--success)]"
                                : isWrongOption
                                  ? "text-[var(--danger-text)]"
                                  : "text-[var(--muted-foreground)]"
                            }`}
                          >
                            {`${optKey}.`}
                          </span>
                          <span className="min-w-0 flex-1">
                            <InlineMathText text={optText} inlineDisplayMath />
                          </span>
                          {isCorrectOption && (
                            <span className="shrink-0 text-[12.5px] font-medium text-[var(--success)]">
                              {`✓ ${t("Correct")}`}
                            </span>
                          )}
                          {isWrongOption && (
                            <span className="shrink-0 text-[12.5px] font-medium text-[var(--danger-text)]">
                              {`✗ ${t("Your pick")}`}
                            </span>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}

                <details open className="border-t border-[var(--border)] pt-2.5 text-[13px]">
                  <summary className="cursor-pointer font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
                    {t("reviewWorkbench.drawer.referenceAndExplanation")}
                  </summary>
                  <div className="mt-2 space-y-2">
                    {!hasOptions && effectiveUserAnswer && (
                      <div className="rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[var(--foreground)]">
                        <div className="text-[12.5px] font-semibold text-[var(--muted-foreground)]">
                          {t("Your Answer")}
                        </div>
                        <div className="mt-1">
                          <MarkdownRenderer
                            content={effectiveUserAnswer}
                            variant="prose"
                            enableMath
                            allowHtml={false}
                          />
                        </div>
                      </div>
                    )}
                    <div className="rounded-[var(--dt-radius-sm)] border border-success/30 bg-success-surface px-3 py-2 text-[var(--success-foreground)]">
                      <div className="text-[12.5px] font-semibold">
                        {t("Reference Answer")}
                      </div>
                      <div className="mt-1">
                        <MarkdownRenderer
                          content={entry.correct_answer || "—"}
                          variant="prose"
                          enableMath
                          allowHtml={false}
                        />
                      </div>
                    </div>
                    {entry.explanation && (
                      <div className="rounded-[var(--dt-radius-sm)] border border-info/25 bg-info-surface px-3 py-2 text-[var(--info-foreground)]">
                        <div className="text-[12.5px] font-semibold">
                          {t("Explanation")}
                        </div>
                        <div className="mt-1">
                          <MarkdownRenderer
                            content={entry.explanation}
                            variant="prose"
                            enableMath
                            allowHtml={false}
                          />
                        </div>
                      </div>
                    )}
                  </div>
                </details>

                {(entry.material_title || entry.session_title) && (
                  <div className="flex flex-wrap items-center gap-3 border-t border-[var(--border)] pt-2 text-[12.5px] text-[var(--muted-foreground)]">
                    {entry.material_title && (
                      <span className="inline-flex items-center gap-1">
                        <ExternalLink size={12} aria-hidden="true" />
                        <span>{entry.material_title}</span>
                      </span>
                    )}
                    {entry.session_title && (
                      <span className="inline-flex items-center gap-1">
                        <MessageSquare size={12} aria-hidden="true" />
                        <span>{entry.session_title}</span>
                      </span>
                    )}
                  </div>
                )}
              </section>

              {state && (
                <section
                  aria-label={t("reviewWorkbench.drawer.memoryStateLabel")}
                  className="grid grid-cols-2 gap-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3 text-[12.5px] sm:grid-cols-4"
                >
                  <div>
                    <div className="text-[var(--muted-foreground)]">
                      {t("reviewWorkbench.drawer.retrievability")}
                    </div>
                    <div className="font-semibold tabular-nums">
                      {typeof state.retrievability === "number"
                        ? `${Math.round(state.retrievability * 100)}%`
                        : "—"}
                    </div>
                  </div>
                  <div>
                    <div className="text-[var(--muted-foreground)]">
                      {t("reviewWorkbench.drawer.stability")}
                    </div>
                    <div className="font-semibold tabular-nums">
                      {typeof state.stability === "number"
                        ? `${state.stability.toFixed(1)}d`
                        : "—"}
                    </div>
                  </div>
                  <div>
                    <div className="text-[var(--muted-foreground)]">
                      {t("reviewWorkbench.drawer.lapsesAndReviews")}
                    </div>
                    <div className="font-semibold tabular-nums">
                      {`${state.lapses} / ${state.review_count}`}
                    </div>
                  </div>
                  <div>
                    <div className="text-[var(--muted-foreground)]">
                      {t("reviewWorkbench.drawer.nextDue")}
                    </div>
                    <div className="font-semibold tabular-nums">
                      {state.suspended
                        ? t("reviewWorkbench.drawer.suspendedTag")
                        : state.due_at
                          ? new Date(state.due_at * 1000).toLocaleDateString()
                          : "—"}
                    </div>
                  </div>
                  {state.fire_implicit_credited && (
                    <div className="col-span-full border-t border-[var(--border)] pt-1.5 text-[12.5px] text-[var(--info-foreground)]">
                      {t("reviewWorkbench.drawer.fireImplicitNotice", {
                        count: state.fire_consecutive_implicit ?? 1,
                      })}
                    </div>
                  )}
                </section>
              )}

              {variant && (
                <SemanticCallout
                  tone="info"
                  data-testid="drawer-isomorphic-variant-card"
                  title={t("reviewWorkbench.drawer.variantGeneratedTitle")}
                >
                  <div className="mt-1 text-[13px] text-[var(--foreground)]">
                    <InlineMathText
                      text={
                        (variant as { question?: string }).question ||
                        t("reviewWorkbench.drawer.variantReadyFallback")
                      }
                      inlineDisplayMath
                    />
                  </div>
                </SemanticCallout>
              )}

              <section className="space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
                    {t("reviewWorkbench.drawer.attemptTimelineTitle", {
                      count: attempts.length,
                    })}
                  </h3>
                </div>

                {attempts.length === 0 ? (
                  <p className="rounded-[var(--dt-radius-lg)] border border-dashed border-[var(--border)] px-4 py-6 text-center text-[13px] text-[var(--muted-foreground)]">
                    {t("reviewWorkbench.drawer.noAttemptsYet")}
                  </p>
                ) : (
                  <ol className="space-y-3">
                    {attempts.map((attempt, idx) => (
                      <li
                        key={attempt.attempt_key}
                        data-testid={`drawer-attempt-item-${idx + 1}`}
                        className="space-y-2.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3.5 text-[13px]"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2">
                          <div className="flex items-center gap-2">
                            {attempt.is_correct === true ? (
                              <CheckCircle2
                                size={15}
                                className="shrink-0 text-[var(--success)]"
                                aria-hidden="true"
                              />
                            ) : attempt.is_correct === false ? (
                              <XCircle
                                size={15}
                                className="shrink-0 text-[var(--danger-text)]"
                                aria-hidden="true"
                              />
                            ) : null}
                            <span className="font-semibold tabular-nums">
                              {t("reviewWorkbench.drawer.attemptIndex", {
                                index: attempts.length - idx,
                              })}
                            </span>
                            {attempt.rating && (
                              <span className="text-[12.5px] text-[var(--muted-foreground)]">
                                {`· ${attempt.rating}`}
                              </span>
                            )}
                            {attempt.is_cram && (
                              <span className="text-[12.5px] font-medium text-[var(--warning)]">
                                {`· ${t("reviewWorkbench.history.cramBadge")}`}
                              </span>
                            )}
                            {attempt.cbm_quadrant && (
                              <span className="text-[12.5px] text-[var(--muted-foreground)]">
                                {`· ${t(
                                  `reviewWorkbench.drawer.cbmQuadrant.${attempt.cbm_quadrant}`,
                                  { defaultValue: attempt.cbm_quadrant },
                                )}`}
                              </span>
                            )}
                          </div>
                          <span className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                            {`${formatDurationMs(attempt.response_time_ms)} · ${new Date(
                              attempt.occurred_at * 1000,
                            ).toLocaleString()}`}
                          </span>
                        </div>

                        {attempt.user_answer && (
                          <div className="text-[13px]">
                            <span className="font-medium text-[var(--muted-foreground)]">
                              {`${t("Your Answer")}: `}
                            </span>
                            <InlineMathText text={attempt.user_answer} inlineDisplayMath />
                          </div>
                        )}

                        {attempt.misconception_tag && (
                          <SemanticCallout
                            tone="warning"
                            title={attempt.misconception_tag}
                          >
                            {attempt.misconception_bridge ? (
                              <InlineMathText
                                text={attempt.misconception_bridge}
                                inlineDisplayMath
                              />
                            ) : null}
                          </SemanticCallout>
                        )}

                        {attempt.feedback_summary && (
                          <p className="text-[12.5px] leading-5 text-[var(--foreground-secondary)]">
                            <InlineMathText text={attempt.feedback_summary} inlineDisplayMath />
                          </p>
                        )}

                        {attempt.step_verdicts && attempt.step_verdicts.length > 0 && (
                          <ScratchpadStepAuditCard
                            stepVerdicts={attempt.step_verdicts}
                            earliestErrorStep={attempt.earliest_error_step}
                            bridgeZh={attempt.misconception_bridge || undefined}
                          />
                        )}

                        {attempt.rubric_items && attempt.rubric_items.length > 0 && (
                          <ul className="space-y-1 border-t border-[var(--border)] pt-2 text-[12.5px]">
                            {attempt.rubric_items.map((rub, rIdx) => (
                              <li
                                key={`${rub.criterion}-${rIdx}`}
                                className="flex items-center justify-between gap-2 text-[var(--foreground-secondary)]"
                              >
                                <span className="min-w-0 flex-1 truncate">{rub.criterion}</span>
                                <span className="shrink-0 tabular-nums font-medium">
                                  {`${rub.earned} / ${rub.points}`}
                                </span>
                              </li>
                            ))}
                          </ul>
                        )}

                        {attempt.scratchpad_image_urls &&
                          attempt.scratchpad_image_urls.length > 0 && (
                            <div className="flex flex-wrap gap-2 pt-1">
                              {attempt.scratchpad_image_urls.map((imgUrl, iIdx) => (
                                <button
                                  key={`${imgUrl}-${iIdx}`}
                                  type="button"
                                  onClick={() => setZoomImageUrl(imgUrl)}
                                  className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-[12.5px] text-[var(--foreground)] hover:border-[var(--primary)]"
                                >
                                  <ImageIcon size={13} aria-hidden="true" />
                                  <span>
                                    {t("reviewWorkbench.drawer.viewScratchpadImg", {
                                      index: iIdx + 1,
                                    })}
                                  </span>
                                </button>
                              ))}
                            </div>
                          )}
                      </li>
                    ))}
                  </ol>
                )}
              </section>
            </>
          )}
        </div>

        {entry && (
          <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] bg-[var(--background)] px-5 py-3">
            <div className="flex flex-wrap items-center gap-2">
              {onRedoQuestion && (
                <button
                  type="button"
                  data-testid="drawer-redo-question-btn"
                  onClick={() => onRedoQuestion(entry.id, false)}
                  className="inline-flex min-h-[38px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 py-1.5 text-[13px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                >
                  <Play size={13} aria-hidden="true" />
                  <span>{t("reviewWorkbench.drawer.redoBtn")}</span>
                </button>
              )}
              {onRedoQuestion && (
                <button
                  type="button"
                  data-testid="drawer-redo-cram-btn"
                  onClick={() => onRedoQuestion(entry.id, true)}
                  className="inline-flex min-h-[38px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-muted"
                >
                  <RotateCcw size={13} aria-hidden="true" />
                  <span>{t("reviewWorkbench.drawer.redoCramBtn")}</span>
                </button>
              )}
              <button
                type="button"
                data-testid="drawer-isomorphic-variant-btn"
                disabled={variantBusy}
                onClick={() => void handleGenerateVariant()}
                className="inline-flex min-h-[38px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-muted disabled:opacity-45"
              >
                {variantBusy ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <Sparkles size={13} className="text-[var(--primary)]" />
                )}
                <span>{t("reviewWorkbench.drawer.variantBtn")}</span>
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="drawer-toggle-resolved-btn"
                disabled={resolveBusy}
                onClick={() => void handleToggleResolved()}
                className={`inline-flex min-h-[38px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border px-3 py-1.5 text-[12.5px] font-medium transition-colors disabled:opacity-45 ${
                  entry.resolved
                    ? "border-success/30 bg-success-surface text-[var(--success)] hover:opacity-90"
                    : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:bg-muted"
                }`}
              >
                {resolveBusy ? (
                  <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                ) : entry.resolved ? (
                  <RotateCcw size={13} aria-hidden="true" />
                ) : (
                  <CheckCircle2 size={13} aria-hidden="true" />
                )}
                <span>{entry.resolved ? t("Reopen Review") : t("Mark Resolved")}</span>
              </button>
              <button
                type="button"
                data-testid="drawer-toggle-suspend-btn"
                disabled={suspendBusy}
                onClick={() => void handleToggleSuspend()}
                className="inline-flex min-h-[38px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:bg-muted hover:text-[var(--foreground)] disabled:opacity-45"
              >
                <PauseCircle size={13} aria-hidden="true" />
                <span>
                  {state?.suspended
                    ? t("reviewWorkbench.drawer.resumeCardBtn")
                    : t("reviewWorkbench.drawer.suspendCardBtn")}
                </span>
              </button>
              <Link
                href={tutorHref}
                data-testid="drawer-ask-tutor-btn"
                className="inline-flex min-h-[38px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-muted"
              >
                <MessageSquare size={13} aria-hidden="true" />
                <span>{t("reviewWorkbench.drawer.askTutorBtn")}</span>
              </Link>
            </div>
          </footer>
        )}
      </div>

      <Dialog
        open={Boolean(zoomImageUrl)}
        onClose={() => setZoomImageUrl(null)}
        title={t("reviewWorkbench.drawer.scratchpadZoomLabel")}
        size="xl"
      >
        {zoomImageUrl && (
          <div className="flex items-center justify-center">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={zoomImageUrl}
              alt={t("reviewWorkbench.drawer.scratchpadZoomLabel")}
              className="max-h-[75vh] max-w-full rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] object-contain shadow-[var(--shadow-raised)]"
            />
          </div>
        )}
      </Dialog>
    </div>
  );
}
