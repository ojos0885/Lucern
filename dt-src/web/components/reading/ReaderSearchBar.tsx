"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp, Loader2, Search, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  searchMaterialText,
  type MaterialSearchHit,
  type MaterialSearchResponse,
} from "@/lib/reading-api";

export interface ReaderSearchBarProps {
  materialId: string;
  open: boolean;
  focusNonce?: number;
  activePaneLabel?: string | null;
  onClose: () => void;
  onJumpToHit: (hit: MaterialSearchHit) => void;
}

/**
 * R83 B2: Full-document in-reader Ctrl+F search strip backed by
 * `GET /api/reading/materials/{id}/search`. Searches every page of a windowed
 * PDF (including OCR-repaired pages) and honestly reports un-OCR'd scan pages.
 */
export function ReaderSearchBar({
  materialId,
  open,
  focusNonce = 0,
  activePaneLabel,
  onClose,
  onJumpToHit,
}: ReaderSearchBarProps) {
  const { t } = useTranslation();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const onJumpToHitRef = useRef(onJumpToHit);
  useEffect(() => {
    onJumpToHitRef.current = onJumpToHit;
  }, [onJumpToHit]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [scopedResult, setScopedResult] = useState<{
    materialId: string;
    data: MaterialSearchResponse;
  } | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const trimmedQuery = query.trim();
  const result =
    trimmedQuery && scopedResult?.materialId === materialId
      ? scopedResult.data
      : null;

  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => {
      inputRef.current?.focus();
      inputRef.current?.select();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [open, focusNonce]);

  useEffect(() => {
    if (!open || !trimmedQuery) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      setLoading(true);
      setError("");
      void searchMaterialText(materialId, trimmedQuery, 200)
        .then((res) => {
          if (cancelled) return;
          setScopedResult({ materialId, data: res });
          setActiveIndex(0);
          if (res.hits.length > 0) {
            onJumpToHitRef.current(res.hits[0]);
          }
        })
        .catch((err) => {
          if (cancelled) return;
          setError(err instanceof Error ? err.message : t("Search failed."));
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    }, 220);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [materialId, open, trimmedQuery, t]);

  if (!open) return null;

  const hits = result?.hits ?? [];
  const stepHit = (delta: 1 | -1) => {
    if (!hits.length) return;
    const next = (activeIndex + delta + hits.length) % hits.length;
    setActiveIndex(next);
    onJumpToHitRef.current(hits[next]);
  };
  const activeHit = hits[activeIndex] ?? null;

  return (
    <div
      data-testid="pdf-search-bar"
      role="search"
      aria-label={t("Search inside document")}
      className="flex flex-col gap-1 border-b border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs"
    >
      <div className="flex items-center gap-1.5">
        <Search size={13} className="shrink-0 text-[var(--muted-foreground)]" aria-hidden="true" />
        {activePaneLabel ? (
          <span
            data-testid="pdf-search-active-pane"
            className="shrink-0 rounded bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] px-1.5 py-0.5 text-xs font-semibold text-[var(--primary)]"
          >
            {activePaneLabel}
          </span>
        ) : null}
        <input
          aria-label={t("Search across all pages…")}
          ref={inputRef}
          type="text"
          data-testid="pdf-search-input"
          value={query}
          onChange={(e) => {
            const next = e.target.value;
            setQuery(next);
            if (!next.trim()) {
              setScopedResult(null);
              setActiveIndex(0);
              setError("");
              setLoading(false);
            }
          }}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing || e.keyCode === 229) return;
            if (e.key === "Escape") {
              e.preventDefault();
              e.stopPropagation();
              onClose();
            } else if (e.key === "Enter") {
              e.preventDefault();
              stepHit(e.shiftKey ? -1 : 1);
            }
          }}
          placeholder={t("Search across all pages…")}
          className="h-7 min-w-0 flex-1 bg-transparent text-[12px] text-[var(--foreground)] outline-none placeholder:text-[var(--muted-foreground)]"
        />
        {loading ? (
          <Loader2 size={13} className="shrink-0 animate-spin text-[var(--muted-foreground)]" />
        ) : query.trim() && result ? (
          <span
            data-testid="pdf-search-count"
            className="shrink-0 tabular-nums text-[11px] text-[var(--muted-foreground)]"
          >
            {hits.length > 0
              ? `${activeIndex + 1} / ${result.total_hits}${result.truncated ? "+" : ""}`
              : "0 / 0"}
          </span>
        ) : null}
        <button
          type="button"
          data-testid="pdf-search-prev"
          disabled={hits.length === 0}
          onClick={() => stepHit(-1)}
          aria-label={t("Previous match")}
          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-35"
        >
          <ChevronUp size={13} />
        </button>
        <button
          type="button"
          data-testid="pdf-search-next"
          disabled={hits.length === 0}
          onClick={() => stepHit(1)}
          aria-label={t("Next match")}
          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-35"
        >
          <ChevronDown size={13} />
        </button>
        <button
          type="button"
          data-testid="pdf-search-close"
          onClick={onClose}
          aria-label={t("Close search")}
          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
        >
          <X size={13} />
        </button>
      </div>
      {activeHit && (
        <div className="flex items-center gap-2 truncate text-[11px] text-[var(--muted-foreground)]">
          <span className="shrink-0 rounded bg-[var(--muted)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--foreground)]">
            {t("Page {{page}}", { page: activeHit.locator })}
          </span>
          <span className="min-w-0 truncate">{activeHit.snippet}</span>
        </div>
      )}
      {error && (
        <p className="text-[11px] text-destructive">{error}</p>
      )}
      {!loading &&
        result &&
        result.empty_text_pages_count > 0 &&
        hits.length === 0 &&
        query.trim().length > 0 && (
          <p
            data-testid="pdf-search-scan-notice"
            className="text-[11px] text-warning-foreground"
          >
            {t(
              "{{count}} pages in this document have no text layer yet. Run page OCR to search scanned pages.",
              { count: result.empty_text_pages_count },
            )}
          </p>
        )}
    </div>
  );
}
