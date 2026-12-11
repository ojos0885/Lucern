import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const {
  smartExtractQuestionsMock,
  bootstrapCourseClosedLoopMock,
  generateReadingActiveBriefMock,
  startSocraticDrillMock,
} = vi.hoisted(() => ({
  smartExtractQuestionsMock: vi.fn(),
  bootstrapCourseClosedLoopMock: vi.fn(),
  generateReadingActiveBriefMock: vi.fn(),
  startSocraticDrillMock: vi.fn(),
}));

const stableT = (key: string, opts?: Record<string, unknown>) => {
  if (!opts) return key;
  const base = typeof opts.defaultValue === "string" ? opts.defaultValue : key;
  return base.replace(/\{\{(\w+)\}\}/g, (_, k) =>
    opts[k] !== undefined ? String(opts[k]) : `{{${k}}}`,
  );
};
const stableI18n = { language: "en" };

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: stableT,
    i18n: stableI18n,
  }),
}));

vi.mock("framer-motion", async () => {
  const { createElement } = await import("react");
  const motion = new Proxy(
    {},
    {
      get: (_target, tag: string) => (props: Record<string, unknown>) => {
        const clean: Record<string, unknown> = {};
        for (const [k, v] of Object.entries(props)) {
          if (
            ![
              "layoutId",
              "layout",
              "initial",
              "animate",
              "exit",
              "transition",
              "variants",
              "whileHover",
              "whileTap",
              "layoutRoot",
            ].includes(k)
          ) {
            clean[k] = v;
          }
        }
        return createElement(tag, clean);
      },
    },
  );
  return {
    motion,
    m: motion,
    AnimatePresence: ({ children }: { children?: React.ReactNode }) => <>{children}</>,
    useReducedMotion: () => true,
    useAnimationControls: () => ({ start: vi.fn(), set: vi.fn(), stop: vi.fn() }),
  };
});

vi.mock("@/lib/closed-loop-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/closed-loop-api")>();
  return {
    ...actual,
    smartExtractQuestions: smartExtractQuestionsMock,
    bootstrapCourseClosedLoop: bootstrapCourseClosedLoopMock,
    generateReadingActiveBrief: generateReadingActiveBriefMock,
    fetchReadingColdStartStatus: vi.fn().mockResolvedValue({
      material_id: "mat_1",
      status: "settled",
      has_diagnostic: false,
    }),
  };
});

vi.mock("@/lib/practice-api", () => ({
  commitPracticeImport: vi.fn(),
  downloadPracticeTemplate: vi.fn(),
  previewPracticeImport: vi.fn(),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <span>{content}</span>,
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: {
      messages: [],
      isStreaming: false,
      sessionId: "sess_1",
      language: "en",
      activeCapability: "reading",
      selectedBranches: {},
      lastTurnFailed: false,
    },
    submitUserReply: vi.fn(),
    regenerateLastMessage: vi.fn(),
    resendLastMessage: vi.fn(),
    deleteTurn: vi.fn(),
    editMessage: vi.fn(),
    discardFailedSubmission: vi.fn(),
    retryFailedSubmission: vi.fn(),
    switchBranch: vi.fn(),
    loadMessageTrace: vi.fn(),
    releaseMessageTrace: vi.fn(),
  }),
}));

vi.mock("@/hooks/useChatAutoScroll", () => ({
  useChatAutoScroll: () => ({
    containerRef: { current: null },
    endRef: { current: null },
    shouldAutoScrollRef: { current: true },
    handleScroll: vi.fn(),
  }),
}));
vi.mock("@/hooks/useMeasuredHeight", () => ({
  useMeasuredHeight: () => ({ ref: { current: null }, height: 60 }),
}));
vi.mock("@/hooks/useReadingAskHint", () => ({
  useReadingAskHint: () => "",
}));
vi.mock("@/hooks/useResearchOutlineContinuation", () => ({
  useResearchOutlineContinuation: () => vi.fn(),
}));
const stableVideoLearningT = (k: string) => k;
vi.mock("@/hooks/useVideoLearningText", () => ({
  useVideoLearningText: () => stableVideoLearningT,
}));
vi.mock("@/features/pedagogy/transport/socratic-drill-api", () => ({
  startSocraticDrill: startSocraticDrillMock,
  submitDrillAnswer: vi.fn(),
  optInDrillMemory: vi.fn(),
}));
vi.mock("@/components/reading/reading-actions-context", () => ({
  READER_ASK_EVENT: "dt:reader-ask",
  focusReadingComposer: vi.fn(),
  useReadingActions: () => ({ cards: [] }),
}));
vi.mock("@/components/reading/workspace-menu-context", () => ({
  useWorkspaceMenuSection: vi.fn(),
}));
vi.mock("@/components/reading/workspace/ReadingActionCards", () => ({
  ReadingActionCards: () => null,
}));
vi.mock("@/components/reading/workspace/ReadingComposer", () => ({
  ReadingComposer: () => <div data-testid="mock-reading-composer" />,
}));
vi.mock("@/components/chat/home/LazySessionViewerPanel", () => ({
  default: () => null,
}));
vi.mock("@/components/chat/home/ChatViewerBridges", () => ({
  ChatViewerBridges: () => null,
}));
vi.mock("@/components/reading/workspace/WorkspaceChrome", () => ({
  CompanionWelcome: () => <div data-testid="mock-companion-welcome" />,
}));

