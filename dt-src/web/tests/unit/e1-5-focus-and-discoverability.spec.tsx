import fs from "node:fs";
import path from "node:path";
import React from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import {
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import { initI18n } from "@/i18n/init";
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";
import { SubjectCockpitBar } from "@/components/space/learning/SubjectCockpitBar";
import { MasteryStudy } from "@/components/space/learning/MasteryStudy";
import { QuadrantRoiMatrix } from "@/features/exam-heatmap/components/QuadrantRoiMatrix";
import SettingsNav from "@/components/settings/SettingsNav";
import { SettingsAccessProvider } from "@/features/settings/navigation/SettingsAccessProvider";
import type {
  ExamOverlayResponse,
  ExamPaperSetSummary,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";
import type {
  MapKnowledgePoint,
  MapModule,
  MasteryMap,
  MasteryTopic,
  StepScaffoldSessionResponse,
} from "@/lib/learning-api";

const mocks = vi.hoisted(() => ({
  topic: null as MasteryTopic | null,
  push: vi.fn(),
  replace: vi.fn(),
  startStepScaffoldSession: vi.fn(),
  fetchWeeklyPacingPlan: vi.fn(),
  listExamPaperSets: vi.fn(),
  fetchExamHeatmapOverlay: vi.fn(),
  fetchM0MicroPack: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push, replace: mocks.replace }),
  usePathname: () => "/settings/general",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/lib/learning-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    startStepScaffoldSession: (...args: unknown[]) =>
      mocks.startStepScaffoldSession(...args),
    fetchWeeklyPacingPlan: (...args: unknown[]) =>
      mocks.fetchWeeklyPacingPlan(...args),
    fetchMasteryAskHint: vi.fn().mockResolvedValue(""),
  };
});

vi.mock("@/features/pedagogy/transport/stem-atlas-api", () => ({
  commitStemPlacement: vi.fn(),
  startStemPlacement: vi.fn(),
  answerStemPlacement: vi.fn(),
  popDetourFrame: vi.fn(),
}));

vi.mock("@/features/exam-heatmap/transport/exam-heatmap-api", async (orig) => {
  const actual = await orig<
    typeof import("@/features/exam-heatmap/transport/exam-heatmap-api")
  >();
  return {
    ...actual,
    listExamPaperSets: (...args: unknown[]) => mocks.listExamPaperSets(...args),
    fetchExamHeatmapOverlay: (...args: unknown[]) =>
      mocks.fetchExamHeatmapOverlay(...args),
    fetchM0MicroPack: (...args: unknown[]) => mocks.fetchM0MicroPack(...args),
  };
});

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: {
      messages: [],
      selectedBranches: {},
      isStreaming: false,
      sessionId: "sess_e15_1",
      workspaceId: "ws-e15",
      activeCapability: "",
      language: "en",
      knowledgeBases: [],
    },
    sendMessage: vi.fn(),
    submitUserReply: vi.fn(),
    regenerateLastMessage: vi.fn(),
    resendLastMessage: vi.fn(),
    deleteTurn: vi.fn(),
    discardFailedSubmission: vi.fn(),
    retryFailedSubmission: vi.fn(),
    editMessage: vi.fn(),
    switchBranch: vi.fn(),
    loadMessageTrace: vi.fn(),
    releaseMessageTrace: vi.fn(),
    setMasterySessionMode: vi.fn(),
  }),
}));

vi.mock("@/hooks/useMasteryStudySession", () => ({
  useMasteryStudySession: () => ({
    topic: mocks.topic,
    topicError: null,
    knowledgeBases: [],
    sessionError: null,
    sessionLoading: false,
    sessionMode: "study" as const,
    refreshTopic: vi.fn(),
  }),
}));

vi.mock("@/hooks/useResearchOutlineContinuation", () => ({
  useResearchOutlineContinuation: () => vi.fn(),
}));

vi.mock("@/hooks/useMasteryOpening", () => ({
  useMasteryOpening: () => undefined,
}));

