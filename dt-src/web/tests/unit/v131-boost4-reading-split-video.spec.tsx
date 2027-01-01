import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { extractPdfPageLinks, resolvePdfDestinationPage } from "@/lib/pdf-links";
import { PdfWorkerPages } from "@/lib/pdf-worker-pages";
import {
  formatLogicalPageDisplay,
  logicalLabelForPage,
  resolvePageJumpInput,
} from "@/lib/pdf-page-labels";
import {
  dominantAnnotationColorForPage,
  READING_SEMANTIC_JUMP_EVENT,
  resolveNodeSemanticColor,
} from "@/lib/reading-semantic-colors";
import {
  buildVideoTimestampJumpHref,
  detectVideoHighDensityHints,
  extractClockMentions,
  formatVideoClock,
  isSttGibberish,
  parseVideoTimestampSectionId,
  sanitizeSttText,
} from "@/lib/video-segment-hints";
import {
  bilibiliEpisodeUrl,
  bilibiliVideoIdAndPart,
} from "@/lib/reading-video-sources";
import { AnnotationLayer } from "@/components/reading/AnnotationLayer";
import { ReviewFeedback } from "@/components/learning/practice/session/ReviewFeedback";
import { VideoSlideFilmstrip } from "@/components/reading/workspace/VideoSlideFilmstrip";
import { ReadingConceptMapModal } from "@/components/reading/ReadingConceptMapModal";
import { VideoStudyComposer } from "@/components/reading/workspace/VideoStudyComposer";
import { KnowledgeSheetPageRenderer } from "@/features/knowledge-sheet/KnowledgeSheetPageRenderer";
import { SourceAnchorChips } from "@/features/knowledge-sheet/sheet-shared";
import type { KnowledgeSheetDeck, KnowledgeSheetPage } from "@/features/knowledge-sheet/types";
import {
  VIDEO_FREEZE_FRAME_EVENT,
  type VideoFreezeFrameAttachment,
} from "@/lib/video-frame-capture";
import {
  buildIllustratedArticlePrompt,
  buildKeyframeFreezeFrameFromDataUrl,
  fetchKeyframeImageDataUrl,
  type VideoKeyframeItem,
} from "@/lib/video-keyframes-api";
import type { AnnotationItem, MaterialDetail } from "@/lib/reading-api";

const mocks = vi.hoisted(() => ({
  material: null as MaterialDetail | null,
  annotations: [] as AnnotationItem[],
  error: null as string | null,
  saveMark: vi.fn().mockResolvedValue(true),
  removeMark: vi.fn().mockResolvedValue(true),
  mergeMark: vi.fn(),
  reportViewport: vi.fn(),
  openMaterial: vi.fn(),
  closeMaterial: vi.fn(),
  dismissError: vi.fn(),
  setError: vi.fn(),
  saveReadingPosition: vi.fn().mockResolvedValue(undefined),
  generateSlideCheck: vi.fn(),
  commitCheck: vi.fn(),
  getConceptMap: vi.fn(),
  pdfPaneCalls: [] as Array<{
    paneId?: string;
    zoomScale?: number;
    renderWindowRadius?: number;
    splitPaneCount?: number;
    jumpLocator?: number;
    flashColor?: string;
    pulse?: boolean;
  }>,
  searchHits: [
    { locator: 120, match_text: "eigenvalue theorem", snippet: "eigenvalue theorem" },
  ],
  videoSeries: {
    id: "BV1xx411c7mD",
    title: "高等数学精讲",
    status: "ok",
    complete: true,
    items: [
      { position: 1, id: "BV1xx411c7mD?p=1", title: "P1 极限定义", available: true },
      { position: 2, id: "BV1xx411c7mD?p=2", title: "P2 洛必达法则", available: true },
      { position: 3, id: "BV1xx411c7mD?p=3", title: "P3 泰勒展开", available: true },
    ],
  },
  openVideoStudy: vi.fn().mockResolvedValue({
    workspace_id: "ws-bili",
    material_id: "bili_p2",
    session_id: "",
    resumed: false,
  }),
  sendMessage: vi.fn().mockResolvedValue(undefined),
  keyframeItems: [] as VideoKeyframeItem[],
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (typeof opts?.defaultValue === "string") return opts.defaultValue;
      if (key === "{{unit}} {{n}} / {{total}}") {
        return `${opts?.unit ?? "Page"} ${opts?.n ?? 1} / ${opts?.total ?? 1}`;
      }
      if (key === "Page {{page}}") return `Page ${opts?.page ?? 1}`;
      return key;
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({
    material: mocks.material,
    annotations: mocks.annotations,
    loading: false,
    openFailedFor: null,
    error: mocks.error,
    openMaterial: mocks.openMaterial,
    closeMaterial: mocks.closeMaterial,
    saveMark: mocks.saveMark,
    removeMark: mocks.removeMark,
    mergeMark: mocks.mergeMark,
    dismissError: mocks.dismissError,
    setError: mocks.setError,
    reportViewport: mocks.reportViewport,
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
    getMaterialConceptMap: (...args: unknown[]) => mocks.getConceptMap(...args),
    rawMaterialUrl: (id: string) => `/materials/${id}/raw`,
  };
});

vi.mock("@/lib/reading-workspace-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reading-workspace-api")>();
  return {
    ...actual,
    fetchUnifiedBilinks: vi.fn().mockResolvedValue({ incoming_notes: [] }),
    getVideoSeries: vi.fn().mockImplementation(async () => mocks.videoSeries),
    openVideoStudy: (...args: unknown[]) => mocks.openVideoStudy(...args),
  };
});

vi.mock("@/lib/closed-loop-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/closed-loop-api")>();
  return {
    ...actual,
    generateVideoSlideMicroCheck: (...args: unknown[]) => mocks.generateSlideCheck(...args),
    commitMicroCheck: (...args: unknown[]) => mocks.commitCheck(...args),
  };
});

vi.mock("@/lib/video-keyframes-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/video-keyframes-api")>();
  return {
    ...actual,
    fetchVideoKeyframes: vi.fn(async () => ({
      material_id: "vid-kf",
      source_mode: "local",
      items: mocks.keyframeItems,
      can_extract_local_video: true,
    })),
  };
});

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: { isStreaming: false },
    sendMessage: (...args: unknown[]) => mocks.sendMessage(...args),
    cancelStreamingTurn: vi.fn(),
  }),
}));

vi.mock("@/components/reading/ReaderSearchBar", () => ({
  ReaderSearchBar: ({
    focusNonce,
    activePaneLabel,
    onJumpToHit,
    onClose,
  }: {
    focusNonce?: number;
    activePaneLabel?: string | null;
    onJumpToHit: (hit: { locator: number; match_text: string }) => void;
    onClose: () => void;
  }) => (
    <div
      data-testid="mock-reader-search-bar"
      data-focus-nonce={String(focusNonce ?? 0)}
      data-active-pane-label={activePaneLabel ?? ""}
    >
      <input
        type="text"
        data-testid="mock-search-input"
        aria-label="Mock search"
      />
      <button
        type="button"
        data-testid="mock-search-hit-btn"
        onClick={() => onJumpToHit(mocks.searchHits[0])}
      >
        Jump Search Hit
      </button>
      <button type="button" onClick={onClose}>
        Close Search
      </button>
    </div>
  ),
}));

