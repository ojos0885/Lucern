import React from "react";
import {
  cleanup,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { useMasteryStudySession } from "@/hooks/useMasteryStudySession";
import { MasteryStudy } from "@/components/space/learning/MasteryStudy";
import type { MasteryTopic, StepScaffoldSessionResponse } from "@/lib/learning-api";

const mocks = vi.hoisted(() => ({
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  fetchMasteryTopic: vi.fn(),
  fetchStemSubjectOutline: vi.fn(),
  renderLesson: vi.fn(),
  fetchMasteryTopicSessions: vi.fn(),
  fetchMasteryAskHint: vi.fn().mockResolvedValue(""),
  fetchWeeklyPacingPlan: vi.fn().mockResolvedValue(null),
  startStepScaffoldSession: vi.fn(),
  chatState: {
    messages: [] as unknown[],
    selectedBranches: {},
    isStreaming: false,
    sessionId: null as string | null,
    sessionKey: "draft_1",
    workspaceMode: "mastery_path",
    masteryPathId: "path_h_math",
    masterySessionMode: "study",
    workspaceId: "ws_1",
    activeCapability: "",
    language: "zh",
    knowledgeBases: [],
  },
  newSession: vi.fn().mockReturnValue("draft_1"),
  configureSession: vi.fn(),
  loadSession: vi.fn().mockResolvedValue(undefined),
  showCachedSession: vi.fn().mockReturnValue(false),
  sendMessage: vi.fn(),
  setMasterySessionMode: vi.fn(),
}));

vi.mock("@/features/pedagogy/transport/stem-atlas-api", async (orig) => ({
  ...(await orig<typeof import("@/features/pedagogy/transport/stem-atlas-api")>()),
  fetchStemSubjectOutline: (...args: unknown[]) => mocks.fetchStemSubjectOutline(...args),
}));

vi.mock("@/features/whiteboard/components/WhiteboardLectureStage", () => ({
  WhiteboardLectureStage: ({ kpId, kpTitle }: { kpId: string; kpTitle: string }) => {
    mocks.renderLesson(kpId);
    return <div data-testid="loaded-lecture">{kpTitle}</div>;
  },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.routerPush, replace: mocks.routerReplace }),
  usePathname: () => "/learning/mastery/path_h_math/sessions/new",
  useSearchParams: () => new URLSearchParams("kc=h_math.u01.t01.s1&stage=practice"),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...rest
  }: {
    href: string;
    children: React.ReactNode;
    [k: string]: unknown;
  }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock("@/lib/learning-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    fetchMasteryTopic: (...args: unknown[]) => mocks.fetchMasteryTopic(...args),
    fetchMasteryTopicSessions: (...args: unknown[]) =>
      mocks.fetchMasteryTopicSessions(...args),
    fetchMasteryAskHint: (...args: unknown[]) => mocks.fetchMasteryAskHint(...args),
    fetchWeeklyPacingPlan: (...args: unknown[]) =>
      mocks.fetchWeeklyPacingPlan(...args),
    startStepScaffoldSession: (...args: unknown[]) =>
      mocks.startStepScaffoldSession(...args),
    fetchOfflineKcPack: vi.fn().mockResolvedValue(null),
  };
});

vi.mock("@/hooks/useMasteryPathActivity", () => ({
  useMasteryPathActivity: () => ({ revision: 1, signal: 0, refresh: vi.fn() }),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: mocks.chatState,
    newSession: mocks.newSession,
    configureSession: mocks.configureSession,
    loadSession: mocks.loadSession,
    showCachedSession: mocks.showCachedSession,
    sendMessage: mocks.sendMessage,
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
    setMasterySessionMode: mocks.setMasterySessionMode,
  }),
}));

vi.mock("@/features/pedagogy/transport/guidance-policy-api", async (orig) => {
  const actual = await orig<
    typeof import("@/features/pedagogy/transport/guidance-policy-api")
  >();
  return {
    ...actual,
    getGuidancePolicy: vi.fn().mockResolvedValue(null),
  };
});

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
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

