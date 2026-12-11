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
import {
  clampFallbackQuote,
  normalizeBboxTo01,
  normalizeBboxTo1000,
  normalizeWorkspaceId,
  parseAnchorFragment,
  serializeAnchorFragment,
  type PdfPreciseAnchor,
} from "@/shared/reading/pdf-precise-anchor";
import { openPdfPreciseAnchor } from "@/lib/pdf-anchor-navigation";
import { takeReaderTarget } from "@/lib/reader-target";
import { computeTargetScrollTop } from "@/components/reading/PdfDocumentView";
import { WikiConsoleView } from "@/features/wiki/components/WikiConsoleView";
import NotebookPage from "@/app/(utility)/notebooks/NotebooksRoute";
import { TextbookKcBridgeChip } from "@/components/reading/TextbookKcBridgeChip";
import { ThreeColPrerequisiteTree } from "@/features/pedagogy/components/ThreeColPrerequisiteTree";
import type {
  WikiPageDetailResponse,
  WikiTreeResponse,
} from "@/features/wiki/model/types";
import type { KnowledgeMapResponse } from "@/features/pedagogy/transport/knowledge-map-api";

const mocks = vi.hoisted(() => ({
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  searchParams: "",
  routeParams: {} as Record<string, string | undefined>,
  fetchWikiTree: vi.fn(),
  fetchWikiPage: vi.fn(),
  compileWikiPage: vi.fn(),
  updateWikiUserSection: vi.fn(),
  runWikiLint: vi.fn(),
  updateWikiLintFinding: vi.fn(),
  listTextbookKcLinks: vi.fn(),
  fetchStemSubjectOutline: vi.fn(),
  fetchClassroomOutcomes: vi.fn(),
  fetchUnitEnrichment: vi.fn(),
  fetchBridgeEnrichment: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.routerPush, replace: mocks.routerReplace }),
  usePathname: () => "/notebooks",
  useSearchParams: () => new URLSearchParams(mocks.searchParams),
  useParams: () => mocks.routeParams,
}));

vi.mock("@/features/wiki/transport/wiki-client", async (orig) => {
  const actual =
    await orig<typeof import("@/features/wiki/transport/wiki-client")>();
  return {
    ...actual,
    fetchWikiTree: mocks.fetchWikiTree,
    fetchWikiPage: mocks.fetchWikiPage,
    compileWikiPage: mocks.compileWikiPage,
    updateWikiUserSection: mocks.updateWikiUserSection,
    runWikiLint: mocks.runWikiLint,
    updateWikiLintFinding: mocks.updateWikiLintFinding,
  };
});

vi.mock("@/lib/learning-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    listTextbookKcLinks: mocks.listTextbookKcLinks,
  };
});

vi.mock("@/features/pedagogy/transport/stem-atlas-api", async (orig) => {
  const actual =
    await orig<typeof import("@/features/pedagogy/transport/stem-atlas-api")>();
  return {
    ...actual,
    fetchStemSubjectOutline: mocks.fetchStemSubjectOutline,
  };
});

vi.mock("@/features/pedagogy/transport/knowledge-map-api", async (orig) => {
  const actual =
    await orig<
      typeof import("@/features/pedagogy/transport/knowledge-map-api")
    >();
  return {
    ...actual,
    fetchClassroomOutcomes: mocks.fetchClassroomOutcomes,
  };
});

vi.mock("@/features/whiteboard/transport/enrichment-api", async (orig) => {
  const actual =
    await orig<
      typeof import("@/features/whiteboard/transport/enrichment-api")
    >();
  return {
    ...actual,
    fetchUnitEnrichment: mocks.fetchUnitEnrichment,
    fetchBridgeEnrichment: mocks.fetchBridgeEnrichment,
  };
});

vi.mock("@/components/notebook/useNotebookLibrary", () => ({
  useNotebookLibrary: () => ({
    notebooks: [
      {
        id: "nb-1",
        name: "Clips",
        description: "",
        color: "#6b5b95",
        record_count: 0,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      },
    ],
    selectedId: "nb-1",
    selected: {
      id: "nb-1",
      name: "Clips",
      description: "",
      color: "#6b5b95",
      record_count: 0,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      records: [],
    },
    loading: false,
    detailLoading: false,
    error: null,
    detailError: null,
    select: vi.fn(),
    reload: vi.fn(),
    create: vi.fn(),
    rename: vi.fn(),
    remove: vi.fn(),
    removeRecord: vi.fn(),
    moveRecord: vi.fn(),
  }),
}));

