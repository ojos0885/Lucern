"use client";

import type { ReactNode } from "react";

import { FoldCaret } from "./ActivityFold";
import { ActivityOrb, type OrbState } from "./ActivityOrb";

/**
 * The header above a stack of activity rows: an orb, what is happening, and
 * how long it has been happening.
 *
 * The orb is the only place a *cloud* of dots appears; every row below shows
 * a single one. That contrast is what carries the hierarchy, which is why the
 * stack needs neither an indent nor a rule to belong to this line.
 *
 * Doubles as the stack's disclosure control when `expandable`, and then ends
 * in a caret. Once a settled turn folds its whole working-out behind this one
 * line, the caret is the only thing saying that working-out still exists —
 * without it the process reads as discarded rather than put away. It is kept
 * at the weight of the metadata beside it so the line still reads as a status
 * first and a control second.
 */
export function ActivityHeader({
  orb,
  orbSpeed = 1,
  label,
  duration,
  summary,
  settled = false,
  expandable = false,
  expanded = false,
  onToggle,
  showOrb = true,
  mark,
  lead,
  className = "",
}: {
  /** Which orb animation names the current phase. */
  orb: OrbState;
  /** Below 1 for a resting phase — see the `responded` case in chat. */
  orbSpeed?: number;
  label: ReactNode;
  /** Elapsed time, already formatted. */
  duration?: string | null;
  /**
   * What the stack below holds ("2 tool calls"). Shown in both states: closed
   * it is the reason to open, and open it is still the count — a line that
   * changes its own shape depending on a disclosure reads as two different
   * lines rather than one thing being revealed.
   */
  summary?: ReactNode;
  /** Stop the live activity treatment: the work is over. */
  settled?: boolean;
  expandable?: boolean;
  expanded?: boolean;
  onToggle?: () => void;
  /** Hide the orb where an avatar already signals who is working. */
  showOrb?: boolean;
  /** Stands in for the orb: someone else's mark when someone else works. */
  mark?: ReactNode;
  /** Read before the label and held still while it breathes — a name. */
  lead?: ReactNode;
  className?: string;
}) {
  const textColor = settled
    ? "text-[var(--muted-foreground)]"
    : "text-[var(--foreground)]";

  const inner = (
    <>
      {mark ?? (showOrb ? <ActivityOrb state={orb} speed={orbSpeed} /> : null)}
      {lead}
      <span className="min-w-0 break-words">{label}</span>
      {duration ? (
        <span className="shrink-0 text-[length:var(--dt-text-body-sm)] font-medium tabular-nums text-[var(--muted-foreground)]">
          · {duration}
        </span>
      ) : null}
      {summary ? (
        <span className="text-[length:var(--dt-text-body-sm)] font-medium text-[var(--muted-foreground)]">
          · {summary}
        </span>
      ) : null}
      {expandable ? <FoldCaret open={expanded} /> : null}
    </>
  );

  const shared = `flex flex-wrap items-center gap-x-2.5 gap-y-1 text-sm font-semibold leading-normal ${textColor} ${className}`;

  // Only the phase is live. Keeping the clock outside this region prevents
  // every elapsed-second update from interrupting the screen reader.
  const announcement = (
    <span role="status" aria-live="polite" aria-atomic="true" className="sr-only">
      {label}
    </span>
  );

  if (expandable) {
    return (
      <>
        {announcement}
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={expanded}
          className={`group/act min-h-9 w-full text-left transition-colors duration-short hover:text-[var(--foreground)] ${shared}`}
        >
          {inner}
        </button>
      </>
    );
  }

  return (
    <>
      {announcement}
      <div className={shared}>{inner}</div>
    </>
  );
}