vi.mock("@/components/reading/ReaderDocumentViews", () => ({
  PdfDocumentView: (props: {
    paneId?: string;
    zoomScale?: number;
    renderWindowRadius?: number;
    splitPaneCount?: number;
    annotations?: AnnotationItem[];
    jump?: { locator: number; flashColor?: string; pulse?: boolean } | null;
    onPaneActivate?: () => void;
    onVisibleLocatorChange?: (loc: number) => void;
    onInternalLinkJump?: (target: { locator: number; sourceLocator: number }) => void;
  }) => {
    mocks.pdfPaneCalls.push({
      paneId: props.paneId,
      zoomScale: props.zoomScale,
      renderWindowRadius: props.renderWindowRadius,
      splitPaneCount: props.splitPaneCount,
      jumpLocator: props.jump?.locator,
      flashColor: props.jump?.flashColor,
      pulse: props.jump?.pulse,
    });
    return (
      <div
        data-testid={`mock-pdf-view-${props.paneId ?? "primary"}`}
        className="dt-reader-desk"
        data-zoom-scale={String(props.zoomScale ?? 1)}
        data-window-radius={String(props.renderWindowRadius ?? 2)}
        data-split-count={String(props.splitPaneCount ?? 1)}
        data-jump-locator={props.jump ? String(props.jump.locator) : ""}
        data-flash-color={props.jump?.flashColor ?? ""}
        data-flash-pulse={props.jump?.pulse ? "true" : ""}
        data-annotation-count={String(props.annotations?.length ?? 0)}
        onPointerDown={() => props.onPaneActivate?.()}
      >
        <button
          type="button"
          data-testid={`mock-scroll-${props.paneId ?? "primary"}`}
          onClick={() => props.onVisibleLocatorChange?.(props.paneId === "secondary" ? 310 : 245)}
        >
          Scroll
        </button>
        <button
          type="button"
          data-testid={`mock-toc-link-${props.paneId ?? "primary"}`}
          onClick={() =>
            props.onInternalLinkJump?.({
              locator: 245,
              sourceLocator: 1,
            })
          }
        >
          TOC Link
        </button>
      </div>
    );
  },
  EpubDocumentView: () => <div data-testid="mock-epub-view" />,
  TextUnitView: () => <div data-testid="mock-text-view" />,
  AnnotationList: () => null,
  AnnotationActions: () => null,
  AnnotationPopover: () => null,
  FeatureSpotlight: () => null,
  ParseComparePanel: () => null,
  PdfVisionOcrBanner: () => <div data-testid="mock-ocr-banner" />,
  StickyPinTray: () => null,
  OrbitMicroQuizBar: () => null,
}));

vi.mock("@/components/reading/TextbookKcBridgeChip", () => ({
  TextbookKcBridgeChip: () => null,
}));

vi.mock("@/components/reading/ReadingExtensionBar", () => ({
  ReadingExtensionBar: () => null,
}));

import { READER_ASK_EVENT, ReaderPane } from "@/components/reading/ReaderPane";
import { MediaReadingStage } from "@/components/reading/workspace/MediaReadingStage";

function make525PdfMaterial(): MaterialDetail {
  const labels: string[] = [];
  const romans = [
    "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii", "xiii", "xiv",
  ];
  for (let i = 0; i < 14; i += 1) labels.push(romans[i]);
  for (let p = 1; p <= 511; p += 1) labels.push(String(p));
  return {
    material_id: "pdf_525",
    filename: "textbook_525.pdf",
    title: "Linear Algebra & Analysis",
    mime: "application/pdf",
    source_type: "upload",
    render_mode: "pdf",
    has_raw_view: true,
    unit: "page",
    unit_count: 525,
    revision: 1,
    outline: [],
    outline_text: "",
    unit_refs: [],
    byte_size: 1024,
    char_count: 50000,
    created_at: 1,
    annotation_count: 1,
    page_labels: labels,
    needs_vision_ocr_pages: [1],
    scan_empty_pages: [],
    extractor: "pymupdf",
  } as MaterialDetail;
}

