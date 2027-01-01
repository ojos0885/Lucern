"use client";

import { useEffect, useState } from "react";
import { Dialog } from "@/shared/ui/Dialog";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import Tooltip from "@/shared/ui/Tooltip";
import { WorksheetPreview } from "./export/WorksheetPreview";
import {
  Camera,
  Check,
  Download,
  FileSpreadsheet,
  FileText,
  FolderOpen,
  FolderSync,
  ListOrdered,
  Loader2,
  Package,
  Printer,
  Send,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { formatReadableKcLabel } from "@/lib/kc-labels";
import { WarmSelect } from "@/shared/ui/WarmSelect";
import {
  downloadPracticeExport,
  fetchPracticeExportFilters,
  fetchPracticeWorksheet,
  importFromObsidianVault,
  listObsidianVaults,
  pushPracticeToAnkiConnect,
  syncToObsidianVault,
  type ObsidianVaultOption,
  type PracticeExportFiltersResponse,
  type PracticeExportRow,
  type PracticeExportScope,
} from "@/lib/practice-export-api";
import {
  downloadBlankSelfTestSheet,
  gradeWorksheetReturn,
  parseWorksheetPhoto,
  type WorksheetGradeReturnResponse,
} from "@/lib/r83-batch4-api";
import { hasDesktopDirectoryPicker, pickDesktopDirectory } from "@/lib/desktop-picker";

export interface PracticeExportModalProps {
  open: boolean;
  onClose: () => void;
  workspaceId?: string;
  selectedEntryIds?: number[];
  /** Optional active-queue IDs strictly for zero-printer scratchpad matching (never locks export filters — R15-MED-03). */
  scratchpadCandidateIds?: number[];
  defaultScope?: PracticeExportScope;
  initialOpenReturn?: boolean;
  subjectId?: string;
  moduleId?: string;
  /** Optional known mistake/item count so empty-bank presets can disable upfront before filters resolve. */
  totalAvailableCount?: number;
}

/**
 * Zero-lock-in Practice Export & Vector KaTeX Dual-Section A4 Redo Worksheet (Phase 2 · Batch 2.2).
 */
export function PracticeExportModal({
  open,
  onClose,
  workspaceId,
  selectedEntryIds,
  scratchpadCandidateIds,
  defaultScope = "mistakes",
  initialOpenReturn = false,
  subjectId = "",
  moduleId = "",
  totalAvailableCount,
}: PracticeExportModalProps) {
  const { t, i18n } = useTranslation();
  const [scope, setScope] = useState<PracticeExportScope>(defaultScope);
  const [materialId, setMaterialId] = useState("");
  const [kcTag, setKcTag] = useState("");
  const [filters, setFilters] = useState<PracticeExportFiltersResponse>({
    materials: [],
    kcs: [],
  });
  const [filtersLoaded, setFiltersLoaded] = useState(false);
  const [mistakeCount, setMistakeCount] = useState<number | null>(null);
  const [totalBankCount, setTotalBankCount] = useState<number | null>(null);
  const [activePreset, setActivePreset] = useState<"default" | "top20_frequent">("default");
  const [deckName, setDeckName] = useState("Lucern · Spaced Review");
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [worksheetRows, setWorksheetRows] = useState<PracticeExportRow[] | null>(null);
  const [obsidianVaults, setObsidianVaults] = useState<ObsidianVaultOption[]>([]);
  const [obsidianPath, setObsidianPath] = useState("");
  const [obsidianSubfolder, setObsidianSubfolder] = useState("");
  const [includeHighlights, setIncludeHighlights] = useState(false);
  const [obsidianPreview, setObsidianPreview] = useState<Array<{ question: string; correct_answer: string }>>([]);
  const [previewedSelection, setPreviewedSelection] = useState("");
  const currentSelection = JSON.stringify([obsidianPath.trim(), obsidianSubfolder.trim(), includeHighlights]);
  const previewReady = currentSelection === previewedSelection && obsidianPreview.length > 0;
  const [activeTab, setActiveTab] = useState<"export" | "sync">("export");
  const [returnOpen, setReturnOpen] = useState(initialOpenReturn);
  const [returnSheetId, setReturnSheetId] = useState("");
  const [returnAnswersText, setReturnAnswersText] = useState("");
  const [returnMatchedPreview, setReturnMatchedPreview] = useState<string>("");
  const [returnResult, setReturnResult] = useState<WorksheetGradeReturnResponse | null>(null);
  const canPickDir = hasDesktopDirectoryPicker();

  const effectiveIds =
    selectedEntryIds && selectedEntryIds.length > 0 ? selectedEntryIds : undefined;
  const scratchpadCandidates =
    effectiveIds ??
    (scratchpadCandidateIds && scratchpadCandidateIds.length > 0
      ? scratchpadCandidateIds
      : undefined);

  useEffect(() => {
    if (!open) return;
    // R15-LOW-01: Reset transient banners, results & default tab cleanly every time the persistent modal reopens
    setScope(defaultScope);
    setActivePreset("default");
    setFiltersLoaded(false);
    setMistakeCount(null);
    setTotalBankCount(null);
    setActiveTab("export");
    setReturnOpen(Boolean(initialOpenReturn));
    setErrorMsg("");
    setStatusMsg("");
    setReturnResult(null);
    setReturnMatchedPreview("");
    let active = true;
    if (!effectiveIds) {
      void fetchPracticeExportFilters(workspaceId)
        .then((res) => {
          if (!active || !res) return;
          setFilters(res);
          setFiltersLoaded(true);
          const ext = res as PracticeExportFiltersResponse & {
            mistake_count?: number;
            total_count?: number;
          };
          setMistakeCount(typeof ext.mistake_count === "number" ? ext.mistake_count : null);
          setTotalBankCount(typeof ext.total_count === "number" ? ext.total_count : null);
        })
        .catch(() => {});
    }
    void listObsidianVaults(workspaceId)
      .then((res) => {
        if (!active || !res) return;
        const list = Array.isArray(res.vaults) ? res.vaults : [];
        setObsidianVaults(list);
        setObsidianPath((cur) => cur || list[0]?.vault_path || "");
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [open, defaultScope, initialOpenReturn, effectiveIds, workspaceId]);

  useEffect(() => {
    if (!open) return;
    const clearPrintClass = () => {
      document.body.classList.remove("tarn-printing-worksheet");
    };
    window.addEventListener("afterprint", clearPrintClass);
    return () => {
      window.removeEventListener("afterprint", clearPrintClass);
      clearPrintClass();
    };
  }, [open, onClose]);

  const triggerIsolatedPrint = () => {
    if (typeof window === "undefined") return;
    document.body.classList.add("tarn-printing-worksheet");
    window.print();
    window.setTimeout(() => {
      document.body.classList.remove("tarn-printing-worksheet");
    }, 1000);
  };

  if (!open) return null;

  const isEmptyMistakeBank =
    !effectiveIds &&
    ((typeof totalAvailableCount === "number" && totalAvailableCount <= 0) ||
      (mistakeCount !== null
        ? mistakeCount <= 0
        : totalBankCount !== null
          ? totalBankCount <= 0
          : filtersLoaded &&
            !(scratchpadCandidates && scratchpadCandidates.length > 0) &&
            filters.materials.length === 0 &&
            filters.kcs.length === 0));

  const showEmptyBankNotice =
    !errorMsg && !statusMsg && activeTab === "export" && isEmptyMistakeBank;
  const showTaxonomyScopeNotice =
    !errorMsg && !statusMsg && !showEmptyBankNotice && !effectiveIds && Boolean(subjectId || moduleId);

  const formatExportError = (err: unknown): string => {
    const msg = err instanceof Error ? err.message : String(err);
    if (/no matching practice items|HTTP 404/i.test(msg)) {
      return t("export_empty_rows", {
        defaultValue: "当前筛选范围内暂无题目可生成重做卷。",
      });
    }
    return msg;
  };

  const triggerDownload = async (format: "apkg" | "markdown" | "csv") => {
    setBusyAction(format);
    setErrorMsg("");
    setStatusMsg("");
    try {
      const { blob, filename } = await downloadPracticeExport(
        {
          format,
          scope,
          entry_ids: effectiveIds,
          material_id: effectiveIds ? "" : materialId,
          kc_tag: effectiveIds ? "" : kcTag,
          ...(effectiveIds ? {} : { ...(subjectId ? { subject_id: subjectId } : {}), ...(moduleId ? { module_id: moduleId } : {}) }),
          deck_name: deckName.trim() || "Lucern · Spaced Review",
        },
        workspaceId,
      );
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setStatusMsg(
        t("export_download_ready", {
          filename,
          defaultValue: `已导出 ${filename}`,
        }),
      );
    } catch (err) {
      setErrorMsg(formatExportError(err));
    } finally {
      setBusyAction(null);
    }
  };

  const triggerBlankSelfTestDownload = async (overridePreset?: "default" | "top20_frequent") => {
    const chosenPreset = overridePreset ?? activePreset;
    setBusyAction("blank_self_test");
    setErrorMsg("");
    setStatusMsg("");
    try {
      const lang: "zh" | "en" = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
      const blankPayload = {
        scope: chosenPreset === "top20_frequent" ? ("mistakes" as const) : scope,
        preset: chosenPreset,
        format: "html" as const,
        entry_ids: effectiveIds,
        material_id: effectiveIds ? "" : materialId,
        kc_tag: effectiveIds ? "" : kcTag,
        ...(effectiveIds ? {} : { ...(subjectId ? { subject_id: subjectId } : {}), ...(moduleId ? { module_id: moduleId } : {}) }),
        title: deckName.trim() || undefined,
        language: lang,
        limit: chosenPreset === "top20_frequent" ? 20 : 30,
        include_qr: chosenPreset === "top20_frequent",
      };
      const { blob, filename } = await downloadBlankSelfTestSheet(blankPayload);
      const downloadName =
        chosenPreset === "top20_frequent" && filename === "lucern_blank_self_test.html"
          ? "lucern_top20_frequent_mistakes.html"
          : filename;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = downloadName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setStatusMsg(t("r83.export.blankSelfTestReady", { filename: downloadName }));
    } catch (err) {
      setErrorMsg(formatExportError(err));
    } finally {
      setBusyAction(null);
    }
  };

  const handleWorksheetPhotoUpload = async (file: File | null) => {
    if (!file) return;
    setBusyAction("worksheet_photo");
    setErrorMsg("");
    setStatusMsg("");
    try {
      const res = await parseWorksheetPhoto(file);
      if (res.worksheet_id) {
        setReturnSheetId(res.worksheet_id);
      }
      if (res.lines_text) {
        setReturnAnswersText(res.lines_text);
      }
      if (res.status === "parsed") {
        setStatusMsg(t("r83.export.worksheetPhotoParsed", { count: res.items.length }));
      } else if (res.status === "vision_not_configured" || res.status === "vision_unavailable") {
        setStatusMsg(t("r83.export.worksheetPhotoOffline"));
      } else {
        setStatusMsg(t("r83.export.worksheetPhotoEmpty"));
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(null);
    }
  };

  const handleWorksheetPaste = (e: React.ClipboardEvent) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    for (const item of Array.from(items)) {
      if (item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (file) {
          e.preventDefault();
          void handleWorksheetPhotoUpload(file);
          return;
        }
      }
    }
  };

  const handleWorksheetReturnSubmit = async () => {
    // Comfort upgrade: auto-generate a scratch-paper sheet ID when user didn't print an A4 QR sheet
    const wsId =
      returnSheetId.trim() ||
      `scratch_${Date.now().toString(36)}`;
    if (!returnSheetId.trim()) {
      setReturnSheetId(wsId);
    }
    const parsedItems: Array<{ entry_id: number; transcribed_answer: string }> = [];
    const unresolvedLines: string[] = [];
    for (const rawLine of returnAnswersText.split(/\r?\n/)) {
      const line = rawLine.trim();
      if (!line) continue;
      // 1. Explicit database anchor: "[#Q1] 42: ans" or "#42: ans"
      const explicitMatch = /^(?:\[#Q\d+\]\s*#?|#)(\d+)\s*[:：=]\s*(.*)$/i.exec(line);
      if (explicitMatch) {
        const entryId = Number.parseInt(explicitMatch[1], 10);
        if (Number.isFinite(entryId) && entryId > 0) {
          parsedItems.push({ entry_id: entryId, transcribed_answer: (explicitMatch[2] || "").trim() });
          continue;
        }
      }
      // 2. Sequential "Q1: ans" / "1. ans": ONLY map locally when worksheetRows or selectedEntryIds are known!
      // NEVER blindly coerce Q1 into DB primary key #1 (R10-HIGH-03).
      const seqMatch = /^(?:Q(\d+)|(\d+))\s*[:：=.、]\s*(.*)$/i.exec(line);
      if (seqMatch) {
        const num = Number.parseInt(seqMatch[1] || seqMatch[2] || "0", 10);
        const mappedFromSheet =
          worksheetRows && num >= 1 && num <= worksheetRows.length
            ? worksheetRows[num - 1]?.id
            : scratchpadCandidates && num >= 1 && num <= scratchpadCandidates.length
              ? scratchpadCandidates[num - 1]
              : undefined;
        if (typeof mappedFromSheet === "number" && mappedFromSheet > 0) {
          parsedItems.push({ entry_id: mappedFromSheet, transcribed_answer: (seqMatch[3] || "").trim() });
          continue;
        }
      }
      unresolvedLines.push(line);
    }
    const needsConfirmationCount = unresolvedLines.length;
    if (parsedItems.length === 0) {
      setErrorMsg(
        needsConfirmationCount > 0
          ? t("r83.export.scratchNeedsConfirmation", { count: needsConfirmationCount })
          : t("r83.export.worksheetReturnEmpty"),
      );
      return;
    }
    if (needsConfirmationCount > 0) {
      // R14-LOW-01 + R15-MED-04: Never silently drop unmatched scratch lines (keep errorMsg intact!)
      setErrorMsg(
        t("r83.export.scratchPartialUnmatched", {
          unmatched: needsConfirmationCount,
          matched: parsedItems.length,
        }),
      );
    } else {
      setErrorMsg("");
    }
    setBusyAction("worksheet_return");
    setStatusMsg("");
    try {
      const lang: "zh" | "en" = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
      const tz =
        typeof Intl !== "undefined"
          ? Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"
          : "UTC";
      const res = await gradeWorksheetReturn({
        worksheet_id: wsId,
        items: parsedItems,
        timezone: tz,
        language: lang,
      });
      setReturnResult(res);
      setStatusMsg(
        t("r83.export.worksheetReturnDone", {
          graded: res.graded_count,
          correct: res.correct_count,
          replayed: res.replayed_count,
        }),
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(null);
    }
  };

  const handleAnkiConnectPush = async () => {
    setBusyAction("anki_connect");
    setErrorMsg("");
    setStatusMsg("");
    try {
      const res = await pushPracticeToAnkiConnect(
        {
          scope,
          entry_ids: effectiveIds,
          material_id: effectiveIds ? "" : materialId,
          kc_tag: effectiveIds ? "" : kcTag,
          ...(effectiveIds ? {} : { ...(subjectId ? { subject_id: subjectId } : {}), ...(moduleId ? { module_id: moduleId } : {}) }),
          deck_name: deckName.trim() || "Lucern · Spaced Review",
        },
        workspaceId,
      );
      setStatusMsg(
        t("export_anki_connect_ok", {
          added: res.added,
          total: res.total,
          deck: res.deck_name,
          defaultValue: `已推送至桌面 Anki「${res.deck_name}」：新增 ${res.added} 张（共 ${res.total} 张）`,
        }),
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(null);
    }
  };

  const handleObsidianSync = async () => {
    const targetPath = obsidianPath.trim();
    if (!targetPath) return;
    setBusyAction("obsidian");
    setErrorMsg("");
    setStatusMsg("");
    try {
      const res = await syncToObsidianVault(
        {
          vault_path: targetPath,
          scope,
          entry_ids: effectiveIds,
          material_id: effectiveIds ? "" : materialId,
          kc_tag: effectiveIds ? "" : kcTag,
          ...(effectiveIds ? {} : { ...(subjectId ? { subject_id: subjectId } : {}), ...(moduleId ? { module_id: moduleId } : {}) }),
          include_materials: true,
        },
        workspaceId,
      );
      setStatusMsg(
        t("export_obsidian_sync_ok", {
          files: res.written_files.length,
          mistakes: res.mistakes_count,
          defaultValue: `已安全写回 Obsidian Vault 的 Lucern/ 目录：更新 ${res.written_files.length} 个文件（${res.mistakes_count} 题，手写笔记零覆盖）`,
        }),
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(null);
    }
  };

  const handlePickObsidianDir = async () => {
    const picked = await pickDesktopDirectory(
      t("export_obsidian_pick_title", { defaultValue: "选择 Obsidian Vault 文件夹" }),
    );
    if (picked) setObsidianPath(picked);
  };

  const handleObsidianReverseImport = async (preview = false) => {
    const targetPath = obsidianPath.trim();
    if (!targetPath || (!preview && !previewReady)) return;
    setPreviewedSelection("");
    setObsidianPreview([]);
    setBusyAction("obsidian_import");
    setErrorMsg("");
    setStatusMsg("");
    try {
      const res = await importFromObsidianVault(
        {
          vault_path: targetPath,
          subfolder: obsidianSubfolder.trim(),
          include_highlights: includeHighlights,
          preview_only: preview,
        },
        workspaceId,
      );
      if (preview) {
        setObsidianPreview(res.preview || []);
        setPreviewedSelection(currentSelection);
        setStatusMsg(t("export_obsidian_preview_count", { count: res.imported_count }));
        return;
      }
      setStatusMsg(
        t("export_obsidian_import_ok", {
          imported: res.imported_count,
          skipped: res.skipped_duplicates,
          files: res.files_scanned,
          defaultValue: `已从 Obsidian 导入 ${res.imported_count} 张闪卡入限流新题池（扫描 ${res.files_scanned} 篇笔记，跳过 ${res.skipped_duplicates} 张重复卡，已自动过滤 Lucern/ 回流）。`,
        }),
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(null);
    }
  };

  const handleLoadWorksheet = async (autoPrint = false) => {
    setBusyAction("worksheet");
    setActivePreset("default");
    setErrorMsg("");
    setStatusMsg("");
    try {
      const res = await fetchPracticeWorksheet(
        {
          scope,
          entry_ids: effectiveIds,
          material_id: effectiveIds ? "" : materialId,
          kc_tag: effectiveIds ? "" : kcTag,
          ...(effectiveIds ? {} : { ...(subjectId ? { subject_id: subjectId } : {}), ...(moduleId ? { module_id: moduleId } : {}) }),
          deck_name: deckName.trim() || "Lucern · A4 个人错题重做卷",
        },
        workspaceId,
      );
      setWorksheetRows(res.items);
      if (autoPrint && res.items.length > 0 && typeof window !== "undefined") {
        window.setTimeout(() => triggerIsolatedPrint(), 180);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(null);
    }
  };

  const handleLoadTop20FrequentWorksheet = async () => {
    if (isEmptyMistakeBank) return;
    setBusyAction("top20_frequent");
    setActivePreset("top20_frequent");
    setScope("mistakes");
    setErrorMsg("");
    setStatusMsg("");
    try {
      const defaultTitle = t("practiceExport.top20DefaultTitle");
      const trimmedDeck = deckName.trim();
      const resolvedTitle =
        trimmedDeck && trimmedDeck !== "Lucern · Spaced Review" ? trimmedDeck : defaultTitle;
      const top20Payload = {
        scope: "mistakes" as const,
        preset: "top20_frequent" as const,
        entry_ids: effectiveIds,
        material_id: effectiveIds ? "" : materialId,
        kc_tag: effectiveIds ? "" : kcTag,
        ...(effectiveIds
          ? {}
          : {
              ...(subjectId ? { subject_id: subjectId } : {}),
              ...(moduleId ? { module_id: moduleId } : {}),
            }),
        deck_name: resolvedTitle,
        limit: 20,
      };
      const res = await fetchPracticeWorksheet(top20Payload, workspaceId);
      const ext = res as typeof res & { worksheet_id?: string };
      setWorksheetRows(res.items);
      setDeckName(resolvedTitle);
      if (ext.worksheet_id) {
        setReturnSheetId(ext.worksheet_id);
      }
      if (res.items.length === 0) {
        setErrorMsg(t("practiceExport.top20EmptyBankBanner"));
      } else if (ext.worksheet_id) {
        setStatusMsg(
          t("practiceExport.top20LoadedStatus", {
            count: res.items.length,
            worksheetId: ext.worksheet_id,
          }),
        );
      } else {
        setStatusMsg(
          t("practiceExport.top20LoadedNoSheetStatus", {
            count: res.items.length,
          }),
        );
      }
    } catch (err) {
      setErrorMsg(formatExportError(err));
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} size="xl" closeLabel={t("Close")}
      title={t("export_modal_title", { defaultValue: "导出错题与生成 A4 重做卷" })}
      description={t("export_modal_subtitle", { defaultValue: "支持标准 Anki .apkg、AnkiConnect 直推、Markdown/CSV 与矢量公式 A4 错题重做卷（零数据锁定）" })}
      className="practice-export-dialog">
      <style>{`@media print {
        body.tarn-printing-worksheet > :not([data-dialog-layer]:has(.practice-export-dialog)) { display: none !important; }
        [data-dialog-layer]:has(.practice-export-dialog), .practice-export-dialog, .practice-export-dialog > div { position: static; display: block; max-height: none; max-width: none; padding: 0; overflow: visible; border: 0; box-shadow: none; background: transparent; }
        .practice-export-dialog > header { display: none; }
      }`}</style>
      <div data-testid="practice-export-modal" className="space-y-5">
          {showTaxonomyScopeNotice && (
            <SemanticCallout tone="info" data-testid="export-taxonomy-scope-notice">
              {t("reviewWorkbench.export.scopedFilterNotice", {
                scope: [subjectId, moduleId]
                  .filter(Boolean)
                  .map((tok) => formatReadableKcLabel(tok, t))
                  .join(" · "),
              })}
            </SemanticCallout>
          )}
          {showEmptyBankNotice && (
            <SemanticCallout tone="info" data-testid="export-empty-bank-notice">
              {t("practiceExport.top20EmptyBankBanner")}
            </SemanticCallout>
          )}
          <div className="grid gap-3 sm:grid-cols-2 print:hidden">
            <label className="flex flex-col gap-1.5 text-xs font-medium">
              <span>{t("export_scope_label", { defaultValue: "导出范围" })}</span>
              {effectiveIds ? (
                <div className="flex h-9 items-center rounded-lg border border-[var(--border)] bg-[var(--muted)] px-3 text-xs">
                  {t("export_selected_count", {
                    count: effectiveIds.length,
                    defaultValue: `已勾选 ${effectiveIds.length} 道题目`,
                  })}
                </div>
              ) : (
                <WarmSelect
                  testId="export-scope-select"
                  ariaLabel={t("export_scope_label", { defaultValue: "导出范围" })}
                  value={scope}
                  onChange={(next) => {
                    setScope(next as PracticeExportScope);
                    setActivePreset("default");
                    setWorksheetRows(null);
                  }}
                  options={[
                    {
                      value: "mistakes",
                      label: t("export_scope_mistakes", { defaultValue: "活跃错题本 (推荐)" }),
                    },
                    {
                      value: "due",
                      label: t("export_scope_due", { defaultValue: "今日到期复习卡" }),
                    },
                    {
                      value: "all",
                      label: t("export_scope_all", { defaultValue: "全部已收录题目" }),
                    },
                  ]}
                  className="w-full"
                />
              )}
            </label>

            <label className="flex flex-col gap-1.5 text-xs font-medium">
              <span>{t("export_deck_label", { defaultValue: "卡组 / 试卷标题" })}</span>
              <input
                type="text"
                data-testid="export-deck-input"
                value={deckName}
                onChange={(e) => setDeckName(e.target.value)}
                maxLength={100}
                className="h-9 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-xs text-[var(--foreground)]"
              />
            </label>

            {!effectiveIds && filters.materials.length > 0 && (
              <div className="flex flex-col gap-1.5 text-xs font-medium">
                <span>{t("export_filter_material", { defaultValue: "按教材 / 来源筛选" })}</span>
                <WarmSelect
                  testId="export-material-select"
                  ariaLabel={t("export_filter_material", { defaultValue: "按教材 / 来源筛选" })}
                  value={materialId}
                  onChange={(next) => {
                    setMaterialId(next);
                    setActivePreset("default");
                    setWorksheetRows(null);
                  }}
                  options={[
                    {
                      value: "",
                      label: t("export_filter_all_materials", { defaultValue: "全部教材 / 来源" }),
                    },
                    ...filters.materials.map((m) => ({
                      value: m.id,
                      label: `${m.title} (${m.count})`,
                    })),
                  ]}
                  className="w-full"
                />
              </div>
            )}

            {!effectiveIds && filters.kcs.length > 0 && (
              <div className="flex flex-col gap-1.5 text-xs font-medium">
                <span>{t("export_filter_kc", { defaultValue: "按知识点筛选" })}</span>
                <WarmSelect
                  testId="export-kc-select"
                  ariaLabel={t("export_filter_kc", { defaultValue: "按知识点筛选" })}
                  value={kcTag}
                  onChange={(next) => {
                    setKcTag(next);
                    setActivePreset("default");
                    setWorksheetRows(null);
                  }}
                  options={[
                    {
                      value: "",
                      label: t("export_filter_all_kcs", { defaultValue: "全部知识点" }),
                    },
                    ...filters.kcs.map((k) => ({
                      value: k.tag,
                      label: `${formatReadableKcLabel(
                        k.tag,
                        t,
                      )} (${k.count})`,
                    })),
                  ]}
                  className="w-full"
                />
              </div>
            )}
          </div>

          <div
            role="tablist"
            aria-label={t("export_modal_title", { defaultValue: "导出与同步模式" })}
            className="inline-flex rounded-xl border border-[var(--border)] bg-[var(--background)] p-1 text-xs print:hidden"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "export"}
              data-testid="export-tab-export"
              onClick={() => setActiveTab("export")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 font-semibold transition ${
                activeTab === "export"
                  ? "border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] shadow-xs"
                  : "border border-transparent text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              <Printer size={13} aria-hidden="true" />
              <span>{t("export_tab_export", { defaultValue: "导出与打印" })}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "sync"}
              data-testid="export-tab-sync"
              onClick={() => setActiveTab("sync")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 font-semibold transition ${
                activeTab === "sync"
                  ? "border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] shadow-xs"
                  : "border border-transparent text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              <FolderSync size={13} aria-hidden="true" />
              <span>{t("export_tab_sync", { defaultValue: "Obsidian / Anki 同步" })}</span>
            </button>
          </div>

          {activeTab === "export" && (
            <div className="space-y-2.5 print:hidden">
              <div className="grid gap-2.5 sm:grid-cols-2">
                <Tooltip
                  label={isEmptyMistakeBank ? t("practiceExport.top20EmptyTitle") : t("practiceExport.top20PresetAria")}
                  side="top"
                >
                  <button
                    type="button"
                    data-testid="export-top20-frequent-btn"
                    aria-label={t("practiceExport.top20PresetAria")}
                    disabled={Boolean(busyAction) || isEmptyMistakeBank}
                    onClick={() => void handleLoadTop20FrequentWorksheet()}
                    className={`inline-flex w-full items-center justify-center gap-1.5 rounded-xl px-3.5 py-2.5 text-xs font-semibold transition active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 ${
                      worksheetRows !== null && activePreset === "top20_frequent"
                        ? "border border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                        : "bg-[var(--primary)] text-[var(--primary-foreground)] hover:opacity-90"
                    }`}
                  >
                    {busyAction === "top20_frequent" ? (
                      <Loader2 size={14} className="animate-spin motion-reduce:animate-none" />
                    ) : (
                      <ListOrdered size={14} aria-hidden="true" />
                    )}
                    {t("practiceExport.top20PresetBtn")}
                  </button>
                </Tooltip>

                <button
                  type="button"
                  data-testid="export-apkg-btn"
                  disabled={Boolean(busyAction)}
                  onClick={() => void triggerDownload("apkg")}
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 text-xs font-semibold text-[var(--foreground)] transition hover:border-[var(--primary)] hover:bg-[var(--muted)] active:scale-[0.98] disabled:opacity-50"
                >
                  {busyAction === "apkg" ? (
                    <Loader2 size={14} className="animate-spin motion-reduce:animate-none" />
                  ) : (
                    <Package size={14} className="text-[var(--primary)]" />
                  )}
                  {t("export_btn_apkg", { defaultValue: "导出 Anki .apkg" })}
                </button>
              </div>

              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                <button
                  type="button"
                  data-testid="export-worksheet-btn"
                  disabled={Boolean(busyAction)}
                  onClick={() => void handleLoadWorksheet(false)}
                  className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-transparent px-2.5 py-2 text-xs font-medium text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)] active:scale-[0.98] disabled:opacity-50"
                >
                  {busyAction === "worksheet" ? (
                    <Loader2 size={13} className="animate-spin motion-reduce:animate-none" />
                  ) : (
                    <Printer size={13} />
                  )}
                  <span className="truncate">{t("export_btn_worksheet", { defaultValue: "生成 A4 错题重做卷" })}</span>
                </button>

                <button
                  type="button"
                  data-testid="export-blank-self-test-btn"
                  disabled={Boolean(busyAction) || (activePreset === "top20_frequent" && isEmptyMistakeBank)}
                  onClick={() => void triggerBlankSelfTestDownload()}
                  className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-transparent px-2.5 py-2 text-xs font-medium text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)] active:scale-[0.98] disabled:opacity-50"
                >
                  {busyAction === "blank_self_test" ? (
                    <Loader2 size={13} className="animate-spin motion-reduce:animate-none" />
                  ) : (
                    <Download size={13} />
                  )}
                  <span className="truncate">
                    {activePreset === "top20_frequent" && worksheetRows && worksheetRows.length > 0
                      ? t("practiceExport.top20DownloadHtmlBtn", { count: worksheetRows.length })
                      : t("r83.export.blankSelfTestBtn")}
                  </span>
                </button>

                <button
                  type="button"
                  data-testid="export-markdown-btn"
                  disabled={Boolean(busyAction)}
                  onClick={() => void triggerDownload("markdown")}
                  className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-transparent px-2.5 py-2 text-xs font-medium text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)] active:scale-[0.98] disabled:opacity-50"
                >
                  <FileText size={13} />
                  <span>{t("r83.export.formatMarkdown")}</span>
                </button>

                <button
                  type="button"
                  data-testid="export-csv-btn"
                  disabled={Boolean(busyAction)}
                  onClick={() => void triggerDownload("csv")}
                  className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-transparent px-2.5 py-2 text-xs font-medium text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)] active:scale-[0.98] disabled:opacity-50"
                >
                  <FileSpreadsheet size={13} />
                  <span>{t("r83.export.formatCsv")}</span>
                </button>
              </div>
            </div>
          )}

          {activeTab === "export" && (
            <div
              data-testid="worksheet-return-section"
              className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 text-xs print:hidden"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-[var(--foreground)]">
                  {t("r83.export.worksheetReturnTitle")}
                </span>
                <button
                  type="button"
                  data-testid="worksheet-return-toggle-btn"
                  onClick={() => setReturnOpen((prev) => !prev)}
                  className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  {returnOpen
                    ? t("r83.export.worksheetReturnHide")
                    : t("r83.export.worksheetReturnOpen")}
                </button>
              </div>
              {returnOpen && (
                <div
                  className="mt-2.5 space-y-2"
                  onPaste={handleWorksheetPaste}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    const file = e.dataTransfer?.files?.[0] ?? null;
                    if (file && file.type.startsWith("image/")) {
                      void handleWorksheetPhotoUpload(file);
                    }
                  }}
                >
                  <p className="text-[11px] text-[var(--muted-foreground)]">
                    {t("synergy.worksheet.zeroPrinterHint")}
                  </p>
                  <div className="flex flex-wrap items-center gap-2">
                    <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]">
                      {busyAction === "worksheet_photo" ? (
                        <Loader2 size={13} className="animate-spin" />
                      ) : (
                        <Camera size={13} />
                      )}
                      <span>{t("synergy.worksheet.pasteOrUploadPhotoBtn")}</span>
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        data-testid="worksheet-return-photo-input"
                        disabled={Boolean(busyAction)}
                        onChange={(e) => {
                          const picked = e.target.files?.[0] ?? null;
                          e.target.value = "";
                          void handleWorksheetPhotoUpload(picked);
                        }}
                        className="sr-only"
                      />
                    </label>
                    {worksheetRows && worksheetRows.length > 0 && (
                      <button
                        type="button"
                        data-testid="worksheet-prefill-template-btn"
                        onClick={() => {
                          const template = worksheetRows
                            .slice(0, 10)
                            .map((_, idx) => `Q${idx + 1}: `)
                            .join("\n");
                          setReturnAnswersText(template);
                        }}
                        className="inline-flex h-8 items-center rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                      >
                        {t("synergy.worksheet.prefillSeqBtn")}
                      </button>
                    )}
                  </div>
                  <input
                    aria-label={t("synergy.worksheet.optionalSheetIdPlaceholder")}
                    type="text"
                    data-testid="worksheet-return-id-input"
                    value={returnSheetId}
                    onChange={(e) => setReturnSheetId(e.target.value)}
                    placeholder={t("synergy.worksheet.optionalSheetIdPlaceholder")}
                    className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 font-mono text-xs text-[var(--foreground)]"
                  />
                  <textarea
                    aria-label={t("Answer")}
                    rows={3}
                    data-testid="worksheet-return-answers-input"
                    value={returnAnswersText}
                    onChange={(e) => setReturnAnswersText(e.target.value)}
                    placeholder={t("r83.export.worksheetReturnAnswersPlaceholder")}
                    className="w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-2 font-mono text-xs text-[var(--foreground)]"
                  />
                  <div className="flex items-center justify-between gap-2">
                    <button
                      type="button"
                      data-testid="worksheet-return-submit-btn"
                      disabled={Boolean(busyAction)}
                      onClick={() => void handleWorksheetReturnSubmit()}
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-xs font-semibold text-[var(--primary-foreground)] hover:opacity-90 disabled:opacity-50"
                    >
                      {busyAction === "worksheet_return" ? (
                        <Loader2 size={13} className="animate-spin" />
                      ) : (
                        <Check size={13} />
                      )}
                      {t("r83.export.worksheetReturnSubmitBtn")}
                    </button>
                    {returnResult && (
                      <span
                        data-testid="worksheet-return-result"
                        className="text-[12.5px] font-medium text-[var(--success)]"
                      >
                        {t("r83.export.worksheetReturnDone", {
                          graded: returnResult.graded_count,
                          correct: returnResult.correct_count,
                          replayed: returnResult.replayed_count,
                        })}
                      </span>
                    )}
                  </div>
                  {returnMatchedPreview && (
                    <p
                      data-testid="worksheet-return-matched-preview"
                      className="text-[10.5px] text-[var(--muted-foreground)]"
                    >
                      {returnMatchedPreview}
                    </p>
                  )}
                </div>
              )}
            </div>
          )}

          {activeTab === "sync" && (
            <div className="space-y-3 print:hidden">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 text-xs">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5 font-semibold text-[var(--foreground)]">
                    <Send size={14} className="text-[var(--primary)]" aria-hidden="true" />
                    <span>{t("export_anki_connect_section_title", { defaultValue: "AnkiConnect 桌面直推" })}</span>
                  </div>
                  <p className="mt-0.5 text-[11px] text-[var(--muted-foreground)]">
                    {t("export_anki_connect_section_hint", {
                      defaultValue: "将筛选题目直接写入本机运行中的桌面 Anki 牌组，自动去重。",
                    })}
                  </p>
                </div>
                <button
                  type="button"
                  data-testid="export-ankiconnect-btn"
                  disabled={Boolean(busyAction)}
                  onClick={() => void handleAnkiConnectPush()}
                  className="inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-xs font-semibold hover:bg-[var(--muted)] disabled:opacity-50"
                >
                  {busyAction === "anki_connect" ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <Send size={13} className="text-[var(--primary)]" />
                  )}
                  {t("export_btn_ankiconnect", { defaultValue: "直推桌面 Anki" })}
                </button>
              </div>

              <div
                data-testid="export-obsidian-section"
                className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 font-semibold text-[var(--foreground)]">
                    <FolderSync size={14} className="text-[var(--primary)]" aria-hidden="true" />
                    <span>{t("export_obsidian_title", { defaultValue: "Obsidian Vault 安全双向写回" })}</span>
                  </div>
                  <span className="text-[11px] text-[var(--muted-foreground)]">
                    {t("export_obsidian_hint", {
                      defaultValue: "仅更新 Lucern/ 目录下 <!-- lucern:start/end --> 区块，绝不覆盖手写笔记",
                    })}
                  </span>
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  {obsidianVaults.length > 0 && (
                    <select
                      aria-label={t("export_obsidian_select_label", { defaultValue: "已连接的 Obsidian Vault" })}
                      value={obsidianVaults.some((v) => v.vault_path === obsidianPath) ? obsidianPath : ""}
                      onChange={(e) => {
                        if (e.target.value) setObsidianPath(e.target.value);
                      }}
                      className="h-8 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-xs text-[var(--foreground)]"
                    >
                      <option value="">{t("export_obsidian_custom_opt", { defaultValue: "自定义本地路径…" })}</option>
                      {obsidianVaults.map((v) => (
                        <option key={v.name} value={v.vault_path}>
                          {v.name}
                        </option>
                      ))}
                    </select>
                  )}
                  <input
                    aria-label={t("Vault path")}
                    data-testid="export-obsidian-vault-input"
                    value={obsidianPath}
                    onChange={(e) => setObsidianPath(e.target.value)}
                    placeholder={t("export_obsidian_placeholder", {
                      defaultValue: "填写本机 Obsidian Vault 文件夹路径（如 D:\\Obsidian\\Study）",
                    })}
                    className="h-8 min-w-[200px] flex-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 font-mono text-[11.5px] text-[var(--foreground)]"
                  />
                  {canPickDir && (
                    <button
                      type="button"
                      data-testid="obsidian-pick-dir-btn"
                      onClick={() => void handlePickObsidianDir()}
                      className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                    >
                      <FolderOpen size={13} aria-hidden="true" />
                      <span>{t("desktop_pick_dir_btn", { defaultValue: "选择目录…" })}</span>
                    </button>
                  )}
                  <button
                    type="button"
                    data-testid="export-obsidian-sync-btn"
                    disabled={Boolean(busyAction) || !obsidianPath.trim()}
                    onClick={() => void handleObsidianSync()}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-xs font-semibold text-[var(--primary-foreground)] hover:opacity-90 disabled:opacity-45"
                  >
                    {busyAction === "obsidian" ? (
                      <Loader2 size={13} className="animate-spin" />
                    ) : (
                      <FolderSync size={13} aria-hidden="true" />
                    )}
                    <span>{t("export_obsidian_sync_btn", { defaultValue: "写回 Lucern/" })}</span>
                  </button>
                </div>

                <div className="mt-3 border-t border-[var(--border)] pt-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-[var(--foreground)]">
                      {t("export_obsidian_import_title", {
                        defaultValue: "从 Obsidian 反向导入闪卡 → Lucern 限流新题池",
                      })}
                    </span>
                    <span className="text-[11px] text-[var(--muted-foreground)]">
                      {t("export_obsidian_import_hint", {
                        defaultValue: "支持 Q :: A、#card 区块与 ==高亮== 挖空，自动跳过 Lucern/ 防回流",
                      })}
                    </span>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <input
                      aria-label={t("export_obsidian_subfolder_placeholder")}
                      data-testid="obsidian-import-subfolder-input"
                      value={obsidianSubfolder}
                      onChange={(e) => setObsidianSubfolder(e.target.value)}
                      placeholder={t("export_obsidian_subfolder_placeholder", {
                        defaultValue: "可选子目录（如 Courses/Math，留空扫全库）",
                      })}
                      className="h-8 min-w-[180px] flex-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs text-[var(--foreground)]"
                    />
                    <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11.5px] text-[var(--muted-foreground)]">
                      <input
                        type="checkbox"
                        data-testid="obsidian-import-highlights-toggle"
                        checked={includeHighlights}
                        onChange={(e) => setIncludeHighlights(e.target.checked)}
                        className="h-3.5 w-3.5 accent-[var(--primary)]"
                      />
                      <span>{t("export_obsidian_include_highlights", { defaultValue: "提取 ==高亮== 挖空" })}</span>
                    </label>
                    <button type="button" data-testid="export-obsidian-preview-btn"
                      onClick={() => void handleObsidianReverseImport(true)}
                      disabled={Boolean(busyAction) || !obsidianPath.trim()} className="text-sm underline">
                      {t("export_obsidian_preview")}
                    </button>
                    {previewReady && (
                      <ul className="space-y-2 text-sm">
                        {obsidianPreview.map((card, index) => <li key={index}><MarkdownRenderer content={card.question} /><MarkdownRenderer content={card.correct_answer} /></li>)}
                      </ul>
                    )}
                    <button
                      type="button"
                      data-testid="export-obsidian-import-btn"
                      disabled={Boolean(busyAction) || !previewReady}
                      onClick={() => void handleObsidianReverseImport()}
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--primary)] bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] px-3 text-xs font-semibold text-[var(--primary)] hover:opacity-90 disabled:opacity-45"
                    >
                      {busyAction === "obsidian_import" ? (
                        <Loader2 size={13} className="animate-spin" />
                      ) : (
                        <Download size={13} aria-hidden="true" />
                      )}
                      <span>{t("export_obsidian_import_btn", { defaultValue: "反向导入闪卡" })}</span>
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {errorMsg ? (
            <p
              role="alert"
              className="rounded-xl border border-[var(--destructive)] bg-[color-mix(in_srgb,var(--destructive)_8%,transparent)] px-3.5 py-2 text-xs text-[var(--destructive)] print:hidden"
            >
              {errorMsg}
            </p>
          ) : statusMsg ? (
            <p
              role="status"
              className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--muted)] px-3.5 py-2 text-xs font-medium text-[var(--foreground)] print:hidden"
            >
              <Check size={14} className="text-[var(--primary)]" />
              {statusMsg}
            </p>
          ) : null}

          {worksheetRows !== null && <WorksheetPreview deckName={deckName} worksheetRows={worksheetRows} triggerIsolatedPrint={triggerIsolatedPrint} />}
      </div>
    </Dialog>
  );
}
