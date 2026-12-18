"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpen,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileText,
  Link2,
  Loader2,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  RotateCcw,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { READING_MATERIALS } from "@/lib/learning-routes";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type {
  CustomLectureLanguage,
  PdfAnchorSpec,
} from "../transport/custom-lecture-api";
import "../whiteboard.css";

export interface PdfReferenceJumpTarget {
  materialId: string;
  pageNumber: number;
  quoteLocator?: string;
}

export type PdfPageExcerptLoader = (
  materialId: string,
  pageNumber: number,
  signal?: AbortSignal,
) => Promise<{ locator: number; text: string }>;

export interface WhiteboardPdfReferenceRailProps {
  pdfAnchor: PdfAnchorSpec | null | undefined;
  activeFrameId?: string | null;
  activeFramePage?: number | null;
  open: boolean;
  onToggleOpen: (next: boolean) => void;
  side?: "right" | "left";
  language?: CustomLectureLanguage;
  workspaceId?: string;
  onOpenInReader?: (target: PdfReferenceJumpTarget) => void;
  /** Optional injectable loader; defaults to lazy dynamic import of `@/lib/reading-api`. */
  loadPageExcerpt?: PdfPageExcerptLoader;
  className?: string;
}

async function defaultDynamicPageExcerptLoader(
  materialId: string,
  pageNumber: number,
  signal?: AbortSignal,
): Promise<{ locator: number; text: string }> {
  const mod = await import("@/lib/reading-api");
  const unit = await mod.getUnitText(materialId, pageNumber, signal);
  return { locator: unit.locator, text: unit.text };
}

function buildCanonicalReaderHref(
  materialId: string,
  pageNumber: number,
  workspaceId?: string,
  quote?: string,
): string {
  const query = new URLSearchParams({
    material: materialId,
    unit: String(Math.max(1, pageNumber)),
  });
  const cleanQuote = (quote || "").trim();
  if (cleanQuote) {
    query.set("quote", cleanQuote.slice(0, 200));
  }
  const base = `${READING_MATERIALS}?${query.toString()}`;
  const ws = workspaceId ?? activeWorkspaceId();
  return ws ? scopedUrl(base, ws) : base;
}

function extractReadableSnippet(rawText: string): string {
  const lines = (rawText || "")
    .slice(0, 2400)
    .split(/\r?\n/)
    .map((row) => row.trim())
    .filter((row) => row.length > 0 && !/^\d+$/.test(row));
  return lines.slice(0, 6).join("\n");
}

function formatReadableLocator(raw: string, isEn: boolean): string {
  const clean = (raw || "").trim();
  if (!clean) return "";
  // Avoid leaking raw technical dotted locator keys directly in Chinese UI
  if (/^[a-z0-9_.:-]+$/i.test(clean)) {
    const paraMatch = clean.match(/para(?:graph)?[_.-]?(\d+)/i);
    if (paraMatch) {
      return isEn ? `Paragraph ${paraMatch[1]}` : `第 ${paraMatch[1]} 段`;
    }
    const secMatch = clean.match(/(?:sec|ch)[_.-]?(\d+)/i);
    if (secMatch) {
      return isEn ? `Section ${secMatch[1]}` : `第 ${secMatch[1]} 节`;
    }
    return isEn ? "Anchored passage" : "已定位原书片段";
  }
  return clean;
}

