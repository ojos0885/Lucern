import React, { Profiler } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";
import { PdfRenderScheduler, pdfScheduler } from "@/lib/pdf-render-scheduler";
import { pdfVram } from "@/lib/pdf-vram-manager";
import type { PdfDocument } from "@/lib/pdfjs-loader";
import type { MaterialDetail } from "@/lib/reading-api";
import { PdfPage } from "@/components/reading/PdfPage";
import { PdfDocumentView } from "@/components/reading/PdfDocumentView";

const pdfMocks = vi.hoisted(() => ({
  canvasRenderCalls: 0,
  textRenderCalls: 0,
  textCancelCalls: 0,
  ratios: new Map<number, number>(),
  customGetTextContent: null as (() => Promise<{ items: Array<{ str: string }> }>) | null,
}));

const readerMocks = vi.hoisted(() => {
  const material: MaterialDetail = {
    material_id: "rm_e15b_perf",
    title: "E1.5b Scroll Perf Paper",
    filename: "e15b-perf.pdf",
    unit: "page",
    unit_count: 12,
    mime: "application/pdf",
    byte_size: 2048,
    char_count: 8192,
    created_at: 1,
    has_raw_view: true,
    render_mode: "pdf",
    extractor: "pymupdf",
    source_type: "pdf",
    material_kind: "paper",
    revision: 1,
    annotation_count: 0,
    unit_refs: [],
    outline: [],
    outline_text: "",
  };
  return {
    material,
    pdfVisibleLocator: null as ((locator: number) => void) | null,
    getReadingPosition: vi.fn(async () => ({
      locator: 1,
      source_anchor: "",
      percentage: 0,
    })),
    saveReadingPosition: vi.fn(async () => ({
      locator: 1,
      source_anchor: "",
      percentage: 0,
    })),
  };
});

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "en" },
  }),
}));

vi.mock("@/features/reading-patches/components/PdfRegionPatchOverlay", () => ({
  PdfRegionPatchOverlay: ({ locator }: { locator: number }) => (
    <div data-testid={`patch-overlay-${locator}`} data-patch-overlay={String(locator)} />
  ),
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
            return { promise: Promise.resolve(), cancel: () => undefined };
          },
          getTextContent: async () => ({ items: [{ str: `Page ${locator}` }] }),
          getOperatorList: async () => ({ fnArray: [], argsArray: [] }),
          cleanup: () => undefined,
        }),
      }),
    }),
    TextLayer: class {
      private container: HTMLElement;
      constructor(opts: { container: HTMLElement }) {
        this.container = opts.container;
      }
      async render() {
        pdfMocks.textRenderCalls += 1;
        const span = document.createElement("span");
        span.textContent = "Rendered line";
        this.container.appendChild(span);
      }
      cancel() {
        pdfMocks.textCancelCalls += 1;
      }
    },
  };
});

vi.mock("next/navigation", () => ({
  useParams: () => ({ workspaceId: "ws-e15b" }),
  usePathname: () => "/learning/reading/ws-e15b",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

const stableReadingContext = {
  material: readerMocks.material,
  annotations: [] as never[],
  loading: false,
  openFailedFor: null,
  error: "",
  openMaterial: vi.fn(async () => true),
  closeMaterial: vi.fn(),
  saveMark: vi.fn(async () => true),
  removeMark: vi.fn(async () => true),
  mergeMark: vi.fn(),
  dismissError: vi.fn(),
  setError: vi.fn(),
  reportViewport: vi.fn(),
};

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => stableReadingContext,
}));

vi.mock("@/context/AppShellContext", () => ({
  useOptionalAppShell: () => null,
}));

vi.mock("@/lib/reading-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reading-api")>();
  return {
    ...actual,
    fetchExport: vi.fn(),
    getMaterial: vi.fn(),
    getReadingPosition: () => readerMocks.getReadingPosition(),
    saveReadingPosition: () => readerMocks.saveReadingPosition(),
    getMaterialSectionSpan: vi.fn(async () => ({ start: 1, end: 5 })),
    listReadingExtensions: vi.fn(async () => []),
    runReadingExtension: vi.fn(),
  };
});

vi.mock("@/features/pedagogy/store/cognitive-profile-store", () => ({
  useCognitiveProfile: () => ({ effectiveUiPreset: "default" }),
}));

vi.mock("@/components/reading/workspace/sample-demo-events", () => ({
  SAMPLE_DEMO_ASK_EVENT: "dt:sample-demo-ask",
  useHasConfiguredModel: () => true,
}));

