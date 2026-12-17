"use client";

import type { SheetSourceJump } from "@/features/knowledge-sheet/types";

import { OverlayDepth } from "@/shared/ui/overlay-stack";
import { useOverlayFocus } from "@/shared/ui/useOverlayFocus";
import { useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import {
  AlertCircle,
  BookOpen,
  CalendarClock,
  Check,
  Download,
  GitBranch,
  Headphones,
  Highlighter,
  Layers,
  Link2,
  ListTree,
  Loader2,
  Maximize2,
  MessageSquare,
  Minimize2,
  Network,
  PlusCircle,
  Search,
  Sparkles,
  Target,
  X,
} from "lucide-react";
import Link from "next/link";
import { useTranslation } from "react-i18next";
import ActivePauseAudioModal from "@/components/learning/practice/ActivePauseAudioModal";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  exportMaterialConceptMap,
  generateAiConceptMap,
  getMaterialConceptMap,
  type AnnotationColor,
  type AnnotationItem,
  type ConceptMapNode,
  type MaterialConceptMap,
  type OutlineRow,
} from "@/lib/reading-api";
import {
  dominantAnnotationColorForPage,
  emitSemanticJumpColor,
  resolveNodeSemanticColor,
  semanticColorAccentStyle,
} from "@/lib/reading-semantic-colors";
import {
  fetchUnifiedBilinks,
  stageOutlineNodeToCard,
  type UnifiedBilinksResponse,
} from "@/lib/reading-workspace-api";
import { scopedUrl } from "@/lib/workspace-scope";
import { READER_ASK_EVENT } from "./reading-actions-context";

const LazyKnowledgeSheetWorkbench = dynamic(
  () => import("@/features/knowledge-sheet/KnowledgeSheetWorkbench"),
  { ssr: false },
);

export interface ReadingConceptMapModalProps {
  open: boolean;
  materialId: string;
  materialTitle: string;
  currentLocator: number;
  outline?: OutlineRow[];
  unitCount?: number;
  annotations?: readonly AnnotationItem[];
  initialViewMode?: "outline" | "tree" | "sheet";
  onJumpToLocator: SheetSourceJump;
  onClose: () => void;
}

/**
 * Traceable Interactive Concept Map for Immersive Reading (R72 Batch 3.2 · Q9).
 *
 * - Default zero-token mode builds instantly from PDF/EPUB outline + annotations + linked mistakes.
 * - Optional 1-click AI synthesis enriches conceptual edges and caches per revision.
 * - Zero third-party graph bundles and strictly CSS-token themed (zero literal hex).
 */
