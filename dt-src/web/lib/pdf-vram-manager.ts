const MIB = 1024 * 1024;

export function pdfCanvasBudget(nav?: {
  deviceMemory?: number;
  userAgent?: string;
  maxTouchPoints?: number;
}) {
  if (nav?.deviceMemory && nav.deviceMemory <= 4) return 64 * MIB;
  const agent = nav?.userAgent || "";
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
  ) {
    this.release(canvas);
    if (!(width > 0 && height > 0 && desired > 0)) return 0;
    const unit = width * height * 4 * multiplier;
    const required = unit * desired * desired;
    // Map iteration orders equal-priority reservations by recency.
    for (const [victim, row] of [...this.live].sort(
      (a, b) => b[1].priority - a[1].priority,
    )) {
      if (this.limit - this.bytes >= required || row.priority <= priority)
        break;
      if (victim === protectedCanvas) continue;
      row.evict();
      this.release(victim);
    }
    const dpr = Math.min(
      desired,
      Math.sqrt(Math.max(0, this.limit - this.bytes) / unit),
    );
    const minDpr = Math.min(desired, priority <= 0 ? 0.5 : 0.75);
    if (dpr <= 0 || dpr < minDpr) return 0;
    const pixels =
      Math.max(1, Math.floor(width * dpr)) *
      Math.max(1, Math.floor(height * dpr));
    if (this.bytes + pixels * 4 * multiplier > this.limit) return 0;
    this.live.set(canvas, { bytes: pixels * 4 * multiplier, priority, evict });
    return dpr;
  }
  release(canvas: HTMLCanvasElement | null) {
    if (canvas && this.live.delete(canvas)) clearPdfCanvas(canvas);
  }
}
export const pdfVram = new PdfVramManager(
  pdfCanvasBudget(typeof navigator === "undefined" ? undefined : navigator),
);
