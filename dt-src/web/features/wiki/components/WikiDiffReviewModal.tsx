"use client";

import { useMemo, useState } from "react";
import { Check, History, Loader2, RotateCcw, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { Dialog } from "@/shared/ui/Dialog";
import type { WikiRevisionItem } from "../model/types";

export interface WikiDiffReviewModalProps {
  open: boolean;
  pageTitle: string;
  currentCompiledMd: string;
  pendingRevisions: WikiRevisionItem[];
  recentRevisions: WikiRevisionItem[];
  busyRevisionId?: string | null;
  onClose: () => void;
  onDecide: (
    revisionId: string,
    action: "approve" | "reject" | "rollback",
  ) => void;
}

interface DiffLine {
  kind: "same" | "add" | "del";
  text: string;
}

function computeLineDiff(beforeText: string, afterText: string): DiffLine[] {
  const before = beforeText.split(/\r?\n/);
  const after = afterText.split(/\r?\n/);
  const maxLines = 220;
  const a = before.slice(0, maxLines);
  const b = after.slice(0, maxLines);

  const m = a.length;
  const n = b.length;
  const dp: number[][] = Array.from({ length: m + 1 }, () =>
    new Array<number>(n + 1).fill(0),
  );
  for (let i = m - 1; i >= 0; i -= 1) {
    for (let j = n - 1; j >= 0; j -= 1) {
      dp[i][j] =
        a[i] === b[j]
          ? 1 + dp[i + 1][j + 1]
          : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }

  const out: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      out.push({ kind: "same", text: a[i] });
      i += 1;
      j += 1;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      out.push({ kind: "del", text: a[i] });
      i += 1;
    } else {
      out.push({ kind: "add", text: b[j] });
      j += 1;
    }
  }
  while (i < m) {
    out.push({ kind: "del", text: a[i] });
    i += 1;
  }
  while (j < n) {
    out.push({ kind: "add", text: b[j] });
    j += 1;
  }
  return out;
}

