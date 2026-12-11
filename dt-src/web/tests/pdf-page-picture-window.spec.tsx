import { act, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PdfPage, type PdfPageProps } from "@/components/reading/PdfPage";
import type { PdfDocument } from "@/lib/pdfjs-loader";

const { OPS } = vi.hoisted(() => ({
  OPS: {
    save: 10,
    restore: 11,
    transform: 12,
    paintFormXObjectBegin: 13,
    paintFormXObjectEnd: 14,
    paintImageXObject: 85,
  },
}));

vi.mock("@/lib/pdfjs-loader", () => ({
  outputScale: () => 1,
  loadPdfjs: async () => ({
    OPS,
    TextLayer: class {
      async render() {}
      cancel() {}
    },
  }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

afterEach(() => {
  vi.restoreAllMocks();
});

const settle = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

function stubCanvas() {
  return vi
    .spyOn(HTMLCanvasElement.prototype, "getContext")
    .mockReturnValue({
      clearRect: vi.fn(),
      drawImage: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
}

function pageDocument() {
  const calls = { getPage: 0, operators: 0, cleanup: 0 };
  const page = {
    getViewport: ({ scale }: { scale: number }) => ({
      width: 600 * scale,
      height: 800 * scale,
      transform: [scale, 0, 0, -scale, 0, 800 * scale],
    }),
    render: () => ({ promise: Promise.resolve(), cancel: () => undefined }),
    getTextContent: async () => ({ items: [] }),
    getOperatorList: async () => {
      calls.operators += 1;
      return {
        fnArray: [OPS.transform, OPS.paintImageXObject],
        argsArray: [[100, 0, 0, 50, 20, 30], ["img"]],
      };
    },
    cleanup: async () => {
      calls.cleanup += 1;
    },
  };
  return {
    calls,
    doc: {
      getPage: async () => {
        calls.getPage += 1;
        return page;
      },
    } as unknown as PdfDocument,
  };
}

const base: Omit<PdfPageProps, "doc" | "active"> = {
  locator: 1,
  width: 500,
  fallbackRatio: 800 / 600,
  annotations: [],
};

describe("PDF page picture measurement window", () => {
  it("does not read a page's operator list outside the window", async () => {
    stubCanvas();
    const { doc, calls } = pageDocument();
    render(
      <PdfPage
        {...base}
        doc={doc}
        active={false}
        retain={false}
        inkKey="picture-window:inactive"
      />,
    );
    await settle();
    expect(calls.getPage).toBe(0);
    expect(calls.operators).toBe(0);
  });

  it("reads the operators once for a page inside the window", async () => {
    stubCanvas();
    const { doc, calls } = pageDocument();
    const onImageClick = vi.fn();
    const view = render(
      <PdfPage
        {...base}
        doc={doc}
        active
        retain
        inkKey="picture-window:active"
        onImageClick={onImageClick}
      />,
    );
    await waitFor(() => expect(calls.operators).toBe(1));
    const hotspot = await view.findByLabelText("Zoom image");
    expect(hotspot).toBeTruthy();
    expect(onImageClick).not.toHaveBeenCalled();
  });

  it("hands back a page measured only for its pictures", async () => {
    stubCanvas();
    const { doc, calls } = pageDocument();
    const view = render(
      <PdfPage
        {...base}
        doc={doc}
        active
        retain
        inkKey="picture-window:released"
      />,
    );
    await waitFor(() => expect(calls.operators).toBeGreaterThanOrEqual(1));

    view.rerender(
      <PdfPage
        {...base}
        doc={doc}
        active={false}
        retain={false}
        inkKey="picture-window:released"
      />,
    );
    await waitFor(() => expect(calls.cleanup).toBeGreaterThanOrEqual(1));
  });
});
