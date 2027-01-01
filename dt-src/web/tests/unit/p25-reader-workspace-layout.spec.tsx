import React, { useEffect, useState } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";
import { AppShellProvider } from "@/context/AppShellContext";
import { createReadingLocator } from "@/components/reading/workspace/reading-locator";
import {
  useReadingViewportCoordinator,
} from "@/components/reading/workspace/useReadingPanelLayout";
import {
  ReadingWorkspacePage,
} from "@/components/reading/workspace/ReadingWorkspace";
import { ReadingWorkspaceStage } from "@/components/reading/workspace/ReadingWorkspaceStage";
import { ReadingActionsProvider } from "@/components/reading/ReadingActionsProvider";
import { useReadingActions } from "@/components/reading/reading-actions-context";
import { ReadingCompanion } from "@/components/reading/workspace/ReadingCompanion";
import { ReadingComposer } from "@/components/reading/workspace/ReadingComposer";
import StandaloneComposer from "@/components/chat/home/StandaloneComposer";
import { TextbookKcBridgeChip } from "@/components/reading/TextbookKcBridgeChip";

const mocks = vi.hoisted(() => ({
  pathname: "/learning/reading/ws-p25",
  routerPush: vi.fn(),
  apiRequest: vi.fn(),
  stopSpeaking: vi.fn(),
  runReadingExtension: vi.fn(),
  workspaceRenderCount: 0,
  stageRenderCount: 0,
  readerPaneRenderCount: 0,
  pdfVisibleLocator: null as ((locator: number) => void) | null,
  readingContextMaterial: {
    material_id: "mat_p25_1",
    title: "FlashAttention Paper",
    filename: "flashattention.pdf",
    unit: "page",
    unit_count: 14,
    render_mode: "pdf",
    content_format: "pdf",
    source_type: "pdf",
    has_raw_view: true,
    material_kind: "paper",
    revision: 1,
    unit_refs: [],
    outline: [],
  } as Record<string, unknown>,
  workspaceMaterial: {
    material_id: "mat_p25_1",
    title: "FlashAttention Paper",
    filename: "flashattention.pdf",
    source_kind: "pdf",
    render_mode: "pdf",
    status: "ready",
    unit: "page",
    unit_count: 14,
    knowledge_base: "kb_flash",
  } as Record<string, unknown>,
  locatorStore: null as ReturnType<typeof createReadingLocator> | null,
  reportViewport: vi.fn(),
  chatMessages: [] as Array<Record<string, unknown>>,
}));

const stableSearchParams = new URLSearchParams();
const stableRouter = {
  push: mocks.routerPush,
  replace: vi.fn(),
  prefetch: vi.fn(),
};
const stableParams = { workspaceId: "ws-p25" };

vi.mock("next/navigation", () => ({
  useParams: () => stableParams,
  usePathname: () => mocks.pathname,
  useRouter: () => stableRouter,
  useSearchParams: () => stableSearchParams,
}));

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn(async () => ({ ok: false, json: async () => ({}) })),
  apiUrl: (path: string) => path,
}));

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: (...args: unknown[]) => mocks.apiRequest(...args),
}));

const stableReadingContext = {
  material: mocks.readingContextMaterial,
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
  reportViewport: mocks.reportViewport,
};

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => stableReadingContext,
}));

vi.mock("@/lib/reading-api", () => ({
  fetchExport: vi.fn(),
  getMaterial: vi.fn(),
  getReadingPosition: vi.fn(async () => ({ locator: 1 })),
  saveReadingPosition: vi.fn(async () => undefined),
  listReadingExtensions: vi.fn(async () => [
    {
      id: "fixture_quiz",
      version: "1.0.0",
      name: "Fixture quiz",
      actions: [{ id: "start", label: "Quiz me", requires: [] }],
      result_types: ["text"],
    },
  ]),
  runReadingExtension: (...args: unknown[]) => mocks.runReadingExtension(...args),
}));

