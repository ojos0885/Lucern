import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PdfDocument } from "@/lib/pdfjs-loader";
import { PdfPage } from "@/components/reading/PdfPage";
import {
  PdfDocumentView,
  type PdfDocumentViewProps,
} from "@/components/reading/PdfDocumentView";
import { PdfRegionPatchOverlay } from "@/features/reading-patches/components/PdfRegionPatchOverlay";

const pdfMocks = vi.hoisted(() => ({
  textRenderCalls: 0,
  textCancelCalls: 0,
  getTextContentCalls: 0,
  getOperatorListCalls: 0,
  canvasRenderCalls: 0,
  canvasWidths: [] as number[],
  pendingTextResolver: null as null | (() => void),
  ratios: new Map<number, number>(),
}));

const patchClientMocks = vi.hoisted(() => ({
  listPageRegionPatches: vi.fn(),
  refinePageRegionPatch: vi.fn(),
  decidePageRegionPatch: vi.fn(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      const template =
        typeof opts?.defaultValue === "string" ? opts.defaultValue : key;
      return template.replace(/\{\{(\w+)\}\}/g, (_, k) =>
        String(opts?.[k] ?? k),
      );
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/workspace-scope", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workspace-scope")>();
  return {
    ...actual,
    activeWorkspaceId: () => "ws-p25-perf",
  };
});

vi.mock("@/features/reading-patches/transport/region-patches-client", () => ({
  listPageRegionPatches: patchClientMocks.listPageRegionPatches,
  refinePageRegionPatch: patchClientMocks.refinePageRegionPatch,
  decidePageRegionPatch: patchClientMocks.decidePageRegionPatch,
}));

vi.mock("@/features/reading-patches/transport/ocr-blocks-client", () => ({
  fetchPageOcrBlocks: vi.fn(async () => ({ blocks: [] })),
}));

vi.mock("@/lib/pdfjs-loader", () => ({
  outputScale: () => 1,
  pdfjsWasmUrl: () => "/pdfjs/wasm/",
  pdfjsCMapUrl: () => "/pdfjs/cmaps/",
  loadPdfjs: async () => ({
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
          render: ({ viewport }: { viewport: { width: number } }) => {
            pdfMocks.canvasRenderCalls += 1;
            pdfMocks.canvasWidths.push(Math.round(viewport.width));
            return { promise: Promise.resolve(), cancel: () => undefined };
          },
          getTextContent: async () => {
            pdfMocks.getTextContentCalls += 1;
            if (pdfMocks.pendingTextResolver) {
              await new Promise<void>((resolve) => {
                pdfMocks.pendingTextResolver = resolve;
              });
            }
            return { items: [{ str: "Hello Lucern" }] };
          },
          getOperatorList: async () => {
            pdfMocks.getOperatorListCalls += 1;
            return { fnArray: [], argsArray: [] };
          },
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
  }),
}));

function makeTestDoc(options: { deferredText?: boolean } = {}): PdfDocument {
  return {
    getPage: async () => ({
      getViewport: ({ scale }: { scale: number }) => ({
        width: 600 * scale,
        height: 840 * scale,
        transform: [scale, 0, 0, -scale, 0, 840 * scale],
      }),
      render: ({ viewport }: { viewport: { width: number } }) => {
        pdfMocks.canvasRenderCalls += 1;
        pdfMocks.canvasWidths.push(Math.round(viewport.width));
        return { promise: Promise.resolve(), cancel: () => undefined };
      },
      getTextContent: async () => {
        pdfMocks.getTextContentCalls += 1;
        if (options.deferredText) {
          await new Promise<void>((resolve) => {
            pdfMocks.pendingTextResolver = resolve;
          });
        }
        return { items: [{ str: "Attention Is All You Need" }] };
      },
      getOperatorList: async () => {
        pdfMocks.getOperatorListCalls += 1;
        return {
          fnArray: [12, 85],
          argsArray: [[100, 0, 0, 50, 20, 30], ["img"]],
        };
      },
      cleanup: () => undefined,
    }),
  } as unknown as PdfDocument;
}

function makePatch(overrides: Record<string, unknown> = {}) {
  return {
    patch_id: "patch_1",
    material_id: "mat_patch",
    source_sha256: "abc",
    locator: 1,
    region_kind: "formula" as const,
    bbox: [0.1, 0.2, 0.8, 0.35] as [number, number, number, number],
    anchor_block_hashes: ["h1"],
    original_excerpt: "raw",
    repaired_markdown: "$$x^2$$",
    anomaly_score_before: 0.7,
    anomaly_score_after: 0,
    ocr_bucket: "formula_review",
    ocr_bucket_prob: 0.9,
    status: "detected" as const,
    model_used: "",
    applied_revision: 0,
    created_at: 1000,
    updated_at: 1000,
    ...overrides,
  };
}

beforeEach(() => {
  pdfMocks.textRenderCalls = 0;
  pdfMocks.textCancelCalls = 0;
  pdfMocks.getTextContentCalls = 0;
  pdfMocks.getOperatorListCalls = 0;
  pdfMocks.canvasRenderCalls = 0;
  pdfMocks.canvasWidths = [];
  pdfMocks.pendingTextResolver = null;
  pdfMocks.ratios.clear();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    clearRect: vi.fn(),
  } as unknown as CanvasRenderingContext2D);
  patchClientMocks.listPageRegionPatches.mockResolvedValue({
    material_id: "mat_default",
    locator: 1,
    revision: 1,
    base_revision: 1,
    patches: [],
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("P2.5 Track T1 — PdfPage render & TextLayer stability", () => {
  it("does not cancel or re-render a finished TextLayer or re-probe imageBoxes when priority/movingFast changes", async () => {
    const doc = makeTestDoc();
    const view = render(
      <PdfPage
        doc={doc}
        materialId="mat-text-stable"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active
        priority={0}
        movingFast={false}
        annotations={[]}
        inkKey="mat-text-stable:1"
      />,
    );

    await waitFor(() => expect(pdfMocks.textRenderCalls).toBe(1));
    await waitFor(() => expect(pdfMocks.getOperatorListCalls).toBe(1));
    expect(pdfMocks.getTextContentCalls).toBe(1);
    expect(pdfMocks.textCancelCalls).toBe(0);

    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-text-stable"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active
        priority={1}
        movingFast
        annotations={[]}
        inkKey="mat-text-stable:1"
      />,
    );
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 30));
    });

    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-text-stable"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active
        priority={0}
        movingFast={false}
        annotations={[]}
        inkKey="mat-text-stable:1"
      />,
    );
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 30));
    });

    expect(pdfMocks.textRenderCalls).toBe(1);
    expect(pdfMocks.getTextContentCalls).toBe(1);
    expect(pdfMocks.textCancelCalls).toBe(0);
    expect(pdfMocks.getOperatorListCalls).toBe(1);
  });

  it("keeps an in-flight TextLayer alive across priority/movingFast toggles and defers startup while movingFast", async () => {
    const doc = makeTestDoc({ deferredText: true });
    const view = render(
      <PdfPage
        doc={doc}
        materialId="mat-inflight"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active
        priority={0}
        movingFast={false}
        annotations={[]}
        inkKey="mat-inflight:1"
      />,
    );

    await waitFor(() => expect(pdfMocks.getTextContentCalls).toBe(1));

    // Toggle priority & movingFast while getTextContent() is still pending
    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-inflight"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active
        priority={1}
        movingFast
        annotations={[]}
        inkKey="mat-inflight:1"
      />,
    );
    expect(pdfMocks.textCancelCalls).toBe(0);

    await act(async () => {
      pdfMocks.pendingTextResolver?.();
    });
    await waitFor(() => expect(pdfMocks.textRenderCalls).toBe(1));
    expect(pdfMocks.textCancelCalls).toBe(0);

    // A primary page defers startup while movingFast, then resumes without a priority change.
    const doc2 = makeTestDoc();
    pdfMocks.textRenderCalls = 0;
    pdfMocks.getTextContentCalls = 0;
    const deferredView = render(
      <PdfPage
        doc={doc2}
        materialId="mat-deferred"
        locator={2}
        width={600}
        fallbackRatio={1.4}
        active
        priority={0}
        movingFast
        annotations={[]}
        inkKey="mat-deferred:2"
      />,
    );
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 25));
    });
    expect(pdfMocks.textRenderCalls).toBe(0);

    deferredView.rerender(
      <PdfPage
        doc={doc2}
        materialId="mat-deferred"
        locator={2}
        width={600}
        fallbackRatio={1.4}
        active
        priority={0}
        movingFast={false}
        annotations={[]}
        inkKey="mat-deferred:2"
      />,
    );
    await waitFor(() => expect(pdfMocks.textRenderCalls).toBe(1));
  });

  it("updates outer layout.width synchronously while debouncing internal canvas repaint for 120ms without clearing painted canvas", async () => {
    const doc = makeTestDoc();
    const view = render(
      <PdfPage
        doc={doc}
        materialId="mat-resize-debounce"
        locator={1}
        width={600}
        fallbackRatio={1.4}
        active
        priority={0}
        annotations={[]}
        inkKey="mat-resize-debounce:1"
      />,
    );

    const pageEl = () =>
      view.container.querySelector<HTMLElement>('[data-reader-unit="1"]')!;
    const boxEl = () =>
      view.container.querySelector<HTMLElement>("[data-reader-page-box]")!;
    const canvas = () => view.container.querySelector("canvas")!;

    await waitFor(() =>
      expect(canvas().dataset.readerPdfPainted).toBe("true"),
    );
    expect(pdfMocks.canvasRenderCalls).toBe(1);
    expect(canvas().style.width).toBe("100%");
    expect(canvas().style.height).toBe("100%");

    vi.useFakeTimers();

    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-resize-debounce"
        locator={1}
        width={800}
        fallbackRatio={1.4}
        active
        priority={0}
        annotations={[]}
        inkKey="mat-resize-debounce:1"
      />,
    );

    // Outer wrapper updates synchronously while canvas stays painted and scales via CSS
    expect(pageEl().style.width).toBe("800px");
    expect(boxEl().style.width).toBe("800px");
    expect(canvas().dataset.readerPdfPainted).toBe("true");
    expect(pdfMocks.canvasRenderCalls).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(80);
    });
    expect(pdfMocks.canvasRenderCalls).toBe(1);

    // Rapid follow-up resize resets the 120ms debounce window
    view.rerender(
      <PdfPage
        doc={doc}
        materialId="mat-resize-debounce"
        locator={1}
        width={920}
        fallbackRatio={1.4}
        active
        priority={0}
        annotations={[]}
        inkKey="mat-resize-debounce:1"
      />,
    );
    expect(pageEl().style.width).toBe("920px");
    expect(pdfMocks.canvasRenderCalls).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(119);
    });
    expect(pdfMocks.canvasRenderCalls).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(pdfMocks.canvasRenderCalls).toBe(2);
    expect(pdfMocks.canvasWidths).toEqual([600, 920]);
  });
});