vi.mock("@/components/reading/ReaderDocumentViews", () => ({
  PdfDocumentView: (props: {
    onVisibleLocatorChange?: (loc: number) => void;
    jump?: { locator: number } | null;
  }) => {
    readerMocks.pdfVisibleLocator = props.onVisibleLocatorChange ?? null;
    return <div data-testid="mock-pdf-doc-view" data-jump={props.jump?.locator ?? ""} />;
  },
  EpubDocumentView: () => null,
  TextUnitView: () => null,
  AnnotationList: () => null,
  AnnotationActions: () => null,
  AnnotationPopover: () => null,
  FeatureSpotlight: () => null,
  ParseComparePanel: () => null,
  PdfVisionOcrBanner: () => null,
  StickyPinTray: () => null,
  OrbitMicroQuizBar: ({ locator }: { locator: number }) => (
    <div data-testid="mock-orbit-bar" data-locator={String(locator)} />
  ),
}));

vi.mock("@/components/reading/ReadingExtensionBar", () => ({
  ReadingExtensionBar: () => null,
}));

vi.mock("@/components/reading/workspace/InlineModelConnectModal", () => ({
  InlineModelConnectModal: () => null,
}));

const { ReaderPane } = await import("@/components/reading/ReaderPane");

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
        return { promise: Promise.resolve(), cancel: () => undefined };
      },
      getTextContent: () =>
        pdfMocks.customGetTextContent
          ? pdfMocks.customGetTextContent()
          : Promise.resolve({ items: [{ str: `Hello page ${locator}` }] }),
      getOperatorList: async () => ({ fnArray: [], argsArray: [] }),
      cleanup: () => undefined,
    }),
  } as unknown as PdfDocument;
}

function setupScrollableContainerGeometry(containerWidth = 648, viewportHeight = 500) {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    return this.classList.contains("dt-reader-scroll") ? viewportHeight : 0;
  });
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    return this.classList.contains("dt-reader-scroll") ? containerWidth : 0;
  });
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    if (this.classList.contains("dt-reader-scroll")) {
      return new DOMRect(0, 0, containerWidth, viewportHeight);
    }
    if (this.dataset.readerUnit) {
      const root = this.closest<HTMLElement>(".dt-reader-scroll")!;
      const top = 16 + Number.parseFloat(this.parentElement?.style.top || "0");
      return new DOMRect(
        24,
        top - root.scrollTop,
        Number.parseFloat(this.style.width) || 600,
        Number.parseFloat(this.style.height) || 840,
      );
    }
    return new DOMRect(0, 0, 600, 840);
  });
}

let i18nInstance: ReturnType<typeof initI18n>;

beforeAll(() => {
  i18nInstance = initI18n("en");
  i18nInstance.addResourceBundle("en", "app", appEn, true, true);
  i18nInstance.addResourceBundle("zh", "app", appZh, true, true);
});

beforeEach(async () => {
  vi.clearAllMocks();
  pdfMocks.canvasRenderCalls = 0;
  pdfMocks.textRenderCalls = 0;
  pdfMocks.textCancelCalls = 0;
  pdfMocks.ratios.clear();
  pdfMocks.customGetTextContent = null;
  pdfScheduler.setScrolling(false);
  readerMocks.pdfVisibleLocator = null;
  readerMocks.getReadingPosition.mockResolvedValue({
    locator: 1,
    source_anchor: "",
    percentage: 0,
  });
  readerMocks.saveReadingPosition.mockResolvedValue({
    locator: 1,
    source_anchor: "",
    percentage: 0,
  });
  localStorage.clear();
  sessionStorage.clear();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    clearRect: vi.fn(),
  } as unknown as CanvasRenderingContext2D);
  await i18nInstance.changeLanguage("en");
});

