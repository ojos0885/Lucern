"use client";

import "katex/dist/katex.min.css";
import "@/features/knowledge-sheet/knowledge-sheet.css";
import "@/features/knowledge-sheet/print.css";
import {
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import { useParams, useSearchParams } from "next/navigation";
import { AlertTriangle, Loader2, Printer } from "lucide-react";
import { useTranslation } from "react-i18next";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { missingSheetContent } from "@/features/knowledge-sheet/contentCoverage";
import { partitionPrintPage } from "@/features/knowledge-sheet/printPartition";
import { settleBraces } from "@/features/knowledge-sheet/ElasticBrace";
import { KnowledgeSheetPageRenderer } from "@/features/knowledge-sheet/KnowledgeSheetPageRenderer";
import {
  getKnowledgeSheetById,
  getMaterialKnowledgeSheet,
} from "@/features/knowledge-sheet/transport/knowledge-sheet-client";
import type {
  ClozeMode,
  KnowledgeSheetDeck,
  ZoomLevel,
} from "@/features/knowledge-sheet/types";

interface PaperBudget {
  wDom: number;
  wPaper: number;
  hPaper: number;
  maxZoom: number;
}

function resolvePaperBudget(paper: "A4" | "A3", landscape: boolean): PaperBudget {
  if (paper === "A3") {
    return landscape
      ? { wDom: 1920, wPaper: 1488, hPaper: 996, maxZoom: 0.78 }
      : { wDom: 1330, wPaper: 1030, hPaper: 1440, maxZoom: 0.77 };
  }
  return landscape
    ? { wDom: 1330, wPaper: 1054, hPaper: 696, maxZoom: 0.79 }
    : { wDom: 940, wPaper: 726, hPaper: 1020, maxZoom: 0.77 };
}

function parseZoom(raw: string | null): ZoomLevel {
  if (raw === "L1" || raw === "L2" || raw === "L3") return raw;
  return "L3";
}

function parseCloze(raw: string | null): ClozeMode {
  if (raw === "none" || raw === "formulas" || raw === "redlines" || raw === "all") {
    return raw;
  }
  return "none";
}

declare global {
  interface Window {
    __LUCERN_SHEET_PRINT_READY__?: boolean;
    __LUCERN_SHEET_PRINT_ERROR__?: string;
  }
}

function SheetPrintContent() {
  const { t } = useTranslation();
  const invalidSelection = t("knowledgeSheet.invalidPrintSelection", {
    defaultValue: "所选节点或分页不属于当前稿，请刷新后重试。",
  });
  const tooDense = t("knowledgeSheet.printBlocked", {
    defaultValue: "当前分页无法在 65% 以上完整印刷，请分册或改用 A3。",
  });
  const incompletePrint = t("knowledgeSheet.incompletePrint", {
    defaultValue: "节点、公式或图片未完整载入，已停止导出。",
  });
  const params = useParams<{ deckId: string }>();
  const searchParams = useSearchParams();

  const deckId = typeof params?.deckId === "string" ? decodeURIComponent(params.deckId) : "";
  const materialId = searchParams.get("materialId") || "";
  const pagesParam = searchParams.get("pages") || "";
  const zoomLevel = parseZoom(searchParams.get("zoom"));
  const clozeMode = parseCloze(searchParams.get("cloze"));
  const paper: "A4" | "A3" = searchParams.get("paper") === "A3" ? "A3" : "A4";
  const landscape = searchParams.get("landscape") !== "0";
  const cramActive = searchParams.get("cram") === "1";
  const expandedParam = searchParams.get("expanded") || "";

  const expandedMasteredIds = useMemo(() => {
    if (!expandedParam.trim()) return new Set<string>();
    return new Set(
      expandedParam
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    );
  }, [expandedParam]);

  const budget = useMemo(
    () => resolvePaperBudget(paper, landscape),
    [paper, landscape],
  );

  const [deck, setDeck] = useState<KnowledgeSheetDeck | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [pageZooms, setPageZooms] = useState<Record<string, number>>({});
  const [ready, setReady] = useState(false);
  const [partition, setPartition] = useState<KnowledgeSheetDeck["pages"] | null>(null);
  const fail = useCallback((message: string) => {
    window.__LUCERN_SHEET_PRINT_ERROR__ = message;
    window.__LUCERN_SHEET_PRINT_READY__ = false;
    setError(message);
    setReady(false);
  }, []);

  const frameRefs = useRef<Map<string, HTMLElement>>(new Map());
  const setFrameRef = useCallback(
    (pageId: string) => (el: HTMLElement | null) => {
      if (el) frameRefs.current.set(pageId, el);
      else frameRefs.current.delete(pageId);
    },
    [],
  );

  useEffect(() => {
    document.body.classList.add("ks-print-body");
    window.__LUCERN_SHEET_PRINT_READY__ = false;
    return () => {
      document.body.classList.remove("ks-print-body");
      window.__LUCERN_SHEET_PRINT_READY__ = false;
    };
  }, []);

  useEffect(() => {
    if (!deckId) {
      fail("Missing deckId");
      setLoading(false);
      return;
    }

    let alive = true;
    const ctrl = new AbortController();
    window.__LUCERN_SHEET_PRINT_READY__ = false;
    window.__LUCERN_SHEET_PRINT_ERROR__ = "";
    setReady(false);
    setDeck(null);
    setPartition(null);
    setLoading(true);
    setError("");

    async function fetchDeck() {
      try {
        const wsId = activeWorkspaceId();
        const res = materialId
          ? await getMaterialKnowledgeSheet(materialId, deckId, {
              signal: ctrl.signal,
              workspaceId: wsId,
            })
          : await getKnowledgeSheetById(deckId, {
              signal: ctrl.signal,
              workspaceId: wsId,
            });
        if (!alive) return;
        const ids = new Set(res.deck.pages.flatMap(p => p.nodes.map(n => n.id)));
        if ([...expandedMasteredIds].some(id => !ids.has(id))) {
          fail(invalidSelection);
          return;
        }
        setDeck(res.deck);
      } catch (err) {
        if (!alive || ctrl.signal.aborted) return;
        fail(err instanceof Error ? err.message : String(err));
      } finally {
        if (alive) setLoading(false);
      }
    }

    void fetchDeck();
    return () => {
      alive = false;
      ctrl.abort();
    };
  }, [deckId, materialId, pagesParam, expandedMasteredIds, paper, landscape, zoomLevel, clozeMode, cramActive, fail, invalidSelection]);

  const selectedPages = useMemo(() => {
    const allPages = deck?.pages ?? [];
    if (!pagesParam.trim()) return allPages;
    const allow = new Set(
      pagesParam
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    );
    const matched = allPages.filter((p) => allow.has(p.pageId));
    return matched.length === allow.size ? matched : [];
  }, [deck, pagesParam]);
  const filteredPages = partition ?? selectedPages;

  useEffect(() => {
    if (loading || !deck || error) return;
    if (!filteredPages.length || new Set(filteredPages.map(p => p.pageId)).size !== filteredPages.length) {
      fail(invalidSelection);
      return;
    }
    // Allow a full 24-page textbook atlas to bisect dense pages into up to 64 print sheets.
    const MAX_PRINT_SHEETS = 64;
    if (filteredPages.length > MAX_PRINT_SHEETS) { fail(tooDense); return; }
    let cancelled = false;

    async function measureAndSettle() {
      if (document.fonts && document.fonts.ready) {
        try {
          await document.fonts.ready;
        } catch {
          // ignore font wait failure
        }
      }
      if (cancelled) return;

      await new Promise<void>((resolve) =>
        window.requestAnimationFrame(() => resolve()),
      );
      if (cancelled) return;

      // Wait for all cropped figure images to settle before final brace & zoom measurement
      const pendingImgs: Promise<void>[] = [];
      for (const page of filteredPages) {
        const frame = frameRefs.current.get(page.pageId);
        if (!frame) continue;
        for (const img of Array.from(frame.querySelectorAll<HTMLImageElement>("img"))) {
          if (img.complete) continue;
          pendingImgs.push(
            new Promise<void>((resolve) => {
              let settled = false;
              const done = () => {
                if (settled) return;
                settled = true;
                img.removeEventListener("load", done);
                img.removeEventListener("error", done);
                resolve();
              };
              img.addEventListener("load", done, { once: true });
              img.addEventListener("error", done, { once: true });
              window.setTimeout(done, 4000);
            }),
          );
        }
      }
      if (pendingImgs.length > 0) {
        await Promise.all(pendingImgs);
        if (cancelled) return;
      }

      // Allow SVG pathway/decision/lane layouts one paint frame to settle after images
      await new Promise<void>((resolve) =>
        window.requestAnimationFrame(() => resolve()),
      );
      if (cancelled) return;

      const nextZooms: Record<string, number> = {};
      const low = new Set<string>();
      const lowZooms: Record<string, number> = {};

      for (const page of filteredPages) {
        const frame = frameRefs.current.get(page.pageId);
        const inner = frame?.querySelector<HTMLElement>(".ks-sheet-inner");
        if (!frame || !inner) throw new Error(tooDense);
        const incomplete = zoomLevel === "L3" && !cramActive && clozeMode === "none" &&
          missingSheetContent(inner, page).length > 0;
        if (incomplete || Array.from(frame.querySelectorAll("img")).some(img => !img.complete || !img.naturalWidth)) {
          throw new Error(incompletePrint);
        }

        // Space out short sheets only after the actual font and image metrics are known.
        delete inner.dataset.spacious;
        const room = budget.hPaper / budget.maxZoom;
        if (inner.scrollHeight < 0.68 * room) {
          inner.dataset.spacious = "true";
          if (inner.scrollHeight > room - 45 || inner.scrollWidth > budget.wDom) {
            delete inner.dataset.spacious;
          }
        }
        settleBraces(inner, 1.0, 3);

        const footer = frame.querySelector<HTMLElement>(".ks-print-footer");
        const natW = Math.max(budget.wDom, inner.scrollWidth || budget.wDom);
        const footerH = footer ? footer.offsetHeight + 10 : 28;
        const natH = Math.max(1, (inner.scrollHeight || 700) + footerH);
        const computed = Math.min(
          budget.maxZoom,
          budget.wPaper / natW,
          budget.hPaper / natH,
        );
        const z = Math.floor(computed * 10000) / 10000;
        if (z < 0.65) {
          low.add(page.pageId);
          lowZooms[page.pageId] = z;
        } else {
          nextZooms[page.pageId] = z;
        }
      }

      if (cancelled) return;
      if (low.size) {
        const used = new Set(filteredPages.map(p => p.pageId));
        const next = filteredPages.flatMap(p => low.has(p.pageId) ? partitionPrintPage(p, used) : [p]);
        if (next.length > filteredPages.length && next.length <= MAX_PRINT_SHEETS) {
          setPartition(next);
          return;
        }
        // If every remaining low-zoom page is indivisible yet still readable (>= 45%),
        // gracefully fit it on the sheet instead of aborting the entire PDF export.
        const MIN_FALLBACK_ZOOM = 0.45;
        const unreadable = [...low].some(pid => (lowZooms[pid] ?? 0) < MIN_FALLBACK_ZOOM);
        if (unreadable || next.length > MAX_PRINT_SHEETS) {
          fail(tooDense);
          return;
        }
        for (const pid of low) {
          nextZooms[pid] = Math.max(MIN_FALLBACK_ZOOM, lowZooms[pid] ?? MIN_FALLBACK_ZOOM);
        }
      }
      setPageZooms(nextZooms);
      setReady(true);
    }

    void measureAndSettle().catch(err => {
      if (!cancelled) fail(err instanceof Error ? err.message : tooDense);
    });
    return () => {
      cancelled = true;
    };
  }, [
    loading, deck, filteredPages, budget, zoomLevel, clozeMode, cramActive,
    expandedMasteredIds, error, fail, invalidSelection, tooDense, incompletePrint,
  ]);

  // Signal Electron only after React applied the final page count and CSS zoom.
  useEffect(() => {
    if (!ready || error || loading) return;
    const id = requestAnimationFrame(() => { window.__LUCERN_SHEET_PRINT_READY__ = true; });
    return () => { cancelAnimationFrame(id); window.__LUCERN_SHEET_PRINT_READY__ = false; };
  }, [ready, error, loading, pageZooms]);

  const emptyClozeSet = useMemo(() => new Set<string>(), []);
  const noopToggle = useCallback(() => {}, []);

  const pageCssRule = `@page { size: ${paper} ${landscape ? "landscape" : "portrait"}; margin: 7mm 8mm; }`;

  return (
    <main className="ks-print-route" data-ks-print-root="true" data-ready={ready && !error && !loading}>
      <style>{pageCssRule}</style>

      <div className="ks-print-preview-bar">
        <div className="ks-print-preview-meta">
          <strong>{deck?.title || t("knowledgeSheet.printHeaderTitle", { defaultValue: "全景知识挂图打印预览" })}</strong>
          <span>{`${paper} ${landscape ? t("knowledgeSheet.landscape", { defaultValue: "横版" }) : t("knowledgeSheet.portrait", { defaultValue: "竖版" })}`}</span>
        </div>

        <button
          type="button"
          className="ks-print-action-btn"
          data-testid="ks-print-now-btn"
          disabled={!ready || !!error || loading}
          onClick={() => { if (window.__LUCERN_SHEET_PRINT_READY__) window.print(); }}
        >
          <Printer size={14} aria-hidden="true" />
          <span>{t("knowledgeSheet.printNowBtn", { defaultValue: "立即打印 / 导出 PDF" })}</span>
        </button>
      </div>

      {loading ? (
        <div className="ks-print-pages-stack">
          <div className="ks-empty-state" role="status">
            <Loader2
              size={18}
              className="animate-spin motion-reduce:animate-none"
              aria-hidden="true"
            />
            <span>{t("knowledgeSheet.loadingDeck", { defaultValue: "正在加载全景知识挂图…" })}</span>
          </div>
        </div>
      ) : error ? (
        <div className="ks-print-pages-stack">
          <div className="ks-error-banner" role="alert">
            <AlertTriangle size={15} aria-hidden="true" />
            <span>{error}</span>
          </div>
        </div>
      ) : deck ? (
        <div className="ks-print-pages-stack">
          {filteredPages.map((page, idx) => {
            const z = pageZooms[page.pageId] ?? budget.maxZoom;
            const frameStyle = {
              "--ks-paper-height": `${budget.hPaper}px`,
              "--ks-design-width": `${budget.wDom}px`,
              "--ks-print-zoom": z.toFixed(4),
            } as CSSProperties;

            return (
              <section
                key={page.pageId}
                ref={setFrameRef(page.pageId)}
                className="ks-page-frame ks-print-theme"
                style={frameStyle}
                data-page-id={page.pageId}
                data-print-zoom={z.toFixed(4)}
              >
                <div className="ks-print-scale-viewport">
                  <KnowledgeSheetPageRenderer
                    deck={deck}
                    page={page}
                    pageIndex={idx}
                    totalPages={filteredPages.length}
                    zoomLevel={zoomLevel}
                    clozeMode={clozeMode}
                    revealedClozeIds={emptyClozeSet}
                    onToggleCloze={noopToggle}
                    materialId={materialId || deck.sources?.[0]?.materialId}
                    cramActive={cramActive}
                    expandedMasteredIds={expandedMasteredIds}
                    isPrintMode
                  />
                </div>
                <footer className="ks-print-footer">
                  <span>
                    {t("knowledgeSheet.printFooterBrand", {
                      defaultValue: "Lucern Knowledge Sheet · 矢量印刷态",
                    })}
                  </span>
                  <span>
                    {t("knowledgeSheet.printFooterMetrics", {
                      paper,
                      pct: Math.round(z * 100),
                      page: idx + 1,
                      total: filteredPages.length,
                      defaultValue: `${paper} · 矢量拟合 ${Math.round(z * 100)}% · 第 ${idx + 1}/${filteredPages.length} 页`,
                    })}
                  </span>
                </footer>
              </section>
            );
          })}
        </div>
      ) : null}
    </main>
  );
}

export default function SheetPrintPage() {
  return (
    <Suspense fallback={null}>
      <SheetPrintContent />
    </Suspense>
  );
}
