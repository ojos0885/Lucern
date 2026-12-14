import type { TooltipAlign, TooltipSide } from "./tooltip-position";

export interface RectLike {
  left: number;
  top: number;
  right: number;
  bottom: number;
  width: number;
  height: number;
}

export interface SafeFloatingInput {
  anchor: RectLike;
  panel: { width: number; height: number; minHeight?: number };
  preferredSide?: TooltipSide;
  align?: TooltipAlign;
  viewport: { width: number; height: number };
  gap?: number;
  margin?: number;
  topMargin?: number;
  bottomMargin?: number;
  avoidRects?: readonly RectLike[];
  /** Optional additional rect (e.g. selected text line) that must not be covered. */
  protectedAnchorRect?: RectLike;
}

export interface SafeFloatingResult {
  left: number;
  top: number;
  side: TooltipSide;
  maxHeight: number;
}

export const PROTECTED_SUBMIT_SELECTOR = [
  '[data-practice-enter-target="true"]',
  '[data-tactile="commit"]',
  '[data-testid="step-submit-btn"]',
  '[data-testid="mastery-placement-submit-btn"]',
  '[data-testid="mastery-placement-skip-btn"]',
  '[data-testid="stem-placement-submit-item-btn"]',
  '[data-testid="stem-placement-skip-item-btn"]',
  '[data-testid="wb-quick-check-submit-btn"]',
  '[data-testid="exam-mode-submit-btn"]',
  'button[type="submit"]',
].join(", ");

export function toRectLike(rect: {
  left: number;
  top: number;
  width: number;
  height: number;
  right?: number;
  bottom?: number;
}): RectLike {
  const width = Math.max(0, rect.width);
  const height = Math.max(0, rect.height);
  return {
    left: rect.left,
    top: rect.top,
    width,
    height,
    right: rect.right ?? rect.left + width,
    bottom: rect.bottom ?? rect.top + height,
  };
}

export function overlapArea(a: RectLike, b: RectLike, padding = 0): number {
  const x = Math.min(a.right, b.right + padding) - Math.max(a.left, b.left - padding);
  if (x <= 0) return 0;
  const y = Math.min(a.bottom, b.bottom + padding) - Math.max(a.top, b.top - padding);
  if (y <= 0) return 0;
  return x * y;
}

export function rectsOverlap(a: RectLike, b: RectLike, padding = 0): boolean {
  return overlapArea(a, b, padding) > 0;
}

function oppositeSide(side: TooltipSide): TooltipSide {
  if (side === "top") return "bottom";
  if (side === "bottom") return "top";
  if (side === "left") return "right";
  return "left";
}

function perpendicularSides(side: TooltipSide): [TooltipSide, TooltipSide] {
  return side === "top" || side === "bottom" ? ["right", "left"] : ["top", "bottom"];
}

function alignedStart(
  anchorStart: number,
  anchorSize: number,
  panelSize: number,
  align: TooltipAlign,
): number {
  if (align === "start") return anchorStart;
  if (align === "end") return anchorStart + anchorSize - panelSize;
  return anchorStart + (anchorSize - panelSize) / 2;
}