afterEach(() => {
  pdfScheduler.setScrolling(false);
  vi.clearAllTimers();
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("E1.5b Track T1 — PDF Reader True 60fps Root Fix", () => {
  it("registers zero non-passive wheel listeners on mount/plain scroll, attaches passive:false only while Control/Meta is held, and supports passive trackpad pinch", async () => {
    setupScrollableContainerGeometry();
    const wheelRegistrations: Array<{
      passive: boolean | undefined;
      listener: EventListenerOrEventListenerObject;
    }> = [];
    const wheelRemovals: EventListenerOrEventListenerObject[] = [];

    const origAdd = HTMLDivElement.prototype.addEventListener;
    const origRemove = HTMLDivElement.prototype.removeEventListener;
    vi.spyOn(HTMLDivElement.prototype, "addEventListener").mockImplementation(function (
      this: HTMLDivElement,
      type: string,
      listener: EventListenerOrEventListenerObject,
      options?: boolean | AddEventListenerOptions,
    ) {
      if (type === "wheel" && this.classList.contains("dt-reader-scroll")) {
        const passive =
          typeof options === "object" && options !== null ? options.passive : undefined;
        wheelRegistrations.push({ passive, listener });
      }
      return origAdd.call(this, type, listener, options);
    });
    vi.spyOn(HTMLDivElement.prototype, "removeEventListener").mockImplementation(function (
      this: HTMLDivElement,
      type: string,
      listener: EventListenerOrEventListenerObject,
      options?: boolean | EventListenerOptions,
    ) {
      if (type === "wheel" && this.classList.contains("dt-reader-scroll")) {
        wheelRemovals.push(listener);
      }
      return origRemove.call(this, type, listener, options);
    });

    const onZoomChange = vi.fn();
    const view = render(
      <PdfDocumentView
        materialId="mat-wheel"
        unitCount={4}
        annotations={[]}
        jump={null}
        zoomScale={1}
        onZoomChange={onZoomChange}
        onSelection={vi.fn()}
      />,
    );

    const root = view.container.querySelector<HTMLElement>(".dt-reader-scroll")!;
    await waitFor(() =>
      expect(
        root.querySelector('[data-reader-unit="1"] canvas')?.getAttribute("data-reader-pdf-painted"),
      ).toBe("true"),
    );

    // On mount: ONLY passive: true trackpad pinch listener; zero passive: false listeners.
    expect(wheelRegistrations.some(entry => entry.passive === false)).toBe(false);
    expect(wheelRegistrations.some(entry => entry.passive === true)).toBe(true);

    // Plain wheel scroll does not preventDefault or call onZoomChange.
    const plainWheel = new WheelEvent("wheel", {
      deltaY: 120,
      ctrlKey: false,
      cancelable: true,
    });
    root.dispatchEvent(plainWheel);
    expect(plainWheel.defaultPrevented).toBe(false);
    expect(onZoomChange).not.toHaveBeenCalled();

    // Trackpad pinch (ctrlKey: true without physical Control keydown) triggers passive zoom without preventDefault.
    const pinchWheel = new WheelEvent("wheel", {
      deltaY: -120,
      ctrlKey: true,
      cancelable: true,
    });
    root.dispatchEvent(pinchWheel);
    expect(pinchWheel.defaultPrevented).toBe(false);
    expect(onZoomChange).toHaveBeenCalledTimes(1);
    onZoomChange.mockClear();

    // Holding Control attaches { passive: false } listener.
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Control", ctrlKey: true }));
    });
    const ctrlEntries = wheelRegistrations.filter(entry => entry.passive === false);
    expect(ctrlEntries).toHaveLength(1);
    const ctrlListener = ctrlEntries[0].listener;

    // Releasing a secondary key (Shift) while Control remains held keeps { passive: false } attached.
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keyup", { key: "Shift", ctrlKey: true }));
    });
    expect(wheelRemovals).not.toContain(ctrlListener);

    // Ctrl + wheel prevents browser page zoom and zooms PDF.
    const ctrlWheel = new WheelEvent("wheel", {
      deltaY: -120,
      ctrlKey: true,
      cancelable: true,
    });
    root.dispatchEvent(ctrlWheel);
    expect(ctrlWheel.defaultPrevented).toBe(true);
    expect(onZoomChange).toHaveBeenCalledTimes(1);
    onZoomChange.mockClear();

    // Releasing Control detaches { passive: false } listener.
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keyup", { key: "Control", ctrlKey: false }));
    });
    expect(wheelRemovals).toContain(ctrlListener);

    // Holding Control again then blurring window also detaches { passive: false } listener.
    wheelRemovals.length = 0;
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Control", ctrlKey: true }));
    });
    const reattached = wheelRegistrations.filter(entry => entry.passive === false)[1]?.listener;
    expect(reattached).toBeTruthy();
    act(() => {
      window.dispatchEvent(new Event("blur"));
    });
    expect(wheelRemovals).toContain(reattached);
  });

  it("pauses text, idle, and priority > 0 canvas jobs while pdfScheduler.isScrolling() is true and resumes on settle", async () => {
    const scheduler = new PdfRenderScheduler(false);
    const abort = new AbortController();
    const order: string[] = [];

    scheduler.setScrolling(true);
    expect(scheduler.isScrolling()).toBe(true);

    const pText = scheduler.run("text", 0, abort.signal, async () => {
      order.push("text");
    });
    const pIdle = scheduler.run("idle", 0, abort.signal, async () => {
      order.push("idle");
    });
    const pCanvasOffscreen = scheduler.run("canvas", 1, abort.signal, async () => {
      order.push("canvas-p1");
    });
    const pCanvasPrimary = scheduler.run("canvas", 0, abort.signal, async () => {
      order.push("canvas-p0");
    });

    await act(async () => {
      await new Promise(resolve => setTimeout(resolve, 40));
    });

    expect(order).toEqual(["canvas-p0"]);

    scheduler.setScrolling(false);
    expect(scheduler.isScrolling()).toBe(false);
    await Promise.all([pText, pIdle, pCanvasOffscreen, pCanvasPrimary]);

    expect(order).toContain("text");
    expect(order).toContain("idle");
    expect(order).toContain("canvas-p1");
  });

  it("produces zero PdfDocumentView re-renders across 20 consecutive scroll events and mounts only a single settled PdfRegionPatchOverlay", async () => {
    setupScrollableContainerGeometry();
    let docRenderCount = 0;

    const view = render(
      <Profiler
        id="pdf-doc-scroll-perf"
        onRender={() => {
          docRenderCount += 1;
        }}
      >
        <PdfDocumentView
          materialId="mat-zero-rerender"
          unitCount={10}
          annotations={[]}
          jump={null}
          onSelection={vi.fn()}
        />
      </Profiler>,
    );

    const root = view.container.querySelector<HTMLElement>(".dt-reader-scroll")!;
    let scrollTop = 0;
    Object.defineProperty(root, "scrollTop", {
      configurable: true,
      get: () => scrollTop,
      set: (value: number) => {
        const spacer = root.querySelector<HTMLElement>("[data-layout-revision]");
        const contentHeight = spacer ? Number.parseFloat(spacer.style.height) + 32 : 500;
        scrollTop = Math.max(0, Math.min(value, contentHeight - 500));
      },
    });
    Object.defineProperty(root, "scrollHeight", {
      configurable: true,
      get: () => {
        const spacer = root.querySelector<HTMLElement>("[data-layout-revision]");
        return spacer ? Number.parseFloat(spacer.style.height) + 32 : 500;
      },
    });

    await waitFor(() =>
      expect(
        root.querySelector('[data-reader-unit="1"] canvas')?.getAttribute("data-reader-pdf-painted"),
      ).toBe("true"),
    );

    // Only a single PdfRegionPatchOverlay is mounted (for settled page 1), not p-1..p+1.
    expect(root.querySelectorAll("[data-patch-overlay]")).toHaveLength(1);
    expect(root.querySelector('[data-testid="patch-overlay-1"]')).not.toBeNull();

    vi.useFakeTimers();
    await act(async () => {
      vi.advanceTimersByTime(100);
      await Promise.resolve();
      await Promise.resolve();
    });
    docRenderCount = 0;

    for (let i = 1; i <= 20; i += 1) {
      root.scrollTop = i * 2;
      act(() => {
        fireEvent.scroll(root);
        vi.advanceTimersByTime(16);
      });
    }

    expect(pdfScheduler.isScrolling()).toBe(true);
    expect(docRenderCount).toBe(0);

    // Settle after 160ms
    act(() => {
      vi.advanceTimersByTime(180);
    });
    expect(pdfScheduler.isScrolling()).toBe(false);
    expect(docRenderCount).toBe(0);

    // Scroll to page 3 and settle: single PdfRegionPatchOverlay moves to page 3.
    const page3 = root.querySelector<HTMLElement>('[data-reader-unit="3"]')!;
    const page3Top = 16 + Number.parseFloat(page3.parentElement?.style.top || "0");
    root.scrollTop = page3Top + 100;
    await act(async () => {
      fireEvent.scroll(root);
      vi.advanceTimersByTime(200);
      await Promise.resolve();
    });
    expect(root.querySelectorAll("[data-patch-overlay]")).toHaveLength(1);
    expect(root.querySelector('[data-testid="patch-overlay-3"]')).not.toBeNull();

    await act(async () => {
      vi.clearAllTimers();
      view.unmount();
      await Promise.resolve();
      await Promise.resolve();
    });
  });

  it("builds .textLayer only for primary pages (priority 0 / 2), retains completed text on priority 1, and cancels unfinished inactive work", async () => {
    const doc = makeTestDoc();
    const releaseSpy = vi.spyOn(pdfVram, "release");

    // Non-primary page (priority=1) must not build .textLayer.
    const view = render(
      <PdfPage
        doc={doc}
        materialId="mat-textlayer"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active
        retain
        priority={1}
        annotations={[]}
        inkKey="mat-textlayer:1"
      />,
    );

    const canvas = () => view.container.querySelector("canvas");
    const textLayer = () => view.container.querySelector<HTMLDivElement>(".textLayer")!;

    await waitFor(() => expect(canvas()?.dataset.readerPdfPainted).toBe("true"));
    await act(async () => {
      await new Promise(resolve => setTimeout(resolve, 40));
    });
    expect(pdfMocks.textRenderCalls).toBe(0);
    expect(textLayer().childElementCount).toBe(0);

    // Promoting to primary (priority=0) builds .textLayer.
    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-textlayer"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active
        retain
        priority={0}
        annotations={[]}
        inkKey="mat-textlayer:1"
      />,
    );

    await waitFor(() => expect(pdfMocks.textRenderCalls).toBe(1));
    expect(textLayer().childElementCount).toBeGreaterThan(0);

    // An active neighbour reuses its completed text without restarting work.
    const span = textLayer().firstChild;
    releaseSpy.mockClear();
    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-textlayer"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active
        retain
        priority={1}
        annotations={[]}
        inkKey="mat-textlayer:1"
      />,
    );

    expect(textLayer().firstChild).toBe(span);
    expect(pdfMocks.textRenderCalls).toBe(1);
    expect(canvas()?.dataset.readerPdfPainted).toBe("true");
    expect(releaseSpy).not.toHaveBeenCalled();

    // In-flight text cancellation: activate a different page with deferred getTextContent, deactivate before resolve.
    let resolveText!: (value: { items: Array<{ str: string }> }) => void;
    pdfMocks.customGetTextContent = () =>
      new Promise(resolve => {
        resolveText = resolve;
      });
    pdfMocks.textRenderCalls = 0;

    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-textlayer"
        locator={2}
        width={600}
        fallbackRatio={1.4}
        active
        retain
        priority={0}
        annotations={[]}
        inkKey="mat-textlayer:2"
      />,
    );

    await waitFor(() => expect(typeof resolveText).toBe("function"));

    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-textlayer"
        locator={2}
        width={600}
        fallbackRatio={1.4}
        active={false}
        retain
        priority={1}
        annotations={[]}
        inkKey="mat-textlayer:2"
      />,
    );

    await act(async () => {
      resolveText({ items: [{ str: "Late text" }] });
      await new Promise(resolve => setTimeout(resolve, 30));
    });
    expect(pdfMocks.textRenderCalls).toBe(0);
    expect(textLayer().childElementCount).toBe(0);
  });

  it.each([
    ["sample page two", "Lucern_Sample_Marginal_Decisions.pdf", "", 2, false],
    ["ordinary PDF", "notes.pdf", "", 2, true],
    ["citation", "Lucern_Sample_Marginal_Decisions.pdf", "&from=chat&quote=margin", 2, true],
    ["failed write", "Lucern_Sample_Marginal_Decisions.pdf", "", 0, true],
    ["later navigation", "Lucern_Sample_Marginal_Decisions.pdf", "", 2, true],
    ["unconfirmed position", "Lucern_Sample_Marginal_Decisions.pdf", "", 1, true],
  ] as const)("uses the confirmed reading position on reload and protects the target for %s", async (scenario, filename, extra, saved, keep) => {
    vi.useFakeTimers();
    const previousUrl = window.location.href;
    const previousState = window.history.state;
    const oldName = readerMocks.material.filename;
    const start = "/learning/reading/rw_sample?material=rm_e15b_perf&dt_workspace=course&unit=1";
    try {
      window.history.replaceState({ reader: "active" }, "", start + extra);
      Object.assign(readerMocks.material, { filename });
      readerMocks.saveReadingPosition.mockResolvedValue({ locator: saved, source_anchor: "", percentage: saved / 12 });
      if (saved === 0) readerMocks.saveReadingPosition.mockRejectedValueOnce(new Error("write failed"));
      const destination = scenario === "later navigation" ? start.replace("course", "other") : start + extra;
      render(
        <ReaderPane
          expectedMaterialId="rm_e15b_perf"
          sessionId="sess_e15b"
          onClose={vi.fn()}
          externalJump={{ locator: 1, nonce: 1 }}
        />,
      );
      await act(async () => { await Promise.resolve(); });
      await act(async () => {
        readerMocks.pdfVisibleLocator?.(1);
        await Promise.resolve();
        readerMocks.pdfVisibleLocator?.(2);
        vi.advanceTimersByTime(400);
        if (scenario === "later navigation") window.history.replaceState({ reader: "active" }, "", destination);
        await Promise.resolve();
      });
      expect(readerMocks.saveReadingPosition).toHaveBeenCalled();
      expect(window.history.state).toEqual({ reader: "active" });
      const target = new URL(window.location.href);
      expect(target.searchParams.get("material")).toBe("rm_e15b_perf");
      expect(target.searchParams.get("dt_workspace")).toBe(scenario === "later navigation" ? "other" : "course");
      expect(target.searchParams.get("unit")).toBe(keep ? "1" : null);
      if (keep) expect(target.pathname + target.search).toBe(destination);
    } finally {
      Object.assign(readerMocks.material, { filename: oldName });
      window.history.replaceState(previousState, "", previousUrl);
    }
  });

  it("debounces ReaderPane onLocatorChange by 200ms during cross-page scroll and flushes immediately on jump arrival", async () => {
    vi.useFakeTimers();
    const onLocatorChange = vi.fn();
    const { rerender, unmount } = render(
      <ReaderPane
        expectedMaterialId="rm_e15b_perf"
        sessionId="sess_e15b"
        onClose={vi.fn()}
        onLocatorChange={onLocatorChange}
      />,
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    // First load commits immediately.
    await act(async () => {
      readerMocks.pdfVisibleLocator?.(1);
      await Promise.resolve();
    });
    expect(onLocatorChange).toHaveBeenCalledTimes(1);
    expect(onLocatorChange).toHaveBeenLastCalledWith(1);
    onLocatorChange.mockClear();

    // Cross-page scroll 2 -> 3 produces zero synchronous onLocatorChange calls before 200ms.
    await act(async () => {
      readerMocks.pdfVisibleLocator?.(2);
      vi.advanceTimersByTime(100);
      readerMocks.pdfVisibleLocator?.(3);
      vi.advanceTimersByTime(100);
      await Promise.resolve();
    });
    expect(onLocatorChange).not.toHaveBeenCalled();

    // After 200ms debounce settles, reports locator 3 once.
    await act(async () => {
      vi.advanceTimersByTime(100);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(onLocatorChange).toHaveBeenCalledTimes(1);
    expect(onLocatorChange).toHaveBeenLastCalledWith(3);
    onLocatorChange.mockClear();

    // Explicit jump to page 9: pre-jump report (2) never updates settledLocator, then arrival (9) flushes immediately.
    await act(async () => {
      rerender(
        <ReaderPane
          expectedMaterialId="rm_e15b_perf"
          sessionId="sess_e15b"
          onClose={vi.fn()}
          onLocatorChange={onLocatorChange}
          externalJump={{ locator: 9, nonce: 1 }}
        />,
      );
      await Promise.resolve();
    });
    expect(screen.getByTestId("mock-orbit-bar")).toHaveAttribute("data-locator", "9");

    await act(async () => {
      readerMocks.pdfVisibleLocator?.(2);
      vi.advanceTimersByTime(250);
      readerMocks.pdfVisibleLocator?.(1);
      // A cold PDF can take much longer than the scroll debounce.
      vi.advanceTimersByTime(1200);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByTestId("mock-orbit-bar")).toHaveAttribute("data-locator", "9");

    expect(onLocatorChange).not.toHaveBeenCalled();
    await act(async () => {
      readerMocks.pdfVisibleLocator?.(9);
      await Promise.resolve();
    });
    // Immediate synchronous flush on jump arrival (no timer advance needed).
    expect(onLocatorChange).toHaveBeenCalledTimes(1);
    expect(onLocatorChange).toHaveBeenLastCalledWith(9);
    expect(screen.getByTestId("mock-orbit-bar")).toHaveAttribute("data-locator", "9");

    // A manual scroll after arrival must still report and settle normally.
    await act(async () => {
      readerMocks.pdfVisibleLocator?.(10);
      vi.advanceTimersByTime(350);
    });
    expect(onLocatorChange).toHaveBeenLastCalledWith(10);
    expect(screen.getByTestId("mock-orbit-bar")).toHaveAttribute("data-locator", "10");

    await act(async () => {
      vi.clearAllTimers();
      unmount();
      await Promise.resolve();
      await Promise.resolve();
    });
  });
});
