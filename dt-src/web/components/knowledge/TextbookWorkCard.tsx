"use client";

import { useState } from "react";
import Link from "next/link";
import { useTranslation } from "react-i18next";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  FolderCog,
  Loader2,
  MessageSquare,
  RefreshCw,
  Settings,
  Star,
  Trash2,
} from "lucide-react";
import Tooltip from "@/shared/ui/Tooltip";
import {
  formatFileSize,
  knowledgeBaseRef,
  progressMessage,
  resolveDocReadinessState,
  resolveKbStatus,
  type KnowledgeBase,
} from "@/lib/knowledge-helpers";
import {
  SUBJECT_META,
  resolveWorkCardStatus,
  type MaterialSubject,
  type MaterialWorkSummary,
} from "@/lib/materials-library-meta";

interface TextbookWorkCardProps {
  kb: KnowledgeBase;
  summary: MaterialWorkSummary;
  filesLoaded: boolean;
  subject: MaterialSubject;
  onOpenReader: (kb: KnowledgeBase, summary: MaterialWorkSummary) => Promise<void> | void;
  onExtractSmartToc?: (kb: KnowledgeBase, summary: MaterialWorkSummary) => Promise<void> | void;
  onAskBook: (kbRef: string) => void;
  onManage: (kbRef: string) => void;
  onRepair: (kbRef: string) => Promise<void> | void;
  onDelete?: (kbRef: string) => Promise<void> | void;
  openingReader?: boolean;
  extractingToc?: boolean;
  repairing?: boolean;
  deleting?: boolean;
}

