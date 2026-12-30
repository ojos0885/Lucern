"use client";

/**
 * Original page vs parsed text, split by a draggable seam — presentation only.
 *
 * This is the reusable half of the reader's spot-check panel
 * (``ParseComparePanel``): it knows nothing about where the page image or the
 * text came from, so two very different callers can share one comparison
 * surface:
 *
 *   • the reader — an already-open material, pages from the reading API;
 *   • the import-quality review (task T10) — a knowledge base's *parse*, pages
 *     rendered from the KB's own raw PDF.
 *
 * Keeping one surface matters: a second copy would drift, and the seam is the
 * one place where "the answer quoted a formula I cannot find on the page" has
 * to become obvious in a single glance.
 *
 * The drag/keyboard contract is the Interaction Atlas #13 one: pointer drags
 * the seam, real ``role="slider"`` semantics for the keyboard (← → ±2, Shift
 * ±10, Home/End), and reduced-motion users get three buttons instead of a drag
 * surface. Every state is announced in ``aria-valuetext``.
 */

import { useCallback, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { AlertTriangle, ArrowLeft, ArrowRight, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { useReducedMotion } from "./useReducedMotion";

const KEYBOARD_STEP = 2;
const KEYBOARD_LARGE_STEP = 10;

export interface ParseCompareSliderProps {
  /** 1-based page currently compared; the caller owns page navigation. */
  locator: number;
  /** Total pages of the document (the stepper's upper bound). */
  pageCount: number;
  /** Extractor label, e.g. ``mineru``; shown next to the page counter. */
  extractor?: string;
  /** Parsed text for ``locator``. ``null`` renders the loading state. */
  text: string | null;
  textError?: string;
  /** Original page image URL (object URL from an authenticated fetch). */
  imageUrl: string | null;
  imageError?: string;
  onNavigate: (page: number) => void;
  onClose: () => void;
  /** Extra header content (the review panel puts rule-flag chips here). */
  headerStart?: ReactNode;
  /** Extra content above the footer hint (the review panel puts the verdict form here). */
  footer?: ReactNode;
  /** Positioning shell. The reader overlays its pane; the review overlays the page. */
  className?: string;
}

export function ParseCompareSlider({
  locator,
  pageCount,
  extractor,
  text,
  textError = "",
  imageUrl,
  imageError = "",
  onNavigate,
  onClose,
  headerStart,
  footer,
  className = "absolute inset-0 z-drawer",
}: ParseCompareSliderProps) {
  const { t } = useTranslation();
  const reducedMotion = useReducedMotion();
  const [ratio, setRatio] = useState(50);
  const [pageDraft, setPageDraft] = useState(String(locator));
  const surfaceRef = useRef<HTMLDivElement | null>(null);
  const draggingRef = useRef(false);
  const [lastLocator, setLastLocator] = useState(locator);
  if (lastLocator !== locator) {
    // Derived state done during render (no effect round-trip): a new page must
    // not leave the previous page's number in the stepper.
    setLastLocator(locator);
    setPageDraft(String(locator));
  }

  const jumpToDraft = () => {
    const parsed = Number.parseInt(pageDraft, 10);
    if (!Number.isFinite(parsed)) {
      setPageDraft(String(locator));
      return;
    }
    const clamped = Math.min(pageCount, Math.max(1, parsed));
    if (clamped !== locator) onNavigate(clamped);
    setPageDraft(String(clamped));
  };

  const moveTo = useCallback((clientX: number) => {
    const box = surfaceRef.current;
    if (!box) return;
    const rect = box.getBoundingClientRect();
    if (!rect.width) return;
    const next = ((clientX - rect.left) / rect.width) * 100;
    setRatio(Math.min(100, Math.max(0, next)));
  }, []);

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (reducedMotion) return;
    draggingRef.current = true;
    event.currentTarget.setPointerCapture?.(event.pointerId);
    moveTo(event.clientX);
  };
  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!draggingRef.current || reducedMotion) return;
    moveTo(event.clientX);
  };
  const endDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    draggingRef.current = false;
    event.currentTarget.releasePointerCapture?.(event.pointerId);
  };

  const onKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    const step = event.shiftKey ? KEYBOARD_LARGE_STEP : KEYBOARD_STEP;
    if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
      event.preventDefault();
      setRatio((current) => Math.max(0, current - step));
    } else if (event.key === "ArrowRight" || event.key === "ArrowUp") {
      event.preventDefault();
      setRatio((current) => Math.min(100, current + step));
    } else if (event.key === "Home") {
      event.preventDefault();
      setRatio(0);
    } else if (event.key === "End") {
      event.preventDefault();
      setRatio(100);
    } else if (event.key === "Escape") {
      event.preventDefault();
      onClose();
    }
  };

  const captions = useMemo(
    () => ({
      page: t("Original page"),
      parsed: t("Parsed text"),
    }),
    [t],
  );

  return (
    <section
      role="region"
      aria-label={t("Original page vs parsed text")}
      data-parse-compare="true"
      className={`${className} flex flex-col bg-[var(--dt-color-surface)]`}
    >
      <header className="flex h-11 shrink-0 items-center gap-2 border-b border-[var(--dt-color-line)] px-3">
        <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-[var(--dt-color-ink)]">
          {t("Original page vs parsed text")}
        </span>
        {headerStart}
        <label className="flex shrink-0 items-center gap-1 text-[11px] text-[var(--dt-color-ink-3)]">
          <span className="sr-only">{t("Page")}</span>
          <input
            type="number"
            min={1}
            max={pageCount}
            value={pageDraft}
            aria-label={t("Jump to a page")}
            onChange={(event) => setPageDraft(event.currentTarget.value)}
            onBlur={jumpToDraft}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                jumpToDraft();
              }
            }}
            className="h-6 w-12 rounded border border-[var(--dt-color-line)] bg-transparent px-1 text-center text-[11px] text-[var(--dt-color-ink)]"
          />
          <span>/ {pageCount}</span>
          {extractor ? <span className="hidden sm:inline">· {extractor}</span> : null}
        </label>
        <button
          type="button"
          aria-label={t("Previous page")}
          disabled={locator <= 1}
          onClick={() => onNavigate(locator - 1)}
          className="inline-grid h-7 w-7 place-items-center rounded-md text-[var(--dt-color-ink-2)] hover:bg-dt-line/40 disabled:opacity-40"
        >
          <ArrowLeft size={14} aria-hidden="true" />
        </button>
        <button
          type="button"
          aria-label={t("Next page")}
          disabled={locator >= pageCount}
          onClick={() => onNavigate(locator + 1)}
          className="inline-grid h-7 w-7 place-items-center rounded-md text-[var(--dt-color-ink-2)] hover:bg-dt-line/40 disabled:opacity-40"
        >
          <ArrowRight size={14} aria-hidden="true" />
        </button>
        <button
          type="button"
          aria-label={t("Close")}
          onClick={onClose}
          className="inline-grid h-7 w-7 place-items-center rounded-md text-[var(--dt-color-ink-2)] hover:bg-dt-line/40"
        >
          <X size={14} aria-hidden="true" />
        </button>
      </header>

      <div
        data-parse-distortion="true"
        className="flex shrink-0 items-center gap-1.5 border-b border-[var(--dt-color-line)] px-3 py-1 text-[11px] text-[var(--dt-color-ink-3)]"
      >
        <AlertTriangle size={12} aria-hidden="true" className="shrink-0" />
        <span>{t("Formula areas may be garbled — trust the original page image.")}</span>
        <button
          type="button"
          onClick={() => setRatio(50)}
          className="ml-auto shrink-0 rounded text-[var(--dt-color-primary)] underline-offset-2 hover:underline"
        >
          {t("Compare")}
        </button>
      </div>

      {reducedMotion ? (
        // Reduced motion: no drag surface, three segments. The same three
        // positions are reachable, and nothing moves under the pointer.
        <div
          role="group"
          aria-label={t("Compare mode")}
          className="flex shrink-0 items-center gap-1 border-b border-[var(--dt-color-line)] px-3 py-1.5"
        >
          {[
            { value: 100, label: captions.page },
            { value: 50, label: t("Side by side") },
            { value: 0, label: captions.parsed },
          ].map((option) => (
            <button
              key={option.value}
              type="button"
              aria-pressed={ratio === option.value}
              onClick={() => setRatio(option.value)}
              className={`rounded-md px-2 py-1 text-[12px] ${
                ratio === option.value
                  ? "bg-[color-mix(in_srgb,var(--dt-color-primary)_18%,transparent)] text-[var(--dt-color-ink)]"
                  : "text-[var(--dt-color-ink-3)] hover:bg-dt-line/40"
              }`}
            >
              {option.label}
            </button>
          ))}
        </div>
      ) : null}

      <div
        ref={surfaceRef}
        data-parse-compare-surface="true"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        className={`relative min-h-0 flex-1 select-none overflow-hidden ${
          reducedMotion ? "" : "cursor-col-resize touch-none"
        }`}
      >
        {/* Original page, clipped at the seam. */}
        <div
          data-parse-compare-original="true"
          className="absolute inset-0 flex items-start justify-center bg-[var(--dt-color-background)] px-3 pb-3 pt-9"
          style={{ clipPath: `inset(0 ${100 - ratio}% 0 0)` }}
        >
          {imageUrl ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={imageUrl}
              alt={t("Original page {{page}}", { page: locator })}
              draggable={false}
              className="max-h-full max-w-full object-contain shadow-sm"
            />
          ) : (
            <p role="status" className="max-w-[240px] px-4 text-center text-[12px] leading-relaxed text-[var(--dt-color-ink-3)]">
              {imageError || t("Loading the original page…")}
            </p>
          )}
          <span className="pointer-events-none absolute left-3 top-2 rounded bg-dt-surface/90 px-1.5 py-0.5 text-[11px] font-medium text-[var(--dt-color-ink-2)]">
            {captions.page}
          </span>
        </div>

        {/* Parsed text, reflowed from the seam. */}
        <div
          data-parse-compare-parsed="true"
          className="absolute inset-y-0 right-0 overflow-auto bg-[var(--dt-color-surface)] p-4 pt-9"
          // The text reflows into the strip instead of being cut mid-sentence:
          // clipping kept the page-aligned layout but hid the first characters
          // of every line, which is exactly the part that shows a parse problem.
          style={{ left: `${ratio}%` }}
        >
          <span className="pointer-events-none absolute right-3 top-2 rounded bg-dt-surface/90 px-1.5 py-0.5 text-[11px] font-medium text-[var(--dt-color-ink-2)]">
            {captions.parsed}
          </span>
          {textError ? (
            <p role="alert" className="text-[12px] text-[var(--dt-color-danger)]">
              {t("The parsed text for this page could not be read.")}
            </p>
          ) : text === null ? (
            <p role="status" className="text-[12px] text-[var(--dt-color-ink-3)]">
              {t("Loading the parsed text…")}
            </p>
          ) : text.trim() ? (
            <div className="whitespace-pre-wrap break-words text-[13px] leading-relaxed text-[var(--dt-color-ink)]">
              {text}
            </div>
          ) : (
            <p className="text-[12px] text-[var(--dt-color-ink-3)]">
              {t("No text was extracted from this page.")}
            </p>
          )}
        </div>

        {/* The seam. A real slider for the keyboard; pointer drags the surface
            so the grab area is the whole page, not a 2px line. */}
        <div
          role="slider"
          tabIndex={0}
          aria-label={t("Original page and parsed text split")}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(ratio)}
          aria-valuetext={`${Math.round(ratio)}%`}
          aria-orientation="horizontal"
          onKeyDown={onKeyDown}
          className="group absolute inset-y-0 z-10 w-6 -translate-x-1/2 outline-none"
          style={{ left: `${ratio}%` }}
        >
          <span className="pointer-events-none absolute inset-y-0 left-1/2 w-[2px] -translate-x-1/2 bg-[var(--dt-color-primary)]" />
          <span className="pointer-events-none absolute left-1/2 top-1/2 grid h-7 w-7 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] shadow-sm group-focus-visible:outline-2 group-focus-visible:outline-offset-2 group-focus-visible:outline-[var(--dt-color-primary)]">
            <span className="h-3 w-[2px] rounded bg-[var(--dt-color-primary)]" />
          </span>
        </div>
      </div>

      {footer}

      <p className="shrink-0 border-t border-[var(--dt-color-line)] px-3 py-1.5 text-[11px] leading-relaxed text-[var(--dt-color-ink-3)]">
        {reducedMotion
          ? t("Reduced motion: choose a view instead of dragging.")
          : t("Drag the middle line, or focus it and press ← →, to compare.")}
        {" "}
        {Math.round(ratio)}%
      </p>
    </section>
  );
}

export default ParseCompareSlider;
