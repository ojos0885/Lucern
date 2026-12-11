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
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import * as workspaceScope from "@/lib/workspace-scope";
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";
import {
  STEM_ATLAS_SUBJECTS,
  STEM_ATLAS_TOTAL_KCS,
  STEM_ATLAS_TOTAL_MODULES,
  findStemAtlasSubject,
} from "@/features/pedagogy/data/stem-atlas-catalog";
import { StemQuickSymbolBar } from "@/features/pedagogy/components/StemQuickSymbolBar";
import { CurriculumPacingDrawer } from "@/components/space/learning/CurriculumPacingDrawer";
import { SubjectCockpitBar } from "@/components/space/learning/SubjectCockpitBar";
import { StudyOutline } from "@/components/space/learning/StudyOutline";
import { MasteryStudy } from "@/components/space/learning/MasteryStudy";
import type {
  KaoyanTrack,
  MapKnowledgePoint,
  MapModule,
  MasteryMap,
  MasteryTopic,
  PacingPreferencesUpdateRequest,
  WeeklyPacingPlanResponse,
} from "@/lib/learning-api";

const FORBIDDEN_INTERNAL_CODES_RE =
  /\b(?:M1|M2|M3|kaoyan_track|u_calc|u_linalg|u_prob|univ_stem|check_[a-z_]+|KST|BKT|FSRS|L0|L1|L2)\b/;

const mocks = vi.hoisted(() => ({
  topic: null as MasteryTopic | null,
  push: vi.fn(),
  fetchWeeklyPacingPlan: vi.fn(),
  updatePacingPreferences: vi.fn(),
  commitStemPlacement: vi.fn(),
  startStepScaffoldSession: vi.fn(),
  prefillComposer: vi.fn(),
  focusComposer: vi.fn(),
  openTextbook: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push, replace: vi.fn() }),
}));

vi.mock("@/lib/learning-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    fetchWeeklyPacingPlan: (...args: unknown[]) =>
      mocks.fetchWeeklyPacingPlan(...args),
    updatePacingPreferences: (...args: unknown[]) =>
      mocks.updatePacingPreferences(...args),
    startStepScaffoldSession: (...args: unknown[]) =>
      mocks.startStepScaffoldSession(...args),
    fetchMasteryAskHint: vi.fn().mockResolvedValue(""),
  };
});

