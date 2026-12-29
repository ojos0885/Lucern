import React, { useState } from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PageChromeProvider, usePageSlotRef } from "@/components/layout/PageChrome";
import { MasteryPathCrumb } from "@/components/layout/instance-crumbs";
import { LearningBoard } from "@/components/space/learning/LearningBoard";
import { MasteryStudy } from "@/components/space/learning/MasteryStudy";
import { ModuleOutline } from "@/components/space/learning/ModuleOutline";
import { PrerequisiteGraph } from "@/components/space/learning/PrerequisiteGraph";
import { StudyOutline } from "@/components/space/learning/StudyOutline";
import { SubjectCockpitBar } from "@/components/space/learning/SubjectCockpitBar";
import type {
  BoardModule,
  MapKnowledgePoint,
  MasteryMap,
  MasteryTopic,
  ObjectiveReport,
} from "@/lib/learning-api";

const mocks = vi.hoisted(() => ({
  fetchObjectiveReport: vi.fn(),
  masteryTopic: null as MasteryTopic | null,
}));

vi.mock("@/lib/learning-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/learning-api")>();
  return {
    ...actual,
    fetchObjectiveReport: (...args: unknown[]) => mocks.fetchObjectiveReport(...args),
  };
});

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: {
      messages: [],
      selectedBranches: {},
      isStreaming: false,
      sessionId: null,
      workspaceId: "ws-m3",
      activeCapability: "",
      language: "zh",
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
    topic: mocks.masteryTopic,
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

function makePoint(
  overrides: Partial<MapKnowledgePoint> & Pick<MapKnowledgePoint, "id" | "name">,
): MapKnowledgePoint {
  return {
    prerequisite_ids: [],
    type: "concept",
    topic_source_ids: [],
    status: "learning",
    mastery: 0.4,
    mastery_source: "",
    override_note: "",
    ...overrides,
  };
}

function makeReport(id: string, name: string): ObjectiveReport {
  return {
    id,
    name,
    type: "concept",
    module_name: "质点运动学 $v = s / t$",
    status: "learning",
    gate: "quantitative",
    mastered: false,
    assessed_mastered: false,
    mastery_source: "",
    override_note: "",
    mastery: 0.4,
    threshold: 0.8,
    attempts: [],
    correct_count: 0,
    explanation: "",
    review: null,
    evidence: [],
    errors: [],
  };
}

function makeMathTopic(): MasteryTopic {
  const kp1 = makePoint({
    id: "kp_1",
    name: "平均速度 $v = s / t$",
    status: "mastered",
    mastery: 1,
  });
  const kp2 = makePoint({
    id: "kp_2",
    name: "单位换算 $\\text{m/s}$ 与负底数幂 $(-a)^n$",
    prerequisite_ids: ["kp_1"],
    status: "learning",
    mastery: 0.5,
  });
  const map: MasteryMap = {
    name: "运动学基础 $v = s / t$",
    counts: { mastered: 1, learning: 1, new: 0, total: 2 },
    due_reviews: 0,
    complete: false,
    modules: [
      {
        id: "mod_1",
        name: "质点运动学 $v = s / t$ 与能量 $$E = mc^2$$",
        objective: "掌握单位换算 $\\text{m/s}$ 与幂运算 $(-a)^n$。",
        order: 1,
        mastered: 1,
        total: 2,
        knowledge_points: [kp1, kp2],
      },
    ],
  };

  return {
    path_id: "path_m3_math_phys",
    name: "高中物理与数学 $v = s / t$",
    metadata: { status: "active", goal: "掌握 $v = s / t$" },
    sources: [],
    path_revision: 1,
    learner_profile: null,
    session_count: 0,
    map,
    next: {
      action: "detour_patch",
      knowledge_point_id: "kp_2",
      knowledge_point_name: "单位换算 $\\text{m/s}$ 与负底数幂 $(-a)^n$",
      reason: "需要巩固",
      detour_depth: 1,
    },
    reviews: [],
    updated_at: 100,
    atlas_subject_id: "h_phys",
    placement_completed: true,
    detour_stack: [
      {
        detour_id: "det_1",
        target_atlas_kc_id: "kp_1",
        target_name_zh: "先修补齐：速度公式 $v = s / t$",
        depth: 1,
      },
    ],
  } as unknown as MasteryTopic;
}

function PageBarInstanceHost({ children }: { children: React.ReactNode }) {
  const ref = usePageSlotRef("instance");
  return (
    <div>
      <div ref={ref} data-testid="page-bar-instance-slot" />
      {children}
    </div>
  );
}

beforeEach(() => {
  mocks.fetchObjectiveReport.mockReset();
  mocks.fetchObjectiveReport.mockImplementation(
    async (_pathId: string, objectiveId: string) =>
      makeReport(objectiveId, `Objective ${objectiveId}`),
  );
  mocks.masteryTopic = makeMathTopic();
});

describe("M3 Live Bug #9 — ModuleOutline repeated expand/collapse DOM stability", () => {
  it("never leaks orphaned PrerequisiteGraph <figure> or ObjectiveDrawer <aside> nodes across 4+ toggle cycles", async () => {
    const topic = makeMathTopic();

    function Harness() {
      const [selectedId, setSelectedId] = useState<string | null>(null);
      return (
        <ModuleOutline
          topic={topic}
          revision={1}
          selectedId={selectedId}
          zh
          onSelect={setSelectedId}
          onOverride={async () => undefined}
        />
      );
    }

    const { container } = render(<Harness />);
    const rowButtons = Array.from(container.querySelectorAll("button.dt-panel-row"));
    const rowButton = rowButtons.find((btn) =>
      btn.textContent?.includes("单位换算"),
    );
    expect(rowButton).toBeTruthy();

    expect(container.querySelectorAll("figure").length).toBe(0);
    expect(container.querySelectorAll("aside.dt-outline-drawer").length).toBe(0);

    for (let cycle = 0; cycle < 5; cycle += 1) {
      await act(async () => {
        fireEvent.click(rowButton!);
      });
      await waitFor(() => {
        expect(container.querySelectorAll("figure").length).toBe(1);
        expect(container.querySelectorAll("aside.dt-outline-drawer").length).toBe(1);
      });
      await waitFor(() => {
        expect(mocks.fetchObjectiveReport).toHaveBeenCalledTimes(cycle + 1);
      });

      await act(async () => {
        fireEvent.click(rowButton!);
      });
      expect(container.querySelectorAll("figure").length).toBe(0);
      expect(container.querySelectorAll("aside.dt-outline-drawer").length).toBe(0);
    }
  });
});

describe("M3 Live Bug #10 — Unmocked KaTeX rendering in learning components", () => {
  it("keeps symbolic topic names in the visible math and accessible button labels", () => {
    const topic = makeMathTopic();
    const unit = topic.map.modules[0];
    unit.name = "假设检验体系（单/双总体、对偶性与 $\\chi^2$ 检验）";
    unit.knowledge_points[0].name = "样本数 $n$ 与 $\\chi^2$";
    render(<StudyOutline topic={topic} currentPointId="kp_2" collapsed={false} onToggleCollapsed={vi.fn()} />);
    const toggle = screen.getByTestId("study-outline-module-toggle-mod_1");
    const point = screen.getByTestId("study-outline-point-kp_1");
    expect(toggle).toHaveAccessibleName(/对偶性与 χ² 检验/);
    expect(point).toHaveAccessibleName(/样本数 n 与 χ²/);
    for (const button of [point, toggle]) {
      expect(button.getAttribute("aria-label")).not.toMatch(/[$\\]/);
      const math = Array.from(button.querySelectorAll(".katex-html"), (el) => el.textContent);
      expect(math).toContain("χ2");
    }
  });

  it("renders real .katex with zero .katex-error and zero raw $...$ source across ModuleOutline, StudyOutline, PrerequisiteGraph, LearningBoard, and SubjectCockpitBar", async () => {
    const topic = makeMathTopic();
    const targetPoint = topic.map.modules[0].knowledge_points[1];

    // 1. ModuleOutline
    const moduleRender = render(
      <ModuleOutline
        topic={topic}
        revision={1}
        selectedId={null}
        zh
        onSelect={vi.fn()}
        onOverride={async () => undefined}
      />,
    );
    expect(moduleRender.container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(5);
    expect(moduleRender.container.querySelector(".katex-error")).toBeNull();
    expect(moduleRender.container.textContent).not.toContain("$v = s / t$");
    expect(moduleRender.container.textContent).not.toContain("$(-a)^n$");
    expect(moduleRender.container.textContent).not.toContain("$\\text{m/s}$");
    expect(moduleRender.container.textContent).not.toContain("$$E = mc^2$$");
    moduleRender.unmount();

    // 2. StudyOutline (detour target, module name, kp names)
    const studyRender = render(
      <StudyOutline
        topic={topic}
        currentPointId="kp_2"
        collapsed={false}
        onToggleCollapsed={vi.fn()}
      />,
    );
    const detourIndicator = screen.getByTestId("study-outline-detour-indicator");
    expect(detourIndicator.querySelector(".katex")).not.toBeNull();
    expect(studyRender.container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(4);
    expect(studyRender.container.querySelector(".katex-error")).toBeNull();
    expect(studyRender.container.textContent).not.toContain("$v = s / t$");
    expect(studyRender.container.textContent).not.toContain("$(-a)^n$");
    studyRender.unmount();

    // 3. PrerequisiteGraph (source.name & point.name)
    const prereqRender = render(
      <PrerequisiteGraph point={targetPoint} map={topic.map} />,
    );
    expect(prereqRender.container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);
    expect(prereqRender.container.querySelector(".katex-error")).toBeNull();
    expect(prereqRender.container.textContent).not.toContain("$v = s / t$");
    expect(prereqRender.container.textContent).not.toContain("$(-a)^n$");
    prereqRender.unmount();

    // 4. LearningBoard (module.name & card.name)
    const boardModules: BoardModule[] = [
      {
        id: "mod_1",
        name: "力学列 $v = s / t$",
        order: 1,
        mastered: 0,
        total: 1,
        cards: [
          {
            id: "kp_2",
            name: "幂运算 $(-a)^n$ 与单位 $\\text{m/s}$",
            type: "concept",
            module_id: "mod_1",
            module_name: "力学列 $v = s / t$",
            status: "learning",
            mastery_level: 0.5,
            next_review_at: null,
            position: { column: 0, row: 0 },
          },
        ],
      },
    ];
    const boardRender = render(
      <LearningBoard
        pathId="path_m3_math_phys"
        modules={boardModules}
        revision={1}
        zh
        onStartTutoring={vi.fn()}
      />,
    );
    expect(boardRender.container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);
    expect(boardRender.container.querySelector(".katex-error")).toBeNull();
    expect(boardRender.container.textContent).not.toContain("$v = s / t$");
    expect(boardRender.container.textContent).not.toContain("$(-a)^n$");
    boardRender.unmount();

    // 5. SubjectCockpitBar (plain text label mode when !onSwitchSubject)
    const cockpitRender = render(
      <SubjectCockpitBar
        activePane="classroom"
        onPaneChange={vi.fn()}
        subjectLabel="动力学 $F = ma$"
        onOpenPacingDrawer={vi.fn()}
      />,
    );
    expect(cockpitRender.container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(1);
    expect(cockpitRender.container.querySelector(".katex-error")).toBeNull();
    expect(cockpitRender.container.textContent).not.toContain("$F = ma$");
    cockpitRender.unmount();
  });

  it("renders real .katex in MasteryStudy across deduplicated STEM header, launch card h2, and PageBarSlot crumb tail without ghost empty state", async () => {
    // Pass A: without PageChromeProvider -> deduplicated fallback <h1> (activePointName) + launch card <h2> (no ghost Next up empty state)
    const fallbackRender = render(<MasteryStudy pathId="path_m3_math_phys" />);
    await waitFor(() => {
      expect(fallbackRender.container.querySelector("header h1 .katex")).not.toBeNull();
      expect(fallbackRender.container.querySelector("h2 .katex")).not.toBeNull();
    });
    const h1 = fallbackRender.container.querySelector("header h1");
    const h2 = fallbackRender.container.querySelector("h2");
    const launchBtn = screen.getByTestId("launch-step-scaffold-btn");
    const launchCard = launchBtn.closest(".rounded-\\[var\\(--dt-radius-xl\\)\\]")!;
    expect(launchCard.querySelector("h2 .katex")).not.toBeNull();
    expect(fallbackRender.container.querySelector("header span.truncate")).toBeNull();
    expect(screen.queryByText("Next up")).toBeNull();
    expect(fallbackRender.container.querySelector(".katex-error")).toBeNull();
    expect(h1?.textContent).not.toContain("$(-a)^n$");
    expect(launchCard.textContent).not.toContain("$(-a)^n$");
    expect(h2?.textContent).not.toContain("$(-a)^n$");
    fallbackRender.unmount();

    // Pass B: with PageChromeProvider offering "instance" slot -> .dt-crumb-tail portals waypoint.name with KaTeX
    const barRender = render(
      <PageChromeProvider>
        <PageBarInstanceHost>
          <MasteryStudy pathId="path_m3_math_phys" />
        </PageBarInstanceHost>
      </PageChromeProvider>,
    );
    await waitFor(() => {
      const slot = screen.getByTestId("page-bar-instance-slot");
      const tail = slot.querySelector(".dt-crumb-tail");
      expect(tail).not.toBeNull();
      expect(within(tail as HTMLElement).queryByText(/\$\(-a\)\^n\$/)).toBeNull();
      expect(tail?.querySelector(".katex")).not.toBeNull();
    });
    expect(barRender.container.querySelector(".katex-error")).toBeNull();
  });

  it("suppresses MasteryPathCrumb when no PageBar instance slot is offered (mobile) and portals when offered", () => {
    const withoutBar = render(
      <PageChromeProvider>
        <MasteryPathCrumb id="path_m3_math_phys" label="高中物理" />
      </PageChromeProvider>,
    );
    expect(withoutBar.container.querySelector(".dt-crumb-sep")).toBeNull();
    expect(withoutBar.container.textContent).toBe("");
    withoutBar.unmount();

    const withBar = render(
      <PageChromeProvider>
        <PageBarInstanceHost>
          <MasteryPathCrumb id="path_m3_math_phys" label="高中物理" />
        </PageBarInstanceHost>
      </PageChromeProvider>,
    );
    const slot = screen.getByTestId("page-bar-instance-slot");
    expect(slot.querySelector(".dt-crumb-sep")).not.toBeNull();
    expect(slot.textContent).toContain("高中物理");
    withBar.unmount();
  });
});
