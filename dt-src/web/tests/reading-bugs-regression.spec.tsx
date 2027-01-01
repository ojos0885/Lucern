import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { PdfDocumentView, type PdfDocumentViewProps } from "@/components/reading/PdfDocumentView";
import { PdfSnipActions } from "@/components/reading/PdfSnipActions";
import { PdfMarqueeLayer } from "@/components/reading/PdfMarqueeLayer";
import { StickyPinTray, READER_PIN_SNIP_EVENT } from "@/components/reading/StickyPinTray";
import { SourceNavigator } from "@/components/reading/workspace/SourceNavigator";
import { READER_CLEAR_FLASH_EVENT } from "@/lib/reading-reader-action";
import type { ReadingLibraryMaterial, ReadingWorkspaceTab } from "@/lib/reading-workspace-api";

initI18n("zh");

vi.mock("@/lib/pdfjs-loader", () => ({
  outputScale: () => 1,
  pdfjsWasmUrl: () => "/pdfjs/wasm/",
  pdfjsCMapUrl: () => "/pdfjs/cmaps/",
  loadPdfjs: async () => ({
    getDocument: () => ({
      destroy: async () => undefined,
      promise: Promise.resolve({
        getPage: async () => ({
          getViewport: ({ scale }: { scale: number }) => ({
            width: 600 * scale,
            height: 848 * scale,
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

const GAP = 16;
const ROOT_TOP = 60;
const CONTAINER_WIDTH = 648;
const VIEWPORT_HEIGHT = 600;

function pageTop(page: HTMLElement): number {
  return GAP + Number.parseFloat(page.parentElement?.style.top || "0");
}

function setupPdfViewportMocks() {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(function (this: HTMLElement) {
    return this.classList.contains("dt-reader-scroll") ? VIEWPORT_HEIGHT : 0;
  });
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (this: HTMLElement) {
    return this.classList.contains("dt-reader-scroll") ? CONTAINER_WIDTH : 0;
  });
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    if (this.classList.contains("dt-reader-scroll")) {
      return new DOMRect(100, ROOT_TOP, CONTAINER_WIDTH, VIEWPORT_HEIGHT);
    }
    if (this.dataset.readerUnit) {
      const root = this.closest<HTMLElement>(".dt-reader-scroll")!;
      return new DOMRect(
        124,
        ROOT_TOP + pageTop(this) - root.scrollTop,
        Number.parseFloat(this.style.width) || 600,
        Number.parseFloat(this.style.height) || 848,
      );
    }
    return new DOMRect(0, 0, 600, 848);
  });
}

async function openPdfView(overrides: Partial<PdfDocumentViewProps> = {}) {
  const onVisibleLocatorChange = vi.fn();
  const props: PdfDocumentViewProps = {
    materialId: "prob-424",
    unitCount: 424,
    annotations: [],
    jump: null,
    onSelection: vi.fn(),
    onVisibleLocatorChange,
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
      const contentHeight = spacer ? Number.parseFloat(spacer.style.height) + GAP * 2 : VIEWPORT_HEIGHT;
      scrollTop = Math.max(0, Math.min(value, contentHeight - VIEWPORT_HEIGHT));
    },
  });
  Object.defineProperty(root, "scrollHeight", {
    configurable: true,
    get: () => {
      const spacer = root.querySelector<HTMLElement>("[data-layout-revision]");
      return spacer ? Number.parseFloat(spacer.style.height) + GAP * 2 : VIEWPORT_HEIGHT;
    },
  });
  await waitFor(() => expect(root.querySelector('[data-reader-unit="1"]')).toBeTruthy());
  return { ...view, root, props, onVisibleLocatorChange };
}

beforeEach(() => {
  setupPdfViewportMocks();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Reading live-app regressions (snip cancel, sticky pin flash, 3-column TOC jump)", () => {
  it("renders a full-size native dismiss button on PdfSnipActions without Button px-3 crush and clears flash", () => {
    const onDismiss = vi.fn();
    const onExitSnipMode = vi.fn();
    const clearSpy = vi.fn();
    window.addEventListener(READER_CLEAR_FLASH_EVENT, clearSpy);
    try {
      render(
        <PdfSnipActions
          materialId="m-1"
          materialTitle="Attention Is All You Need"
          initialCapture={{
            locator: 3,
            screenRect: { left: 100, top: 100, width: 220, height: 180 },
            normRect: [0.2, 0.2, 0.8, 0.6],
            bbox: [200, 200, 800, 600],
            dataUrl: "data:image/png;base64,iVBORw0KGgo=",
          }}
          onDismiss={onDismiss}
          onExitSnipMode={onExitSnipMode}
        />,
      );

      const bar = screen.getByTestId("pdf-area-snip-bar");
      const buttons = bar.querySelectorAll("button");
      expect(buttons[buttons.length - 1]).toHaveAttribute("data-testid", "snip-dismiss-btn");

      const dismissBtn = screen.getByTestId("snip-dismiss-btn");
      expect(dismissBtn.tagName).toBe("BUTTON");
      expect(dismissBtn.className).toContain("h-7");
      expect(dismissBtn.className).toContain("w-7");
      expect(dismissBtn.className).not.toContain("px-3");

      fireEvent.click(dismissBtn);
      expect(onDismiss).toHaveBeenCalledOnce();
      expect(onExitSnipMode).toHaveBeenCalledOnce();
      expect(clearSpy).toHaveBeenCalledOnce();
    } finally {
      window.removeEventListener(READER_CLEAR_FLASH_EVENT, clearSpy);
    }
  });

  it("keeps the action bar inside the PDF even when a companion and outline are open", () => {
    const pane = document.createElement("div");
    pane.getBoundingClientRect = () => new DOMRect(244, 85, 576, 670);
    render(
      <PdfSnipActions
        materialId="class-notes"
        scrollRef={{ current: pane }}
        initialCapture={{
          locator: 3,
          screenRect: { left: 617, top: 276, width: 154, height: 68 },
          normRect: [0.4, 0.2, 0.8, 0.6],
          bbox: [400, 200, 800, 600],
          dataUrl: "data:image/png;base64,iVBORw0KGgo=",
        }}
        onDismiss={vi.fn()}
      />,
    );
    const bar = screen.getByTestId("pdf-area-snip-bar");
    expect(bar.style.maxWidth).toBe("552px");
    expect(parseFloat(bar.style.left)).toBe(256);
  });

  it("clamps unfolded PdfSnipActions toolbar dynamically using measured width without clipping viewport right edge", () => {
    const origInnerWidth = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 900 });
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      if (this.dataset.testid === "pdf-area-snip-bar") {
        return new DOMRect(0, 0, 600, 40);
      }
      return new DOMRect(0, 0, 600, 848);
    });
    try {
      render(
        <PdfSnipActions
          materialId="m-1"
          materialTitle="Calculus"
          materialKind="general"
          initialCapture={{
            locator: 3,
            screenRect: { left: 760, top: 100, width: 120, height: 80 },
            normRect: [0.2, 0.2, 0.8, 0.6],
            bbox: [200, 200, 800, 600],
            dataUrl: "data:image/png;base64,iVBORw0KGgo=",
          }}
          onDismiss={vi.fn()}
        />,
      );
      const bar = screen.getByTestId("pdf-area-snip-bar");
      // 900 - 600 - 12 = 288 (never overflows right edge!)
      expect(Number.parseFloat(bar.style.left)).toBe(288);
    } finally {
      Object.defineProperty(window, "innerWidth", { configurable: true, value: origInnerWidth });
    }
  });

  it("accepts Escape as soon as a PDF jump highlight is committed", async () => {
    let pressed = false;
    // Profiler observes the DOM commit before the next passive effect pass.
    const dismissOnCommit = () => {
      if (pressed || !document.querySelector(".dt-reader-flash")) return;
      pressed = true;
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    };
    const view = render(
      <React.Profiler id="flash" onRender={dismissOnCommit}>
        <PdfDocumentView
          materialId="prob-424"
          unitCount={1}
          annotations={[]}
          onSelection={vi.fn()}
          jump={{ locator: 1, bbox: [150, 150, 750, 550], bboxSpace: "normalised", nonce: 1 }}
        />
      </React.Profiler>,
    );
    await waitFor(() => expect(pressed).toBe(true));
    await waitFor(() => expect(view.container.querySelector(".dt-reader-flash")).toBeNull());
  });

  it("clears PDF bbox jump highlight on page click, Escape, and closing a StickyPinTray card", async () => {
    const view = await openPdfView({ unitCount: 15 });
    render(<StickyPinTray onJumpToLocator={vi.fn()} />);

    // Trigger bbox jump highlight (the exact path StickyPinTray uses)
    view.rerender(
      <PdfDocumentView
        {...view.props}
        jump={{ locator: 1, bbox: [150, 150, 750, 550], bboxSpace: "normalised", nonce: 1 }}
      />,
    );
    await waitFor(() => {
      expect(view.container.querySelector(".dt-reader-flash")).toBeTruthy();
    });

    // 1. Clicking the page dismisses the yellow flash immediately
    fireEvent.mouseDown(view.root, { button: 0, detail: 1, clientX: 200, clientY: 200 });
    await waitFor(() => {
      expect(view.container.querySelector(".dt-reader-flash")).toBeNull();
    });

    // 2. Pressing Escape dismisses a new flash
    view.rerender(
      <PdfDocumentView
        {...view.props}
        jump={{ locator: 1, bbox: [150, 150, 750, 550], bboxSpace: "normalised", nonce: 2 }}
      />,
    );
    await waitFor(() => {
      expect(view.container.querySelector(".dt-reader-flash")).toBeTruthy();
    });
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => {
      expect(view.container.querySelector(".dt-reader-flash")).toBeNull();
    });

    // 3. Closing a pinned card in StickyPinTray clears its page flash
    view.rerender(
      <PdfDocumentView
        {...view.props}
        jump={{ locator: 1, bbox: [150, 150, 750, 550], bboxSpace: "normalised", nonce: 3 }}
      />,
    );
    await waitFor(() => {
      expect(view.container.querySelector(".dt-reader-flash")).toBeTruthy();
    });
    act(() => {
      window.dispatchEvent(
        new CustomEvent(READER_PIN_SNIP_EVENT, {
          detail: {
            locator: 1,
            label: "Fig 1 · p.1",
            imageDataUrl: "data:image/png;base64,iVBORw0KGgo=",
            bbox: [150, 150, 750, 550],
          },
        }),
      );
    });
    const pinCard = screen.getByTestId("sticky-pin-card-1");
    const closeBtn = pinCard.querySelector('button[aria-label="关闭"], button[aria-label="Close"]') as HTMLButtonElement;
    expect(closeBtn).toBeTruthy();
    fireEvent.click(closeBtn);
    await waitFor(() => {
      expect(view.container.querySelector(".dt-reader-flash")).toBeNull();
    });
  });

  it("forwards a short click on a saved annotation inside snipMode so stored yellow highlights remain removable", () => {
    const onAnnotationClick = vi.fn();
    function Harness() {
      const scrollRef = React.useRef<HTMLDivElement | null>(null);
      return (
        <div ref={scrollRef} className="dt-reader-scroll">
          <div data-reader-unit="3">
            <button
              type="button"
              data-reader-annotation="ann-fig1"
              onClick={onAnnotationClick}
            >
              Fig 1 highlight
            </button>
          </div>
          <PdfMarqueeLayer
            scrollRef={scrollRef}
            materialId="m-1"
            snipMode
            onExitSnipMode={vi.fn()}
          />
        </div>
      );
    }

    render(<Harness />);
    const markBtn = screen.getByRole("button", { name: "Fig 1 highlight" });
    fireEvent.pointerDown(markBtn, { button: 0, pointerId: 1, clientX: 140, clientY: 160 });
    fireEvent.pointerUp(window, { button: 0, pointerId: 1, clientX: 142, clientY: 161 });
    expect(onAnnotationClick).toHaveBeenCalledOnce();
  });

  it("does not place SourceNavigator on lg:row-start-2 so 3-column outline mode never crushes the PDF stage", () => {
    const pdfMaterial: ReadingLibraryMaterial = {
      material_id: "prob-424",
      content_id: "c-424",
      filename: "概率论与数理统计(浙大四版).pdf",
      title: "概率论与数理统计(浙大四版).pdf",
      render_mode: "pdf",
      source_kind: "file",
      source_url: "",
      mime: "application/pdf",
      cover_url: "",
      duration_seconds: 0,
      status: "ready",
      progress: 1,
      error_code: "",
      error_detail: "",
      created_at: 1,
      updated_at: 1,
      last_opened_at: 1,
    };
    const tabs: ReadingWorkspaceTab[] = [
      { material: pdfMaterial, tab_order: 0, pinned: false, opened: true, added_at: 1 },
    ];
    const onNavigate = vi.fn();

    const { container } = render(
      <SourceNavigator
        material={pdfMaterial}
        materials={tabs}
        activeMaterialId="prob-424"
        onSelectMaterial={vi.fn()}
        onRemoveMaterial={vi.fn()}
        outline={[{ locator: 70, title: "§1 二维随机变量", level: 2, synthesised: false }]}
        pageHeadings={[]}
        activeHeadingId={null}
        onNavigateHeading={vi.fn()}
        refs={[]}
        transcript={[]}
        transcriptUnavailable={false}
        chaptersOnly={false}
        search=""
        onSearch={vi.fn()}
        activeLocator={70}
        annotationCount={0}
        unitCount={424}
        open
        onClose={vi.fn()}
        onNavigate={onNavigate}
        bookmarks={[]}
        onRemoveBookmark={vi.fn()}
      />,
    );

    const aside = container.querySelector("aside[data-reading-navigator]")!;
    expect(aside).toHaveRole("region");
    expect(aside).toHaveAccessibleName();
    expect(aside.className).not.toContain("row-start-2");

    fireEvent.click(screen.getByText("§1 二维随机变量"));
    expect(onNavigate).toHaveBeenCalledWith(70);
  });

  it("jumps reliably to page 70 of a 424-page PDF without leaving the viewport blank", async () => {
    const view = await openPdfView({ unitCount: 424 });

    view.rerender(
      <PdfDocumentView {...view.props} jump={{ locator: 70, nonce: 1 }} />,
    );

    await waitFor(() => {
      const target = view.root.querySelector<HTMLElement>('[data-reader-unit="70"]');
      expect(target).toBeTruthy();
      expect(target!.getBoundingClientRect().top).toBe(ROOT_TOP + GAP);
    });
    await act(async () => {
      fireEvent.scroll(view.root);
      await new Promise<void>(resolve => window.requestAnimationFrame(() => resolve()));
    });
    expect(view.onVisibleLocatorChange).toHaveBeenLastCalledWith(70);
  });
});