vi.mock("@/features/pedagogy/transport/stem-atlas-api", () => ({
  commitStemPlacement: (...args: unknown[]) => mocks.commitStemPlacement(...args),
  startStemPlacement: vi.fn(),
  answerStemPlacement: vi.fn(),
  popDetourFrame: vi.fn(),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: {
      messages: [],
      selectedBranches: {},
      isStreaming: false,
      sessionId: "sess_p4_1",
      workspaceId: "ws-p4",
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
  MasteryComposer: ({
    compact,
    prefillInputRef,
    focusInputRef,
    openTextbookRef,
    onReady,
  }: {
    compact?: boolean;
    prefillInputRef?: React.MutableRefObject<((text: string) => void) | null>;
    focusInputRef?: React.MutableRefObject<(() => void) | null>;
    openTextbookRef?: React.MutableRefObject<(() => void) | null>;
    onReady?: () => void;
  }) => {
    React.useEffect(() => {
      if (prefillInputRef) prefillInputRef.current = mocks.prefillComposer;
      if (focusInputRef) focusInputRef.current = mocks.focusComposer;
      if (openTextbookRef) openTextbookRef.current = mocks.openTextbook;
      onReady?.();
      return () => {
        if (prefillInputRef) prefillInputRef.current = null;
        if (focusInputRef) focusInputRef.current = null;
        if (openTextbookRef) openTextbookRef.current = null;
      };
    }, [focusInputRef, onReady, openTextbookRef, prefillInputRef]);
    return (
      <div
        data-testid="mock-mastery-composer"
        data-compact={compact ? "true" : "false"}
      />
    );
  },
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

function makeUnivPlan(
  overrides: Partial<WeeklyPacingPlanResponse> = {},
): WeeklyPacingPlanResponse {
  return {
    path_id: "path_u_calc_1",
    subject_id: "u_calc",
    week_start: "2026-12-01",
    study_goal: "exam_sprint",
    weekly_minutes_budget: 300,
    study_days_per_week: 5,
    daily_budget_minutes: 60,
    target_exam_date: null,
    current_school_unit_id: null,
    active_unfolded_tiers: ["A", "B"],
    overdue_cap_applied: false,
    deferred_overdue_count: 0,
    deferred_c_tier_kcs: [],
    burnout_rescheduled: false,
    burnout_notice_zh: "",
    burnout_notice_en: "",
    kaoyan_track: "all",
    kaoyan_track_active_count: 469,
    kaoyan_track_pruned_count: 0,
    kaoyan_track_notice_zh: "",
    kaoyan_track_notice_en: "",
    kaoyan_pruned_kc_ids: [],
    days: [],
    ...overrides,
  };
}

function makeUnivTopic(subjectId: "u_calc" | "u_prob" = "u_calc"): MasteryTopic {
  const isProb = subjectId === "u_prob";
  const kp1 = makePoint({
    id: `${subjectId}.u01.t01.s01`,
    name: isProb ? "条件概率 $P(A \\mid B)$" : "函数极限 $\\lim_{x \\to 0} \\frac{\\sin x}{x}$",
    status: "learning",
  });
  const kp2 = makePoint({
    id: `${subjectId}.u01.t02.s01`,
    name: isProb ? "正态分布 $\\mathcal{N}(\\mu, \\sigma^2)$" : "曲面积分 $\\iint_{\\Sigma} P\\,dx\\,dy$",
    status: "new",
  });
  const kp3 = makePoint({
    id: `${subjectId}.u02.t01.s01`,
    name: isProb ? "卡方分布 $\\chi^2(n)$" : "傅里叶级数 $\\sum a_n \\cos nx$",
    status: "new",
  });
  const modules: MapModule[] = [
    {
      id: "u01",
      name: isProb ? "第一单元 随机事件与概率" : "第一单元 极限与连续",
      objective: "",
      order: 1,
      mastered: 0,
      total: 2,
      knowledge_points: [kp1, kp2],
    },
    {
      id: "u02",
      name: isProb ? "第二单元 抽样分布" : "第二单元 无穷级数",
      objective: "",
      order: 2,
      mastered: 0,
      total: 1,
      knowledge_points: [kp3],
    },
  ];
  const map: MasteryMap = {
    name: isProb ? "大学概统" : "大学高数",
    counts: { mastered: 0, learning: 1, new: 2, total: 3 },
    due_reviews: 0,
    complete: false,
    modules,
  };
  return {
    path_id: `path_${subjectId}_1`,
    name: isProb ? "大学概统" : "大学高数",
    metadata: { status: "active", goal: isProb ? "大学概统" : "大学高数" },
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
      session_id: "sess_p4_1",
    },
    reviews: [],
    updated_at: 100,
    atlas_subject_id: subjectId,
    placement_completed: true,
  } as unknown as MasteryTopic;
}

function assertNoForbiddenCodes(container: HTMLElement) {
  expect(container.textContent ?? "").not.toMatch(FORBIDDEN_INTERNAL_CODES_RE);
  const ariaNodes = container.querySelectorAll("[aria-label]");
  ariaNodes.forEach((node) => {
    expect(node.getAttribute("aria-label") ?? "").not.toMatch(
      FORBIDDEN_INTERNAL_CODES_RE,
    );
  });
}

beforeAll(() => {
  const i18n = initI18n("en");
  i18n.addResourceBundle("en", "app", appEn, true, true);
});

beforeEach(() => {
  mocks.topic = makeUnivTopic("u_calc");
  mocks.push.mockReset();
  mocks.fetchWeeklyPacingPlan.mockReset();
  mocks.updatePacingPreferences.mockReset();
  mocks.commitStemPlacement.mockReset();
  mocks.startStepScaffoldSession.mockReset();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Phase 4 M1: Catalog, Univ Symbol Bar & Kaoyan Track Switcher", () => {
  it("verifies 10-subject catalog totals (121U / 3992S) and university StemQuickSymbolBar presets", () => {
    expect(STEM_ATLAS_SUBJECTS).toHaveLength(10);
    expect(STEM_ATLAS_TOTAL_MODULES).toBe(121);
    expect(STEM_ATLAS_TOTAL_KCS).toBe(3992);
    expect(findStemAtlasSubject("u_calc")).toMatchObject({
      moduleCount: 12,
      kcCount: 469,
    });
    expect(findStemAtlasSubject("u_linalg")).toMatchObject({
      moduleCount: 10,
      kcCount: 356,
    });
    expect(findStemAtlasSubject("u_prob")).toMatchObject({
      moduleCount: 11,
      kcCount: 375,
    });

    const onInsert = vi.fn();
    const { unmount } = render(
      <StemQuickSymbolBar subjectId="u_prob" onInsertSymbol={onInsert} />,
    );
    const phiBtn = screen.getByTestId("stem-quick-symbol-u_prob_phi");
    expect(phiBtn).toHaveTextContent("Φ(x)");
    expect(phiBtn.className).toContain("min-h-[44px]");
    fireEvent.click(phiBtn);
    expect(onInsert).toHaveBeenCalledWith(
      expect.objectContaining({ id: "u_prob_phi", latex: "\\Phi($1)" }),
      { mode: "latex" },
    );
    unmount();
  });

  it("hides Kaoyan switcher for K-12 subjects and renders 4-segment switcher + focus summary for university math", async () => {
    const k12Render = render(
      <CurriculumPacingDrawer
        open
        onClose={vi.fn()}
        pathId="path_h_math"
        subjectId="h_math"
        plan={makeUnivPlan({
          path_id: "path_h_math",
          subject_id: "h_math",
          kaoyan_track: null,
        })}
      />,
    );
    expect(screen.queryByTestId("pacing-kaoyan-section")).toBeNull();
    assertNoForbiddenCodes(k12Render.container);
    k12Render.unmount();

    let currentPlan = makeUnivPlan({ kaoyan_track: "all" });
    const onUpdatePreferences = vi.fn(
      async (req: PacingPreferencesUpdateRequest): Promise<WeeklyPacingPlanResponse> => {
        const track: KaoyanTrack = req.kaoyan_track ?? "all";
        currentPlan = {
          ...currentPlan,
          kaoyan_track: track,
          kaoyan_track_active_count: track === "M2" ? 312 : 457,
          kaoyan_track_pruned_count: track === "M2" ? 157 : 12,
        };
        return currentPlan;
      },
    );

    const univRender = render(
      <CurriculumPacingDrawer
        open
        onClose={vi.fn()}
        pathId="path_u_calc_1"
        subjectId="u_calc"
        plan={currentPlan}
        onUpdatePreferences={onUpdatePreferences}
      />,
    );

    const section = screen.getByTestId("pacing-kaoyan-section");
    expect(section).toBeInTheDocument();
    const m2Btn = screen.getByTestId("pacing-kaoyan-track-M2");
    expect(m2Btn.className).toContain("min-h-[44px]");
    assertNoForbiddenCodes(univRender.container);

    fireEvent.click(m2Btn);
    await waitFor(() =>
      expect(onUpdatePreferences).toHaveBeenCalledWith({ kaoyan_track: "M2" }),
    );
    const summary = await screen.findByTestId("pacing-kaoyan-focus-summary");
    expect(summary).toHaveTextContent("312");
    expect(summary).toHaveTextContent("157");
    assertNoForbiddenCodes(univRender.container);
  });

  it("shows warm u_prob + M2 warning card with 1-click switches to u_calc and u_linalg", () => {
    const onClose = vi.fn();
    const onSwitchSubject = vi.fn();

    const { container } = render(
      <CurriculumPacingDrawer
        open
        onClose={onClose}
        pathId="path_u_prob_1"
        subjectId="u_prob"
        plan={makeUnivPlan({
          path_id: "path_u_prob_1",
          subject_id: "u_prob",
          kaoyan_track: "M2",
          kaoyan_track_active_count: 0,
          kaoyan_track_pruned_count: 375,
          kaoyan_track_notice_en:
            "Grad Math II does not test Probability & Statistics. Focus on Calculus or Linear Algebra instead.",
        })}
        onSwitchSubject={onSwitchSubject}
      />,
    );

    const warningCard = screen.getByTestId("pacing-kaoyan-uprob-m2-warning");
    expect(warningCard).toHaveTextContent("Grad Math II does not cover Probability & Statistics");
    expect(screen.queryByTestId("pacing-kaoyan-focus-summary")).toBeNull();

    const calcBtn = screen.getByTestId("pacing-kaoyan-switch-calc");
    const linalgBtn = screen.getByTestId("pacing-kaoyan-switch-linalg");
    expect(calcBtn.className).toContain("min-h-[44px]");
    expect(linalgBtn.className).toContain("min-h-[44px]");
    assertNoForbiddenCodes(container);

    fireEvent.click(calcBtn);
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(onSwitchSubject).toHaveBeenCalledWith("u_calc");

    fireEvent.click(linalgBtn);
    expect(onSwitchSubject).toHaveBeenCalledWith("u_linalg");
  });

  it("loads plan on open when plan={null} is passed while parent fetch is pending", async () => {
    const onLoadPlan = vi
      .fn()
      .mockResolvedValueOnce(makeUnivPlan({ kaoyan_track: "M1" }));

    render(
      <CurriculumPacingDrawer
        open
        onClose={vi.fn()}
        pathId="path_u_calc_1"
        subjectId="u_calc"
        plan={null}
        onLoadPlan={onLoadPlan}
      />,
    );

    await waitFor(() =>
      expect(onLoadPlan).toHaveBeenCalledWith("path_u_calc_1"),
    );
    const m1Btn = await screen.findByTestId("pacing-kaoyan-track-M1");
    expect(m1Btn).toHaveAttribute("aria-checked", "true");
  });

  it("renders SubjectCockpitBar Kaoyan pill only for university subjects with active M1/M2/M3 track", () => {
    const onOpenDrawer = vi.fn();
    const univRender = render(
      <SubjectCockpitBar
        activePane="classroom"
        onPaneChange={vi.fn()}
        currentSubjectId="u_calc"
        subjectLabel="University Calculus"
        kaoyanTrack="M2"
        onOpenPacingDrawer={onOpenDrawer}
      />,
    );

    const pill = screen.getByTestId("cockpit-kaoyan-pill");
    expect(pill).toHaveTextContent("Grad Math II");
    expect(pill.className).toContain("min-h-[44px]");
    assertNoForbiddenCodes(univRender.container);
    fireEvent.click(pill);
    expect(onOpenDrawer).toHaveBeenCalledTimes(1);
    univRender.unmount();

    const allRender = render(
      <SubjectCockpitBar
        activePane="classroom"
        onPaneChange={vi.fn()}
        currentSubjectId="u_calc"
        subjectLabel="University Calculus"
        kaoyanTrack="all"
        onOpenPacingDrawer={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("cockpit-kaoyan-pill")).toBeNull();
    allRender.unmount();

    const k12Render = render(
      <SubjectCockpitBar
        activePane="classroom"
        onPaneChange={vi.fn()}
        currentSubjectId="h_math"
        subjectLabel="Senior High Math"
        kaoyanTrack="M2"
        onOpenPacingDrawer={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("cockpit-kaoyan-pill")).toBeNull();
    k12Render.unmount();
  });

  it("softly folds pruned KCs in StudyOutline with KaTeX rendering, clickability, all-pruned module support, and search/active auto-expand", () => {
    const topic = makeUnivTopic("u_calc");
    const onSelectPoint = vi.fn();

    const outlineRender = render(
      <StudyOutline
        topic={topic}
        bookId="path_u_calc_1"
        currentPointId="u_calc.u01.t01.s01"
        prunedKcIds={["u_calc.u01.t02.s01", "u_calc.u02.t01.s01"]}
        collapsed={false}
        onToggleCollapsed={vi.fn()}
        onSelectPoint={onSelectPoint}
      />,
    );

    // In-track point is visible; out-of-track points are folded
    expect(
      screen.getByTestId("study-outline-point-u_calc.u01.t01.s01"),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId("study-outline-point-u_calc.u01.t02.s01"),
    ).toBeNull();
    // Module u02 has 100% pruned KCs, yet header + disclosure remain intact
    const toggleU02 = screen.getByTestId("study-outline-pruned-toggle-u02");
    expect(toggleU02).toHaveAttribute("aria-expanded", "false");
    expect(toggleU02.className).toContain("min-h-[44px]");

    // Expand u01 disclosure -> KaTeX rendered, clickable
    const toggleU01 = screen.getByTestId("study-outline-pruned-toggle-u01");
    fireEvent.click(toggleU01);
    expect(toggleU01).toHaveAttribute("aria-expanded", "true");
    const prunedPoint = screen.getByTestId(
      "study-outline-point-u_calc.u01.t02.s01",
    );
    expect(prunedPoint.querySelector(".katex")).not.toBeNull();
    expect(prunedPoint.textContent ?? "").not.toContain("$\\iint");
    fireEvent.click(prunedPoint);
    expect(onSelectPoint).toHaveBeenCalledWith(
      expect.objectContaining({ id: "u_calc.u01.t02.s01" }),
      expect.objectContaining({ id: "u01" }),
    );

    // Search query matching a pruned KC in u02 auto-expands u02 disclosure
    const filterInput = screen.getByTestId("study-outline-filter-input");
    fireEvent.change(filterInput, { target: { value: "傅里叶" } });
    expect(
      screen.getByTestId("study-outline-pruned-toggle-u02"),
    ).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByTestId("study-outline-point-u_calc.u02.t01.s01"),
    ).toBeInTheDocument();
    outlineRender.unmount();

    // Active currentPointId inside prunedKcIds auto-expands disclosure on mount
    render(
      <StudyOutline
        topic={topic}
        bookId="path_u_calc_1"
        currentPointId="u_calc.u02.t01.s01"
        prunedKcIds={["u_calc.u02.t01.s01"]}
        collapsed={false}
        onToggleCollapsed={vi.fn()}
      />,
    );
    expect(
      screen.getByTestId("study-outline-pruned-toggle-u02"),
    ).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByTestId("study-outline-point-u_calc.u02.t01.s01"),
    ).toBeInTheDocument();
  });

  it("synchronizes MasteryStudy across SubjectCockpitBar, StudyOutline, CurriculumPacingDrawer, and 1-click subject switch", async () => {
    mocks.topic = makeUnivTopic("u_prob");
    mocks.fetchWeeklyPacingPlan.mockResolvedValueOnce(
      makeUnivPlan({
        path_id: "path_u_prob_1",
        subject_id: "u_prob",
        kaoyan_track: "M1",
        kaoyan_track_active_count: 313,
        kaoyan_track_pruned_count: 62,
        kaoyan_pruned_kc_ids: ["u_prob.u02.t01.s01"],
      }),
    );
    mocks.updatePacingPreferences.mockResolvedValueOnce(
      makeUnivPlan({
        path_id: "path_u_prob_1",
        subject_id: "u_prob",
        kaoyan_track: "M2",
        kaoyan_track_active_count: 0,
        kaoyan_track_pruned_count: 375,
        kaoyan_pruned_kc_ids: [
          "u_prob.u01.t01.s01",
          "u_prob.u01.t02.s01",
          "u_prob.u02.t01.s01",
        ],
      }),
    );
    mocks.commitStemPlacement.mockResolvedValueOnce({
      path_id: "path_u_calc_fast",
      subject_id: "u_calc",
      placement_completed: true,
      zero_base_fast_start: true,
      exempted_count: 0,
      m0_prereqs: [],
    });

    const selectSpy = vi
      .spyOn(workspaceScope, "selectWorkspace")
      .mockResolvedValue(undefined);
    const { container } = render(<MasteryStudy pathId="path_u_prob_1" />);

    const pill = await screen.findByTestId("cockpit-kaoyan-pill");
    expect(pill).toHaveTextContent("Grad Math I");
    expect(
      screen.getByTestId("study-outline-pruned-toggle-u02"),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId("study-outline-point-u_prob.u02.t01.s01"),
    ).toBeNull();

    // Open pacing drawer via pill and switch to M2
    fireEvent.click(pill);
    const drawer = await screen.findByTestId("curriculum-pacing-drawer");
    fireEvent.click(within(drawer).getByTestId("pacing-kaoyan-track-M2"));

    await waitFor(() =>
      expect(mocks.updatePacingPreferences).toHaveBeenCalledWith(
        "path_u_prob_1",
        { kaoyan_track: "M2" },
        "ws-p4",
      ),
    );

    await waitFor(() => {
      expect(screen.getByTestId("cockpit-kaoyan-pill")).toHaveTextContent(
        "Grad Math II",
      );
      expect(
        screen.getByTestId("pacing-kaoyan-uprob-m2-warning"),
      ).toBeInTheDocument();
    });

    // StudyOutline reflects updated pruned KCs
    expect(
      screen.getByTestId("study-outline-pruned-toggle-u01"),
    ).toBeInTheDocument();

    // 1-click switch to Calculus
    fireEvent.click(screen.getByTestId("pacing-kaoyan-switch-calc"));
    await waitFor(() =>
      expect(mocks.commitStemPlacement).toHaveBeenCalledWith(
        {
          path_id: "",
          subject_id: "u_calc",
          zero_base_fast_start: true,
          language: "en",
        },
        "ws-p4",
      ),
    );
    await waitFor(() =>
      expect(selectSpy).toHaveBeenCalledWith(
        "ws-p4",
        "/learning/mastery/path_u_calc_fast",
      ),
    );
    assertNoForbiddenCodes(container);
  });

  it("keeps phase4_ui i18n keys bilingual and free of internal codes when fragments or merged app.json exist", () => {
    const localesDir = path.resolve(process.cwd(), "locales");
    const fragEnPath = path.join(localesDir, "fragments", "phase4_ui.en.json");
    const fragZhPath = path.join(localesDir, "fragments", "phase4_ui.zh.json");

    if (fs.existsSync(fragEnPath) && fs.existsSync(fragZhPath)) {
      const enFrag = JSON.parse(fs.readFileSync(fragEnPath, "utf8")) as {
        add: Record<string, string>;
      };
      const zhFrag = JSON.parse(fs.readFileSync(fragZhPath, "utf8")) as {
        add: Record<string, string>;
      };
      expect(Object.keys(enFrag.add).sort()).toEqual(
        Object.keys(zhFrag.add).sort(),
      );
      for (const [key, enVal] of Object.entries(enFrag.add)) {
        const zhVal = zhFrag.add[key];
        expect(enVal.trim().length).toBeGreaterThan(0);
        expect(zhVal.trim().length).toBeGreaterThan(0);
        expect(enVal).not.toMatch(FORBIDDEN_INTERNAL_CODES_RE);
        expect(zhVal).not.toMatch(FORBIDDEN_INTERNAL_CODES_RE);
      }
      return;
    }

    const enMerged = Object.entries(appEn).filter(([k]) =>
      k.startsWith("phase4_ui."),
    );
    const zhMerged = Object.entries(appZh).filter(([k]) =>
      k.startsWith("phase4_ui."),
    );
    expect(enMerged.map(([k]) => k).sort()).toEqual(
      zhMerged.map(([k]) => k).sort(),
    );
  });
});