describe("P2.5 Track T1 — PdfRegionPatchOverlay observers, debounce & cache", () => {
  it("registers 0 observers and calls 0 getBoundingClientRect when visiblePatches.length === 0", async () => {
    let roCount = 0;
    let moCount = 0;
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor() {
          roCount += 1;
        }
        observe() {}
        disconnect() {}
      },
    );
    vi.stubGlobal(
      "MutationObserver",
      class {
        constructor() {
          moCount += 1;
        }
        observe() {}
        disconnect() {}
      },
    );
    const rectSpy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect");

    patchClientMocks.listPageRegionPatches.mockResolvedValueOnce({
      material_id: "mat-empty-patches",
      locator: 1,
      revision: 1,
      base_revision: 1,
      patches: [makePatch({ status: "dismissed" })],
    });

    vi.useFakeTimers();
    render(
      <div>
        <div data-reader-page-box="true" />
        <PdfRegionPatchOverlay
          materialId="mat-empty-patches"
          locator={1}
          workspaceId="ws-zero-obs"
        />
      </div>,
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(180);
    });
    expect(patchClientMocks.listPageRegionPatches).toHaveBeenCalledTimes(1);
    expect(roCount).toBe(0);
    expect(moCount).toBe(0);
    expect(rectSpy).not.toHaveBeenCalled();
  });

  it("debounces 180ms on cache miss and hydrates synchronously from 30s TTL cache on revisit", async () => {
    patchClientMocks.listPageRegionPatches.mockResolvedValue({
      material_id: "mat-cache-test",
      locator: 3,
      revision: 1,
      base_revision: 1,
      patches: [makePatch({ patch_id: "patch_cached_3", locator: 3 })],
    });

    vi.useFakeTimers();
    const first = render(
      <div>
        <div data-reader-page-box="true" />
        <PdfRegionPatchOverlay
          materialId="mat-cache-test"
          locator={3}
          workspaceId="ws-cache"
        />
      </div>,
    );

    // Before 180ms debounce elapses, network call has NOT fired
    await act(async () => {
      await vi.advanceTimersByTimeAsync(170);
    });
    expect(patchClientMocks.listPageRegionPatches).not.toHaveBeenCalled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10);
    });
    expect(patchClientMocks.listPageRegionPatches).toHaveBeenCalledTimes(1);
    expect(
      screen.getByTestId("region-patch-box-patch_cached_3"),
    ).toBeInTheDocument();

    first.unmount();

    // Remounting within 30s hydrates immediately from module cache without new API call
    render(
      <div>
        <div data-reader-page-box="true" />
        <PdfRegionPatchOverlay
          materialId="mat-cache-test"
          locator={3}
          workspaceId="ws-cache"
        />
      </div>,
    );
    expect(
      screen.getByTestId("region-patch-box-patch_cached_3"),
    ).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(250);
    });
    expect(patchClientMocks.listPageRegionPatches).toHaveBeenCalledTimes(1);
  });
});

