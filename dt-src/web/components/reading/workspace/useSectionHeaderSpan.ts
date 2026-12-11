"use client";

import { useEffect, useState } from "react";

import { getMaterialSectionSpan, type MaterialDetail } from "@/lib/reading-api";
import type { SearchScopeRange } from "@/lib/search-scope";

/**
 * The page span of the section a page sits in, for 「仅本节」.
 *
 * The workspace knows the outline, but a book can ship without one — the MIT
 * Strang calculus PDF carries two cover entries — while still printing its
 * section title in the running header. The server reads that header; this hook
 * asks it for the current page and caches the last answer per page inside the
 * component's lifetime.
 *
 * Returns null while the answer is unknown (no header, front matter, still
 * loading). Callers fall back to a narrower range rather than widening it.
 */
export function useSectionHeaderSpan(
  material: MaterialDetail | null,
  locator: number,
): SearchScopeRange | null {
  const [result, setResult] = useState<{
    materialId: string;
    locator: number;
    span: SearchScopeRange | null;
  } | null>(null);
  const materialId = material?.material_id;
  const addressable = Boolean(materialId) && material?.unit === "page" && locator >= 1;

  useEffect(() => {
    if (!materialId || !addressable) return;
    // Debounced: page turns arrive faster than the header walk, and the answer
    // only matters when the learner actually asks something.
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void getMaterialSectionSpan(materialId, locator, controller.signal)
        .then((found) => {
          if (!controller.signal.aborted) {
            setResult({
              materialId,
              locator,
              span: found ? { pageFrom: found.start, pageTo: found.end } : null,
            });
          }
        })
        .catch(() => {
          if (!controller.signal.aborted) setResult({ materialId, locator, span: null });
        });
    }, 350);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [materialId, addressable, locator]);

  // A prior page's span is never evidence about the newly visible page.
  return addressable && result && result.materialId === materialId && result.locator === locator
    ? result.span
    : null;
}
