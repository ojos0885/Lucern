"use client";

import { SourceImage } from "@/shared/ui/SourceImage";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  BookmarkPlus,
  BookOpen,
  Check,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Loader2,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { apiFetch, apiUrl } from "@/lib/api";
import { convertAnnotationToCard } from "@/lib/closed-loop-api";
import type { Citation } from "@/lib/citation-sources";
import Tooltip from "@/shared/ui/Tooltip";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface CitationPeekRequest {
  citation: Citation;
  openInReader: (targetPage?: number) => Promise<void>;
}

/**
 * Convert a citation bbox into CSS percentage coordinates `[left, top, width, height]`
 * ONLY when it is safely interpretable on a rendered page image (0..1 normalised
 * fractions or MinerU 0..1000 normalised grid). PDF point rects without page point
 * dimensions are omitted rather than misdrawn.
 */
export function citationOverlayPercent(
  bbox: number[] | undefined,
  bboxSpace: Citation["bboxSpace"],
): { left: number; top: number; width: number; height: number } | null {
  if (!bbox || bbox.length !== 4) return null;
  if (!bbox.every((v) => Number.isFinite(v))) return null;
  const [x0, y0, x1, y1] = bbox;
  const left = Math.min(x0, x1);
  const right = Math.max(x0, x1);
  const top = Math.min(y0, y1);
  const bottom = Math.max(y0, y1);
  if (right <= left || bottom <= top) return null;

  let scale = 0;
  if (right <= 1.001 && bottom <= 1.001 && left >= -0.001 && top >= -0.001) {
    scale = 1;
  } else if (
    bboxSpace === "normalised" &&
    right <= 1001 &&
    bottom <= 1001 &&
    left >= -1 &&
    top >= -1
  ) {
    scale = 1000;
  } else {
    return null;
  }

  const l = Math.max(0, Math.min(1, left / scale));
  const r = Math.max(0, Math.min(1, right / scale));
  const t = Math.max(0, Math.min(1, top / scale));
  const b = Math.max(0, Math.min(1, bottom / scale));
  const w = r - l;
  const h = b - t;
  if (w <= 0 || h <= 0 || w * h > 0.7) return null;
  return {
    left: l * 100,
    top: t * 100,
    width: w * 100,
    height: h * 100,
  };
}

export function buildSourcePageUrl(
  citation: Citation,
  page: number,
): string | null {
  if (!Number.isSafeInteger(citation.readerPage) || (citation.readerPage ?? 0) < 1 || !Number.isSafeInteger(page) || page < 1) return null;
  if (citation.kbName && citation.documentKey) {
    const params = new URLSearchParams({
      source_path: citation.documentKey,
      page: String(page),
    });
    if (citation.digest && citation.digest.trim()) {
      params.set("source_hash", citation.digest.trim());
    }
    return `/api/knowledge-bases/${encodeURIComponent(citation.kbName)}/source-page?${params.toString()}`;
  }
  if (citation.materialId) {
    return `/api/reading/materials/${encodeURIComponent(citation.materialId)}/page-image/${Math.max(1, Math.floor(page))}`;
  }
  return null;
}

/**
 * R83 B1: Right-side split source peek drawer for `/chat` citation clicks.
 * Lets learners inspect the exact rendered PDF page, flip to adjacent pages
 * (for cross-page derivations), and jump into the full Immersive Reader on
 * demand — without losing chat scroll position or composer state.
 */
