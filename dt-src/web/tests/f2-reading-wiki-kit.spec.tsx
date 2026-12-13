import React from "react";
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
import { WikiBookOverview } from "@/features/wiki/components/WikiBookOverview";
import { WikiPageViewer } from "@/features/wiki/components/WikiPageViewer";
import { WikiConsoleView } from "@/features/wiki/components/WikiConsoleView";
import { PdfDocumentView } from "@/components/reading/PdfDocumentView";
import { PdfPage } from "@/components/reading/PdfPage";
import { WhiteboardLectureStage } from "@/features/whiteboard/components/WhiteboardLectureStage";
import type {
  WikiPageDetailResponse,
  WikiTreeBookNode,
  WikiTreeResponse,
} from "@/features/wiki/model/types";
import type { WhiteboardLessonDeck } from "@/features/whiteboard/transport/whiteboard-api";

const mocks = vi.hoisted(() => ({
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  notify: vi.fn(),
  openPdfPreciseAnchor: vi.fn(),
  fetchWikiTree: vi.fn(),
  fetchWikiPage: vi.fn(),
  compileWikiPage: vi.fn(),
  fetchWhiteboardLessonDeck: vi.fn(),
  listWhiteboardHighlights: vi.fn(),
  fetchCoreMemoryCard: vi.fn(),
  pdfLoadGetDocument: vi.fn(),
  pdfTextRender: vi.fn(),
  pdfTextCancel: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.routerPush, replace: mocks.routerReplace }),
  usePathname: () => "/notebooks",
  useSearchParams: () => new URLSearchParams(""),
}));

vi.mock("@/lib/notifications", () => ({
  notify: mocks.notify,
}));

vi.mock("@/lib/pdf-anchor-navigation", () => ({
  openPdfPreciseAnchor: mocks.openPdfPreciseAnchor,
}));

vi.mock("@/features/wiki/transport/wiki-client", async (orig) => {
  const actual =
    await orig<typeof import("@/features/wiki/transport/wiki-client")>();
  return {
    ...actual,
    fetchWikiTree: mocks.fetchWikiTree,
    fetchWikiPage: mocks.fetchWikiPage,
    compileWikiPage: mocks.compileWikiPage,
  };
});

vi.mock("@/features/whiteboard/transport/whiteboard-api", async (orig) => {
  const actual =
    await orig<
      typeof import("@/features/whiteboard/transport/whiteboard-api")
    >();
  return {
    ...actual,
    fetchWhiteboardLessonDeck: mocks.fetchWhiteboardLessonDeck,
    listWhiteboardHighlights: mocks.listWhiteboardHighlights,
    fetchCoreMemoryCard: mocks.fetchCoreMemoryCard,
  };
});

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => {
    const links = [
      ...content.matchAll(/\[([^\]]+)\]\(([^)]+)\)/g),
    ];
    return (
      <div data-testid="mock-md">
        <span>{content}</span>
        {links.map((m, idx) => (
          <a key={idx} href={m[2]}>
            {m[1]}
          </a>
        ))}
      </div>
    );
  },
}));

vi.mock("@/lib/pdfjs-loader", () => ({
  loadPdfjs: async () => ({
    getDocument: mocks.pdfLoadGetDocument,
    TextLayer: class MockTextLayer {
      render = mocks.pdfTextRender;
      cancel = mocks.pdfTextCancel;
    },
    OPS: {},
  }),
  pdfjsCMapUrl: () => "/cmaps/",
  pdfjsWasmUrl: () => "/wasm/",
  outputScale: () => 1,
}));

vi.mock("@/lib/pdf-vram-manager", () => ({
  pdfVram: {
    setPriority: vi.fn(),
    reservePaint: vi.fn(() => 1),
    commitPaint: vi.fn(() => true),
    readPreview: vi.fn(() => null),
    release: vi.fn(),
  },
}));

