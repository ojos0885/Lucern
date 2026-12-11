"use client";

import dynamic from "next/dynamic";
import { useState } from "react";
import {
  Camera,
  CheckCircle2,
  EyeOff,
  Film,
  Loader2,
  MessageSquarePlus,
  Play,
  Sparkles,
  Target,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { MathRecallField } from "@/components/common/math/MathRecallField";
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
  resolveKeyframeImageUrl,
  type VideoKeyframeItem,
} from "@/lib/video-keyframes-api";
import { apiFetch } from "@/shared/api/client";

const ImageOcclusionModal = dynamic(
  () => import("@/components/reading/ImageOcclusionModal").then((m) => m.ImageOcclusionModal),
  { ssr: false },
);

import { SLIDE_FILMSTRIP_COPY } from "./slide-filmstrip-copy";
export { SLIDE_FILMSTRIP_COPY };

export function VideoSlideFilmstrip({
  materialId,
  canExtractLocalVideo,
  items,
  activeTime,
  canCaptureLive,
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
      const resp = await apiFetch(imgSrc);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("Could not read slide image."));
        reader.readAsDataURL(blob);
      });
      if (!dataUrl.startsWith("data:image/")) {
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
      await convertAnnotationToCard(
        {
          quote: (item.caption || `[${item.time_label}]`).trim(),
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
        caption: item.caption || "",
        language: i18n?.language || "zh",
      });
      setActiveSlideCheck(res);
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
    <div data-testid="video-slide-filmstrip" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border/65 bg-muted/25 p-3">
        <div className="min-w-0">
          <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--foreground)]">
            <Film size={13.5} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{copy.heading}</span>
          </h3>
          <p className="mt-0.5 text-[11px] text-[var(--muted-foreground)]">
            {canExtractLocalVideo ? copy.subLocal : copy.subRemote}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canCaptureLive && (
            <button
              type="button"
              disabled={capturing}
              onClick={() => void handleCapture()}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border/80 bg-[var(--background)] px-2.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50"
            >
              {capturing ? (
                <Loader2 size={12.5} className="animate-spin" />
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
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            {extracting ? (
              <Loader2 size={13} className="animate-spin" />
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
        <p role="alert" className="text-xs text-[var(--destructive)]">
          {error}
        </p>
      )}

      {activeSlideCheck && (
        <div
          data-testid="video-slide-micro-check-panel"
          className="space-y-2.5 rounded-xl border border-primary/30 bg-card p-3.5 text-xs shadow-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Target size={13.5} className="text-primary" aria-hidden="true" />
              <span className="font-semibold text-foreground">
                {t("closedLoop.slideCheckPanelTitle", { time: activeSlideCheck.time_label })}
              </span>
              {activeSlideCheck.blindspot_tag && (
                <span className="rounded-full bg-primary/10 px-2 py-0.5 text-[10px] font-medium text-primary">
                  {activeSlideCheck.blindspot_tag}
                </span>
              )}
              {activeSlideCheck.is_offline_fallback && (
                <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-800 dark:text-amber-200">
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

          {activeSlideCheck.slide_takeaway && (
            <p className="rounded-lg bg-muted/40 px-2.5 py-1.5 text-[11.5px] text-muted-foreground">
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
                  className="shrink-0 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-95 disabled:opacity-45"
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
                      ? "border-emerald-500/50 bg-emerald-500/10 text-emerald-900 dark:text-emerald-100"
                      : "border-border/60 bg-background/60 opacity-65";
                return (
                  <button
                    key={optKey}
                    type="button"
                    data-testid={`slide-check-option-${optKey}`}
                    disabled={slideCheckSubmitting || slideCheckResult !== null}
                    onClick={() => void handleAnswerSlideCheck(optKey)}
                    className={`flex items-start gap-2 rounded-lg border px-2.5 py-2 text-left transition-colors ${cls}`}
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
              className={`rounded-lg border px-3 py-2 text-[11.5px] ${
                slideCheckResult.is_correct
                  ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-900 dark:text-emerald-100"
                  : "border-amber-500/35 bg-amber-500/10 text-amber-900 dark:text-amber-100"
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
            </div>
          )}
        </div>
      )}

      {items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border/75 p-6 text-center text-xs text-[var(--muted-foreground)]">
          {copy.emptyHint}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((item, idx) => {
            const imgSrc = resolveKeyframeImageUrl(item.image_url);
            const nextTs = items[idx + 1]?.timestamp ?? Infinity;
            const isCurrent =
              activeTime >= item.timestamp - 0.5 && activeTime < nextTs - 0.5;
            const kindBadge =
              item.kind === "captured"
                ? copy.kindCaptured
                : imgSrc
                  ? copy.kindSlide
                  : copy.kindMilestone;
            return (
              <div
                key={item.id}
                data-slide-card={item.id}
                className={`group flex flex-col justify-between overflow-hidden rounded-xl border text-xs transition-all ${
                  isCurrent
                    ? "border-primary bg-primary/[0.05] shadow-xs ring-1 ring-primary/25"
                    : "border-border/80 bg-[var(--card)] hover:border-primary/40"
                }`}
              >
                <div>
                  <button
                    type="button"
                    aria-label={`${copy.jumpLabel} ${item.time_label}`}
                    onClick={() => onSeek(item.timestamp, item.locator)}
                    className="relative block aspect-video w-full overflow-hidden border-b border-border/60 bg-secondary/35 text-left"
                  >
                    {imgSrc ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={imgSrc}
                        alt=""
                        loading="lazy"
                        decoding="async"
                        className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]"
                      />
                    ) : (
                      <div className="flex h-full w-full flex-col justify-between bg-[var(--card)] p-3">
                        <span className="font-mono text-[10px] font-semibold text-[var(--muted-foreground)]">
                          {copy.slidePrefix} {String(idx + 1).padStart(2, "0")}
                        </span>
                        <p className="line-clamp-3 font-serif text-[12px] font-medium leading-snug text-[var(--foreground)]">
                          {item.caption || item.time_label}
                        </p>
                        <span className="inline-flex items-center gap-1 text-[10px] font-medium text-[var(--primary)]">
                          <Play size={10} aria-hidden="true" />
                          <span>{copy.jumpLabel}</span>
                        </span>
                      </div>
                    )}

                    <span className="absolute left-2 top-2 inline-flex items-center gap-1 rounded-md bg-slate-950/75 px-1.5 py-0.5 font-mono text-[10.5px] font-semibold tabular-nums text-white backdrop-blur-xs">
                      <Play size={9.5} aria-hidden="true" />
                      {item.time_label}
                    </span>
                    <span className="absolute right-2 top-2 rounded-md bg-slate-950/60 px-1.5 py-0.5 text-[9.5px] font-medium text-slate-100 backdrop-blur-xs">
                      {kindBadge}
                    </span>
                  </button>

                  {imgSrc && item.caption && (
                    <p className="line-clamp-2 px-3 pt-2.5 text-[11px] leading-relaxed text-[var(--muted-foreground)]">
                      {item.caption}
                    </p>
                  )}
                </div>

                <div className="mt-2 flex items-center justify-between gap-2 px-3 pb-2.5 pt-1">
                  <span className="font-mono text-[10px] text-[var(--muted-foreground)]">
                    #{String(idx + 1).padStart(2, "0")}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      data-testid={`slide-micro-check-btn-${item.id}`}
                      disabled={slideCheckLoadingId === item.id}
                      onClick={() => void handleOpenSlideCheck(item)}
                      className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-0.5 text-[10.5px] font-semibold text-emerald-700 transition-colors hover:bg-emerald-600 hover:text-white disabled:opacity-50 dark:text-emerald-300"
                    >
                      {slideCheckLoadingId === item.id ? (
                        <Loader2 size={11} className="animate-spin" aria-hidden="true" />
                      ) : (
                        <Target size={11} aria-hidden="true" />
                      )}
                      <span>{t("closedLoop.slideCheckBtn")}</span>
                    </button>
                    <button
                      type="button"
                      data-testid={`slide-to-card-btn-${item.id}`}
                      disabled={slideCardSavingId === item.id || Boolean(slideCardSavedIds[item.id])}
                      onClick={() => void handleSlideToCard(item)}
                      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10.5px] font-semibold transition-colors disabled:opacity-60 ${
                        slideCardSavedIds[item.id]
                          ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                          : "border-border bg-background text-[var(--foreground)] hover:border-primary/40 hover:bg-primary/5"
                      }`}
                    >
                      {slideCardSavingId === item.id ? (
                        <Loader2 size={10.5} className="animate-spin" aria-hidden="true" />
                      ) : slideCardSavedIds[item.id] ? (
                        <CheckCircle2 size={10.5} aria-hidden="true" />
                      ) : (
                        <Sparkles size={10.5} aria-hidden="true" />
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
                        className="inline-flex items-center gap-1 rounded-full border border-border bg-background px-2 py-0.5 text-[10.5px] font-semibold text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-primary/5 disabled:opacity-50"
                      >
                        {occlusionLoadingId === item.id ? (
                          <Loader2 size={10.5} className="animate-spin" aria-hidden="true" />
                        ) : (
                          <EyeOff size={10.5} aria-hidden="true" />
                        )}
                        <span>{t("r83.slides.maskSlideBtn")}</span>
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onAskSlide(item)}
                      className="inline-flex items-center gap-1 rounded-full border border-primary/35 bg-primary/10 px-2.5 py-0.5 text-[10.5px] font-semibold text-[var(--primary)] transition-colors hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)]"
                    >
                      <MessageSquarePlus size={11} aria-hidden="true" />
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
          materialTitle={occlusionSlide.item.caption || `[${occlusionSlide.item.time_label}]`}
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