vi.mock("@/components/chat/home/LazySessionViewerPanel", () => ({
  default: () => <div data-testid="mock-session-viewer" />,
}));

vi.mock("@/components/chat/home/ChatViewerBridges", () => ({
  ChatViewerBridges: () => null,
}));

vi.mock("@/components/voice/SelectionSpeechToolbar", () => ({
  SelectionSpeechToolbar: () => null,
}));

vi.mock("@/components/space/learning/MasteryComposer", () => ({
  MasteryComposer: () => <div data-testid="mock-mastery-composer" />,
}));

vi.mock("@/features/whiteboard/components/WhiteboardLectureStage", () => ({
  WhiteboardLectureStage: ({ kpId }: { kpId: string }) => (
    <div data-testid="mock-whiteboard-lecture-stage" data-kp-id={kpId} />
  ),
}));

function makePoint(
  overrides: Partial<MapKnowledgePoint> & Pick<MapKnowledgePoint, "id" | "name">,
): MapKnowledgePoint {
  return {
    prerequisite_ids: [],
    type: "concept",
    topic_source_ids: [],
    status: "new",
    mastery: 0,
    mastery_source: "",
    override_note: "",
    ...overrides,
  };
}

function makeTopic(subjectId: "u_calc" | "j_math"): MasteryTopic {
  const isCalc = subjectId === "u_calc";
  const kp1 = makePoint({
    id: isCalc ? "u_calc.u01.t01.s1" : "j_math.u01.t02.s1",
    name: isCalc ? "函数极限" : "绝对值",
    status: "learning",
  });
  const modules: MapModule[] = [
    {
      id: "u01",
      name: isCalc ? "第一单元 极限与连续" : "第一单元 有理数",
      objective: "",
      order: 1,
      mastered: 0,
      total: 1,
      knowledge_points: [kp1],
    },
  ];
  const map: MasteryMap = {
    name: isCalc ? "大学高数" : "初中数学",
    counts: { mastered: 0, learning: 1, new: 0, total: 1 },
    due_reviews: 0,
    complete: false,
    modules,
  };
  return {
    path_id: isCalc ? "path_u_calc_e15" : "path_j_math_e15",
    name: isCalc ? "大学高数" : "初中数学",
    metadata: { status: "active", goal: isCalc ? "大学高数" : "初中数学" },
    sources: [],
    path_revision: 1,
    learner_profile: null,
    session_count: 0,
    map,
    next: {
      action: "study",
      knowledge_point_id: kp1.id,
      knowledge_point_name: kp1.name,
      knowledge_point_type: "concept",
      status: "learning",
      gate: "symbolic",
      mastery: 0.2,
      threshold: 0.85,
      reason: "",
      forgetting_risk: 0,
      pending_prompt: "",
      session_id: "sess_e15_1",
    },
    reviews: [],
    updated_at: 100,
    atlas_subject_id: subjectId,
    placement_completed: true,
  } as unknown as MasteryTopic;
}

const SAMPLE_SET: ExamPaperSetSummary = {
  set_id: "eps_e15_1",
  name: "2024 Calculus Finals",
  target_scope_kind: "atlas_subject",
  target_scope_id: "u_calc",
  kaoyan_track: "M1",
  member_count: 1,
  member_material_ids: ["rm_1"],
  parsed_evidence_count: 10,
  unmapped_inbox_count: 0,
  latest_job_id: null,
  created_at: 1765000000,
  updated_at: 1765000100,
};