function candidateForSide(
  side: TooltipSide,
  anchor: RectLike,
  panelWidth: number,
  panelHeight: number,
  minHeight: number,
  align: TooltipAlign,
  vw: number,
  vh: number,
  gap: number,
  margin: number,
  topMargin: number,
  bottomMargin: number,
): { rect: RectLike; maxHeight: number; fitsWithoutShrink: boolean } {
  const clampedW = Math.min(panelWidth, Math.max(120, vw - margin * 2));
  const fullBandH = Math.max(minHeight, vh - topMargin - bottomMargin);

  if (side === "top") {
    const availH = Math.max(0, anchor.top - gap - topMargin);
    const usableH = availH >= minHeight ? Math.min(panelHeight, availH) : Math.min(panelHeight, fullBandH);
    const fitsWithoutShrink = availH >= panelHeight;
    const rawLeft = alignedStart(anchor.left, anchor.width, clampedW, align);
    const left = Math.min(Math.max(rawLeft, margin), Math.max(margin, vw - clampedW - margin));
    const top =
      availH >= minHeight
        ? Math.max(topMargin, anchor.top - usableH - gap)
        : Math.max(topMargin, Math.min(anchor.top - usableH - gap, vh - usableH - bottomMargin));
    return {
      rect: toRectLike({ left, top, width: clampedW, height: usableH }),
      maxHeight: Math.max(minHeight, availH >= minHeight ? availH : fullBandH),
      fitsWithoutShrink,
    };
  }

  if (side === "bottom") {
    const availH = Math.max(0, vh - bottomMargin - (anchor.bottom + gap));
    const usableH = availH >= minHeight ? Math.min(panelHeight, availH) : Math.min(panelHeight, fullBandH);
    const fitsWithoutShrink = availH >= panelHeight;
    const rawLeft = alignedStart(anchor.left, anchor.width, clampedW, align);
    const left = Math.min(Math.max(rawLeft, margin), Math.max(margin, vw - clampedW - margin));
    const top =
      availH >= minHeight
        ? anchor.bottom + gap
        : Math.max(topMargin, Math.min(anchor.bottom + gap, vh - usableH - bottomMargin));
    return {
      rect: toRectLike({ left, top, width: clampedW, height: usableH }),
      maxHeight: Math.max(minHeight, availH >= minHeight ? availH : fullBandH),
      fitsWithoutShrink,
    };
  }

  const usableH = Math.min(panelHeight, fullBandH);
  const rawTop = alignedStart(anchor.top, anchor.height, usableH, align);
  const top = Math.min(Math.max(rawTop, topMargin), Math.max(topMargin, vh - usableH - bottomMargin));

  if (side === "left") {
    const availW = anchor.left - gap - margin;
    const fitsWithoutShrink = availW >= clampedW && usableH >= panelHeight;
    const rawLeft = anchor.left - clampedW - gap;
    const left = Math.min(Math.max(rawLeft, margin), Math.max(margin, vw - clampedW - margin));
    return {
      rect: toRectLike({ left, top, width: clampedW, height: usableH }),
      maxHeight: fullBandH,
      fitsWithoutShrink,
    };
  }

  const availW = vw - margin - (anchor.right + gap);
  const fitsWithoutShrink = availW >= clampedW && usableH >= panelHeight;
  const rawLeft = anchor.right + gap;
  const left = Math.min(Math.max(rawLeft, margin), Math.max(margin, vw - clampedW - margin));
  return {
    rect: toRectLike({ left, top, width: clampedW, height: usableH }),
    maxHeight: fullBandH,
    fitsWithoutShrink,
  };
}

/**
 * Compute viewport-safe floating coordinates that prefer `preferredSide`,
 * flip cleanly at viewport boundaries, and actively avoid covering both the
 * active anchor/selection line and any protected submit/commit buttons.
 */
