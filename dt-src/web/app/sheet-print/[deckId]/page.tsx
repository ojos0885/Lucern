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
  }
}

function SheetPrintContent() {
  const { t } = useTranslation();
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
  const [zoomWarning, setZoomWarning] = useState(false);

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
      setError("Missing deckId");
      setLoading(false);
      return;
    }

    let alive = true;
    const ctrl = new AbortController();
    window.__LUCERN_SHEET_PRINT_READY__ = false;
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
        setDeck(res.deck);
      } catch (err) {
        if (!alive || ctrl.signal.aborted) return;
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (alive) setLoading(false);
      }
    }

    void fetchDeck();
    return () => {
      alive = false;
      ctrl.abort();
    };
  }, [deckId, materialId]);

  const filteredPages = useMemo(() => {
    const allPages = deck?.pages ?? [];
    if (!pagesParam.trim()) return allPages;
    const allow = new Set(
      pagesParam
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    );
    const matched = allPages.filter((p) => allow.has(p.pageId));
    return matched.length > 0 ? matched : allPages;
  }, [deck, pagesParam]);

  useEffect(() => {
    if (loading || !deck || filteredPages.length === 0) return;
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
      let hasLowZoom = false;

      for (const page of filteredPages) {
        const frame = frameRefs.current.get(page.pageId);
        if (!frame) continue;
        const inner = frame.querySelector<HTMLElement>(".ks-sheet-inner");
        if (!inner) continue;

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
        nextZooms[page.pageId] = z;
        frame.style.setProperty("--ks-print-zoom", z.toFixed(4));
        if (z < 0.65) {
          hasLowZoom = true;
        }
      }

      if (cancelled) return;
      setPageZooms(nextZooms);
      setZoomWarning(hasLowZoom);
      window.__LUCERN_SHEET_PRINT_READY__ = true;
    }

    void measureAndSettle();
    return () => {
      cancelled = true;
    };
  }, [loading, deck, filteredPages, budget, zoomLevel, clozeMode, cramActive, expandedMasteredIds]);

  const emptyClozeSet = useMemo(() => new Set<string>(), []);
  const noopToggle = useCallback(() => {}, []);

  const pageCssRule = `@page { size: ${paper} ${landscape ? "landscape" : "portrait"}; margin: 7mm 8mm; }`;

  return (
    <main className="ks-print-route" data-ks-print-root="true">
      <style>{pageCssRule}</style>

      <div className="ks-print-preview-bar">
        <div className="ks-print-preview-meta">
          <strong>{deck?.title || t("knowledgeSheet.printHeaderTitle", { defaultValue: "全景知识挂图打印预览" })}</strong>
          <span>{`${paper} ${landscape ? t("knowledgeSheet.landscape", { defaultValue: "横版" }) : t("knowledgeSheet.portrait", { defaultValue: "竖版" })}`}</span>
          {zoomWarning ? (
            <span className="ks-print-zoom-warning" data-testid="ks-print-zoom-warning">
              <AlertTriangle size={13} aria-hidden="true" />
              <span>
                {t("knowledgeSheet.printZoomWarning", {
                  defaultValue: "部分分页内容较密（缩放低于 65%），建议切换 A3 或拆分页",
                })}
              </span>
            </span>
          ) : null}
        </div>

        <button
          type="button"
          className="ks-print-action-btn"
          data-testid="ks-print-now-btn"
          onClick={() => window.print()}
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
