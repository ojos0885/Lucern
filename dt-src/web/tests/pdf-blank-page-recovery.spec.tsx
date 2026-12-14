import { act, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PdfPage } from "@/components/reading/PdfPage";
import { PdfDocumentView } from "@/components/reading/PdfDocumentView";
import type { PdfDocument } from "@/lib/pdfjs-loader";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

const mockDocState = vi.hoisted(() => ({
  renderCalls: 0,
  failRemaining: 0,
  ratios: new Map<number, number>(),
}));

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
            height: 600 * (mockDocState.ratios.get(locator) ?? 1.4) * scale,
          }),
          render: () => {
            mockDocState.renderCalls += 1;
            if (mockDocState.failRemaining > 0) {
              mockDocState.failRemaining -= 1;
              return {
                promise: Promise.reject(new Error("Cannot use the same canvas during multiple render() operations.")),
                cancel: () => undefined,
              };
            }
            return { promise: Promise.resolve(), cancel: () => undefined };
          },
          getTextContent: async () => ({ items: [] }),
          cleanup: () => undefined,
        }),
      }),
    }),
    TextLayer: class {
      async render() {}
      cancel() {}
    },
  }),
}));

function makePageDoc(onRender: () => { promise: Promise<void>; cancel: () => void }) {
  const cleanup = vi.fn();
  const doc = {
    getPage: async () => ({
      getViewport: ({ scale }: { scale: number }) => ({
        width: 540 * scale,
        height: 754 * scale,
      }),
      render: onRender,
      getTextContent: async () => ({ items: [] }),
      cleanup,
    }),
  } as unknown as PdfDocument;
  return { doc, cleanup };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  mockDocState.renderCalls = 0;
  mockDocState.failRemaining = 0;
  mockDocState.ratios.clear();
});

