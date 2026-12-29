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
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";
import TextbookEntry from "@/components/chat/home/TextbookEntry";
import { CurriculumPacingDrawer } from "@/components/space/learning/CurriculumPacingDrawer";
import { MasteryStudy } from "@/components/space/learning/MasteryStudy";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import { StudyOutline } from "@/components/space/learning/StudyOutline";
import type {
  MapKnowledgePoint,
  MapModule,
  MasteryMap,
  MasteryTopic,
  PacingPreferencesUpdateRequest,
  StepScaffoldSessionResponse,
  StepSubmitRequest,
  StepSubmitResponse,
  WeeklyPacingPlanResponse,
} from "@/lib/learning-api";

const FORBIDDEN_UI_TERMS_RE =
  /\b(?:univ_stem|check_[a-z_]+|KST|BKT|FSRS|L0|L1|L2|sync_class|remediate_gaps)\b/;
const FORBIDDEN_SLASH_LEVELS_RE = /L0\/L1\/L2/;

const mocks = vi.hoisted(() => ({
  topic: null as MasteryTopic | null,
  messages: [] as Array<Record<string, unknown>>,
  isStreaming: false,
  startStepScaffoldSession: vi.fn(),
  push: vi.fn(),
  focusComposer: vi.fn(),
  openTextbook: vi.fn(),
  prefillComposer: vi.fn(),
  composerDefaultExpanded: null as boolean | null,
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push, replace: vi.fn() }),
}));

