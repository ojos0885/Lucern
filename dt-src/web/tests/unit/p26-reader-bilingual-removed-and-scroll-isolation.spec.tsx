import React, { useState } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";
import { createReadingLocator } from "@/components/reading/workspace/reading-locator";
import { ReadingRangeRegion } from "@/components/reading/workspace/ReadingLocatorRegion";
import { ReadingActionsProvider } from "@/components/reading/ReadingActionsProvider";
import type { MaterialDetail } from "@/lib/reading-api";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import type { PopoverAiAction } from "@/components/reading/AnnotationPopover";

const EMPTY_LINKED_SESSIONS: string[] = [];

const mocks = vi.hoisted(() => {
  const material: MaterialDetail = {
    material_id: "rm_aabbccddeeff",
    title: "FlashAttention Paper",
    filename: "flashattention.pdf",
    unit: "page",
    unit_count: 14,
    mime: "application/pdf",
    byte_size: 1024,
    char_count: 4096,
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
  const libraryMaterial: ReadingLibraryMaterial = {
    material_id: "rm_aabbccddeeff",
    content_id: "rm_aabbccddeeff",
    filename: "flashattention.pdf",
    title: "FlashAttention Paper",
    source_kind: "file",
    source_url: "",
    mime: "application/pdf",
    render_mode: "pdf",
    cover_url: "",
    duration_seconds: 0,
    status: "ready",
    progress: 100,
    error_code: "",
    error_detail: "",
    created_at: 1,
    updated_at: 1,
    last_opened_at: 1,
    unit_count: 14,
    material_kind: "paper",
  };
  return {
    pdfVisibleLocator: null as ((locator: number) => void) | null,
    pdfSelection: null as ((payload: {
      locator: number;
      quote: string;
      text?: string;
      rects: [];
      anchor: { x: number; y: number };
    } | null) => void) | null,
    lastPopoverAiActions: undefined as PopoverAiAction[] | undefined,
    companionComposerRenders: 0,
    companionComposerLocators: [] as number[],
    getMaterialSectionSpan: vi.fn(async () => ({ start: 1, end: 5 })),
    saveReadingPosition: vi.fn(async () => undefined),
    getReadingPosition: vi.fn(async () => ({ locator: 1 })),
    material,
    libraryMaterial,
  };
});

vi.mock("next/navigation", () => ({
  useParams: () => ({ workspaceId: "ws-p26" }),
  usePathname: () => "/learning/reading/ws-p26",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

const stableReadingContext = {
  material: mocks.material,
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
    getReadingPosition: mocks.getReadingPosition,
    saveReadingPosition: mocks.saveReadingPosition,
    getMaterialSectionSpan: mocks.getMaterialSectionSpan,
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

vi.mock("@/hooks/useReadingAskHint", () => ({
  useReadingAskHint: () => "",
}));

vi.mock("@/hooks/useResearchOutlineContinuation", () => ({
  useResearchOutlineContinuation: () => vi.fn(),
}));

const follow = vi.hoisted(() => ({ handle: vi.fn(), jump: vi.fn(), away: false }));
vi.mock("@/hooks/useChatAutoScroll", () => ({
  useChatAutoScroll: () => ({
    containerRef: { current: null },
    endRef: { current: null },
    shouldAutoScrollRef: { current: false },
    handleScroll: follow.handle,
    isScrolledAway: follow.away,
    scrollToBottom: follow.jump,
  }),
}));

vi.mock("@/hooks/useMeasuredHeight", () => ({
  useMeasuredHeight: () => ({ ref: { current: null }, height: 80 }),
}));

const stableChatAdapter = {
  state: {
    messages: [] as never[],
    selectedBranches: {},
    isStreaming: false,
    sessionId: "sess_p26",
    workspaceId: "ws-p26",
    activeCapability: "",
    language: "zh",
    knowledgeBases: [],
    llmSelection: null,
    personaSelection: "",
    resourceSelection: { skills: [], mcp: [] },
    lastTurnFailed: false,
  },
  sendMessage: vi.fn(),
  submitUserReply: vi.fn(async () => true),
  cancelStreamingTurn: vi.fn(),
  reconnectStream: vi.fn(),
  abandonAndResendStream: vi.fn(),
  setKBs: vi.fn(),
  setLLMSelection: vi.fn(),
  setPersonaSelection: vi.fn(),
  setResourceSelection: vi.fn(),
  regenerateLastMessage: vi.fn(),
  resendLastMessage: vi.fn(),
  deleteTurn: vi.fn(),
  editMessage: vi.fn(),
  discardFailedSubmission: vi.fn(),
  retryFailedSubmission: vi.fn(),
  switchBranch: vi.fn(),
  loadMessageTrace: vi.fn(),
  releaseMessageTrace: vi.fn(),
};

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => stableChatAdapter,
}));

vi.mock("@/components/reading/ReaderDocumentViews", () => ({
  PdfDocumentView: (props: {
    onVisibleLocatorChange?: (loc: number) => void;
    onSelection?: (payload: {
      locator: number;
      quote: string;
      text?: string;
      rects: [];
      anchor: { x: number; y: number };
    } | null) => void;
    jump?: { locator: number } | null;
  }) => {
    mocks.pdfVisibleLocator = props.onVisibleLocatorChange ?? null;
    mocks.pdfSelection = props.onSelection ?? null;
    return <div data-testid="mock-pdf-doc-view" data-jump={props.jump?.locator ?? ""} />;
  },
  EpubDocumentView: () => null,
  TextUnitView: () => null,
  AnnotationList: () => null,
  AnnotationActions: () => null,
  AnnotationPopover: (props: { aiActions?: PopoverAiAction[] }) => {
    mocks.lastPopoverAiActions = props.aiActions;
    return (
      <div data-testid="mock-annotation-popover">
        {(props.aiActions ?? []).map((action) => (
          <button key={action.key} type="button" data-testid={`popover-action-${action.key}`}>
            {action.label}
          </button>
        ))}
      </div>
    );
  },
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

vi.mock("@/components/reading/workspace/ReadingComposer", () => ({
  ReadingComposer: () => {
    mocks.companionComposerRenders += 1;
    return <div data-testid="mock-reading-composer" />;
  },
}));

vi.mock("@/components/reading/workspace/VideoStudyComposer", () => ({
  VideoStudyComposer: () => null,
}));

vi.mock("@/features/chat/messages", () => ({
  ChatMessageList: () => null,
}));

vi.mock("@/components/chat/home/LazySessionViewerPanel", () => ({
  default: () => null,
}));

vi.mock("@/components/chat/home/ChatViewerBridges", () => ({
  ChatViewerBridges: () => null,
}));

vi.mock("@/features/lab/components/LabCompanionDrawer", () => ({
  default: () => null,
}));

vi.mock("@/components/notebook/SaveToNotebookModal", () => ({
  default: () => null,
}));

vi.mock("@/components/reading/workspace/ReadingActiveBriefCard", () => ({
  ReadingActiveBriefCard: () => null,
}));

vi.mock("@/components/reading/workspace/InlineModelConnectModal", () => ({
  InlineModelConnectModal: () => null,
}));

vi.mock("@/features/pedagogy/components/SocraticDrillDrawer", () => ({
  SocraticDrillDrawer: () => null,
}));

const { ReaderPane } = await import("@/components/reading/ReaderPane");
const { ReadingCompanion } = await import("@/components/reading/workspace/ReadingCompanion");

let i18nInstance: ReturnType<typeof initI18n>;

beforeAll(() => {
  i18nInstance = initI18n("en");
  i18nInstance.addResourceBundle("en", "app", appEn, true, true);
  i18nInstance.addResourceBundle("zh", "app", appZh, true, true);
});

beforeEach(async () => {
  vi.clearAllMocks();
  mocks.getReadingPosition.mockResolvedValue({ locator: 1 });
  mocks.saveReadingPosition.mockResolvedValue(undefined);
  mocks.getMaterialSectionSpan.mockResolvedValue({ start: 1, end: 5 });
  localStorage.clear();
  sessionStorage.clear();
  mocks.pdfVisibleLocator = null;
  mocks.pdfSelection = null;
  mocks.lastPopoverAiActions = undefined;
  mocks.companionComposerRenders = 0;
  mocks.companionComposerLocators = [];
  const { setReadingWorkspace, setReadingMaterial, resetReadingTurnState } =
    await import("@/lib/reading-turn-state");
  resetReadingTurnState();
  setReadingWorkspace("ws-p26");
  setReadingMaterial("rm_aabbccddeeff");
  await i18nInstance.changeLanguage("en");
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("P2.6 Bilingual UI Removal & Reader Scroll Isolation", () => {
  it("removes reader-bilingual-toggle and r82-inline-translate while preserving selection AI actions", async () => {
    const store = createReadingLocator("ws-p26", "rm_aabbccddeeff");
    render(
      <ReadingActionsProvider materialId="rm_aabbccddeeff" locatorStore={store}>
        <ReaderPane
          expectedMaterialId="rm_aabbccddeeff"
          sessionId="sess_p26"
          onClose={vi.fn()}
        />
      </ReadingActionsProvider>,
    );

    expect(screen.queryByTestId("reader-bilingual-toggle")).toBeNull();

    await act(async () => {
      mocks.pdfSelection?.({
        locator: 2,
        quote: "Attention is computed in tiles.",
        text: "Attention is computed in tiles.",
        rects: [],
        anchor: { x: 100, y: 100 },
      });
    });

    expect(screen.getByTestId("mock-annotation-popover")).toBeInTheDocument();
    expect(screen.queryByTestId("popover-action-r82-inline-translate")).toBeNull();
    expect(
      (mocks.lastPopoverAiActions ?? []).some((a) => a.key === "r82-inline-translate"),
    ).toBe(false);
    // Standard selection ask/explain prompts remain intact.
    expect((mocks.lastPopoverAiActions ?? []).length).toBeGreaterThan(0);
  });

  it("P1-08 delegates scroll and explicit follow to the same hook during streaming", () => {
    follow.away = true;
    stableChatAdapter.state.isStreaming = true;
    try {
      const store = createReadingLocator("ws-p26", "rm_aabbccddeeff");
      const prefillRef = { current: null };
      const clearSelection = vi.fn();
      const jumpToLocator = vi.fn();
      const openLinker = vi.fn();
      render(
        <ReadingActionsProvider materialId="rm_aabbccddeeff" locatorStore={store}>
          <ReadingRangeRegion store={store} material={mocks.material}>
            {(activeLocator, scopePageRange) => (
              <ReadingCompanion
                workspaceId="ws-p26"
                routeSessionId="sess_p26"
                material={mocks.libraryMaterial}
                activeConversation={null}
                linkedSessionIds={EMPTY_LINKED_SESSIONS}
                activeLocator={activeLocator}
                selection={null}
                onClearSelection={clearSelection}
                onOpenLinker={openLinker}
                prefillInputRef={prefillRef}
                scopePageRange={scopePageRange}
                onJumpToLocator={jumpToLocator}
              />
            )}
          </ReadingRangeRegion>
        </ReadingActionsProvider>,
      );
      fireEvent.scroll(document.querySelector("[data-chat-scroll-root]")!);
      expect(follow.handle).toHaveBeenCalledTimes(1);
      expect(follow.jump).not.toHaveBeenCalled();
      fireEvent.click(document.querySelector("[data-follow-pill]")!);
      expect(follow.jump).toHaveBeenCalledWith("auto");
    } finally {
      follow.away = false;
      stableChatAdapter.state.isStreaming = false;
    }
  });

  it("produces 0 ReadingCompanion renders and 0 localStorage history writes during rapid 1->2->3->4->5 scroll until the 200ms locator and 300ms range timers settle", async () => {
    vi.useFakeTimers();
    const store = createReadingLocator("ws-p26", "rm_aabbccddeeff");
    const setItemSpy = vi.spyOn(window.localStorage, "setItem");
    const prefillRef = { current: null };
    const clearSelection = vi.fn();
    const jumpToLocator = vi.fn();
    const openLinker = vi.fn();

    render(
      <ReadingActionsProvider materialId="rm_aabbccddeeff" locatorStore={store}>
        <ReaderPane
          expectedMaterialId="rm_aabbccddeeff"
          sessionId="sess_p26"
          onClose={vi.fn()}
          onLocatorChange={store.set}
        />
        <ReadingRangeRegion store={store} material={mocks.material}>
          {(activeLocator, scopePageRange) => (
            <ReadingCompanion
              workspaceId="ws-p26"
              routeSessionId="sess_p26"
              material={mocks.libraryMaterial}
              activeConversation={null}
              linkedSessionIds={EMPTY_LINKED_SESSIONS}
              activeLocator={activeLocator}
              selection={null}
              onClearSelection={clearSelection}
              onOpenLinker={openLinker}
              prefillInputRef={prefillRef}
              scopePageRange={scopePageRange}
              onJumpToLocator={jumpToLocator}
            />
          )}
        </ReadingRangeRegion>
      </ReadingActionsProvider>,
    );

    // Let initial position load and initial effects settle before measuring scroll isolation.
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    await act(async () => {
      vi.advanceTimersByTime(400);
      await Promise.resolve();
      await Promise.resolve();
    });

    const rendersBeforeScroll = mocks.companionComposerRenders;
    setItemSpy.mockClear();
    mocks.getMaterialSectionSpan.mockClear();

    const historySetItemCalls = () =>
      setItemSpy.mock.calls.filter(([key]) => String(key).startsWith("dt.reader.history."));

    // Fire 1 -> 2 -> 3 -> 4 -> 5 within < 100ms
    act(() => {
      mocks.pdfVisibleLocator?.(1);
      vi.advanceTimersByTime(20);
      mocks.pdfVisibleLocator?.(2);
      vi.advanceTimersByTime(20);
      mocks.pdfVisibleLocator?.(3);
      vi.advanceTimersByTime(20);
      mocks.pdfVisibleLocator?.(4);
      vi.advanceTimersByTime(20);
      mocks.pdfVisibleLocator?.(5);
    });

    // At t=0 after scroll burst: 0 companion renders, 0 history writes, 0 section-span fetches
    expect(mocks.companionComposerRenders).toBe(rendersBeforeScroll);
    expect(historySetItemCalls()).toHaveLength(0);
    expect(mocks.getMaterialSectionSpan).not.toHaveBeenCalled();

    // At +160ms (before the PDF notification and history commit):
    // still 0 ReadingCompanion renders and 0 localStorage history writes!
    act(() => {
      vi.advanceTimersByTime(160);
    });
    expect(mocks.companionComposerRenders).toBe(rendersBeforeScroll);
    expect(historySetItemCalls()).toHaveLength(0);

    // Advance past 360ms total since last scroll event (200ms more => 360ms)
    await act(async () => {
      vi.advanceTimersByTime(200);
      await Promise.resolve();
      await Promise.resolve();
    });

    // History settles independently (220ms). The range is still debouncing.
    expect(mocks.companionComposerRenders).toBe(rendersBeforeScroll);
    const writes = historySetItemCalls();
    expect(writes).toHaveLength(1);
    const savedHistory = JSON.parse(String(writes[0][1])) as {
      entries: Array<{ locator: number }>;
      index: number;
    };
    expect(savedHistory.entries[savedHistory.index]?.locator).toBe(5);
    expect(screen.getByTestId("mock-orbit-bar")).toHaveAttribute("data-locator", "5");
    act(() => { vi.advanceTimersByTime(139); });
    expect(mocks.companionComposerRenders).toBe(rendersBeforeScroll);
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(mocks.companionComposerRenders).toBe(rendersBeforeScroll + 1);
    expect(historySetItemCalls()).toHaveLength(1);
  });

  it("memoizes ReadingCompanion against unrelated parent re-renders and clears pending locatorCommitTimer on jump settlement", async () => {
    vi.useFakeTimers();
    const store = createReadingLocator("ws-p26", "rm_aabbccddeeff");
    const prefillRef = { current: null };
    const onClearSelection = vi.fn();
    const onOpenLinker = vi.fn();
    const onJumpToLocator = vi.fn();

    function MemoHarness() {
      const [unrelatedTick, setUnrelatedTick] = useState(0);
      return (
        <ReadingActionsProvider materialId="rm_aabbccddeeff" locatorStore={store}>
          <button
            type="button"
            data-testid="bump-unrelated"
            onClick={() => setUnrelatedTick((n) => n + 1)}
          >
            {unrelatedTick}
          </button>
          <ReadingRangeRegion store={store} material={mocks.material}>
            {(activeLocator, scopePageRange) => (
              <ReadingCompanion
                workspaceId="ws-p26"
                routeSessionId="sess_p26"
                material={mocks.libraryMaterial}
                activeConversation={null}
                linkedSessionIds={EMPTY_LINKED_SESSIONS}
                activeLocator={activeLocator}
                selection={null}
                onClearSelection={onClearSelection}
                onOpenLinker={onOpenLinker}
                prefillInputRef={prefillRef}
                scopePageRange={scopePageRange}
                onJumpToLocator={onJumpToLocator}
              />
            )}
          </ReadingRangeRegion>
        </ReadingActionsProvider>
      );
    }

    render(<MemoHarness />);
    await act(async () => {
      await Promise.resolve();
    });
    const beforeUnrelated = mocks.companionComposerRenders;
    act(() => {
      screen.getByTestId("bump-unrelated").click();
      screen.getByTestId("bump-unrelated").click();
    });
    expect(mocks.companionComposerRenders).toBe(beforeUnrelated);

    // Timer-race invariant on ReaderPane: pending 150ms scroll timer is cancelled when jump settles
    cleanup();
    const paneView = render(
      <ReadingActionsProvider materialId="rm_aabbccddeeff" locatorStore={store}>
        <ReaderPane
          expectedMaterialId="rm_aabbccddeeff"
          sessionId="sess_p26"
          onClose={vi.fn()}
        />
      </ReadingActionsProvider>,
    );
    await act(async () => {
      await Promise.resolve();
    });
    act(() => {
      mocks.pdfVisibleLocator?.(1);
      mocks.pdfVisibleLocator?.(3);
    });
    paneView.rerender(
      <ReadingActionsProvider materialId="rm_aabbccddeeff" locatorStore={store}>
        <ReaderPane
          expectedMaterialId="rm_aabbccddeeff"
          sessionId="sess_p26"
          externalJump={{ locator: 9, nonce: 1 }}
          onClose={vi.fn()}
        />
      </ReadingActionsProvider>,
    );
    act(() => {
      mocks.pdfVisibleLocator?.(9);
    });
    expect(screen.getByText(/Page 9 \/ 14/)).toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(400);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByText(/Page 9 \/ 14/)).toBeInTheDocument();
  });
});
