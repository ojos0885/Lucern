"use client";

import type { AnnotationColor, AnnotationItem, NormalisedRect } from "@/lib/reading-api";
import type { AmberAnchorItem } from "@/lib/reading-amber-anchors";
import type { ReaderTheme } from "@/lib/reading-display-preferences";
import { SEMANTIC_COLOR_RGB } from "@/lib/reading-semantic-colors";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";

/** Ink for each palette colour, tuned to stay readable over black-on-white text. */
const COLOR_INK: Record<string, string> = SEMANTIC_COLOR_RGB;

function ink(color: string): string {
  return COLOR_INK[color] ?? COLOR_INK.yellow;
}

export interface AnnotationLayerProps {
  annotations: AnnotationItem[];
  amberAnchors?: AmberAnchorItem[];
  pulsingAmberAnchorId?: string | null;
  highlightedAnnotationId?: string | null;
  flashRects?: NormalisedRect[];
  /** Matching pass that produced `flashRects`; surfaced as a data attribute. */
  flashMode?: string;
  /** Semantic color synced with Concept Map / Knowledge Sheet node clicks. */
  flashColor?: AnnotationColor;
  /** Play a same-color pulse animation on arrival from a mind-map node. */
  flashPulse?: boolean;
  readerTheme?: ReaderTheme;
  resonant?: boolean;
  onAnnotationClick?: (annotation: AnnotationItem) => void;
  onAmberAnchorClick?: (anchor: AmberAnchorItem) => void;
}

/**
 * Overlay that paints stored marks over one rendered unit.
 *
 * Positioned entirely in percentages from the annotation's normalised rects, so
 * it needs no measurement and stays correct through zoom and pane resizing.
 *
 * Light / warm-paper themes force `mix-blend-mode: multiply` so highlights behave
 * like translucent ink beneath crisp black text (never washing out letters).
 * Night theme and adaptive dark-ink PDFs automatically switch to soft low-opacity
 * `mix-blend-screen` highlights so bright text over inverted dark pages stays
 * high-contrast and legible.
 *
 * The layer itself is click-through (`pointer-events-none`); only the marks take
 * clicks, so highlighting never blocks text selection on the layer beneath.
 */