export function computeSafeFloatingPosition({
  anchor,
  panel,
  preferredSide = "top",
  align = "center",
  viewport,
  gap = 8,
  margin = 8,
  topMargin = margin,
  bottomMargin = margin,
  avoidRects = [],
  protectedAnchorRect,
}: SafeFloatingInput): SafeFloatingResult {
  const anchorRect = protectedAnchorRect ?? anchor;
  const minHeight = Math.max(40, Math.min(panel.minHeight ?? 120, panel.height));
  const sides: TooltipSide[] = [
    preferredSide,
    oppositeSide(preferredSide),
    ...perpendicularSides(preferredSide),
  ];

  const safetyGap = 6;
  const minClampedHeight = Math.max(48, Math.min(minHeight, 84));

  type ScoredCandidate = {
    side: TooltipSide;
    orderIndex: number;
    variantPenalty: number;
    cand: { rect: RectLike; maxHeight: number; fitsWithoutShrink: boolean };
    anchorOverlap: number;
    avoidOverlap: number;
    totalOverlap: number;
  };

  const scoreCandidate = (
    side: TooltipSide,
    orderIndex: number,
    variantPenalty: number,
    cand: { rect: RectLike; maxHeight: number; fitsWithoutShrink: boolean },
  ): ScoredCandidate => {
    const anchorOverlap = overlapArea(cand.rect, anchorRect, 2);
    let avoidOverlap = 0;
    for (const avoid of avoidRects) {
      avoidOverlap += overlapArea(cand.rect, avoid, 4);
    }
    return {
      side,
      orderIndex,
      variantPenalty,
      cand,
      anchorOverlap,
      avoidOverlap,
      totalOverlap: anchorOverlap * 2 + avoidOverlap,
    };
  };

  const scored: ScoredCandidate[] = [];

  sides.forEach((side, orderIndex) => {
    const base = candidateForSide(
      side,
      anchor,
      panel.width,
      panel.height,
      minHeight,
      align,
      viewport.width,
      viewport.height,
      gap,
      margin,
      topMargin,
      bottomMargin,
    );
    const baseScored = scoreCandidate(side, orderIndex, 0, base);
    scored.push(baseScored);

    // Compact / high-DPI (e.g. Windows 125%-150% -> 1024x640) fallback variants:
    // 1) If preferred/opposite vertical band was smaller than `minHeight`, candidateForSide
    //    expanded to fullBandH (overlapping anchor). Also evaluate a tightly clamped
    //    scrollable variant strictly clear of the anchor when >= minClampedHeight exists.
    if (baseScored.anchorOverlap > 0 && (side === "top" || side === "bottom")) {
      const clampedW = base.rect.width;
      if (side === "top") {
        const availAboveAnchor = Math.floor(anchor.top - gap - topMargin);
        if (availAboveAnchor >= minClampedHeight) {
          const usableH = Math.min(panel.height, availAboveAnchor);
          const top = Math.max(topMargin, Math.floor(anchor.top - gap - usableH));
          scored.push(
            scoreCandidate(side, orderIndex, 1, {
              rect: toRectLike({
                left: base.rect.left,
                top,
                width: clampedW,
                height: usableH,
              }),
              maxHeight: availAboveAnchor,
              fitsWithoutShrink: availAboveAnchor >= panel.height,
            }),
          );
        }
      } else {
        const top = Math.ceil(anchor.bottom + gap);
        const availBelowAnchor = Math.floor(viewport.height - bottomMargin - top);
        if (availBelowAnchor >= minClampedHeight) {
          const usableH = Math.min(panel.height, availBelowAnchor);
          scored.push(
            scoreCandidate(side, orderIndex, 1, {
              rect: toRectLike({
                left: base.rect.left,
                top,
                width: clampedW,
                height: usableH,
              }),
              maxHeight: availBelowAnchor,
              fitsWithoutShrink: availBelowAnchor >= panel.height,
            }),
          );
        }
      }
    }

    // 2) If the base placement overlaps a protected Submit button, also evaluate
    //    vertically clamped (scrollable) and horizontally/vertically nudged variants so
    //    the panel stays strictly clear of Submit without leaving the viewport.
    if (baseScored.avoidOverlap > 0 && (side === "top" || side === "bottom")) {
      const clampedW = base.rect.width;
      for (const avoid of avoidRects) {
        if (overlapArea(base.rect, avoid, 4) <= 0) continue;

        // Variant A: shrink vertical maxHeight to stop cleanly before Submit.
        if (side === "bottom") {
          const top = Math.ceil(anchor.bottom + gap);
          const availAboveSubmit = Math.floor(avoid.top - safetyGap - top);
          if (availAboveSubmit >= minClampedHeight) {
            const usableH = Math.min(panel.height, availAboveSubmit);
            scored.push(
              scoreCandidate(side, orderIndex, 1, {
                rect: toRectLike({
                  left: base.rect.left,
                  top,
                  width: clampedW,
                  height: usableH,
                }),
                maxHeight: availAboveSubmit,
                fitsWithoutShrink: availAboveSubmit >= panel.height,
              }),
            );
          }
        } else {
          const availBelowObstacle = Math.floor(
            anchor.top - gap - (avoid.bottom + safetyGap),
          );
          if (availBelowObstacle >= minClampedHeight) {
            const usableH = Math.min(panel.height, availBelowObstacle);
            const top = Math.max(
              topMargin,
              Math.floor(anchor.top - gap - usableH),
            );
            scored.push(
              scoreCandidate(side, orderIndex, 1, {
                rect: toRectLike({
                  left: base.rect.left,
                  top,
                  width: clampedW,
                  height: usableH,
                }),
                maxHeight: availBelowObstacle,
                fitsWithoutShrink: availBelowObstacle >= panel.height,
              }),
            );
          }
        }

        // Variant B: shift horizontally clear of Submit when width permits.
        const maxLeft = Math.max(margin, viewport.width - clampedW - margin);
        const shiftLeft = Math.floor(avoid.left - clampedW - safetyGap);
        if (shiftLeft >= margin && shiftLeft <= maxLeft) {
          scored.push(
            scoreCandidate(side, orderIndex, 2, {
              rect: toRectLike({
                left: shiftLeft,
                top: base.rect.top,
                width: clampedW,
                height: base.rect.height,
              }),
              maxHeight: base.maxHeight,
              fitsWithoutShrink: base.fitsWithoutShrink,
            }),
          );
        }
        const shiftRight = Math.ceil(avoid.right + safetyGap);
        if (shiftRight >= margin && shiftRight <= maxLeft) {
          scored.push(
            scoreCandidate(side, orderIndex, 2, {
              rect: toRectLike({
                left: shiftRight,
                top: base.rect.top,
                width: clampedW,
                height: base.rect.height,
              }),
              maxHeight: base.maxHeight,
              fitsWithoutShrink: base.fitsWithoutShrink,
            }),
          );
        }
      }
    } else if (baseScored.avoidOverlap > 0 && (side === "left" || side === "right")) {
      const clampedW = base.rect.width;
      for (const avoid of avoidRects) {
        if (overlapArea(base.rect, avoid, 4) <= 0) continue;
        // Shift or clamp lateral panel cleanly above a bottom-pinned Submit button.
        const availAboveSubmit = Math.floor(avoid.top - safetyGap - topMargin);
        if (availAboveSubmit >= minClampedHeight) {
          const usableH = Math.min(panel.height, availAboveSubmit);
          const top = Math.max(
            topMargin,
            Math.min(base.rect.top, Math.floor(avoid.top - safetyGap - usableH)),
          );
          scored.push(
            scoreCandidate(side, orderIndex, 1, {
              rect: toRectLike({
                left: base.rect.left,
                top,
                width: clampedW,
                height: usableH,
              }),
              maxHeight: availAboveSubmit,
              fitsWithoutShrink: availAboveSubmit >= panel.height,
            }),
          );
        }
      }
    }
  });

  scored.sort((a, b) => {
    // 1. Strongly prefer candidates that overlap neither anchor nor protected Submit buttons.
    const aClean = a.totalOverlap === 0 ? 0 : 1;
    const bClean = b.totalOverlap === 0 ? 0 : 1;
    if (aClean !== bClean) return aClean - bClean;
    if (a.totalOverlap !== b.totalOverlap) return a.totalOverlap - b.totalOverlap;

    // 2. Prefer natural anchor-aligned placements (preferred/opposite flip) over
    //    clamped or horizontally shifted compact-viewport fallbacks.
    const aNatural = a.variantPenalty === 0 ? 0 : 1;
    const bNatural = b.variantPenalty === 0 ? 0 : 1;
    if (aNatural !== bNatural) return aNatural - bNatural;

    // 3. Among clean placements, prefer one that fits without shrinking.
    if (a.cand.fitsWithoutShrink !== b.cand.fitsWithoutShrink) {
      return a.cand.fitsWithoutShrink ? -1 : 1;
    }

    // 4. Respect side priority order (preferred -> opposite -> lateral), then lowest penalty.
    if (a.orderIndex !== b.orderIndex) return a.orderIndex - b.orderIndex;
    return a.variantPenalty - b.variantPenalty;
  });

  const best = scored[0];
  // Conservative DPI-safe integer rounding so fractional devicePixelRatio
  // coordinates (1.25x / 1.5x Windows scaling) never intrude into obstacles.
  const safeLeft = Math.max(
    margin,
    Math.min(
      Math.floor(best.cand.rect.left),
      Math.max(margin, Math.floor(viewport.width - best.cand.rect.width - margin)),
    ),
  );
  const safeTopRaw =
    best.side === "top"
      ? Math.max(topMargin, Math.floor(best.cand.rect.top))
      : Math.max(topMargin, Math.ceil(best.cand.rect.top));
  const safeTop = Math.min(
    safeTopRaw,
    Math.max(topMargin, Math.floor(viewport.height - best.cand.rect.height - bottomMargin)),
  );
  return {
    left: safeLeft,
    top: safeTop,
    side: best.side,
    maxHeight: Math.max(48, Math.floor(best.cand.maxHeight)),
  };
}

/**
 * Collect bounding rects of visible primary submit/commit controls in the DOM
 * so auxiliary floating palettes and popovers never occlude them.
 */
export function collectProtectedSubmitRects(excludeContainer?: Element | null): RectLike[] {
  if (typeof document === "undefined") return [];
  const nodes = document.querySelectorAll<HTMLElement>(PROTECTED_SUBMIT_SELECTOR);
  const vw = typeof window !== "undefined" ? window.innerWidth : Infinity;
  const vh = typeof window !== "undefined" ? window.innerHeight : Infinity;
  const rects: RectLike[] = [];
  for (const node of nodes) {
    if (excludeContainer && excludeContainer.contains(node)) continue;
    if (typeof window !== "undefined" && typeof window.getComputedStyle === "function") {
      const cs = window.getComputedStyle(node);
      if (cs.visibility === "hidden" || cs.display === "none") continue;
    }
    const rect = node.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    if (rect.bottom <= 0 || rect.top >= vh || rect.right <= 0 || rect.left >= vw) continue;
    rects.push(toRectLike(rect));
  }
  return rects;
}