export function WhiteboardPdfReferenceRail({
  pdfAnchor,
  activeFrameId,
  activeFramePage,
  open,
  onToggleOpen,
  side = "right",
  language = "zh",
  workspaceId,
  onOpenInReader,
  loadPageExcerpt,
  className = "",
}: WhiteboardPdfReferenceRailProps) {
  const { t } = useTranslation();
  const isEn = language === "en";

  const resolvedFramePage = useMemo(() => {
    if (typeof activeFramePage === "number" && activeFramePage >= 1) {
      return Math.floor(activeFramePage);
    }
    if (pdfAnchor && activeFrameId) {
      const mapped = pdfAnchor.frame_page_map?.[activeFrameId];
      if (typeof mapped === "number" && mapped >= 1) {
        return Math.floor(mapped);
      }
    }
    return Math.max(1, Math.floor(pdfAnchor?.page_number ?? 1));
  }, [activeFrameId, activeFramePage, pdfAnchor]);

  const anchorPage = Math.max(1, Math.floor(pdfAnchor?.page_number ?? 1));
  const materialId = (pdfAnchor?.material_id || "").trim();
  const excerptText = (pdfAnchor?.excerpt_text || "").trim();
  const anchorIdentity = `${materialId}|${anchorPage}|${excerptText}`;

  // Scope manual page & follow state to anchorIdentity so switching materials/anchors
  // immediately resolves displayedPage on the very first render without a stale-page fetch.
  const [navState, setNavState] = useState<{
    anchorKey: string;
    follow: boolean;
    page: number;
  }>(() => ({
    anchorKey: anchorIdentity,
    follow: true,
    page: resolvedFramePage,
  }));
  const [pageTextMap, setPageTextMap] = useState<Record<string, string>>({});
  const [loadingPage, setLoadingPage] = useState(false);
  const [errorPageKey, setErrorPageKey] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const pageTextMapRef = useRef<Record<string, string>>({});
  const loadPageExcerptRef = useRef(loadPageExcerpt);
  loadPageExcerptRef.current = loadPageExcerpt;

  const followFramePage = navState.anchorKey === anchorIdentity ? navState.follow : true;
  const manualPage =
    navState.anchorKey === anchorIdentity ? navState.page : resolvedFramePage;
  const displayedPage = followFramePage ? resolvedFramePage : manualPage;
  const isOnAnchorPage = displayedPage === anchorPage;

  const pageCacheKey = materialId ? `${materialId}:${displayedPage}` : "";
  const cachedPageText = pageCacheKey ? pageTextMap[pageCacheKey] : undefined;
  const hasLoadErrorOnCurrentPage = Boolean(
    pageCacheKey && errorPageKey === pageCacheKey,
  );

  // Reset cached excerpts if the underlying material changes
  const prevMaterialRef = useRef(materialId);
  useEffect(() => {
    if (prevMaterialRef.current !== materialId) {
      prevMaterialRef.current = materialId;
      abortRef.current?.abort();
      abortRef.current = null;
      pageTextMapRef.current = {};
      setPageTextMap({});
      setLoadingPage(false);
      setErrorPageKey(null);
    }
  }, [materialId]);

  // On-demand lazy page text loading only when rail is open and user views a page without excerpt
  const triggerLoadPageText = useCallback(
    async (pageNum: number) => {
      if (!materialId) return;
      const cacheKey = `${materialId}:${pageNum}`;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      setLoadingPage(true);
      setErrorPageKey((prev) => (prev === cacheKey ? null : prev));
      try {
        const loader = loadPageExcerptRef.current ?? defaultDynamicPageExcerptLoader;
        const unit = await loader(materialId, pageNum, controller.signal);
        if (controller.signal.aborted) return;
        const snippet = extractReadableSnippet(unit.text);
        pageTextMapRef.current = { ...pageTextMapRef.current, [cacheKey]: snippet };
        setPageTextMap((prev) => ({ ...prev, [cacheKey]: snippet }));
      } catch {
        if (!controller.signal.aborted) {
          setErrorPageKey(cacheKey);
        }
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null;
          setLoadingPage(false);
        }
      }
    },
    [materialId],
  );

  useEffect(() => {
    if (!open || !materialId) {
      setLoadingPage(false);
      return;
    }
    const cacheKey = `${materialId}:${displayedPage}`;
    // Skip eager network fetch on the anchor page when excerpt_text is already provided inline
    const shouldSkipAutoFetch =
      (isOnAnchorPage && Boolean(excerptText)) ||
      pageTextMapRef.current[cacheKey] !== undefined;
    if (shouldSkipAutoFetch) {
      setLoadingPage(false);
    } else {
      void triggerLoadPageText(displayedPage);
    }
    return () => {
      abortRef.current?.abort();
      abortRef.current = null;
    };
  }, [
    displayedPage,
    excerptText,
    isOnAnchorPage,
    materialId,
    open,
    triggerLoadPageText,
  ]);

  if (!pdfAnchor) return null;

  const railTitle =
    (pdfAnchor.title || "").trim() ||
    t("whiteboard.pdfRail.defaultTitle", {
      defaultValue: isEn ? "Source PDF Reference" : "原书 PDF 对照",
    });

  const readableLocator = formatReadableLocator(pdfAnchor.quote_locator, isEn);

  const handlePrevPage = () => {
    const next = Math.max(1, displayedPage - 1);
    setNavState({ anchorKey: anchorIdentity, follow: false, page: next });
  };

  const handleNextPage = () => {
    const next = displayedPage + 1;
    setNavState({ anchorKey: anchorIdentity, follow: false, page: next });
  };

  const handleToggleFollow = () => {
    setNavState((prev) => {
      const currentFollow = prev.anchorKey === anchorIdentity ? prev.follow : true;
      const nextFollow = !currentFollow;
      return {
        anchorKey: anchorIdentity,
        follow: nextFollow,
        page: nextFollow ? resolvedFramePage : displayedPage,
      };
    });
  };

  const handleJumpToFramePage = () => {
    setNavState({ anchorKey: anchorIdentity, follow: true, page: resolvedFramePage });
  };

  const handleOpenReader = () => {
    if (onOpenInReader) {
      onOpenInReader({
        materialId,
        pageNumber: displayedPage,
        quoteLocator: pdfAnchor.quote_locator || undefined,
      });
      return;
    }
    if (typeof window !== "undefined" && materialId) {
      const href = buildCanonicalReaderHref(
        materialId,
        displayedPage,
        workspaceId,
        isOnAnchorPage ? excerptText : undefined,
      );
      window.open(href, "_blank", "noopener,noreferrer");
    }
  };

  const sideBorderClass =
    side === "left"
      ? "border-b border-[var(--border)] md:border-b-0 md:border-r"
      : "border-t border-[var(--border)] md:border-t-0 md:border-l";

  if (!open) {
    return (
      <div
        data-testid="wb-pdf-rail-collapsed"
        data-side={side}
        className={`flex shrink-0 flex-row items-center justify-end bg-[var(--card)] px-2 py-2 md:flex-col md:justify-start md:py-3 ${sideBorderClass} ${className}`}
      >
        <button
          type="button"
          data-testid="wb-pdf-rail-expand-btn"
          aria-expanded={false}
          aria-label={t("whiteboard.pdfRail.expandAria", {
            defaultValue: isEn ? "Expand PDF reference rail" : "展开原书 PDF 对照侧栏",
          })}
          onClick={() => onToggleOpen(true)}
          className="inline-flex min-h-9 flex-col items-center gap-1.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] px-2 py-2.5 text-xs font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
        >
          {side === "left" ? (
            <PanelLeftOpen size={16} aria-hidden="true" />
          ) : (
            <PanelRightOpen size={16} aria-hidden="true" />
          )}
          <span className="wb-mono-num">
            {t("whiteboard.pdfRail.pageShort", {
              page: displayedPage,
              defaultValue: isEn ? `p.${displayedPage}` : `P${displayedPage}`,
            })}
          </span>
        </button>
      </div>
    );
  }

  return (
    <aside
      data-testid="wb-pdf-rail"
      data-side={side}
      aria-label={t("whiteboard.pdfRail.regionAria", {
        defaultValue: isEn ? "PDF source reference rail" : "原书 PDF 对照侧栏",
      })}
      className={`flex max-h-[40%] w-full shrink-0 flex-col overflow-y-auto bg-[var(--card)] text-[var(--foreground)] md:max-h-none md:w-[300px] lg:w-[340px] ${sideBorderClass} ${className}`}
    >
      {/* Header */}
      <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] px-3.5 py-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <BookOpen
            size={15}
            className="shrink-0 text-[var(--primary)]"
            aria-hidden="true"
          />
          <h2 className="truncate text-sm font-semibold text-[var(--foreground)]">
            {railTitle}
          </h2>
        </div>
        <button
          type="button"
          data-testid="wb-pdf-rail-collapse-btn"
          aria-expanded={true}
          aria-label={t("whiteboard.pdfRail.collapseAria", {
            defaultValue: isEn ? "Collapse PDF reference rail" : "收起原书对照侧栏",
          })}
          onClick={() => onToggleOpen(false)}
          className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-[var(--dt-radius-md)] text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--secondary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
        >
          {side === "left" ? (
            <PanelLeftClose size={15} aria-hidden="true" />
          ) : (
            <PanelRightClose size={15} aria-hidden="true" />
          )}
        </button>
      </div>

      {/* Page stepper + frame page sync control */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--background)] px-3.5 py-2">
        <div className="flex items-center gap-1">
          <button
            type="button"
            data-testid="wb-pdf-rail-prev-page"
            disabled={displayedPage <= 1}
            aria-label={t("whiteboard.pdfRail.prevPage", {
              defaultValue: isEn ? "Previous page" : "上一页",
            })}
            onClick={handlePrevPage}
            className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] disabled:cursor-not-allowed disabled:opacity-45 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <ChevronLeft size={14} aria-hidden="true" />
          </button>
          <span
            data-testid="wb-pdf-rail-page-badge"
            className="wb-mono-num inline-flex min-h-8 items-center rounded-[var(--dt-radius-md)] bg-[var(--secondary)] px-2.5 text-xs font-medium text-[var(--foreground)]"
          >
            {t("whiteboard.pdfRail.pageIndicator", {
              page: displayedPage,
              defaultValue: isEn ? `Page ${displayedPage}` : `第 ${displayedPage} 页`,
            })}
          </span>
          <button
            type="button"
            data-testid="wb-pdf-rail-next-page"
            aria-label={t("whiteboard.pdfRail.nextPage", {
              defaultValue: isEn ? "Next page" : "下一页",
            })}
            onClick={handleNextPage}
            className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <ChevronRight size={14} aria-hidden="true" />
          </button>
        </div>

        <button
          type="button"
          data-testid="wb-pdf-rail-sync-toggle"
          aria-pressed={followFramePage}
          onClick={handleToggleFollow}
          className={`inline-flex min-h-8 items-center gap-1.5 rounded-full border px-2.5 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
            followFramePage
              ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
              : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          }`}
        >
          <Link2 size={12} aria-hidden="true" />
          <span>
            {t("whiteboard.pdfRail.syncFramePage", {
              defaultValue: isEn ? "Follow frame page" : "同步跟随当前幕页码",
            })}
          </span>
        </button>
      </div>

      {/* Re-sync notice if learner manually stepped away from the active frame's anchored page */}
      {!followFramePage && displayedPage !== resolvedFramePage ? (
        <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--secondary)] px-3.5 py-1.5 text-xs text-[var(--muted-foreground)]">
          <span>
            {t("whiteboard.pdfRail.currentFrameAnchoredAt", {
              page: resolvedFramePage,
              defaultValue: isEn
                ? `Current frame maps to p.${resolvedFramePage}`
                : `当前幕对应原书第 ${resolvedFramePage} 页`,
            })}
          </span>
          <button
            type="button"
            data-testid="wb-pdf-rail-resync-btn"
            onClick={handleJumpToFramePage}
            className="inline-flex items-center gap-1 font-medium text-[var(--primary)] hover:underline"
          >
            <RotateCcw size={12} aria-hidden="true" />
            <span>
              {t("whiteboard.pdfRail.resyncNow", {
                defaultValue: isEn ? "Sync" : "立即对齐",
              })}
            </span>
          </button>
        </div>
      ) : null}

      {/* Highlighted excerpt & on-demand page content */}
      <div className="flex-1 space-y-3 overflow-y-auto px-3.5 py-3">
        {excerptText ? (
          <section
            data-testid="wb-pdf-rail-quote-section"
            aria-label={t("whiteboard.pdfRail.quoteSectionAria", {
              defaultValue: isEn ? "Highlighted source excerpt" : "原书高亮引文",
            })}
            className="space-y-1.5"
          >
            <div className="flex items-center justify-between gap-2 text-xs text-[var(--muted-foreground)]">
              <span className="font-medium">
                {t("whiteboard.pdfRail.highlightLabel", {
                  defaultValue: isEn ? "Highlighted Quote" : "高亮引文对照",
                })}
              </span>
              {readableLocator ? (
                <span className="rounded bg-[var(--secondary)] px-1.5 py-0.5 text-xs text-[var(--muted-foreground)]">
                  {readableLocator}
                </span>
              ) : null}
            </div>
            <blockquote
              data-testid="wb-pdf-rail-quote"
              className="rounded-[var(--dt-radius-lg)] border-l-2 border-[var(--primary)] bg-[var(--dt-citation-paper)] px-3 py-2.5 text-sm leading-relaxed text-[var(--dt-citation-ink)]"
            >
              <mark
                className="rounded-sm bg-[var(--dt-color-citation-mark-wash)] px-1 py-0.5 text-[var(--dt-citation-ink)]"
              >
                <InlineMathText text={excerptText} />
              </mark>
            </blockquote>
          </section>
        ) : null}

        {/* On-demand page text panel */}
        <section
          aria-label={t("whiteboard.pdfRail.pageTextAria", {
            defaultValue: isEn ? "On-demand page text" : "按需加载页内原文",
          })}
          className="space-y-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--muted-foreground)]">
              <FileText size={13} aria-hidden="true" />
              <span>
                {t("whiteboard.pdfRail.pageContentTitle", {
                  page: displayedPage,
                  defaultValue: isEn
                    ? `Page ${displayedPage} Text`
                    : `第 ${displayedPage} 页原文摘录`,
                })}
              </span>
            </span>
            {materialId &&
            cachedPageText === undefined &&
            !loadingPage &&
            !hasLoadErrorOnCurrentPage ? (
              <button
                type="button"
                data-testid="wb-pdf-rail-load-page-btn"
                onClick={() => void triggerLoadPageText(displayedPage)}
                className="text-xs font-medium text-[var(--primary)] hover:underline"
              >
                {t("whiteboard.pdfRail.loadPageText", {
                  defaultValue: isEn ? "Load page text" : "按需加载整页",
                })}
              </button>
            ) : null}
          </div>

          {loadingPage ? (
            <div
              role="status"
              data-testid="wb-pdf-rail-loading"
              className="flex items-center gap-2 py-2 text-xs text-[var(--muted-foreground)]"
            >
              <Loader2
                size={14}
                className="animate-spin motion-reduce:animate-none text-[var(--primary)]"
                aria-hidden="true"
              />
              <span>
                {t("whiteboard.pdfRail.loadingPage", {
                  defaultValue: isEn ? "Loading original page..." : "正在按需载入原书页文本…",
                })}
              </span>
            </div>
          ) : hasLoadErrorOnCurrentPage ? (
            <div role="status" data-testid="wb-pdf-rail-error" className="space-y-1.5 text-xs text-[var(--muted-foreground)]">
              <p className="m-0">
                {t("whiteboard.pdfRail.loadFailed", {
                  defaultValue: isEn
                    ? "Could not load this page preview. The highlighted quote remains available."
                    : "该页全文暂未加载，上方高亮引文仍可随时对照。",
                })}
              </p>
              <button
                type="button"
                data-testid="wb-pdf-rail-retry-btn"
                onClick={() => void triggerLoadPageText(displayedPage)}
                className="font-medium text-[var(--primary)] hover:underline"
              >
                {t("whiteboard.pdfRail.retryLoad", {
                  defaultValue: isEn ? "Retry" : "重新加载",
                })}
              </button>
            </div>
          ) : cachedPageText !== undefined ? (
            cachedPageText.length > 0 ? (
              <div
                data-testid="wb-pdf-rail-page-text"
                className="whitespace-pre-line text-xs leading-6 text-[var(--foreground)]"
              >
                <InlineMathText text={cachedPageText} />
              </div>
            ) : (
              <p
                data-testid="wb-pdf-rail-page-empty"
                className="m-0 text-xs leading-5 text-[var(--muted-foreground)]"
              >
                {t("whiteboard.pdfRail.emptyPageText", {
                  defaultValue: isEn
                    ? "No extractable text was found on this page."
                    : "该页未提取到可显示的文本内容。",
                })}
              </p>
            )
          ) : (
            <p className="m-0 text-xs leading-5 text-[var(--muted-foreground)]">
              {t("whiteboard.pdfRail.lazyHint", {
                defaultValue: isEn
                  ? "Page text loads on demand to keep startup fast."
                  : "原书正文采用按需加载，点击“按需加载整页”或翻页后立即展示。",
              })}
            </p>
          )}
        </section>
      </div>

      {/* Footer CTA: Jump to original page in Reader */}
      <div className="border-t border-[var(--border)] px-3.5 py-2.5">
        <button
          type="button"
          data-testid="wb-pdf-rail-open-reader-btn"
          disabled={!materialId && !onOpenInReader}
          onClick={handleOpenReader}
          className="inline-flex min-h-9 w-full items-center justify-center gap-1.5 rounded-[var(--dt-radius-lg)] border border-[var(--primary)] bg-[var(--primary)] px-3 text-xs font-medium text-[var(--primary-foreground)] transition-opacity duration-150 motion-reduce:transition-none hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
        >
          <ExternalLink size={14} aria-hidden="true" />
          <span>
            {t("whiteboard.pdfRail.openInReader", {
              page: displayedPage,
              defaultValue: isEn
                ? `Jump to Reader (p.${displayedPage})`
                : `跳转到阅读器原页（第 ${displayedPage} 页）`,
            })}
          </span>
        </button>
      </div>
    </aside>
  );
}
