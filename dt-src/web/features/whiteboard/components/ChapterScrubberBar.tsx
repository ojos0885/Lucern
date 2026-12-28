"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { formatSvgMathLabel } from "../lib/exportSvgAsset";
import { formatCueTimeMs } from "../lib/cue-audio-scheduler";

export interface ChapterScrubberCue {
  cueId: string;
  blockId: string;
  label: string;
  startMs: number;
  endMs: number;
  measured?: boolean;
}

export interface ChapterScrubberBarProps {
  cues: ChapterScrubberCue[];
  elapsedMs: number;
  totalDurationMs: number;
  activeCueIndex: number;
  disabled?: boolean;
  onSeekMs: (targetMs: number, options?: { dragging?: boolean }) => void;
  onSeekEnd?: (targetMs: number) => void;
  onSeekCue?: (cueIndex: number) => void;
}

function conciseCueLabel(raw: string, fallbackIndex: number): string {
  const plain = formatSvgMathLabel(raw || "")
    .replace(/\$/g, "")
    .replace(/\s+/g, " ")
    .trim();
  if (!plain) return String(fallbackIndex + 1);
  return plain.length > 16 ? `${plain.slice(0, 15)}…` : plain;
}

export function ChapterScrubberBar({
  cues,
  elapsedMs,
  totalDurationMs,
  activeCueIndex,
  disabled = false,
  onSeekMs,
  onSeekEnd,
  onSeekCue,
}: ChapterScrubberBarProps) {
  const { t } = useTranslation();
  const trackRef = useRef<HTMLDivElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [prevDisabled, setPrevDisabled] = useState(disabled);
  if (disabled !== prevDisabled) {
    setPrevDisabled(disabled);
    if (disabled && dragging) {
      setDragging(false);
    }
  }
  const draggingRef = useRef(false);
  const pointerActiveRef = useRef(false);
  const activePointerIdRef = useRef<number | null>(null);
  const lastDragMsRef = useRef<number>(0);
  const dragCleanupRef = useRef<(() => void) | null>(null);

  const safeTotalMs = Math.max(1, Math.round(Number.isFinite(totalDurationMs) ? totalDurationMs : 1));
  const clampedElapsedMs = Math.max(
    0,
    Math.min(safeTotalMs, Math.round(Number.isFinite(elapsedMs) ? elapsedMs : 0)),
  );
  const progressPct = Math.min(100, Math.max(0, (clampedElapsedMs / safeTotalMs) * 100));

  const latestRef = useRef({
    safeTotalMs,
    clampedElapsedMs,
    disabled,
    onSeekMs,
    onSeekEnd,
  });
  useEffect(() => {
    latestRef.current = {
      safeTotalMs,
      clampedElapsedMs,
      disabled,
      onSeekMs,
      onSeekEnd,
    };
  }, [clampedElapsedMs, disabled, onSeekEnd, onSeekMs, safeTotalMs]);

  const safeActiveIdx =
    cues.length === 0 ? -1 : Math.max(0, Math.min(cues.length - 1, activeCueIndex));
  const activeCue = safeActiveIdx >= 0 ? cues[safeActiveIdx] : null;
  const cueList = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const row = cueList.current;
    const selected = row?.children[safeActiveIdx];
    if (!row || !selected || row.scrollWidth <= row.clientWidth) return;
    const bounds = row.getBoundingClientRect();
    const item = selected.getBoundingClientRect();
    if (item.left < bounds.left) row.scrollLeft -= bounds.left - item.left;
    else if (item.right > bounds.right) row.scrollLeft += item.right - bounds.right;
  }, [safeActiveIdx, cues.length]);

  const clientXToMs = useCallback((clientX: number): number => {
    const { clampedElapsedMs: fallbackMs, safeTotalMs: totalMs } = latestRef.current;
    const el = trackRef.current;
    if (!el) return fallbackMs;
    const rect = el.getBoundingClientRect();
    if (!Number.isFinite(rect.width) || rect.width <= 0) {
      return fallbackMs;
    }
    const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    return Math.round(ratio * totalMs);
  }, []);

  const stopActiveDragListeners = useCallback(() => {
    if (dragCleanupRef.current) {
      dragCleanupRef.current();
      dragCleanupRef.current = null;
    }
  }, []);

  useEffect(() => {
    if (disabled && draggingRef.current) {
      stopActiveDragListeners();
      draggingRef.current = false;
      pointerActiveRef.current = false;
      activePointerIdRef.current = null;
    }
  }, [disabled, stopActiveDragListeners]);

  useEffect(() => {
    return () => {
      stopActiveDragListeners();
    };
  }, [stopActiveDragListeners]);

  const beginDrag = useCallback(
    (clientX: number, viaPointer: boolean, pointerId: number | null) => {
      if (latestRef.current.disabled) return;
      stopActiveDragListeners();
      pointerActiveRef.current = viaPointer;
      activePointerIdRef.current = pointerId;
      draggingRef.current = true;
      setDragging(true);

      const initialMs = clientXToMs(clientX);
      lastDragMsRef.current = initialMs;
      latestRef.current.onSeekMs(initialMs, { dragging: true });

      if (typeof window === "undefined") return;

      const finishDrag = (ev?: PointerEvent | MouseEvent) => {
        if (
          viaPointer &&
          ev &&
          "pointerId" in ev &&
          activePointerIdRef.current !== null &&
          ev.pointerId !== activePointerIdRef.current
        ) {
          return;
        }
        const finalMs = lastDragMsRef.current;
        const capturedId = activePointerIdRef.current;
        stopActiveDragListeners();
        draggingRef.current = false;
        pointerActiveRef.current = false;
        activePointerIdRef.current = null;
        setDragging(false);
        if (
          viaPointer &&
          capturedId !== null &&
          trackRef.current &&
          typeof trackRef.current.releasePointerCapture === "function"
        ) {
          try {
            if (trackRef.current.hasPointerCapture?.(capturedId)) {
              trackRef.current.releasePointerCapture(capturedId);
            }
          } catch {
            /* ignore */
          }
        }
        if (!latestRef.current.disabled) {
          latestRef.current.onSeekEnd?.(finalMs);
        }
      };

      const onPointerMove = (ev: PointerEvent) => {
        if (!draggingRef.current) return;
        if (activePointerIdRef.current !== null && ev.pointerId !== activePointerIdRef.current) {
          return;
        }
        if (latestRef.current.disabled) {
          finishDrag();
          return;
        }
        const ms = clientXToMs(ev.clientX);
        lastDragMsRef.current = ms;
        latestRef.current.onSeekMs(ms, { dragging: true });
      };

      const onMouseMove = (ev: MouseEvent) => {
        if (!draggingRef.current || pointerActiveRef.current) return;
        if (latestRef.current.disabled) {
          finishDrag();
          return;
        }
        const ms = clientXToMs(ev.clientX);
        lastDragMsRef.current = ms;
        latestRef.current.onSeekMs(ms, { dragging: true });
      };

      const onPointerUp = (ev: PointerEvent) => finishDrag(ev);
      const onMouseUp = (ev: MouseEvent) => {
        if (pointerActiveRef.current) return;
        finishDrag(ev);
      };

      if (viaPointer) {
        window.addEventListener("pointermove", onPointerMove);
        window.addEventListener("pointerup", onPointerUp);
        window.addEventListener("pointercancel", onPointerUp);
        dragCleanupRef.current = () => {
          window.removeEventListener("pointermove", onPointerMove);
          window.removeEventListener("pointerup", onPointerUp);
          window.removeEventListener("pointercancel", onPointerUp);
        };
      } else {
        window.addEventListener("mousemove", onMouseMove);
        window.addEventListener("mouseup", onMouseUp);
        dragCleanupRef.current = () => {
          window.removeEventListener("mousemove", onMouseMove);
          window.removeEventListener("mouseup", onMouseUp);
        };
      }
    },
    [clientXToMs, stopActiveDragListeners],
  );

  const handlePointerDown = (ev: React.PointerEvent<HTMLDivElement>) => {
    if (disabled || ev.button !== 0) return;
    if (typeof ev.currentTarget.setPointerCapture === "function") {
      try {
        ev.currentTarget.setPointerCapture(ev.pointerId);
      } catch {
        /* ignore synthetic events without active pointerId */
      }
    }
    beginDrag(ev.clientX, true, ev.pointerId);
  };

  const handleMouseDown = (ev: React.MouseEvent<HTMLDivElement>) => {
    if (disabled || ev.button !== 0 || pointerActiveRef.current) return;
    beginDrag(ev.clientX, false, null);
  };

  const handleKeyDown = (ev: React.KeyboardEvent<HTMLDivElement>) => {
    if (disabled) return;
    const fineStepMs = Math.max(500, Math.round(safeTotalMs / 20));
    const coarseStepMs = Math.max(1000, Math.round(safeTotalMs / 5));

    if (ev.key === "ArrowRight" || ev.key === "ArrowUp") {
      ev.preventDefault();
      ev.stopPropagation();
      if (!ev.shiftKey && cues.length > 1 && safeActiveIdx >= 0 && safeActiveIdx < cues.length - 1) {
        const nextIdx = safeActiveIdx + 1;
        if (onSeekCue) onSeekCue(nextIdx);
        else onSeekMs(cues[nextIdx].startMs);
      } else {
        onSeekMs(Math.min(safeTotalMs, clampedElapsedMs + fineStepMs));
      }
      return;
    }

    if (ev.key === "ArrowLeft" || ev.key === "ArrowDown") {
      ev.preventDefault();
      ev.stopPropagation();
      if (!ev.shiftKey && cues.length > 1 && safeActiveIdx > 0) {
        const prevIdx = safeActiveIdx - 1;
        if (onSeekCue) onSeekCue(prevIdx);
        else onSeekMs(cues[prevIdx].startMs);
      } else {
        onSeekMs(Math.max(0, clampedElapsedMs - fineStepMs));
      }
      return;
    }

    if (ev.key === "Home") {
      ev.preventDefault();
      ev.stopPropagation();
      if (onSeekCue && cues.length > 0) onSeekCue(0);
      else onSeekMs(0);
      return;
    }

    if (ev.key === "End") {
      ev.preventDefault();
      ev.stopPropagation();
      onSeekMs(safeTotalMs);
      return;
    }

    if (ev.key === "PageUp") {
      ev.preventDefault();
      ev.stopPropagation();
      onSeekMs(Math.min(safeTotalMs, clampedElapsedMs + coarseStepMs));
      return;
    }

    if (ev.key === "PageDown") {
      ev.preventDefault();
      ev.stopPropagation();
      onSeekMs(Math.max(0, clampedElapsedMs - coarseStepMs));
    }
  };

  const formattedElapsed = formatCueTimeMs(clampedElapsedMs);
  const formattedTotal = formatCueTimeMs(safeTotalMs);

  const ariaValueText = useMemo(() => {
    if (activeCue && cues.length > 1) {
      return t("whiteboard.scrubberValueTextWithCue", {
        elapsed: formattedElapsed,
        total: formattedTotal,
        step: safeActiveIdx + 1,
        count: cues.length,
        label: conciseCueLabel(activeCue.label, safeActiveIdx),
        defaultValue: "{{elapsed}} of {{total}}, step {{step}} of {{count}}: {{label}}",
      });
    }
    return t("whiteboard.scrubberValueText", {
      elapsed: formattedElapsed,
      total: formattedTotal,
      defaultValue: "{{elapsed}} of {{total}}",
    });
  }, [activeCue, cues.length, formattedElapsed, formattedTotal, safeActiveIdx, t]);

  const showChapterPills = cues.length > 1;

  return (
    <div
      data-testid="wb-chapter-scrubber-bar"
      className="flex min-w-0 flex-1 flex-col gap-1"
    >
      <div className="flex min-w-0 items-center gap-2">
        <div
          ref={trackRef}
          role="slider"
          tabIndex={disabled ? -1 : 0}
          data-testid="wb-chapter-scrubber"
          data-dragging={dragging ? "true" : "false"}
          aria-label={t("whiteboard.chapterTimelineAria", {
            defaultValue: "Lecture chapter timeline",
          })}
          aria-valuemin={0}
          aria-valuemax={safeTotalMs}
          aria-valuenow={clampedElapsedMs}
          aria-valuetext={ariaValueText}
          aria-disabled={disabled || undefined}
          onPointerDown={handlePointerDown}
          onMouseDown={handleMouseDown}
          onKeyDown={handleKeyDown}
          style={{ touchAction: "pan-y" }}
          className="group relative flex min-h-[24px] flex-1 cursor-pointer items-center select-none rounded-full focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)]"
        >
          <div className="relative h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]">
            <div
              data-testid="wb-chapter-scrubber-fill"
              className={`h-full rounded-full bg-[var(--primary)] ${
                dragging ? "" : "transition-[width] duration-150"
              }`}
              style={{ width: `${progressPct}%` }}
            />
            {showChapterPills
              ? cues.slice(1).map((cue, idx) => {
                  const leftPct = Math.min(99, Math.max(1, (cue.startMs / safeTotalMs) * 100));
                  return (
                    <span
                      key={cue.cueId || idx}
                      aria-hidden="true"
                      className="pointer-events-none absolute top-0 h-full w-0.5 bg-[var(--background)]"
                      style={{ left: `${leftPct}%` }}
                    />
                  );
                })
              : null}
          </div>
          <span
            aria-hidden="true"
            className="pointer-events-none absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-[var(--background)] bg-[var(--primary)] transition-transform group-hover:scale-110"
            style={{ left: `${progressPct}%` }}
          />
        </div>

        <span
          data-testid="wb-chapter-time-readout"
          className="wb-mono-num shrink-0 text-[12px] text-[var(--muted-foreground)]"
        >
          {t("whiteboard.chapterTimeReadout", {
            elapsed: formattedElapsed,
            total: formattedTotal,
            defaultValue: "{{elapsed}} / {{total}}",
          })}
        </span>
      </div>

      {showChapterPills ? (
        <div
          role="group"
          ref={cueList}
          data-testid="wb-chapter-cue-list"
          aria-label={t("whiteboard.chapterAnchorsAria", {
            defaultValue: "Step chapter markers",
          })}
          className="flex min-w-0 items-center gap-1 overflow-x-auto py-0.5"
        >
          {cues.map((cue, idx) => {
            const isActive = idx === safeActiveIdx;
            const shortLabel = conciseCueLabel(cue.label, idx);
            return (
              <button
                key={cue.cueId || idx}
                type="button"
                disabled={disabled}
                data-testid={`wb-chapter-cue-${idx}`}
                aria-current={isActive ? "step" : undefined}
                aria-label={t("whiteboard.jumpToStepAria", {
                  step: idx + 1,
                  label: shortLabel,
                  defaultValue: "Jump to step {{step}}: {{label}}",
                })}
                onClick={() => {
                  if (onSeekCue) onSeekCue(idx);
                  else onSeekMs(cue.startMs);
                }}
                className={`inline-flex min-w-[54px] max-w-[168px] items-center gap-1 rounded-full border px-2 py-0.5 text-[12px] leading-[18px] transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--primary)] ${
                  isActive
                    ? "border-[var(--primary)] bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                    : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                }`}
              >
                <span className="wb-mono-num shrink-0 font-semibold">{idx + 1}</span>
                <span className="truncate">{shortLabel}</span>
              </button>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}

export default ChapterScrubberBar;
