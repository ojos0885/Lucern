"use client";

import { SourceImage } from "@/shared/ui/SourceImage";
import { memo, useCallback, useEffect, useMemo, useState } from "react";
import { BookImage, Maximize2, ShieldCheck, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import {
  SAFE_RASTER_IMAGE_MIME_TYPES,
  useBinarySource,
} from "@/components/chat/preview/previewers/useBinarySource";
import { apiUrl } from "@/lib/api";
import type { CitationEvent } from "@/lib/citation-sources";
import {
  extractVerifiedRagFigures,
  hasCandidateRagFigures,
  isVerifiedLocalFigureUrl,
  type VerifiedRagFigure,
} from "@/lib/rag-source-figures";

export {
  extractVerifiedRagFigures,
  hasCandidateRagFigures,
  isVerifiedLocalFigureUrl,
  type VerifiedRagFigure,
};

const RASTER_FIGURE_BINARY_OPTIONS = {
  allowedMimeTypes: SAFE_RASTER_IMAGE_MIME_TYPES,
} as const;

const RagFigureCard = memo(function RagFigureCard({
  figure,
  onOpen,
  onFailed,
}: {
  figure: VerifiedRagFigure;
  onOpen: (figure: VerifiedRagFigure, objectUrl: string) => void;
  onFailed: (key: string) => void;
}) {
  const { t } = useTranslation();
  const binary = useBinarySource(
    apiUrl(figure.url),
    RASTER_FIGURE_BINARY_OPTIONS,
  );
  const objectUrl = binary.kind === "ready" ? binary.objectUrl : null;
  const label =
    figure.caption ||
    figure.title ||
    t("ragFigures.defaultCaption");

  useEffect(() => {
    if (binary.kind === "error") {
      onFailed(figure.key);
    }
  }, [binary.kind, figure.key, onFailed]);

  if (binary.kind === "error") {
    return null;
  }

  return (
    <button
      type="button"
      data-rag-figure-card="true"
      disabled={!objectUrl}
      onClick={() => {
        if (objectUrl) onOpen(figure, objectUrl);
      }}
      aria-label={
        figure.page
          ? t("ragFigures.openFigureWithPage", { label, page: figure.page })
          : t("ragFigures.openFigure", { label })
      }
      className="group relative flex w-[184px] shrink-0 flex-col overflow-hidden rounded-xl border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] text-left transition-colors hover:border-[var(--dt-color-primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)]"
    >
      <div className="relative flex h-[112px] w-full items-center justify-center overflow-hidden bg-[var(--dt-color-surface-2,var(--muted))]">
        {objectUrl ? (
          <>
            <SourceImage
              width={184}
              height={112}
              src={objectUrl}
              alt={label}
              loading="lazy"
              decoding="async"
              onErrorCapture={() => onFailed(figure.key)}
              className="h-full w-full object-contain transition-transform duration-200 group-hover:scale-[1.03]"
            />
            <span className="pointer-events-none absolute right-1.5 top-1.5 inline-flex h-6 w-6 items-center justify-center rounded-md bg-black/55 text-white opacity-0 transition-opacity group-hover:opacity-100">
              <Maximize2 className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
          </>
        ) : (
          <div className="flex items-center gap-1.5 text-xs text-[var(--dt-color-ink-3)]">
            <BookImage className="h-3.5 w-3.5 animate-pulse motion-reduce:animate-none" aria-hidden="true" />
            <span>{t("ragFigures.loading")}</span>
          </div>
        )}
      </div>
      <div className="flex flex-col gap-0.5 px-2.5 py-2">
        <span className="line-clamp-2 text-xs font-medium leading-snug text-[var(--dt-color-ink)]">
          {label}
        </span>
        <div className="flex items-center justify-between gap-1.5 text-xs text-[var(--dt-color-ink-3)]">
          <span className="truncate">{figure.title || figure.kbName}</span>
          {figure.page ? (
            <span className="shrink-0 font-mono">
              {t("ragFigures.pageShort", { page: figure.page })}
            </span>
          ) : null}
        </div>
      </div>
    </button>
  );
});

const RagSourceFigures = memo(function RagSourceFigures({
  events,
}: {
  events: CitationEvent[];
}) {
  const { t } = useTranslation();
  const figures = useMemo(() => extractVerifiedRagFigures(events), [events]);
  const [failedKeys, setFailedKeys] = useState<ReadonlySet<string>>(
    () => new Set(),
  );
  const [activeLightbox, setActiveLightbox] = useState<{
    figure: VerifiedRagFigure;
    objectUrl: string;
  } | null>(null);

  const handleOpen = useCallback(
    (selected: VerifiedRagFigure, objectUrl: string) => {
      setActiveLightbox({ figure: selected, objectUrl });
    },
    [],
  );

  const handleFailed = useCallback((key: string) => {
    setFailedKeys((prev) => {
      if (prev.has(key)) return prev;
      const next = new Set(prev);
      next.add(key);
      return next;
    });
  }, []);

  const visibleFigures = useMemo(
    () => figures.filter((fig) => !failedKeys.has(fig.key)),
    [failedKeys, figures],
  );

  useEffect(() => {
    if (!activeLightbox) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setActiveLightbox(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeLightbox]);

  if (visibleFigures.length === 0) return null;

  return (
    <div
      data-rag-source-figures="true"
      className="mt-3 rounded-xl border border-[var(--dt-color-line)] bg-[color-mix(in_srgb,var(--dt-color-surface)_80%,transparent)] p-3"
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-medium text-[var(--dt-color-ink-2)]">
          <ShieldCheck
            className="h-3.5 w-3.5 text-[var(--dt-color-primary)]"
            aria-hidden="true"
          />
          <span>{t("ragFigures.heading", { count: visibleFigures.length })}</span>
        </div>
        <span className="text-xs text-[var(--dt-color-ink-3)]">
          {t("ragFigures.verifiedLocalBadge")}
        </span>
      </div>

      <div className="flex gap-2.5 overflow-x-auto pb-1">
        {visibleFigures.map((figure) => (
          <RagFigureCard
            key={figure.key}
            figure={figure}
            onOpen={handleOpen}
            onFailed={handleFailed}
          />
        ))}
      </div>

      {activeLightbox ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={
            activeLightbox.figure.caption ||
            activeLightbox.figure.title ||
            t("ragFigures.defaultCaption")
          }
          data-rag-figure-lightbox="true"
          onClick={() => setActiveLightbox(null)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs"
        >
          <div
            onClick={(event) => event.stopPropagation()}
            className="relative flex max-h-[90vh] max-w-[min(92vw,960px)] flex-col overflow-hidden rounded-2xl border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] shadow-2xl"
          >
            <div className="flex items-center justify-between gap-3 border-b border-[var(--dt-color-line)] px-4 py-2.5">
              <div className="min-w-0">
                <p className="truncate text-[13px] font-medium text-[var(--dt-color-ink)]">
                  {activeLightbox.figure.caption ||
                    activeLightbox.figure.title ||
                    t("ragFigures.defaultCaption")}
                </p>
                <p className="truncate text-xs text-[var(--dt-color-ink-3)]">
                  {[
                    activeLightbox.figure.title || activeLightbox.figure.kbName,
                    activeLightbox.figure.page
                      ? t("ragFigures.pageShort", {
                          page: activeLightbox.figure.page,
                        })
                      : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setActiveLightbox(null)}
                aria-label={t("ragFigures.close")}
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[var(--dt-color-ink-2)] hover:bg-[var(--muted)] hover:text-[var(--dt-color-ink)]"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
            <div className="flex min-h-0 flex-1 items-center justify-center overflow-auto bg-black/15 p-4">
              <SourceImage
                src={activeLightbox.objectUrl}
                alt={
                  activeLightbox.figure.caption ||
                  activeLightbox.figure.title ||
                  t("ragFigures.defaultCaption")
                }
                className="h-auto w-auto max-h-[75vh] max-w-full rounded-lg object-contain"
              />
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
});

export default RagSourceFigures;