function makeTopic(pathId: string, subjectId: string, kcId: string, kcName: string): MasteryTopic {
  return {
    path_id: pathId,
    name: subjectId,
    atlas_subject_id: subjectId,
    placement_completed: true,
    content_workspace_id: "ws_1",
    metadata: {
      path_id: pathId,
      goal: subjectId,
      description: "",
      emoji: "",
      map_seed: 1,
      status: "active",
      created_at: 100,
      updated_at: 100,
    },
    sources: [],
    path_revision: 1,
    learner_profile: null,
    session_count: 0,
    map: {
      name: subjectId,
      counts: { mastered: 0, learning: 1, new: 0, total: 1 },
      due_reviews: 0,
      complete: false,
      modules: [
        {
          id: "u01",
          name: "Unit 1",
          objective: "",
          order: 1,
          mastered: 0,
          total: 1,
          knowledge_points: [
            {
              id: kcId,
              name: kcName,
              type: "concept",
              status: "learning",
              mastery: 0.2,
              prerequisite_ids: [],
              topic_source_ids: [],
              mastery_source: "",
              override_note: "",
              deferred: false,
              decay_warning: false,
              review_lapse_streak: 0,
            },
          ],
        },
      ],
    },
    next: {
      action: "study",
      knowledge_point_id: kcId,
      knowledge_point_name: kcName,
      knowledge_point_type: "concept",
      status: "learning",
      gate: "quantitative",
      mastery: 0.2,
      threshold: 0.85,
      reason: "",
      forgetting_risk: 0.1,
      pending_prompt: "",
      session_id: "",
    },
    reviews: [],
    updated_at: 100,
  } as MasteryTopic;
}

