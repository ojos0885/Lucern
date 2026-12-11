import React from "react";
import { act, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PdfRenderScheduler } from "@/lib/pdf-render-scheduler";
import { pdfVram } from "@/lib/pdf-vram-manager";
import { loadPdfjs, outputScale, type PdfDocument } from "@/lib/pdfjs-loader";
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
      async render() {
        pdfMocks.textRenderCalls += 1;
      }
      cancel() {
        pdfMocks.textCancelCalls += 1;
      }
    },
  };
});

function makeTestDoc(): PdfDocument {
  return {
    getPage: async (locator: number) => ({
      getViewport: ({ scale }: { scale: number }) => ({
        width: 600 * scale,
        height: 840 * scale,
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
      getTextContent: async () => ({ items: [{ str: "Hello 60fps" }] }),
      getOperatorList: async () => ({ fnArray: [], argsArray: [] }),
      cleanup: () => undefined,
    }),
  } as unknown as PdfDocument;
}

beforeEach(() => {
  pdfMocks.canvasRenderCalls = 0;
  pdfMocks.canvasRenderByPage.clear();
  pdfMocks.textRenderCalls = 0;
  pdfMocks.textCancelCalls = 0;
  pdfMocks.ratios.clear();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    clearRect: vi.fn(),
  } as unknown as CanvasRenderingContext2D);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("P2.6 Track T1 — PDF Engine 60fps Zero-Stutter Refactor", () => {
  it("retains painted canvas, VRAM, and textLayer across active/movingFast/isScrolling toggles when keepAlive is true", async () => {
    const doc = makeTestDoc();
    const releaseSpy = vi.spyOn(pdfVram, "release");

    const view = render(
      <PdfPage
        doc={doc}
        materialId="mat-keepalive"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active
        keepAlive
        isScrolling={false}
        movingFast={false}
        priority={0}
        annotations={[]}
        inkKey="mat-keepalive:1"
      />,
    );

    const canvas = () => view.container.querySelector("canvas");
    const textLayer = () =>
      view.container.querySelector<HTMLDivElement>(".textLayer")!;

    await waitFor(() =>
      expect(canvas()?.dataset.readerPdfPainted).toBe("true"),
    );
    await waitFor(() => expect(pdfMocks.textRenderCalls).toBe(1));

    const replaceChildrenSpy = vi.spyOn(textLayer(), "replaceChildren");
    releaseSpy.mockClear();
    replaceChildrenSpy.mockClear();

    // Simulate page becoming non-active while still inside CACHE_MARGIN during fast scroll
    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-keepalive"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active={false}
        keepAlive
        isScrolling
        movingFast
        priority={1}
        annotations={[]}
        inkKey="mat-keepalive:1"
      />,
    );

    await act(async () => {
      await new Promise(resolve => setTimeout(resolve, 40));
    });

    expect(canvas()).not.toBeNull();
    expect(canvas()?.dataset.readerPdfPainted).toBe("true");
    expect(releaseSpy).not.toHaveBeenCalled();
    expect(replaceChildrenSpy).toHaveBeenCalled();
    expect(textLayer().childElementCount).toBe(0);

    // Return to active primary page: must reuse kept canvas (0 canvas re-renders) and rebuild .textLayer
    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-keepalive"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active
        keepAlive
        isScrolling={false}
        movingFast={false}
        priority={0}
        annotations={[]}
        inkKey="mat-keepalive:1"
      />,
    );

    await waitFor(() => expect(pdfMocks.textRenderCalls).toBe(2));
    expect(pdfMocks.canvasRenderCalls).toBe(1);

    // Leaving keepAlive window releases VRAM and clears textLayer
    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-keepalive"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active={false}
        keepAlive={false}
        isScrolling={false}
        movingFast={false}
        priority={1}
        annotations={[]}
        inkKey="mat-keepalive:1"
      />,
    );

    await waitFor(() => expect(releaseSpy).toHaveBeenCalled());
    expect(canvas()).toBeNull();
  });

  it("keeps page 1 cached and painted via CACHE_MARGIN=3 when scrolling 1 -> 4 -> 1", async () => {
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
        unitCount={10}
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
    const page1Canvas = root.querySelector('[data-reader-unit="1"] canvas');
    expect(pdfMocks.canvasRenderByPage.get(1)).toBe(1);

    // Scroll to page 4 (distance === 3 <= CACHE_MARGIN)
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

    // Page 1 remains mounted and painted inside CACHE_MARGIN=3
    expect(root.querySelector('[data-reader-unit="1"] canvas')).toBe(
      page1Canvas,
    );
    expect(
      root
        .querySelector('[data-reader-unit="1"] canvas')
        ?.getAttribute("data-reader-pdf-painted"),
    ).toBe("true");

    // Scroll back to page 1: zero extra renders on page 1
    root.scrollTop = 0;
    await act(async () => {
      fireEvent.scroll(root);
      await new Promise<void>(resolve =>
        window.requestAnimationFrame(() => resolve()),
      );
      await new Promise(resolve => setTimeout(resolve, 160));
    });

    expect(root.querySelector('[data-reader-unit="1"] canvas')).toBe(
      page1Canvas,
    );
    expect(pdfMocks.canvasRenderByPage.get(1)).toBe(1);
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