describe("PDF blank-page prevention & recovery", () => {
  it("does not wipe or re-render a painted canvas when priority or readerTheme changes", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      clearRect: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    let renders = 0;
    const { doc } = makePageDoc(() => {
      renders += 1;
      return { promise: Promise.resolve(), cancel: () => undefined };
    });

    const view = render(
      <PdfPage
        doc={doc}
        locator={148}
        width={900}
        fallbackRatio={1.4}
        active
        priority={2}
        readerTheme="auto"
        annotations={[]}
      />,
    );

    const canvas = () => view.container.querySelector("canvas")!;
    await waitFor(() => expect(canvas().dataset.readerPdfPainted).toBe("true"));
    expect(renders).toBe(1);

    // Promoting jump target (2 -> 0) and switching theme must not wipe/repaint.
    view.rerender(
      <PdfPage
        doc={doc}
        locator={148}
        width={900}
        fallbackRatio={1.4}
        active
        priority={0}
        readerTheme="sepia"
        annotations={[]}
      />,
    );
    await act(async () => {
      await new Promise(resolve => setTimeout(resolve, 40));
    });
    expect(renders).toBe(1);
    expect(canvas().dataset.readerPdfPainted).toBe("true");
    expect(canvas().width).toBeGreaterThan(0);
  });

  it("retries and recovers automatically when canvas paint rejects while text layer succeeds", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      clearRect: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    let attempts = 0;
    const { doc, cleanup } = makePageDoc(() => {
      attempts += 1;
      if (attempts === 1) {
        return {
          promise: Promise.reject(
            new Error("Cannot use the same canvas during multiple render() operations."),
          ),
          cancel: () => undefined,
        };
      }
      return { promise: Promise.resolve(), cancel: () => undefined };
    });

    const view = render(
      <PdfPage
        doc={doc}
        locator={148}
        width={900}
        fallbackRatio={1.4}
        active
        priority={0}
        annotations={[]}
      />,
    );

    await waitFor(
      () => expect(view.container.querySelector("canvas")?.dataset.readerPdfPainted).toBe("true"),
      { timeout: 2500 },
    );
    expect(attempts).toBe(2);
    expect(cleanup).toHaveBeenCalled();
  });

  it("surfaces a retryable error instead of staying silently blank white when canvas persistently fails", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      clearRect: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    let shouldFail = true;
    const { doc } = makePageDoc(() => {
      if (shouldFail) {
        return {
          promise: Promise.reject(new Error("decode failure")),
          cancel: () => undefined,
        };
      }
      return { promise: Promise.resolve(), cancel: () => undefined };
    });

    const view = render(
      <PdfPage
        doc={doc}
        locator={148}
        width={900}
        fallbackRatio={1.4}
        active
        priority={0}
        annotations={[]}
      />,
    );

    const retryBtn = await view.findByRole("button", { name: "Retry" }, { timeout: 3000 });
    expect(retryBtn).toBeTruthy();

    shouldFail = false;
    fireEvent.click(retryBtn);
    await waitFor(
      () => expect(view.container.querySelector("canvas")?.dataset.readerPdfPainted).toBe("true"),
      { timeout: 2500 },
    );
  });

  it("does not leave movingFast stuck after TOC/sidebar resize jumps scrollTop", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      clearRect: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    let containerWidth = 1000;
    const viewportHeight = 800;
    const resizeCallbacks = new Set<() => void>();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(private readonly cb: () => void) {}
        observe() {
          resizeCallbacks.add(this.cb);
        }
        disconnect() {
          resizeCallbacks.delete(this.cb);
        }
      },
    );
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (this: HTMLElement) {
      return this.classList.contains("dt-reader-scroll") ? containerWidth : 0;
    });
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(function (this: HTMLElement) {
      return this.classList.contains("dt-reader-scroll") ? viewportHeight : 0;
    });
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      if (this.classList.contains("dt-reader-scroll")) {
        return new DOMRect(0, 44, containerWidth, viewportHeight);
      }
      if (this.dataset.readerUnit) {
        const root = this.closest<HTMLElement>(".dt-reader-scroll")!;
        const top = 16 + Number.parseFloat(this.parentElement?.style.top || "0");
        return new DOMRect(
          24,
          44 + top - root.scrollTop,
          Number.parseFloat(this.style.width),
          Number.parseFloat(this.style.height),
        );
      }
      return new DOMRect();
    });

    const view = render(
      <PdfDocumentView
        materialId="accounting-book"
        unitCount={582}
        annotations={[]}
        jump={{ locator: 148, nonce: 1 }}
        onSelection={vi.fn()}
      />,
    );
    const root = view.container.querySelector<HTMLElement>(".dt-reader-scroll")!;
    let scrollTop = 0;
    Object.defineProperty(root, "scrollTop", {
      configurable: true,
      get: () => scrollTop,
      set: (value: number) => {
        scrollTop = Math.max(0, value);
      },
    });
    Object.defineProperty(root, "scrollHeight", {
      configurable: true,
      get: () => {
        const spacer = root.querySelector<HTMLElement>("[data-layout-revision]");
        return spacer ? Number.parseFloat(spacer.style.height) + 32 : viewportHeight;
      },
    });

    await waitFor(() =>
      expect(root.querySelector('[data-reader-unit="148"] canvas')?.getAttribute("data-reader-pdf-painted")).toBe("true"),
    );

    // Trigger a TOC open / preset switch width change and fire the browser scroll event that accompanies anchor restoration.
    await act(async () => {
      containerWidth = 1170;
      for (const cb of resizeCallbacks) cb();
    });
    await act(async () => {
      fireEvent.scroll(root);
      await new Promise<void>(resolve => window.requestAnimationFrame(() => resolve()));
      await new Promise<void>(resolve => setTimeout(resolve, 120));
    });

    // All three pages around 148 (147, 148, 149) must stay active & painted — movingFast must NOT be stuck true!
    await waitFor(() => {
      const activeCanvases = root.querySelectorAll('[data-reader-unit] canvas');
      expect(activeCanvases.length).toBe(3);
    });
  });

  it("recovers an exposed neighbour (priority 1) after desktop hide/restore drops its canvas backing store", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      clearRect: vi.fn(),
      fillRect: vi.fn(),
      drawImage: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    let renders = 0;
    const { doc } = makePageDoc(() => {
      renders += 1;
      return { promise: Promise.resolve(), cancel: () => undefined };
    });

    const view = render(
      <PdfPage
        doc={doc}
        locator={98}
        width={600}
        fallbackRatio={1.4}
        active
        retain
        priority={1}
        annotations={[]}
      />,
    );

    const canvas = () => view.container.querySelector("canvas")!;
    await waitFor(() => expect(canvas().dataset.readerPdfPainted).toBe("true"));
    expect(renders).toBe(1);

    // Simulate Electron hiding/restoring the window and dropping GPU backing store.
    canvas().width = 0;
    canvas().height = 0;
    await act(async () => {
      window.dispatchEvent(
        new CustomEvent("lucern:desktop-visibility", {
          detail: { state: "visible", visible: true },
        }),
      );
    });

    await waitFor(() => expect(renders).toBe(2));
    await waitFor(() => expect(canvas().dataset.readerPdfPainted).toBe("true"));
    expect(canvas().width).toBeGreaterThan(0);
  });
});
