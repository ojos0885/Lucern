import { pdfVram } from "./pdf-vram-manager";
export interface NormalisedBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface PdfPageGeometrySource {
  getViewport(options: { scale: number }): {
    width: number;
    height: number;
    transform: number[];
  };
  getOperatorList?(): Promise<{
    fnArray: number[];
    argsArray: unknown[];
  }>;
}

/** A PDF page capable of scratch-rendering onto an offscreen canvas to detect ink bounds. */
export interface PdfPageMeasureSource extends PdfPageGeometrySource {
  render?(params: {
    canvas?: HTMLCanvasElement | null;
    canvasContext?: CanvasRenderingContext2D;
    viewport: { width: number; height: number; transform: number[] };
  }): { promise: Promise<void>; cancel?: () => void };
}

export interface CroppedPageLayout {
  /** Visible clipped page frame width (CSS px). */
  width: number;
  /** Visible clipped page frame height (CSS px). */
  height: number;
  /** Full uncropped page canvas width (CSS px). */
  fullWidth: number;
  /** Full uncropped page canvas height (CSS px). */
  fullHeight: number;
  /** Horizontal translation applied inside the clipped page frame (CSS px, <= 0). */
  offsetX: number;
  /** Vertical translation applied inside the clipped page frame (CSS px, <= 0). */
  offsetY: number;
  /** Effective clipped height / width ratio. */
  croppedRatio: number;
}

export const INK_MEASURE_TIMEOUT_MS = 2000;
const INK_SCRATCH_WIDTH = 240;
const INK_PADDING = 0.025;
const INK_LUMA_THRESHOLD = 245;
const MIN_INK_PIXELS = 4;
const MIN_CROP_SPAN_X = 0.25;
const MIN_CROP_SPAN_Y = 0.12;

type Matrix = [number, number, number, number, number, number];

const IDENTITY: Matrix = [1, 0, 0, 1, 0, 0];
/** Picture boxes smaller than this share of the page are not worth a hotspot. */
const MIN_IMAGE_AREA = 0.003;
/**
 * A hotspot covering this share of the page is the page's own bitmap — a scan,
 * or a background image behind the text — not a picture inside it.
 */
const FULL_PAGE_AREA = 0.85;
/** Upper bound on click targets per page, for a page of many small pictures. */
const MAX_HOTSPOTS = 60;

function multiply(m: Matrix, n: Matrix): Matrix {
  return [
    m[0] * n[0] + m[2] * n[1],
    m[1] * n[0] + m[3] * n[1],
    m[0] * n[2] + m[2] * n[3],
    m[1] * n[2] + m[3] * n[3],
    m[0] * n[4] + m[2] * n[5] + m[4],
    m[1] * n[4] + m[3] * n[5] + m[5],
  ];
}

function apply(m: Matrix, x: number, y: number): [number, number] {
  return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];
}

/**
 * Boxes of the images a page paints, in page-normalised coordinates.
 *
 * Replays save/restore/transform/form-object pairing from a pdf.js operator
 * list to recover each image hotspot rectangle on the page.
 */