vi.mock("@/lib/learning-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    startStepScaffoldSession: (...args: unknown[]) =>
      mocks.startStepScaffoldSession(...args),
    fetchMasteryAskHint: vi.fn().mockResolvedValue(""),
  };
});

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: {
      messages: mocks.messages,
      selectedBranches: {},
      isStreaming: mocks.isStreaming,
      sessionId: "sess_p3_1",
      workspaceId: "ws-p3",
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

function makeTopic(): MasteryTopic {
  const m0Point = makePoint({
    id: "h_phys.m0.s01",
    name: "比例换算 $v = s/t$",
    status: "new",
  });
  const kp1 = makePoint({
    id: "h_phys.u01.t01.s01",
    name: "自由落体位移 $h = \\frac{1}{2}gt^2$",
    prerequisite_ids: ["h_phys.m0.s01"],
    status: "learning",
  });
  const kp2 = makePoint({
    id: "h_phys.u01.t02.s01",
    name: "速度时间关系 $v = v_0 + at$",
    status: "new",
  });
  const kp3 = makePoint({
    id: "h_phys.u02.t01.s01",
    name: "牛顿第二定律 $F = ma$",
    status: "new",
  });

  const modules: MapModule[] = [
    {
      id: "h_phys.m0",
      name: "前置补齐：物理基础数学工具",
      objective: "",
      order: 0,
      mastered: 0,
      total: 1,
      knowledge_points: [m0Point],
    },
    {
      id: "u01",
      name: "第一单元 直线运动",
      objective: "",
      order: 1,
      mastered: 0,
      total: 2,
      knowledge_points: [kp1, kp2],
    },
    {
      id: "u02",
      name: "第二单元 牛顿定律",
      objective: "",
      order: 2,
      mastered: 0,
      total: 1,
      knowledge_points: [kp3],
    },
  ];

  const map: MasteryMap = {
    name: "高中物理",
    counts: { mastered: 0, learning: 1, new: 3, total: 4 },
    due_reviews: 0,
    complete: false,
    modules,
  };

  return {
    path_id: "path_h_phys",
    name: "高中物理",
    metadata: { status: "active", goal: "高中物理" },
    sources: [],
    path_revision: 1,
    learner_profile: null,
    session_count: 0,
    map,
    next: {
      action: "study",
      knowledge_point_id: "h_phys.u01.t01.s01",
      knowledge_point_name: "自由落体位移 $h = \\frac{1}{2}gt^2$",
      knowledge_point_type: "procedure",
      status: "learning",
      gate: "quantitative",
      mastery: 0.3,
      threshold: 0.85,
      reason: "",
      forgetting_risk: 0.1,
      pending_prompt: "",
      session_id: "sess_p3_1",
    },
    reviews: [],
    updated_at: 100,
    atlas_subject_id: "h_phys",
    placement_completed: true,
  } as unknown as MasteryTopic;
}

function makeScaffoldSession(
  overrides: Partial<StepScaffoldSessionResponse> = {},
): StepScaffoldSessionResponse {
  return {
    session_id: "step_sess_1",
    path_id: "path_h_phys",
    problem_id: "prob_phys_1",
    atlas_kc_id: "h_phys.u01.t01.s01",
    subject_id: "h_phys",
    unit_id: "u01",
    kc_name_zh: "自由落体位移 $h = \\frac{1}{2}gt^2$",
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "physics",
    mastery_tier: "unseen",
    stem_zh: "物体从静止开始自由下落，求第 $1$ 秒内下降高度。",
    stem_en: "An object falls from rest; find the drop height in $1\\,\\text{s}$.",
    angle: "standard",
    unseen: false,
    explicit_worked_example_mode: false,
    can_use_hints: true,
    cbm_required: false,
    current_step_index: 0,
    total_steps: 2,
    completed_step_ids: [],
    hint_levels_used: {},
    steps: [
      {
        step_id: "s1",
        step_index: 1,
        kc_id: "h_phys.u01.t01.s01",
        prompt_zh: "下降 $ 4\\,\\text{m}$ 所需时间平方是多少？",
        prompt_en: "Drop distance $ 4\\,\\text{m}$: compute $t^2$",
        answer_type: "numeric",
        options: [],
        quantity_kind: "default",
        enforce_target_unit: false,
        unit_suffix: "$\\text{m}$",
        completed: false,
        hint_level_used: 0,
        max_hints: 3,
        action_zh: "",
        why_zh: "",
        worked_answer: null,
      },
      {
        step_id: "s2",
        step_index: 2,
        kc_id: "h_phys.u01.t01.s01",
        prompt_zh: "计算最终下落高度 $h$：",
        prompt_en: "Final height $h$:",
        answer_type: "numeric",
        options: [],
        quantity_kind: "default",
        enforce_target_unit: false,
        unit_suffix: "$\\text{m}$",
        completed: false,
        hint_level_used: 0,
        max_hints: 3,
        action_zh: "",
        why_zh: "",
        worked_answer: null,
      },
    ],
    concept_rubric: [],
    completed: false,
    independent_pass: false,
    visualizer_engine: "",
    visualizer_template_id: "",
    ...overrides,
  };
}

beforeAll(() => {
  const i18n = initI18n("en");
  i18n.addResourceBundle("en", "app", appEn, true, true);
});

beforeEach(() => {
  mocks.topic = makeTopic();
  mocks.messages = [];
  mocks.isStreaming = false;
  mocks.startStepScaffoldSession.mockReset();
  mocks.push.mockReset();
  mocks.focusComposer.mockReset();
  mocks.openTextbook.mockReset();
  mocks.prefillComposer.mockReset();
});

afterEach(() => {
  cleanup();
});

describe("Phase 3 Track 3B Learning Stage UX Redesign", () => {
  it.each([
    ["all choices", 527, 826, 536, 302],
    ["a tall question starting at its prompt", 245, 906, 536, 143],
    ["choices already in view", 115, 477, 536, 0],
    ["a reader below the current prompt", -40, 561, 536, 0],
  ] as const)("keeps %s in view when expanding the tutor", async (_, top, bottom, viewportBottom, delta) => {
    const session = makeScaffoldSession();
    session.steps[0] = {
      ...session.steps[0],
      answer_type: "choice",
      options: { A: "A", B: "B", C: "C", D: "D" },
    };
    mocks.startStepScaffoldSession.mockResolvedValueOnce(session);
    const { container } = render(<MasteryStudy pathId="path_h_phys" />);
    fireEvent.click(await screen.findByTestId("launch-step-scaffold-btn"));
    const step = await screen.findByTestId("step-active-panel-1");
    const choices = within(step).getByRole("radiogroup");
    const scroll = container.querySelector<HTMLElement>("[data-chat-scroll-root]")!;
    const rect = (y: number, end: number) => new DOMRect(405, y, 780, end - y);
    vi.spyOn(scroll, "getBoundingClientRect").mockReturnValue(rect(90, viewportBottom));
    vi.spyOn(step, "getBoundingClientRect").mockReturnValue(rect(top, bottom + 156));
    vi.spyOn(choices, "getBoundingClientRect").mockReturnValue(rect(top + 99, bottom));
    scroll.scrollTop = 30;

    fireEvent.click(screen.getByTestId("mastery-composer-expand-pill"));
    await waitFor(() => expect(mocks.focusComposer).toHaveBeenCalled());
    expect(scroll.scrollTop).toBe(30 + delta);

    // Opening attachments should not move the exercise or snap back to the choices.
    fireEvent.click(screen.getByTestId("mastery-composer-collapse-btn"));
    scroll.scrollTop = 18;
    fireEvent.click(screen.getByTestId("mastery-composer-textbook-pill"));
    await waitFor(() => expect(mocks.openTextbook).toHaveBeenCalled());
    expect(scroll.scrollTop).toBe(18);
  });

  it("Item 1 & 2: defaults composer to 40px capsule in STEM study mode, expands on / or pill click, collapses cleanly, and suppresses ghost empty state + duplicate ModeSwitch", async () => {
    mocks.startStepScaffoldSession.mockResolvedValueOnce(makeScaffoldSession());

    const { container } = render(<MasteryStudy pathId="path_h_phys" />);

    // Item 2: No ghost "Next up" empty state, stage column uses max-w-[780px], no duplicate ModeSwitch
    expect(screen.queryByText("Next up")).toBeNull();
    const chatCol = container.querySelector('[data-chat-column="true"]');
    expect(chatCol?.className).toContain("max-w-[780px]");
    expect(chatCol?.className).toContain("pb-12");
    expect(screen.queryByRole("tab", { name: "Outline" })).toBeNull();

    // Launch step scaffold card -> composer collapses into the 40px bottom capsule
    fireEvent.click(screen.getByTestId("launch-step-scaffold-btn"));
    await waitFor(() =>
      expect(screen.getByTestId("step-scaffold-card")).toBeInTheDocument(),
    );
    expect(screen.getByTestId("mastery-composer-capsule")).toBeInTheDocument();
    expect(screen.queryByTestId("mock-mastery-composer")).toBeNull();

    // Pressing "/" inside an <input> must NOT expand the composer
    const stepInput = screen.getByTestId("step-answer-input");
    fireEvent.keyDown(stepInput, { key: "/" });
    expect(screen.queryByTestId("mock-mastery-composer")).toBeNull();

    // Pressing "/" outside input expands composer and focuses textarea
    fireEvent.keyDown(window, { key: "/" });
    await waitFor(() => {
      const panel = screen.getByTestId("mastery-composer-panel");
      expect(
        within(panel).getByTestId("mock-mastery-composer"),
      ).toHaveAttribute("data-compact", "true");
    });
    expect(mocks.focusComposer).toHaveBeenCalled();

    // Manual collapse button folds back to capsule
    fireEvent.click(screen.getByTestId("mastery-composer-collapse-btn"));
    expect(screen.getByTestId("mastery-composer-capsule")).toBeInTheDocument();
    expect(screen.queryByTestId("mock-mastery-composer")).toBeNull();

    // Clicking textbook pill expands and triggers openTextbookRef
    fireEvent.click(screen.getByTestId("mastery-composer-textbook-pill"));
    await waitFor(() => expect(mocks.openTextbook).toHaveBeenCalled());

    // TextbookEntry compact=true hides 2-line helper while default compact=false keeps it for /chat
    const defaultEntry = render(<TextbookEntry name="" onChoose={vi.fn()} />);
    expect(
      defaultEntry.getByText(/Choose a textbook to ask about its content/),
    ).toBeInTheDocument();
    defaultEntry.unmount();

    const compactEntry = render(
      <TextbookEntry name="" onChoose={vi.fn()} compact />,
    );
    expect(
      compactEntry.queryByText(/Choose a textbook to ask about its content/),
    ).toBeNull();
  });

  it("Item 3: StudyOutline supports free-jump click, collapse/expand with counts, keyword filter, M0 dedup, and non-blocking prereq callout", async () => {
    const topic = makeTopic();
    const onSelectPoint = vi.fn();

    const outlineRender = render(
      <StudyOutline
        topic={topic}
        bookId="path_h_phys"
        currentPointId="h_phys.u01.t01.s01"
        collapsed={false}
        onToggleCollapsed={vi.fn()}
        onSelectPoint={onSelectPoint}
      />,
    );

    // M0 subtitle deduplication: module name already contains "前置补齐", so m0GroupLabel is not duplicated
    expect(outlineRender.queryByText("Foundation Bridge (M0)")).toBeNull();

    // Per-module count badge
    expect(screen.getByTestId("study-outline-module-count-u01")).toHaveTextContent("0/2");

    // Collapse & re-expand unit u01
    fireEvent.click(screen.getByTestId("study-outline-module-toggle-u01"));
    expect(screen.queryByTestId("study-outline-point-h_phys.u01.t01.s01")).toBeNull();
    fireEvent.click(screen.getByTestId("study-outline-module-toggle-u01"));
    expect(screen.getByTestId("study-outline-point-h_phys.u01.t01.s01")).toBeInTheDocument();

    // Keyword filter narrows list & clear restores
    const filterInput = screen.getByTestId("study-outline-filter-input");
    fireEvent.change(filterInput, { target: { value: "牛顿" } });
    expect(screen.queryByTestId("study-outline-point-h_phys.u01.t01.s01")).toBeNull();
    expect(screen.getByTestId("study-outline-point-h_phys.u02.t01.s01")).toBeInTheDocument();
    fireEvent.change(filterInput, { target: { value: "不存在的条目" } });
    expect(screen.getByTestId("study-outline-filter-empty")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("study-outline-filter-clear"));
    expect(screen.getByTestId("study-outline-point-h_phys.u01.t01.s01")).toBeInTheDocument();

    // Clicking point fires onSelectPoint
    fireEvent.click(screen.getByTestId("study-outline-point-h_phys.u01.t02.s01"));
    expect(onSelectPoint).toHaveBeenCalledWith(
      expect.objectContaining({ id: "h_phys.u01.t02.s01" }),
      expect.objectContaining({ id: "u01" }),
    );
    outlineRender.unmount();

    // MasteryStudy wires non-blocking prereq callout + 1-click prereq jump
    mocks.startStepScaffoldSession.mockResolvedValue(
      makeScaffoldSession({ atlas_kc_id: "h_phys.u01.t01.s01" }),
    );
    render(<MasteryStudy pathId="path_h_phys" />);

    const callout = await screen.findByTestId("stem-prereq-callout");
    expect(callout).toHaveTextContent("比例换算");
    expect(callout.querySelector(".katex")).not.toBeNull();
    // Card remains unlocked (non-blocking)
    expect(screen.getByTestId("launch-step-scaffold-btn")).not.toBeDisabled();

    // Jump to prerequisite launches M0 KC
    fireEvent.click(screen.getByTestId("stem-prereq-jump-btn"));
    await waitFor(() =>
      expect(mocks.startStepScaffoldSession).toHaveBeenCalledWith(
        "path_h_phys",
        expect.objectContaining({ atlas_kc_id: "h_phys.m0.s01", mode: "L1" }),
        "ws-p3",
      ),
    );
  });

  it("Item 3 regression: StudyOutline filter matches KaTeX-wrapped chemistry/biology formulas (Ksp, NaHSO4, 18O)", () => {
    const chemTopic = makeTopic();
    chemTopic.atlas_subject_id = "h_chem";
    chemTopic.map.modules = [
      {
        id: "u01",
        name: "第一单元 水溶液中的离子反应与平衡",
        objective: "",
        order: 1,
        mastered: 0,
        total: 4,
        knowledge_points: [
          makePoint({
            id: "h_chem.u01.t01.s01",
            name: "沉淀溶解平衡 $K_{\\text{sp}}$",
          }),
          makePoint({
            id: "h_chem.u01.t01.s02",
            name: "难溶电解质 $K_{\\mathrm{sp}}$ 计算",
          }),
          makePoint({
            id: "h_chem.u01.t02.s01",
            name: "硫酸氢钠 $\\text{NaHSO}_4$",
          }),
          makePoint({
            id: "h_bio.u01.t01.s01",
            name: "$^{18}\\text{O}$ 示踪",
          }),
        ],
      },
    ];

    render(
      <StudyOutline
        topic={chemTopic}
        bookId="path_h_chem"
        currentPointId="h_chem.u01.t01.s01"
        collapsed={false}
        onToggleCollapsed={vi.fn()}
      />,
    );

    const filterInput = screen.getByTestId("study-outline-filter-input");

    fireEvent.change(filterInput, { target: { value: "Ksp" } });
    expect(screen.getByTestId("study-outline-point-h_chem.u01.t01.s01")).toBeInTheDocument();
    expect(screen.getByTestId("study-outline-point-h_chem.u01.t01.s02")).toBeInTheDocument();
    expect(screen.queryByTestId("study-outline-point-h_chem.u01.t02.s01")).toBeNull();
    expect(screen.queryByTestId("study-outline-point-h_bio.u01.t01.s01")).toBeNull();

    fireEvent.change(filterInput, { target: { value: "NaHSO4" } });
    expect(screen.getByTestId("study-outline-point-h_chem.u01.t02.s01")).toBeInTheDocument();
    expect(screen.queryByTestId("study-outline-point-h_chem.u01.t01.s01")).toBeNull();

    fireEvent.change(filterInput, { target: { value: "18O" } });
    expect(screen.getByTestId("study-outline-point-h_bio.u01.t01.s01")).toBeInTheDocument();
    expect(screen.queryByTestId("study-outline-point-h_chem.u01.t01.s01")).toBeNull();
    expect(screen.queryByTestId("study-outline-point-h_chem.u01.t02.s01")).toBeNull();
  });

  it("Item 4: clarifies active-practice badge, renders KaTeX across completed-step '$ 4\\,\\text{m}$' / kc_name_zh / unit_suffix / remediation.tag, and wires post-L2 next-step loop", async () => {
    const onContinueNextPoint = vi.fn();
    const onStartMode = vi.fn();
    const onAskTutorDeepDive = vi.fn();

    let callCount = 0;
    const onSubmitStep = vi.fn(
      async (req: StepSubmitRequest): Promise<StepSubmitResponse> => {
        callCount += 1;
        if (callCount === 1) {
          return {
            session_id: req.session_id,
            step_id: req.step_id,
            step_index: 1,
            is_correct: false,
            sub_scaffold_correct: null,
            hint_level_used: 0,
            misconception_code: "hp_unit_trap",
            misconception_tag_zh: "单位漏写 $\\text{m}$",
            bridge_zh: "注意长度单位 $\\text{m}$。",
            bridge_en: "Watch unit $\\text{m}$.",
            feedback_zh: "再试一次。",
            feedback_en: "Try again.",
            grading_tier: "symbolic",
            next_step_index: 0,
            session_completed: false,
            independent_pass: false,
            mastery_updated: false,
            mastery_tier: "unseen",
            verified_attempts_incremented: false,
            phase: "p4_l1_scaffold",
            rollback_target_phase: "",
            rollback_step_index: null,
            confidence: null,
            cbm_quadrant: "",
          };
        }
        if (callCount === 2) {
          return {
            session_id: req.session_id,
            step_id: req.step_id,
            step_index: 1,
            is_correct: true,
            sub_scaffold_correct: null,
            hint_level_used: 0,
            misconception_code: "",
            misconception_tag_zh: "",
            bridge_zh: "",
            bridge_en: "",
            feedback_zh: "",
            feedback_en: "",
            grading_tier: "symbolic",
            next_step_index: 1,
            session_completed: false,
            independent_pass: false,
            mastery_updated: false,
            mastery_tier: "unseen",
            verified_attempts_incremented: false,
            phase: "p4_l1_scaffold",
            rollback_target_phase: "",
            rollback_step_index: null,
            confidence: null,
            cbm_quadrant: "",
          };
        }
        return {
          session_id: req.session_id,
          step_id: req.step_id,
          step_index: 2,
          is_correct: true,
          sub_scaffold_correct: null,
          hint_level_used: 0,
          misconception_code: "",
          misconception_tag_zh: "",
          bridge_zh: "",
          bridge_en: "",
          feedback_zh: "",
          feedback_en: "",
          grading_tier: "symbolic",
          next_step_index: 2,
          session_completed: true,
          independent_pass: true,
          mastery_updated: true,
          mastery_tier: "provisional_mastered",
          verified_attempts_incremented: true,
          phase: "p5_l2_transfer",
          rollback_target_phase: "",
          rollback_step_index: null,
          confidence: "certain",
          cbm_quadrant: "calibrated_right",
        };
      },
    );

    const { container, rerender } = render(
      <StepScaffoldCard
        pathId="path_h_phys"
        session={makeScaffoldSession({
          mastery_tier: "unseen",
          completed: false,
        })}
        onSubmitStep={onSubmitStep}
        onStartMode={onStartMode}
        nextRecommendedPoint={{
          id: "h_phys.u01.t02.s01",
          name: "速度时间关系 $v = v_0 + at$",
          isNextModule: false,
        }}
        onContinueNextPoint={onContinueNextPoint}
        onAskTutorDeepDive={onAskTutorDeepDive}
      />,
    );

    // Active unseen practice shows "Practicing" instead of "Not started",
    // and hides `=`-bearing title formulas per R7 while solving
    expect(screen.getByTestId("step-scaffold-mastery-badge")).toHaveTextContent(
      "Practicing",
    );
    expect(screen.getByTestId("step-scaffold-title")).toHaveTextContent("自由落体位移");
    expect(screen.getByTestId("step-scaffold-title").textContent ?? "").not.toContain("gt^2");
    expect(container.querySelector("h2 .katex")).toBeNull();
    expect(container.querySelector(".katex-error")).toBeNull();

    // Wrong answer -> remediation tag renders KaTeX (no raw $\text{m}$)
    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "99" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    const callout = await screen.findByTestId("step-remediation-callout");
    expect(callout.querySelector(".katex")).not.toBeNull();
    expect(callout.textContent ?? "").not.toContain("$\\text{m}$");

    // Pass step 1 -> completed row renders "4 m" via KaTeX with zero raw "$ 4\,\text{m}$"
    fireEvent.change(screen.getByTestId("step-answer-input"), {
      target: { value: "0.8" },
    });
    fireEvent.click(screen.getByTestId("step-submit-btn"));
    const completedRow = await screen.findByTestId("step-completed-row-1");
    expect(completedRow.querySelector(".katex")).not.toBeNull();
    expect(completedRow.textContent ?? "").not.toContain("$");

    // Re-render completed L2 session -> Post-L2 gentle next-step action bar
    rerender(
      <StepScaffoldCard
        pathId="path_h_phys"
        session={makeScaffoldSession({
          mode: "L2",
          phase: "p5_l2_transfer",
          mastery_tier: "provisional_mastered",
          completed: true,
          independent_pass: true,
        })}
        onStartMode={onStartMode}
        nextRecommendedPoint={{
          id: "h_phys.u01.t02.s01",
          name: "速度时间关系 $v = v_0 + at$",
          isNextModule: false,
        }}
        onContinueNextPoint={onContinueNextPoint}
        onAskTutorDeepDive={onAskTutorDeepDive}
      />,
    );

    const nextBtn = screen.getByTestId("step-next-lesson-btn");
    expect(container.querySelector("h2 .katex")).not.toBeNull();
    expect(container.querySelector(".katex-error")).toBeNull();
    expect(nextBtn.querySelector(".katex")).not.toBeNull();
    expect(nextBtn.textContent ?? "").not.toContain("$");
    fireEvent.click(nextBtn);
    expect(onContinueNextPoint).toHaveBeenCalledWith("h_phys.u01.t02.s01");

    fireEvent.click(screen.getByTestId("step-retry-l2-btn"));
    expect(onStartMode).toHaveBeenCalledWith("L2");

    fireEvent.click(screen.getByTestId("step-ask-ai-btn"));
    expect(onAskTutorDeepDive).toHaveBeenCalledWith(
      expect.stringContaining("自由落体位移"),
    );
  });

  it("Item 5: CurriculumPacingDrawer renders 4 goal-specific strategy panels and submits current_school_unit_id & target_exam_date", async () => {
    const basePlan: WeeklyPacingPlanResponse = {
      path_id: "path_h_phys",
      subject_id: "h_phys",
      week_start: "2026-12-01",
      study_goal: "sync_class",
      weekly_minutes_budget: 180,
      study_days_per_week: 5,
      daily_budget_minutes: 36,
      target_exam_date: null,
      current_school_unit_id: "u01",
      active_unfolded_tiers: ["A", "B"],
      overdue_cap_applied: false,
      deferred_overdue_count: 0,
      deferred_c_tier_kcs: [],
      burnout_rescheduled: false,
      burnout_notice_zh: "",
      burnout_notice_en: "",
      days: [
        {
          day_index: 1,
          budget_minutes: 36,
          buckets: { new_min: 18, interleave_min: 10, delayed_min: 8 },
          m0_patch_kcs: [],
          new_lesson_kcs: ["h_phys.u01.t01.s01"],
          interleave_review_kcs: [],
          delayed_recall_kcs: [],
          unit_checkpoint_id: null,
        },
      ],
    };

    let livePlan = { ...basePlan };
    const onUpdatePreferences = vi.fn(
      async (req: PacingPreferencesUpdateRequest): Promise<WeeklyPacingPlanResponse> => {
        livePlan = {
          ...livePlan,
          ...(req.study_goal ? { study_goal: req.study_goal } : {}),
          ...(req.current_school_unit_id !== undefined
            ? { current_school_unit_id: req.current_school_unit_id }
            : {}),
          ...(req.target_exam_date !== undefined
            ? { target_exam_date: req.target_exam_date }
            : {}),
          ...(req.active_unfolded_tiers
            ? { active_unfolded_tiers: req.active_unfolded_tiers }
            : {}),
        };
        return livePlan;
      },
    );
    const onNavigateToDiagnosis = vi.fn();

    render(
      <CurriculumPacingDrawer
        open
        onClose={vi.fn()}
        pathId="path_h_phys"
        plan={basePlan}
        modules={makeTopic().map.modules}
        kcLabelMap={{
          "h_phys.u01.t01.s01": "自由落体位移 $h = \\frac{1}{2}gt^2$",
        }}
        onUpdatePreferences={onUpdatePreferences}
        onNavigateToDiagnosis={onNavigateToDiagnosis}
      />,
    );

    // KC pill renders KaTeX with zero raw '$'
    const kcPill = screen.getByTestId("pacing-kc-pill-1-0");
    expect(kcPill.querySelector(".katex")).not.toBeNull();
    expect(kcPill.textContent ?? "").not.toContain("$");

    // 1. sync_class unit selector (M0 excluded, u01 + u02 present)
    const unitSelect = screen.getByTestId("pacing-school-unit-select") as HTMLSelectElement;
    expect(within(unitSelect).queryByText(/前置补齐/)).toBeNull();
    fireEvent.change(unitSelect, { target: { value: "u02" } });
    await waitFor(() =>
      expect(onUpdatePreferences).toHaveBeenCalledWith({
        study_goal: "sync_class",
        current_school_unit_id: "u02",
      }),
    );

    // 2. self_study inline tier toggle
    fireEvent.click(screen.getByTestId("pacing-goal-self_study"));
    const tierBtn = await screen.findByTestId("pacing-self-study-tier-btn");
    fireEvent.click(tierBtn);
    await waitFor(() =>
      expect(onUpdatePreferences).toHaveBeenCalledWith({
        active_unfolded_tiers: ["A", "B", "C"],
      }),
    );

    // 3. remediate_gaps -> diagnosis CTA
    fireEvent.click(screen.getByTestId("pacing-goal-remediate_gaps"));
    const diagBtn = await screen.findByTestId("pacing-goto-diagnosis-btn");
    fireEvent.click(diagBtn);
    expect(onNavigateToDiagnosis).toHaveBeenCalled();

    // 4. exam_sprint -> date picker & countdown badge
    fireEvent.click(screen.getByTestId("pacing-goal-exam_sprint"));
    const dateInput = await screen.findByTestId("pacing-exam-date-input");
    fireEvent.change(dateInput, { target: { value: "2027-06-07" } });
    await waitFor(() =>
      expect(onUpdatePreferences).toHaveBeenCalledWith({
        study_goal: "exam_sprint",
        target_exam_date: "2027-06-07",
      }),
    );
    expect(await screen.findByTestId("pacing-exam-countdown")).toHaveTextContent(
      /days until exam/,
    );
  });

  it("Item 5 regression: CurriculumPacingDrawer strips KaTeX formatting commands from unit <select> labels", () => {
    const chemModules: MapModule[] = [
      {
        id: "u01",
        name: "第一单元 沉淀溶解平衡 $K_{\\text{sp}}$",
        objective: "",
        order: 1,
        mastered: 0,
        total: 1,
        knowledge_points: [],
      },
    ];
    render(
      <CurriculumPacingDrawer
        open
        onClose={vi.fn()}
        pathId="path_h_chem"
        plan={{
          path_id: "path_h_chem",
          subject_id: "h_chem",
          week_start: "2026-12-01",
          study_goal: "sync_class",
          weekly_minutes_budget: 180,
          study_days_per_week: 5,
          daily_budget_minutes: 36,
          target_exam_date: null,
          current_school_unit_id: "u01",
          active_unfolded_tiers: ["A", "B"],
          overdue_cap_applied: false,
          deferred_overdue_count: 0,
          deferred_c_tier_kcs: [],
          burnout_rescheduled: false,
          burnout_notice_zh: "",
          burnout_notice_en: "",
          days: [],
        }}
        modules={chemModules}
      />,
    );
    const select = screen.getByTestId("pacing-school-unit-select");
    expect(within(select).getByText("第一单元 沉淀溶解平衡 Ksp")).toBeInTheDocument();
  });

  it("Item 6: merged phase3_ui keys in en/zh app.json have 100% key & placeholder parity, cover every TSX phase3_ui key, and contain zero forbidden jargon", () => {
    const enKeys = Object.keys(appEn)
      .filter((k) => k.startsWith("phase3_ui."))
      .sort();
    const zhKeys = Object.keys(appZh)
      .filter((k) => k.startsWith("phase3_ui."))
      .sort();
    expect(enKeys.length).toBeGreaterThanOrEqual(51);
    expect(enKeys).toEqual(zhKeys);

    const extractPlaceholders = (text: string) =>
      [...text.matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]).sort();

    for (const key of enKeys) {
      const enVal = appEn[key as keyof typeof appEn];
      const zhVal = appZh[key as keyof typeof appZh];
      expect(enVal.trim().length).toBeGreaterThan(0);
      expect(zhVal.trim().length).toBeGreaterThan(0);
      expect(extractPlaceholders(enVal)).toEqual(extractPlaceholders(zhVal));
      expect(enVal).not.toMatch(FORBIDDEN_UI_TERMS_RE);
      expect(zhVal).not.toMatch(FORBIDDEN_UI_TERMS_RE);
      expect(enVal).not.toMatch(FORBIDDEN_SLASH_LEVELS_RE);
      expect(zhVal).not.toMatch(FORBIDDEN_SLASH_LEVELS_RE);
    }

    const webRoot = process.cwd();
    const filesToCheck = [
      "components/space/learning/MasteryStudy.tsx",
      "components/space/learning/StudyOutline.tsx",
      "components/space/learning/StepScaffoldCard.tsx",
      "components/space/learning/CurriculumPacingDrawer.tsx",
      "features/pedagogy/components/StemQuickSymbolBar.tsx",
    ];
    for (const rel of filesToCheck) {
      const src = fs.readFileSync(path.join(webRoot, rel), "utf8");
      for (const hit of src.matchAll(/"(phase3_ui\.[a-zA-Z0-9_.]+)"/g)) {
        const key = hit[1];
        expect(appEn).toHaveProperty(key);
        expect(appZh).toHaveProperty(key);
      }
    }
  });
});
