import React from "react";
import { act, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PdfRenderScheduler, pdfScheduler } from "@/lib/pdf-render-scheduler";
import { PdfVramManager, pdfVram } from "@/lib/pdf-vram-manager";
import { loadPdfjs, outputScale, type PdfDocument } from "@/lib/pdfjs-loader";
import { fetchPageOcrBlocks } from "@/features/reading-patches/transport/ocr-blocks-client";
import { PdfPage } from "@/components/reading/PdfPage";
import { PdfDocumentView } from "@/components/reading/PdfDocumentView";
import ReadingProgressLine from "@/components/reading/ReadingProgressLine";

const pdfMocks = vi.hoisted(() => ({
  canvasRenderCalls: 0,
  canvasRenderByPage: new Map<number, number>(),
  textRenderCalls: 0,
  textCancelCalls: 0,
  workerSrcAssigned: "",
  ratios: new Map<number, number>(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
  }),
}));

vi.mock("@/features/reading-patches/components/PdfRegionPatchOverlay", () => ({
  PdfRegionPatchOverlay: () => null,
}));

vi.mock("@/features/reading-patches/transport/ocr-blocks-client", () => ({
  fetchPageOcrBlocks: vi.fn(async () => ({ blocks: [] })),
}));

vi.mock("pdfjs-dist/legacy/build/pdf.mjs", () => {
  const GlobalWorkerOptions = { workerSrc: "" };
  return {
    GlobalWorkerOptions,
    OPS: {
      save: 10,
      restore: 11,
      transform: 12,
      paintFormXObjectBegin: 13,
      paintFormXObjectEnd: 14,
      paintImageXObject: 85,
    },
    getDocument: () => ({
      destroy: async () => undefined,
      promise: Promise.resolve({
        getPage: async (locator: number) => ({
          getViewport: ({ scale }: { scale: number }) => ({
            width: 600 * scale,
            height: 600 * (pdfMocks.ratios.get(locator) ?? 1.4) * scale,
            transform: [scale, 0, 0, -scale, 0, 840 * scale],
          }),
          render: () => {
            pdfMocks.canvasRenderCalls += 1;
            pdfMocks.canvasRenderByPage.set(
              locator,
              (pdfMocks.canvasRenderByPage.get(locator) ?? 0) + 1,
            );
            return { promise: Promise.resolve(), cancel: () => undefined };
          },
          getTextContent: async () => ({ items: [{ str: `Page ${locator}` }] }),
          getOperatorList: async () => ({ fnArray: [], argsArray: [] }),
          cleanup: () => undefined,
        }),
      }),
    }),
    TextLayer: class {
      constructor(private options: { container: HTMLElement }) {}
      async render() {
        this.options.container.append(document.createElement("span"));
        pdfMocks.textRenderCalls += 1;
      }
      cancel() {
        pdfMocks.textCancelCalls += 1;
      }
    },
  };
});

function makeTestDoc(
  renderTask?: (input: { canvas: HTMLCanvasElement }) => { promise: Promise<void>; cancel: () => void },
  scanned = false,
): PdfDocument {
  return {
    getPage: async (locator: number) => ({
      getViewport: ({ scale }: { scale: number }) => ({
        width: 600 * scale,
        height: 840 * scale,
        transform: [scale, 0, 0, -scale, 0, 840 * scale],
      }),
      render: renderTask ?? (() => {
        pdfMocks.canvasRenderCalls += 1;
        pdfMocks.canvasRenderByPage.set(
          locator,
          (pdfMocks.canvasRenderByPage.get(locator) ?? 0) + 1,
        );
        return { promise: Promise.resolve(), cancel: () => undefined };
      }),
      getTextContent: async () => ({ items: scanned ? [] : [{ str: "Hello 60fps" }] }),
      getOperatorList: async () => ({ fnArray: [], argsArray: [] }),
      cleanup: () => undefined,
    }),
  } as unknown as PdfDocument;
}

const putImageData = vi.fn();

