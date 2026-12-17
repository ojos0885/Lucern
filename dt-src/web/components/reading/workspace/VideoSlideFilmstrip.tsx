"use client";

import dynamic from "next/dynamic";
import { useMemo, useRef, useState } from "react";
import {
  Camera,
  CheckCircle2,
  EyeOff,
  Film,
  Loader2,
  MessageSquarePlus,
  Play,
  Sparkles,
  StickyNote,
  Target,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { MathRecallField } from "@/components/common/math/MathRecallField";
import type { AnnotationItem } from "@/lib/reading-api";
import { timeFromSourceHref } from "@/lib/reading-media-time";
import {
  extractClockMentions,
  formatVideoClock,
  sanitizeSttText,
} from "@/lib/video-segment-hints";
import {
  commitMicroCheck,
  convertAnnotationToCard,
  generateVideoSlideMicroCheck,
  type MicroCheckCommitResult,
  type VideoSlideMicroCheckResponse,
} from "@/lib/closed-loop-api";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import {
  extractVideoKeyframes,
  fetchKeyframeImageDataUrl,
  resolveKeyframeImageUrl,
  type VideoKeyframeItem,
} from "@/lib/video-keyframes-api";

const ImageOcclusionModal = dynamic(
  () => import("@/components/reading/ImageOcclusionModal").then((m) => m.ImageOcclusionModal),
  { ssr: false },
);

import { SLIDE_FILMSTRIP_COPY } from "./slide-filmstrip-copy";
export { SLIDE_FILMSTRIP_COPY };

const slideAction =
  "inline-flex min-h-8 items-center gap-1 rounded-dt-md border px-2 py-1 font-medium transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none disabled:opacity-50";
const secondaryAction =
  `${slideAction} border-border bg-card text-foreground hover:border-primary hover:bg-accent`;

export function VideoSlideFilmstrip({
  materialId,
  canExtractLocalVideo,
  items,
  activeTime,
  canCaptureLive,
  notes = [],
  highlightedSlideId,
  onHighlightSlideChange,
  onSelectNote,
  onItemsUpdated,
  onSeek,
  onCaptureCurrent,
  onAskSlide,
}: {
  materialId: string;
  canExtractLocalVideo: boolean;
  items: VideoKeyframeItem[];
  activeTime: number;
  canCaptureLive: boolean;
  notes?: readonly AnnotationItem[];
  highlightedSlideId?: string | null;
  onHighlightSlideChange?: (slideId: string | null) => void;
  onSelectNote?: (note: AnnotationItem) => void;
  onItemsUpdated: (items: VideoKeyframeItem[], canLocal: boolean) => void;
  onSeek: (seconds: number, locator: number) => void;
  onCaptureCurrent: () => Promise<void>;
  onAskSlide: (item: VideoKeyframeItem) => void;
}) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.language || "en").toLowerCase().startsWith("zh");
  const copy = SLIDE_FILMSTRIP_COPY[zh ? "zh" : "en"];

  const [extracting, setExtracting] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [error, setError] = useState("");
  const [slideCheckLoadingId, setSlideCheckLoadingId] = useState<string | null>(null);
  const [activeSlideCheck, setActiveSlideCheck] = useState<VideoSlideMicroCheckResponse | null>(null);
  const [slideCheckResult, setSlideCheckResult] = useState<MicroCheckCommitResult | null>(null);
  const [slideCheckSubmitting, setSlideCheckSubmitting] = useState(false);
  const [slideFreeInput, setSlideFreeInput] = useState("");
  const [slideCardSavingId, setSlideCardSavingId] = useState<string | null>(null);
  const [slideCardSavedIds, setSlideCardSavedIds] = useState<Record<string, boolean>>({});
  const [occlusionSlide, setOcclusionSlide] = useState<{ item: VideoKeyframeItem; dataUrl: string } | null>(null);
  const [occlusionLoadingId, setOcclusionLoadingId] = useState<string | null>(null);
  const [localHighlightedSlideId, setLocalHighlightedSlideId] = useState<string | null>(null);
  const [highlightedNoteId, setHighlightedNoteId] = useState<string | null>(null);
  const cardRefs = useRef<Map<string, HTMLDivElement>>(new Map());

  const activeLinkedSlideId =
    highlightedSlideId !== undefined ? highlightedSlideId : localHighlightedSlideId;

  const setLinkedSlide = (slideId: string | null) => {
    setLocalHighlightedSlideId(slideId);
    onHighlightSlideChange?.(slideId);
    if (slideId) {
      cardRefs.current.get(slideId)?.scrollIntoView?.({
        block: "nearest",
        behavior: "smooth",
      });
    }
  };

  const findSlideForTimestamp = (seconds: number): VideoKeyframeItem | null => {
    if (!items.length) return null;
    let best = items[0];
    let bestDist = Math.abs(items[0].timestamp - seconds);
    for (let i = 0; i < items.length; i += 1) {
      const cur = items[i];
      const nextTs = items[i + 1]?.timestamp ?? Infinity;
      if (seconds >= cur.timestamp - 1 && seconds < nextTs - 0.5) {
        return cur;
      }
      const dist = Math.abs(cur.timestamp - seconds);
      if (dist < bestDist) {
        best = cur;
        bestDist = dist;
      }
    }
    return best;
  };

  // Map notes <-> nearest slide card for bidirectional highlight sync.
  const slideNotesMap = useMemo(() => {
    const map = new Map<string, AnnotationItem[]>();
    if (!items.length || !notes.length) return map;
    for (const note of notes) {
      const sec = timeFromSourceHref(note.source_anchor);
      const targetSlide =
        sec !== null
          ? (() => {
              let picked = items[0];
              let bestDist = Math.abs(items[0].timestamp - sec);
              for (let i = 0; i < items.length; i += 1) {
                const cur = items[i];
                const nextTs = items[i + 1]?.timestamp ?? Infinity;
                if (sec >= cur.timestamp - 1 && sec < nextTs - 0.5) return cur;
                const d = Math.abs(cur.timestamp - sec);
                if (d < bestDist) {
                  picked = cur;
                  bestDist = d;
                }
              }
              return picked;
            })()
          : items.find((s) => s.locator === note.locator) ?? items[0];
      if (!targetSlide) continue;
      const bucket = map.get(targetSlide.id) ?? [];
      bucket.push(note);
      map.set(targetSlide.id, bucket);
    }
    return map;
  }, [items, notes]);

  const activeCheckSlide = useMemo(() => {
    if (!activeSlideCheck) return null;
    return (
      items.find((it) => it.id === activeSlideCheck.keyframe_id) ??
      items.find((it) => Math.abs(it.timestamp - activeSlideCheck.timestamp) <= 2) ??
      null
    );
  }, [activeSlideCheck, items]);

  const activeCheckFrameSrc = activeCheckSlide
    ? resolveKeyframeImageUrl(activeCheckSlide.image_url)
    : null;

  const verdictClockCapsules = useMemo(() => {
    if (!activeSlideCheck || !slideCheckResult) return [];
    const baseSec = Math.max(0, Math.floor(activeSlideCheck.timestamp));
    const list: Array<{ seconds: number; label: string; primary: boolean }> = [
      {
        seconds: baseSec,
        label: activeSlideCheck.time_label || formatVideoClock(baseSec),
        primary: true,
      },
    ];
    for (const mention of extractClockMentions(slideCheckResult.explanation)) {
      if (Math.abs(mention.seconds - baseSec) > 1) {
        list.push({ seconds: mention.seconds, label: mention.label, primary: false });
      }
    }
    return list;
  }, [activeSlideCheck, slideCheckResult]);

  const jumpFromExplanationCapsule = (seconds: number) => {
    const matched = findSlideForTimestamp(seconds);
    const locator = matched?.locator ?? activeCheckSlide?.locator ?? 1;
    if (matched) {
      setLinkedSlide(matched.id);
    }
    onSeek(seconds, locator);
  };

  // B4-RT1: Convert authenticated HTTP keyframe image to a real `data:image/...;base64,...` data URL
  // so `stageImageOcclusionCards` validates cleanly without CORS canvas taint.
  async function handleOpenSlideOcclusion(item: VideoKeyframeItem, imgSrc: string) {
    if (occlusionLoadingId) return;
    if (imgSrc.startsWith("data:image/")) {
      setOcclusionSlide({ item, dataUrl: imgSrc });
      return;
    }
    setOcclusionLoadingId(item.id);
    setError("");
    try {
      const dataUrl = await fetchKeyframeImageDataUrl(item.image_url ?? imgSrc);
      if (!dataUrl) {
        throw new Error("Invalid slide image format.");
      }
      setOcclusionSlide({ item, dataUrl });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to open occlusion editor");
    } finally {
      setOcclusionLoadingId(null);
    }
  }

  async function handleSlideToCard(item: VideoKeyframeItem) {
    if (slideCardSavingId || slideCardSavedIds[item.id]) return;
    setSlideCardSavingId(item.id);
    setError("");
    try {
      const safeQuote =
        sanitizeSttText(item.caption) || t("video.slideFallbackQuote");
      await convertAnnotationToCard(
        {
          quote: safeQuote,
          material_id: materialId,
          locator: item.locator,
          timestamp_seconds: item.timestamp,
          source_kind: "video",
          image_url: item.image_url || undefined,
          language: i18n?.language || "zh",
        },
        activeWorkspaceId(),
      );
      setSlideCardSavedIds((prev) => ({ ...prev, [item.id]: true }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save flashcard");
    } finally {
      setSlideCardSavingId(null);
    }
  }

  async function handleOpenSlideCheck(item: VideoKeyframeItem) {
    if (slideCheckLoadingId) return;
    setSlideCheckLoadingId(item.id);
    setSlideCheckResult(null);
    setSlideFreeInput("");
    setError("");
    try {
      const res = await generateVideoSlideMicroCheck({
        material_id: materialId,
        keyframe_id: item.id,
        timestamp: item.timestamp,
        time_label: item.time_label,
        caption: sanitizeSttText(item.caption) || "",
        language: i18n?.language || "zh",
      });
      setActiveSlideCheck(res);
      setLinkedSlide(item.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Slide check failed");
    } finally {
      setSlideCheckLoadingId(null);
    }
  }

  async function handleAnswerSlideCheck(choiceKey: string) {
    if (!activeSlideCheck || slideCheckSubmitting || slideCheckResult) return;
    setSlideCheckSubmitting(true);
    try {
      const committed = await commitMicroCheck({
        check_id: activeSlideCheck.check_id,
        user_answer: choiceKey,
        language: i18n?.language || "zh",
      });
      setSlideCheckResult(committed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to grade slide check");
    } finally {
      setSlideCheckSubmitting(false);
    }
  }

  async function handleExtract() {
    if (extracting) return;
    setExtracting(true);
    setError("");
    try {
      const res = await extractVideoKeyframes(materialId, 20);
      onItemsUpdated(res.items, res.can_extract_local_video);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Extraction failed");
    } finally {
      setExtracting(false);
    }
  }

  async function handleCapture() {
    if (capturing) return;
    setCapturing(true);
    setError("");
    try {
      await onCaptureCurrent();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Capture failed");
    } finally {
      setCapturing(false);
    }
  }

  return (
    <div data-testid="video-slide-filmstrip" className="dt-caption min-w-0 space-y-3 [@media(pointer:coarse)]:[&_button]:min-h-11 [@media(pointer:coarse)]:[&_button]:min-w-11">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-card p-3">
        <div className="min-w-0">
          <h3 className="inline-flex items-center gap-1.5 text-sm font-semibold text-foreground">
            <Film size={13.5} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{copy.heading}</span>
          </h3>
          <p className="mt-0.5 dt-caption text-[var(--muted-foreground)]">
            {canExtractLocalVideo ? copy.subLocal : copy.subRemote}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canCaptureLive && (
            <button
              type="button"
              disabled={capturing}
              onClick={() => void handleCapture()}
              className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-border/80 bg-[var(--background)] px-2.5 dt-caption font-medium text-[var(--foreground)] transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none hover:bg-[var(--muted)] disabled:opacity-50"
            >
              {capturing ? (
                <Loader2 size={12.5} className="animate-spin motion-reduce:animate-none" />
              ) : (
                <Camera size={12.5} aria-hidden="true" />
              )}
              <span>{copy.captureCurrentBtn}</span>
            </button>
          )}

          <button
            type="button"
            data-testid="extract-slides-btn"
            disabled={extracting}
            onClick={() => void handleExtract()}
            className="inline-flex min-h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 dt-caption font-semibold text-[var(--primary-foreground)] transition-[background-color] duration-short ease-standard motion-reduce:transition-none hover:bg-accent-foreground disabled:opacity-50"
          >
            {extracting ? (
              <Loader2 size={13} className="animate-spin motion-reduce:animate-none" />
            ) : (
              <Sparkles size={13} aria-hidden="true" />
            )}
            <span>
              {extracting
                ? copy.extracting
                : canExtractLocalVideo
                  ? copy.extractLocalBtn
                  : copy.extractMilestoneBtn}
            </span>
          </button>
        </div>
      </div>

      {error && (
        <p role="alert" className="dt-caption text-destructive">
          {error}
        </p>
      )}

      {activeSlideCheck && (
        <div
          data-testid="video-slide-micro-check-panel"
          className="space-y-2.5 rounded-xl border border-border bg-card p-3.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Target size={13.5} className="text-primary" aria-hidden="true" />
              <span className="font-semibold text-foreground">
                {t("closedLoop.slideCheckPanelTitle", { time: activeSlideCheck.time_label })}
              </span>
              {activeSlideCheck.blindspot_tag && (
                <span className="rounded-full bg-accent px-2 py-0.5 font-medium text-accent-foreground">
                  {activeSlideCheck.blindspot_tag}
                </span>
              )}
              {activeSlideCheck.is_offline_fallback && (
                <span className="rounded-full bg-warning-surface px-2 py-0.5 font-medium text-warning-foreground">
                  {t("closedLoop.readingBriefOfflineBadge")}
                </span>
              )}
            </div>
            <button
              type="button"
              aria-label={t("closedLoop.readingBriefClose")}
              onClick={() => {
                setActiveSlideCheck(null);
                setSlideCheckResult(null);
              }}
              className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <X size={13} aria-hidden="true" />
            </button>
          </div>

          {activeCheckFrameSrc && activeCheckSlide && (
            <div
              data-testid="slide-check-citation-frame"
              className="flex items-center gap-2.5 rounded-lg border border-border/75 bg-background/70 p-2"
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={activeCheckFrameSrc}
                alt={sanitizeSttText(activeCheckSlide.caption) || activeCheckSlide.time_label}
                className="h-14 w-24 shrink-0 rounded-md bg-secondary object-contain"
              />
              <div className="min-w-0 flex-1 space-y-1">
                <button
                  type="button"
                  data-testid="slide-check-frame-time-capsule"
                  onClick={() => jumpFromExplanationCapsule(activeCheckSlide.timestamp)}
                  className="inline-flex items-center gap-1 rounded-full border border-primary/40 bg-primary/10 px-2 py-0.5 text-xs font-semibold tabular-nums text-primary hover:bg-primary/15"
                >
                  <Play size={10} aria-hidden="true" />
                  <span>{activeCheckSlide.time_label}</span>
                </button>
                {sanitizeSttText(activeCheckSlide.caption) ? (
                  <p className="line-clamp-2 text-xs text-muted-foreground">
                    {sanitizeSttText(activeCheckSlide.caption)}
                  </p>
                ) : null}
              </div>
            </div>
          )}

          {activeSlideCheck.slide_takeaway && (
            <p className="rounded-lg bg-muted px-2.5 py-1.5 dt-caption text-muted-foreground">
              <InlineMathText text={activeSlideCheck.slide_takeaway} inlineDisplayMath />
            </p>
          )}

          <div className="font-medium leading-relaxed text-foreground">
            <Markdown variant="compact" allowHtml={false} content={activeSlideCheck.question} />
          </div>

          {activeSlideCheck.question_mode === "generative" ||
          Object.keys(activeSlideCheck.options || {}).length === 0 ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (slideFreeInput.trim()) {
                  void handleAnswerSlideCheck(slideFreeInput.trim());
                }
              }}
              className="space-y-2"
            >
              <MathRecallField
                testId="slide-check-recall-input"
                value={slideFreeInput}
                disabled={slideCheckSubmitting || slideCheckResult !== null}
                onChange={setSlideFreeInput}
                onSubmit={() => {
                  if (slideFreeInput.trim()) {
                    void handleAnswerSlideCheck(slideFreeInput.trim());
                  }
                }}
                placeholder={
                  activeSlideCheck.prompt_hint || t("closedLoop.clozeInputPlaceholder")
                }
              />
              <div className="flex justify-end">
                <button
                  type="submit"
                  data-testid="slide-check-recall-submit"
                  disabled={
                    slideCheckSubmitting || slideCheckResult !== null || !slideFreeInput.trim()
                  }
                  className="shrink-0 rounded-lg bg-primary px-3 py-1.5 dt-caption font-semibold text-primary-foreground hover:opacity-95 disabled:opacity-45"
                >
                  {t("closedLoop.clozeSubmitBtn")}
                </button>
              </div>
            </form>
          ) : (
            <div className="grid gap-1.5 sm:grid-cols-2">
              {Object.entries(activeSlideCheck.options).map(([optKey, optText]) => {
                const isTarget =
                  slideCheckResult !== null &&
                  optKey.toUpperCase() === slideCheckResult.correct_answer.toUpperCase();
                const cls =
                  slideCheckResult === null
                    ? "border-border bg-background hover:border-primary/45 hover:bg-primary/[0.04]"
                    : isTarget
                      ? "border-success bg-success-surface text-success-foreground"
                      : "border-border/60 bg-background/60 opacity-65";
                return (
                  <button
                    key={optKey}
                    type="button"
                    data-testid={`slide-check-option-${optKey}`}
                    disabled={slideCheckSubmitting || slideCheckResult !== null}
                    onClick={() => void handleAnswerSlideCheck(optKey)}
                    className={`flex items-start gap-2 rounded-lg border px-2.5 py-2 text-left transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none ${cls}`}
                  >
                    <span className="shrink-0 font-semibold">{optKey}.</span>
                    <span className="min-w-0 leading-snug">
                      <Markdown
                        variant="compact"
                        allowHtml={false}
                        className="inline [&_p]:inline"
                        content={optText}
                      />
                    </span>
                  </button>
                );
              })}
            </div>
          )}

          {slideCheckResult && (
            <div
              data-testid="video-slide-micro-check-verdict"
              className={`rounded-lg border px-3 py-2 dt-caption ${
                slideCheckResult.is_correct
                  ? "border-success bg-success-surface text-success-foreground"
                  : "border-warning bg-warning-surface text-warning-foreground"
              }`}
            >
              <p className="inline-flex items-center gap-1.5 font-semibold">
                <CheckCircle2 size={13} aria-hidden="true" />
                <span>
                  {slideCheckResult.is_correct ? (
                    t("closedLoop.slideCheckPass")
                  ) : (
                    <InlineMathText
                      text={t("closedLoop.slideCheckMissCaptured", {
                        answer: slideCheckResult.correct_answer,
                      })}
                      inlineDisplayMath
                    />
                  )}
                </span>
              </p>
              {slideCheckResult.explanation && (
                <p className="mt-1 leading-relaxed text-foreground/90">
                  <InlineMathText text={slideCheckResult.explanation} inlineDisplayMath />
                </p>
              )}
              {verdictClockCapsules.length > 0 && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  {verdictClockCapsules.map((cap, idx) => (
                    <button
                      key={`${cap.seconds}-${idx}`}
                      type="button"
                      data-testid={
                        cap.primary
                          ? "slide-check-verdict-time-capsule"
                          : "slide-check-explanation-time-capsule"
                      }
                      data-timestamp-seconds={cap.seconds}
                      onClick={() => jumpFromExplanationCapsule(cap.seconds)}
                      className="inline-flex items-center gap-1 rounded-full border border-primary/45 bg-background/85 px-2.5 py-0.5 text-xs font-semibold tabular-nums text-primary transition hover:bg-primary/10"
                    >
                      <Play size={10} aria-hidden="true" />
                      <span>{cap.label}</span>
                      <span>· {t("video.jumpAndHighlightSlide")}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border/75 p-6 text-center dt-caption text-[var(--muted-foreground)]">
          {copy.emptyHint}
        </div>
      ) : (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,18rem),1fr))] gap-dt-md">
          {items.map((item, idx) => {
            const imgSrc = resolveKeyframeImageUrl(item.image_url);
            const safeCaption = sanitizeSttText(item.caption);
            const nextTs = items[idx + 1]?.timestamp ?? Infinity;
            const isCurrent =
              activeTime >= item.timestamp - 0.5 && activeTime < nextTs - 0.5;
            const isLinkedHighlight = activeLinkedSlideId === item.id;
            const linkedNotes = slideNotesMap.get(item.id) ?? [];
            const kindLabel =
              item.kind === "captured"
                ? copy.kindCaptured
                : imgSrc
                  ? copy.kindSlide
                  : copy.kindMilestone;
            return (
              <div
                key={item.id}
                ref={(el) => {
                  if (el) cardRefs.current.set(item.id, el);
                  else cardRefs.current.delete(item.id);
                }}
                data-slide-card={item.id}
                data-linked-highlight={isLinkedHighlight ? "true" : undefined}
                className={`dt-caption flex min-w-0 flex-col overflow-hidden rounded-dt-xl border border-s-[3px] bg-card transition-[border-color,box-shadow] duration-short ease-standard motion-reduce:transition-none ${
                  isLinkedHighlight
                    ? "border-primary ring-2 ring-primary/35"
                    : isCurrent
                      ? "border-primary"
                      : "border-border [@media(hover:hover)]:hover:border-primary"
                }`}
              >
                <button
                  type="button"
                  aria-current={isCurrent ? "time" : undefined}
                  aria-label={`${copy.jumpLabel} ${item.time_label} · ${kindLabel}`}
                  onClick={() => {
                    setLinkedSlide(item.id);
                    setHighlightedNoteId(linkedNotes[0]?.annotation_id ?? null);
                    onSeek(item.timestamp, item.locator);
                  }}
                  className="block w-full text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
                >
                  <span data-slide-preview className="block aspect-video w-full overflow-hidden bg-secondary">
                    {imgSrc ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={imgSrc}
                        alt=""
                        loading="lazy"
                        decoding="async"
                        className="h-full w-full object-contain"
                      />
                    ) : (
                      <span className="flex h-full flex-col justify-center gap-2 p-3 text-foreground">
                        <span className="font-medium tabular-nums text-muted-foreground">
                          {copy.slidePrefix} {String(idx + 1).padStart(2, "0")}
                        </span>
                        <span className="line-clamp-3 break-words font-serif text-sm">
                          {safeCaption || item.time_label}
                        </span>
                      </span>
                    )}
                  </span>
                  <span
                    data-slide-meta
                    className={`dt-caption flex min-h-9 items-center gap-2 border-y border-border px-3 py-2 ${
                      isCurrent || isLinkedHighlight ? "bg-accent text-accent-foreground" : "bg-card text-foreground"
                    }`}
                  >
                    <span className="inline-flex shrink-0 items-center gap-1 font-semibold tabular-nums">
                      <Play size={13} aria-hidden="true" />
                      {item.time_label}
                    </span>
                    <span className="min-w-0 flex-1">{kindLabel}</span>
                    {linkedNotes.length > 0 && (
                      <span
                        data-testid={`slide-linked-note-count-${item.id}`}
                        className="inline-flex shrink-0 items-center gap-0.5 rounded-full bg-primary/12 px-1.5 py-0.5 text-xs font-semibold text-primary"
                      >
                        <StickyNote size={10} aria-hidden="true" />
                        {linkedNotes.length}
                      </span>
                    )}
                    {isCurrent && (
                      <span className="shrink-0 font-semibold">{t("studio.state.active")}</span>
                    )}
                  </span>
                </button>

                {imgSrc && safeCaption && (
                  <p className="line-clamp-2 break-words px-3 pt-2 text-foreground">
                    {safeCaption}
                  </p>
                )}

                {linkedNotes.length > 0 && (
                  <div
                    data-testid={`slide-linked-notes-${item.id}`}
                    className="space-y-1 px-3 pt-2"
                  >
                    {linkedNotes.slice(0, 2).map((note) => {
                      const noteSec = timeFromSourceHref(note.source_anchor) ?? item.timestamp;
                      const noteActive =
                        highlightedNoteId === note.annotation_id || isLinkedHighlight;
                      return (
                        <button
                          key={note.annotation_id}
                          type="button"
                          data-testid={`slide-note-link-${note.annotation_id}`}
                          data-note-linked-highlight={noteActive ? "true" : undefined}
                          onClick={() => {
                            setLinkedSlide(item.id);
                            setHighlightedNoteId(note.annotation_id);
                            onSeek(noteSec, note.locator || item.locator);
                            onSelectNote?.(note);
                          }}
                          className={`flex w-full items-center gap-1.5 rounded-md border px-2 py-1 text-left text-xs transition ${
                            noteActive
                              ? "border-primary/50 bg-primary/10 text-foreground"
                              : "border-border/70 bg-background/70 text-muted-foreground hover:border-primary/40 hover:text-foreground"
                          }`}
                        >
                          <span className="shrink-0 font-mono text-xs font-semibold tabular-nums text-primary">
                            {formatVideoClock(noteSec)}
                          </span>
                          <span className="min-w-0 flex-1 truncate">
                            {note.note || sanitizeSttText(note.quote) || note.quote}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}

                <div className="mt-auto flex flex-wrap items-center gap-2 p-3">
                  <span className="tabular-nums text-muted-foreground">
                    #{String(idx + 1).padStart(2, "0")}
                  </span>
                  <div className="flex min-w-0 flex-1 flex-wrap items-center justify-end gap-1.5">
                    <button
                      type="button"
                      data-testid={`slide-micro-check-btn-${item.id}`}
                      disabled={slideCheckLoadingId === item.id}
                      onClick={() => void handleOpenSlideCheck(item)}
                      className={secondaryAction}
                    >
                      {slideCheckLoadingId === item.id ? (
                        <Loader2 size={13} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                      ) : (
                        <Target size={13} aria-hidden="true" />
                      )}
                      <span>{t("closedLoop.slideCheckBtn")}</span>
                    </button>
                    <button
                      type="button"
                      data-testid={`slide-to-card-btn-${item.id}`}
                      disabled={slideCardSavingId === item.id || Boolean(slideCardSavedIds[item.id])}
                      onClick={() => void handleSlideToCard(item)}
                      className={
                        slideCardSavedIds[item.id]
                          ? `${slideAction} border-success bg-success-surface text-success-foreground`
                          : secondaryAction
                      }
                    >
                      {slideCardSavingId === item.id ? (
                        <Loader2 size={13} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                      ) : slideCardSavedIds[item.id] ? (
                        <CheckCircle2 size={13} aria-hidden="true" />
                      ) : (
                        <Sparkles size={13} aria-hidden="true" />
                      )}
                      <span>
                        {slideCardSavedIds[item.id]
                          ? t("closedLoop.videoMarkToCardDone")
                          : t("closedLoop.videoMarkToCardBtn")}
                      </span>
                    </button>
                    {imgSrc && (
                      <button
                        type="button"
                        data-testid={`slide-occlusion-btn-${item.id}`}
                        disabled={occlusionLoadingId === item.id}
                        onClick={() => void handleOpenSlideOcclusion(item, imgSrc)}
                        className={secondaryAction}
                      >
                        {occlusionLoadingId === item.id ? (
                          <Loader2 size={13} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                        ) : (
                          <EyeOff size={13} aria-hidden="true" />
                        )}
                        <span>{t("r83.slides.maskSlideBtn")}</span>
                      </button>
                    )}
                    <button
                      type="button"
                      data-testid={`slide-ask-btn-${item.id}`}
                      onClick={() => onAskSlide(item)}
                      className={`${slideAction} border-border bg-accent text-accent-foreground hover:border-primary`}
                    >
                      <MessageSquarePlus size={13} aria-hidden="true" />
                      <span>{copy.askBoardBtn}</span>
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
      {occlusionSlide && (
        <ImageOcclusionModal
          open={Boolean(occlusionSlide)}
          materialId={materialId}
          materialTitle={
            sanitizeSttText(occlusionSlide.item.caption) || `[${occlusionSlide.item.time_label}]`
          }
          locator={Math.max(1, occlusionSlide.item.locator || 1)}
          normRect={[0, 0, 1, 1]}
          bbox={[0, 0, 1000, 1000]}
          imageDataUrl={occlusionSlide.dataUrl}
          skipPdfAutoDetect={true}
          onClose={() => setOcclusionSlide(null)}
          onCommitted={() => {
            setSlideCardSavedIds((prev) => ({ ...prev, [occlusionSlide.item.id]: true }));
            setOcclusionSlide(null);
          }}
        />
      )}
    </div>
  );
}