describe("P2.5 Track T1 — PdfDocumentView resize jitter & fallbackNotice", () => {
  const GAP = 16;
  let containerWidth = 648;
  const viewportHeight = 500;
  let resizeCallbacks = new Set<() => void>();

  function setupViewportDomMocks() {
    containerWidth = 648;
    resizeCallbacks = new Set();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(private readonly callback: () => void) {}
        observe() {
          resizeCallbacks.add(this.callback);
        }
        disconnect() {
          resizeCallbacks.delete(this.callback);
        }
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
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
      function (this: HTMLElement) {
        if (this.classList.contains("dt-reader-scroll")) {
          return new DOMRect(100, 60, containerWidth, viewportHeight);
        }
        if (this.dataset.readerUnit) {
          const root = this.closest<HTMLElement>(".dt-reader-scroll")!;
          const top =
            GAP + Number.parseFloat(this.parentElement?.style.top || "0");
          return new DOMRect(
            124,
            60 + top - root.scrollTop,
            Number.parseFloat(this.style.width) || 600,
            Number.parseFloat(this.style.height) || 840,
          );
        }
        return new DOMRect(0, 0, 600, 840);
      },
    );
  }

  async function openDocumentView(
    overrides: Partial<PdfDocumentViewProps> = {},
  ) {
    setupViewportDomMocks();
    const props: PdfDocumentViewProps = {
      materialId: "mat-doc-p25",
      unitCount: 10,
      annotations: [],
      jump: null,
      onSelection: vi.fn(),
      ...overrides,
    };
    const view = render(<PdfDocumentView {...props} />);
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
        root.querySelector<HTMLElement>('[data-reader-unit="1"]')?.style.width,
      ).toBe("600px"),
    );
    return { ...view, root, props };
  }

  it("ignores <= 2px ResizeObserver jitter and applies > 2px resizes", async () => {
    const view = await openDocumentView();
    const pageOne = () =>
      view.root.querySelector<HTMLElement>('[data-reader-unit="1"]')!;

    await act(async () => {
      containerWidth = 650; // +2px jitter
      for (const cb of resizeCallbacks) cb();
      expect(pageOne().style.width).toBe("600px");
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
    });
    expect(pageOne().style.width).toBe("600px");

    await act(async () => {
      containerWidth = 647; // -1px jitter
      for (const cb of resizeCallbacks) cb();
      expect(pageOne().style.width).toBe("600px");
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
    });
    expect(pageOne().style.width).toBe("600px");

    await act(async () => {
      containerWidth = 660; // +12px real resize
      for (const cb of resizeCallbacks) cb();
      expect(pageOne().style.width).toBe("600px");
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
    });
    expect(pageOne().style.width).toBe("612px");
  });

  it("opens and resumes a page without implying a citation has failed", async () => {
    const view = await openDocumentView();
    for (const locator of [1, 2]) {
      view.rerender(
        <PdfDocumentView {...view.props} jump={{ locator, nonce: locator }} />,
      );
      await act(async () => {
        await new Promise<void>(resolve => window.requestAnimationFrame(() => resolve()));
      });
      expect(screen.queryByTestId("pdf-anchor-fallback-notice")).toBeNull();
    }
  });

  it("renders fallbackNotice outside scroll flow and auto-clears on page change or 4500ms timeout", async () => {
    const view = await openDocumentView();

    view.rerender(
      <PdfDocumentView
        {...view.props}
        jump={{
          locator: 1,
          quote: "[Source visual] demo.pdf: Source figure",
          nonce: 1,
        }}
      />,
    );

    const notice = await screen.findByTestId("pdf-anchor-fallback-notice");
    expect(
      view.root.querySelector('[data-testid="pdf-anchor-fallback-notice"]'),
    ).toBeNull();
    expect(notice.className).toContain("bottom-3");
    expect(notice.className).toContain("left-4");
    expect(notice.className).not.toContain("sticky");

    // Scrolling to page 2 clears fallbackNotice immediately
    const pageTwo = view.root.querySelector<HTMLElement>(
      '[data-reader-unit="2"]',
    )!;
    const pageTwoTop =
      GAP + Number.parseFloat(pageTwo.parentElement?.style.top || "0");
    view.root.scrollTop = pageTwoTop + 100;
    await act(async () => {
      fireEvent.scroll(view.root);
      await new Promise<void>((resolve) =>
        window.requestAnimationFrame(() => resolve()),
      );
    });
    await waitFor(() =>
      expect(screen.queryByTestId("pdf-anchor-fallback-notice")).toBeNull(),
    );

    // Trigger notice on page 2 and verify 4500ms auto-dismiss timer
    vi.useFakeTimers();
    view.rerender(
      <PdfDocumentView
        {...view.props}
        jump={{
          locator: 2,
          quote: "[Source visual] demo.pdf: Source figure",
          nonce: 2,
        }}
      />,
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10);
    });
    expect(screen.getByTestId("pdf-anchor-fallback-notice")).toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(4400);
    });
    expect(screen.getByTestId("pdf-anchor-fallback-notice")).toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });
    expect(screen.queryByTestId("pdf-anchor-fallback-notice")).toBeNull();
  });
});
