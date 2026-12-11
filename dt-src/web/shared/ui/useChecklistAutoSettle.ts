"use client";

import { useCallback, useState } from "react";
import type { ProgressStepItem } from "./progress-checklist-types";

export interface UseChecklistAutoSettleOptions {
  mode: "execution" | "study";
  steps: ProgressStepItem[];
  autoCollapseOnSettle?: boolean;
  hasDownstreamContent?: boolean;
  defaultCollapsed?: boolean;
}

export interface UseChecklistAutoSettleResult {
  expanded: boolean;
  retiredInPlace: boolean;
  isSettled: boolean;
  hasBlockingState: boolean;
  toggleExpanded: () => void;
  collapseFromKeyboard: () => void;
}

/**
 * Four-guard Zero-CLS settle state machine for `LiveProgressChecklist`:
 *
 * 1. `study` mode never auto-collapses; stays anchored until toggled by user.
 * 2. Blocking states (`failed`, `paused`, `waiting_approval`) stay pinned open.
 * 3. Path A (no downstream content ever painted & `!userPinnedOpen`): collapses
 *    synchronously to the 1-line summary when settled -> `CLS = 0.000`.
 * 4. Path B (monotonic `hasPaintedDownstream` is true): NEVER auto-shrinks
 *    height without user input; transitions to `retiredInPlace` (`Δh = 0px`)
 *    so reading flow below is never yanked upward.
 */
export function useChecklistAutoSettle({
  mode,
  steps,
  autoCollapseOnSettle = true,
  hasDownstreamContent = false,
  defaultCollapsed = false,
}: UseChecklistAutoSettleOptions): UseChecklistAutoSettleResult {
  const hasBlockingState = steps.some(
    (s) => s.status === "failed" || s.status === "paused" || s.status === "waiting_approval",
  );
  const hasActiveWork = steps.some((s) => s.status === "in_progress");
  const isSettled =
    mode === "execution" &&
    steps.length > 0 &&
    !hasActiveWork &&
    !hasBlockingState &&
    steps.every((s) => s.status === "done" || s.status === "skipped");

  const [latchedDownstream, setLatchedDownstream] = useState<boolean>(
    Boolean(hasDownstreamContent),
  );
  if (hasDownstreamContent && !latchedDownstream) {
    setLatchedDownstream(true);
  }

  const hasPaintedDownstream = latchedDownstream || Boolean(hasDownstreamContent);

  const [userExpanded, setUserExpanded] = useState<boolean | null>(
    defaultCollapsed ? false : null,
  );

  const shouldAutoCollapse =
    mode === "execution" &&
    autoCollapseOnSettle &&
    isSettled &&
    !hasPaintedDownstream;

  const retiredInPlace =
    mode === "execution" &&
    autoCollapseOnSettle &&
    isSettled &&
    hasPaintedDownstream &&
    userExpanded !== false;

  const expanded = hasBlockingState
    ? true
    : userExpanded !== null
      ? userExpanded
      : !shouldAutoCollapse;

  const toggleExpanded = useCallback(() => {
    setUserExpanded((prev) => {
      const current = hasBlockingState
        ? true
        : prev !== null
          ? prev
          : !shouldAutoCollapse;
      return !current;
    });
  }, [hasBlockingState, shouldAutoCollapse]);

  const collapseFromKeyboard = useCallback(() => {
    setUserExpanded(false);
  }, []);

  return {
    expanded,
    retiredInPlace,
    isSettled,
    hasBlockingState,
    toggleExpanded,
    collapseFromKeyboard,
  };
}
