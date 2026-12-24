"use client";

import { useEffect, useRef, useState } from "react";
import Tooltip from "@/shared/ui/Tooltip";
import {
  BookmarkPlus,
  Check,
  Download,
  GitBranch,
  List,
  Sparkles,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import type { DrillViewMode } from "../model/types";

export interface DrillTreeHeaderProps {
  nodeCount: number;
  viewMode: DrillViewMode;
  showTreeControls: boolean;
  exportStatus: {
    kind: "idle" | "exporting" | "exported" | "saved" | "error";
    detail?: string;
  };
  onToggleViewMode: () => void;
  onExportMarkdown: () => void;
  onSaveNotebook: () => void;
  onClear: () => void;
}

export function DrillTreeHeader({
  nodeCount,
  viewMode,
  showTreeControls,
  exportStatus,
  onToggleViewMode,
  onExportMarkdown,
  onSaveNotebook,
  onClear,
}: DrillTreeHeaderProps) {
  const { t } = useTranslation();
  const [confirmClear, setConfirmClear] = useState(false);
  const confirmTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (confirmTimerRef.current !== null) window.clearTimeout(confirmTimerRef.current);
    };
  }, []);

  const armConfirmClear = () => {
    setConfirmClear(true);
    if (confirmTimerRef.current !== null) window.clearTimeout(confirmTimerRef.current);
    confirmTimerRef.current = window.setTimeout(() => {
      setConfirmClear(false);
      confirmTimerRef.current = null;
    }, 4000);
  };

  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center justify-between gap-1.5 px-0.5">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--muted-foreground)]">
          <Sparkles size={12} aria-hidden="true" className="text-[var(--primary)]" />
          <span>{t("readingSpeed.fastAsk.badge")}</span>
          {nodeCount > 1 && (
            <span
              data-testid="drill-tree-node-count"
              className="rounded-full border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-xs tabular-nums text-[var(--foreground-secondary)]"
            >
              {t("v130DrillTree.nodeCount", { count: nodeCount })}
            </span>
          )}
        </span>

        <div className="flex flex-wrap items-center gap-1">
          {showTreeControls && (
            <>
              <button
                type="button"
                data-testid="drill-tree-view-toggle"
                aria-pressed={viewMode === "timeline"}
                aria-label={
                  viewMode === "tree"
                    ? t("v130DrillTree.switchToTimelineAria")
                    : t("v130DrillTree.switchToTreeAria")
                }
                onClick={onToggleViewMode}
                className="inline-flex h-6 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
              >
                {viewMode === "tree" ? (
                  <>
                    <List size={11} aria-hidden="true" />
                    <span>{t("v130DrillTree.viewTimeline")}</span>
                  </>
                ) : (
                  <>
                    <GitBranch size={11} aria-hidden="true" />
                    <span>{t("v130DrillTree.viewTree")}</span>
                  </>
                )}
              </button>

              <Tooltip label={t("v130DrillTree.exportMarkdownAria")} side="top">
                <button
                  type="button"
                  data-testid="drill-tree-export-md-btn"
                  disabled={exportStatus.kind === "exporting"}
                  aria-label={t("v130DrillTree.exportMarkdownAria")}
                  onClick={onExportMarkdown}
                  className="inline-flex h-6 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
                >
                  {exportStatus.kind === "exported" ? (
                    <Check size={11} aria-hidden="true" className="text-[var(--success)]" />
                  ) : (
                    <Download size={11} aria-hidden="true" />
                  )}
                  <span>{t("v130DrillTree.exportMdShort")}</span>
                </button>
              </Tooltip>

              <Tooltip label={t("v130DrillTree.saveNotebookAria")} side="top">
                <button
                  type="button"
                  data-testid="drill-tree-save-notebook-btn"
                  disabled={exportStatus.kind === "exporting"}
                  aria-label={t("v130DrillTree.saveNotebookAria")}
                  onClick={onSaveNotebook}
                  className="inline-flex h-6 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
                >
                  {exportStatus.kind === "saved" ? (
                    <Check size={11} aria-hidden="true" className="text-[var(--success)]" />
                  ) : (
                    <BookmarkPlus size={11} aria-hidden="true" />
                  )}
                  <span>{t("v130DrillTree.saveNotebookShort")}</span>
                </button>
              </Tooltip>
            </>
          )}

          {confirmClear ? (
            <span className="inline-flex items-center gap-1">
              <button
                type="button"
                data-testid="reading-fast-ask-clear-confirm-btn"
                onClick={() => {
                  setConfirmClear(false);
                  onClear();
                }}
                className="inline-flex h-6 items-center gap-1 rounded-md bg-[var(--destructive)] px-2 text-xs font-medium text-white transition-opacity hover:opacity-90"
              >
                <span>
                  {t("readingSpeed.fastAsk.clearConfirm", { defaultValue: "Confirm clear" })}
                </span>
              </button>
              <button
                type="button"
                onClick={() => setConfirmClear(false)}
                className="inline-flex h-6 items-center rounded-md px-1.5 text-xs text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                {t("Cancel", { defaultValue: "Cancel" })}
              </button>
            </span>
          ) : (
            <button
              type="button"
              data-testid="reading-fast-ask-clear-btn"
              onClick={armConfirmClear}
              className="inline-flex h-6 items-center gap-1 rounded-md px-1.5 text-xs text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--danger-text)]"
            >
              <X size={12} aria-hidden="true" />
              <span>{t("readingSpeed.fastAsk.clear")}</span>
            </button>
          )}
        </div>
      </div>

      {exportStatus.kind !== "idle" && (
        <div
          role="status"
          data-testid="drill-tree-export-status"
          className={`rounded-md border px-2.5 py-1 text-xs ${
            exportStatus.kind === "error"
              ? "border-[var(--destructive)] bg-[var(--card)] text-[var(--danger-text)]"
              : "border-[var(--border)] bg-[var(--secondary)] text-[var(--foreground-secondary)]"
          }`}
        >
          {exportStatus.kind === "exporting" && t("v130DrillTree.exporting")}
          {exportStatus.kind === "exported" &&
            t("v130DrillTree.exportedNotice", { name: exportStatus.detail || ".md" })}
          {exportStatus.kind === "saved" &&
            t("v130DrillTree.savedNotebookNotice", { name: exportStatus.detail || "" })}
          {exportStatus.kind === "error" && t("v130DrillTree.exportErrorNotice")}
        </div>
      )}
    </div>
  );
}
