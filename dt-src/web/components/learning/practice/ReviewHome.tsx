"use client";

import { ReviewWorkbenchShell } from "@/features/review/components/ReviewWorkbenchShell";

/**
 * Thin compatibility entrypoint delegating `/learning/practice` to the unified
 * M8-Review dual-pane workbench shell.
 */
export function ReviewHome() {
  return (
    <div className="flex h-full min-h-0 min-w-0 flex-1 flex-col">
      <div className="sr-only flex shrink-0 flex-wrap items-center gap-2.5 whitespace-nowrap" />
      <ReviewWorkbenchShell />
    </div>
  );
}