export function AnnotationLayer({
  annotations,
  amberAnchors = [],
  pulsingAmberAnchorId = null,
  highlightedAnnotationId,
  flashRects,
  flashMode,
  flashColor,
  flashPulse = false,
  readerTheme = "auto",
  resonant = false,
  onAnnotationClick,
  onAmberAnchorClick,
}: AnnotationLayerProps) {
  const { t } = useTranslation();
  const isNightTheme = readerTheme === "night";
  // Light & warm-paper sepia (and default white-paper PDFs in auto theme) enforce mix-blend-multiply
  // so highlights sit beneath dark ink without washing out text; night theme & adaptive dark-ink PDFs
  // automatically switch to soft low-opacity mix-blend-screen to keep bright text crisp over dark pages.
  const blendClass = isNightTheme
    ? "mix-blend-screen forced-colors:mix-blend-normal"
    : readerTheme === "auto"
      ? "mix-blend-multiply [[data-pdf-ink=adaptive][data-theme-mode=dark]_&]:mix-blend-screen [[data-pdf-ink=adaptive][data-theme-mode=dark]_&]:opacity-60 [[data-pdf-ink=adaptive].dark_&]:mix-blend-screen [[data-pdf-ink=adaptive].dark_&]:opacity-60 forced-colors:mix-blend-normal"
      : "mix-blend-multiply forced-colors:mix-blend-normal";
  const highlightAlpha = (isFocused: boolean) =>
    isNightTheme
      ? isFocused
        ? 0.34
        : 0.22
      : isFocused
        ? 0.58
        : 0.4;
  return (
    <div
      className="pointer-events-none absolute inset-0"
      data-reader-theme={readerTheme}
      data-layer-blend={isNightTheme ? "screen-soft" : "multiply"}
    >
      {annotations.filter((annotation) => !annotation.resolution || annotation.resolution === "resolved").map((annotation) =>
        annotation.rects.map((rect, index) => {
          const [x0, y0, x1, y1] = rect;
          const isFocused =
            annotation.annotation_id === highlightedAnnotationId;
          const isResonant = resonant && annotation.kind === "citation";
          const isUnderline = annotation.kind === "underline";
          const label =
            annotation.note ||
            annotation.quote ||
            t(
              annotation.kind === "citation"
                ? "Citation"
                : isUnderline
                  ? "Underline"
                  : "Highlight",
            );
          return (
            <span
              key={`${annotation.annotation_id}-${index}`}
              data-highlight-blend={isUnderline ? "underline" : isNightTheme ? "screen-soft" : "multiply"}
              className={[
                "pointer-events-auto absolute cursor-pointer transition-[background-color,box-shadow,border-color] duration-150 [&>span]:h-full [&>span]:w-full [&>span>button]:h-full [&>span>button]:w-full",
                isUnderline ? "" : blendClass,
                isResonant ? "dt-citation-resonance" : "",
              ]
                .filter(Boolean)
                .join(" ")}
              style={{
                left: `${x0 * 100}%`,
                top: `${y0 * 100}%`,
                width: `${Math.max(0, x1 - x0) * 100}%`,
                height: `${Math.max(0, y1 - y0) * 100}%`,
                background: isUnderline
                  ? isFocused
                    ? `rgb(${ink(annotation.color)} / 0.16)`
                    : undefined
                  : `rgb(${ink(annotation.color)} / ${highlightAlpha(isFocused)})`,
                borderBottom: isUnderline
                  ? `${isFocused ? "2.5px" : "2px"} solid ${
                      isFocused ? "var(--primary)" : `rgb(${ink(annotation.color)})`
                    }`
                  : undefined,
                boxShadow:
                  !isUnderline && isFocused
                    ? "inset 0 -2px 0 var(--primary)"
                    : undefined,
                borderRadius: isUnderline ? 2 : 2,
              }}
            >
              <Tooltip label={annotation.author === "user" ? `${label} · ${t("Click to manage this mark")}` : label}>
                <button
                  type="button"
                  data-reader-annotation={annotation.annotation_id}
                  aria-label={label}
                  onClick={() => onAnnotationClick?.(annotation)}
                  className="block cursor-pointer"
                >
                  {annotation.author === "assistant" && index === 0 && (
                    <span
                      aria-hidden
                      className="absolute -top-1 -right-1 h-1.5 w-1.5 rounded-full bg-[var(--primary)] shadow-sm"
                    />
                  )}
                </button>
              </Tooltip>
            </span>
          );
        }),
      )}
      {amberAnchors.map((anchor) =>
        anchor.rects.map((rect, index) => {
          const [x0, y0, x1, y1] = rect;
          const isPulsing = anchor.anchorId === pulsingAmberAnchorId;
          const label =
            anchor.question ||
            anchor.quote ||
            t("readingSpeed.anchor.tooltip", { page: anchor.locator });
          return (
            <span
              key={`amber-${anchor.anchorId}-${index}`}
              data-amber-anchor={anchor.anchorId}
              data-amber-pulsing={isPulsing ? "true" : undefined}
              className={[
                "pointer-events-auto absolute rounded-[2px] transition-opacity duration-[var(--dt-duration-medium)] motion-reduce:transition-none",
                blendClass,
                isPulsing ? "animate-pulse motion-reduce:animate-none" : "",
              ]
                .filter(Boolean)
                .join(" ")}
              style={{
                left: `${x0 * 100}%`,
                top: `${y0 * 100}%`,
                width: `${Math.max(0, x1 - x0) * 100}%`,
                height: `${Math.max(0, y1 - y0) * 100}%`,
                background: isPulsing
                  ? isNightTheme
                    ? "color-mix(in oklab, var(--warning) 28%, transparent)"
                    : "color-mix(in oklab, var(--warning) 42%, transparent)"
                  : isNightTheme
                    ? "color-mix(in oklab, var(--warning) 18%, transparent)"
                    : "color-mix(in oklab, var(--warning) 24%, transparent)",
                borderBottom:
                  "1.5px solid color-mix(in oklab, var(--dt-bridge-ochre) 65%, transparent)",
                boxShadow: isPulsing
                  ? "0 0 0 2px color-mix(in oklab, var(--warning) 55%, transparent)"
                  : undefined,
              }}
            >
              <Tooltip label={label}>
                <button
                  type="button"
                  data-testid={`amber-anchor-mark-${anchor.anchorId}`}
                  aria-label={label}
                  onClick={() => onAmberAnchorClick?.(anchor)}
                  className="block h-full w-full cursor-pointer"
                />
              </Tooltip>
            </span>
          );
        }),
      )}
      {(flashRects ?? []).map((rect, index) => {
        const [x0, y0, x1, y1] = rect;
        const semanticRgb = flashColor ? ink(flashColor) : null;
        return (
          <span
            key={`flash-${index}`}
            aria-hidden
            data-dt-flash-mode={flashMode ?? "quote"}
            data-dt-resonance={resonant ? "true" : undefined}
            data-semantic-color={flashColor ?? undefined}
            data-semantic-pulse={flashColor && flashPulse ? "true" : undefined}
            className={`dt-reader-flash absolute rounded-[2px] ${blendClass} ${
              flashColor && flashPulse ? "dt-semantic-pulse" : ""
            }`}
            style={{
              left: `${x0 * 100}%`,
              top: `${y0 * 100}%`,
              width: `${Math.max(0, x1 - x0) * 100}%`,
              height: `${Math.max(0, y1 - y0) * 100}%`,
              ...(semanticRgb
                ? ({
                    "--dt-semantic-rgb": semanticRgb,
                    backgroundColor: `rgb(${semanticRgb} / ${isNightTheme ? 0.24 : 0.44})`,
                    border: `1.5px solid rgb(${semanticRgb} / ${isNightTheme ? 0.72 : 0.92})`,
                  } as React.CSSProperties)
                : {}),
            }}
          />
        );
      })}
    </div>
  );
}
