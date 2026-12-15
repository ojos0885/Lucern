"use client";

import { useState } from "react";
import { Atom, Check, Highlighter, Loader2, Network, Sparkles, Trash2, Undo2, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { convertAnnotationToCard } from "@/lib/closed-loop-api";
import type { AnnotationItem } from "@/lib/reading-api";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { FormulaAnatomyHost } from "@/features/formula-anatomy/components/FormulaAnatomyHost";
import { dispatchOpenFormulaAnatomy } from "@/features/formula-anatomy/model/events";
import { extractFormulaFromSelection } from "@/features/formula-anatomy/model/formula-detect";

/** A short, in-flow action bar: remains reachable on narrow reading panes. */
export function AnnotationActions({
  annotation,
  materialId = "",
  materialTitle = "",
  justSaved,
  deleting,
  onSendToMindMap,
  onRemove,
  onDismiss,
}: {
  annotation: AnnotationItem;
  materialId?: string;
  materialTitle?: string;
  justSaved: boolean;
  deleting: boolean;
  onSendToMindMap?: () => void;
  onRemove: () => void;
  onDismiss: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [converting, setConverting] = useState(false);
  const [convertedForId, setConvertedForId] = useState("");

  const isConverted = convertedForId === annotation.annotation_id;
  const canConvert = Boolean((annotation.quote || "").trim().length >= 4);
  const detectedFormula =
    extractFormulaFromSelection(annotation.quote || "") ||
    extractFormulaFromSelection(annotation.note || "");

  async function handleConvertToCard() {
    if (!canConvert || converting || isConverted) return;
    setConverting(true);
    try {
      await convertAnnotationToCard({
        quote: annotation.quote,
        note: annotation.note || "",
        material_id: materialId,
        material_title: materialTitle,
        locator: annotation.locator,
        language: i18n.language || "zh",
      });
      setConvertedForId(annotation.annotation_id);
    } catch {
      // Non-fatal: button returns to idle so user can retry
    } finally {
      setConverting(false);
    }
  }

  return (
    <div
      role="region"
      aria-label={t("Annotation actions")}
      className="flex shrink-0 flex-wrap items-center gap-2 border-t border-[var(--border)] bg-[var(--background)] px-3 py-2 text-xs"
    >
      <Highlighter size={15} aria-hidden className="shrink-0 text-[var(--primary)]" />
      <span role="status" className="min-w-0 flex-1 basis-24">
        {justSaved ? t("Mark saved. Click a mark to remove it later.") : t("Selected mark")}
        {!justSaved && (
          <span className="ml-2 line-clamp-1 text-[var(--muted-foreground)]">
            <InlineMathText text={annotation.note || annotation.quote} inlineDisplayMath />
          </span>
        )}
      </span>
      {detectedFormula && (
        <button
          type="button"
          data-testid="annotation-formula-anatomy-btn"
          disabled={deleting}
          onClick={() =>
            dispatchOpenFormulaAnatomy({
              latex: detectedFormula,
              context: annotation.quote || annotation.note || "",
              materialId: materialId || undefined,
              currentPage: annotation.locator,
              source: "pdf_annotation",
            })
          }
          className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--primary)] bg-[var(--accent)] px-3 font-medium text-[var(--primary)] transition-colors hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] disabled:opacity-50"
        >
          <Atom size={14} aria-hidden />
          <span>{t("v130Formula.dissectAction")}</span>
        </button>
      )}
      {canConvert && (
        <button
          type="button"
          data-testid="annotation-to-card-btn"
          disabled={converting || deleting || isConverted}
          onClick={() => void handleConvertToCard()}
          className={`inline-flex min-h-9 items-center gap-1.5 rounded-lg border px-3 font-medium transition-colors disabled:opacity-70 ${
            isConverted
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
              : "border-primary/35 bg-primary/10 text-[var(--primary)] hover:bg-primary/15"
          }`}
        >
          {converting ? (
            <Loader2 size={14} aria-hidden className="animate-spin motion-reduce:animate-none" />
          ) : isConverted ? (
            <Check size={14} aria-hidden />
          ) : (
            <Sparkles size={14} aria-hidden />
          )}
          <span>
            {converting
              ? t("closedLoop.annotationToCardSaving")
              : isConverted
                ? t("closedLoop.annotationToCardDone")
                : t("closedLoop.annotationToCardBtn")}
          </span>
        </button>
      )}
      {canConvert && onSendToMindMap && (
        <button
          type="button"
          data-testid="annotation-to-mindmap-btn"
          disabled={deleting}
          onClick={onSendToMindMap}
          className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50"
        >
          <Network size={14} aria-hidden />
          <span>{t("r87.mm.sendToMap")}</span>
        </button>
      )}
      <button
        type="button"
        disabled={deleting}
        onClick={onRemove}
        className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 font-medium hover:bg-[var(--muted)] disabled:opacity-50"
      >
        {deleting ? (
          <Loader2 size={14} aria-hidden className="animate-spin motion-reduce:animate-none" />
        ) : justSaved ? (
          <Undo2 size={14} aria-hidden />
        ) : (
          <Trash2 size={14} aria-hidden />
        )}
        {justSaved ? t("Undo mark") : t("Delete annotation")}
      </button>
      <button
        type="button"
        onClick={onDismiss}
        aria-label={t("Dismiss")}
        className="inline-flex size-9 shrink-0 items-center justify-center rounded-lg hover:bg-[var(--muted)]"
      >
        <X size={15} aria-hidden />
      </button>
      <FormulaAnatomyHost />
    </div>
  );
}
