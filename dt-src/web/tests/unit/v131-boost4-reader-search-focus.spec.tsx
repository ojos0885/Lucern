import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MaterialDetail } from "@/lib/reading-api";
import { READER_ACTION_EVENT } from "@/lib/reading-reader-action";

const mocks = vi.hoisted(() => ({
  material: null as MaterialDetail | null,
  saveReadingPosition: vi.fn().mockResolvedValue(undefined),
  searchMaterialText: vi.fn().mockResolvedValue({
    material_id: "pdf_split_focus",
    query: "eigenvalue",
    total_hits: 2,
    truncated: false,
    empty_text_pages_count: 0,
    hits: [
      { locator: 12, match_text: "eigenvalue", snippet: "eigenvalue theorem" },
      { locator: 45, match_text: "eigenvalue", snippet: "eigenvalue decomposition" },
    ],
  }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (typeof opts?.defaultValue === "string") return opts.defaultValue;
      if (key === "reader.paneALabel") return "Pane A";
      if (key === "reader.paneBLabel") return "Pane B";
      return key;
    },
    i18n: { language: "en" },
  }),
}));

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({
    material: mocks.material,
    annotations: [],
    loading: false,
    openFailedFor: null,
    error: null,
    openMaterial: vi.fn(),
    closeMaterial: vi.fn(),
    saveMark: vi.fn().mockResolvedValue(true),
    removeMark: vi.fn().mockResolvedValue(true),
    mergeMark: vi.fn(),
    dismissError: vi.fn(),
    setError: vi.fn(),
    reportViewport: vi.fn(),
  }),
}));

vi.mock("@/context/AppShellContext", () => ({
  useOptionalAppShell: () => ({ zenPracticeMode: false }),
}));

vi.mock("@/lib/reading-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reading-api")>();
  return {
    ...actual,
    getReadingPosition: vi.fn().mockResolvedValue({ locator: 1, source_anchor: "", percentage: 0 }),
    saveReadingPosition: (...args: unknown[]) => mocks.saveReadingPosition(...args),
    searchMaterialText: (...args: unknown[]) => mocks.searchMaterialText(...args),
  };
});

// Intentionally DO NOT mock ReaderSearchBar so real DOM focus, selection, Escape handling,
// and onFocusCapture sync are exercised end-to-end with ReaderPane.
vi.mock("@/components/reading/ReaderDocumentViews", () => ({
  PdfDocumentView: (props: {
    paneId?: string;
    jump?: { locator: number } | null;
    onPaneActivate?: () => void;
    onVisibleLocatorChange?: (loc: number) => void;
  }) => (
    <div
      data-testid={`pdf-desk-${props.paneId ?? "primary"}`}
      className="dt-reader-desk"
      tabIndex={0}
      data-jump-locator={props.jump ? String(props.jump.locator) : ""}
      onFocus={() => props.onPaneActivate?.()}
      onMouseDown={() => props.onPaneActivate?.()}
    >
      <button
        type="button"
        data-testid={`scroll-primary-to-7-${props.paneId ?? "primary"}`}
        onClick={() => props.onVisibleLocatorChange?.(7)}
      >
        Scroll 7
      </button>
    </div>
  ),
  EpubDocumentView: () => null,
  TextUnitView: () => null,
  AnnotationList: () => null,
  AnnotationActions: () => null,
  AnnotationPopover: () => null,
  FeatureSpotlight: () => null,
  ParseComparePanel: () => null,
  PdfVisionOcrBanner: () => null,
  StickyPinTray: () => null,
  OrbitMicroQuizBar: () => null,
}));

vi.mock("@/components/reading/TextbookKcBridgeChip", () => ({
  TextbookKcBridgeChip: () => null,
}));

vi.mock("@/components/reading/ReadingExtensionBar", () => ({
  ReadingExtensionBar: () => null,
}));

import { ReaderPane } from "@/components/reading/ReaderPane";

function makePdfMaterial(): MaterialDetail {
  return {
    material_id: "pdf_split_focus",
    filename: "strang.pdf",
    title: "Linear Algebra",
    mime: "application/pdf",
    source_type: "upload",
    render_mode: "pdf",
    has_raw_view: true,
    unit: "page",
    unit_count: 100,
    revision: 1,
    outline: [],
    outline_text: "",
    unit_refs: [],
    byte_size: 1024,
    char_count: 10000,
    created_at: 1,
    annotation_count: 0,
    page_labels: [],
    extractor: "pymupdf",
  } as MaterialDetail;
}

function focusElement(el: HTMLElement): void {
  act(() => {
    el.focus();
  });
}

function dispatchCtrlF(target: EventTarget): KeyboardEvent {
  const ev = new KeyboardEvent("keydown", {
    key: "f",
    ctrlKey: true,
    bubbles: true,
    cancelable: true,
  });
  act(() => {
    target.dispatchEvent(ev);
  });
  return ev;
}

