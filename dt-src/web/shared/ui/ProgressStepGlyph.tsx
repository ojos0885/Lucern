"use client";

import type { ProgressStepStatus } from "./progress-checklist-types";
import { cn } from "./styles";

/**
 * Fixed 16x16px geometric 7-state glyph for Lucern's Live Progress Checklist.
 *
 * Every status carries a distinct geometric shape so status never relies on
 * color alone, and locks into an identical 16x16px box so transitions cause
 * zero horizontal or vertical layout shift.
 */
export function ProgressStepGlyph({
  status,
  className,
}: {
  status: ProgressStepStatus;
  className?: string;
}) {
  const slotClass = cn(
    "inline-flex size-4 shrink-0 items-center justify-center mt-[2px]",
    className,
  );

  if (status === "in_progress") {
    return (
      <span className={slotClass} aria-hidden="true">
        <svg viewBox="0 0 16 16" className="size-3.5 fill-[var(--primary)]">
          <circle cx="5" cy="5" r="1.7" className="dt-checklist__dot dt-checklist__dot--1" />
          <circle cx="11" cy="5" r="1.7" className="dt-checklist__dot dt-checklist__dot--2" />
          <circle cx="11" cy="11" r="1.7" className="dt-checklist__dot dt-checklist__dot--4" />
          <circle cx="5" cy="11" r="1.7" className="dt-checklist__dot dt-checklist__dot--3" />
        </svg>
      </span>
    );
  }

  if (status === "done") {
    return (
      <span className={slotClass} aria-hidden="true">
        <svg
          viewBox="0 0 16 16"
          fill="none"
          className="size-3.5 stroke-[var(--muted-foreground)]"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <circle cx="8" cy="8" r="6" />
          <path d="M5.5 8.1 7.2 9.8 10.6 6.3" />
        </svg>
      </span>
    );
  }

  if (status === "skipped") {
    return (
      <span className={slotClass} aria-hidden="true">
        <svg
          viewBox="0 0 16 16"
          fill="none"
          className="size-3.5 stroke-[var(--muted-foreground)]"
          strokeWidth="1.5"
          strokeLinecap="round"
        >
          <circle cx="8" cy="8" r="6" />
          <path d="M5.5 8h5" />
        </svg>
      </span>
    );
  }

  if (status === "paused") {
    return (
      <span className={slotClass} aria-hidden="true">
        <svg
          viewBox="0 0 16 16"
          fill="none"
          className="size-3.5 stroke-[var(--warning)]"
          strokeWidth="1.5"
          strokeLinecap="round"
        >
          <circle cx="8" cy="8" r="6" />
          <path d="M6.4 5.7v4.6M9.6 5.7v4.6" />
        </svg>
      </span>
    );
  }

  if (status === "waiting_approval") {
    return (
      <span className={slotClass} aria-hidden="true">
        <svg viewBox="0 0 16 16" fill="none" className="size-3.5">
          <circle
            cx="8"
            cy="8"
            r="6"
            className="stroke-[var(--warning)]"
            strokeWidth="1.5"
            strokeDasharray="2.4 2.2"
          />
          <circle cx="8" cy="8" r="1.8" className="fill-[var(--warning)]" />
        </svg>
      </span>
    );
  }

  if (status === "failed") {
    return (
      <span className={slotClass} aria-hidden="true">
        <svg
          viewBox="0 0 16 16"
          fill="none"
          className="size-3.5 stroke-[var(--danger-text)]"
          strokeWidth="1.5"
          strokeLinecap="round"
        >
          <circle cx="8" cy="8" r="6" />
          <path d="M5.8 5.8 10.2 10.2M10.2 5.8 5.8 10.2" />
        </svg>
      </span>
    );
  }

  // pending
  return (
    <span className={slotClass} aria-hidden="true">
      <svg
        viewBox="0 0 16 16"
        fill="none"
        className="size-3.5 stroke-[var(--muted-foreground)]"
        strokeWidth="1.4"
      >
        <circle cx="8" cy="8" r="5.8" />
      </svg>
    </span>
  );
}
