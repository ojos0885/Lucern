"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { BookmarkCheck, CheckCircle2, KanbanSquare, Layers, LoaderCircle, Plus, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { convertAnnotationToCard } from "@/lib/closed-loop-api";
import { getReadingTranscriptPage } from "@/lib/reading-api";
import {
  getVideoClipDestinations,
  ReadingWorkspaceApiError,
  saveVideoClipToDestination,
  type ClipDestinations,
} from "@/lib/reading-workspace-api";
import { fetchVideoKeyframes } from "@/lib/video-keyframes-api";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { useVideoLearningText } from "@/hooks/useVideoLearningText";

export function VideoClipActions({
  materialId,
  materialTitle = "",
  revision,
  workspaceId,
  activeLocator,
  maxLocator,
  archived = false,
}: {
  materialId: string;
  materialTitle?: string;
  revision: number;
  workspaceId?: string;
  activeLocator: number;
  maxLocator: number;
  archived?: boolean;
}) {
  const text = useVideoLearningText();
  const scopeKey = `${materialId}:${revision}`;
  const [rangeState, setRangeState] = useState<{ scope: string; pair: [number, number] } | null>(null);
  const effectiveWorkspace = (workspaceId || "").trim();

  const range = rangeState && rangeState.scope === scopeKey ? rangeState.pair : null;
  const first = range ? Math.min(range[0], range[1]) : Math.max(1, activeLocator);
  const last = range ? Math.max(range[0], range[1]) : Math.max(1, activeLocator);
  const safeMax = Math.max(1, maxLocator, last);
  const clipKey = `${materialId}:${revision}:${first}:${last}:${effectiveWorkspace}`;

  if (archived || !effectiveWorkspace) return null;

  return (
    <div
      data-video-clip-actions="true"
      className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--card)] px-3 py-2 text-[11px] shadow-[var(--dt-shadow-xs,0_0_0_1px_rgba(0,0,0,.06))]"
    >
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="font-medium text-[var(--muted-foreground)] tabular-nums">
          {text("clip_range_label", { first, last })}
        </span>
        <button
          type="button"
          className="rounded-md px-1.5 py-0.5 text-[10.5px] text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          onClick={() =>
            setRangeState({
              scope: scopeKey,
              pair: [activeLocator, Math.max(activeLocator, range ? range[1] : activeLocator)],
            })
          }
        >
          {text("clip_select_start")}
        </button>
        {safeMax > 1 && (
          <button
            type="button"
            className="rounded-md px-1.5 py-0.5 text-[10.5px] text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            onClick={() =>
              setRangeState({
                scope: scopeKey,
                pair: [Math.min(first, activeLocator), Math.max(first, activeLocator)],
              })
            }
          >
            {text("clip_select_end")}
          </button>
        )}
        {range !== null && (
          <button
            type="button"
            className="rounded-md px-1.5 py-0.5 text-[10.5px] text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            onClick={() => setRangeState(null)}
          >
            {text("clip_reset_single")}
          </button>
        )}
      </div>

      <ClipDestinationButtons
        key={clipKey}
        materialId={materialId}
        materialTitle={materialTitle}
        revision={revision}
        workspaceId={effectiveWorkspace}
        first={first}
        last={last}
      />
    </div>
  );
}

