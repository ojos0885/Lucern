"use client";

import { lazy } from "react";

const load = () =>
  import("./InlineMathText").then(({ InlineMathText }) => ({ default: InlineMathText }));

// Let each caller suspend the entire panel or list so formulas never flash as source.
export const LazyInlineMathText = lazy(load);

export function preloadInlineMathText() {
  // Hover and focus are speculative. A failed warm-up must not block a later open.
  void load().catch(() => undefined);
}