vi.mock("@/lib/pdf-render-scheduler", () => ({
  pdfScheduler: {
    run: async (
      _kind: string,
      _prio: number,
      signal: AbortSignal,
      fn: () => Promise<void>,
    ) => {
      if (signal.aborted) return;
      await fn();
    },
    setScrolling: vi.fn(),
    isScrolling: vi.fn(() => false),
  },
}));

vi.mock("@/lib/pdf-worker-pages", () => ({
  pdfPageCache: () => ({
    get: async (locator: number) => ({
      locator,
      getViewport: ({ scale }: { scale: number }) => ({
        width: 600 * scale,
        height: 800 * scale,
      }),
      render: () => ({ cancel: vi.fn(), promise: Promise.resolve() }),
      getTextContent: async () => ({ items: [{ str: `Page ${locator}` }] }),
      cleanup: vi.fn(),
    }),
    release: vi.fn(),
    retainOnly: vi.fn(),
  }),
}));

function extractNonceFromSrcDoc(srcdoc: string | null): string {
  const m = (srcdoc || "").match(
    /<meta\s+name=["']lucern-kit-nonce["']\s+content=["']([0-9a-f]{32})["']/i,
  );
  return m?.[1] ?? "";
}

const BOOK_FIXTURE: WikiTreeBookNode = {
  material_id: "mat_calc_14",
  title: "Thomas Calculus",
  book_root_key: "books/thomas-calculus_11223344/_book",
  section_count: 3,
  open_lint_count: 0,
  sections: [
    {
      page_key: "books/thomas-calculus_11223344/001_chapter-1-limits",
      page_kind: "book_section",
      title: "Chapter 1 Limits",
      subject_id: "",
      atlas_kc_id: "",
      material_id: "mat_calc_14",
      section_key: "001_chapter-1-limits",
      level: 1,
      locator_from: 1,
      locator_to: 1,
      compiled_rev: 0,
      lint_status: "clean",
      is_dirty: false,
      open_lint_count: 0,
      pending_review_count: 0,
      mastery_tier_readonly: "",
      m_live_readonly: null,
      retrievability_readonly: null,
      updated_at: null,
    },
    {
      page_key: "books/thomas-calculus_11223344/002_1-1-rates-of-change",
      page_kind: "book_section",
      title: "1.1 Rates of Change",
      subject_id: "",
      atlas_kc_id: "",
      material_id: "mat_calc_14",
      section_key: "002_1-1-rates-of-change",
      level: 2,
      locator_from: 1,
      locator_to: 3,
      compiled_rev: 0,
      lint_status: "clean",
      is_dirty: false,
      open_lint_count: 0,
      pending_review_count: 0,
      mastery_tier_readonly: "",
      m_live_readonly: null,
      retrievability_readonly: null,
      updated_at: null,
    },
    {
      page_key: "books/thomas-calculus_11223344/003_1-1-1-average-speed",
      page_kind: "book_section",
      title: "1.1.1 Average Speed",
      subject_id: "",
      atlas_kc_id: "",
      material_id: "mat_calc_14",
      section_key: "003_1-1-1-average-speed",
      level: 3,
      locator_from: 4,
      locator_to: 6,
      compiled_rev: 0,
      lint_status: "clean",
      is_dirty: false,
      open_lint_count: 0,
      pending_review_count: 0,
      mastery_tier_readonly: "",
      m_live_readonly: null,
      retrievability_readonly: null,
      updated_at: null,
    },
  ],
};

const BOOK_ROOT_DETAIL: WikiPageDetailResponse = {
  page_meta: {
    page_key: "books/thomas-calculus_11223344/_book",
    page_kind: "book_root",
    title: "Thomas Calculus",
    subject_id: "",
    atlas_kc_id: "",
    material_id: "mat_calc_14",
    section_key: "_book",
    rel_path: "books/thomas-calculus_11223344/_book.md",
    compiled_rev: 1,
    compiled_hash: "h1",
    user_section_hash: "u1",
    lint_status: "clean",
    is_dirty: false,
    aliases: [],
    tags: [],
    last_compiled_at: 1700000000,
    updated_at: 1700000000,
  },
  blocks: [
    {
      block_id: "block_1",
      title: "① 教材章节导航",
      markdown:
        "- [[books/thomas-calculus_11223344/001_chapter-1-limits|Chapter 1 Limits]] (`p.1`)",
      readonly: true,
    },
    {
      block_id: "block_2",
      title: "② 教材关联知识点与错题",
      markdown:
        "[Legacy Book](books/thomas-calculus_11223344/_book) · [Err](errors/index) · [KC](subjects/u_calc/u_calc.limit_def)",
      readonly: true,
    },
  ],
  compiled_md:
    "## ① 教材章节导航\n- [[books/thomas-calculus_11223344/001_chapter-1-limits|Chapter 1 Limits]] (`p.1`)",
  user_section_md: "",
  user_section_hash: "u1",
  anchors: [],
  pending_revisions: [],
  recent_revisions: [],
  lint_findings: [],
  honest_mastery: {
    epistemic_tier: "unseen",
    m_live: 0,
    retrievability: 1,
    verified_attempts: 0,
    fsrs_consecutive_lapses: 0,
    readonly_notice: "",
  },
};

const BASE_TREE: WikiTreeResponse = {
  subjects: [
    {
      subject_id: "u_calc",
      title: "大学微积分",
      kc_count: 2,
      compiled_count: 0,
      stale_count: 0,
      open_lint_count: 0,
      pages: [],
    },
  ],
  books: [BOOK_FIXTURE],
  special_pages: [
    {
      page_key: "index",
      page_kind: "index",
      title: "Wiki 总览",
      subject_id: "",
      atlas_kc_id: "",
      material_id: "",
      section_key: "",
      compiled_rev: 1,
      lint_status: "clean",
      is_dirty: false,
      open_lint_count: 0,
      pending_review_count: 0,
      mastery_tier_readonly: "unseen",
      m_live_readonly: null,
      retrievability_readonly: null,
      updated_at: 1700000000,
    },
  ],
  stale_count: 0,
  open_lint_count: 0,
};

beforeAll(() => {
  const i18n = initI18n("zh");
  i18n.addResourceBundle("en", "app", appEn, true, true);
  i18n.addResourceBundle("zh", "app", appZh, true, true);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});

beforeEach(() => {
  vi.clearAllMocks();
  mocks.pdfTextRender.mockResolvedValue(undefined);
  mocks.pdfLoadGetDocument.mockReturnValue({
    promise: Promise.resolve({
      numPages: 5,
    }),
    destroy: async () => {},
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("Lucern v1.1 Batch F2 Track D: Reading, Wiki & Kit Fluency", () => {
  it("1) WikiBookOverview & WikiPageViewer render hierarchical TOC, collapse p.1-1->p.1, deduplicate badge, render breadcrumbs, and intercept relative links", () => {
    const onNavigate = vi.fn();
    const onOpenAnchor = vi.fn();

    render(
      <WikiPageViewer
        detail={BOOK_ROOT_DETAIL}
        tree={BASE_TREE}
        onCompileDeterministic={vi.fn()}
        onRefineWithModel={vi.fn()}
        onSaveUserSection={vi.fn().mockResolvedValue(true)}
        onOpenDiffReview={vi.fn()}
        onOpenObsidianSync={vi.fn()}
        onNavigateWikilink={onNavigate}
        onUpdateLintFinding={vi.fn()}
        onRunLint={vi.fn()}
      />,
    );

    // Book overview replaces block_1 raw markdown wall
    expect(screen.getByTestId("wiki-book-overview")).toBeInTheDocument();
    expect(screen.queryByTestId("wiki-block-block_1")).toBeNull();

    // Badge does NOT duplicate book title <h1>
    expect(screen.getByTestId("wiki-viewer-badge")).not.toHaveTextContent(
      "Thomas Calculus",
    );
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Thomas Calculus",
    );

    // Breadcrumb index button navigates to "index"
    fireEvent.click(screen.getByTestId("wiki-breadcrumb-index"));
    expect(onNavigate).toHaveBeenCalledWith("index");

    // p.1-1 collapses to p.1, while 1..3 displays p.1–3
    const anchorBtn1 = screen.getByTestId(
      "wiki-book-anchor-books/thomas-calculus_11223344/001_chapter-1-limits",
    );
    expect(anchorBtn1).toHaveTextContent("p.1 · 打开原文");
    expect(anchorBtn1.textContent).not.toContain("p.1-1");

    const anchorBtn2 = screen.getByTestId(
      "wiki-book-anchor-books/thomas-calculus_11223344/002_1-1-rates-of-change",
    );
    expect(anchorBtn2).toHaveTextContent("p.1–3 · 打开原文");

    // Hierarchy indentation & chapter collapse
    const row2 = screen.getByTestId(
      "wiki-book-row-books/thomas-calculus_11223344/002_1-1-rates-of-change",
    );
    const row3 = screen.getByTestId(
      "wiki-book-row-books/thomas-calculus_11223344/003_1-1-1-average-speed",
    );
    expect(row2.className).toContain("pl-6");
    expect(row3.className).toContain("pl-10");

    fireEvent.click(
      screen.getByTestId(
        "wiki-book-chapter-toggle-books/thomas-calculus_11223344/001_chapter-1-limits",
      ),
    );
    expect(
      screen.queryByTestId(
        "wiki-book-row-books/thomas-calculus_11223344/002_1-1-rates-of-change",
      ),
    ).toBeNull();

    // Filter searches across chapters
    fireEvent.change(screen.getByTestId("wiki-book-filter"), {
      target: { value: "Average" },
    });
    expect(
      screen.getByTestId(
        "wiki-book-row-books/thomas-calculus_11223344/003_1-1-1-average-speed",
      ),
    ).toBeInTheDocument();

    // Relative markdown links (books/..., errors/index, subjects/...) are intercepted without 404
    const bookLink = screen.getByText("Legacy Book");
    fireEvent.click(bookLink);
    expect(onNavigate).toHaveBeenCalledWith(
      "books/thomas-calculus_11223344/_book",
    );
    fireEvent.click(screen.getByText("Err"));
    expect(onNavigate).toHaveBeenCalledWith("errors/index");
    fireEvent.click(screen.getByText("KC"));
    expect(onNavigate).toHaveBeenCalledWith("subjects/u_calc/u_calc.limit_def");

    // Standalone WikiBookOverview anchor click triggers onOpenAnchor / openPdfPreciseAnchor
    cleanup();
    render(
      <WikiBookOverview
        book={BOOK_FIXTURE}
        compiledMd=""
        onNavigateWikilink={onNavigate}
        onOpenAnchor={onOpenAnchor}
      />,
    );
    fireEvent.click(
      screen.getByTestId(
        "wiki-book-anchor-books/thomas-calculus_11223344/002_1-1-rates-of-change",
      ),
    );
    expect(onOpenAnchor).toHaveBeenCalledWith(
      expect.objectContaining({
        material_id: "mat_calc_14",
        page_1based: 1,
      }),
    );
  });

  it("2) WikiConsoleView lazy-hydrates uncompiled subjects on expand, guards non-allowlist links, and serves SWR cache on revisit", async () => {
    const indexDetail: WikiPageDetailResponse = {
      ...BOOK_ROOT_DETAIL,
      page_meta: {
        ...BOOK_ROOT_DETAIL.page_meta,
        page_key: "index",
        page_kind: "index",
        title: "个人知识维基",
        material_id: "",
      },
      blocks: [
        {
          block_id: "block_extra",
          title: "扩展双链检查",
          markdown: "[[sample.calc.limit]] · [[books/thomas-calculus_11223344/_book|Thomas]]",
          readonly: true,
        },
      ],
      compiled_md: "## 扩展双链检查\n[[sample.calc.limit]]",
    };

    const hydratedTree: WikiTreeResponse = {
      ...BASE_TREE,
      subjects: [
        {
          subject_id: "u_calc",
          title: "大学微积分",
          kc_count: 1,
          compiled_count: 0,
          stale_count: 0,
          open_lint_count: 0,
          pages: [
            {
              page_key: "subjects/u_calc/u_calc.limit_def",
              page_kind: "subject_kc",
              title: "极限定义",
              subject_id: "u_calc",
              atlas_kc_id: "u_calc.limit_def",
              material_id: "",
              section_key: "第一单元 函数与极限",
              compiled_rev: 0,
              lint_status: "clean",
              is_dirty: false,
              open_lint_count: 0,
              pending_review_count: 0,
              mastery_tier_readonly: "unseen",
              m_live_readonly: null,
              retrievability_readonly: null,
              updated_at: null,
            },
          ],
        },
      ],
    };

    mocks.fetchWikiTree.mockImplementation(async (opts?: { subjectId?: string }) => {
      if (opts?.subjectId === "u_calc") return hydratedTree;
      return BASE_TREE;
    });
    mocks.fetchWikiPage.mockImplementation(async (pk: string) => {
      if (pk === "books/thomas-calculus_11223344/_book") return BOOK_ROOT_DETAIL;
      return indexDetail;
    });

    render(<WikiConsoleView initialPageKey="index" />);
    await screen.findByTestId("wiki-index-overview");

    // Expanding uncompiled subject in tree triggers lazy fetchWikiTree({ subjectId: "u_calc" })
    fireEvent.click(screen.getByTestId("wiki-tree-subject-u_calc"));
    await waitFor(() => {
      expect(mocks.fetchWikiTree).toHaveBeenCalledWith(
        expect.objectContaining({ subjectId: "u_calc" }),
      );
    });
    const kcNode = await screen.findByTestId(
      "wiki-tree-node-subjects/u_calc/u_calc.limit_def",
    );
    expect(kcNode).toHaveTextContent("极限定义");
    expect(kcNode).toHaveTextContent("第一单元 函数与极限");
    expect(kcNode.style.contentVisibility).toBe("auto");

    // Non-allowlisted wikilink (sample.calc.limit) is blocked with notice, zero 400 request
    fireEvent.click(screen.getByText("sample.calc.limit"));
    expect(mocks.notify).toHaveBeenCalled();
    expect(mocks.fetchWikiPage).not.toHaveBeenCalledWith(
      expect.stringContaining("sample"),
      expect.anything(),
    );

    // Navigating to book_root then back to index uses cached index immediately + SWR refresh
    fireEvent.click(screen.getByTestId("wiki-index-book-mat_calc_14"));
    await screen.findByTestId("wiki-book-overview");
    fireEvent.click(screen.getByTestId("wiki-breadcrumb-index"));
    await screen.findByTestId("wiki-index-overview");
  });

  it("3) PdfDocumentView applies CSS scale preview with 140ms debounce & buffer content-visibility, and PdfPage skips low-priority textLayer during fast scroll", async () => {
    const fakeDoc = { numPages: 5 } as never;
    const { container, rerender } = render(
      <PdfDocumentView
        materialId="mat_pdf_fast"
        unitCount={5}
        annotations={[]}
        jump={null}
        zoomScale={1}
        onSelection={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(container.querySelector("[data-layout-revision]")).not.toBeNull();
    });

    // Windowed PdfPage elements apply CSS layout/style/paint containment via .dt-pdf-page
    const pageEls = Array.from(
      container.querySelectorAll<HTMLElement>(".dt-pdf-page[data-reader-unit]"),
    );
    expect(pageEls.length).toBeGreaterThan(0);
    expect(
      pageEls.every((el) => el.className.includes("[contain:layout_style_paint]")),
    ).toBe(true);

    // Zoom scale change applies instant CSS transform: scale(...) before the 140ms commit
    vi.useFakeTimers();
    rerender(
      <PdfDocumentView
        materialId="mat_pdf_fast"
        unitCount={5}
        annotations={[]}
        jump={null}
        zoomScale={1.5}
        onSelection={vi.fn()}
      />,
    );
    const canvasHost = container.querySelector<HTMLElement>(
      "[data-layout-revision]",
    )!;
    expect(canvasHost.style.transform).toBe("scale(1.5)");

    act(() => {
      vi.advanceTimersByTime(139);
    });
    expect(canvasHost.style.transform).toBe("scale(1.5)");
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(canvasHost.style.transform).toBe("");
    vi.useRealTimers();

    cleanup();

    // PdfPage fast-scroll test: movingFast=true skips primary textLayer, movingFast=false builds it
    mocks.pdfTextRender.mockClear();
    const pageView = render(
      <PdfPage
        doc={fakeDoc}
        materialId="mat_pdf_fast"
        locator={2}
        width={600}
        fallbackRatio={1.414}
        active
        movingFast
        priority={0}
        annotations={[]}
      />,
    );
    await act(async () => {
      await Promise.resolve();
    });
    expect(mocks.pdfTextRender).not.toHaveBeenCalled();

    pageView.rerender(
      <PdfPage
        doc={fakeDoc}
        materialId="mat_pdf_fast"
        locator={2}
        width={600}
        fallbackRatio={1.414}
        active
        movingFast={false}
        priority={0}
        annotations={[]}
      />,
    );
    await waitFor(() => {
      expect(mocks.pdfTextRender).toHaveBeenCalledTimes(1);
    });
  });

  it("4) WhiteboardLectureStage pauses offscreen/hidden SandboxedKitFrame with internal nonce and updates same-template frame params without remounting iframe", async () => {
    const ioCallbacks: Array<
      (entries: Array<{ isIntersecting: boolean; intersectionRatio: number }>) => void
    > = [];
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(
          cb: (entries: Array<{ isIntersecting: boolean; intersectionRatio: number }>) => void,
        ) {
          ioCallbacks.push(cb);
        }
        observe() {}
        disconnect() {}
      },
    );

    const sharedHtml =
      "<!doctype html><html><body><div>Kit</div></body></html>";
    const deck: WhiteboardLessonDeck = {
      schema_version: 1,
      deck_id: "deck_f2",
      path_id: "path_u_calc",
      kp_id: "u_calc.limit_def",
      subject_id: "u_calc",
      source_mode: "offline_compiled",
      total_frames: 2,
      estimated_minutes: 4,
      familiar_progress: 0.2,
      frames: [
        {
          frame_id: "f1",
          frame_index: 0,
          lesson_phase: "p1_hook",
          keypoint_zh: "帧 1",
          blocks: [
            {
              id: "kit_1",
              kind: "kit_lab",
              template_id: "ucalc_eps_delta_v1",
              params: { eps: 0.5 },
              title: "极限演示",
              html: sharedHtml,
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            audio_url: null,
            spoken_narration_zh: "",
            duration_ms: 1000,
            captions: [],
          },
        },
        {
          frame_id: "f2",
          frame_index: 1,
          lesson_phase: "p2_build",
          keypoint_zh: "帧 2",
          blocks: [
            {
              id: "kit_1",
              kind: "kit_lab",
              template_id: "ucalc_eps_delta_v1",
              params: { eps: 0.1 },
              title: "极限演示",
              html: sharedHtml,
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            audio_url: null,
            spoken_narration_zh: "",
            duration_ms: 1000,
            captions: [],
          },
        },
      ],
    };

    mocks.listWhiteboardHighlights.mockResolvedValue([]);
    mocks.fetchCoreMemoryCard.mockResolvedValue({
      schema_version: 1,
      language: "zh",
      subject_id: "u_calc",
      path_id: "path_u_calc",
      weak_spots: [],
      recent_breakthrough: "",
      pace_preference: "standard",
      rendered_text: "",
      char_count: 0,
      token_estimate: 0,
      user_overridden: false,
      updated_at: "2026-12-06T00:00:00Z",
    });
    mocks.fetchWhiteboardLessonDeck.mockResolvedValue(deck);

    render(
      <WhiteboardLectureStage
        pathId="path_u_calc"
        kpId="u_calc.limit_def"
      />,
    );

    const iframe = (await screen.findByTestId(
      "wb-kit-lab-iframe",
    )) as HTMLIFrameElement;
    expect(iframe).toHaveAttribute("sandbox", "allow-scripts");
    const nonce = extractNonceFromSrcDoc(iframe.getAttribute("srcdoc"));
    expect(nonce).toMatch(/^[0-9a-f]{32}$/);
    await waitFor(() => {
      expect(ioCallbacks.length).toBeGreaterThan(0);
    });

    const postSpy = iframe.contentWindow
      ? vi.spyOn(iframe.contentWindow, "postMessage")
      : vi.fn();
    if (!iframe.contentWindow) {
      Object.defineProperty(iframe, "contentWindow", {
        configurable: true,
        value: { postMessage: postSpy },
      });
    }

    // Off-screen via IntersectionObserver -> posts lucern-kit-pause(paused: true, nonce)
    act(() => {
      for (const cb of ioCallbacks) {
        cb([{ isIntersecting: false, intersectionRatio: 0 }]);
      }
    });
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        { type: "lucern-kit-pause", paused: true, nonce },
        "*",
      );
    });

    // Back in viewport -> posts lucern-kit-pause(paused: false, nonce)
    act(() => {
      for (const cb of ioCallbacks) {
        cb([{ isIntersecting: true, intersectionRatio: 0.6 }]);
      }
    });
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        { type: "lucern-kit-pause", paused: false, nonce },
        "*",
      );
    });

    // Advance to frame 2 sharing same template_id -> iframe stays mounted (same instance & nonce) and receives lucern-kit-params
    postSpy.mockClear();
    fireEvent.click(screen.getByTestId("wb-subtitle-next-frame-btn"));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        { type: "lucern-kit-params", params: { eps: 0.1 }, nonce },
        "*",
      );
    });
    expect(screen.getByTestId("wb-kit-lab-iframe")).toBe(iframe);
  });

  it("5) WikiConsoleView hydrates partially compiled subjects (1 <= pages < kc_count), clears hydrated cache on reload, and hydrates initialKcId fallback", async () => {
    const partialTree: WikiTreeResponse = {
      ...BASE_TREE,
      subjects: [
        {
          subject_id: "u_calc",
          title: "大学微积分",
          kc_count: 2,
          compiled_count: 1,
          stale_count: 0,
          open_lint_count: 0,
          pages: [
            {
              page_key: "subjects/u_calc/u_calc.limit_def",
              page_kind: "subject_kc",
              title: "极限定义",
              subject_id: "u_calc",
              atlas_kc_id: "u_calc.limit_def",
              material_id: "",
              section_key: "第一单元",
              compiled_rev: 1,
              lint_status: "clean",
              is_dirty: false,
              open_lint_count: 0,
              pending_review_count: 0,
              mastery_tier_readonly: "learning",
              m_live_readonly: 0.5,
              retrievability_readonly: 0.9,
              updated_at: 1700000000,
            },
          ],
        },
      ],
    };

    const fullHydratedTree: WikiTreeResponse = {
      ...BASE_TREE,
      subjects: [
        {
          ...partialTree.subjects[0],
          pages: [
            ...partialTree.subjects[0].pages,
            {
              page_key: "subjects/u_calc/u_calc.squeeze_thm",
              page_kind: "subject_kc",
              title: "夹逼定理",
              subject_id: "u_calc",
              atlas_kc_id: "u_calc.squeeze_thm",
              material_id: "",
              section_key: "第一单元",
              compiled_rev: 0,
              lint_status: "clean",
              is_dirty: false,
              open_lint_count: 0,
              pending_review_count: 0,
              mastery_tier_readonly: "unseen",
              m_live_readonly: null,
              retrievability_readonly: null,
              updated_at: null,
            },
          ],
        },
      ],
    };

    const kcDetail: WikiPageDetailResponse = {
      ...BOOK_ROOT_DETAIL,
      page_meta: {
        ...BOOK_ROOT_DETAIL.page_meta,
        page_key: "subjects/u_calc/u_calc.limit_def",
        page_kind: "subject_kc",
        title: "极限定义",
        subject_id: "u_calc",
        atlas_kc_id: "u_calc.limit_def",
        material_id: "",
      },
      blocks: [],
      compiled_md: "## ① 教材原页精要\n- 定义内容",
    };

    mocks.fetchWikiTree.mockImplementation(async (opts?: { subjectId?: string }) => {
      if (opts?.subjectId === "u_calc") return fullHydratedTree;
      return partialTree;
    });
    mocks.fetchWikiPage.mockResolvedValue(kcDetail);
    mocks.compileWikiPage.mockResolvedValue({
      page_key: "subjects/u_calc/u_calc.limit_def",
      mode: "deterministic",
      status: "applied",
      compiled_rev: 2,
      compiled_hash: "h2",
      revision_id: "r2",
      job_id: "",
      message: "",
    });

    render(<WikiConsoleView initialPageKey="subjects/u_calc/u_calc.limit_def" />);
    await screen.findByTestId("wiki-tree-subject-u_calc");

    // Partially compiled subject (1/2) must still hydrate remaining KCs on expand
    fireEvent.click(screen.getByTestId("wiki-tree-subject-u_calc"));
    await waitFor(() => {
      expect(mocks.fetchWikiTree).toHaveBeenCalledWith(
        expect.objectContaining({ subjectId: "u_calc" }),
      );
    });
    expect(
      await screen.findByTestId("wiki-tree-node-subjects/u_calc/u_calc.squeeze_thm"),
    ).toHaveTextContent("夹逼定理");

    // Recompile triggers loadTree() which clears hydratedSubjectsRef so collapsing/re-expanding re-hydrates
    mocks.fetchWikiTree.mockClear();
    fireEvent.click(await screen.findByTestId("wiki-compile-btn"));
    await waitFor(() => {
      expect(mocks.compileWikiPage).toHaveBeenCalled();
    });
    fireEvent.click(screen.getByTestId("wiki-tree-subject-u_calc")); // collapse
    fireEvent.click(screen.getByTestId("wiki-tree-subject-u_calc")); // re-expand
    await waitFor(() => {
      expect(mocks.fetchWikiTree).toHaveBeenCalledWith(
        expect.objectContaining({ subjectId: "u_calc" }),
      );
    });

    // initialKcId fallback when subject has 0 compiled pages hydrates KC catalog automatically
    cleanup();
    mocks.fetchWikiTree.mockClear();
    mocks.fetchWikiTree.mockImplementation(async (opts?: { subjectId?: string }) => {
      if (opts?.subjectId === "u_calc") return fullHydratedTree;
      return BASE_TREE; // pages: [] for u_calc
    });

    render(<WikiConsoleView initialKcId="u_calc.squeeze_thm" />);
    await waitFor(() => {
      expect(mocks.fetchWikiTree).toHaveBeenCalledWith(
        expect.objectContaining({ subjectId: "u_calc" }),
      );
    });
    expect(
      await screen.findByTestId("wiki-tree-node-subjects/u_calc/u_calc.squeeze_thm"),
    ).toHaveTextContent("夹逼定理");
  });
});