function ClipDestinationButtons({ materialId, materialTitle, revision, workspaceId, first, last }: {
  materialId: string;
  materialTitle: string;
  revision: number;
  workspaceId: string;
  first: number;
  last: number;
}) {
  const text = useVideoLearningText();
  const { t, i18n } = useTranslation();
  const [destinations, setDestinations] = useState<ClipDestinations | null>();
  const [attempt, setAttempt] = useState(0);
  const [busyTarget, setBusyTarget] = useState<"review" | "board" | "card" | null>(null);
  const [cardCreated, setCardCreated] = useState(false);
  const [error, setError] = useState("");

  async function turnClipToCard() {
    if (!destinations || busyTarget || cardCreated) return;
    const contentWorkspaceId = activeWorkspaceId();
    setBusyTarget("card");
    setError("");
    try {
      // Match the existing card prompt's text limit and fetch the pinned
      // revision so a subtitle correction cannot mix old timing with new text.
      const maxQuoteChars = 1200;
      let quoteText = "";
      let nextLocator = first;
      while (nextLocator <= last && quoteText.length < maxQuoteChars) {
        const page = await getReadingTranscriptPage(materialId, revision, {
          first: nextLocator,
          limit: Math.min(50, last - nextLocator + 1),
          workspaceId: contentWorkspaceId,
        });
        if (!page.segments.length) throw new Error(text("request_failed"));
        for (const segment of page.segments) {
          if (segment.locator !== nextLocator || nextLocator > last) {
            throw new Error(text("request_failed"));
          }
          nextLocator += 1;
          const cue = segment.text.trim();
          if (cue) quoteText = (quoteText ? `${quoteText}\n${cue}` : cue).slice(0, maxQuoteChars);
          if (quoteText.length >= maxQuoteChars) break;
        }
      }
      if (quoteText.trim().length < 4) throw new Error(text("request_failed"));
      let nearestImageUrl = "";
      try {
        const kfRes = await fetchVideoKeyframes(materialId);
        const targetSec = destinations.source.start_seconds ?? 0;
        let bestDelta = 15.001;
        for (const item of kfRes?.items ?? []) {
          if (!item?.image_url) continue;
          const delta = Math.abs((item.timestamp ?? 0) - targetSec);
          if (delta < bestDelta) {
            bestDelta = delta;
            nearestImageUrl = item.image_url;
          }
        }
      } catch {
        // Keyframes optional — still create card without image if unavailable.
      }
      await convertAnnotationToCard(
        {
          quote: quoteText,
          material_id: materialId,
          material_title: materialTitle,
          locator: first,
          timestamp_seconds: destinations.source.start_seconds,
          source_kind: "video",
          image_url: nearestImageUrl || undefined,
          language: i18n.language || "zh",
        },
        contentWorkspaceId,
      );
      setCardCreated(true);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : text("request_failed"));
    } finally {
      setBusyTarget(null);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    void getVideoClipDestinations(materialId, revision, first, last, workspaceId, controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setDestinations(value);
      })
      .catch(() => {
        if (!controller.signal.aborted) setDestinations(null);
      });
    return () => controller.abort();
  }, [materialId, revision, first, last, workspaceId, attempt]);

  async function save(target: "review" | "board") {
    if (!destinations || busyTarget) return;
    setBusyTarget(target);
    setError("");
    try {
      const saved = await saveVideoClipToDestination(
        materialId,
        revision,
        first,
        last,
        target,
        workspaceId,
      );
      setDestinations(saved);
    } catch (caught) {
      if (caught instanceof ReadingWorkspaceApiError && caught.status === 409) {
        setError(text("clip_review_conflict"));
      } else {
        setError(caught instanceof Error ? caught.message : text("request_failed"));
      }
    } finally {
      setBusyTarget(null);
    }
  }

  const review = destinations?.review ?? null;
  const reviewBlockId = review?.card_id ? review.card_id.split(":")[0] : "";
  const board = destinations?.board ?? null;
  const reviewStatusKey =
    review?.status === "due"
      ? "review_due"
      : review?.status === "scheduled"
        ? "review_scheduled"
        : "in_review";
  const boardStatusKey =
    board?.status === "done"
      ? "on_board_done"
      : board?.status === "doing"
        ? "on_board_doing"
        : "on_board_todo";

  const pillClass =
    "inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-2.5 py-1 text-[11px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]";

  if (destinations === undefined) {
    return (
      <span aria-busy="true" className="inline-flex min-h-8 items-center px-2 text-[var(--muted-foreground)]">
        <LoaderCircle size={14} aria-hidden="true" className="animate-spin motion-reduce:animate-none" />
      </span>
    );
  }
  if (!destinations) {
    return (
      <button
        type="button"
        className={pillClass}
        onClick={() => {
          setDestinations(undefined);
          setAttempt((value) => value + 1);
        }}
      >
        {text("retry")}
      </button>
    );
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        {review ? (
          <Link
            href={
              review.href && !review.href.startsWith("/co-writer/")
                ? review.href
                : scopedUrl("/notebooks")
            }
            data-clip-review-status={review.status}
            className={pillClass}
          >
            {review.status === "scheduled" ? (
              <CheckCircle2 size={12} className="text-[var(--primary)]" aria-hidden="true" />
            ) : (
              <BookmarkCheck size={12} className="text-[var(--primary)]" aria-hidden="true" />
            )}
            <span>{text(reviewStatusKey)}</span>
          </Link>
        ) : (
          <button
            type="button"
            aria-busy={busyTarget === "review"}
            disabled={busyTarget !== null}
            onClick={() => void save("review")}
            className={pillClass}
          >
            <Layers size={12} aria-hidden="true" />
            <span>{text("add_to_review")}</span>
          </button>
        )}

        {board ? (
          <Link
            href={board.href ?? scopedUrl(`/kanban#task-${encodeURIComponent(board.card_id)}`)}
            data-clip-board-status={board.status}
            className={pillClass}
          >
            {board.status === "done" ? (
              <CheckCircle2 size={12} className="text-[var(--primary)]" aria-hidden="true" />
            ) : (
              <KanbanSquare size={12} className="text-[var(--primary)]" aria-hidden="true" />
            )}
            <span>{text(boardStatusKey)}</span>
          </Link>
        ) : (
          <button
            type="button"
            aria-busy={busyTarget === "board"}
            disabled={busyTarget !== null}
            onClick={() => void save("board")}
            className={pillClass}
          >
            <Plus size={12} aria-hidden="true" />
            <span>{text("add_to_board")}</span>
          </button>
        )}

        <button
          type="button"
          data-testid="video-clip-to-card-btn"
          disabled={busyTarget !== null || cardCreated}
          onClick={() => void turnClipToCard()}
          className={
            cardCreated
              ? "inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-700 dark:text-emerald-300"
              : `${pillClass} border-primary/35 bg-primary/8 text-[var(--primary)]`
          }
        >
          {busyTarget === "card" ? (
            <LoaderCircle size={12} className="animate-spin" aria-hidden="true" />
          ) : cardCreated ? (
            <CheckCircle2 size={12} aria-hidden="true" />
          ) : (
            <Sparkles size={12} aria-hidden="true" />
          )}
          <span>
            {cardCreated
              ? t("closedLoop.videoMarkToCardDone")
              : t("closedLoop.videoMarkToCardBtn")}
          </span>
        </button>
      </div>

      {error && (
        <p role="alert" className="w-full text-[11px] text-[var(--destructive)]">
          {error}
        </p>
      )}
    </>
  );
}
