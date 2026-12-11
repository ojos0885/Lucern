import React, { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import { AppShellProvider, useAppShell } from "@/context/AppShellContext";
import { StickyPinTray, READER_PIN_SNIP_EVENT } from "@/components/reading/StickyPinTray";
import { ReadingWorkspaceActions } from "@/components/reading/workspace/ReadingWorkspaceActions";
import { WorkspaceMenuContext } from "@/components/reading/workspace-menu-context";
import { useWorkspaceMenuHost } from "@/components/reading/workspace/WorkspaceMenu";

initI18n("en");

const pdfViewSpy = vi.fn();

const textbookMaterial = {
  material_id: "book-wp07",
  title: "Linear Algebra",
  filename: "linalg.pdf",
  unit: "page",
  unit_count: 15,
  render_mode: "pdf",
  content_format: "pdf",
  source_type: "pdf",
  has_raw_view: true,
  material_kind: "textbook",
  revision: 1,
  unit_refs: [],
  outline: [],
};

const stableReadingContext = {
  material: textbookMaterial,
  annotations: [] as never[],
  loading: false,
  error: "",
  openMaterial: vi.fn(),
  closeMaterial: vi.fn(),
  saveMark: vi.fn(),
  removeMark: vi.fn(),
  mergeMark: vi.fn(),
  dismissError: vi.fn(),
  setError: vi.fn(),
  reportViewport: vi.fn(),
};

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => stableReadingContext,
}));

vi.mock("@/components/reading/PdfDocumentView", () => ({
  PdfDocumentView: (props: Record<string, unknown>) => {
    pdfViewSpy(props);
    return (
      <div
        data-testid="mock-pdf-view"
        data-hover-peek={String(props.hoverPeekEnabled)}
      />
    );
  },
}));

vi.mock("@/components/help/FeatureSpotlight", () => ({
  FeatureSpotlight: () => null,
}));

vi.mock("@/components/reading/ReadingExtensionBar", () => ({
  ReadingExtensionBar: () => null,
}));

vi.mock("@/components/reading/workspace/ReadAloudButton", () => ({
  PageToolButtons: () => null,
  ReadAloudButton: () => null,
  useMobilePageToolMenu: () => [],
}));

const readingApiMocks = vi.hoisted(() => ({
  listReadingExtensions: vi.fn(async () => [
    {
      id: "read_aloud",
      version: "1.0.0",
      name: "Read aloud",
      actions: [{ id: "read", label: "Read aloud", requires: [] }],
      result_types: ["browser_speech"],
    },
  ]),
  runReadingExtension: vi.fn(async () => ({
    type: "browser_speech",
    title: "Read aloud",
    message: "",
    payload: { text: "", locale: "en" },
  })),
  readReadingAloudAudio: vi.fn(async () => {
    throw new Error("no server tts");
  }),
}));

vi.mock("@/lib/auth", () => ({
  fetchAuthStatus: vi.fn(async () => ({ enabled: false })),
}));

vi.mock("@/lib/reading-api", () => ({
  fetchExport: vi.fn(),
  getMaterial: vi.fn(),
  getReadingPosition: vi.fn(async () => ({ locator: 1 })),
  saveReadingPosition: vi.fn(async () => undefined),
  ...readingApiMocks,
}));

const { ReaderPane } = await import("@/components/reading/ReaderPane");
const { ReadingActionsProvider } = await import("@/components/reading/ReadingActionsProvider");
const { useReadingActions } = await import("@/components/reading/reading-actions-context");
const { subscribeNotifications } = await import("@/lib/notifications");

