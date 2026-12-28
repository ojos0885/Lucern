import { act, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { pdfVram } from "@/lib/pdf-vram-manager";
import {
  PdfDocumentView,
  type PdfDocumentViewProps,
} from "@/components/reading/PdfDocumentView";

const pdf = vi.hoisted(() => ({ ratios: new Map<number, number>() }));

// Keep both reader components real; only the PDF decoding/painting boundary is
// replaced. Page heights still come from PdfPage's measured aspect ratios.
vi.mock("@/lib/pdfjs-loader", () => ({
  outputScale: () => 1,
  pdfjsWasmUrl: () => "/pdfjs/wasm/",
  pdfjsCMapUrl: () => "/pdfjs/cmaps/",
  loadPdfjs: async () => ({
    getDocument: () => ({
      destroy: async () => undefined,
      promise: Promise.resolve({
        getPage: async (locator: number) => ({
          getViewport: ({ scale }: { scale: number }) => ({
            width: 600 * scale,
            height: 600 * (pdf.ratios.get(locator) ?? 1.414) * scale,
          }),
          render: () => ({
            promise: Promise.resolve(),
            cancel: () => undefined,
          }),
          getTextContent: async () => ({ items: [] }),
        }),
      }),
    }),
    TextLayer: class {
      async render() {}
      cancel() {}
    },
  }),
}));

vi.mock("react-i18next", () => {
  const t = (key: string) => key;
  return { useTranslation: () => ({ t }) };
});

const GAP = 16;
const ROOT_TOP = 80;
let containerWidth: number;
let viewportHeight: number;
let resizeCallbacks: Set<() => void>;

function pageTop(page: HTMLElement): number {
  return GAP + Number.parseFloat(page.parentElement?.style.top || "0");
}

function pageAt(root: HTMLElement, locator: number): HTMLElement {
  const page = root.querySelector<HTMLElement>(
    `[data-reader-unit="${locator}"]`,
  );
  if (!page) throw new Error(`Page ${locator} is missing`);
  return page;
}

function positionWithin(root: HTMLElement, locator: number): number {
  const page = pageAt(root, locator);
  return (
    (root.scrollTop - pageTop(page)) / Number.parseFloat(page.style.height)
  );
}

async function resize(width: number): Promise<void> {
  await act(async () => {
    containerWidth = width;
    for (const notify of resizeCallbacks) notify();
    await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
  });
}

async function openReader(overrides: Partial<PdfDocumentViewProps> = {}) {
  const onVisibleLocatorChange = vi.fn();
  const props: PdfDocumentViewProps = {
    materialId: "resize-pdf",
    unitCount: 160,
    annotations: [],
    jump: null,
    onSelection: vi.fn(),
    onVisibleLocatorChange,
    ...overrides,
  };
  const view = render(<PdfDocumentView {...props} />);
  const root = view.container.querySelector<HTMLElement>(".dt-reader-scroll")!;
  let scrollTop = 0;
  // jsdom supplies no layout. Model the browser's stacking and scroll clamp
  // from the real page elements/styles, without stubbing either component.
  Object.defineProperty(root, "scrollTop", {
    configurable: true,
    get: () => scrollTop,
    set: (value: number) => {
      const spacer = root.querySelector<HTMLElement>("[data-layout-revision]");
      const contentHeight = spacer ? Number.parseFloat(spacer.style.height) + GAP * 2 : viewportHeight;
      scrollTop = Math.max(0, Math.min(value, contentHeight - viewportHeight));
    },
  });
  Object.defineProperty(root, "scrollHeight", {
    configurable: true,
    get: () => {
      const spacer = root.querySelector<HTMLElement>("[data-layout-revision]");
      return spacer ? Number.parseFloat(spacer.style.height) + GAP * 2 : viewportHeight;
    },
  });
  await waitFor(() => expect(pageAt(root, 1).style.width).toBe("600px"));
  await act(async () => {});
  return { ...view, root, props, onVisibleLocatorChange };
}

async function scrollTo(root: HTMLElement, locator: number, fraction = 0.3) {
  if (!root.querySelector(`[data-reader-unit="${locator}"]`)) {
    const spacer = root.querySelector<HTMLElement>("[data-layout-revision]")!;
    const estimatedHeight = Math.round(Number.parseFloat(spacer.style.width) * 1.414);
    root.scrollTop = GAP + (locator - 1) * (estimatedHeight + GAP);
    await act(async () => {
      fireEvent.scroll(root);
      await new Promise<void>(resolve => window.requestAnimationFrame(() => resolve()));
    });
    await waitFor(() => expect(pageAt(root, locator)).toBeTruthy());
    expect(root.querySelectorAll("[data-reader-unit]").length).toBeLessThanOrEqual(9);
  }
  const page = pageAt(root, locator);
  root.scrollTop =
    pageTop(page) + Number.parseFloat(page.style.height) * fraction;
  await act(async () => {
    fireEvent.scroll(root);
    await new Promise<void>((resolve) =>
      window.requestAnimationFrame(() => resolve()),
    );
  });
}

beforeEach(() => {
  containerWidth = 648;
  viewportHeight = 500;
  resizeCallbacks = new Set();
  pdf.ratios.clear();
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
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(function (this: HTMLElement) {
    return this.classList.contains("dt-reader-scroll") ? viewportHeight : 0;
  });
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(
    function (this: HTMLElement) {
      return this.classList.contains("dt-reader-scroll") ? containerWidth : 0;
    },
  );
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
    function (this: HTMLElement) {
      if (this.classList.contains("dt-reader-scroll")) {
        return new DOMRect(120, ROOT_TOP, containerWidth, viewportHeight);
      }
      if (this.dataset.readerUnit) {
        const root = this.closest<HTMLElement>(".dt-reader-scroll")!;
        return new DOMRect(
          144,
          ROOT_TOP + pageTop(this) - root.scrollTop,
          Number.parseFloat(this.style.width),
          Number.parseFloat(this.style.height),
        );
      }
      return new DOMRect();
    },
  );
});

