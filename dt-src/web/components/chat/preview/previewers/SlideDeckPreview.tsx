"use client";

import {
  useCallback,
  useMemo,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  ExternalLink,
  Loader2,
  MapPin,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SlideRichMathText } from "@/components/shared/SlideRichMathText";
import { useTextSource } from "./useTextSource";

export type SlideLayoutType =
  | "title"
  | "bullets"
  | "split_media"
  | "figure_focus"
  | "figure_dominant"
  | "process_wide"
  | "claim_led"
  | "comparison"
  | "kpi_strip"
  | "equation_focus"
  | "two_column"
  | "discussion";

export interface SlideProvenanceAnchor {
  kind: "pdf_source" | "cowriter_block";
  material_id?: string;
  doc_id?: string;
  block_id?: string;
  source_digest?: string;
  physical_page: number;
  page_label?: string;
  anchor_kind?: "figure" | "table" | "equation" | "section";
  label?: string;
  quote?: string;
  bbox_1000?: [number, number, number, number] | null;
}

export interface SlideMediaItem {
  kind: "pdf_crop" | "asset_ref" | "omml_equation" | "native_table";
  asset_id?: string;
  pinned_revision?: number;
  material_id?: string;
  physical_page?: number;
  crop_norm_01?: [number, number, number, number] | null;
  latex?: string;
  caption?: string;
  rows?: string[][];
  anchor?: SlideProvenanceAnchor | null;
}

export interface SlideItem {
  index: number;
  layout: SlideLayoutType;
  title: string;
  subtitle?: string;
  bullets: string[];
  media?: SlideMediaItem[];
  speaker_notes?: string;
  anchors?: SlideProvenanceAnchor[];
  rhythm_tag?: string;
  kpis?: Array<Record<string, string>>;
  render_overrides?: Record<string, unknown> | null;
}

export interface SlideSpec {
  scenario: "paper_journal_club" | "cowriter_talk_deck";
  deck_title: string;
  subtitle?: string;
  authors?: string;
  venue_year?: string;
  citekey?: string;
  duration_minutes?: 5 | 10 | 20;
  formula_mode?: "native_omml" | "wps_safe" | "png_600dpi";
  slides: SlideItem[];
  narrative_arc?: string | null;
  page_rhythm?: string[];
}

export type SlideAnchorJumpPayload =
  | {
      kind: "pdf_source";
      materialId: string;
      workspaceId?: string;
      sourceDigest?: string;
      physicalPage: number;
      pageLabel?: string;
      anchorLabel: string;
      quote?: string;
      bbox?: [number, number, number, number];
      bboxSpace?: "normalised";
      returnContext?: { deckAssetId: string; slideIndex: number };
    }
  | {
      kind: "cowriter_block";
      docId: string;
      blockId: string;
      anchorLabel: string;
      returnContext?: { deckAssetId: string; slideIndex: number };
    };

export interface SlideDeckPreviewProps {
  filename: string;
  url?: string | null;
  initialSpec?: SlideSpec | null;
  extractedText?: string;
  extractedTextUrl?: string | null;
  onJumpToAnchor?: (payload: SlideAnchorJumpPayload) => void;
  fallback?: ReactNode;
}