export default function CitationPeekDrawer({
  request,
  onClose,
}: {
  request: CitationPeekRequest | null;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const lang = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
  const visible = request !== null;
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const [renderedRequest, setRenderedRequest] =
    useState<CitationPeekRequest | null>(request);
  const [page, setPage] = useState<number>(request?.citation.readerPage ?? 1);
  const [pageCount, setPageCount] = useState<number | null>(null);
  const [imageState, setImageState] = useState<{
    key: string;
    objectUrl: string | null;
    loading: boolean;
    error: string;
  }>({ key: "", objectUrl: null, loading: false, error: "" });
  const [unitTextFallback, setUnitTextFallback] = useState<string>("");
  const [openingReader, setOpeningReader] = useState(false);
  const [stagingCard, setStagingCard] = useState(false);
  const [stagedCardDone, setStagedCardDone] = useState(false);
  const [stageCardError, setStageCardError] = useState("");

  if (request && request !== renderedRequest) {
    setRenderedRequest(request);
    setPage(request.citation.readerPage ?? 1);
    setPageCount(null);
    setUnitTextFallback("");
    setStagedCardDone(false);
    setStageCardError("");
  }

  useEffect(() => {
    if (!visible && renderedRequest) {
      const timer = window.setTimeout(() => setRenderedRequest(null), 300);
      return () => window.clearTimeout(timer);
    }
  }, [visible, renderedRequest]);

  useEffect(() => {
    if (!visible) return;
    closeBtnRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [visible, onClose]);

  const citation = renderedRequest?.citation ?? null;
  const section = citation?.readerPage === null;
  const pageUrl = useMemo(
    () => (citation ? buildSourcePageUrl(citation, page) : null),
    [citation, page],
  );

  useEffect(() => {
    if (!visible || !pageUrl) return;
    let cancelled = false;
    let createdUrl: string | null = null;
    const reqKey = pageUrl;
    setImageState({ key: reqKey, objectUrl: null, loading: true, error: "" });
    void (async () => {
      try {
        const res = await apiFetch(apiUrl(pageUrl), { cache: "no-store" });
        if (cancelled) return;
        if (!res.ok) {
          throw new Error(
            t("This page preview is currently unavailable (HTTP {{code}}).", {
              code: res.status,
            }),
          );
        }
        const rawCount = Number(res.headers.get("X-Page-Count") || "");
        if (Number.isFinite(rawCount) && rawCount > 0) {
          setPageCount(Math.floor(rawCount));
        }
        const blob = await res.blob();
        if (cancelled) return;
        createdUrl = URL.createObjectURL(blob);
        setImageState({
          key: reqKey,
          objectUrl: createdUrl,
          loading: false,
          error: "",
        });
      } catch (err) {
        if (cancelled) return;
        let fallbackText = "";
        if (citation?.materialId) {
          try {
            const unitRes = await apiFetch(
              apiUrl(
                `/api/reading/materials/${encodeURIComponent(citation.materialId)}/units/${Math.max(1, Math.floor(page))}`,
              ),
              { cache: "no-store" },
            );
            if (!cancelled && unitRes.ok) {
              const unitJson = (await unitRes.json()) as { text?: string };
              fallbackText = String(unitJson?.text || "").trim();
            }
          } catch {
            // keep image error fallback
          }
        }
        if (cancelled) return;
        setUnitTextFallback(fallbackText);
        setImageState({
          key: reqKey,
          objectUrl: null,
          loading: false,
          error: fallbackText
            ? ""
            : err instanceof Error
              ? err.message
              : t("Could not load source page image."),
        });
      }
    })();
    return () => {
      cancelled = true;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [visible, pageUrl, citation?.materialId, page, t]);

  // Only show the highlight rectangle on the exact cited page — never carry a
  // stale box onto adjacent pages when flipping Prev/Next.
  const overlayBox = useMemo(() => {
    if (!citation || page !== citation.readerPage) return null;
    return citationOverlayPercent(citation.bbox, citation.bboxSpace);
  }, [citation, page]);

  const canPrev = page > 1;
  const canNext = pageCount === null ? true : page < pageCount;
  const quoteText = citation?.quote || citation?.excerpt || "";

  const handleOpenFullReader = async () => {
    if (section || !renderedRequest || openingReader) return;
    setOpeningReader(true);
    try {
      await renderedRequest.openInReader(page);
    } finally {
      setOpeningReader(false);
    }
  };

  const handleStageToFsrsCard = async () => {
    if (section || !citation || stagingCard) return;
    setStagingCard(true);
    setStageCardError("");
    try {
      const seedQuote = (
        quoteText ||
        unitTextFallback ||
        `${citation.title} (p.${page})`
      )
        .trim()
        .slice(0, 1200);
      await convertAnnotationToCard({
        quote: seedQuote.length >= 4 ? seedQuote : `${citation.title} p.${page}`,
        note: `${citation.title} · p.${page}`,
        material_id: citation.materialId || "",
        material_title: citation.title,
        locator: page,
        source_kind: "reading",
        language: lang,
      });
      setStagedCardDone(true);
    } catch {
      setStageCardError(
        t("citation_peek_stage_failed", {
          defaultValue: "暂存卡片失败，请稍后重试。",
        }),
      );
    } finally {
      setStagingCard(false);
    }
  };

  const drawer = (
    <div
      role="dialog"
      data-testid="citation-peek-drawer"
      aria-hidden={!visible}
      aria-label={
        citation
          ? t("Source preview: {{title}}", { title: citation.title })
          : t("Source preview")
      }
      className={`fixed right-0 top-0 z-drawer flex h-dvh w-full flex-col border-l border-[var(--border)] bg-[var(--card)] md:w-[min(560px,92vw)] ${
        visible ? "translate-x-0 shadow-2xl" : "translate-x-full"
      }`}
      style={{
        willChange: "transform",
        transition: "transform var(--viewer-dur) var(--viewer-ease)",
        pointerEvents: visible ? "auto" : "none",
      }}
    >
      {citation && (
        <>
          <div className="flex items-center gap-2 border-b border-[var(--border)] bg-[var(--card)] px-4 py-3">
            <BookOpen
              size={16}
              aria-hidden="true"
              className="shrink-0 text-[var(--primary)]"
            />
            <div className="min-w-0 flex-1">
              <div className="truncate text-[13px] font-medium text-[var(--foreground)]">
                {citation.title}
              </div>
              <div className="flex items-center gap-1.5 text-xs tabular-nums text-[var(--muted-foreground)]">
                <span data-testid="citation-peek-page-label">
                  {section ? (citation.sectionLocator
                    ? t("citation.sectionLabel", { locator: citation.sectionLocator })
                    : t("citation.sectionEvidence")) : pageCount
                    ? t("Page {{page}} / {{total}}", { page, total: pageCount })
                    : t("Page {{page}}", { page })}
                </span>
                {page === citation.readerPage && citation.printedPage ? (
                  <span>
                    {t("(printed p.{{p}})", { p: citation.printedPage })}
                  </span>
                ) : null}
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-1">
              {!section && <>
              <Tooltip label={t("Previous page")} side="bottom">
                <button
                  type="button"
                  data-testid="citation-peek-prev"
                  disabled={!canPrev || imageState.loading}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  aria-label={t("Previous page")}
                  className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-[var(--border)] text-[var(--foreground)] transition hover:bg-[var(--muted)] disabled:opacity-35"
                >
                  <ChevronLeft size={14} />
                </button>
              </Tooltip>
              <Tooltip label={t("Next page")} side="bottom">
                <button
                  type="button"
                  data-testid="citation-peek-next"
                  disabled={!canNext || imageState.loading}
                  onClick={() =>
                    setPage((p) =>
                      pageCount ? Math.min(pageCount, p + 1) : p + 1,
                    )
                  }
                  aria-label={t("Next page")}
                  className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-[var(--border)] text-[var(--foreground)] transition hover:bg-[var(--muted)] disabled:opacity-35"
                >
                  <ChevronRight size={14} />
                </button>
              </Tooltip>
              <button
                type="button"
                data-testid="citation-peek-stage-card"
                disabled={stagingCard}
                onClick={() => void handleStageToFsrsCard()}
                className="ml-1 inline-flex h-7 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 text-xs font-medium text-[var(--foreground)] transition hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
              >
                {stagingCard ? (
                  <Loader2 size={12} className="animate-spin" aria-hidden="true" />
                ) : stagedCardDone ? (
                  <Check size={12} className="text-success" aria-hidden="true" />
                ) : (
                  <BookmarkPlus size={12} aria-hidden="true" />
                )}
                <span data-testid={stagedCardDone ? "citation-peek-staged-badge" : undefined}>
                  {stagedCardDone
                    ? t("citation_peek_staged", { defaultValue: "已入卡片收件箱" })
                    : t("citation_peek_stage_card", { defaultValue: "暂存为复习卡片" })}
                </span>
              </button>
              <button
                type="button"
                data-testid="citation-peek-open-reader"
                disabled={openingReader}
                onClick={() => void handleOpenFullReader()}
                className="ml-1 inline-flex h-7 items-center gap-1 rounded-md bg-[var(--primary)] px-2.5 text-xs font-medium text-[var(--primary-foreground)] transition hover:opacity-90 disabled:opacity-50"
              >
                {openingReader ? (
                  <Loader2 size={12} className="animate-spin" aria-hidden="true" />
                ) : (
                  <ExternalLink size={12} aria-hidden="true" />
                )}
                <span>{t("Open full reader")}</span>
              </button>
              </>}
              <button
                ref={closeBtnRef}
                type="button"
                data-testid="citation-peek-close"
                onClick={onClose}
                aria-label={t("Close")}
                className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <X size={15} />
              </button>
            </div>
          </div>

          {stageCardError && (
            <div className="border-b border-border bg-card px-4 py-1.5 text-xs text-[var(--danger-text)]">
              {stageCardError}
            </div>
          )}

          {quoteText && page === citation.readerPage && (
            <div className="border-b border-[var(--border)] bg-secondary/40 px-4 py-2 text-xs leading-relaxed text-[var(--muted-foreground)]">
              <span className="line-clamp-3">
                “<InlineMathText text={quoteText} inlineDisplayMath />”
              </span>
            </div>
          )}

          <div className="min-h-0 flex-1 overflow-auto bg-[var(--secondary)] p-4">
            {section ? (
              <article data-testid="citation-section-evidence" className="dt-learning-prose mx-auto max-w-prose break-words">
                <h3 className="mb-2 text-sm font-medium">{t("citation.sectionEvidence")}</h3>
                {quoteText
                  ? <div className="whitespace-pre-wrap"><InlineMathText text={quoteText} /></div>
                  : <p>{t("citation.noSectionText")}</p>}
              </article>
            ) : !pageUrl ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 text-center text-xs text-[var(--muted-foreground)]">
                <p>
                  {t(
                    "Inline page preview is available for PDF sources. Open the full reader to inspect this passage.",
                  )}
                </p>
              </div>
            ) : imageState.loading ? (
              <div className="flex h-full items-center justify-center gap-2 text-xs text-[var(--muted-foreground)]">
                <Loader2 size={15} className="animate-spin" />
                <span>{t("Rendering source page…")}</span>
              </div>
            ) : unitTextFallback ? (
              <div
                data-testid="citation-peek-text-fallback"
                className="mx-auto max-w-prose rounded-xl border border-[var(--border)] bg-[var(--card)] p-4 text-xs leading-relaxed text-[var(--foreground)] shadow-sm"
              >
                <div className="mb-2 text-xs font-semibold text-[var(--muted-foreground)]">
                  {t("citation_peek_text_fallback", {
                    page,
                    defaultValue: `第 ${page} 页原文摘录`,
                  })}
                </div>
                <MarkdownRenderer
                  content={unitTextFallback.slice(0, 4000)}
                  variant="compact"
                  allowHtml={false}
                />
              </div>
            ) : imageState.error ? (
              <div className="flex h-full flex-col items-center justify-center gap-3 px-4 text-center text-xs text-[var(--muted-foreground)]">
                <p>{imageState.error}</p>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void handleOpenFullReader()}
                    className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 font-medium text-[var(--foreground)] hover:border-[var(--primary)]"
                  >
                    {t("Open full reader")}
                  </button>
                  <button
                    type="button"
                    onClick={onClose}
                    className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  >
                    {t("Close")}
                  </button>
                </div>
              </div>
            ) : imageState.objectUrl ? (
              <div className="relative mx-auto w-fit overflow-hidden rounded-lg border border-[var(--border)] bg-white shadow-sm">
                <SourceImage
                  src={imageState.objectUrl}
                  alt={t("Page {{page}} of {{title}}", {
                    page,
                    title: citation.title,
                  })}
                  className="block h-auto w-auto max-w-full"
                />
                {overlayBox && (
                  <div
                    data-testid="citation-peek-bbox"
                    aria-hidden="true"
                    className="pointer-events-none absolute rounded-sm border-2 border-warning bg-warning/20"
                    style={{
                      left: `${overlayBox.left}%`,
                      top: `${overlayBox.top}%`,
                      width: `${overlayBox.width}%`,
                      height: `${overlayBox.height}%`,
                    }}
                  />
                )}
              </div>
            ) : null}
          </div>
        </>
      )}
    </div>
  );

  if (typeof document !== "undefined") {
    return createPortal(drawer, document.body);
  }
  return drawer;
}