export default function TextbookWorkCard({
  kb,
  summary,
  filesLoaded,
  subject,
  onOpenReader,
  onExtractSmartToc,
  onAskBook,
  onManage,
  onRepair,
  onDelete,
  openingReader = false,
  extractingToc = false,
  repairing = false,
  deleting = false,
}: TextbookWorkCardProps) {
  const { t } = useTranslation();
  const [reasonOpen, setReasonOpen] = useState(false);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);

  const kbRef = knowledgeBaseRef(kb);
  const subjectMeta = SUBJECT_META[subject];
  const cardStatus = resolveWorkCardStatus(
    kb,
    filesLoaded ? summary.fileCount : undefined,
  );
  const readiness = resolveDocReadinessState(kb);

  const rawStatus = resolveKbStatus(kb);
  const isExternalReadable =
    kb.metadata?.type === "obsidian" || kb.metadata?.type === "kiwix";
  const hasReadableFile =
    Boolean(summary.primaryReadableFile) ||
    (!filesLoaded && summary.fileCount > 0) ||
    isExternalReadable;
  const canAsk =
    cardStatus.kind !== "repair" &&
    cardStatus.kind !== "empty" &&
    rawStatus !== "initializing";

  const firstFileLabel = summary.files[0]?.name
    ? summary.files[0].name.split("/").pop() || summary.files[0].name
    : null;

  const filePreviewText =
    summary.files.length === 1 && firstFileLabel
      ? firstFileLabel
      : summary.files.length > 1 && firstFileLabel
        ? t("materialsLibrary.extraFilesSummary", {
            first: firstFileLabel,
            rest: summary.files.length - 1,
            total: summary.files.length,
            defaultValue: "{{first}} · {{total}} files",
          })
        : summary.fileCount === 1
          ? t("materialsLibrary.fileCountOne", { defaultValue: "1 file" })
          : summary.fileCount > 1
            ? t("materialsLibrary.fileCount", {
                count: summary.fileCount,
                defaultValue: "{{count}} files",
              })
            : t("materialsLibrary.statusEmpty", { defaultValue: "No files yet" });

  const readButton = (
    <button
      type="button"
      data-testid={`work-card-read-${kbRef}`}
      disabled={!hasReadableFile || openingReader}
      onClick={() => void onOpenReader(kb, summary)}
      className="inline-flex min-h-[36px] flex-1 items-center justify-center gap-1.5 rounded-lg border border-primary/35 bg-[var(--accent)] px-3 py-1.5 text-xs font-medium text-[var(--accent-foreground)] transition-colors hover:border-[var(--primary)] hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:cursor-not-allowed disabled:opacity-45 [@media(pointer:coarse)]:min-h-[44px]"
    >
      {openingReader ? (
        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
      ) : (
        <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
      )}
      <span className="truncate">
        {t("materialsLibrary.actionRead", { defaultValue: "Open reader" })}
      </span>
    </button>
  );

  return (
    <article
      data-testid={`textbook-work-card-${kbRef}`}
      className="flex min-w-0 flex-col justify-between gap-3.5 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4 transition-colors hover:border-[var(--ring)]"
    >
      <div className="space-y-3">
        {/* Header: linear emblem + book title + subject tag */}
        <div className="flex items-start gap-3">
          <div
            aria-hidden="true"
            className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${subjectMeta.iconBoxClass}`}
          >
            <BookOpen className="h-4 w-4" strokeWidth={1.75} />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <h3 className="min-w-0 flex-1 truncate text-[15px] font-semibold leading-snug text-[var(--foreground)]">
                {kb.name}
              </h3>
              {kb.is_default && (
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[var(--accent)] px-2 py-0.5 text-xs font-medium text-[var(--accent-foreground)]">
                  <Star className="h-3 w-3" fill="currentColor" aria-hidden="true" />
                  {t("Default")}
                </span>
              )}
              {onDelete && !kb.read_only && (
                <Tooltip
                  label={t("materialsLibrary.actionDelete", {
                    defaultValue: "Delete pack",
                  })}
                  side="top"
                >
                  <button
                    type="button"
                    data-testid={`work-card-delete-${kbRef}`}
                    aria-label={t("materialsLibrary.actionDelete", {
                      defaultValue: "Delete pack",
                    })}
                    disabled={deleting}
                    onClick={() => setConfirmDeleteOpen((open) => !open)}
                    className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors hover:bg-[var(--warning-surface)] hover:text-[var(--danger-text)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-45"
                  >
                    {deleting ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    ) : (
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    )}
                  </button>
                </Tooltip>
              )}
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-[var(--muted-foreground)] tabular-nums">
              <span
                data-testid={`work-card-subject-${kbRef}`}
                className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${subjectMeta.badgeClass}`}
              >
                {t(subjectMeta.labelKey, {
                  defaultValue: subjectMeta.defaultLabel,
                })}
              </span>
              {summary.pageCount !== null && summary.pageCount > 0 && (
                <span>
                  {t("materialsLibrary.pageCount", {
                    count: summary.pageCount,
                    defaultValue: "{{count}} pages",
                  })}
                </span>
              )}
              {summary.totalBytes > 0 && (
                <span>{formatFileSize(summary.totalBytes)}</span>
              )}
              {kb.assigned && kb.provenance_label && (
                <span className="truncate">{kb.provenance_label}</span>
              )}
            </div>
          </div>
        </div>

        {/* Real file / book names preview */}
        <p className="truncate text-[13px] text-[var(--foreground-secondary)]">
          {filePreviewText}
        </p>

        {/* Human-readable index status */}
        <div className="space-y-2">
          {cardStatus.kind === "ready" && readiness === "full_text_ready" && (
            <span
              data-testid={`work-card-readiness-${kbRef}`}
              data-readiness-state="full_text_ready"
              className="inline-flex items-center gap-1.5 rounded-full bg-[var(--dt-state-verified-wash)] px-2.5 py-1 text-xs font-medium text-[var(--dt-state-verified)]"
            >
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              {t("materialsLibrary.statusReadyFullText", {
                defaultValue: "Full text ready",
              })}
            </span>
          )}

          {cardStatus.kind === "ready" && readiness === "smart_toc_ready" && (
            <div className="space-y-1">
              <span
                data-testid={`work-card-readiness-${kbRef}`}
                data-readiness-state="smart_toc_ready"
                className="inline-flex items-center gap-1.5 rounded-full bg-[var(--dt-state-familiar-wash)] px-2.5 py-1 text-xs font-medium text-[var(--dt-state-familiar)]"
              >
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                {t("materialsLibrary.statusSmartTocReadyTitle", {
                  defaultValue: "Smart TOC ready",
                })}
              </span>
              <p className="text-xs text-[var(--muted-foreground)]">
                {t("materialsLibrary.statusSmartTocReadyHint", {
                  defaultValue:
                    "Scanned PDF · chapter navigation ready; background OCR optional",
                })}
              </p>
            </div>
          )}

          {cardStatus.kind === "ready" && readiness === "scan_unindexed" && (
            <button
              type="button"
              data-testid={`work-card-readiness-${kbRef}`}
              data-readiness-state="scan_unindexed"
              disabled={extractingToc}
              onClick={() => {
                if (onExtractSmartToc) {
                  void onExtractSmartToc(kb, summary);
                } else if (hasReadableFile) {
                  void onOpenReader(kb, summary);
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-full bg-[var(--dt-state-practicing-wash)] px-2.5 py-1 text-xs font-medium text-[var(--dt-state-practicing)] transition-opacity hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:cursor-wait disabled:opacity-70"
            >
              {extractingToc ? (
                <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin motion-reduce:animate-none" aria-hidden="true" />
              ) : (
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              )}
              {extractingToc
                ? t("materialsLibrary.statusSmartTocExtracting", {
                    defaultValue: "Extracting TOC…",
                  })
                : t("materialsLibrary.statusScanUnindexed", {
                    defaultValue: "Scanned PDF · extract TOC or OCR",
                  })}
            </button>
          )}

          {cardStatus.kind === "parsing" && (() => {
            const liveProgress = kb.progress ?? kb.statistics?.progress;
            const liveStageLabel = liveProgress ? progressMessage(liveProgress, t) : undefined;
            const rawPercent = cardStatus.percent;
            const barWidth = rawPercent !== undefined ? Math.max(4, Math.min(100, rawPercent)) : 32;
            return (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2 text-xs font-medium text-[var(--info-foreground)] tabular-nums">
                  <span className="inline-flex min-w-0 items-center gap-1.5">
                    <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[var(--info)] motion-reduce:animate-none" aria-hidden="true" />
                    <span className="truncate">
                      {rawPercent !== undefined
                        ? t("materialsLibrary.statusParsingPercent", {
                            percent: rawPercent,
                            defaultValue: "Parsing {{percent}}%",
                          })
                        : t("materialsLibrary.statusParsingIndeterminate", {
                            defaultValue: "Parsing…",
                          })}
                    </span>
                  </span>
                </div>
                {liveStageLabel && (
                  <p className="truncate text-[11px] text-[var(--muted-foreground)]">
                    {liveStageLabel}
                  </p>
                )}
                <div
                  role="progressbar"
                  aria-label={t("materialsLibrary.statusParsingIndeterminate", {
                    defaultValue: "Parsing…",
                  })}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={rawPercent}
                  className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]"
                >
                  <div
                    className={`h-full rounded-full bg-[var(--primary)] transition-[width] duration-500 ease-out ${
                      rawPercent === undefined || rawPercent < 100
                        ? "animate-pulse motion-reduce:animate-none"
                        : ""
                    }`}
                    style={{ width: `${barWidth}%` }}
                  />
                </div>
              </div>
            );
          })()}

          {cardStatus.kind === "empty" && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--secondary)] px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)]">
              {t("materialsLibrary.statusEmpty", { defaultValue: "No files yet" })}
            </span>
          )}

          {cardStatus.kind === "repair" && (
            <div className="space-y-2">
              <button
                type="button"
                aria-expanded={reasonOpen}
                onClick={() => setReasonOpen((open) => !open)}
                className="inline-flex min-h-[32px] items-center gap-1.5 rounded-full bg-[var(--warning-surface)] px-2.5 py-1 text-xs font-medium text-[var(--warning-foreground)] transition-colors hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                <span>
                  {t("materialsLibrary.statusRepair", {
                    defaultValue: "Needs repair · View reason",
                  })}
                </span>
                <ChevronDown
                  className={`h-3.5 w-3.5 transition-transform ${reasonOpen ? "rotate-180" : ""}`}
                  aria-hidden="true"
                />
              </button>

              {reasonOpen && (
                <div className="space-y-2 rounded-lg border border-[var(--border)] bg-[var(--secondary)] p-3 text-xs text-[var(--foreground-secondary)]">
                  <p className="leading-relaxed">
                    {t(cardStatus.reasonKey, {
                      defaultValue:
                        "Indexing did not finish cleanly. Check your model settings or retry indexing.",
                    })}
                  </p>
                  <div className="flex flex-wrap items-center gap-2">
                    {!kb.read_only && (
                      <button
                        type="button"
                        disabled={repairing}
                        onClick={() => void onRepair(kbRef)}
                        className="inline-flex min-h-[32px] items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--ring)] disabled:opacity-50"
                      >
                        {repairing ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                        ) : (
                          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                        )}
                        {t("materialsLibrary.repairIndex", {
                          defaultValue: "Repair index",
                        })}
                      </button>
                    )}
                    {cardStatus.requiresModelSettings && (
                      <Link
                        href="/settings/llm"
                        className="inline-flex min-h-[32px] items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--primary)] transition-colors hover:border-[var(--ring)]"
                      >
                        <Settings className="h-3.5 w-3.5" aria-hidden="true" />
                        {t("materialsLibrary.openModelSettings", {
                          defaultValue: "Open AI model settings",
                        })}
                      </Link>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Inline delete confirmation strip */}
      {confirmDeleteOpen && onDelete && !kb.read_only && (
        <div
          data-testid={`work-card-delete-confirm-${kbRef}`}
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--warning-surface)] px-3 py-2 text-xs"
        >
          <span className="text-[var(--danger-text)]">
            {t("materialsLibrary.confirmDeletePrompt", {
              name: kb.name,
              defaultValue: "Delete “{{name}}” and all its cached data?",
            })}
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={deleting}
              onClick={() => setConfirmDeleteOpen(false)}
              className="rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--ring)] disabled:opacity-50"
            >
              {t("Cancel")}
            </button>
            <button
              type="button"
              data-testid={`work-card-delete-confirm-btn-${kbRef}`}
              disabled={deleting}
              onClick={() => {
                setConfirmDeleteOpen(false);
                void onDelete(kbRef);
              }}
              className="rounded-md bg-[var(--danger)] px-2.5 py-1 text-xs font-medium text-[var(--danger-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              {t("materialsLibrary.confirmDelete", { defaultValue: "Confirm delete" })}
            </button>
          </div>
        </div>
      )}

      {/* Footer: 3 distinct action buttons, never nested */}
      <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-3">
        {!hasReadableFile && filesLoaded ? (
          <Tooltip
            label={t("materialsLibrary.noReadableFile", {
              defaultValue:
                "Add a PDF, Markdown, EPUB, or Office file first to open the reader.",
            })}
            side="top"
          >
            <span className="flex flex-1">{readButton}</span>
          </Tooltip>
        ) : (
          readButton
        )}

        <button
          type="button"
          data-testid={`work-card-ask-${kbRef}`}
          disabled={!canAsk}
          onClick={() => onAskBook(kbRef)}
          className="inline-flex min-h-[36px] flex-1 items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--ring)] hover:bg-[var(--secondary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:cursor-not-allowed disabled:opacity-45 [@media(pointer:coarse)]:min-h-[44px]"
        >
          <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="truncate">
            {t("materialsLibrary.actionAsk", { defaultValue: "Ask about book" })}
          </span>
        </button>

        <button
          type="button"
          data-testid={`work-card-manage-${kbRef}`}
          onClick={() => onManage(kbRef)}
          className="inline-flex min-h-[36px] items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-xs font-medium text-[var(--foreground-secondary)] transition-colors hover:border-[var(--ring)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] [@media(pointer:coarse)]:min-h-[44px]"
        >
          <FolderCog className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="truncate">
            {t("materialsLibrary.actionManage", {
              defaultValue: "Manage materials",
            })}
          </span>
        </button>
      </div>
    </article>
  );
}