function parseSlidesFromText(raw: string, filename: string): SlideSpec | null {
  const trimmed = (raw || "").trim();
  if (!trimmed) return null;

  if (trimmed.startsWith("{")) {
    try {
      const parsed = JSON.parse(trimmed) as Partial<SlideSpec>;
      if (Array.isArray(parsed.slides) && parsed.slides.length > 0) {
        return {
          scenario: parsed.scenario ?? "paper_journal_club",
          deck_title: parsed.deck_title || filename,
          subtitle: parsed.subtitle ?? "",
          slides: parsed.slides,
        };
      }
    } catch {
      // fall through to markdown / slide parser
    }
  }

  const sections = trimmed
    .split(/\n---+\n/g)
    .map((s) => s.trim())
    .filter((s) => s && !/^marp:\s*true/i.test(s));

  if (sections.length === 0) return null;

  const slides: SlideItem[] = sections.map((block, idx) => {
    const lines = block
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    const titleLine = lines[0]?.replace(/^#+\s*/, "") || `Slide ${idx + 1}`;
    const bullets = lines
      .slice(1)
      .filter((l) => !l.startsWith("<!--"))
      .map((l) => l.replace(/^[-*]\s+/, ""))
      .slice(0, 6);
    const notesMatch = block.match(/<!--\s*([\s\S]*?)\s*-->/);
    return {
      index: idx + 1,
      layout: "bullets",
      title: titleLine,
      bullets,
      speaker_notes: notesMatch ? notesMatch[1].trim() : "",
      anchors: [],
    };
  });

  return {
    scenario: "paper_journal_club",
    deck_title: filename.replace(/\.[^.]+$/, ""),
    slides,
  };
}

function toJumpPayload(
  anchor: SlideProvenanceAnchor,
  slideIndex: number,
): SlideAnchorJumpPayload | null {
  void slideIndex;
  if (anchor.kind === "cowriter_block" && anchor.doc_id) {
    return {
      kind: "cowriter_block",
      docId: anchor.doc_id,
      blockId: anchor.block_id ?? "",
      anchorLabel: anchor.label || `Block ${anchor.block_id ?? ""}`,
    };
  }
  if (anchor.material_id && anchor.physical_page > 0) {
    return {
      kind: "pdf_source",
      materialId: anchor.material_id,
      sourceDigest: anchor.source_digest,
      physicalPage: anchor.physical_page,
      pageLabel: anchor.page_label,
      anchorLabel: anchor.label || `p.${anchor.physical_page}`,
      quote: anchor.quote,
      bbox: anchor.bbox_1000 ?? undefined,
      bboxSpace: "normalised",
    };
  }
  return null;
}

export default function SlideDeckPreview({
  filename,
  initialSpec = null,
  extractedText,
  extractedTextUrl,
  onJumpToAnchor,
  fallback = null,
}: SlideDeckPreviewProps) {
  const { t } = useTranslation();
  const [activeIdx, setActiveIdx] = useState<number>(0);
  const [notesOpen, setNotesOpen] = useState<boolean>(false);

  const shouldFetchText =
    !initialSpec && Boolean(extractedTextUrl || extractedText);
  const textState = useTextSource(
    shouldFetchText ? extractedTextUrl || null : null,
    shouldFetchText ? extractedText : undefined,
  );

  const spec = useMemo<SlideSpec | null>(() => {
    if (initialSpec) return initialSpec;
    if (extractedText) {
      return parseSlidesFromText(extractedText, filename);
    }
    if (shouldFetchText && textState.kind === "ready") {
      return parseSlidesFromText(textState.text, filename);
    }
    return null;
  }, [
    extractedText,
    filename,
    initialSpec,
    shouldFetchText,
    textState,
  ]);

  const loading =
    !initialSpec && shouldFetchText && textState.kind === "loading";

  const slides = useMemo(() => spec?.slides ?? [], [spec?.slides]);
  const safeIdx = Math.max(0, Math.min(slides.length - 1, activeIdx));
  const activeSlide = slides[safeIdx] ?? null;

  const handleKeyDown = useCallback(
    (e: ReactKeyboardEvent<HTMLDivElement>) => {
      if (e.nativeEvent.isComposing || e.keyCode === 229) return;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        setActiveIdx((i) => Math.max(0, i - 1));
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setActiveIdx((i) => Math.min(slides.length - 1, i + 1));
      }
    },
    [slides.length],
  );

  const handleAnchorClick = (anchor: SlideProvenanceAnchor) => {
    const payload = toJumpPayload(anchor, safeIdx);
    if (!payload) return;
    if (onJumpToAnchor) {
      onJumpToAnchor(payload);
      return;
    }
    if (typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent("lucern:slide-anchor-jump", { detail: payload }),
      );
    }
  };

  if (loading) {
    return (
      <div
        data-testid="slide-deck-preview-loading"
        className="flex h-full items-center justify-center gap-2 text-xs text-muted-foreground"
      >
        <Loader2 size={15} className="animate-spin" aria-hidden="true" />
        <span>
          {t("slideDeck.loadingSlideDeck", {
            defaultValue: "Loading slide deck preview…",
          })}
        </span>
      </div>
    );
  }

  if (!spec || slides.length === 0 || !activeSlide) {
    return <>{fallback}</>;
  }

  const anchors = activeSlide.anchors ?? [];

  return (
    <div
      data-testid="slide-deck-preview"
      tabIndex={0}
      onKeyDown={handleKeyDown}
      className="flex h-full flex-col gap-3 overflow-y-auto p-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
    >
      {/* 16:9 Presentation Stage */}
      <div
        data-testid="slide-deck-stage"
        className="relative flex aspect-video w-full shrink-0 flex-col justify-between overflow-hidden rounded-xl border border-border bg-card p-5 shadow-sm sm:p-7"
      >
        <div className="absolute inset-x-0 top-0 h-1 bg-primary" />

        <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
          <span className="truncate font-medium">
            <SlideRichMathText
              text={spec.deck_title || filename}
              baseBold
            />
          </span>
          <span className="shrink-0 tabular-nums">
            {t("slideDeck.slideCounter", {
              defaultValue: "Slide {{current}} of {{total}}",
              current: safeIdx + 1,
              total: slides.length,
            })}
          </span>
        </div>

        <div className="my-auto space-y-3 py-2">
          <h3 className="text-base font-semibold leading-snug text-foreground sm:text-lg">
            <SlideRichMathText text={activeSlide.title} baseBold />
          </h3>

          {activeSlide.bullets && activeSlide.bullets.length > 0 && (
            <ul className="space-y-1.5 text-[13px] leading-relaxed text-foreground">
              {activeSlide.bullets.map((bullet, bIdx) => (
                <li key={bIdx} className="flex items-start gap-2">
                  <span
                    className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-primary"
                    aria-hidden="true"
                  />
                  <span className="min-w-0 flex-1 break-words">
                    <SlideRichMathText text={bullet} autoLeadIn />
                  </span>
                </li>
              ))}
            </ul>
          )}

          {(() => {
            const visibleMedia = (activeSlide.media ?? []).filter(
              (m) =>
                Boolean(m.latex?.trim()) ||
                (m.kind === "native_table" &&
                  Array.isArray(m.rows) &&
                  m.rows.length > 0) ||
                Boolean(m.caption?.trim()),
            );
            if (visibleMedia.length === 0) return null;
            return (
              <div className="space-y-1.5 pt-1">
                {visibleMedia.map((m, mIdx) => (
                  <div
                    key={mIdx}
                    className="rounded-lg border border-border bg-secondary px-3 py-2 text-xs text-foreground"
                  >
                    {m.latex?.trim() ? (
                      <InlineMathText
                        text={
                          m.latex.trim().startsWith("$") ||
                          m.latex.trim().startsWith("\\[") ||
                          m.latex.trim().startsWith("\\(")
                            ? m.latex.trim()
                            : `$$${m.latex.trim()}$$`
                        }
                      />
                    ) : m.kind === "native_table" &&
                      Array.isArray(m.rows) &&
                      m.rows.length > 0 ? (
                      <div className="overflow-x-auto">
                        <table className="w-full border-collapse text-left text-xs tabular-nums">
                          <thead>
                            <tr className="border-b border-border">
                              {m.rows[0].map((cell, cIdx) => (
                                <th
                                  key={cIdx}
                                  className="px-2 py-1 font-semibold text-foreground"
                                >
                                  <SlideRichMathText text={String(cell)} baseBold />
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border/60">
                            {m.rows.slice(1, 8).map((row, rIdx) => (
                              <tr key={rIdx}>
                                {row.map((cell, cIdx) => (
                                  <td key={cIdx} className="px-2 py-1 text-foreground">
                                    <SlideRichMathText text={String(cell)} />
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <SlideRichMathText text={m.caption!.trim()} />
                    )}
                  </div>
                ))}
              </div>
            );
          })()}
        </div>

        {anchors.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 border-t border-border pt-2">
            {anchors.map((anchor, aIdx) => (
              <button
                key={`${anchor.label ?? anchor.physical_page}-${aIdx}`}
                type="button"
                data-testid={`slide-anchor-btn-${aIdx}`}
                onClick={() => handleAnchorClick(anchor)}
                className="inline-flex min-h-7 items-center gap-1 rounded-md border border-border bg-background px-2 py-0.5 text-xs font-medium text-primary tabular-nums transition-colors hover:border-primary hover:bg-accent [@media(pointer:coarse)]:min-h-[44px]"
              >
                <MapPin size={11} aria-hidden="true" />
                <span>
                  {anchor.label || `p.${anchor.physical_page}`}
                </span>
                <ExternalLink size={10} aria-hidden="true" />
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Collapsible Speaker Notes */}
      {(activeSlide.speaker_notes || anchors.length > 0) && (
        <div className="border-t border-border pt-2">
          <button
            type="button"
            data-testid="slide-speaker-notes-toggle"
            aria-expanded={notesOpen}
            onClick={() => setNotesOpen((v) => !v)}
            className="inline-flex min-h-8 items-center gap-1.5 text-[13px] font-medium text-muted-foreground hover:text-foreground [@media(pointer:coarse)]:min-h-[44px]"
          >
            {notesOpen ? (
              <ChevronUp size={14} aria-hidden="true" />
            ) : (
              <ChevronDown size={14} aria-hidden="true" />
            )}
            <span>
              {t("slideDeck.speakerNotesToggle", {
                defaultValue: "Speaker notes",
              })}
            </span>
          </button>

          {notesOpen && (
            <div
              data-testid="slide-speaker-notes-body"
              className="mt-1.5 rounded-lg border border-border bg-secondary p-3 text-[13px] leading-relaxed text-foreground"
            >
              {activeSlide.speaker_notes ? (
                <SlideRichMathText text={activeSlide.speaker_notes} />
              ) : (
                <span className="text-muted-foreground">
                  {t("slideDeck.noSpeakerNotes", {
                    defaultValue: "No speaker notes for this slide.",
                  })}
                </span>
              )}
            </div>
          )}
        </div>
      )}

      {/* Navigation + Horizontal Slide Tablist */}
      <div className="flex items-center justify-between gap-2 border-t border-border pt-2">
        <button
          type="button"
          data-testid="slide-prev-btn"
          disabled={safeIdx <= 0}
          onClick={() => setActiveIdx((i) => Math.max(0, i - 1))}
          className="inline-flex min-h-8 items-center gap-1 rounded-lg border border-border px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:bg-muted disabled:opacity-40 [@media(pointer:coarse)]:min-h-[44px]"
        >
          <ChevronLeft size={13} aria-hidden="true" />
          <span>{t("Previous")}</span>
        </button>

        <span className="text-xs text-muted-foreground tabular-nums">
          {t("slideDeck.slideCounter", {
            defaultValue: "Slide {{current}} of {{total}}",
            current: safeIdx + 1,
            total: slides.length,
          })}
        </span>

        <button
          type="button"
          data-testid="slide-next-btn"
          disabled={safeIdx >= slides.length - 1}
          onClick={() => setActiveIdx((i) => Math.min(slides.length - 1, i + 1))}
          className="inline-flex min-h-8 items-center gap-1 rounded-lg border border-border px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:bg-muted disabled:opacity-40 [@media(pointer:coarse)]:min-h-[44px]"
        >
          <span>{t("Next")}</span>
          <ChevronRight size={13} aria-hidden="true" />
        </button>
      </div>

      <div
        role="tablist"
        aria-label={t("slideDeck.slideListAria", {
          defaultValue: "Slides",
        })}
        className="flex gap-1.5 overflow-x-auto pb-1"
      >
        {slides.map((s, idx) => {
          const selected = idx === safeIdx;
          return (
            <button
              key={s.index ?? idx}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setActiveIdx(idx)}
              className={`shrink-0 rounded-md border px-2.5 py-1 text-xs font-medium tabular-nums transition-colors [@media(pointer:coarse)]:min-h-[44px] ${
                selected
                  ? "border-primary bg-accent text-foreground"
                  : "border-border bg-card text-muted-foreground hover:text-foreground"
              }`}
            >
              <SlideRichMathText
                text={`${idx + 1}. ${s.title}`}
                baseBold
              />
            </button>
          );
        })}
      </div>
    </div>
  );
}