const SAMPLE_TREE: WikiTreeResponse = {
  subjects: [
    {
      subject_id: "u_calc",
      title: "微积分",
      kc_count: 1,
      compiled_count: 1,
      stale_count: 0,
      open_lint_count: 0,
      pages: [
        {
          page_key: "subjects/u_calc/u_calc.limit_def",
          page_kind: "subject_kc",
          title: "极限定义 $\\lim_{x \\to a} f(x) = L$",
          subject_id: "u_calc",
          atlas_kc_id: "u_calc.limit_def",
          material_id: "",
          section_key: "",
          compiled_rev: 2,
          lint_status: "clean",
          is_dirty: false,
          open_lint_count: 0,
          pending_review_count: 0,
          mastery_tier_readonly: "learning",
          m_live_readonly: 0.55,
          retrievability_readonly: 0.92,
          updated_at: 1700000000,
        },
      ],
    },
  ],
  books: [],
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

const SAMPLE_DETAIL: WikiPageDetailResponse = {
  page_meta: {
    page_key: "subjects/u_calc/u_calc.limit_def",
    page_kind: "subject_kc",
    title: "极限定义 $\\lim_{x \\to a} f(x) = L$",
    subject_id: "u_calc",
    atlas_kc_id: "u_calc.limit_def",
    material_id: "mat_calc_1",
    section_key: "",
    rel_path: "subjects/u_calc/u_calc.limit_def.md",
    compiled_rev: 2,
    compiled_hash: "abc123",
    user_section_hash: "u123",
    lint_status: "clean",
    is_dirty: false,
    aliases: [],
    tags: ["u_calc"],
    last_compiled_at: 1700000000,
    updated_at: 1700000000,
  },
  blocks: [
    {
      block_id: "block_1",
      title: "① 教材原页精要",
      markdown:
        "对于任意 $\\varepsilon > 0$，存在 $\\delta > 0$ 使得 $|f(x)-L|<\\varepsilon$。",
      readonly: true,
    },
  ],
  compiled_md:
    "## ① 教材原页精要\n对于任意 $\\varepsilon > 0$，存在 $\\delta > 0$。",
  user_section_md: "我的直觉：夹逼定理保证极限存在。",
  user_section_hash: "u123",
  anchors: [],
  pending_revisions: [],
  recent_revisions: [],
  lint_findings: [],
  honest_mastery: {
    epistemic_tier: "learning",
    m_live: 0.55,
    retrievability: 0.92,
    verified_attempts: 2,
    fsrs_consecutive_lapses: 0,
    readonly_notice:
      "Read-only view: browsing or editing notes does not change verified mastery or spaced review.",
  },
};

beforeAll(() => {
  const i18n = initI18n("en");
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
  mocks.searchParams = "";
  mocks.routeParams = {};
  window.localStorage.clear();
  window.sessionStorage.clear();
  mocks.fetchWikiTree.mockResolvedValue(SAMPLE_TREE);
  mocks.fetchWikiPage.mockResolvedValue(SAMPLE_DETAIL);
  mocks.fetchClassroomOutcomes.mockResolvedValue([
    {
      id: "out-1",
      kind: "note",
      title: "Highlight 1",
      body: "Body $x^2$",
      material_id: "mat-1",
      locator: 1,
      created_at: 1700000000,
      metadata: {},
    },
  ]);
  mocks.fetchUnitEnrichment.mockResolvedValue({
    unit_id: "u1",
    unit_boss_problems: [],
    source_slice_refs: [],
  });
});

afterEach(() => {
  cleanup();
});

describe("Lucern v1.1 Batch W1: PdfPreciseAnchor, upper_third scroll & Wiki UI", () => {
  it("1) pdf-precise-anchor.ts normalizes bboxes, clamps fallback_quote <= 200, normalizes 'default' -> '', and supports reading_workspace_id alias", () => {
    expect(normalizeWorkspaceId("default")).toBe("");
    expect(normalizeWorkspaceId("")).toBe("");
    expect(normalizeWorkspaceId("ws_math")).toBe("ws_math");

    expect(normalizeBboxTo1000([0.1, 0.2, 0.8, 0.6])).toEqual([
      100, 200, 800, 600,
    ]);
    expect(normalizeBboxTo01([800, 600, 100, 200])).toEqual([
      0.1, 0.2, 0.8, 0.6,
    ]);
    expect(normalizeBboxTo1000([0.2, 0.2, 0.2, 0.5])).toBeNull();

    const longQuote = "Q".repeat(260);
    expect(clampFallbackQuote(longQuote).length).toBe(200);

    // Raw token carrying legacy/read-only alias reading_workspace_id: "default" and >200 quote
    const legacyPayload = {
      schema_version: 1,
      reading_workspace_id: "default",
      reading_collection_id: "col_calc",
      material_id: "mat_1",
      sha256: "abcdef1234567890",
      page_1based: 7,
      bbox_norm: [0.15, 0.5, 0.75, 0.65],
      quote_hash: "deadbeef12345678",
      fallback_quote: longQuote,
      source_kind: "mineru_middle",
    };
    const token = Buffer.from(JSON.stringify(legacyPayload), "utf8").toString(
      "base64url",
    );
    const parsed = parseAnchorFragment(`[p.7](#dt-anchor=${token})`);
    expect(parsed).not.toBeNull();
    expect(parsed!.content_workspace_id).toBe("");
    expect(parsed!.fallback_quote.length).toBe(200);
    expect(parsed!.bbox_norm).toEqual([0.15, 0.5, 0.75, 0.65]);

    const reserialized = serializeAnchorFragment(parsed!);
    expect(reserialized).toMatch(/^\[p\.7\]\(#dt-anchor=[A-Za-z0-9_-]+\)$/);
    const reparsed = parseAnchorFragment(reserialized);
    expect(reparsed?.content_workspace_id).toBe("");

    // openPdfPreciseAnchor preserves workspace & writes upper_third + preferBbox ReaderTarget
    const pushed: string[] = [];
    const anchor: PdfPreciseAnchor = {
      schema_version: 1,
      content_workspace_id: "default",
      reading_collection_id: "col_calc",
      material_id: "mat_1",
      sha256: "abcdef",
      page_1based: 7,
      bbox_norm: [0.1, 0.4, 0.8, 0.55],
      quote_hash: "1234",
      fallback_quote: longQuote,
      source_kind: "mineru_middle",
    };
    const targetUrl = openPdfPreciseAnchor(anchor, (p) => pushed.push(p));
    expect(targetUrl).not.toContain("dt_workspace=default");
    expect(targetUrl).toContain("/learning/reading/col_calc");
    expect(pushed[0]).toBe(targetUrl);

    const parked = takeReaderTarget(Date.now(), "col_calc");
    expect(parked).not.toBeNull();
    expect(parked!.scrollAlign).toBe("upper_third");
    expect(parked!.preferBbox).toBe(true);
    expect(parked!.bboxSpace).toBe("normalised");
    expect(parked!.bbox).toEqual([100, 400, 800, 550]);
    expect(parked!.quote?.length).toBe(200);
  });

  it("2) computeTargetScrollTop aligns bbox y0 to upper_third identically on scrollToLocator and acknowledgeDestination", () => {
    const root = document.createElement("div");
    Object.defineProperty(root, "clientHeight", { value: 900 });
    Object.defineProperty(root, "scrollHeight", { value: 4000 });
    Object.defineProperty(root, "scrollTop", { value: 100, writable: true });
    root.getBoundingClientRect = () =>
      ({
        top: 50,
        left: 0,
        bottom: 950,
        right: 800,
        width: 800,
        height: 900,
        x: 0,
        y: 50,
        toJSON: () => ({}),
      }) as DOMRect;

    const pageEl = document.createElement("div");
    const boxEl = document.createElement("div");
    boxEl.setAttribute("data-reader-page-box", "");
    pageEl.appendChild(boxEl);

    pageEl.getBoundingClientRect = () =>
      ({
        top: 1200,
        left: 0,
        bottom: 2200,
        right: 700,
        width: 700,
        height: 1000,
        x: 0,
        y: 1200,
        toJSON: () => ({}),
      }) as DOMRect;
    boxEl.getBoundingClientRect = () =>
      ({
        top: 1200,
        left: 0,
        bottom: 2200,
        right: 700,
        width: 700,
        height: 1000,
        x: 0,
        y: 1200,
        toJSON: () => ({}),
      }) as DOMRect;

    // y0 = 0.5 -> targetInBox = (1200 - 50) + 100 + 0.5 * 1000 = 1750; upper_third = 1750 - 300 = 1450
    const firstPass = computeTargetScrollTop(
      root,
      pageEl,
      [0.1, 0.5, 0.8, 0.6],
      "upper_third",
    );
    expect(firstPass).toBe(1450);

    // Simulate viewport having scrolled to firstPass: rect shifts by -(1450 - 100) = -1350
    root.scrollTop = firstPass;
    boxEl.getBoundingClientRect = () =>
      ({
        top: -150,
        left: 0,
        bottom: 850,
        right: 700,
        width: 700,
        height: 1000,
        x: 0,
        y: -150,
        toJSON: () => ({}),
      }) as DOMRect;
    const secondPass = computeTargetScrollTop(
      root,
      pageEl,
      [0.1, 0.5, 0.8, 0.6],
      "upper_third",
    );
    expect(Math.abs(secondPass - firstPass)).toBeLessThanOrEqual(4);
  });

  it("3) WikiConsoleView renders KaTeX with zero raw '$' and enforces <= 68ch warm-paper prose container", async () => {
    const { container } = render(
      <WikiConsoleView initialPageKey="subjects/u_calc/u_calc.limit_def" />,
    );
    const viewer = await screen.findByTestId("wiki-page-viewer");
    expect(viewer.className).toContain("max-w-[68ch]");
    expect(screen.getByTestId("wiki-mastery-strip")).toBeInTheDocument();
    expect(screen.getByTestId("wiki-viewer-badge")).toHaveTextContent("微积分");
    expect(viewer.textContent).not.toContain("subjects/u_calc/u_calc.limit_def");
    await waitFor(() => {
      expect(container.querySelectorAll(".katex").length).toBeGreaterThan(0);
    });
    expect(viewer.textContent).not.toContain("$\\varepsilon");
    expect(viewer.textContent).not.toContain("$\\lim");
    expect(viewer.textContent).not.toMatch(/\b(?:KST|BKT|FSRS|L0|L1|L2)\b/);
  });

  it("7) WikiConsoleView renders structured index overview without mastery bar or raw 'index' key, splits PDF/Video catalog, and shows Pending for kc_count===0", async () => {
    const indexTree: WikiTreeResponse = {
      subjects: [
        {
          subject_id: "j_math",
          title: "初中数学",
          kc_count: 10,
          compiled_count: 2,
          stale_count: 1,
          open_lint_count: 0,
          pages: [],
        },
        {
          subject_id: "h_phys",
          title: "高中物理",
          kc_count: 0,
          compiled_count: 0,
          stale_count: 0,
          open_lint_count: 0,
          pages: [],
        },
      ],
      books: [
        {
          material_id: "mat_pdf_1",
          title: "Thomas_Calculus_14th.pdf",
          book_root_key: "books/thomas_mat_pdf_1/_book",
          section_count: 12,
          open_lint_count: 0,
          sections: [],
        },
        {
          material_id: "bili_vid_1",
          title: "MIT 18.06 Linear Algebra Lecture 1",
          book_root_key: "books/mit1806_bili_vid_1/_book",
          section_count: 8,
          open_lint_count: 0,
          sections: [],
        },
      ],
      special_pages: [
        {
          page_key: "index",
          page_kind: "index",
          title: "个人知识维基",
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
      stale_count: 1,
      open_lint_count: 0,
    };
    const indexDetail: WikiPageDetailResponse = {
      ...SAMPLE_DETAIL,
      page_meta: {
        ...SAMPLE_DETAIL.page_meta,
        page_key: "index",
        page_kind: "index",
        title: "个人知识维基",
        subject_id: "",
        atlas_kc_id: "",
        material_id: "",
      },
      blocks: [
        {
          block_id: "block_1",
          title: "① 学科知识图谱总览",
          markdown: "- **初中数学** · 已编译 2 页",
          readonly: true,
        },
        {
          block_id: "block_2",
          title: "② 教材目录树",
          markdown:
            "- [[books/thomas_mat_pdf_1/_book|Thomas_Calculus_14th.pdf]] (`424 页`)\n- [[books/mit1806_bili_vid_1/_book|MIT 18.06 Linear Algebra Lecture 1]] (`171 片段`)",
          readonly: true,
        },
        {
          block_id: "block_3",
          title: "③ 反向记忆 Lint 与错题目录",
          markdown: "## ③ 反向记忆 Lint 与错题目录\n- 错题索引目录：[[errors/index]]",
          readonly: true,
        },
      ],
      compiled_md:
        "## ① 学科知识图谱总览\n## ② 教材目录树\n- [[books/thomas_mat_pdf_1/_book|Thomas_Calculus_14th.pdf]] (`424 页`)\n- [[books/mit1806_bili_vid_1/_book|MIT 18.06 Linear Algebra Lecture 1]] (`171 片段`)\n## ③ 反向记忆 Lint 与错题目录\n- 错题索引目录：[[errors/index]]",
    };

    mocks.fetchWikiTree.mockResolvedValue(indexTree);
    mocks.fetchWikiPage.mockResolvedValue(indexDetail);

    render(<WikiConsoleView initialPageKey="index" />);
    const overview = await screen.findByTestId("wiki-index-overview");
    expect(overview).toBeInTheDocument();

    // Mastery strip hidden on index; badge shows Overview ("Overview" in en) instead of raw "index"
    expect(screen.queryByTestId("wiki-mastery-strip")).toBeNull();
    expect(screen.getByTestId("wiki-viewer-badge")).toHaveTextContent(
      appEn["v1_1_wiki.index.badgeTitle"],
    );

    // Tree sidebar shows Pending instead of "0/0" for kc_count === 0
    const physTreeBtn = screen.getByTestId("wiki-tree-subject-h_phys");
    expect(physTreeBtn).toHaveTextContent(appEn["v1_1_wiki.tree.pendingCompile"]);
    expect(physTreeBtn.textContent).not.toContain("0/0");

    // Stage-grouped subjects & split PDF / Video sections + filter
    expect(screen.getByTestId("wiki-index-subject-j_math")).toHaveTextContent("2/10");
    expect(screen.getByTestId("wiki-index-book-mat_pdf_1")).toHaveTextContent("424 pages");
    expect(screen.getByTestId("wiki-index-book-bili_vid_1")).toHaveTextContent("171 segments");

    // Filter narrows book list
    fireEvent.change(screen.getByTestId("wiki-index-books-filter"), {
      target: { value: "MIT" },
    });
    expect(screen.queryByTestId("wiki-index-book-mat_pdf_1")).toBeNull();
    expect(screen.getByTestId("wiki-index-book-bili_vid_1")).toBeInTheDocument();

    // Clicking a book row navigates to its _book page_key
    fireEvent.click(screen.getByTestId("wiki-index-book-bili_vid_1"));
    await waitFor(() => {
      expect(mocks.fetchWikiPage).toHaveBeenCalledWith(
        "books/mit1806_bili_vid_1/_book",
        expect.anything(),
      );
    });
    await act(async () => {
      await Promise.resolve();
    });

    // Overview replaces raw block_3/block_4 with structured Health & Mistake Archive card
    expect(screen.queryByTestId("wiki-block-block_3")).toBeNull();
    const healthSection = screen.getByTestId("wiki-index-health-section");
    expect(healthSection).toBeInTheDocument();
    expect(screen.getByTestId("wiki-index-open-mistakes-btn")).toBeInTheDocument();
    expect(screen.getByTestId("wiki-index-run-lint-btn")).toBeInTheDocument();
  });

  it("4) NotebooksRoute renders 4 tabs defaulting to 'wiki', and maps ?tab=highlights -> 'cheatsheets'", async () => {
    render(<NotebookPage />);
    expect(await screen.findByTestId("notebooks-tab-wiki")).toBeInTheDocument();
    expect(screen.getByTestId("notebooks-tab-highlights")).toBeInTheDocument();
    expect(screen.getByTestId("notebooks-tab-mistakes")).toBeInTheDocument();
    expect(screen.getByTestId("notebooks-tab-notebooks")).toBeInTheDocument();
    expect(screen.getByTestId("notebooks-tab-wiki")).toHaveAttribute(
      "aria-checked",
      "true",
    );
    await screen.findByTestId("wiki-page-viewer");

    cleanup();
    mocks.searchParams = "tab=highlights";
    render(<NotebookPage />);
    expect(
      await screen.findByTestId("notebooks-highlights-panel"),
    ).toBeInTheDocument();
    expect(
      await screen.findByTestId("notebooks-highlight-card-out-1"),
    ).toBeInTheDocument();
  });

  it("5) TextbookKcBridgeChip exposes Open Wiki Page button and navigates to /notebooks?tab=wiki&kc=...", async () => {
    mocks.listTextbookKcLinks.mockResolvedValue([
      {
        link_id: "tkc_1",
        material_id: "mat_calc_1",
        subject_id: "u_calc",
        unit_id: "u1",
        atlas_kc_id: "u_calc.limit_def",
        kc_name_zh: "极限定义",
        locator_from: 5,
        locator_to: 5,
        label: "p.5",
        path_id: "",
        created_at: 1700000000,
        fsrs_polluted: false,
      },
    ]);
    mocks.fetchStemSubjectOutline.mockResolvedValue({
      subject_id: "u_calc",
      units: [],
    });

    render(
      <TextbookKcBridgeChip
        materialId="mat_calc_1"
        currentLocator={5}
        workspaceId=""
      />,
    );
    fireEvent.click(screen.getByTestId("textbook-kc-bridge-trigger"));
    const openWikiBtn = await screen.findByTestId("bridge-open-wiki-tkc_1");
    expect(openWikiBtn).toBeInTheDocument();
    fireEvent.click(openWikiBtn);
    expect(mocks.routerPush).toHaveBeenCalledWith(
      "/notebooks?tab=wiki&kc=u_calc.limit_def&dt_workspace=",
    );
  });

  it("6) ThreeColPrerequisiteTree opens lazy WikiPageDrawerView when Personal Wiki button is clicked", async () => {
    const mapData: KnowledgeMapResponse = {
      path_id: "path_1",
      source_kind: "stem_atlas_v2",
      subject_id: "u_calc",
      title_zh: "微积分",
      overall_mastery_pct: 20,
      state_summary: { verified: 0, learning: 1, review_due: 0, unseen: 0 },
      current_focus: null,
      star_map_edges: [],
      cross_subject_bridges: [],
      units: [
        {
          unit_id: "u1",
          order: 1,
          layer: 0,
          column_hint: 0,
          name_zh: "极限与连续",
          core_literacy_goals_zh: [],
          mandatory_experiments: [],
          prereq_units: [],
          successor_units: [],
          segment_counts: {
            verified: 0,
            learning: 1,
            review_due: 0,
            unseen: 0,
          },
          topics: [
            {
              topic_id: "t1",
              unit_id: "u1",
              title_zh: "函数极限",
              prereq_badge: "current_focus",
              est_minutes: 15,
              textbook_section: "1.2",
              prereq_topic_ids: [],
              sub_kcs: [
                {
                  sub_kc_id: "u_calc.limit_def",
                  name_zh: "极限定义",
                  kp_type: "concept",
                  tier: "A",
                  raw_state: "practicing",
                  ui_state: "learning",
                  familiar_progress: 0.5,
                  prerequisite_ids: [],
                  est_minutes: 10,
                  fire_implicitly_refreshed: false,
                  priority_consolidate: false,
                  whiteboard_ready: true,
                  cross_subject_bridges: [],
                },
              ],
            },
          ],
        },
      ],
    };

    render(<ThreeColPrerequisiteTree data={mapData} pathId="path_1" />);
    const kcCard = screen.getByTestId("tree-subkc-u_calc.limit_def");
    fireEvent.click(kcCard.querySelector("button")!);
    const wikiBtn = await screen.findByTestId("tree-wiki-btn-u_calc.limit_def");
    fireEvent.click(wikiBtn);

    const drawer = await screen.findByTestId("wiki-drawer-u_calc.limit_def");
    expect(drawer).toBeInTheDocument();
  });
});