vi.mock("@/components/reading/use-read-aloud-speech", () => ({
  useReadAloudSpeech: () => ({
    speak: vi.fn(async () => true),
    speaking: false,
    stop: mocks.stopSpeaking,
  }),
}));

vi.mock("@/lib/auth", () => ({
  fetchAuthStatus: vi.fn(async () => ({ enabled: false })),
}));

vi.mock("@/lib/profile-api", () => ({
  getOwnLearnerProfile: vi.fn(async () => null),
}));

vi.mock("@/features/pedagogy/transport/learning-profile-api", () => ({
  fetchLearningProfile: vi.fn(async () => ({
    effective: { initialized: true },
  })),
  saveLearningProfile: vi.fn(async () => ({
    effective: { initialized: true },
  })),
}));

vi.mock("@/features/pedagogy/store/voice-capabilities-store", () => ({
  getCachedVoiceCapabilities: () => null,
  getStaleVoiceCapabilities: () => null,
  prewarmVoiceCapabilities: vi.fn(async () => null),
}));

vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({ learningPolicy: null, enabled: false }),
}));

vi.mock("@/hooks/useModules", () => ({
  useModules: () => ({ available: () => true }),
}));

vi.mock("@/hooks/useDevice", () => ({
  useDevice: () => ({ isMobile: false }),
}));

const stableWorkspaces = { workspaces: [] as never[] };
const stableComposerResources = { skills: [] as never[], mcp: [] as never[] };
const stableWorkspaceChatActions = {
  capabilities: [] as never[],
  activeCapabilityValue: "",
  selectCapability: vi.fn(),
};
const stableLLMOptions = {
  options: [] as never[],
  activeDefault: null,
  loading: false,
  error: false,
};

vi.mock("@/hooks/useChatWorkspaces", () => ({
  useChatWorkspaces: () => stableWorkspaces,
}));

vi.mock("@/hooks/useComposerResources", () => ({
  useComposerResources: () => stableComposerResources,
}));

vi.mock("@/hooks/useWorkspaceChatActions", () => ({
  useWorkspaceChatActions: () => stableWorkspaceChatActions,
}));

vi.mock("@/hooks/useLLMOptions", () => ({
  useLLMOptions: () => stableLLMOptions,
}));

vi.mock("@/features/knowledge/api/catalog", () => ({
  listKnowledgeBases: vi.fn(async () => []),
}));

vi.mock("@/hooks/useReadingAskHint", () => ({
  useReadingAskHint: () => "",
}));

vi.mock("@/hooks/useResearchOutlineContinuation", () => ({
  useResearchOutlineContinuation: () => vi.fn(),
}));

vi.mock("@/components/reading/workspace/sample-demo-events", () => ({
  SAMPLE_DEMO_ASK_EVENT: "dt:sample-demo-ask",
  useHasConfiguredModel: () => true,
}));

vi.mock("@/components/access/CapabilityAccessContext", () => ({
  useCapabilityAccess: () => ({ has: () => true }),
}));

vi.mock("@/components/layout/AppShell", () => ({
  useSidebarDrawer: () => null,
}));

vi.mock("@/components/sidebar/StudioAccountMenu", () => ({
  StudioAccountMenu: () => <div data-testid="mock-account-menu" />,
}));

