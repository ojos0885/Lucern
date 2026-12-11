"use client";

import "./knowledge-sheet.css";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  AlertTriangle,
  Eye,
  Loader2,
  Maximize2,
  Minimize2,
  Printer,
  RefreshCw,
  RotateCcw,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { KnowledgeSheetPageRenderer } from "./KnowledgeSheetPageRenderer";
import {
  exportKnowledgeSheetPdfViaDesktop,
  getMaterialKnowledgeSheet,
  hasDesktopSheetPdfExporter,
  listMaterialKnowledgeSheets,
  streamKnowledgeSheet,
} from "./transport/knowledge-sheet-client";
import type {
  ClozeMode,
  KnowledgeSheetDeck,
  KnowledgeSheetHeatmapSummary,
  KnowledgeSheetPage,
  SheetNode,
  ZoomLevel,
} from "./types";

export interface KnowledgeSheetWorkbenchProps {
  materialId: string;
  materialTitle?: string;
  initialDeck?: KnowledgeSheetDeck | null;
  initialDeckId?: string;
  examDate?: string | null;
  onJumpToLocator?: (locator: number) => void;
  isFullscreen?: boolean;
  onToggleFullscreen?: () => void;
  onDeckLoaded?: (deck: KnowledgeSheetDeck) => void;
}

function escapeSelectorAttr(value: string): string {
  if (typeof CSS !== "undefined" && typeof CSS.escape === "function") {
    return CSS.escape(value);
  }
  return value.replace(/[^A-Za-z0-9_-]/g, "\\$&");
}

const ZOOM_RANK: Record<ZoomLevel, number> = { L1: 1, L2: 2, L3: 3 };

function isVisibleUnderZoom(
  el: Element,
  activeZoom: ZoomLevel,
  rootBoundary: Element | null,
): boolean {
  const activeRank = ZOOM_RANK[activeZoom];
  let cur: Element | null = el;
  while (cur && cur !== rootBoundary) {
    if (cur instanceof HTMLElement) {
      if (cur.style.display === "none") return false;
      if (window.getComputedStyle(cur).display === "none") return false;
      const minZoom = cur.getAttribute("data-min-zoom");
      if (minZoom === "L1" || minZoom === "L2" || minZoom === "L3") {
        if (ZOOM_RANK[minZoom] > activeRank) return false;
      }
    }
    cur = cur.parentElement;
  }
  return true;
}

function mergeBranchNodes(
  existing: SheetNode[],
  incoming: SheetNode[],
): SheetNode[] {
  const byId = new Map(existing.map((n) => [n.id, n]));
  for (const node of incoming) {
    byId.set(node.id, node);
  }
  return Array.from(byId.values());
}

function countDeckHeatmap(deck: KnowledgeSheetDeck | null): KnowledgeSheetHeatmapSummary | null {
  if (!deck) return null;
  let critical = 0;
  let warning = 0;
  let mastered = 0;
  let unreviewed = 0;
  let hasAny = false;

  for (const page of deck.pages) {
    for (const node of page.nodes) {
      const tier = node.fsrsMetrics?.heatTier;
      if (!tier) continue;
      hasAny = true;
      if (tier === "critical") critical += 1;
      else if (tier === "warning") warning += 1;
      else if (tier === "mastered") mastered += 1;
      else unreviewed += 1;
    }
    for (const grp of page.contrastMatrix?.groups ?? []) {
      for (const row of grp.rows) {
        if (!row.heatTier) continue;
        hasAny = true;
        if (row.heatTier === "critical") critical += 1;
        else if (row.heatTier === "warning") warning += 1;
        else if (row.heatTier === "mastered") mastered += 1;
        else unreviewed += 1;
      }
    }
  }

  return hasAny
    ? {
        critical_nodes: critical,
        warning_nodes: warning,
        mastered_nodes: mastered,
        unreviewed_nodes: unreviewed,
      }
    : null;
}