function makeStepSession(pathId: string, kcId: string, kcName: string): StepScaffoldSessionResponse {
  return {
    session_id: `step_sess_${kcId}`,
    path_id: pathId,
    problem_id: `prob_${kcId}`,
    atlas_kc_id: kcId,
    subject_id: pathId.replace("path_", ""),
    unit_id: "u01",
    kc_name_zh: kcName,
    mode: "L1",
    phase: "p4_l1_scaffold",
    discipline_family: "math",
    mastery_tier: "practiced_assisted",
    stem_zh: `求解 ${kcName}`,
    stem_en: `Solve ${kcName}`,
    angle: "standard",
    unseen: false,
    explicit_worked_example_mode: false,
    can_use_hints: true,
    cbm_required: false,
    current_step_index: 0,
    total_steps: 1,
    completed_step_ids: [],
    hint_levels_used: {},
    steps: [
      {
        step_id: "s1",
        step_index: 1,
        kc_id: kcId,
        prompt_zh: "第一步",
        prompt_en: "Step 1",
        answer_type: "numeric",
        options: [],
        quantity_kind: "default",
        enforce_target_unit: false,
        unit_suffix: null,
        completed: false,
        hint_level_used: 0,
        max_hints: 2,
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
    visualizer_html: "",
    diagram_svg: "",
  };
}

beforeAll(() => {
  initI18n("zh");
});

beforeEach(() => {
  vi.clearAllMocks();
  mocks.fetchMasteryAskHint.mockResolvedValue("");
  mocks.fetchWeeklyPacingPlan.mockResolvedValue(null);
  mocks.chatState.sessionId = null;
  mocks.chatState.sessionKey = "draft_1";
  mocks.chatState.masteryPathId = "path_h_math";
  mocks.chatState.masterySessionMode = "study";
  mocks.newSession.mockReturnValue("draft_1");
  mocks.loadSession.mockResolvedValue(undefined);
  mocks.showCachedSession.mockReturnValue(false);
});

afterEach(() => {
  cleanup();
});

describe("Track C: Direct-Link /sessions/new?kc=...&stage=practice Fix", () => {
  it("treats routeSessionId='new' as a new draft session without topic-mismatch error and preserves query params", async () => {
    const topic = makeTopic("path_h_math", "h_math", "h_math.u01.t01.s1", "集合定义");
    mocks.fetchMasteryTopic.mockResolvedValue(topic);

    window.history.replaceState(
      null,
      "",
      "/learning/mastery/path_h_math/sessions/new?kc=h_math.u01.t01.s1&stage=practice",
    );

    const { result, rerender } = renderHook(() =>
      useMasteryStudySession("path_h_math", "new", "", "study"),
    );

    await waitFor(() => {
      expect(mocks.newSession).toHaveBeenCalledWith(
        expect.objectContaining({
          masteryPathId: "path_h_math",
          masterySessionMode: "study",
        }),
      );
    });
    expect(mocks.fetchMasteryTopicSessions).not.toHaveBeenCalled();
    expect(result.current.sessionError).toBeNull();

    // Promoting draft to persisted session updates URL while keeping kc & stage
    mocks.chatState.sessionId = "sess_persisted_1";
    rerender();

    await waitFor(() => {
      expect(window.location.pathname).toBe("/learning/mastery/path_h_math/sessions/sess_persisted_1");
    });
    expect(mocks.routerReplace).not.toHaveBeenCalled();
    expect(mocks.loadSession).not.toHaveBeenCalled();
    const replaced = window.location.pathname + window.location.search;
    expect(replaced).toContain("/learning/mastery/path_h_math/sessions/sess_persisted_1");
    expect(replaced).toContain("kc=h_math.u01.t01.s1");
    expect(replaced).toContain("stage=practice");
  });

  it("still enforces topic ownership for real non-'new' session IDs", async () => {
    const topic = makeTopic("path_h_math", "h_math", "h_math.u01.t01.s1", "集合定义");
    mocks.fetchMasteryTopic.mockResolvedValue(topic);
    mocks.fetchMasteryTopicSessions.mockResolvedValue([
      { session_id: "sess_belongs_here" },
    ]);

    const { result } = renderHook(() =>
      useMasteryStudySession("path_h_math", "sess_other_topic_999", "", "study"),
    );

    await waitFor(() => {
      expect(result.current.sessionError).toBe(
        initI18n("zh").t("This session belongs to a different topic. Open a session from this topic instead."),
      );
    });
  });

  it("opens the selected optional lesson without momentarily mounting the scheduled one", async () => {
    const first = "h_chem.u01.t01.s1";
    const next = "h_chem.u01.t01.s2";
    mocks.chatState.masteryPathId = "path_h_chem";
    mocks.fetchMasteryTopic.mockResolvedValue(makeTopic("path_h_chem", "h_chem", next, "胶体"));
    mocks.fetchStemSubjectOutline.mockResolvedValue({
      subject_id: "h_chem",
      units: [{ topics: [{ sub_kcs: [{ sub_kc_id: first, name_zh: "同素异形体" }] }] }],
    });
    render(
      <MasteryStudy pathId="path_h_chem" routeSessionId="new" initialKcId={first} initialStage="learn" />,
    );
    expect(await screen.findByTestId("loaded-lecture")).toHaveTextContent("同素异形体");
    expect(mocks.renderLesson).toHaveBeenCalledWith(first);
    expect(mocks.renderLesson).not.toHaveBeenCalledWith(next);
    expect(mocks.startStepScaffoldSession).not.toHaveBeenCalled();
  });

  it("MasteryStudy auto-launches StepScaffold practice for direct links without directorSessionId and across subject switches", async () => {
    const mathTopic = makeTopic("path_h_math", "h_math", "h_math.u01.t01.s1", "集合定义");
    const chemTopic = makeTopic("path_h_chem", "h_chem", "h_chem.u02.t03.s1", "物质的量");

    mocks.fetchMasteryTopic.mockImplementation(async (pid: string) =>
      pid === "path_h_chem" ? chemTopic : mathTopic,
    );
    mocks.startStepScaffoldSession.mockImplementation(
      async (pid: string, body: { atlas_kc_id: string }) =>
        makeStepSession(
          pid,
          body.atlas_kc_id,
          pid === "path_h_chem" ? "物质的量" : "集合定义",
        ),
    );

    const { rerender } = render(
      <MasteryStudy
        pathId="path_h_math"
        routeSessionId="new"
        initialKcId="h_math.u01.t01.s1"
        initialStage="practice"
      />,
    );

    await waitFor(() => {
      expect(mocks.startStepScaffoldSession).toHaveBeenCalledWith(
        "path_h_math",
        expect.objectContaining({ atlas_kc_id: "h_math.u01.t01.s1", mode: "L1" }),
        "ws_1",
      );
    });
    expect(await screen.findByTestId("step-scaffold-card")).toBeInTheDocument();
    expect(screen.queryByText(/属于另一个主题|belongs to a different topic/i)).toBeNull();

    // Cross-subject switch to h_chem
    mocks.chatState.masteryPathId = "path_h_chem";
    rerender(
      <MasteryStudy
        pathId="path_h_chem"
        routeSessionId="new"
        initialKcId="h_chem.u02.t03.s1"
        initialStage="practice"
      />,
    );

    await waitFor(() => {
      expect(mocks.startStepScaffoldSession).toHaveBeenCalledWith(
        "path_h_chem",
        expect.objectContaining({ atlas_kc_id: "h_chem.u02.t03.s1", mode: "L1" }),
        "ws_1",
      );
    });
    expect(await screen.findByTestId("step-scaffold-card")).toBeInTheDocument();
  });
});
