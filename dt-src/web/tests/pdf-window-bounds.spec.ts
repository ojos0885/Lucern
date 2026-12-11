import { describe, expect, it, vi } from "vitest";
import { PageLayoutIndex } from "@/lib/pdf-layout-index";
import { PdfRenderScheduler } from "@/lib/pdf-render-scheduler";
import { PdfVramManager, pdfCanvasBudget } from "@/lib/pdf-vram-manager";
import { PdfWorkerPages } from "@/lib/pdf-worker-pages";
import type { PdfDocument } from "@/lib/pdfjs-loader";

describe("bounded PDF reader", () => {
  it("finds measured pages in a 706-page layout and keeps distant jump anchors mounted", () => {
    const index = new PageLayoutIndex(706, 640, 1.5);
    const previous = index.tops[400];
    expect(index.setRatio(13, 2)).toBe(320);
    expect(index.tops[400]).toBe(previous + 320);
    expect(index.locatorAt(index.tops[400] + 2)).toBe(400);
    expect(index.window(400, 701)).toEqual([
      397, 398, 399, 400, 401, 402, 403, 701,
    ]);
  });

  it.each([false, true])(
    "bounds the canvas lane and keeps text independent (mobile=%s)",
    async mobile => {
      const scheduler = new PdfRenderScheduler(mobile);
      const abort = new AbortController();
      let finish!: () => void;
      const block = new Promise<void>(resolve => {
        finish = resolve;
      });
      let active = 0,
        peak = 0;
      const frames = Array.from({ length: 4 }, (_, i) =>
        scheduler.run("canvas", i, abort.signal, async () => {
          active++;
          peak = Math.max(peak, active);
          await block;
          active--;
        }),
      );
      await scheduler.run("text", 0, abort.signal, async () => {});
      expect(active).toBe(1);
      const stopped = new AbortController();
      const idle = scheduler.run("idle", 0, stopped.signal, async () =>
        vi.fn(),
      );
      stopped.abort(new Error("cancelled"));
      await expect(idle).rejects.toThrow("cancelled");
      finish();
      await Promise.all(frames);
      expect(peak).toBe(1);
    },
  );

  it("evicts lower-priority surfaces, protects the source of a crop, and resets backing stores", () => {
    const make = () => {
      const canvas = document.createElement("canvas");
      vi.spyOn(canvas, "getContext").mockReturnValue({
        clearRect: vi.fn(),
      } as unknown as CanvasRenderingContext2D);
      return canvas;
    };
    expect(pdfCanvasBudget({ deviceMemory: 2 })).toBe(64 * 1024 * 1024);
    expect(
      pdfCanvasBudget({ userAgent: "AppleWebKit Safari Version/17" }),
    ).toBe(96 * 1024 * 1024);
    const manager = new PdfVramManager(200 * 100 * 4);
    const source = make(),
      extra = make(),
      crop = make();
    const lost = vi.fn();
    expect(manager.reserve(source, 100, 100, 1, 1, 0, vi.fn())).toBe(1);
    expect(manager.reserve(extra, 100, 100, 1, 1, 3, lost)).toBe(1);
    expect(manager.reserve(crop, 100, 100, 1, 1, -2, vi.fn(), source)).toBe(1);
    expect(lost).toHaveBeenCalledOnce();
    expect(extra.width).toBe(0);
    expect(manager.bytes).toBe(manager.limit);
    manager.release(source);
    manager.release(crop);
    expect(manager.bytes).toBe(0);
    expect(crop.height).toBe(0);
  });

  it("reuses eight recently requested worker pages without fetching an evicted page to clean it", async () => {
    const cleanup = Array.from({ length: 12 }, () => vi.fn());
    const getPage = vi.fn(async (n: number) => ({ cleanup: cleanup[n] }));
    const pool = new PdfWorkerPages({ getPage } as unknown as PdfDocument);
    for (let i = 1; i <= 8; i++) await pool.get(i);
    await pool.get(1);
    await pool.get(9);
    expect(cleanup[2]).toHaveBeenCalledOnce();
    expect(cleanup[1]).not.toHaveBeenCalled();
    pool.retainOnly(9);
    await Promise.resolve();
    expect(cleanup[1]).toHaveBeenCalledOnce();
    expect(getPage).toHaveBeenCalledTimes(9);
  });

  it("reclaims a scheduler slot when a running job hangs after abort or times out", async () => {
    const scheduler = new PdfRenderScheduler(true, {
      jobTimeoutMs: 60,
      abortGraceMs: 20,
    });
    const stuckAbort = new AbortController();
    const hung = scheduler.run("canvas", 0, stuckAbort.signal, () => new Promise<void>(() => {}));
    const okAbort = new AbortController();
    const next = scheduler.run("canvas", 0, okAbort.signal, async () => "painted");
    stuckAbort.abort(new Error("cancelled"));
    await expect(hung).rejects.toThrow("cancelled");
    await expect(next).resolves.toBe("painted");

    const timedOut = scheduler.run("canvas", 0, okAbort.signal, () => new Promise<void>(() => {}));
    const afterTimeout = scheduler.run("canvas", 0, okAbort.signal, async () => "recovered");
    await expect(timedOut).rejects.toThrow(/timed out/i);
    await expect(afterTimeout).resolves.toBe("recovered");
  });

  it("updates canvas reservation priority in place without clearing pixels and scales down visible pages", () => {
    const make = () => {
      const canvas = document.createElement("canvas");
      canvas.width = 100;
      canvas.height = 100;
      vi.spyOn(canvas, "getContext").mockReturnValue({
        clearRect: vi.fn(),
      } as unknown as CanvasRenderingContext2D);
      return canvas;
    };
    const manager = new PdfVramManager(100 * 100 * 4);
    const primary = make();
    const other = make();
    expect(manager.reserve(primary, 100, 100, 1, 1, 2, vi.fn())).toBe(1);
    manager.setPriority(primary, 0);
    expect(primary.width).toBe(100);
    // A priority-1 neighbor cannot evict a promoted priority-0 primary page.
    expect(manager.reserve(other, 100, 100, 1, 1, 1, vi.fn())).toBe(0);
    expect(primary.width).toBe(100);
    manager.release(primary);
    // Tight budget scales priority-0 down to 0.5x instead of failing blank.
    const tight = new PdfVramManager(60 * 60 * 4);
    expect(tight.reserve(primary, 100, 100, 1, 1, 0, vi.fn())).toBeCloseTo(0.6, 5);
    expect(tight.reserve(other, 100, 100, 1, 1, 1, vi.fn())).toBe(0);
  });
});