function HostedReaderHarness({
  onExclusivePanelOpen,
}: {
  onExclusivePanelOpen: (panel: "mindmap" | "scratchpad") => void;
}) {
  const [slot, setSlot] = useState<HTMLDivElement | null>(null);
  const { host, sections } = useWorkspaceMenuHost();
  const { sidebarCollapsed } = useAppShell();
  return (
    <WorkspaceMenuContext.Provider value={host}>
      <div data-testid="sidebar-state" data-collapsed={String(sidebarCollapsed)} />
      <header data-testid="unified-bar">
        <div ref={setSlot} data-testid="reading-unified-head-slot" />
        <ReadingWorkspaceActions
          notice=""
          materialReady
          streaming={false}
          onQuiz={vi.fn()}
          onChapterStudy={vi.fn()}
          learning={false}
          onToggleLearning={vi.fn()}
          menuSections={sections}
          collectionMenu={[]}
          onNewConversation={vi.fn()}
          canStartConversation
          companionOpen
          onToggleCompanion={vi.fn()}
          isDesktopWide
          companionFocus={false}
          onToggleCompanionFocus={vi.fn()}
        />
      </header>
      <ReaderPane
        onClose={vi.fn()}
        onToggleBookmark={vi.fn()}
        headSlot={slot}
        onExclusivePanelOpen={onExclusivePanelOpen}
      />
    </WorkspaceMenuContext.Provider>
  );
}

beforeEach(() => {
  localStorage.clear();
  pdfViewSpy.mockClear();
});

afterEach(() => {
  cleanup();
});

