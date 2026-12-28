"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  Bookmark,
  Bot,
  CheckCircle2,
  Highlighter,
  Layers,
  Loader2,
  Sparkles,
  Trash2,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  commitAnnotationsBatchCards,
  previewAnnotationsBatchCards,
  type AnnotationBatchPreviewResponse,
} from "@/lib/closed-loop-api";
import {
  ANNOTATION_SWATCH,
  type AnnotationColor,
  type AnnotationItem,
  type UnitKind,
} from "@/lib/reading-api";
import { unitLabel } from "@/lib/reading-unit-label";

export interface AnnotationListProps {
  annotations: AnnotationItem[];
  unit: UnitKind;
  materialId?: string;
  materialTitle?: string;
  activeId: string | null;
  onSelect: (annotation: AnnotationItem) => void;
  onDelete: (annotation: AnnotationItem) => void;
}

/**
 * The marks made on this material, grouped by locator.
 *
 * Citations deliberately share the annotation store, selectors and source
 * positions. The tab is only a filtered view: it does not create a second
 * persistence model that could drift from the document's other marks.
 */
export function AnnotationList({
  annotations,
  unit,
  materialId = "",
  materialTitle = "",
  activeId,
  onSelect,
  onDelete,
}: AnnotationListProps) {
  const { t, i18n } = useTranslation();
  const [view, setView] = useState<"annotations" | "citations">("annotations");
  const [batchBusy, setBatchBusy] = useState(false);
  const [batchPreview, setBatchPreview] = useState<AnnotationBatchPreviewResponse | null>(null);
  const [batchSelected, setBatchSelected] = useState<Set<string>>(() => new Set());
  const [batchStatus, setBatchStatus] = useState("");
  const [batchError, setBatchError] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const confirmTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (confirmTimerRef.current !== null) window.clearTimeout(confirmTimerRef.current);
    };
  }, []);

  const armConfirmDelete = useCallback((id: string) => {
    setConfirmDeleteId(id);
    if (confirmTimerRef.current !== null) window.clearTimeout(confirmTimerRef.current);
    confirmTimerRef.current = window.setTimeout(() => {
      setConfirmDeleteId((cur) => (cur === id ? null : cur));
      confirmTimerRef.current = null;
    }, 3500);
  }, []);

  const visibleAnnotations = useMemo(
    () =>
      annotations.filter((annotation) =>
        view === "citations"
          ? annotation.kind === "citation"
          : annotation.kind !== "citation",
      ),
    [annotations, view],
  );

  const eligibleHighlights = useMemo(
    () =>
      annotations.filter(
        (a) =>
          a.kind !== "citation" &&
          ((a.quote || "").trim().length >= 8 || (a.note || "").trim().length >= 8),
      ),
    [annotations],
  );

  async function handleBatchPreview() {
    if (!materialId || eligibleHighlights.length === 0 || batchBusy) return;
    setBatchBusy(true);
    setBatchError("");
    setBatchStatus("");
    try {
      const res = await previewAnnotationsBatchCards({
        material_id: materialId,
        material_title: materialTitle,
        annotations: eligibleHighlights.map((a) => ({
          annotation_id: a.annotation_id,
          kind: a.kind,
          locator: a.locator,
          quote: a.quote || "",
          note: a.note || "",
        })),
        language: i18n.language || "zh",
      });
      setBatchPreview(res);
      setBatchSelected(
        new Set(res.items.filter((it) => !it.already_imported).map((it) => it.item_id)),
      );
    } catch (err) {
      setBatchError(err instanceof Error ? err.message : t("Failed to preview highlight flashcards."));
    } finally {
      setBatchBusy(false);
    }
  }

  async function handleBatchCommit() {
    if (!batchPreview?.token || batchSelected.size === 0 || batchBusy) return;
    setBatchBusy(true);
    setBatchError("");
    try {
      const res = await commitAnnotationsBatchCards({
        token: batchPreview.token,
        selected_ids: Array.from(batchSelected),
      });
      setBatchStatus(
        t("Added {{count}} flashcards to spaced review ({{skipped}} already saved).", {
          count: res.imported_count,
          skipped: res.skipped_duplicates,
        }),
      );
      setBatchPreview(null);
    } catch (err) {
      setBatchError(err instanceof Error ? err.message : t("Failed to save highlight flashcards."));
    } finally {
      setBatchBusy(false);
    }
  }

  const groups = useMemo(() => {
    const byLocator = new Map<number, AnnotationItem[]>();
    for (const annotation of visibleAnnotations) {
      const bucket = byLocator.get(annotation.locator) ?? [];
      bucket.push(annotation);
      byLocator.set(annotation.locator, bucket);
    }
    return [...byLocator.entries()].sort((a, b) => a[0] - b[0]);
  }, [visibleAnnotations]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div
        role="tablist"
        aria-label={t("Saved reading marks")}
        className="grid shrink-0 grid-cols-2 gap-1 border-b border-[var(--border)] p-2"
      >
        <ViewTab
          active={view === "annotations"}
          icon={Highlighter}
          label={t("Annotations")}
          onClick={() => setView("annotations")}
        />
        <ViewTab
          active={view === "citations"}
          icon={Bookmark}
          label={t("Citations")}
          onClick={() => setView("citations")}
        />
      </div>

      {view === "annotations" && materialId && eligibleHighlights.length > 0 && (
        <div className="shrink-0 border-b border-[var(--border)] bg-secondary/25 px-2.5 py-2">
          <button
            type="button"
            data-testid="annotation-batch-fsrs-btn"
            disabled={batchBusy}
            onClick={() => void handleBatchPreview()}
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-primary/30 bg-primary/10 px-2.5 py-1.5 text-[11.5px] font-medium text-[var(--primary)] transition hover:bg-primary/15 disabled:opacity-50"
          >
            {batchBusy ? (
              <Loader2 size={12} className="animate-spin" aria-hidden="true" />
            ) : (
              <Layers size={12} aria-hidden="true" />
            )}
            <span>
              {t("Convert {{count}} highlights to flashcards", {
                count: eligibleHighlights.length,
              })}
            </span>
          </button>
          {batchStatus && (
            <p role="status" className="mt-1.5 flex items-center gap-1 text-[11px] text-success">
              <CheckCircle2 size={11} className="shrink-0" aria-hidden="true" />
              <span>{batchStatus}</span>
            </p>
          )}
          {batchError && (
            <p role="alert" className="mt-1.5 text-[11px] text-[var(--destructive)]">
              {batchError}
            </p>
          )}
          {batchPreview && (
            <div
              data-testid="annotation-batch-preview-panel"
              className="mt-2 space-y-2 rounded-lg border border-[var(--border)] bg-[var(--card)] p-2 text-[11px]"
            >
              <div className="max-h-48 space-y-1.5 overflow-y-auto pr-0.5">
                {batchPreview.items.map((item) => {
                  const checked = batchSelected.has(item.item_id);
                  return (
                    <label
                      key={item.item_id}
                      className="flex cursor-pointer items-start gap-1.5 rounded-md border border-border/60 bg-background/70 p-1.5"
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={item.already_imported}
                        onChange={() => {
                          setBatchSelected((prev) => {
                            const next = new Set(prev);
                            if (next.has(item.item_id)) next.delete(item.item_id);
                            else next.add(item.item_id);
                            return next;
                          });
                        }}
                        className="mt-0.5"
                      />
                      <span className="min-w-0 flex-1">
                        <span className="line-clamp-2 block font-medium text-[var(--foreground)]">
                          <InlineMathText text={item.question} inlineDisplayMath />
                        </span>
                        <span className="line-clamp-1 block text-[10.5px] text-[var(--muted-foreground)]">
                          {item.already_imported ? (
                            t("Already in review deck")
                          ) : (
                            <InlineMathText text={item.correct_answer || ""} inlineDisplayMath />
                          )}
                        </span>
                      </span>
                    </label>
                  );
                })}
              </div>
              <div className="flex items-center justify-end gap-1.5">
                <button
                  type="button"
                  onClick={() => setBatchPreview(null)}
                  className="rounded-md px-2 py-1 text-[11px] text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
                >
                  {t("Cancel")}
                </button>
                <button
                  type="button"
                  data-testid="annotation-batch-commit-btn"
                  disabled={batchBusy || batchSelected.size === 0}
                  onClick={() => void handleBatchCommit()}
                  className="rounded-md bg-[var(--primary)] px-2.5 py-1 text-[11px] font-semibold text-[var(--primary-foreground)] hover:opacity-95 disabled:opacity-45"
                >
                  {t("Add {{count}} to spaced review", { count: batchSelected.size })}
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {!visibleAnnotations.length ? (
        <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-2 px-6 text-center">
          <Sparkles size={18} className="text-[color-mix(in_srgb,var(--muted-foreground)_60%,transparent)]" />
          <p className="text-[12px] font-medium text-[var(--foreground)]">
            {t(
              view === "citations" ? "No citations yet" : "No annotations yet",
            )}
          </p>
          <p className="max-w-[220px] text-[11px] leading-relaxed text-[var(--muted-foreground)]">
            {t(
              view === "citations"
                ? "Select text in the document to save a citation."
                : "Select text in the document to highlight it or attach a note.",
            )}
          </p>
        </div>
      ) : (
        <div className="dt-reader-scroll min-h-0 flex-1 overflow-y-auto px-2.5 py-2">
          {groups.map(([locator, rows]) => (
            <section key={locator} className="mb-3 last:mb-1">
              <h4 className="sticky top-0 z-10 mb-1 bg-[var(--card)] px-1 py-1 font-mono text-xs text-[var(--muted-foreground)]">
                {t("{{unit}} {{locator}}", { unit: t(unitLabel(unit)), locator })}
              </h4>
              <ul className="space-y-1">
                {rows.map((annotation) => (
                  <li key={annotation.annotation_id}>
                    <div
                      role="button"
                      tabIndex={0}
                      onClick={() => onSelect(annotation)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault();
                          onSelect(annotation);
                        }
                      }}
                      className={`group/anno relative w-full cursor-pointer rounded-lg border px-2.5 py-2 text-left transition ${
                        annotation.annotation_id === activeId
                          ? "border-[var(--ring)] bg-[color-mix(in_srgb,var(--muted)_60%,transparent)]"
                          : "border-transparent hover:border-[var(--border)] hover:bg-[color-mix(in_srgb,var(--muted)_40%,transparent)]"
                      }`}
                    >
                      <span
                        aria-hidden
                        className="absolute left-0 top-2 bottom-2 w-[3px] rounded-full"
                        style={{
                          background:
                            ANNOTATION_SWATCH[
                              annotation.color as AnnotationColor
                            ] ?? ANNOTATION_SWATCH.yellow,
                        }}
                      />
                      {annotation.quote && (
                        <p className="line-clamp-3 pl-1.5 text-[12px] leading-[1.55] text-[var(--foreground)]">
                          <InlineMathText text={annotation.quote} inlineDisplayMath />
                        </p>
                      )}
                      {annotation.note && (
                        <p className="mt-1 line-clamp-3 pl-1.5 text-[11px] leading-[1.5] text-[var(--muted-foreground)]">
                          <InlineMathText text={annotation.note} inlineDisplayMath />
                        </p>
                      )}
                      <div className="mt-1 flex items-center gap-1.5 pl-1.5">
                        {annotation.author === "assistant" && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] px-1.5 py-[1px] text-[10px] font-medium text-[var(--primary)]">
                            <Bot size={9} />
                            {t("AI")}
                          </span>
                        )}
                        {annotation.kind === "underline" && (
                          <span className="text-[10px] text-[var(--muted-foreground)]">
                            {t("Underline")}
                          </span>
                        )}
                        {annotation.kind === "citation" && (
                          <span className="inline-flex items-center gap-1 text-[10px] text-[var(--muted-foreground)]">
                            <Bookmark size={9} />
                            {t("Citation")}
                          </span>
                        )}
                        {annotation.resolution === "unresolved" && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-[color-mix(in_srgb,var(--destructive)_8%,transparent)] px-1.5 py-[1px] text-[10px] font-medium text-[var(--destructive)]">
                            <AlertCircle size={9} />
                            {t("Not found")}
                          </span>
                        )}
                        {annotation.resolution === "ambiguous" && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-[color-mix(in_srgb,var(--warning,oklch(0.78_0.16_70))_10%,transparent)] px-1.5 py-[1px] text-[10px] font-medium text-[var(--warning,oklch(0.62_0.16_45))]">
                            <AlertCircle size={9} />
                            {t("Ambiguous")}
                          </span>
                        )}
                      </div>
                      <span
                        className={`absolute right-1.5 top-1.5 transition ${
                          confirmDeleteId === annotation.annotation_id
                            ? "opacity-100"
                            : "opacity-0 focus-within:opacity-100 group-hover/anno:opacity-100"
                        }`}
                      >
                        {confirmDeleteId === annotation.annotation_id ? (
                          <button
                            type="button"
                            aria-label={t("Confirm delete annotation", {
                              defaultValue: "确认删除批注",
                            })}
                            onClick={(event) => {
                              event.stopPropagation();
                              setConfirmDeleteId(null);
                              onDelete(annotation);
                            }}
                            onBlur={() => setConfirmDeleteId(null)}
                            className="inline-flex h-6 items-center gap-1 rounded-md bg-[var(--destructive)] px-2 text-xs font-medium text-white shadow-sm transition hover:opacity-90"
                          >
                            {t("Confirm delete", { defaultValue: "确认删除" })}
                          </button>
                        ) : (
                          <Tooltip label={t("Delete annotation")}>
                            <button
                              type="button"
                              aria-label={t("Delete annotation")}
                              onClick={(event) => {
                                event.stopPropagation();
                                armConfirmDelete(annotation.annotation_id);
                              }}
                              className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted-foreground)] hover:bg-[color-mix(in_srgb,var(--destructive)_10%,transparent)] hover:text-[var(--destructive)]"
                            >
                              <Trash2 size={12} />
                            </button>
                          </Tooltip>
                        )}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}

function ViewTab({
  active,
  icon: Icon,
  label,
  onClick,
}: {
  active: boolean;
  icon: typeof Highlighter;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={`inline-flex min-w-0 items-center justify-center gap-1 rounded-lg px-2 py-1.5 text-xs font-medium transition ${
        active
          ? "bg-[var(--muted)] text-[var(--foreground)]"
          : "text-[var(--muted-foreground)] hover:bg-[color-mix(in_srgb,var(--muted)_60%,transparent)] hover:text-[var(--foreground)]"
      }`}
    >
      <Icon size={12} />
      <span className="truncate">{label}</span>
    </button>
  );
}