export function WikiDiffReviewModal({
  open,
  pageTitle,
  currentCompiledMd,
  pendingRevisions,
  recentRevisions,
  busyRevisionId = null,
  onClose,
  onDecide,
}: WikiDiffReviewModalProps) {
  const { t } = useTranslation();
  const [selectedPendingId, setSelectedPendingId] = useState<string>(
    pendingRevisions[0]?.revision_id ?? "",
  );
  const [previewMode, setPreviewMode] = useState<"diff" | "rendered">("diff");

  const activePending =
    pendingRevisions.find((r) => r.revision_id === selectedPendingId) ??
    pendingRevisions[0] ??
    null;

  const diffLines = useMemo(
    () =>
      activePending
        ? computeLineDiff(currentCompiledMd, activePending.compiled_md)
        : [],
    [activePending, currentCompiledMd],
  );

  const rollbackCandidates = useMemo(
    () =>
      recentRevisions.filter(
        (rev) => rev.status === "applied" || rev.status === "superseded",
      ),
    [recentRevisions],
  );

  const authorLabel = (authorKind: string) => {
    switch (authorKind) {
      case "llm_refine":
        return t("v1_1_wiki.diff.authorRefine", {
          defaultValue: "Model Refinement",
        });
      case "obsidian_import":
        return t("v1_1_wiki.diff.authorObsidian", {
          defaultValue: "Obsidian Import",
        });
      case "user_edit":
        return t("v1_1_wiki.diff.authorUser", {
          defaultValue: "Personal Edit",
        });
      case "rollback":
        return t("v1_1_wiki.diff.authorRollback", {
          defaultValue: "Rollback",
        });
      case "deterministic":
      default:
        return t("v1_1_wiki.diff.authorDeterministic", {
          defaultValue: "Auto Compile",
        });
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="xl"
      closeLabel={t("Close", { defaultValue: "Close" })}
      title={t("v1_1_wiki.diff.modalTitle", {
        defaultValue: "Review Proposals & Revision History",
      })}
      description={pageTitle}
    >
      <div data-testid="wiki-diff-review-modal" className="space-y-5">
        {pendingRevisions.length > 0 && activePending ? (
          <section className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                {pendingRevisions.map((rev) => {
                  const selected =
                    rev.revision_id === activePending.revision_id;
                  return (
                    <button
                      key={rev.revision_id}
                      type="button"
                      onClick={() => setSelectedPendingId(rev.revision_id)}
                      className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-lg border px-3 text-[12.5px] font-medium transition-colors ${
                        selected
                          ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                          : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)]"
                      }`}
                    >
                      <span>{authorLabel(rev.author_kind)}</span>
                      <span className="tabular-nums text-[var(--muted-foreground)]">
                        #{rev.base_compiled_rev}
                      </span>
                    </button>
                  );
                })}
              </div>

              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setPreviewMode("diff")}
                  className={`inline-flex min-h-[44px] items-center rounded-lg border px-3 text-[12.5px] font-medium transition-colors ${
                    previewMode === "diff"
                      ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                      : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)]"
                  }`}
                >
                  {t("v1_1_wiki.diff.modeInline", {
                    defaultValue: "Inline Diff",
                  })}
                </button>
                <button
                  type="button"
                  onClick={() => setPreviewMode("rendered")}
                  className={`inline-flex min-h-[44px] items-center rounded-lg border px-3 text-[12.5px] font-medium transition-colors ${
                    previewMode === "rendered"
                      ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                      : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)]"
                  }`}
                >
                  {t("v1_1_wiki.diff.modePreview", {
                    defaultValue: "Rendered Preview",
                  })}
                </button>
              </div>
            </div>

            <div className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 text-[12.5px]">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[var(--muted-foreground)]">
                <span>
                  {activePending.diff_summary ||
                    authorLabel(activePending.author_kind)}
                </span>
                {activePending.model_id ? (
                  <span className="font-mono">{activePending.model_id}</span>
                ) : null}
              </div>

              {previewMode === "diff" ? (
                <div className="max-h-[340px] overflow-auto rounded-lg border border-[var(--border)] bg-[var(--card)] font-mono text-[12.5px] leading-relaxed">
                  {diffLines.map((line, idx) => {
                    const style =
                      line.kind === "add"
                        ? {
                            backgroundColor: "var(--success-surface)",
                            color: "var(--success-foreground)",
                          }
                        : line.kind === "del"
                          ? {
                              backgroundColor: "var(--dt-state-decaying-wash)",
                              color: "var(--dt-state-decaying)",
                            }
                          : undefined;
                    const prefix =
                      line.kind === "add"
                        ? "+"
                        : line.kind === "del"
                          ? "-"
                          : " ";
                    return (
                      <div
                        key={idx}
                        style={style}
                        className="whitespace-pre-wrap break-words px-3 py-0.5"
                      >
                        <span className="mr-2 inline-block w-3 select-none opacity-75">
                          {prefix}
                        </span>
                        <span>{line.text || " "}</span>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="max-h-[340px] max-w-[68ch] overflow-auto rounded-lg border border-[var(--border)] bg-[var(--card)] p-4 text-[13px]">
                  <MarkdownRenderer content={activePending.compiled_md} />
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                data-testid="wiki-diff-reject-btn"
                disabled={busyRevisionId === activePending.revision_id}
                onClick={() => onDecide(activePending.revision_id, "reject")}
                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-4 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--destructive)] hover:text-[var(--destructive)] disabled:opacity-50"
              >
                <X size={14} aria-hidden="true" />
                <span>
                  {t("v1_1_wiki.diff.rejectBtn", { defaultValue: "Reject" })}
                </span>
              </button>
              <button
                type="button"
                data-testid="wiki-diff-approve-btn"
                disabled={busyRevisionId === activePending.revision_id}
                onClick={() => onDecide(activePending.revision_id, "approve")}
                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 text-[13px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
              >
                {busyRevisionId === activePending.revision_id ? (
                  <Loader2
                    size={14}
                    className="animate-spin"
                    aria-hidden="true"
                  />
                ) : (
                  <Check size={14} aria-hidden="true" />
                )}
                <span>
                  {t("v1_1_wiki.diff.approveBtn", {
                    defaultValue: "Apply Proposal",
                  })}
                </span>
              </button>
            </div>
          </section>
        ) : (
          <p className="rounded-xl border border-dashed border-[var(--border)] bg-[var(--background)] px-4 py-6 text-center text-[13px] text-[var(--muted-foreground)]">
            {t("v1_1_wiki.diff.noPending", {
              defaultValue: "No pending refinement proposals for this page.",
            })}
          </p>
        )}

        <section className="space-y-2 border-t border-[var(--border)] pt-4">
          <h3 className="flex items-center gap-1.5 text-[13px] font-semibold text-[var(--foreground)]">
            <History size={14} aria-hidden="true" />
            <span>
              {t("v1_1_wiki.diff.historyTitle", {
                defaultValue: "Recent Snapshots (Rollback)",
              })}
            </span>
          </h3>

          {rollbackCandidates.length === 0 ? (
            <p className="text-[12.5px] text-[var(--muted-foreground)]">
              {t("v1_1_wiki.diff.noHistory", {
                defaultValue: "No previous snapshots recorded yet.",
              })}
            </p>
          ) : (
            <ul className="divide-y divide-[var(--border)] rounded-xl border border-[var(--border)] bg-[var(--background)]">
              {rollbackCandidates.slice(0, 10).map((rev) => (
                <li
                  key={rev.revision_id}
                  className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-[12.5px]"
                >
                  <div className="min-w-0 flex-1">
                    <div className="font-medium text-[var(--foreground)]">
                      {authorLabel(rev.author_kind)} ·{" "}
                      <span className="tabular-nums">
                        {t("v1_1_wiki.diff.revNumber", {
                          rev: rev.base_compiled_rev,
                          defaultValue: "Rev {{rev}}",
                        })}
                      </span>
                    </div>
                    <div className="truncate text-[var(--muted-foreground)]">
                      {rev.diff_summary ||
                        new Date(rev.created_at * 1000).toLocaleString()}
                    </div>
                  </div>
                  <button
                    type="button"
                    data-testid={`wiki-rollback-${rev.revision_id}`}
                    disabled={busyRevisionId === rev.revision_id}
                    onClick={() => onDecide(rev.revision_id, "rollback")}
                    className="inline-flex min-h-[44px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
                  >
                    <RotateCcw size={13} aria-hidden="true" />
                    <span>
                      {t("v1_1_wiki.diff.rollbackBtn", {
                        defaultValue: "Restore",
                      })}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </Dialog>
  );
}