export function ReadingConceptMapModal({
  open,
  materialId,
  materialTitle,
  currentLocator,
  outline,
  unitCount,
  annotations,
  initialViewMode = "tree",
  onJumpToLocator,
  onClose,
}: ReadingConceptMapModalProps) {
  const { t, i18n } = useTranslation();
  const lang = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
  const [data, setData] = useState<MaterialConceptMap | null>(null);
  const [loading, setLoading] = useState(false);
  const [synthesizing, setSynthesizing] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [viewMode, setViewMode] = useState<"outline" | "tree" | "sheet">(initialViewMode);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [onlyAtRisk, setOnlyAtRisk] = useState(false);
  const [exportNote, setExportNote] = useState("");
  const [examDate, setExamDate] = useState("");
  const [cramAudioOpen, setCramAudioOpen] = useState(false);
  const [bilinks, setBilinks] = useState<UnifiedBilinksResponse | null>(null);
  const [stagedNodeIds, setStagedNodeIds] = useState<Record<string, boolean>>({});
  const [stagingNodeId, setStagingNodeId] = useState<string | null>(null);
  const todayIso = useMemo(() => new Date().toISOString().slice(0, 10), []);

  useEffect(() => {
    if (open) {
      setViewMode(initialViewMode);
    }
  }, [open, initialViewMode]);

  useEffect(() => {
    if (!open || !materialId || viewMode === "sheet") return;
    let active = true;
    void fetchUnifiedBilinks({
      material_id: materialId,
      material_title: materialTitle,
      locator: currentLocator > 0 ? currentLocator : undefined,
    })
      .then((res) => {
        if (active) setBilinks(res);
      })
      .catch(() => {
        // Silent in tests without bilinks mock
      });
    return () => {
      active = false;
    };
  }, [open, materialId, materialTitle, currentLocator, viewMode]);

  async function handleStageOutlineCard(node: ConceptMapNode) {
    if (stagingNodeId) return;
    setStagingNodeId(node.id);
    try {
      await stageOutlineNodeToCard({
        heading: node.label,
        summary: node.summary || "",
        material_id: materialId,
        material_title: materialTitle,
        locator: node.locator || 1,
        language: lang,
      });
      setStagedNodeIds((prev) => ({ ...prev, [node.id]: true }));
    } catch {
      // Keep retryable
    } finally {
      setStagingNodeId(null);
    }
  }

  useEffect(() => {
    if (!open || !materialId || viewMode === "sheet") return;
    let active = true;
    setLoading(true);
    setError("");
    void getMaterialConceptMap(materialId, {
      mode: "auto",
      language: lang,
      ...(examDate ? { examDate } : {}),
    })
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, materialId, lang, examDate, viewMode]);

  const { root, depth } = useOverlayFocus<HTMLDivElement>(open, onClose, true);
  const sheetMode = viewMode === "sheet";

  const filteredNodes = useMemo(() => {
    let nodes = data?.nodes ?? [];
    if (onlyAtRisk) {
      nodes = nodes.filter(
        (n) =>
          n.heat_tier === "critical" ||
          n.heat_tier === "warning" ||
          n.mistake_count > 0 ||
          (n.occlusion_lapses ?? 0) > 0 ||
          (n.misconception_tags?.length ?? 0) > 0,
      );
    }
    const q = query.trim().toLowerCase();
    if (!q) return nodes;
    return nodes.filter(
      (n) =>
        n.label.toLowerCase().includes(q) ||
        n.summary.toLowerCase().includes(q) ||
        n.kc_tags.some((tag) => tag.toLowerCase().includes(q)) ||
        (n.misconception_tags ?? []).some((tag) => tag.toLowerCase().includes(q)),
    );
  }, [data, query, onlyAtRisk]);

  const treeGroups = useMemo(() => {
    const byParent = new Map<string, ConceptMapNode[]>();
    const nodeIds = new Set(filteredNodes.map((n) => n.id));
    for (const node of filteredNodes) {
      const parentKey =
        node.parent_id && node.parent_id !== "root" && nodeIds.has(node.parent_id)
          ? node.parent_id
          : "root";
      const list = byParent.get(parentKey) ?? [];
      list.push(node);
      byParent.set(parentKey, list);
    }
    const roots = byParent.get("root") ?? [];
    return roots.map((root) => ({
      root,
      children: byParent.get(root.id) ?? [],
    }));
  }, [filteredNodes]);

  if (!open) return null;

  const handleAiSynthesize = async () => {
    if (synthesizing) return;
    setSynthesizing(true);
    setError("");
    try {
      const res = await generateAiConceptMap(materialId, lang);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSynthesizing(false);
    }
  };

  const handleExport = async (fmt: "mermaid" | "markdown" | "obsidian_canvas") => {
    setExportNote("");
    try {
      const res = await exportMaterialConceptMap(materialId, fmt, lang, examDate || undefined);
      if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(res.content);
        setExportNote(
          t("concept_map_export_copied", {
            format: fmt,
            defaultValue: `已复制 ${fmt} 导出内容`,
          }),
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleJump = (locator: number, semanticColor?: AnnotationColor, quote?: string) => {
    if (semanticColor) {
      emitSemanticJumpColor({
        materialId,
        locator,
        color: semanticColor,
        quote,
      });
    }
    onJumpToLocator(locator);
    onClose();
  };

  const handleAskNode = (node: ConceptMapNode, mode: "explain" | "quiz") => {
    onJumpToLocator(node.locator);
    const prompt =
      mode === "explain"
        ? t("concept_map_ask_prompt", {
            label: node.label,
            page: node.locator,
            defaultValue: `请结合第 ${node.locator} 页原文，为我精讲「${node.label}」的核心推导、边界条件与常见误区。`,
          })
        : t("concept_map_quiz_prompt", {
            label: node.label,
            page: node.locator,
            defaultValue: `请基于第 ${node.locator} 页的「${node.label}」为我出一道定向抽背检验题，先让我作答再点评。`,
          });
    window.dispatchEvent(
      new CustomEvent(READER_ASK_EVENT, {
        detail: {
          locator: node.locator,
          quote: `[p.${node.locator}] ${node.label}`,
          prompt,
        },
      }),
    );
    onClose();
  };

  return (
    <OverlayDepth.Provider value={depth}>
    <div
      ref={root}
      tabIndex={-1}
      role="dialog"
      aria-modal="true"
      aria-label={t("concept_map_title", { defaultValue: "可溯源互动概念图谱" })}
      data-testid="reading-concept-map-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-[2px]"
    >
      <div
        className={`flex w-full flex-col overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] shadow-2xl ${
          isFullscreen ? "h-[92vh] max-h-[92vh] max-w-[96vw]" :
            sheetMode ? "h-[90vh] max-w-[94vw]" : "max-h-[86vh] max-w-4xl"
        }`}
      >
        <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] px-5 py-3.5">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] text-[var(--primary)]">
              <GitBranch size={18} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="truncate text-sm font-semibold">
                  {t("concept_map_title", { defaultValue: "可溯源互动概念图谱" })}
                </h2>
                <span
                  data-testid="concept-map-mode-badge"
                  className="rounded-full bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] px-2 py-0.5 text-[10.5px] font-semibold text-[var(--primary)]"
                >
                  {sheetMode
                    ? t("knowledgeSheet.conceptMapTab", { defaultValue: "全景挂图" })
                    : data?.mode === "ai"
                      ? t("concept_map_mode_ai", { defaultValue: "AI 深度概念图谱" })
                      : t("concept_map_mode_outline", { defaultValue: "零成本大纲图谱" })}
                </span>
              </div>
              <p className="truncate text-[11.5px] text-[var(--muted-foreground)]">
                {materialTitle} ·{" "}
                {t("concept_map_subtitle", {
                  defaultValue: "点击任意概念节点直跳原文页码，支持一键问导师或定向抽背",
                })}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {!sheetMode && (<>
            <button
              type="button"
              data-testid="concept-map-ai-btn"
              disabled={loading || synthesizing}
              onClick={() => void handleAiSynthesize()}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-xs font-semibold text-[var(--primary-foreground)] transition hover:opacity-90 disabled:opacity-50"
            >
              {synthesizing ? (
                <Loader2 size={13} className="animate-spin" />
              ) : (
                <Sparkles size={13} aria-hidden="true" />
              )}
              <span>
                {synthesizing
                  ? t("concept_map_ai_running", { defaultValue: "正在提炼概念关系…" })
                  : t("concept_map_ai_cta", { defaultValue: "AI 深度提炼概念关系" })}
              </span>
            </button>
            <button
              type="button"
              data-testid="concept-map-fullscreen-toggle"
              aria-label={
                isFullscreen
                  ? t("knowledgeSheet.exitFullscreen", { defaultValue: "退出全屏" })
                  : t("knowledgeSheet.enterFullscreen", { defaultValue: "全屏工作台" })
              }
              onClick={() => setIsFullscreen((prev) => !prev)}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              {isFullscreen ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
            </button>
            </>)}
            <button
              type="button"
              aria-label={t("Close")}
              onClick={onClose}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              <X size={16} />
            </button>
          </div>
        </header>

        <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-[var(--border)] bg-[var(--background)] px-5 py-2.5">
          {!sheetMode && (<>
          <Search size={14} className="shrink-0 text-[var(--muted-foreground)]" aria-hidden="true" />
          <input
            type="text"
            data-testid="concept-map-search-input"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("concept_map_search_placeholder", {
              defaultValue: "搜索概念节点、知识点标签或误区…",
            })}
            className="h-7 min-w-[160px] flex-1 bg-transparent text-xs text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus:outline-none"
          />
          </>)}
          <div className="flex flex-wrap items-center gap-1.5">
            {!sheetMode && (<>
            <button
              type="button"
              data-testid="concept-map-at-risk-filter"
              aria-pressed={onlyAtRisk}
              onClick={() => setOnlyAtRisk((prev) => !prev)}
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition ${
                onlyAtRisk
                  ? "border-rose-500/50 bg-rose-500/12 text-rose-700 dark:text-rose-300"
                  : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              <Target size={11} aria-hidden="true" />
              {t("concept_map_filter_at_risk", { defaultValue: "仅看遗忘高危/误区" })}
            </button>
            <label className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 text-[11px] text-[var(--muted-foreground)]">
              <CalendarClock size={11} aria-hidden="true" className="text-[var(--primary)]" />
              <span>{t("concept_map_exam_lens_label", { defaultValue: "考前风险透视" })}</span>
              <input
                type="date"
                min={todayIso}
                data-testid="concept-map-exam-date-input"
                aria-label={t("concept_map_exam_lens_label", { defaultValue: "考前风险透视" })}
                value={examDate}
                onChange={(e) => setExamDate(e.target.value)}
                className="bg-transparent font-mono text-[10.5px] text-[var(--foreground)] focus:outline-none"
              />
              {examDate && (
                <button
                  type="button"
                  data-testid="concept-map-exam-clear-btn"
                  onClick={() => setExamDate("")}
                  className="ml-0.5 text-[10px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                >
                  {t("concept_map_exam_clear", { defaultValue: "清除" })}
                </button>
              )}
            </label>
            {examDate && (
              <button
                type="button"
                data-testid="concept-map-cram-audio-btn"
                onClick={() => setCramAudioOpen(true)}
                className="inline-flex items-center gap-1 rounded-full border border-amber-500/45 bg-amber-500/12 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800 transition hover:bg-amber-500/20 dark:text-amber-200"
              >
                <Headphones size={11} aria-hidden="true" />
                <span>{t("concept_map_cram_audio_cta", { defaultValue: "3 分钟冲刺音频" })}</span>
              </button>
            )}
            </>)}
            <div className="inline-flex items-center rounded-lg border border-[var(--border)] bg-[var(--card)] p-0.5 text-xs">
              <button
                type="button"
                data-testid="concept-map-view-tree"
                onClick={() => setViewMode("tree")}
                className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-medium transition ${
                  viewMode === "tree"
                    ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                    : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                <GitBranch size={11} aria-hidden="true" />
                {t("concept_map_view_tree", { defaultValue: "热力树" })}
              </button>
              <button
                type="button"
                data-testid="concept-map-view-outline"
                onClick={() => setViewMode("outline")}
                className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-medium transition ${
                  viewMode === "outline"
                    ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                    : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                <ListTree size={11} aria-hidden="true" />
                {t("concept_map_view_outline", { defaultValue: "大纲" })}
              </button>
              <button
                type="button"
                data-testid="concept-map-view-sheet"
                onClick={() => setViewMode("sheet")}
                className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-medium transition ${
                  viewMode === "sheet"
                    ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                    : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                <Network size={11} aria-hidden="true" />
                {t("knowledgeSheet.conceptMapTab", { defaultValue: "全景挂图" })}
              </button>
            </div>
            {!sheetMode && (["mermaid", "markdown", "obsidian_canvas"] as const).map((fmt) => (
              <button
                key={fmt}
                type="button"
                data-testid={`concept-map-export-${fmt}`}
                onClick={() => void handleExport(fmt)}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-[10.5px] font-medium text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <Download size={10} aria-hidden="true" />
                {fmt === "obsidian_canvas" ? "Obsidian" : fmt === "mermaid" ? "Mermaid" : "MD"}
              </button>
            ))}
          </div>
          {!sheetMode && data && (
            <span className="shrink-0 text-[11px] text-[var(--muted-foreground)] tabular-nums">
              {t("concept_map_node_count", {
                count: filteredNodes.length,
                defaultValue: `${filteredNodes.length} 个可溯源节点`,
              })}
            </span>
          )}
        </div>
        {!sheetMode && (data?.heatmap_summary || exportNote) && (
          <div
            data-testid="concept-map-heatmap-bar"
            className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-muted/20 px-5 py-1.5 text-[11px]"
          >
            {data?.heatmap_summary ? (
              <div className="flex flex-wrap items-center gap-2.5 tabular-nums">
                <span className="inline-flex items-center gap-1 text-rose-700 dark:text-rose-300">
                  <span className="size-2 rounded-full bg-rose-500" aria-hidden="true" />
                  {t("concept_map_heat_critical", {
                    count: data.heatmap_summary.critical_nodes,
                    defaultValue: `高危 ${data.heatmap_summary.critical_nodes}`,
                  })}
                </span>
                <span className="inline-flex items-center gap-1 text-amber-700 dark:text-amber-300">
                  <span className="size-2 rounded-full bg-amber-500" aria-hidden="true" />
                  {t("concept_map_heat_warning", {
                    count: data.heatmap_summary.warning_nodes,
                    defaultValue: `待巩固 ${data.heatmap_summary.warning_nodes}`,
                  })}
                </span>
                <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-300">
                  <span className="size-2 rounded-full bg-emerald-500" aria-hidden="true" />
                  {t("concept_map_heat_mastered", {
                    count: data.heatmap_summary.mastered_nodes,
                    defaultValue: `稳固 ${data.heatmap_summary.mastered_nodes}`,
                  })}
                </span>
                {data.heatmap_summary.occlusion_alert_nodes > 0 && (
                  <span className="inline-flex items-center gap-1 text-[var(--warning-foreground)]">
                    <Layers size={11} aria-hidden="true" />
                    {t("concept_map_heat_occlusion", {
                      count: data.heatmap_summary.occlusion_alert_nodes,
                      defaultValue: `遮挡失误 ${data.heatmap_summary.occlusion_alert_nodes}`,
                    })}
                  </span>
                )}
                {data.exam_risk_summary && typeof data.exam_days_left === "number" && (
                  <span
                    data-testid="concept-map-exam-summary"
                    className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 font-semibold text-amber-800 dark:text-amber-200"
                  >
                    <CalendarClock size={11} aria-hidden="true" />
                    {t("concept_map_exam_days_badge", {
                      days: data.exam_days_left,
                      risk: data.exam_risk_summary.high_risk_nodes,
                      defaultValue: `距考试 ${data.exam_days_left} 天 · ${data.exam_risk_summary.high_risk_nodes} 个高危节点`,
                    })}
                  </span>
                )}
              </div>
            ) : (
              <span />
            )}
            {exportNote && (
              <span className="font-medium text-emerald-700 dark:text-emerald-300">
                {exportNote}
              </span>
            )}
          </div>
        )}

        <div className={sheetMode ? "flex min-h-0 flex-1 flex-col overflow-hidden p-1.5" : "flex-1 overflow-y-auto p-5"}>
          {viewMode === "sheet" ? (
            <LazyKnowledgeSheetWorkbench
              materialId={materialId}
              materialTitle={materialTitle}
              currentLocator={currentLocator}
              outline={outline}
              unitCount={unitCount}
              annotations={annotations}
              examDate={examDate || undefined}
              onJumpToLocator={(locator, sourceId, bboxNorm) => {
                onJumpToLocator(locator, sourceId ?? materialId, bboxNorm);
                onClose();
              }}
              isFullscreen={isFullscreen}
              onToggleFullscreen={() => setIsFullscreen((prev) => !prev)}
            />
          ) : (
            <>
          {bilinks && bilinks.incoming_notes.length > 0 && (
            <div
              data-testid="concept-map-note-backlinks"
              className="mb-4 flex flex-wrap items-center gap-1.5 rounded-xl border border-primary/25 bg-primary/[0.04] px-3 py-2 text-xs"
            >
              <span className="inline-flex items-center gap-1 font-semibold text-foreground">
                <Link2 size={12.5} className="text-[var(--primary)]" aria-hidden="true" />
                <span>
                  {t("synergies.bilinks.referencedByNotes", {
                    count: bilinks.incoming_notes.length,
                  })}
                </span>
              </span>
              {bilinks.incoming_notes.slice(0, 6).map((note) => (
                <Link
                  key={note.doc_id}
                  href={scopedUrl(note.href)}
                  onClick={onClose}
                  className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--foreground)] hover:border-[var(--primary)]"
                >
                  <span>{note.title}</span>
                </Link>
              ))}
            </div>
          )}
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-12 text-xs text-[var(--muted-foreground)]">
              <Loader2 size={16} className="animate-spin text-[var(--primary)]" />
              <span>{t("Loading")}</span>
            </div>
          ) : error ? (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-xl border border-[var(--destructive)] bg-[color-mix(in_srgb,var(--destructive)_8%,transparent)] p-3.5 text-xs text-[var(--destructive)]"
            >
              <AlertCircle size={15} className="shrink-0" />
              <span>{error}</span>
            </div>
          ) : treeGroups.length === 0 ? (
            <p className="py-10 text-center text-xs text-[var(--muted-foreground)]">
              {t("concept_map_empty", { defaultValue: "暂无匹配的概念节点，可尝试点击右上角「AI 深度提炼」。" })}
            </p>
          ) : viewMode === "tree" ? (
            <div data-testid="concept-map-auto-tree" className="space-y-4">
              {treeGroups.map(({ root, children }) => (
                <div
                  key={root.id}
                  className="grid gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5 md:grid-cols-[minmax(220px,0.9fr)_minmax(0,1.4fr)] md:items-start"
                >
                  <ConceptNodeCard
                    node={root}
                    annotations={annotations}
                    isCurrentPage={root.locator === currentLocator}
                    onJump={handleJump}
                    onAsk={handleAskNode}
                    onMakeCard={handleStageOutlineCard}
                    cardStaged={Boolean(stagedNodeIds[root.id])}
                    cardBusy={stagingNodeId === root.id}
                  />
                  {children.length > 0 ? (
                    <div className="relative space-y-2 border-l-2 border-[color-mix(in_srgb,var(--primary)_32%,var(--border))] pl-4">
                      {children.map((child) => (
                        <div key={child.id} className="relative">
                          <span
                            aria-hidden="true"
                            className="absolute -left-4 top-4 h-0.5 w-3.5 bg-[color-mix(in_srgb,var(--primary)_32%,var(--border))]"
                          />
                          <ConceptNodeCard
                            node={child}
                            annotations={annotations}
                            compact
                            isCurrentPage={child.locator === currentLocator}
                            onJump={handleJump}
                            onAsk={handleAskNode}
                            onMakeCard={handleStageOutlineCard}
                            cardStaged={Boolean(stagedNodeIds[child.id])}
                            cardBusy={stagingNodeId === child.id}
                          />
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="hidden items-center text-[11px] text-[var(--muted-foreground)] md:flex">
                      {t("concept_map_leaf_hint", { defaultValue: "当前章节无细分小节" })}
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div className="space-y-4">
              {treeGroups.map(({ root, children }) => (
                <div
                  key={root.id}
                  className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5"
                >
                  <ConceptNodeCard
                    node={root}
                    annotations={annotations}
                    isCurrentPage={root.locator === currentLocator}
                    onJump={handleJump}
                    onAsk={handleAskNode}
                    onMakeCard={handleStageOutlineCard}
                    cardStaged={Boolean(stagedNodeIds[root.id])}
                    cardBusy={stagingNodeId === root.id}
                  />
                  {children.length > 0 && (
                    <div className="mt-2.5 ml-3 border-l-2 border-[color-mix(in_srgb,var(--primary)_28%,var(--border))] pl-4">
                      <div className="grid gap-2 sm:grid-cols-2">
                        {children.map((child) => (
                          <ConceptNodeCard
                            key={child.id}
                            node={child}
                            annotations={annotations}
                            compact
                            isCurrentPage={child.locator === currentLocator}
                            onJump={handleJump}
                            onAsk={handleAskNode}
                            onMakeCard={handleStageOutlineCard}
                            cardStaged={Boolean(stagedNodeIds[child.id])}
                            cardBusy={stagingNodeId === child.id}
                          />
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
            </>
          )}
        </div>
      </div>
      {cramAudioOpen && (
        <ActivePauseAudioModal
          open={cramAudioOpen}
          mode="daily_mistakes"
          materialId={materialId}
          entryIds={data?.exam_risk_summary?.at_risk_entry_ids}
          examDate={examDate}
          cramOnly
          onClose={() => setCramAudioOpen(false)}
        />
      )}
    </div>
    </OverlayDepth.Provider>
  );
}

function ConceptNodeCard({
  node,
  annotations,
  compact = false,
  isCurrentPage,
  onJump,
  onAsk,
  onMakeCard,
  cardStaged = false,
  cardBusy = false,
}: {
  node: ConceptMapNode;
  annotations?: readonly AnnotationItem[];
  compact?: boolean;
  isCurrentPage: boolean;
  onJump: (locator: number, semanticColor?: AnnotationColor, quote?: string) => void;
  onAsk: (node: ConceptMapNode, mode: "explain" | "quiz") => void;
  onMakeCard?: (node: ConceptMapNode) => void;
  cardStaged?: boolean;
  cardBusy?: boolean;
}) {
  const { t } = useTranslation();
  const semanticColor = resolveNodeSemanticColor({
    heatTier: node.heat_tier,
    dominantAnnotationColor: dominantAnnotationColorForPage(
      annotations,
      node.locator,
    ),
    hasMistakes: node.mistake_count > 0,
  });
  const semanticAccent = semanticColorAccentStyle(semanticColor);
  const heatClass =
    node.heat_tier === "critical"
      ? "border-rose-500/45 bg-rose-500/[0.05]"
      : node.heat_tier === "warning"
        ? "border-amber-500/45 bg-amber-500/[0.05]"
        : node.heat_tier === "mastered"
          ? "border-emerald-500/35 bg-emerald-500/[0.04]"
          : isCurrentPage
            ? "border-[var(--primary)] bg-[color-mix(in_srgb,var(--primary)_8%,var(--card))]"
            : "border-[var(--border)] bg-[var(--card)] hover:border-[color-mix(in_srgb,var(--primary)_45%,var(--border))]";

  return (
    <div
      data-testid={`concept-node-${node.id}`}
      data-heat-tier={node.heat_tier ?? "unreviewed"}
      data-semantic-color={semanticColor}
      style={{
        borderLeftWidth: "3px",
        borderLeftColor: semanticAccent.borderColor,
      }}
      className={`group rounded-xl border p-2.5 transition ${heatClass}`}
    >
      <div className="flex items-start justify-between gap-2">
        <button
          type="button"
          data-testid={`concept-node-jump-${node.id}`}
          data-semantic-color={semanticColor}
          onClick={() => onJump(node.locator, semanticColor, node.label)}
          className="min-w-0 flex-1 text-left"
        >
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              aria-hidden="true"
              className="inline-block size-2 shrink-0 rounded-full"
              style={{ backgroundColor: semanticAccent.dotColor }}
            />
            <span className={`font-semibold text-[var(--foreground)] ${compact ? "text-xs" : "text-[13px]"}`}>
              {node.label}
            </span>
            <span
              style={{
                borderColor: semanticAccent.chipBorder,
                backgroundColor: semanticAccent.chipBackground,
              }}
              className="inline-flex items-center gap-0.5 rounded-md border px-1.5 py-0.5 font-mono text-[10.5px] font-medium text-[var(--foreground)] tabular-nums"
            >
              <BookOpen size={10} aria-hidden="true" />
              {`p.${node.locator}`}
            </span>
            {typeof node.exam_retrievability === "number" ? (
              <span
                data-testid={`concept-node-exam-ret-${node.id}`}
                className={`inline-flex items-center rounded-md px-1.5 py-0.5 font-mono text-[10.5px] font-semibold tabular-nums ${
                  node.exam_retrievability < 0.78
                    ? "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                    : node.exam_retrievability < 0.88
                      ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                      : "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                }`}
              >
                {t("concept_map_exam_ret_badge", {
                  pct: Math.round(node.exam_retrievability * 100),
                  defaultValue: `考日 R=${Math.round(node.exam_retrievability * 100)}%`,
                })}
              </span>
            ) : typeof node.avg_retrievability === "number" ? (
              <span
                data-testid={`concept-node-ret-${node.id}`}
                className={`inline-flex items-center rounded-md px-1.5 py-0.5 font-mono text-[10.5px] font-semibold tabular-nums ${
                  node.avg_retrievability < 0.7
                    ? "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                    : node.avg_retrievability < 0.85
                      ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                      : "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                }`}
              >
                {`R=${Math.round(node.avg_retrievability * 100)}%`}
              </span>
            ) : null}
            {node.annotation_count > 0 && (
              <span className="inline-flex items-center gap-0.5 rounded-md bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] px-1.5 py-0.5 text-[10.5px] font-medium text-[var(--primary)]">
                <Highlighter size={10} aria-hidden="true" />
                {node.annotation_count}
              </span>
            )}
            {node.mistake_count > 0 && (
              <span className="inline-flex items-center gap-0.5 rounded-md bg-[color-mix(in_srgb,var(--destructive)_12%,transparent)] px-1.5 py-0.5 text-[10.5px] font-medium text-[var(--destructive)]">
                <Target size={10} aria-hidden="true" />
                {node.mistake_count}
              </span>
            )}
            {(node.occlusion_lapses ?? 0) > 0 && (
              <span
                data-testid={`concept-node-occ-${node.id}`}
                className="inline-flex items-center gap-0.5 rounded-md bg-[var(--warning-surface)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--warning-foreground)]"
              >
                <Layers size={10} aria-hidden="true" />
                {node.occlusion_lapses}
              </span>
            )}
          </div>
          {node.misconception_tags && node.misconception_tags.length > 0 && (
            <div className="mt-1 flex flex-wrap items-center gap-1">
              {node.misconception_tags.slice(0, 3).map((tag) => (
                <span
                  key={tag}
                  className="rounded bg-rose-500/12 px-1.5 py-0.5 text-[10px] font-medium text-rose-700 dark:text-rose-300"
                >
                  <InlineMathText text={tag} inlineDisplayMath />
                </span>
              ))}
            </div>
          )}
          {node.summary && (
            <p className="mt-1 line-clamp-2 text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
              <InlineMathText text={node.summary} inlineDisplayMath />
            </p>
          )}
        </button>

        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            data-testid={`concept-node-ask-${node.id}`}
            onClick={() => onAsk(node, "explain")}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-[11px] font-medium text-[var(--foreground)] transition hover:bg-[var(--muted)]"
          >
            <MessageSquare size={11} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{t("snip_action_ask", { defaultValue: "问导师" })}</span>
          </button>
          <button
            type="button"
            data-testid={`concept-node-quiz-${node.id}`}
            onClick={() => onAsk(node, "quiz")}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-[11px] font-medium text-[var(--foreground)] transition hover:bg-[var(--muted)]"
          >
            <Target size={11} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{t("concept_map_quiz_btn", { defaultValue: "定向抽背" })}</span>
          </button>
          {onMakeCard && (
            <button
              type="button"
              data-testid={`concept-node-card-${node.id}`}
              disabled={cardBusy || cardStaged}
              onClick={() => onMakeCard(node)}
              className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/35 bg-emerald-500/[0.06] px-2 py-1 text-[11px] font-medium text-emerald-700 transition hover:bg-emerald-500/15 disabled:opacity-60 dark:text-emerald-300"
            >
              {cardBusy ? (
                <Loader2 size={11} className="animate-spin" aria-hidden="true" />
              ) : cardStaged ? (
                <Check size={11} aria-hidden="true" />
              ) : (
                <PlusCircle size={11} aria-hidden="true" />
              )}
              <span>
                {cardStaged
                  ? t("synergies.bilinks.cardStagedBtn")
                  : t("synergies.bilinks.makeCardBtn")}
              </span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export default ReadingConceptMapModal;