describe("v1.3.1 Boost #4 — PDF Split Viewport, Logical Page Labels, Internal Links, Three-Way Color, Video Links", () => {
  beforeEach(() => {
    mocks.material = make525PdfMaterial();
    mocks.annotations = [
      {
        annotation_id: "ann-1",
        locator: 245,
        material_revision: 1,
        kind: "highlight",
        color: "purple",
        quote: "Spectral theorem",
        note: "",
        rects: [[0.1, 0.2, 0.6, 0.24]],
        source_anchor: "",
        selectors: [],
        author: "user",
        created_at: 1,
        updated_at: 1,
      },
    ];
    mocks.error = null;
    mocks.pdfPaneCalls = [];
    mocks.generateSlideCheck.mockReset();
    mocks.commitCheck.mockReset();
    mocks.getConceptMap.mockReset();
    mocks.openVideoStudy.mockClear();
    mocks.sendMessage.mockClear();
    mocks.saveReadingPosition.mockClear();
    mocks.keyframeItems = [];
  });

  afterEach(() => {
    cleanup();
  });

  it("1. pdf-links (#3301) resolves explicit, named string, named action links and ignores external URLs", async () => {
    const fakeRef = { num: 42, gen: 0 };
    const doc = {
      numPages: 525,
      getDestination: vi.fn(async (name: string) =>
        name === "sec:ch5" ? [fakeRef, { name: "XYZ" }, 0, 620, null] : null,
      ),
      getPageIndex: vi.fn(async (ref: unknown) => (ref === fakeRef ? 244 : 10)),
    };
    const viewport = {
      width: 500,
      height: 800,
      convertToViewportRectangle: (r: number[]) => [r[0], 800 - r[3], r[2], 800 - r[1]],
    };
    const page = {
      getAnnotations: vi.fn(async () => [
        { subtype: "Link", rect: [50, 700, 250, 720], dest: "sec:ch5" },
        { subtype: "Link", rect: [50, 650, 250, 670], action: "NextPage" },
        { subtype: "Link", rect: [50, 600, 250, 620], url: "https://example.com" },
      ]),
      getViewport: vi.fn(() => viewport),
    };

    const resolved = await resolvePdfDestinationPage(doc, "sec:ch5", null, 1, 525);
    expect(resolved?.locator).toBe(245);

    const links = await extractPdfPageLinks(
      doc,
      page as unknown as Parameters<typeof extractPdfPageLinks>[1],
      1,
      525,
    );
    expect(links).toHaveLength(2);
    expect(links[0].targetLocator).toBe(245);
    expect(links[0].rect.x0).toBeCloseTo(0.1, 3);
    // XYZ top=620 on 800-pt page -> topFraction = (800 - 620) / 800 = 0.225
    expect(links[0].destTopFraction).toBeCloseTo(0.225, 3);
    expect(links[1].targetLocator).toBe(2);
  });

  it("2. pdf-page-labels formats 'p.231 (245 / 525)' and resolves logical, Roman, and #physical jumps", () => {
    const labels = make525PdfMaterial().page_labels!;
    expect(logicalLabelForPage(245, labels)).toBe("231");
    expect(formatLogicalPageDisplay(245, 525, labels)).toEqual({
      display: "p.231 (245 / 525)",
      logicalLabel: "231",
      physicalPage: 245,
      unitCount: 525,
    });
    expect(resolvePageJumpInput("231", 525, labels)).toBe(245);
    expect(resolvePageJumpInput("p.231", 525, labels)).toBe(245);
    expect(resolvePageJumpInput("xii", 525, labels)).toBe(12);
    expect(resolvePageJumpInput("#245", 525, labels)).toBe(245);
    expect(resolvePageJumpInput("9999", 525, labels)).toBeNull();
    // Labels starting with 'P' (e.g. P-1, P-2, Preface) must match verbatim before stripping `p.`
    expect(resolvePageJumpInput("P-2", 4, ["P-1", "P-2", "1", "2"])).toBe(2);
    expect(resolvePageJumpInput("Preface", 4, ["Preface", "ii", "1", "2"])).toBe(1);
  });

  it("3. ReaderPane converges top bar into Aa popover, supports Left/Right & Top/Bottom split, independent scroll/zoom, lastActivePane routing, logical jump, and <= 1 banner", async () => {
    await act(async () => {
      render(<ReaderPane onClose={vi.fn()} />);
    });

    // Strict <= 1 top banner even when OCR + notice could contend
    const topBanners = document.querySelectorAll('[data-reader-banner="top"]');
    expect(topBanners.length).toBeLessThanOrEqual(1);

    // Compact Aa popover trigger is present; bare zoom buttons are converged inside it
    const aaTrigger = screen.getByTestId("reader-display-popover-trigger");
    expect(aaTrigger.textContent).toMatch(/^reader\.displayTriggerGlyph \d+%$/);
    expect(aaTrigger).toHaveAccessibleName(`${aaTrigger.textContent} · reader.displayPopoverTitle`);
    expect(screen.queryByTestId("pdf-zoom-in")).toBeNull();
    fireEvent.click(aaTrigger);
    expect(screen.getByTestId("reader-display-popover")).toBeTruthy();

    // Switch to Left/Right (vertical) split viewport -> popover auto-closes so Pane B is unobstructed
    fireEvent.click(screen.getByTestId("reader-split-vertical"));
    expect(screen.queryByTestId("reader-display-popover")).toBeNull();
    expect(screen.getByTestId("reader-pdf-viewport").getAttribute("data-split-mode")).toBe("vertical");
    const paneA = screen.getByTestId("mock-pdf-view-primary");
    const paneB = screen.getByTestId("mock-pdf-view-secondary");
    expect(paneA.getAttribute("data-window-radius")).toBe("2");
    expect(paneB.getAttribute("data-window-radius")).toBe("2");
    expect(paneA.getAttribute("data-annotation-count")).toBe("1");
    expect(paneB.getAttribute("data-annotation-count")).toBe("1");

    // Independent scrolling on Pane A vs Pane B
    fireEvent.click(screen.getByTestId("mock-scroll-primary"));
    fireEvent.click(screen.getByTestId("mock-scroll-secondary"));
    expect(screen.getByTestId("split-pane-pill-primary").textContent).toContain("p.231 (245 / 525)");
    expect(screen.getByTestId("split-pane-pill-secondary").textContent).toContain("p.296 (310 / 525)");

    // Activate Pane B and re-open Aa to zoom Pane B independently
    fireEvent.pointerDown(paneB);
    expect(screen.getByTestId("reader-pdf-viewport").getAttribute("data-active-pane")).toBe("secondary");
    fireEvent.click(aaTrigger);
    fireEvent.click(screen.getByTestId("pdf-zoom-in"));
    expect(screen.getByTestId("mock-pdf-view-secondary").getAttribute("data-zoom-scale")).not.toBe(
      screen.getByTestId("mock-pdf-view-primary").getAttribute("data-zoom-scale"),
    );

    // Open search via Ctrl+F in Pane A:
    // - second Ctrl+F on the SAME pane (Pane A) must fall through to browser find
    // - switching to Pane B and pressing Ctrl+F must re-focus search bar (increment focusNonce)
    // - second Ctrl+F on Pane B falls through; switching back to Pane A re-focuses again
    // - closing search and pressing Ctrl+F again re-opens cleanly
    fireEvent.pointerDown(paneA);
    const ctrlFA = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    act(() => {
      paneA.dispatchEvent(ctrlFA);
    });
    expect(ctrlFA.defaultPrevented).toBe(true);
    const searchBarAfterA = await screen.findByTestId("mock-reader-search-bar");
    expect(searchBarAfterA.getAttribute("data-focus-nonce")).toBe("1");

    const ctrlFASecond = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    act(() => {
      paneA.dispatchEvent(ctrlFASecond);
    });
    expect(ctrlFASecond.defaultPrevented).toBe(false);
    expect(screen.getByTestId("mock-reader-search-bar").getAttribute("data-focus-nonce")).toBe("1");

    fireEvent.pointerDown(paneB);
    const ctrlFB = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    act(() => {
      paneB.dispatchEvent(ctrlFB);
    });
    expect(ctrlFB.defaultPrevented).toBe(true);
    expect(screen.getByTestId("mock-reader-search-bar").getAttribute("data-focus-nonce")).toBe("2");

    const ctrlFBSecond = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    act(() => {
      paneB.dispatchEvent(ctrlFBSecond);
    });
    expect(ctrlFBSecond.defaultPrevented).toBe(false);
    expect(screen.getByTestId("mock-reader-search-bar").getAttribute("data-focus-nonce")).toBe("2");

    // Switching back B -> A intercepts and re-focuses search bar
    fireEvent.pointerDown(paneA);
    const ctrlFABack = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    act(() => {
      paneA.dispatchEvent(ctrlFABack);
    });
    expect(ctrlFABack.defaultPrevented).toBe(true);
    expect(screen.getByTestId("mock-reader-search-bar").getAttribute("data-focus-nonce")).toBe("3");

    // Closing search via button, then re-opening via header toggle on Pane A:
    // same-pane Ctrl+F falls through, cross-pane Ctrl+F on Pane B intercepts and focuses
    fireEvent.click(screen.getByText("Close Search"));
    expect(screen.queryByTestId("mock-reader-search-bar")).toBeNull();
    fireEvent.click(screen.getByTestId("reader-search-toggle"));
    expect(await screen.findByTestId("mock-reader-search-bar")).toBeTruthy();

    const ctrlFAAfterToggle = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    act(() => {
      paneA.dispatchEvent(ctrlFAAfterToggle);
    });
    expect(ctrlFAAfterToggle.defaultPrevented).toBe(false);

    fireEvent.pointerDown(paneB);
    const ctrlFBAfterToggle = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    act(() => {
      paneB.dispatchEvent(ctrlFBAfterToggle);
    });
    expect(ctrlFBAfterToggle.defaultPrevented).toBe(true);
    expect(screen.getByTestId("mock-reader-search-bar").getAttribute("data-focus-nonce")).toBe("4");

    // Direct focus into ReaderSearchBar while Pane A is active (without Ctrl+F) updates the
    // tracked search pane, so switching to Pane B and pressing Ctrl+F intercepts cleanly (and vice versa).
    fireEvent.pointerDown(paneA);
    fireEvent.focus(screen.getByTestId("mock-search-input"));
    fireEvent.pointerDown(paneB);
    const ctrlFBAfterDirectFocus = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    act(() => {
      paneB.dispatchEvent(ctrlFBAfterDirectFocus);
    });
    expect(ctrlFBAfterDirectFocus.defaultPrevented).toBe(true);
    expect(screen.getByTestId("mock-reader-search-bar").getAttribute("data-focus-nonce")).toBe("5");

    // Exiting split mode while search is open resets tracking to Pane A:
    // single-pane Ctrl+F falls through; re-entering split keeps Pane A passthrough & Pane B re-focus.
    fireEvent.click(screen.getByTestId("reader-split-close"));
    expect(screen.getByTestId("reader-pdf-viewport").getAttribute("data-split-mode")).toBe("single");
    const ctrlFSingleWhileOpen = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    act(() => {
      paneA.dispatchEvent(ctrlFSingleWhileOpen);
    });
    expect(ctrlFSingleWhileOpen.defaultPrevented).toBe(false);

    fireEvent.click(aaTrigger);
    fireEvent.click(screen.getByTestId("reader-split-vertical"));
    const paneBReopened = screen.getByTestId("mock-pdf-view-secondary");
    const ctrlFAReopened = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    act(() => {
      paneA.dispatchEvent(ctrlFAReopened);
    });
    expect(ctrlFAReopened.defaultPrevented).toBe(false);
    fireEvent.pointerDown(paneBReopened);
    const ctrlFBReopened = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    act(() => {
      paneBReopened.dispatchEvent(ctrlFBReopened);
    });
    expect(ctrlFBReopened.defaultPrevented).toBe(true);
    expect(screen.getByTestId("mock-reader-search-bar").getAttribute("data-focus-nonce")).toBe("6");

    // Search hit routes to Pane B (lastActivePane)
    expect(document.querySelectorAll('[data-reader-banner="top"]').length).toBeLessThanOrEqual(1);
    fireEvent.click(screen.getByTestId("mock-search-hit-btn"));
    expect(screen.getByTestId("mock-pdf-view-secondary").getAttribute("data-jump-locator")).toBe("120");
    expect(screen.getByTestId("mock-pdf-view-primary").getAttribute("data-jump-locator")).toBe("");

    // Logical page jump box jumps active pane (Pane B) by book label "231" -> physical 245
    fireEvent.click(screen.getByTestId("reader-page-indicator"));
    const jumpInput = screen.getByTestId("reader-page-jump-input");
    fireEvent.change(jumpInput, { target: { value: "231" } });
    fireEvent.submit(jumpInput.closest("form")!);
    expect(screen.getByTestId("mock-pdf-view-secondary").getAttribute("data-jump-locator")).toBe("245");

    // Top/Bottom (horizontal) split mode via Aa popover
    if (!screen.queryByTestId("reader-split-horizontal")) {
      fireEvent.click(aaTrigger);
    }
    fireEvent.click(screen.getByTestId("reader-split-horizontal"));
    expect(screen.getByTestId("reader-pdf-viewport").getAttribute("data-split-mode")).toBe("horizontal");

    // Internal PDF TOC hyperlink in Pane A jumps Pane A and opens return bar
    fireEvent.click(screen.getByTestId("mock-toc-link-primary"));
    expect(screen.getByTestId("mock-pdf-view-primary").getAttribute("data-jump-locator")).toBe("245");
  });

  it("4. Three-way semantic color syncs ReadingConceptMapModal, SourceAnchorChips, and PDF AnnotationLayer pulse", async () => {
    expect(dominantAnnotationColorForPage(mocks.annotations, 245)).toBe("purple");
    expect(
      resolveNodeSemanticColor({
        heatTier: "unreviewed",
        dominantAnnotationColor: "purple",
      }),
    ).toBe("purple");
    expect(resolveNodeSemanticColor({ heatTier: "critical" })).toBe("pink");

    mocks.getConceptMap.mockResolvedValue({
      mode: "outline",
      nodes: [
        {
          id: "n_spec",
          parent_id: "root",
          label: "Spectral Theorem",
          locator: 245,
          summary: "Symmetric matrices are orthogonally diagonalizable",
          heat_tier: "unreviewed",
          annotation_count: 1,
          mistake_count: 0,
          kc_tags: [],
        },
      ],
      edges: [],
    });

    const semanticEvents: Array<{ locator: number; color: string }> = [];
    const onSemantic = (ev: Event) => {
      const detail = (ev as CustomEvent<{ locator: number; color: string }>).detail;
      semanticEvents.push(detail);
    };
    window.addEventListener(READING_SEMANTIC_JUMP_EVENT, onSemantic);

    const onJump = vi.fn();
    render(
      <ReadingConceptMapModal
        open
        materialId="pdf_525"
        materialTitle="Linear Algebra"
        currentLocator={1}
        annotations={mocks.annotations}
        onJumpToLocator={onJump}
        onClose={vi.fn()}
      />,
    );

    const nodeCard = await screen.findByTestId("concept-node-n_spec");
    expect(nodeCard.getAttribute("data-semantic-color")).toBe("purple");
    fireEvent.click(screen.getByTestId("concept-node-jump-n_spec"));
    expect(onJump).toHaveBeenCalledWith(245);
    expect(semanticEvents).toContainEqual(
      expect.objectContaining({ locator: 245, color: "purple" }),
    );
    window.removeEventListener(READING_SEMANTIC_JUMP_EVENT, onSemantic);

    // SourceAnchorChips & AnnotationLayer same-color pulse
    const { container } = render(
      <>
        <SourceAnchorChips
          semanticColor="purple"
          anchors={[
            {
              materialId: "pdf_525",
              locator: 245,
              groundingType: "verbatim_source",
              matchScore: 0.95,
            },
          ]}
          onJumpToLocator={vi.fn()}
        />
        <AnnotationLayer
          annotations={mocks.annotations}
          flashRects={[[0.1, 0.2, 0.6, 0.24]]}
          flashColor="purple"
          flashPulse
        />
      </>,
    );
    const chip = container.querySelector('button[data-jump-page="245"]');
    expect(chip?.getAttribute("data-semantic-color")).toBe("purple");
    const flashMark = container.querySelector('[data-dt-flash-mode]');
    expect(flashMark?.getAttribute("data-semantic-color")).toBe("purple");
    expect(flashMark?.getAttribute("data-semantic-pulse")).toBe("true");
  });

  it("5. ReviewFeedback parses section_id='ts:125' instead of swallowing it and renders clickable 02:05 jump link", () => {
    expect(parseVideoTimestampSectionId("ts:125")).toBe(125);
    expect(formatVideoClock(125)).toBe("02:05");
    expect(
      buildVideoTimestampJumpHref(
        "/learning/reading/ws-1?material=vid-1&unit=1",
        "vid-1",
        125,
      ),
    ).toContain("at=125&videoStart=125");

    render(
      <ReviewFeedback
        activeRemediation="none"
        answer="A"
        answerInputRef={{ current: null }}
        appealBusy={false}
        appealNote=""
        appealOpen={false}
        appealReason="other"
        appealSaved={null}
        assessmentModality="stem_symbolic"
        busy={false}
        checkMisconception={null}
        checkModality="stem_symbolic"
        checkPrereqRootCause={null}
        confidence="certain"
        correct={false}
        entry={
          {
            id: 99,
            question_id: "q_vid_99",
            question: "解释特征值的几何意义",
            material_id: "vid_125",
            section_id: "ts:125",
            section_title: "02:05 · 特征值推导",
            subject_id: "u_linalg",
            knowledge_point_id: "u_linalg.eigen",
          } as React.ComponentProps<typeof ReviewFeedback>["entry"]
        }
        error=""
        handleSuspendLeech={vi.fn()}
        i18n={{ language: "zh" } as React.ComponentProps<typeof ReviewFeedback>["i18n"]}
        id={99}
        ladderCleared={false}
        language="zh"
        leechSuspending={false}
        multi={false}
        pyodideSandboxReport={null}
        question={null}
        reference={null}
        setActiveRemediation={vi.fn()}
        setAppealNote={vi.fn()}
        setAppealOpen={vi.fn()}
        setAppealReason={vi.fn()}
        setCorrect={vi.fn()}
        setLadderCleared={vi.fn()}
        setRevealed={vi.fn()}
        setTransferVerdict={vi.fn()}
        sourceMaterialHref="/learning/reading/ws_test?material=vid_125&at=125&videoStart=125"
        submitAppeal={vi.fn()}
        t={((k: string) => k) as React.ComponentProps<typeof ReviewFeedback>["t"]}
        workspaceId="ws_test"
      />,
    );

    const jumpLink = screen.getByTestId("review-video-timestamp-jump");
    expect(jumpLink.getAttribute("data-timestamp-seconds")).toBe("125");
    expect(jumpLink.textContent).toContain("02:05");
    expect(jumpLink.getAttribute("href")).toContain("at=125");
    expect(jumpLink.getAttribute("href")).toContain("videoStart=125");
  });

  it("6. VideoSlideFilmstrip renders post-answer clickable mm:ss capsules, embeds local keyframe in Q&A, syncs slide <-> note highlights, and suppresses STT gibberish", async () => {
    mocks.generateSlideCheck.mockResolvedValue({
      check_id: "chk-1",
      keyframe_id: "kf-2",
      timestamp: 125,
      time_label: "02:05",
      question: "为什么矩阵可对角化？",
      options: { A: "存在线性无关特征向量", B: "行列式为零" },
      question_mode: "mcq",
    });
    mocks.commitCheck.mockResolvedValue({
      is_correct: true,
      correct_answer: "A",
      explanation: "回顾 01:00 的基变换，再结合 02:05 的特征分解即可证明。",
    });

    const onSeek = vi.fn();
    render(
      <VideoSlideFilmstrip
        materialId="vid-local"
        canExtractLocalVideo
        activeTime={60}
        canCaptureLive={false}
        items={[
          {
            id: "kf-1",
            timestamp: 60,
            time_label: "01:00",
            locator: 1,
            caption: "请不吝点赞 订阅 转发",
            image_url: "data:image/jpeg;base64,AAAA",
            sharpness: 120,
            kind: "slide",
          },
          {
            id: "kf-2",
            timestamp: 125,
            time_label: "02:05",
            locator: 2,
            caption: "特征分解定理核心推导",
            image_url: "data:image/jpeg;base64,BBBB",
            sharpness: 140,
            kind: "slide",
          },
        ]}
        notes={[
          {
            annotation_id: "note-2",
            locator: 2,
            material_revision: 1,
            kind: "note",
            color: "yellow",
            quote: "特征分解",
            note: "这里特征向量必须满秩",
            rects: [],
            source_anchor: "#t=128",
            selectors: [],
            author: "user",
            created_at: 1,
            updated_at: 1,
          },
        ]}
        onItemsUpdated={vi.fn()}
        onSeek={onSeek}
        onCaptureCurrent={vi.fn().mockResolvedValue(undefined)}
        onAskSlide={vi.fn()}
      />,
    );

    // STT gibberish suppressed on kf-1 card
    expect(screen.queryByText(/请不吝点赞/)).toBeNull();

    // Open micro-check on kf-2 -> local keyframe image embedded in Q&A panel
    fireEvent.click(screen.getByTestId("slide-micro-check-btn-kf-2"));
    expect(await screen.findByTestId("slide-check-citation-frame")).toBeTruthy();

    // Answer question -> verdict renders clickable mm:ss capsule + explanation inline 01:00 capsule
    fireEvent.click(screen.getByTestId("slide-check-option-A"));
    const primaryCapsule = await screen.findByTestId("slide-check-verdict-time-capsule");
    expect(primaryCapsule.textContent).toContain("02:05");
    const extraCapsules = screen.getAllByTestId("slide-check-explanation-time-capsule");
    expect(extraCapsules.some((el) => el.textContent?.includes("01:00"))).toBe(true);

    // Clicking explanation 01:00 capsule seeks to 60s and highlights kf-1 bidirectionally!
    fireEvent.click(extraCapsules[0]);
    expect(onSeek).toHaveBeenCalledWith(60, 1);
    expect(
      document.querySelector('[data-slide-card="kf-1"]')?.getAttribute("data-linked-highlight"),
    ).toBe("true");

    // Clicking note linked to kf-2 highlights kf-2 & seeks to 128s
    fireEvent.click(screen.getByTestId("slide-note-link-note-2"));
    expect(onSeek).toHaveBeenCalledWith(128, 2);
    expect(
      document.querySelector('[data-slide-card="kf-2"]')?.getAttribute("data-linked-highlight"),
    ).toBe("true");
  });

  it("7. Bilibili ?p=1/2/3 multi-P detection, top episode switcher, and non-interruptive high-density hints with zero STT gibberish leak", async () => {
    expect(
      bilibiliVideoIdAndPart("https://www.bilibili.com/video/BV1xx411c7mD?p=2"),
    ).toEqual({
      bvid: "BV1xx411c7mD",
      part: 2,
      episodeId: "BV1xx411c7mD?p=2",
    });
    expect(bilibiliEpisodeUrl("BV1xx411c7mD", 3)).toBe(
      "https://www.bilibili.com/video/BV1xx411c7mD/?p=3",
    );
    expect(isSttGibberish("请不吝点赞 订阅 转发")).toBe(true);
    expect(sanitizeSttText("乱码\ufffd字符")).toBe("");
    expect(extractClockMentions("先看 01:05 再看 02:05")).toEqual([
      { label: "01:05", seconds: 65 },
      { label: "02:05", seconds: 125 },
    ]);

    const transcript = [
      { locator: 1, title: "00:05", text: "请不吝点赞 订阅 转发", sourceHref: "#t=5" },
      { locator: 2, title: "00:45", text: "定理：若 f(x) 在闭区间连续，则存在最大最小值，注意边界条件。", sourceHref: "#t=45" },
      { locator: 3, title: "02:05", text: "公式推导：∑ a_n = 1/(1-q) 且 |q| < 1 时级数收敛。", sourceHref: "#t=125" },
    ];
    const hints = detectVideoHighDensityHints(transcript);
    expect(hints.length).toBeGreaterThanOrEqual(2);
    expect(hints.every((h) => !h.label.includes("点赞"))).toBe(true);

    const navigated: string[] = [];
    render(
      <MediaReadingStage
        material={{
          material_id: "bili_p1",
          content_id: "c_bili",
          filename: "bili_p1.mp4",
          title: "高等数学 P1",
          source_kind: "bilibili",
          source_url: "https://www.bilibili.com/video/BV1xx411c7mD?p=1",
          mime: "video/mp4",
          render_mode: "video",
          cover_url: "",
          duration_seconds: 600,
          status: "ready",
          progress: 1,
          error_code: "",
          error_detail: "",
          created_at: 1,
          updated_at: 1,
          last_opened_at: 1,
          unit_count: 3,
        }}
        title="高等数学 P1"
        refs={[
          { locator: 1, source_href: "#t=5", title: "00:05" },
          { locator: 2, source_href: "#t=45", title: "00:45" },
          { locator: 3, source_href: "#t=125", title: "02:05" },
        ]}
        transcript={transcript}
        transcriptUnavailable={false}
        chaptersOnly={false}
        activeLocator={1}
        onLocatorChange={vi.fn()}
        revision={1}
        onRefresh={vi.fn().mockResolvedValue(undefined)}
        onNavigateEpisode={(href) => navigated.push(href)}
      />,
    );

    // Top multi-P episode switcher appears for Bilibili ?p=1/2/3
    const switcher = await screen.findByTestId("video-series-top-switcher");
    expect(switcher.textContent).toContain("P1");
    expect(switcher.textContent).toContain("P2");
    expect(switcher.textContent).toContain("P3");
    expect(screen.getByTestId("video-series-ep-1").getAttribute("aria-current")).toBe("true");

    // Non-interruptive high-density hints render with zero STT gibberish
    const hintBtns = screen.getAllByTestId("video-high-density-hint");
    expect(hintBtns.length).toBeGreaterThanOrEqual(2);
    expect(hintBtns.every((b) => !b.textContent?.includes("点赞"))).toBe(true);

    // Clicking P2 switches episode smoothly
    await act(async () => {
      fireEvent.click(screen.getByTestId("video-series-ep-2"));
    });
    await waitFor(() => {
      expect(mocks.openVideoStudy).toHaveBeenCalledWith(
        "https://www.bilibili.com/video/BV1xx411c7mD/?p=2",
        "P2 洛必达法则",
      );
      expect(navigated.length).toBe(1);
    });
  });

  it("8. PdfWorkerPages allows single-pane error recovery release() while protecting dual-pane shared pins", async () => {
    const cleanupA = vi.fn();
    const cleanupB = vi.fn();
    let calls = 0;
    const fakeDoc = {
      numPages: 10,
      getPage: vi.fn(async () => {
        calls += 1;
        return {
          cleanup: calls === 1 ? cleanupA : cleanupB,
          getViewport: () => ({ width: 500, height: 700 }),
        };
      }),
    };
    const cache = new PdfWorkerPages(fakeDoc as unknown as ConstructorParameters<typeof PdfWorkerPages>[0]);
    await cache.get(5);
    cache.pin(5);
    cache.pin(5);
    // Two panes pin page 5 -> release() must NOT destroy the shared proxy!
    cache.release(5);
    await Promise.resolve();
    expect(cleanupA).not.toHaveBeenCalled();

    // Unpin one pane -> still pinned by 1 pane -> evict() does NOT clean up,
    // but explicit error-recovery release() DOES clean up and drop the entry!
    cache.unpin(5);
    await Promise.resolve();
    expect(cleanupA).not.toHaveBeenCalled();
    cache.release(5);
    await Promise.resolve();
    expect(cleanupA).toHaveBeenCalledTimes(1);

    // Next get(5) fetches a fresh proxy
    await cache.get(5);
    expect(calls).toBe(2);
    cache.unpin(5);
    await Promise.resolve();
    expect(cleanupB).toHaveBeenCalledTimes(1);
  });

  it("9. MediaReadingStage handleAskSlideWithKeyframe dispatches VideoFreezeFrameAttachment to VideoStudyComposer with clean quote and valid thumbnail/filename", async () => {
    const inlineDataUrl = "data:image/jpeg;base64,ZmFrZS1pbmxpbmUta2V5ZnJhbWU=";
    const remotePath = "/api/reading/materials/vid_kf/keyframes/kf-remote.png";
    mocks.keyframeItems = [
      {
        id: "kf-data",
        timestamp: 125,
        time_label: "02:05",
        locator: 2,
        caption: "特征分解定理核心推导",
        kind: "slide",
        sharpness: 145,
        image_url: inlineDataUrl,
      },
      {
        id: "kf-remote",
        timestamp: 260,
        time_label: "04:20",
        locator: 3,
        caption: "请不吝点赞 订阅 转发",
        kind: "slide",
        sharpness: 132,
        image_url: remotePath,
      },
    ];

    // Verify buildIllustratedArticlePrompt sanitizes STT gibberish captions
    const illustratedPrompt = buildIllustratedArticlePrompt("整理讲义", mocks.keyframeItems, true);
    expect(illustratedPrompt).toContain("特征分解定理核心推导");
    expect(illustratedPrompt).not.toContain("请不吝点赞");

    // Verify rapid buildKeyframeFreezeFrameFromDataUrl produces strictly monotonic unique IDs
    const rapidA = buildKeyframeFreezeFrameFromDataUrl(inlineDataUrl, 10, "00:10");
    const rapidB = buildKeyframeFreezeFrameFromDataUrl(inlineDataUrl, 11, "00:11");
    expect(rapidA && rapidB && rapidB.id > rapidA.id).toBe(true);

    // Verify fetchKeyframeImageDataUrl sniffs PNG magic bytes when Content-Type is octet-stream
    // and rejects HTML error payloads cleanly.
    const pngBytes = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]);
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    fetchSpy.mockResolvedValueOnce({
      ok: true,
      status: 200,
      headers: new Headers({ "Content-Type": "application/octet-stream" }),
      blob: async () => new Blob([pngBytes], { type: "application/octet-stream" }),
    } as unknown as Response);
    const sniffed = await fetchKeyframeImageDataUrl("/api/reading/materials/vid_kf/keyframes/octet.png");
    expect(sniffed?.startsWith("data:image/png;base64,")).toBe(true);

    fetchSpy.mockResolvedValueOnce({
      ok: true,
      status: 200,
      headers: new Headers({ "Content-Type": "text/html" }),
      blob: async () => new Blob(["<html>error</html>"], { type: "text/html" }),
    } as unknown as Response);
    expect(await fetchKeyframeImageDataUrl("/api/reading/materials/vid_kf/keyframes/bad.html")).toBeNull();

    // Mock fetch for remote keyframe image -> Blob -> FileReader -> data:image/png URL
    fetchSpy.mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ "Content-Type": "image/png" }),
      blob: async () => new Blob([pngBytes], { type: "image/png" }),
    } as unknown as Response);

    const capturedFrames: VideoFreezeFrameAttachment[] = [];
    const capturedAskQuotes: string[] = [];
    const capturedPrefillFlags: boolean[] = [];
    const onFrame = (ev: Event) => {
      capturedFrames.push((ev as CustomEvent<VideoFreezeFrameAttachment>).detail);
    };
    const onAskCapture = (ev: Event) => {
      const detail = (ev as CustomEvent<{ quote?: string; prefillOnly?: boolean }>).detail;
      if (detail?.quote) {
        capturedAskQuotes.push(detail.quote);
        capturedPrefillFlags.push(Boolean(detail.prefillOnly));
      }
    };
    window.addEventListener(VIDEO_FREEZE_FRAME_EVENT, onFrame);
    window.addEventListener(READER_ASK_EVENT, onAskCapture);

    function VideoKeyframeAskHarness() {
      const [selection, setSelection] = React.useState<{ quote: string; locator: number } | null>(null);
      React.useEffect(() => {
        const onAsk = (ev: Event) => {
          const detail = (ev as CustomEvent<{ quote?: string; locator?: number }>).detail;
          if (detail?.quote) {
            setSelection({ quote: detail.quote, locator: detail.locator ?? 1 });
          }
        };
        window.addEventListener(READER_ASK_EVENT, onAsk);
        return () => window.removeEventListener(READER_ASK_EVENT, onAsk);
      }, []);

      return (
        <div>
          <MediaReadingStage
            material={{
              material_id: "vid_kf",
              content_id: "c_kf",
              filename: "lecture.mp4",
              title: "Linear Algebra Lecture",
              source_kind: "video",
              source_url: "",
              mime: "video/mp4",
              render_mode: "video",
              cover_url: "",
              duration_seconds: 600,
              status: "ready",
              progress: 1,
              error_code: "",
              error_detail: "",
              created_at: 1,
              updated_at: 1,
              last_opened_at: 1,
              unit_count: 3,
            }}
            title="Linear Algebra Lecture"
            refs={[
              { locator: 1, source_href: "#t=5", title: "00:05" },
              { locator: 2, source_href: "#t=125", title: "02:05" },
              { locator: 3, source_href: "#t=260", title: "04:20" },
            ]}
            transcript={[
              { locator: 1, title: "00:05", text: "开场回顾", sourceHref: "#t=5" },
              { locator: 2, title: "02:05", text: "特征分解定理核心推导", sourceHref: "#t=125" },
              { locator: 3, title: "04:20", text: "请不吝点赞 订阅 转发", sourceHref: "#t=260" },
            ]}
            transcriptUnavailable={false}
            chaptersOnly={false}
            activeLocator={1}
            onLocatorChange={vi.fn()}
            revision={1}
            onRefresh={vi.fn().mockResolvedValue(undefined)}
          />
          <VideoStudyComposer
            linked={["sess-kf"]}
            clear={() => setSelection(null)}
            selection={selection}
            onRemoveSelection={() => setSelection(null)}
          />
        </div>
      );
    }

    try {
      render(<VideoKeyframeAskHarness />);

      // Open Slides tab and wait for keyframe filmstrip
      const slidesTab = await screen.findByTestId("media-workbench-tab-slides");
      fireEvent.click(slidesTab);
      const askDataBtn = await screen.findByTestId("slide-ask-btn-kf-data");

      // 1) Inline data:image/jpeg keyframe -> VideoStudyComposer gets full VideoFreezeFrameAttachment & clean quote
      fireEvent.click(askDataBtn);

      const chip = await screen.findByTestId("video-freeze-frame-chip");
      const thumbImg = chip.querySelector("img");
      expect(thumbImg).toBeTruthy();
      expect(thumbImg?.getAttribute("src")).toBe(inlineDataUrl);

      const quotedBox = screen.getByTestId("video-quoted-segment");
      expect(quotedBox.textContent).toContain("[02:05] 特征分解定理核心推导");
      expect(quotedBox.textContent).not.toContain("![");
      expect(quotedBox.textContent).not.toContain("data:image/");

      expect(capturedFrames).toHaveLength(1);
      expect(typeof capturedFrames[0].id).toBe("number");
      expect(capturedFrames[0].filename).toBe("video-keyframe-125s.jpg");
      expect(capturedFrames[0].previewUrl).toBe(inlineDataUrl);
      expect(capturedFrames[0].base64).toBe("ZmFrZS1pbmxpbmUta2V5ZnJhbWU=");
      expect(capturedFrames[0].mimeType).toBe("image/jpeg");
      expect(capturedFrames[0].timeLabel).toBe("02:05");

      // Submit from VideoStudyComposer -> attachments[0] includes valid filename, base64, mime_type
      fireEvent.submit(document.querySelector("form[data-video-composer]")!);
      expect(mocks.sendMessage).toHaveBeenCalledWith(
        expect.any(String),
        [
          {
            type: "image",
            filename: "video-keyframe-125s.jpg",
            base64: "ZmFrZS1pbmxpbmUta2V5ZnJhbWU=",
            mime_type: "image/jpeg",
          },
        ],
        undefined,
        undefined,
        ["sess-kf"],
      );

      // 2) Remote /api/... keyframe with STT gibberish caption -> fetched via video-keyframes-api, clean "[04:20]" quote
      const askRemoteBtn = screen.getByTestId("slide-ask-btn-kf-remote");
      fireEvent.click(askRemoteBtn);

      await waitFor(() => {
        expect(capturedFrames).toHaveLength(2);
      });
      expect(capturedFrames[1].filename).toBe("video-keyframe-260s.png");
      expect(capturedFrames[1].mimeType).toBe("image/png");
      expect(capturedFrames[1].previewUrl.startsWith("data:image/png;base64,")).toBe(true);
      expect(capturedFrames[1].timeLabel).toBe("04:20");
      expect(capturedAskQuotes[1]).toBe("[04:20]");
      expect(capturedPrefillFlags).toEqual([true, true]);
      expect(screen.getByTestId("video-quoted-segment").textContent).not.toContain("![");
      expect(screen.getByTestId("video-quoted-segment").textContent).not.toContain("点赞");
      expect(
        screen.getByTestId("video-freeze-frame-chip").querySelector("img")?.getAttribute("src"),
      ).toBe(capturedFrames[1].previewUrl);
    } finally {
      window.removeEventListener(VIDEO_FREEZE_FRAME_EVENT, onFrame);
      window.removeEventListener(READER_ASK_EVENT, onAskCapture);
      fetchSpy.mockRestore();
    }
  });

  it("10. KnowledgeSheetPageRenderer propagates data-semantic-color on nodes & anchors and routes clicks via READING_SEMANTIC_JUMP_EVENT into ReaderPane's active split viewport", async () => {
    const page: KnowledgeSheetPage = {
      pageId: "ks-page-1",
      title: "Linear Algebra Overview",
      primaryArchetype: "brace_taxonomy",
      aspectTarget: "a4_landscape",
      pageSpan: [240, 320],
      nodes: [
        {
          id: "ks_root",
          tier: "root",
          zoomLevel: "L1",
          title: "Eigenvalues & Inner Products",
          orderIndex: 0,
        },
        {
          id: "ks_pillar",
          parentId: "ks_root",
          tier: "pillar",
          zoomLevel: "L1",
          title: "Symmetric Matrices",
          orderIndex: 0,
        },
        {
          id: "ks_spec",
          parentId: "ks_pillar",
          tier: "concept",
          zoomLevel: "L2",
          title: "Spectral Theorem",
          orderIndex: 0,
          fsrsMetrics: { heatTier: "unreviewed", mistakeCount: 0 },
          sourceAnchors: [
            {
              materialId: "pdf_525",
              locator: 245,
              quote: "Spectral theorem",
              groundingType: "verbatim_source",
              matchScore: 0.96,
            },
          ],
        },
        {
          id: "ks_crit",
          parentId: "ks_pillar",
          tier: "concept",
          zoomLevel: "L2",
          title: "Cauchy-Schwarz Boundary",
          orderIndex: 1,
          fsrsMetrics: { heatTier: "critical", mistakeCount: 2 },
          sourceAnchors: [
            {
              materialId: "pdf_525",
              locator: 310,
              quote: "Cauchy-Schwarz inequality",
              groundingType: "verbatim_source",
              matchScore: 0.93,
            },
          ],
        },
        {
          id: "ks_same_page_crit",
          parentId: "ks_pillar",
          tier: "concept",
          zoomLevel: "L2",
          title: "Spectral Pitfall on Same Page 245",
          orderIndex: 2,
          fsrsMetrics: { heatTier: "critical", mistakeCount: 1 },
          sourceAnchors: [
            {
              materialId: "pdf_525",
              locator: 245,
              quote: "Non-symmetric matrix warning",
              groundingType: "verbatim_source",
              matchScore: 0.91,
            },
          ],
        },
      ],
      edges: [
        { id: "e1", source: "ks_root", target: "ks_pillar", kind: "brace_child" },
        { id: "e2", source: "ks_pillar", target: "ks_spec", kind: "brace_child" },
        { id: "e3", source: "ks_pillar", target: "ks_crit", kind: "brace_child" },
        { id: "e4", source: "ks_pillar", target: "ks_same_page_crit", kind: "brace_child" },
      ],
    };

    const deck: KnowledgeSheetDeck = {
      schemaVersion: "1.0.0",
      deckId: "deck-linalg",
      title: "Linear Algebra Overview",
      subjectId: "u_linalg",
      language: "zh",
      sources: [{ materialId: "pdf_525", title: "Linear Algebra & Analysis", role: "textbook" }],
      pages: [page],
      userOverrides: { version: 1, nodes: {} },
    };

    const emittedEvents: Array<{ locator: number; color: string; materialId?: string }> = [];
    const onSemantic = (ev: Event) => {
      emittedEvents.push(
        (ev as CustomEvent<{ locator: number; color: string; materialId?: string }>).detail,
      );
    };
    window.addEventListener(READING_SEMANTIC_JUMP_EVENT, onSemantic);

    function SheetAndSplitReaderHarness() {
      const [jump, setJump] = React.useState<{ locator: number; nonce: number } | null>(null);
      const nonceRef = React.useRef(0);
      return (
        <div>
          <ReaderPane externalJump={jump} onClose={vi.fn()} />
          <KnowledgeSheetPageRenderer
            deck={deck}
            page={page}
            pageIndex={0}
            totalPages={1}
            zoomLevel="L2"
            clozeMode="none"
            revealedClozeIds={new Set()}
            onToggleCloze={vi.fn()}
            materialId="pdf_525"
            annotations={mocks.annotations}
            onJumpToLocator={(locator) => {
              nonceRef.current += 1;
              setJump({ locator, nonce: nonceRef.current });
            }}
          />
        </div>
      );
    }

    try {
      const { container } = render(<SheetAndSplitReaderHarness />);

      // Verify KnowledgeSheetPageRenderer sets data-semantic-color on rendered [data-node-id] nodes
      const specNode = container.querySelector('[data-node-id="ks_spec"]');
      const critNode = container.querySelector('[data-node-id="ks_crit"]');
      expect(specNode?.getAttribute("data-semantic-color")).toBe("purple");
      expect(critNode?.getAttribute("data-semantic-color")).toBe("pink");

      // Verify rendered anchor chips carry each owning node's own data-semantic-color
      // even when two different nodes cite the EXACT SAME PDF page (p.245)!
      const chip245 = specNode?.querySelector('button[data-jump-page="245"]') as HTMLButtonElement | null;
      const samePageCritNode = container.querySelector('[data-node-id="ks_same_page_crit"]');
      const samePageCritChip245 = samePageCritNode?.querySelector('button[data-jump-page="245"]') as HTMLButtonElement | null;
      const chip310 = critNode?.querySelector('button[data-jump-page="310"]') as HTMLButtonElement | null;
      expect(chip245?.getAttribute("data-semantic-color")).toBe("purple");
      expect(samePageCritNode?.getAttribute("data-semantic-color")).toBe("pink");
      expect(samePageCritChip245?.getAttribute("data-semantic-color")).toBe("pink");
      expect(chip310?.getAttribute("data-semantic-color")).toBe("pink");

      // Enable Left/Right split view in ReaderPane and activate Pane B (secondary)
      fireEvent.click(screen.getByTestId("reader-display-popover-trigger"));
      fireEvent.click(screen.getByTestId("reader-split-vertical"));
      const paneA = screen.getByTestId("mock-pdf-view-primary");
      const paneB = screen.getByTestId("mock-pdf-view-secondary");
      fireEvent.pointerDown(paneB);
      expect(screen.getByTestId("reader-pdf-viewport").getAttribute("data-active-pane")).toBe("secondary");

      // Click p.245 purple node anchor -> emits READING_SEMANTIC_JUMP_EVENT & jumps Pane B with purple pulse
      fireEvent.click(chip245!);
      expect(emittedEvents).toContainEqual(
        expect.objectContaining({
          materialId: "pdf_525",
          locator: 245,
          color: "purple",
        }),
      );
      expect(paneB.getAttribute("data-jump-locator")).toBe("245");
      expect(paneB.getAttribute("data-flash-color")).toBe("purple");
      expect(paneB.getAttribute("data-flash-pulse")).toBe("true");
      expect(paneA.getAttribute("data-jump-locator")).toBe("");

      // Switch active pane to Pane A (primary) and click p.310 pink critical node anchor
      fireEvent.pointerDown(paneA);
      expect(screen.getByTestId("reader-pdf-viewport").getAttribute("data-active-pane")).toBe("primary");
      fireEvent.click(chip310!);
      expect(emittedEvents).toContainEqual(
        expect.objectContaining({
          materialId: "pdf_525",
          locator: 310,
          color: "pink",
        }),
      );
      expect(paneA.getAttribute("data-jump-locator")).toBe("310");
      expect(paneA.getAttribute("data-flash-color")).toBe("pink");
      expect(paneA.getAttribute("data-flash-pulse")).toBe("true");
      // Clicking the pink critical node that ALSO cites p.245 must emit "pink" (not "purple")
      fireEvent.click(samePageCritChip245!);
      expect(emittedEvents[emittedEvents.length - 1]).toEqual(
        expect.objectContaining({
          materialId: "pdf_525",
          locator: 245,
          color: "pink",
        }),
      );
      expect(paneA.getAttribute("data-jump-locator")).toBe("245");
      expect(paneA.getAttribute("data-flash-color")).toBe("pink");
    } finally {
      window.removeEventListener(READING_SEMANTIC_JUMP_EVENT, onSemantic);
    }
  });
});