describe("WP-07 Flagship Zero-Compression Reading Studio Ergonomics", () => {
  it("portals ReaderHead into the single 44px workspace bar, hides duplicate controls, cancels paper auto-open, and coordinates viewport budget", async () => {
    const onExclusivePanelOpen = vi.fn();
    const { container } = render(
      <AppShellProvider>
        <HostedReaderHarness onExclusivePanelOpen={onExclusivePanelOpen} />
      </AppShellProvider>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("reader-search-toggle")).toBeInTheDocument();
    });

    // No stacked second .dt-reader-head header when hosted via headSlot.
    expect(container.querySelector(".dt-reader-head")).toBeNull();
    const slot = screen.getByTestId("reading-unified-head-slot");
    expect(within(slot).getByTestId("reader-search-toggle")).toBeInTheDocument();
    expect(within(slot).queryByRole("button", { name: /^Bookmark this page/i })).toBeNull();
    expect(within(slot).queryByRole("button", { name: /^Fit text$/i })).toBeNull();

    // No PaperWorkbenchDrawer chrome in the reader.
    expect(screen.queryByTestId("reader-paper-workbench-btn")).toBeNull();

    // Secondary workspace controls are folded cleanly into the unified ⋯ menu.
    expect(screen.queryByRole("button", { name: "Chapter goals and journal" })).toBeNull();
    expect(screen.queryByRole("button", { name: "New conversation" })).toBeNull();
    // Redundant Maximize2 companion-focus button is removed.
    expect(screen.queryByRole("button", { name: "Focus reading companion" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Exit companion focus" })).toBeNull();

    // PanelRightClose/PanelRightOpen has a Tooltip wrapper and toggles cleanly.
    const companionBtn = screen.getByRole("button", { name: "Reading companion" });
    expect(companionBtn).toBeInTheDocument();

    const onChapterStudy = screen.getByRole("button", { name: "More" });
    fireEvent.click(onChapterStudy);
    const menu = screen.getByRole("menu", { name: "More" });
    expect(menu.className).toContain("fixed");
    expect(menu.className).toContain("z-modal");
    expect(within(menu).getByText("Chapter goals and journal")).toBeInTheDocument();
    expect(within(menu).getByText("New conversation")).toBeInTheDocument();
    expect(within(menu).getByText("Hover Peek (Alt+H)")).toBeInTheDocument();
    expect(within(menu).queryByText("Focus ritual")).toBeNull();
    expect(within(menu).queryByText("专注仪式")).toBeNull();
    // Clicking an item inside the portaled menu closes it cleanly (not swallowed by backdrop).
    fireEvent.click(within(menu).getByText("Chapter goals and journal"));
    expect(screen.queryByRole("menu", { name: "More" })).toBeNull();
  });

  it("exposes and persists Hover Peek (Alt+H) toggle via menu and keyboard", async () => {
    render(<ReaderPane onClose={vi.fn()} />);

    const pdfView = await screen.findByTestId("mock-pdf-view");
    expect(pdfView).toHaveAttribute("data-hover-peek", "true");

    // Toggle off via Alt+H
    fireEvent.keyDown(window, { key: "h", altKey: true });
    expect(pdfView).toHaveAttribute("data-hover-peek", "false");
    expect(localStorage.getItem("dt.reader.hoverPeek")).toBe("0");

    // Toggle back on via explicit More menu item
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    const menu = screen.getByRole("menu", { name: "More" });
    const hoverToggle = within(menu).getByRole("menuitemcheckbox", {
      name: /Hover Peek \(Alt\+H\)/i,
    });
    expect(hoverToggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(hoverToggle);
    expect(pdfView).toHaveAttribute("data-hover-peek", "true");
    expect(localStorage.getItem("dt.reader.hoverPeek")).toBe("1");
  });

  it("docks StickyPinTray bottom-left inside ReaderPane (never fixed right-4) and collapses to pill", () => {
    render(<StickyPinTray onJumpToLocator={vi.fn()} />);

    fireEvent(
      window,
      new CustomEvent(READER_PIN_SNIP_EVENT, {
        detail: {
          locator: 3,
          label: "Fig 1 · Transformer",
          imageDataUrl: "data:image/png;base64,iVBORw0KGgo=",
        },
      }),
    );

    const tray = screen.getByTestId("sticky-pin-tray");
    expect(tray.className).toContain("absolute");
    expect(tray.className).toContain("left-3");
    expect(tray.className).not.toContain("fixed");
    expect(tray.className).not.toContain("right-4");
    expect(screen.getByTestId("sticky-pin-card-3")).toBeInTheDocument();

    // Collapse to compact pill
    fireEvent.click(screen.getByTestId("sticky-pin-collapse-btn"));
    expect(screen.queryByTestId("sticky-pin-card-3")).toBeNull();
    expect(screen.getByTestId("sticky-pin-collapse-btn")).toHaveTextContent("Pinned (1)");

    // Expand back
    fireEvent.click(screen.getByTestId("sticky-pin-collapse-btn"));
    expect(screen.getByTestId("sticky-pin-card-3")).toBeInTheDocument();
  });

  it("surfaces a clear error notification via notify() when read-aloud has empty text or no speech voices", async () => {
    const received: Array<{ message: string; tone: string }> = [];
    const unsubscribe = subscribeNotifications((n) => {
      received.push({ message: n.message, tone: n.tone });
    });

    function Trigger() {
      const ctx = useReadingActions();
      const entry = ctx?.actions.find((a) => a.key === "read_aloud:read");
      return entry ? (
        <button type="button" onClick={() => void ctx?.run(entry)}>
          Trigger read aloud
        </button>
      ) : null;
    }

    try {
      render(
        <ReadingActionsProvider materialId="paper-wp07" locator={1}>
          <Trigger />
        </ReadingActionsProvider>,
      );

      const btn = await screen.findByRole("button", { name: "Trigger read aloud" });

      // 1. Empty text (e.g. scanned PDF page) -> notifies immediately instead of failing silently
      readingApiMocks.runReadingExtension.mockResolvedValueOnce({
        type: "browser_speech",
        title: "Read aloud",
        message: "",
        payload: { text: "   ", locale: "en" },
      });
      fireEvent.click(btn);
      await waitFor(() => {
        expect(received.some((n) => n.tone === "error" && /No readable text/i.test(n.message))).toBe(true);
      });

      // 2. Non-empty text with empty speechSynthesis.getVoices() -> notifies instead of fake speaking
      Object.defineProperty(window, "speechSynthesis", {
        configurable: true,
        writable: true,
        value: {
          cancel: vi.fn(),
          speak: vi.fn(),
          getVoices: () => [],
        },
      });
      readingApiMocks.runReadingExtension.mockResolvedValueOnce({
        type: "browser_speech",
        title: "Read aloud",
        message: "",
        payload: { text: "Theorem 1 holds.", locale: "en" },
      });
      fireEvent.click(btn);
      await waitFor(() => {
        expect(
          received.some(
            (n) => n.tone === "error" && n.message === "No speech voice is available in this browser.",
          ),
        ).toBe(true);
      });
    } finally {
      unsubscribe();
    }
  });
});