afterEach(() => vi.unstubAllGlobals());

describe("PDF reading position during layout changes", () => {
  it("keeps page 99 and its within-page position when the sidebar closes and reopens", async () => {
    const { root, onVisibleLocatorChange } = await openReader();
    await scrollTo(root, 99);
    expect(onVisibleLocatorChange).toHaveBeenLastCalledWith(99);
    onVisibleLocatorChange.mockClear();

    await resize(1098);
    expect(pageAt(root, 99).style.width).toBe("1050px");
    expect(positionWithin(root, 99)).toBeCloseTo(0.3, 5);
    await resize(648);
    expect(positionWithin(root, 99)).toBeCloseTo(0.3, 5);
    expect(
      onVisibleLocatorChange.mock.calls.every(([locator]) => locator === 99),
    ).toBe(true);
  });

  it("pins the same line through zoom preview, commit, resize and zoom-out on page 99", async () => {
    const view = await openReader();
    await scrollTo(view.root, 99, 0.32);
    view.onVisibleLocatorChange.mockClear();
    const preview = view.root.querySelector<HTMLElement>("[data-layout-revision]")!;
    view.rerender(<PdfDocumentView {...view.props} zoomScale={1.15} />);
    expect(preview.style.transform).toBe("scale(1.15)");
    expect(preview.style.transformOrigin).toContain(String(view.root.scrollTop - GAP));
    await waitFor(() => expect(pageAt(view.root, 99).style.width).toBe("690px"));
    expect(positionWithin(view.root, 99)).toBeCloseTo(0.32, 5);
    await resize(1048);
    expect(pageAt(view.root, 99).style.width).toBe("1150px");
    expect(positionWithin(view.root, 99)).toBeCloseTo(0.32, 5);
    await scrollTo(view.root, 99, 0.22);
    view.rerender(<PdfDocumentView {...view.props} zoomScale={0.75} />);
    await waitFor(() => expect(pageAt(view.root, 99).style.width).toBe("750px"));
    expect(positionWithin(view.root, 99)).toBeCloseTo(0.22, 5);
    expect(view.onVisibleLocatorChange.mock.calls.every(([locator]) => locator === 99)).toBe(true);
  });

  it.each([2.1, 1.35])(
    "reclaims the offscreen neighbour when the same active page crosses the opposite edge (budget %s pages)",
    async capacity => {
      const realLimit = pdfVram.limit;
      const canvas = vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
        clearRect: vi.fn(), drawImage: vi.fn(),
      } as unknown as CanvasRenderingContext2D);
      // A page at this test's scale is ~2 MiB. A small real allocator models
      // high-DPI pages under the same constraints, including a filtered page.
      Object.defineProperty(pdfVram, "limit", { value: Math.floor(capacity * 600 * 849 * 4) });
      try {
        const view = await openReader();
        const painted = (n: number) => pageAt(view.root, n).querySelector('canvas[data-reader-pdf-painted="true"]');
        const expectPair = async (edge: number) => {
          await waitFor(() => {
            expect(painted(99)).toBeTruthy();
            expect(painted(edge)).toBeTruthy();
            expect(pdfVram.bytes).toBeLessThanOrEqual(pdfVram.limit);
          }, { timeout: 2000 });
          expect(view.onVisibleLocatorChange).toHaveBeenLastCalledWith(99);
          expect(view.root).not.toHaveTextContent("This page could not be rendered.");
        };
        await scrollTo(view.root, 98, 0.8);
        await expectPair(98);
        const primary = painted(99);
        await scrollTo(view.root, 99, 0.65);
        await expectPair(100);
        await scrollTo(view.root, 98, 0.8);
        await expectPair(98);
        expect(painted(99)).toBe(primary);
        view.unmount();
        expect(pdfVram.bytes).toBe(0);
      } finally {
        Object.defineProperty(pdfVram, "limit", { value: realLimit });
        canvas.mockRestore();
      }
    },
  );

  it("keeps the active page and its margin when a previous page tail is still visible", async () => {
    const view = await openReader();
    const { root, onVisibleLocatorChange } = view;
    await scrollTo(root, 98, 0.8);
    expect(onVisibleLocatorChange).toHaveBeenLastCalledWith(99);
    const margin = () => pageTop(pageAt(root, 99)) - root.scrollTop;
    const initial = margin();
    expect(initial).toBeGreaterThan(GAP);
    expect(initial).toBeLessThan(viewportHeight / 2);
    onVisibleLocatorChange.mockClear();

    view.rerender(<PdfDocumentView {...view.props} zoomScale={2.25} />);
    const preview = root.querySelector<HTMLElement>("[data-layout-revision]")!;
    expect(preview.style.transformOrigin).toContain(String(pageTop(pageAt(root, 99)) - GAP));
    await waitFor(() => expect(pageAt(root, 99).style.width).toBe("1350px"));
    expect(margin()).toBeCloseTo(initial, 5);
    await resize(848);
    expect(margin()).toBeCloseTo(initial, 5);
    view.rerender(<PdfDocumentView {...view.props} zoomScale={1} />);
    await waitFor(() => expect(pageAt(root, 99).style.width).toBe("800px"));
    expect(margin()).toBeCloseTo(initial, 5);
    expect(onVisibleLocatorChange.mock.calls.every(([locator]) => locator === 99)).toBe(true);
  });

  it("uses the latest scroll for rapid zoom changes and clears cancelled zoom previews", async () => {
    const view = await openReader();
    await scrollTo(view.root, 33);
    view.rerender(<PdfDocumentView {...view.props} zoomScale={1.15} />);
    view.rerender(<PdfDocumentView {...view.props} zoomScale={1} />);
    await scrollTo(view.root, 34, 0.24);
    view.rerender(<PdfDocumentView {...view.props} zoomScale={1.5} />);
    view.rerender(<PdfDocumentView {...view.props} zoomScale={1.75} />);
    await waitFor(() => expect(pageAt(view.root, 34).style.width).toBe("1050px"));
    expect(positionWithin(view.root, 34)).toBeCloseTo(0.24, 5);
    await resize(698);
    expect(positionWithin(view.root, 34)).toBeCloseTo(0.24, 5);
  });

  it("uses the latest user scroll as the anchor during successive window resizes", async () => {
    const { root } = await openReader();
    await scrollTo(root, 99, 0.4);
    for (const width of [848, 1048, 748, 548, 648]) {
      await resize(width);
      expect(positionWithin(root, 99)).toBeCloseTo(0.4, 5);
    }
    await scrollTo(root, 120, 0.25);
    await resize(998);
    expect(positionWithin(root, 120)).toBeCloseTo(0.25, 5);
  });

  it("preserves the anchor across coalesced resize notifications and a cancelled resize", async () => {
    const { root } = await openReader();
    await scrollTo(root, 99);
    await act(async () => {
      containerWidth = 1098;
      for (const notify of resizeCallbacks) notify();
      containerWidth = 848;
      for (const notify of resizeCallbacks) notify();
      expect(pageAt(root, 99).style.width).toBe("600px");
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
    });
    expect(pageAt(root, 99).style.width).toBe("800px");
    expect(positionWithin(root, 99)).toBeCloseTo(0.3, 5);
    await act(async () => {
      containerWidth = 1098;
      for (const notify of resizeCallbacks) notify();
      containerWidth = 848;
      for (const notify of resizeCallbacks) notify();
    });
    await scrollTo(root, 120, 0.2);
    await resize(648);
    expect(positionWithin(root, 120)).toBeCloseTo(0.2, 5);
  });

  it("preserves page-top padding and handles mixed measured page heights", async () => {
    pdf.ratios.set(2, 0.75);
    pdf.ratios.set(99, 1.8);
    const { root } = await openReader();
    expect(root.scrollTop).toBe(0);
    await resize(1098);
    expect(root.scrollTop).toBe(0);
    await scrollTo(root, 99);
    await waitFor(() => expect(pageAt(root, 99).style.height).toBe("1890px"));
    await scrollTo(root, 99, 0.2);
    await resize(648);
    expect(positionWithin(root, 99)).toBeCloseTo(0.2, 5);
  });

  it("allows an explicit page jump after a resize and anchors subsequent resizes there", async () => {
    const view = await openReader();
    await scrollTo(view.root, 99);
    await resize(1098);
    view.rerender(
      <PdfDocumentView {...view.props} jump={{ locator: 120, nonce: 1 }} />,
    );
    await waitFor(() =>
      expect(pageAt(view.root, 120).getBoundingClientRect().top).toBe(
        ROOT_TOP + GAP,
      ),
    );
    await resize(648);
    expect(pageAt(view.root, 120).getBoundingClientRect().top).toBe(
      ROOT_TOP + GAP,
    );
  });

  it("clamps restoration at the document end", async () => {
    const { root } = await openReader();
    await scrollTo(root, 160, 0.6);
    await resize(348);
    const lastRect = pageAt(root, 160).getBoundingClientRect();
    expect(lastRect.top).toBeLessThan(ROOT_TOP + viewportHeight);
    expect(lastRect.bottom + GAP).toBeCloseTo(ROOT_TOP + viewportHeight, 5);
  });

  it("acknowledges a citation to the already visible page before later manual scrolling", async () => {
    const view = await openReader();
    view.onVisibleLocatorChange.mockClear();
    view.rerender(
      <PdfDocumentView {...view.props} jump={{ locator: 1, nonce: 1 }} />,
    );
    await waitFor(() =>
      expect(view.onVisibleLocatorChange).toHaveBeenLastCalledWith(1),
    );
    await scrollTo(view.root, 2);
    expect(view.onVisibleLocatorChange).toHaveBeenLastCalledWith(2);
  });

  it("fits a distant pending jump within three canvases and releases a settled anchor", async () => {
    const view = await openReader();
    await scrollTo(view.root, 80);
    await waitFor(() => expect(view.root.querySelectorAll("canvas")).toHaveLength(3));
    view.rerender(
      <PdfDocumentView {...view.props} jump={{ locator: 145, nonce: 1 }} />,
    );
    expect(pageAt(view.root, 145)).toBeTruthy();
    expect(view.root.querySelectorAll("canvas").length).toBeLessThanOrEqual(8);
    await waitFor(() =>
      expect(pageAt(view.root, 145).getBoundingClientRect().top).toBe(ROOT_TOP + GAP),
    );
    // jsdom does not dispatch the scroll event for a programmatic scrollTop write.
    // Leave the reader's confirmed destination intact until its arrival check.
    await act(async () => {
      fireEvent.scroll(view.root);
      await new Promise<void>(resolve => requestAnimationFrame(() => resolve()));
    });
    await scrollTo(view.root, 35);
    await waitFor(() => expect(view.root.querySelectorAll("canvas")).toHaveLength(3));
    expect(view.root.querySelector('[data-reader-unit="145"]')).toBeNull();
  });

  it("acknowledges every repeated same-page citation request", async () => {
    const view = await openReader();
    await scrollTo(view.root, 99);
    for (const nonce of [1, 2, 3]) {
      view.onVisibleLocatorChange.mockClear();
      view.rerender(
        <PdfDocumentView {...view.props} jump={{ locator: 99, nonce }} />,
      );
      await waitFor(() =>
        expect(view.onVisibleLocatorChange).toHaveBeenLastCalledWith(99),
      );
    }
  });

  it("reports the actual visible page while a different-page jump is still pending", async () => {
    const view = await openReader();
    view.onVisibleLocatorChange.mockClear();
    await act(async () => {
      view.rerender(
        <PdfDocumentView {...view.props} jump={{ locator: 120, nonce: 1 }} />,
      );
    });
    // Before the scheduled jump can move the viewport, a pending-target gate
    // must receive page 1, never an optimistic report of destination 120.
    expect(view.onVisibleLocatorChange).toHaveBeenLastCalledWith(1);
    expect(view.onVisibleLocatorChange).not.toHaveBeenCalledWith(120);
    await waitFor(() =>
      expect(pageAt(view.root, 120).getBoundingClientRect().top).toBe(ROOT_TOP + GAP),
    );
    await scrollTo(view.root, 120, 0);
    expect(view.onVisibleLocatorChange).toHaveBeenLastCalledWith(120);
  });
});
