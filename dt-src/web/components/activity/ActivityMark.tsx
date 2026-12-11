"use client";

import type { ActivityState } from "./types";

/** The ring's diameter as a fraction of the box — matched to `SessionAvatar`. */
const RING_RATIO = 0.58;

/**
 * The resting form: one circle, hollow or filled.
 *
 * SVG rather than a CSS-bordered box. A 1px CSS border is two device pixels
 * on a retina screen and cannot go thinner, which on a 7px circle is a heavy
 * outline; an SVG stroke scales with the viewBox and can stay hairline.
 */
function SettledRing({
  size,
  state,
  tone,
}: {
  size: number;
  state: ActivityState;
  tone: MarkTone;
}) {
  // Solid and primary for work that produced something, hollow and grey for
  // work that has not started. Same element, same diameter — only the fill
  // and the hue change, so moving between them animates rather than
  // flickering one shape out for another of the same size.
  const done = state !== "error" && state !== "awaiting";
  const filled = state === "error" || (done && tone === "accent");
  const ink =
    state === "error"
      ? "text-[var(--danger-text)] opacity-100"
      : state === "awaiting"
        ? "text-[var(--warning)] opacity-100"
        : tone === "accent"
          ? "text-[var(--primary)] opacity-100"
          : "text-[var(--muted-foreground)] opacity-45 group-hover/mark:opacity-75";
  return (
    <svg
      viewBox="0 0 12 12"
      width={size}
      height={size}
      className={`transition-[color,opacity] duration-300 ease-out ${ink}`}
    >
      <circle
        cx="6"
        cy="6"
        r="5.1"
        stroke="currentColor"
        strokeWidth="1.25"
        className={`transition-[fill] duration-300 ease-out ${
          filled ? "fill-current" : "fill-transparent"
        }`}
      />
    </svg>
  );
}

/**
 * Which settled mark a finished row gets.
 *
 * `muted` is the default: a hollow grey ring for work that has not happened.
 * `accent` is for work that finished *and left something behind* — a written
 * chapter, a delivered answer — which a reader scans for and which a grey
 * ring cannot distinguish from "not started yet".
 */
export type MarkTone = "muted" | "accent";

export function ActivityMark({
  state,
  size = 12,
  tone = "muted",
  className = "",
}: {
  state: ActivityState;
  size?: number;
  tone?: MarkTone;
  className?: string;
}) {
  const running = state === "running";
  return (
    <span
      className={`group/mark relative inline-flex shrink-0 items-center justify-center ${className}`}
      style={{ width: size, height: size }}
      aria-hidden
    >
      {running ? (
        <svg viewBox="0 0 16 16" className="size-full fill-[var(--primary)]">
          <circle cx="5" cy="5" r="1.8" className="dt-checklist__dot dt-checklist__dot--1" />
          <circle cx="11" cy="5" r="1.8" className="dt-checklist__dot dt-checklist__dot--2" />
          <circle cx="11" cy="11" r="1.8" className="dt-checklist__dot dt-checklist__dot--4" />
          <circle cx="5" cy="11" r="1.8" className="dt-checklist__dot dt-checklist__dot--3" />
        </svg>
      ) : (
        <SettledRing
          size={Math.round(size * RING_RATIO)}
          state={state}
          tone={tone}
        />
      )}
    </span>
  );
}