export default function KnowledgeSheetWorkbench({
  materialId,
  materialTitle,
  initialDeck = null,
  initialDeckId,
  examDate,
  onJumpToLocator,
  isFullscreen,
  onToggleFullscreen,
  onDeckLoaded,
}: KnowledgeSheetWorkbenchProps) {
  const { t, i18n } = useTranslation();
  const lang = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";

  const [deck, setDeck] = useState<KnowledgeSheetDeck | null>(initialDeck);
  const [heatmapSummary, setHeatmapSummary] = useState<KnowledgeSheetHeatmapSummary | null>(
    () => countDeckHeatmap(initialDeck),
  );
  const [activePageIndex, setActivePageIndex] = useState(0);
  const [zoomLevel, setZoomLevel] = useState<ZoomLevel>("L3");
  const [clozeMode, setClozeMode] = useState<ClozeMode>("none");
  const [revealedClozeIds, setRevealedClozeIds] = useState<Set<string>>(() => new Set());
  const [loading, setLoading] = useState(!initialDeck && Boolean(materialId));
  const [streaming, setStreaming] = useState(false);
  const [streamProgress, setStreamProgress] = useState<{ done: number; total: number } | null>(null);
  const [exportingPdf, setExportingPdf] = useState(false);
  const [statusNotice, setStatusNotice] = useState<string>("");
  const [error, setError] = useState<string>("");

  const stageWrapRef = useRef<HTMLDivElement>(null);
  const anchorRef = useRef<{ nodeId: string; prevTop: number } | null>(null);
  const streamAbortRef = useRef<AbortController | null>(null);

  const [clozeCounts, setClozeCounts] = useState({ revealed: 0, total: 0 });

  const recomputeClozeCounts = useCallback(() => {
    const wrap = stageWrapRef.current;
    if (!wrap || clozeMode === "none") {
      setClozeCounts({ revealed: 0, total: 0 });
      return;
    }
    const targets = Array.from(wrap.querySelectorAll<HTMLElement>(".ks-cloze-target")).filter(
      (el) => isVisibleUnderZoom(el, zoomLevel, wrap),
    );
    const revealed = targets.filter((el) => el.classList.contains("is-revealed")).length;
    setClozeCounts({ revealed, total: targets.length });
  }, [clozeMode, zoomLevel]);

  useEffect(() => {
    recomputeClozeCounts();
  }, [recomputeClozeCounts, deck, activePageIndex, zoomLevel, revealedClozeIds]);

  useEffect(() => {
    if (initialDeck) {
      setDeck(initialDeck);
      setHeatmapSummary(countDeckHeatmap(initialDeck));
      setLoading(false);
      return;
    }
    if (!materialId) {
      setLoading(false);
      return;
    }

    let alive = true;
    const ctrl = new AbortController();
    setLoading(true);
    setError("");

    async function loadExisting() {
      try {
        const wsId = activeWorkspaceId();
        let targetDeckId = initialDeckId;
        if (!targetDeckId) {
          const listed = await listMaterialKnowledgeSheets(materialId, {
            signal: ctrl.signal,
            workspaceId: wsId,
          });
          targetDeckId = listed.items?.[0]?.deck_id;
        }
        if (!alive) return;
        if (!targetDeckId) {
          setDeck(null);
          setLoading(false);
          return;
        }
        const res = await getMaterialKnowledgeSheet(materialId, targetDeckId, {
          examDate,
          signal: ctrl.signal,
          workspaceId: wsId,
        });
        if (!alive) return;
        setDeck(res.deck);
        setHeatmapSummary(res.heatmap_summary ?? countDeckHeatmap(res.deck));
        setActivePageIndex(0);
        onDeckLoaded?.(res.deck);
      } catch (err) {
        if (!alive || ctrl.signal.aborted) return;
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (alive) setLoading(false);
      }
    }

    void loadExisting();
    return () => {
      alive = false;
      ctrl.abort();
    };
  }, [initialDeck, initialDeckId, materialId, examDate, onDeckLoaded]);

  useEffect(() => {
    return () => {
      streamAbortRef.current?.abort();
    };
  }, []);

  const handleGenerateStream = useCallback(
    async (forceRebuild = false) => {
      if (!materialId || streaming) return;
      streamAbortRef.current?.abort();
      const ctrl = new AbortController();
      streamAbortRef.current = ctrl;

      setStreaming(true);
      setError("");
      setStatusNotice("");
      setStreamProgress(null);

      const wsId = activeWorkspaceId();
      let latestDeckId = deck?.deckId ?? "";

      try {
        await streamKnowledgeSheet(
          materialId,
          {
            language: lang,
            exam_date: examDate ?? null,
            force_rebuild: forceRebuild,
            aspect_target: "a4_landscape",
            preferred_archetype: "auto",
            enable_figures: true,
          },
          {
            onSkeleton: (skel) => {
              latestDeckId = skel.deck_id;
              if (skel.fsrs_heatmap) setHeatmapSummary(skel.fsrs_heatmap);
              setDeck({
                schemaVersion: "1.0.0",
                deckId: skel.deck_id,
                title: materialTitle || skel.pages[0]?.title || "",
                subjectId: "general",
                language: lang,
                aiBaseRev: skel.revision,
                sources: [{ materialId, role: "textbook", title: materialTitle }],
                pages: skel.pages,
                userOverrides: { version: 1, nodes: {} },
              });
              setActivePageIndex(0);
            },
            onBudgetPlan: (plan) => {
              setDeck((prev) => {
                if (!prev) return prev;
                const byId = new Map(prev.pages.map((p) => [p.pageId, p]));
                const updatedPages: KnowledgeSheetPage[] = plan.pages.map((bp, idx) => {
                  const existing = byId.get(bp.page_id);
                  if (existing) {
                    return {
                      ...existing,
                      title: bp.title || existing.title,
                      primaryArchetype: bp.primaryArchetype || existing.primaryArchetype,
                      pageSpan: bp.page_span ?? existing.pageSpan,
                    };
                  }
                  return {
                    pageId: bp.page_id,
                    pageOrder: idx,
                    title: bp.title,
                    primaryArchetype: bp.primaryArchetype,
                    aspectTarget: "a4_landscape",
                    pageSpan: bp.page_span,
                    nodes: [
                      {
                        id: `skel_${bp.page_id}`,
                        parentId: null,
                        orderIndex: 0,
                        tier: "root",
                        zoomLevel: "L1",
                        title: bp.title,
                      },
                    ],
                    edges: [],
                  };
                });
                return { ...prev, pages: updatedPages };
              });
            },
            onBranchDelta: (delta) => {
              setStreamProgress(delta.progress);
              setDeck((prev) => {
                if (!prev) return prev;
                const pages = prev.pages.map((page) => {
                  if (page.pageId !== delta.page_id) return page;
                  const mergedNodes = mergeBranchNodes(page.nodes, delta.nodes);
                  const mergedEdges = delta.edges?.length
                    ? [...page.edges, ...delta.edges]
                    : page.edges;
                  return {
                    ...page,
                    nodes: mergedNodes,
                    edges: mergedEdges,
                  };
                });
                return { ...prev, pages };
              });
            },
            onFigureCandidates: (figEvt) => {
              setDeck((prev) => {
                if (!prev) return prev;
                const byNode = new Map(
                  figEvt.attachments.map((a) => [a.node_id, a.figureCrop]),
                );
                const pages = prev.pages.map((page) => {
                  if (page.pageId !== figEvt.page_id) return page;
                  return {
                    ...page,
                    nodes: page.nodes.map((node) => {
                      const fig = byNode.get(node.id);
                      return fig ? { ...node, figureCrop: fig } : node;
                    }),
                  };
                });
                return { ...prev, pages };
              });
            },
            onDone: async (doneEvt) => {
              latestDeckId = doneEvt.deck_id || latestDeckId;
              setStreamProgress(null);
              if (latestDeckId) {
                try {
                  const res = await getMaterialKnowledgeSheet(materialId, latestDeckId, {
                    examDate,
                    workspaceId: wsId,
                  });
                  if (!ctrl.signal.aborted) {
                    setDeck(res.deck);
                    setHeatmapSummary(res.heatmap_summary ?? countDeckHeatmap(res.deck));
                    onDeckLoaded?.(res.deck);
                  }
                } catch {
                  // Keep streamed deck if post-fetch is unavailable
                }
              }
            },
            onError: (errEvt) => {
              setError(errEvt.message);
            },
          },
          { signal: ctrl.signal, workspaceId: wsId },
        );
      } catch (err) {
        if (!ctrl.signal.aborted) {
          setError(err instanceof Error ? err.message : String(err));
        }
      } finally {
        if (!ctrl.signal.aborted) {
          setStreaming(false);
          setStreamProgress(null);
        }
      }
    },
    [materialId, materialTitle, streaming, deck?.deckId, lang, examDate, onDeckLoaded],
  );

  const handleSelectZoom = useCallback((nextZoom: ZoomLevel) => {
    const scroller = stageWrapRef.current;
    if (scroller) {
      const vpCenter = scroller.getBoundingClientRect().top + scroller.clientHeight / 2;
      const nodes = Array.from(scroller.querySelectorAll<HTMLElement>("[data-node-id]"));
      let bestId: string | null = null;
      let bestTop = 0;
      let bestDist = Infinity;
      for (const el of nodes) {
        const rect = el.getBoundingClientRect();
        if (rect.height <= 0) continue;
        const dist = Math.abs(rect.top + rect.height / 2 - vpCenter);
        if (dist >= bestDist) continue;
        let candidate: HTMLElement | null = el;
        while (candidate && !isVisibleUnderZoom(candidate, nextZoom, scroller)) {
          candidate = candidate.parentElement?.closest<HTMLElement>("[data-node-id]") ?? null;
        }
        if (candidate && candidate.dataset.nodeId) {
          const candRect = candidate === el ? rect : candidate.getBoundingClientRect();
          if (candRect.height > 0) {
            bestDist = dist;
            bestId = candidate.dataset.nodeId;
            bestTop = candRect.top;
          }
        }
      }
      anchorRef.current = bestId ? { nodeId: bestId, prevTop: bestTop } : null;
    }
    setZoomLevel(nextZoom);
  }, []);

  useLayoutEffect(() => {
    const anchor = anchorRef.current;
    const scroller = stageWrapRef.current;
    if (!anchor || !scroller) return;
    anchorRef.current = null;
    const target = scroller.querySelector<HTMLElement>(
      `[data-node-id="${escapeSelectorAttr(anchor.nodeId)}"]`,
    );
    if (target) {
      const rect = target.getBoundingClientRect();
      if (rect.height > 0) {
        scroller.scrollTop += rect.top - anchor.prevTop;
      }
    }
  }, [zoomLevel]);

  const handleToggleCloze = useCallback((id: string) => {
    setRevealedClozeIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const handleResetCloze = useCallback(() => {
    setRevealedClozeIds(new Set());
  }, []);

  const handleRevealAllCloze = useCallback(() => {
    const wrap = stageWrapRef.current;
    if (!wrap) return;
    const ids = new Set<string>();
    wrap.querySelectorAll<HTMLElement>(".ks-cloze-target").forEach((el) => {
      if (isVisibleUnderZoom(el, zoomLevel, wrap) && el.dataset.clozeId) {
        ids.add(el.dataset.clozeId);
      }
    });
    setRevealedClozeIds(ids);
  }, [zoomLevel]);

  const pages = useMemo(() => deck?.pages ?? [], [deck?.pages]);
  const safePageIndex =
    pages.length > 0 ? Math.min(activePageIndex, pages.length - 1) : 0;
  const activePage = pages[safePageIndex] ?? null;

  const handleExportPdf = useCallback(async () => {
    if (!deck || exportingPdf) return;
    const wsId = activeWorkspaceId();
    if (hasDesktopSheetPdfExporter()) {
      setExportingPdf(true);
      setStatusNotice("");
      try {
        const res = await exportKnowledgeSheetPdfViaDesktop({
          deckId: deck.deckId,
          materialId,
          workspaceId: wsId,
          pageIds: pages.map((p) => p.pageId),
          pageSize: "A4",
          landscape: true,
          zoomLevel,
          clozeMode,
          suggestedFilename: deck.title,
        });
        if (res?.ok && !res.canceled) {
          setStatusNotice(
            t("knowledgeSheet.exportPdfSuccess", {
              defaultValue: "已导出矢量 PDF",
            }),
          );
        } else if (res && !res.ok && res.error) {
          setError(res.error);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setExportingPdf(false);
      }
      return;
    }

    const params = new URLSearchParams({
      materialId,
      zoom: zoomLevel,
      cloze: clozeMode,
      paper: "A4",
      landscape: "1",
    });
    const printUrl = scopedUrl(
      `/sheet-print/${encodeURIComponent(deck.deckId)}?${params.toString()}`,
      wsId,
    );
    const opened = typeof window !== "undefined" ? window.open(printUrl, "_blank", "noopener") : null;
    if (!opened && typeof window !== "undefined" && typeof window.print === "function") {
      window.print();
    }
  }, [deck, exportingPdf, materialId, pages, zoomLevel, clozeMode, t]);

  const effectiveHeatmap = useMemo(
    () => heatmapSummary ?? countDeckHeatmap(deck),
    [heatmapSummary, deck],
  );

  return (
    <div className="ks-workbench" data-testid="knowledge-sheet-workbench">
      <div
        className="ks-toolbar"
        role="toolbar"
        aria-label={t("knowledgeSheet.toolbarAria", {
          defaultValue: "全景知识挂图控制台",
        })}
      >
        <div className="ks-controls">
          {pages.length > 1 ? (
            <div
              className="ks-seg-group"
              role="group"
              aria-label={t("knowledgeSheet.pageSwitchAria", {
                defaultValue: "切换挂图分页",
              })}
            >
              {pages.map((p, idx) => (
                <button
                  key={p.pageId}
                  type="button"
                  data-testid={`ks-page-tab-${p.pageId}`}
                  className="ks-seg-btn"
                  aria-pressed={idx === safePageIndex}
                  onClick={() => setActivePageIndex(idx)}
                >
                  {`${idx + 1}. ${p.title}`}
                </button>
              ))}
            </div>
          ) : null}

          <div
            className="ks-seg-group"
            role="group"
            aria-label={t("knowledgeSheet.zoomAria", {
              defaultValue: "三级语义缩放",
            })}
          >
            {(["L1", "L2", "L3"] as const).map((lvl) => (
              <button
                key={lvl}
                type="button"
                data-testid={`ks-zoom-${lvl}`}
                className="ks-seg-btn"
                aria-pressed={zoomLevel === lvl}
                onClick={() => handleSelectZoom(lvl)}
              >
                {lvl === "L1"
                  ? t("knowledgeSheet.zoomL1", { defaultValue: "L1 骨架" })
                  : lvl === "L2"
                    ? t("knowledgeSheet.zoomL2", { defaultValue: "L2 复习" })
                    : t("knowledgeSheet.zoomL3", { defaultValue: "L3 完整" })}
              </button>
            ))}
          </div>

          <select
            data-testid="ks-cloze-select"
            className={`ks-select ${clozeMode !== "none" ? "is-active" : ""}`}
            aria-label={t("knowledgeSheet.clozeSelectAria", {
              defaultValue: "一键挖空自测模式",
            })}
            value={clozeMode}
            onChange={(e) => {
              setClozeMode(e.target.value as ClozeMode);
              setRevealedClozeIds(new Set());
            }}
          >
            <option value="none">
              {t("knowledgeSheet.clozeNone", { defaultValue: "挖空自测：关闭" })}
            </option>
            <option value="formulas">
              {t("knowledgeSheet.clozeFormulas", { defaultValue: "挖空：遮核心公式" })}
            </option>
            <option value="redlines">
              {t("knowledgeSheet.clozeRedlines", { defaultValue: "挖空：遮前提/判据" })}
            </option>
            <option value="all">
              {t("knowledgeSheet.clozeAll", { defaultValue: "挖空：全自测模式" })}
            </option>
          </select>

          {effectiveHeatmap ? (
            <div
              className="ks-heatmap-pill"
              data-testid="ks-fsrs-summary-chip"
              title={t("knowledgeSheet.fsrsSummaryTitle", {
                defaultValue: "基于当前学习记录的记忆掌握度分布",
              })}
            >
              <span className="ks-dot ks-dot-critical" aria-hidden="true" />
              <span>
                {t("knowledgeSheet.fsrsSummaryBadge", {
                  critical: effectiveHeatmap.critical_nodes,
                  warning: effectiveHeatmap.warning_nodes,
                  mastered: effectiveHeatmap.mastered_nodes,
                  defaultValue: `高危 ${effectiveHeatmap.critical_nodes} · 巩固 ${effectiveHeatmap.warning_nodes} · 稳固 ${effectiveHeatmap.mastered_nodes}`,
                })}
              </span>
            </div>
          ) : null}
        </div>

        <div className="ks-controls">
          {materialId ? (
            <button
              type="button"
              data-testid="ks-generate-btn"
              className="ks-pill-btn"
              disabled={streaming}
              onClick={() => void handleGenerateStream(Boolean(deck))}
            >
              {streaming ? (
                <Loader2
                  size={13}
                  className="animate-spin motion-reduce:animate-none"
                  aria-hidden="true"
                />
              ) : deck ? (
                <RefreshCw size={13} aria-hidden="true" />
              ) : (
                <Sparkles size={13} aria-hidden="true" />
              )}
              <span>
                {streaming && streamProgress
                  ? t("knowledgeSheet.streamingProgress", {
                      done: streamProgress.done,
                      total: streamProgress.total,
                      defaultValue: `生成中 (${streamProgress.done}/${streamProgress.total})…`,
                    })
                  : streaming
                    ? t("knowledgeSheet.streamingSkeleton", { defaultValue: "正在构建骨架…" })
                    : deck
                      ? t("knowledgeSheet.rebuildBtn", { defaultValue: "重新生成" })
                      : t("knowledgeSheet.generateBtn", { defaultValue: "生成全景知识挂图" })}
              </span>
            </button>
          ) : null}

          {deck ? (
            <button
              type="button"
              data-testid="ks-export-pdf-btn"
              className="ks-pill-btn is-print"
              disabled={exportingPdf}
              onClick={() => void handleExportPdf()}
            >
              {exportingPdf ? (
                <Loader2
                  size={13}
                  className="animate-spin motion-reduce:animate-none"
                  aria-hidden="true"
                />
              ) : (
                <Printer size={13} aria-hidden="true" />
              )}
              <span>
                {t("knowledgeSheet.exportPdfBtn", { defaultValue: "打印 / 导出矢量 PDF" })}
              </span>
            </button>
          ) : null}

          {onToggleFullscreen ? (
            <button
              type="button"
              data-testid="ks-fullscreen-btn"
              className="ks-pill-btn"
              aria-label={
                isFullscreen
                  ? t("knowledgeSheet.exitFullscreen", { defaultValue: "退出全屏" })
                  : t("knowledgeSheet.enterFullscreen", { defaultValue: "全屏工作台" })
              }
              onClick={onToggleFullscreen}
            >
              {isFullscreen ? (
                <Minimize2 size={13} aria-hidden="true" />
              ) : (
                <Maximize2 size={13} aria-hidden="true" />
              )}
              <span>
                {isFullscreen
                  ? t("knowledgeSheet.exitFullscreen", { defaultValue: "退出全屏" })
                  : t("knowledgeSheet.enterFullscreen", { defaultValue: "全屏工作台" })}
              </span>
            </button>
          ) : null}
        </div>
      </div>

      {clozeMode !== "none" || statusNotice ? (
        <div className="ks-status-strip is-visible" aria-live="polite">
          <div className="ks-status-left">
            {clozeMode !== "none" ? (
              <span className="ks-status-badge" data-testid="ks-cloze-status">
                {t("knowledgeSheet.clozeStatusText", {
                  revealed: clozeCounts.revealed,
                  total: clozeCounts.total,
                  defaultValue: `挖空自测进行中：已揭晓 ${clozeCounts.revealed} / ${clozeCounts.total}`,
                })}
              </span>
            ) : null}
            {statusNotice ? <span className="ks-status-badge">{statusNotice}</span> : null}
          </div>
          {clozeMode !== "none" ? (
            <div className="ks-controls">
              <button
                type="button"
                data-testid="ks-cloze-reset-btn"
                className="ks-mini-action"
                onClick={handleResetCloze}
              >
                <RotateCcw size={11} aria-hidden="true" />
                <span>
                  {t("knowledgeSheet.clozeResetBtn", { defaultValue: "全部重新遮蔽" })}
                </span>
              </button>
              <button
                type="button"
                data-testid="ks-cloze-reveal-all-btn"
                className="ks-mini-action"
                onClick={handleRevealAllCloze}
              >
                <Eye size={11} aria-hidden="true" />
                <span>
                  {t("knowledgeSheet.clozeRevealAllBtn", { defaultValue: "全部揭晓核对" })}
                </span>
              </button>
            </div>
          ) : null}
        </div>
      ) : null}

      {error ? (
        <div role="alert" className="ks-error-banner" data-testid="ks-error-banner">
          <AlertTriangle size={15} aria-hidden="true" />
          <span>{error}</span>
        </div>
      ) : null}

      <div ref={stageWrapRef} className="ks-stage-wrap">
        {loading ? (
          <div className="ks-empty-state" role="status">
            <Loader2
              size={18}
              className="animate-spin motion-reduce:animate-none"
              aria-hidden="true"
            />
            <span>
              {t("knowledgeSheet.loadingDeck", { defaultValue: "正在加载全景知识挂图…" })}
            </span>
          </div>
        ) : activePage && deck ? (
          <section
            className="ks-sheet-stage"
            data-zoom={zoomLevel}
            data-active-page={activePage.pageId}
          >
            <KnowledgeSheetPageRenderer
              deck={deck}
              page={activePage}
              pageIndex={safePageIndex}
              totalPages={pages.length}
              zoomLevel={zoomLevel}
              clozeMode={clozeMode}
              revealedClozeIds={revealedClozeIds}
              onToggleCloze={handleToggleCloze}
              onJumpToLocator={onJumpToLocator}
            />
          </section>
        ) : (
          <div className="ks-empty-state" data-testid="ks-empty-state">
            <p className="ks-empty-title">
              {t("knowledgeSheet.emptyTitle", {
                defaultValue: "尚未生成全景知识挂图",
              })}
            </p>
            <p className="ks-empty-desc">
              {t("knowledgeSheet.emptyDesc", {
                defaultValue:
                  "一键将当前资料提炼为弹性大括号分类图、公理双向推导图或易混对照矩阵，支持挖空自测与 A4 矢量 PDF 打印。",
              })}
            </p>
            {materialId ? (
              <button
                type="button"
                data-testid="ks-empty-generate-btn"
                className="ks-pill-btn is-print"
                disabled={streaming}
                onClick={() => void handleGenerateStream(false)}
              >
                <Sparkles size={14} aria-hidden="true" />
                <span>
                  {t("knowledgeSheet.generateBtn", { defaultValue: "生成全景知识挂图" })}
                </span>
              </button>
            ) : null}
          </div>
        )}
      </div>
    </div>
  );
}