beforeEach(() => {
  putImageData.mockClear();
  pdfMocks.canvasRenderCalls = 0;
  pdfMocks.canvasRenderByPage.clear();
  pdfMocks.textRenderCalls = 0;
  pdfMocks.textCancelCalls = 0;
  pdfMocks.ratios.clear();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    clearRect: vi.fn(),
    drawImage: vi.fn(),
    fillRect: vi.fn(),
    getImageData: (_x: number, _y: number, width: number, height: number) => ({ width, height }),
    putImageData,
  } as unknown as CanvasRenderingContext2D);
});

afterEach(() => {
  pdfScheduler.setScrolling(false);
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("P2.6 Track T1 — PDF Engine 60fps Zero-Stutter Refactor", () => {
  it("retains geometry, parsed data and selectable text with zero inactive canvases, then shows pixels synchronously on return", async () => {
    const doc = makeTestDoc();
    const getPage = vi.spyOn(doc, "getPage");
    const read = vi.spyOn(pdfVram, "readPreview");
    const page = (active: boolean, retain = true) => (
      <PdfPage
        doc={doc}
        materialId="mat-retained"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active={active}
        retain={retain}
        isScrolling={!active}
        movingFast={!active}
        priority={active ? 0 : 1}
        annotations={[]}
      />
    );
    const view = render(page(true));
    const canvas = () => view.container.querySelector("canvas");
    const root = view.container.querySelector<HTMLElement>("[data-reader-unit]")!;
    const text = root.querySelector<HTMLDivElement>(".textLayer")!;
    await waitFor(() => expect(canvas()?.dataset.readerPdfPainted).toBe("true"));
    await waitFor(() => expect(read).toHaveBeenCalledOnce());
    await waitFor(() => expect(text.firstChild).not.toBeNull());
    const first = canvas()!;
    const height = root.style.height;
    const span = text.firstChild;
    const clear = vi.spyOn(text, "replaceChildren");
    expect(pdfVram.bytes).toBeGreaterThan(0);

    view.rerender(page(false));
    expect(canvas()).toBeNull();
    expect(first.width).toBe(0);
    expect(first.height).toBe(0);
    expect(first.dataset.readerPdfPainted).toBeUndefined();
    expect(pdfVram.bytes).toBe(0);
    expect(root.style.height).toBe(height);
    expect(text.firstChild).toBe(span);
    expect(clear).not.toHaveBeenCalled();

    view.rerender(page(true));
    expect(canvas()).not.toBe(first);
    expect(canvas()?.dataset.readerPdfPainted).toBe("preview");
    expect(canvas()?.height).toBe(320);
    expect(putImageData).toHaveBeenCalledWith(read.mock.results[0].value, 0, 0);
    await waitFor(() => expect(canvas()?.dataset.readerPdfPainted).toBe("true"));
    expect(canvas()!.height).toBeGreaterThan(320);
    expect(pdfMocks.canvasRenderCalls).toBe(2);
    expect(getPage).toHaveBeenCalledOnce();
    expect(text.firstChild).toBe(span);
    expect(pdfMocks.textRenderCalls).toBe(1);

    view.rerender(page(false, false));
    expect(canvas()).toBeNull();
    expect(pdfVram.bytes).toBe(0);
    expect(text.childElementCount).toBe(0);
    view.rerender(page(true));
    expect(canvas()?.dataset.readerPdfPainted).toBeUndefined();
    await waitFor(() => expect(canvas()?.dataset.readerPdfPainted).toBe("true"));
    expect(getPage).toHaveBeenCalledTimes(2);
    expect(putImageData).toHaveBeenCalledOnce();
  });

  it("reserves scratch and filtered pixels before painting and keeps the old display until commit", () => {
    const bytes = 100 * 100 * 4;
    const manager = new PdfVramManager(4 * bytes);
    const display = document.createElement("canvas");
    const scratch = document.createElement("canvas");
    const evict = vi.fn();
    display.width = display.height = 100;
    expect(manager.reserve(display, 100, 100, 1, 1, 1, evict)).toBe(1);
    expect(manager.reservePaint(display, scratch, 100, 100, 1, 0, vi.fn())).toBe(1);
    expect(manager.bytes).toBe(manager.limit);
    expect(evict).not.toHaveBeenCalled();
    expect(display.width).toBe(100);
    expect(manager.commitPaint(scratch, display, evict)).toBe(true);
    expect(scratch.width).toBe(0);
    expect(manager.bytes).toBe(2 * bytes);
    // An oversized replacement cannot evict its own fallback frame.
    expect(manager.reservePaint(display, scratch, 900, 900, 1, 1, vi.fn())).toBe(0);
    expect(evict).not.toHaveBeenCalled();
    expect(manager.commitPaint(scratch, display, evict)).toBe(false);
    expect(display.width).toBe(100);
    expect(manager.bytes).toBe(2 * bytes);
    manager.release(display);
    expect(manager.bytes).toBe(0);
  });

  it("cancels pending OCR on deactivation, ignores its late result and keeps the completed replacement", async () => {
    const doc = makeTestDoc(undefined, true);
    const ocr = vi.mocked(fetchPageOcrBlocks);
    const output = (text: string) => ({
      material_id: "scan",
      locator: 1,
      blocks: [{ text, bbox: [100, 100, 500, 130] as [number, number, number, number] }],
    });
    let settle!: (response: ReturnType<typeof output>) => void;
    ocr.mockImplementationOnce(() => new Promise((resolve) => { settle = resolve; }));
    ocr.mockResolvedValueOnce(output("fresh text"));
    const page = (active: boolean) => (
      <PdfPage
        doc={doc}
        materialId="scan"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active={active}
        retain
        annotations={[]}
      />
    );
    const view = render(page(true));
    const text = view.container.querySelector(".textLayer")!;
    await waitFor(() => expect(ocr).toHaveBeenCalledOnce());
    const signal = ocr.mock.calls[0][2]?.signal;
    view.rerender(page(false));
    expect(signal?.aborted).toBe(true);
    view.rerender(page(true));
    await waitFor(() => expect(text).toHaveTextContent("fresh text"));
    const renderedSpan = text.firstChild;
    await act(async () => { settle(output("late text")); });
    expect(text).not.toHaveTextContent("late text");
    view.rerender(page(false));
    expect(text.firstChild).toBe(renderedSpan);
    view.rerender(page(true));
    expect(text.firstChild).toBe(renderedSpan);
    expect(ocr).toHaveBeenCalledTimes(2);
  });

  it("promotes a queued neighbour during scroll and covers a reversal before the first idle slot", async () => {
    const doc = makeTestDoc();
    pdfScheduler.setScrolling(true);
    const page = (priority: number, active = true) => (
      <PdfPage
        doc={doc}
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active={active}
        retain
        movingFast
        priority={priority}
        annotations={[]}
      />
    );
    const view = render(page(1));
    const canvas = () => view.container.querySelector("canvas");
    await act(async () => { await Promise.resolve(); });
    expect(pdfMocks.canvasRenderCalls).toBe(0);
    view.rerender(page(0));
    await waitFor(() => expect(canvas()?.dataset.readerPdfPainted).toBe("true"));
    expect(pdfScheduler.isScrolling()).toBe(true);
    view.rerender(page(1, false));
    expect(canvas()).toBeNull();
    expect(pdfVram.bytes).toBe(0);
    view.rerender(page(0));
    expect(canvas()?.dataset.readerPdfPainted).toBe("preview");
    expect(putImageData).toHaveBeenCalledOnce();
    await waitFor(() => expect(canvas()?.dataset.readerPdfPainted).toBe("true"));
    expect(pdfMocks.canvasRenderCalls).toBe(2);
    expect(pdfMocks.textRenderCalls).toBe(0);
    pdfScheduler.setScrolling(false);
  });

  it("fits a primary zoom replacement inside 64 MiB even with a live filter and a protected old frame", () => {
    const manager = new PdfVramManager(64 * 1024 * 1024);
    const display = document.createElement("canvas");
    const scratch = document.createElement("canvas");
    const evict = vi.fn();
    expect(manager.reservePaint(display, scratch, 2400, 3400, 1, 0, evict)).toBeGreaterThan(0);
    expect(manager.commitPaint(scratch, display, evict)).toBe(true);
    const previous = display.height;
    const dpr = manager.reservePaint(display, scratch, 3600, 5100, 1, 0, evict);
    expect(dpr).toBeGreaterThan(0);
    expect(dpr).toBeLessThan(0.5);
    expect(manager.bytes).toBeLessThanOrEqual(manager.limit);
    expect(display.height).toBe(previous);
    expect(evict).not.toHaveBeenCalled();
    expect(manager.commitPaint(scratch, display, evict)).toBe(true);
    expect(display.height).toBeGreaterThan(320);
    expect(manager.bytes).toBe(display.width * display.height * 8);
    manager.release(display);
    expect(manager.bytes).toBe(0);
  });

  it("frees a stalled scratch immediately and lets a remounted page paint even if cancel never settles", async () => {
    const cancel = vi.fn();
    let scratch!: HTMLCanvasElement;
    const doc = makeTestDoc(({ canvas }) => {
      scratch = canvas;
      return { promise: new Promise<void>(() => {}), cancel };
    });
    const page = (active: boolean, document = doc) => (
      <PdfPage
        doc={document}
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active={active}
        retain
        annotations={[]}
      />
    );
    const view = render(page(true));
    await waitFor(() => expect(scratch?.height).toBeGreaterThan(0));
    expect(pdfVram.bytes).toBeGreaterThan(0);
    view.rerender(page(false));
    expect(cancel).toHaveBeenCalledOnce();
    expect(scratch.width).toBe(0);
    expect(scratch.height).toBe(0);
    expect(pdfVram.bytes).toBe(0);
    expect(view.container.querySelector("canvas")).toBeNull();
    view.rerender(page(true, makeTestDoc()));
    await waitFor(() => {
      expect(view.container.querySelector("canvas")?.dataset.readerPdfPainted).toBe("true");
    });
    view.unmount();
    expect(pdfVram.bytes).toBe(0);
  });

  it("bounds a 582-page window and repaints 1 → 4 → 1 without dropping the retained text", async () => {
    const GAP = 16;
    const containerWidth = 648;
    const viewportHeight = 500;
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        disconnect() {}
      },
    );
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(
      function (this: HTMLElement) {
        return this.classList.contains("dt-reader-scroll") ? viewportHeight : 0;
      },
    );
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(
      function (this: HTMLElement) {
        return this.classList.contains("dt-reader-scroll") ? containerWidth : 0;
      },
    );
    vi.spyOn(
      HTMLElement.prototype,
      "getBoundingClientRect",
    ).mockImplementation(function (this: HTMLElement) {
      if (this.classList.contains("dt-reader-scroll")) {
        return new DOMRect(0, 0, containerWidth, viewportHeight);
      }
      if (this.dataset.readerUnit) {
        const root = this.closest<HTMLElement>(".dt-reader-scroll")!;
        const top =
          GAP + Number.parseFloat(this.parentElement?.style.top || "0");
        return new DOMRect(
          24,
          top - root.scrollTop,
          Number.parseFloat(this.style.width) || 600,
          Number.parseFloat(this.style.height) || 840,
        );
      }
      return new DOMRect(0, 0, 600, 840);
    });

    const view = render(
      <PdfDocumentView
        materialId="mat-cache-margin"
        unitCount={582}
        annotations={[]}
        jump={null}
        onSelection={vi.fn()}
      />,
    );

    const root = view.container.querySelector<HTMLElement>(".dt-reader-scroll")!;
    let scrollTop = 0;
    Object.defineProperty(root, "scrollTop", {
      configurable: true,
      get: () => scrollTop,
      set: (value: number) => {
        const spacer = root.querySelector<HTMLElement>("[data-layout-revision]");
        const contentHeight = spacer
          ? Number.parseFloat(spacer.style.height) + GAP * 2
          : viewportHeight;
        scrollTop = Math.max(0, Math.min(value, contentHeight - viewportHeight));
      },
    });
    Object.defineProperty(root, "scrollHeight", {
      configurable: true,
      get: () => {
        const spacer = root.querySelector<HTMLElement>("[data-layout-revision]");
        return spacer
          ? Number.parseFloat(spacer.style.height) + GAP * 2
          : viewportHeight;
      },
    });

    await waitFor(() =>
      expect(
        root
          .querySelector('[data-reader-unit="1"] canvas')
          ?.getAttribute("data-reader-pdf-painted"),
      ).toBe("true"),
    );
    const page1 = root.querySelector<HTMLElement>('[data-reader-unit="1"]')!;
    const page1Canvas = page1.querySelector("canvas")!;
    await waitFor(() => expect(page1.querySelector(".textLayer span")).not.toBeNull());
    const page1Span = page1.querySelector(".textLayer span");
    expect(pdfMocks.canvasRenderByPage.get(1)).toBe(1);

    // Page 4 is at the edge of the retained window.
    const page4 = root.querySelector<HTMLElement>('[data-reader-unit="4"]')!;
    const page4Top =
      GAP + Number.parseFloat(page4.parentElement?.style.top || "0");
    root.scrollTop = page4Top + 100;
    await act(async () => {
      fireEvent.scroll(root);
      await new Promise<void>(resolve =>
        window.requestAnimationFrame(() => resolve()),
      );
      await new Promise(resolve => setTimeout(resolve, 160));
    });

    await waitFor(() =>
      expect(
        root
          .querySelector('[data-reader-unit="4"] canvas')
          ?.getAttribute("data-reader-pdf-painted"),
      ).toBe("true"),
    );

    // Keep the layout and text, drop the actual display and its backing store.
    expect(root.querySelector('[data-reader-unit="1"]')).toBe(page1);
    expect(page1.querySelector("canvas")).toBeNull();
    expect(page1Canvas.width).toBe(0);
    expect(page1Canvas.height).toBe(0);
    expect(page1.querySelector(".textLayer span")).toBe(page1Span);
    expect(root.querySelectorAll("[data-reader-unit] canvas").length).toBeLessThanOrEqual(3);
    expect(root.querySelectorAll("[data-reader-unit]").length).toBeLessThanOrEqual(7);

    // A new canvas paints from the retained page on reversal.
    root.scrollTop = 0;
    await act(async () => {
      fireEvent.scroll(root);
      await new Promise<void>(resolve =>
        window.requestAnimationFrame(() => resolve()),
      );
      await new Promise(resolve => setTimeout(resolve, 160));
    });

    await waitFor(() =>
      expect(page1.querySelector("canvas")?.dataset.readerPdfPainted).toBe("true"),
    );
    expect(page1.querySelector("canvas")).not.toBe(page1Canvas);
    expect(page1.querySelector(".textLayer span")).toBe(page1Span);
    expect(pdfMocks.canvasRenderByPage.get(1)).toBe(2);
  });

  it("previews zoom immediately and paints once at 140ms after the last change without a second pane delay", async () => {
    vi.stubGlobal("ResizeObserver", class {
      observe() {}
      disconnect() {}
    });
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(500);
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(648);
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 648, 500));
    const documentAt = (zoomScale: number) => (
      <PdfDocumentView
        materialId="mat-zoom"
        unitCount={1}
        annotations={[]}
        jump={null}
        zoomScale={zoomScale}
        onSelection={vi.fn()}
      />
    );
    const view = render(documentAt(1));
    const canvas = () => view.container.querySelector("canvas")!;
    await waitFor(() => expect(canvas()?.dataset.readerPdfPainted).toBe("true"));
    const host = view.container.querySelector<HTMLElement>("[data-layout-revision]")!;
    const initialWidth = canvas().width;
    vi.useFakeTimers();
    view.rerender(documentAt(1.25));
    expect(host.style.transform).toBe("scale(1.25)");
    await act(async () => { await vi.advanceTimersByTimeAsync(100); });
    view.rerender(documentAt(1.5));
    await act(async () => { await vi.advanceTimersByTimeAsync(139); });
    expect(host.style.transform).toBe("scale(1.5)");
    expect(canvas().width).toBe(initialWidth);
    expect(canvas().dataset.readerPdfPainted).toBe("true");
    expect(pdfMocks.canvasRenderByPage.get(1)).toBe(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(host.style.transform).toBe("");
    expect(canvas().width).toBeGreaterThan(initialWidth);
    expect(pdfMocks.canvasRenderByPage.get(1)).toBe(2);
    await act(async () => { await vi.advanceTimersByTimeAsync(200); });
    expect(pdfMocks.canvasRenderByPage.get(1)).toBe(2);
  });

  it("enforces desktop concurrency { canvas: 1, text: 1, idle: 1 } and yields via macrotask in releaseSlot()", async () => {
    const scheduler = new PdfRenderScheduler(false);
    const abort = new AbortController();

    let activeText = 0;
    let peakText = 0;
    let releaseText!: () => void;
    const textGate = new Promise<void>(resolve => {
      releaseText = resolve;
    });

    const t1 = scheduler.run("text", 0, abort.signal, async () => {
      activeText += 1;
      peakText = Math.max(peakText, activeText);
      await textGate;
      activeText -= 1;
    });
    const t2 = scheduler.run("text", 1, abort.signal, async () => {
      activeText += 1;
      peakText = Math.max(peakText, activeText);
      activeText -= 1;
    });

    await Promise.resolve();
    await Promise.resolve();
    expect(activeText).toBe(1);
    releaseText();
    await Promise.all([t1, t2]);
    expect(peakText).toBe(1);

    // Macrotask yield verification in releaseSlot()
    let finishCanvas1!: () => void;
    const canvas1Gate = new Promise<void>(resolve => {
      finishCanvas1 = resolve;
    });
    let canvas2Started = false;

    const c1 = scheduler.run("canvas", 0, abort.signal, async () => {
      await canvas1Gate;
    });
    const c2 = scheduler.run("canvas", 1, abort.signal, async () => {
      canvas2Started = true;
    });

    await Promise.resolve();
    await Promise.resolve();
    finishCanvas1();
    await c1;
    // Flush microtasks only — canvas2 must NOT start synchronously in releaseSlot()
    await Promise.resolve();
    await Promise.resolve();
    expect(canvas2Started).toBe(false);

    // Macrotask turn runs setTimeout(..., 0) and starts canvas2
    await c2;
    expect(canvas2Started).toBe(true);
  });

  it("normalizes GlobalWorkerOptions.workerSrc to an absolute URL and caps Electron outputScale at 1.5", async () => {
    const pdfjs = await loadPdfjs();
    expect(pdfjs.GlobalWorkerOptions.workerSrc).toContain("pdf.worker.min.mjs");
    expect(() =>
      new URL(pdfjs.GlobalWorkerOptions.workerSrc, window.location.origin),
    ).not.toThrow();

    vi.stubGlobal("devicePixelRatio", 3);
    vi.stubGlobal("navigator", {
      userAgent:
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Electron/31.0.0 Chrome/126.0.0.0",
    });
    expect(outputScale()).toBe(1.5);

    vi.stubGlobal("navigator", {
      userAgent:
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0.0.0 Safari/537.36",
    });
    expect(outputScale()).toBe(2);
  });

  it("caches maxScroll in ReadingProgressLine, fast-paths scroll events, and removes transform transition", async () => {
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        disconnect() {}
      },
    );

    const scroller = document.createElement("div");
    scroller.className = "dt-reader-scroll";
    const child = document.createElement("div");
    scroller.appendChild(child);
    document.body.appendChild(scroller);

    let scrollTop = 0;
    let scrollHeightReads = 0;
    Object.defineProperty(scroller, "clientHeight", {
      configurable: true,
      get: () => 500,
    });
    Object.defineProperty(scroller, "scrollHeight", {
      configurable: true,
      get: () => {
        scrollHeightReads += 1;
        return 2000;
      },
    });
    Object.defineProperty(scroller, "scrollTop", {
      configurable: true,
      get: () => scrollTop,
      set: (v: number) => {
        scrollTop = v;
      },
    });
    scroller.getClientRects = () =>
      [{ width: 800, height: 500 }] as unknown as DOMRectList;

    const matchesSpy = vi.spyOn(HTMLElement.prototype, "matches");
    const { container, unmount } = render(<ReadingProgressLine />);

    await act(async () => {
      await new Promise<void>(resolve =>
        window.requestAnimationFrame(() => resolve()),
      );
    });

    const bar = container.querySelector<HTMLDivElement>("[aria-hidden] > div")!;
    expect(bar.style.transition).toBe("opacity 120ms linear");
    expect(bar.style.transition).not.toContain("transform");
    expect(scrollHeightReads).toBeGreaterThanOrEqual(1);

    scrollHeightReads = 0;
    matchesSpy.mockClear();

    for (const pos of [300, 600, 900]) {
      scroller.scrollTop = pos;
      await act(async () => {
        fireEvent.scroll(scroller);
        await new Promise<void>(resolve =>
          window.requestAnimationFrame(() => resolve()),
        );
      });
    }

    expect(scrollHeightReads).toBe(0);
    expect(matchesSpy).not.toHaveBeenCalled();
    expect(bar.style.transform).toBe("scaleX(0.6)");
    expect(bar.style.opacity).toBe("1");

    unmount();
    scroller.remove();
  });

  it("recovers maxScroll and re-observes firstElementChild when content loads after initial zero-scroll bind", async () => {
    const observed: Element[] = [];
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe(el: Element) {
          observed.push(el);
        }
        disconnect() {}
      },
    );

    const scroller = document.createElement("div");
    scroller.className = "dt-reader-scroll";
    const spinner = document.createElement("div");
    scroller.appendChild(spinner);
    document.body.appendChild(scroller);

    let scrollTop = 0;
    let currentScrollHeight = 500;
    let scrollHeightReads = 0;
    Object.defineProperty(scroller, "clientHeight", {
      configurable: true,
      get: () => 500,
    });
    Object.defineProperty(scroller, "scrollHeight", {
      configurable: true,
      get: () => {
        scrollHeightReads += 1;
        return currentScrollHeight;
      },
    });
    Object.defineProperty(scroller, "scrollTop", {
      configurable: true,
      get: () => scrollTop,
      set: (v: number) => {
        scrollTop = v;
      },
    });
    scroller.getClientRects = () =>
      [{ width: 800, height: 500 }] as unknown as DOMRectList;

    const { container, unmount } = render(<ReadingProgressLine />);
    await act(async () => {
      await new Promise<void>(resolve =>
        window.requestAnimationFrame(() => resolve()),
      );
    });

    // Simulate document loading after initial bind: spinner replaced and scrollHeight grows
    const docContent = document.createElement("div");
    scroller.replaceChildren(docContent);
    currentScrollHeight = 2000;
    observed.length = 0;
    scrollHeightReads = 0;

    scroller.scrollTop = 300;
    await act(async () => {
      fireEvent.scroll(scroller);
      await new Promise<void>(resolve =>
        window.requestAnimationFrame(() => resolve()),
      );
    });

    const bar = container.querySelector<HTMLDivElement>("[aria-hidden] > div")!;
    expect(bar.style.transform).toBe("scaleX(0.2)");
    expect(bar.style.opacity).toBe("1");
    expect(observed).toContain(docContent);
    expect(scrollHeightReads).toBe(1);

    // Subsequent scrolls use the newly cached maxScroll with 0 scrollHeight reads
    scrollHeightReads = 0;
    scroller.scrollTop = 750;
    await act(async () => {
      fireEvent.scroll(scroller);
      await new Promise<void>(resolve =>
        window.requestAnimationFrame(() => resolve()),
      );
    });
    expect(scrollHeightReads).toBe(0);
    expect(bar.style.transform).toBe("scaleX(0.5)");

    unmount();
    scroller.remove();
  });
});