import { PracticeImport } from "@/components/learning/practice/PracticeImport";
import { OneStopCourseBootstrapModal } from "@/components/learning/OneStopCourseBootstrapModal";
import { LearningWays } from "@/components/learning/LearningWays";
import { LEARNING_SURFACES } from "@/components/learning/surfaces";
import { ReadingCompanion } from "@/components/reading/workspace/ReadingCompanion";

describe("Round 72 Batch 4 (D5 & D6): Full-book TOC spine, paged harvester, 1-2-3 hub & reading checkpoint", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("D5: PracticeImport exposes PDF page window bar and 1-click scans next 20 pages", async () => {
    smartExtractQuestionsMock
      .mockResolvedValueOnce({
        token: "sh_batch1",
        target: "bank",
        source_label: "exam.pdf",
        total: 1,
        total_pages: 45,
        scanned_page_start: 1,
        scanned_page_end: 20,
        has_more_pages: true,
        next_page_start: 21,
        items: [
          {
            item_id: "hv_1",
            question: "Q1 on page 3",
            question_type: "single_choice",
            options: { A: "1", B: "2" },
            correct_answer: "A",
            explanation: "Page 3 explanation",
            tags: ["p.3"],
          },
        ],
      })
      .mockResolvedValueOnce({
        token: "sh_batch2",
        target: "bank",
        source_label: "exam.pdf",
        total: 1,
        total_pages: 45,
        scanned_page_start: 21,
        scanned_page_end: 40,
        has_more_pages: true,
        next_page_start: 41,
        items: [
          {
            item_id: "hv_2",
            question: "Q21 on page 24",
            question_type: "single_choice",
            options: { A: "True", B: "False" },
            correct_answer: "A",
            explanation: "Page 24 explanation",
            tags: ["p.24"],
          },
        ],
      });

    render(
      <PracticeImport
        initialTarget="bank"
        onClose={vi.fn()}
        onImported={vi.fn()}
      />,
    );

    const fileInput = screen.getByTestId("smart-import-file-input") as HTMLInputElement;
    const pdfFile = new File(["%PDF-1.4 fake"], "exam.pdf", { type: "application/pdf" });
    fireEvent.change(fileInput, { target: { files: [pdfFile] } });

    await screen.findByTestId("smart-import-pdf-range-controls");
    fireEvent.click(screen.getByTestId("smart-import-extract-btn"));

    const windowBar = await screen.findByTestId("smart-import-page-window-bar");
    expect(windowBar).toBeInTheDocument();
    expect(screen.getByText("Q1 on page 3")).toBeInTheDocument();

    const scanNextBtn = screen.getByTestId("smart-import-scan-next-btn");
    fireEvent.click(scanNextBtn);

    await waitFor(() =>
      expect(smartExtractQuestionsMock).toHaveBeenLastCalledWith(
        expect.objectContaining({
          page_start: 21,
          page_end: 40,
        }),
      ),
    );
    expect(await screen.findByText("Q21 on page 24")).toBeInTheDocument();
  });

  it("D5: OneStopCourseBootstrapModal displays full-PDF TOC spine badge and chapter jump chips", async () => {
    bootstrapCourseClosedLoopMock.mockResolvedValue({
      path_id: "course_abc",
      course_title: "Linear Algebra",
      material_id: "mat_la",
      reading_href: "/learning/reading/mat_la",
      modules_count: 4,
      objectives_count: 10,
      seeded_questions_count: 3,
      mastery_href: "/learning/mastery/course_abc",
      practice_href: "/learning/practice",
      total_pages: 180,
      toc_source: "pdf_bookmarks",
      chapter_spine: [
        {
          module_id: "mod_1",
          name: "Chapter 1 Vector Spaces",
          page_start: 1,
          page_end: 42,
          kp_count: 3,
          reading_href: "/learning/reading/mat_la?unit=1",
        },
        {
          module_id: "mod_4",
          name: "Chapter 4 Eigenvalues",
          page_start: 120,
          page_end: 180,
          kp_count: 3,
          reading_href: "/learning/reading/mat_la?unit=120",
        },
      ],
    });

    render(<OneStopCourseBootstrapModal open onClose={vi.fn()} />);
    fireEvent.change(screen.getByTestId("bootstrap-course-input"), {
      target: { value: "Linear Algebra" },
    });
    fireEvent.click(screen.getByTestId("bootstrap-submit-btn"));

    expect(await screen.findByTestId("bootstrap-toc-spine-badge")).toBeInTheDocument();
    const spineList = screen.getByTestId("bootstrap-chapter-spine-list");
    expect(spineList).toHaveTextContent("Chapter 1 Vector Spaces");
    expect(spineList).toHaveTextContent("p.120-180");
  });

  it("D6: LEARNING_SURFACES follows 01 Reading -> 02 Mastery -> 03 Practice order with 1-click links", () => {
    expect(LEARNING_SURFACES.map((s) => s.kind)).toEqual([
      "reading",
      "mastery",
      "practice",
    ]);

    render(<LearningWays />);
    const links = screen.getAllByRole("link");
    expect(links.map((el) => el.getAttribute("href"))).toEqual([
      "/learning/reading",
      "/learning/mastery",
      "/learning/practice",
    ]);
    expect(screen.getByTestId("learning-way-step-reading")).toHaveTextContent("01");
    expect(screen.getByTestId("learning-way-step-mastery")).toHaveTextContent("02");
    expect(screen.getByTestId("learning-way-step-practice")).toHaveTextContent("03");
  });

  it("D6: ReadingCompanion shows non-blocking section-end checkpoint on final page and triggers drill drawer", async () => {
    startSocraticDrillMock.mockResolvedValue({
      drill_id: "drill_8",
      material_id: "mat_1",
      track: "textbook",
      page_from: 5,
      page_to: 8,
      total_items: 1,
      current_index: 0,
      status: "active",
      items: [
        {
          item_id: "item_1",
          index: 0,
          locator: 8,
          question: "Which hypothesis of MVT fails if there is a corner at x=0?",
          resolved: false,
          followup_count: 0,
        },
      ],
    });

    const material = {
      material_id: "mat_1",
      title: "Calculus Notes",
      source_kind: "pdf",
      render_mode: "pdf",
      status: "ready",
    } as never;

    const { rerender } = render(
      <ReadingCompanion
        workspaceId=""
        routeSessionId="sess_1"
        material={material}
        activeConversation={null}
        linkedSessionIds={[]}
        activeLocator={6}
        selection={null}
        onClearSelection={vi.fn()}
        onOpenLinker={vi.fn()}
        prefillInputRef={{ current: null }}
        scopePageRange={{ pageFrom: 5, pageTo: 8 }}
      />,
    );

    // Mid-section: no checkpoint banner yet
    expect(screen.queryByTestId("reading-section-end-checkpoint")).toBeNull();

    // Reach end of section (p.8): calm section-end checkpoint banner appears
    rerender(
      <ReadingCompanion
        workspaceId=""
        routeSessionId="sess_1"
        material={material}
        activeConversation={null}
        linkedSessionIds={[]}
        activeLocator={8}
        selection={null}
        onClearSelection={vi.fn()}
        onOpenLinker={vi.fn()}
        prefillInputRef={{ current: null }}
        scopePageRange={{ pageFrom: 5, pageTo: 8 }}
      />,
    );

    expect(screen.getByTestId("reading-section-end-checkpoint")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("reading-section-end-checkpoint-btn"));

    await waitFor(() =>
      expect(startSocraticDrillMock).toHaveBeenCalledWith(
        "mat_1",
        expect.objectContaining({
          page_from: 5,
          page_to: 8,
        }),
        "",
      ),
    );
    expect(await screen.findByTestId("socratic-drill-drawer", {}, { timeout: 5000 })).toBeInTheDocument();
  });
});
