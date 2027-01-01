"use client";

import Link from "next/link";
import { type ClipboardEvent, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Camera,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Loader2,
  Sparkles,
  X,
} from "lucide-react";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  smartCommitQuestions,
  smartExtractQuestions,
  type SmartHarvestPreviewResponse,
} from "@/lib/closed-loop-api";
import {
  commitPracticeImport,
  downloadPracticeTemplate,
  previewPracticeImport,
  type ImportPreview,
} from "@/lib/practice-api";
import { filterChoiceOptionEntries } from "@/lib/practice-source-clean";

function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("Failed to read file"));
    reader.readAsDataURL(file);
  });
}

export function PracticeImport({
  onClose,
  onImported,
  initialTarget,
  courseId = "",
}: {
  onClose: () => void;
  onImported: (message: string) => void;
  initialTarget: "bank" | "mistakes";
  courseId?: string;
}) {
  const { t, i18n } = useTranslation();
  const [target, setTarget] = useState(initialTarget);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [acceptedPartial, setAcceptedPartial] = useState(false);
  const partial = Boolean(
    preview?.truncated || preview?.omitted_count || preview?.revlog_omitted_count,
  );
  const [filename, setFilename] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const [error, setError] = useState("");

  // Round 60: Multimodal Smart Question Harvester state
  const [smartText, setSmartText] = useState("");
  const [smartFile, setSmartFile] = useState<{
    name: string;
    mime: string;
    dataUrl: string;
  } | null>(null);
  const [smartBusy, setSmartBusy] = useState(false);
  const [smartPreview, setSmartPreview] = useState<SmartHarvestPreviewResponse | null>(null);
  const [accumulatedBatches, setAccumulatedBatches] = useState<
    Array<{ token: string; items: SmartHarvestPreviewResponse["items"] }>
  >([]);
  const [editingItemId, setEditingItemId] = useState<string | null>(null);
  const [editedOverrides, setEditedOverrides] = useState<
    Record<string, { question?: string; correct_answer?: string; explanation?: string }>
  >({});
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [pageStartDraft, setPageStartDraft] = useState("");
  const [pageEndDraft, setPageEndDraft] = useState("");
  const smartFileInputRef = useRef<HTMLInputElement>(null);
  const isSmartPdf = Boolean(
    smartFile &&
      (smartFile.mime === "application/pdf" || smartFile.name.toLowerCase().endsWith(".pdf")),
  );

  async function select(file?: File) {
    if (!file || pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    setPreview(null);
    setAcceptedPartial(false);
    setFilename(file.name);
    try {
      setPreview(await previewPracticeImport(file, target, courseId));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function commit() {
    if (!preview?.token || pending.current || (partial && !acceptedPartial)) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await commitPracticeImport(preview.token);
      onImported(t("Imported {{created}} questions; skipped {{duplicates}} duplicates.", result));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function attachSmartFile(file?: File) {
    if (!file) return;
    setError("");
    try {
      const dataUrl = await fileToDataUrl(file);
      setSmartFile({
        name: file.name || "screenshot.png",
        mime: file.type || "",
        dataUrl,
      });
      setPageStartDraft("");
      setPageEndDraft("");
      setSmartPreview(null);
      setAccumulatedBatches([]);
      setEditedOverrides({});
      setEditingItemId(null);
      setSelectedIds(new Set());
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  function handleSmartPaste(event: ClipboardEvent<HTMLTextAreaElement>) {
    const items = event.clipboardData?.items;
    if (!items) return;
    for (let idx = 0; idx < items.length; idx += 1) {
      const item = items[idx];
      if (item.type.startsWith("image/")) {
        const pasted = item.getAsFile();
        if (pasted) {
          event.preventDefault();
          void attachSmartFile(pasted);
          return;
        }
      }
    }
  }

  async function runSmartExtract(overrideRange?: {
    pageStart?: number;
    pageEnd?: number;
    append?: boolean;
  }) {
    if (smartBusy || (!smartText.trim() && !smartFile)) return;
    const isAppend = Boolean(overrideRange?.append);
    setSmartBusy(true);
    setError("");
    if (!isAppend) {
      setSmartPreview(null);
      setAccumulatedBatches([]);
      setEditedOverrides({});
      setEditingItemId(null);
    }
    const parsedStart =
      overrideRange?.pageStart !== undefined
        ? overrideRange.pageStart
        : Number.parseInt(pageStartDraft.trim(), 10);
    const parsedEnd =
      overrideRange?.pageEnd !== undefined
        ? overrideRange.pageEnd
        : Number.parseInt(pageEndDraft.trim(), 10);
    if (overrideRange?.pageStart !== undefined) {
      setPageStartDraft(String(overrideRange.pageStart));
    }
    if (overrideRange?.pageEnd !== undefined) {
      setPageEndDraft(String(overrideRange.pageEnd));
    }
    try {
      const res = await smartExtractQuestions({
        target,
        raw_text: smartText,
        file_base64: smartFile?.dataUrl || "",
        filename: smartFile?.name || "",
        mime_type: smartFile?.mime || "",
        language: i18n.language || "zh",
        ...(Number.isFinite(parsedStart) && parsedStart >= 1 ? { page_start: parsedStart } : {}),
        ...(Number.isFinite(parsedEnd) && parsedEnd >= 1 ? { page_end: parsedEnd } : {}),
        strict_vision: Boolean(smartFile),
      });
      if (isAppend && smartPreview) {
        // Non-destructive paging: keep prior pages' extracted cards + selections intact!
        if (!res.token) {
          setSmartPreview({ ...smartPreview, vision_required: res.vision_required, vision_message: res.vision_message });
          return;
        }
        const nextBatches = [...accumulatedBatches, { token: res.token, items: res.items }];
        const mergedItems = nextBatches.flatMap((b, bIdx) =>
          b.items.map((it) => ({
            ...it,
            item_id: bIdx === 0 ? it.item_id : `${b.token}:${it.item_id}`,
          })),
        );
        const addedKeys = res.items.map((it) => `${res.token}:${it.item_id}`);
        setAccumulatedBatches(nextBatches);
        setSmartPreview({
          ...res,
          scanned_page_start: smartPreview.scanned_page_start ?? res.scanned_page_start,
          items: mergedItems,
          total: mergedItems.length,
        });
        setSelectedIds((prev) => new Set([...prev, ...addedKeys]));
      } else {
        setAccumulatedBatches(res.token ? [{ token: res.token, items: res.items }] : []);
        setSmartPreview(res);
        setSelectedIds(new Set(res.items.map((it) => it.item_id)));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSmartBusy(false);
    }
  }

  async function runSmartCommit() {
    if (!smartPreview || selectedIds.size === 0 || smartBusy) return;
    const batchesToCommit =
      accumulatedBatches.length > 0
        ? accumulatedBatches
        : smartPreview.token
          ? [{ token: smartPreview.token, items: smartPreview.items }]
          : [];
    if (batchesToCommit.length === 0) return;
    setSmartBusy(true);
    setError("");
    try {
      let totalImported = 0;
      for (let bIdx = 0; bIdx < batchesToCommit.length; bIdx += 1) {
        const batch = batchesToCommit[bIdx];
        const prefix = bIdx === 0 ? "" : `${batch.token}:`;
        const batchSelected: string[] = [];
        const batchOverrides: Array<Record<string, unknown>> = [];
        for (const it of batch.items) {
          const uiKey = `${prefix}${it.item_id}`;
          if (!selectedIds.has(uiKey)) continue;
          batchSelected.push(it.item_id);
          const ov = editedOverrides[uiKey];
          if (ov) {
            batchOverrides.push({ item_id: it.item_id, ...ov });
          }
        }
        if (batchSelected.length === 0) continue;
        const res = await smartCommitQuestions({
          token: batch.token,
          selected_ids: batchSelected,
          overrides: batchOverrides,
          target,
        });
        totalImported += res.imported_count;
      }
      onImported(t("closedLoop.smartImportSuccess", { count: totalImported }));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSmartBusy(false);
    }
  }

  function toggleItem(itemId: string) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(itemId)) {
        next.delete(itemId);
      } else {
        next.add(itemId);
      }
      return next;
    });
  }

  const anyBusy = busy || smartBusy;

  return (
    <section
      aria-labelledby="practice-import-title"
      className="mb-6 rounded-2xl border border-border bg-card p-5 sm:p-6"
    >
      <div className="flex items-center justify-between gap-3">
        <h2 id="practice-import-title" className="flex items-center gap-2 text-base font-semibold">
          <FileSpreadsheet size={18} />
          {t("Import questions")}
        </h2>
        <button
          type="button"
          onClick={onClose}
          disabled={anyBusy}
          aria-label={t("Close import")}
          className="rounded-lg p-2 hover:bg-muted disabled:opacity-50"
        >
          <X size={17} />
        </button>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm">
          {t("Import into")}
          <select
            value={target}
            disabled={anyBusy}
            onChange={(event) => {
              setTarget(event.target.value as typeof target);
              setPreview(null);
              setSmartPreview(null);
              setFilename("");
            }}
            className="rounded-lg border border-border bg-background p-2"
          >
            <option value="bank">{t("Question Bank")}</option>
            <option value="mistakes">{t("Mistakes")}</option>
          </select>
        </label>
      </div>

      {/* Round 60 P0: Multimodal Smart Question Harvester */}
      <div
        data-testid="smart-question-harvester"
        className="mt-4 rounded-xl border border-primary/25 bg-primary/[0.03] p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex items-center gap-1.5 rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-medium text-primary">
            <Sparkles size={13} aria-hidden="true" />
            <span>{t("closedLoop.smartImportBadge")}</span>
          </div>
          <input
            ref={smartFileInputRef}
            type="file"
            data-testid="smart-import-file-input"
            accept="image/*,.pdf,.md,.txt"
            disabled={anyBusy}
            onChange={(event) => {
              void attachSmartFile(event.target.files?.[0]);
              event.target.value = "";
            }}
            className="hidden"
          />
          <button
            type="button"
            data-testid="smart-import-upload-btn"
            disabled={anyBusy}
            onClick={() => smartFileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-primary/30 bg-background px-3 py-1.5 text-xs font-medium text-foreground hover:bg-muted disabled:opacity-50"
          >
            <Camera size={14} aria-hidden="true" />
            <span>{t("closedLoop.smartImportFileBtn")}</span>
          </button>
        </div>

        <h3 className="mt-2 text-sm font-semibold text-foreground">
          {t("closedLoop.smartImportTitle")}
        </h3>
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
          {t("closedLoop.smartImportDesc")}
        </p>

        {smartFile && (
          <div className="mt-3 flex flex-wrap items-center gap-2.5">
            <div
              data-testid="smart-import-attached-pill"
              className="inline-flex items-center gap-2 rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-medium"
            >
              <span>{t("closedLoop.smartImportImageAttached", { name: smartFile.name })}</span>
              <button
                type="button"
                onClick={() => {
                  setSmartFile(null);
                  setPageStartDraft("");
                  setPageEndDraft("");
                  setSmartPreview(null);
                  setAccumulatedBatches([]);
                  setEditedOverrides({});
                  setEditingItemId(null);
                  setSelectedIds(new Set());
                }}
                aria-label={t("closedLoop.smartImportClearAttachment")}
                className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <X size={13} aria-hidden="true" />
              </button>
            </div>
            {isSmartPdf && (
              <div
                data-testid="smart-import-pdf-range-controls"
                className="inline-flex flex-wrap items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1 text-xs text-muted-foreground"
              >
                <span>{t("closedLoop.smartImportPageRangeLabel")}</span>
                <input
                  type="number"
                  min={1}
                  data-testid="smart-import-page-start"
                  aria-label={t("closedLoop.smartImportPageStart")}
                  placeholder="1"
                  value={pageStartDraft}
                  disabled={anyBusy}
                  onChange={(e) => setPageStartDraft(e.target.value)}
                  className="w-14 rounded-md border border-border bg-card px-1.5 py-0.5 text-xs tabular-nums text-foreground"
                />
                <span>–</span>
                <input
                  type="number"
                  min={1}
                  data-testid="smart-import-page-end"
                  aria-label={t("closedLoop.smartImportPageEnd")}
                  placeholder="20"
                  value={pageEndDraft}
                  disabled={anyBusy}
                  onChange={(e) => setPageEndDraft(e.target.value)}
                  className="w-14 rounded-md border border-border bg-card px-1.5 py-0.5 text-xs tabular-nums text-foreground"
                />
                <span className="text-[11px]">{t("closedLoop.smartImportPdfRangeHint")}</span>
              </div>
            )}
          </div>
        )}

        <label className="mt-3 block text-xs font-medium text-foreground">
          <span>{t("closedLoop.smartImportTextLabel")}</span>
          <textarea
            rows={4}
            data-testid="smart-import-textarea"
            disabled={anyBusy}
            value={smartText}
            onPaste={handleSmartPaste}
            onChange={(event) => setSmartText(event.target.value)}
            placeholder={t("closedLoop.smartImportPlaceholder")}
            className="mt-1.5 block w-full rounded-xl border border-border bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-none"
          />
        </label>

        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button
            type="button"
            data-testid="smart-import-extract-btn"
            disabled={anyBusy || (!smartText.trim() && !smartFile)}
            onClick={() => void runSmartExtract()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-medium text-primary-foreground disabled:opacity-40"
          >
            {smartBusy ? (
              <Loader2 size={14} className="animate-spin" aria-hidden="true" />
            ) : (
              <Sparkles size={14} aria-hidden="true" />
            )}
            <span>
              {smartBusy
                ? t("closedLoop.smartImportExtracting")
                : t("closedLoop.smartImportExtractBtn")}
            </span>
          </button>
        </div>

        {smartPreview && smartPreview.vision_required && (
          <div
            data-testid="smart-import-vision-required"
            className="mt-4 space-y-2 rounded-xl border border-warning/30 bg-warning/5 p-3.5 text-xs text-foreground"
          >
            <p className="font-semibold">
              {t("snip_vision_required_title", {
                defaultValue: "需要视觉模型或手动补录题干",
              })}
            </p>
            <p className="leading-relaxed text-muted-foreground">
              {smartPreview.vision_message ||
                t("snip_vision_required_fallback", {
                  defaultValue:
                    "当前主模型不支持图片识题且未配置视觉辅助模型。请前往「文档解析」配置视觉眼睛，或在上方文本框直接手动粘贴题干。",
                })}
            </p>
            <Link
              prefetch={false}
              href="/settings/document-parsing"
              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground transition hover:opacity-90"
            >
              {t("snip_configure_vision_cta", { defaultValue: "去配置视觉眼睛" })}
            </Link>
          </div>
        )}

        {smartPreview && (!smartPreview.vision_required || smartPreview.items.length > 0) && (
          <div data-testid="smart-import-preview-list" className="mt-4 space-y-3 border-t border-border pt-3">
            <p className="text-xs font-semibold text-foreground">
              {t("closedLoop.smartImportPreviewHeader", {
                source: smartPreview.source_label,
                count: smartPreview.total,
              })}
            </p>
            {typeof smartPreview.total_pages === "number" && smartPreview.total_pages > 1 && (
              <div
                data-testid="smart-import-page-window-bar"
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-primary/25 bg-primary/[0.06] px-3 py-2 text-xs"
              >
                <span className="font-medium text-foreground tabular-nums">
                  {t("closedLoop.smartImportPageWindowSummary", {
                    start: smartPreview.scanned_page_start ?? 1,
                    end: smartPreview.scanned_page_end ?? smartPreview.total_pages,
                    total: smartPreview.total_pages,
                  })}
                </span>
                {smartPreview.has_more_pages && typeof smartPreview.next_page_start === "number" && (
                  <button
                    type="button"
                    data-testid="smart-import-scan-next-btn"
                    disabled={anyBusy}
                    onClick={() => {
                      const nextStart = smartPreview.next_page_start!;
                      const windowStep = smartPreview.vision_mode === "scanned_pdf_vlm" ? 4 : 19;
                      const nextEnd = Math.min(smartPreview.total_pages!, nextStart + windowStep);
                      void runSmartExtract({ pageStart: nextStart, pageEnd: nextEnd, append: true });
                    }}
                    className="inline-flex items-center gap-1 rounded-md border border-primary/35 bg-card px-2.5 py-1 text-[11px] font-semibold text-primary hover:bg-primary/10 disabled:opacity-45"
                  >
                    {t("closedLoop.smartImportScanNextBtn", {
                      start: smartPreview.next_page_start,
                      end: Math.min(smartPreview.total_pages, smartPreview.next_page_start + 19),
                    })}
                  </button>
                )}
              </div>
            )}
            <ol className="max-h-72 space-y-2 overflow-y-auto pr-1">
              {smartPreview.items.map((item) => {
                const checked = selectedIds.has(item.item_id);
                const ov = editedOverrides[item.item_id];
                const displayQuestion = ov?.question ?? item.question;
                const displayAnswer = ov?.correct_answer ?? item.correct_answer;
                const displayExplanation = ov?.explanation ?? item.explanation ?? "";
                const isEditing = editingItemId === item.item_id;
                return (
                  <li
                    key={item.item_id}
                    className="rounded-xl border border-border bg-background p-3 text-sm"
                  >
                    <div className="flex items-start gap-2.5">
                      <input
                        type="checkbox"
                        checked={checked}
                        aria-label={displayQuestion.slice(0, 40)}
                        onChange={() => toggleItem(item.item_id)}
                        className="mt-1 rounded border-border"
                      />
                      <div className="min-w-0 flex-1 space-y-1.5">
                        {isEditing ? (
                          <div className="space-y-2" data-testid={`smart-import-editor-${item.item_id}`}>
                            <textarea
                              aria-label={t("Question")}
                              rows={3}
                              value={displayQuestion}
                              onChange={(e) =>
                                setEditedOverrides((prev) => ({
                                  ...prev,
                                  [item.item_id]: { ...prev[item.item_id], question: e.target.value },
                                }))
                              }
                              className="w-full rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs text-foreground"
                            />
                            <input
                              aria-label={t("Correct answer")}
                              type="text"
                              value={displayAnswer}
                              placeholder={t("Correct answer")}
                              onChange={(e) =>
                                setEditedOverrides((prev) => ({
                                  ...prev,
                                  [item.item_id]: {
                                    ...prev[item.item_id],
                                    correct_answer: e.target.value,
                                  },
                                }))
                              }
                              className="w-full rounded-lg border border-border bg-card px-2.5 py-1 text-xs text-foreground"
                            />
                            <input
                              aria-label={t("Explanation")}
                              type="text"
                              value={displayExplanation}
                              placeholder={t("Explanation")}
                              onChange={(e) =>
                                setEditedOverrides((prev) => ({
                                  ...prev,
                                  [item.item_id]: {
                                    ...prev[item.item_id],
                                    explanation: e.target.value,
                                  },
                                }))
                              }
                              className="w-full rounded-lg border border-border bg-card px-2.5 py-1 text-xs text-foreground"
                            />
                            <button
                              type="button"
                              onClick={() => setEditingItemId(null)}
                              className="rounded-md bg-primary/12 px-2.5 py-1 text-[11px] font-medium text-primary hover:bg-primary/20"
                            >
                              {t("Done editing")}
                            </button>
                          </div>
                        ) : (
                          <>
                            <div className="text-sm leading-relaxed text-foreground">
                              <MarkdownRenderer content={displayQuestion} />
                            </div>
                            {(() => {
                              const choiceEntries = filterChoiceOptionEntries(
                                item.options as Record<string, unknown> | undefined,
                              );
                              return choiceEntries.length > 0 ? (
                                <div className="grid grid-cols-1 gap-1 text-xs text-muted-foreground sm:grid-cols-2">
                                  {choiceEntries.map(([k, v]) => (
                                    <div key={k} className="flex items-baseline gap-1 min-w-0">
                                      <span className="shrink-0 font-semibold text-foreground">{k}.</span>
                                      <MarkdownRenderer
                                        variant="compact"
                                        className="min-w-0 truncate [&_p]:inline"
                                        content={v}
                                      />
                                    </div>
                                  ))}
                                </div>
                              ) : null;
                            })()}
                            <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                              <span className="inline-flex flex-wrap items-baseline gap-1">
                                <span>{t("Correct answer")}:</span>
                                <span className="font-semibold text-foreground [&_p]:inline">
                                  <MarkdownRenderer
                                    variant="compact"
                                    className="inline [&_p]:inline"
                                    content={displayAnswer}
                                  />
                                </span>
                              </span>
                              {item.verified_by_solver ? (
                                <span className="inline-flex items-center gap-1 rounded-full bg-success/10 px-2 py-0.5 text-[11px] font-medium text-success">
                                  <CheckCircle2 size={11} aria-hidden="true" />
                                  {t("closedLoop.smartImportVerifiedBadge")}
                                </span>
                              ) : (
                                <span className="inline-flex items-center gap-1 rounded-full bg-warning/10 px-2 py-0.5 text-[11px] font-medium text-warning-foreground">
                                  {t("closedLoop.smartImportUnverifiedBadge")}
                                </span>
                              )}
                              {item.tags?.length > 0 && <span>· {item.tags.join(" / ")}</span>}
                              <button
                                type="button"
                                data-testid={`smart-import-edit-btn-${item.item_id}`}
                                onClick={() => setEditingItemId(item.item_id)}
                                className="ml-auto rounded-md border border-border px-2 py-0.5 text-[11px] font-medium text-foreground hover:bg-muted"
                              >
                                {t("Edit")}
                              </button>
                            </div>
                          </>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ol>
            <button
              type="button"
              data-testid="smart-import-commit-btn"
              disabled={anyBusy || selectedIds.size === 0}
              onClick={() => void runSmartCommit()}
              className="rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground disabled:opacity-40"
            >
              {t("closedLoop.smartImportCommitBtn", { count: selectedIds.size })}
            </button>
          </div>
        )}
      </div>

      {/* Existing Spreadsheet / JSON Bulk Import (kept 100% accessible) */}
      <div className="mt-5 border-t border-border pt-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs font-semibold text-muted-foreground">
            {t("closedLoop.smartImportTableDivider")}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            {(["xlsx", "csv"] as const).map((format) => (
              <button
                key={format}
                type="button"
                onClick={() => {
                  void downloadPracticeTemplate(format).catch((err) => setError(String(err)));
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-muted"
              >
                <Download size={14} />
                {t("Download {{format}} template", { format: format.toUpperCase() })}
              </button>
            ))}
          </div>
        </div>
        <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">
          {t("practiceImport.formats")}
        </p>
        <label className="mt-3 block rounded-xl border border-dashed border-border bg-muted/20 p-4 text-sm">
          <span className="mb-2 block font-medium">{t("Choose a question file")}</span>
          <input
            key={target}
            type="file"
            accept=".xlsx,.csv,.tsv,.json,.apkg"
            disabled={anyBusy}
            onChange={(event) => {
              void select(event.target.files?.[0]);
              event.target.value = "";
            }}
            className="block w-full text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-primary/10 file:px-3 file:py-2 file:text-primary"
          />
          <span className="mt-2 block text-xs text-muted-foreground">
            {t(
              "Question and answer are required. Use tags to organize imported questions. Review the preview before saving.",
            )}
          </span>
        </label>
      </div>

      {busy && (
        <p role="status" className="mt-3 flex items-center gap-2 text-sm">
          <Loader2 size={16} className="animate-spin" />
          {t("Processing…")}
        </p>
      )}
      {error && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {error}
        </p>
      )}
      {preview && (
        <div className="mt-4 space-y-3">
          <p className="break-all text-sm font-medium">
            {filename} ·{" "}
            {t("{{valid}} of {{total}} rows are valid", {
              valid: preview.valid,
              total: preview.source_total ?? preview.total,
            })}
          </p>
          {(partial || preview.warnings?.length || preview.match_only_count) ? (
            <div
              role={partial ? "alert" : "status"}
              className="space-y-2 rounded-lg border border-border bg-muted/30 p-3 text-sm"
            >
              <p className="font-medium">
                {t("practiceImport.coverage", {
                  total: preview.source_total ?? preview.total,
                  omitted: preview.omitted_count ?? 0,
                  matched: preview.match_only_count ?? 0,
                  reviews: preview.revlog_omitted_count ?? 0,
                })}
              </p>
              {preview.warnings?.map((warning) => (
                <p key={warning}>{warning}</p>
              ))}
              {partial && preview.token && (
                <label className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    disabled={anyBusy}
                    checked={acceptedPartial}
                    onChange={(event) => setAcceptedPartial(event.target.checked)}
                  />
                  {t("practiceImport.acceptPartial")}
                </label>
              )}
            </div>
          ) : null}
          {preview.errors.length > 0 && (
            <div
              role="alert"
              className="max-h-40 overflow-auto rounded-lg bg-destructive/5 p-3 text-sm text-destructive"
            >
              <p className="mb-2 font-medium">
                {t("Nothing has been imported. Fix these rows and select the file again.")}
              </p>
              {preview.errors.map((rowErr) => (
                <p key={rowErr.row}>
                  {t("Row {{row}}", { row: rowErr.row })}: {rowErr.message}
                </p>
              ))}
            </div>
          )}
          <ol className="divide-y divide-border rounded-lg border border-border px-3">
            {preview.samples.map((question, index) => (
              <li key={index} className="py-3 text-sm">
                <p className="line-clamp-2">
                  <InlineMathText text={question.question} inlineDisplayMath />
                </p>
                <p className="mt-1 truncate text-xs text-muted-foreground">
                  {t("Correct answer")}:{" "}
                  <InlineMathText text={question.correct_answer || ""} inlineDisplayMath />
                  {question.tags.length ? ` · ${question.tags.join(" / ")}` : ""}
                </p>
              </li>
            ))}
          </ol>
          <p className="text-xs text-muted-foreground">
            {t(
              "Existing questions are kept. Identical imports are skipped and their tags are combined.",
            )}
          </p>
          <button
            type="button"
            disabled={anyBusy || !preview.token || (partial && !acceptedPartial)}
            onClick={() => void commit()}
            className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground disabled:opacity-40"
          >
            {t("Confirm import")}
          </button>
        </div>
      )}
    </section>
  );
}