const stableChatAdapter = {
  state: {
    messages: mocks.chatMessages,
    selectedBranches: {},
    isStreaming: false,
    sessionId: "sess_p25",
    workspaceId: "ws-p25",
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

const stableWorkspaceObj = {
  workspace_id: "ws-p25",
  title: "P2.5 Workspace",
  tabs: [{ material: mocks.workspaceMaterial }],
  active_material_id: mocks.workspaceMaterial.material_id,
};
const stableActiveTab = { material: mocks.workspaceMaterial };
const stableEmptyArr: never[] = [];
const stableWorkspaceNoop = vi.fn();
const stableWorkspaceRefresh = vi.fn(async () => undefined);

vi.mock("@/components/reading/workspace/useReadingWorkspace", () => ({
  useReadingWorkspace: () => {
    mocks.workspaceRenderCount += 1;
    const store = mocks.locatorStore!;
    return {
      workspace: stableWorkspaceObj,
      setWorkspace: stableWorkspaceNoop,
      conversations: stableEmptyArr,
      setConversations: stableWorkspaceNoop,
      loading: false,
      error: null,
      notice: "",
      setNotice: stableWorkspaceNoop,
      material: mocks.readingContextMaterial,
      annotations: stableEmptyArr,
      activeTab: stableActiveTab,
      activeConversation: null,
      linkedSessionIds: stableEmptyArr,
      locator: store,
      setActiveLocator: store.set,
      transcript: stableEmptyArr,
      transcriptProgress: undefined,
      ensureTranscriptRange: undefined,
      subtitleEditable: false,
      applySubtitleCueCorrection: stableWorkspaceNoop,
      organizedNotes: null,
      setOrganizedNotes: stableWorkspaceNoop,
      refresh: stableWorkspaceRefresh,
      switchMaterial: stableWorkspaceNoop,
      removeMaterial: stableWorkspaceNoop,
      newConversation: stableWorkspaceNoop,
      organizeNotes: stableWorkspaceNoop,
      buildMasteryPath: stableWorkspaceNoop,
      renameWorkspace: stableWorkspaceNoop,
      saveConversationLinks: stableWorkspaceNoop,
      reportViewport: mocks.reportViewport,
      bookmarks: stableEmptyArr,
      toggleBookmark: stableWorkspaceNoop,
      removeBookmark: stableWorkspaceNoop,
    };
  },
}));

vi.mock("@/components/reading/workspace/SourceNavigator", () => ({
  SourceNavigator: ({ activeLocator, open }: { activeLocator: number; open: boolean }) => (
    <aside
      data-reading-navigator=""
      data-testid="mock-source-navigator"
      data-open={String(open)}
      data-locator={String(activeLocator)}
    />
  ),
}));

vi.mock("@/components/reading/workspace/MediaReadingStage", () => ({
  MediaReadingStage: () => null,
}));

vi.mock("@/components/reading/workspace/dialogs", () => ({
  ConversationLinkDialog: () => null,
  NotebookCaptureDialog: () => null,
  OrganizedNotesDialog: () => null,
  WorkspaceConfirmDialog: () => null,
  WorkspaceValueDialog: () => null,
}));

vi.mock("@/components/reading/ReaderDocumentViews", () => ({
  PdfDocumentView: (props: { onVisibleLocatorChange?: (loc: number) => void; jump?: { locator: number } | null }) => {
    mocks.readerPaneRenderCount += 1;
    mocks.pdfVisibleLocator = props.onVisibleLocatorChange ?? null;
    return (
      <div
        data-testid="mock-pdf-doc-view"
        data-jump-locator={props.jump?.locator ?? ""}
      />
    );
  },
  EpubDocumentView: () => <div data-testid="mock-epub-doc-view" />,
  TextUnitView: () => <div data-testid="mock-text-doc-view" />,
  AnnotationList: () => null,
  AnnotationActions: () => null,
  AnnotationPopover: () => null,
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

vi.mock("@/lib/workspace-drafts", () => ({
  currentWorkspaceDraftLocation: () => ({ kind: "standalone", id: "ws-p25" }),
  readWorkspaceDraft: vi.fn(async () => null),
  saveWorkspaceDraft: vi.fn(async () => undefined),
}));

vi.mock("@/components/help/FeatureSpotlight", () => ({
  FeatureSpotlight: () => null,
}));

vi.mock("@/components/reading/workspace/ReadAloudButton", () => ({
  PageToolButtons: () => null,
  ReadAloudButton: () => null,
  useMobilePageToolMenu: () => [],
}));

vi.mock("@/features/chat/messages", () => ({
  ChatMessageList: () => <div data-testid="mock-chat-messages" />,
}));

vi.mock("@/components/chat/home/LazySessionViewerPanel", () => ({
  default: () => null,
}));

vi.mock("@/components/chat/home/ChatViewerBridges", () => ({
  ChatViewerBridges: () => null,
}));

vi.mock("@/components/chat/home/ComposerInput", () => ({
  ComposerInput: () => <textarea aria-label="Mock composer input" />,
}));

vi.mock("@/components/chat/home/ComposerTray", () => ({
  ComposerTray: () => <div data-testid="mock-composer-tray" />,
}));

vi.mock("@/components/chat/home/SelectedResources", () => ({
  default: () => null,
}));

vi.mock("@/components/chat/home/ComposerPet", () => ({
  default: () => null,
}));

vi.mock("@/components/chat/home/BareDropActionChips", () => ({
  BareDropActionChips: () => null,
}));

vi.mock("@/components/chat/home/AttachmentProcessingStatus", () => ({
  default: () => null,
}));

vi.mock("@/components/notebook/SaveToNotebookModal", () => ({
  default: () => null,
}));

vi.mock("@/features/lab/components/LabCompanionDrawer", () => ({
  default: () => null,
}));

vi.mock("@/components/reading/workspace/ReadingActiveBriefCard", () => ({
  ReadingActiveBriefCard: () => null,
}));

vi.mock("@/components/reading/workspace/InlineModelConnectModal", () => ({
  InlineModelConnectModal: () => null,
}));

const { ClassicSidebarShell } = await import(
  "@/features/ui-layout/classic/ClassicSidebarShell"
);
const { ReaderPane } = await import("@/components/reading/ReaderPane");

function mockViewportWidth(width: number) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn().mockImplementation((query: string) => {
      const min = query.match(/min-width:\s*(\d+)px/);
      const max = query.match(/max-width:\s*(\d+)px/);
      const matches = min
        ? width >= Number(min[1])
        : max
          ? width <= Number(max[1])
          : false;
      return {
        matches,
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      };
    }),
  });
}

let i18nInstance: ReturnType<typeof initI18n>;

beforeAll(() => {
  i18nInstance = initI18n("zh");
  i18nInstance.addResourceBundle("en", "app", appEn, true, true);
  i18nInstance.addResourceBundle("zh", "app", appZh, true, true);
});

beforeEach(async () => {
  vi.clearAllMocks();
  mocks.apiRequest.mockResolvedValue({ effective: { initialized: true } });
  localStorage.clear();
  sessionStorage.clear();
  mocks.pathname = "/learning/reading/ws-p25";
  mocks.workspaceRenderCount = 0;
  mocks.stageRenderCount = 0;
  mocks.readerPaneRenderCount = 0;
  mocks.pdfVisibleLocator = null;
  mocks.chatMessages = [];
  mocks.readingContextMaterial = {
    ...mocks.readingContextMaterial,
    material_id: "mat_p25_1",
  };
  mocks.locatorStore = createReadingLocator("ws-p25", "mat_p25_1");
  const { setReadingWorkspace, setReadingMaterial, resetReadingTurnState } =
    await import("@/lib/reading-turn-state");
  resetReadingTurnState();
  setReadingWorkspace("ws-p25");
  setReadingMaterial("mat_p25_1");
  await i18nInstance.changeLanguage("zh");
});

afterEach(() => {
  vi.useRealTimers();
  cleanup();
});

describe("P2.5 Reader Workspace 2-Column Layout, Re-render Firewall & UX Cleanup", () => {
  it("collapses ClassicSidebarShell Layer 2 at all desktop widths >= 768px (including 1680px)", async () => {
    mockViewportWidth(1680);
    let container!: HTMLElement;
    await act(async () => {
      const view = render(
        <AppShellProvider>
          <ClassicSidebarShell />
        </AppShellProvider>,
      );
      container = view.container;
    });
    const aside = container.querySelector("aside.dt-studio-aside");
    expect(aside).not.toBeNull();
    expect(aside?.className).toContain("md:!w-[68px]");
    expect(aside?.className).not.toContain("md:max-[1600px]:!w-[68px]");

    const panel = container.querySelector(".dt-studio-panel");
    expect(panel).not.toBeNull();
    expect(panel?.className).toContain("md:hidden");
    expect(panel?.className).not.toContain("md:max-[1600px]:hidden");
  });

  it("coordinates sidebar collapse >= 768px and exclusive mindmap/scratchpad panel handoff with manual navigator/companion overrides", () => {
    function CoordinatorHarness({ initialNav = true, initialComp = true }: { initialNav?: boolean; initialComp?: boolean }) {
      const [nav, setNav] = useState(initialNav);
      const [comp, setComp] = useState(initialComp);
      const collapseSidebar = vi.fn();
      const coord = useReadingViewportCoordinator({
        workspaceId: "ws-coord",
        collapseSidebar,
        exitFocus: vi.fn(),
        setNavigatorOpen: setNav,
        setCompanionOpen: setComp,
        navigatorOpen: nav,
        companionOpen: comp,
      });
      return (
        <div>
          <output data-testid="coord-state">
            {`${nav}/${comp}/${String(coord.exclusivePanelActive)}/${coord.closeExclusivePanelsNonce}`}
          </output>
          <button type="button" onClick={() => coord.handleExclusiveReaderPanelOpen("mindmap")}>
            open-mindmap
          </button>
          <button type="button" onClick={() => coord.handleExclusiveReaderPanelClose("mindmap")}>
            close-mindmap
          </button>
          <button type="button" onClick={() => coord.toggleNavigator(true)}>
            open-nav
          </button>
          <button type="button" onClick={() => coord.toggleCompanion(true)}>
            open-comp
          </button>
        </div>
      );
    }

    mockViewportWidth(1680);
    render(<CoordinatorHarness initialNav initialComp />);
    expect(screen.getByTestId("coord-state")).toHaveTextContent("true/true/null/0");

    fireEvent.click(screen.getByText("open-mindmap"));
    expect(screen.getByTestId("coord-state")).toHaveTextContent("false/false/mindmap/0");

    fireEvent.click(screen.getByText("close-mindmap"));
    expect(screen.getByTestId("coord-state")).toHaveTextContent("false/false/null/0");

    // Manual override via toggleNavigator(true) clears exclusive panel and bumps nonce
    fireEvent.click(screen.getByText("open-mindmap"));
    expect(screen.getByTestId("coord-state")).toHaveTextContent("false/false/mindmap/0");
    fireEvent.click(screen.getByText("open-nav"));
    expect(screen.getByTestId("coord-state")).toHaveTextContent("true/false/null/1");
    fireEvent.click(screen.getByText("close-mindmap"));
    expect(screen.getByTestId("coord-state")).toHaveTextContent("true/false/null/1");
  });

  it("isolates ReadingWorkspace, ReadingActionsProvider, and memo(ReadingWorkspaceStage) from PDF locator updates while run() reads fresh locator", async () => {
    const store = createReadingLocator("ws-fire", "mat_fire");
    const { setReadingWorkspace, setReadingMaterial } = await import("@/lib/reading-turn-state");
    setReadingWorkspace("ws-fire");
    setReadingMaterial("mat_fire");
    mocks.locatorStore = store;

    const onConsumerRender = vi.fn();
    function ActionConsumer() {
      const ctx = useReadingActions();
      const entry = ctx?.actions[0];
      useEffect(() => {
        onConsumerRender();
      });
      return entry ? (
        <button type="button" data-testid="run-action-btn" onClick={() => void ctx?.run(entry)}>
          Run action
        </button>
      ) : null;
    }

    await act(async () => {
      render(
        <ReadingActionsProvider materialId="mat_fire" locatorStore={store}>
          <ActionConsumer />
        </ReadingActionsProvider>,
      );
    });

    const runBtn = await screen.findByTestId("run-action-btn");
    const rendersBefore = onConsumerRender.mock.calls.length;
    act(() => {
      store.set(7);
      store.set(14);
    });
    expect(onConsumerRender.mock.calls.length).toBe(rendersBefore);
    expect(mocks.stopSpeaking).toHaveBeenCalledTimes(2);

    fireEvent.click(runBtn);
    await waitFor(() => {
      expect(mocks.runReadingExtension).toHaveBeenCalledWith(
        "mat_fire",
        "fixture_quiz",
        "start",
        expect.objectContaining({ locator: 14 }),
      );
    });

    cleanup();
    mockViewportWidth(1366);
    mocks.locatorStore = store;
    await act(async () => {
      render(<ReadingWorkspacePage />);
    });
    await screen.findByTestId("mock-pdf-doc-view");

    const wsBefore = mocks.workspaceRenderCount;
    const pdfBefore = mocks.readerPaneRenderCount;
    act(() => {
      store.set(3);
      store.set(9);
    });
    expect(mocks.workspaceRenderCount).toBe(wsBefore);
    expect(mocks.readerPaneRenderCount).toBe(pdfBefore);
    expect(screen.getByTestId("mock-source-navigator")).toHaveAttribute("data-locator", "9");
    await act(async () => {
      await Promise.resolve();
    });
  });

  it("suppresses ReadingFocusBar when activePreset is null (exclusive panel mode)", () => {
    mockViewportWidth(1440);
    const baseProps = {
      workspaceId: "ws-p25",
      sessionId: null,
      restorePreset: "reading" as const,
      isDesktopWide: true,
      isMedia: false,
      activeTabMaterial: mocks.workspaceMaterial as never,
      material: null,
      activeLocator: 1,
      linkedSessionIds: [],
      transcript: [],
      transcriptUnavailable: false,
      chaptersOnly: false,
      subtitleEditable: false,
      applySubtitleCueCorrection: vi.fn(),
      onRefresh: vi.fn(async () => undefined),
      documentJump: null,
      openCompare: false,
      onHeadingsChange: vi.fn(),
      onActiveHeadingChange: vi.fn(),
      onLocatorChange: vi.fn(),
      reportViewportLocator: vi.fn(),
      headingJump: null,
      cameFromQuestions: false,
      bookmarks: [],
      onToggleBookmark: vi.fn(),
      onCloseReader: vi.fn(),
      onOpenAddSource: vi.fn(),
      onOpenOutline: vi.fn(),
      onOpenCompanion: vi.fn(),
      onApplyPreset: vi.fn(),
    };

    const { rerender } = render(
      <ReadingWorkspaceStage {...baseProps} activePreset="focus" />,
    );
    expect(document.querySelector('[data-reading-focus-bar="true"]')).not.toBeNull();

    rerender(<ReadingWorkspaceStage {...baseProps} activePreset={null} />);
    expect(document.querySelector('[data-reading-focus-bar="true"]')).toBeNull();
  });

  it.each(["", "ws-math"])("uses content scope '%s' for textbook links, not the reader route", async (scope) => {
    stableSearchParams.set("dt_workspace", scope);
    try {
      render(<ReaderPane expectedMaterialId="mat_p25_1" workspaceId="rw_algebra" onClose={vi.fn()} />);
      fireEvent.click(screen.getByTestId("textbook-kc-bridge-trigger"));
      await waitFor(() => {
        expect(mocks.apiRequest).toHaveBeenCalledWith(
          "get",
          "/api/reading/materials/{material_id}/kc-links",
          expect.objectContaining({ path: { material_id: "mat_p25_1" }, workspaceId: scope }),
        );
      });
    } finally {
      stableSearchParams.delete("dt_workspace");
    }
  });

  it("debounces ReaderPane settledLocator by 350ms on scroll, aligns immediately on explicit jump, and ignores in-flight jump page-1 reports", async () => {
    vi.useFakeTimers();
    const { rerender } = render(
      <ReaderPane
        expectedMaterialId="mat_p25_1"
        onClose={vi.fn()}
      />,
    );

    expect(screen.getByTestId("mock-pdf-doc-view")).toBeInTheDocument();
    expect(screen.queryByTestId("reader-bilingual-toggle")).toBeNull();
    expect(screen.getByTestId("mock-orbit-bar")).toHaveAttribute("data-locator", "1");

    // Rapid scroll 2 -> 3 -> 4 within 350ms keeps settledLocator at 1 until 350ms settles
    act(() => {
      mocks.pdfVisibleLocator?.(2);
      vi.advanceTimersByTime(100);
      mocks.pdfVisibleLocator?.(3);
      vi.advanceTimersByTime(100);
      mocks.pdfVisibleLocator?.(4);
    });
    expect(screen.getByTestId("mock-orbit-bar")).toHaveAttribute("data-locator", "1");

    act(() => {
      vi.advanceTimersByTime(350);
    });
    expect(screen.getByTestId("mock-orbit-bar")).toHaveAttribute("data-locator", "4");

    // Explicit external jump to page 9 aligns settledLocator synchronously and ignores pre-jump page 1 report
    rerender(
      <ReaderPane
        expectedMaterialId="mat_p25_1"
        onClose={vi.fn()}
        externalJump={{ locator: 9, nonce: 1 }}
      />,
    );
    expect(screen.getByTestId("mock-orbit-bar")).toHaveAttribute("data-locator", "9");
    act(() => {
      mocks.pdfVisibleLocator?.(1);
      vi.advanceTimersByTime(400);
    });
    expect(screen.getByTestId("mock-orbit-bar")).toHaveAttribute("data-locator", "9");
  });

  it("hides TextbookEntry in ReadingComposer when material is open while preserving it in StandaloneComposer default", async () => {
    let readingContainer!: HTMLElement;
    let unmountReading!: () => void;
    await act(async () => {
      const view = render(
        <ReadingComposer
          placeholder="Ask"
          selection={null}
          onSent={vi.fn()}
          onRemoveSelection={vi.fn()}
          linkedSessionIds={[]}
          material={mocks.workspaceMaterial as never}
        />,
      );
      readingContainer = view.container;
      unmountReading = view.unmount;
    });
    expect(readingContainer.querySelector("[data-textbook-entry]")).toBeNull();
    unmountReading();

    let defaultContainer!: HTMLElement;
    await act(async () => {
      const view = render(
        <StandaloneComposer
          onSubmit={vi.fn()}
          onCancelStreaming={vi.fn()}
          isStreaming={false}
          hasMessages={false}
        />,
      );
      defaultContainer = view.container;
    });
    expect(defaultContainer.querySelector("[data-textbook-entry]")).not.toBeNull();
  });

  it("keeps the same companion surface when switching between a named region and a modal", async () => {
    const store = createReadingLocator("ws-p25", "mat_p25_1");
    const onClose = vi.fn();
    const renderCompanion = (docked: boolean) => (
      <ReadingActionsProvider materialId="mat_p25_1" locatorStore={store}>
        <ReadingCompanion
          workspaceId="ws-p25"
          routeSessionId={null}
          material={mocks.workspaceMaterial as never}
          activeConversation={null}
          linkedSessionIds={[]}
          activeLocator={1}
          selection={null}
          onClearSelection={vi.fn()}
          onOpenLinker={vi.fn()}
          prefillInputRef={{ current: null }}
          docked={docked}
          onCloseSheet={onClose}
        />
      </ReadingActionsProvider>
    );
    const view = await act(async () => render(renderCompanion(true)));
    const name = i18nInstance.t("Reading companion");
    const panel = screen.getByRole("region", { name });
    expect(panel).not.toHaveAttribute("aria-modal");

    view.rerender(renderCompanion(false));
    expect(screen.getByRole("dialog", { name })).toBe(panel);
    expect(panel.tagName).toBe("DIV");
    expect(panel).toHaveAttribute("aria-modal", "true");
    expect(panel).toHaveFocus();
    fireEvent.keyDown(panel, { key: "Escape" });
    expect(onClose).toHaveBeenCalledOnce();

    view.rerender(renderCompanion(true));
    expect(screen.getByRole("region", { name })).toBe(panel);
    fireEvent.keyDown(panel, { key: "Escape" });
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("gates ReadingCompanion section-end checkpoint behind 12s dwell or earlier-page progression", async () => {
    vi.useFakeTimers();
    const store = createReadingLocator("ws-p25", "mat_p25_1");
    const prefillRef = { current: null };
    const scopeRange = { pageFrom: 1, pageTo: 5 };

    const { rerender } = render(
      <ReadingActionsProvider materialId="mat_p25_1" locatorStore={store}>
        <ReadingCompanion
          workspaceId="ws-p25"
          routeSessionId={null}
          material={mocks.workspaceMaterial as never}
          activeConversation={null}
          linkedSessionIds={[]}
          activeLocator={5}
          selection={null}
          onClearSelection={vi.fn()}
          onOpenLinker={vi.fn()}
          prefillInputRef={prefillRef}
          scopePageRange={scopeRange}
        />
      </ReadingActionsProvider>,
    );
    await act(async () => {
      await Promise.resolve();
    });

    // Direct jump to pageTo (5) does NOT show checkpoint immediately
    expect(screen.queryByTestId("reading-section-end-checkpoint")).toBeNull();
    act(() => {
      vi.advanceTimersByTime(11999);
    });
    expect(screen.queryByTestId("reading-section-end-checkpoint")).toBeNull();

    // At 12000ms dwell it appears
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.getByTestId("reading-section-end-checkpoint")).toBeInTheDocument();

    // Progression from an earlier page in the same section unlocks immediately on reaching pageTo
    rerender(
      <ReadingActionsProvider materialId="mat_p25_1" locatorStore={store}>
        <ReadingCompanion
          workspaceId="ws-p25"
          routeSessionId={null}
          material={mocks.workspaceMaterial as never}
          activeConversation={null}
          linkedSessionIds={[]}
          activeLocator={2}
          selection={null}
          onClearSelection={vi.fn()}
          onOpenLinker={vi.fn()}
          prefillInputRef={prefillRef}
          scopePageRange={{ pageFrom: 1, pageTo: 6 }}
        />
      </ReadingActionsProvider>,
    );
    expect(screen.queryByTestId("reading-section-end-checkpoint")).toBeNull();

    rerender(
      <ReadingActionsProvider materialId="mat_p25_1" locatorStore={store}>
        <ReadingCompanion
          workspaceId="ws-p25"
          routeSessionId={null}
          material={mocks.workspaceMaterial as never}
          activeConversation={null}
          linkedSessionIds={[]}
          activeLocator={6}
          selection={null}
          onClearSelection={vi.fn()}
          onOpenLinker={vi.fn()}
          prefillInputRef={prefillRef}
          scopePageRange={{ pageFrom: 1, pageTo: 6 }}
        />
      </ReadingActionsProvider>,
    );
    expect(screen.getByTestId("reading-section-end-checkpoint")).toBeInTheDocument();
  });

  it("aligns TextbookKcBridgeChip header trigger to h-7", () => {
    render(
      <TextbookKcBridgeChip
        materialId="mat_p25_1"
        currentLocator={3}
        materialTitle="FlashAttention"
      />,
    );
    const trigger = screen.getByTestId("textbook-kc-bridge-trigger");
    expect(trigger.className).toContain("h-7");
    expect(trigger.className).not.toContain("min-h-[44px]");
  });
});
