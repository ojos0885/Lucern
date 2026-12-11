"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ArrowDown, BookOpen, MessageSquarePlus } from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { Tooltip } from "@/shared/ui/Tooltip";
import {
  formatAudioTimestamp,
  safeCitationHref,
  type EpisodeCitation,
  type EpisodeSegment,
  type EpisodeSpeakerMeta,
} from "./audio-player-types";

export interface AudioTranscriptListProps {
  segments: readonly EpisodeSegment[];
  speakers?: Record<string, EpisodeSpeakerMeta>;
  sources?: readonly EpisodeCitation[];
  activeIndex: number;
  isPlaying?: boolean;
  onSeekSegment: (segment: EpisodeSegment, index: number) => void;
  onAskSegment?: (segment: EpisodeSegment, index: number) => void;
  onCitationClick?: (citation: EpisodeCitation) => void;
  renderSegmentFooter?: (segment: EpisodeSegment, index: number) => ReactNode;
  maxHeightClass?: string;
}

/**
 * Synchronized warm-paper transcript list with KaTeX rendering, clickable
 * citation jumps, manual-scroll respect, and "Pause & Ask Tutor" actions.
 */
export function AudioTranscriptList({
  segments,
  speakers,
  sources,
  activeIndex,
  isPlaying = false,
  onSeekSegment,
  onAskSegment,
  onCitationClick,
  renderSegmentFooter,
  maxHeightClass = "max-h-[320px]",
}: AudioTranscriptListProps) {
  const { t } = useTranslation();
  const scrollRef = useRef<HTMLDivElement>(null);
  const rowRefs = useRef<Array<HTMLDivElement | null>>([]);
  const [manualScrollLocked, setManualScrollLocked] = useState(false);

  const scrollActiveIntoView = useCallback((idx: number, smooth: boolean) => {
    const container = scrollRef.current;
    const row = rowRefs.current[idx];
    if (!container || !row) return;
    if (typeof row.scrollIntoView === "function") {
      row.scrollIntoView({
        block: "nearest",
        behavior: smooth ? "smooth" : "auto",
      });
    }
  }, []);

  useEffect(() => {
    if (manualScrollLocked || activeIndex < 0 || !isPlaying) return;
    const reduced =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    scrollActiveIntoView(activeIndex, !reduced);
  }, [activeIndex, isPlaying, manualScrollLocked, scrollActiveIntoView]);

  const handleUserScrollIntent = useCallback(() => {
    setManualScrollLocked(true);
  }, []);

  const handleResumeAutoScroll = useCallback(() => {
    setManualScrollLocked(false);
    if (activeIndex >= 0) {
      const reduced =
        typeof window !== "undefined" &&
        typeof window.matchMedia === "function" &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      scrollActiveIntoView(activeIndex, !reduced);
    }
  }, [activeIndex, scrollActiveIntoView]);

  const speakerLabel = (seg: EpisodeSegment): string => {
    const custom = speakers?.[seg.speaker]?.label;
    if (custom && custom.trim()) return custom.trim();
    if (seg.kind === "drill_prompt" || seg.kind === "prompt") {
      return t("audioPlayer.speakerPrompt");
    }
    if (seg.kind === "drill_answer" || seg.kind === "reveal") {
      return t("audioPlayer.speakerReveal");
    }
    if (seg.speaker === "expert") return t("audioPlayer.speakerExpert");
    return t("audioPlayer.speakerHost");
  };

  if (!segments.length) return null;

  return (
    <div className="relative border-t border-[var(--border)]">
      <div
        ref={scrollRef}
        data-testid="audio-transcript-list"
        data-scroll-stable="true"
        onWheel={handleUserScrollIntent}
        onTouchStart={handleUserScrollIntent}
        className={`${maxHeightClass} divide-y divide-[var(--border)] overflow-y-auto overscroll-contain`}
      >
        {segments.map((seg, idx) => {
          const isActive = idx === activeIndex;
          const isDrillPrompt = seg.kind === "drill_prompt" || seg.kind === "prompt";
          const isDrillReveal = seg.kind === "drill_answer" || seg.kind === "reveal";
          const citations = seg.citations ?? [];

          return (
            <div
              key={seg.id || `seg-${idx}`}
              ref={(el) => {
                rowRefs.current[idx] = el;
              }}
              data-testid={`audio-transcript-seg-${idx}`}
              data-active={isActive ? "true" : "false"}
              className={`px-3.5 py-2.5 transition-colors ${
                isActive
                  ? "bg-[var(--accent)]"
                  : "bg-[var(--card)] hover:bg-[var(--secondary)]"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <button
                  type="button"
                  onClick={() => onSeekSegment(seg, idx)}
                  className="min-w-0 flex-1 rounded-md text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] focus-visible:ring-2 focus-visible:ring-[var(--ring)]"
                >
                  <span className="mb-1 flex flex-wrap items-center gap-2 text-xs">
                    <span
                      className={`font-semibold ${
                        isActive || isDrillPrompt
                          ? "text-[var(--primary)]"
                          : isDrillReveal
                            ? "text-[var(--success-foreground)]"
                            : "text-[var(--foreground-secondary)]"
                      }`}
                    >
                      {speakerLabel(seg)}
                    </span>
                    <span className="font-mono text-xs tabular-nums text-[var(--muted-foreground)]">
                      {formatAudioTimestamp(seg.start_ms)}
                    </span>
                    {seg.pause_after_ms >= 2000 && (
                      <span className="rounded-full bg-[var(--warning-surface)] px-2 py-0.5 font-mono text-xs tabular-nums text-[var(--warning-foreground)]">
                        {t("audioPlayer.recallPauseBadge", {
                          seconds: (seg.pause_after_ms / 1000).toFixed(1),
                        })}
                      </span>
                    )}
                  </span>
                  <span className="block text-sm leading-relaxed text-[var(--foreground)]">
                    <InlineMathText text={seg.display_text} inlineDisplayMath />
                  </span>
                </button>

                {onAskSegment && (
                  <Tooltip label={t("audioPlayer.pauseAndAsk")} side="top">
                    <button
                      type="button"
                      data-testid={`audio-ask-seg-${idx}`}
                      onClick={() => onAskSegment(seg, idx)}
                      aria-label={t("audioPlayer.askSegmentAria", {
                        time: formatAudioTimestamp(seg.start_ms),
                      })}
                      className="inline-flex min-h-[32px] shrink-0 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] focus-visible:ring-2 focus-visible:ring-[var(--ring)]"
                    >
                      <MessageSquarePlus size={14} aria-hidden="true" />
                      <span className="hidden sm:inline">{t("audioPlayer.askShort")}</span>
                    </button>
                  </Tooltip>
                )}
              </div>

              {citations.length > 0 && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  {citations.map((cite, cIdx) => {
                    const matched =
                      sources?.find((s) => s.source_id === cite.source_id) ?? cite;
                    const href = safeCitationHref(cite.locator_href || matched.locator_href);
                    const label = [
                      cite.source_id,
                      cite.page_or_timestamp || matched.page_or_timestamp,
                    ]
                      .filter(Boolean)
                      .join(" · ");

                    if (onCitationClick) {
                      return (
                        <button
                          key={`${cite.source_id}-${cIdx}`}
                          type="button"
                          data-testid={`audio-citation-${idx}-${cIdx}`}
                          onClick={() => onCitationClick({ ...matched, ...cite })}
                          className="inline-flex min-h-[26px] items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--warning-surface)] px-2 py-0.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)]"
                        >
                          <BookOpen size={12} aria-hidden="true" />
                          <span>{label}</span>
                        </button>
                      );
                    }

                    if (href) {
                      return (
                        <a
                          key={`${cite.source_id}-${cIdx}`}
                          href={href}
                          data-testid={`audio-citation-${idx}-${cIdx}`}
                          className="inline-flex min-h-[26px] items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--warning-surface)] px-2 py-0.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)]"
                        >
                          <BookOpen size={12} aria-hidden="true" />
                          <span>{label}</span>
                        </a>
                      );
                    }

                    return (
                      <span
                        key={`${cite.source_id}-${cIdx}`}
                        className="inline-flex min-h-[26px] items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--secondary)] px-2 py-0.5 text-xs text-[var(--muted-foreground)]"
                      >
                        <BookOpen size={12} aria-hidden="true" />
                        <span>{label}</span>
                      </span>
                    );
                  })}
                </div>
              )}

              {renderSegmentFooter ? renderSegmentFooter(seg, idx) : null}
            </div>
          );
        })}
      </div>

      {manualScrollLocked && activeIndex >= 0 && (
        <div className="pointer-events-none absolute inset-x-0 bottom-2.5 flex justify-center">
          <button
            type="button"
            data-testid="audio-jump-active-btn"
            onClick={handleResumeAutoScroll}
            className="pointer-events-auto inline-flex min-h-[32px] items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-xs font-medium text-[var(--foreground)] shadow-sm transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
          >
            <ArrowDown size={13} aria-hidden="true" />
            <span>{t("audioPlayer.jumpToActive")}</span>
          </button>
        </div>
      )}
    </div>
  );
}