describe("ReaderPane + real ReaderSearchBar Ctrl+F focus & split-pane routing", () => {
  beforeEach(() => {
    mocks.material = makePdfMaterial();
    mocks.saveReadingPosition.mockClear();
    mocks.searchMaterialText.mockClear();
    window.localStorage.removeItem("dt.reader.autoJump");
  });

  afterEach(() => {
    cleanup();
    window.localStorage.removeItem("dt.reader.autoJump");
  });

  it("transfers real DOM focus on cross-pane Ctrl+F, syncs direct input focus, restores pane focus on Escape, and preserves single-pane passthrough", async () => {
    render(<ReaderPane onClose={vi.fn()} />);

    // Enter vertical split mode
    fireEvent.click(screen.getByTestId("reader-display-popover-trigger"));
    fireEvent.click(screen.getByTestId("reader-split-vertical"));

    const paneA = screen.getByTestId("pdf-desk-primary");
    const paneB = screen.getByTestId("pdf-desk-secondary");

    // 1) Pane A Ctrl+F opens real ReaderSearchBar and moves real document.activeElement to input
    focusElement(paneA);
    expect(dispatchCtrlF(paneA).defaultPrevented).toBe(true);
    const input = (await screen.findByTestId("pdf-search-input")) as HTMLInputElement;
    await waitFor(() => expect(document.activeElement).toBe(input));
    expect(screen.getByTestId("pdf-search-active-pane").textContent).toBe("Pane A");

    // Second Ctrl+F while inside the search input falls through (isEditable)
    expect(dispatchCtrlF(input).defaultPrevented).toBe(false);

    // Second Ctrl+F back on Pane A (same pane) also falls through
    focusElement(paneA);
    expect(dispatchCtrlF(paneA).defaultPrevented).toBe(false);

    // 2) Switch to Pane B and press Ctrl+F -> intercepts and moves focus back to search input
    focusElement(paneB);
    expect(screen.getByTestId("pdf-search-active-pane").textContent).toBe("Pane B");
    expect(dispatchCtrlF(paneB).defaultPrevented).toBe(true);
    await waitFor(() => expect(document.activeElement).toBe(input));

    // 3) Activate Pane A, then click directly into search input WITHOUT Ctrl+F:
    //    onFocusCapture updates searchFocusedPaneRef to Pane A, so switching to Pane B
    //    and pressing Ctrl+F MUST intercept and re-focus the search input!
    focusElement(paneA);
    focusElement(input);
    focusElement(paneB);
    expect(dispatchCtrlF(paneB).defaultPrevented).toBe(true);
    await waitFor(() => expect(document.activeElement).toBe(input));

    // Reverse direction: Pane B focused search input -> click Pane A -> Ctrl+F intercepts!
    focusElement(paneB);
    focusElement(input);
    focusElement(paneA);
    expect(dispatchCtrlF(paneA).defaultPrevented).toBe(true);
    await waitFor(() => expect(document.activeElement).toBe(input));

    // 4) Pressing Escape in pdf-search-input closes search AND restores focus to active pane (Pane A)
    //    rather than dropping focus to document.body, so immediate Ctrl+F re-opens cleanly.
    fireEvent.keyDown(input, { key: "Escape" });
    expect(screen.queryByTestId("pdf-search-input")).toBeNull();
    expect(document.activeElement).toBe(paneA);

    // Synchronous Ctrl+F immediately after Escape re-opens search cleanly (no stale searchOpen closure)
    expect(dispatchCtrlF(document.activeElement!).defaultPrevented).toBe(true);
    const reopenedInput = (await screen.findByTestId("pdf-search-input")) as HTMLInputElement;
    await waitFor(() => expect(document.activeElement).toBe(reopenedInput));

    // 5) Exit split mode while search is open -> single-pane Ctrl+F falls through
    fireEvent.click(screen.getByTestId("reader-split-close"));
    expect(screen.getByTestId("reader-pdf-viewport").getAttribute("data-split-mode")).toBe("single");
    focusElement(paneA);
    expect(dispatchCtrlF(paneA).defaultPrevented).toBe(false);
  });

  it("does not freeze primary pane reading-position saves when reader_action goto targets secondary split pane", async () => {
    window.localStorage.setItem("dt.reader.autoJump", "1");
    render(<ReaderPane onClose={vi.fn()} />);

    // Wait for initial reading position hydration to clear placementPendingRef
    await waitFor(() => {
      expect(screen.getByTestId("pdf-desk-primary")).toBeTruthy();
    });
    await act(async () => {
      await Promise.resolve();
    });

    // Enter vertical split mode and activate Pane B
    fireEvent.click(screen.getByTestId("reader-display-popover-trigger"));
    fireEvent.click(screen.getByTestId("reader-split-vertical"));
    const paneB = screen.getByTestId("pdf-desk-secondary");
    fireEvent.mouseDown(paneB);
    expect(screen.getByTestId("reader-pdf-viewport").getAttribute("data-active-pane")).toBe("secondary");

    // Assistant emits reader_action goto page 50 -> must route to Pane B WITHOUT locking primary pendingTargetRef
    act(() => {
      window.dispatchEvent(
        new CustomEvent(READER_ACTION_EVENT, {
          detail: {
            material_id: "pdf_split_focus",
            reader_action: "goto",
            locator: 50,
          },
        }),
      );
    });
    expect(paneB.getAttribute("data-jump-locator")).toBe("50");
    expect(screen.getByTestId("pdf-desk-primary").getAttribute("data-jump-locator")).toBe("");

    // Primary pane scrolls to page 7 -> saveReadingPosition MUST fire (proving pendingTargetRef was not poisoned at 50)
    fireEvent.click(screen.getByTestId("scroll-primary-to-7-primary"));
    await waitFor(
      () => {
        expect(mocks.saveReadingPosition).toHaveBeenCalledWith(
          "pdf_split_focus",
          expect.objectContaining({ locator: 7 }),
        );
      },
      { timeout: 1500 },
    );
  });
});
