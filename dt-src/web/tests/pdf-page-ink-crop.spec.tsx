import { act, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PdfPage } from "@/components/reading/PdfPage";
import type { PdfDocument } from "@/lib/pdfjs-loader";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

vi.mock("@/lib/pdfjs-loader", () => ({
  outputScale: () => 1,
  loadPdfjs: async () => ({
    OPS: {
      save: 10,
      restore: 11,
      transform: 12,
      paintFormXObjectBegin: 13,
      paintFormXObjectEnd: 14,
      paintImageXObject: 85,
    },
    TextLayer: class {
      async render() {}
      cancel() {}
    },
  }),
}));

interface Calls {
  getPage: number;
  scratch: number;
  visible: number;
  cleanup: number;
  widths: number[];
  paintTargets: HTMLCanvasElement[];
}

function createInkDocument() {
  const calls: Calls = {
    getPage: 0,
    scratch: 0,
    visible: 0,
    cleanup: 0,
    widths: [],
    paintTargets: [],
  };

  const doc = {
    getPage: async () => {
      calls.getPage += 1;
      return {
        getViewport: ({ scale }: { scale: number }) => ({
          width: 600 * scale,
          height: 800 * scale,
          transform: [scale, 0, 0, -scale, 0, 800 * scale],
        }),
        render: ({
          canvas,
          viewport,
        }: {
          canvas: HTMLCanvasElement;
          viewport: { width: number };
        }) => {
          calls.paintTargets.push(canvas);
          const isScratch = canvas.width > 0 && canvas.width <= 260;
          if (isScratch) {
            calls.scratch += 1;
          } else {
            calls.visible += 1;
            calls.widths.push(Math.round(viewport.width));
          }
          return { promise: Promise.resolve(), cancel: () => {} };
        },
        getTextContent: async () => ({ items: [] }),
        getOperatorList: async () => ({ fnArray: [], argsArray: [] }),
        cleanup: async () => {
          calls.cleanup += 1;
        },
      };
    },
  } as unknown as PdfDocument;

  return { doc, calls };
}

function stubCanvasForInk({
  leftRatio = 0.25,
  rightRatio = 0.75,
  topRatio = 0.15,
  bottomRatio = 0.85,
} = {}) {
  const spy = vi
    .spyOn(HTMLCanvasElement.prototype, "getContext")
    .mockImplementation(function (this: HTMLCanvasElement) {
      return {
        fillStyle: "#ffffff",
        fillRect: () => {},
        clearRect: () => {},
        getImageData: (_x: number, _y: number, w: number, h: number) => {
          const data = new Uint8ClampedArray(w * h * 4).fill(255);
          const x0 = Math.floor(w * leftRatio);
          const x1 = Math.floor(w * rightRatio);
          const y0 = Math.floor(h * topRatio);
          const y1 = Math.floor(h * bottomRatio);
          for (let y = y0; y < y1; y += 1) {
            for (let x = x0; x < x1; x += 1) {
              const i = (y * w + x) * 4;
              data[i] = 16;
              data[i + 1] = 16;
              data[i + 2] = 16;
            }
          }
          return { data, width: w, height: h, colorSpace: "srgb" } as ImageData;
        },
      } as unknown as CanvasRenderingContext2D;
    });
  return () => spy.mockRestore();
}

const settle = () =>
  act(async () => {
    await new Promise((r) => setTimeout(r, 25));
  });

let restoreCanvas: (() => void) | null = null;
afterEach(() => {
  restoreCanvas?.();
  restoreCanvas = null;
});

describe("PDF Fit text ink-margin crop window", () => {
  it("skips ink measurement when page is outside active window", async () => {
    restoreCanvas = stubCanvasForInk();
    const { doc, calls } = createInkDocument();
    render(
      <PdfPage
        doc={doc}
        locator={1}
        width={600}
        fallbackRatio={800 / 600}
        active={false}
        retain={false}
        cropMargins
        annotations={[]}
        inkKey="ink:inactive"
      />,
    );
    await settle();
    expect(calls.getPage).toBe(0);
    expect(calls.scratch).toBe(0);
    expect(calls.visible).toBe(0);
  });

  it("measures active page ink once, expands cropped inner width without double painting, and releases on eviction", async () => {
    restoreCanvas = stubCanvasForInk({
      leftRatio: 0.25,
      rightRatio: 0.75,
      topRatio: 0.15,
      bottomRatio: 0.85,
    });
    const onCropRatio = vi.fn();
    const { doc, calls } = createInkDocument();
    const view = render(
      <PdfPage
        doc={doc}
        locator={1}
        width={600}
        fallbackRatio={800 / 600}
        active
        retain
        cropMargins
        onCropRatio={onCropRatio}
        annotations={[]}
        inkKey="ink:active"
      />,
    );

    await waitFor(() => expect(calls.scratch).toBe(1));
    await waitFor(() => expect(calls.visible).toBe(1));
    // Painted once directly at the cropped fullWidth (~1091px for ~55% span after padding), never twice.
    expect(calls.widths).toHaveLength(1);
    expect(calls.widths[0]).toBeGreaterThan(950);
    expect(onCropRatio).toHaveBeenCalledWith(1, expect.any(Number));

    const stage = view.container.querySelector<HTMLElement>("[data-reader-page-box]");
    expect(stage).not.toBeNull();
    expect(parseFloat(stage!.style.width)).toBeGreaterThan(950);
    expect(stage!.style.transform).toContain("translate(-");

    view.rerender(
      <PdfPage
        doc={doc}
        locator={1}
        width={600}
        fallbackRatio={800 / 600}
        active={false}
        retain={false}
        cropMargins
        annotations={[]}
        inkKey="ink:active"
      />,
    );
    await waitFor(() => expect(calls.cleanup).toBeGreaterThanOrEqual(1));
    // The thumbnail is released after measuring, and the visible surface on eviction.
    expect(calls.paintTargets.map(canvas => [canvas.width, canvas.height])).toEqual([
      [0, 0],
      [0, 0],
    ]);
  });
});