export function imageBoxesFromOperatorList(
  list: { fnArray: number[]; argsArray: unknown[] },
  ops: Readonly<Record<string, number>>,
  viewport: { width: number; height: number; transform: number[] },
): NormalisedBox[] {
  const paintImage = new Set(
    [
      ops.paintImageXObject,
      ops.paintInlineImageXObject,
      ops.paintImageMaskXObject,
    ].filter((value): value is number => typeof value === "number"),
  );
  if (!paintImage.size) return [];

  const stack: Matrix[] = [];
  let ctm: Matrix = IDENTITY;
  let annotationDepth = 0;
  const boxes: NormalisedBox[] = [];

  for (let index = 0; index < list.fnArray.length; index += 1) {
    const fn = list.fnArray[index];
    const args = list.argsArray[index];
    if (fn === ops.save) {
      stack.push([...ctm] as Matrix);
      continue;
    }
    if (fn === ops.restore) {
      ctm = stack.pop() ?? IDENTITY;
      continue;
    }
    if (fn === ops.transform) {
      ctm = multiply(ctm, args as Matrix);
      continue;
    }
    if (fn === ops.paintFormXObjectBegin) {
      stack.push([...ctm] as Matrix);
      const formMatrix = (args as [Matrix | null | undefined, unknown] | null)?.[0];
      ctm = multiply(ctm, formMatrix ?? IDENTITY);
      continue;
    }
    if (fn === ops.paintFormXObjectEnd) {
      ctm = stack.pop() ?? IDENTITY;
      continue;
    }
    if (fn === ops.beginAnnotation) {
      annotationDepth += 1;
      continue;
    }
    if (fn === ops.endAnnotation) {
      annotationDepth = Math.max(0, annotationDepth - 1);
      continue;
    }
    if (annotationDepth > 0) continue;
    if (!paintImage.has(fn)) continue;

    const corners = [
      apply(ctm, 0, 0),
      apply(ctm, 1, 0),
      apply(ctm, 0, 1),
      apply(ctm, 1, 1),
    ].map(([x, y]) => {
      const [px, py] = apply(viewport.transform as Matrix, x, y);
      return { x: px / viewport.width, y: py / viewport.height };
    });
    const xs = corners.map((corner) => corner.x);
    const ys = corners.map((corner) => corner.y);
    const box: NormalisedBox = {
      x0: Math.max(0, Math.min(...xs)),
      y0: Math.max(0, Math.min(...ys)),
      x1: Math.min(1, Math.max(...xs)),
      y1: Math.min(1, Math.max(...ys)),
    };
    if (box.x1 - box.x0 <= 0 || box.y1 - box.y0 <= 0) continue;
    if ((box.x1 - box.x0) * (box.y1 - box.y0) < MIN_IMAGE_AREA) continue;
    boxes.push(box);
  }

  const seen = new Set<string>();
  return boxes
    .filter((box) => {
      const key = [box.x0, box.y0, box.x1, box.y1]
        .map((value) => value.toFixed(2))
        .join(":");
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .filter(
      (box) => (box.x1 - box.x0) * (box.y1 - box.y0) < FULL_PAGE_AREA,
    )
    .sort(
      (a, b) =>
        (b.x1 - b.x0) * (b.y1 - b.y0) - (a.x1 - a.x0) * (a.y1 - a.y0),
    )
    .slice(0, MAX_HOTSPOTS);
}

/** Image boxes for one page, or nothing when the page has no pictures. */
export async function pageImageBoxes(
  page: PdfPageGeometrySource,
  ops: Readonly<Record<string, number>> | undefined,
  signal?: AbortSignal,
): Promise<NormalisedBox[]> {
  if (!ops || typeof page.getOperatorList !== "function") return [];
  try {
    signal?.throwIfAborted();
    const list = await page.getOperatorList();
    signal?.throwIfAborted();
    const viewport = page.getViewport({ scale: 1 });
    return imageBoxesFromOperatorList(
      { fnArray: [...list.fnArray], argsArray: [...list.argsArray] },
      ops,
      {
        width: viewport.width,
        height: viewport.height,
        transform: viewport.transform as number[],
      },
    );
  } catch {
    return [];
  }
}

/**
 * Find the normalised bounding box of non-white ink pixels in an RGBA buffer,
 * returning null for blank pages, tiny isolated markers, or edge-to-edge full prints.
 */
export function inkBoxFromPixels(
  data: Uint8ClampedArray,
  width: number,
  height: number,
): NormalisedBox | null {
  if (width <= 0 || height <= 0 || data.length < width * height * 4) {
    return null;
  }

  let minX = width;
  let minY = height;
  let maxX = -1;
  let maxY = -1;
  let inkPixels = 0;

  for (let y = 0; y < height; y += 1) {
    const rowOffset = y * width * 4;
    for (let x = 0; x < width; x += 1) {
      const idx = rowOffset + x * 4;
      const a = data[idx + 3];
      if (a <= 16) continue;
      if (
        data[idx] < INK_LUMA_THRESHOLD ||
        data[idx + 1] < INK_LUMA_THRESHOLD ||
        data[idx + 2] < INK_LUMA_THRESHOLD
      ) {
        inkPixels += 1;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }

  if (inkPixels < MIN_INK_PIXELS || maxX < minX || maxY < minY) {
    return null;
  }

  const box: NormalisedBox = {
    x0: Math.max(0, minX / width - INK_PADDING),
    y0: Math.max(0, minY / height - INK_PADDING),
    x1: Math.min(1, (maxX + 1) / width + INK_PADDING),
    y1: Math.min(1, (maxY + 1) / height + INK_PADDING),
  };

  const spanX = box.x1 - box.x0;
  const spanY = box.y1 - box.y0;
  if (spanX > 0.94 && spanY > 0.94) return null;
  if (spanX < 0.1 || spanY < 0.06) return null;
  return box;
}

/** Scratch-render a PDF page at thumbnail resolution to measure its printable ink box. */
export async function measurePageInkBox(
  page: PdfPageMeasureSource,
  timeoutMs = INK_MEASURE_TIMEOUT_MS,
  signal?: AbortSignal,
): Promise<NormalisedBox | null> {
  if (typeof document === "undefined" || typeof page.render !== "function") {
    return null;
  }
  const base = page.getViewport({ scale: 1 });
  if (!(base.width > 0 && base.height > 0)) return null;

  signal?.throwIfAborted();
  const scratchScale = Math.min(0.5, INK_SCRATCH_WIDTH / base.width);
  const viewport = page.getViewport({ scale: scratchScale });
  const canvas = document.createElement("canvas");
  let renderTask: { promise: Promise<void>; cancel?: () => void } | null = null;
  const abort = () => renderTask?.cancel?.();
  const reservation = pdfVram.reserve(canvas, Math.ceil(viewport.width), Math.ceil(viewport.height), 1, 1, 3, () => renderTask?.cancel?.());
  if (reservation < 1) { pdfVram.release(canvas); return null; }
  canvas.width = Math.max(1, Math.round(viewport.width));
  canvas.height = Math.max(1, Math.round(viewport.height));

  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (!context) {
    pdfVram.release(canvas);
    return null;
  }

  context.fillStyle = "white";
  context.fillRect(0, 0, canvas.width, canvas.height);

  let timer: ReturnType<typeof setTimeout> | null = null;
  try {
    signal?.throwIfAborted();
    renderTask = page.render({ canvas, viewport });
    signal?.addEventListener("abort", abort, { once: true });
    const timedOut = await new Promise<boolean>((resolve) => {
      timer = setTimeout(() => {
        try {
          renderTask?.cancel?.();
        } catch {
          // Best-effort cancellation on timeout.
        }
        resolve(true);
      }, timeoutMs);
      void renderTask!.promise.then(
        () => resolve(false),
        () => resolve(false),
      );
    });
    if (timedOut) return null;
    await renderTask.promise;
    const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
    return inkBoxFromPixels(data, canvas.width, canvas.height);
  } catch {
    return null;
  } finally {
    signal?.removeEventListener("abort", abort);
    if (timer !== null) clearTimeout(timer);
    pdfVram.release(canvas);
  }
}

/**
 * Compute full canvas dimensions and clipped container offsets for Fit page vs Fit text.
 */
export function cropLayout(
  visibleWidth: number,
  pageRatio: number,
  inkBox: NormalisedBox | null | undefined,
  cropMargins: boolean,
): CroppedPageLayout {
  const safeWidth = Math.max(0, visibleWidth);
  const safeRatio = Number.isFinite(pageRatio) && pageRatio > 0 ? pageRatio : 1.414;
  if (!cropMargins || !inkBox) {
    const fullHeight = Math.round(safeWidth * safeRatio);
    return {
      width: safeWidth,
      height: fullHeight,
      fullWidth: safeWidth,
      fullHeight,
      offsetX: 0,
      offsetY: 0,
      croppedRatio: safeRatio,
    };
  }

  const spanX = Math.max(MIN_CROP_SPAN_X, Math.min(1, inkBox.x1 - inkBox.x0));
  const spanY = Math.max(MIN_CROP_SPAN_Y, Math.min(1, inkBox.y1 - inkBox.y0));
  const fullWidth = Math.round(safeWidth / spanX);
  const fullHeight = Math.round(fullWidth * safeRatio);
  const height = Math.max(1, Math.round(fullHeight * spanY));
  const clampedLeft = Math.max(0, Math.min(1 - spanX, inkBox.x0));
  const clampedTop = Math.max(0, Math.min(1 - spanY, inkBox.y0));

  return {
    width: safeWidth,
    height,
    fullWidth,
    fullHeight,
    offsetX: -Math.round(clampedLeft * fullWidth),
    offsetY: -Math.round(clampedTop * fullHeight),
    croppedRatio: safeWidth > 0 ? height / safeWidth : safeRatio,
  };
}
