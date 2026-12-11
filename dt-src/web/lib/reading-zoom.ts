import { browserStorage } from "@/shared/storage";

/** Maximum device-pixel area allowed for one rendered PDF bitmap. */
export const MAX_PAGE_CANVAS_PIXELS = 16_777_216;

export type PdfZoomMode = "fit-page" | "fit-text";

export const PDF_ZOOM_STORAGE_KEY = "dt.reader.pdfZoom";
export const PDF_ZOOM_SCALE_STORAGE_KEY = "dt.reader.pdfZoomScale";

export const PDF_ZOOM_STEPS = [
  0.75, 0.9, 1, 1.15, 1.3, 1.5, 1.75, 2, 2.25,
] as const;
export const MIN_PDF_ZOOM = PDF_ZOOM_STEPS[0];
export const MAX_PDF_ZOOM = PDF_ZOOM_STEPS[PDF_ZOOM_STEPS.length - 1];

export function clampPdfZoom(scale: number): number {
  if (!Number.isFinite(scale) || scale <= 0) return 1;
  return Math.max(MIN_PDF_ZOOM, Math.min(MAX_PDF_ZOOM, Math.round(scale * 100) / 100));
}

export function stepPdfZoom(current: number, direction: 1 | -1): number {
  const safe = clampPdfZoom(current);
  if (direction > 0) {
    return PDF_ZOOM_STEPS.find((step) => step > safe + 0.01) ?? MAX_PDF_ZOOM;
  }
  const smaller = [...PDF_ZOOM_STEPS].reverse().find((step) => step < safe - 0.01);
  return smaller ?? MIN_PDF_ZOOM;
}

export function loadPdfZoomScale(): number {
  const raw = browserStorage.readRaw("local", PDF_ZOOM_SCALE_STORAGE_KEY);
  const parsed = raw ? Number(raw) : NaN;
  return Number.isFinite(parsed) ? clampPdfZoom(parsed) : 1;
}

export function savePdfZoomScale(scale: number): void {
  browserStorage.writeRaw("local", PDF_ZOOM_SCALE_STORAGE_KEY, String(clampPdfZoom(scale)));
}

/** True when whitespace margins around PDF page ink should be trimmed to fill the reader width. */
export function cropsPageMargins(mode: PdfZoomMode): boolean {
  return mode === "fit-text";
}

/**
 * Device-pixel scale for a PDF canvas, capped so high-DPR or margin-cropped pages
 * never allocate bitmaps past MAX_PAGE_CANVAS_PIXELS.
 */
export function canvasPixelRatio(
  cssWidth: number,
  cssHeight: number,
  desiredDpr = 1,
): number {
  const safeDpr = Number.isFinite(desiredDpr) && desiredDpr > 0 ? desiredDpr : 1;
  if (!(cssWidth > 0 && cssHeight > 0)) return safeDpr;
  const maxForBudget = Math.sqrt(MAX_PAGE_CANVAS_PIXELS / (cssWidth * cssHeight));
  return Math.max(0.5, Math.min(safeDpr, maxForBudget));
}

export function loadPdfZoomMode(): PdfZoomMode {
  return browserStorage.readRaw("local", PDF_ZOOM_STORAGE_KEY) === "fit-text"
    ? "fit-text"
    : "fit-page";
}

export function savePdfZoomMode(mode: PdfZoomMode): void {
  browserStorage.writeRaw("local", PDF_ZOOM_STORAGE_KEY, mode);
}
