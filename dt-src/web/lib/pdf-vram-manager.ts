const MIB = 1024 * 1024;
const PREVIEW_EDGE = 320;

export function pdfCanvasBudget(nav?: {
  deviceMemory?: number;
  userAgent?: string;
  maxTouchPoints?: number;
}) {
  if (nav?.deviceMemory && nav.deviceMemory <= 4) return 64 * MIB;
  const agent = nav?.userAgent || "";
  // Keep the existing Electron/WebKit safety margin until device trials justify more.
  if (/Electron\//.test(agent)) return 96 * MIB;
  if (
    /AppleWebKit/.test(agent) &&
    (!/(Chrome|Chromium|Edg|OPR)\//.test(agent) || /iP(ad|hone|od)/.test(agent))
  )
    return 96 * MIB;
  return 128 * MIB;
}

/** Call only for canvases that actually obtained backing storage. */
export function clearPdfCanvas(canvas: HTMLCanvasElement) {
  try {
    const ctx = canvas.getContext("2d");
    ctx?.clearRect(0, 0, canvas.width, canvas.height);
    canvas.width = canvas.height = 1;
    ctx?.clearRect(0, 0, 1, 1);
    canvas.width = canvas.height = 0;
  } catch {
    canvas.width = canvas.height = 0;
  }
}

type Reservation = { bytes: number; priority: number; evict: () => void };
export class PdfVramManager {
  private live = new Map<HTMLCanvasElement, Reservation>();
  constructor(readonly limit: number) {}
  get bytes() {
    return [...this.live.values()].reduce((total, row) => total + row.bytes, 0);
  }

  setPriority(canvas: HTMLCanvasElement | null, priority: number) {
    if (!canvas) return;
    const row = this.live.get(canvas);
    if (row) row.priority = priority;
  }

  reserve(
    canvas: HTMLCanvasElement,
    width: number,
    height: number,
    desired: number,
    multiplier: number,
    priority: number,
    evict: () => void,
    protectedCanvas?: HTMLCanvasElement,
    minimum = priority <= 0 ? 0.5 : 0.75,
  ) {
    this.release(canvas);
    if (![width, height, desired, multiplier].every(n => Number.isFinite(n) && n > 0)) return 0;
    const unit = width * height * 4 * multiplier;
    const required = unit * desired * desired;
    // Map iteration orders equal-priority reservations by recency.
    for (const [victim, row] of [...this.live].sort(
      (a, b) => b[1].priority - a[1].priority,
    )) {
      if (this.limit - this.bytes >= required || row.priority <= priority)
        break;
      if (victim === protectedCanvas) continue;
      try {
        row.evict();
      } finally {
        this.release(victim);
      }
    }
    const dpr = Math.min(
      desired,
      Math.sqrt(Math.max(0, this.limit - this.bytes) / unit),
    );
    if (dpr <= 0 || dpr < Math.min(desired, minimum)) return 0;
    const pixels =
      Math.max(1, Math.floor(width * dpr)) *
      Math.max(1, Math.floor(height * dpr));
    if (this.bytes + pixels * 4 * multiplier > this.limit) return 0;
    this.live.set(canvas, { bytes: pixels * 4 * multiplier, priority, evict });
    return dpr;
  }

  /**
   * Reserve scratch, display and filter pixels. A live theme change can turn
   * on filtering without a repaint, so all themes use the same ceiling.
   * Keep the previous frame (if any) protected until the replacement is ready.
   * The caller releases scratch on cancellation, errors and scheduler timeout.
   */
  reservePaint(
    canvas: HTMLCanvasElement,
    scratch: HTMLCanvasElement,
    width: number,
    height: number,
    desired: number,
    priority: number,
    cancel: () => void,
  ) {
    // A large primary or exposed neighbour at high zoom may need to fit below
    // 0.5 DPR while keeping the last frame intact. Never settle for less than a preview.
    const minimum = priority <= 1
      ? Math.min(0.5, PREVIEW_EDGE / Math.max(width, height))
      : undefined;
    const dpr = this.reserve(
      scratch, width, height, desired, 3, priority, cancel, canvas, minimum,
    );
    if (!dpr) return 0;
    scratch.width = Math.max(1, Math.floor(width * dpr));
    scratch.height = Math.max(1, Math.floor(height * dpr));
    return dpr;
  }

  commitPaint(
    scratch: HTMLCanvasElement,
    canvas: HTMLCanvasElement,
    evict: () => void,
  ) {
    const pending = this.live.get(scratch);
    if (!pending) return false;
    const ctx = canvas.getContext("2d", { alpha: false });
    if (!ctx) throw new Error("PDF canvas context unavailable");
    canvas.width = scratch.width;
    canvas.height = scratch.height;
    canvas.style.width = canvas.style.height = "100%";
    ctx.fillStyle = "white";
    ctx.fillRect?.(0, 0, canvas.width, canvas.height);
    ctx.drawImage?.(scratch, 0, 0);
    // Replace the old display reservation without clearing the newly copied pixels.
    this.live.set(canvas, {
      bytes: pending.bytes - scratch.width * scratch.height * 4,
      priority: pending.priority,
      evict,
    });
    this.release(scratch);
    return true;
  }

  /** Small CPU-only fallback for a quick reversal. Never retain an off-DOM canvas. */
  readPreview(canvas: HTMLCanvasElement): ImageData | null {
    const scale = Math.min(1, PREVIEW_EDGE / Math.max(canvas.width, canvas.height));
    const width = Math.max(1, Math.round(canvas.width * scale));
    const height = Math.max(1, Math.round(canvas.height * scale));
    const small = document.createElement("canvas");
    try {
      if (this.reserve(small, width, height, 1, 1, 3, () => {}, canvas) !== 1) return null;
      small.width = width;
      small.height = height;
      const ctx = small.getContext("2d", { willReadFrequently: true });
      if (!ctx?.drawImage || !ctx.getImageData) return null;
      ctx.drawImage(canvas, 0, 0, width, height);
      return ctx.getImageData(0, 0, width, height);
    } catch {
      // Readback may be unavailable. Full paint is independent of the preview.
      return null;
    } finally {
      this.release(small);
    }
  }

  showPreview(
    canvas: HTMLCanvasElement,
    preview: ImageData,
    priority: number,
    evict: () => void,
  ) {
    const { width, height } = preview;
    try {
      if (this.reserve(canvas, width, height, 1, 2, priority, evict) === 1) {
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext("2d", { alpha: false });
        if (ctx) {
          ctx.putImageData(preview, 0, 0);
          canvas.dataset.readerPdfPainted = "preview";
          return;
        }
      }
    } catch {
      // A lost context must not prevent a full repaint.
    }
    this.release(canvas);
  }

  release(canvas: HTMLCanvasElement | null) {
    if (canvas && this.live.delete(canvas)) {
      delete canvas.dataset.readerPdfPainted;
      clearPdfCanvas(canvas);
    }
  }
}
export const pdfVram = new PdfVramManager(
  pdfCanvasBudget(typeof navigator === "undefined" ? undefined : navigator),
);
