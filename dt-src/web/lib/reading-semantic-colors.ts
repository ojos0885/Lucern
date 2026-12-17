/**
 * Flashka-style three-way semantic color bridge:
 * ReadingConceptMapModal <-> KnowledgeSheetPageRenderer <-> PDF AnnotationLayer.
 *
 * Uses the exact same 5 annotation ink triplets (`yellow`, `green`, `blue`,
 * `pink`, `purple`) so clicking a concept node jumps to the active PDF viewport
 * and pulses the source anchor in the exact same semantic color.
 */

import type { AnnotationColor, AnnotationItem } from "@/lib/reading-api";

export const SEMANTIC_COLOR_RGB: Record<AnnotationColor, string> = {
  yellow: "250 220 90",
  green: "140 219 148",
  blue: "122 192 250",
  pink: "250 161 199",
  purple: "199 174 250",
};

const VALID_COLOR_SET = new Set<string>(Object.keys(SEMANTIC_COLOR_RGB));

export function isAnnotationColor(value: string | null | undefined): value is AnnotationColor {
  return Boolean(value && VALID_COLOR_SET.has(value));
}

export function dominantAnnotationColorForPage(
  annotations: readonly Pick<AnnotationItem, "locator" | "color">[] | undefined,
  locator: number,
): AnnotationColor | null {
  if (!annotations?.length || locator < 1) return null;
  const counts = new Map<AnnotationColor, number>();
  for (const item of annotations) {
    if (item.locator !== locator) continue;
    if (!isAnnotationColor(item.color)) continue;
    counts.set(item.color, (counts.get(item.color) ?? 0) + 1);
  }
  let best: AnnotationColor | null = null;
  let bestCount = 0;
  for (const [color, count] of counts.entries()) {
    if (count > bestCount) {
      best = color;
      bestCount = count;
    }
  }
  return best;
}

export function resolveNodeSemanticColor(input: {
  heatTier?: "critical" | "warning" | "mastered" | "unreviewed" | null;
  nodeTier?: string | null;
  dominantAnnotationColor?: string | null;
  hasMistakes?: boolean;
}): AnnotationColor {
  const { heatTier, nodeTier, dominantAnnotationColor, hasMistakes } = input;
  if (heatTier === "critical") return "pink";
  if (heatTier === "warning") return "yellow";
  if (heatTier === "mastered") return "green";
  if (isAnnotationColor(dominantAnnotationColor)) return dominantAnnotationColor;
  if (hasMistakes) return "pink";

  switch (nodeTier) {
    case "redline":
      return "pink";
    case "axiom":
    case "law":
      return "yellow";
    case "example":
      return "green";
    case "corollary":
    case "milestone":
    case "species":
      return "purple";
    default:
      return "blue";
  }
}

export function semanticColorAccentStyle(color: AnnotationColor): {
  borderColor: string;
  backgroundColor: string;
  dotColor: string;
  chipBorder: string;
  chipBackground: string;
} {
  const rgb = SEMANTIC_COLOR_RGB[color] ?? SEMANTIC_COLOR_RGB.blue;
  return {
    borderColor: `rgb(${rgb} / 0.72)`,
    backgroundColor: `rgb(${rgb} / 0.12)`,
    dotColor: `rgb(${rgb})`,
    chipBorder: `rgb(${rgb} / 0.65)`,
    chipBackground: `rgb(${rgb} / 0.2)`,
  };
}

export const READING_SEMANTIC_JUMP_EVENT = "dt:reading-semantic-jump";

export interface ReadingSemanticJumpDetail {
  materialId?: string;
  locator: number;
  color: AnnotationColor;
  quote?: string;
  bboxNorm?: [number, number, number, number] | null;
}

/**
 * Announces the semantic ink color of a Concept Map / Knowledge Sheet node
 * click so the active PDF viewport pulses the destination anchor in the exact
 * same color without breaking existing `onJumpToLocator` arity contracts.
 */
export function emitSemanticJumpColor(detail: ReadingSemanticJumpDetail): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent<ReadingSemanticJumpDetail>(READING_SEMANTIC_JUMP_EVENT, {
      detail,
    }),
  );
}