const SAMPLE_CALC_OVERLAY: ExamOverlayResponse = {
  scope_kind: "atlas_subject",
  scope_id: "u_calc",
  track: "M1",
  mode: "official_only",
  weights: { alpha_official: 1, alpha_user: 0 },
  official_pack_meta: {
    pack_id: "kaoyan_exam_freq_5yr_2021_2025",
    year_window: [2021, 2025],
    paper_count: 15,
  },
  user_set_meta: null,
  quadrant_summary: {
    Q1_goldmine: 12,
    Q2_guard: 5,
    Q3_defer: 80,
    Q4_ballast: 30,
    weighted_readiness: 0.48,
  },
  unit_heat: {},
  kc_heat: {
    "u_calc.u01.t01.s1": {
      kc_id: "u_calc.u01.t01.s1",
      kc_name: "函数极限",
      exam_weight: 0.9,
      heat_level: 4,
      honest_mastery: 0.4,
      honest_mastery_source_tier: "self_claimed",
      fsrs_retrievability: 0.7,
      is_overconfident_cbm: false,
      roi: 0.82,
      quadrant: "Q1_goldmine",
      official_evidence: [{
        pack_id: "kaoyan_exam_freq_5yr_2021_2025",
        evidence_id: "ev_01", exam_year: 2025,
        question_no: "1", question_type: "choice", points: 5,
      }],
      user_evidence: [],
    },
  },
};

function makeScaffoldSession(atlasKcId: string): StepScaffoldSessionResponse {
  return {
    session_id: "step_e15_1",
    path_id: "path_u_calc_e15",
    problem_id: "prob_e15_1",
    atlas_kc_id: atlasKcId,
    subject_id: "u_calc",
    unit_id: "u01",
    kc_name_zh: "函数极限",
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "math",
    mastery_tier: "unseen",
    stem_zh: "求极限",
    stem_en: "Find the limit",
    angle: "standard",
    unseen: false,
    explicit_worked_example_mode: false,
    can_use_hints: true,
    cbm_required: false,
    current_step_index: 0,
    total_steps: 1,
    completed_step_ids: [],
    hint_levels_used: {},
    steps: [],
    concept_rubric: [],
    completed: false,
    independent_pass: false,
    visualizer_engine: "",
    visualizer_template_id: "",
  };
}

let i18nInstance: ReturnType<typeof initI18n>;

beforeAll(() => {
  i18nInstance = initI18n("en");
  i18nInstance.addResourceBundle("en", "app", appEn, true, true);
  i18nInstance.addResourceBundle("zh", "app", appZh, true, true);
});

beforeEach(async () => {
  localStorage.clear();
  vi.clearAllMocks();
  await i18nInstance.changeLanguage("en");
  mocks.topic = makeTopic("u_calc");
  mocks.startStepScaffoldSession.mockResolvedValue(
    makeScaffoldSession("u_calc.u01.t01.s1"),
  );
  mocks.fetchWeeklyPacingPlan.mockResolvedValue(null);
  mocks.listExamPaperSets.mockResolvedValue({ sets: [SAMPLE_SET] });
  mocks.fetchExamHeatmapOverlay.mockImplementation(
    async (req: { scope_id?: string }) => {
      if (req?.scope_id === "u_calc") {
        return SAMPLE_CALC_OVERLAY;
      }
      return null;
    },
  );
  mocks.fetchM0MicroPack.mockResolvedValue({
    schema_version: "1.0.0",
    subject_id: "u_calc",
    max_items: 6,
    total_est_minutes: 25,
    items: [],
  });
});

afterEach(() => {
  cleanup();
});

