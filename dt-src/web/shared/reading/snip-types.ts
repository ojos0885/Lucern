import type { RefObject } from "react";

/**
 * Normalised [left, top, right, bottom] page box in 0..1 coordinates (origin top-left).
 * Kept structurally identical to NormalisedRect in @/lib/reading-api without upward imports.
 */
export type NormalisedEdgeRect = [number, number, number, number];

export interface SnipRegionCapture {
  locator: number;
  /** Viewport box for floating action bar placement. */
  screenRect: { left: number; top: number; width: number; height: number };
  /** Normalised [left, top, right, bottom] in 0..1 page coordinates. */
  normRect: NormalisedEdgeRect;
  /** 0..1000 MinerU grid coordinates [x0, y0, x1, y1] for jump-back highlight. */
  bbox: [number, number, number, number];
  dataUrl: string;
}

export interface PdfAreaSnipOverlayProps {
  scrollRef: RefObject<HTMLDivElement | null>;
  materialId: string;
  materialTitle?: string;
  materialKind?: "general" | "paper";
  snipMode?: boolean;
  onExitSnipMode?: () => void;
  onSaveExcerpt?: (payload: {
    locator: number;
    rects: NormalisedEdgeRect[];
    bbox: [number, number, number, number];
  }) => Promise<boolean>;
}