describe("E1.5 T3 Focus Subtraction, Heatmap Discoverability & Voice Promotion", () => {
  it("defaults StudyOutline to collapsed w-9 strip in learn stage, embeds stage switch in SubjectCockpitBar, and preserves practice outline preference", async () => {
    const firstRender = render(
      <MasteryStudy pathId="path_u_calc_e15" initialStage="learn" />,
    );

    const cockpitBar = await screen.findByTestId("subject-cockpit-bar");
    const learnBtn = within(cockpitBar).getByTestId("mastery-stage-learn-btn");
    const practiceBtn = within(cockpitBar).getByTestId(
      "mastery-stage-practice-btn",
    );
    expect(learnBtn).toHaveAttribute("aria-pressed", "true");
    expect(practiceBtn).toHaveAttribute("aria-pressed", "false");

    // Collapsed StudyOutline renders the slim w-9 expand strip in learn stage
    const showOutlineBtn = await screen.findByRole("button", {
      name: "Show outline",
    });
    expect(showOutlineBtn.closest("aside")?.className).toContain("w-9");
    expect(screen.queryByTestId("study-outline-filter-input")).toBeNull();
    expect(
      await screen.findByTestId("mock-whiteboard-lecture-stage"),
    ).toBeInTheDocument();

    // Clicking Outline expands it for the current session
    fireEvent.click(showOutlineBtn);
    const filterInput = await screen.findByTestId("study-outline-filter-input");
    expect(filterInput.closest("aside")?.className).toContain("w-[252px]");

    // Switching to practice keeps outline open per user preference
    fireEvent.click(practiceBtn);
    await waitFor(() => {
      expect(practiceBtn).toHaveAttribute("aria-pressed", "true");
    });
    expect(
      screen.getByTestId("study-outline-filter-input"),
    ).toBeInTheDocument();

    firstRender.unmount();

    // Fresh learn session starts collapsed again (session-only override, not persisted)
    render(<MasteryStudy pathId="path_u_calc_e15" initialStage="learn" />);
    const collapsedAgain = await screen.findByRole("button", {
      name: "Show outline",
    });
    expect(collapsedAgain.closest("aside")?.className).toContain("w-9");
  });

  it("exposes explicit Heatmap tab in SubjectCockpitBar, renders univ-math & custom-subject workbenches, and renders QuadrantRoiMatrix empty-state guide instead of null", async () => {
    const onPaneChange = vi.fn();
    const barRender = render(
      <SubjectCockpitBar
        activePane="classroom"
        onPaneChange={onPaneChange}
        currentSubjectId="u_calc"
        subjectLabel="University Calculus"
        onOpenPacingDrawer={vi.fn()}
      />,
    );
    const heatmapTab = screen.getByTestId("cockpit-tab-heatmap");
    expect(heatmapTab).toBeInTheDocument();
    expect(heatmapTab.querySelector("svg")).not.toBeNull();
    fireEvent.click(heatmapTab);
    expect(onPaneChange).toHaveBeenCalledWith("heatmap");
    barRender.unmount();

    // Standalone QuadrantRoiMatrix renders warm empty-state guide card when overlay is empty
    mocks.listExamPaperSets.mockResolvedValueOnce({ sets: [] });
    mocks.fetchExamHeatmapOverlay.mockResolvedValueOnce(null);
    const onOpenSetManager = vi.fn();
    const emptyMatrixRender = render(
      <QuadrantRoiMatrix
        subjectId="j_math"
        onOpenSetManager={onOpenSetManager}
      />,
    );
    const emptyCard = await screen.findByTestId("quadrant-roi-empty-card");
    expect(emptyCard).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("quadrant-empty-upload-btn"));
    expect(onOpenSetManager).toHaveBeenCalledTimes(1);
    emptyMatrixRender.unmount();

    // University math workbench in MasteryStudy uses wide max-w-[1360px] container and unified QuadrantRoiMatrix bar
    const univStudy = render(<MasteryStudy pathId="path_u_calc_e15" />);
    fireEvent.click(await screen.findByTestId("cockpit-tab-heatmap"));
    const univWorkbench = await screen.findByTestId("cockpit-heatmap-workbench");
    expect(univWorkbench.parentElement?.className).toContain("max-w-[1360px]");
    expect(
      await within(univWorkbench).findByTestId("heatmap-manage-sets-btn"),
    ).toBeInTheDocument();
    expect(
      await within(univWorkbench).findByTestId("heatmap-open-m0-btn"),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByTestId("chapter-year-heatmap-matrix")).toBeInTheDocument();
      expect(screen.getByTestId("quadrant-scatter-chart")).toBeInTheDocument();
      expect(screen.getByTestId("quadrant-card-Q1_goldmine")).toBeInTheDocument();
    });
    univStudy.unmount();

    // Non-university math (j_math) workbench shows upload CTA, empty card, and 15-paper preview toggle
    mocks.topic = makeTopic("j_math");
    render(<MasteryStudy pathId="path_j_math_e15" />);
    fireEvent.click(await screen.findByTestId("cockpit-tab-heatmap"));
    const jmathWorkbench = await screen.findByTestId("cockpit-heatmap-workbench");
    expect(
      within(jmathWorkbench).getByTestId("heatmap-upload-papers-btn"),
    ).toBeInTheDocument();
    const previewBtn = within(jmathWorkbench).getByTestId(
      "heatmap-preview-kaoyan-btn",
    );
    expect(await screen.findByTestId("quadrant-roi-empty-card")).toBeInTheDocument();

    // Toggle preview of built-in 15-paper Kaoyan Calculus heatmap without mutating subject
    fireEvent.click(previewBtn);
    await waitFor(() => {
      expect(screen.getByTestId("quadrant-card-Q1_goldmine")).toBeInTheDocument();
    });
    // Toggle back to current subject empty guide
    fireEvent.click(screen.getByTestId("heatmap-preview-kaoyan-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("quadrant-roi-empty-card")).toBeInTheDocument();
    });
  });

  it("promotes /settings/voice right after /settings/llm in SettingsNav and matches Chinese keyword 真人音色", async () => {
    await i18nInstance.changeLanguage("zh");
    render(
      <SettingsAccessProvider>
        <SettingsNav />
      </SettingsAccessProvider>,
    );

    const coreNav = screen.getByTestId("settings-core-nav");
    const coreLinks = within(coreNav).getAllByRole("link");
    expect(coreLinks.map((a) => a.getAttribute("href"))).toEqual([
      "/settings/general",
      "/settings/llm",
      "/settings/voice",
      "/settings/starters",
      "/settings/workspace",
      "/settings/network",
      "/settings/data-migration",
      "/settings/about",
    ]);
    expect(coreLinks[2]).toHaveTextContent("语音与多模态");

    const searchInput = screen.getByPlaceholderText(/Search settings|搜索设置/);
    fireEvent.change(searchInput, { target: { value: "真人音色" } });
    const voiceSearchResult = screen.getByRole("link", { name: /语音与多模态/ });
    expect(voiceSearchResult).toHaveAttribute("href", "/settings/voice");
  });

  it("enforces design hygiene across all T3/T4-touched production files", () => {
    const webRoot = path.resolve(__dirname, "../..");
    const t3Files = [
      "components/space/learning/SubjectCockpitBar.tsx",
      "components/space/learning/MasteryStudy.tsx",
      "features/exam-heatmap/components/ChapterYearHeatmapMatrix.tsx",
      "features/exam-heatmap/components/QuadrantScatterChart.tsx",
      "features/exam-heatmap/components/QuadrantRoiMatrix.tsx",
      "components/settings/SettingsNav.tsx",
      "features/settings/navigation/settings-pages.ts",
    ];
    for (const rel of t3Files) {
      const content = fs.readFileSync(path.join(webRoot, rel), "utf8");
      expect(content, `${rel} dark:`).not.toMatch(/\bdark:/);
      expect(content, `${rel} transition-all`).not.toMatch(/\btransition-all\b/);
      expect(content, `${rel} #FFDD00`).not.toMatch(/#FFDD00/i);
      expect(content, `${rel} as any`).not.toMatch(/\bas\s+any\b/);
      expect(content, `${rel} ts-ignore`).not.toMatch(
        /@ts-ignore|@ts-expect-error/,
      );
      expect(content, `${rel} bare role="dialog"`).not.toMatch(
        /role\s*=\s*["']dialog["']/,
      );
      expect(content, `${rel} role="tooltip"`).not.toMatch(
        /role\s*=\s*["']tooltip["']/,
      );
      expect(content, `${rel} tiny font`).not.toMatch(
        /\btext-\[(?:9|10|11)(?:\.\d+)?px\]/,
      );
      expect(content, `${rel} var()/alpha`).not.toMatch(/var\([^)]+\)\//);
    }
  });
});
